import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('../src/lib/api', () => api)

const libraries = vi.hoisted(() => ({
  libraryState: { items: [], currentId: null as number | null },
}))
vi.mock('../src/stores/libraries', () => libraries)

const { default: Dashboard } = await import('../src/admin/views/Dashboard.vue')
const { dashboardState } = await import('../src/stores/dashboard')

function payload() {
  return {
    library: { id: 1, name: '测试图书库' },
    today: '2026-12-20',
    kpis: {
      today_borrowed: 3,
      yesterday_borrowed: 1,
      today_returned: 2,
      yesterday_returned: 2,
      active_loans: 5,
      overdue: 1,
      readers_active: 8,
      reader_total: 10,
      collection_copies: 12,
      title_count: 7,
    },
    trend: [
      { date: '2026-12-19', borrowed: 1, returned: 2 },
      { date: '2026-12-20', borrowed: 3, returned: 2 },
    ],
    collection: {
      total: 8,
      rows: [
        { key: 'A', label: 'A 马列', titles: 1, copies: 4, percent: 50 },
        { key: 'I', label: 'I 文学', titles: 1, copies: 4, percent: 50 },
      ],
    },
    todos: [],
    overdue_items: [],
    hot_books: [],
    new_books: [],
  } as never
}

let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  dashboardState.data = null
  dashboardState.error = ''
  dashboardState.loading = false
  libraries.libraryState.currentId = null
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

function mountPage() {
  wrapper = mount(Dashboard, {
    global: {
      stubs: { RouterLink: { template: '<a><slot /></a>' }, AppIcon: true, BookCover: true, TrendChart: true },
    },
  })
  return wrapper
}

describe('工作台 Dashboard', () => {
  it('馆藏总量以 KPI collection_copies 为准，并支持手动刷新', async () => {
    api.get.mockResolvedValue(payload())
    const w = mountPage()
    await flushPromises()
    expect(api.get).toHaveBeenCalledWith('/dashboard', undefined)
    expect(w.find('.dash-toolbar').exists()).toBe(true)
    // 馆藏总量只认 KPI collection_copies（12）：定位到环形图中心数值，
    // 不再对整页文本做 toContain('12')——日期 2026-12-20 也含 "12"，会造成假绿灯。
    expect(w.find('.donut-center strong').text()).toBe('12')
    expect(w.find('.dash-toolbar').text()).toContain('2026-12-20')

    await w.find('.dash-toolbar button').trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(2)
  })

  it('加载失败时显示错误与重新加载按钮，重试成功后恢复内容', async () => {
    api.get.mockRejectedValueOnce(new Error('网络不可用')).mockResolvedValueOnce(payload())
    const w = mountPage()
    await flushPromises()
    expect(w.text()).toContain('工作台数据暂时读取失败')
    expect(w.text()).toContain('网络不可用')
    await w.find('.dash-error button').trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(2)
    expect(w.find('.donut-center strong').text()).toBe('12')
  })
})
