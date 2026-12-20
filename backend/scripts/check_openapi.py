# -*- coding: utf-8 -*-
r"""OpenAPI 与前端类型漂移校验（BE-04）。

做两件事，任一漂移即非零退出：

1. 重新生成后端 OpenAPI（`app.main.app.openapi()`），与仓库 `backend/openapi.json`
   做 JSON 语义比对；
2. 用重新生成的 OpenAPI 跑 `openapi-typescript`，与仓库
   `frontend/src/lib/api-types.ts` 做文本比对。

> 本脚本**只读** `backend/openapi.json` 与 `frontend/src/lib/api-types.ts`，不重写它们。
> 漂移应由对应负责方重新生成：后端改了接口先更新 `backend/openapi.json`
> （`npm run gen:openapi`），前端再 `npm run gen:types`。

## 用法

    backend\.venv\Scripts\python.exe backend\scripts\check_openapi.py

可选环境变量：
- `JIANJI_DATABASE_URL`：导入 app 时使用的连接串（仅建引擎，不实际连库）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
FRONTEND_ROOT = REPO_ROOT / "frontend"
COMMITTED_OPENAPI = BACKEND_ROOT / "openapi.json"
COMMITTED_TYPES = FRONTEND_ROOT / "src" / "lib" / "api-types.ts"


def _normalize(data: object) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False, indent=1)


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _method_query_params(method: dict) -> set[str]:
    """抽取某个接口方法声明的 query 参数名。"""
    return {p.get("name") for p in method.get("parameters", [])
            if p.get("in") == "query" and p.get("name")}


def _compare_openapi(generated: dict, committed: dict) -> list[str]:
    """返回 openapi 漂移描述列表；空列表表示一致。

    除路径 / 模型名外，还比对每个路径下的 HTTP 方法集合与方法级 query 参数，
    避免只对路径名、漏判「接口改了方法或加了查询参数」的漂移。
    """
    problems: list[str] = []
    gen_paths = set(generated.get("paths", {}))
    disk_paths = set(committed.get("paths", {}))
    for p in sorted(gen_paths - disk_paths):
        problems.append(f"OpenAPI 多出路径（仓库 openapi.json 缺失）：{p}")
    for p in sorted(disk_paths - gen_paths):
        problems.append(f"OpenAPI 已删路径（仓库 openapi.json 仍有）：{p}")

    for p in sorted(gen_paths & disk_paths):
        gen_methods = {k: v for k, v in generated["paths"][p].items()
                       if k in ("get", "post", "put", "patch", "delete", "head", "options")}
        disk_methods = {k: v for k, v in committed["paths"][p].items()
                        if k in ("get", "post", "put", "patch", "delete", "head", "options")}
        for m in sorted(set(gen_methods) - set(disk_methods)):
            problems.append(f"路径 {p} 多出方法 {m.upper()}（仓库 openapi.json 缺失）")
        for m in sorted(set(disk_methods) - set(gen_methods)):
            problems.append(f"路径 {p} 已删方法 {m.upper()}（仓库 openapi.json 仍有）")
        for m in sorted(set(gen_methods) & set(disk_methods)):
            gen_params = _method_query_params(gen_methods[m])
            disk_params = _method_query_params(disk_methods[m])
            for q in sorted(gen_params - disk_params):
                problems.append(f"{p} {m.upper()} 多出 query 参数 `{q}`（仓库缺失）")
            for q in sorted(disk_params - gen_params):
                problems.append(f"{p} {m.upper()} 已删 query 参数 `{q}`（仓库仍有）")

    gen_schemas = generated.get("components", {}).get("schemas", {})
    disk_schemas = committed.get("components", {}).get("schemas", {})
    for s in sorted(set(gen_schemas) - set(disk_schemas)):
        problems.append(f"OpenAPI 多出模型（仓库缺失）：{s}")
    for s in sorted(set(disk_schemas) - set(gen_schemas)):
        problems.append(f"OpenAPI 已删模型（仓库仍有）：{s}")
    for s in sorted(set(gen_schemas) & set(disk_schemas)):
        if _normalize(gen_schemas[s]) != _normalize(disk_schemas[s]):
            problems.append(f"模型定义不一致：{s}")
    return problems


def _typescript_bin() -> Path:
    bin_dir = FRONTEND_ROOT / "node_modules" / ".bin"
    if os.name == "nt":
        candidate = bin_dir / "openapi-typescript.cmd"
        if candidate.exists():
            return candidate
    candidate = bin_dir / "openapi-typescript"
    if candidate.exists():
        return candidate
    raise FileNotFoundError(
        "未找到 openapi-typescript，请先在 frontend 目录执行 npm ci / npm install。")


def _run_typescript(openapi_file: Path, out_file: Path, env: dict | None = None) -> None:
    tool = _typescript_bin()
    proc = subprocess.run(
        [str(tool), str(openapi_file), "-o", str(out_file)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=300, env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "openapi-typescript 生成失败：\n" + (proc.stderr or proc.stdout)[-2000:])


def _compare_types(gen_types: Path, committed_types: Path) -> list[str]:
    problems: list[str] = []
    gen_lines = gen_types.read_text(encoding="utf-8").splitlines()
    disk_lines = committed_types.read_text(encoding="utf-8").splitlines()
    if len(gen_lines) != len(disk_lines):
        problems.append(
            f"前端类型行数不一致：生成 {len(gen_lines)} 行，仓库 {len(disk_lines)} 行。")
    # 逐行找首个差异位置，便于定位。
    for i, (a, b) in enumerate(zip(gen_lines, disk_lines)):
        if a != b:
            problems.append(f"类型首处差异在第 {i + 1} 行：")
            problems.append(f"  生成：{a.strip()[:160]}")
            problems.append(f"  仓库：{b.strip()[:160]}")
            break
    return problems


def main() -> int:
    env = os.environ.copy()
    env.setdefault("JIANJI_DATABASE_URL",
                   "postgresql+psycopg2://postgres@127.0.0.1:5432/jianji")
    sys.path.insert(0, str(BACKEND_ROOT))

    from app.main import app  # noqa: E402

    generated_openapi = app.openapi()

    if not COMMITTED_OPENAPI.exists():
        print(f"ERROR: 仓库缺少 {COMMITTED_OPENAPI.relative_to(REPO_ROOT)}", file=sys.stderr)
        return 1
    committed_openapi = _load_json(COMMITTED_OPENAPI)

    problems: list[str] = []
    problems.extend(_compare_openapi(generated_openapi, committed_openapi))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        tmp_openapi = tmp_dir / "openapi.json"
        tmp_types = tmp_dir / "api-types.gen.ts"
        tmp_openapi.write_text(
            json.dumps(generated_openapi, ensure_ascii=False, indent=1),
            encoding="utf-8")
        _run_typescript(tmp_openapi, tmp_types, env)
        problems.extend(_compare_types(tmp_types, COMMITTED_TYPES))

    if problems:
        print("OpenAPI / 前端类型校验未通过：", file=sys.stderr)
        for item in problems:
            print(" - " + item, file=sys.stderr)
        print("\n处理建议：", file=sys.stderr)
        print("  1. 后端接口变更后，在 frontend 目录执行 `npm run gen:openapi` "
              "刷新 backend/openapi.json；", file=sys.stderr)
        print("  2. 再执行 `npm run gen:types` 刷新 frontend/src/lib/api-types.ts；",
              file=sys.stderr)
        print("  3. 两个文件随对应代码一并提交。", file=sys.stderr)
        return 1

    print("OpenAPI 与前端类型校验通过：openapi.json 与 api-types.ts 均为最新。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
