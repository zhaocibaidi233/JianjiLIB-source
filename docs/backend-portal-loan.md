# PRD-04 读者门户：自助扫码借还（后端部分）

> 路线图阶段 3 / PRD-04「读者门户 PWA + 借阅证二维码」。本文件覆盖后端可独立完成的部分：门户自助借书 / 还书接口。离线缓存、桌面安装（PWA manifest / Service Worker）、借阅证二维码展示属前端所有权。

## 权限与身份

- 门户前缀 `/api/portal/**` 在中间件层绕过馆员鉴权（沿用既有 `AuthMiddleware` 放行分支），身份由读者会话解析（`current_reader` → 读者 ORM）。
- 新端点声明 `@api(module="auth")`，与既有门户路由一致。
- 借书 / 还书校验**复用馆员台 `circulation.borrow` / `return_loan` 同一套规则**，门户不另开口子：停借读者、超额度、逾期未清、未缴罚款、馆藏不在架等都会被拦下。

## 接口契约

### 自助借书 `POST /api/portal/loans`

请求体：

```json
{ "barcode": "PB00001" }
```

- 条码须属于当前读者所在图书库；跨库 / 不存在 → `404 条码不存在或不属于当前图书库`。
- 规则校验失败（停借、达到上限、逾期等）→ `400`，`detail` 为规则文案。

响应 `200`：

```json
{
  "loan": {
    "id": 12,
    "reader_id": 3,
    "holding_id": 21,
    "record_id": 8,
    "barcode": "PB00001",
    "title": "门户书目1",
    "status": "active",
    "due_on": "2027-01-19",
    "returned_at": null,
    "fine_amount": null,
    "fine_status": null
  }
}
```

### 自助归还 `POST /api/portal/returns`

请求体：

```json
{ "barcode": "PB00001" }
```

- 只归还挂在**当前读者名下**的在册册；他人借阅或不在借 → `400 该册不在你名下借阅中`。
- 条码跨库 / 不存在 → `404`。
- 归还时已逾期 → `overdue: true`，并按当前规则快照计算罚款（沿用 `return_loan` 口径）。

响应 `200`：

```json
{
  "loan": { "status": "returned", "...": "..." },
  "overdue": false
}
```

## 口径与边界

- 借出 / 归还操作人记为 `portal`（与馆员台 `operator` 字段同源）。
- 门户借还不写整班借阅（`class_loans`）状态；个人 ACTIVE 借阅与整班 ACTIVE 明细互斥，由馆藏服务校验。
- 二维码扫码场景：前端拿到读者会话后，扫书条码调上述两个端点；后端不解析二维码内容（条码即馆藏条码）。
- 测试：`backend/tests/test_portal_loan.py`（4 项）：借还闭环、超额度拦截、归还他人借阅拦截、不存在条码拦截。

## 待协同（非后端独立范围）

- PWA 离线缓存、Service Worker、桌面安装与图标。
- 借阅证二维码生成 / 展示（可由读者卡号或会话令牌编码，前端决定编码方案）。
- 前端按当前 `backend/openapi.json` 重生成类型（`npm run gen:types`）。
