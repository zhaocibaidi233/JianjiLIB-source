# -*- coding: utf-8 -*-
"""BE-02 ① 路由声明完整性校验。

口径（与 `main.py::_check_route_declarations`、`core/route_meta.py` 一致）：

- 遍历 `app.routes` 展开全部已注册路由；
- `/api/**` 中非公开路径必须在 endpoint 上挂了模块声明（`@api(module=...)` 或
  `@api(public=True)`）；漏挂声明 = 新增路由忘了登记权限模块，启动自检之外再加一道
  CI 拦截；
- 再跑 `route_meta.check_declarations`：已声明路由与旧权限表逐条比对，不一致即失败。

公开路径取自 `main.PUBLIC_PATHS` / `main.PUBLIC_AUTH_PATHS`，不在测试里另写一份集合。
"""
from __future__ import annotations

from app.core.route_meta import declaration_of, iter_routes
from app.main import PUBLIC_AUTH_PATHS, PUBLIC_PATHS, create_app


def _all_routes():
    app = create_app()
    return list(iter_routes(app))


def test_non_public_routes_have_declaration():
    """非公开路由都必须带模块/公开声明。"""
    missing: list[str] = []
    for path, methods, endpoint in _all_routes():
        if not path.startswith("/api"):
            continue
        if path in PUBLIC_PATHS or path in PUBLIC_AUTH_PATHS:
            continue
        meta = declaration_of(endpoint)
        if meta is None:
            missing.append(f"{path} [{','.join(sorted(methods))}]")
    assert not missing, "以下路由缺少权限声明（@api(module=...) / @api(public=True)）：\n" + "\n".join(missing)


def test_declarations_match_legacy_permission_table():
    """声明与旧权限表逐条一致：模块归属、读写档位、公开口径都不能漂移。"""
    from app.core import route_meta

    app = create_app()
    route_meta.build_index(app)
    problems = route_meta.check_declarations(
        app, public_paths=PUBLIC_PATHS, public_auth_paths=PUBLIC_AUTH_PATHS)
    assert not problems, "路由声明与旧权限表不一致：\n" + "\n".join(problems)
