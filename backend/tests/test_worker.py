# -*- coding: utf-8 -*-
"""BE-06 独立 worker 进程：入队 → 执行 → 完成 / 取消 / 判死。

执行体用替身（patch 服务模块上的 runner 入口），覆盖 worker 的状态机：
认领、调度、终态写回、文件清理；取消信号与遗留任务判死单独用例验证。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.db import SessionLocal
from app.models import Job
from app.services.jobs import (JobCancelled, STATUS_CANCELLED, STATUS_DONE,
                               STATUS_ERROR, STATUS_PENDING, STATUS_RUNNING)
from app import worker


def _enqueue(db, job_type: str, *, payload: bytes = b"fake-payload",
             params: dict | None = None) -> Job:
    name = f"job-{worker.WORKER_ID}-{len(db.query(Job).all())}.bin"
    (worker.job_data_dir() / name).write_bytes(payload)
    job = Job(type=job_type, status=STATUS_PENDING,
              params={**(params or {}), "data_file": name})
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _patch_runner(monkeypatch: pytest.MonkeyPatch, *, cancel: bool = False) -> None:
    from app.services import batch

    def fake_run(job_id: int, data: bytes, **_kwargs) -> None:
        session = SessionLocal()
        try:
            if cancel:
                from app.services.jobs import ensure_not_cancelled
                ensure_not_cancelled(session, job_id)
            job = session.get(Job, job_id)
            job.status = STATUS_DONE
            job.progress = 100
            job.message = "完成（替身执行）"
            session.commit()
        finally:
            session.close()

    monkeypatch.setattr(batch, "run_iso_import_job", fake_run)


def test_enqueue_worker_runs_and_completes(db, monkeypatch):
    """入队后 worker 认领执行，终态 done，上传文件清理。"""
    _patch_runner(monkeypatch)
    job = _enqueue(db, "import-iso")

    result = worker.run_once(db)

    assert result is not None and result.id == job.id
    db.refresh(job)
    assert job.status == STATUS_DONE
    assert job.progress == 100
    payload = worker.job_data_dir() / (job.params or {}).get("data_file", "")
    assert not payload.exists(), "执行完成后上传文件应清理"


def test_cancel_running_job_is_finalized(db, monkeypatch):
    """执行中收到取消信号：执行体把任务收尾为 cancelled，worker 不再重试。"""
    job = _enqueue(db, "import-iso")
    claimed = worker.claim_next(db)
    assert claimed is not None and claimed.id == job.id
    # 前台请求取消：running → cancelling
    db.query(Job).filter(Job.id == job.id).update({"status": "cancelling"})
    db.commit()

    def fake_run(job_id: int, data: bytes, **_kwargs) -> None:
        session = SessionLocal()
        try:
            from app.services.jobs import ensure_not_cancelled
            ensure_not_cancelled(session, job_id)
        except JobCancelled:
            job_row = session.get(Job, job_id)
            job_row.status = STATUS_CANCELLED
            job_row.message = "已停止（替身执行）"
            session.commit()
            raise
        finally:
            session.close()

    from app.services import batch
    monkeypatch.setattr(batch, "run_iso_import_job", fake_run)

    with pytest.raises(JobCancelled):
        worker.run_job(db, claimed)
    db.refresh(job)
    assert job.status == STATUS_CANCELLED


def test_orphan_running_job_is_marked_error(db):
    """重启后遗留的 running 任务：租约过期 → 判死，清空认领标记。"""
    stale = datetime.now(timezone.utc) - timedelta(seconds=9999)
    job = Job(type="import-iso", status=STATUS_RUNNING,
              locked_by="dead-worker:9999", locked_at=stale, params={})
    db.add(job)
    db.commit()
    db.refresh(job)

    n = worker.recover_orphan_jobs(db, lease_timeout=300)
    assert n == 1
    db.refresh(job)
    assert job.status == STATUS_ERROR
    assert job.locked_by is None
    assert job.locked_at is None
    assert "判死" in (job.error or "")


def test_fresh_running_job_not_reaped(db):
    """心跳新鲜的 running 任务不被判死。"""
    job = Job(type="import-iso", status=STATUS_RUNNING,
              locked_by=worker.WORKER_ID, locked_at=datetime.now(timezone.utc),
              params={})
    db.add(job)
    db.commit()

    assert worker.recover_orphan_jobs(db, lease_timeout=300) == 0
    db.refresh(job)
    assert job.status == STATUS_RUNNING


def test_api_and_worker_use_same_default_job_data_dir():
    """API 与独立 worker 必须读写同一个默认任务数据目录（曾因差一层 app/ 导致任务找不到文件）。"""
    from app.api import jobs
    assert jobs._job_data_dir().resolve() == worker.job_data_dir().resolve()


def test_worker_missing_payload_returns_friendly_chinese_error(db, monkeypatch):
    """任务文件缺失时，落库错误应为可读中文而不是 [Errno 2] 原文。"""
    job = Job(type="import-iso", status=STATUS_PENDING,
              params={"data_file": "definitely-missing.bin"})
    db.add(job)
    db.commit()
    db.refresh(job)

    worker.run_once(db)
    db.refresh(job)
    assert job.status == STATUS_ERROR
    assert "Errno" not in (job.error or "")
    assert "重新选择原文件" in (job.error or "")


def test_worker_disabled_env_exits_without_touching_db(monkeypatch):
    """JIANJI_WORKER_ENABLED=0：进程直接退出，不连库认领。"""
    monkeypatch.setenv("JIANJI_WORKER_ENABLED", "0")
    assert worker.main() == 0
