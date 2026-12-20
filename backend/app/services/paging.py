# -*- coding: utf-8 -*-
"""列表分页的唯一实现（count + offset/limit）。

过去 15+ 处各自写 `total = query.count()` + `offset((page-1)*page_size)`，
口径分散：想改计数方式（例如换成窗口函数一次查询数完）就得改一串，漏一处
就漂移。分页制**不同**的端点不要强套本函数 —— `transfer`（offset/limit 制）、
`labels`（add_columns 元组行）形状都不一样，硬套只会扭曲。
"""
from __future__ import annotations

import base64

from fastapi import HTTPException
from sqlalchemy.orm import Query


def encode_cursor(value: int) -> str:
    """把最后一条记录的主键编码成不透明游标（base64 urlsafe）。"""
    return base64.urlsafe_b64encode(str(int(value)).encode()).decode()


#: 游标对应主键为 BIGINT（正整数），上界 2^63-1；越界值视为脏游标，不进 SQL。
CURSOR_MAX = (1 << 63) - 1


def decode_cursor(cursor: str) -> int:
    """解析游标；非法/负数/超上界 → 400（不把脏游标带进 SQL）。"""
    try:
        value = int(base64.urlsafe_b64decode(str(cursor).encode()).decode())
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "cursor 无效")
    if value < 0 or value > CURSOR_MAX:
        raise HTTPException(400, "cursor 无效")
    return value


def keyset_page(query: Query, id_column, after: int | None, limit: int):
    """keyset 分页：`id > after` 按主键升序，多取一条判断是否还有下一页。

    - 不做 OFFSET：深翻页耗时不随页码增长（OFFSET 要扫描跳过的行）；
    - 返回 `(rows, next_cursor)`：`next_cursor` 为 None 表示已到末页；
    - 排序以主键为稳定次序，避免游标翻页时条目重复/丢失。
    """
    if after is not None:
        query = query.filter(id_column > after)
    query = query.order_by(id_column.asc()).limit(limit + 1)
    rows = query.all()
    next_cursor = None
    if len(rows) > limit:
        next_cursor = encode_cursor(rows[limit - 1].id)
        rows = rows[:limit]
    return rows, next_cursor


def paginate(query: Query, page: int, page_size: int) -> tuple[int, list]:
    """`count` + 切片（页码从 1 起），返回 `(total, rows)`。

    排序由调用方先行施加（`apply_sort` 或显式 `order_by`），本函数只管翻页。
    """
    return (query.order_by(None).count(),
            query.offset((page - 1) * page_size).limit(page_size).all())
