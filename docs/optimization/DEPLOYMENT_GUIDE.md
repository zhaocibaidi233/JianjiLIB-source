# JianjiLIB 部署与交付指南（DEPLOYMENT_GUIDE）

- 适用版本：分支 `optimization/2026-12`（含阶段 1–10 变更）
- 配套文档：`docs/ops-运维手册.md`（备份/局域网加固/调优/诊断）、`docs/升级与回滚手册.md`（现场升级与整库回滚）
- **验证声明**：本指南中的 Linux 开发/测试/备份演练命令已在本次优化环境中实际执行；**Windows 便携包的全新安装、首次启动、
  升级、回滚真机回归未在本环境执行**（当前只有 Linux 云主机与源码仓库，没有 Windows 运行环境/便携包资产），
  文中的 Windows 步骤基于仓库现有启动器源码、`portable-smoke.yml` 与运维手册整理，发布前必须按 §8 清单在 Windows 机器逐项验证。

## 1. 环境区分（五种环境不要混用）

| 环境 | 用途 | 数据库 | 启动方式 | 对外暴露 |
|---|---|---|---|---|
| 开发环境 | 本地写代码、调试 | 本机 PostgreSQL 15+（或仓库脚本起的临时库） | 后端 `uvicorn` + 前端 `npm run dev`（Vite 代理） | 仅 `127.0.0.1` |
| 测试环境 | 自动化测试/基准 | 独立测试库（`jianji` / 基准脚本自建 `jianji_bench`） | `pytest`、`npm test`、CI | 不对外 |
| 单机部署 | 单台电脑（馆员同一台机器使用） | 内置便携 PostgreSQL 或本机安装的 PostgreSQL | Windows 启动器 `JianjiLauncher.exe`（或后端单端口托管 `frontend/dist`） | **仅 `127.0.0.1`** |
| 局域网部署 | 馆内多台电脑访问 | 便携/外部 PostgreSQL，数据库只监听本机或受控网段 | 启动器开启局域网模式，后端监听局域网网卡 | 限定校园网网段，建议启用来源白名单/自签 HTTPS |
| 生产部署 | 真实学校日常使用 | 外部 PostgreSQL（建议独立主机/定期全量+WAL 备份），应用单端口 | 系统服务/反向代理（HTTPS）或官方 Windows 便携包 | 仅授权网段；HTTPS；定期备份与演练 |

> 安全基线：除经审批的局域网/生产部署外，后端默认只应绑定 `127.0.0.1`；不要把 Vite 开发服务器直接对外；
> 不要把数据库端口暴露到公网。

## 2. 依赖与配置

### 2.1 运行时版本
- Python **3.12+**（源码/后端虚拟环境；CI 使用 3.12）
- Node.js **20+**（仅构建前端需要，运行时不需 Node）
- PostgreSQL **15+**；Windows 便携包内置 PostgreSQL 16/17 运行时（以实际发行包为准；CI 后端测试用 17-alpine）
- 前端构建产物 `frontend/dist` 由后端以单端口方式托管，生产环境不需要单独运行前端服务器。

### 2.2 后端配置（统一入口 `backend/app/core/config.py`）
配置文件为 `.env`（参考仓库根 `.env.example`），所有后端配置项以 `JIANJI_` 前缀的环境变量覆盖；
非法值回退默认并打告警。前端启动时从 `GET /api/config` 读取公开只读配置（会话时长、超时、分页等），**不再硬编码**。

常用项（以 `.env.example` 为准）：
- 数据库连接：`JIANJI_DATABASE_URL`（SQLAlchemy URL，例如 `postgresql+psycopg2://postgres:***@127.0.0.1:5432/jianji`）
- 访问控制：`JIANJI_ACCESS_TOKEN`、`JIANJI_ACCESS_TOKEN_ROLE`（共享密钥模式时的角色收口；未开启登录时使用）
- 会话/上传/请求体：`JIANJI_SESSION_DAYS`、`JIANJI_JSON_BODY_LIMIT_BYTES`（默认 1MB）、导入文件/解压上限等
- 备份/慢查询：`JIANJI_BACKUP_RETAIN`、`JIANJI_SLOW_QUERY_MS`
- 便携库脚本另有环境变量：`JIANJI_PG_BIN`（PG 可执行文件目录）、`JIANJI_PG_PASSWORD`（内置库口令）、`JIANJI_DB_NAME`（默认 `jianji`）

> 不要把真实 `.env`、数据库口令、访问令牌提交到 Git；仓库只跟踪 `.env.example`。

## 3. 开发环境部署

```bash
# 1) 后端
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.lock.txt
.venv/bin/pip install pytest==9.2.0 ruff==0.17.8   # 仅开发/测试工具

# 2) 数据库（示例：本机 PG；库名 jianji，用户 postgres）
createdb -h 127.0.0.1 -U postgres jianji          # 如不存在
export JIANJI_DATABASE_URL="postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/jianji"
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/init_db.py               # 写入最小基础数据（大类/字段/字典）；已有库请勿重复初始化

# 3) 启动后端（开发）
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 4) 前端开发服务器（另一个终端）
cd frontend
npm ci
npm run dev
```

前端类型与契约脚本（非 Windows 也可用）：
```bash
cd frontend
JIANJI_DATABASE_URL=... JIANJI_PYTHON=../backend/.venv/bin/python npm run gen:openapi  # 刷新 backend/openapi.json
npm run gen:types                                                                      # 刷新 src/lib/api-types.ts
npm run typecheck && npm run lint && npm test && npm run check:typography && npm run build
```

## 4. 测试环境部署与验证

```bash
# 后端（需要可连接的 PostgreSQL；conftest 会按用例清理业务表，勿指向生产库！）
cd backend
export JIANJI_DATABASE_URL="postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/jianji"
.venv/bin/ruff check .
.venv/bin/pytest -q
.venv/bin/python scripts/check_migrations.py
.venv/bin/python scripts/check_openapi.py

# 阶段 9 端到端全链路（API + 真实备份/校验/恢复演练；演练会临时启动独立 PG 实例）
export JIANJI_PG_BIN=/path/to/postgres/bin
export JIANJI_PG_PASSWORD=postgres
export JIANJI_E2E_PGDATA=/path/to/pgdata
export JIANJI_E2E_BACKUP_DIR=/path/to/e2e_backups
.venv/bin/pytest -q tests/test_e2e_flow.py

# 性能基准（独立 jianji_bench 库，需 CREATEDB 权限；勿在生产库上跑）
.venv/bin/python scripts/benchmark_perf.py --records 100000 --holdings 500000 --readers 10000 --label 10w

# 前端
cd ../frontend && npm ci && npm run typecheck && npm run lint && npm test && npm run check:typography && npm run build
```
- 测试环境与生产环境必须使用不同的数据库实例/库名与备份目录。
- CI 配置见 `.github/workflows/ci.yml`：后端 = ruff / pytest / 迁移一致性 / OpenAPI 漂移；前端 = typecheck / lint /
  typography 门禁 / vitest / build。便携包（Windows）另有 `.github/workflows/portable-smoke.yml`，仅 Release 或手动触发。

## 5. Windows 便携（单机/局域网）部署

> 官方便携包发布在 `JianjiLIB` 仓库 Releases 页面，内含 Python、PostgreSQL 运行时与 `JianjiLauncher.exe`。
> 以下为现场部署与验收步骤；**本次优化未在 Windows 真机重复这些步骤（见 §8）**。

### 5.1 全新安装
1. 将便携包解压到**不含中文/空格风险较低的本地路径**（如 `D:\JianjiLIB`），不要放在只读目录或网络共享盘上运行数据库。
2. 首次运行 `JianjiLauncher.exe`。启动器读取 `data/launcher-config.json`（不存在则用默认配置生成）。
3. 启动器在「运行」页展示实际库地址 `host:port/db`（默认便携端口通常为 **55432**，以界面显示为准）。
4. 首次使用请在设置/初始化流程中设置管理员账号；若为旧数据目录升级，勿删除 `data/`。

### 5.2 首次启动与数据库初始化
1. 确认没有其他进程占用服务端口（默认后端 8000、便携 PG 55432）与数据库端口。
2. 点击启动器「启动」。启动器依次：初始化/启动内置 PostgreSQL → 启动后端 worker 与 API → 打开浏览器。
3. 初始化内置库（仅全新空库需要）：启动器「初始化当前库」或命令行：
   ```bat
   runtime\python\python.exe backend\scripts\init_db.py
   ```
   升级已有非空库时，启动器/`init_db.py` 会先自动 `pg_dump` 一份并校验；仍建议手工备份（见 §5.6）。
4. 健康检查：浏览器访问 `http://127.0.0.1:8000/api/health`，返回 `{"status":"ok","db":true,...}` 再登录。

### 5.3 数据库连接失败排查
| 现象 | 排查 |
|---|---|
| 启动器提示数据库连不上 / `/api/health` 返回 `db:false` | 确认便携库在运行：`runtime\pgsql\bin\pg_isready.exe -h 127.0.0.1 -p 55432`；检查 `data/postgresql.log` 最后 50 行 |
| 端口被占用 | 换服务端口/库端口（同步修改 `launcher-config.json`），或结束占用进程 |
| 口令错误 | 用启动器配置的内置库口令，或重置配置中口令；外部 PG 检查 `JIANJI_DATABASE_URL` |
| 数据目录来自更高 PG 主版本 | 启动器会拒绝启动；按 `docs/升级与回滚手册.md` 用旧运行时导出后在新数据目录恢复，不要强行启动 |

### 5.4 服务异常退出与重启
- 服务异常退出（后端崩溃/被结束）：启动器「运行」页会显示服务已停止；先查看 `launcher-logs/` 与后端日志的报错
  （500 响应带 `X-Request-Id`，可按 request_id 在日志检索）。确认无残留后端/worker 进程后点击「启动」即可；启动时后端会自动
  恢复中断任务、补投发件箱未投递日志（`_recover_interrupted_jobs` / outbox 轮询）。
- 若数据库被异常终止：重新启动便携库（启动器或 `runtime\pgsql\bin\pg_ctl.exe -D data\pgdata start`），PostgreSQL 会
  自动做崩溃恢复；恢复后先用 `portable_db.py diagnose`/健康检查确认再继续使用。
- 不要用直接杀进程的方式代替启动器「停止服务」；确需测试异常退出，应在测试库演练。

### 5.5 版本升级与配置迁移
1. 停止服务 → 手工备份并校验（§5.6）→ 整目录复制当前程序目录为 `Jianji-backup-YYYYMMDD` → 另存 `data/launcher-config.json`。
2. 用新便携包覆盖程序与运行时目录（`runtime/`、`backend/app`、`backend/migrations`、`backend/scripts`、
   `backend/requirements*.txt`、`frontend/dist`、`VERSION`、`README.md`、`.env.example`、`JianjiLauncher.exe`、`docs/`），
   **保留 `data/`、`launcher-logs/`、`backups/`**（内置库模式不要替换 `data/pgdata`）。
3. 配置迁移：旧 `launcher-config.json` 中不再使用的项会被启动器忽略/回退默认；新增配置项以 `launcher` 默认值为准。
   `backend/.env.example` 新增的 `JIANJI_*` 配置均有默认值，旧 `.env` 无需改动即可启动；如自定义过旧项，核对 `.env` 与
   `docs/optimization/CHANGELOG.md` 中配置变更说明。
4. 执行数据库迁移（内置库）：
   ```bat
   runtime\python\python.exe -m alembic -c backend\alembic.ini upgrade head
   ```
   本次优化新增三个前向迁移：`e8f9a0b1c2d3`（新增操作发件箱 `oplog_outbox`、登录审计 `login_audit_logs` 等表/列；
   若旧库已是该版本则会跳过）、`b2b0a1c2d3e4`（`callno_counters.current_seq` 升 `BigInteger`、
   `records.price_currency` 扩到 `String(8)`）与 `c3d4e5f6a7b8`（新增预览缓存表 `preview_cache`；
   `acquisition_requests` 新增备案留痕列 `filed_by`/`filed_at`），`f2a3b4c5d6e7`（`jobs.dedupe_key` 与在途部分唯一索引 `uq_jobs_inflight_dedupe`），当前 head 为 `f2a3b4c5d6e7`。迁移均**不删除既有业务数据**，
   属于可自动升级的前向迁移，无人工数据回填要求。迁移前仍必须先备份。
5. 启动并做冒烟：健康检查 → 管理员登录 → 打开书目/馆藏/借阅 → 查操作日志 → 做一次备份校验。

### 5.6 数据备份、恢复与恢复演练（Windows 便携）
```bat
set JIANJI_PG_BIN=runtime\pgsql\bin
set JIANJI_PG_PASSWORD=<内置库口令>

:: 备份 + 校验和/结构指纹/manifest（--retain 保留份数，默认 7）
runtime\python\python.exe backend\scripts\portable_db.py backup ^
  --data-dir data\pgdata --port 55432 --db-name jianji --backup-dir data\backups --retain 7

:: 校验指定备份（完整性 + SHA-256 + 归档条目）
runtime\python\python.exe backend\scripts\portable_db.py verify ^
  --data-dir data\pgdata --port 55432 --backup-file data\backups\jianji_YYYYMMDD_HHMMSS.dump

:: 恢复到独立临时实例演练（行数/结构/序列/抽样摘要/冒烟一致性；不碰生产库）
runtime\python\python.exe backend\scripts\portable_db.py drill ^
  --data-dir data\pgdata --port 55432 --db-name jianji ^
  --backup-file data\backups\jianji_YYYYMMDD_HHMMSS.dump --temp-dir %TEMP%\jianji-drill

:: 查看连接数/库大小/慢查询条数（需内置库运行中）
runtime\python\python.exe backend\scripts\portable_db.py diagnose ^
  --data-dir data\pgdata --port 55432 --db-name jianji
```
- `backup` 生成 `.dump` 与 `.manifest.json`；`verify` 校验和不符会以非 0 退出并返回 `checksum_match:false`，可直接用于计划任务告警。
- 生产恢复（会清空覆盖当前库）：停止后端与启动器 → 再备份一份当前库 → 用 `runtime\pgsql\bin\pg_restore.exe --clean --if-exists`
  还原到确认过的库名 → 启动并核对主要表行数。外部 PostgreSQL 模式请用对应版本的 `pg_dump`/`pg_restore` 自行备份恢复。
- 恢复演练输出 `ok:true` 且 `mismatches/schema_mismatches/sequence_issues/sample_digest_mismatches` 为空、`smoke.ok:true` 才算通过。

### 5.7 版本回滚
- 仅前端异常：用备份目录的 `frontend/dist` 覆盖回并重启后端（不动数据库）。
- 仅后端异常：换回备份目录的 `backend/app`、`backend/scripts` 并重启（不动数据库）。
- 已执行数据库迁移后出现结构/数据异常：停止服务 → 整目录换回 `Jianji-backup-YYYYMMDD` → 用升级前备份整库还原
  （`pg_restore --clean --if-exists`）→ 启动并核对数据。`alembic downgrade` 不能还原业务数据，不能作为生产回滚手段。
- 详细步骤与易错点见 `docs/升级与回滚手册.md`。

## 6. 局域网部署

1. 先按 §5 完成单机部署并通过健康检查与登录。
2. 启动器开启「局域网模式」，确认显示的访问地址（本机局域网 IP:端口）；只允许可信的校园网/馆内网段访问。
3. 加固（见 `docs/ops-运维手册.md` §2）：在诊断页配置来源网段白名单；需要加密时启用自签证书 HTTPS；
   Windows 防火墙仅放行对应端口给指定网段。
4. 局域网模式默认是明文 HTTP，**不要直接映射到公网**；远程访问请通过受控 VPN/反向代理并启用 HTTPS。
5. CORS：本次安全加固后默认仅回环来源；跨源访问需同步配置允许来源（见 `.env.example` 与 `SECURITY_REPORT.md`）。

## 7. 生产部署（推荐形态）

- 应用：使用独立 PostgreSQL 实例 + 固定版本便携运行时（或受控的 Python 3.12 虚拟环境 + 系统服务），后端单端口托管
  `frontend/dist`；前置 Caddy/nginx 终止 TLS，仅转发到 `127.0.0.1:8000`。
- 配置：生产 `.env` 独立保存并限制权限；设置强口令与稳定的 `JIANJI_ACCESS_TOKEN`（如使用共享密钥模式）；开启登录认证。
- 数据库：`alembic upgrade head` 前做全量备份并验证；保留 `alembic current` 记录；不直接改生产数据。
- 安全头：经 HTTPS 反向代理时设置可信 `X-Forwarded-Proto: https`，后端仅在 HTTPS 请求下发 HSTS；CSP 等安全头已由后端下发。
- 备份：每日自动 `pg_dump -Fc` + manifest，保留策略按磁盘容量调整（默认 7 份）；每周至少一次 `verify` 与 `drill` 演练并留记录。
- 监控：关注 `/api/health`、慢查询日志（`data/postgresql.log` 或 `JIANJI_SLOW_QUERY_MS` 阈值）、磁盘余量与备份目录。
- 变更：按分支提交与 `docs/升级与回滚手册.md` 执行；升级窗口内先停写、备份、迁移、冒烟，再放量。

## 8. Windows 部署回归清单（发布前必须人工执行）

> **自动化回归脚本已版本化进仓库**：`scripts/run-regression.ps1`（`-Stage <便携包根目录>`），替代此前只存在于
> Windows 工作机 `regress\run-regression.ps1` 的散落副本。旧副本的 `/api/auth/me` 用 Cookie 调用导致 401 的脚本缺陷，
> 在新脚本中已改为 `Authorization: Bearer <token>`（并额外断言「仅 Cookie 调 /api/auth/me 应 401」，锁死正确通道）。
> 2026-12-20 Windows SHPC 掉线，本轮未在 Windows 上实跑新脚本；恢复联机后先同步仓库内脚本再执行。
>
> 2026-12-20 上一轮 Windows 真机核验记录见 §8.1（当时 head 为 `b2b0a1c2d3e4`；本轮新增迁移 `c3d4e5f6a7b8` 需重新跑一次升级）。

- [ ] 全新安装：解压便携包 → 启动器生成默认配置 → 初始化空库 → 首次启动 → `/api/health` `db:true` → 管理员登录成功
- [ ] 首次启动/重复启动：已运行状态下点启动不重复拉起、不卡 30 秒（阶段 5 `status` 分支修正回归）
- [ ] 数据库初始化：`init_db.py`/启动器「初始化当前库」在空库与已有库（自动预备份）两种路径均成功
- [ ] 数据库连接失败：停掉便携库/改错端口/错口令，界面有明确错误且不白屏；修正后无需重装即可恢复
- [ ] 服务异常退出：结束后端进程，启动器状态变为已停止；重启后中断任务/outbox 恢复，无重复投递
- [ ] 版本升级：按 §5.5 覆盖程序目录、保留 `data/`，执行 `alembic upgrade head` 到当前 head `c3d4e5f6a7b8`（旧库按迁移链自动续跑），冒烟通过
- [ ] 配置迁移：旧 `launcher-config.json`/`.env` 可启动；非法 `JIANJI_*` 值回退默认并告警
- [ ] 数据备份：`portable_db.py backup` 生成 dump + manifest（含 sha256/schema）
- [ ] 数据恢复：用 `pg_restore --clean --if-exists` 还原到测试库，核对记录数
- [ ] 恢复演练：`portable_db.py drill` 在 Windows 便携 PG 16/17（有 ICU）上通过，`ok:true` 且各项 mismatches 为空
- [ ] 版本回滚：换回程序目录 + 整库还原后业务可登录、数据完整
- [ ] 局域网访问与安全头：仅授权网段可访问；HTTPS 模式 HSTS 下发

> 在完成上述 Windows 清单前，不应把“Windows 部署回归通过”视为已达成；本次交付只确认 Linux 环境下源码、测试、
> 备份/校验/演练与文档齐全。

### 8.1 2026-12-20 Windows 真机自动化核验记录

环境：Windows 工作站（PowerShell 7，Python 3.13 便携运行时，PostgreSQL 16.12 官方 Windows 便携二进制，`frontend/dist` 已构建）。
自动化核验已实跑通过，界面交互类项目仍按上表人工回归：

- 便携包冒烟 `scripts/verify-portable.ps1` 退出码 0、输出 `[portable] smoke OK`：`portable_db.py ensure` → `init_db.py` →
  `import app.worker` → uvicorn 启动 → `/api/health`（`status=ok, db=true, schema_ok=true`）→ `GET /` 返回 200。
- 全新安装与初始化：空库 `init_db.py` 成功；已有库再次执行自动预备份并校验（`backups/jianji_*.dump`）；管理员首次 setup、
  login、`Authorization: Bearer` 调 `/api/auth/me` 返回 200，登出后同令牌 401。
- 数据库连接失败与恢复：停掉便携库后 `/api/health` 返回 `db:false`（不抛 500/白屏），`GET /` 仍可打开；重启便携库后无需重装即恢复 `db:true`。
- 进程异常退出与重复拉起：强制结束后端后重启，健康检查恢复；同端口重复启动 uvicorn 立即失败退出（exit 3），不会挂住。
- 版本升级：空库 `alembic upgrade e8f9a0b1c2d3` 后再 `alembic upgrade head` 成功升到 `b2b0a1c2d3e4 (head)`。
- 配置迁移：非法 `JIANJI_SESSION_DAYS=abc`、`JIANJI_DB_POOL_SIZE=xyz` 回退默认并输出告警；未知 `JIANJI_*` 被忽略不报错。
- 数据备份：`portable_db.py backup` 生成 dump + manifest（含 `sha256` / `schema`，实算 sha256 一致，schema head `b2b0a1c2d3e4`）。
- 数据恢复：`pg_restore --clean --if-exists --no-owner` 还原到测试库，全库 35 张业务表逐表行数差异为 0。
- 恢复演练：`portable_db.py drill` 在 Windows 便携 PG 16.12 上返回 `ok:true`、`mismatches:{}`、`schema_mismatches:{}`、`sequence_issues:[]`（耗时约 22s）。
- 版本回滚模拟：整库还原 → 重启 → 重新登录均通过。
- 安全头：`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、`CSP`、`Permissions-Policy` 均下发；纯 HTTP 不下发 HSTS，
  请求声明 `X-Forwarded-Proto: https`（或直连 TLS）时下发 `Strict-Transport-Security: max-age=31536000`。
- 启动器：`launcher/test-launcher.bat` 配置单元测试输出 `CONFIG-TESTS-OK`；`launcher/build-launcher.bat`（csc.exe）在最新源码上编译成功
  生成 `JianjiLauncher.exe`（v1.1.28，178,688 字节）；实机启动窗口标题「简籍启动器」、响应正常，生成 `data/`、`launcher-logs/launcher.log`
  （“启动器已打开…就绪，等待启动。”），可正常关闭。

仍待人工执行（需要真实浏览器与第二台设备的界面交互项）：启动器 GUI 内的首次启动/重复点击启动/异常退出状态刷新、连接失败提示文案的
可视核对、局域网跨机访问与仅授权网段可访问的实测、以及 HTTPS 模式下的真实证书会话。

### 8.2 2026-12-20 二次收尾（12 项遗留清零）与 Windows 暂缓说明

- 当轮 Windows SHPC 掉线，按用户指示**暂缓**全部 Windows 真机回归（便携包同步、`verify-portable.ps1`、启动器编译/交互、
  `scripts/run-regression.ps1` 实跑）；云主机侧完成全部代码修复、单元/集成/前端/迁移/OpenAPI 校验并本地提交。
- 本轮新增迁移 `c3d4e5f6a7b8`（`preview_cache` 表 + `acquisition_requests.filed_by/filed_at`）。Windows 恢复后：
  用最新提交重新制作 Stage（保留 `data/`），先 `verify-portable.ps1`，再 `pwsh -NoProfile -File scripts/run-regression.ps1 -Stage <Stage>`
  （脚本会校验 `alembic current` 为 `f2a3b4c5d6e7`，并新增 `import-dedupe` 断言验证同文件重复提交复用任务），最后执行 §8 人工 GUI/跨机/HTTPS 项。
- 人工项（只列确实无法用现有自动化替代的）：启动器窗口按钮点按与失败文案目视、局域网第二台设备访问/网段限制实测、
  HTTPS 真实证书握手与会话、真实浏览器端到端交互；本轮已在 Linux 侧用 vitest/jsdom + WCAG 实算对比度 + CSS 静态扫描
  自动覆盖界面渲染与对比度（详见 `TEST_REPORT.md` §5）。

### 8.3 2026-12-20 三轮：导入在途去重上线与 Windows 恢复
- 新增迁移 `f2a3b4c5d6e7_job_inflight_dedupe.py`：`jobs.dedupe_key VARCHAR(64)` + 部分唯一索引
  `uq_jobs_inflight_dedupe(dedupe_key) WHERE status IN ('pending','running','cancelling') AND dedupe_key IS NOT NULL`。
  旧库 `alembic upgrade head` 自动升级，无数据回填；`downgrade c3d4e5f6a7b8` 可逆（删索引与列），不触碰业务数据。
- `scripts/run-regression.ps1` 已更新 head 断言为 `f2a3b4c5d6e7`，并在登录后新增 `import-dedupe` 检查：同文件连续两次
  `POST /api/jobs/import-iso`，首次 `deduplicated=false`，第二次 `deduplicated=true` 且 `job_id` 相同。
- Windows SHPC 已恢复在线：完成 Stage 同步、`verify-portable.ps1`、`scripts/run-regression.ps1` 与启动器编译/可用性检查，
  并用 Windows GitHub 凭据推送 `optimization/2026-12`（含 `ee72fd1` 与本轮去重提交）；实跑明细见 `TEST_REPORT.md` §阶段 11。

#### 8.3 实跑记录（2026-12-20，Windows SHPC 恢复后）
- Stage 同步最新分支 `a28b39d`（保留 `data/`、`runtime/`、`backups/`），前端产物为当轮 `npm run build` 输出。
- `pwsh -NoProfile -File scripts/verify-portable.ps1 -Stage <Stage>`：exit 0，`[portable] smoke OK`。
- `pwsh -NoProfile -File scripts/run-regression.ps1 -Stage <Stage>`：exit 0，**`[regression] ALL PASS`**，11 项全部通过：
  `alembic`（head `f2a3b4c5d6e7`）、`health`、`root`、`security-headers`、`auth-bearer-me`、
  `import-dedupe`（重复提交复用任务 #1，`deduplicated=true`）、`logout`、`port-conflict`（退出码 3）、
  `db-degrade-recover`、`kill-restart`、`backup-verify-drill`（`checksum_match=true` / `drill ok`）。
- 真机实跑顺带修复脚本两处缺陷：① `Wait-Health` 原先返回解析后的 JSON 导致后续读取响应头崩溃，改为返回响应对象；
  ② 去重断言在 `JIANJI_WORKER_ENABLED=0` 下首个任务立即被 BackgroundTasks 执行完进入终态，改为不启动 worker
  （任务保持 pending）后再重复提交，确保确实命中在途去重。
- 启动器：`launcher/build-launcher.bat` 编译成功（版本 1.1.28，`JianjiLauncher.exe` 178,688 字节）；
  `launcher/test-launcher.bat` 输出 `CONFIG-TESTS-OK`；启动 `JianjiLauncher.exe` 4 秒存活且主窗口标题为「简籍启动器」，
  随后回收进程树，无残留监听端口。
