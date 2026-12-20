# -*- coding: utf-8 -*-
"""能力（capability）登记表与权限模块表的逐项比对。

`core/capabilities.py` 自称「纯数据 + 纯函数」，不 import `perm`；两张表是否一致
只能由测试钉住：少一个模块键、多一个未使用能力、读档能力跑到写档，都会在这里红。
"""
from __future__ import annotations

import pytest

from app.core import capabilities as caps
from app.core import perm


def test_module_capabilities_cover_every_module_key():
    """能力表必须覆盖权限表的每一个模块键（不增不减）。"""
    assert set(caps.MODULE_CAPABILITIES) == set(perm.MODULE_KEYS)


def test_capability_names_are_closed_set():
    """每个模块登记的能力都来自 CAPABILITIES，且 CAPABILITIES 全部有归属。"""
    used = set().union(*map(set, caps.MODULE_CAPABILITIES.values()))
    assert used == set(caps.CAPABILITIES)
    assert caps.READ_CAPABILITIES <= set(caps.CAPABILITIES)


def test_read_capabilities_are_subset_of_write():
    """写档包含读档：`capabilities_for(write) ⊇ capabilities_for(read)`。"""
    for module in caps.MODULE_CAPABILITIES:
        assert caps.capabilities_for(module, "read") <= caps.capabilities_for(module, "write")


def test_write_tier_only_carries_read_and_write_capabilities():
    for module in caps.MODULE_CAPABILITIES:
        read = caps.capabilities_for(module, "read")
        write = caps.capabilities_for(module, "write")
        assert read == {c for c in write if c in caps.READ_CAPABILITIES}
        assert all(caps.level_for_capability(c) == "read" for c in read)


def test_unknown_module_or_level_raises():
    with pytest.raises(ValueError):
        caps.capabilities_for("not-a-module", "read")
    with pytest.raises(ValueError):
        caps.capabilities_for("records", "admin")


def test_has_capability_and_level_mapping():
    assert caps.has_capability("records", "write", "catalog.record.write") is True
    assert caps.has_capability("records", "read", "catalog.record.write") is False
    assert caps.has_capability("labels", "read", "catalog.item.read") is True
    assert caps.has_capability("settings", "read", "admin.settings.read") is True
    assert caps.has_capability("settings", "read", "admin.settings") is False
    with pytest.raises(ValueError):
        caps.has_capability("records", "read", "catalog.unknown")
    with pytest.raises(ValueError):
        caps.level_for_capability("catalog.unknown")


@pytest.mark.parametrize("capability", sorted(caps.CAPABILITIES))
def test_level_for_capability_is_read_or_write(capability: str):
    assert caps.level_for_capability(capability) in ("read", "write")