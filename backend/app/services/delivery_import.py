# -*- coding: utf-8 -*-
"""发货清单 Excel → 图书库 的批量入库实现（高吞吐路径）。

旧实现逐行 ORM 写库：每行约 15 条 SQL（SAVEPOINT、flush、条码/索书号查重、
计数器 UPSERT、重建 905 再回写），6.3 万行实测要 700 多秒。之后改成按 500 行
分块批量 INSERT，但仍是一行一条书目记录——书商「一册一行」的清单会把同一种
书的 5 个复本拆成 5 条记录（用户看到 5 行重复题名，而不是 1 条 ×5 册）。

现在按「种」聚合：

  1. 先用**书目内容 + 索书号**分组（不含条码 / 馆藏地点 / 排架号 / 复本数）：
     同组的多行是同一本书的不同复本，合并成一条 records + 多条 holdings；
     分组跨整张表进行（同种复本在表里不一定连续）。
  2. 每组只构造一次 Record，逐行完成解析、清洗、质检、类型/长度校验；
     质检 ERROR 默认整组拒绝并逐行报告，`force=true` 放行。
  3. 每块用两条 SQL 预取（本库）条码/索书号占用情况，在内存里逐行判重。
  4. 整块 `INSERT ... RETURNING id` 批量写 records / holdings（每册一个
     独立 905），并按分类号聚合一次性抬高计数器（手工书次号 + 纯数字条码流水）。
  5. 整块批量写失败（并发冲突等脏情况）时回退为逐组 SAVEPOINT 写入，保持
     "坏组只影响自己"的旧口径。

对外结果字段：`imported` 是记录（种）数，`copies` 是馆藏（册）数，
`skipped` / `errors` 仍按输入行计，方便核对原始清单。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import insert, select
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..core import clean as cl
from ..core import isbn as isbnlib
from ..core.clc import shorten_record_class_nos
from ..core.marc import MarcWriteError, record_to_iso
from ..core.pricing import price_columns
from ..core.validators import LEVEL_ERROR, validate
from ..core.volume import VOLUME_SEP, derive_volume_seq, join_call_no
from ..io.excel import missing_required, row_extras, row_to_draft_record
from ..models import STATUS_AVAILABLE, HoldingORM, RecordORM

CHUNK_SIZE = 500


def _parse_acquired_at(value: str | None):
    """解析清单「入库日期」（`2026/9/20 17:41:26`、`2026-09-20` 等）。

    空值返回 None（用入库时刻兜底）；非空但解析失败**显式抛 ValueError**，
    由行级校验拦成错误原因——旧实现静默变 `now`，脏日期被当成真实入库日期落库。
    """
    s = (value or "").strip()
    if not s:
        return None
    s = s.replace("年", "-").replace("月", "-").replace("日", " ").strip()
    s = re.sub(r"[/.]", "-", s).strip()
    dt = None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m", "%Y"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
    if dt is None:
        raise ValueError(f"入库日期无法解析：{value!r}")
    if dt.tzinfo is None:
        # 发货清单是馆内本地时间（中国标准时间），不带时区的按 +08 落 timestamptz
        dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
    return dt


def _insert_holding_values(candidate: dict, record_id: int, price, now: datetime) -> dict:
    """单条馆藏的批量 INSERT 取值（与 `services.batch.create_holdings` 同口径）。"""
    return {
        "record_id": record_id,
        "library_id": candidate["library_id"],
        "barcode": candidate["barcode"],
        "accession_no": candidate["barcode"],
        "acquired_at": candidate.get("acquired_at") or now,
        "price": price,
        "source": "发货清单",
        "accession_batch_no": candidate.get("accession_batch_no") or None,
        "shelf_no": candidate["shelf_no"],
        "location": candidate["location"],
        "call_no": candidate["call_no"],
        "volume": candidate["volume"],
        "status": STATUS_AVAILABLE,
    }


def _main_title_norm_from_fields(fields) -> str | None:
    """从 records.fields（JSONB）取 200$a 正题名归一值（不含 200$i 分辑名）。

    多卷书各分册共用基号 `分类/书次`，但 `title_norm` 含 200$i 分辑名后各册不同；
    撞号豁免仍应认「同一正题名」，否则同套多卷书会被误判成异书同号。
    """
    for f in fields or []:
        if not isinstance(f, dict) or f.get("tag") != "200":
            continue
        for code, value in f.get("sf", []) or []:
            if code == "a" and (value or "").strip():
                return cl.normalize_title(value) or None
    return None


def _group_key(row, extras: dict) -> tuple:
    """同种复本分组键：书目内容 + 索书号（不含条码 / 馆藏地点 / 排架号 / 复本数）。

    不把 `location` / `shelf_no` 放进去：同一种书分藏两处仍是一条书目、两条馆藏。
    不把 `qty` 放进去：复本数以实际列出的条码行为准（一册一行，条码各不同）。
    """
    cls = (extras.get("class_no") or "").strip()
    book_no = (extras.get("book_no") or "").strip()
    volume = (extras.get("volume") or "").strip()
    # ISBN 归一到规范形态（ISBN-10/13 互转）：同一本书两种形态不能被拆成两组。
    isbn_norm = isbnlib.canonical(row.isbn) or ""
    return (
        isbn_norm,
        (row.title or "").strip(),
        (row.subtitle or "").strip(),
        (row.part_no or "").strip(),
        (row.part_name or "").strip(),
        (row.parallel_title or "").strip(),
        (row.series or "").strip(),
        (row.series_part or "").strip(),
        (row.series_vol or "").strip(),
        tuple(row.authors or []),
        (row.role or "").strip(),
        (row.other_author or "").strip(),
        (row.publisher or "").strip(),
        (row.place or "").strip(),
        (row.year or "").strip(),
        (row.edition or "").strip(),
        (row.binding or "").strip(),
        (row.language or "").strip(),
        (row.pages or "").strip(),
        (row.chart or "").strip(),
        (row.size or "").strip(),
        (row.attach or "").strip(),
        (row.abstract or "").strip(),
        (row.note or "").strip(),
        (row.price or "").strip(),
        (row.author_mark or "").strip(),
        (row.four_corner or "").strip(),
        cls, book_no, volume,
    )


def _add_counter_targets(counter_targets: dict[str, int], group: dict,
                         accepted: list[dict], lib_id: int,
                         barcode_counter_key: str) -> None:
    """把一组已接收复本的手工书次号 / 纯数字条码聚合进计数器目标表。"""
    for c in accepted:
        manual = c["manual"]
        if manual.isdigit():
            key = f"lib{lib_id}|{group['class_no']}"
            seq = int(manual)
            if seq > counter_targets.get(key, 0):
                counter_targets[key] = seq
        barcode = c["barcode"]
        if barcode.isdigit():
            seq = int(barcode)
            if seq > counter_targets.get(barcode_counter_key, 0):
                counter_targets[barcode_counter_key] = seq


def import_delivery_rows_to_records(db: Session, rows, lib, force: bool, *,
                                    progress_cb=None, cancel_cb=None) -> dict:
    """把发货清单行批量写入图书库 `lib`（调用方负责把 `lib` 解析成 ORM 对象）。

    结果字段：imported（记录数）/ copies（馆藏册数）/ skipped（跳过行数）/
    with_quality_errors / forced / errors / error_count 等。本函数结束时 `db.commit()`。

    后台任务用可选回调（同步调用路径不传，行为与此前一致——整批单事务）：
      - `cancel_cb()`：每个分块开始前 / 逐组回退写入前调用；抛 `JobCancelled` 即中止，
        此前已提交的分块保留（与 ISO 后台任务「已提交部分保留」同口径）；
      - `progress_cb(done_rows, total_rows, snapshot)`：每个分块提交后调用，用于写
        `jobs.progress/message/result` 心跳。传了任一回调时分块结束即 `db.commit()`。
    """
    from . import compute_search_columns
    from .batch import (barcode_digits_list, barcode_key, barcode_width,
                        validate_import_holding_values, _RAISE_SEQ_SQL)
    from .convert import compute_volume_key
    from .record_projection import _mk905
    from .settings import class_no_rule
    from ..models._events import _reader_level_of

    rows = list(rows)
    lib_id = lib.id
    rule = class_no_rule(db)
    allowed_digits = barcode_digits_list(db, lib_id)

    imported = skipped = with_errors = copies = 0
    errors: list[dict] = []
    forced: list[dict] = []

    # ---- A. 逐行做必填/基础校验并按「种」分组（保持首次出现顺序）----
    groups: dict[tuple, dict] = {}
    for r in rows:
        if r.is_summary_row:
            skipped += 1
            continue
        label = r.seq or r.title or r.isbn or "（无标号行）"
        missing = missing_required(r)
        if missing:
            skipped += 1
            errors.append({"row": label, "reason": "缺少必填项：" + "、".join(missing)})
            continue
        try:
            extras = row_extras(r)
            operator = (r.operator or "").strip()
            if len(operator) > RecordORM.created_by.property.columns[0].type.length:
                raise ValueError(f"入库人最多 {RecordORM.created_by.property.columns[0].type.length} 个字符")
            code = extras["barcode"]
            manual = (extras.get("book_no") or "").strip().split(VOLUME_SEP)[0].strip()
            if not manual:
                raise ValueError("书次号不能为空")
            # 先做不依赖记录（不依赖分类号截短）的字段长度校验；依赖截短后分类号的
            # 二次校验在构造分组 Record 时再做。
            validate_import_holding_values(extras, [code], (extras.get("class_no") or ""))
            key = _group_key(r, extras)
            group = groups.get(key)
            if group is None:
                group = {"key": key, "rows": [], "manual": manual}
                groups[key] = group
            group["rows"].append({
                "row": r, "label": label, "extras": extras, "barcode": code,
            })
        except (ValueError, MarcWriteError) as e:
            skipped += 1
            errors.append({"row": label, "reason": str(e)})

    # ---- B. 每种构造一次 Record、逐行补全馆藏取值 ----
    prepared_groups: list[dict] = []
    for group in groups.values():
        first_row = group["rows"][0]["row"]
        rec = row_to_draft_record(first_row)
        cl.clean_record(rec, migrate_pinyin=True)
        shorten_record_class_nos(rec, rule)
        bad = [f for f in validate(rec) if f.level == LEVEL_ERROR]
        group_rows = group["rows"]
        if bad:
            with_errors += len(group_rows)
            detail = "；".join(f.message for f in bad[:3])
            if len(bad) > 3:
                detail += f"（另有 {len(bad) - 3} 处）"
            reason = "质检未通过：" + detail
            if not force:
                for item in group_rows:
                    skipped += 1
                    errors.append({"row": item["label"], "reason": reason})
                continue
        rec_class_no = (rec.first_value("690", "a") or "").strip()
        candidates: list[dict] = []
        for item in group_rows:
            extras = item["extras"]
            label = item["label"]
            try:
                volume = (extras.get("volume") or "").strip() or None
                base_no = f"{rec_class_no}/{group['manual']}"
                call_no = join_call_no(base_no, volume)
                validate_import_holding_values(extras, [item["barcode"]], rec_class_no)
            except (ValueError, MarcWriteError) as e:
                skipped += 1
                errors.append({"row": label, "reason": str(e)})
                continue
            candidates.append({
                **item,
                "library_id": lib_id,
                "manual": group["manual"],
                "volume": volume,
                "base_no": base_no,
                "call_no": call_no,
                "location": (extras.get("location") or "").strip() or None,
                "shelf_no": (extras.get("shelf_no") or "").strip() or None,
                "accession_batch_no": extras.get("accession_batch_no"),
                "acquired_at": _parse_acquired_at(extras.get("acquired_at")),
            })
        if not candidates:
            continue
        extra_905: list[tuple[str, str]] = []
        author_mark = (first_row.author_mark or "").strip()
        four_corner = (first_row.four_corner or "").strip()
        if author_mark:
            extra_905.append(("Z", author_mark))   # 905$Z 著者号
        if four_corner:
            extra_905.append(("S", four_corner))   # 905$S 四角号
        created_by = next(
            ((item["row"].operator or "").strip() for item in group_rows
             if (item["row"].operator or "").strip()), None)
        group.update({
            "rec": rec,
            "class_no": rec_class_no,
            "candidates": candidates,
            "base_no": candidates[0]["base_no"],
            "volume": candidates[0]["volume"],
            "bad_reasons": [f.message for f in bad[:3]] if bad else [],
            "search_cols": compute_search_columns(rec),
            "main_title_norm": cl.normalize_title((rec.first_value("200", "a") or "").strip()) or None,
            "extra_905": extra_905,
            "created_by": created_by,
        })
        prepared_groups.append(group)

    def snapshot() -> dict:
        return {"target": "records", "library": lib.name, "library_id": lib_id,
                "imported": imported, "copies": copies, "updated": 0, "skipped": skipped,
                "with_quality_errors": with_errors,
                "forced": forced[:20], "forced_count": len(forced),
                "errors": errors[:50], "error_count": len(errors)}

    total_rows = sum(len(g["candidates"]) for g in prepared_groups)

    def process_chunk(chunk_groups: list[dict]) -> None:
        nonlocal imported, skipped, copies
        if not chunk_groups:
            return
        if cancel_cb is not None:
            cancel_cb()

        # ---- C1. 本块查重预取：条码 / 索书号各一条 SQL ----
        codes = list({c["barcode"] for g in chunk_groups for c in g["candidates"]})
        existing_barcodes = set(
            db.execute(select(HoldingORM.barcode).where(
                HoldingORM.library_id == lib_id,
                HoldingORM.barcode.in_(codes))).scalars().all())

        lookup_calls = sorted(
            {g["base_no"] for g in chunk_groups}
            | {c["call_no"] for g in chunk_groups for c in g["candidates"]})
        existing_calls: dict[str, list[tuple[str | None, str | None, str | None]]] = {}
        if lookup_calls:
            call_rows = db.execute(
                select(HoldingORM.call_no, RecordORM.isbn_norm, RecordORM.title_norm,
                       RecordORM.fields)
                .join(RecordORM, RecordORM.id == HoldingORM.record_id)
                .where(HoldingORM.library_id == lib_id,
                       HoldingORM.call_no.in_(lookup_calls))).all()
            for call_no, isbn_norm, title_norm, fields in call_rows:
                existing_calls.setdefault(call_no, []).append(
                    (isbn_norm, title_norm, _main_title_norm_from_fields(fields)))

        local_barcodes: set[str] = set()
        local_calls: dict[str, list[tuple[str | None, str | None, str | None]]] = {}
        accepted_groups: list[tuple[dict, list[dict]]] = []
        for group in chunk_groups:
            isbn_norm = group["search_cols"].get("isbn_norm")
            title_norm = group["search_cols"].get("title_norm")
            main_title_norm = group.get("main_title_norm")
            ident = (isbn_norm, title_norm, main_title_norm)

            accepted: list[dict] = []
            group_barcodes: list[str] = []
            for c in group["candidates"]:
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
                if (c["barcode"] in local_barcodes or c["barcode"] in existing_barcodes
                        or c["barcode"] in group_barcodes):
                    skipped += 1
                    errors.append({"row": c["label"],
                                   "reason": f"条码已存在（本库）: {c['barcode']}"})
                    continue
                accepted.append(c)
                group_barcodes.append(c["barcode"])
            if not accepted:
                continue

            # 冲突判断必须同时覆盖基号和最终落库的完整索书号（含卷册后缀）：
            # 旧实现查库里只 IN(base_calls)、本地缓存却按最终 call_no 存、又用
            # base_no 去取，增量导入时含卷册后缀的既有/同批撞号会漏掉。
            call_keys = list(dict.fromkeys(
                [group["base_no"], *(c["call_no"] for c in accepted)]))
            others = [entry for key in call_keys
                      for entry in (existing_calls.get(key) or []) + (local_calls.get(key) or [])]
            def _same(r_isbn, r_title, r_main) -> bool:
                return ((isbn_norm and r_isbn == isbn_norm)
                        or (title_norm and r_title == title_norm)
                        or (main_title_norm and r_main == main_title_norm))

            # 只要有一条既不同 ISBN 也不同题名/正题名，就是异书撞号；旧 `not any`
            # 要等全部记录都不同才报错，混入一条同种复本就放行异书撞号。
            if others and any(not _same(*entry) for entry in others):
                conflict_no = next(
                    key for key in call_keys
                    if existing_calls.get(key) or local_calls.get(key))
                reason = (f"索书号「{conflict_no}」已被本库其它记录占用：请刷新预览、"
                          "清空书次号改用自动取号，或换一个书次号")
                for c in accepted:
                    skipped += 1
                    errors.append({"row": c["label"], "reason": reason})
                continue

            local_barcodes.update(group_barcodes)
            for key in call_keys:
                local_calls.setdefault(key, []).append(ident)
            accepted_groups.append((group, accepted))

        if not accepted_groups:
            return

        # ---- C2. 组装每条记录（每册一个 905）与批量 INSERT 取值 ----
        now = datetime.now(timezone.utc)
        prepared: list[dict] = []
        for group, accepted in accepted_groups:
            rec = group["rec"]
            rec_class_no = group["class_no"]
            rec.fields = [f for f in rec.fields if f.tag != "905"]
            for idx, c in enumerate(accepted):
                f905 = _mk905(
                    SimpleNamespace(location=c["location"], barcode=c["barcode"],
                                    call_no=c["call_no"]),
                    c["shelf_no"], c["volume"], rec_class_no)
                if idx == 0:
                    for code, val in group.get("extra_905") or []:
                        f905.add(code, val)
                rec.fields.append(f905)
            rec.fields.sort(key=lambda x: x.tag)
            try:
                # GB18030 写不下的字符按本组失败；旧实现的 utf-8 回退是死代码：
                # 回退编码反而让记录更大，且下游 ILS 未必认 utf-8 ISO。
                marc_raw = record_to_iso(rec, encoding="gbk")
                fields_json = json.loads(rec.to_json())
                price_cols = price_columns(fields_json)
                values = {
                    "marc_raw": marc_raw,
                    "leader": rec.leader,
                    "fields": fields_json,
                    "source": "发货清单",
                    **group["search_cols"],
                    "volume_key": compute_volume_key(rec),
                    "price": price_cols["price"],
                    "price_currency": price_cols["price_currency"],
                    "reader_level": _reader_level_of(fields_json),
                    "library_id": lib_id,
                    "volume_seq": derive_volume_seq(group["volume"]),
                    "created_by": group.get("created_by"),
                    "marc_extras": [[c, v] for c, v in (group.get("extra_905") or [])] or None,
                }
            except MarcWriteError as e:
                # 单组写出失败只废本组：旧实现这段在 try 之外，一条长提要 / 超 99999B
                # 的记录会让整批 500。
                for c in accepted:
                    skipped += 1
                    errors.append({"row": c["label"], "reason": f"记录写出失败：{e}"})
                continue
            prepared.append({
                "group": group, "accepted": accepted, "values": values,
                "price": price_cols["price"],
            })

        # ---- C3. 整块批量写入；失败回退逐组 SAVEPOINT 隔离 ----
        chunk_ok = False
        try:
            with db.begin_nested():
                result = db.execute(
                    insert(RecordORM).returning(RecordORM.id),
                    [p["values"] for p in prepared])
                record_ids = [int(res[0]) for res in result]
                if len(record_ids) != len(prepared):
                    raise RuntimeError("批量写入 records 返回的 id 数量不一致")
                holding_rows: list[dict] = []
                counter_targets: dict[str, int] = {}
                bkey = barcode_key(lib_id)
                for p, rid in zip(prepared, record_ids):
                    for c in p["accepted"]:
                        holding_rows.append(_insert_holding_values(c, rid, p["price"], now))
                    _add_counter_targets(counter_targets, p["group"], p["accepted"], lib_id, bkey)
                db.execute(insert(HoldingORM), holding_rows)
                if counter_targets:
                    db.execute(_RAISE_SEQ_SQL,
                               [{"key": k, "target": v} for k, v in counter_targets.items()])
            chunk_ok = True
        except SQLAlchemyError:
            chunk_ok = False

        if chunk_ok:
            imported += len(prepared)
            copies += sum(len(p["accepted"]) for p in prepared)
            for p in prepared:
                if p["group"]["bad_reasons"]:
                    forced.append({
                        "row": p["group"]["candidates"][0]["label"],
                        "reason": "；".join(p["group"]["bad_reasons"]),
                    })
            return

        # 整块失败：逐组 SAVEPOINT 重放，让真正有问题的那组单独失败（与旧口径一致）
        for p in prepared:
            group, accepted = p["group"], p["accepted"]
            if cancel_cb is not None:
                cancel_cb()
            try:
                with db.begin_nested():
                    orm = RecordORM(**p["values"])
                    db.add(orm)
                    db.flush()
                    for c in accepted:
                        db.add(HoldingORM(**_insert_holding_values(c, orm.id, p["price"], now)))
                    db.flush()
                    counter_targets = {}
                    _add_counter_targets(counter_targets, group, accepted, lib_id,
                                         barcode_key(lib_id))
                    if counter_targets:
                        db.execute(_RAISE_SEQ_SQL,
                                   [{"key": k, "target": v} for k, v in counter_targets.items()])
                imported += 1
                copies += len(accepted)
                if group["bad_reasons"]:
                    forced.append({
                        "row": accepted[0]["label"],
                        "reason": "；".join(group["bad_reasons"]),
                    })
            except (ValueError, MarcWriteError, DataError, IntegrityError) as e:
                for c in accepted:
                    skipped += 1
                    errors.append({"row": c["label"], "reason": str(e)})

    # 按输入行数大致分块（单组最多几十行，不会超过 CHUNK_SIZE 太多）
    chunk: list[dict] = []
    chunk_rows = 0
    done_rows = 0

    def after_chunk() -> None:
        """后台任务模式：分块提交 + 报进度/续租；同步路径无回调则保持整批单事务。"""
        nonlocal done_rows
        done_rows += chunk_rows
        if progress_cb is None and cancel_cb is None:
            return
        db.commit()
        if progress_cb is not None:
            progress_cb(done_rows, total_rows, snapshot())

    for group in prepared_groups:
        n = len(group["candidates"])
        if chunk and chunk_rows + n > CHUNK_SIZE:
            process_chunk(chunk)
            after_chunk()
            chunk = []
            chunk_rows = 0
        chunk.append(group)
        chunk_rows += n
    if chunk:
        process_chunk(chunk)
        after_chunk()

    # 操作日志：Core 批量 INSERT 绕过 ORM 事件，不会自动收集逐条明细，这里整批记一行
    # 汇总（与 ISO 直落图书库口径一致）；随本事务一起入 outbox。
    from ..core import oplog
    oplog.clear_entries()
    if imported:
        oplog.append_bulk(oplog.ACTION_IMPORT, library_id=lib_id, count=copies,
                          note=f"来源：发货清单；{imported} 种 / {copies} 册")

    db.commit()
    return snapshot()