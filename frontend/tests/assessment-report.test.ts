import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

/**
 * PRD-01 达标评估报表前端回归。
 * 覆盖：六指标渲染（百分比 / 册/人 / 空值「—」）、选年重新请求、书库筛选、
 * 导出按钮调用 download 并带年份文件名、分类占比空态保护。
 */
const api = vi.hoisted(() => ({
  get: vi.fn(),
  download: vi.fn(),
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : '读取失败'),
}))

vi.mock('../src/lib/api', () => api)

const libraries = vi.hoisted(() => ({
  libraryState: { items: [] as Array<{ id: number; name: string }>, loaded: false, currentId: null as number | null },
  loadLibraries: vi.fn(),
  setCurrentLibrary: vi.fn(),
}))
vi.mock('../src/stores/libraries', async () => {
  const { reactive } = await import('vue')
  libraries.libraryState = reactive({ items: [] as Array<{ id: number; name: string }>, loaded: false, currentId: null as number | null })
  libraries.setCurrentLibrary = vi.fn((id: number | null) => {
    libraries.libraryState.currentId = id
  })
  return libraries
})

const REPORT = {
  year: 2026,
  library_id: null,
  generated_at: '2026-12-20T00:00:00+00:00',
  window: { start: '2026-01-01T00:00:00+08:00', end: '2027-01-01T00:00:00+08:00' },
  counts: {
    stock_copies: 1300, active_readers: 400, titles: 320, new_copies_year: 120,
    loans_year: 740, borrowers_year: 240, withdrawn_year: 20, lost_year: 5, stock_begin_approx: 1325,
  },
  metrics: {
    copies_per_reader: {
      label: '生均藏书量', value: 3.25, unit: '册/人',
      numerator: { stock_copies: 1300 }, denominator: { active_readers: 400 },
      definition: '生均藏书量 = 当前在架馆藏总册数 ÷ 在册读者数（暂停借阅仍计入在册；单位：册/人）。',
    },
    new_copies_year: {
      label: '年度新增', value: 120, unit: '册',
      numerator: { new_copies_year: 120 }, denominator: {},
      definition: '年度新增 = 统计年度内入藏（acquired_at）的馆藏册数；入藏日期缺失的历史册不计入。',
    },
    circulation_rate: {
      label: '流通率', value: 0.57, unit: '册次/册',
      numerator: { loans_year: 740 }, denominator: { stock_copies: 1300 },
      definition: '流通率 = 年度借出册次 ÷ 当前在架馆藏总册数（单位：册次/册；借出台账含已归还与遗失记录，按借出时间计）。',
    },
    reader_borrow_rate: {
      label: '读者借阅率', value: 0.6, unit: '比例',
      numerator: { borrowers_year: 240 }, denominator: { active_readers: 400 },
      definition: '读者借阅率 = 年度有借阅记录的读者数 ÷ 在册读者数（比例，非百分比）。',
    },
    copies_per_reader_loan: {
      label: '人均借阅册次（参考）', value: null, unit: '册次/人',
      numerator: { loans_year: 740 }, denominator: { active_readers: 0 },
      definition: '人均借阅册次（参考）= 年度借出册次 ÷ 在册读者数（单位：册次/人）。',
    },
    withdrawal_rate: {
      label: '剔旧率', value: null, unit: '比例',
      numerator: { withdrawn_year: 20 }, denominator: { stock_begin_approx: 0 },
      definition: '剔旧率 = 年度剔旧/注销册数（WITHDRAWN，不含遗失）÷ 年初馆藏册数；年初馆藏无快照，按「当前在架 + 本年剔旧 + 本年遗失」近似，遗失册数单列备查。',
    },
  },
  class_share: {
    total_copies: 1300,
    rows: [
      { key: 'I', label: '文学', titles: 120, copies: 600, percent: 46.2 },
      { key: 'K', label: '历史、地理', titles: 80, copies: 320, percent: 24.6 },
    ],
  },
  definitions: {
    copies_per_reader: '生均藏书量 = 当前在架馆藏总册数 ÷ 在册读者数（暂停借阅仍计入在册；单位：册/人）。',
    new_copies_year: '年度新增 = 统计年度内入藏（acquired_at）的馆藏册数；入藏日期缺失的历史册不计入。',
    circulation_rate: '流通率 = 年度借出册次 ÷ 当前在架馆藏总册数（单位：册次/册）。',
    reader_borrow_rate: '读者借阅率 = 年度有借阅记录的读者数 ÷ 在册读者数（比例，非百分比）。',
    copies_per_reader_loan: '人均借阅册次（参考）= 年度借出册次 ÷ 在册读者数（单位：册次/人）。',
    withdrawal_rate: '剔旧率 = 年度剔旧/注销册数（WITHDRAWN，不含遗失）÷ 年初馆藏册数；年初馆藏无快照，按近似口径。',
  },
}

const { default: Assessment } = await import('../src/admin/views/Assessment.vue')

let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  libraries.libraryState.items = [{ id: 1, name: '默认图书库' }]
  libraries.libraryState.currentId = null
  api.get.mockResolvedValue(REPORT)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountPage() {
  wrapper = mount(Assessment, {
    global: {
      stubs: { AppIcon: true },
    },
  })
  await flushPromises()
  return wrapper
}

describe('达标评估报表', () => {
  it('挂载后渲染六个指标卡片，比例按百分比展示，空值显示「—」', async () => {
    const w = await mountPage()
    expect(api.get).toHaveBeenCalledWith('/stats/assessment', {
      year: new Date().getFullYear(),
      library_id: undefined,
    })

    const text = w.text()
    expect(text).toContain('生均藏书量')
    expect(text).toContain('3.25')
    expect(text).toContain('120')
    expect(text).toContain('0.57')
    expect(text).toContain('60.0%')
    // 分母为 0 的两个指标 value 为 null → 「—」
    expect(text).toContain('—')
    expect(w.findAll('.assessment-kpi')).toHaveLength(6)
  })

  it('切换年度后按新年度重新请求，年份带入导出文件名', async () => {
    const w = await mountPage()
    const yearSelect = w.find('select[aria-label="统计年度"]')
    await yearSelect.setValue('2025')
    await flushPromises()

    expect(api.get).toHaveBeenLastCalledWith('/stats/assessment', {
      year: 2025,
      library_id: undefined,
    })

    const exportBtn = w.findAll('button').find((b) => b.text().includes('导出 Excel'))
    await exportBtn!.trigger('click')
    await flushPromises()

    expect(api.download).toHaveBeenCalledWith(
      '/stats/assessment/export',
      { year: 2025, library_id: undefined },
      '达标评估报表-2025年.xlsx',
    )
  })

  it('选择图书库后写入当前库并带上 library_id 请求', async () => {
    const w = await mountPage()
    const libSelect = w.find('select[aria-label="图书库"]')
    await libSelect.setValue('1')
    await flushPromises()

    expect(libraries.setCurrentLibrary).toHaveBeenCalledWith(1)
    expect(api.get).toHaveBeenLastCalledWith('/stats/assessment', {
      year: new Date().getFullYear(),
      library_id: 1,
    })
  })

  it('分类占比表展示大类 / 种数 / 册数 / 占比，点击表头可三态排序', async () => {
    const w = await mountPage()
    const rows = w.findAll('table tbody tr')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('文学')
    expect(rows[0]!.text()).toContain('46.2%')

    const sortBtn = w.find('.assessment-sort-btn')
    // 第一击：降序，文学（46.2%）仍在首行
    await sortBtn.trigger('click')
    await flushPromises()
    expect(w.find('table tbody tr')!.text()).toContain('文学')

    // 第二击：升序，首行换成历史、地理（24.6%）——断言排序确实生效，而不是前后同一条
    await sortBtn.trigger('click')
    await flushPromises()
    const ascRows = w.findAll('table tbody tr')
    expect(ascRows[0]!.text()).toContain('历史、地理')
    expect(ascRows[1]!.text()).toContain('文学')
  })

  it('分类占比为空时展示空态文案，空值指标不崩溃', async () => {
    api.get.mockResolvedValue({
      ...REPORT,
      class_share: { total_copies: 0, rows: [] },
      metrics: {},
    })
    const w = await mountPage()
    expect(w.text()).toContain('当前条件下没有分类占比数据')
    expect(w.findAll('.assessment-kpi')).toHaveLength(0)
  })

  it('读取失败展示错误态并可重新加载', async () => {
    api.get.mockRejectedValue(new Error('网络异常'))
    const w = await mountPage()
    expect(w.text()).toContain('无法读取达标评估报表')
    expect(w.text()).toContain('网络异常')

    api.get.mockResolvedValue(REPORT)
    const retryBtn = w.findAll('button').find((b) => b.text().includes('重新加载'))
    await retryBtn!.trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(2)
  })
})
