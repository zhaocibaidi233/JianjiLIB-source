# 整班借阅（PRD-02）后端说明

班级图书角场景：一次扫一摞、挂在班级名下、整班归还、清单打印。与个人借阅台
（`/api/circulation/loans`）平行的一套单据台账，权限归 `circulation`（借还台）模块。

## 接口契约

### 1. 登记整班借阅单

`POST /api/circulation/class-loans`

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `library_id` | int | 否 | 图书库；不传按条码解析，跨库混合 400 |
| `class_name` | str | 是 | 班级/图书角名称（1–64 字） |
| `barcodes` | str[] | 是 | 册条码列表（1–200，去重保序） |
| `due_on` | date | 否 | 应还日期；缺省为今天 + 30 天 |
| `note` | str | 否 | 备注（≤256 字） |

校验失败返回 400：条码不存在、跨库、册不在架（已注销/遗失/停流通）、册已被个人借阅
或另一张在借整班单占用。

响应（单据详情，含册明细）：

```json
{
  "id": 1,
  "library_id": 1,
  "class_name": "三年级1班",
  "note": "图书角",
  "status": "ACTIVE",
  "due_on": "2027-01-19",
  "loaned_at": "2026-12-20T00:00:00+00:00",
  "returned_at": null,
  "item_count": 4,
  "returned_count": 0,
  "created_by": "admin",
  "items": [
    {"id": 1, "holding_id": 12, "record_id": 9, "barcode": "BC000012",
     "title": "书目1", "call_no": "I247.1/1", "status": "ACTIVE", "returned_at": null}
  ]
}
```

### 2. 单据列表

`GET /api/circulation/class-loans`

查询参数：`status`（`ACTIVE` / `RETURNED`，可选）、`library_id`、`page`（≥1）、
`page_size`（1–200，缺省 50）。响应 `{ "items": [...], "page", "page_size" }`，
列表项不含 `items` 明细。

### 3. 单据详情

`GET /api/circulation/class-loans/{order_id}`：返回单据 + `items` 明细（结构同上）。

### 4. 整班归还

`POST /api/circulation/class-loans/{order_id}/return`：在册册全部置已还，单据结清；
已结清的单据重复调用为幂等返回。

### 5. 单册归还

`POST /api/circulation/class-loans/{order_id}/items/{item_id}/return`：归还某一册；
整单无在册册后单据自动结清。`returned_count` 实时统计已还册数。

### 6. 清单导出（可打印）

`GET /api/circulation/class-loans/{order_id}/export`：xlsx 下载，工作表「借阅清单」含
序号、条码、题名、索书号、状态、归还时间，末行为合计（已还/总册数）。响应头
`X-Count` 为明细行数。

## 口径与约束

- **两套台账互斥**：一册同时只能处于「个人 ACTIVE 借阅」或「整班单 ACTIVE 明细」之一；
  部分唯一索引 `uq_class_loan_items_active_holding` 兜底防重。
- **快照冗余**：明细落条码、题名、索书号；馆藏/书目后续被删，单据仍可独立读懂
  （与 `loans` 同一口径）。
- **不写馆藏状态**：外借期间不改 `holdings.status`，在册册数统计口径与个人借阅一致。
- **不产生罚款/赔偿**：整班单目前不接入罚款规则；逾期仅在单据详情与应还日期上体现。

## 测试

`backend/tests/test_class_loan.py`：借出落单与快照、重复占用拒绝、整班归还、单册归还
与自动结清、不在架/不存在条码拒绝、导出 xlsx 魔数与 `X-Count`。

## 已知限制（后续可补）

- 未绑定班级读者名单（谁在班上由馆员登记班级名，不校验读者身份）。
- 未接入续借；需要时可在单据维度加续借天数与次数限制。
- 清单导出为基础表式，未做打印排版（列宽、页眉、签章位）。
