/**
 * 全局检索 / 命令面板的数据层。
 *
 * 复用现有馆员接口，不新增后端端点：
 *   - 书目：`GET /records`（参数与 legacy/RecordList.vue 列表一致）
 *   - 读者：`GET /readers`（参数与 admin/views/Readers.vue 列表一致）
 *
 * 搜索历史存 localStorage，最多保留 8 条，按最近使用排序。
 */
import { get } from './api'

export interface RecordHit {
  id: number
  title: string | null
  author: string | null
  isbn: string | null
  barcodes: string[]
}

export interface ReaderHit {
  id: number
  name: string
  card_no: string
  reader_type_label: string
  class_name: string | null
  status_label: string
}

interface RecordListResp {
  total: number
  items: RecordHit[]
}

interface ReaderListResp {
  total: number
  items: ReaderHit[]
}

/** 书目检索：题名 / ISBN / 条码关键字。 */
export async function searchCatalog(query: string): Promise<RecordHit[]> {
  const resp = await get<RecordListResp>('/records', {
    q: query.trim() || undefined,
    page: 1,
    page_size: 8,
  })
  return resp.items || []
}

/** 读者检索：姓名 / 借书证号关键字。 */
export async function searchReader(query: string): Promise<ReaderHit[]> {
  const resp = await get<ReaderListResp>('/readers', {
    q: query.trim() || undefined,
    page: 1,
    page_size: 8,
  })
  return resp.items || []
}

/* ---------------- 搜索历史（localStorage，最多 8 条） ---------------- */

const HISTORY_KEY = 'jianji.search.history'
const HISTORY_MAX = 8

export function loadSearchHistory(): string[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((item): item is string => typeof item === 'string')
      .map((item) => item.trim())
      .filter(Boolean)
      .slice(0, HISTORY_MAX)
  } catch {
    return []
  }
}

/** 把一条查询写入历史：去重后置顶，超长截断；返回最新历史列表。 */
export function pushSearchHistory(query: string): string[] {
  const q = query.trim()
  const history = loadSearchHistory()
  const next = q
    ? [q, ...history.filter((item) => item !== q)].slice(0, HISTORY_MAX)
    : history
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(next))
  } catch {
    /* 存储不可用（隐私模式等）时静默忽略，不阻断检索 */
  }
  return next
}

export function clearSearchHistory(): void {
  try {
    localStorage.removeItem(HISTORY_KEY)
  } catch {
    /* 忽略 */
  }
}
