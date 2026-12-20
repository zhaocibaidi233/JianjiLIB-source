# -*- coding: utf-8 -*-
"""独立后台任务 worker 进程（BE-06）。

## 启动约定（与 launcher / 运维交付线）

- launcher 在拉起后端后，若环境变量 ``JIANJI_WORKER_ENABLED`` 未置为 ``0``，随后端
  拉起 ``python -m app.worker``（工作目录 backend，继承相同环境变量，含
  ``JIANJI_DATABASE_URL``）；停止后端时一并停止 worker。
- worker 与前台进程**不共享线程池 / 连接池**：各自建自己的 SQLAlchemy 引擎。
- 前台只负责查进度与取消；任务执行体在 worker 里跑。

## 环境变量

- ``JIANJI_WORKER_ENABLED=0``：不启动（进程直接退出 0）；
- ``JIANJI_WORKER_POLL_INTERVAL``：轮询间隔秒数，默认 1.5；
- ``JIANJI_WORKER_LEASE_TIMEOUT``：租约超时（秒），默认 300；超过该时长未心跳的
  running 任务判死；
- ``JIANJI_JOB_DATA_DIR``：任务上传文件落盘目录，默认 ``backend/.job-data``。

## 优雅退出

SIGTERM / CTRL_BREAK / KeyboardInterrupt → 停止认领新任务；已在跑的任务由执行体在
检查点收到取消信号后收尾，进程随后退出。
"""
from __future__ import annotations

import logging
import os
import signal
import socket
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .core.error_text import friendly_error
from .db import SessionLocal, engine
from .models import Job
from .services.jobs import (STATUS_ERROR, STATUS_PENDING, STATUS_RUNNING,
                            JobCancelled)

log = logging.getLogger(__name__)

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"

POLL_INTERVAL = float(os.environ.get("JIANJI_WORKER_POLL_INTERVAL", "1.5"))
LEASE_TIMEOUT = float(os.environ.get("JIANJI_WORKER_LEASE_TIMEOUT", "300"))

_DATA_DIR = Path(os.environ.get("JIANJI_JOB_DATA_DIR",
                                str(Path(__file__).resolve().parent.parent / ".job-data")))

_stop_requested = False


def _request_stop(_signum=None, _frame=None) -> None:
    global _stop_requested
    _stop_requested = True
    log.info("[worker] 收到停止信号，停止认领新任务")


def job_data_dir() -> Path:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    return _DATA_DIR


def recover_orphan_jobs(db: Session, lease_timeout: float = LEASE_TIMEOUT) -> int:
    """把租约过期的 running 任务判死。

    worker 进程被强杀 / 机器重启后，状态行会永远停在 running；新 worker 启动时按
    ``locked_at`` 超时统一标记为 error。历史遗留的 ``locked_at`` 为空的 running 行
    一并判死（旧的进程内任务模式没有租约字段）。返回被标记的任务数。
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=lease_timeout)
    orphans = (db.query(Job)
               .filter(Job.status == STATUS_RUNNING)
               .filter((Job.locked_at.is_(None)) | (Job.locked_at < cutoff))
               .all())
    for job in orphans:
        job.status = STATUS_ERROR
        job.error = "worker 中断，任务判死（结果未知，请核对数据后重试）"
        job.locked_by = None
        job.locked_at = None
    if orphans:
        db.commit()
    return len(orphans)


def claim_next(db: Session) -> Job | None:
    """认领一条 pending 任务（行级锁 + SKIP LOCKED，多 worker 不重复领）。"""
    stmt = (select(Job)
            .where(Job.status == STATUS_PENDING)
            .order_by(Job.id)
            .limit(1)
            .with_for_update(skip_locked=True))
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        return None
    job.status = STATUS_RUNNING
    job.locked_by = WORKER_ID
    job.locked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return job


def _resolve_payload_path(data_file: str) -> Path:
    """解析任务文件路径并防目录穿越：只允许落在任务数据目录内。"""
    if not data_file:
        raise FileNotFoundError("任务缺少上传文件路径")
    path = Path(data_file)
    if not path.is_absolute():
        path = job_data_dir() / path
    base = job_data_dir().resolve()
    resolved = path.resolve()
    if resolved != base and base not in resolved.parents:
        raise ValueError("非法任务文件路径（越出任务数据目录）")
    return resolved


def _read_payload(job: Job) -> bytes:
    """从落盘文件读任务上传字节；文件缺失/损坏按任务失败处理。"""
    path = _resolve_payload_path((job.params or {}).get("data_file") or "")
    return path.read_bytes()


def _cleanup_payload(job: Job) -> None:
    data_file = (job.params or {}).get("data_file")
    if not data_file:
        return
    try:
        _resolve_payload_path(data_file).unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        log.warning("[worker] 清理任务文件失败：%s", exc)


def run_job(db: Session, job: Job) -> None:
    """执行一条任务；执行体自身负责把终态写回 jobs 表。"""
    from .services.batch import run_iso_import_job
    from .services.batch_cataloging import run_batch_cataloging_job
    from .services.delivery_job import run_delivery_import_job

    params = job.params or {}
    data = _read_payload(job)
    try:
        if job.type == "import-iso":
            run_iso_import_job(
                job.id, data,
                source=params.get("source", "iso-upload"),
                library_id=params.get("library_id"),
                target=params.get("target", "records"),
                barcode_start=params.get("barcode_start"),
                force=bool(params.get("force", False)),
                mapping=params.get("mapping"),
                operator=params.get("operator"),
                created_library=bool(params.get("created_library", False)),
                resume_from=int(params.get("resume_from", 0) or 0))
        elif job.type == "batch-cataloging":
            run_batch_cataloging_job(job.id, data,
                                     use_remote=bool(params.get("use_remote", True)))
        elif job.type == "import-delivery-excel":
            run_delivery_import_job(
                job.id, data,
                target=params.get("target", "resource"),
                library_id=params.get("library_id"),
                force=bool(params.get("force", False)),
                sheet=params.get("sheet"),
                header_row=params.get("header_row"),
                mapping=params.get("mapping"),
                operator=params.get("operator"),
                created_library=bool(params.get("created_library", False)))
        else:
            raise ValueError(f"未知任务类型：{job.type}")
    finally:
        _cleanup_payload(job)


def run_once(db: Session) -> Job | None:
    """判死遗留任务 → 补投递操作日志发件箱 → 认领并执行一条。供定时循环与测试调用。"""
    recover_orphan_jobs(db)
    _process_oplog_outbox(db)
    job = claim_next(db)
    if job is None:
        return None
    try:
        run_job(db, job)
    except JobCancelled:
        pass
    except Exception as exc:  # noqa: BLE001 - 单任务异常不能打死 worker 循环
        log.error("[worker] 任务 %s 执行失败：%s", job.id, exc, exc_info=True)
        # 会话可能已处于失败事务状态：先 rollback 再读任务行写终态，避免二次抛错。
        db.rollback()
        job = db.get(Job, job.id)
        if job is not None and job.status == STATUS_RUNNING:
            job.status = STATUS_ERROR
            job.error = friendly_error(exc)
            db.commit()
    return job


def _process_oplog_outbox(db: Session) -> None:
    """每轮顺带投递一批 pending 的操作日志 outbox 事件（失败不影响任务循环）。"""
    try:
        from .services.oplog_outbox import process_outbox
        result = process_outbox(db, batch_size=100)
        if result["failed"]:
            log.warning("[worker] 操作日志投递失败 %d 条（将按退避重试）", result["failed"])
    except Exception as exc:      # noqa: BLE001 - outbox 失败不能拖垮任务循环
        log.warning("[worker] 投递操作日志 outbox 异常：%s", exc)


def main() -> int:
    if os.environ.get("JIANJI_WORKER_ENABLED", "1").strip() in {"0", "false", "no", "off"}:
        log.info("[worker] JIANJI_WORKER_ENABLED=0，跳过启动")
        return 0

    signal.signal(signal.SIGTERM, _request_stop)
    if hasattr(signal, "SIGBREAK"):      # Windows CTRL_BREAK
        signal.signal(signal.SIGBREAK, _request_stop)

    log.info("[worker] 启动 worker=%s 轮询间隔=%.1fs 租约超时=%.0fs",
             WORKER_ID, POLL_INTERVAL, LEASE_TIMEOUT)
    session = SessionLocal()
    try:
        while not _stop_requested:
            run_once(session)
            # 分段 sleep，收到信号能尽快退出
            for _ in range(max(1, int(POLL_INTERVAL / 0.1))):
                if _stop_requested:
                    break
                time.sleep(0.1)
    except KeyboardInterrupt:
        log.info("[worker] 键盘中断，退出")
    finally:
        session.close()
        engine.dispose()
        log.info("[worker] 已退出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
