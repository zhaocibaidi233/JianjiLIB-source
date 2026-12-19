# PRD-04 门户自助借还 / 借阅证二维码 / PWA · 前端归档

> 范围：仅前端 `frontend/**` 与本档案；后端契约见 `docs/backend-portal-loan.md`。
> 校验命令：`npm run typecheck`、`npx vitest run`、`npm run build`。

## 1. 自助借还页

- 视图：`frontend/src/reader/SelfService.vue`（268 行，含样式）。
- 路由：`/reader/self-service`，读者门户侧栏与用户菜单入口同步登记。
- 接口（`readerPost`，读者门户令牌）：
  - `POST /portal/loans`，请求体 `{ barcode }`；返回 `{ loan }`。
  - `POST /portal/returns`，请求体 `{ barcode }`；返回 `{ loan, overdue }`。

### 交互与口径

- 条码输入框：手输 / 粘贴；回车默认借书。
- 操作记录按时间倒序展示本次会话内的借还结果：题名、条码、应还日期、状态。
- 借书成功：展示题名与应还日期；还书成功：展示归还结果；`overdue=true` 时
  明确提示「归还时已逾期」，可能产生罚款。
- 接口失败：错误信息写入记录区并提示；不改动其它会话记录。

## 2. 借阅证二维码

- 共享组件：`frontend/src/components/QrCode.vue`（基于 `qrcode-generator`，纯前端、无网络请求）。
- 展示位置：读者门户「我的账号」页（`Account.vue`）读者资料卡旁的二维码卡片。
- 编码内容：`JIANJI|<借书证号>|<读者 id>`，**只含非敏感标识**；组件不接触密码与会话令牌，
  二维码文本不写入任何请求体。
- 空标识不渲染二维码图形。

## 3. PWA（应用壳离线）

### 3.1 静态产物

- `frontend/public/manifest.webmanifest`：名称、短名、`start_url`、`standalone`、
  主题色 / 背景色、SVG 图标；`index.html` 补 `<link rel="manifest">` 与
  `<meta name="theme-color">`。
- `frontend/public/sw.js`：Service Worker。
  - 预缓存应用壳：`/`、`/index.html`、`/favicon.svg`、`/manifest.webmanifest`；
  - 导航请求：网络优先，离线回退缓存壳，保证首页 / 门户可离线打开；
  - 静态资源（`/assets/**`、图标、字体等）：缓存优先、后台回填；
  - **`/api/**` 一律不缓存**，离线时由页面提示；非 GET、跨源请求直接放行。
- 注册：`main.ts` 仅在 `import.meta.env.PROD` 且浏览器支持时注册 `/sw.js`；
  开发环境跳过（HMR 与 SW 缓存互相干扰）；注册失败静默降级，不阻断应用。
- 安装提示：`lib/pwa.ts` 的 `isStandalone()` 探测独立安装模式；账号页在非安装态
  提示「可添加到主屏幕 / 桌面，以应用外壳离线打开门户」，已安装则隐藏。

### 3.2 CSP 兼容性

后端 CSP（`main.py` 安全头）`default-src 'self'` 覆盖 `worker-src` / `manifest-src`，
同源 SW 与 manifest 均放行；本期未改动后端 CSP。`connect-src 'self'` 锁定 API 同源。

### 3.3 构建验证

`npm run build` 后 `dist/` 根目录包含 `sw.js`、`manifest.webmanifest`、`favicon.svg`；
后端单端口模式直接托管 `dist`，无需额外静态目录配置。

## 4. 测试

- `frontend/tests/portal-self-service.test.ts`（4 例）：借书成功展示题名 / 应还日期；
  还书逾期提示；借书失败错误写入记录区；空条码按钮禁用。
- `frontend/tests/qr-code.test.ts`（2 例）：非空文本生成 SVG 二维码；空文本不渲染。

校验结果（收尾时）：`typecheck` 通过；`npx vitest run` 44 文件 / 321 例通过；
`npm run build` 成功。

## 5. 遗留与后续建议

- 摄像头扫码：本期未接，条码框为手输 / 粘贴；后续可在页内接 `getUserMedia` + 解码，
  后端借还接口不变。
- SW 缓存版本号目前写在 `sw.js` 顶部（`jianji-shell-v1`）；发版需要清旧缓存时升版本号。
- 未接入 `beforeinstallprompt` 自定义安装按钮（各浏览器行为差异大）；当前为系统菜单
  添加到主屏幕 / 桌面的提示，后续可按目标端补自定义安装流。
- 二维码只编码证号 / id；如需馆员端扫码核对读者身份，扫码端解析同一段前缀即可。
