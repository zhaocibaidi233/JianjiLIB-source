# JianjiLIB 全面审查报告（AUDIT_REPORT）

- 审查基线：`main` 分支提交 `d91d98a`（2026-12-20 克隆）
- 审查分支：`optimization/2026-12`
- 审查范围：`backend/`、`frontend/`、`launcher/`、`.github/workflows/`、`docs/` 与仓库根配置
- 审查方式：逐文件静态阅读 + 路由/权限表程序化对照 + 基线测试实测；**本阶段未修改业务代码**
- 说明：本报告描述的是基线现状；后续阶段已处理的事项在「处理阶段」列标注（阶段 2~10 对应执行方案章节号）。

---

## 1. 当前项目架构

### 1.1 总体形态

面向中小学图书馆的单机 / 校园局域网图书管理系统。单端口 FastAPI 同时提供 `/api/**` 与前端静态资源（`frontend/dist`），Windows 便携启动器（C# WinForms，`launcher/`）负责拉起便携 PostgreSQL、后端进程、打开浏览器与备份轮转。

| 层 | 技术 | 位置 |
|---|---|---|
| 后端 API | Python 3.12、FastAPI、SQLAlchemy 2、Pydantic v2 | `backend/app/` |
| 数据库 | PostgreSQL 16（便携包），Alembic 迁移 | `backend/migrations/` |
| 前端 | Vue 3 + TypeScript + Vite + Element Plus（按需引入，仅 legacy） | `frontend/src/` |
| 测试 | pytest + httpx TestClient；Vitest + happy-dom | `backend/tests/`、`frontend/tests/` |
| 部署 | Windows 便携启动器 + 便携 PG + 静态托管 | `launcher/`、`backend/scripts/portable_db.py` |
| CI | GitHub Actions（`ci.yml`、`portable-smoke.yml`） | `.github/workflows/` |

### 1.2 后端结构（基线实测）

- `backend/app/main.py`：1088 行。承担应用装配（`create_app`）、CORS、安全响应头、请求体上限、慢请求/异常日志、来源网段白名单、共享密钥（`X-Access-Token`）与登录会话鉴权中间件、模块权限判定、操作日志收尾、静态资源托管与缓存头、启动自检（路由声明 / 迁移 schema head / 数据库角色）、后台任务恢复。
- `backend/app/api/`：39 个路由模块，约 240 个 API 操作，归入 13 个权限模块（`records / barcodes / labels / circulation / readers / resources / io / inspect / dictionaries / stats / settings / users` + `auth`）。
- `backend/app/services/`：40 个服务模块，覆盖编目、馆藏、流通、预约、读者、导入导出、书标、盘点、赔偿、统计、OPAC 门户、操作日志与审计等。
- `backend/app/models/`：`catalog.py`、`circulation.py`、`class_loan.py`、`holdings.py`、`portal.py`、`seats.py`、`system.py`、`_events.py`（ORM 事件采集操作日志）。
- `backend/app/core/`：配置（`config.py`，阶段 2 新增）、权限（`perm.py`、`capabilities.py`、`route_meta.py`）、安全（`security.py` scrypt + 令牌哈希）、限速（`throttle.py`）、日志采集（`oplog.py`）、部署与白名单（`deployment.py`）、校验与领域工具（`isbn.py`、`marc.py`、`pricing.py`、`validators.py` 等）。
- `backend/migrations/versions/`：38 个迁移脚本（基线 37 + 阶段 4 新增 1）。
- `backend/scripts/`：`portable_db.py`（备份/校验/演练/恢复，773 行）、`check_migrations.py`、`check_openapi.py`、`init_db.py`、`db_manage.py` 等。

### 1.3 前端结构

- `frontend/src/lib/`：`api.ts`（单一 axios 实例、错误翻译、重试、取消）、`auth.ts`（馆员会话）、`session.ts`（过期提醒）、`router.ts`（守卫与懒加载）、`clientConfig.ts`（阶段 2 新增）、`usePagedList.ts`、`useColumnPrefs.ts` 等。
- `frontend/src/admin/views/`：25 个后台视图（工作台、流通、读者、编目、统计、用户、设置、导入导出等），原生表格 + 自研组件。
- `frontend/src/legacy/views/`：3 个 legacy 视图（`RecordEdit.vue` 2175 行、`RecordList.vue`、`Barcodes.vue`），使用 Element Plus。
- `frontend/src/reader/`：7 个读者门户视图。
- `frontend/tests/`：46 个 Vitest 文件。`frontend/src/lib/api-types.ts` 为 OpenAPI 生成类型（基线 13946 行，全仓零引用）。

### 1.4 数据库与事务

- PostgreSQL 单库；业务主要表：`records / holdings / book_libraries / readers / loans / reservations / record_logs / agent_audit_logs / users / roles / user_sessions / settings / jobs / callno_counters` 等。
- 请求级会话由 `db.get_db()` 提供；写路由自行 `commit`。
- 操作日志采集：`core/oplog.py` 用 ContextVar 收集，`models/_events.py` 在 RecordORM 的 ORM 事件里记录；基线在业务提交后由中间件**另开会话**写 `record_logs`。
- 备份：`portable_db.py` 提供 backup/verify/drill/restore；启动器默认保留 7 份。

### 1.5 认证与权限

- 登录会话：随机令牌（`core/security.new_token`）明文只在响应里出现一次，库里存 SHA-256（`user_sessions.token_hash`）；默认 30 天过期。前端存 `localStorage`，以 `Authorization: Bearer` 发送。
- 共享密钥：`X-Access-Token`（`JIANJI_ACCESS_TOKEN` 配置）供脚本/agent 使用，可绑定角色收口（`JIANJI_ACCESS_TOKEN_ROLE`），每次调用写 agent 审计。
- 权限：模块级三档 `none/read/write`；`core/perm.py` 显式路径前缀映射 + 未登记路径默认拒绝；路由用 `@api(module=..., level=..., capability=...)` 声明，启动与测试双重校验声明与旧表一致。
- 登录限速：`core/throttle.py` 进程内滑动窗口（按账号 15 分钟 5 次失败），scrypt 校验有并发闸门。

---

## 2. 核心业务模块

| 模块 | 主要 API | 主要服务 | 说明 |
|---|---|---|---|
| 图书库与编目 | `/api/records`、`/api/cataloging`、`/api/quick-entry`、`/api/lookup`、`/api/dedup`、`/api/marc`、`/api/ai`、`/api/transfers` | `batch.py`、`cataloging.py`、`localize.py`、`optimize.py`、`record_projection.py` | 书目/馆藏 CRUD、MARC 编辑、ISBN 套录、转库、批量编目 |
| 条码与书标 | `/api/holdings`、`/api/labels` | `item_lifecycle.py`、`barcode_settings.py` | 册登记/注销/恢复/停流通、条码与书标候选、书标打印 |
| 借还台 | `/api/circulation`、`/api/reservations`、`/api/inventory`、`/api/recommendations`、`/api/acquisitions` | `circulation.py`、`reservations.py`、`inventory.py`、`recommendations.py` | 借书、还书、续借、逾期、赔偿、预约、盘点、荐购 |
| 读者管理 | `/api/readers`、`/api/portal/**`、`/api/seats` | `portal_auth.py`、`reader_privacy.py`、`seats.py`、`registration.py` | 读者档案、读者门户自助借阅、座位预约、读者注册审核 |
| 资源库与数据规范 | `/api/resource-libraries`、`/api/resource-records`、`/api/dictionaries`、`/api/marc-fields` | `resource_cache.py`、`dictionaries.py`、`marc_fields.py` | 套录数据源、字典、MARC 字段定义 |
| 导入导出 | `/api/import`、`/api/export`、`/api/jobs` | `import_export.py`、`delivery_import.py`、`jobs.py`、`book_no_extract.py` | ISO / Excel / 发货清单 / 读者导入，后台任务与进度轮询 |
| 数据体检与统计 | `/api/inspect`、`/api/stats`、`/api/property-register`、`/api/accession` | `inspect.py`、`assessment.py`、`trend.py`、`barcode_settings.py` | 数据质量体检、统计中心、财产登记表、登录账 |
| 系统管理 | `/api/auth`、`/api/users`、`/api/roles`、`/api/agent-tokens`、`/api/settings`、`/api/book-libraries`、`/api/sources`、`/api/maintenance` | `auth.py`、`agents.py`、`settings.py`、`book_libraries.py`、`sources.py` | 登录、账号角色、agent 凭据、系统设置、维护升级 |
| 审计与操作日志 | `/api/record-logs`、`/api/operation-audit`、`/api/login-audit`、`/api/oplog-outbox` | `record_logs.py`、`oplog_outbox.py`、`login_audit.py` | 记录级变更日志、接口级操作审计、登录审计、发件箱故障重试 |

---

## 3. 存在的问题

> 严重度：**P0** 数据丢失 / 安全边界 / 核心流程故障；**P1** 明显缺陷或一致性、可维护性风险；**P2** 改进项。
> 「处理阶段」：2 配置统一、3 安全、4 日志可靠性、5 数据库与备份、6 后端重构、7 前端优化、8 性能、9 测试与 CI、10 部署交付；「未处理」表示本轮不修改，留作后续建议。

### 3.1 P0

| # | 位置 | 问题 | 业务影响 | 推荐方案 | 处理阶段 |
|---|---|---|---|---|---|
| P0-1 | `backend/app/main.py` 操作日志收尾、`core/oplog.py`、`services/record_logs.py` | 操作日志在业务事务提交后由中间件**另开会话**写入：进程崩溃、数据库抖动或重启会丢日志；日志只覆盖 `RecordORM` 增删改，借还、读者、权限、设置、导入等写操作无审计；写入失败仅打日志，无法补投 | 业务已经生效但审计缺失，出问题查不到「谁改的」；无法满足操作留痕要求 | 引入 PostgreSQL 事务发件箱：业务 `before_commit` 时把记录级条目 + 接口级审计写入 `oplog_outbox` 与业务同事务提交；幂等投递（event_id 唯一键 + ON CONFLICT DO NOTHING）；失败退避重试、超阈值 failed 可人工重试；请求结束快路径投递 + worker 兜底轮询 | 阶段 4（已完成） |
| P0-2 | `backend/app/db.py` / 会话配置、`core/config.py`（基线不存在） | 配置分散：`SESSION_DAYS`、API 超时、上传限制、分页默认值、备份保留数在前后端多处硬编码；`.env.example` 与实现不一致；README Python 版本与 `pyproject` 不一致 | 改一处漏一处，前后端行为漂移（如会话过期时间与前端提示不一致） | 后端 `pydantic-settings` 统一为 `Settings`（前缀 `JIANJI_`）；公开只读 `GET /api/config` 下发非敏感配置；前端 `clientConfig.ts` 消费；对齐 README / `.env.example` 版本 | 阶段 2（已完成） |
| P0-3 | `backend/app/services/portable_db.py`（备份校验） | 备份以文件存在/大小为主，缺少校验和、序列与约束核对、抽样比对与恢复后的冒烟检查；恢复演练没有独立临时库流程 | 备份损坏或恢复不完整时无法提前发现，真正需要恢复时才发现不可用 | 增加校验和（SHA-256）、序列/索引/约束检查、业务抽样比对；用临时数据库执行恢复演练并跑关键查询/API 冒烟；全部写入演练日志 | 阶段 5 |

### 3.2 P1

| # | 位置 | 问题 | 业务影响 | 推荐方案 | 处理阶段 |
|---|---|---|---|---|---|
| P1-1 | `backend/app/main.py`（1088 行） | 单文件承担装配、中间件、日志、静态托管、启动自检多职责，改动牵一发动全身，测试只能整文件导入 | 维护成本高、回归风险大 | 按职责拆 `middleware/`、`workers/`、`factory.py`；保留 `app.main` 兼容导出（`create_app`、中间件类、`PUBLIC_PATHS`、`SLOW_REQUEST_SECONDS`），先补中间件集成测试再迁移 | 阶段 6 |
| P1-2 | `backend/app/api/auth.py`、`core/throttle.py` | 登录失败已有账号级限速与统一 401 文案，但**无异常登录审计**；改密、停用、登出后的会话撤销没有可查询记录 | 无法回答「谁在何时从哪登录成功/失败」「是否被反复试密码」 | 新增 `login_audit_logs`（成功/失败/限速，只记标量不记口令）与查询/清理接口；登录、改密、注册审核挂接审计 | 阶段 4（已完成） |
| P1-3 | `backend/app/main.py` 安全响应头 | 基线只有 `X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy` / CSP；缺 `Permissions-Policy`、跨域隔离头、API 响应 `Cache-Control: no-store`，HTTPS 场景无 HSTS | 浏览器能力面与缓存泄露风险 | 补齐 `Permissions-Policy`、`Cross-Origin-Opener-Policy`、`X-Permitted-Cross-Domain-Policies`；API 响应加 `no-store`；HTTPS 请求才下发 HSTS | 阶段 3 |
| P1-4 | 缺失 `tests/test_auth.py`、`tests/test_capabilities.py` | 源码注释多处引用这两个测试文件，但仓库中不存在；认证、权限矩阵、越权、能力映射缺回归保护 | 权限相关改动无自动化兜底 | 补齐认证测试（401/403、公开路径、令牌撤销、禁用账号、共享密钥角色收口）、权限矩阵测试（只读/读写/管理员/跨模块/未登记路径默认拒绝）、能力映射覆盖测试 | 阶段 9（安全回归部分在阶段 3 先行） |
| P1-5 | `frontend/src/lib/api-types.ts` | 13946 行 OpenAPI 生成类型全仓零引用，接口契约由手写 interface 承担 | 后端字段变更无编译期报警 | 新接口/新视图优先复用生成类型；CI 保留 `check_openapi.py` 校验同步 | 阶段 7（渐进，本轮先修生成脚本跨平台） |
| P1-6 | `frontend/src/admin/views/ClassLoans.vue` | 整班借阅页写操作（创建、整班归还、单册归还、导出）完全缺 `can('circulation','write')` 门控 | 只读角色能点到必然被后端拒绝的写入口 | 引入 `can` 门控并对创建/单册归还二次确认 | 阶段 7 |
| P1-7 | `frontend/src/legacy/views/RecordEdit.vue` | 保存遇 409 乐观锁冲突只弹通用错误，无「刷新最新版本 / 强制覆盖」出路 | 多人同时编目时可能旧载荷覆盖他人改动 | 识别 409，展示后端 `message/hint`，提供刷新与强制覆盖两个动作 | 阶段 7 |
| P1-8 | `frontend/src/admin/views/Circulation.vue` | 扫码预校验未读取 `block_on_overdue / block_on_unpaid` 规则，逾期或未缴罚款读者到提交阶段才整批失败 | 批量借书返工 | 规则响应透出开关，扫码入清单阶段按开关拦截或确认 | 阶段 7 |
| P1-9 | `frontend/src/admin/components/MarcBrowser.vue` | 引用 5 个未定义 CSS 变量（`--text-primary` 等），多条样式失效，暗色主题不适配 | 浏览 MARC 文件时文字颜色错乱 | 映射到现有令牌，硬编码状态色改语义令牌 | 阶段 7 |
| P1-10 | `frontend/tests/router-guard.test.ts` | `admits a write-level librarian to the record edit page` 默认 5s 超时（首次解析 2175 行 `RecordEdit.vue` 依赖图约 8.5s） | CI 偶发红 | 测试内预热或单独放宽超时；`vitest.config.ts` 显式配置 `testTimeout`/`pool` | 阶段 9 |
| P1-11 | `frontend/src/styles/reader*.css` | 读者门户切暗色后无任何暗色覆盖，出现亮底深字/局部反色 | 读者端暗色不可用 | 补 `data-theme="dark"` 覆盖或隐藏门户主题切换 | 阶段 7 |
| P1-12 | `frontend/src/admin/views/Stats.vue` | 统计中心缺借阅趋势、热门排行、读者借阅、利用率、馆藏增长趋势；仅编目工作量受时间区间影响 | 报表信息不完整 | 现有后端能力内补导引或聚合；不虚构指标 | 阶段 7（先补导引与日期校验；深度指标留后续） |
| P1-13 | `frontend/src/admin/views/Users.vue`、`ImportExport.vue`、`Inventory.vue` | 用户/任务/盘点会话全量拉取无服务端分页 | 数据量增长后首屏变慢 | 分页改造需后端配合，本轮先记录口径 | 未处理（后续） |
| P1-14 | `frontend/src/main.ts`、`App.vue`、`vite.config.ts` | 首屏引入 EP 暗色变量与 zh-cn 语言包；共享 `api-*.js` 282 kB 混入 legacy EP 组件 | 首屏体积偏大 | EP 暗色样式移入 legacy 样式组；弹层改异步；按视图拆包 | 阶段 7（部分） |
| P1-15 | `backend/app/api/import_export.py` 等上传路由 | 上传有按类型大小上限与临时文件名 uuid 化（无路径穿越），但未校验扩展名与文件魔数，错误依赖解析器 | 非法文件到解析阶段才报错，错误信息不统一 | 统一上传校验助手：扩展名白名单 + 魔数/空文件 + 大小上限 | 阶段 3 |
| P1-16 | `backend/scripts/check_openapi.py`、`frontend/package.json` `gen:openapi` | 前端 `gen:openapi` 硬编码 `.venv/Scripts/python.exe`，Linux/macOS 失败 | 非 Windows 开发无法一键刷新契约 | 按平台选择解释器（本仓当前环境无 .venv，本轮用等效命令生成并在文档记录） | 阶段 7/10 |

### 3.3 P2

| # | 位置 | 问题 | 推荐方案 | 处理阶段 |
|---|---|---|---|---|
| P2-1 | `backend/app/main.py` 异常处理 | 业务层已有大量显式 `HTTPException`，但缺少统一异常处理层把数据库/未知异常映射为不泄露细节的 500 并记录 request_id | 增加统一异常处理器：`HTTPException` 保持原结构，SQLAlchemy 异常 / 未知异常返回通用文案并记日志 | 阶段 6 |
| P2-2 | `services` 与 `api` 边界 | 部分路由直接写 SQLAlchemy 查询（列表筛选、统计）；`services` 中亦有交叉调用 | 先固化「路由只做参数校验与编排，查询与事务在 service」的规范，逐步收口，不做一次性搬迁 | 阶段 6（规范 + 局部） |
| P2-3 | 数据库索引 | 常用筛选列（records.library_id、title_norm、class_no、holdings.barcode、loans.reader_id/returned_at、readers.card_no）已有索引；复合排序与统计查询未见覆盖 | 用 `EXPLAIN ANALYZE` 在基准数据集上确认慢查询后再加索引，禁止盲目加 | 阶段 5/8 |
| P2-4 | 备份/恢复运维 | 启动器默认保留 7 份，但恢复步骤、校验口径、演练流程未成文档 | 写 `DATABASE_REPORT.md` 与 `DEPLOYMENT_GUIDE.md` 的备份恢复章节，提供 `portable_db.py drill` 用法 | 阶段 5/10 |
| P2-5 | 前端测试覆盖 | Dashboard、Stats 无组件测试；RecordEdit 缺完整保存链；只读角色按钮矩阵缺断言 | 优先补 Dashboard/Stats 冒烟、ClassLoans/Readers 权限展示、RecordEdit 保存链 | 阶段 9 |
| P2-6 | 前端样式 | 9 份样式表 341 处六位 hex、142 处非令牌圆角、235 处内联 style、7 处半像素字号；新旧两套令牌并存 | 先清 admin 内联样式与半像素字号，再令牌化；legacy 别名指向新令牌 | 阶段 7（部分：令牌与 MarcBrowser） |
| P2-7 | `frontend/src/lib/api.ts` 下载 | `responseType: 'blob'` 时后端 JSON 错误体被当 Blob 丢弃 | 识别 `content-type: application/json` 的 blob 转文本走 `detailOf()` | 阶段 7 |
| P2-8 | 前端会话 | `logout()` 未清 `OPERATOR_KEY`；多标签页无会话同步；`jianji:unauthorized` 死监听 | 清理监听与 operator；登出/401 广播 | 阶段 7（清理部分） |
| P2-9 | `frontend/src/lib/useTaskPolling.ts` | 轮询无在途标志，刷新可能并发 | 加 inflight 合并 | 阶段 7 |
| P2-10 | 依赖与版本 | `pyproject.toml` 要求 Python ≥3.11，README 写 3.10+；Node 版本未在 README 明确 | README、pyproject、CI 三处统一（阶段 2 已统一为 Python 3.12+，Node 20+ 写入 README） | 阶段 2（已完成） |
| P2-11 | 文档 | `docs/` 多份历史评估与规范，部分口径与现状不一致（如字号表） | 以代码令牌为准修订；本轮产出 `docs/optimization/` 全套报告 | 阶段 10 |
| P2-12 | 性能数据 | 无基准数据集与延迟数据，任何优化都缺依据 | 构造 1 万/5 万/10 万书目 + 50 万馆藏数据集，实测检索/条码/借还/统计/分页 P50/P95/P99 | 阶段 8 |

---

## 4. 可能产生的业务影响（摘要）

1. **审计缺失（P0-1）**：业务已提交但日志丢失时，出问题无法追溯；借还、权限、设置等写操作完全不在操作日志里，只存在于单个接口自己的业务表，不符合「关键操作可追溯」目标。
2. **配置漂移（P0-2）**：会话时长、超时、上传上限前后端各写一份，改一处漏一处，用户可见行为不一致。
3. **备份不可验证（P0-3）**：备份文件损坏或恢复不完整无法提前知道，真正恢复时才发现失败。
4. **认证审计与回归缺口（P1-2、P1-4）**：暴力尝试与异常登录没有可查记录；认证/权限改动没有自动化回归。
5. **前端权限与并发缺陷（P1-6~P1-10）**：只读账号可点写入口、409 冲突没有出路、逾期拦截滞后，都是馆员日常会遇到的体验问题。

---

## 5. 推荐的实施顺序（与执行方案一致）

| 顺序 | 阶段 | 关键交付 |
|---|---|---|
| 1 | 全面审查 | 本报告 |
| 2 | 配置统一 | `core/config.py`、`/api/config`、前端 `clientConfig.ts`、`.env.example`、README 对齐 |
| 3 | 安全体系 | 安全响应头补齐、上传校验、认证/权限矩阵/越权回归测试、`SECURITY_REPORT.md` |
| 4 | 日志可靠性 | 事务发件箱、接口级操作审计、登录审计、worker 重试与清理、故障注入测试 |
| 5 | 数据库与备份 | 备份校验和/序列/约束/抽样检查、临时库恢复演练、`DATABASE_REPORT.md` |
| 6 | 后端重构 | 拆分 `main.py` 为 factory / middleware / workers，保留兼容导出，统一异常处理 |
| 7 | 前端优化 | ClassLoans 权限、RecordEdit 409、借还规则前置、MarcBrowser 令牌、门户暗色、下载错误体、会话清理等 |
| 8 | 性能基准 | 基准数据生成脚本 + 八类操作实测 + `PERFORMANCE_REPORT.md` |
| 9 | 测试与 CI | 补齐 `test_auth.py`、`test_capabilities.py`、增强 CI（前端测试、构建、迁移与 OpenAPI 校验） |
| 10 | 部署交付 | `DEPLOYMENT_GUIDE.md`、`CHANGELOG.md`、`FINAL_REPORT.md`，Windows 部署路径回归说明 |

---

## 6. 涉及文件（基线关键文件）

- 后端：`backend/app/main.py`、`backend/app/db.py`、`backend/app/core/{perm,capabilities,route_meta,security,throttle,oplog,deployment}.py`、`backend/app/api/auth.py`、`backend/app/services/{auth,record_logs,batch,import_export,portable_db}.py`、`backend/app/models/{__init__,system,catalog,_events}.py`、`backend/migrations/versions/*`。
- 前端：`frontend/src/lib/{api,auth,session,router,usePagedList}.ts`、`frontend/src/admin/views/{ClassLoans,RecordEdit(legacy),Circulation,Stats,Users,ImportExport,Inventory,Logs}.vue`、`frontend/src/admin/components/MarcBrowser.vue`、`frontend/src/styles/*.css`、`frontend/tests/router-guard.test.ts`、`frontend/vite.config.ts`。
- 部署：`launcher/Launcher.cs`、`backend/scripts/portable_db.py`、`.github/workflows/ci.yml`。

---

## 7. 基线实测数据（审查时点）

| 项目 | 结果 |
|---|---|
| 后端 pytest（基线 50 个用例） | 50 passed（约 200 秒），ruff 通过，Alembic 单 head |
| 后端路由 | 240 个 API 操作，13 个模块，7 个公开路径（阶段 2 后含 `/api/config`） |
| 前端类型检查 / ESLint | `vue-tsc` 0 错误；`eslint` 0 报错 |
| 前端测试 | 默认线程池约 261 秒；`pool=vmThreads` 约 24 秒；1 个预存超时失败（`router-guard` 写级编目员进入编辑页） |
| 前端构建 | `vite build` 成功；入口 JS 243.28 kB（gzip 93.64 kB），共享 `api-*.js` 282.03 kB（gzip 95.03 kB） |

> 上述为审查阶段实测；后续阶段的测试结果见 `TEST_REPORT.md` 与 `FINAL_REPORT.md`。