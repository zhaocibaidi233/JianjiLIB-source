# -*- coding: utf-8 -*-
r"""迁移一致性校验（BE-04）。

在一个已升级到 head 的临时 / 测试库上执行：

1. `alembic upgrade head`（幂等，确保库结构与迁移脚本一致）；
2. `alembic check`：把 ORM 模型元数据（`app.models` 注册进 `Base.metadata`）与
   库结构比对，存在漂移（模型改了但没补迁移、或迁移与模型不一致）即非零退出。

## 用法

    set JIANJI_DATABASE_URL=postgresql+psycopg2://postgres@127.0.0.1:55460/jianji
    backend\.venv\Scripts\python.exe backend\scripts\check_migrations.py

也可用 `--db-url` 传入连接串（优先于环境变量）。

## 退出码

- 0：迁移与模型一致；
- 1：检测到漂移，或 alembic 命令失败（详见输出）。

本脚本只做检测，不修改模型、不补迁移脚本；漂移需要后端线在
`backend/app/models` 与 `backend/migrations/versions` 上处理。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=str(BACKEND_ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=600,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="迁移一致性校验（alembic check）")
    parser.add_argument("--db-url", default="", help="PostgreSQL 连接串（缺省读 JIANJI_DATABASE_URL）")
    args = parser.parse_args(argv)

    db_url = args.db_url or os.environ.get("JIANJI_DATABASE_URL", "")
    if not db_url:
        print("ERROR: 需要 JIANJI_DATABASE_URL 或 --db-url 指向一个测试库。", file=sys.stderr)
        return 1

    env = os.environ.copy()
    env["JIANJI_DATABASE_URL"] = db_url
    env["PYTHONPATH"] = str(BACKEND_ROOT)

    # 1) 先把库升级到 head（幂等），保证比对基线是最新迁移。
    upgrade = _run([sys.executable, "-m", "alembic", "upgrade", "head"], env)
    if upgrade.returncode != 0:
        print("alembic upgrade head 失败：", file=sys.stderr)
        print((upgrade.stderr or upgrade.stdout).strip()[-2000:], file=sys.stderr)
        return 1

    # 2) 模型 vs 库结构漂移检查。
    check = _run([sys.executable, "-m", "alembic", "check"], env)
    output = (check.stdout or "") + (check.stderr or "")
    if check.returncode != 0:
        print("迁移一致性校验未通过（ORM 模型与库结构存在漂移）：", file=sys.stderr)
        print(output.strip()[-3000:], file=sys.stderr)
        print("\n处理建议：在 backend/app/models 调整模型后，用 alembic autogenerate "
              "生成迁移脚本并核对；迁移与模型必须一并提交。", file=sys.stderr)
        return 1

    print("迁移一致性校验通过：模型与 head 迁移一致。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
