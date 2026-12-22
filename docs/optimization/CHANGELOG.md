# JianjiLIB 优化变更记录（CHANGELOG）

- 分支：`optimization/2026-12`，基线 `d91d98a`；下述提交均在本分支，未直接改 `main`。
- 提交信息描述实际修改；工作区既有 `launcher/tests/ConfigTests.cs` 换行差异未纳入任何提交。
- 最终回归结果与未执行项见 `TEST_REPORT.md`、`FINAL_REPORT.md`。

## 阶段 1 · 文档审查 — `ce919b7`
- 新增 `docs/optimization/AUDIT_REPORT.md`：基线架构、核心业务模块、P0（3）/P1（16）/P2（12）问题清单与实施顺序。

## 阶段 2 · 配置统一 — `9378c83`
- 新增 `backend/app/core/config.py`：`pydantic-settings` 统一配置（前缀 `JIANJI_`），集中管理数据库、令牌、会话、超时、
  分页、上传上限、备份保留、慢查询阈值等；非法值回退默认并告警。
- `backend/app/main.py`、`db.py`、`api/{auth,meta,readers,import_export}.py`、`services/{auth,portal_auth}.py` 改为读取统一配置；
  `meta.py` 提供公开只读 `GET /api/config`。
- 新增 `backend/tests/test_config.py`。
- 前端新增 `src/lib/clientConfig.ts` 及测试 `client-config.test.ts`、`session-expiry-config.test.ts`，`api.ts`/`auth.ts`/`session.ts`/
  `legacy/api.ts` 改为消费下发的会话天数与超时配置。
- 更新 `.env.example`、`README.md`、`requirements.lock.txt`、`openapi.json`、`api-types.ts`。

## 阶段 3 · 安全优化 — `8d51b7d`（部分响应头/登录审计随 `2170b20`）
- 上传预检：`app/io/excel.py`、`api/import_export.py`、`api/readers.py` 增加扩展名白名单、空文件、ZIP 结构与成员、
  解压总量上限（≤256MB）、错误信息统一 400；JSON 请求体上限 413。
- 安全响应头补全：`Permissions-Policy`、`Cross-Origin-Opener-Policy`、`X-Permitted-Cross-Domain-Policies`、
  API `Cache-Control: no-store`、仅 HTTPS 请求下发 HSTS（`main.py`，随阶段 4 提交）。
- 新增 `backend/tests/test_auth.py`(14)、`test_capabilities.py`(30)、`test_security.py`(9)；`conftest.py` 清表前后刷新鉴权缓存。
- 新增 `docs/optimization/SECURITY_REPORT.md`；刷新 `openapi.json`、`api-types.ts`。

## 阶段 4 · 操作日志可靠性 — `2170b20`
- 新增迁移 `e8f9a0b1c2d3_oplog_outbox_and_audit.py`：`oplog_outbox`、`login_audit_logs` 及相关索引。
- 新增 `services/oplog_outbox.py`（事务发件箱：同事务入队、event_id 幂等、失败重试/退避、人工重试、清理）。
- 改造 `core/oplog.py`、`core/perm.py`、`api/{agents,auth,portal}.py`、`services/{login_audit,record_logs}.py`、`worker.py`：
  记录级与接口级操作审计、登录成功/失败/限速审计（不记口令）、请求结束快路径投递 + worker 兜底。
- 新增 `backend/tests/test_oplog_outbox.py`（9 个测试，含事务回滚不落发件箱、幂等、重试、审计查询）。

## 阶段 5 · 数据库与备份 — `7f4cd25` + 阶段 9 补丁
- `backend/scripts/portable_db.py`：备份归档条目检查、SHA-256、结构指纹（索引/约束/序列/`alembic_version`）、
  序列检查、关键表抽样 md5、业务一致性冒烟；manifest 增 `sha256`/`schema`/`verify_entries`；`drill` 使用独立临时实例与
  临时库并清理；`verify` 兼容无 manifest 旧备份。
- 阶段 9 补丁：`init_cluster` 在本机无 ICU 构建下仅对 `ICU is not supported` 错误清理半成品并退回默认 C 排序重试一次；
  其他错误保持失败并保留原始日志。
- 新增 `docs/optimization/DATABASE_REPORT.md`。

## 阶段 6 · 后端架构重构 — `520fb04`
- 新增 `backend/app/factory.py`：`create_app()` 装配应用、lifespan、启动自检、静态托管、缓存头、统一异常处理。
- `backend/app/main.py` 保留兼容导出与中间件类，缩减为 752 行（原 1088 行）；`from . import main as _runtime` 保持
  monkeypatch（`ACCESS_TOKEN`、`SLOW_REQUEST_SECONDS` 等）兼容。
- 统一异常响应：`HTTPException` 保持 `{"detail"}`，`RequestValidationError` 保持 detail 数组，未捕获异常返回通用 500 JSON
  与 `request_id`、响应头 `X-Request-Id`，细节只进日志。
- 新增 `backend/tests/test_middleware_integration.py`（3 条）。

## 阶段 7 · 前端架构与体验 — `366d8ca`
- 权限与确认：`ClassLoans.vue` 写操作 `can('circulation','write')` 门控，单册/整班归还二次确认；`Circulation.vue` 借书扫码前置读取
  `block_on_overdue`/`fines.block_on_unpaid` 开关并拦截提示。
- 并发与错误处理：`RecordEdit.vue` 409 乐观锁冲突展示后端 message/hint，提供刷新最新版本/强制覆盖；`api.ts` 解析 blob 错误 JSON；
  `auth.ts` 移除死监听；`useTaskPolling.ts` 在途合并/重入；`libraries.ts` 复用在途请求。
- 视觉与主题：`MarcBrowser.vue` 未定义 CSS 变量映射设计令牌；`reader.css` 暗色主题覆盖；`Dashboard.vue` 馆藏总量取 KPI
  `collection_copies` 并加手动刷新；`Stats.vue` 日期区间 `from > to` 校验与禁用；`Account.vue` 密码上限/新旧校验；打印字号 pt 化。
- 工程化：`scripts/gen-openapi.mjs` 跨平台生成脚本（`JIANJI_PYTHON` 可指定解释器）；`package.json` 新增 `check:typography`；
  `vitest.config.ts` 设 `pool: vmThreads`、timeout；新增/更新 `class-loans.test.ts`、`router-guard.test.ts`（`dashboard.test.ts`、
  `stats-range.test.ts` 在阶段 9 提交）。

## 阶段 8 · 性能基准 — `a3ad821`
- 新增 `backend/scripts/benchmark_perf.py`：自建独立 `jianji_bench` 库，SQL 造数，TestClient + SQL 探针，输出 JSON。
- 实跑 1w/5w/10w 书目（5w/25w/50w 馆藏）三档，归档 `docs/optimization/benchmark-{1w,5w,10w}.json`。
- 新增 `docs/optimization/PERFORMANCE_REPORT.md`：记录数据、慢查询定位（`/stats/overview`、`/stats/breakdown` 为聚合扫描瓶颈）、
  复现方式与未测量局限；未声称无数据支撑的“优化百分比”。

## 阶段 9 · 自动化测试与 CI — `4013f1f`
- 后端新增 `tests/test_e2e_flow.py`：管理员登录→创建图书→创建读者→借书→还书→查借阅历史→修改图书（乐观锁）→
  查记录日志/操作审计/登录审计；配置 `JIANJI_E2E_PGDATA`/`JIANJI_E2E_BACKUP_DIR` 时继续真实执行
  `portable_db.py backup → verify → drill` 并校验恢复行数与一致性（未配置时 API 流程断言仍完整执行并返回，不标记跳过）。
- 前端新增 `tests/dashboard.test.ts`（KPI 总量口径、手动刷新、失败重试）与 `tests/stats-range.test.ts`
  （概览加载、日期区间倒置提示与查询/导出禁用）。
- `.github/workflows/ci.yml`：前端 ESLint 后新增 `npm run check:typography`（`--strict`，BLOCK=0 门禁）；既有
  ruff/pytest/migrations/openapi 与 typecheck/lint/test/build 全部保留。
- `docs/optimization/DATABASE_REPORT.md`：同步 ICU 条件回退与 E2E 演练结果。

## 阶段 10 · 部署与交付 — `阶段 10 交付提交`
- 新增 `docs/optimization/IMPLEMENTATION_PLAN.md`、`CHANGELOG.md`、`TEST_REPORT.md`、`DEPLOYMENT_GUIDE.md`、`FINAL_REPORT.md`。
- 明确区分开发/测试/单机/局域网/生产环境；记录 Windows 部署回归未在本次环境执行及人工清单。

## 二次收尾 · 12 项遗留清零（2026-12-20，提交见 git log / 汇报）
- 后端：发货清单导入任务化（`services/delivery_job.py`、`POST /api/jobs/import-delivery-excel`、`worker.run_job` 分发、
  `delivery_import.py` 回调/分块提交/取消）；预览缓存迁 DB `preview_cache` 表并加 `Settings.preview_cache_bytes`；
  `api/ai.py` 拆出 `api/settings.py`；`perm._EXACT` 将 `/api/circulation/overdue/*` 归 `readers` 模块；
  `dashboard.py` 合并借阅/读者/预约 SQL，真实下发 `catalog_todos[]`/`catalog_kpis`；荐购备案独立 `filed_by/filed_at`；
  新迁移 `c3d4e5f6a7b8_preview_cache_and_filed_by.py`；`seed_demo.py` 为演示库放开条码位数 `[7,8]`；
  `mcp_server.py` 新增 `import_delivery_excel_async`（19 个工具）。
- 前端：`ImportExport.vue` 发货清单创建走 `/jobs/import-delivery-excel` + 轮询/结果回填/取消/新建库恢复；
  `Circulation.vue` 逾期导出/打印按 `readers` 读权限门控；`Acquisition.vue` 展示备案时间/操作人；`Dashboard.vue` 真实待办空态文案；
  新增 `--primary-solid/--primary-solid-hover` 令牌并替换白字实底主按钮/门户 chip；删除 `reader.css` v3 `.rp-*` 死样式；
  重生成 `backend/openapi.json` 与 `frontend/src/lib/api-types.ts`。
- 测试：新增 `backend/tests/test_p0_followups.py`（13）、`backend/tests/test_mcp_server.py`（8，主环境 skip、mcpvenv 实跑）、
  更新 `test_p0_import_pipeline.py`/`test_p0_sources.py`/`conftest.py`；前端新增 `remediation-2026-12.test.ts`（8）、
  更新 `import-library-digits.test.ts`/`dashboard.test.ts`/`p0-admin-views-a.test.ts`。实跑：后端 259 passed + 1 skipped（107.95s），
  MCP 独立环境 8 passed，前端 395 passed/53 files，typecheck/lint/build/typography/迁移/OpenAPI 全过。
- 脚本：新增版本化 `scripts/run-regression.ps1`（Bearer `/api/auth/me`、仅 Cookie 断言 401、全链路便携回归）；
  Windows SHPC 掉线，本轮真机回归暂缓；人工项见 `DEPLOYMENT_GUIDE.md` §8.2。

## 阶段 11 · 导入任务后端在途去重/幂等（2026-12-20）
- 任务模型 `Job` 新增 `dedupe_key`（sha256：操作人 + 任务类型 + 文件内容摘要 + 规范化参数），迁移
  `f2a3b4c5d6e7_job_inflight_dedupe.py` 建立部分唯一索引 `uq_jobs_inflight_dedupe`
  （`status IN ('pending','running','cancelling') AND dedupe_key IS NOT NULL`）。
- 新增 `app/services/job_dedupe.py`（`file_sha256` / `build_dedupe_key` / `find_inflight_job`）；
  `POST /api/jobs/import-iso`、`POST /api/jobs/import-delivery-excel`、`POST /api/jobs/batch-cataloging`
  统一为：无副作用校验 → 落临时文件 → 预查在途任务（命中直接复用）→ 建库/设位数副作用 → 插入待处理任务
  （唯一索引冲突回滚并复用胜出任务）→ 单事务提交。响应新增 `deduplicated`，在途期间复用同一 `job_id`；
  任务进入 done/error/cancelled 后释放索引，可合法再次导入。新建库同名竞态（409）亦兜底复用同键在途任务。
- 前端 `ImportExport.vue` 三处提交识别 `deduplicated`：提示「检测到相同文件与参数的任务正在处理中，已复用任务 #id」
  并沿用原 `job_id` 轮询/恢复上下文；新增 `tests/import-job-dedupe.test.ts`（3 条）。
- 后端新增 `tests/test_job_dedupe.py`（12 条）：三端点重复命中、不同文件/参数/操作人隔离、mapping 空白规范化、
  终态（done/error/cancelled）后可重试、部分唯一索引仅拦截在途/pending·running·cancelling、竞态 IntegrityError
  复用胜出任务并清理临时文件、新建库同名竞态复用、失败请求不落盘。
- 更新 `openapi.json`/`api-types.ts`；`scripts/run-regression.ps1` head 断言升至 `f2a3b4c5d6e7` 并新增
  `import-dedupe` 真机断言（同文件重复提交复用任务）。实跑：后端 `272 passed, 1 skipped in 103.87s`，
  前端 `398 passed / 54 files`，ruff/typecheck/lint/build/typography/迁移升降级/check_openapi 全过。

## 1080P 桌面排版专项（2026-12-20）
- 工作台移除「新书上架」卡片与相关死样式；去掉后底排三卡（逾期与待办 / 编目待办 / 热门借阅）
  在 1080P 一屏完整显示，工作台首屏不再纵向滚动。
- 图书库列表条码列去掉重复的「（等 N 册）」副文案（复本数只保留 ISBN 列 ×N 胶囊），并强制条码单行；
  1920×945 实测首屏由约 9 行提升到 15 行，工具条/上下分页固定、表体内部滚动且表头吸顶。
- 新增 1080P 桌面紧凑档（`min-width: 1241px and max-height: 1080px`）：统一压缩顶栏、内容区、
  指标卡、工具条、筛选控件、卡片头、表格单元与分页栏的纵向留白；2K/1440p 视口不受影响。
- 借还台压缩指标与当前外借列表，使下方借阅记录抬头进入首屏；统计/评估页压缩深绿横幅，
  首屏显示分馆总览、层级图表与分类占比；财产登记表格高度扣除底部分页栏后整页与上下分页
  一屏完整显示；读者页去掉与分页栏重复的「共 N 位读者」行。
- 测试：新增/更新 Dashboard 与 RecordList 断言（不再渲染新书上架、不再输出「等 N 册」、
  ×N 胶囊仍保留）；1920×945 / 1920×1080 / 1366×768 / 1920×1200 多视口实测无横向溢出。

## 侧栏精简、设置内嵌报表与书标预览缩放（2026-12-20）
- 「达标评估报表」「登录账」移出侧栏「统计」分组，改为「全局设置」分区（`Settings.vue`
  的 `assessment` / `accession`，按 `stats` 读权限显示）；独立路由 `/admin/assessment`、
  `/admin/accession` 保留供深链访问。`Accession.vue` 增加嵌入态判断，筛选条件不再写入
  宿主 `/admin/settings` 的 URL；顶栏副标题更新为「图书库、规则、报表与数据工具」。
- 1080P 紧凑档补侧栏压缩（品牌头、板块切换、分组标题、导航项高度、底部账户卡），
  实测 1920×945 / 1920×1080 / 1920×900 / 1536×864 在编目、借阅两个板块下
  `.sidebar-nav` 均为 `scrollHeight == clientHeight`，不再出现侧栏滚动条。
- `Labels.vue` 打印预览增加「预览缩放」控制条：`− / +` 按 10% 步进、百分比输入框
  （25%~300%，回车/失焦生效）、「适应宽度」恢复自动适配，手动倍率写入
  `localStorage`；缩放仅影响屏上预览，不影响打印输出。修复放大到 >100% 时内层纸面
  居中偏移导致左侧留白/右侧被裁的问题（`.label-sheet` 改为贴左上角）。
- 测试：新增 `nav` 断言（评估/登录账不在侧栏）与书标预览缩放回归（手动 150%、
  超界夹紧 300%、适应宽度复位）；前端 **55 个测试文件 / 409 条测试通过**，
  typecheck/lint/build/typography 全过；设置页两个新分区通过 1920×945 真机渲染实测。

## 侧栏等比缩放重调（2026-12-20）
- 删除 1080P 固定紧凑侧栏断点（35px 导航项 / 13px 字号），改为基于视口高度的连续流体缩放：
  `.app` 定义 `--side-base: clamp(11.2px, 1.66vh, 24px)` 与
  `--side-w: clamp(200px, calc(var(--side-base) * 15.8), 320px)`，品牌头、波浪线、板块切换、
  导航分组/导航项、图标/徽标、底部账户卡均按同一基准等比计算（`frontend/src/styles/admin.css`）。
- 以 1080P 浏览器实际可用高度 945px 为基准调校：侧栏宽 248px、导航项高 40px、导航字号 14px、
  品牌名 22px，恢复舒展观感但保留全部 11 个目录入口与账户卡；更小/更大的视口按同一比例连续缩放，
  不再在断点处突变。
- 修正 `app.css` 后加载覆盖侧栏内边距（固定 24px）与遮罩渐隐的问题，改为随基准缩放，确保小视口
  不溢出。实测 1280×720 / 1366×768 / 1536×864 / 1920×900 / 1920×945 / 1920×1080 /
  2560×1300 / 2560×1440 / 3840×2160 侧栏均 `scrollHeight == clientHeight`、页面无横向溢出；
  945px 高下导航字体 14px、导航项 40px、侧栏 248px。
- 验证：`typecheck`、`lint`、`check:typography`（BLOCK 0 / WARN 279）、`build` 与全量 Vitest
  **55 files / 409 tests passed**。

## 主分支 HIG 布局审计优化（2026-12-22）
- 参照 Apple HIG Layout 的视觉层级、对齐、分组与尺寸类原则，在保留既有颜色令牌的前提下优化主分支工作台与壳层：
  - 顶栏标题对齐内容左缘：侧栏「收起」按钮移入品牌头右侧（与主题按钮并排），仅侧栏已收起时在顶栏显示「展开」；
    侧栏宽度 ≤228px 时通过容器查询隐藏英文副标 `JIANJI LIBRARY`，避免品牌文字与按钮重叠。
  - 工作台 KPI 建立主次：首张「今日外借」保留品牌深绿实底并加宽（≥1441px），其余三张回到白底卡片；
    深色主题保持同一主次关系。信息小字统一用 `--muted`/提高深绿底小字对比度至 ≥4.5:1。
  - 工作台顶部工具行左侧补上「今日概览」标题层，右侧保留数据日期与刷新按钮；1080P 紧凑档卡片间距
    由 10px 归整为 `--space-3`（12px），1920×945 仍一屏完整显示。
  - 图标侧栏隐藏分组标题，仅保留分隔线；修复 1024×768 下侧栏导航溢出（`scrollHeight 582 → 539`）。
- 实测：1920×945 工作台一屏无滚动、标题与内容左缘均 x=272；1280×800 / 1366×768 / 1536×756 / 1920×900 /
  1920×1080 / 2560×1300 无横向溢出，侧栏导航 `scrollHeight == clientHeight`；1024×768 图标轨
  `539/539`；浅色/深色主题和侧栏收起/展开均通过 Playwright 检查。

## 视觉质感第一批：动效系统与微交互（2026-12-22，分支 feat/ui-polish-motion，未合入 main）
- 目标：不改配色体系、不做主题化，只用「排版层级 + 留白 + 一套克制的动效」抬质感。
- 新增动效刻度（base.css）：`--ease-out` / `--ease-in-out`、`--dur-1..4`（120/200/320/520ms），
  全部动效继续受文件末尾 `prefers-reduced-motion` 兜底。
- 壳层：页面进入由 `riseIn 0.3s` 改为 `viewIn`（8px、`--dur-3`）；侧栏选中「书脊」标记入场展开；
  「编目 / 借阅」切换改为滑动底板（`--board-index` 驱动，图标栏下自动隐藏）。
- 工作台：四张 KPI 与两行卡片错峰入场（50ms 步进，`backwards` 填充不盖 hover 位移）；
  KPI 与趋势累计读数接入 `useCountUp` 数字滚动；趋势折线按 `pathLength=1` 描绘、面积淡入；
  馆藏环形图用 `@property --donut-sweep` 扫入。
- 微交互：统计卡图标悬浮放大、热门借阅 / 逾期待办行悬浮底色（几何不变）、待办按钮箭头位移。
- 实测：1920×945 / 1280×720 / 1366×768 / 1536×756 / 1920×1080 / 2560×1440 无横向溢出、
  侧栏 `scrollHeight == clientHeight`（200/201/200/248/283/320px）；`prefers-reduced-motion: reduce`
  下卡片、读数、环形图直接落终值；图标栏 70px 且滑块隐藏。
- 校验：typecheck / lint / check:typography（BLOCK 0，WARN 279）/ Vitest 55 files 409 tests / build 全过。

## 视觉质感第二批：细节做工与派生色（2026-12-22，分支 feat/ui-polish-motion，未合入 main）
- 目标：仍不改配色体系、不做主题化；只补「看得见但很轻」的做工——悬浮 / 选中层级、控件反馈、空态与滚动条。
- 新增两个派生令牌（base.css）：`--hover`（主色 6% 混入纸面）、`--selected`（主色 11%），用 `color-mix()` 从既有
  `--primary` / `--surface` 派生，不引入新色相，暗色主题自动跟随。
- 表格：行悬浮底色由几乎不可见的 `--surface-soft` 改为 `--hover`（实测 #f1f5f4）；勾选行用 `:has(input:checked)`
  保持 `--selected`（实测 #e6eeec），悬浮再深一档。行高、列宽与分页位置不变（图书库 39px / 借还台 59px /
  读者 54px / 统计 43px / 设置 45px / 书标 50px，与改动前一致）。
- 操作链接：表格操作列（`.row-actions .text-link`）悬浮底色改为 `--primary-softer`，危险项用 `--danger-soft`；
  其他 `.text-link` 用 4px 外扩阴影补出胶囊底色，不加内边距，行高与列宽不变。
- 按钮与页签：`.btn-outline` 悬浮补一层极淡主色底；页签激活下划线加 200ms 展开入场（`tabIn`）。
- 借还台：模式切换（外借 / 归还）改为滑动底板，两枚按钮等宽（实测各 94px，底板位移 97.36px），与侧栏板块切换同一手法；
  待借清单为空时虚线空态撑满卡片剩余高度（实测 41px → 253px），卡片中部不再留一大块空白。
- 滚动条：细滚动条滑块由 `--line-strong` 改为 `color-mix(--muted 30%)` 并补悬浮加深态，滚动位置更易看清。
- 全部改动继续受 `prefers-reduced-motion` 兜底；`:has()` 不可用时退回静态高亮与紧凑空态。
- 实测（1920×945，隔离库演示数据）：7 个页面侧栏 248px、导航 `scrollHeight == clientHeight`、
  `scrollWidth == innerWidth`、无 console 报错；深色主题复核 3 页同样通过。
- 校验：typecheck / lint / check:typography（BLOCK 0，WARN 279，与基线一致）/ Vitest 55 files 409 tests / build 全过。

## 去掉侧栏品牌头金色波浪线（2026-12-22，分支 feat/ui-polish-motion，未合入 main）
- 用户反馈左上角金线越看越别扭：删除 `AdminShell.vue` 中的 `.brand-wave` SVG（渐变与三条路径）及
  `admin.css` 中对应样式（`.brand-wave*`、`.w-gold*`、`.bw-stop-*`、深色主题覆写、收起态/流体缩放里的残留规则）。
- 品牌头上下内边距改为对称（基准 `18px 14px`、流体 `0.8 / 0.85 × --side-base`），去掉原先为波浪线预留的底部余量；
  侧栏导航随之上移约 3px，其余几何不变。
- 实测 1920×945：侧栏 248px、导航 `scrollHeight == clientHeight`、无横向溢出、无 console 报错；
  校验全过（typecheck / lint / check:typography BLOCK 0 / Vitest 55 files 409 tests / build）。

