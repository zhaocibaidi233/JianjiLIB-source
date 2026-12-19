/**
 * ISBN 校验位前端**软预检**：只给提示，不拦截保存、不改数据、不参与字段同步。
 *
 * 算法与后端 `backend/app/core/isbn.py` 保持一致：
 * - ISBN-10：各位加权 10…1，末位可为 X（=10），模 11 为 0；
 * - ISBN-13：奇偶位加权 1 / 3，模 10 为 0。
 */

const CLEAN_RE = /[^0-9Xx]/g

/** 归一化：去连字符/空格并转大写；仅 10 / 13 位保留，其余返回 null。 */
function normalize(raw: string): string | null {
  const d = (raw ?? '').replace(CLEAN_RE, '').toUpperCase()
  return d.length === 10 || d.length === 13 ? d : null
}

/**
 * ISBN-10 校验：去连字符/空格后必须 10 位；末位可为 X，其余位必须是数字；
 * 加权和模 11 为 0。含非法字符或长度不符返回 false。
 */
export function isValidIsbn10(raw: string): boolean {
  const d = normalize(raw)
  if (!d || d.length !== 10) return false
  let s = 0
  for (let i = 0; i < 10; i++) {
    const c = d[i]
    if (c === 'X') {
      if (i !== 9) return false // X 只能是末位校验位
      s += 10
    } else if (c >= '0' && c <= '9') {
      s += Number(c) * (10 - i)
    } else {
      return false
    }
  }
  return s % 11 === 0
}

/** ISBN-13 校验：去连字符/空格后必须 13 位纯数字，奇偶加权 1 / 3，末位满足模 10。 */
export function isValidIsbn13(raw: string): boolean {
  const d = normalize(raw)
  if (!d || d.length !== 13 || !/^\d{13}$/.test(d)) return false
  let s = 0
  for (let i = 0; i < 12; i++) s += Number(d[i]) * (i % 2 === 0 ? 1 : 3)
  return (10 - (s % 10)) % 10 === Number(d[12])
}

export interface IsbnCheckProblem {
  kind: 'isbn10' | 'isbn13'
  message: string
}

/**
 * 软预检入口：
 * - 输入已是 10 / 13 位、字符合法，但校验位不符 → 返回提示文案；
 * - 合法、不完整、长度或字符不符 → 返回 null（不提示、不拦截）。
 */
export function isbnCheckProblem(raw: string): IsbnCheckProblem | null {
  const d = normalize(raw)
  if (!d) return null
  if (d.length === 10) {
    return isValidIsbn10(d)
      ? null
      : { kind: 'isbn10', message: 'ISBN 校验位与标准不符，请核对；不影响保存' }
  }
  return isValidIsbn13(d)
    ? null
    : { kind: 'isbn13', message: 'ISBN 校验位与标准不符，请核对；不影响保存' }
}
