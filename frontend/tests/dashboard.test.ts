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
    // HIG 视觉层级：顶部概览有独立标题，首张核心 KPI 作为主卡，其余三张为次级卡片。
    expect(w.find('.dash-overview-title').text()).toBe('今日概览')
    const statCards = w.findAll('.stat-card')
    expect(statCards).toHaveLength(4)
    expect(statCards[0].classes()).toContain('stat-card--lead')
    expect(statCards.slice(1).every((card) => !card.classes().includes('stat-card--lead'))).toBe(true)
    // 1080P 排版专项：工作台不再渲染「新书上架」卡片，避免三列底卡被挤到第二屏。
    expect(w.find('.dash-new-card').exists()).toBe(false)
    expect(w.text()).not.toContain('新书上架')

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

  it('编目待办卡片渲染后端真实下发的 catalog_todos / catalog_kpis，缺字段时优雅空态', async () => {
    const data: any = payload()
    data.catalog_kpis = { today_titles: 4, month_titles: 37 }
    data.catalog_todos = [
      { kind: 'missing_barcode', label: '缺条码', count: 2, detail: '记录没有任何条码非空的馆藏，需补册或注销', link: '/admin/inspect' },
      { kind: 'running_import', label: '导入进度', count: 1, detail: '后台导入任务进行中，完成后自动刷新', link: '/admin/io' },
    ]
    api.get.mockResolvedValue(data)
    const w = mountPage()
    await flushPromises()
    const card = w.find('.catalog-todo-card')
    expect(card.exists()).toBe(true)
    const text = card.text()
    expect(text).toContain('今日编目 · 种')
    expect(text).toContain('37')
    expect(text).toContain('缺条码')
    expect(text).toContain('2 项 · 记录没有任何条码非空的馆藏')
    expect(text).toContain('导入进度')
    expect(card.findAll('.reminder-item')).toHaveLength(2)
    expect(card.text()).not.toContain('暂无编目待办')

    // 后端没下发新字段（旧响应 / 结构缺失）→ 空态，不报错
    w.unmount()
    wrapper = null
    dashboardState.data = null
    api.get.mockResolvedValue(payload())
    const w2 = mountPage()
    await flushPromises()
    const empty = w2.find('.catalog-todo-card')
    expect(empty.text()).toContain('暂无编目待办')
    expect(empty.text()).toContain('当前图书库没有缺条码')
  })
})
