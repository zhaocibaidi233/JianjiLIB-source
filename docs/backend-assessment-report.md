# 达标评估报表（PRD-01）后端说明

面向达标评估材料导出：生均藏书量、年度新增、分类占比、流通率、读者借阅率、
剔旧率，聚合结果可直接查看，Excel 一键导出交材料。指标计算在
`backend/app/services/assessment.py`，接口在 `backend/app/api/stats.py`。

## 接口契约

### 1. 指标汇总

`GET /api/stats/assessment`

查询参数：

| 参数 | 类型 | 缺省 | 说明 |
|---|---|---|---|
| `year` | int | 当年 | 统计年度（1900–2100，越界 400） |
| `library_id` | int | 全馆 | 图书库过滤，不传汇总全馆 |

响应（JSON）：

```json
{
  "year": 2026,
  "library_id": null,
  "generated_at": "2026-12-20T00:31:05+00:00",
  "window": {"start": "2026-01-01T00:00:00+08:00", "end": "2027-01-01T00:00:00+08:00"},
  "counts": {
    "stock_copies": 130,
    "active_readers": 40,
    "titles": 55,
    "new_copies_year": 12,
    "loans_year": 74,
    "borrowers_year": 24,
    "withdrawn_year": 3,
    "lost_year": 1,
    "stock_begin_approx": 134
  },
  "metrics": {
    "copies_per_reader": {
      "label": "生均藏书量", "value": 3.25, "unit": "册/人",
      "numerator": {"stock_copies": 130},
      "denominator": {"active_readers": 40},
      "definition": "生均藏书量 = 当前在架馆藏总册数 ÷ 在册读者数（暂停借阅仍计入在册；单位：册/人）。"
    },
    "new_copies_year": {"label": "年度新增", "value": 12, "unit": "册",
      "numerator": {"new_copies_year": 12}, "denominator": {}, "definition": "..."},
    "circulation_rate": {"label": "流通率", "value": 0.57, "unit": "册次/册",
      "numerator": {"loans_year": 74}, "denominator": {"stock_copies": 130}, "definition": "..."},
    "reader_borrow_rate": {"label": "读者借阅率", "value": 0.6, "unit": "比例",
      "numerator": {"borrowers_year": 24}, "denominator": {"active_readers": 40}, "definition": "..."},
    "copies_per_reader_loan": {"label": "人均借阅册次（参考）", "value": 1.85, "unit": "册次/人",
      "numerator": {"loans_year": 74}, "denominator": {"active_readers": 40}, "definition": "..."},
    "withdrawal_rate": {"label": "剔旧率", "value": 0.0224, "unit": "比例",
      "numerator": {"withdrawn_year": 3}, "denominator": {"stock_begin_approx": 134}, "definition": "..."}
  },
  "class_share": {
    "total_copies": 130,
    "rows": [{"key": "I", "label": "文学", "titles": 18, "copies": 40, "percent": 30.8}]
  },
  "definitions": {"copies_per_reader": "...", "new_copies_year": "..."}
}
```

字段说明：

- `counts`：全部存量/流量原始计数，比率的分子分母都在这里与 `metrics.*.numerator/denominator`
  显式给出，便于交材料时逐项核对。
- `metrics.<key>.value`：比率型指标为小数（如 0.62），前端需要百分比时自行 ×100；
  分母为 0 时 `value` 为 `null`，不做除零。
- `class_share.rows`：在架馆藏按中图法一级大类归并，`titles` 为种数、`copies` 为册数、
  `percent` 为占在架馆藏的百分比（一位小数）。
- `definitions`：各指标口径文案，与导出 Excel 附注一致。

### 2. Excel 导出

`GET /api/stats/assessment/export`

查询参数同汇总接口（`year`、`library_id`）。响应为 `.xlsx` 下载，含三个工作表：

1. **指标汇总**：指标 / 数值 / 单位 / 分子 / 分母 / 口径说明；
2. **分类占比**：大类 / 类名 / 种数 / 册数 / 占比(%)，末行为合计；
3. **口径附注**：统计年度窗口与各指标定义、年初馆藏近似口径说明。

响应头 `X-Count` 为分类占比明细行数。

## 指标口径

| 指标 | 口径 |
|---|---|
| 生均藏书量 | 当前在架馆藏总册数 ÷ 在册读者数（`status != INACTIVE`，暂停借阅仍在册） |
| 年度新增 | 统计年度内入藏（`holdings.acquired_at`）的馆藏册数；入藏日期缺失的历史册不计入 |
| 流通率 | 年度借出册次 ÷ 当前在架馆藏总册数（册次/册；借出台账含已归还/遗失，按借出时间计） |
| 读者借阅率 | 年度有借阅记录的读者数 ÷ 在册读者数（比例，非百分比） |
| 人均借阅册次（参考） | 年度借出册次 ÷ 在册读者数 |
| 剔旧率 | 年度剔旧/注销册数（`WITHDRAWN`，不含遗失 `LOST`）÷ 年初馆藏册数；年初馆藏无快照，按「当前在架 + 本年剔旧 + 本年遗失」近似；遗失册数单列 `counts.lost_year` |

年度窗口为本地时间 `[Y-01-01 00:00:00, (Y+1)-01-01 00:00:00)`，边界按本地日界换算 UTC。

## 权限

两条接口均归属 `stats`（统计分析）模块，GET 只读，沿用既有路由声明与权限判定。

## 测试

`backend/tests/test_assessment.py`：种子数据核对存量/流量计数、派生比率、分类占比、
空库除零保护，以及导出响应的 xlsx 魔数与 `X-Count`。
