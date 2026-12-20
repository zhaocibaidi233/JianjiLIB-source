# -*- coding: utf-8 -*-
"""端到端 API 流程（阶段 9 §10.3）。

覆盖：管理员登录 → 创建图书 → 创建读者 → 借书 → 还书 → 查询借阅历史 →
修改图书信息 → 检查操作日志；设置 JIANJI_E2E_PGDATA 与 JIANJI_E2E_BACKUP_DIR 时
继续执行 备份 → 校验 → 恢复演练（真实 portable_db CLI + 独立临时实例）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _login(client: TestClient) -> dict:
    r = client.post("/api/auth/login", json={"username": "e2eadmin", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_full_library_flow_api(db):
    from app.main import create_app
    from app.services import auth as svc

    admin = svc.seed_first_admin(db, username="e2eadmin", password="StrongPass123!")
    svc.create_session(db, admin)
    client = TestClient(create_app())
    headers = _login(client)

    # 创建图书库
    r = client.post("/api/book-libraries", json={"name": "E2E 流程库"}, headers=headers)
    assert r.status_code == 200, r.text
    lib_id = r.json()["id"]

    # 创建图书（含 010/200/210/690 必备字段 + 条码）
    fields = [
        {"tag": "010", "sf": [["a", "9787536692930"]]},
        {"tag": "200", "sf": [["a", "三体"], ["f", "刘慈欣"]]},
        {"tag": "210", "sf": [["a", "北京"], ["c", "重庆出版社"], ["d", "2008"]]},
        {"tag": "690", "sf": [["a", "I247.5"]]},
    ]
    r = client.post("/api/records", json={
        "library_id": lib_id, "fields": fields,
        "barcodes": ["E2E0000001"], "location": "一楼书库",
    }, headers=headers)
    assert r.status_code == 200, r.text
    record = r.json()
    record_id = record["id"]

    # 创建读者
    r = client.post("/api/readers", json={
        "library_id": lib_id, "card_no": "E2ER001", "name": "流程测试读者",
        "reader_type": "student", "class_name": "三年级1班",
    }, headers=headers)
    assert r.status_code == 200, r.text

    # 借书
    r = client.post("/api/circulation/borrow", json={
        "library_id": lib_id, "card_no": "E2ER001", "barcode": "E2E0000001",
    }, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["loan"]["id"] > 0

    # 还书
    r = client.post("/api/circulation/return", json={
        "library_id": lib_id, "barcode": "E2E0000001",
    }, headers=headers)
    assert r.status_code == 200, r.text

    # 查询借阅历史
    r = client.get("/api/circulation/loans", params={
        "library_id": lib_id, "status": "all", "page_size": 20,
    }, headers=headers)
    assert r.status_code == 200, r.text
    assert "E2E0000001" in r.text

    # 修改图书信息（带乐观锁 updated_at）
    updated_fields = [dict(f) for f in fields]
    for f in updated_fields:
        if f["tag"] == "200":
            f["sf"] = [["a", "三体（修订版）"], ["f", "刘慈欣"]]
    r = client.put(f"/api/records/{record_id}", json={
        "fields": updated_fields,
        "expected_updated_at": record["updated_at"],
    }, headers=headers)
    assert r.status_code == 200, r.text
    assert "修订版" in r.text

    # 修改记录日志 / 操作审计
    r = client.get(f"/api/records/{record_id}/logs", headers=headers)
    assert r.status_code == 200, r.text
    logs_payload = r.json()
    assert logs_payload  # 至少有创建/修改留痕
    r = client.get("/api/operation-audit", params={"limit": 50}, headers=headers)
    assert r.status_code == 200, r.text
    r = client.get("/api/login-audit", params={"limit": 20}, headers=headers)
    assert r.status_code == 200 and "e2eadmin" in r.text

    # 可选：备份 → 校验 → 恢复演练（真实 PG 环境才跑）
    pgdata = os.environ.get("JIANJI_E2E_PGDATA")
    backup_dir = os.environ.get("JIANJI_E2E_BACKUP_DIR")
    if not (pgdata and backup_dir):
        # API 流程断言已全部通过；备份/演练需要真实 PG 数据目录与可写备份目录，
        # 未配置时不在单测进程里制造临时集群（由 DEPLOYMENT_GUIDE / 阶段 5 演练覆盖）。
        return

    backup_dir_path = Path(backup_dir)
    backup_dir_path.mkdir(parents=True, exist_ok=True)
    temp_dir = backup_dir_path / "_drill"
    cmd = [sys.executable, str(BACKEND_ROOT / "scripts" / "portable_db.py")]
    env = {**os.environ, "JIANJI_PG_PASSWORD": os.environ.get("JIANJI_PG_PASSWORD", "postgres")}
    if os.environ.get("JIANJI_PG_BIN"):
        env["JIANJI_PG_BIN"] = os.environ["JIANJI_PG_BIN"]

    def run(*args: str) -> dict:
        cp = subprocess.run(cmd + list(args), cwd=str(BACKEND_ROOT), env=env,
                            capture_output=True, text=True, timeout=300)
        assert cp.returncode == 0, (cp.stdout + "\n" + cp.stderr)[-1500:]
        payload = json.loads(cp.stdout.strip().splitlines()[-1])
        assert payload.get("ok") is True, payload
        return payload

    b = run("backup", "--data-dir", pgdata, "--port", "5432", "--db-name", "jianji",
            "--backup-dir", str(backup_dir_path))
    archive = b["archive"]
    assert Path(archive).is_file() and b.get("sha256")

    v = run("verify", "--data-dir", pgdata, "--backup-file", archive)
    assert v.get("checksum_match") is True

    d = run("drill", "--data-dir", pgdata, "--port", "5432", "--db-name", "jianji",
            "--backup-file", archive, "--temp-dir", str(temp_dir))
    assert d.get("ok") is True
    assert d.get("schema_mismatches") == {}
    assert d.get("mismatches") == {}
    assert d.get("sequence_issues") == []
    assert d.get("sample_digest_mismatches") == []
    assert d.get("smoke", {}).get("ok") is True
    assert d.get("restored_counts", {}).get("records", 0) >= 1
    assert d.get("restored_counts", {}).get("loans", 0) >= 1