# -*- coding: utf-8 -*-
"""操作日志可靠性（事务发件箱）测试：原子性、幂等、重试、审计覆盖。"""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import oplog
from app.db import SessionLocal
from app.models import (OUTBOX_DONE, OUTBOX_FAILED, OUTBOX_PENDING, OperationAuditLog,
                        OplogOutbox, RecordLog)
from app.services import oplog_outbox as svc
from conftest import make_library, make_record


def _business_session():
    db = SessionLocal()
    db.info["oplog_business"] = True
    return db


@pytest.fixture(autouse=True)
def _reset_oplog_state():
    yield
    oplog.discard()


def _begin(meta: dict | None = None):
    oplog.begin()
    oplog.set_meta(**{
        "request_id": "req-test-1", "method": "POST", "path": "/api/records",
        "module": "records", "operator": "张三", "user_id": 7,
        "username": "zhangsan", "role_name": "editor",
        **(meta or {}),
    })


def test_commit_writes_outbox_atomically_then_delivers(db):
    lib = make_library(db)
    db.commit()
    session = _business_session()
    try:
        _begin()
        make_record(session, lib.id, title="发件箱测试书", barcode="OB0001")
        session.commit()
        # 业务提交后：outbox 有两条事件（记录级 + 接口级审计），目标日志表还没有（投递前）
        rows = session.execute(select(OplogOutbox).order_by(OplogOutbox.kind)).scalars().all()
        assert len(rows) == 2
        assert all(r.status == OUTBOX_PENDING for r in rows)
        by_kind = {r.kind: r for r in rows}
        row = by_kind["record"]
        assert "audit" in by_kind
        assert session.execute(select(func.count()).select_from(RecordLog)).scalar() == 0
        # 投递
        result = svc.process_outbox(session)
        assert result == {"processed": 2, "failed": 0}
        logs = session.execute(select(RecordLog)).scalars().all()
        assert len(logs) == 1
        log = logs[0]
        assert log.action == "create"
        assert log.title == "发件箱测试书"
        assert log.operator == "张三"
        assert log.request_id == "req-test-1"
        assert log.user_id == 7
        assert log.username == "zhangsan"
        assert log.role_name == "editor"
        assert log.module == "records"
        assert log.method == "POST"
        assert log.path == "/api/records"
        assert log.result == "ok"
        assert log.event_id == row.event_id
        session.refresh(row)
        assert row.status == OUTBOX_DONE
        # 接口级操作审计同时落库
        audits = session.execute(select(OperationAuditLog)).scalars().all()
        assert len(audits) == 1
        assert audits[0].method == "POST"
        assert audits[0].path == "/api/records"
        assert audits[0].module == "records"
        assert audits[0].operator == "张三"
    finally:
        session.close()


def test_rollback_discards_outbox_and_collected_entries(db):
    lib = make_library(db)
    db.commit()
    session = _business_session()
    try:
        _begin()
        make_record(session, lib.id, title="回滚书", barcode="OB0002")
        session.flush()
        assert len(oplog.peek()) == 1
        session.rollback()
        # 回滚后：outbox 无记录、收集器被清空、业务记录也没进库
        assert session.execute(select(func.count()).select_from(OplogOutbox)).scalar() == 0
        assert session.execute(select(func.count()).select_from(RecordLog)).scalar() == 0
        assert oplog.peek() == []
        assert session.execute(
            select(func.count()).select_from(RecordLog)).scalar() == 0
    finally:
        session.close()


def test_non_business_session_does_not_enqueue(db):
    """普通 Session（中间件短会话 / 后台任务 / 测试夹具）不该误触发 outbox。"""
    lib = make_library(db)
    db.commit()
    oplog.begin()
    oplog.set_meta(request_id="req-x", method="POST", path="/api/records")
    make_record(db, lib.id, title="非业务会话", barcode="OB0003")
    db.commit()
    assert db.execute(select(func.count()).select_from(OplogOutbox)).scalar() == 0
    oplog.discard()


def test_idempotent_delivery_does_not_duplicate(db):
    lib = make_library(db)
    lib_id = lib.id
    db.commit()
    session = _business_session()
    try:
        _begin(meta={"method": "GET", "path": "/api/records"})   # 读请求：不产生接口审计
        make_record(session, lib_id, title="幂等书", barcode="OB0004")
        session.commit()
        assert svc.process_outbox(session)["processed"] == 1
        # 人为把 done 行重置为 pending，模拟「已投递但标记未落盘」后的重复消费
        row = session.execute(select(OplogOutbox)).scalar_one()
        row.status = OUTBOX_PENDING
        row.processed_at = None
        session.commit()
        assert svc.process_outbox(session)["processed"] == 1
        assert session.execute(select(func.count()).select_from(RecordLog)).scalar() == 1
        assert session.execute(
            select(func.count()).select_from(OperationAuditLog)).scalar() == 0
    finally:
        session.close()


def test_delivery_failure_retries_then_succeeds(db, monkeypatch):
    lib = make_library(db)
    lib_id = lib.id
    db.commit()
    session = _business_session()
    try:
        _begin(meta={"method": "PUT", "path": "/api/records/1"})
        rec, _ = make_record(session, lib_id, title="重试书", barcode="OB0005")
        session.commit()

        real_deliver_record = svc._deliver_record

        def boom(db_session, row):
            raise RuntimeError("模拟日志表写入失败")

        monkeypatch.setattr(svc, "_deliver_record", boom)
        t0 = svc._now()
        result = svc.process_outbox(session, now=t0)
        # record 投递失败；同一批里的 audit 不受影响，正常投递
        assert result["processed"] == 1 and result["failed"] == 1
        rows = session.execute(select(OplogOutbox).order_by(OplogOutbox.id)).scalars().all()
        rec_row = next(r for r in rows if r.kind == "record")
        audit_row = next(r for r in rows if r.kind == "audit")
        assert rec_row.status == OUTBOX_PENDING and rec_row.attempts == 1
        assert "模拟日志表写入失败" in (rec_row.last_error or "")
        assert rec_row.next_attempt_at is not None and rec_row.next_attempt_at > t0
        assert audit_row.status == OUTBOX_DONE
        assert session.execute(select(func.count()).select_from(RecordLog)).scalar() == 0
        assert session.execute(
            select(func.count()).select_from(OperationAuditLog)).scalar() == 1
        # 退避期内不重复认领
        assert svc.process_outbox(session, now=t0 + timedelta(seconds=1))["processed"] == 0
        # 恢复投递能力，时间推进到退避之后 → 成功
        monkeypatch.setattr(svc, "_deliver_record", real_deliver_record)
        later = t0 + timedelta(seconds=60)
        result = svc.process_outbox(session, now=later)
        assert result == {"processed": 1, "failed": 0}
        logs = session.execute(select(RecordLog)).scalars().all()
        assert len(logs) == 1 and logs[0].action == "create"
        assert logs[0].event_id and logs[0].request_id == "req-test-1"
        assert logs[0].record_id == rec.id
        session.refresh(rec_row)
        assert rec_row.status == OUTBOX_DONE and rec_row.attempts == 2
    finally:
        session.close()


def test_max_attempts_marks_failed_and_can_be_requeued(db, monkeypatch):
    lib = make_library(db)
    lib_id = lib.id
    db.commit()
    session = _business_session()
    try:
        _begin(meta={"method": "GET", "path": "/api/records"})
        make_record(session, lib_id, title="终态书", barcode="OB0006")
        session.commit()

        def boom(db_session, row):
            raise RuntimeError("持续失败")

        monkeypatch.setattr(svc, "_deliver_record", boom)
        now = svc._now() + timedelta(seconds=1)
        for i in range(svc.MAX_ATTEMPTS):
            svc.process_outbox(session, now=now + timedelta(seconds=1000 * i))
        row = session.execute(select(OplogOutbox)).scalar_one()
        session.refresh(row)
        assert row.status == OUTBOX_FAILED
        assert row.attempts == svc.MAX_ATTEMPTS
        assert row.next_attempt_at is None
        failed = svc.list_failed(session)
        assert len(failed) == 1 and failed[0]["event_id"] == row.event_id
    finally:
        session.close()


def test_payload_contains_changes_note_for_update(db):
    lib = make_library(db)
    db.commit()
    session = _business_session()
    try:
        _begin(meta={"method": "PUT", "path": "/api/records/1"})
        rec, _ = make_record(session, lib.id, title="旧题名", barcode="OB0007")
        session.commit()
        svc.process_outbox(session)           # 清掉 create 事件
        session.execute(OplogOutbox.__table__.delete())
        session.commit()

        oplog.begin()
        oplog.set_meta(request_id="req-upd", method="PUT", path="/api/records/1",
                       operator="李四", module="records")
        rec = session.get(type(rec), rec.id)
        rec.fields = [{"tag": "200", "sf": [["a", "新题名"]]}]
        session.commit()
        row = session.execute(
            select(OplogOutbox).where(OplogOutbox.kind == "record")).scalar_one()
        assert row.payload["action"] == "update"
        assert "书目字段" in (row.payload["note"] or "")
    finally:
        session.close()


def test_http_request_creates_outbox_and_operation_audit(db):
    """走真实中间件 + get_db：一次写请求应自动产生接口级审计并投递。"""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services import auth as auth_svc

    lib = make_library(db, "发件箱HTTP测试库")
    user = auth_svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    db.commit()
    token = auth_svc.create_session(db, user)
    client = TestClient(create_app())
    headers = {"Authorization": f"Bearer {token}"}

    r = client.post("/api/records", headers=headers, json={
        "library_id": lib.id,
        "fields": [
            {"tag": "200", "sf": [["a", "HTTP发件箱测试"]]},
            {"tag": "690", "sf": [["a", "I247"]]},
        ],
        "barcodes": ["1234567"],
        "force": True,
    })
    assert r.status_code == 200, r.text
    record_id = r.json().get("id") or r.json().get("record", {}).get("id")

    db.expire_all()
    logs = db.execute(select(RecordLog)).scalars().all()
    assert len(logs) >= 1
    assert any(log.action == "create" and log.title == "HTTP发件箱测试" for log in logs)
    assert all(log.request_id for log in logs)
    assert all(log.user_id == user.id for log in logs)
    audits = db.execute(select(OperationAuditLog)).scalars().all()
    assert any(a.method == "POST" and a.path == "/api/records" and a.module == "records"
               and a.user_id == user.id for a in audits)
    # 用管理员接口能查到
    ra = client.get("/api/operation-audit", headers=headers)
    assert ra.status_code == 200
    assert ra.json()["total"] >= 1
    assert record_id is not None


def test_http_failed_request_leaves_no_outbox_or_audit(db):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services import auth as auth_svc

    lib = make_library(db, "失败不记账库")
    user = auth_svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    db.commit()
    token = auth_svc.create_session(db, user)
    client = TestClient(create_app())
    headers = {"Authorization": f"Bearer {token}"}
    r = client.post("/api/records", headers=headers, json={
        "library_id": lib.id, "fields": [], "barcodes": ["X1"], "force": True})
    assert r.status_code >= 400
    db.expire_all()
    assert db.execute(select(func.count()).select_from(OplogOutbox)).scalar() == 0
    assert db.execute(select(func.count()).select_from(RecordLog)).scalar() == 0
    assert db.execute(select(func.count()).select_from(OperationAuditLog)).scalar() == 0