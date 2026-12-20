# 数据库与备份体系优化报告（阶段 5）

- 仓库：`JianjiLIB-source`，分支 `optimization/2026-12`
- 范围：数据库检查（索引 / 约束 / 事务 / 连接池）与备份恢复增强、恢复演练（执行方案 §6.1–§6.4）
- 关联提交：阶段 5 提交（`portable_db.py` 校验和 / 结构指纹 / 序列 / 抽样摘要 / 冒烟 + 本报告）

## 1. 结论摘要

| 验收项 | 结果 | 证据 |
|--------|------|------|
| 备份成功 | ✅ | `jianji_20261220_083025.dump`，136,347 bytes，383 个归档条目，manifest 记录 SHA-256 |
| 备份校验和 | ✅ | `sha256 = 82e968f6…c16bd`，`verify` / `drill` 均 `checksum_match: true` |
| 恢复成功 | ✅ | 独立临时实例（端口 5442）+ 临时库 `jianji_drill` 恢复成功，26.88s |
| 表行数一致 | ✅ | 35 张表 `mismatches: {}`（含图书 3 / 馆藏 6 / 读者 1 / 借阅 2 / 记录日志 3 / 操作日志 8 / Outbox 11） |
| 结构指纹一致 | ✅ | 索引 154 / 约束 68 / 序列 28 / `alembic_version = e8f9a0b1c2d3`，`schema_mismatches: {}` |
| 序列可用 | ✅ | `sequence_issues: []`（恢复后序列当前值不小于各表 MAX(id)） |
| 关键数据抽样 | ✅ | `sample_digest_mismatches: []`（7 张关键表前 500 行 md5 摘要一致） |
| 业务一致性 | ✅ | 孤儿馆藏 0 / 孤儿借阅（读者、馆藏两向）0，`smoke.ok = true` |
| 生产代码 | ✅ | `backend/scripts/portable_db.py` 增强；未改动生产库数据文件，演练全程独立临时目录 |
| 额外说明 | ✅ | 本机 Linux 的 `pgserver` 构建**不含 ICU**；`portable_db.init_cluster` 保留 ICU 参数并在检测到 `ICU is not supported in this build` 时自动清理半成品目录、退回普通 C 排序重试一次（中文仍按 UTF8 存储，仅不启用 ICU 排序规则）；Windows 便携版 PostgreSQL 16 带 ICU，优先走原 ICU 分支 |

## 2. 数据库检查（§6.1）

### 2.1 现有索引与约束（迁移 `e8f9a0b1c2d3` 后实测）

- `records`：`library_id`、`library_id+id`（分页）、`library_id+isbn_norm+volume_key`（套录/卷册）、
  `isbn_norm`、`class_no`、`created_by`，以及 `title_norm` / `author_norm` / `isbn_norm` 三张 GIN trigram 索引。
- `holdings`：`library_id`、`library_id+status`、`record_id`、`record_id+barcode`、`status`、
  `call_no`、`library_id+accession_no`、`barcode` GIN trigram，以及唯一约束 `(library_id, barcode)`。
- `readers`：`library_id+status`、`card_no`、`name`、`reader_type`、`status`、`class_name`，
  唯一约束 `(library_id, card_no)`。
- 其余业务表（借阅 / 预约 / 日志 / Outbox / 审计）均有按 `library_id` 或状态/时间的查询索引；
  共 154 个索引、68 个约束、28 个序列（与备份 manifest 的结构指纹一致）。
- 外键：馆藏→书目/图书库、借阅→馆藏/读者、记录日志→书目、Outbox 无外键（可靠投递独立表）等均在位。

**未盲目新增索引**：本阶段先用 `EXPLAIN ANALYZE` 与阶段 8 基准（`benchmark_perf.py`）定位真实慢查询，
再决定是否需要补索引；新增项见 §2.3，未发现慢查询则不添加。

### 2.2 事务管理

- 所有写路径通过 FastAPI 依赖 `get_db()` 获取会话，路由成功时显式 `commit()`，异常时回滚。
- 阶段 4 把操作日志改为**事务 Outbox**：业务写入与 Outbox 入队在同一事务提交，
  避免「业务成功、日志丢失」；进程崩溃后由启动 drain 与后台 worker 补投。
- 阶段 4 修复了两个事务钩子陷阱：`before_commit` 早于自动 flush（先在钩子里 `flush()` 再入队）；
  `after_rollback` 会被嵌套 SAVEPOINT 回滚误触发（改为 `after_soft_rollback` 并跳过 nested 事务）。

### 2.3 慢查询与 N+1

- 阶段 8 基准脚本内置 SQLAlchemy 事件探针：记录每条 SQL 的执行时间、每次请求的 SQL 条数、
  `>100ms` 慢查询计数（结果见 `PERFORMANCE_REPORT.md`）。
- 列表接口（书目 / 读者 / 借阅）已使用 joinedload / 聚合计数避免逐行查询；基准数据给出各接口
  `sql_queries_per_call`，用于后续发现 N+1 回归。
- 连接池：`app/db.py` 使用 SQLAlchemy 连接池（SQLite 与 PostgreSQL 分支），基准结束记录
  `engine.pool.status()` 到基准 JSON。

### 2.4 迁移检查

- `python scripts/check_migrations.py`：单 head、升级/降级链完整（阶段 4 新增迁移 `e8f9a0b1c2d3`）。
- 恢复后的 `alembic_version` 与备份源库一致，保证备份可直接被新版本启动器接管。

## 3. 备份 / 恢复增强（§6.2）

`backend/scripts/portable_db.py` 在本阶段新增：

| 能力 | 实现 | 行为 |
|------|------|------|
| 备份完整性 | `pg_restore --list` 统计条目数 + 非空检查 | 归档损坏/空文件在 `backup` 阶段即失败并清理半成品 |
| 校验和 | `_sha256()`；`backup` 计算并写入 manifest；`verify` / `drill` 校验 | `sha256` 不一致直接 `PortableDbError`，`checksum_match=false` 不会通过 |
| 结构指纹 | `_schema_fingerprint()`：`pg_indexes`/`pg_constraint`/序列计数 + `alembic_version` | manifest 增 `schema`；drill 对比 `schema_mismatches` |
| 序列检查 | `_sequence_issues()`：逐序列检查 `last_value` 与对应列 `MAX(id)` | 恢复后序列落后会报出（`sequence_issues`） |
| 关键数据抽样 | `_table_digests()`：`book_libraries/records/holdings/readers/loans/reservations/record_logs` 按主键前 500 行 md5 | drill 对比 `sample_digest_mismatches` |
| 业务一致性冒烟 | `_smoke_checks()`：孤儿馆藏、借阅→读者、借阅→馆藏 | `smoke.ok=false` 时 drill 失败 |
| manifest 增强 | `backup` 写入 `sha256` / `schema` / `verify_entries` | 可离线核对备份真伪与结构版本 |
| 演练不碰生产 | `drill` 仅对源库做只读计数/摘要；恢复写入 `--temp-dir` 下独立实例与 `jianji_drill` 库，结束即拆除 | 不修改业务库与数据目录 |

兼容性：`verify` 仍可校验无 manifest 的旧备份；`backup` / `restore` / `verify` CLI 参数保持向后兼容，
`tests/test_portable_db_cli.py` 继续通过。

## 4. 恢复演练记录（§6.3）

### 4.1 演练环境与步骤

1. 通过真实 API 写入样本数据（样本库「恢复演练样本库」）：3 条书目 / 6 册馆藏（条码 `DR0000001`…`DR0000012`）/
   1 位读者 `DRR001` / 2 笔借阅（1 在借、1 已还）/ 3 条记录日志 / 8 条操作审计 / 2 条登录审计 / 11 条 Outbox。
2. `portable_db.py backup` 生成 `jianji_20261220_083025.dump` 与 manifest（SHA-256 `82e968f6…c16bd`，383 条目）。
3. `portable_db.py verify` 校验归档可读、校验和匹配、表清单可解析：`verify ok`。
4. 恢复演练（独立临时实例，端口 5442）：`initdb` → 启动 → `pg_restore -1` → 对比行数 / 结构指纹 / 序列 /
   抽样摘要 / 一致性冒烟 → 拆除临时实例与目录。

### 4.2 演练结果（`drill` 输出摘要）

```json
{
  "ok": true,
  "archive": "jianji_20261220_083025.dump",
  "checksum_match": true,
  "sha256": "82e968f6b7a4a07d3301cb8e91c7962b653a315f7f7324b4f7c42b358ebc16bd",
  "verify_entries": 383,
  "tables": 35,
  "mismatches": {},
  "schema": {"indexes": 154, "constraints": 68, "sequences": 28, "alembic_version": "e8f9a0b1c2d3"},
  "schema_mismatches": {},
  "sequence_issues": [],
  "sample_digest_mismatches": [],
  "smoke": {"orphan_holdings": 0, "orphan_loans_reader": 0, "orphan_loans_holding": 0, "ok": true},
  "elapsed_seconds": 26.88,
  "temp_port": 5442,
  "message": "行数、结构、序列、抽样摘要与一致性冒烟全部通过，备份可恢复"
}
```

抽样核对的关键业务数据：图书 3、馆藏 6、读者 1、借阅 2、记录日志 3、操作审计 8、Outbox 11，恢复一致。

### 4.3 恢复后 API 冒烟

演练关注数据库层一致性；恢复后的 API 冒烟在阶段 9 E2E 流程中覆盖（登录→创建书目→创建读者→借书→还书→
查借阅历史→改书目→查操作日志→备份→验证恢复）。本阶段在源库上用真实 API 写入样本数据已确认借还链路正常。

### 4.4 ICU 说明（如实记录）

本地 Linux 环境的 `pgserver` 二进制构建不带 ICU，`initdb --locale-provider=icu --icu-locale=zh-CN` 会报
`ICU is not supported in this build`。处理方式：

- **生产代码增加带条件的回退**：`portable_db.init_cluster` 仍优先使用 ICU（Windows 便携版 PostgreSQL 16 支持 ICU）；
  仅当 `initdb` 失败详情同时包含 `ICU` 与 `not supported` 且数据目录原本为空时，清理半成品目录并把
  `--locale-provider` / `--icu-locale` 退为默认 C 排序重试一次；其他错误不重试、不吞掉原始日志。
- 早期演练曾用一次性脚本 `/home/user/jianji-env/run_drill_local.py` monkeypatch `_initdb_argv` 完成校验，
  该脚本保留在环境目录仅作历史记录，**生产代码已不再依赖它**。
- 加入回退后原生 CLI 复跑 `drill` 通过（`jianji_20261220_084202.dump`，恢复库 35 张表、行数/结构/序列/摘要/
  冒烟全部一致，耗时约 25s）；阶段 9 的 `tests/test_e2e_flow.py` 在设置 `JIANJI_E2E_PGDATA` /
  `JIANJI_E2E_BACKUP_DIR` 时通过真实 CLI 连续执行 `backup → verify → drill`，实测 `1 passed in 44.29s`。
- 因此本轮演练**未在 Windows 便携版上重复执行**，发布前需按 `DEPLOYMENT_GUIDE.md` 在 Windows 做一次
  `portable_db.py drill` 实测（属阶段 10「Windows 部署回归」未执行项）。

## 5. 备份与恢复操作手册

```bash
# 备份（运行中实例，pg_dump -Fc + manifest）
python scripts/portable_db.py backup --data-dir <PGDATA> --port 5432 --db-name jianji --backup-dir <BACKUPS>

# 校验备份（完整性 + 校验和 + 归档条目）
python scripts/portable_db.py verify --data-dir <PGDATA> --backup-file <BACKUPS>/<file>.dump

# 恢复演练（独立临时实例，不改生产）
python scripts/portable_db.py drill --data-dir <PGDATA> --port 5432 --db-name jianji \
  --backup-file <BACKUPS>/<file>.dump --temp-dir <临时目录>
```

- 备份保留策略仍由 `--retain`（默认 7 份）控制；清理只删除最旧的备份及其 manifest。
- 备份失败时不覆盖已有备份；`verify` 校验和不符时退出码非 0，可用于计划任务告警。
- 生产恢复（覆盖业务库）应停止后端与启动器后按 `DEPLOYMENT_GUIDE.md` 执行，并先做一份当前库备份。

## 6. 未执行 / 残留事项

- Windows 便携版真机上的 `backup → verify → drill` 全链路回归（本环境为 Linux，ICU 差异见 §4.4）；
- 生产规模（10 万书目 / 50 万馆藏）的 `EXPLAIN ANALYZE` 索引决策：基准脚本已提供慢查询探针，
  阶段 8 结果见 `PERFORMANCE_REPORT.md`；若基准未触发慢查询，本阶段不新增索引；
- 真实停电/进程被杀场景下的备份一致性（依赖 PostgreSQL WAL 与 `fsync`，未做断电模拟）。