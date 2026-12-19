# -*- coding: utf-8 -*-
"""portable_db.py 命令行分派回归：status 不能落进 diagnose 分支。

OPS-05 加入 diagnose 时把原来的 `else: status(...)` 改成了 `else: diagnose(...)`，
`status` 动作随之掉进 diagnose：诊断要跑 psql（需要口令，而启动器探活
`PortableDbRunning()` 调 status 时不带口令），Windows 上 psql 会卡在密码提示
直到 60 秒超时——表现为「内置库已在运行时点启动要白等 30 秒」。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import portable_db  # noqa: E402


def test_cli_status_action_dispatches_to_status_not_diagnose(
    tmp_path: Path, capsys
) -> None:
    # 空的临时目录：未初始化 → status() 不调用任何 pg 工具，直接返回 running=False
    code = portable_db.main(["status", "--data-dir", str(tmp_path), "--port", "59999"])
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert code == 0
    assert payload["ok"] is True
    assert payload["action"] == "status"
    assert payload["running"] is False
    assert payload["initialized"] is False
    # diagnose 分支才会带上的字段，出现说明又走错了
    assert "db_name" not in payload
    assert "settings" not in payload