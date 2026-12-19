# 数据质量闭环（PRD-05）后端说明

## 已落地的检测项

检测入口分两处：全库体检 `/api/inspect/*`，编目查重 `/api/records/dedup`。
所有检测**只报告、不阻断保存**；编目校对由人工核对冲突后处理。

| 路线图要求 | 后端实现 | 口径要点 |
|---|---|---|
| 索书号冲突检测 | `GET /api/inspect/same-callno-diff-book`（异书同号）、`GET /api/inspect/same-isbn-diff-class`（同书异号） | 按完整索书号（含卷册号）比；同一种书 = 同 ISBN **或** 同归一题名（OR），同一图书库内比较；多卷书共用 ISBN 不算冲突 |
| 条码缺号检查 | `GET /api/inspect/barcode-gaps` | 按 (图书库, 前缀, 位数) 分组找数字段空缺；返回缺号段、起止号与缺失数量，不逐条搬运全库条码 |
| 重复书目发现 | `GET /api/records/dedup?isbn=&title=`、inspect 分组视图 | ISBN 全形态精确匹配；题名模糊检索（上限 20 条）；可按图书库过滤，同书异校不算重 |

辅助体检项（既有）：无条码 `no-barcode`、缺分类号 `no-class`、分类号结构异常
`bad-class`、书次号断号 `book-no-gaps`、905 与馆藏不符 `905-drift`；概览卡片走
`GET /api/inspect/summary`，单项结果可经 `GET /api/inspect/export?scan=<key>` 导出 Excel。

## 接口契约（检测类，只读）

### 编目查重

`GET /api/records/dedup`

查询参数：`isbn`（精确全形态）、`title`（模糊，二选一）、`library_id`。响应：

```json
{"duplicates": [{"id": 1, "title": "哈利波特", "isbn": "9787020000011", "library_id": 1}],
 "count": 1}
```

### 异书同号分组

`GET /api/inspect/same-callno-diff-book?grouped=true`

响应按索书号分组：`{ "total", "grouped": true, "groups": [{ "key": "I287.8/1",
"count": 2, "records": [{ "id", "title", "isbn", "author", "class_no", ... }] }] }`。

### 条码断号

`GET /api/inspect/barcode-gaps`

响应：`{ "segment_count", "missing_count", "truncated", "items": [{ "library_id",
"prefix", "width", "from", "to", "count", "label" }] }`。

## 已知缺口（后续协同）

- **重复书目合并执行端尚未实现**：把多条候选记录的馆藏归并到一条、处理预约/推荐/
  荐购等引用、删除重复记录并重建 905 投影。这是破坏性操作，需要：
  1. 守卫：源记录存在在借册、有效预约时拒绝合并；
  2. 引用迁移：馆藏、预约、推荐、荐购、日志的 `record_id` 归属切换；
  3. 审计：合并前后留痕；
  4. 前端向导：候选列表 → 选保留记录 → 确认合并，二次确认后再调后端。
- 合并落地前，重复书目只能靠查重/体检人工定位后逐条整理。

## 测试

`backend/tests/test_inspect.py`：无条码识别、条码断号段计算、同书同号不报冲突、
异书同号报冲突两端、ISBN 查重命中。
