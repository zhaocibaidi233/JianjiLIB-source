"""rebuild 905 after holding locations were normalized

Revision ID: b2e6f4a9c7d1
Revises: a8d4e2f6c0b1
Create Date: 2026-10-23

前三个清洗迁移直接改了 holdings.location / records.shelf_no，但没有动书目里的
905。905$a 是馆藏地点、905$c 是排架号，必须按新的馆藏表重建，否则 ISO/MARC
导出仍会把旧地点里的架位号重复带出。这里统一按现行规则重建所有记录的 905。

⚠️ 解耦口径（与现行 app 代码）：

- 早期版本直接 `from app.services.batch import remove_holdings_sync`，而该函数经
  `record_projection.rebuild_905` 走 ORM：`db.get(RecordORM, ...)` / `HoldingORM`
  会映射**当前模型**的全部列（含本迁移之后才加的 `extra_905`、`marc_extras`、
  holdings 册级 `shelf_no`/`volume` 等）。空库 0 行绕过，老库非空升级到这一步就会
  报 `UndefinedColumn`。
- 这里改为**迁移内自包含**：只用 #21 时已存在的基线列（records.leader/fields/
  marc_raw/shelf_no/volume/class_no，holdings.record_id/location/barcode/call_no/
  status），纯 SQL + 标准库 `json`，配合 `app.core.marc` 的纯函数序列化。
  不导入 `app.services.*` / ORM 模型，避免把后续演进的表结构绑进这条历史迁移。
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

revision = "b2e6f4a9c7d1"
down_revision = "a8d4e2f6c0b1"
branch_labels = None
depends_on = None

#: 我方登记的 905 扩展子字段（与 app/services/record_projection.py 的
#: EXTRA_905_CODES 一致）；重建时原样搬运，不随 905 一起丢掉。
_EXTRA_CODES = ("Z", "S")
#: 在架状态（与 models 的 STATUS_AVAILABLE 同值）；905 只收在架册。
_ACTIVE_STATUS = "AVAILABLE"


def _rebuild_record(record_id, leader, fields, marc_raw, shelf_no, volume, class_no):
    """单条记录的 905 重建；返回写回 records 的字段字典。

    只读取 #21 已存在的基线列；册级 shelf_no/volume 此时还不是列，按种级
    records.shelf_no/volume 处理。
    """
    from app.core.callno import parse_call_no
    from app.core.marc import (
        Field,
        MarcWriteError,
        Record,
        record_to_iso,
    )

    if isinstance(fields, str):
        fields = json.loads(fields)

    # 先抽出既有 905 的 $Z/$S 扩展子字段（保序去重），其余字段原样保留。
    extras: list[tuple[str, str]] = []
    kept: list[dict] = []
    for item in fields:
        if item.get("tag") == "905":
            for code, value in item.get("sf", []):
                value = (value or "").strip()
                if value and code in _EXTRA_CODES and (code, value) not in extras:
                    extras.append((code, value))
        else:
            kept.append(item)

    bind = op.get_bind()
    holdings = bind.execute(
        sa.text(
            "SELECT location, barcode, call_no FROM holdings "
            "WHERE record_id = :rid AND status = :status ORDER BY id"
        ),
        {"rid": record_id, "status": _ACTIVE_STATUS},
    ).fetchall()

    new_905: list[Field] = []
    for index, (location, barcode, call_no) in enumerate(holdings):
        f = Field("905", " ", " ")
        if location:
            f.add("a", location)
        if barcode:
            f.add("b", barcode)
        if (shelf_no or "").strip():
            f.add("c", shelf_no.strip())
        class_part, book_part, _ = parse_call_no(call_no or "")
        d = class_part or (class_no or "").strip()
        if d:
            f.add("d", d)
        if book_part:
            f.add("e", book_part)
        if call_no:
            f.add("s", call_no)
        if (volume or "").strip():
            f.add("v", volume.strip())
        if index == 0:
            for code, value in extras:
                f.add(code, value)
        new_905.append(f)

    rec = Record.from_json(json.dumps(kept, ensure_ascii=False))
    rec.fields.extend(new_905)
    # 按 tag 稳定归位（905 应在 801 之后、909 之前）；record_to_iso 内部也会排序。
    rec.fields.sort(key=lambda x: x.tag)

    try:
        new_marc = record_to_iso(rec, encoding="gbk")
    except MarcWriteError:
        new_marc = record_to_iso(rec, encoding="utf-8")

    return {
        "fields": json.loads(rec.to_json()),
        "marc_raw": new_marc,
        "shelf_no": shelf_no,
        "volume": volume,
        "id": record_id,
    }


def upgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, leader, fields, marc_raw, shelf_no, volume, class_no "
            "FROM records"
        )
    ).fetchall()

    for record_id, leader, fields, marc_raw, shelf_no, volume, class_no in rows:
        values = _rebuild_record(
            record_id, leader, fields, marc_raw, shelf_no, volume, class_no)
        # 裸 SQL 绑定 jsonb 必须给 JSON 文本（psycopg2 不能直接 adapt dict/list）；
        # 这里再序列化一次，避免 `can't adapt type 'dict'`。
        values["fields"] = json.dumps(values["fields"], ensure_ascii=False)
        bind.execute(
            sa.text(
                """
                UPDATE records
                   SET fields = CAST(:fields AS jsonb),
                       marc_raw = :marc_raw,
                       shelf_no = :shelf_no,
                       volume = :volume
                 WHERE id = :id
                """
            ),
            values,
        )

    print(f"[location-clean] 重建 {len(rows)} 条书目的 905")


def downgrade() -> None:
    # 905 已按标准布局重建；回退会重新引入旧地点的重复架位号。
    pass
