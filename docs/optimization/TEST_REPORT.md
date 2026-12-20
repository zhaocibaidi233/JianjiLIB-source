# JianjiLIB 测试报告（TEST_REPORT）

- 环境：Linux 云主机（Ubuntu 22.04.5 LTS，2 vCPU，3.9 GiB 内存）；Python 3.12.11、pytest 9.2.0、ruff 0.17.8、
  PostgreSQL 16.2（`pgserver` 内置构建，不含 ICU）；Node.js v22.23.4、npm 10.9.9。
- 数据库：本机 `127.0.0.1:5432/jianji`（测试用例按文件清理业务表，仅用于测试，不是生产库）。
  2026-12-20 全量复跑改用**一次性隔离 PG16 实例**（`127.0.0.1:55444/jianji_full`，数据目录位于 `/tmp` 本地盘），不与其他实例共享测试库；
  复跑日志 `logs/pytest_full_v6.log`。
- 说明：本报告只记录实际执行过的命令和真实结果；未完成/未执行项单列，不写成通过。

## 1. 结果总表

| 检查项 | 结果 | 证据/备注 |
|---|---|---|
| 后端 Ruff | ✅ 通过 | `backend/venv/bin/ruff check .`：All checks passed |
| 后端全量 pytest（单次） | ✅ **245 passed, 1 warning** | 2026-12-20 修复后隔离复跑，`pytest_full_v6.log`，耗时 66.34s（`PYTEST_EXIT=0`）。基线 `339ebc3` 首轮全量 `pytest_full_v2.log` 为 `8 failed, 237 passed`（2051.72s），8 个失败根因均已定位并修复（见 §4 第 1 条） |
| 后端收集用例数 | 245 条（32 个测试文件） | `pytest -q` 全量实跑输出 245 passed |
| 安全/认证/权限回归 | ✅ 53 passed | `test_security.py` 9 passed（50.82s）；`test_auth.py`(14) + `test_capabilities.py`(30) 44 passed（209.59s）；2026-12-20 全量中一并复验通过 |
| 阶段 6 后端重构相关 | ✅ 22 passed | 5 个测试文件（含 `test_middleware_integration.py` 3 条、观测性、路由声明等），102.17s |
| 日志可靠性 Outbox | ✅ 9 条用例包含在全量已通过部分 | `test_oplog_outbox.py`（随全量前 82 条通过） |
| 备份 CLI 回归 | ✅ 1 passed | `test_portable_db_cli.py`，9.98s |
| 端到端流程（API-only，未配 E2E 环境变量） | ✅ 1 passed | API 全流程断言执行；备份段按设计返回；见 `tests/test_e2e_flow.py` |
| 端到端全链路（含真实 backup→verify→drill） | ✅ 1 passed in 44.29s | 独立回放：`pytest -q tests/test_e2e_flow.py`，设置 `JIANJI_E2E_*`、`JIANJI_PG_BIN`；恢复演练校验通过 |
| 阶段 5 真实备份/恢复演练 | ✅ 通过 | 样本库备份 → `verify` → 独立临时实例 `drill`：35 表行数一致、索引 154 / 约束 68 / 序列 28、alembic `e8f9a0b1c2d3`，约 25~27s（详见 `DATABASE_REPORT.md`） |
| 前端 TypeScript | ✅ 通过 | `npm run typecheck`，exit 0 |
| 前端 ESLint | ✅ 通过 | `npm run lint`，exit 0 |
| 前端 Vitest | ✅ **339 passed / 48 files** | `npx vitest run`，53.20s（含新增 `dashboard.test.ts` 2 条、`stats-range.test.ts` 2 条） |
| 字体排版门禁 | ✅ BLOCK 0 / WARN 274 | `npm run check:typography`（脚本 `--strict`），exit 0；WARN 为历史存量未清理 |
| 前端生产构建 | ✅ 通过 | `npm run build`，30.07s，exit 0 |
| 迁移一致性 | ✅ 通过 | `python scripts/check_migrations.py`（基准阶段实测；单 head，升降级链完整） |
| OpenAPI 类型一致性 | ✅ 通过 | `python scripts/check_openapi.py`（203 paths；阶段 3 刷新后实测） |
| 远程 GitHub Actions | ⚠️ 未执行 | 当前环境无法触发 GitHub 云端 CI；`ci.yml` 已增补 typography 步骤，本地逐项等价检查通过，但需推送后在 Actions 确认 |
| 前端浏览器 E2E（Playwright 等真实浏览器） | ❌ 未执行 | 阶段 9 E2E 为 TestClient API 级流程；未起真实浏览器驱动 UI |
| Windows 便携部署回归（自动化部分） | ✅ 通过 | 2026-12-20 在 Windows 真机 Stage 上实测：`verify-portable.ps1` exit 0 `[portable] smoke OK`；12 项清单自动化部分（ensure / init_db 新建与已有库自动备份 / health / GET / / setup+login / Bearer `/api/auth/me` 200 / 安全头与 HSTS 条件 / 停库降级与恢复 / 强杀重启 / alembic 升级至 `b2b0a1c2d3e4` / 环境变量回退 / `backup→verify→drill→restore` 35 表 0 差异 / 端口占用 exit 3）全部通过；详见 `DEPLOYMENT_GUIDE.md` §8.1。**人工 GUI 项（启动器按钮点按、跨机访问限制、HTTPS 真实证书会话、真实浏览器 E2E）仍待人工核对** |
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
npx vitest run                                              # 339 passed (48 files), 53.20s
npm run check:typography                                    # BLOCK 0 / WARN 274
npm run build                                               # built in 30.07s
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
