# 简籍（JianjiLIB）UI/UX 设计规范

| 项 | 内容 |
| --- | --- |
| 依据 | 《UIUX优化建议-JianjiLIB.md》**P1-11**（设计令牌与组件口径收口）、**P1-12**（键盘效率与快捷键说明）、**P0-4**（无障碍基线修补）、**P2-6**（色彩对比度与状态标识复查） |
| 日期 | 2026-12-19 |
| 适用范围 | 前端 `frontend/src/`：馆员后台 `/admin`、读者门户 `/reader`，Vue 3 + TypeScript + Vite |
| 令牌来源 | `styles/base.css`（颜色/间距/控件高度/字号/圆角/阴影）、`styles/app.css`（骨架屏、暗色覆盖）、`styles/admin.css`（响应式断点） |

> 本规范是新增与改版页面的强制执行口径；现有已修逻辑（键盘导航、质检守卫、导入回收、条码位数按库设置、条码状态筛选、同码子字段合并等）不得回退。

---

## 1. 设计令牌

### 1.1 颜色令牌

| 令牌 | 值（亮色） | 用途 |
| --- | --- | --- |
| `--bg` | `#f4f6f2` | 页面底色 |
| `--bg-deep` | `#edf0ea` | 次级底色 |
| `--surface` | `#ffffff` | 卡片、弹窗、输入框表面 |
| `--surface-soft` | `#f9faf7` | 浅表面、表头、hover 底 |
| `--surface-warm` | `#fbfaf6` | 暖色卡片底（`--muted` 须在此底上过 AA） |
| `--ink` | `#182420` | 标题、强调文字 |
| `--text` | `#27342f` | 正文 |
| `--muted` | `#66756e` | **信息性小字**：说明、标签、辅助文案 |
| `--faint` | `#7e8c85` | **仅装饰弱化**：占位符、装饰图标着色；不过 AA（≈3.4:1） |
| `--line` | `#e5e8e2` | 常规分隔线 |
| `--line-strong` | `#d7dcd4` | 控件边框、强分隔线 |
| `--primary` / `--primary-deep` / `--primary-600` | `#175e54` / `#0e463e` / `#1f7266` | 主色、主按钮、聚焦态 |
| `--primary-soft` / `--primary-softer` | `#e5f1ec` / `#f0f6f3` | 主色浅底、徽章底 |
| `--accent` / `--accent-deep` / `--accent-soft` | `#e4a23f` / `#7a5210` / `#faf0dd` | 警示/点缀色 |
| `--danger` / `--danger-deep` / `--danger-soft` | `#bf5540` / `#9c402e` / `#fbebe6` | 危险、错误、删除 |
| `--success` / `--success-soft` | `#2e8b62` / `#e8f4ee` | 成功、在馆状态 |
| `--info` / `--info-soft` | `#3c6e9f` / `#ecf3f9` | 信息、提示 |

**使用红线（P2-6）：**

- 信息性小字、说明文字、状态标签**一律用 `--muted`**；`--faint` 只能用于占位符、纯装饰图标与不可读弱化元素。
- 正文对比度 ≥4.5:1；大字（≥18.66px，或 ≥14px 粗体）、图标与图形 ≥3:1。
- 状态不能只靠颜色区分，必须同时给出文字或图标标签（见 2.5）。

### 1.2 间距刻度（4 的倍数）

| 令牌 | 值 | 典型用途 |
| --- | --- | --- |
| `--space-1` | 4px | 紧凑 gap、图标与文字间距 |
| `--space-2` | 8px | 表单项 gap、卡片内小组件间距 |
| `--space-3` | 12px | 区块内间距 |
| `--space-4` | 16px | 表单项间距、卡片内边距、栅格 gap |
| `--space-5` | 20px | 卡片头部上下间距 |
| `--space-6` | 24px | 区块之间间距 |
| `--space-8` | 32px | 大段留白 |

### 1.3 控件高度

| 令牌 | 值 | 用途 |
| --- | --- | --- |
| `--control-sm` | 32px | 紧凑工具栏按钮、小尺寸控件（`.btn-sm`） |
| `--control-md` | 36px | 默认输入框/按钮高度 |
| `--control-lg` | 40px | 弹窗主操作、主按钮默认高度 |

### 1.4 字号阶

| 令牌 | 值 | 用途 |
| --- | --- | --- |
| `--font-size-xs` | 12px | 辅助说明、表头 |
| `--font-size-sm` | 12.5px | 标签、徽章、次要正文 |
| `--font-size-base` | 13.5px | 正文、默认输入与按钮文字 |
| `--font-size-md` | 14px | 正文强调、卡片标题 |
| `--font-size-lg` | 16px | 区块标题、品牌名 |
| `--font-size-xl` | 21px | 页面标题 |

### 1.5 圆角

| 令牌 | 值 | 用途 |
| --- | --- | --- |
| `--radius-xs` | 8px | 小按钮、小控件 |
| `--radius-sm` | 10px | 输入框、按钮、徽章 |
| `--radius` | 16px | 卡片 |
| `--radius-lg` | 22px | 弹窗、抽屉 |

### 1.6 阴影

| 令牌 | 用途 |
| --- | --- |
| `--shadow-sm` | 卡片常态轻投影 |
| `--shadow-md` | 悬浮、跳转主内容链接 |
| `--shadow-lg` | 弹窗、抽屉、Toast |

### 1.7 通用约定

- **禁止散写魔法数与 hex**：新样式的间距、高度、字号、圆角、阴影必须引用上表令牌；品牌色与状态色（primary / accent / danger / success / info 及其 soft 变体）允许直接取令牌，不在页面内另写 hex。
- 禁止新增一次性内联尺寸/颜色样式（`style="margin-top: 14px"`、`style="font-size: 12.5px"` 等）；确需特例时落入业务 CSS 并注明原因。
- 暗色主题一律从令牌派生，不新增分散的暗色补丁。

---

## 2. 组件规范

### 2.1 按钮

**类型：** `.btn-primary`（主操作）、`.btn-soft`（浅主色次按钮）、`.btn-outline`（描边次按钮）、`.btn-ghost`（透明弱按钮）、`.btn-danger-soft`（浅危险）、`.btn-danger`（实心危险，仅删除/不可逆操作）。
**尺寸：** 默认 40px；`.btn-sm` 32px；`.btn-lg` 46px；`.btn-block` 整行宽。
**图标按钮：** `.icon-btn`，必须带 `aria-label`。

规则：

- 同一屏/同一弹窗**最多一个主按钮**；弹窗底部次按钮在左、主操作在右。
- 危险操作使用 `.btn-danger` / `.btn-danger-soft`，文案明确动作结果；不得用主色按钮承载删除类操作。
- 禁用态用 `:disabled`（opacity 0.5 + not-allowed），不要自行改色。

```vue
<!-- 主操作：每屏最多一个 -->
<button type="button" class="btn btn-primary" :disabled="busy">确认归还</button>

<!-- 描边次按钮 -->
<button type="button" class="btn btn-outline">取消</button>

<!-- 危险操作（删除/不可逆） -->
<button type="button" class="btn btn-danger">删除读者</button>

<!-- 紧凑工具栏 -->
<button type="button" class="btn btn-outline btn-sm">导出</button>

<!-- 图标按钮：必须带 aria-label -->
<button type="button" class="icon-btn" aria-label="刷新列表" @click="reload">
  <AppIcon name="refresh" :size="18" />
</button>
```

### 2.2 输入框与表单字段

**结构：** `.field`（纵向容器）> `<label>` + 控件 + `.hint`/`.field-note`；必填星号 `.req`（红色）。
**控件：** `.input`、`.select`、`.textarea`；错误态加 `.is-invalid`（边框切 `--danger`）。
**校验：** 失焦与提交双触发；错误时焦点落到首个错误字段；后端错误按字段映射回表单，无法映射时用 `.notice-strip` 汇总。

规则：

- 每个控件必须有关联 `<label for="id">` 或 `aria-label`；placeholder 不算标签。
- 错误文案通过 `aria-describedby` 关联到控件，并标 `role="alert"`；提示文案用 `--muted`，不用 `--faint`。
- 金额/数量/证号/电话/ISBN 等字段用专用输入口径：金额 `inputmode="decimal"`；证号按规则校验并提示格式；ISBN 可前端预检校验位。

```vue
<div class="field">
  <label for="reader-card">借书证号<span class="req" aria-hidden="true">*</span></label>
  <input
    id="reader-card"
    v-model="readerCard"
    class="input"
    :class="{ 'is-invalid': !!readerError }"
    :aria-invalid="!!readerError"
    aria-describedby="reader-card-note"
    autocomplete="off"
  >
  <p v-if="readerError" id="reader-card-note" class="field-note is-error" role="alert">
    {{ readerError }}
  </p>
  <p v-else id="reader-card-note" class="hint">支持扫条码或手输证号</p>
</div>
```

### 2.3 下拉选择

- 使用 `.select`（自带下拉箭头、`appearance: none`）；筛选条内未显示标签时补 `aria-label`。
- 选择后焦点回到预期字段；下拉打开期间不被全局快捷键劫持（见第 3 节守卫）。

```vue
<label class="sr-only" for="fine-filter">逾期罚款状态</label>
<select id="fine-filter" v-model="fineFilter" class="select" aria-label="逾期罚款状态">
  <option value="unpaid">未缴</option>
  <option value="paid">已收</option>
  <option value="waived">已免除</option>
  <option value="all">全部状态</option>
</select>
```

### 2.4 标签徽章

**徽章：** `.badge` + 语义变体 `.badge-ok` / `.badge-warn` / `.badge-danger` / `.badge-info` / `.badge-neutral` / `.badge-primary`；无圆点加 `.no-dot`。
**筛选 chips：** `.chip`，选中态 `.is-active`。

规则：徽章颜色与文字语义对应；状态徽章必须带文字标签，不能只留一个色点。

```vue
<span class="badge badge-ok">在馆</span>
<span class="badge badge-danger">逾期 3 天</span>
<span class="badge badge-neutral no-dot">未分班</span>

<button type="button" class="chip" :class="{ 'is-active': tab === 'all' }">全部</button>
```

### 2.5 状态点（颜色 + 文字双编码）

- 状态点 `.dot`（默认 `--success`）/ `.legend-dot` 仅作颜色编码；**必须紧随文字标签**，读屏可感知。
- 状态颜色取自状态令牌（success / warn-accent / danger / info），不自定义 hex。

```vue
<span class="status-line">
  <span class="dot" :class="statusDotClass" aria-hidden="true" />
  <span>{{ statusLabel }}</span>
</span>
```

### 2.6 表格

**表头：** 可排序列用 `ThSort`（输出 `scope="col"` + `aria-sort`）；其余表头手写 `<th scope="col">`。表格需有可读名称（`<caption>` 或页面标题）。
**三态行：** `TableState` 统一渲染加载中 / 出错 / 空态；空态分两类，见 2.9。
**分页：** `PagerBar` 提供区间统计、页码、`aria-current`；需要每页条数选择时传 `pageSizes`（建议 `[10, 20, 50, 100]`）；上下双分页时上方用默认、下方用 `compact`，并用 `aria-label` 区分。

```vue
<table class="table">
  <thead>
    <tr>
      <ThSort label="姓名" sort-key="name" :current="list.sortKey"
              :order="list.sortOrder" @sort="setSort" />
      <th scope="col">状态</th>
      <th scope="col" class="col-actions">操作</th>
    </tr>
  </thead>
  <tbody>
    <tr v-for="reader in list.items" :key="reader.id">
      <!-- 行内容；操作按钮为原生 button，可 Tab 聚焦 -->
    </tr>
    <TableState
      v-if="list.loading || list.error || !list.items.length"
      :colspan="5"
      :list="list"
      empty="当前没有符合条件的读者"
      :empty-kind="hasFilter ? 'filter' : 'data'"
      :retry="load"
    >
      <template #empty-action>
        <button v-if="hasFilter" type="button" class="btn btn-outline btn-sm" @click="clearFilters">
          清除筛选
        </button>
        <button v-else type="button" class="btn btn-primary btn-sm" @click="openCreate">
          新增读者
        </button>
      </template>
    </TableState>
  </tbody>
</table>

<PagerBar
  v-model:page="list.page"
  v-model:page-size="list.pageSize"
  :total="list.total"
  noun="读者"
  :page-sizes="[10, 20, 50, 100]"
/>
```

### 2.7 弹窗

- 普通弹窗用 `BaseModal`：`role="dialog"` + `aria-modal="true"`，Esc 关闭，焦点陷阱（Tab/Shift+Tab 循环），关闭后焦点归还触发元素；`busy` 时禁用关闭与主操作。
- 确认类对话框一律用 `ConfirmDialog`（基于 `BaseModal`）；危险确认传 `danger`，主按钮切危险红色。
- 不再使用原生 `window.confirm`；弹窗表单错误走 2.2 字段口径，汇总用 `.notice-strip`。

```vue
<BaseModal :open="open" title="读者信息" subtitle="证件号与联系方式" size="md"
           :busy="busy" @close="open = false">
  <!-- 表单字段 -->
  <template #footer>
    <button type="button" class="btn btn-ghost" @click="open = false">取消</button>
    <button type="button" class="btn btn-primary" :disabled="busy" @click="submit">保存</button>
  </template>
</BaseModal>

<ConfirmDialog
  :open="confirmOpen"
  title="删除读者"
  message="删除后该读者的借阅记录将一并移除，此操作不可恢复。"
  confirm-text="确认删除"
  danger
  :busy="deleting"
  @confirm="onDelete"
  @cancel="confirmOpen = false"
/>
```

### 2.8 Toast

口径（`lib/toast.ts`、`ToastHost.vue`）：

- **success / info：** 3200ms 自动消失；**error：** 常驻，必须点 × 关闭，避免出错信息一闪而过。
- 同屏最多 **5 条**，超出时最旧一条先移出（新到旧出）。
- 错误提示 `role="alert"`；成功/信息 `role="status"`；宿主 `aria-live="polite"`。
- Toast 只作操作结果反馈；列表/页面错误用错误行或页面错误卡片 + 重试，不靠 toast 收尾。

```ts
import { toast, toastError } from '../lib/toast'

toast('已归还 1 册')            // success，3200ms 自动消失
toast('检索完成，共 12 条', 'info')
toastError('借阅失败：该读者已有逾期未还') // 常驻，× 关闭
```

### 2.9 空态

区分两类，不可混用（`TableState` 的 `emptyKind`）：

- **无数据（`data`）：** 库/范围内一条都没有 → 引导新建、导入、下载模板；主按钮用主色。
- **无筛选结果（`filter`）：** 有数据但被筛选条件挡住 → 引导「清除筛选」，次按钮用描边。

行动按钮放入 `#empty-action` 插槽；空态文案 + 一句说明，不堆砌长段文字。

### 2.10 骨架屏

- 数据卡片与列表首屏使用骨架屏，加载完成后替换；列表行保持 spinner 即可。
- 基类 `.skeleton`（含 shimmer 动画与边框/圆角）；行内文本 `.skeleton-line`；多列行 `.skeleton-row-cells`；卡片块 `.skeleton-card`。

```vue
<div v-if="loading" class="skeleton skeleton-card" aria-hidden="true">
  <div class="skeleton-row-cells">
    <span class="skeleton-line" />
    <span class="skeleton-line" />
  </div>
</div>
```

---

## 3. 快捷键清单

| 快捷键 | 作用 | 生效条件 | 实现位置 |
| --- | --- | --- | --- |
| `Enter` | 提交当前表单/查询；简编表单跳下一字段 | 主输入态；`el-select`、`textarea` 不抢 Enter | `legacy/composables/useSimpleKeyNav.ts`；各输入框 `@keydown.enter` |
| `Esc` | 关闭弹窗 / 抽屉 / 面板 | 焦点在弹窗内；由 `BaseModal` 焦点陷阱统一处理，关闭后焦点归还 | `components/BaseModal.vue` |
| `B` / `R` | 切换借出 / 归还模式 | **仅借还台主输入区聚焦时**；焦点在按钮、链接、弹窗、输入框/文本域/下拉/可编辑区时一律不触发 | `admin/views/Circulation.vue` `onKeydown` |
| `Ctrl/⌘+K` | 唤起全局检索 / 命令面板 | 非输入态；面板打开后由面板接管按键 | `admin/AdminShell.vue`（规划） |
| `/` | 聚焦当前页搜索框 | 页面主区域、非输入态 | 各检索视图（规划） |
| `↑` / `↓` | 命令面板内上下选择 | 仅面板打开时 | 命令面板（规划） |

**防误触红线：**

- 任何快捷键在 `input` / `textarea` / `select` / `[contenteditable]` 内不触发；按下 `Ctrl` / `⌘` / `Alt` / `Meta` 组合键时，不触发字母快捷键。
- 简编表单既有守卫不得回退：`el-select` 不抢 Enter / `↑` `↓`；`textarea` 不抢 Enter；文本框 `←` `→` 仅在光标贴边时接管，保证框内可移光标。
- 表格行操作必须可 Tab 到达，焦点 `:focus-visible` 可见；不依赖鼠标点击。

---

## 4. 无障碍检查清单（可回归）

每项均可在走查或代码评审中逐条核对：

| # | 检查项 | 通过标准 | 实现要点 |
| --- | --- | --- | --- |
| 1 | 跳转到主内容 | 外壳首个元素为 skip-link，指向 `<main id="main-content" tabindex="-1">`；首次 Tab 即可见并跳到主内容 | `.skip-link` 样式已在 `base.css`；外壳接入链接与 main 锚点 |
| 2 | 焦点可见 | 所有可聚焦元素 `:focus-visible` 可见（2px 主色描边 + 2px 偏移）；禁止只写 `outline: none` 而不补替代 | 复用 `base.css` 全局 `:focus-visible` |
| 3 | 输入标识 | 每个 `input/select/textarea` 有关联 `<label for>` 或 `aria-label`；placeholder 不算标签 | 见 2.2、2.3 |
| 4 | 表头语义 | 表头 `<th scope="col">`；可排序表头由 `ThSort` 输出 `scope="col"` + `aria-sort`；表格有可读名称 | 见 2.6 |
| 5 | 错误提示 | 字段错误 `role="alert"`，经 `aria-describedby` 关联到控件；表单错误汇总用 `.notice-strip` | 见 2.2 |
| 6 | 加载 / 进度 | 加载中 `role="status"`；确定进度用 `role="progressbar"` 并带 `aria-valuemin/max/now` | 列表三态走 `TableState` |
| 7 | 减少动效 | 全局 `@media (prefers-reduced-motion: reduce)` 关闭过渡与动画，仅保留慢速 spinner；新动画必须接入该覆盖 | 覆盖已在 `base.css`；新页面不得绕开 |
| 8 | 对比度 | 正文 ≥4.5:1；大字、图标、图形 ≥3:1；信息文字禁用 `--faint` | 见 1.1 红线 |
| 9 | 状态双编码 | 状态除颜色外必须有文字或图标标签；读屏可感知 | 见 2.5 |
| 10 | 键盘可达 | 所有操作可 Tab 到达；弹窗 Esc + 焦点陷阱 + 关闭后焦点归还；焦点顺序符合视觉顺序 | 见第 3 节、2.7 |

---

## 5. 响应式刻度

### 5.1 统一断点

| 断点 | 行为 |
| --- | --- |
| `≥1440px` | 内容区 `max-width: 1440px` 居中 |
| `≤1240px` | 统计卡片双栏；工作台行布局转单列 |
| `≤1100px` | 侧栏收为 78px 图标轨，隐藏文案与分组标签；顶栏、内容区收窄 |
| `≤760px` | 侧栏隐藏为抽屉；顶栏换行、日期 chip 隐藏；搜索框占满整行；表格横向滚动提示出现 |
| `≤480px` | 统计卡片单列；顶栏副标题隐藏 |

### 5.2 走查基准

- **1366×768**（常见笔记本）、**1280×800**（小笔记本）、**768×1024**（平板）：主要页面（借还台、读者、图书库、编目列表、工作台、读者门户检索）逐档复测。

### 5.3 原则

- 新增断点只能从 `1440 / 1240 / 1100 / 760 / 480` 选取，不新增零散宽度（历史遗留的 1024/980/900/860/820/700/640/420/360 等随页面迁移逐步收敛）。
- 表格窄屏降级顺序：**隐藏次要列 → 操作列转为行尾图标 → 卡片式列表**；横向滚动提示仅在表格实际可横滚时显示。
- 触控可点区域 ≥40px；弹窗、抽屉在窄屏纵向堆叠。

---

## 6. 图标约定

- **唯一来源：** `components/icons.ts`（`ICON_BODIES`）；页面一律经 `AppIcon` 引用，禁止内联 SVG，新页面不再引入 Element Plus 图标。
- **规格：** 24×24 viewBox；`stroke-width: 1.8`；`fill: none`；`stroke: currentColor`；`round` 线帽与拐角；线性风格。
- **命名：** 小写连字符（kebab-case），语义化，如 `book-open`、`user-plus`、`arrow-left`；不用 `icon1` 这类无名图标，不重复造已有图标。
- **新增流程：** 在 `icons.ts` 文件头注释用途；确认无同名/同义现有图标；补 `AppIcon` 调用示例；现有 ElPlus 图标随页面迁移逐步替换。
- **尺寸：** `.icon` 20px、`.icon-sm` 16px、`.icon-lg` 24px；`AppIcon` 可用 `:size` 覆盖。

---

## 7. 报告条目对照

| 报告条目 | 本规范章节 | 主要源码依据 |
| --- | --- | --- |
| P1-11 设计令牌与组件口径收口 | 1、2 | `styles/base.css`、`styles/app.css`、`styles/admin.css`、`styles/business.css` |
| P1-12 键盘效率与快捷键说明 | 3、4.10 | `admin/views/Circulation.vue`、`legacy/composables/useSimpleKeyNav.ts`、`components/BaseModal.vue` |
| P0-4 无障碍基线修补 | 4 | `admin/AdminShell.vue`、`components/ThSort.vue`、`components/TableState.vue`、`styles/base.css`（reduce 覆盖、skip-link） |
| P2-6 色彩对比度与状态标识复查 | 1.1、4.8、2.5 | `styles/base.css`（`--muted` / `--faint` 对比度约定） |
