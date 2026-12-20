# -*- coding: utf-8 -*-
"""操作日志可靠投递：事务发件箱（Transactional Outbox）+ 幂等投递。

## 解决什么问题

旧实现：业务事务提交后，中间件另开一个会话把 contextvar 里收集到的记录变更写进
`record_logs`。两个缺口：

1. **会丢**：进程在「业务提交成功」与「日志写入」之间崩溃、或日志写入时数据库抖动，
   业务已经生效但日志没了——而操作日志的价值恰恰在「查得出来」；
2. **覆盖窄**：只记 `RecordORM` 的增删改，借还、读者变更、权限修改、系统设置、
   数据导入等写操作在操作日志里看不见（只有 agent 请求进审计表）。

## 现在的做法

- 请求的**业务事务**（`get_db` 标记的 Session）在 `before_commit` 时，把收集到的
  记录级条目 + 一条接口级审计条目写成 `oplog_outbox` 行，**随业务一起提交**；
  业务回滚则 outbox 行一起回滚。业务成功则事件必在 outbox（不会丢）。
- 投递：`process_outbox()` 用 `FOR UPDATE SKIP LOCKED` 认领 pending 行，按
  `event_id` 唯一键 `ON CONFLICT DO NOTHING` 幂等写入 `record_logs` /
  `operation_audit_logs`，成功后标记 done。
- 失败重试：逐行 SAVEPOINT 隔离；失败行 attempts+1、记录 last_error 并指数退避，
  超过 `MAX_ATTEMPTS` 标 failed；重复消费不会产生重复日志。
- 谁调用：请求结束时的快路径（`main._flush_oplog` → `drain()`，没有独立 worker
  也能立刻看到日志）+ 独立 worker 进程（`worker.py` 每轮调用 `process_batch`），
  双保险。done 行按保留天数 / 条数清理。
"""
from __future__ import annotations

import logging
import os
import socket
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..core import oplog
from ..models import (OUTBOX_DONE, OUTBOX_FAILED, OUTBOX_PENDING, OperationAuditLog,
                      OplogOutbox, RecordLog)

log = logging.getLogger(__name__)

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
#: 不产生接口级操作审计的路径（认证流程本身另有登录审计 / 无需审计）。
#: 注意 `/api/auth/setup` **纳入**审计：初始化管理员是高敏感动作，必须留痕。
EXCLUDED_AUDIT_PATHS = frozenset({
    "/api/health", "/api/config", "/api/auth/status", "/api/auth/login",
    "/api/auth/logout", "/api/auth/modules", "/api/auth/register",
})
MAX_ATTEMPTS = 5
OUTBOX_KEEP_DAYS = 7
OUTBOX_KEEP_DONE = 2000
STALE_LOCK_SECONDS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _clip(value, limit: int) -> str | None:
    """按列宽截断字符串；None / 空串归一为 None。"""
    if value is None:
        return None
    text = str(value)[:limit]
    return text or None


def _parse_dt(raw) -> datetime | None:
    if not raw:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def derive_target(path: str | None) -> tuple[str | None, str | None]:
    """从路径尽力推导目标类型 / ID：`/api/records/12` → ("records", "12")。"""
    if not path:
        return None, None
    parts = [p for p in path.split("?")[0].strip("/").split("/") if p]
    if parts and parts[0] == "api":
        parts = parts[1:]
    target_type = parts[0] if parts else None
    target_id = None
    for seg in reversed(parts[1:]):
        if seg.isdigit():
            target_id = seg
            break
    return target_type, target_id


# ---------------------------------------------------------------------------
#  入队（在业务 Session 的 before_commit 钩子里调用，随业务事务提交）
# ---------------------------------------------------------------------------

def enqueue_for_commit(session: Session) -> int:
    """把当前请求收集到的变更写入 outbox（**同一事务**）。返回入队行数。

    仅对 `db.get_db()` 标记为业务会话的 Session 生效（`session.info["oplog_business"]`）：
    中间件 / 审计 / worker 自己开的短会话不会误触发。
    """
    if not session.info.get("oplog_business"):
        return 0
    st = oplog.state()
    if st is None:
        return 0
    meta = dict(st.meta)
    entries = oplog.consume_entries()
    now = _now()
    operator = (meta.get("operator") or None)
    common = {
        "request_id": meta.get("request_id"),
        "user_id": meta.get("user_id"),
        "username": meta.get("username"),
        "role_name": meta.get("role_name"),
        "module": meta.get("module"),
        "method": meta.get("method"),
        "path": meta.get("path"),
    }
    rows: list[OplogOutbox] = []
    for e in entries:
        payload = {
            "action": e.action,
            "operator": _clip(operator, 64),
            "library_id": e.library_id,
            "record_id": e.record_id,
            "title": (e.title or "")[:512],
            "barcode": (e.barcode or "")[:64],
            # copies 如实保留 0：册数被改写成 1 会让批量汇总册数虚高。
            "copies": max(int(e.copies) if e.copies is not None else 0, 0),
            # note_of 用 changes 拼中文说明；changes 是 set，落 payload 时已完成拼接
            "note": oplog.note_of(e) or None,
            # 结果由 meta 显式带入；入队阶段不无条件盖 "ok"（投递侧兜底默认 ok）。
            "result": meta.get("result") or None,
            "created_at": _iso(now),
            **{k: v for k, v in common.items() if v is not None},
        }
        rows.append(OplogOutbox(event_id=e.event_id, kind="record", payload=payload,
                                status=OUTBOX_PENDING, attempts=0, created_at=now))

    method = (meta.get("method") or "").upper()
    path = meta.get("path") or ""
    if (not st.api_audit_emitted and method in MUTATING_METHODS
            and path.startswith("/api") and path not in EXCLUDED_AUDIT_PATHS):
        st.api_audit_emitted = True
        target_type = meta.get("target_type")
        target_id = meta.get("target_id")
        if not target_type and not target_id:
            target_type, target_id = derive_target(path)
        summary = (meta.get("summary") or f"{method} {path}")[:256]
        audit_payload = {
            "action": _clip(method, 16),
            "method": _clip(method, 8),
            "path": _clip(path, 256),
            "module": _clip(meta.get("module"), 32),
            "operator": _clip(operator, 64),
            "user_id": meta.get("user_id"),
            "username": _clip(meta.get("username"), 64),
            "role_name": _clip(meta.get("role_name"), 64),
            "request_id": _clip(meta.get("request_id"), 64),
            "target_type": _clip(target_type, 32),
            "target_id": _clip(target_id, 64),
            "summary": summary,
            "result": meta.get("result") or None,
            "detail": meta.get("detail") or None,
            "created_at": _iso(now),
        }
        rows.append(OplogOutbox(event_id=uuid.uuid4().hex, kind="audit",
                                payload=audit_payload, status=OUTBOX_PENDING,
                                attempts=0, created_at=now))

    if not rows:
        return 0
    # SAVEPOINT 包裹：outbox 插入失败只回滚本存盘点，不污染业务事务。
    try:
        with session.begin_nested():
            for row in rows:
                session.add(row)
    except Exception:          # noqa: BLE001 - 日志是旁路，失败不阻断业务
        log.warning("[oplog-outbox] outbox 入队失败（业务事务不受影响）", exc_info=True)
        return 0
    return len(rows)


# ---------------------------------------------------------------------------
#  投递
# ---------------------------------------------------------------------------

def _deliver_record(db: Session, row: OplogOutbox) -> None:
    p = row.payload or {}
    values = {
        "event_id": row.event_id,
        "action": str(p.get("action") or "update")[:16],
        "operator": _clip(p.get("operator"), 64),
        "library_id": p.get("library_id"),
        "record_id": p.get("record_id"),
        "title": (p.get("title") or "")[:512],
        "barcode": (p.get("barcode") or "")[:64],
        # copies 如实保留 0，不再兜底成 1。
        "copies": max(int(p.get("copies")) if p.get("copies") is not None else 0, 0),
        "note": _clip(p.get("note"), 256),
        "created_at": _parse_dt(p.get("created_at")) or _now(),
        "request_id": _clip(p.get("request_id"), 64),
        "user_id": p.get("user_id"),
        "username": _clip(p.get("username"), 64),
        "role_name": _clip(p.get("role_name"), 64),
        "module": _clip(p.get("module"), 32),
        "method": _clip(p.get("method"), 8),
        "path": _clip(p.get("path"), 256),
        "result": _clip(p.get("result") or "ok", 16),
    }
    stmt = (pg_insert(RecordLog).values(**values)
            .on_conflict_do_nothing(index_elements=["event_id"]))
    db.execute(stmt)


def _deliver_audit(db: Session, row: OplogOutbox) -> None:
    p = row.payload or {}
    values = {
        "event_id": row.event_id,
        "request_id": _clip(p.get("request_id"), 64),
        "user_id": p.get("user_id"),
        "username": _clip(p.get("username"), 64),
        "operator": _clip(p.get("operator"), 64),
        "role_name": _clip(p.get("role_name"), 64),
        "module": _clip(p.get("module"), 32),
        "action": str(p.get("action") or p.get("method") or "POST")[:16],
        "method": _clip(p.get("method"), 8),
        "path": _clip(p.get("path"), 256),
        "target_type": _clip(p.get("target_type"), 32),
        "target_id": _clip(p.get("target_id"), 64),
        "summary": _clip(p.get("summary"), 256),
        "result": _clip(p.get("result") or "ok", 16),
        "detail": p.get("detail"),
        "created_at": _parse_dt(p.get("created_at")) or _now(),
    }
    stmt = (pg_insert(OperationAuditLog).values(**values)
            .on_conflict_do_nothing(index_elements=["event_id"]))
    db.execute(stmt)


def _prune_record_logs(db: Session) -> None:
    from .record_logs import LOG_KEEP
    try:
        db.execute(
            RecordLog.__table__.delete().where(
                RecordLog.id <= select(RecordLog.id)
                .order_by(RecordLog.id.desc())
                .offset(LOG_KEEP).limit(1).scalar_subquery()
            )
        )
    except Exception:          # 裁剪失败不影响投递
        log.debug("[oplog-outbox] 裁剪 record_logs 失败", exc_info=True)


OP_AUDIT_KEEP = 50000


def _prune_operation_audit(db: Session) -> None:
    try:
        db.execute(
            OperationAuditLog.__table__.delete().where(
                OperationAuditLog.id <= select(OperationAuditLog.id)
                .order_by(OperationAuditLog.id.desc())
                .offset(OP_AUDIT_KEEP).limit(1).scalar_subquery()
            )
        )
    except Exception:
        log.debug("[oplog-outbox] 裁剪 operation_audit_logs 失败", exc_info=True)


def _mark_failed(db: Session, row_id: int, attempts_before: int, error: str,
                 now: datetime) -> None:
    """记录一次投递失败：attempts+1、last_error、退避 / 终态 failed。"""
    attempts = attempts_before + 1
    status = OUTBOX_FAILED if attempts >= MAX_ATTEMPTS else OUTBOX_PENDING
    delay = min(2 ** attempts, 300)
    db.execute(
        update(OplogOutbox).where(OplogOutbox.id == row_id).values(
            attempts=attempts,
            status=status,
            last_error=error[:500],
            next_attempt_at=None if status == OUTBOX_FAILED else now + timedelta(seconds=delay),
            locked_by=None,
            locked_at=None,
        )
    )


def process_outbox(db: Session, *, batch_size: int = 50, worker_id: str | None = None,
                   now: datetime | None = None) -> dict:
    """投递一批 pending 事件。返回 `{"processed", "failed"}`。

    幂等：同一 `event_id` 重复投递由唯一索引 + ON CONFLICT DO NOTHING 去重；
    并发：`FOR UPDATE SKIP LOCKED` 让多 worker 不重复认领同一行；
    重试：单行 SAVEPOINT 隔离失败，不影响同批其它行。

    投递过程中临时摘掉 `oplog_business` 标记：投递自己的 commit / savepoint
    不能再触发入队（否则业务会话复用时会把已投递事件重新入队）。
    """
    was_business = db.info.pop("oplog_business", None)
    try:
        return _process_outbox(db, batch_size=batch_size, worker_id=worker_id, now=now)
    finally:
        if was_business is not None:
            db.info["oplog_business"] = was_business


def _process_outbox(db: Session, *, batch_size: int = 50, worker_id: str | None = None,
                    now: datetime | None = None) -> dict:
    now = now or _now()
    worker_id = worker_id or WORKER_ID
    stmt = (select(OplogOutbox)
            .where(OplogOutbox.status == OUTBOX_PENDING)
            .where(or_(OplogOutbox.next_attempt_at.is_(None),
                       OplogOutbox.next_attempt_at <= now))
            .order_by(OplogOutbox.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True))
    try:
        rows = db.execute(stmt).scalars().all()
    except Exception as exc:
        db.rollback()
        log.warning("[oplog-outbox] 查询待投递事件失败：%s", exc)
        return {"processed": 0, "failed": 0}
    if not rows:
        db.rollback()            # 释放事务，不占连接
        return {"processed": 0, "failed": 0}

    processed = 0
    failed = 0
    plans: list[tuple[int, int, str]] = []
    # 回滚前预取 (id, attempts, event_id)：整批回滚后不能再读 ORM 行属性。
    prefetched = [(r.id, int(r.attempts or 0), r.event_id) for r in rows]
    try:
        # 先锁定行；逐行强制当前事务识别这把锁
        db.execute(update(OplogOutbox)
                   .where(OplogOutbox.id.in_([r.id for r in rows]))
                   .values(locked_by=worker_id, locked_at=now))
        for row, (row_id, attempts_before, event_id) in zip(rows, prefetched):
            try:
                with db.begin_nested():
                    if row.kind == "record":
                        _deliver_record(db, row)
                    elif row.kind == "audit":
                        _deliver_audit(db, row)
                    else:
                        raise ValueError(f"未知事件类型：{row.kind}")
                    row.status = OUTBOX_DONE
                    row.attempts = attempts_before + 1
                    row.processed_at = now
                    row.last_error = None
                    row.next_attempt_at = None
                    row.locked_by = worker_id
                    row.locked_at = now
                    db.flush()
                processed += 1
            except Exception as exc:      # noqa: BLE001 - 单行失败不影响同批
                failed += 1
                log.warning("[oplog-outbox] 投递失败 id=%s event=%s：%s",
                            row_id, event_id, exc)
                plans.append((row_id, attempts_before, str(exc)))
        # 裁剪每批只做一次：逐行投递时裁剪会把一张表反复 DELETE（裁剪风暴）。
        _prune_record_logs(db)
        _prune_operation_audit(db)
        db.commit()
    except Exception as exc:              # noqa: BLE001 - 整批失败（连接断开等）
        db.rollback()
        log.warning("[oplog-outbox] 批量投递异常，整批回滚待重试：%s", exc)
        # 整批都算失败：用新的短事务记录 attempts（值取自回滚前预取）。
        try:
            for row_id, attempts_before, _ in prefetched:
                _mark_failed(db, row_id, attempts_before, str(exc), now)
            db.commit()
        except Exception:
            db.rollback()
        return {"processed": 0, "failed": len(rows)}

    if plans:
        try:
            for row_id, attempts_before, error in plans:
                _mark_failed(db, row_id, attempts_before, error, now)
            db.commit()
        except Exception:
            db.rollback()
            log.warning("[oplog-outbox] 写失败重试状态异常", exc_info=True)
    return {"processed": processed, "failed": failed}


def drain(db: Session, *, limit: int = 50) -> dict:
    """请求结束时的快路径：尽量立即投递，让界面马上能看到日志（失败留给 worker）。"""
    return process_outbox(db, batch_size=limit)


def process_batch(batch_size: int = 100) -> dict:
    """独立 worker 用：自建/复用会话投递一批并清理过期 done 行。"""
    from ..db import SessionLocal

    db = SessionLocal()
    try:
        result = process_outbox(db, batch_size=batch_size)
        if result["processed"] or result["failed"]:
            cleanup_outbox(db)
        return result
    finally:
        db.close()


def cleanup_outbox(db: Session, *, keep_days: int = OUTBOX_KEEP_DAYS,
                   keep_done: int = OUTBOX_KEEP_DONE, now: datetime | None = None) -> int:
    """清理已完成的 outbox 行（按天数 + 条数上限）。failed 行保留供排查。"""
    now = now or _now()
    cutoff = now - timedelta(days=keep_days)
    deleted = 0
    try:
        res = db.execute(delete(OplogOutbox).where(
            OplogOutbox.status == OUTBOX_DONE, OplogOutbox.created_at < cutoff))
        deleted += res.rowcount or 0
        # 再按条数截断：只留最近 keep_done 条 done
        res = db.execute(
            delete(OplogOutbox).where(
                OplogOutbox.id <= select(OplogOutbox.id)
                .where(OplogOutbox.status == OUTBOX_DONE)
                .order_by(OplogOutbox.id.desc())
                .offset(keep_done).limit(1).scalar_subquery()
            ).where(OplogOutbox.status == OUTBOX_DONE)
        )
        deleted += res.rowcount or 0
        db.commit()
    except Exception:
        db.rollback()
        log.debug("[oplog-outbox] 清理完成事件失败", exc_info=True)
    return deleted


def outbox_stats(db: Session) -> dict:
    """outbox 状态统计（诊断页 / 运维排障用）。"""
    rows = db.execute(
        select(OplogOutbox.status, func.count()).group_by(OplogOutbox.status)).all()
    return {status: int(count) for status, count in rows}


# ---------------------------------------------------------------------------
#  查询：接口级操作审计 / 失败事件
# ---------------------------------------------------------------------------

def list_audit(db: Session, *, limit: int = 100, offset: int = 0,
               module: str | None = None, operator: str | None = None,
               q: str | None = None, only_failed: bool = False) -> tuple[list[dict], int]:
    from ..db import like_escape

    cond = []
    if (module or "").strip():
        cond.append(OperationAuditLog.module == module.strip())
    if (operator or "").strip():
        cond.append(OperationAuditLog.operator.ilike(
            f"%{like_escape(operator.strip())}%", escape="\\"))
    if (q or "").strip():
        pat = f"%{like_escape(q.strip())}%"
        cond.append(OperationAuditLog.path.ilike(pat, escape="\\")
                    | OperationAuditLog.summary.ilike(pat, escape="\\"))
    if only_failed:
        cond.append(OperationAuditLog.result != "ok")
    base = select(OperationAuditLog).where(*cond) if cond else select(OperationAuditLog)
    inner = select(OperationAuditLog.id).where(*cond) if cond else select(OperationAuditLog.id)
    total = db.execute(select(func.count()).select_from(inner.subquery())).scalar() or 0
    rows = db.execute(base.order_by(OperationAuditLog.id.desc())
                      .limit(limit).offset(offset)).scalars().all()
    return [audit_public(r) for r in rows], int(total)


def audit_public(row: OperationAuditLog) -> dict:
    created = row.created_at
    return {
        "id": row.id,
        "request_id": row.request_id,
        "user_id": row.user_id,
        "username": row.username,
        "operator": row.operator or "(未署名)",
        "role_name": row.role_name,
        "module": row.module,
        "action": row.action,
        "method": row.method,
        "path": row.path,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "summary": row.summary or "",
        "result": row.result or "ok",
        "detail": row.detail,
        "created_at": created,
    }


def list_failed(db: Session, *, limit: int = 100) -> list[dict]:
    rows = db.execute(select(OplogOutbox).where(OplogOutbox.status == OUTBOX_FAILED)
                      .order_by(OplogOutbox.id.desc()).limit(limit)).scalars().all()
    return [{
        "id": r.id, "event_id": r.event_id, "kind": r.kind, "attempts": r.attempts,
        "last_error": r.last_error, "created_at": r.created_at,
        "payload": r.payload,
    } for r in rows]


__all__ = [
    "MAX_ATTEMPTS", "OUTBOX_KEEP_DAYS", "OUTBOX_KEEP_DONE", "audit_public",
    "cleanup_outbox", "derive_target", "drain", "enqueue_for_commit", "list_audit",
    "list_failed", "outbox_stats", "process_batch", "process_outbox",
]