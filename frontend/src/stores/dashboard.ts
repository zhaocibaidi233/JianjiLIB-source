import { reactive } from 'vue'
import { get } from '../lib/api'
import { libraryState } from './libraries'

export interface DashboardKpis {
  today_borrowed: number
  yesterday_borrowed: number
  today_returned: number
  yesterday_returned: number
  active_loans: number
  overdue: number
  readers_active: number
  reader_total: number
  collection_copies: number
  title_count: number
}

export interface TrendPoint {
  date: string
  borrowed: number
  returned: number
}

export interface CollectionRow {
  key: string
  label: string
  titles: number
  copies: number
  percent: number
}

export interface DashboardTodo {
  kind: string
  label: string
  count: number
  detail: string
  link: string
}

export interface OverdueItem {
  loan_id: number
  record_id: number
  title: string
  reader_id: number
  reader_name: string | null
  reader_card_no: string | null
  due_on: string
  days_late: number
}

export interface BookBrief {
  record_id: number
  title: string
  author: string | null
  class_no: string | null
  available_copies: number
  loans_30d?: number
  created_at?: string | null
}

/** 编目待办条目（后端 /dashboard 可选下发；缺省前端给 graceful 占位）。 */
export interface CatalogTodo {
  kind: string
  label: string
  count: number
  detail: string
  link: string
}

export interface DashboardData {
  library: { id: number; name: string } | null
  today: string
  kpis: DashboardKpis
  trend: TrendPoint[]
  collection: { total: number; rows: CollectionRow[] }
  todos: DashboardTodo[]
  overdue_items: OverdueItem[]
  hot_books: BookBrief[]
  new_books: BookBrief[]
  /** 编目待办视图（可选）：今日/本月编目量、缺条码/分类号、质检失败、导入进度、查重与冲突、套录源连通性 */
  catalog_todos?: CatalogTodo[]
  catalog_kpis?: { today_titles: number; month_titles: number }
}

/** 工作台数据短缓存时长（毫秒）：45s 内再次进入工作台不重复请求。 */
export const DASHBOARD_CACHE_TTL_MS = 45_000

export const dashboardState = reactive({
  data: null as DashboardData | null,
  loading: false,
  error: '',
})

let inflight: Promise<void> | null = null
let lastLibraryId: number | null = null
/** 最近一次成功拉取完成的时间戳（Date.now()）；过期后再进入工作台重新请求。 */
let lastLoadedAt = 0

/** 当前缓存是否仍在有效期内（未 force、同图书库、数据存在且未超过 TTL）。 */
function isCacheFresh(libraryId: number | null): boolean {
  return (
    Boolean(dashboardState.data) &&
    lastLibraryId === libraryId &&
    Date.now() - lastLoadedAt < DASHBOARD_CACHE_TTL_MS
  )
}

export async function loadDashboard(force = false): Promise<void> {
  const libraryId = libraryState.currentId
  if (!force && isCacheFresh(libraryId)) return
  if (inflight) {
    await inflight
    if (!force && isCacheFresh(libraryId)) return
  }
  dashboardState.loading = true
  dashboardState.error = ''
  inflight = (async () => {
    try {
      dashboardState.data = await get<DashboardData>(
        '/dashboard',
        libraryId ? { library_id: libraryId } : undefined,
      )
      lastLibraryId = libraryId
      lastLoadedAt = Date.now()
    } catch (error) {
      dashboardState.error = error instanceof Error ? error.message : '工作台数据加载失败'
    } finally {
      dashboardState.loading = false
      inflight = null
    }
  })()
  return inflight
}

export function overdueCount(): number {
  return dashboardState.data?.kpis.overdue ?? 0
}

/**
 * 退出登录时清空工作台短缓存：公用电脑上下一位馆员不应看到前人的 KPI、
 * 逾期名单与新书榜（见 lib/auth.ts::logout）。
 */
export function resetDashboardCache(): void {
  dashboardState.data = null
  dashboardState.error = ''
  dashboardState.loading = false
  inflight = null
  lastLibraryId = null
  lastLoadedAt = 0
}
