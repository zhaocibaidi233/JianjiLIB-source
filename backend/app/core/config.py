# -*- coding: utf-8 -*-
"""统一配置：后端是服务端配置的**唯一权威来源**。

## 为什么要有这一层

过去环境变量散在 `db.py`（连接池/超时）、`services/auth.py`（SESSION_DAYS）、
`main.py`（ACCESS_TOKEN / 慢请求阈值 / 请求体上限）、`api/import_export.py`
（上传上限）里各读各的 `os.environ`：同名默认值多处硬编码、非法值处理口径不一，
前端又自己写了一份 `SESSION_DAYS = 30` 与超时常量——现场只要用环境变量改了
后端，前端那份就悄悄漂移（例如会话寿命改 7 天，前端仍按 30 天算到期预警）。

现在：

- 所有服务端配置由 `Settings`（pydantic-settings）统一声明、校验、给默认值；
- 环境变量统一前缀 `JIANJI_`（旧 `CATALOGING_*` 由 `core/env.py` 在包导入时别名）；
- 前端**不再硬编码**任何可由后端控制的业务参数，启动时从 `/api/auth/status`
  的 `config` 字段（或 `GET /api/config`）拿；
- `client_config()` 是**白名单**：只暴露非敏感项，绝不包含数据库口令、密钥、Token。

## 测试与热重载

`get_settings()` 带缓存；测试里改完环境变量后调用 `reload_settings()` 清缓存即可。
模块级常量（如 `services.auth.SESSION_DAYS`）仍保留作向后兼容，但运行时判定
一律走 getter。
"""
from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..version import __version__

log = logging.getLogger(__name__)

#: `to_client_config()` 的字段白名单（测试钉住：对外只暴露这些键）。
DEFAULT_CLIENT_CONFIG_KEYS = (
    "version",
    "session_days",
    "session_warn_before_days",
    "api_timeout_ms",
    "api_long_timeout_ms",
    "api_transfer_timeout_ms",
    "reader_api_timeout_ms",
    "pagination",
    "upload_limits_bytes",
    "json_body_limit_bytes",
    "backup_retain",
)

_DEFAULT_SESSION_DAYS = 30
_DEFAULT_POOL_SIZE = 5
_DEFAULT_MAX_OVERFLOW = 10
_DEFAULT_POOL_TIMEOUT = 30.0
_DEFAULT_SLOW_REQUEST_SECONDS = 1.0


def _to_int(value, default: int, *, minimum: int | None = None, maximum: int | None = None) -> int:
    """把环境变量字符串转成整数；非法值回退默认（并在日志里提示一次）。

    保持与旧实现一致的「配置写错不致命，但要有迹可循」口径。
    """
    if value is None or value == "":
        return default
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        log.warning("[config] 配置值 %r 不是整数，回退默认 %d", value, default)
        return default
    if minimum is not None and number < minimum:
        log.warning("[config] 配置值 %r 小于下限 %d，回退默认 %d", value, minimum, default)
        return default
    if maximum is not None and number > maximum:
        log.warning("[config] 配置值 %r 超过上限 %d，回退默认 %d", value, maximum, default)
        return default
    return number


def _to_float(value, default: float, *, minimum: float | None = None) -> float:
    if value is None or value == "":
        return default
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        log.warning("[config] 配置值 %r 不是数字，回退默认 %s", value, default)
        return default
    if minimum is not None and number < minimum:
        log.warning("[config] 配置值 %r 小于下限 %s，回退默认 %s", value, minimum, default)
        return default
    return number


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseSettings):
    """服务端配置（环境变量 `JIANJI_*`；大小写不敏感）。"""

    model_config = SettingsConfigDict(
        env_prefix="JIANJI_",
        case_sensitive=False,
        extra="ignore",
        # 允许直接以字段名构造（测试用 Settings(session_days=7)），不改变环境变量前缀行为
        validate_default=True,
    )

    # ---------- 基本 ----------
    app_name: str = "简籍（Jianji）"
    environment: str = "production"

    # ---------- 会话 / 登录 ----------
    session_days: int = _DEFAULT_SESSION_DAYS
    session_warn_before_days: int = 3

    # ---------- 访问控制 ----------
    access_token: str = ""
    access_token_role: str = ""
    cors_origins: str = ""
    allowed_cidrs: str = ""
    lan_mode: bool = False
    serve_static: bool = True

    # ---------- 数据库 ----------
    database_url: str = ""
    db_password: str = ""
    db_statement_timeout: str = "600s"
    db_lock_timeout: str = "30s"
    db_idle_timeout: str = "120s"
    db_pool_size: int = _DEFAULT_POOL_SIZE
    db_max_overflow: int = _DEFAULT_MAX_OVERFLOW
    db_pool_timeout: float = _DEFAULT_POOL_TIMEOUT

    # ---------- HTTP / 上传 ----------
    json_body_limit_bytes: int = 1024 * 1024
    upload_limit_iso_bytes: int = 256 * 1024 * 1024
    upload_limit_xlsx_bytes: int = 64 * 1024 * 1024
    upload_limit_readers_bytes: int = 10 * 1024 * 1024
    preview_cache_bytes: int = 256 * 1024 * 1024
    slow_request_seconds: float = _DEFAULT_SLOW_REQUEST_SECONDS

    # ---------- 前端客户端参数（非敏感，对前端下发） ----------
    api_timeout_ms: int = 60_000
    api_long_timeout_ms: int = 120_000
    api_transfer_timeout_ms: int = 180_000
    reader_api_timeout_ms: int = 30_000

    # ---------- 分页默认值 ----------
    records_page_size: int = 20
    records_max_page_size: int = 200
    list_page_size: int = 50
    list_max_page_size: int = 500

    # ---------- 备份 ----------
    backup_retain: int = 7

    # ---------- 其他 ----------
    yaz_client: str = ""
    api_url: str = ""
    api_token: str = ""
    mcp_timeout: int = 120

    # ------------------------------------------------------------------
    # 容错校验：旧实现对非法环境变量「回退默认并告警」，不因一个配置写错启动失败
    # ------------------------------------------------------------------
    @field_validator("session_days", mode="before")
    @classmethod
    def _v_session_days(cls, v):
        # 旧实现为 max(1, int(...))：越界值夹到 [1, 365]，非数字回退默认
        if v is None or v == "":
            return _DEFAULT_SESSION_DAYS
        try:
            return max(1, min(365, int(str(v).strip())))
        except (TypeError, ValueError):
            log.warning("[config] JIANJI_SESSION_DAYS=%r 不是整数，回退默认 %d", v, _DEFAULT_SESSION_DAYS)
            return _DEFAULT_SESSION_DAYS

    @field_validator("session_warn_before_days", mode="before")
    @classmethod
    def _v_warn_before(cls, v):
        if v is None or v == "":
            return 3
        try:
            return max(0, min(60, int(str(v).strip())))
        except (TypeError, ValueError):
            log.warning("[config] JIANJI_SESSION_WARN_BEFORE_DAYS=%r 不是整数，回退默认 3", v)
            return 3

    @field_validator("db_pool_size", mode="before")
    @classmethod
    def _v_pool_size(cls, v):
        return _to_int(v, _DEFAULT_POOL_SIZE, minimum=0)

    @field_validator("db_max_overflow", mode="before")
    @classmethod
    def _v_max_overflow(cls, v):
        return _to_int(v, _DEFAULT_MAX_OVERFLOW, minimum=0)

    @field_validator("db_pool_timeout", mode="before")
    @classmethod
    def _v_pool_timeout(cls, v):
        return _to_float(v, _DEFAULT_POOL_TIMEOUT, minimum=0.0)

    @field_validator("slow_request_seconds", mode="before")
    @classmethod
    def _v_slow_seconds(cls, v):
        return _to_float(v, _DEFAULT_SLOW_REQUEST_SECONDS, minimum=0.0)

    @field_validator("lan_mode", "serve_static", mode="before")
    @classmethod
    def _v_bools(cls, v):
        return _to_bool(v)

    @field_validator(
        "json_body_limit_bytes",
        "upload_limit_iso_bytes",
        "upload_limit_xlsx_bytes",
        "upload_limit_readers_bytes",
        "preview_cache_bytes",
        "api_timeout_ms",
        "api_long_timeout_ms",
        "api_transfer_timeout_ms",
        "reader_api_timeout_ms",
        "records_page_size",
        "records_max_page_size",
        "list_page_size",
        "list_max_page_size",
        "backup_retain",
        "mcp_timeout",
        mode="before",
    )
    @classmethod
    def _v_positive_ints(cls, v, info):
        defaults = {
            "json_body_limit_bytes": 1024 * 1024,
            "upload_limit_iso_bytes": 256 * 1024 * 1024,
            "upload_limit_xlsx_bytes": 64 * 1024 * 1024,
            "upload_limit_readers_bytes": 10 * 1024 * 1024,
            "preview_cache_bytes": 256 * 1024 * 1024,
            "api_timeout_ms": 60_000,
            "api_long_timeout_ms": 120_000,
            "api_transfer_timeout_ms": 180_000,
            "reader_api_timeout_ms": 30_000,
            "records_page_size": 20,
            "records_max_page_size": 200,
            "list_page_size": 50,
            "list_max_page_size": 500,
            "backup_retain": 7,
            "mcp_timeout": 120,
        }
        field = info.field_name if hasattr(info, "field_name") else ""
        # 这些都是页长/上限/保留份数/超时，0 无意义（会导致不分页或不限上限），下限取 1。
        return _to_int(v, defaults.get(field, 1), minimum=1)

    # ------------------------------------------------------------------
    # 派生属性
    # ------------------------------------------------------------------
    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in (self.cors_origins or "").split(",") if o.strip()]

    @property
    def serve_static_enabled(self) -> bool:
        """兼容旧的 JIANJI_SERVE_STATIC=0/false/no/off 语义（_to_bool 已覆盖）。"""
        return bool(self.serve_static)

    def to_client_config(self) -> dict:
        """可安全下发给前端的配置白名单（**不含任何密钥/口令/Token**）。"""
        return {
            "version": __version__,
            "session_days": self.session_days,
            "session_warn_before_days": self.session_warn_before_days,
            "api_timeout_ms": self.api_timeout_ms,
            "api_long_timeout_ms": self.api_long_timeout_ms,
            "api_transfer_timeout_ms": self.api_transfer_timeout_ms,
            "reader_api_timeout_ms": self.reader_api_timeout_ms,
            "pagination": {
                "records_default": self.records_page_size,
                "records_max": self.records_max_page_size,
                "list_default": self.list_page_size,
                "list_max": self.list_max_page_size,
            },
            "upload_limits_bytes": {
                "iso": self.upload_limit_iso_bytes,
                "xlsx": self.upload_limit_xlsx_bytes,
                "readers": self.upload_limit_readers_bytes,
            },
            "json_body_limit_bytes": self.json_body_limit_bytes,
            "backup_retain": self.backup_retain,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程级缓存的配置单例。"""
    return Settings()


def reload_settings() -> Settings:
    """清缓存并重读环境变量（测试 / 热更新用）。"""
    get_settings.cache_clear()
    return get_settings()


def client_config() -> dict:
    return get_settings().to_client_config()


# 兼容旧代码在模块级直接引用的常量（运行时判定请优先用 get_settings()）
SESSION_DAYS = get_settings().session_days

__all__ = [
    "DEFAULT_CLIENT_CONFIG_KEYS",
    "SESSION_DAYS",
    "Settings",
    "client_config",
    "get_settings",
    "reload_settings",
]