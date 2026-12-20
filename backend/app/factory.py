# -*- coding: utf-8 -*-
"""应用工厂：create_app() 与启动期检查 / 静态托管。

从 `app/main.py` 拆出（阶段 6）。中间件类与权限常量仍留在 `app/main.py`：
`tests/test_observability.py` 等用例直接 monkeypatch `app.main.SLOW_REQUEST_SECONDS`
与 `app.main.ACCESS_TOKEN`，经 `_runtime` 动态读取保证这些契约不变。
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import api_router
from .core.config import get_settings

# 与 main.py 共用 logger 名（日志格式、caplog 断言都按 "app.main" 过滤）
log = logging.getLogger("app.main")


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """FastAPI lifespan：启动时把上个进程遗留的后台任务判死（见 recover_interrupted_jobs）。"""
    _recover_interrupted_jobs()
    _check_db_role()
    _check_schema_head()
    _check_route_declarations(app)
    _drain_outbox_on_startup()
    yield


def _drain_outbox_on_startup() -> None:
    """启动时补投递上个进程遗留的 outbox 事件（最多 3 批，失败留给 worker）。

    数据库不可用不影响启动；outbox 表尚未迁移（旧库）也静默跳过。
    """
    from .db import SessionLocal
    from .services.oplog_outbox import process_outbox
    try:
        db = SessionLocal()
        try:
            total = 0
            for _ in range(3):
                result = process_outbox(db, batch_size=200)
                total += result["processed"]
                if result["processed"] < 200:
                    break
            if total:
                log.info("[startup] 已补投递 %d 条遗留操作日志事件", total)
        finally:
            db.close()
    except Exception as e:
        log.debug("[startup] 补投递操作日志事件跳过：%s", e)


def _check_route_declarations(app: FastAPI) -> None:
    """建索引 + 校验「路由声明」与旧权限表是否一致。

    ## 两步改造的收尾

    第一步只加声明、判定仍读旧表；第二步（本函数所在版本）**建索引供判定读取**，
    旧表退化为回退。两边必须一致，否则：

    - 声明比旧表宽 → 改造后静默放权（最危险，所以启动时逐条比对并报错）；
    - 声明比旧表窄 → 改造后原本能用的功能 403（好查，但也该提前发现）。

    ## 为什么现在报错但不阻断启动

    索引已经建好、判定已经切到声明，所以不一致**不会**让权限行为变得不可预测
    （判定只看声明，旧表只在索引没建时兜底）。这里记 ERROR 是让人尽快修掉那张
    旧表，而不是把服务停掉——现场停服比权限归属写错更糟。
    """
    from .core import route_meta

    route_meta.build_index(app)
    from . import main as _runtime
    problems = route_meta.check_declarations(
        app, public_paths=_runtime.PUBLIC_PATHS, public_auth_paths=_runtime.PUBLIC_AUTH_PATHS)
    if problems:
        for p in problems:
            log.error("[perm] 路由声明与旧权限表不一致：%s", p)
        log.error("[perm] 共 %d 处不一致。判定已改读声明，旧表仅作回退；"
                  "请修正声明或旧表，两者应当同口径。", len(problems))
    else:
        log.info("[perm] 路由声明与旧权限表一致（%d 条已声明）。",
                 len(route_meta._ROUTES))


def _check_schema_head() -> None:
    """启动时对比「库里的迁移版本」与「代码里的 head」，落后就打 WARNING。

    ## 为什么需要这条

    2026-10-26 真机踩到：代码升到 1.1.9（模型新增了 `loans.operator_renew`），
    但库还停在旧迁移上。应用照常启动、页面能开，**只有碰到那张表的接口 500**
    （工作台、馆藏、借还全挂），日志里是一句 `UndefinedColumn: 字段
    loans.operator_renew 不存在`。现场看到的是"系统坏了"，不是"少跑了一步升级"。

    ## 为什么只 WARNING 不阻断

    迁移本身要停机窗口（`CREATE INDEX CONCURRENTLY`、数据清洗），启动时自动跑会把
    「服务起不来」变成「服务起来一半」。这里只负责**把原因说到脸上**：日志里明确写
    「库结构落后，请执行 alembic upgrade head」，而不是让人去猜那句 UndefinedColumn。

    读不到版本（空库/连不上）时静默返回：那是 `init_db.py` 的场景，不该在这里报错。
    """
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from sqlalchemy import text as _text

        from .db import engine

        cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine.connect() as conn:
            row = conn.execute(_text("SELECT version_num FROM alembic_version")).first()
        current = row[0] if row else None
        if head and current != head:
            log.warning(
                "[schema] 数据库结构落后于代码：库里是 %s，代码要求 %s。"
                "受影响的功能会直接 500（典型：字段不存在）。"
                "请在停机窗口执行数据库升级命令后重启。",
                current or "（空）", head)
    except Exception as exc:       # 空库、无 alembic 目录、连接问题都走这里
        log.debug("[schema] 跳过迁移版本检查：%s", exc)


def _check_db_role() -> None:
    """启动时看一眼：当前是不是用 PostgreSQL **超级用户**连的库。

    为什么值得单独查一次：`init_db.py` 建库时用的是 postgres 账号，README 里的
    示例连接串也是它，于是现场十有八九一直拿超级用户跑应用。单机自用问题不大，
    一旦这台机器上有别的服务、或者口令泄露，攻击者拿到的是**整个数据库实例**
    （含其他库、能 `COPY ... FROM PROGRAM` 执行系统命令），而不是本库的几张表。

    只警告、不阻断：换账号要改连接串、迁所有权、调 `pg_hba`，现场做不了那么快；
    把它变成启动失败会让人直接放弃升级。日志里说清「该建什么角色」更有用。

    数据库连不上时静默跳过——那是另一条路径在管（`connection_hint`）。
    """
    from sqlalchemy import text

    from .db import SessionLocal

    try:
        db = SessionLocal()
        try:
            row = db.execute(text(
                "SELECT current_user, "
                "(SELECT rolsuper FROM pg_roles WHERE rolname = current_user)"
            )).first()
        finally:
            db.close()
    except Exception:
        return
    if not row:
        return
    user, is_super = row[0], bool(row[1])
    if is_super:
        log.warning("[db] 当前以 PostgreSQL 超级用户「%s」连接本库。建议为应用单独建角色："
                    "只授予本库的增删改查与建表权限，不给 SUPERUSER / CREATEDB —— "
                    "超级用户一旦泄露，攻击者拿到的是整个数据库实例，而不只是这个库。",
                    user)


def _recover_interrupted_jobs() -> None:
    """启动时把遗留的 running/pending 后台任务判死（执行体随上个进程没了）。

    数据库暂时不可用**不能**挡住应用启动 —— 打印一条日志即可，下次重启再试。
    """
    from .db import SessionLocal
    from .services.batch import recover_interrupted_jobs
    try:
        db = SessionLocal()
        try:
            n = recover_interrupted_jobs(db)
            if n:
                log.info("[startup] 已把 %d 个遗留后台任务标记为中断", n)
        finally:
            db.close()
    except Exception as e:
        from .db import connection_hint
        log.warning("[startup] 遗留后台任务状态恢复失败：%s", connection_hint(e))


def _mount_frontend(app: FastAPI) -> bool:
    """把前端构建产物 `frontend/dist` 挂到根路径，实现**单端口**生产部署。

    ## 为什么要有这条

    原来生产环境跑的是 `vite`（开发服务器）：它不压缩、常驻文件监听、把
    `/src/**` 源码原样暴露，而且它自己没有任何鉴权，却把请求原封不动转发给
    后端——安全边界实际落在了一个为热更新设计的进程上。构建产物 `dist` 一直
    在包里，只是没有启动路径在用。

    挂上之后：一个进程、一个端口，静态资源与 `/api` 同源，前端不再需要代理。

    ## 开关

    默认在 `frontend/dist` 存在时启用；`JIANJI_SERVE_STATIC=0` 可关掉
    （开发时想强制看 dev server 的产物时用）。dist 不存在就静默跳过——开发机
    上常常还没 build 过。

    ## 为什么要有 SPA 兜底

    `/admin/records/12` 这类前端路由在磁盘上没有对应文件，纯 StaticFiles 会
    404。前端是 history 模式路由，必须回落到 `index.html` 交给 vue-router。
    只对「找不到文件」兜底，`/api/**` 已在路由表前面匹配，不受影响。
    """
    from pathlib import Path

    from fastapi.staticfiles import StaticFiles
    from starlette.exceptions import HTTPException as StarletteHTTPException

    if not get_settings().serve_static_enabled:
        return False
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not dist.is_dir() or not (dist / "index.html").is_file():
        return False

    class _SPA(StaticFiles):
        async def get_response(self, path, scope):
            try:
                response = await super().get_response(path, scope)
            except StarletteHTTPException as exc:
                if exc.status_code == 404:
                    # /api/** 的 404 不能被兜底成 index.html：那会把「接口不存在」
                    # 变成 200 + 一坨 HTML，前端拿到的是解析失败而不是一个明确的
                    # 404，排查时看不出是路径写错了。
                    if (scope.get("path") or "").startswith("/api"):
                        raise
                    # 构建产物（/assets/*.js|css 等带扩展名的文件）找不到时必须
                    # 真 404，**不能**兜底成 index.html：
                    # 浏览器拿到 HTML 当 JS 解析 → 语法错误 → 整页白屏，
                    # 而控制台只报一句看不懂的 "Unexpected token '<'"。
                    # 2026-10-26 真机：升级后浏览器还引用旧 hash 的 chunk，
                    # 用户看到的就是「这一页崩了」。
                    if _looks_like_asset(scope.get("path") or ""):
                        raise
                    fallback = await super().get_response("index.html", scope)
                    # SPA 兜底返回的入口 HTML 同样要落 no-cache：不然升级后
                    # 浏览器仍拿旧入口、引用已不存在的旧 chunk。
                    _apply_cache_headers(fallback, scope.get("path") or "")
                    return fallback
                raise
            # 入口 HTML 必须每次回源校验：它里面引用的是带 hash 的 chunk 名，
            # 一旦被浏览器缓存住，新版本发布后仍会去要旧 chunk（上面那条会 404）。
            # 带 hash 的 /assets/* 相反，可以长缓存。
            _apply_cache_headers(response, scope.get("path") or "")
            return response

    # 挂在最后：路由表按顺序命中，/api/** 与 /docs 先匹配，其余才落到静态资源
    app.mount("/", _SPA(directory=str(dist), html=True), name="ui")
    return True


def _looks_like_asset(path: str) -> bool:
    """这个路径像不像构建产物（而不是前端路由）。

    判据是**最后一段带扩展名**：`/assets/index-abc.js`、`/favicon.ico` 是资源；
    `/admin/records/12`、`/admin/users` 是路由。前端路由不带扩展名。
    """
    last = path.rstrip("/").rsplit("/", 1)[-1]
    return "." in last and not last.startswith(".")


def _apply_cache_headers(response, path: str) -> None:
    """静态资源的缓存策略。

    - `index.html`（含 SPA 兜底返回的那份）：`no-cache` —— 每次回源校验，
      否则升级后浏览器仍加载旧入口、引用已不存在的旧 chunk。
    - `/assets/**`：内容寻址（文件名带 hash），可以 `immutable` 长缓存。
    """
    if path.endswith(".html") or path in ("", "/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return
    if path.lstrip("/").startswith("assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


def create_app() -> FastAPI:
    from . import main as _runtime
    from .core.deployment import lan_mode
    from .core.logging_filters import install_access_log_redaction
    from .version import __version__

    # 访问日志脱敏：`/api/circulation/reader?card_no=...` 这类 URL 不该把借书证号
    # 写进 launcher.log（日志会被界面展示、被排障打包外发）。见 core/logging_filters。
    install_access_log_redaction()

    # 接口文档页在**对外监听**时直接关掉：`/openapi.json` 会把 186 条路径（226 个操作）与
    # 全部参数结构摊开，对校内使用者没有任何价值，对攻击者是一份地图。
    # 单机形态保留（开发与排障要用）。
    _docs = not lan_mode()
    app = FastAPI(title="简籍（Jianji）API", version=__version__,
                  description="CNMARC 编目 / 套录 / ISO·Excel 交换 / AI 辅助",
                  docs_url="/docs" if _docs else None,
                  redoc_url="/redoc" if _docs else None,
                  openapi_url="/openapi.json" if _docs else None,
                  lifespan=_lifespan)

    # CORS：默认仅本机；显式配置时按配置放行
    allow_origins = get_settings().cors_origin_list
    if allow_origins:
        allow_origin_regex = None
    else:
        allow_origins = []
        allow_origin_regex = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"

    app.add_middleware(CORSMiddleware, allow_origins=allow_origins,
                       allow_origin_regex=allow_origin_regex,
                       allow_methods=["*"], allow_headers=["*"])

    app.include_router(api_router)

    # ⚠️ `add_middleware` 是**后加的先执行**（Starlette 反向包装）：
    # 这里的顺序是 CORS → AccessToken → Auth，即 Auth 最先看到请求。
    # 于是「未登录」的 401 / 「无权限」的 403 都在 CORS 之前产生，响应里不带
    # CORS 头——前端走 Vite 代理（同源）不受影响；直连 8000 的跨域调用会看到
    # 浏览器的 CORS 报错而不是「请先登录」。若将来要支持跨域直连，把 CORS 挪到
    # 最后 add 即可（本文件与 backend/tests/test_auth.py 都按现顺序断言）。
    if _runtime.ACCESS_TOKEN:
        app.add_middleware(_runtime.AccessTokenMiddleware, token=_runtime.ACCESS_TOKEN)

    app.add_middleware(_runtime.AuthMiddleware)

    # 请求体上限排在 Auth 之后 add → 跑在 Auth **里面**，但仍在路由之前：
    # 先过身份（401/403 立刻回，不读 body），再过大小。放在安全响应头之前 add，
    # 于是 413 也会带上 nosniff / anti-framing。
    app.add_middleware(_runtime.BodyLimitMiddleware)

    # 慢请求 / 异常留痕：包在 Auth 之外，能拿到最终状态码；安全响应头仍是最外层。
    app.add_middleware(_runtime.ObservabilityMiddleware)

    # 最后 add 的跑在**最外层**（Starlette 反向包装），所以安全响应头能覆盖
    # 到 401/403 与静态资源——那些响应恰恰也需要 nosniff 与 anti-framing。
    app.add_middleware(_runtime.SecurityHeadersMiddleware)

    # 启动横幅：版本 + 部署形态。学校现场排查时，launcher.log 里这两行就能回答
    # 「装的是哪一版」「这次是单机还是局域网」——以前两个问题都得去翻配置文件。
    from .core.deployment import describe as _describe_deployment
    _dep = _describe_deployment()
    log.info("简籍（Jianji）后端 %s 启动中：绑定 %s（%s）%s",
             __version__, _dep["bind_host"],
             "局域网模式" if _dep["lan_mode"] else "仅本机",
             "；已启用共享密钥鉴权" if _runtime.ACCESS_TOKEN else "")
    if _dep["lan_mode"]:
        log.warning("[lan] 局域网模式下同网段设备均可访问；"
                    "管理员账号建好之前，除探活与状态外的接口会被拒绝。")

    if _runtime.ACCESS_TOKEN:
        if _runtime.ACCESS_TOKEN_ROLE:
            log.info("[token] 共享密钥已绑定角色「%s」：按该角色的模块权限判定，"
                     "每条请求记审计。", _runtime.ACCESS_TOKEN_ROLE)
        else:
            log.warning("[token] 共享密钥**未绑定角色**：它将跳过全部模块权限校验"
                        "（一把钥匙读写全站）。建议改用「接口凭据」(agent token)，"
                        "或联系管理员配置接口凭据角色。"
                        "无论哪种，共享密钥的每条请求都已记入审计。")

    from fastapi.responses import JSONResponse as _JSONResponse
    from fastapi.requests import Request as _Request
    from fastapi.exceptions import RequestValidationError as _RVE
    from starlette.exceptions import HTTPException as _HTTPExc

    @app.exception_handler(Exception)
    async def _unhandled_exception(request: _Request, exc: Exception):
        """统一未捕获异常出口：对外只返回可理解的中文提示，技术细节留日志。"""
        rid = getattr(request.state, "request_id", "") or (request.headers.get("x-request-id") or "")
        log.error("[error] 未处理异常 rid=%s %s %s：%s", rid, request.method,
                  request.url.path, exc, exc_info=True)
        return _JSONResponse(
            {"detail": "服务器内部错误，请稍后重试", "request_id": rid or None},
            status_code=500,
            headers={"X-Request-Id": rid} if rid else None,
        )

    @app.exception_handler(_RVE)
    async def _validation_exception(request: _Request, exc: _RVE):
        """参数校验错误：保持 FastAPI 的 detail 数组结构（前端已按 loc/msg 解析）。"""
        from fastapi.encoders import jsonable_encoder
        return _JSONResponse(status_code=422, content={"detail": jsonable_encoder(exc.errors())})

    @app.exception_handler(_HTTPExc)
    async def _http_exception(request: _Request, exc: _HTTPExc):
        """HTTP 业务异常：保持 {"detail": ...} 响应结构，兼容现有前端。"""
        return _JSONResponse(status_code=exc.status_code, content={"detail": exc.detail},
                             headers=getattr(exc, "headers", None))

    if _mount_frontend(app):
        log.info("[ui] 已托管 frontend/dist（单端口模式：直接访问本服务端口即可）")

    return app


