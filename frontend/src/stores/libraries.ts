import { reactive } from 'vue'
import { get } from '../lib/api'

export interface LibraryItem {
  id: number
  name: string
  note: string | null
  record_count?: number
  /** 该图书库实际生效的条码位数（按库设置优先，否则全局默认） */
  barcode_digits?: number[]
  /** 是否已单独设置过条码位数（false = 沿用全局默认） */
  barcode_digits_custom?: boolean
}

const LAST_LIBRARY_KEY = 'jianji.library'

export const libraryState = reactive({
  items: [] as LibraryItem[],
  loaded: false,
  loading: false,
  currentId: Number(localStorage.getItem(LAST_LIBRARY_KEY)) || null,
  error: '',
})

export function currentLibrary(): LibraryItem | null {
  return libraryState.items.find((item) => item.id === libraryState.currentId) || null
}

export function setCurrentLibrary(id: number | null) {
  libraryState.currentId = id
  if (id) localStorage.setItem(LAST_LIBRARY_KEY, String(id))
  else localStorage.removeItem(LAST_LIBRARY_KEY)
}

let inflight: Promise<void> | null = null

/**
 * 退出登录时清空图书库列表缓存与上次所选库：避免下一位馆员登录后仍挂在上一位
 * 选的库上（见 lib/auth.ts::logout）。
 */
export function resetLibrariesCache(): void {
  libraryState.items = []
  libraryState.loaded = false
  libraryState.loading = false
  libraryState.error = ''
  libraryState.currentId = null
  inflight = null
  try {
    localStorage.removeItem(LAST_LIBRARY_KEY)
  } catch {
    /* 存储不可用时忽略 */
  }
}

/**
 * 读取图书库列表。并发调用（外壳初始化 + 页面 setup 同时触发）复用同一个在途
 * Promise：调用方 await 之后一定拿到已填充的 items，而不是在 loading 时立刻返回。
 */
export function loadLibraries(force = false): Promise<void> {
  if (libraryState.loaded && !force) return Promise.resolve()
  if (inflight) return inflight
  libraryState.loading = true
  inflight = (async () => {
    try {
      const items = await get<LibraryItem[]>('/book-libraries')
      libraryState.items = items
      libraryState.loaded = true
      libraryState.error = ''
      if (!libraryState.currentId && items.length) {
        setCurrentLibrary(items[0].id)
      } else if (libraryState.currentId
        && !items.some((item) => item.id === libraryState.currentId)) {
        // 当前库被删除后不能继续指向它，否则后续请求会 404
        setCurrentLibrary(items[0]?.id ?? null)
      }
    } catch {
      libraryState.error = '无法读取图书库'
    } finally {
      libraryState.loading = false
      inflight = null
    }
  })()
  return inflight
}
