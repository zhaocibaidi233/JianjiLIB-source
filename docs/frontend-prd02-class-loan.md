# PRD-02 整班借阅 · 前端归档

> 范围：仅前端 `frontend/**` 与本档案；后端契约见 `docs/backend-class-loan.md`、
> 路由实现 `backend/app/api/class_loan.py`（前缀 `/circulation/class-loans`，挂在 `/api` 下）。
> 校验命令：`npm run typecheck`、`npx vitest run`、`npm run build`。

## 1. 接口对应

| 前端调用 | 后端端点 | 用途 |
| --- | --- | --- |
| `GET /circulation/class-loans` | `GET /api/circulation/class-loans` | 单据列表，参数 `status`（`ACTIVE`/`RETURNED`）、`page`、`page_size`、`library_id` |
| `GET /circulation/class-loans/{id}` | `GET /api/circulation/class-loans/{id}` | 单据明细（含逐册条目与归还状态） |
| `POST /circulation/class-loans` | `POST /api/circulation/class-loans` | 新建借阅单：`class_name`、`barcodes[]`、`due_on?`、`note?` |
| `POST /circulation/class-loans/{id}/return` | `POST /api/circulation/class-loans/{id}/return` | 整班归还 |
| `POST /circulation/class-loans/{id}/items/{item_id}/return` | 同名 | 逐册归还 |
| `download(/circulation/class-loans/{id}/export)` | `GET /api/circulation/class-loans/{id}/export` | 清单 xlsx，文件名带班级与单号 |

模块权限：`circulation`（GET 只读之外的动作沿用既有后台鉴权口径）。

## 2. 页面与导航

- 视图：`frontend/src/admin/views/ClassLoans.vue`（546 行，含样式）。
- 路由：`router.ts` 懒加载，路径 `/admin/class-loans`，meta `module: 'circulation'`。
- 侧栏：`nav.ts` 归入「流通服务」分组（图标 `batch`）；同步登记 `CIRCULATION_PREFIXES`
  与 `boardHome()` 的流通板块落点，保证板块归属与切换落点正确。

## 3. 功能要点

### 3.1 列表

- 状态筛选：全部 / 在借 / 已归还；切换后带 `status` 重新请求。
- 行展示：单号、班级 / 图书角（备注副行）、册数进度（已还/总）、应还日期、借出日期、状态。
- 分页：后端列表响应不含 `total`，页内用上一页 / 下一页 + 页码展示；单页 50 条，
  满页才出现「下一页」。

### 3.2 新建借阅单

- 表单字段：班级 / 图书角名称（必填）、应还日期（可空，缺省后端 +30 天）、备注、
  馆藏条码（多行或空格 / 逗号 / 分号分隔）。
- 条码解析：自动去重保序，最多 200 册；输入框下方实时显示已识别条码数。
- 提交后成单，自动打开该单明细；列表同步刷新。

### 3.3 明细与归还

- 明细元信息：状态、册数进度、应还 / 借出日期、登记人。
- 逐册归还：条目行「归还本册」→ 单册归还端点；已还条目显示「已还」。
- 整班归还：经确认弹窗后调用整单归还端点；归还中按钮禁用防重复提交。
- 清单导出：`download` 调导出端点，文件名 `整班借阅清单-<班级>-<单号>.xlsx`。

## 4. 测试与构建

测试文件：`frontend/tests/class-loans.test.ts`（7 例）。覆盖：

1. 列表渲染与册数进度；
2. 状态筛选带 `status` 重新请求；
3. 新建成单：条码去重保序、请求体正确、明细打开；
4. 逐册归还端点；
5. 整班归还经确认弹窗后调用整单端点；
6. 清单导出端点与文件名；
7. 空列表空态。

校验结果（收尾时）：`typecheck` 通过；`npx vitest run` 44 文件 / 321 例通过；
`npm run build` 成功。

## 5. 遗留与后续建议

- 摄像头扫码入口未接：本期为手输 / 粘贴条码；如需现场扫码，可在条码框旁接
  `getUserMedia` + 条码解码（或复用既有扫码能力），后端接口不变。
- 后端列表响应暂不返回 `total`，分页仅能上一页 / 下一页；若后续要跳页，需后端补总数。
- 打印版式：本期以 xlsx 清单导出为准；后端备注里的打印视图尚未提供，前端不单独做。
- 整班借阅单的续借 / 逾期提示口径与散借一致；后续如要按班级催还，再评估入口。
