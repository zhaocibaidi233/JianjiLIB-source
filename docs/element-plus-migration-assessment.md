# Element Plus 迁移边界评估（RecordEdit / Barcodes / Labels）

| 项 | 内容 |
| --- | --- |
| 日期 | 2026-12-19 |
| 评估范围 | `frontend/src/legacy/views/RecordEdit.vue`、`frontend/src/legacy/views/Barcodes.vue`、`frontend/src/admin/views/Labels.vue` |
| 前端栈 | Vue 3 + TypeScript + Vite + vitest（happy-dom） |
| 基线提交 | 9add3e6（上一轮已处理 Barcodes.vue、RecordList.vue，本轮不改） |
| 验证命令 | `cd frontend && npx vue-tsc --noEmit -p tsconfig.json`；`npx vitest run`（全量） |
| 一句话结论 | **本轮只完成图标收口（AppIcon）与 ISBN 软预检；Element Plus 组件本体、程序式消息/弹窗、依赖与令牌均未迁移，边界见第 9 节。** |

> 红线（RecordEdit.vue 任何后续改动必须零回退）：编目简编表单 1080P 一屏布局（样式/间距/分组/沉底字段顺序）、`useSimpleKeyNav` 键盘导航（Enter/方向键/跳格链）、`useQualityGate` 质检守卫与拦截、未保存离开守卫、905/分辑字段/著者号/四角号、同码子字段合并展示、套录 lookup/ISBN 预填/条码预览与序号。

---

## 1. 评估方法与现状接入点

- 组件盘点方式：统计模板中 `<el-*>` 标签的出现次数；程序式调用按 `ElMessage.*` / `ElMessageBox.*` 计数；指令按 `v-loading` 计数。
- 依赖（`frontend/package.json`）：
  - `element-plus@2.14.7`（组件库 + 暗色变量 + message/message-box 样式）
  - `@element-plus/icons-vue@2.3.1`（ElPlus 图标包，本轮已在三个目标文件中清零）
- 自动引入：`vite.config.ts` 使用 `unplugin-vue-components` + `ElementPlusResolver()`，按模板真实出现的组件/指令按需引入；未在 main.ts 全量注册。
- 程序式样式：`main.ts` 显式引入 `element-plus/es/components/message/style/css`、`message-box/style/css` 与 `theme-chalk/dark/css-vars.css`。
- 自有设计体系令牌来源：`styles/base.css`（颜色/间距/控件高度/字号/圆角/阴影）、`styles/app.css`（骨架屏、暗色覆盖）、`styles/admin.css`（响应式断点）。

## 2. 组件使用清单（现状盘点）

### 2.1 RecordEdit.vue（编目录入页）

| 类别 | 组件 / 指令 | 数量 | 用途与备注 |
| --- | --- | --- | --- |
| 表单容器 | `el-form` | 2 | 简编表单（`simple-form`）+ 侧栏录入面板；标签宽 86px / 70px，`size="default"` |
| 表单项 | `el-form-item` | 13 | 标签、必填红星（`.req-star`）、行内布局；内容含自定义插槽与浮层提示 |
| 输入框 | `el-input` | 14 | 纯文本 / `textarea`（rows=1）/ `#prepend` / `#append` 单位槽；`maxlength`、`clearable`、回车事件；分类号/书次号/卷册号/排架号/价格/条码/简编各字段 |
| 下拉 | `el-select` | 7 | `filterable`、`allow-create`、`clearable`、`multiple`、`collapse-tags`、`collapse-tags-tooltip`；语种下拉、装订、文献类型、读者对象、馆藏地点、卷册号等；含「打字未点候选失焦丢字」补丁（`onSimpleSelectBlur`） |
| 选项 | `el-option` | 7 | 下拉候选项 |
| 按钮 | `el-button` | 13 | 主按钮 / 警告 / 危险 / 链接 / `loading` / `disabled`；套录直取、候选检索、弹窗 footer、保存/删除等 |
| 标签 | `el-tag` | 6 | 规范结果标签、候选来源标签、质检规则标签等静态展示 |
| 提示条 | `el-alert` | 3 | 候选弹窗信息条、质检错误条、新建未入库提示条（`show-icon`） |
| 栅格 | `el-row` / `el-col` | 3 / 10 | 24 栅格；列跨度由 `simpleForm.ts::colSpan()` 给出，必须保持 24 倍数 |
| 标签页 | `el-tabs` / `el-tab-pane` | 1 / 3 | 简编 / 全字段 MARC / MARC 预览三视图 |
| 卡片 | `el-card` | 2 | 页面卡片、侧栏录入卡片；`v-loading` 整卡加载遮罩 |
| 弹窗 | `el-dialog` | 2 | 套录候选弹窗（方向键焦点移动、`data-cand-focus` 锚点）、质检未通过弹窗（ERROR 列表 + 修复/返回/强制入库） |
| 图标 | `el-icon` | 1（本轮已移除） | 原「录入」卡片头部 `EditPen`；已替换为 `AppIcon name="edit"` |
| 加载指令 | `v-loading` | 1 | 页面卡片加载遮罩 |
| 程序式消息 | `ElMessage.*` | 22 | success / warning / error / info 提示（保存、套录、质检、条码校验等） |
| 程序式弹窗 | `ElMessageBox.*` | 3 | `confirm`：未保存离开守卫、套录替换确认、记录/馆藏删除确认 |

### 2.2 Barcodes.vue（条码管理页）

| 类别 | 组件 / 指令 | 数量 | 用途与备注 |
| --- | --- | --- | --- |
| 卡片 | `el-card` | 1 | 页面容器 |
| 下拉 | `el-select` | 6 | 图书库 / 馆藏状态 / 馆藏地点 / 注销原因 / 表格内地点等筛选与编辑 |
| 选项 | `el-option` | 10 | 下拉候选项 |
| 输入框 | `el-input` | 8 | 条码片段、号段起止、表格内行内条码编辑（`size="small"`、`maxlength`、回车/Esc/失焦提交） |
| 日期选择 | `el-date-picker` | 2 | 注销起始日 / 截止日；`type="date"`、`value-format="YYYY-MM-DD"` |
| 按钮 | `el-button` | 17 | 查询/重置、批量动作（改地点/注销/恢复/删除）、行内编辑触发、弹窗 footer；含 `loading`、`link`、`type` 语义 |
| 表格 | `el-table` | 1 | 馆藏列表；`border`、`stripe`、`max-height`、选择列、排序变更、横向滚动；`v-loading` |
| 表格列 | `el-table-column` | 13 | 选择列 / 条码 / 题名 / 索书号 / 地点 / 状态 / 卷册 / 操作等；含自定义默认插槽、`show-overflow-tooltip`、`sortable="custom"`、列显隐配合 `ColumnPicker` |
| 标签 | `el-tag` | 5 | 状态、来源等静态标识 |
| 表单 | `el-form` / `el-form-item` | 1 / 4 | 批量改地点、停流通弹窗内表单 |
| 弹窗 | `el-dialog` | 2 | 批量改地点、停流通（另库保存）；`append-to-body`、固定宽度 |
| 加载指令 | `v-loading` | 1 | 表格加载遮罩 |
| 程序式消息 | `ElMessage.*` | 23 | 校验/成功/失败/批量结果提示 |
| 程序式弹窗 | `ElMessageBox.*` | 6 | `confirm`（注销/恢复/删除/停流通/解除等）、`prompt`（注销原因，单条与批量） |
| 已自有化部分 | — | — | `AppIcon`、`ColumnPicker`、`PagerBar`、行内编辑触发为原生 `button`；错误条走 `TableState` 风格的页内提示 |

### 2.3 Labels.vue（书标管理页）

| 类别 | 现状 |
| --- | --- |
| ElPlus 组件 / 指令 / 图标 | **0**（无 `el-*` 标签、无 `v-loading`、无 `prefix-icon/suffix-icon`、无 `el-icon`） |
| 弹窗 | 自有 `BaseModal` |
| 按钮 | 原生 `button` + 自有 `.icon-btn` 样式 |
| 图标 | 全部 `AppIcon`（info / settings / printer / chevron-left / chevron-right / search / alert / x / edit / plus / arrow-up / arrow-down / trash） |
| 消息 | 自有 `lib/toast`（`toast` / `toastError`），未使用 `ElMessage/ElMessageBox` |

**结论：Labels.vue 已在自有组件体系内，本轮复核无 ElPlus 残留。**

## 3. 与自有设计体系（tokens / CSS）的冲突点

1. **主色双轨**：Element Plus 默认主色 `#409eff`，自有令牌主色 `--primary #175e54`。RecordEdit.vue 局部直接引用 `--el-color-primary`（标题色条、步进按钮 hover、chip hover 等共 8 处），迁移到自有组件时必须改挂 `--primary` / `--primary-deep`，否则页面主色两套并存。
2. **控件高度基线**：EP 默认控件高度 32px；简编表单通过 `--el-component-size: 28px` + `:deep(.el-input__wrapper/.el-select__wrapper)` 压到 28px，配合收紧的行距/组距才保证 1080P 一屏不滚动。自有组件必须沿用 28px 基线，不能回退 EP 默认 32px。
3. **栅格契约**：`el-row/el-col` 24 栅格，列跨度来自 `simpleForm.ts`（`colSpan()`、`subjectRowSpans()`），测试断言「每组占宽是 24 的倍数」。自有栅格需保持同一 24 分制与宽度口径。
4. **表单校验与必填星标**：当前必填由 `BINDINGS.required` 渲染自定义 `.req-star`，未使用 EP form validation；价格草稿、条码位数、010b 预填等校验逻辑在页面/composable 内，迁移时不能丢失这些前置校验口径。
5. **键盘导航锚点**：`useSimpleKeyNav` / `usePanelNav` / `usePanelArrow` 依赖 `data-field`、`data-simple-key`、`data-jump`、`data-cand-focus` 等 DOM 锚点定位字段。替换控件时这些属性必须原样保留；弹窗内方向键移动焦点（`candFocusables()`）依赖弹窗根节点 class。
6. **弹窗行为耦合**：候选弹窗/质检弹窗是焦点圈定容器（teleport 到 body、ESC/方向键/回车）；`ElMessageBox.confirm/prompt` 承担离开守卫、删除确认、注销原因录入。替换为自有弹窗时须保持 Promise 接口语义与焦点/键盘行为。
7. **暗色双轨**：`main.ts` 引入 EP dark `css-vars.css`；自有暗色覆盖在 `app.css`。移除 EP 前需确认暗色下控件颜色不出现空档。
8. **EP 内部类名穿透**：现有样式通过 `:deep(.el-input-group__append)`、`.el-form-item__content` 等穿透 EP 内部 DOM 做补丁（如排架号 append 去 padding、浮层定位相对 content）。自有化后这些穿透目标不复存在，需要在自有组件内部对应实现。

### 3.1 RecordEdit.vue 中对 `--el-*` 令牌的引用明细

| 令牌 | 次数 | 用途 |
| --- | --- | --- |
| `--el-color-primary` | 8 | 分组色条、步进按钮 hover、候选 chip hover 边框/底色 |
| `--el-color-danger` | 1 | 必填红星 |
| `--el-color-warning` | 1 | ISBN 校验位软预检提示（本轮新增，兜底色 `#b88230`） |
| `--el-component-size` | 4 | 简编表单控件高度 28px 基线 |
| `--el-text-color-placeholder` | 4 | 禁用/占位态文字 |
| `--el-tabs-header-height` | 1 | 侧栏卡片与 tab 标题行等高间距 |
| `--el-font-size-base` | 1 | 基础字号对齐 |

Barcodes.vue、Labels.vue：未直接引用 `--el-*` 令牌。

## 4. 迁移工作量分级（S / M / L）

分级依据：交互复杂度、可复用性、与红线（布局/导航/守卫/校验/a11y）的耦合度。

| 组件类别 | 涉及文件 | 级别 | 依据与前置依赖 |
| --- | --- | --- | --- |
| 图标（AppIcon） | RecordEdit、Labels | **S（本轮已完成）** | 纯视觉替换；`icons.ts` 追加 `lightning`，既有键未改未删 |
| `el-tag` | RecordEdit、Barcodes | **S** | 静态标签，仅颜色/尺寸语义；可直接映射自有 badge/标签样式 |
| `el-alert` | RecordEdit | **S** | 信息/错误提示条；结构简单，注意 `show-icon` 与描述文案层级 |
| `el-card` | RecordEdit、Barcodes | **S** | 页面/卡片容器；迁移时保留 `v-loading` 遮罩挂载点 |
| `el-button` | RecordEdit、Barcodes | **S** | 语义 type（primary/warning/danger/success/link）、`loading`、`disabled`、图标+文字；需保留按钮内图标间距与焦点环 |
| `ElMessage` 消息层 | RecordEdit、Barcodes | **S** | 对齐自有 `lib/toast`（success/warning/error/info 四态）；不改变触发时机 |
| `el-form` / `el-form-item` | RecordEdit、Barcodes | **M** | 标签宽、必填星标、行布局、插槽位置；与简编表单 24 栅格耦合，需同步回归布局 |
| `el-input` | RecordEdit、Barcodes | **M** | 纯文本/textarea/prepend/append、`maxlength`、`clearable`、回车/Esc/失焦提交；行内编辑场景需保留焦点与提交口径 |
| `el-select` | RecordEdit、Barcodes | **M** | `filterable`/`allow-create`/`clearable`/`multiple`/`collapse-tags`/失焦丢字补丁；语种与读者对象多选语义复杂，建议单独验收 |
| `el-dialog` | RecordEdit、Barcodes | **M** | 候选/质检/批量改地点/停流通弹窗；焦点圈定、方向键导航、`append-to-body`、footer 按钮组；红线耦合最高的弹窗类 |
| `ElMessageBox.confirm/prompt` | RecordEdit、Barcodes | **M** | Promise 式确认与录入；需自有弹窗提供同形接口（resolve/reject、校验拦截），离开守卫口径不变 |
| `el-table` + `el-table-column` | Barcodes | **L** | 选择列、自定义插槽、自定义排序、`show-overflow-tooltip`、横向滚动、列显隐与 `ColumnPicker`/`TableState` 联动；表格内还嵌套行内编辑 `el-input` |
| `el-date-picker` | Barcodes | **L** | 日期单选、`value-format`、与筛选链联动；自有日期控件需覆盖输入/选择/清空/格式校验 |
| 加载指令 `v-loading` | RecordEdit、Barcodes | **M** | 需自有遮罩指令或组件，挂载在卡片/表格容器上，保留遮罩语义与禁用态 |

## 5. 风险清单

| 风险项 | 说明 | 影响面 | 缓解 / 验收要点 |
| --- | --- | --- | --- |
| 1080P 布局回退 | 控件行高、标签宽、组距/行距任一变化都可能触发表单纵向滚动，破坏「一屏看全」 | RecordEdit 简编表单 + 侧栏 | 迁移后逐组核对高度；回归 `simple-form-local-fields`；1080P 100% 缩放下简编表单不出现纵向滚动条 |
| 键盘导航丢失 | Enter/方向键/跳格链、弹窗内方向键依赖 `data-*` 锚点；控件换壳后锚点丢失会断导航 | RecordEdit 录入栏、候选弹窗 | 保留全部 `data-field/data-simple-key/data-jump/data-cand-focus`；回归 `cand-focus`、`quick-entry`、`record-edit-safety-regression` |
| 质检 / 离开守卫被改 | `useQualityGate` 422 拦截、未保存离开二次确认、套录替换确认是红线；迁移不能改变触发条件与拦截强度 | RecordEdit 保存流、路由守卫 | 回归 `record-edit-safety-regression`（脏状态、离开确认、版本协议、强制入库兜底） |
| 表单校验口径 | 必填红星、价格草稿算式、条码位数/号段、010b 预填、语种/读者对象取值；EP 校验未接管这些，页面内逻辑不能丢 | RecordEdit、Barcodes | 对照现有用例逐条复核；价格草稿与条码校验不被新控件提前清空 |
| 无障碍回退 | EP 自带焦点环、`aria` 行为、读屏播报；自有控件需自查焦点可见性、按钮命名、弹窗 role | 全部弹窗与表格 | 检查 `aria-label`/`role`/焦点顺序/Esc 关闭；危险操作有明确命名 |
| 主色与样式双轨 | 迁移中途可能 EP 主色与自有主色并存，`--el-*` 穿透类名失效导致局部样式空档 | RecordEdit 局部 | 按第 3 节明细逐步换挂自有令牌；移除 EP 前完成暗色核对 |
| 测试基线漂移 | 并行改动下无关失败需甄别；本轮红线用例必须全绿 | RecordEdit 相关 9 个测试文件 | 见第 8 节验收清单 |

## 6. 建议分期路线

- **阶段 0（本轮，已完成）**：图标收口到 `AppIcon`；ISBN 校验位软预检（纯函数 + 单测 + 非阻塞提示）；本评估文档固化盘点与边界。
- **阶段 1｜静态展示层**：`el-tag` / `el-alert` / `el-card` / `el-button` 自有化；`ElMessage` 对齐自有 `toast`。风险最低，先收敛视觉令牌。
- **阶段 2｜表单控件层**：`el-input` / `el-select` / `el-form`(-item) 自有化；完整保留 `data-*` 锚点、插槽补丁与失焦校验；简编表单与录入栏双落点同步迁移、同步验收。
- **阶段 3｜弹窗层**：`el-dialog` 与 `ElMessageBox.confirm/prompt` 自有化；焦点圈定、方向键导航、Promise 接口语义对齐；候选/质检/批量操作弹窗逐个回归。
- **阶段 4｜表格与日期层**：`el-table`/`el-table-column`（选择/排序/列显隐/横向滚动/行内编辑）与 `el-date-picker` 自有化；与 `ColumnPicker`/`TableState`/`PagerBar` 联动核对。
- **阶段 5｜依赖摘除**：移除 `element-plus`、`@element-plus/icons-vue`、`ElementPlusResolver` 与 EP 暗色变量；样式令牌单轨；全量测试与暗色/响应式回归。

## 7. 验收清单

### 7.1 自动化验证（每阶段必跑）

- `cd frontend && npx vue-tsc --noEmit -p tsconfig.json`：零类型错误。
- 红线回归文件：
  - `tests/record-edit-safety-regression.test.ts`
  - `tests/record-edit-sync-regression.test.ts`
  - `tests/simple-form-local-fields.test.ts`
  - `tests/quick-entry.test.ts`
  - `tests/book-no-save.test.ts`
  - `tests/mrk-preview.test.ts`
  - `tests/cand-focus.test.ts`
  - `tests/optimize-return-contract.test.ts`
  - `tests/audit-context.test.ts`
- 全量 `npx vitest run`：用例数 ≥ 215（基线），新增用例单独计数；零失败。

### 7.2 人工复核清单

- [ ] 1080P 100% 缩放下简编表单一屏不滚动；分组、字段顺序、沉底字段未变。
- [ ] 键盘导航：录入栏 Enter/方向键/跳格链可用；候选弹窗内方向键移动、回车选中、Esc 关闭可用。
- [ ] 守卫行为：未保存离开二次确认；质检 ERROR 拦截；套录替换确认；删除确认口径不变。
- [ ] 表单校验：必填、价格草稿、条码位数/号段、010b 预填、语种/读者对象取值不丢失。
- [ ] 视觉：主色、控件高度（28px 基线）、间距、标签宽与现状一致；无 EP 残留类名/令牌。
- [ ] 无障碍：焦点环可见、按钮 `aria-label` 完整、弹窗 role 正确、读屏可播报关键状态。
- [ ] 暗色模式：控件表面/文字/边框无空档（摘除 EP 变量前专项核对）。
- [ ] 依赖：阶段 5 后 `package.json` 不再含 `element-plus` / `@element-plus/icons-vue`。

## 8. 本轮验证结果（2026-12-19）

| 验证项 | 命令 | 结果 |
| --- | --- | --- |
| 类型检查 | `npx vue-tsc --noEmit -p tsconfig.json` | 零错误（退出码 0） |
| 红线回归 9 文件 | `npx vitest run <9 个回归文件>` | 104 项全部通过 |
| 全量测试 | `npx vitest run` | 29 个测试文件 / **231 项**全部通过（基线 ≥215；含本轮新增 `isbn-check.test.ts` 11 项） |

## 9. 本轮已完成 / 未迁移边界

### 9.1 本轮已完成

- **图标替换（P2-5 收尾）**
  - `RecordEdit.vue`：`EditPen`（录入卡片头部）、`Lightning`（ISBN 一键套录按钮）、`Search`（套录检索按钮、外部来源检索按钮）三处 ElPlus 图标全部替换为 `AppIcon`；按钮尺寸/对齐/间距未改，图标尺寸沿用 16px（原 ElPlus 图标 1em）。
  - `icons.ts`：追加自有线性图标键 `lightning`（24×24、1.8 描边）；既有键名未改、未删。
  - `Labels.vue`：复核无 ElPlus 图标、`el-icon`、`prefix-icon/suffix-icon` 残留（此前已全部走 `AppIcon` + 原生按钮）。
- **ISBN 校验位软预检（只提示不拦截）**
  - 新增 `frontend/src/legacy/isbnCheck.ts`：`isValidIsbn10` / `isValidIsbn13` / `isbnCheckProblem`；算法与后端 `backend/app/core/isbn.py` 一致（ISBN-10 加权 10…1 模 11、末位可 X；ISBN-13 奇偶加权 1/3 模 10）。
  - 新增 `frontend/tests/isbn-check.test.ts`：11 项用例，覆盖 ISBN-10 含 X、ISBN-13、带连字符/空格、长度不符/不完整/非法字符返回 null、校验位不符返回提示。
  - `RecordEdit.vue`：在 010$a（ISBN）字段旁加非阻塞浮层提示；合法/不完整/非法输入不提示；不阻止保存、不改数据、不参与字段同步、不影响键盘导航与布局高度（绝对定位浮层，与 `.suggest-pop` 同一手法）。
- **评估文档**：本文件（组件清单、依赖、冲突点、工作量分级、风险、分期路线、验收清单）。

### 9.2 未迁移边界（明确不在本轮范围）

- Element Plus 组件本体均未替换：`el-form`、`el-form-item`、`el-input`、`el-select`、`el-option`、`el-button`、`el-tag`、`el-alert`、`el-row`、`el-col`、`el-tabs`、`el-tab-pane`、`el-card`、`el-dialog`、`el-table`、`el-table-column`、`el-date-picker`、`v-loading`。
- 程序式调用未替换：`ElMessage.*`（RecordEdit 22 处、Barcodes 23 处）、`ElMessageBox.confirm/prompt`（RecordEdit 3 处、Barcodes 6 处）。
- 依赖与接入点未移除：`element-plus@2.14.7`、`@element-plus/icons-vue@2.3.1`、`vite.config.ts` 的 `ElementPlusResolver`、`main.ts` 的 EP message/message-box/暗色变量样式。
- 样式令牌未单轨：RecordEdit 中 7 类 `--el-*` 令牌引用待按阶段 1–5 逐步换挂自有令牌。
- `Barcodes.vue`、`RecordList.vue` 本轮未改动（上一轮已处理）；本文件清单仅作边界与后续评估依据。
- 残留位置与原因：本轮三个目标文件中**不存在**需要保留的 `prefix-icon`/`suffix-icon` 组件属性；无因插槽会破坏布局/行为而暂缓替换的图标位置。
- **范围外残留（本轮不改，仅记录）**：RecordEdit 引入的两个遗留子组件仍在用 ElPlus 图标，不在本轮文件清单内：
  - `frontend/src/legacy/components/HoldingList.vue`：空馆藏提示 `<el-icon><Tickets /></el-icon>`（第 19 行）+ `@element-plus/icons-vue` 导入（第 99 行），样式钩子 `.holding-empty .el-icon`（第 191 行）。
  - `frontend/src/legacy/components/EditorToolbar.vue`：质检提示条 `<el-icon><WarningFilled /></el-icon>`（第 20 行）+ 导入（第 53 行），样式钩子 `.quality-inline .el-icon`（第 116 行）。
  - 后续迁移时需为「票据/馆藏」「警告实心」语义在 `icons.ts` 补自有线性图标，并替换 `el-icon` 包裹与对应样式钩子；本文件清单与工作量分级未把这两个子组件计入 S/M/L 表。
