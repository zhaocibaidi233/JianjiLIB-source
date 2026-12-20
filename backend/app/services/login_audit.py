# -*- coding: utf-8 -*-
"""登录审计：记录每一次登录尝试（成功 / 失败 / 被限速）。

- 只记必要标量：账号名、用户 id、成功与否、原因、来源 IP、User-Agent、请求 id；
  **绝不记口令**（含失败时用户输入的内容）。
- 独立短会话写库并吞掉异常：审计失败不能把正常登录变成 500，也不能让登录
  因为审计表的锁等待而变慢。
- 表会涨：保留最近 `LOGIN_KEEP` 条（5000）。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import LoginAuditLog

log = logging.getLogger(__name__)

LOGIN_KEEP = 5000


def _request_meta(request) -> tuple[str | None, str | None, str | None]:
    if request is None:
        return None, None, None
    ip = None
    try:
        if getattr(request, "client", None) is not None:
            ip = request.client.host
    except Exception:
        ip = None
    ua = None
    rid = None
    try:
        ua = (request.headers.get("user-agent") or "")[:256] or None
    except Exception:
        pass
    try:
        rid = getattr(request.state, "request_id", None)
    except Exception:
        pass
    return ip, ua, rid


def record(*, username: str | None = None, user_id: int | None = None,
           success: bool = False, reason: str | None = None, request=None) -> None:
    """写一行登录审计（独立短会话；失败吞掉并记 debug 日志）。"""
    from ..db import SessionLocal

    db = None
    try:
        ip, ua, rid = _request_meta(request)
        db = SessionLocal()
        db.add(LoginAuditLog(
            username=((username or "").strip()[:64] or None),
            user_id=user_id,
            success=bool(success),
            reason=((reason or "").strip()[:128] or None),
            ip=ip,
            user_agent=ua,
            request_id=rid,
            created_at=datetime.now(timezone.utc),
        ))
        db.commit()
        _prune(db)
    except Exception:
        if db is not None:
            try:
                db.rollback()
            except Exception:
                pass
        log.debug("[login-audit] 写登录审计失败", exc_info=True)
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def _prune(db: Session) -> None:
    try:
        db.execute(
            LoginAuditLog.__table__.delete().where(
                LoginAuditLog.id <= select(LoginAuditLog.id)
                .order_by(LoginAuditLog.id.desc())
                .offset(LOGIN_KEEP).limit(1).scalar_subquery()
            )
        )
        db.commit()
    except Exception:
        db.rollback()


def _public(row: LoginAuditLog) -> dict:
    created = row.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {
        "id": row.id,
        "username": row.username,
        "user_id": row.user_id,
        "success": bool(row.success),
        "reason": row.reason,
        "ip": row.ip,
        "user_agent": row.user_agent,
        "request_id": row.request_id,
        "created_at": created,
    }


def list_events(db: Session, *, limit: int = 100, offset: int = 0,
                username: str | None = None, only_failed: bool = False) -> dict:
    from ..db import like_escape

    cond = []
    if (username or "").strip():
        cond.append(LoginAuditLog.username.ilike(
            f"%{like_escape(username.strip())}%", escape="\\"))
    if only_failed:
        cond.append(LoginAuditLog.success.is_(False))
    base = select(LoginAuditLog).where(*cond) if cond else select(LoginAuditLog)
    inner = select(LoginAuditLog.id).where(*cond) if cond else select(LoginAuditLog.id)
    total = db.execute(select(func.count()).select_from(inner.subquery())).scalar() or 0
    rows = db.execute(base.order_by(LoginAuditLog.id.desc())
                      .limit(limit).offset(offset)).scalars().all()
    return {"total": int(total), "limit": limit, "offset": offset,
            "items": [_public(r) for r in rows]}


def clear_events(db: Session, operator: str | None = None) -> int:
    """清空登录审计，并留一条清除哨兵行（与 agent 审计同一口径）。

    不留痕地清掉全部登录尝试等于没有审计：这里删完补一条哨兵行，链上永远
    有最近一次「谁在何时清了多少条」。哨兵行只在下次全清时被一并抹掉。
    """
    from sqlalchemy import delete
    n = db.execute(delete(LoginAuditLog)).rowcount or 0
    db.add(LoginAuditLog(
        username=None, user_id=None, success=True,
        reason=(f"清空登录审计（共 {n} 条；操作人：{operator or '未知'}）")[:128],
        ip=None, user_agent=None, request_id=None,
        created_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return int(n)


__all__ = ["LOGIN_KEEP", "clear_events", "list_events", "record"]