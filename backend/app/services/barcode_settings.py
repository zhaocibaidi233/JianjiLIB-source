# -*- coding: utf-8 -*-
"""条码位数设置：全局默认 + 按图书库覆盖。

## 为什么按图书库

多校/多馆共用一个实例时，各校条码编制规则并不相同（例如 A 校 8 位、
B 校 10 位）。原先只有全局 `barcode.digits`，新建第二个学校库时要么被
旧校位数卡住，要么改全局把旧校一起改掉。这里沿用 `lib{id}|...` 的
设置键约定：每个图书库可单独设置允许的位数；未单独设置时回落到全局
`barcode.digits`（再没有则默认 7 位），历史行为不变。

## 读取与写入

- 读取走 `barcode_digits_list(db, library_id)`：脏值/旧单值写法都兼容，
  绝不抛异常（与 `services/settings.py` 的容错读法一致）。
- 写入走 `normalize_barcode_digits()` + `set_library_barcode_digits()`：
  严格校验（4~16 的整数、至少一个、最多 8 个），非法直接抛 `ValueError`
  由 API 层转 400，不静默夹取。
"""
from __future__ import annotations

import json
import re
from sqlalchemy.orm import Session

DEFAULT_BARCODE_DIGITS = 7
MIN_BARCODE_DIGITS = 4
MAX_BARCODE_DIGITS = 16
MAX_BARCODE_DIGITS_COUNT = 8

GLOBAL_SETTING_KEY = "barcode"
LIBRARY_SETTING_SUFFIX = "barcode_digits"


def library_barcode_setting_key(library_id: int) -> str:
    """按图书库隔离的条码位数设置键（与 `lib{id}|shelf_no` 同一约定）。"""
    return f"lib{library_id}|{LIBRARY_SETTING_SUFFIX}"


def _loose_digits(raw) -> list[int]:
    """容错读取：兼容列表/单值，丢弃布尔、非整数、越界项，升序去重。"""
    vals = raw if isinstance(raw, (list, tuple, set)) else [raw]
    out: set[int] = set()
    for v in vals:
        if isinstance(v, bool):
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if MIN_BARCODE_DIGITS <= n <= MAX_BARCODE_DIGITS:
            out.add(n)
    return sorted(out)


def normalize_barcode_digits(raw) -> list[int]:
    """严格校验一次条码位数设置；非法抛 `ValueError`（文案直接给用户看）。"""
    vals = raw if isinstance(raw, (list, tuple)) else [raw]
    out: list[int] = []
    for v in vals:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"条码位数须为 {MIN_BARCODE_DIGITS}~{MAX_BARCODE_DIGITS} 之间的整数")
        if not (MIN_BARCODE_DIGITS <= v <= MAX_BARCODE_DIGITS):
            raise ValueError(
                f"条码位数须在 {MIN_BARCODE_DIGITS}~{MAX_BARCODE_DIGITS} 之间")
        if v not in out:
            out.append(v)
    if not out:
        raise ValueError("至少需要设置一个条码位数")
    if len(out) > MAX_BARCODE_DIGITS_COUNT:
        raise ValueError(f"条码位数最多设置 {MAX_BARCODE_DIGITS_COUNT} 个")
    return sorted(out)


def parse_barcode_digits_param(raw) -> list[int] | None:
    """解析接口参数（JSON 数组、逗号分隔字符串或 list）；空值返回 None。"""
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        if s.startswith("["):
            try:
                raw = json.loads(s)
            except Exception:
                raise ValueError("条码位数格式不正确，应为 JSON 数组，如 [7, 11]")
        else:
            parts = [p for p in re.split(r"[,，\s]+", s) if p]
            try:
                raw = [int(p) for p in parts]
            except ValueError:
                raise ValueError("条码位数须为 4~16 之间的整数")
    return normalize_barcode_digits(raw)


def global_barcode_digits(db: Session) -> list[int]:
    """全局默认条码位数（容错读）。"""
    try:
        from ..models import Setting
        row = db.get(Setting, GLOBAL_SETTING_KEY)
        if row and row.value:
            out = _loose_digits(row.value.get("digits"))
            if out:
                return out
    except Exception:
        pass
    return [DEFAULT_BARCODE_DIGITS]


def library_barcode_digits_override(db: Session, library_id: int | None) -> list[int] | None:
    """某图书库显式设置的条码位数；没有（或脏值）返回 None。"""
    if not library_id:
        return None
    try:
        from ..models import Setting
        row = db.get(Setting, library_barcode_setting_key(int(library_id)))
        if row and row.value:
            out = _loose_digits(row.value.get("digits"))
            if out:
                return out
    except Exception:
        pass
    return None


def barcode_digits_list(db: Session, library_id: int | None = None) -> list[int]:
    """某图书库**允许**的条码位数列表；未单独设置时回落全局默认。"""
    override = library_barcode_digits_override(db, library_id)
    if override:
        return override
    return global_barcode_digits(db)


def library_barcode_digits_custom(db: Session, library_id: int | None) -> bool:
    """该图书库是否已单独设置过条码位数（否则沿用全局默认）。"""
    return library_barcode_digits_override(db, library_id) is not None


def set_library_barcode_digits(db: Session, library_id: int, raw_digits) -> list[int]:
    """写入某图书库的条码位数覆盖设置（不 commit，由调用方提交事务）。"""
    from ..models import Setting
    digits = normalize_barcode_digits(raw_digits)
    key = library_barcode_setting_key(int(library_id))
    row = db.get(Setting, key)
    value = {"digits": digits}
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.flush()
    return digits