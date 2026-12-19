# -*- coding: utf-8 -*-
"""后台任务协作：状态查询与取消信号。

后台任务跑在 FastAPI BackgroundTasks（同进程另一个请求上下文）里，用户点「停止」时
走 `POST /jobs/{id}/cancel` 把状态改成 `cancelling`（排队中的直接 `cancelled`）。
任务循环只在自己提交检查点/进度点时查一次状态列，看到 `cancelling/cancelled`
就抛 `JobCancelled`，由任务函数把已提交的部分记进 result 并把状态落到 `cancelled`。

为什么用状态列而不是进程内 Event：任务与请求不共享对象，且重启后遗留状态仍需在
数据库里可判定（见 `batch.recover_interrupted_jobs`）。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Job

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_CANCELLING = "cancelling"
STATUS_CANCELLED = "cancelled"
STATUS_DONE = "done"
STATUS_ERROR = "error"

ACTIVE_STATUSES = (STATUS_PENDING, STATUS_RUNNING)
STOPPING_STATUSES = (STATUS_CANCELLING, STATUS_CANCELLED)


class JobCancelled(Exception):
    """任务执行体收到停止请求（在检查点抛出，交给任务函数收尾为 cancelled）。"""


def job_status(db: Session, job_id: int) -> str | None:
    """直接读 jobs.status 列（绕过 identity map 里缓存的旧对象状态）。

    后台任务自己手里的 `job` ORM 对象一直停在 running，不会看到另一个会话写入的
    cancelling —— 所以取消判断必须用一条只取 status 列的 SELECT。
    """
    return db.execute(select(Job.status).where(Job.id == job_id)).scalar_one_or_none()


def cancel_requested(db: Session, job_id: int) -> bool:
    return job_status(db, job_id) in STOPPING_STATUSES


def ensure_not_cancelled(db: Session, job_id: int) -> None:
    if cancel_requested(db, job_id):
        raise JobCancelled("任务已请求停止")