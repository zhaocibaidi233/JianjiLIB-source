/**
 * ISBD 标点在**展示层**的剥离规则。
 *
 * CNMARC 的 ISBD 标点归属**前一个子字段的末尾**：
 *   `200 $a红楼梦 /$f曹雪芹著`  → `$a` 存 `"红楼梦 / "`
 *   `200 $a中国哲学史 :$e先秦卷` → `$a` 存 `"中国哲学史 : "`
 * 后端 `core/isbd.py::unify_isbd` 按规范补这些尾标点，**数据本身是对的**。
 *
 * 但简编表单把「正题名 / 并列题名 / 副题名 / 分辑名 / 责任者」拆成独立输入框，
 * 此时标点在界面上是**冗余且误导**的——用户会以为 `/`、`=`、`,` 是题名的一部分。
 * 所以：**存储层遵循标准，展示层贴合 UI 语义**（入库时由清洗管线补回）。
 *
 * 尾标点只剥 ASCII 的 `:` `/`，与后端 `core/isbd.py::strip_isbd_tail` 保持一致；
 * 全角 `：`（如《北京：中轴线》）是题名内容，不剥。
 */

/** 200 子字段各自的 ISBD **前导**标点（展示层剥离用；存储层由后端统一）。 */
const ISBD_PREFIX: Record<string, string> = {
  d: '=',   // 并列题名
  h: '.',   // 分辑号
  i: ',',   // 分辑名
  e: ':',   // 副题名
  f: '/',   // 第一责任者
  g: ';',   // 其他责任者
}

/** 剥掉子字段末尾的 ISBD 标点与空白。 */
export function stripIsbdTail(v: string | null | undefined): string {
  let s = (v ?? '').replace(/\s+$/, '')
  while (s && (s.endsWith(':') || s.endsWith('/'))) {
    s = s.slice(0, -1).replace(/\s+$/, '')
  }
  return s
}

/**
 * 剥掉某子字段值**开头**的 ISBD 前导标点（含其后空白）。
 *
 * `code` 为 200 子字段代码（`d` 并列题名 `=` / `h` 分辑号 `.` / `i` 分辑名 `,` …）；
 * 查不到对应前导符时原样返回。
 */
export function stripIsbdPrefix(v: string | null | undefined, code?: string): string {
  let s = (v ?? '').trim()
  const pre = code ? ISBD_PREFIX[code] : undefined
  if (pre && s.startsWith(pre)) s = s.slice(pre.length).trim()
  return s
}

/**
 * 展示层一体剥离：先剥前导 ISBD 标点，再剥尾部标点。
 *
 * 供简编表单按子字段代码取值时调用；`code` 缺省只剥尾标点（向后兼容旧调用）。
 */
export function stripIsbdField(v: string | null | undefined, code?: string): string {
  return stripIsbdTail(stripIsbdPrefix(v, code))
}
