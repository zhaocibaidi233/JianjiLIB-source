# -*- coding: utf-8 -*-
"""B1 后端编目核心规则与跨层契约回归（方案 P0/P1 条目）。

覆盖 B1 名下纯规则/契约层：ISBN 校验、清洗管线、质检规则、规范中心默认档、
801 来源保留、定价/卷册键/署名/游标/路由排序/导出公式中和、Excel 清单解析。
不依赖数据库的纯函数用例直接跑；需要 DB 的用例走 conftest 的 `db` 夹具。
"""
from __future__ import annotations

import base64

import pytest

from app.core import clean, isbn
from app.core.marc import Field, Record, Subfield
from app.core import validators as V


# ---------- ISBN ----------

def test_isbn_rejects_non_ascii_and_x_run():
    assert isbn.is_valid_10("XXXXXXXXXX") is False
    assert isbn.is_valid_13("9787111213826") is True
    # 上标 ² 等 Unicode 数字不能过校验，也不能让 to_13 崩 500
    assert isbn.is_valid_10("123456789²") is False


def test_isbn_to_13_does_not_raise_on_invalid():
    # 旧实现：is_valid_10 放行 X*10，to_13 对前 9 位 int() 抛 ValueError。
    assert isbn.to_13("XXXXXXXXXX") is None or not isbn.is_valid_13(isbn.to_13("XXXXXXXXXX") or "")


# ---------- 清洗管线 ----------

def test_split_title_keeps_middle_segment():
    main, sub, series = clean.split_title("第1辑.动物世界.经典丛书：副标题")
    assert main == "第1辑.动物世界"
    assert series == "经典丛书"


def test_normalize_price_removes_dup_code_and_rounds():
    assert clean.normalize_price("CNYCNYCNY29.80") == "CNY29.80"
    assert clean.normalize_price("USD12.345") == "USD12.35"
    assert clean.normalize_price("29.8") == "CNY29.80"


def test_normalize_price_does_not_guess_mixed_currency():
    # 两个不同币种码同时出现：不静默丢第二币种，原样放过交人工。
    assert clean.normalize_price("USD CNY 29.80") == "USD CNY 29.80"


def test_normalize_price_keeps_halfwidth_yen_as_is():
    # 半角 ¥ 中日通用，不能强标 CNY（日元误标风险）。
    assert clean.normalize_price("¥1500") == "¥1500"
    assert clean.normalize_price("￥29.8") == "CNY29.80"


def test_normalize_pub_date_rejects_bad_day_and_range():
    assert clean.normalize_pub_date("2020.2.31") == "2020.2"
    assert clean.normalize_pub_date("2020.4.31") == "2020.4"
    assert clean.normalize_pub_date("2020.4.30") == "2020.4.30"
    # 跨年代区间不拆成单条日期
    assert clean.normalize_pub_date("2020-2025") == "2020"


def test_clean_record_does_not_autofill_701():
    rec = Record(fields=[Field("200", "1", "0",
                               subfields=[Subfield("a", "题名"), Subfield("f", "欧阳校")])])
    stats = clean.clean_record(rec, migrate_pinyin=False)
    assert "author_701_added" not in stats
    assert not rec.get_fields("701")


def test_migrate_pinyin_keeps_multiple_a_values():
    rec = Record(fields=[Field("200", "1", "0", subfields=[
        Subfield("a", "题名"), Subfield("A", "ti"), Subfield("A", "ming")])])
    n = clean.migrate_pinyin_to_9(rec)
    assert n == 2
    f200 = rec.get_fields("200")[0]
    p9 = f200.get("9")
    assert p9 and "ti" in p9 and "ming" in p9


# ---------- 质检规则 ----------

def _run(rec):
    return [(f.rule_id, f.level, f.message) for f in V.validate(rec)]


def test_r2001_no_slash_warning_without_author():
    rec = Record(fields=[Field("200", "1", "0",
                               subfields=[Subfield("a", "题名"), Subfield("e", "副题")])])
    ids = [x[0] for x in _run(rec)]
    # 无责任者时不该报缺 '/'（旧实现仅凭 $e 存在就误报）
    assert "R2001" not in ids or not any("/" in x[2] for x in _run(rec) if x[0] == "R2001")


def test_r7001_checks_both_701_and_711():
    rec = Record(fields=[Field("200", "1", "0",
                               subfields=[Subfield("a", "题名"), Subfield("g", "某学会")])])
    assert any(x[0] == "R7001" for x in _run(rec))
    rec2 = Record(fields=[Field("200", "1", "0", subfields=[Subfield("a", "题名"), Subfield("g", "某学会")]),
                          Field("711", " ", " ", subfields=[Subfield("a", "某学会")])])
    assert not any(x[0] == "R7001" for x in _run(rec2))


def test_r2101_rejects_impossible_day():
    rec = Record(fields=[Field("210", " ", " ", subfields=[Subfield("d", "2020.2.31")])])
    assert any(x[0] == "R2101" for x in _run(rec))


def test_r0902_is_warning_not_error():
    rec = Record(fields=[Field("210", " ", " ",
                               subfields=[Subfield("a", "北京"), Subfield("a", "上海")])])
    hit = [x for x in _run(rec) if x[0] == "R0902"]
    assert hit and hit[0][1] == "WARNING"


def test_r0900_flags_bad_tag():
    rec = Record(fields=[Field("20", " ", " ")])
    assert any(x[0] == "R0900" for x in _run(rec))


# ---------- 规范中心默认档 ----------

def test_judgment_rules_default_off():
    from app.services.optimize import RULE_BY_ID
    for key in ("size_default", "binding_default", "split_title"):
        assert RULE_BY_ID[key].default_enabled is False, key


# ---------- 801 来源 ----------

def test_localize_preserves_original_801_and_adds_modifier():
    from app.services.localize import localize_record
    rec = Record(fields=[
        Field("200", "1", "0", subfields=[Subfield("a", "题名")]),
        Field("801", " ", "0", subfields=[Subfield("a", "CN"), Subfield("b", "NLC")]),
    ])
    localize_record(rec, agency="LOCAL")
    f801 = rec.get_fields("801")
    assert len(f801) == 2
    assert f801[0].get("b") == "NLC"          # 原始编目机构未被覆盖
    assert f801[1].ind2 == "2" and f801[1].get("b") == "LOCAL"


def test_next_control_no_has_wider_random_space():
    from app.services.localize import next_control_no
    a, b = next_control_no(), next_control_no()
    assert a != b and len(a) >= 18


# ---------- 定价 / 卷册键 / 署名 ----------

def test_pricing_skips_out_of_range_amount():
    from app.core.pricing import first_price
    fields = [{"tag": "010", "sf": [["d", "CNY99999999999"]]}]
    assert first_price(fields) is None
    ok = first_price([{"tag": "010", "sf": [["d", "CNY29.80"]]}])
    assert ok is not None and ok[1] == "CNY"


def test_volume_key_long_value_gets_deterministic_hash_suffix():
    from app.core.volume import normalize_volume_key
    k1 = normalize_volume_key("册" * 40, "名" * 40)
    k2 = normalize_volume_key("册" * 40, "名" * 41)
    assert len(k1) == 64 and len(k2) == 64
    assert k1 != k2


def test_operator_truncated_to_64():
    from app.core.operator import OPERATOR_MAX_LEN, operator_of

    class _State:
        display_name = "员" * 100
        username = None
        agent_name = None

    class _Req:
        state = _State()
        headers = {}

    name = operator_of(_Req())
    assert name is not None and len(name) == OPERATOR_MAX_LEN


# ---------- 配置 / 部署 / 游标 / 路由 ----------

def test_positive_int_zero_falls_back(monkeypatch):
    from app.core.config import reload_settings
    monkeypatch.setenv("JIANJI_RECORDS_PAGE_SIZE", "0")
    s = reload_settings()
    assert s.records_page_size == 20
    monkeypatch.delenv("JIANJI_RECORDS_PAGE_SIZE")


def test_deployment_empty_host_not_loopback():
    from app.core.deployment import is_loopback_host
    assert is_loopback_host("") is False
    assert is_loopback_host("::ffff:127.0.0.1") is True
    assert is_loopback_host("127.0.0.1") is True


def test_cursor_upper_bound_rejected():
    from fastapi import HTTPException
    from app.services.paging import CURSOR_MAX, decode_cursor, encode_cursor
    assert decode_cursor(encode_cursor(123)) == 123
    big = base64.urlsafe_b64encode(str(CURSOR_MAX + 1).encode()).decode()
    with pytest.raises(HTTPException):
        decode_cursor(big)


def test_route_sort_static_before_wildcard():
    from app.core.route_meta import _route_sort_key
    static = (None, None, None, "/api/records/export")
    wild = (None, None, None, "/api/records/{record_id}")
    assert _route_sort_key(static) < _route_sort_key(wild)


def test_common_neutralizes_newline_and_leading_space():
    from app.api.common import neutralize_formulas

    class _Cell:
        def __init__(self, value):
            self.value = value
            self.data_type = "n" if not isinstance(value, str) else "s"

    class _Ws:
        worksheets = [type("W", (), {"_writer": None, "iter_rows":
                                     lambda self: [[_Cell("\n=HYPERLINK(1)"), _Cell("  leading")]]})()]
    fixed = neutralize_formulas(_Ws())
    assert fixed == 2


# ---------- Excel 清单 ----------

def test_excel_registers_subject_field():
    from app.io.excel import FIELD_BY_KEY, DELIVERY_COLUMNS
    assert "subject" in FIELD_BY_KEY
    assert DELIVERY_COLUMNS["主题词"] == "subject"


def test_excel_summary_only_marker_words():
    from app.io.excel import DeliveryRow
    # 缺 ISBN/题名但有作者/出版社：不再被静默当汇总行
    row = DeliveryRow(author="张三", publisher="某社", price="CNY29.80")
    assert row.is_summary_row is False
    summary = DeliveryRow(seq="合计")
    assert summary.is_summary_row is True
