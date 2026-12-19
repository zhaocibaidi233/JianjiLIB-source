# 后端 / 前端 CI 与一致性校验（BE-03 / BE-04）

本文档说明仓库的 CI 流水线结构、本地复现方式，以及 BE-04 两项一致性校验
（迁移 / OpenAPI）的当前基线状态。

## 1. 流水线总览

| Workflow | 文件 | 触发 | 运行环境 |
| --- | --- | --- | --- |
| 主 CI | `.github/workflows/ci.yml` | push 到 `main`、所有 Pull Request | Ubuntu 22.04 |
| 便携包冒烟 | `.github/workflows/portable-smoke.yml` | Release 发布、手动 `workflow_dispatch` | Windows |

主 CI 内 `backend` 与 `frontend` 两个 job 并行执行，互不依赖。

### 1.1 后端 job（`backend`）

- **服务**：`postgres:17-alpine` 容器，环境变量 `POSTGRES_USER=postgres`、
  `POSTGRES_PASSWORD=postgres`、`POSTGRES_DB=jianji`，端口 `5432`，带 `pg_isready`
  健康检查。
- **连接串**：`JIANJI_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/jianji`。
  与 `backend/tests/conftest.py` 的约定一致：设置了该变量就直连，夹具不再自行起
  临时 PG；会话级夹具内部执行 `alembic upgrade head` 建表/迁移。
- **依赖安装**：`pip install -r requirements.lock.txt`，再补装开发校验工具
  `pytest==9.2.0`、`ruff==0.17.8`（这两个工具未并入运行时 lock，见 §5 注意事项）。
- **步骤**：
  1. `ruff check .`（F 规则，配置见 `backend/pyproject.toml`）；
  2. `pytest -q`；
  3. `python scripts/check_migrations.py` —— 迁移一致性校验（BE-04）；
  4. `python scripts/check_openapi.py` —— OpenAPI / 前端类型漂移校验（BE-04）。

### 1.2 前端 job（`frontend`）

- `actions/setup-node@v4`，Node 20，npm 缓存依赖 `frontend/package-lock.json`。
- **步骤**：`npm ci` → `npm run typecheck`（vue-tsc）→ `npm test`（vitest）→
  `npm run build`（vite）。

### 1.3 便携包冒烟 job（`smoke`，条件化）

`scripts/verify-portable.ps1` 需要已打包好的便携包 Stage，内含
`runtime/python/python.exe`、`runtime/pgsql/bin/postgres.exe`、
`backend/scripts/portable_db.py`。**源码仓不含 Windows 运行时**，因此本 job 不进入
push/PR 主 CI：

- Release 发布：自动下载最新 Release 的 `*.zip` 解压到 `portable/` 后执行；
- 手动触发：可填便携包 zip 直链下载，或在 Stage 目录预置解压产物；
- Stage 缺失任一前置文件时，job 打印跳过说明并以 `exit 0` 结束（不判失败）。

冒烟脚本起独立临时 PG（55439）与临时后端（55440），请求 `/api/health`，要求
`status=ok && db=true && schema_ok=true`，结束后自行清理临时目录与进程。

## 2. 一致性校验脚本（BE-04）

### 2.1 迁移一致性：`backend/scripts/check_migrations.py`

- 前置：`JIANJI_DATABASE_URL`（或 `--db-url`）指向一个测试库。
- 流程：先 `alembic upgrade head`（幂等），再 `alembic check`，把 ORM 模型元数据
  与库结构比对；存在漂移（模型改了没补迁移、或迁移与模型不一致）即非零退出。
- 退出码：`0` 一致；`1` 检测到漂移或 alembic 命令失败。
- 边界：脚本**只检测**，不修改模型、不补迁移脚本；漂移需后端线在
  `backend/app/models` 与 `backend/migrations/versions` 处理。

### 2.2 OpenAPI / 前端类型：`backend/scripts/check_openapi.py`

- 重新生成后端 OpenAPI（`app.main.app.openapi()`），与仓内 `backend/openapi.json`
  做 JSON 语义比对（路径增删、模型增删、模型体差异）。
- 再用 openapi-typescript 由重新生成的 OpenAPI 生成临时 TS，与仓内
  `frontend/src/lib/api-types.ts` 比对（行数 + 首个差异位置）。
- 任一漂移即非零退出。脚本**只读**上述两个受保护文件，不重写。
- 漂移处置（由对应负责方执行）：
  1. 后端接口变更后，在 `frontend/` 目录执行 `npm run gen:openapi` 刷新
     `backend/openapi.json`；
  2. 再执行 `npm run gen:types` 刷新 `frontend/src/lib/api-types.ts`；
  3. 两个文件随对应代码一并提交。

## 3. 本地复现命令

以下命令在仓库根目录、Windows PowerShell 下执行；后端 venv 为
`backend/.venv/Scripts/python.exe`。临时 PG 使用端口 55460（避开后端线在用的
55432、冒烟脚本的 55439/55440），结束后需停止并清理。

### 3.1 准备临时 PostgreSQL（可选；pytest 未设连接串时 conftest 会自动起便携 PG）

```powershell
$pgBin = "C:\Users\mushi\Doubao\chats\2026-12-19\new-chat\JianjiLIB\runtime\pgsql\bin"
$data  = Join-Path $env:TEMP "jianji-ci-pg"
& "$pgBin\initdb.exe" -D $data -U postgres --auth=trust -E UTF8 --locale=C --no-sync
& "$pgBin\postgres.exe" -D $data -p 55460 -c listen_addresses=127.0.0.1
# 另起会话建库：
& "$pgBin\createdb.exe" -h 127.0.0.1 -p 55460 -U postgres jianji
```

连接串：`postgresql+psycopg2://postgres@127.0.0.1:55460/jianji`。

### 3.2 后端校验

```powershell
$env:JIANJI_DATABASE_URL = "postgresql+psycopg2://postgres@127.0.0.1:55460/jianji"
cd backend

# Lint（F 规则）
.venv\Scripts\python.exe -m ruff check .

# 测试
.venv\Scripts\python.exe -m pytest -q

# 迁移一致性
.venv\Scripts\python.exe scripts\check_migrations.py

# OpenAPI / 前端类型漂移
.venv\Scripts\python.exe scripts\check_openapi.py
```

### 3.3 前端校验

```powershell
cd frontend
npm ci
npm run typecheck
npm test
npm run build
```

## 4. 当前基线实测状态（2026-12-19）

| 校验项 | 结果 | 实测输出 / 退出码 |
| --- | --- | --- |
| 后端 `ruff check .` | 通过 | `All checks passed!`，exit 0 |
| 后端 `pytest -q`（临时 PG 55460） | 通过 | `25 passed in 17.13s`，exit 0 |
| 迁移一致性 `alembic check` | 无漂移 | `迁移一致性校验通过：模型与 head 迁移一致。`，exit 0 |
| OpenAPI JSON 比对 | 无漂移 | 路径 190、模型 113 与仓内 `openapi.json` 一致 |
| 前端类型 `api-types.ts` 比对 | 无漂移 | 生成与仓内均 13386 行，diff 0，exit 0 |
| 前端 `typecheck` | 通过 | exit 0 |
| 前端 `npm test`（vitest） | 通过 | 39 文件 / 295 用例全过 |
| 前端 `npm run build` | 通过 | `✓ built in 13.54s`，exit 0 |

> 结论：当前工作区基线在迁移、OpenAPI、前端类型三个维度均**无漂移**。
> 后续若在后端模型或接口上改动，需按 §2.2 重新生成对应产物并随代码提交。

## 5. 注意事项与风险

- **dev 工具未锁定**：`pytest`、`ruff` 不在 `backend/requirements.lock.txt`，CI 后端
  job 显式安装固定版本。若后续把它们并入 lock，可删除 workflow 中的补装步骤。
- **服务库名**：CI postgres service 用 `POSTGRES_DB=jianji`，与 `JIANJI_DATABASE_URL`
  库名一致；conftest 直连时不负责建库，改库名需同步改 service 环境变量。
- **便携包冒烟不可在源码仓内强制运行**：运行时二进制不在仓库，job 做了前置检查与
  跳过兜底；若需要在 PR 阶段验证打包产物，需另配制品上传/下载流程。
- **受保护目录**：`backend/app/**`、`backend/tests/**`、`backend/openapi.json`、
  `backend/pyproject.toml`、`backend/scripts/portable_db.py`、`frontend/**`、
  `launcher/**`、`README.md`、`scripts/**` 不归本任务改动；校验脚本只读不写上述文件。
