# 安全体系优化报告（阶段 3）

- 仓库：`JianjiLIB-source`，分支 `optimization/2026-12`
- 范围：认证 / 权限 / 接口 / 敏感数据四条线（执行方案 §4.1–§4.4）
- 关联提交：阶段 3 提交（上传预检、安全回归测试）与阶段 4 提交 `2170b20`（登录审计、安全响应头）

## 1. 结论摘要

| 项目 | 结论 |
|------|------|
| 认证存储 | **保留 `Authorization: Bearer` + localStorage**，不改 HttpOnly Cookie（理由见 §2.1） |
| 登录防爆破 | 已有按账号限速（15 分钟 5 次，`throttle.LOGIN_BY_USER`），超限返回 429 |
| 会话撤销 | 会话落库 `user_sessions`；退出、改密、停用账号立即失效；令牌仅存 SHA-256 哈希 |
| 权限模型 | 显式 API→模块映射；未登记路径登录开启时默认拒绝；管理员通配；只读/写档位回归测试覆盖 |
| 安全响应头 | CSP、X-Frame-Options、nosniff、Referrer-Policy、Permissions-Policy、COOP 等全套下发；HSTS 仅 HTTPS |
| 上传校验 | `.xlsx` 校验 ZIP 结构、必需成员与解压总量上限（≤256MB），空文件 / 错误扩展 / 伪造文件均 400 |
| 请求体上限 | JSON 请求体超过 `JIANJI_JSON_BODY_LIMIT_BYTES`（默认 1MB）返回 413 |
| 敏感信息 | 用户接口永不返回 `password_hash`；登录审计不记录口令；访问日志过滤敏感字段 |
| 回归测试 | `tests/test_auth.py`(14) + `tests/test_capabilities.py`(30) + `tests/test_security.py`(9) 共 53 条全部通过 |

## 2. 认证安全（§4.1）

### 2.1 为什么保留 Bearer Token 而不是改 HttpOnly Cookie

评估结论：**本期保留 Bearer Token**，把精力放在缩小泄露影响面与强化 XSS 防护上。理由：

1. 本系统是**单机 / 局域网自托管**（Windows 便携版 + 内网服务器），大量部署没有 HTTPS 证书。
   Cookie 方案若要求 `Secure`，HTTP 局域网部署将直接无法登录；若不设 `Secure`，Cookie 与 Bearer
   在明文链路上的暴露面相同。Bearer 还避免了「仅在 HTTPS 启用 Secure」需要在每个部署上判定协议的问题。
2. Cookie 方案必须引入 CSRF Token 体系，登录、续期、退出、共享密钥脚本（Agent / MCP 客户端）
   全部要改；而 Agent 客户端本来就是非浏览器场景，仍然需要 Bearer。
3. 现有前端已通过 CSP `script-src 'self'`、无 `unsafe-inline` 的脚本策略、Vue 默认文本转义
   与后端响应统一 JSON 降低 XSS 注入面；同时令牌有**服务端可撤销的会话记录**与**有效期**，
   泄露后的影响范围可控。

已落实的补偿控制：

- 令牌仅在登录 / 改密 / 续期响应中出现一次，服务端只保存 `sha256(token)`；
- 会话带 `expires_at`，过期行懒清理；**退出登录立即删除会话行**；管理员停用账号 / 删除用户 /
  改密后旧会话全部失效（`test_auth.py` 覆盖）；
- 登录失败文案统一（不区分用户名不存在 / 密码错误），按账号 15 分钟 5 次限速；
- 登录行为落库 `login_audit_logs`（成功 / 失败、原因、来源 IP、User-Agent），不记录口令；
- 前端遇到 401 不清表单、不整页跳转，就地弹出重登录框（`lib/session.ts`）。

> 若后续部署统一启用 HTTPS 并有明确 CSRF 预算，可把「浏览器端换 HttpOnly + SameSite=Lax +
> 双提交 CSRF」列为独立事项重新评估；本期不改，避免只换存储方式而破坏现有兼容性。

### 2.2 会话与令牌实现要点

| 控制点 | 实现位置 | 说明 |
|--------|----------|------|
| 令牌生成 | `app/services/auth.py::new_token` | `secrets.token_urlsafe`，明文只返回一次 |
| 存储 | `user_sessions.token_hash`（主键） | SHA-256 摘要，库泄露不能直接冒用 |
| 有效期 | `expires_at`（`JIANJI_SESSION_DAYS` 可配） | 过期即拒；`last_seen_at` 记录活跃 |
| 撤销 | `/api/auth/logout`、改密、用户停用/删除 | 直接删除对应会话行 |
| 并发登录 | 同一账号可多设备会话 | 每会话独立令牌与过期时间；改密全部撤销 |
| 共享密钥 | `X-Access-Token` + 可选 `JIANJI_ACCESS_TOKEN_ROLE` | 仅脚本/Agent 使用；绑定角色收口并逐条审计 |
| 登录限速 | `app/core/throttle.py` | 按账号 15 分钟 5 次，返回 429 带重试提示 |

## 3. 权限系统审查（§4.2）

- 路由统一经 `@api(module=..., capability=..., public=...)` 声明模块与能力；`route_meta.iter_routes`
  遍历全部 `/api/**` 路由，`test_every_api_route_maps_to_a_module` 断言**不存在未映射模块的路由**。
- `AuthMiddleware` 的顺序：公开路径 → 维护放行（仅回环 + 启动器令牌）→ 局域网守卫 → 门户独立鉴权 →
  共享密钥 → 会话 / Agent 令牌 → 模块档位判定；**未登记路径在登录开启时默认拒绝（403）**，
  而非落到 404 或放行（`test_auth.py::test_unregistered_api_is_denied_when_auth_enabled`）。
- 管理员通配 `*` 仅对 `is_admin` 或持有 `*: write` 的角色生效；普通角色权限取并集；只读档位
  不能通过直接请求写接口越权（`test_auth.py` 的只读 / 写角色矩阵）。
- 多租户维度（`library_id`）在路由查询层过滤；跨图书库访问由各资源接口的 `library_id` 作用域约束，
  共享同一模块权限，不额外放宽。
- 审计类接口 `/api/operation-audit`、`/api/login-audit`、`/api/oplog-outbox/*` 归 `users` 模块，
  且要求 `capability="admin.audit"` + `require_admin` 双重限制。
- 能力表 `app/core/capabilities.py` 与 `perm.MODULE_KEYS` 的覆盖、闭包、read⊆write 关系由
  `test_capabilities.py` 守护（新增模块漏登记会直接失败）。
- 前端权限仅作展示层（隐藏按钮 / 置灰），最终拒绝始终在后端；阶段 7 为 `ClassLoans` 补齐了
  `can('circulation','write')` 门控。

### 已修复的前端权限缺口

| 位置 | 问题 | 修复 |
|------|------|------|
| `admin/views/ClassLoans.vue` | 新建单据、单册归还按钮只读角色也可见 | 引入 `canWrite` 门控（按钮隐藏 + 函数入口守卫） |
| `admin/views/Circulation.vue` | 只展示欢迎面板，未按规则前置拦截逾期/未缴 | 按 `block_on_overdue` 与 `fines.block_on_unpaid` 前置拦截并提示 |

## 4. 接口安全（§4.3）

### 4.1 响应头（`SecurityHeadersMiddleware` + `ObservabilityMiddleware`）

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Content-Security-Policy`：含 `script-src 'self'`、`frame-ancestors 'none'`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`
- `Cross-Origin-Opener-Policy: same-origin`
- `X-Permitted-Cross-Domain-Policies: none`
- `X-Request-Id`：回显调用方传入的请求 ID，否则服务端生成
- `/api/**` 响应统一 `Cache-Control: no-store`（含读者个人信息与令牌）
- HSTS 仅在直连 HTTPS 或反代声明 `X-Forwarded-Proto: https` 时下发，避免局域网纯 HTTP 被强制升级

### 4.2 请求体与上传

- `BodyLimitMiddleware`：JSON 请求体超过上限（默认 1MB，可配）返回 413，错误文案不泄露内部细节。
- 上传预检 `app/io/excel.py::validate_xlsx_bytes`：
  - 空文件（0 字节）→ 400；
  - 扩展名必须为 `.xlsx`（临时文件落盘前同样校验）；
  - ZIP 文件头 `PK`、必须包含 `[Content_Types].xml` 与 `xl/` 目录；
  - 解压后总大小上限 256MB，防 zip 炸弹；
  - 覆盖读者导入、馆藏 / 书目导入、书标不上架文件、套录文件等入口。
- ISO 预览 / 导入空文件返回 400（含明确中文提示）。

### 4.3 其他

- SQL 注入：全部查询经 SQLAlchemy ORM / 参数化绑定，无字符串拼接 SQL 输入；排序字段走白名单。
- XSS：API 仅输出 JSON；Vue 模板默认转义；CSP 禁止内联脚本；无 `v-html` 渲染用户输入。
- 路径穿越：静态资源挂载使用 FastAPI StaticFiles 根目录限定；上传文件仅存临时目录并由服务端命名。
- 错误信息：全局异常处理把未捕获异常收口为统一 500 文案，技术细节只进日志；详见阶段 6。
- CORS：默认仅允许回环来源（`http://localhost:*` / `http://127.0.0.1:*`），可由
  `JIANJI_CORS_ORIGINS` 显式扩展；跨域来源不会收到 `Access-Control-Allow-Origin`。
- 来源白名单：`JIANJI_ALLOWED_CIDRS` 未配置时全放行；配置后非白名单来源在身份解析前 403。

## 5. 敏感数据保护（§4.4）

| 数据 | 措施 |
|------|------|
| 密码 | 标准库 `hashlib.scrypt` 哈希（`scrypt$n$r$p$salt$dk`，`password_hash`），接口响应从不包含该字段（`test_password_hash_is_never_exposed_via_user_listing`） |
| 数据库连接串 | 仅从 `JIANJI_DATABASE_URL` / 配置文件读取，不出现在 `/api/config` 等客户端配置中 |
| Token | 服务端只存哈希；日志与审计只记令牌 ID / 用户名 |
| 个人信息 | 读者查询按权限模块控制；匿名化接口保留；导出走权限与审计 |
| 操作日志 | 不记录请求体中的密码与令牌；访问日志过滤器脱敏 `password/token/authorization` |
| 备份 | 备份文件与 manifest 记录 SHA-256；恢复校验详见 `DATABASE_REPORT.md` |

## 6. 验收测试与命令

```bash
cd backend
export JIANJI_DATABASE_URL="postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/jianji"
pytest -q tests/test_auth.py tests/test_capabilities.py tests/test_security.py
```

最近一次运行：**53 passed**（`test_auth.py` 14、`test_capabilities.py` 30、`test_security.py` 9）。
测试覆盖：

1. 路由→模块登记完整性、未登记路径默认拒绝；
2. 匿名 401、公开路径放行、登录/退出、令牌过期/停用失效、改密撤销其他会话；
3. 只读 / 写角色矩阵、管理员通配、共享密钥绑定角色；
4. 登录审计不记录口令、限速 429；
5. 安全响应头、`no-store` 与 `X-Request-Id`、HSTS 仅 HTTPS、CORS 仅回环；
6. 1.1MB JSON 413、伪造 / 空 / 错误扩展 xlsx 400、合法 xlsx 导入成功、空 ISO 400、用户列表不含密码哈希。

## 7. 未执行 / 残留事项（如实说明）

- 未在真实 HTTPS 反向代理（nginx / Caddy）下端到端验证 HSTS 与证书链，仅通过 `X-Forwarded-Proto`
  单测验证响应头逻辑；
- 未做渗透测试 / 自动化 DAST 扫描；
- Bearer Token 仍保存在 localStorage（决策见 §2.1），XSS 残余风险由 CSP 与前端转义缓解；
- 历史数据中若存在旧会话行，未做一次性清理（过期行在使用时懒删除）。