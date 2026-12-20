# -*- coding: utf-8 -*-
"""错误提示翻译的回归测试。"""
from __future__ import annotations

import pytest

from app.core.error_text import friendly_error


@pytest.mark.parametrize(
    ("raw", "needle"),
    [
        ("[Errno 2] No such file or directory: 'C:\\\\x\\\\backend\\\\.job-data\\\\1.bin'", "重新选择原文件"),
        ("[Errno 13] Permission denied: 'a.xlsx'", "权限"),
        ("[Errno 28] No space left on device", "磁盘空间不足"),
        ("File is not a zip file", "Excel"),
        ("openpyxl does not support old .xls format", "格式不受支持"),
        ("'gbk' codec can't decode byte 0x81", "UTF-8"),
        ('Expecting value: line 1 column 1 (char 0)', "无法解析"),
        ("list index out of range", "缺少必要的列或行"),
        ("connection to server at \"127.0.0.1\" failed: Connection refused", "连接异常"),
    ],
)
def test_friendly_error_translates_common_english_errors(raw, needle):
    out = friendly_error(raw)
    assert "Errno" not in out and "No such file" not in out
    assert needle in out


def test_friendly_error_keeps_chinese_detail_unchanged():
    assert friendly_error("表格缺少 ISBN 列，请检查列映射") == "表格缺少 ISBN 列，请检查列映射"


def test_friendly_error_unknown_english_has_safe_fallback():
    out = friendly_error("KeyError: 'magic_internal_thing'")
    assert out and "处理失败" in out
    assert "KeyError" not in out
