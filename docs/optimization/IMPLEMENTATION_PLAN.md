# JianjiLIB 全面优化实施计划（IMPLEMENTATION_PLAN）

- 仓库：`JianjiLIB-source`
- 工作分支：`optimization/2026-12`（基线 `d91d98a`，未向 `main` 直接提交）
- 执行方式：按执行方案 §十二 的 10 个阶段顺序推进；每个阶段独立实现、独立测试、独立提交；
  未能在当前环境执行的真机/远程验证项在对应阶段如实标注，不并入“已完成”。
- 约束：不覆盖用户未提交的修改（`launcher/tests/ConfigTests.cs` 为工作区既有换行差异，未纳入任何提交）；
  不提交 `.env`、令牌、数据库文件与备份文件；不修改生产环境数据。

## 状态总览

| 阶段 | 任务 | 状态 | 验收证据 | 提交 |
|---|---|---|---|---|
| 1 | 全面审查 | ✅ 完成 | `AUDIT_REPORT.md` 完成并提交 | `ce919b7` |
| 2 | 配置统一 | ✅ 完成 | `tests/test_config.py`、前端 `client-config.test.ts` / `session-expiry-config.test.ts` 通过 | `9378c83` |
| 3 | 安全优化 | ✅ 完成 | `test_auth.py`(14) + `test_capabilities.py`(30) + `test_security.py`(9) = 53 条通过 | `8d51b7d`（含 `2170b20` 登录审计/响应头） |
| 4 | 日志可靠性 | ✅ 完成 | `test_oplog_outbox.py`（事务回滚不落 outbox、幂等投递、失败重试、接口/登录审计）通过 | `2170b20` |
| 5 | 数据库与备份 | ✅ 完成（Linux） | 真实备份 `verify` + 独立临时实例 `drill` 通过（35 表 / 154 索引 / 68 约束 / 28 序列一致） | `7f4cd25` + 阶段 9 补丁（ICU 回退） |
| 6 | 后端重构 | ✅ 完成 | 拆分 `app/factory.py`；`test_middleware_integration.py` 等回归通过，OpenAPI 检查通过 | `520fb04` |
| 7 | 前端优化 | ✅ 完成 | `typecheck` / `lint` / 全量 vitest / `build`（CI 步骤）通过 | `366d8ca` |
| 8 | 性能测试 | ✅ 完成 | 1w/5w/10w 三档基准 JSON + `PERFORMANCE_REPORT.md` | `a3ad821` |
| 9 | 自动化测试与 CI | ⚠️ 部分完成（本地验证通过，远程 CI 未运行） | 新增安全/认证/权限/中间件/Outbox/E2E 测试；E2E 全链路（含备份→校验→演练）`1 passed in 44.29s`；CI 增补字体排版门禁；本地等价检查全部通过 | `4013f1f` |
| 10 | 部署交付 | ⚠️ 文档完成，Windows 真机回归未执行（未通过该阶段验收门槛） | 本套 `docs/optimization/` 文档；Windows 便携部署回归需在 Windows 机器补做 | 阶段 10 交付提交（见 `git log`） |

> 说明：执行方案要求“每个阶段独立验收；未通过则停止进入下一阶段”。实际执行中阶段 1–8 的代码/测试/文档验收均已完成；
> 阶段 9 在本环境完成了本地全部等价校验，但无法触发 GitHub Actions 云端流水线；阶段 10 的文档与交付物已完成，
> 但“Windows 部署回归通过”这一验收项因当前仅有 Linux 云主机环境而未执行，因此在 `TEST_REPORT.md` / `FINAL_REPORT.md`
> 中明确列为未验证项，待有 Windows 环境时按 `DEPLOYMENT_GUIDE.md` 的清单回归。

## 分阶段实施与验收明细

### 阶段 1：全面审查
- 动作：基线工作区检查；梳理后端结构、前端结构、数据库/事务、认证/权限；定位 P0（3 项）/P1（16 项）/P2（12 项）问题。
- 产物：`docs/optimization/AUDIT_REPORT.md`。
- 验收：审查报告完成；后续阶段按审查清单逐项关闭（未处理项在报告和最终报告中保留）。

### 阶段 2：配置统一
- 动作：新增 `backend/app/core/config.py`（pydantic-settings，前缀 `JIANJI_`）；`/api/config` 下发公开只读配置；
  前端新增 `clientConfig.ts` 消费；统一会话时长、超时、上传上限、分页等默认值；更新 `.env.example`、README 版本要求。
- 测试：`backend/tests/test_config.py`、`frontend/tests/client-config.test.ts`、`session-expiry-config.test.ts`。
- 提交：`9378c83`。

### 阶段 3：安全优化
- 动作：安全响应头补齐（Permissions-Policy / COOP / no-store / HTTPS 下 HSTS 等）；上传扩展名、ZIP 结构、解压总量、
  空文件校验；JSON 请求体上限 413；补齐认证/权限矩阵/越权/安全回归测试。
- 验收：53 条安全/认证/权限测试通过。
- 提交：`8d51b7d`（阶段 4 提交同时补入登录审计与部分响应头）。

### 阶段 4：日志可靠性
- 动作：新增 PostgreSQL 事务发件箱 `oplog_outbox`、记录级/接口级操作审计、登录审计 `login_audit_logs`、
  worker 轮询与失败退避/人工重试、清理接口；迁移 `e8f9a0b1c2d3`。
- 验收：`test_oplog_outbox.py` 覆盖事务回滚不落发件箱、幂等投递、失败重试与审计查询；
  `test_auth.py` 验证登录成功/失败/限速审计不记口令。
- 提交：`2170b20`。

### 阶段 5：数据库与备份
- 动作：`portable_db.py` 增加备份完整性、SHA-256、结构指纹、序列检查、关键表抽样摘要、业务一致性冒烟；
  `drill` 使用独立临时实例与临时库，结束后拆除；补充 Linux 无 ICU 构建下的条件回退（仅 `ICU not supported` 时重试一次）。
- 验收：真实样本库备份 → verify → drill 全过；阶段 9 E2E 再次跑通完整 backup→verify→drill。
- 提交：`7f4cd25`（ICU 回退与文档同步在阶段 9 提交）。

### 阶段 6：后端重构
- 动作：`app/main.py` 拆出 `app/factory.py`（lifespan、静态托管、缓存头、启动自检、统一异常处理），
  `main.py` 保留兼容导出与中间件类；未知异常返回统一 500 JSON + request_id，不泄露内部细节；
  保持 `HTTPException` / `RequestValidationError` 既有响应形状。
- 验收：`test_middleware_integration.py` 3 条 + 既有可观测性/路由/权限测试通过；OpenAPI 无漂移。
- 提交：`520fb04`。

### 阶段 7：前端优化
- 动作：ClassLoans 写操作权限门控与二次确认；RecordEdit 409 乐观锁冲突出路（刷新/强制覆盖）；
  Circulation 借书前置拦截逾期/未缴罚款；MarcBrowser 未定义 CSS 变量映射设计令牌；读者门户暗色令牌覆盖；
  下载 blob 错误 JSON 解析；登出清 operator key；任务轮询在途合并；图书馆列表请求合并；
  Dashboard 总量口径与手动刷新；Stats 日期区间校验；密码上限/新旧校验；打印字号 pt 化；
  跨平台 `gen:openapi` 脚本与字体排版检查脚本。
- 验收：`typecheck`、`lint`、全量 vitest、`check:typography` 通过。
- 提交：`366d8ca`。

### 阶段 8：性能基准
- 动作：新增 `backend/scripts/benchmark_perf.py`（独立 `jianji_bench` 库，SQL 造数 + TestClient/SQL 探针）；
  实跑 1 万/5 万/10 万书目三档并归档 JSON。
- 验收：`PERFORMANCE_REPORT.md` 给出真实数据、慢查询定位与未测量局限；未做无数据支撑的“优化百分比”断言。
- 提交：`a3ad821`。

### 阶段 9：自动化测试与 CI
- 动作：补齐 `test_auth.py`、`test_capabilities.py`、`test_security.py`、`test_oplog_outbox.py`、
  `test_middleware_integration.py`、`test_e2e_flow.py`；前端补 Dashboard / Stats 组件测试与 class-loans 确认框用例；
  CI 保留后端 ruff/pytest/migrations/openapi 与前端 typecheck/lint/test/build，并增加字体排版门禁。
- E2E 覆盖：管理员登录 → 创建图书 → 创建读者 → 借书 → 还书 → 查借阅历史 → 修改图书（乐观锁）→
  查记录日志/操作审计/登录审计 → 备份 → 校验 → 恢复演练（后者需真实 PG 环境变量，未配置时 API 部分仍完整执行）。
- 验收：本地全部检查通过；远程 GitHub Actions 未在本环境触发，列为未验证项。

### 阶段 10：部署与交付
- 动作：编写 `IMPLEMENTATION_PLAN.md`、`CHANGELOG.md`、`TEST_REPORT.md`、`DEPLOYMENT_GUIDE.md`、`FINAL_REPORT.md`；
  给出开发/测试/单机/局域网/生产五种环境的部署与排障、升级、回滚、备份恢复流程。
- 验收：文档齐备；Windows 全新安装/升级/回滚真机回归未执行，明确保留为发布前人工步骤。

## 回滚与风险控制
- 所有代码变更位于分支 `optimization/2026-12`，阶段独立提交，可按提交逆序 `git revert` 或切回基线 `d91d98a`。
- 数据库仅新增一张迁移 `e8f9a0b1c2d3`（新增 `oplog_outbox`、`login_audit_logs` 等表/列，无删除类破坏性变更）；
  执行前应先按 `DATABASE_REPORT.md` 备份，回滚见 `DEPLOYMENT_GUIDE.md` §回滚。
- 备份、演练均在独立文件/临时库完成；未改动生产数据目录。
