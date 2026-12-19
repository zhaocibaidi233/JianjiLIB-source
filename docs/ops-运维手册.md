# 运维手册（备份 / 局域网加固 / 调优 / 诊断）

> 面向现场运维与打包发布。对应路线图 OPS-01 ~ OPS-05。
> 命令示例以 Windows 便携包为准；路径中的 `data/` 为程序目录下的运行数据目录。

---

## 1. 数据库备份、校验与恢复演练（OPS-01）

### 1.1 备份位置与保留份数

- 备份默认落在 `data/backups/`，文件命名 `jianji_YYYYMMDD_HHMMSS.dump`（pg_dump custom 格式），
  同目录配套一份 `*.manifest.json`（库名、端口、大小、各表行数、PG 版本）。
- 保留份数由启动器配置 `backup_retain` 控制（默认 7）。每次成功备份后自动轮转：
  只保留最新 N 份，更早的 dump 与配套 manifest 一起删除。
- 备份目录可在启动器配置 `backup_dir` 中修改（相对路径相对程序根目录）。

### 1.2 三种操作（启动器「诊断与备份」对话框）

| 操作 | 行为 | 成功判据 |
| --- | --- | --- |
| 立即备份 | `pg_dump -Fc` 整库导出，写 manifest | 备份文件非空，manifest 生成 |
| 校验最近备份 | `pg_restore -l` 列出归档内容 | 归档可解析、条目数 > 0 |
| 恢复演练 | 在临时实例中恢复最近备份，逐表比对行数 | 全部表行数一致；报告含耗时 |

恢复演练使用独立临时数据目录与临时端口，结束后自动拆除，不影响正在运行的库。
演练报告（启动器日志 / `diagnostics.json`）含：源库与恢复库各表行数、不一致表、耗时秒数。

### 1.3 命令行用法（便携库）

```bat
set JIANJI_PG_BIN=runtime\pgsql\bin
set JIANJI_PG_PASSWORD=<内置库口令>

:: 备份（--retain 保留份数，--backup-dir 备份目录）
backend\.venv\Scripts\python.exe backend\scripts\portable_db.py backup ^
  --data-dir data\pgdata --port 55432 --backup-dir data\backups --retain 7

:: 校验最近一份备份
backend\.venv\Scripts\python.exe backend\scripts\portable_db.py verify ^
  --data-dir data\pgdata --port 55432 --backup-file data\backups\jianji_YYYYMMDD_HHMMSS.dump

:: 恢复演练（--temp-dir 临时实例目录）
backend\.venv\Scripts\python.exe backend\scripts\portable_db.py drill ^
  --data-dir data\pgdata --port 55432 --backup-file data\backups\jianji_YYYYMMDD_HHMMSS.dump ^
  --temp-dir %TEMP%\jianji-drill
```

### 1.4 备份失败提示

- 启动器日志与对话框状态行会写明失败原因（pg_dump 退出码、口令不通、目录不可写等）。
- 常见原因：内置库未启动、备份目录所在磁盘已满、口令失效。
- 整库备份只覆盖内置（便携）数据库；外部 PostgreSQL 模式请用对应 PG 的 `pg_dump` 自行备份。

---

## 2. 局域网模式安全加固（OPS-02）

### 2.1 明文传输风险

开启「局域网访问」后，服务绑定到非回环地址，同网段设备均可访问。**默认走明文 HTTP**，
登录口令与令牌在校园网内可被嗅探。启动器在局域网开启时会显式提示该风险。

### 2.2 来源网段白名单

可只允许指定网段访问，避免同网段任意终端接入：

- 启动器「诊断与备份」对话框 →「局域网来源网段」，填 CIDR，逗号分隔，例如：
  `192.168.1.0/24,10.20.30.5`。
- 留空 = 不额外收口（同网段均可访问）。
- 后端环境变量 `JIANJI_ALLOWED_CIDRS` 与之一致；判断逻辑在
  `backend/app/core/deployment.py`（`allowed_networks()` / `ip_allowed()` / `source_allowed()`）。
  回环地址（127.0.0.1、::1、测试客户端）始终放行；无法解析为主机名的来源不放行。

> 落地说明：白名单的**判断函数**已在 `deployment.py` 提供；在鉴权中间件里于身份判定前
> 调用 `source_allowed(scope)` 并对不匹配来源返回 403，需要改 `backend/app/main.py` 的
> `AuthMiddleware`（属后端线文件）。接入点伪代码：
>
> ```python
> from .core.deployment import source_allowed
> if not source_allowed(request.scope):
>     return JSONResponse({"detail": "来源地址不在允许网段"}, status_code=403)
> ```

### 2.3 可选自签证书 HTTPS

- 在「诊断与备份」对话框勾选「启用 HTTPS（自签证书）」并保存，重启服务后生效。
- 证书与私钥放在 `data/cert/`（默认 `jianji.crt` / `jianji.key`，PEM 格式）。
- 首次生成走 `scripts/make-self-signed-cert.ps1`：优先用系统/PATH 上的 OpenSSL
  （含 Git for Windows 自带 openssl）；找不到 OpenSSL 时不会强行导出私钥，
  此时请手工把 `.crt` 与 `.key` 放到 `data/cert/` 并在配置里填好路径。
- uvicorn 以 `--ssl-certfile` / `--ssl-keyfile` 启动；后端环境变量
  `JIANJI_HTTPS_CERT` / `JIANJI_HTTPS_KEY` 记录证书与私钥路径。

**浏览器信任自签证书（消除告警）**：

1. 把 `data/cert/jianji.crt` 复制到要访问的电脑；
2. 双击证书 →「安装证书」→ 本地计算机 →「受信任的根证书颁发机构」；
3. 重启浏览器再访问。自签证书仅用于内网加密，不代表公网 CA 背书。

> 反向代理场景（后续可换内嵌 Caddy / 网关终止 TLS）：在网关处配置正式证书即可，
> 启动器自签 HTTPS 仅为单机内网的可选兜底。

---

## 3. 便携 PG 调优与慢查询日志（OPS-03）

### 3.1 内存分档（保守上限保护）

`portable_db.py` 在初始化 / 启动时按整机内存幂等写入 `postgresql.conf` 的托管块
（块外手工改动不覆盖；重复执行不叠加）。分档与硬上限：

| 整机内存 | shared_buffers | work_mem | maintenance_work_mem | max_wal_size |
| --- | --- | --- | --- | --- |
| ≤ 4 GiB | 128 MB | 4 MB | 64 MB | 1 GB |
| 4–8 GiB | 256 MB | 8 MB | 128 MB | 2 GB |
| > 8 GiB | 512 MB | 16 MB | 256 MB | 4 GB |

硬上限：shared_buffers ≤ 1 GB、work_mem ≤ 64 MB、maintenance_work_mem ≤ 512 MB、
max_wal_size ≤ 8 GB。`effective_cache_size` 按内存 40%–60% 估算。

### 3.2 慢查询日志

- 阈值默认 500 ms，环境变量 `JIANJI_PG_SLOW_MS` 可改（毫秒，整数）。
- 超过阈值的语句整句写入 PG 日志（stderr → `data/postgresql.log`），
  行格式含 `duration: <毫秒> statement: ...`。
- 日志轮转：`log_rotation_age = 1d`、`log_rotation_size = 100MB`。
- 诊断页统计当前日志中慢查询条数；排障包附带该日志。

### 3.3 查看生效参数

```bat
backend\.venv\Scripts\python.exe backend\scripts\portable_db.py diagnose ^
  --data-dir data\pgdata --port 55432 --log data\postgresql.log
```

输出含 `shared_buffers` / `work_mem` / `max_wal_size` / `log_min_duration_statement`
的实际生效值、连接数、库大小、慢查询条数。

---

## 4. 诊断页与排障包（OPS-05）

启动器「诊断与备份」对话框展示：

- 后端版本、库结构是否与代码一致（schema_ok）、代码/库内迁移版本；
- PG 连接数、库大小、慢查询条数、关键内存参数；
- 程序所在磁盘余量。

**导出排障包**：一键生成 zip（默认 `data/backups/support-YYYYMMDD_HHmmss.zip`），内含：

- `diagnostics.json` / `diagnostics.txt`：上述诊断指标；
- `launcher.log`（及 `launcher.log.1`）、`data/postgresql.log`；
- `launcher-config.redacted.json`：配置脱敏后副本（口令字段已置 `***`）。

排障包不含明文口令；外发前可再核对一次 `diagnostics.txt` 中的库地址等信息。

---

## 5. 后台 worker 进程约定

- 启动器拉起后端时，若 `backend/app/worker.py` 存在且环境变量
  `JIANJI_WORKER_ENABLED` 不为 `0`，会以相同工作目录与环境变量（含
  `JIANJI_DATABASE_URL`）额外拉起 `python -m app.worker`，标签 `worker`。
- 停止后端时一并停止 worker；`worker.py` 尚不存在时自动跳过并写日志，不报错。
- 关闭 worker：环境变量 `JIANJI_WORKER_ENABLED=0`。

---

## 6. 便携包冒烟测试（CI 复用）

`scripts/verify-portable.ps1` 起独立临时 PG（55439）与临时后端（55440），
跑初始化 + 健康检查后清理，不占用开发常用的 55432。

```powershell
pwsh -File scripts/verify-portable.ps1 -Stage <便携包根目录>
```

`-Stage` 下需有 `runtime\python\python.exe`、`runtime\pgsql\bin`、
`backend\scripts\portable_db.py`。BE-03 CI 流水线复用本脚本做便携包冒烟。
