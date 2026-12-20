# -*- coding: utf-8 -*-
"""认证 / 权限回归测试（执行方案 4.1、4.2、9.1）。

口径来源于 `core/perm.py`、`main.AuthMiddleware` 与各路由的 `@api(...)` 声明：
- 未登录访问受保护接口 → 401；公开路径与登录端点不拦；
- 只读档位能读不能写；写档只覆盖被授权模块；管理员通配；
- 未登记模块的路径在登录开启时默认拒绝（403，而非落到 404）；
- 共享密钥可绑定角色收口；令牌撤销、过期、账号停用立即失效；
- 登录失败文案统一，连续失败触发限速；密码哈希永不出现在响应里。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import perm
from app.models import LoginAuditLog, Role, User, UserSession
from app.services import auth as svc


def _client() -> TestClient:
    from app.main import create_app
    return TestClient(create_app())


def _seed_admin(db) -> User:
    return svc.seed_first_admin(db, username="admin", password="StrongPass123!")


def _make_role_user(db, *, role_name: str, permissions: dict, username: str,
                    password: str = "StrongPass123!") -> tuple[User, Role]:
    role = Role(name=role_name, title=role_name, permissions=permissions, builtin=False)
    db.add(role)
    db.flush()
    user = svc.make_user(db, username=username, display_name=username,
                         password=password, role=role)
    db.commit()
    db.refresh(user)
    return user, role


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
#  路由登记完整性
# ---------------------------------------------------------------------------

def test_every_api_route_maps_to_a_module():
    """每个已注册的 `/api/**` 路由都能落到一个权限模块（或明确公开）。"""
    from app.core.route_meta import iter_routes
    from app.main import PUBLIC_AUTH_PATHS, PUBLIC_PATHS

    app = _client().app
    missing: list[str] = []
    for path, _methods, _endpoint in iter_routes(app):
        if not path.startswith("/api"):
            continue
        if path in PUBLIC_PATHS or path in PUBLIC_AUTH_PATHS:
            continue
        if perm.module_for_path(path) is None:
            missing.append(path)
    assert not missing, f"以下路由未映射到权限模块：{sorted(set(missing))}"
    assert perm.module_for_path("/api/definitely-not-registered") is None


# ---------------------------------------------------------------------------
#  登录态 / 公开路径
# ---------------------------------------------------------------------------

def test_auth_enabled_blocks_anonymous_and_accepts_valid_token(db):
    _seed_admin(db)
    client = _client()

    r = client.get("/api/records")
    assert r.status_code == 401
    assert "未登录" in r.json()["detail"]

    r = client.get("/api/records", headers=_auth("not-a-real-token"))
    assert r.status_code == 401

    r = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"] and body["expires_at"] and body["user"]["username"] == "admin"
    assert "password_hash" not in body["user"]

    r = client.get("/api/auth/me", headers=_auth(body["token"]))
    assert r.status_code == 200
    me = r.json()
    assert me["username"] == "admin" and me["is_admin"] is True
    assert "password_hash" not in me


def test_public_endpoints_open_without_login(db):
    _seed_admin(db)
    client = _client()
    assert client.get("/api/health").status_code == 200
    r = client.get("/api/config")
    assert r.status_code == 200
    cfg = r.json()
    from app.core.config import DEFAULT_CLIENT_CONFIG_KEYS
    assert set(cfg) <= set(DEFAULT_CLIENT_CONFIG_KEYS)
    text = str(cfg).lower()
    for secret_key in ("database_url", "password", "secret", "access_token"):
        assert secret_key not in text
    assert client.get("/api/auth/status").status_code == 200


def test_logout_revokes_token(db):
    _seed_admin(db)
    user = db.execute(select(User).where(User.username == "admin")).scalar_one()
    token = svc.create_session(db, user)
    client = _client()
    assert client.get("/api/auth/me", headers=_auth(token)).status_code == 200

    r = client.post("/api/auth/logout", headers=_auth(token))
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=_auth(token)).status_code == 401


def test_expired_and_disabled_sessions_rejected(db):
    _seed_admin(db)
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    token = svc.create_session(db, admin)

    # 过期
    row = db.execute(select(UserSession)).scalar_one()
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert svc.resolve_session(db, token) is None

    # 停用账号
    token2 = svc.create_session(db, admin)
    admin.enabled = False
    db.commit()
    client = _client()
    assert client.get("/api/auth/me", headers=_auth(token2)).status_code == 401


def test_change_password_revokes_other_sessions(db):
    _seed_admin(db)
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    t1 = svc.create_session(db, admin)
    t2 = svc.create_session(db, admin)
    client = _client()
    r = client.post("/api/auth/password", headers=_auth(t1),
                    json={"old_password": "StrongPass123!", "new_password": "AnotherPass456!"})
    assert r.status_code == 200, r.text
    new_token = r.json()["token"]
    assert client.get("/api/auth/me", headers=_auth(t2)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth(new_token)).status_code == 200
    # 新口令可登录、旧口令不可
    assert client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "AnotherPass456!"}).status_code == 200


# ---------------------------------------------------------------------------
#  权限矩阵 / 越权
# ---------------------------------------------------------------------------

def test_readonly_role_reads_but_cannot_write(db):
    _seed_admin(db)
    user, _ = _make_role_user(db, role_name="records-reader",
                              permissions={"records": "read"}, username="viewer")
    token = svc.create_session(db, user)
    client = _client()
    assert client.get("/api/records", headers=_auth(token)).status_code == 200

    r = client.post("/api/records", headers=_auth(token), json={
        "library_id": 1,
        "fields": [{"tag": "200", "sf": [["a", "越权写入"]]}],
        "barcodes": ["1234567"], "force": True,
    })
    assert r.status_code == 403
    assert "权限" in r.json()["detail"]


def test_write_role_scoped_to_its_modules(db):
    _seed_admin(db)
    from conftest import make_library
    lib = make_library(db, "越权测试库")
    db.commit()
    user, _ = _make_role_user(db, role_name="records-writer",
                              permissions={"records": "write", "readers": "read"},
                              username="cataloger")
    token = svc.create_session(db, user)
    client = _client()

    r = client.post("/api/records", headers=_auth(token), json={
        "library_id": lib.id,
        "fields": [
            {"tag": "200", "sf": [["a", "有权写入的书"]]},
            {"tag": "690", "sf": [["a", "I247"]]},
        ],
        "barcodes": ["7654321"], "force": True,
    })
    assert r.status_code == 200, r.text

    # 未被授权的模块：读 403、写 403
    assert client.get("/api/readers", headers=_auth(token)).status_code == 200
    assert client.post("/api/readers", headers=_auth(token),
                       json={"library_id": lib.id, "card_no": "X001", "name": "无权新增"}).status_code == 403
    assert client.get("/api/users", headers=_auth(token)).status_code == 403
    assert client.post("/api/users", headers=_auth(token), json={
        "username": "hacker", "password": "StrongPass123!", "role_id": 1,
    }).status_code == 403


AUDIT_READ_PATHS = ("/api/agent-audit", "/api/operation-audit",
                    "/api/login-audit", "/api/oplog-outbox/failed")


def test_admin_only_audit_endpoints(db):
    _seed_admin(db)
    # users 只读档位对应 admin.audit 能力：可以看审计，不再要求完整管理员
    # （旧实现挂 require_admin 架空了只读审计角色，B3 已改为细粒度判定）。
    reader, _ = _make_role_user(db, role_name="users-reader",
                                permissions={"users": "read"}, username="auditor")
    token = svc.create_session(db, reader)
    client = _client()
    for path in AUDIT_READ_PATHS:
        assert client.get(path, headers=_auth(token)).status_code == 200, path

    # 没有 users 权限的角色：审计接口仍拒绝
    nobody, _ = _make_role_user(db, role_name="nobody", permissions={},
                                username="nobody")
    nobody_token = svc.create_session(db, nobody)
    for path in AUDIT_READ_PATHS:
        assert client.get(path, headers=_auth(nobody_token)).status_code == 403, path

    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    admin_token = svc.create_session(db, admin)
    for path in AUDIT_READ_PATHS:
        assert client.get(path, headers=_auth(admin_token)).status_code == 200, path


def test_unregistered_path_default_denied_even_for_admin(db):
    _seed_admin(db)
    admin = db.execute(select(User).where(User.username == "admin")).scalar_one()
    token = svc.create_session(db, admin)
    r = _client().get("/api/not-a-real-endpoint", headers=_auth(token))
    assert r.status_code == 403
    assert "未登记" in r.json()["detail"]


def test_role_wildcard_admin_permission_logic(db):
    admin_role = Role(name="root-like", title="root", permissions={"*": "write"}, builtin=False)
    db.add(admin_role)
    db.flush()
    assert perm.role_can(admin_role.permissions, "records", "write") is True
    assert perm.role_can(admin_role.permissions, "users", "write") is True
    assert perm.role_can({"records": "read"}, "records", "write") is False
    assert perm.role_can({"records": "write"}, "records", "read") is True
    assert perm.role_can(None, "records", "read") is False
    assert perm.role_can({"records": "none"}, "records", "read") is False


# ---------------------------------------------------------------------------
#  共享密钥（X-Access-Token）
# ---------------------------------------------------------------------------

def test_shared_token_can_be_bound_to_role(db, monkeypatch):
    _seed_admin(db)
    monkeypatch.setattr("app.main.ACCESS_TOKEN", "test-shared-token-123")
    monkeypatch.setattr("app.main.ACCESS_TOKEN_ROLE", "editor")
    client = _client()

    # 没带 / 带错 → 401
    assert client.get("/api/records").status_code == 401
    assert client.get("/api/records", headers={"X-Access-Token": "wrong"}).status_code == 401

    headers = {"X-Access-Token": "test-shared-token-123"}
    # 绑定 editor 角色：有 records 写权限，没有 users 权限
    assert client.get("/api/records", headers=headers).status_code == 200
    assert client.get("/api/users", headers=headers).status_code == 403
    # 公开路径不要求共享密钥
    assert client.get("/api/health").status_code == 200


# ---------------------------------------------------------------------------
#  登录审计 / 限速
# ---------------------------------------------------------------------------

def test_login_audit_records_success_and_failure_without_password(db):
    _seed_admin(db)
    client = _client()
    r = client.post("/api/auth/login", json={"username": "admin", "password": "WrongPass999!"})
    assert r.status_code == 401
    assert r.json()["detail"] == "账号或密码不正确"
    r = client.post("/api/auth/login", json={"username": "ghost-user", "password": "Whatever999!"})
    assert r.status_code == 401
    assert r.json()["detail"] == "账号或密码不正确"
    r = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"})
    assert r.status_code == 200

    db.expire_all()
    rows = db.execute(select(LoginAuditLog).order_by(LoginAuditLog.id)).scalars().all()
    assert len(rows) == 3
    assert [row.success for row in rows] == [False, False, True]
    assert rows[0].username == "admin" and rows[1].username == "ghost-user"
    assert rows[0].user_id is not None and rows[1].user_id is None
    dumped = str([row.__dict__ for row in rows])
    assert "WrongPass999" not in dumped and "Whatever999" not in dumped


def test_login_throttle_locks_after_repeated_failures():
    """连续失败达阈值后返回 429（按账号计数；独立用户名避免影响其他用例）。"""
    from app.core import throttle
    username = f"lock-{uuid.uuid4().hex[:8]}"
    client = _client()
    statuses = []
    try:
        for _ in range(throttle.LOGIN_BY_USER.limit + 1):
            r = client.post("/api/auth/login", json={"username": username, "password": "bad-password-1"})
            statuses.append(r.status_code)
        assert statuses[:throttle.LOGIN_BY_USER.limit] == [401] * throttle.LOGIN_BY_USER.limit
        assert statuses[-1] == 429
        last = r
        assert last.headers.get("Retry-After")
    finally:
        throttle.LOGIN_BY_USER.reset(username)