# -*- coding: utf-8 -*-
"""随包内置数据文件完整性测试。

`cn_marc_fields.json` 与 `vendor_dicts.json` 是后端随包发布的数据文件，缺失时
`/api/marc-fields` 会直接 500、字典候选会全部变空。这里守住文件存在、口径一致、
关键字段/字典非空，避免打包或忽略规则再次漏掉。
"""
from __future__ import annotations

from app.io.iso import target_field_options
from app.services import dictionaries as dicts
from app.services import marc_fields as mf


def test_cn_marc_fields_bundled_and_consistent():
    data = mf.load()
    fields = data.get("fields") or []
    assert data.get("count") == len(fields) == 106
    tags = [f["tag"] for f in fields]
    assert len(tags) == len(set(tags))
    assert {"001", "005", "010", "100", "101", "200", "205", "210", "215",
            "225", "300", "330", "410", "461", "510", "606", "690",
            "701", "702", "711", "801", "905"} <= set(tags)
    for tag in ("101", "200", "215", "690"):
        assert mf.required(tag) is True
    for tag in ("001", "005"):
        assert mf.is_control(tag) is True
    assert mf.field_name("200") == "题名与责任说明"
    assert mf.subfield_name("200", "a") == "正题名"
    assert mf.field_name("905") == "馆藏信息"
    assert mf.all_subfields()


def test_vendor_dicts_bundled_and_non_empty():
    assert len(dicts._builtin("responsibility")) == 22
    for key in ("languages", "item_types", "acquisition", "payment"):
        items = dicts._builtin(key)
        assert items, f"内置字典 {key} 为空"
        assert all(item.get("code") and item.get("name") for item in items)
    assert dicts.sys_dict("阅览室")


def test_iso_target_fields_include_dictionary_subfields():
    options = {item["key"] for item in target_field_options()}
    assert {"200$a", "606$x", "801$b", "905$s", "905$Z", "905$S"} <= options
