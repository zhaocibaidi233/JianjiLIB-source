# -*- coding: utf-8 -*-
"""导入任务后端在途去重/幂等回归。

覆盖：三端点重复提交复用同任务（deduplicated=true）、不同参数/不同文件/不同操作人
各自独立、终态释放后可重试、数据库部分唯一索引原子约束、预查未命中后的并发冲突路径
（IntegrityError → 复用胜出任务）及竞态回滚不残留副作用。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.models import BookLibrary, Job
from app.services import auth as svc
from app.services.job_dedupe import build_dedupe_key


def _client() -> TestClient:
    from app.main import create_app
    return TestClient(create_app())


def _admin_token(db) -> str:
    admin = svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    return svc.create_session(db, admin)


def _second_admin_token(db) -> str:
    svc.ensure_default_roles(db, commit=False)
    role = svc.admin_role(db)
    assert role is not None
    user = svc.make_user(db, username="other", display_name="另一位馆员",
                         password="StrongPass123!", role=role)
    db.flush()
    return svc.create_session(db, user)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _xlsx_bytes(tag: bytes = b"one") -> bytes:
    """上传校验只要求 xlsx 前 4 字节为 ZIP 魔数（实际解析在 worker 中）。"""
    return b"PK\x03\x04" + tag


@pytest.fixture(autouse=True)
def _isolated_job_env(monkeypatch, tmp_path):
    monkeypatch.setenv("JIANJI_JOB_DATA_DIR", str(tmp_path / "job-data"))
    # 默认由独立 worker 认领：测试不启动 worker，任务稳定停留在 pending，便于验证在途去重。
    monkeypatch.delenv("JIANJI_WORKER_ENABLED", raising=False)


def _post_iso(client, headers, content=b"ISO-BYTES-1", **params):
    query = {"source": "iso-upload", "target": "records", **params}
    return client.post("/api/jobs/import-iso", headers=headers, params=query,
                       files={"file": ("a.iso", content, "application/octet-stream")})


def _post_delivery(client, headers, content=b"one", **params):
    query = {"target": "records", **params}
    return client.post("/api/jobs/import-delivery-excel", headers=headers, params=query,
                       files={"file": ("d.xlsx", _xlsx_bytes(content),
                                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def _post_batch(client, headers, content=b"one", **params):
    return client.post("/api/jobs/batch-cataloging", headers=headers, params=params,
                       files={"file": ("b.xlsx", _xlsx_bytes(content),
                                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def test_iso_duplicate_inflight_reuses_job(db):
    token = _admin_token(db)
    client = _client()
    r1 = _post_iso(client, _auth(token))
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["deduplicated"] is False and j1["status"] == "pending"
    assert j1.get("library_id") and j1.get("library_name")

    r2 = _post_iso(client, _auth(token))
    assert r2.status_code == 200, r2.text
    j2 = r2.json()
    assert j2["deduplicated"] is True
    assert j2["job_id"] == j1["job_id"]
    assert j2["status"] == "pending"
    assert j2.get("library_id") == j1.get("library_id")

    db.expire_all()
    jobs = db.query(Job).filter(Job.type == "import-iso").all()
    assert len(jobs) == 1
    assert jobs[0].dedupe_key and len(jobs[0].dedupe_key) == 64


def test_iso_variants_create_new_jobs(db):
    token = _admin_token(db)
    client = _client()
    base = _post_iso(client, _auth(token)).json()

    # 不同文件内容
    assert _post_iso(client, _auth(token), content=b"ISO-BYTES-2").json()["job_id"] != base["job_id"]
    # 不同规范化参数
    assert _post_iso(client, _auth(token), force="true").json()["job_id"] != base["job_id"]
    assert _post_iso(client, _auth(token), barcode_start="A0000001").json()["job_id"] != base["job_id"]
    assert _post_iso(client, _auth(token), resume_from="1").json()["job_id"] != base["job_id"]
    # 不同操作人
    other = _post_iso(client, _auth(_second_admin_token(db))).json()
    assert other["job_id"] != base["job_id"]
    assert other["deduplicated"] is False


def test_iso_mapping_normalization_dedupes_empty_and_whitespace(db):
    """mapping 只有空白/空串视为同一规范化参数（不因表单序列化差异绕过去重）。"""
    token = _admin_token(db)
    client = _client()
    j1 = _post_iso(client, _auth(token), mapping="").json()
    j2 = _post_iso(client, _auth(token), mapping="   ").json()
    assert j2["deduplicated"] is True and j2["job_id"] == j1["job_id"]
    j3 = _post_iso(client, _auth(token), mapping='{"909$b":"905$b"}').json()
    assert j3["deduplicated"] is False and j3["job_id"] != j1["job_id"]


@pytest.mark.parametrize("terminal", ["done", "error", "cancelled"])
def test_iso_terminal_status_allows_retry(db, terminal):
    token = _admin_token(db)
    client = _client()
    j1 = _post_iso(client, _auth(token)).json()
    job = db.get(Job, j1["job_id"])
    job.status = terminal
    db.commit()
    db.expire_all()

    r2 = _post_iso(client, _auth(token))
    assert r2.status_code == 200, r2.text
    j2 = r2.json()
    assert j2["deduplicated"] is False
    assert j2["job_id"] != j1["job_id"]


def test_delivery_excel_dedupe_and_variants(db):
    token = _admin_token(db)
    client = _client()
    r1 = _post_delivery(client, _auth(token), sheet="Sheet1", header_row="1")
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["deduplicated"] is False

    r2 = _post_delivery(client, _auth(token), sheet="Sheet1", header_row="1")
    assert r2.json()["deduplicated"] is True
    assert r2.json()["job_id"] == j1["job_id"]
    assert r2.json().get("library_id") == j1.get("library_id")

    # 参数差异 → 新任务
    assert _post_delivery(client, _auth(token), sheet="Sheet2", header_row="1").json()["deduplicated"] is False
    assert _post_delivery(client, _auth(token), sheet="Sheet1", header_row="2").json()["deduplicated"] is False
    assert _post_delivery(client, _auth(token), sheet="Sheet1", header_row="1", force="true").json()["deduplicated"] is False
    # 文件内容差异 → 新任务
    assert _post_delivery(client, _auth(token), content=b"two", sheet="Sheet1", header_row="1").json()["deduplicated"] is False
    # 不同操作人 → 新任务
    assert _post_delivery(client, _auth(_second_admin_token(db)), sheet="Sheet1", header_row="1").json()["deduplicated"] is False


def test_batch_cataloging_dedupe_and_use_remote_variant(db):
    token = _admin_token(db)
    client = _client()
    r1 = _post_batch(client, _auth(token), use_remote="true")
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["deduplicated"] is False

    r2 = _post_batch(client, _auth(token), use_remote="true")
    assert r2.status_code == 200, r2.text
    assert r2.json()["deduplicated"] is True
    assert r2.json()["job_id"] == j1["job_id"]

    r3 = _post_batch(client, _auth(token), use_remote="false")
    assert r3.json()["deduplicated"] is False
    assert r3.json()["job_id"] != j1["job_id"]


def test_partial_unique_index_only_blocks_inflight(db):
    key = build_dedupe_key("import-iso", "admin", file_sha256_bytes(b"x"), {"a": 1})
    first = Job(type="import-iso", status="pending", dedupe_key=key, params={})
    db.add(first)
    db.commit()

    dup = Job(type="import-iso", status="pending", dedupe_key=key, params={})
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # running / cancelling 同样算在途
    first = db.get(Job, first.id)
    for status in ("running", "cancelling"):
        first.status = status
        db.commit()
        dupe = Job(type="import-iso", status="pending", dedupe_key=key, params={})
        db.add(dupe)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        first = db.get(Job, first.id)

    # 进入终态后释放，同键可再次插入；dedupe_key 为空的任务不受唯一索引约束
    first = db.get(Job, first.id)
    first.status = "done"
    db.commit()
    again = Job(type="import-iso", status="pending", dedupe_key=key, params={})
    db.add(again)
    db.commit()
    assert again.id != first.id
    for _ in range(2):
        db.add(Job(type="import-iso", status="pending", dedupe_key=None, params={}))
    db.commit()


def file_sha256_bytes(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def test_race_integrity_conflict_reuses_winner_and_rolls_back_side_effects(db, monkeypatch):
    """模拟并发竞态：预查 miss → 胜出者已插入 → 败者唯一键冲突回滚并复用胜出任务。"""
    token = _second_admin_token(db)
    client = _client()
    import app.api.jobs as jobs_mod
    real_find = jobs_mod.find_inflight_job

    r1 = _post_iso(client, _auth(token), content=b"SAME-RACE", barcode_start="B200")
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["deduplicated"] is False

    calls = {"n": 0}

    def fake_find(session, key):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # 仅让败者的预查 miss，模拟两个请求同时越过预查
        return real_find(session, key)

    monkeypatch.setattr(jobs_mod, "find_inflight_job", fake_find)
    r2 = _post_iso(client, _auth(token), content=b"SAME-RACE", barcode_start="B200")
    assert r2.status_code == 200, r2.text
    j2 = r2.json()
    assert calls["n"] >= 2  # 预查 miss → 插入撞唯一索引 → 回查命中
    assert j2["deduplicated"] is True
    assert j2["job_id"] == j1["job_id"]

    import os
    from pathlib import Path
    db.expire_all()
    key = db.get(Job, j1["job_id"]).dedupe_key
    assert db.query(Job).filter(Job.dedupe_key == key).count() == 1
    job_dir = Path(os.environ["JIANJI_JOB_DATA_DIR"])
    # 败者临时文件已清理，只保留胜出任务的 <job_id>.bin
    assert [p.name for p in job_dir.glob("*")] == [f"{j1['job_id']}.bin"]


def test_race_new_library_conflict_reuses_winner(db, monkeypatch):
    token = _second_admin_token(db)
    client = _client()
    import app.api.jobs as jobs_mod
    real_find = jobs_mod.find_inflight_job

    r1 = _post_iso(client, _auth(token), content=b"NEWLIB", new_library_name="竞态新库")
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1.get("library_name") == "竞态新库"

    calls = {"n": 0}

    def fake_find(session, key):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return real_find(session, key)

    monkeypatch.setattr(jobs_mod, "find_inflight_job", fake_find)
    r2 = _post_iso(client, _auth(token), content=b"NEWLIB", new_library_name="竞态新库")
    assert r2.status_code == 200, r2.text
    j2 = r2.json()
    assert j2["deduplicated"] is True
    assert j2["job_id"] == j1["job_id"]
    db.expire_all()
    assert db.query(BookLibrary).filter(BookLibrary.name == "竞态新库").count() == 1


def test_failed_request_cleans_temp_file(db):
    token = _admin_token(db)
    client = _client()
    # 非法 barcode_start：在任何落盘/写库前 400
    r = _post_iso(client, _auth(token), barcode_start="!!!")
    assert r.status_code == 400
    data_dir = db  # placeholder to keep db fixture usage explicit
    assert data_dir is not None
    job_dir = __import__("pathlib").Path(__import__("os").environ["JIANJI_JOB_DATA_DIR"])
    assert list(job_dir.glob("*")) == []


def test_delete_terminal_job_removes_row_and_payload(db):
    from app.api.jobs import _job_data_dir

    token = _admin_token(db)
    client = _client()
    payload = _job_data_dir() / "delete-me.bin"
    payload.write_bytes(b"payload")
    job = Job(type="import-delivery-excel", status="error",
              error="[Errno 2] No such file or directory: 'x.bin'",
              params={"data_file": payload.name})
    db.add(job)
    db.commit()
    db.refresh(job)
    job_id = job.id

    r = client.delete(f"/api/jobs/{job_id}", headers=_auth(token))
    assert r.status_code == 200, r.text
    assert r.json() == {"deleted": True, "job_id": job_id}
    db.expire_all()
    assert db.get(Job, job_id) is None
    assert not payload.exists()


def test_delete_active_job_is_rejected(db):
    token = _admin_token(db)
    client = _client()
    job = Job(type="import-iso", status="pending", params={})
    db.add(job)
    db.commit()
    db.refresh(job)
    job_id = job.id

    r = client.delete(f"/api/jobs/{job_id}", headers=_auth(token))
    assert r.status_code == 400, r.text
    db.expire_all()
    assert db.get(Job, job_id) is not None


def test_job_api_translates_legacy_english_error(db):
    token = _admin_token(db)
    client = _client()
    job = Job(type="import-delivery-excel", status="error", params={},
              error="[Errno 2] No such file or directory: 'C:\\\\stage\\\\backend\\\\.job-data\\\\1.bin'")
    db.add(job)
    db.commit()
    db.refresh(job)

    headers = _auth(token)
    detail = client.get(f"/api/jobs/{job.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert "重新选择原文件" in detail.json()["error"]
    assert "Errno" not in detail.json()["error"]
    listed = client.get("/api/jobs", headers=headers)
    assert listed.status_code == 200, listed.text
    assert "重新选择原文件" in listed.json()[0]["error"]
