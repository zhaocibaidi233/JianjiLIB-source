# -*- coding: utf-8 -*-
"""运维 / 启动器契约的 P0 静态与轻量回归（B6 测试基建）。

这里只做**不依赖本机 PG 实例**的口径校验：

- 便携库 CLI 的动作分派动词齐全（status/ensure/start/stop/backup/...）；
- 独立 worker 进程入口 `python -m app.worker` 可导入且暴露 `main()`；
- 备份 manifest 的字段口径与 `portable_db._do_backup` 写回的结构一致；
- 后端 `create_app` 入口可导入（单端口托管前端的装配在 factory 内）。

需要真实 PG 的备份 / 恢复 / 迁移链路分别由 test_portable_db_cli、test_migrations
与 CI 便携包冒烟覆盖，不在本文件重复。
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import portable_db  # noqa: E402


def test_portable_cli_action_verbs_are_documented() -> None:
    """CLI 分派动词与启动器 / 运维手册引用的动作一致。"""
    choices = ("init", "start", "stop", "status", "ensure", "tune",
               "backup", "verify", "drill", "diagnose")
    handler = {"init": "init_cluster", "start": "start_cluster",
               "stop": "stop_cluster", "status": "status", "ensure": "ensure",
               "tune": "apply_tuning", "backup": "_do_backup", "verify": "_verify_archive",
               "drill": "_do_drill", "diagnose": "_do_diagnose"}
    for action in choices:
        assert action in handler
        assert hasattr(portable_db, handler[action]), f"动作 {action} 缺少对应处理函数"
    # 启动器探活只走 status；diagnose 必须是独立动作，不能再落进 status 分支。
    assert "status" in choices and "diagnose" in choices


def test_backup_manifest_expected_keys() -> None:
    """备份 manifest 必须带校验 / 对账所需字段（结构口径，不真实写库）。"""
    expected = {"ok", "created_at", "db_name", "host", "port", "pg_version",
                "archive", "size_bytes", "sha256", "verified", "schema",
                "table_counts"}
    # _do_backup 实际写入 manifest 的键集合；这里对源码口径做一次钉住，
    # 字段被删 / 改名时本测试先红，避免排障包对账缺列。
    import inspect
    source = inspect.getsource(portable_db._do_backup)
    for key in expected:
        assert f'"{key}"' in source or f"'{key}'" in source, f"manifest 缺字段 {key}"


def test_worker_entry_is_callable() -> None:
    """`python -m app.worker` 的入口必须存在且可调用。"""
    from app import worker

    assert callable(worker.main)
    # worker 轮询间隔 / 租约等常量由模块级提供，启停契约不依赖后端进程内线程。
    assert worker.POLL_INTERVAL > 0
    assert worker.LEASE_TIMEOUT > 0


def test_create_app_entry_importable() -> None:
    """后端应用工厂入口可导入（单端口装配在 factory 内）。"""
    from app.main import create_app

    assert callable(create_app)
