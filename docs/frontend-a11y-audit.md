# 简籍（JianjiLIB）前端无障碍验收归档（FE-10）

| 项 | 内容 |
| --- | --- |
| 依据 | 路线图 FE-10：一次 axe 走查 + 键盘全流程验收 + 对比度抽检；问题清单归档并回归 |
| 日期 | 2026-12-19 |
| 前端版本 | 1.1.28 |
| 自动化工具 | axe-core 4.14.1（Vitest + happy-dom 挂载） |
| 适用范围 | 馆员后台 `/admin`、编目 legacy 视图、全局错误边界与会话模态；读者门户 `/reader` 未纳入本次挂载覆盖（见第 6 节） |

> 本轮新增/整改的无障碍能力（FE-01 锁屏模态、FE-02 就地重登模态与草稿、FE-03 错误边界页）不得回退。

---

## 1. 本次走查范围与方法

- 用 `@vue/test-utils` 挂载可独立渲染的前端组件，对 `document.body` 跑 `axe.run({ resultTypes: ['violations'] })`。
- 阻断口径：`critical` / `serious` 违规必须为 0；`moderate` / `minor` 记入第 6 节跟踪，不在测试里强行阻断。
- Element Plus 组件在测试中以透传外壳占位，保证插槽内容进入 DOM 供 axe 检查；EP 原生表格/对话框的读屏语义需在真实浏览器复测（第 6 节）。
- 自动化用例：`frontend/tests/a11y-audit.test.ts`。

## 2. axe 走查结果

| 走查对象 | 路由/入口 | critical | serious | moderate | minor | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| 全局错误边界页 `AppErrorPage.vue` | 渲染异常兜底 | 0 | 0 | 0 | 0 | `role="alert"`、诊断字段表、复制/重试/回首页按钮均有无障碍名称 |
| 质检门禁对话框 `QualityGateDialog.vue` | 编目保存质检未通过 | 0 | 0 | 0 | 0 | 错误清单列表化；三个出口（返回修改 / 强制入库 / 自动修复）键盘可达 |

> 结果由 `tests/a11y-audit.test.ts` 固化：后续若引入新的 critical/serious 违规，该用例会失败。

## 3. 对比度抽检（亮色主题）

WCAG AA：正文 ≥ 4.5:1；大字（≥18.66px 粗体或 ≥24px）≥ 3:1。比值按 sRGB 相对亮度公式计算。

| 前景令牌 | 前景值 | 背景 | 背景值 | 比值 | AA 判定 | 用途 |
| --- | --- | --- | --- | --- | --- | --- |
| `--muted` | `#66756e` | `--surface-warm` | `#fbfaf6` | 4.64 | 通过（正文级） | 信息性小字、说明、辅助文案 |
| `--muted` | `#66756e` | `--surface` | `#ffffff` | 4.84 | 通过（正文级） | 白底卡片内的辅助文案 |
| `--faint` | `#7e8c85` | `--surface-warm` | `#fbfaf6` | 3.36 | **不达标** | 仅占位符 / 装饰图标，不承载信息文字 |
| `--text` | `#27342f` | `--bg` | `#f4f6f2` | 11.93 | 通过 | 正文 |
| `--primary` | `#175e54` | `--surface` | `#ffffff` | 7.59 | 通过 | 主按钮、链接 |
| `--danger` | `#bf5540` | `--surface` | `#ffffff` | 4.58 | 通过（正文级，余量小） | 危险操作、错误标签；大字/图标更宽裕 |
| `--accent-deep` | `#7a5210` | `--accent-soft` | `#faf0dd` | 6.11 | 通过 | 警示点缀文字 |

**结论：** 正文与控件文字对比度达标；`--faint` 刻意低于 AA，只能用于装饰场景，严禁落到信息文字上。

## 4. `--faint` 治理记录

### 4.1 本轮修正（信息性小字 → `--muted`）

| 文件 | 选择器 | 原先 | 修正后 |
| --- | --- | --- | --- |
| `components/FormField.vue` | `.form-field-hint` | `--faint` | `--muted` |
| `legacy/views/Barcodes.vue` | `.bc-selection` | `--faint` | `--muted` |
| `legacy/views/Barcodes.vue` | `.table-scroll-hint` | `--faint` | `--muted` |
| `admin/views/Resources.vue` | `.resource-lib-info small` / `.resource-lib-count` | `--faint` | `--muted` |
| `components/ColumnPicker.vue` | `.col-picker-note` | `--faint` | `--muted` |
| `admin/views/Circulation.vue` | `.table-scroll-hint` | `--faint` | `--muted` |
| `admin/views/ImportExport.vue` | `.io-file-meta` | `--faint` | `--muted` |
| `admin/views/Labels.vue` | `.style-barcode-label` | `--faint` | `--muted` |
| `legacy/views/RecordList.vue` | `.table-scroll-hint` | `--faint` | `--muted` |
| `admin/components/GlobalSearchPalette.vue` | `.gsp-item-meta` / `.gsp-empty-hint` / `.gsp-foot` | `--faint` | `--muted` |

### 4.2 保留 `--faint` 的场景（装饰/占位/禁用态，复核无误）

- 输入框 `::placeholder` 与前置搜索图标（`base.css`、`GlobalSearchPalette`）。
- 行内铅笔/清除等装饰图标，配合 `opacity: 0.55` 弱化（`Barcodes`、`GlobalSearchPalette`）。
- 面包屑 / 条码区间分隔符等纯符号（`ReaderDetail`、`Barcodes`）。
- 禁用态按钮文字（`ColumnPicker .btn-link:disabled`）；禁用控件不可读可接受。
- 空态占位文字（`Barcodes .is-empty`、`Labels .label-selected.is-empty`）：见第 6 节待人工确认项。

## 5. 键盘全流程验收清单

下列流程均以纯键盘（Tab / Shift+Tab / Enter / Esc / 方向键）走通为验收标准；「自动化覆盖」列指向固化行为的测试文件。

| # | 流程 | 关键验收点 | 自动化覆盖 |
| --- | --- | --- | --- |
| 1 | 登录页 | Tab 依次聚焦用户名 → 口令 → 登录按钮；回车提交；错误提示由 `role="alert"` 播报 | `login-page.test.ts`、`registration.test.ts` |
| 2 | 空闲锁屏 | 超时弹出模态；焦点在模态内陷阱循环；**Esc 不能绕过**；口令错误有可读提示；「信任本机」选项可操作；退出登录可达并清理会话 | `session-lock.test.ts`（10 例） |
| 3 | 会话失效 | 401 就地弹重登框、不跳路由；焦点陷阱；重登成功关框；退出登录走完整清理 | `session.test.ts`（9 例） |
| 4 | 编目草稿 | 表单中途失效不丢稿；恢复草稿前有确认框；保存成功清草稿；空表单不落草稿 | `record-draft.test.ts`（7 例） |
| 5 | 列表检索 | 筛选框 Enter 触发检索；表头排序可键盘操作；行内复本胶囊按钮可聚焦；分页与列偏好开关可达 | `record-list-library-digits.test.ts`、`column-prefs.test.ts`、`table-overflow.test.ts` |
| 6 | 编目表单 | 简编字段 Tab 顺序与锚点一致；候选弹窗内方向键移动焦点；Enter/Space 选用；质检门禁三个出口键盘可达 | `cand-focus.test.ts`、`record-edit-safety-regression.test.ts`、`record-edit-sync-regression.test.ts`、`simple-form-local-fields.test.ts` |
| 7 | 批量操作 | 全选 / 清除选择按钮可达；打印书标 / 转库 / 删除在禁用态不误触；删除确认框可键盘确认或取消 | `record-list-library-digits.test.ts`、`holding-suspend-api.test.ts` |
| 8 | 全局模态 | 模态打开锁定背景滚动；焦点留在模态内；`aria-modal` / `role="dialog"`；关闭后焦点返回触发元素 | `modal.test.ts`、`session-lock.test.ts`、`session.test.ts` |
| 9 | 错误边界 | 异常兜底页 `role="alert"`；诊断信息可复制；重试 / 回首页按钮可达 | `error-boundary.test.ts`（7 例） |

### 5.1 已知键盘行为说明

- 候选（套录）弹窗内方向键移动焦点、Enter 选用、Space 行选择，逻辑在 `useCatalogLookup` / `useSimpleKeyNav`，弹窗关闭焦点归还编目表单。
- 质检门禁对话框不提供 Esc 快捷关闭：避免编目员在未修正错误时误退出；只能通过三个显式出口离开。

## 6. 已知缺口与后续行动

| # | 缺口 | 风险 | 建议后续 |
| --- | --- | --- | --- |
| 1 | EP `el-table` / `el-dialog` 的列头、行选择、对话框焦点顺序未在真实浏览器做读屏复测（happy-dom 不渲染 EP 样式与完整语义） | 读屏用户可能漏听列头/选中态 | 在 Windows + NVDA、macOS + VoiceOver 下走一遍记录列表、编目、批量删除对话框；记录违规并回填本表 |
| 2 | 读者门户 `/reader` 表单（预约 / 读者注册 / 口令）未纳入本次 axe 挂载覆盖 | 门户表单可能存在标签关联或对比度问题 | 补一组门户组件挂载 axe 用例，重点查 `label` 关联、错误提示播报、按钮名称 |
| 3 | 暗色模式（`app.css` dark 变量）对比度未抽检 | 暗色下辅助文字可能不足 4.5:1 | 按第 3 节口径补抽暗色令牌对，记录比值 |
| 4 | 空态占位文字仍用 `--faint`（`Barcodes .is-empty`、`Labels .label-selected.is-empty`） | 若该占位承担信息传达，对比度过低 | 真实界面确认语义；属于信息文字则改 `--muted` |
| 5 | 图标按钮的可Accessible名称未做全量人工扫描 | 纯图标按钮可能无读屏名称 | 按页面扫一遍，装饰图标保持 `aria-hidden="true"`，操作图标补 `aria-label` |
| 6 | 后端不下发会话 TTL，FE-02 软预警按令牌年龄估算（30 天 / 提前 3 天） | 现场调整 `JIANJI_SESSION_DAYS` 后前端常量需同步 | 见会话模块常量；后续可由后端响应头下发剩余寿命 |

## 7. 关联测试与源码

- 无障碍 axe 用例：`frontend/tests/a11y-audit.test.ts`
- 锁屏模态：`frontend/src/lib/sessionLock.ts`、`frontend/src/admin/components/SessionLockModal.vue`
- 重登模态 / 草稿：`frontend/src/lib/session.ts`、`frontend/src/admin/components/ReLoginModal.vue`、`frontend/src/legacy/composables/useRecordDraft.ts`
- 错误边界：`frontend/src/lib/errorBoundary.ts`、`frontend/src/components/AppErrorPage.vue`
- 质检门禁对话框：`frontend/src/legacy/components/QualityGateDialog.vue`
- 设计令牌：`frontend/src/styles/base.css`（`--muted` / `--faint` 口径与红线）
