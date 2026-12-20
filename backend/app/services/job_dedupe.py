# -*- coding: utf-8 -*-
"""后台导入任务：在途去重 / 幂等键。

设计目标：刷新页面、多标签页、直接调 API、网络重试造成的重复导入，不再只靠前端按钮锁，
而是由数据库层原子去重：

- `dedupe_key = sha256(版本 + 操作人 + 任务类型 + 上传文件内容 SHA-256 + 规范化参数)`；
  文件名、上传临时路径、进程内对象等易变字段不参与，改名的同一份文件仍能命中。
- `jobs.dedupe_key` 上建**部分唯一索引**（`uq_jobs_inflight_dedupe`），谓词为
  `status IN ('pending','running','cancelling') AND dedupe_key IS NOT NULL`：
  同一键同时只允许一条在途任务；并发两个请求都插入时，数据库让其中一个拿到唯一冲突，
  API 捕获后回滚并返回已存在任务（`deduplicated=true`）。
- 任务进入 `done/error/cancelled` 后自动离开谓词，不再阻断合法的再次导入。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Job

# 在途状态：与迁移/模型部分唯一索引的谓词保持一致。
INFLIGHT_JOB_STATUSES = ("pending", "running", "cancelling")

_DEDUPE_VERSION = 1


def file_sha256(path: Path) -> str:
    """上传文件（已落临时盘的字节）内容摘要：相同内容改名/重复上传得到同一摘要。"""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_dedupe_key(job_type: str, operator: str | None, digest: str,
                     params: dict) -> str:
    """生成稳定的去重键。

    `params` 必须是**规范化后的业务参数**（不含 filename / data_file / operator /
    created_library 等派生或易变字段）：调用方负责把空映射归一为 None、布尔归一为 bool、
    数字位数归一为排序后的 list，并对键做排序，保证「同请求」稳定映射到同一键。
    """
    payload = {
        "v": _DEDUPE_VERSION,
        "type": job_type,
        "operator": (operator or "").strip(),
        "file_sha256": digest,
        "params": params,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def find_inflight_job(db: Session, dedupe_key: str) -> Job | None:
    """按键查当前在途任务（只读预查，减少并发前的重复副作用；最终以唯一索引为准）。"""
    stmt = (select(Job)
            .where(Job.dedupe_key == dedupe_key,
                   Job.status.in_(INFLIGHT_JOB_STATUSES))
            .order_by(Job.id)
            .limit(1))
    return db.execute(stmt).scalar_one_or_none()
