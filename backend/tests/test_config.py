# -*- coding: utf-8 -*-
"""统一配置（core/config.py）回归测试。

钉住三件事：
1. 默认值与旧实现一致（会话 30 天、超时 60/120/180/30s、上传上限 256/64/10 MB 等）；
2. 环境变量覆盖与非法值回退/夹取（不因配置写错启动失败）；
3. 对外暴露的 `/api/config` 与 `/api/auth/status` 只含白名单字段，绝不泄漏敏感配置，
   且 `expires_at` 与 `session_days` 随配置变化（前端不再硬编码 30 天）。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core import config as cfg
from app.core.config import DEFAULT_CLIENT_CONFIG_KEYS, get_settings, reload_settings
from app.services import auth as svc


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    yield
    reload_settings()


@pytest.fixture()
def clean_auth_tables(db):
    db.execute(text("TRUNCATE user_sessions, users, roles RESTART IDENTITY CASCADE"))
    db.commit()
    yield
    db.execute(text("TRUNCATE user_sessions, users, roles RESTART IDENTITY CASCADE"))
    db.commit()


def _client() -> TestClient:
    from app.main import create_app
    return TestClient(create_app())


def test_defaults_match_legacy_constants(monkeypatch):
    for key in list(__import__("os").environ):
        if key.startswith("JIANJI_") and key not in {"JIANJI_DATABASE_URL"}:
            monkeypatch.delenv(key, raising=False)
    s = reload_settings()
    assert s.session_days == 30
    assert s.session_warn_before_days == 3
    assert s.api_timeout_ms == 60_000
    assert s.api_long_timeout_ms == 120_000
    assert s.api_transfer_timeout_ms == 180_000
    assert s.reader_api_timeout_ms == 30_000
    assert s.records_page_size == 20
    assert s.records_max_page_size == 200
    assert s.list_page_size == 50
    assert s.list_max_page_size == 500
    assert s.upload_limit_iso_bytes == 256 * 1024 * 1024
    assert s.upload_limit_xlsx_bytes == 64 * 1024 * 1024
    assert s.upload_limit_readers_bytes == 10 * 1024 * 1024
    assert s.json_body_limit_bytes == 1024 * 1024
    assert s.db_pool_size == 5
    assert s.db_max_overflow == 10
    assert s.db_pool_timeout == 30.0
    assert s.backup_retain == 7
    assert s.slow_request_seconds == 1.0


def test_env_override(monkeypatch):
    monkeypatch.setenv("JIANJI_SESSION_DAYS", "7")
    monkeypatch.setenv("JIANJI_API_TIMEOUT_MS", "15000")
    monkeypatch.setenv("JIANJI_BACKUP_RETAIN", "3")
    monkeypatch.setenv("JIANJI_UPLOAD_LIMIT_XLSX_BYTES", "1048576")
    s = reload_settings()
    assert s.session_days == 7
    assert svc.session_days() == 7
    assert s.api_timeout_ms == 15000
    assert s.backup_retain == 3
    assert s.upload_limit_xlsx_bytes == 1048576
    cc = s.to_client_config()
    assert cc["session_days"] == 7
    assert cc["api_timeout_ms"] == 15000
    assert cc["backup_retain"] == 3
    assert cc["upload_limits_bytes"]["xlsx"] == 1048576


def test_invalid_and_out_of_range_values_fall_back(monkeypatch, caplog):
    monkeypatch.setenv("JIANJI_SESSION_DAYS", "not-a-number")
    monkeypatch.setenv("JIANJI_DB_POOL_SIZE", "-3")
    monkeypatch.setenv("JIANJI_SLOW_REQUEST_SECONDS", "abc")
    monkeypatch.setenv("JIANJI_API_TIMEOUT_MS", "")
    s = reload_settings()
    assert s.session_days == 30
    assert s.db_pool_size == 5
    assert s.slow_request_seconds == 1.0
    assert s.api_timeout_ms == 60_000

    monkeypatch.setenv("JIANJI_SESSION_DAYS", "0")
    assert reload_settings().session_days == 1
    monkeypatch.setenv("JIANJI_SESSION_DAYS", "9999")
    assert reload_settings().session_days == 365


def test_public_config_whitelist_never_leaks_secrets(monkeypatch):
    monkeypatch.setenv("JIANJI_ACCESS_TOKEN", "shared-secret-token")
    monkeypatch.setenv("JIANJI_ACCESS_TOKEN_ROLE", "admin")
    monkeypatch.setenv("JIANJI_DB_PASSWORD", "db-password-secret")
    monkeypatch.setenv("JIANJI_DATABASE_URL", "postgresql+psycopg2://u:pw@127.0.0.1:5432/x")
    reload_settings()
    r = _client().get("/api/config")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == set(DEFAULT_CLIENT_CONFIG_KEYS)
    text_body = r.text
    for secret in ("shared-secret-token", "db-password-secret", "postgresql+psycopg2://"):
        assert secret not in text_body
    # 不得出现口令/密钥/令牌类字段
    assert not any(k in body for k in ("access_token", "database_url", "db_password", "api_token"))


def test_public_config_is_whitelisted_when_auth_enabled(clean_auth_tables, db):
    svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    r = _client().get("/api/config")
    assert r.status_code == 200
    assert r.json()["session_days"] == 30


def test_auth_status_exposes_expires_at_and_config(monkeypatch, clean_auth_tables, db):
    monkeypatch.setenv("JIANJI_SESSION_DAYS", "7")
    reload_settings()
    user = svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    token = svc.create_session(db, user)
    client = _client()
    r = client.get("/api/auth/status", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["authenticated"] is True
    assert body["session_days"] == 7
    assert body["config"]["session_days"] == 7
    expires_raw = body["expires_at"]
    assert expires_raw
    expires = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    # 会话 7 天到期：允许少量时钟/执行耗时误差
    assert abs((expires - (now + timedelta(days=7))).total_seconds()) < 120


def test_login_response_carries_expires_at(clean_auth_tables, db):
    svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    client = _client()
    r = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"]
    assert body["session_days"] == 30
    assert body["expires_at"]
    expires = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    assert expires > datetime.now(timezone.utc) + timedelta(days=29)


def test_session_expires_at_helper_rejects_bad_tokens(clean_auth_tables, db):
    assert svc.session_expires_at(db, None) is None
    assert svc.session_expires_at(db, "no-such-token") is None


def test_config_module_exports():
    assert cfg.SESSION_DAYS == get_settings().session_days