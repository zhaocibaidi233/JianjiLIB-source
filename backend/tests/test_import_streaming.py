# -*- coding: utf-8 -*-
"""BE-07 导入流式化：分片落盘、按类型上限、解析内存水位。"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile

from app.api.import_export import limit_for, save_upload_to_temp
from tests.bench_import_memory import parse_sample


def test_save_upload_streams_to_disk(tmp_path: Path):
    """上传分片落盘：内容完整保留，不依赖整块读入内存。"""
    payload = b"ISO2709-" * 1024 * 64  # 64 KB
    upload = UploadFile(filename="sample.iso", file=BytesIO(payload))
    path = save_upload_to_temp(upload, "iso", tmp_path, target_name="sample.bin")

    assert path.exists()
    assert path.read_bytes() == payload


def test_oversize_upload_rejected_413(tmp_path: Path):
    """超过类型上限：413 + 清晰提示，半截文件删除。"""
    # 把 ISO 上限临时压到 1 KB，构造 2 KB 载荷。
    payload = b"x" * 2048
    upload = UploadFile(filename="big.iso", file=BytesIO(payload))

    import app.api.import_export as ie
    original = ie._UPLOAD_LIMITS["iso"]
    ie._UPLOAD_LIMITS["iso"] = 1024
    try:
        with pytest.raises(Exception) as exc:
            save_upload_to_temp(upload, "iso", tmp_path, target_name="big.bin")
        status = getattr(exc.value, "status_code", None)
        assert status == 413
        assert "上限" in str(exc.value.detail)
    finally:
        ie._UPLOAD_LIMITS["iso"] = original
    assert not (tmp_path / "big.bin").exists()


def test_per_type_limits_are_set():
    """ISO 档大于 xlsx 档；未知类型退回默认。"""
    assert limit_for("iso") > limit_for("xlsx")
    assert limit_for("unknown") == limit_for("iso")


def test_parse_memory_peak_within_budget():
    """合成 500 条 ISO 解析：条数一致，峰值在预算内（120 MB，留足 C 层缓冲余量）。"""
    records, errors, peak = parse_sample(500)
    assert len(records) == 500
    assert errors == 0
    assert peak < 120 * 1024 * 1024, f"解析峰值 {peak / 1024 / 1024:.1f} MB 超预算"
