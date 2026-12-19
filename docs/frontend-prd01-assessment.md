# PRD-01 达标评估报表 · 前端归档

> 范围：仅前端 `frontend/**` 与本档案；后端接口契约见 `docs/backend-assessment-report.md`。
> 校验命令固定为 `npm run typecheck`（vue-tsc --noEmit）、`npx vitest run`、`npm run build`。

## 1. 接口对应

| 前端调用 | 后端端点 | 模块权限 | 说明 |
| --- | --- | --- | --- |
| `GET /stats/assessment` | `GET /api/stats/assessment` | `stats`（GET 只读） | 年度 + 可选图书库汇总指标与分类占比 |
| `GET /stats/assessment/export` | `GET /api/stats/assessment/export` | `stats`（GET 只读） | `.xlsx` 导出，文件名带年度 |

后端响应未声明 Pydantic schema（openapi 中 200 响应为 `unknown`），页面在
`src/admin/views/Assessment.vue` 内按后端文档自声明 TS 接口：`AssessmentReport` /
`AssessmentMetric` / `AssessmentClassRow`，字段与 `backend/app/services/assessment.py`
返回结构一一对应。

## 2. 页面与导航

- 视图：`frontend/src/admin/views/Assessment.vue`（545 行，含样式）。
- 路由：`router.ts` 懒加载 `Assessment`，路径 `/admin/assessment`，meta
  `module: 'stats'`，标题「达标评估报表」，副标题「生均藏书、流通率、借阅率、剔旧率与分类占比」。
- 侧栏：`nav.ts` 归入「统计」分组（`board: 'catalog'`），图标 `trend-up`；
  同步登记 `CATALOG_PREFIXES` 与 `boardHome()` 的 catalog 落点列表，保证板块归属与切换落点正确。

## 3. 页面构成

### 3.1 筛选条

- **年度**：下拉选择，缺省当年；选项覆盖当年往前 5 年。切换年度触发重新请求，参数 `year`。
- **图书库**：下拉选择，复用 `stores/libraries` 的 `libraryState.items`；「全部图书库」
  对应不传 `library_id`（后端汇总全馆）。切换后调用 `setCurrentLibrary` 并按当前库重新请求。

### 3.2 指标卡片（六项）

按后端返回顺序展示：生均藏书量（册/人）、年度新增（册）、流通率（册次/册）、
读者借阅率（比例）、人均借阅册次（参考，册次/人）、剔旧率（比例）。

每张卡片展示：

- 指标名 + 口径说明（`definition`，悬停 tooltip 呈现）；
- 数值 + 单位；
- 分子 / 分母（取自 `numerator` / `denominator`，计数键映射为中文口径名，如
  `stock_copies` → 在架馆藏册数、`active_readers` → 在册读者数）。

展示口径（与后端 `assessment.py` 一致）：

- `unit === '比例'`：后端返回小数（如 0.6），前端 ×100 保留一位小数，显示 `60.0%`；
- `unit === '册'`：整数册数，走 `formatNumber` 千分位；
- 其余比率（册次/册、册/人、册次/人）：保留两位小数，原样带单位；
- 分母为 0 时后端 `value` 为 `null`，卡片显示「—」，分子分母正常列出，不做除零。

### 3.3 分类占比表

- 列：大类（类名 + 类号键）、种数、册数、占比；占比以条形 + 百分比呈现。
- 占比数据源 `class_share.rows`（中图法一级大类归并，`percent` 已是一位小数的在架馆藏占比）；
  表头「占比」按钮支持三态排序（默认 → 降序 → 升序）。
- 空态：当前条件无分类数据时显示「当前条件下没有分类占比数据」。

### 3.4 口径附注区

- 罗列 `definitions` 各指标口径文案；
- 若 `counts.lost_year > 0`，附加说明：年度遗失册数单列备查，不计入剔旧率分子；
  年初馆藏按「当前在架 + 本年剔旧 + 本年遗失」近似。

### 3.5 导出 Excel

- 按钮「导出 Excel」，忙态禁用并显示「导出中…」；
- 调用 `download('/stats/assessment/export', { year, library_id }, 达标评估报表-<年>年.xlsx)`，
  沿用 `lib/api.ts` 的 blob 下载与 `Content-Disposition` 文件名解析；后端返回头 `X-Count`
  为分类占比明细行数（前端不消费，透传下载）。

## 4. 测试与构建

测试文件：`frontend/tests/assessment-report.test.ts`（6 例）。覆盖：

1. 六指标渲染：百分比 / 册次/册 / 空值「—」与分子分母文案；
2. 切换年度按新年度重新请求，导出文件名带年度；
3. 选择图书库写入当前库并带上 `library_id`；
4. 分类占比表行渲染与表头三态排序入口；
5. 分类占比为空、指标缺失时的空态保护，不崩溃；
6. 读取失败展示错误态并可重新加载。

校验结果（收尾时）：

- `npm run typecheck`：通过，无类型错误；
- `npx vitest run`：41 个测试文件 / 308 例全部通过；
- `npm run build`：构建成功（vite build）。

类型对齐：`npm run gen:types` 基于 `backend/openapi.json`（192 paths）重新生成
`src/lib/api-types.ts`（13494 行），assessment 两个端点类型已入库；页面接口形状以后端文档为准。

## 5. 遗留与后续建议

- 列表深翻页游标分页（cursor/limit/with_count）为后端 BE-08 提供的可选增强；
  本报表为单页汇总，未接入游标分页，后续若指标明细量增大再评估 `usePagedList` 改造。
- 后端 PRD-02（整班借阅）提交后 `openapi.json` 可能再次变化；收尾时若类型漂移，
  重跑 `npm run gen:types` 并回归三关即可。
- 指标卡片目前按后端固定顺序展示；如需在前端按指标自定义排序 / 隐藏，可在列偏好体系内扩展。
