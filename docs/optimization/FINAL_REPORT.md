# JianjiLIB 全面优化最终报告（FINAL_REPORT）

- 仓库：`JianjiLIB-source`，分支 `optimization/2026-12`，基线 `d91d98a`，最终提交为阶段 10 交付提交（见 `git log`）。
- 阶段提交：`9378c83`（阶段 2）、`2170b20`（阶段 4）、`ce919b7`（阶段 1）、`8d51b7d`（阶段 3）、`520fb04`（阶段 6）、
  `7f4cd25`（阶段 5）、`a3ad821`（阶段 8）、`366d8ca`（阶段 7）、`4013f1f`（阶段 9）、阶段 10 文档提交。
- 交付文档共 9 份：`AUDIT_REPORT.md`、`IMPLEMENTATION_PLAN.md`、`CHANGELOG.md`、`SECURITY_REPORT.md`、
  `DATABASE_REPORT.md`、`PERFORMANCE_REPORT.md`、`TEST_REPORT.md`、`DEPLOYMENT_GUIDE.md`、`FINAL_REPORT.md`，
  另附 3 份基准原始数据 `benchmark-{1w,5w,10w}.json`。
- **诚实声明**：阶段 1–8 已完成并通过本地验收；阶段 9 本地验证通过但远程 GitHub Actions 未运行、全量后端单次 pytest 未在时限内跑完；
  阶段 10 文档交付完成但 **Windows 便携部署回归未执行**，因此阶段 10 的“Windows 部署回归通过”验收门槛未满足。未执行项不写成通过。
- **2026-12-20 补测更新**：在一次性隔离 PG16 上完成修复后全量后端 pytest（`245 passed, 1 warning in 66.34s`），
  并在 Windows SHPC 真机完成便携包冒烟与 12 项清单自动化回归（详见 `TEST_REPORT.md` 与 `DEPLOYMENT_GUIDE.md` §8.1）；
  启动器 GUI 按钮交互、局域网跨机限制、HTTPS 真实证书、真实浏览器 E2E 仍为待人工核对项。

- **2026-12-20 二次收尾（12 项遗留清零）**：上一轮列出的 12 项「已知产品债」全部代码清零并验证：
  ① 发货清单导入后端任务化（`/api/jobs/import-delivery-excel` + `services/delivery_job.py` + 前端任务/轮询衔接）；
  ② 预览缓存迁 DB 表 `preview_cache`；③ `api/ai.py` 拆出 `api/settings.py`；④ 逾期名单 PII 路由归 `readers` 模块+前端门控；
  ⑤ 对比度：新增 `--primary-solid`（亮 `#175e54`/暗 `#237666`），白/纸白/90% 白字实底全部 ≥4.85:1 并全站扫描禁止回退；
  ⑥ 删除 `reader.css` 旧门户 v3 全部 `rp-*` 死样式（typography WARN 274→263）；⑦ Dashboard 借阅/读者/预约多 SQL 合并（`FILTER` 聚合）；
  ⑧ Dashboard 真实下发 `catalog_todos[]`/`catalog_kpis`；⑨ 荐购备案独立 `filed_by/filed_at` 列（迁移 `c3d4e5f6a7b8`）；
  ⑩ `seed_demo.py` 旧参数已修，并实跑发现修掉 8 位演示条码被 7 位规则拒绝的新缺陷；⑪ 回归脚本版本化进 `scripts/run-regression.ps1`
  并改用 Bearer `/api/auth/me`；⑫ 独立 `mcpvenv` 真装 `mcp 2.3.0` 跑通 MCP 工具测试（8 passed，主环境 skip）。
  实跑：后端 `260 passed, 1 skipped in 107.95s`（MCP 环境另 8 passed）、ruff 通过、前端 `395 passed/53 files`、typecheck/lint/build/
  typography/迁移/OpenAPI 全过。**Windows SHPC 当轮掉线，按用户指示暂缓真机回归**，恢复后按 `DEPLOYMENT_GUIDE.md` §8.2 执行；
  仅剩无法自动替代的人工项：启动器窗口点按/文案、跨机局域网与网段限制实测、HTTPS 真实证书会话、真实浏览器 E2E。

## 1. 实际完成的优化

1. **全面审查（阶段 1）**：建立基线架构认知，登记 P0×3 / P1×16 / P2×12 问题与处理阶段，输出 `AUDIT_REPORT.md`。
2. **配置统一（阶段 2）**：后端 `pydantic-settings` 统一配置（`JIANJI_*`），新增公开 `/api/config`；前端由下发配置驱动；
   `.env.example`、README、版本要求对齐。
3. **安全优化（阶段 3）**：上传校验（扩展名/空文件/ZIP 结构/解压上限 256MB）、1MB JSON 请求体 413、安全响应头补齐
   （Permissions-Policy/COOP/no-store、仅 HTTPS HSTS）、补齐认证/权限矩阵/安全回归 53 条；保留 Bearer Token 决策并在安全报告说明理由。
4. **操作日志可靠性（阶段 4）**：PostgreSQL 事务发件箱 `oplog_outbox`（同事务提交、幂等、失败退避重试、人工重试、清理），
   记录级 + 接口级操作审计，登录成功/失败/限速审计 `login_audit_logs`（不记录口令）；新增迁移 `e8f9a0b1c2d3`。
5. **数据库与备份（阶段 5）**：`portable_db.py` 增加备份完整性、SHA-256、结构指纹（索引/约束/序列/alembic 版本）、
   序列检查、关键表抽样摘要、业务一致性冒烟；`drill` 独立临时实例恢复演练并清理；本机无 ICU 构建时条件回退 C 排序重试一次。
6. **后端架构重构（阶段 6）**：`main.py` 拆出 `app/factory.py`（lifespan/启动自检/静态托管/缓存头/统一异常处理），
   保留 `app.main` 兼容导出；未知异常统一 500 JSON + `request_id`/`X-Request-Id`，细节仅记日志。
7. **前端优化（阶段 7）**：ClassLoans 写操作权限门控与二次确认；RecordEdit 409 乐观锁冲突（刷新最新版本/强制覆盖）；
   Circulation 逾期/未缴罚款前置拦截；MarcBrowser 未定义 CSS 变量映射令牌；读者门户暗色主题；下载 blob 错误 JSON 解析；
   登出清 operator key；任务轮询/图书馆请求在途合并；Dashboard 总量口径与手动刷新；Stats 日期区间校验；密码上限与新旧校验；
   打印字号 pt 化；跨平台 OpenAPI 生成脚本与字体排版检查。
8. **性能基准（阶段 8）**：新增独立基准脚本，实跑 1w/5w/10w 三档（最高 10 万书目 / 50 万馆藏）并归档 JSON，
   产出 `PERFORMANCE_REPORT.md`（含慢查询定位与未测量局限）。
9. **自动化测试与 CI（阶段 9）**：新增后端 E2E 流程（含真实 backup→verify→drill 开关）、Dashboard/Stats 组件测试；
   CI 保留既有后端 ruff/pytest/migrations/openapi 与前端 typecheck/lint/test/build，并增加 typography 门禁。
10. **部署交付（阶段 10）**：新增实施计划、变更记录、测试报告、部署指南与本报告；部署指南区分开发/测试/单机/局域网/生产五种环境，
    并给出 Windows 安装/启动/连接失败/异常退出/升级/配置迁移/备份恢复/回滚与发布前人工回归清单。

## 2. 修改的文件（按类别）

- **后端配置/安全/日志/架构**：`.env.example`、`README.md`、`backend/app/core/config.py`(新)、`app/factory.py`(新)、
  `app/main.py`、`app/db.py`、`app/worker.py`、`app/models/{__init__,system}.py`、
  `app/api/{agents,auth,import_export,meta,portal,readers}.py`、`app/core/{oplog,perm}.py`、`app/io/excel.py`、
  `app/services/{auth,login_audit,oplog_outbox,portal_auth,record_logs}.py`、
  `migrations/versions/e8f9a0b1c2d3_oplog_outbox_and_audit.py`(新)、`requirements.lock.txt`、`openapi.json`。
- **数据库脚本与基准**：`backend/scripts/portable_db.py`、`backend/scripts/benchmark_perf.py`(新)。
- **后端测试**：`tests/conftest.py`、`tests/test_config.py`、`test_auth.py`、`test_capabilities.py`、`test_security.py`、
  `test_oplog_outbox.py`、`test_middleware_integration.py`、`test_e2e_flow.py`。
- **前端源码**：`package.json`、`scripts/gen-openapi.mjs`(新)、`src/lib/{api.ts,auth.ts,clientConfig.ts,api-types.ts,session.ts,useTaskPolling.ts}`、
  `src/legacy/api.ts`、`src/legacy/views/RecordEdit.vue`、`src/stores/libraries.ts`、
  `src/admin/components/MarcBrowser.vue`、`src/admin/views/{Account,Circulation,ClassLoans,Dashboard,Property,Stats}.vue`、
  `src/reader/{Account,SelfService}.vue`、`src/styles/{app,reader,stats-system}.css`、`vitest.config.ts`。
- **前端测试**：`tests/class-loans.test.ts`、`router-guard.test.ts`、`client-config.test.ts`、`session-expiry-config.test.ts`、
  `dashboard.test.ts`(新)、`stats-range.test.ts`(新)。
- **CI 与文档**：`.github/workflows/ci.yml`、`docs/optimization/*.md`、`docs/optimization/benchmark-*.json`。
- **未纳入提交**：`launcher/tests/ConfigTests.cs`（工作区既有换行差异，按约束不覆盖不加库）；未提交任何 `.env`、口令、数据库或备份文件。

## 3. 修复的问题（对应审查清单）

- **P0-1 操作日志丢失/覆盖不足** → 事务发件箱 + 接口级审计 + 登录审计，回滚不落箱、幂等投递、worker 兜底。
- **P0-2 配置分散漂移** → 统一 Settings + `/api/config` + 前端 clientConfig，前后端会话/超时/上传等口径一致。
- **P0-3 备份不可验证** → 校验和/结构指纹/序列/抽样摘要/冒烟/独立实例演练；演练真实通过。
- **P1 安全与权限**：响应头补齐、上传预检、53 条认证/权限/安全回归；前端 ClassLoans 权限门控、RecordEdit 409 冲突处理、
  Circulation 借书前置拦截。
- **P1 前端体验与工程化**：MarcBrowser 令牌、读者门户暗色、下载错误 JSON、登出清理、轮询合并、Dashboard/Stats 细节、
  跨平台 OpenAPI 脚本、路由守卫测试超时问题、字体排版门禁。
- **P1/P2 后端可维护性**：`main.py` 拆分与统一异常响应、未知异常不泄露细节、请求可追踪。
- 未修复：P1-13 全量拉取无服务端分页（部分页面）、P1-12 深度统计指标、P2-6 历史样式令牌清理、P2-11 历史文档口径等留后续。

## 4. 新增的测试

- 后端新增/补齐 6 个测试文件：`test_config.py`(9 defs)、`test_auth.py`(14)、`test_capabilities.py`(30 参数化用例)、
  `test_security.py`(9)、`test_oplog_outbox.py`(9)、`test_middleware_integration.py`(3)、`test_e2e_flow.py`(1)；
  全仓当前共 **125 条**收集用例（22 个文件）。
- 前端新增/更新：`client-config.test.ts`、`session-expiry-config.test.ts`、`class-loans.test.ts`（确认框与取消）、
  `router-guard.test.ts`、`dashboard.test.ts`(2)、`stats-range.test.ts`(2)；全量 48 文件 **339 条**。

## 5. 所有测试的执行结果（详见 `TEST_REPORT.md`）

- 通过：`test_security.py` 9 passed；`test_auth.py`+`test_capabilities.py` 44 passed；阶段 6 相关 5 文件 22 passed；
  `test_portable_db_cli.py` 1 passed；`test_e2e_flow.py`（配置 E2E 环境，含真实 backup→verify→drill）**1 passed in 44.29s**；
  前端 typecheck / lint 通过；Vitest **339 passed / 48 files（53.20s）**；typography BLOCK 0/WARN 274；`npm run build` 成功（30.07s）；
  ruff 通过；迁移与 OpenAPI 漂移检查通过（阶段内实测）。
- 未完成/未执行：**最终代码一次完整后端 `pytest -q` 未跑完**（受环境约 10 分钟进程清理限制，在 82/125 处进程与测试 PG 同时被终止，
  已执行 82 条全部通过、无失败断言；发布前应在稳定环境/CI 重跑全部 125 条）；**GitHub Actions 远程流水线未触发**；
  真实浏览器 E2E、DAST/渗透、并发/长稳、断电模拟未做。

## 6. 性能变化与测试依据

- 本次**没有“优化前后”同口径对比数据**，因此不声称性能提升百分比；`PERFORMANCE_REPORT.md` 给出的是真实基线测量与瓶颈定位。
- 10 万书目 / 50 万馆藏（2 vCPU/4GB、PG16.2、TestClient）：ISBN 检索 10.5ms、图书关键词检索 37.9ms、条码检索 19.8ms、
  读者检索 10.4ms、借书 45.6ms、借还一组 42.9ms、借阅列表 9.4ms、流通统计 15.1ms、第 50 页分页 95.3ms；
  1w→10w 规模关键词检索 25.2→37.9ms、借书 42.8→45.6ms，无超线性劣化。
- 已定位瓶颈：`/stats/overview` 544.7ms、`/stats/breakdown?dim=classify` 469.6ms（15 次迭代全部触发 >100ms 慢查询，
  为全表聚合扫描），建议后续加 `holdings(library_id,status,record_id)` 覆盖索引或汇总/缓存并复跑 EXPLAIN ANALYZE；
  深分页线性变慢，建议优先游标分页或限制深页。
- 原始数据：`benchmark-1w.json` / `benchmark-5w.json` / `benchmark-10w.json`；局限：TestClient 非真实网络、同机 DB、fsync=off、单请求顺序、无并发/soak。

## 7. 尚未解决的问题与风险

1. 上述后端全量单次回归未在本环境完整结束、远程 CI 未确认；发布前必须补跑。
2. 统计聚合慢查询（10 万/50 万下约 0.47–0.54s）未优化；深分页、借还写路径约 60 条 SQL 可后续合并。
3. 历史样式 typography WARN 263 为存量（reader.css v3 死样式已清）；部分页面（Users/ImportExport/Inventory）仍全量拉取。
4. `seed_demo.py` 参数不匹配与 8 位演示条码位数规则均已修复并在独立库实跑通过（2026-12-20 二次收尾）。
5. 安全残留：Bearer Token 存 localStorage（XSS 由 CSP/转义缓解）、未做 DAST/渗透、真实 HTTPS 反代下 HSTS 仅单测验证。
6. 备份/演练未在 Windows 真机、断电/强杀场景验证；Linux 无 ICU 构建下走 C 排序回退（中文仍 UTF8，仅排序规则差异）。

## 8. 需要人工操作的数据库迁移

- 仅前向迁移（`e8f9a0b1c2d3`、`b2b0a1c2d3e4`、`c3d4e5f6a7b8`：新表 `preview_cache` 与 `acquisition_requests.filed_by/filed_at`，**无删除列/表，无人工数据回填**），当前 head `f2a3b4c5d6e7`（阶段 11 新增 `jobs.dedupe_key` 与部分唯一索引）。
- 升级前需人工：停止服务 → 备份并校验（`portable_db.py backup` + `verify`）→ 执行 `alembic upgrade head` → 启动冒烟。属常规自动迁移，但备份步骤必须人工确认。
- 回滚不建议依赖 `alembic downgrade`（不能恢复业务数据）；生产回滚应“整目录换回 + 整库还原”，详见 `DEPLOYMENT_GUIDE.md` / `docs/升级与回滚手册.md`。

## 9. Windows 部署是否通过验证

- 上一轮（2026-12-20 早段）已在 Windows SHPC 真机完成 12 项自动化回归与启动器编译/进程存活；本轮二次收尾期间 SHPC 掉线，
  按用户指示暂缓真机重跑（详见 `DEPLOYMENT_GUIDE.md` §8.2）。Windows 恢复后需基于最新提交（含迁移 `c3d4e5f6a7b8`）重跑
  `verify-portable.ps1` 与仓库内 `scripts/run-regression.ps1`，并完成 §8 人工 GUI/跨机/HTTPS 项。

## 10. 后续建议

1. 在稳定环境/CI 完整跑 `pytest -q`（125 条）并推送分支确认 GitHub Actions 全绿；随后再做 Windows 真机部署回归。
2. 对统计聚合加覆盖索引/缓存并用基准脚本复测；补深分页限制与借还 SQL 合并。
3. 补真实浏览器 E2E（登录、借还、导入导出）、并发与长稳基准、真实 HTTPS 反代验证及一次 DAST。
4. 清理 typography 历史 WARN、推进服务端分页与旧样式令牌收口；另行修复 `seed_demo.py` 参数不匹配。
5. 建立定期 `backup → verify → drill` 计划任务与告警；每次升级按升级/回滚手册在非生产库先演练。

- **2026-12-20 三轮补强（导入在途去重/幂等）**：为 `POST /api/jobs/import-iso`、`POST /api/jobs/import-delivery-excel`、
  `POST /api/jobs/batch-cataloging` 增加后端在途去重：以操作人+任务类型+文件内容摘要+规范化参数生成 `dedupe_key`，
  迁移 `f2a3b4c5d6e7` 在 `jobs` 上建部分唯一索引 `uq_jobs_inflight_dedupe`（仅 pending/running/cancelling 且非空键），
  在途重复提交（刷新/多标签/直接调 API/网络重试/并发竞态）复用已有 job 并返回 `deduplicated=true` 与同一 `job_id`，
  终态后可再次导入。前端三处提交衔接复用提示与轮询；新增后端 pytest 12 条、前端 vitest 3 条。
  实跑后端 `272 passed, 1 skipped in 103.87s`、前端 `398 passed/54 files`，ruff/迁移升降级/OpenAPI/typecheck/lint/build/typography
  全部通过；Windows 真机回归与远端推送结果见 `DEPLOYMENT_GUIDE.md` §8.3。
