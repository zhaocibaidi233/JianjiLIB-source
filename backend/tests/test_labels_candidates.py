# -*- coding: utf-8 -*-
"""书标候选 + 书标样式字段白名单：支持「四角号」（record 905$S → four_corner → fourCorner）。

- 候选接口每册带 `four_corner`（取首条 905$S 的非空值；没有则为 null）；
- 书标字段白名单 `LABEL_FIELD_KEYS` 含 `fourCorner`，归一化后不丢项；
- 白名单外的未知字段仍被丢弃（保持原防注入口径）。
"""
from __future__ import annotations

from app.api.labels import label_candidates, router as labels_router
from app.schemas import LabelCandidateItem, LabelCandidateResult
from app.services import settings as svc
from conftest import make_library, make_record


def _call(db, **kw):
    params = dict(
        library_id=None, record_ids=None, created_from=None, created_to=None,
        barcode_prefix=None, barcode_from=None, barcode_to=None, keyword=None,
        location=None, class_no=None, limit=500,
    )
    params.update(kw)
    return label_candidates(db=db, **params)


def test_candidates_route_has_response_model():
    """候选接口挂上 response_model，OpenAPI/前端类型才包含 four_corner 等字段。"""
    route = next(r for r in labels_router.routes if r.path == "/labels/candidates")
    assert route.response_model is LabelCandidateResult
    assert "four_corner" in LabelCandidateItem.model_fields


def test_four_corner_field_in_whitelist():
    assert "fourCorner" in svc.LABEL_FIELD_KEYS
    item = svc._normalize_item({"kind": "field", "key": "fourCorner", "pt": 14, "bold": False})
    assert item == {"kind": "field", "key": "fourCorner", "pt": 14, "bold": False}
    assert svc._normalize_item({"kind": "field", "key": "noSuchField"}) is None


def test_candidates_include_four_corner(db):
    lib = make_library(db)
    with_fc, h_fc = make_record(db, lib.id, title="有四角号", barcode="FC0001")
    with_fc.fields = list(with_fc.fields) + [{"tag": "905", "sf": [["S", " 1022 "], ["Z", "A12"]]}]
    no_fc, h_no = make_record(db, lib.id, title="无四角号", barcode="FC0002")
    no_fc.fields = list(no_fc.fields) + [{"tag": "905", "sf": [["S", "   "]]}]
    db.flush()

    res = _call(db, library_id=lib.id)
    by_holding = {item["holding_id"]: item for item in res["items"]}
    assert by_holding[h_fc.id]["four_corner"] == "1022"
    assert by_holding[h_no.id]["four_corner"] is None
    # 既有字段不受影响
    assert by_holding[h_fc.id]["barcode"] == "FC0001"
    assert by_holding[h_fc.id]["title"] == "有四角号"