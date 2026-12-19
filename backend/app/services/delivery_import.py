# -*- coding: utf-8 -*-
"""发货清单 Excel → 图书库 的批量入库实现（高吞吐路径）。

旧实现逐行 ORM 写库：每行约 15 条 SQL（SAVEPOINT、flush、条码/索书号查重、
计数器 UPSERT、重建 905 再回写），6.3 万行实测要 700 多秒。这里按 500 行分块：

  1. 逐行完成与旧流程完全相同的解析、清洗、质检、类型/长度校验，并把
     `905` 提前拼好，避免入库后再读库重建、二次编码与 UPDATE；
  2. 每块用一条 SQL 预取（本库）条码/索书号占用情况，在内存里判重；
  3. 整块 `INSERT ... RETURNING id` 批量写 records / holdings，并按分类号聚合
     一次性抬高计数器（书次号、纯数字条码流水）；
  4. 整块批量写失败（并发冲突等脏情况）时回退为逐行 SAVEPOINT 写入，保持
     "坏行只影响自己"的旧口径。

对外结果字段与旧实现一致，由 `api/import_export._import_delivery_to_records` 包装。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import insert, select
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..core import clean as cl
from ..core.clc import shorten_record_class_nos
from ..core.marc import MarcWriteError, record_to_iso
from ..core.pricing import price_columns
from ..core.validators import LEVEL_ERROR, validate
from ..core.volume import VOLUME_SEP, derive_volume_seq, join_call_no
from ..io.excel import missing_required, row_extras, row_to_draft_record
from ..models import STATUS_AVAILABLE, HoldingORM, RecordORM

CHUNK_SIZE = 500


def _insert_holding_values(candidate: dict, record_id: int, now: datetime) -> dict:
    """单条馆藏的批量 INSERT 取值（与 `services.batch.create_holdings` 同口径）。"""
    return {
        "record_id": record_id,
        "library_id": candidate["library_id"],
        "barcode": candidate["barcode"],
        "accession_no": candidate["barcode"],
        "acquired_at": now,
        "price": candidate["price"],
        "source": "发货清单",
        "accession_batch_no": None,
        "shelf_no": candidate["shelf_no"],
        "location": candidate["location"],
        "call_no": candidate["call_no"],
        "volume": candidate["volume"],
        "status": STATUS_AVAILABLE,
    }


def import_delivery_rows_to_records(db: Session, rows, lib, force: bool) -> dict:
    """把发货清单行批量写入图书库 `lib`（调用方负责把 `lib` 解析成 ORM 对象）。

    结果字段与旧的逐行实现一致：imported / skipped / with_quality_errors /
    forced / errors / error_count 等。本函数结束时 `db.commit()`。
    """
    from . import compute_search_columns
    from .batch import (barcode_digits_list, barcode_key, barcode_width,
                        create_holdings, validate_import_holding_values,
                        _RAISE_SEQ_SQL)
    from .convert import compute_volume_key
    from .record_projection import _mk905
    from .settings import class_no_rule

    rows = list(rows)
    lib_id = lib.id
    rule = class_no_rule(db)
    allowed_digits = barcode_digits_list(db, lib_id)

    imported = skipped = with_errors = 0
    errors: list[dict] = []
    forced: list[dict] = []

    for start in range(0, len(rows), CHUNK_SIZE):
        chunk = rows[start:start + CHUNK_SIZE]
        candidates: list[dict] = []

        # ---- A. 逐行解析/清洗/质检 + 组装记录与馆藏取值（不做 DB 查询）----
        for r in chunk:
            if r.is_summary_row:
                skipped += 1
                continue
            label = r.seq or r.title or r.isbn or "（无标号行）"
            missing = missing_required(r)
            if missing:
                skipped += 1
                errors.append({"row": label, "reason": "缺少必填项：" + "、".join(missing)})
                continue
            rec = row_to_draft_record(r)
            cl.clean_record(rec, migrate_pinyin=True)
            shorten_record_class_nos(rec, rule)
            bad = [f for f in validate(rec) if f.level == LEVEL_ERROR]
            if bad:
                with_errors += 1
                if not force:
                    skipped += 1
                    errors.append({"row": label,
                                   "reason": "质检未通过：" + "；".join(f.message for f in bad[:3])})
                    continue
            try:
                extras = row_extras(r)
                code = extras["barcode"]
                rec_class_no = (rec.first_value("690", "a") or "").strip()
                validate_import_holding_values(extras, [code], rec_class_no)
                manual = (extras["book_no"] or "").strip().split(VOLUME_SEP)[0].strip()
                if not manual:
                    raise ValueError("书次号不能为空")
                base_no = f"{rec_class_no}/{manual}"
                volume = (extras["volume"] or "").strip() or None
                shelf_no = (extras["shelf_no"] or "").strip() or None
                location = (extras["location"] or "").strip() or None
                call_no = join_call_no(base_no, volume)

                search_cols = compute_search_columns(rec)
                # 905 与 `record_projection._rebuild_905` 同口径：按唯一一册馆藏生成，
                # 提前并入 fields/marc_raw，省掉入库后的逐条 SELECT + UPDATE + 二次编码。
                f905 = _mk905(
                    SimpleNamespace(location=location, barcode=code, call_no=call_no),
                    shelf_no, volume, search_cols.get("class_no"))
                rec.fields = [f for f in rec.fields if f.tag != "905"]
                rec.fields.append(f905)
                rec.fields.sort(key=lambda x: x.tag)
                try:
                    marc_raw = record_to_iso(rec, encoding="gbk")
                except MarcWriteError:
                    marc_raw = record_to_iso(rec, encoding="utf-8")
                fields_json = json.loads(rec.to_json())
                price_cols = price_columns(fields_json)
                from ..models._events import _reader_level_of
                values = {
                    "marc_raw": marc_raw,
                    "leader": rec.leader,
                    "fields": fields_json,
                    "source": "发货清单",
                    **search_cols,
                    "volume_key": compute_volume_key(rec),
                    "price": price_cols["price"],
                    "price_currency": price_cols["price_currency"],
                    "reader_level": _reader_level_of(fields_json),
                    "library_id": lib_id,
                    "volume_seq": derive_volume_seq(volume),
                }
                candidates.append({
                    "label": label,
                    "barcode": code,
                    "rec_class_no": rec_class_no,
                    "manual": manual,
                    "base_no": base_no,
                    "call_no": call_no,
                    "volume": volume,
                    "shelf_no": shelf_no,
                    "location": location,
                    "library_id": lib_id,
                    "price": price_cols["price"],
                    "bad": [f.message for f in bad[:3]],
                    "values": values,
                })
            except (ValueError, MarcWriteError) as e:
                skipped += 1
                errors.append({"row": label, "reason": str(e)})

        if not candidates:
            continue

        # ---- B. 本块查重：条码 / 索书号各一条 SQL，其余在内存里比对 ----
        codes = list({c["barcode"] for c in candidates})
        existing_barcodes = set(
            db.execute(select(HoldingORM.barcode).where(
                HoldingORM.library_id == lib_id,
                HoldingORM.barcode.in_(codes))).scalars().all())

        base_calls = list({c["base_no"] for c in candidates})
        existing_calls: dict[str, list[tuple[str | None, str | None]]] = {}
        if base_calls:
            call_rows = db.execute(
                select(HoldingORM.call_no, RecordORM.isbn_norm, RecordORM.title_norm)
                .join(RecordORM, RecordORM.id == HoldingORM.record_id)
                .where(HoldingORM.library_id == lib_id,
                       HoldingORM.call_no.in_(base_calls))).all()
            for call_no, isbn_norm, title_norm in call_rows:
                existing_calls.setdefault(call_no, []).append((isbn_norm, title_norm))

        accepted: list[dict] = []
        local_barcodes: set[str] = set()
        local_calls: dict[str, list[tuple[str | None, str | None]]] = {}
        for c in candidates:
            # 顺序与旧流程一致：set_book_no 的索书号占用检查 → 条码位数 → 条码查重
            others = (existing_calls.get(c["base_no"]) or []) + (local_calls.get(c["base_no"]) or [])
            isbn_norm = c["values"].get("isbn_norm")
            title_norm = c["values"].get("title_norm")
            if others and not any(
                (isbn_norm and r_isbn == isbn_norm) or (title_norm and r_title == title_norm)
                for r_isbn, r_title in others
            ):
                skipped += 1
                errors.append({
                    "row": c["label"],
                    "reason": (f"索书号「{c['base_no']}」已被本库其它记录占用：请刷新预览、"
                               "清空书次号改用自动取号，或换一个书次号"),
                })
                continue
            width = barcode_width(c["barcode"])
            if width not in allowed_digits:
                shown = " / ".join(str(a) for a in allowed_digits)
                skipped += 1
                errors.append({
                    "row": c["label"],
                    "reason": (f"条码 {c['barcode']} 是 {width} 位，不在当前图书库的条码位数（{shown} 位）内；"
                               "如确实要收这类条码，请在「图书库管理」或导入页把该位数加入允许范围"),
                })
                continue
            if c["barcode"] in local_barcodes or c["barcode"] in existing_barcodes:
                skipped += 1
                errors.append({"row": c["label"], "reason": f"条码已存在（本库）: {c['barcode']}"})
                continue
            accepted.append(c)
            local_barcodes.add(c["barcode"])
            # 注意键是**最终落库的馆藏索书号**（含卷册后缀），不是 base_no：
            # 旧 set_book_no 对新建记录查的是 `holdings.call_no IN (base_no)`，
            # 带 `:卷册` 的馆藏不会与另一个卷册的 base_no 冲突。
            local_calls.setdefault(c["call_no"], []).append((isbn_norm, title_norm))

        if not accepted:
            continue

        # ---- C. 批量写入（整块 SAVEPOINT；失败则回退逐行）----
        try:
            with db.begin_nested():
                result = db.execute(
                    insert(RecordORM).returning(RecordORM.id),
                    [c["values"] for c in accepted])
                record_ids = [int(res[0]) for res in result]
                if len(record_ids) != len(accepted):
                    raise RuntimeError("批量写入 records 返回的 id 数量不一致")
                now = datetime.now(timezone.utc)
                holding_rows = [
                    _insert_holding_values(c, rid, now)
                    for c, rid in zip(accepted, record_ids)
                ]
                db.execute(insert(HoldingORM), holding_rows)

                # 手工书次号与纯数字条码：聚合到每个计数键的最大值，批量 UPSERT 一次
                counter_targets: dict[str, int] = {}
                for c in accepted:
                    if c["manual"].isdigit():
                        key = f"lib{lib_id}|{c['rec_class_no']}"
                        seq = int(c["manual"])
                        if seq > counter_targets.get(key, 0):
                            counter_targets[key] = seq
                numeric = [int(c["barcode"]) for c in accepted if c["barcode"].isdigit()]
                if numeric:
                    bkey = barcode_key(lib_id)
                    top = max(numeric)
                    if top > counter_targets.get(bkey, 0):
                        counter_targets[bkey] = top
                if counter_targets:
                    db.execute(_RAISE_SEQ_SQL,
                               [{"key": k, "target": v} for k, v in counter_targets.items()])
            imported += len(accepted)
            for c in accepted:
                if c["bad"]:
                    forced.append({"row": c["label"], "reason": "；".join(c["bad"])})
        except SQLAlchemyError:
            # 整块失败：逐行 SAVEPOINT 重放，让真正有问题的那行单独失败（与旧口径一致）
            for c in accepted:
                try:
                    with db.begin_nested():
                        orm = RecordORM(**c["values"])
                        db.add(orm)
                        db.flush()
                        create_holdings(
                            db, orm, 1, location=c["location"],
                            barcodes=[c["barcode"]], book_no=c["manual"],
                            volume=c["volume"], shelf_no=c["shelf_no"])
                    imported += 1
                    if c["bad"]:
                        forced.append({"row": c["label"], "reason": "；".join(c["bad"])})
                except (ValueError, MarcWriteError, DataError, IntegrityError) as e:
                    skipped += 1
                    errors.append({"row": c["label"], "reason": str(e)})

    db.commit()
    return {
        "target": "records", "library": lib.name, "library_id": lib_id,
        "imported": imported, "updated": 0, "skipped": skipped,
        "with_quality_errors": with_errors,
        "forced": forced[:20], "forced_count": len(forced),
        "errors": errors[:50], "error_count": len(errors),
    }