# JianjiLIB 测试报告（TEST_REPORT）

- 环境：Linux 云主机（Ubuntu 22.04.5 LTS，2 vCPU，3.9 GiB 内存）；Python 3.12.11、pytest 9.2.0、ruff 0.17.8、
  PostgreSQL 16（`pgserver` 内置构建，不含 ICU）；Node.js 26.15.1、npm。
- 数据库：本机 `127.0.0.1:5432/jianji`（测试用例按文件清理业务表，仅用于测试，不是生产库）。
  2026-12-20 全量复跑改用**一次性隔离 PG16 实例**（`127.0.0.1:55444/jianji_full`，数据目录位于 `/tmp` 本地盘），不与其他实例共享测试库；
  复跑日志 `logs/pytest_full_v6.log`。
- 说明：本报告只记录实际执行过的命令和真实结果；未完成/未执行项单列，不写成通过。

## 1. 结果总表

| 检查项 | 结果 | 证据/备注 |
|---|---|---|
| 后端 Ruff | ✅ 通过 | `ruff check .`：All checks passed（2026-12-20 二次收尾复检） |
| 后端全量 pytest（单次） | ✅ **260 passed, 1 skipped** | 2026-12-20 二次收尾后隔离 PG16 复跑，`pytest_full_v8.log`，107.95s（`PYTEST_EXIT=0`）；skip 为 `test_mcp_server.py`（主环境无可选依赖 `mcp`，在独立 `mcpvenv` 实跑 **8 passed**）。上一轮 `pytest_full_v6.log` 为 245 passed / 66.34s |
| 后端收集用例数 | 261 条（34 个测试文件） | `pytest -q` 全量实跑输出 260 passed, 1 skipped（`test_p0_followups.py` 13 条、`test_mcp_server.py` 8 条新增） |
| 安全/认证/权限回归 | ✅ 53 passed | `test_security.py` 9 passed（50.82s）；`test_auth.py`(14) + `test_capabilities.py`(30) 44 passed（209.59s）；2026-12-20 全量中一并复验通过 |
| 阶段 6 后端重构相关 | ✅ 22 passed | 5 个测试文件（含 `test_middleware_integration.py` 3 条、观测性、路由声明等），102.17s |
| 日志可靠性 Outbox | ✅ 9 条用例包含在全量已通过部分 | `test_oplog_outbox.py`（随全量前 82 条通过） |
| 备份 CLI 回归 | ✅ 1 passed | `test_portable_db_cli.py`，9.98s |
| 端到端流程（API-only，未配 E2E 环境变量） | ✅ 1 passed | API 全流程断言执行；备份段按设计返回；见 `tests/test_e2e_flow.py` |
| 端到端全链路（含真实 backup→verify→drill） | ✅ 1 passed in 44.29s | 独立回放：`pytest -q tests/test_e2e_flow.py`，设置 `JIANJI_E2E_*`、`JIANJI_PG_BIN`；恢复演练校验通过 |
| 阶段 5 真实备份/恢复演练 | ✅ 通过 | 样本库备份 → `verify` → 独立临时实例 `drill`：35 表行数一致、索引 154 / 约束 68 / 序列 28、alembic `e8f9a0b1c2d3`，约 25~27s（详见 `DATABASE_REPORT.md`） |
| 前端 TypeScript | ✅ 通过 | `npm run typecheck`，exit 0 |
| 前端 ESLint | ✅ 通过 | `npm run lint`，exit 0 |
| 前端 Vitest | ✅ **395 passed / 53 files** | `npx vitest run`（二次收尾），含 `remediation-2026-12.test.ts` 8 条（WCAG 对比度实算/全站白字实底扫描/reader.css 死样式/逾期门控）、`import-library-digits.test.ts` 改为后台任务流、Dashboard catalog 待办、Acquisition 备案展示 |
| 字体排版门禁 | ✅ BLOCK 0 / WARN 263 | `npm run check:typography`（脚本 `--strict`），exit 0；WARN 263（清理 reader.css v3 死样式后较 274 再降 11） |
| 前端生产构建 | ✅ 通过 | `npm run build`，30.07s，exit 0 |
| 迁移一致性 | ✅ 通过 | `alembic upgrade head` → `downgrade b2b0a1c2d3e4` → `upgrade head` 实跑；`python scripts/check_migrations.py` 通过（head `f2a3b4c5d6e7`） |
| OpenAPI 类型一致性 | ✅ 通过 | `gen:openapi` + `gen:types` 重生成后 `python scripts/check_openapi.py`：均为最新 |
| 远程 GitHub Actions | ⚠️ 未执行 | 当前环境无法触发 GitHub 云端 CI；`ci.yml` 已增补 typography 步骤，本地逐项等价检查通过，但需推送后在 Actions 确认 |
| 前端浏览器 E2E（Playwright 等真实浏览器） | ❌ 未执行 | 阶段 9 E2E 为 TestClient API 级流程；未起真实浏览器驱动 UI |
| Windows 便携部署回归（自动化部分） | ⏸ 本轮暂缓（上一轮通过） | 当轮 Windows SHPC 掉线按指示暂缓；2026-12-20 上一轮在 Windows 真机 Stage 上实测：`verify-portable.ps1` exit 0 `[portable] smoke OK`；12 项清单自动化部分（ensure / init_db 新建与已有库自动备份 / health / GET / / setup+login / Bearer `/api/auth/me` 200 / 安全头与 HSTS 条件 / 停库降级与恢复 / 强杀重启 / alembic 升级至 `b2b0a1c2d3e4` / 环境变量回退 / `backup→verify→drill→restore` 35 表 0 差异 / 端口占用 exit 3）全部通过；详见 `DEPLOYMENT_GUIDE.md` §8.1。**人工 GUI 项（启动器按钮点按、跨机访问限制、HTTPS 真实证书会话、真实浏览器 E2E）仍待人工核对** |
| DAST/渗透测试、并发/长稳（soak） | ❌ 未执行 | 见各专项报告局限 |

## 2. 已执行命令与日志

```bash
# 后端安全/认证/权限
cd backend
export JIANJI_DATABASE_URL="postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/jianji"
pytest -q tests/test_security.py                            # 9 passed, 50.82s
pytest -q tests/test_auth.py tests/test_capabilities.py     # 44 passed, 209.59s

# 阶段 6 相关
pytest -q tests/test_middleware_integration.py tests/test_observability.py \
  tests/test_route_declarations.py tests/test_worker.py tests/test_maintenance_launcher.py  # 22 passed, 102.17s

# 备份 CLI 与 E2E
pytest -q tests/test_portable_db_cli.py                     # 1 passed, 9.98s
export JIANJI_PG_BIN=... JIANJI_PG_PASSWORD=postgres LD_LIBRARY_PATH=...
export JIANJI_E2E_PGDATA=/path/pgdata JIANJI_E2E_BACKUP_DIR=/path/e2e_backups
pytest -q tests/test_e2e_flow.py                            # 1 passed, 44.29s（含 backup/verify/drill）

# 全量（2026-12-20 隔离 PG，PGDATA 位于 /tmp 本地盘）
JIANJI_DATABASE_URL="postgresql+psycopg2://postgres@127.0.0.1:55444/jianji_full" pytest -q -p no:cacheprovider
                                                            # 245 passed, 1 warning in 66.34s（pytest_full_v6.log）
# 基线 339ebc3 同方式首轮全量（PGDATA 在 /home 网络盘，较慢）：8 failed, 237 passed in 2051.72s（pytest_full_v2.log）

# 前端
cd frontend
npm run typecheck && npm run lint
npx vitest run                                              # 395 passed (53 files)
npm run check:typography                                    # BLOCK 0 / WARN 263
npm run build                                               # built in 26.53s

# 2026-12-20 二次收尾（隔离 PG16：127.0.0.1:55460/jianji_dev，PGDATA /tmp/jianji-pgdata-dev）
cd backend
export JIANJI_DATABASE_URL="postgresql+psycopg2://postgres@127.0.0.1:55460/jianji_dev"
alembic upgrade head && alembic downgrade b2b0a1c2d3e4 && alembic upgrade head
python scripts/check_migrations.py
ruff check . && pytest -q -p no:cacheprovider                # 260 passed, 1 skipped (107.95s) → pytest_full_v8.log
python scripts/seed_demo.py --yes                            # 独立库 jianji_seedcheck 实跑 + 幂等复跑 OK
cd frontend
npm run typecheck && npm run lint && npm run build
JIANJI_PYTHON=... npm run gen:openapi && npm run gen:types && python ../backend/scripts/check_openapi.py
/home/user/jianji-env/mcpvenv/bin/python -m pytest -q tests/test_mcp_server.py   # 8 passed（真实 mcp 2.3.0）
/home/user/jianji-env/mcpvenv/bin/python -m app.mcp_server --check               # 19 个工具，--check 自检通过
```

日志目录 `/home/user/jianji-env/logs/`：`pytest_security3.log`、`pytest_auth3.log`、`pytest_stage6.log`、
`pytest_portable.log`、`pytest_e2e_full.log`（1 passed, 44.29s）、`pytest_full_final.log`（82 dots 后中断的历史记录）、
`pytest_full_v2.log`（2026-12-20 基线全量 `8 failed, 237 passed`）、`pytest_full_v6.log`（修复后全量 `245 passed`）、
`pytest_collect.log`、`fe_typecheck2.log`、`fe_lint2.log`、`fe_vitest2.log`、`fe_typo2.log`、
`fe_build2.log`、`bench_{1w,5w,10w}.log`。

## 3. 新增/补齐测试清单

| 文件 | 覆盖 |
|---|---|
| `backend/tests/test_config.py` | 统一配置默认值/环境变量覆盖/非法值回退、`/api/config` 下发 |
| `backend/tests/test_auth.py`(14) | 匿名 401、公开路径、登录/退出、令牌过期/停用/改密撤销、共享密钥角色、登录审计不记口令、限速 429 |
| `backend/tests/test_capabilities.py`(30 参数化) | 只读/读写/管理员权限矩阵、跨模块、未登记路径默认拒绝、能力映射 |
| `backend/tests/test_security.py`(9) | 安全响应头、no-store、HSTS 仅 HTTPS、1MB JSON 413、伪造/空/错误扩展 xlsx 400、空 ISO 400、用户列表不含密码哈希 |
| `backend/tests/test_oplog_outbox.py`(9) | 事务回滚不落发件箱、幂等 event_id、失败重试/人工重试、记录级/接口级审计、登录审计 |
| `backend/tests/test_middleware_integration.py`(3) | 401 安全头与 request id、422 detail 数组形状、未捕获异常统一 500 JSON |
| `backend/tests/test_e2e_flow.py`(1) | 管理员登录→建书→建读者→借书→还书→查借阅历史→乐观锁改书→查记录日志/操作审计/登录审计→（配置环境时）备份→校验→恢复演练 |
| `frontend/tests/client-config.test.ts`、`session-expiry-config.test.ts` | 后端下发配置消费、会话过期提示 |
| `frontend/tests/dashboard.test.ts`(2) | KPI `collection_copies` 总量口径、刷新按钮、失败重试 |
| `frontend/tests/stats-range.test.ts`(2) | 概览加载、日期区间倒置提示与查询/导出禁用 |
| `frontend/tests/class-loans.test.ts`（更新） | 单册归还二次确认与取消 |

## 4. 未执行/未完成与解释

1. **后端全量 pytest 已完成（245 passed）**：2026-12-20 在一次性隔离 PG16（`127.0.0.1:55444/jianji_full`）上完成
   `pytest -q`（耗时 66.34s）。过程与修复：
   - 首轮基线 `339ebc3`：`8 failed, 237 passed`（`pytest_full_v2.log`）。① `app/core/route_meta.py::resolve` 把
     `_ROUTES` 的 4 元组按 3 元组解包，导致所有登录后请求抛 `ValueError` 并被统一兜底为 503「权限校验暂不可用」
     （波及 `test_security.py` 5 条、`test_auth.py` 8 条）；已改为 4 元组解包。
     ② `app/core/perm.py` 的 `_READ_ONLY_POST` 漏了 `marc/browse` 只读 POST/DELETE，与路由声明 `level="read"`
     不一致（`test_route_declarations.py`）；已加入对应正则。
     ③ `test_assessment.py` 仍按旧口径断言 `stock_begin_approx=7` 与 `withdrawal_rate=1/7`，未同步新口径
     `stock_copies + withdrawn_year + lost_year - new_copies_year`；已按新口径更新为 `3` 与 `1/3`。
     ④ `test_middleware_integration.py::test_unhandled_exception_returns_unified_500_json` 在工作区存在
     `frontend/dist` 时被 SPA 挂载吞掉测试路由返回 200；测试改为 `monkeypatch` 关闭 `serve_static`。
   - 另修复真机暴露的 `scripts/verify-portable.ps1` 两处缺陷（`Show-LogTail` 函数位置导致 Try/Catch/Finally 解析失败、
     finally 中 `[Path]` 类型不可解析），并更新 `DEPLOYMENT_GUIDE.md` §5.5 / §8.1。
   - 复跑结果：**245 passed, 1 warning in 66.34s**（唯一 warning 为 FastAPI TestClient 对 `httpx2` 的上游弃用提示）。
2. **远程 CI 未触发**：需在 GitHub 推送/PR 后确认 Actions 结果；本地等价步骤全部通过。
3. **Windows 便携真机回归：自动化部分已通过，人工项待核对**：2026-12-20 在 Windows SHPC 上完成便携包 Stage 冒烟
   （`verify-portable.ps1` exit 0，`[portable] smoke OK`，含 `import app.worker`、`/api/health`、`GET /`）、12 项清单
   自动化回归（含 `backup→verify→drill→restore`、alembic 升级、停库降级与恢复、强杀重启、端口冲突 exit 3）以及启动器
   编译/自检/进程存活验证。**仍需人工在桌面上点按的项**（启动器“启动/停止”按钮交互、连接失败提示目视核对、局域网跨机
   访问限制、HTTPS 真实证书会话、真实浏览器 E2E）已在 `DEPLOYMENT_GUIDE.md` §8.1 列明，未标记为通过。
4. **未做真实浏览器 E2E、DAST/渗透、并发/长稳测试**：分别见 `AUDIT_REPORT.md`、`SECURITY_REPORT.md`、`PERFORMANCE_REPORT.md`。
5. **已知遗留缺陷（非本次引入）**：`backend/scripts/seed_demo.py` 调用 `record_to_orm_values(..., status="final")` 传了不存在的关键字参数
   `status`，执行演示数据脚本会报错；`init_db.py` 的主流程与测试不依赖它，本轮未修改。Typography WARN 274 未清理、深层分页与统计聚合慢查询未优化。

## 5. 2026-12-20 二次收尾：12 项遗留「发现即清零」结果

| # | 项 | 代码修改 | 验证（实跑） |
|---|---|---|---|
| 1 | delivery-excel 后端任务化 | 新增 `services/delivery_job.py::run_delivery_import_job`、`POST /api/jobs/import-delivery-excel`、`worker.run_job` 分发；`delivery_import.py` / `_import_delivery_to_resource` 增加进度/取消回调、分块提交；前端 `ImportExport.vue` 创建统一走任务+轮询、恢复新建库上下文、`jobTypeLabel`/`retryJob` 兼容 | `test_p0_followups.py`：records/resource/取消/新建空库回收/worker 分发；前端 `import-library-digits.test.ts`（3 条发货清单用例改任务流并断言轮询后回填）通过；`vitest 395` 全绿 |
| 2 | 预览缓存去单实例目录 | 新表 `preview_cache`（+迁移 `c3d4e5f6a7b8`），`import_export.py` 改为 DB 存取 + 按 `accessed_at`/字节上限淘汰（`Settings.preview_cache_bytes=256MB`），删除 `_PREVIEW_CACHE_DIR` | `test_p0_import_pipeline.py`：DB 往返、跨 Session 可读、无本地目录、淘汰上限；迁移升降级实跑 |
| 3 | `api/ai.py` 拆分 | 新 `api/settings.py`（原 `/settings/*` 路由与实现），`ai.py` 仅留 `/ai/optimize-local`；`api/__init__.py` 注册 | `test_p0_followups.py::test_ai_and_settings_routers_split`；`gen:openapi`/`check_openapi` 通过 |
| 4 | `perm.py` 只读/PII 归属 | `/api/circulation/overdue/notices`、`/overdue/export` 在 `perm._EXACT` 与路由声明改为 `readers` 模块；`Circulation.vue` 逾期导出/打印按钮与函数按 `can('readers','read')` 门控 | 后端路径映射/路由声明断言；前端 `remediation-2026-12.test.ts`：仅 `circulation` 权限不渲染按钮且调用被拦、`readers read` 放行 |
| 5 | 对比度（门户 chip 3.59 / legacy 浅色主按钮 4.02） | 新增令牌 `--primary-solid`/`--primary-solid-hover`：亮 `#175e54/#0e463e`，暗 `#237666/#1d685a`（app.css 与 reader.css）；门户 `.cat-chip.is-on`(+span 90% 白)、`.dsc-btn-p`、`.dsc-flag.new`、`.seat-cell.is-mine`、legacy `.el-button--primary`/分页/模式 chip、`.btn-primary`、`.skip-link`、统计/业务白字实底统一走 `--primary-solid` | `remediation-2026-12.test.ts` 用 WCAG 公式实算：白 on 暗实底 5.45、纸白 4.99、90% 白 4.75、hover 白 6.60/纸白 6.05；亮色白字 7.59、纸白 6.95；并全站扫描禁止 `var(--primary)` 实底 + 白字写法（0 命中） |
| 6 | `reader.css` v3 死样式 | 删除旧门户 v3 全部 `.rp-*` 规则（含响应式块内）与暗色遗留选择器，保留活跃 `.reader-*` 与暗色令牌，矮视口只保留 `.reader-main.is-wide` | `remediation-2026-12.test.ts`：reader.css 无 `rp-` 规则、`src` 无 rp- 类名引用；typography WARN 274→263；build 通过 |
| 7 | 工作台多 SQL 合并 | `dashboard.py`：借阅 8 指标合并 1 条（`FILTER` 聚合）、读者 2 指标 1 条、预约 count+min 1 条；`unpaid_sum` 不再二次查询 | 全量 pytest 通过；Dashboard 前端测试与生产构建通过；SQL 在 PG16 实跑 |
| 8 | Dashboard 编目待办后端字段 | `dashboard()` 真实下发 `catalog_todos[]`（`missing_barcode`/`missing_class`/`quality_failed`/`duplicate_isbn`/`running_import`/`source_unreachable`）与 `catalog_kpis{today_titles,month_titles}`，空库也返回结构；`Dashboard.vue` 空态文案改为真实规则 | `test_p0_followups.py`：空库结构、造数（缺条码/缺分类/分类号异常+905 漂移/重复 ISBN/进行中任务）逐项计数与链接、跨库隔离；`dashboard.test.ts` 新增渲染+缺字段空态 |
| 9 | 备案操作人复用 `reviewed_by` | `acquisition_requests` 新增 `filed_by`/`filed_at`（迁移 `c3d4e5f6a7b8`）；`move_stage` 到 `FILED` 只写 `filed_*`，`REVIEWED/APPROVED/REJECTED` 只写 `reviewed_*`；`_row_dict` 下发；`Acquisition.vue` 独立展示「备案：时间 · 操作人」 | `test_p0_followups.py::test_acquisition_filed_uses_filed_by_not_reviewed_by`（断言备案不改写审议人/时间）；`p0-admin-views-a.test.ts` 新增前端展示断言 |
| 10 | `seed_demo.py` 传不存在参数 `status` | 核实上一轮已改为 `record_to_orm_values(rec, source="demo")`；本轮实跑又发现**新缺陷**：演示 8 位条码被默认 7 位规则拒绝 → 为演示库写入允许位数 `[7, 8]` 后跑通 | 独立库 `jianji_seedcheck` 实跑 `seed_demo.py --yes` 成功 + 二次幂等复跑；`test_p0_followups.py::test_seed_demo_script_runs_and_sets_barcode_digits` |
| 11 | `run-regression.ps1` `/api/auth/me` 用 Bearer | 脚本版本化进仓库 `scripts/run-regression.ps1`：Bearer 调 `/api/auth/me`、增加「仅 Cookie 应为 401」断言、全流程用便携运行时（健康/根路径/安全头 HSTS/setup/login/logout/端口冲突/停库降级恢复/强杀重启/backup→verify→drill/alembic head `c3d4e5f6a7b8`） | 语法人工复核；**Windows 掉线未实跑**（待恢复后按 §8.2 执行） |
| 12 | MCP `mcp` 包实际验证 | 独立 venv `/home/user/jianji-env/mcpvenv` 按 `requirements.lock.txt`+`requirements-mcp.lock.txt` 真装 `mcp 2.3.0`；`mcp_server.py` 新增 `import_delivery_excel_async` 工具并对齐说明（19 个工具）；新增 `tests/test_mcp_server.py`（`importorskip("mcp")`，MockTransport 覆盖工具清单/鉴权头/参数/上传落盘/导出写文件/出错透传/路径白名单） | mcpvenv 实跑 **8 passed**；`python -m app.mcp_server --check` 实跑列出 19 个工具；主环境自动 skip（1 skipped） |

**本轮实跑汇总**：后端 `ruff` 通过；全量 `pytest` **260 passed, 1 skipped in 107.95s**（主环境）+ MCP 独立环境 **8 passed**；
前端 `typecheck`/`lint` 通过、`vitest` **395 passed / 53 files**、`build` 26.53s 通过、`check:typography` BLOCK 0 / WARN 263；
迁移升降级与 `check_migrations.py` 通过；`gen:openapi`+`gen:types`+`check_openapi.py` 通过；`seed_demo.py` 独立库实跑通过。

**本轮仍无法自动替代、需人工/待恢复环境的项**（不再包含任何代码/脚本级事项）：
1. Windows SHPC 掉线导致的本轮真机执行：便携 Stage 同步、`verify-portable.ps1`、`scripts/run-regression.ps1`、启动器编译与窗口点按、
   跨机局域网/仅授权网段实测、HTTPS 真实证书会话、真实浏览器端到端交互（界面渲染/门控/对比度已用 vitest 与 WCAG 实算自动覆盖）。

## 阶段 11（2026-12-20）导入任务后端在途去重验收
| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 后端 ruff | ✅ 通过 | `python -m ruff check .` → All checks passed |
| 后端全量 pytest | ✅ **272 passed, 1 skipped in 103.87s** | 隔离 PG16 `/tmp/jianji-pgdata-dev` 端口 55460；日志 `/home/user/jianji-env/logs/pytest_full_v9.log`（新增 `tests/test_job_dedupe.py` 12 条） |
| 迁移升降级 | ✅ 通过 | `alembic upgrade head` → `downgrade c3d4e5f6a7b8` → `upgrade head`；`scripts/check_migrations.py` 一致（新 head `f2a3b4c5d6e7`） |
| OpenAPI/api-types | ✅ 通过 | `gen:openapi` + `gen:types` + `scripts/check_openapi.py` 均为最新（三提交接口响应新增 `deduplicated`） |
| 前端 typecheck / lint | ✅ 通过 | `npm run typecheck`、`npm run lint` exit 0 |
| 前端 Vitest | ✅ **398 passed / 54 files** | 新增 `tests/import-job-dedupe.test.ts`（ISO/发货清单/批量套录去重复用提示与 job_id 沿用）；日志 `fe_vitest_v9.log` |
| 前端 build / typography | ✅ 通过 | `npm run build` 26.72s；typography BLOCK 0 / WARN 263 |
| Windows 真机回归 | ✅ 通过 | `verify-portable.ps1` exit 0 `[portable] smoke OK`；`run-regression.ps1` **ALL PASS**（11 项，含新增 `import-dedupe` 重复提交复用任务 #1）；启动器编译 `1.1.28` OK、`test-launcher.bat` `CONFIG-TESTS-OK`、启动窗口「简籍启动器」存活验证通过；详见 `DEPLOYMENT_GUIDE.md` §8.3 |

去重设计要点：`dedupe_key = sha256(操作人 + 任务类型 + 文件 sha256 + 规范化参数 JSON)`；部分唯一索引只约束
`pending/running/cancelling` 且 `dedupe_key IS NOT NULL` 的行；提交路由预查命中直接返回 `deduplicated=true` 与已有
`job_id`，并发竞态由唯一索引在 `flush` 时原子裁决，冲突方回滚建库/设位数副作用、清理临时文件并复用胜出任务；
终态行不在索引谓词内，可再次导入。
