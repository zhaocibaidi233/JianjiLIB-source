# -*- coding: utf-8 -*-
"""便携 PostgreSQL 的命令行助手。

由启动器调用；负责 initdb / pg_ctl / pg_isready，以及备份、校验、恢复演练、
参数调优与诊断，不承载业务逻辑。

口令只从 JIANJI_PG_PASSWORD 读取，不出现在命令行或日志中；pg 客户端（pg_dump /
psql / pg_restore）通过 libpq 的 PGPASSWORD 环境变量拿到口令。
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PG_BIN = ROOT / "runtime" / "pgsql" / "bin"
DEFAULT_PORT = 55432
DEFAULT_DB_NAME = "jianji"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

#: 调优托管块标记。块内键由本脚本按机器内存与环境变量重算，重复执行不叠加；
#: 块外用户手工改的其它项保持原样不动。
_MANAGED_BEGIN = "# >>> jianji managed (do not edit by hand) >>>"
_MANAGED_END = "# <<< jianji managed <<<"


class PortableDbError(RuntimeError):
    pass


def pg_bin_dir() -> Path:
    return Path(os.environ.get("JIANJI_PG_BIN", str(DEFAULT_PG_BIN)))


def pg_bin(name: str) -> Path:
    suffix = ".exe" if os.name == "nt" else ""
    path = pg_bin_dir() / (name + suffix)
    if not path.exists():
        raise PortableDbError(f"找不到 PostgreSQL 工具：{path}")
    return path


def resolve_data_dir(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    # 口令只经 initdb 的临时 pwfile 传递；initdb/pg_ctl/pg_isready 都不需要它，
    # 不能让它随环境块泄漏给子进程。
    env.pop("JIANJI_PG_PASSWORD", None)
    env["PATH"] = str(pg_bin_dir()) + os.pathsep + env.get("PATH", "")
    return env


def _client_env() -> dict[str, str]:
    """pg 客户端（pg_dump/psql/pg_restore）的环境：口令走 PGPASSWORD。"""
    env = os.environ.copy()
    password = env.pop("JIANJI_PG_PASSWORD", "")
    if password:
        env["PGPASSWORD"] = password
    env["PATH"] = str(pg_bin_dir()) + os.pathsep + env.get("PATH", "")
    return env


def _run(argv: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
        env=_child_env(),
    )


def _run_client(argv: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
        env=_client_env(),
    )


def _run_detached(argv: list[str], timeout: int = 120) -> tuple[int, str]:
    """跑会留下后台进程的命令（pg_ctl start），输出写临时文件。

    pg_ctl 启动的 postmaster 会继承它的标准句柄：用管道收集输出时写端一直被
    postmaster 攥着，读端等不到 EOF，Windows 上会把调用方永久挂住（连
    subprocess 自己的 timeout 都退不出来——超时后的二次 communicate 仍在等
    EOF）。输出落到临时文件就不存在 EOF 语义，句柄随 pg_ctl 退出即关闭。
    """
    with tempfile.TemporaryFile() as out:
        cp = subprocess.run(
            argv,
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
            env=_child_env(),
        )
        out.seek(0)
        text = out.read().decode("utf-8", errors="replace")
    return cp.returncode, text


def _tail(path: Path, lines: int = 20) -> str:
    try:
        rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(rows[-lines:])


def _initdb_argv(data: Path, pwfile: Path, initdb: Path | None = None,
                 use_icu: bool = True) -> list[str]:
    exe = initdb or pg_bin("initdb")
    argv = [
        str(exe), "-D", str(data), "-U", "postgres",
        "-A", "scram-sha-256", f"--pwfile={pwfile}",
        "-E", "UTF8", "--locale=C",
    ]
    if use_icu:
        # 生产（Windows 便携版 PostgreSQL 16）带 ICU，按中文排序规则建库。
        # 某些 Linux / 精简构建不带 ICU：init_cluster 捕获该报错后去掉这两项重试。
        argv += ["--locale-provider=icu", "--icu-locale=zh-CN"]
    return argv


def _pgctl_start_argv(data: Path, port: int, log: Path,
                      pg_ctl: Path | None = None) -> list[str]:
    exe = pg_ctl or pg_bin("pg_ctl")
    return [
        str(exe), "-D", str(data), "-l", str(log),
        "-o", f"-p {port} -c listen_addresses=127.0.0.1",
        "-w", "-t", "60", "start",
    ]


def _pgctl_status_argv(data: Path) -> list[str]:
    return [str(pg_bin("pg_ctl")), "-D", str(data), "status"]


def _pgctl_stop_argv(data: Path) -> list[str]:
    return [str(pg_bin("pg_ctl")), "-D", str(data), "-m", "fast",
            "-w", "-t", "60", "stop"]


def _runtime_major() -> str:
    cp = _run([str(pg_bin("postgres")), "--version"], timeout=15)
    if cp.returncode != 0:
        raise PortableDbError("无法读取随包 PostgreSQL 版本")
    match = re.search(r"(\d+)\.", cp.stdout)
    if not match:
        raise PortableDbError("随包 PostgreSQL 版本格式无法解析")
    return match.group(1)


def _version_mismatch(data: Path) -> str:
    try:
        actual = (data / "PG_VERSION").read_text(
            encoding="utf-8", errors="replace").strip().split(".")[0]
    except OSError:
        return ""
    expected = _runtime_major()
    if actual and actual != expected:
        return (f"数据目录由 PostgreSQL {actual} 创建，"
                f"当前运行时为 {expected}；请先备份并导出恢复")
    return ""


def _discard_partial_data_dir(data: Path) -> bool:
    """删除 initdb 失败后残留的半成品数据目录。

    只在目录里没有 PG_VERSION（没有可用的数据目录）时动手；返回是否已清空。
    """
    if (data / "PG_VERSION").exists():
        return False
    if not data.is_dir():
        return not data.exists()
    try:
        shutil.rmtree(data)
    except OSError:
        return False
    return not data.exists()


def is_ready(port: int) -> bool:
    try:
        return _run([str(pg_bin("pg_isready")), "-h", "127.0.0.1",
                     "-p", str(port)], timeout=10).returncode == 0
    except Exception:
        return False


def _wait_step(seconds: float = 0.5) -> None:
    """轮询间隔的统一等待。

    旧实现用 Windows 专属的 ``ping -n 2 127.0.0.1`` 当定时器；在 Linux/macOS 上
    该命令参数口径不同，且报错被吞掉。这里直接按平台 sleep，不再依赖 ping。
    """
    time.sleep(seconds)


def _status_code(data: Path) -> int:
    if not (data / "PG_VERSION").exists():
        return 4
    try:
        return _run(_pgctl_status_argv(data), timeout=15).returncode
    except Exception:
        return 4


def init_cluster(data: Path) -> str:
    if (data / "PG_VERSION").exists():
        return "already initialized"
    if data.exists() and any(data.iterdir()):
        raise PortableDbError(f"数据目录非空且不是 PostgreSQL 数据目录：{data}")
    # 走到这里数据目录必定缺失或为空，失败时里面的内容都是本次 initdb 留下的。
    was_empty = not data.exists() or not any(data.iterdir())
    data.parent.mkdir(parents=True, exist_ok=True)
    password = os.environ.get("JIANJI_PG_PASSWORD", "")
    if not password:
        raise PortableDbError("初始化便携库需要 JIANJI_PG_PASSWORD")
    fd, name = tempfile.mkstemp(prefix="jianji-pg-", suffix=".txt")
    pwfile = Path(name)
    try:
        os.close(fd)
        pwfile.write_text(password + "\n", encoding="utf-8")
        cp = _run(_initdb_argv(data, pwfile), timeout=180)
        if cp.returncode != 0:
            first_detail = (cp.stdout + "\n" + cp.stderr).strip()
            if "ICU" in first_detail and "not supported" in first_detail and was_empty:
                # 当前构建不带 ICU：清掉半成品目录，退回普通 C 排序重试一次
                # （中文数据仍按 UTF8 存储，只是不启用 ICU 排序规则）。
                if _discard_partial_data_dir(data):
                    cp = _run(_initdb_argv(data, pwfile, use_icu=False), timeout=180)
            if cp.returncode != 0:
                detail = (cp.stdout + "\n" + cp.stderr).strip()[-2000:]
                message = f"initdb 失败：{detail}"
                if was_empty and _discard_partial_data_dir(data):
                    message += "\n已清理失败的数据目录，可重试"
                raise PortableDbError(message)
    finally:
        pwfile.unlink(missing_ok=True)
    if not (data / "PG_VERSION").exists():
        raise PortableDbError(f"initdb 未生成数据目录：{data}")
    apply_tuning(data)
    return "initialized"


def start_cluster(data: Path, port: int, log: Path) -> str:
    if not (data / "PG_VERSION").exists():
        raise PortableDbError(f"便携库尚未初始化：{data}")
    mismatch = _version_mismatch(data)
    if mismatch:
        raise PortableDbError(mismatch)
    # 端口就绪不等于这个数据目录在跑：同端口上可能有别人的 PostgreSQL。
    # 归属只认 pg_ctl status -D <data>。
    status = _status_code(data)
    if status == 0:
        for _ in range(30):
            if is_ready(port):
                return "already running"
            _wait_step()
        raise PortableDbError("PostgreSQL 进程存在但端口未就绪；请查看日志")
    if is_ready(port):
        raise PortableDbError(
            f"端口 {port} 已被另一个 PostgreSQL 实例占用（不属于数据目录 {data}）；"
            "请为便携库选择其他端口后重试")
    log.parent.mkdir(parents=True, exist_ok=True)
    apply_tuning(data)
    code, output = _run_detached(_pgctl_start_argv(data, port, log), timeout=120)
    if code != 0:
        detail = output.strip()[-2000:]
        raise PortableDbError(f"pg_ctl start 失败：{detail}\n{_tail(log)}")
    for _ in range(30):
        if is_ready(port):
            return "started"
        _wait_step()
    raise PortableDbError(f"PostgreSQL 启动超时；请查看日志：{log}")


def stop_cluster(data: Path) -> str:
    if not (data / "PG_VERSION").exists():
        return "not initialized"
    if _status_code(data) != 0:
        return "not running"
    cp = _run(_pgctl_stop_argv(data), timeout=120)
    if cp.returncode != 0:
        detail = (cp.stdout + "\n" + cp.stderr).strip()[-2000:]
        raise PortableDbError(f"pg_ctl stop 失败：{detail}")
    return "stopped"


def status(data: Path, port: int) -> dict[str, object]:
    initialized = (data / "PG_VERSION").exists()
    version = ""
    if initialized:
        try:
            version = (data / "PG_VERSION").read_text(
                encoding="utf-8", errors="replace").strip()
        except OSError:
            version = ""
    # 只有这个数据目录确实有进程在跑、且端口就绪，才算 running；
    # 单看端口会被同端口的其他 PostgreSQL 骗到。
    running = bool(initialized and _status_code(data) == 0 and is_ready(port))
    return {"ok": True, "action": "status", "data_dir": str(data),
            "port": port, "initialized": initialized, "running": running,
            "version": version, "message": "ready" if running else "stopped"}


def ensure(data: Path, port: int, log: Path) -> str:
    if not (data / "PG_VERSION").exists():
        init_cluster(data)
    return start_cluster(data, port, log)


# ---------------------------------------------------------------------------
# 参数调优（OPS-03）：按机器内存分档写托管块，幂等，慢查询日志可配。
# ---------------------------------------------------------------------------

def _memory_bytes() -> int:
    """整机物理内存字节数；取不到时保守按 4 GiB 兜底。"""
    try:
        if os.name == "nt":
            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                             ("dwMemoryLoad", ctypes.c_ulong),
                             ("ullTotalPhys", ctypes.c_ulonglong),
                             ("ullAvailPhys", ctypes.c_ulonglong),
                             ("ullTotalPageFile", ctypes.c_ulonglong),
                             ("ullAvailPageFile", ctypes.c_ulonglong),
                             ("ullTotalVirtual", ctypes.c_ulonglong),
                             ("ullAvailVirtual", ctypes.c_ulonglong),
                             ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            stat = _MemStatus()
            stat.dwLength = ctypes.sizeof(_MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return int(stat.ullTotalPhys)
        pages = os.sysconf("SC_PHYS_PAGES")
        page = os.sysconf("SC_PAGE_SIZE")
        return int(pages) * int(page)
    except Exception:
        return 4 * 1024 ** 3


#: 分档上限保护：即便机器内存很大，也不把缓存/工作内存拉到危险量级。
_CAPS = {
    "shared_buffers_mb": 1024,
    "work_mem_mb": 64,
    "maintenance_work_mem_mb": 512,
    "max_wal_size_mb": 8192,
}


def _tuning_settings() -> dict[str, str]:
    mem = _memory_bytes()
    gib = mem / 1024 ** 3

    def _cap(key: str, value_mb: int) -> int:
        return min(value_mb, _CAPS[key])

    if gib <= 4:
        shared = _cap("shared_buffers_mb", 128)
        work = _cap("work_mem_mb", 4)
        maintenance = _cap("maintenance_work_mem_mb", 64)
        wal = _cap("max_wal_size_mb", 1024)
        effective = int(mem * 0.40 / 1024 ** 2)
    elif gib <= 8:
        shared = _cap("shared_buffers_mb", 256)
        work = _cap("work_mem_mb", 8)
        maintenance = _cap("maintenance_work_mem_mb", 128)
        wal = _cap("max_wal_size_mb", 2048)
        effective = int(mem * 0.50 / 1024 ** 2)
    else:
        shared = _cap("shared_buffers_mb", 512)
        work = _cap("work_mem_mb", 16)
        maintenance = _cap("maintenance_work_mem_mb", 256)
        wal = _cap("max_wal_size_mb", 4096)
        effective = int(mem * 0.60 / 1024 ** 2)

    slow_ms = os.environ.get("JIANJI_PG_SLOW_MS", "500").strip()
    if not slow_ms.isdigit():
        slow_ms = "500"

    settings: dict[str, str] = {
        "shared_buffers": f"{shared}MB",
        "work_mem": f"{work}MB",
        "maintenance_work_mem": f"{maintenance}MB",
        "max_wal_size": f"{wal}MB",
        "effective_cache_size": f"{effective}MB",
        # 慢查询日志：超过阈值的语句整句写入日志（stderr → pg_ctl -l 日志文件）。
        "log_min_duration_statement": slow_ms,
        "log_line_prefix": "%t [%p] %u@%d ",
        "log_destination": "stderr",
        # 打开日志收集：慢查询走滚动日志文件（见下两项轮换），而不是只堆在
        # pg_ctl 捕获的 stderr 里；避免长周期运行后日志无界增长。
        "logging_collector": "on",
        "log_rotation_age": "1d",
        "log_rotation_size": "100MB",
    }
    return settings


def _read_conf(conf: Path) -> str:
    try:
        return conf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def apply_tuning(data: Path, slow_ms: str | None = None) -> dict[str, str]:
    """把调优/慢日志设置幂等写进 data/postgresql.conf 的托管块。

    块外已有配置（用户手工改的其它项）原样保留；重复执行只替换托管块，不叠加。
    """
    conf = data / "postgresql.conf"
    settings = _tuning_settings()
    if slow_ms is not None and slow_ms.isdigit():
        settings["log_min_duration_statement"] = slow_ms

    lines = [_MANAGED_BEGIN]
    for key, value in settings.items():
        lines.append(f"{key} = '{value}'")
    lines.append(_MANAGED_END)
    block = "\n".join(lines)

    original = _read_conf(conf)
    begin = original.find(_MANAGED_BEGIN)
    end = original.find(_MANAGED_END)
    if begin >= 0 and end > begin:
        rebuilt = original[:begin] + block + original[end + len(_MANAGED_END):]
    else:
        rebuilt = original.rstrip("\n")
        rebuilt = (rebuilt + "\n\n" + block + "\n") if rebuilt else block + "\n"

    conf.write_text(rebuilt, encoding="utf-8")
    return settings


# ---------------------------------------------------------------------------
# pg 客户端辅助：SQL 查询、表行数统计。
# ---------------------------------------------------------------------------

def _psql_argv(sql: str, dbname: str, port: int, host: str = "127.0.0.1") -> list[str]:
    return [str(pg_bin("psql")), "-h", host, "-p", str(port), "-U", "postgres",
            "-d", dbname, "-t", "-A", "-F", "|", "-c", sql]


def _psql_scalar(sql: str, dbname: str, port: int, host: str = "127.0.0.1") -> str:
    cp = _run_client(_psql_argv(sql, dbname, port, host), timeout=60)
    if cp.returncode != 0:
        raise PortableDbError(f"SQL 查询失败：{(cp.stderr or cp.stdout).strip()[-500:]}")
    return cp.stdout.strip()


def _table_names(dbname: str, port: int, host: str = "127.0.0.1") -> list[str]:
    """业务表清单：同时覆盖 ``public`` 与 ``res`` 两个 schema。

    资源（套录）相关表落在 ``res`` schema（见 app/models/resource.py），
    只查 public 会让备份 / 行数统计盲到这部分表。返回 ``schema.table`` 全限定名。
    """
    sql = ("SELECT schemaname || '.' || tablename FROM pg_tables "
           "WHERE schemaname IN ('public', 'res') ORDER BY 1")
    out = _psql_scalar(sql, dbname, port, host)
    return [line.strip() for line in out.splitlines() if line.strip()]


def _table_counts(dbname: str, port: int, host: str = "127.0.0.1") -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in _table_names(dbname, port, host):
        sql = f"SELECT count(*) FROM {table}"
        raw = _psql_scalar(sql, dbname, port, host)
        try:
            counts[table] = int(raw)
        except ValueError:
            counts[table] = -1
    return counts


def _free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise PortableDbError(f"在 {preferred} 附近找不到可用端口")


# ---------------------------------------------------------------------------
# 备份完整性 / 结构指纹 / 序列 / 抽样摘要（阶段 5）。
# ---------------------------------------------------------------------------

#: 恢复后做内容摘要比对的业务表（按主键 id 排序取前 SAMPLE_ROWS 行）。
SAMPLE_TABLES = ("book_libraries", "records", "holdings", "readers",
                 "loans", "reservations", "record_logs")
SAMPLE_ROWS = 500


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _schema_fingerprint(dbname: str, port: int) -> dict[str, object]:
    """结构指纹：索引数、约束数、序列数、当前迁移版本。"""
    def scalar(sql: str) -> str:
        try:
            return _psql_scalar(sql, dbname, port)
        except PortableDbError:
            return ""

    indexes = scalar(
        "SELECT count(*) FROM pg_indexes WHERE schemaname='public'")
    constraints = scalar(
        "SELECT count(*) FROM pg_constraint c "
        "JOIN pg_class r ON r.oid = c.conrelid "
        "JOIN pg_namespace n ON n.oid = r.relnamespace "
        "WHERE n.nspname='public'")
    sequences = scalar(
        "SELECT count(*) FROM information_schema.sequences "
        "WHERE sequence_schema='public'")
    version = scalar("SELECT version_num FROM alembic_version LIMIT 1")
    return {
        "indexes": int(indexes) if indexes.isdigit() else -1,
        "constraints": int(constraints) if constraints.isdigit() else -1,
        "sequences": int(sequences) if sequences.isdigit() else -1,
        "alembic_version": version or None,
    }


def _sequence_issues(dbname: str, port: int) -> list[dict[str, object]]:
    """序列检查：`last_value` 落后于列当前最大值的序列（恢复后会导致主键冲突）。"""
    sql = (
        "SELECT s.relname || '|' || t.relname || '|' || a.attname "
        "FROM pg_class s "
        "JOIN pg_depend d ON d.objid = s.oid AND d.deptype = 'a' "
        "JOIN pg_class t ON t.oid = d.refobjid "
        "JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid "
        "JOIN pg_namespace n ON n.oid = t.relnamespace "
        "WHERE s.relkind = 'S' AND n.nspname = 'public' "
        "ORDER BY t.relname, a.attname")
    try:
        raw = _psql_scalar(sql, dbname, port)
    except PortableDbError:
        return []
    issues: list[dict[str, object]] = []
    for line in raw.splitlines():
        parts = [x.strip() for x in line.split("|")]
        if len(parts) != 3:
            continue
        seq, table, column = parts
        try:
            last = int(_psql_scalar(
                f'SELECT last_value FROM "{seq}"', dbname, port) or 0)
            maxval = int(_psql_scalar(
                f'SELECT COALESCE(MAX("{column}"), 0) FROM "{table}"',
                dbname, port) or 0)
        except (PortableDbError, ValueError):
            continue
        if last < maxval:
            issues.append({"sequence": seq, "table": table, "column": column,
                           "last_value": last, "max_value": maxval})
    return issues


def _table_digests(dbname: str, port: int) -> dict[str, str]:
    """关键业务表抽样摘要（前 500 行、按 id 排序的整行文本 md5）。"""
    digests: dict[str, str] = {}
    for table in SAMPLE_TABLES:
        try:
            raw = _psql_scalar(
                f"SELECT md5(COALESCE(string_agg(t::text, E'\\n' ORDER BY id), '')) "
                f"FROM (SELECT * FROM \"{table}\" ORDER BY id LIMIT {SAMPLE_ROWS}) t",
                dbname, port)
        except PortableDbError:
            continue
        digests[table] = raw or ""
    return digests


def _smoke_checks(dbname: str, port: int) -> dict[str, object]:
    """恢复后的业务一致性冒烟（只读 SQL）。

    口径（与模型定义一致，见 app/models/circulation.py）：

    - ``holdings.record_id → records`` 是真实外键：孤儿馆藏属于一致性损坏，计为失败；
    - ``loans.reader_id`` / ``loans.holding_id`` **按设计不加外键**：册注销、读者注销后
      历史借阅记录允许悬空。这里只统计数量作为信息项，**不判失败**，避免把正常的
      历史残包误报成备份损坏。
    """
    def scalar(sql: str) -> int:
        try:
            raw = _psql_scalar(sql, dbname, port)
            return int(raw) if raw.isdigit() else -1
        except PortableDbError:
            return -1

    orphan_holdings = scalar(
        "SELECT count(*) FROM holdings h LEFT JOIN records r ON r.id = h.record_id "
        "WHERE r.id IS NULL")
    orphan_loans_reader = scalar(
        "SELECT count(*) FROM loans l LEFT JOIN readers r ON r.id = l.reader_id "
        "WHERE r.id IS NULL")
    orphan_loans_holding = scalar(
        "SELECT count(*) FROM loans l LEFT JOIN holdings h ON h.id = l.holding_id "
        "WHERE l.holding_id IS NOT NULL AND h.id IS NULL")
    return {
        "orphan_holdings": orphan_holdings,
        "orphan_loans_reader": orphan_loans_reader,
        "orphan_loans_holding": orphan_loans_holding,
        # 只有真实外键断裂才判失败；借阅悬空是设计允许的历史残包。
        "ok": orphan_holdings == 0,
    }


# ---------------------------------------------------------------------------
# 备份 / 校验 / 恢复演练（OPS-01）。
# ---------------------------------------------------------------------------

def _backup_stem(now: datetime) -> str:
    # 带微秒：同一秒内多次备份（或轮转前后紧接触发）不会因秒级时间戳互相覆盖。
    return "jianji_" + now.strftime("%Y%m%d_%H%M%S_%f")


def _do_backup(data: Path, port: int, dbname: str, backup_dir: Path,
               retain: int) -> dict[str, object]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    stem = _backup_stem(now)
    archive = backup_dir / f"{stem}.dump"
    manifest = backup_dir / f"{stem}.manifest.json"

    counts = _table_counts(dbname, port)
    cp = _run_client([str(pg_bin("pg_dump")), "-h", "127.0.0.1", "-p", str(port),
                      "-U", "postgres", "-Fc", "-d", dbname, "-f", str(archive)],
                     timeout=600)
    if cp.returncode != 0:
        detail = (cp.stderr or cp.stdout).strip()[-1000:]
        # 失败时清掉本次写出的半截归档，避免留下一个看起来像备份的残缺文件。
        for sidecar in (archive, manifest):
            try:
                if sidecar.exists():
                    sidecar.unlink()
            except OSError:
                pass
        raise PortableDbError(f"pg_dump 备份失败：{detail}")
    if not archive.exists() or archive.stat().st_size == 0:
        # 空归档同样属于残缺包，清掉再报错。
        try:
            archive.unlink()
        except OSError:
            pass
        raise PortableDbError("备份文件未生成或为空")

    # 每份备份生成后立即校验归档可读并记录 SHA-256；校验不通过按备份失败处理。
    verify = _verify_archive(archive, check_manifest=False)
    checksum = _sha256(archive)

    try:
        pg_version = _psql_scalar("SHOW server_version", dbname, port)
    except Exception:
        pg_version = ""

    manifest_payload: dict[str, object] = {
        "ok": True,
        "created_at": now.isoformat(timespec="seconds"),
        "db_name": dbname,
        "host": "127.0.0.1",
        "port": port,
        "pg_version": pg_version,
        "archive": archive.name,
        "size_bytes": archive.stat().st_size,
        "sha256": checksum,
        "verified": True,
        "verify_entries": verify["entries"],
        "schema": _schema_fingerprint(dbname, port),
        "table_counts": counts,
    }
    manifest.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    # 轮转：只保留最新 retain 份（dump 与配套 manifest 一起删）。
    if retain > 0:
        dumps = sorted(backup_dir.glob("*.dump"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for old in dumps[retain:]:
            try:
                old.unlink()
                sidecar = old.with_suffix(".manifest.json")
                if sidecar.exists():
                    sidecar.unlink()
            except OSError:
                pass

    return {"archive": str(archive), "manifest": str(manifest),
            "size_bytes": archive.stat().st_size, "sha256": checksum,
            "tables": len(counts), "retain": retain}


def _verify_archive(archive: Path, *, check_manifest: bool = True) -> dict[str, object]:
    """校验备份文件：非空、`pg_restore -l` 可读、校验和与 manifest 一致。"""
    if not archive.exists():
        raise PortableDbError(f"备份文件不存在：{archive}")
    if archive.stat().st_size == 0:
        raise PortableDbError("备份文件为空")
    cp = _run_client([str(pg_bin("pg_restore")), "-l", str(archive)], timeout=60)
    if cp.returncode != 0:
        detail = (cp.stderr or cp.stdout).strip()[-1000:]
        raise PortableDbError(f"备份校验失败（pg_restore -l）：{detail}")
    entries = [ln for ln in cp.stdout.splitlines()
               if ln.strip() and not ln.lstrip().startswith(";")]
    manifest_path = archive.with_suffix(".manifest.json")
    manifest: dict[str, object] = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
    checksum = _sha256(archive)
    expected = manifest.get("sha256") if isinstance(manifest, dict) else None
    checksum_match: bool | None = None
    if expected:
        checksum_match = (str(expected).lower() == checksum.lower())
        if check_manifest and not checksum_match:
            raise PortableDbError(
                f"备份文件校验和不一致（manifest={expected}，实际={checksum}），文件可能损坏或被替换")
    return {"archive": str(archive), "entries": len(entries),
            "size_bytes": archive.stat().st_size, "sha256": checksum,
            "checksum_match": checksum_match, "manifest": manifest}


def _createdb(dbname: str, port: int, host: str = "127.0.0.1") -> None:
    cp = _run_client([str(pg_bin("createdb")), "-h", host, "-p", str(port),
                      "-U", "postgres", dbname], timeout=60)
    if cp.returncode != 0:
        raise PortableDbError(f"createdb 失败：{(cp.stderr or cp.stdout).strip()[-500:]}")


def _do_drill(archive: Path, data: Path, port: int, dbname: str,
              temp_dir: Path) -> dict[str, object]:
    """把备份恢复到临时实例，比对表行数，结束后拆除临时实例与目录。"""
    start = time.monotonic()
    verify = _verify_archive(archive)

    temp_dir.mkdir(parents=True, exist_ok=True)
    drill_data = temp_dir / "pgdata"
    drill_port = _free_port(port + 10)
    drill_log = temp_dir / "postgresql.log"
    restored_db = "jianji_drill"

    source_counts = _table_counts(dbname, port)
    source_schema = _schema_fingerprint(dbname, port)
    source_digests = _table_digests(dbname, port)
    restored_counts: dict[str, int] = {}
    mismatches: dict[str, dict[str, int]] = {}
    temp_cluster = False

    try:
        init_cluster(drill_data)
        start_cluster(drill_data, drill_port, drill_log)
        temp_cluster = True
        _createdb(restored_db, drill_port)
        cp = _run_client([str(pg_bin("pg_restore")), "-h", "127.0.0.1",
                          "-p", str(drill_port), "-U", "postgres", "-d",
                          restored_db, "-1", str(archive)], timeout=600)
        if cp.returncode != 0:
            detail = (cp.stderr or cp.stdout).strip()[-1000:]
            raise PortableDbError(f"演练恢复失败：{detail}")
        restored_counts = _table_counts(restored_db, drill_port)

        for table, src in source_counts.items():
            dst = restored_counts.get(table, -1)
            if src != dst:
                mismatches[table] = {"source": src, "restored": dst}
        for table in restored_counts:
            if table not in source_counts:
                mismatches[table] = {"source": -1, "restored": restored_counts[table]}

        # 结构指纹（索引 / 约束 / 序列 / 迁移版本）必须一致
        restored_schema = _schema_fingerprint(restored_db, drill_port)
        schema_mismatches = {
            key: {"source": source_schema.get(key), "restored": restored_schema.get(key)}
            for key in set(source_schema) | set(restored_schema)
            if source_schema.get(key) != restored_schema.get(key)
        }
        # 序列检查 + 关键表抽样摘要
        sequence_issues = _sequence_issues(restored_db, drill_port)
        restored_digests = _table_digests(restored_db, drill_port)
        digest_mismatches = [
            table for table, digest in source_digests.items()
            if restored_digests.get(table) != digest
        ]
        smoke = _smoke_checks(restored_db, drill_port)

        problems = []
        if mismatches:
            problems.append(f"{len(mismatches)} 张表行数不一致")
        if schema_mismatches:
            problems.append(f"结构指纹不一致：{sorted(schema_mismatches)}")
        if sequence_issues:
            problems.append(f"{len(sequence_issues)} 个序列落后于最大值")
        if digest_mismatches:
            problems.append(f"抽样摘要不一致：{digest_mismatches}")
        if not smoke.get("ok"):
            problems.append("业务一致性冒烟未通过")

        elapsed = round(time.monotonic() - start, 2)
        return {
            "ok": not problems,
            "archive": str(archive),
            "checksum_match": verify.get("checksum_match"),
            "sha256": verify.get("sha256"),
            "verify_entries": verify["entries"],
            "source_counts": source_counts,
            "restored_counts": restored_counts,
            "mismatches": mismatches,
            "schema": restored_schema,
            "schema_mismatches": schema_mismatches,
            "sequence_issues": sequence_issues,
            "sample_digest_mismatches": digest_mismatches,
            "smoke": smoke,
            "tables": len(source_counts),
            "elapsed_seconds": elapsed,
            "temp_port": drill_port,
            "message": ("行数、结构、序列、抽样摘要与一致性冒烟全部通过，备份可恢复"
                        if not problems else "；".join(problems)),
        }
    finally:
        if temp_cluster:
            try:
                stop_cluster(drill_data)
            except Exception:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 诊断（OPS-05）：连接数、库大小、慢查询条数、关键参数与版本。
# ---------------------------------------------------------------------------

#: 诊断统计慢查询时最多扫描的日志行数 / 字节数：排障页只需要条数趋势，
#: 不把整个历史日志读进内存。
_SLOW_LOG_MAX_LINES = 200_000
_SLOW_LOG_MAX_BYTES = 64 * 1024 * 1024


def _slow_query_count(log_path: Path) -> int:
    if not log_path.exists():
        return 0
    count = 0
    scanned_bytes = 0
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
            for _ in range(_SLOW_LOG_MAX_LINES):
                line = handle.readline()
                if not line:
                    break
                scanned_bytes += len(line)
                if scanned_bytes > _SLOW_LOG_MAX_BYTES:
                    break
                if re.search(r"duration:\s*\d+(?:\.\d+)?\s*ms", line):
                    count += 1
    except OSError:
        return 0
    return count


def _do_diagnose(data: Path, port: int, dbname: str,
                 log_path: Path) -> dict[str, object]:
    running = bool((data / "PG_VERSION").exists() and is_ready(port))
    info: dict[str, object] = {
        "running": running,
        "data_dir": str(data),
        "port": port,
        "db_name": dbname,
    }
    if not running:
        info["message"] = "便携库未运行"
        return info

    info["connections"] = int(_psql_scalar(
        "SELECT count(*) FROM pg_stat_activity", dbname, port) or 0)
    info["db_size_bytes"] = int(_psql_scalar(
        "SELECT pg_database_size(current_database())", dbname, port) or 0)
    info["server_version"] = _psql_scalar("SHOW server_version", dbname, port)
    settings = {}
    for key in ("shared_buffers", "work_mem", "max_wal_size",
                "log_min_duration_statement"):
        try:
            settings[key] = _psql_scalar(f"SHOW {key}", dbname, port)
        except Exception:
            settings[key] = ""
    info["settings"] = settings
    info["slow_query_count"] = _slow_query_count(log_path)
    info["slow_log"] = str(log_path)
    return info


def _pin_stdout_utf8() -> None:
    """把 stdout 固定为 UTF-8。

    Windows 下重定向的 stdout 默认用控制台代码页（GBK），启动器按 UTF-8
    解码最后一行 JSON 就会看到乱码；这里在打印前先切到 UTF-8。
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8")
    except (OSError, ValueError):
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="简籍便携 PostgreSQL")
    parser.add_argument("action", choices=("init", "start", "stop", "status",
                                           "ensure", "tune", "backup", "verify",
                                           "drill", "diagnose"))
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--log", default="")
    parser.add_argument("--db-name", default=os.environ.get("JIANJI_DB_NAME",
                                                              DEFAULT_DB_NAME))
    parser.add_argument("--backup-dir", default="")
    parser.add_argument("--backup-file", default="")
    parser.add_argument("--temp-dir", default="")
    parser.add_argument("--retain", type=int, default=7)
    parser.add_argument("--slow-ms", default="")
    args = parser.parse_args(argv)

    data = resolve_data_dir(args.data_dir)
    log = Path(args.log).resolve() if args.log else data.parent / "postgresql.log"
    result: dict[str, object] = {"ok": False, "action": args.action,
                                 "data_dir": str(data), "port": args.port,
                                 "message": ""}
    try:
        if args.action == "init":
            result["message"] = init_cluster(data)
        elif args.action == "start":
            result["message"] = start_cluster(data, args.port, log)
        elif args.action == "stop":
            result["message"] = stop_cluster(data)
        elif args.action == "status":
            # OPS-05 把原来的 else 改成了 diagnose，status 一度落进 diagnose 分支：
            # 诊断要跑 psql（需口令，启动器探查「是否在跑」时并不带口令），
            # 在 Windows 上会卡在密码提示直到超时——表现为「服务已运行时点启动要等 30 秒」。
            result.update(status(data, args.port))
        elif args.action == "ensure":
            result["message"] = ensure(data, args.port, log)
        elif args.action == "tune":
            result["settings"] = apply_tuning(data, args.slow_ms or None)
            result["message"] = "tuned"
        elif args.action == "backup":
            backup_dir = (Path(args.backup_dir).resolve() if args.backup_dir
                          else data.parent / "backups")
            result.update(_do_backup(data, args.port, args.db_name, backup_dir,
                                     args.retain))
            result["message"] = "backup ok"
        elif args.action == "verify":
            if not args.backup_file:
                raise PortableDbError("verify 需要 --backup-file")
            result.update(_verify_archive(Path(args.backup_file).resolve()))
            result["message"] = "verify ok"
        elif args.action == "drill":
            if not args.backup_file:
                raise PortableDbError("drill 需要 --backup-file")
            temp_dir = (Path(args.temp_dir).resolve() if args.temp_dir
                        else Path(tempfile.gettempdir()) / "jianji-drill")
            result.update(_do_drill(Path(args.backup_file).resolve(), data,
                                     args.port, args.db_name, temp_dir))
        else:  # diagnose
            result.update(_do_diagnose(data, args.port, args.db_name, log))
            result["message"] = "diagnose ok"
        result["ok"] = True
    except Exception as exc:
        result["message"] = str(exc)
    _pin_stdout_utf8()
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
