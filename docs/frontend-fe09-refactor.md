# FE-09 拆分重构记录（RecordList / RecordEdit）

> 范围：仅前端 `frontend/**`。本页只记录拆分边界、保留行为与后续建议；
> 校验命令固定为 `npm run typecheck`（vue-tsc --noEmit）、`npx vitest run`、`npm run build`。

## 1. 本次拆分结果

### 1.1 `legacy/views/RecordList.vue`

列表表格、筛选条、批量操作条由 Element Plus 组件（`el-table` / `el-input` /
`el-select` / `el-checkbox` / `el-date-picker`）迁移到后台共享组件与原生控件：

- 表格：原生 `<table class="table is-striped">` + 共享 `TableState`（加载 / 错误 / 空态三态）
  + 共享 `ThSort`（服务端排序，三态循环 asc → desc → 默认）。
- 筛选条：原生 `input.input` / `select.select`，Enter 触发检索；日期范围用两个
  `input[type=date]`；无条码 / 只看在架用原生 checkbox。
- 批量条：`.bulk-bar` 计数 + 跨页全选标签 + 清除 / 全选入口 + 共享 `ColumnPicker` +
  打印书标 / 转库 / 批量删除动作。
- 分页：上下两处共享 `PagerBar`（上方全量、下方紧凑）。

保留的既有能力（回归用例覆盖）：

- 筛选条件：q / isbn / title / author / source / created_by / class_no / 日期范围 /
  无条码 / 只看在架；条件变更回到第 1 页，跨页全选状态随之失效。
- 服务端排序；行内 ×N 复本胶囊切换 `copies` 排序；空态区分「无数据」与「被筛选挡住」。
- 跨页整批选中（`allFilterMode`，删除走 filter + expected_total）；跨页模式下打印书标
  入口禁用（没有具体册）。
- 列偏好 `useColumnPrefs`；横向滚动提示；转库 / 打印书标 / 批量删除入口。
- 详情面包屑返回时恢复列表口径（sessionStorage `jianji.records.lastQuery`）。

### 1.2 `legacy/views/RecordEdit.vue`

按内聚区块继续拆出两个子组件：

| 子组件 | 职责 | 状态归属 |
| --- | --- | --- |
| `legacy/components/CatalogLookupDialog.vue` | 套录命中候选弹窗：库内 / 外部源候选、翻页、选中态、键盘焦点游走、主按钮聚焦 | 检索与选择编排仍在页面 `useCatalogLookup`；子组件只做呈现与事件转发 |
| `legacy/components/RecordEntryPanel.vue` | 侧栏录入面板：馆藏地点、套录框、分类号 / 书次号 / 卷册号、排架号、价格、条码预览、馆藏列表 | 表单值 / 草稿 / 结果提示 / 馆藏列表全部由页面传入；动作 emit 回页面 |

拆分后仍留在页面的核心链路（未改动）：

- `load()` 加载、`saveNew()` / `saveAndHoldings()` 保存并生成馆藏、乐观锁与 422 质检门禁。
- 草稿 / 快照 / 替换守卫（`useRecordDraft` / `useSaveBaseline` / `useReplacementGuard`）。
- 套录落点 `onCataloged` / `onQuickRecord` / `installCatalogDraft`；简编表单键盘导航
  （`useSimpleKeyNav`）与录入栏跳格链（`usePanelNav`）。
- 六个录入框 ref 由页面持有，供 `usePanelNav` 做 ↑/↓ 与回车跳格；`PriceInput` 仍按
  组件实例 expose 的 `.focus()` 调用。

### 1.3 行数变化（拆分前后）

| 文件 | 拆分前 | 拆分后 |
| --- | --- | --- |
| `RecordEdit.vue` | ≈ 2375 行 | 2164 行 |
| `RecordList.vue` | 659 行 | 722 行（表格 / 筛选 / 批量条标记迁移，共享组件在 `components/`） |
| `CatalogLookupDialog.vue` | — | 185 行 |
| `RecordEntryPanel.vue` | — | 252 行 |

## 2. 校验结果

- `npm run typecheck`：通过，无 vue-tsc 报错。
- `npx vitest run`：40 个测试文件 / 302 例全部通过（含新增
  `tests/record-list-migration.test.ts` 7 例：行渲染、勾选与批量条、表头全选、
  三态排序、回车检索、空态区分、跨页全选禁用打印）。
- `npm run build`：构建成功。

## 3. 后续建议（不阻塞本次交付）

1. **游标分页（BE-08）前端适配**：`usePagedList` 仍为 `page / page_size` 制，未接
   `cursor / limit / with_count / next_cursor`。旧参数后端仍兼容，后续可在列表页深翻页
   时切换到 keyset 游标。
2. **无障碍复测**：EP 表格 / 对话框尚未在真实浏览器用 NVDA / VoiceOver 复测；读者门户
   表单未挂 axe；暗色模式对比度未抽检。详见 `frontend-a11y-audit.md` 第 6 节。
3. **RecordEdit 剩余可拆区块**：简编表单的候选 chip / 单位前缀 / 只读检索点仍是页面内
   联模板；如后续继续收敛，可抽到 `useSimpleFormPanel` 一类 composable，先补 DOM 级回归
   测试再动。

## 4. 后端契约核对

- `jobs` 表新增 `locked_by / locked_at`，前端轮询不读取这两个字段，接口无影响；
  ImportExport 轮询无需为独立 worker 做特殊适配（FE-08 的可见性感知 + 退避节奏保持不变）。
- `src/lib/api-types.ts` 已按仓内 `backend/openapi.json`（190 paths）重新生成，
  与 CI 校验口径对齐。
