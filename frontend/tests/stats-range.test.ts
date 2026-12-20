import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({ get: vi.fn(), download: vi.fn() }))
vi.mock('../src/lib/api', () => api)
const toast = vi.hoisted(() => ({ toastError: vi.fn() }))
vi.mock('../src/lib/toast', () => toast)
const libraries = vi.hoisted(() => ({
  libraryState: { items: [], currentId: null as number | null },
}))
vi.mock('../src/stores/libraries', () => libraries)

const { default: Stats } = await import('../src/admin/views/Stats.vue')

const OVERVIEW = {
  currency: 'CNY',
  libraries: [{
    id: 1, name: '测试图书库', title_count: 7, copy_count: 12, titles_with_holding: 6,
    amount: 100, copy_amount: 200, withdrawn_copy_count: 1,
  }],
  total: {
    title_count: 7, copy_count: 12, titles_with_holding: 6,
    amount: 100, copy_amount: 200, withdrawn_copy_count: 1,
  },
}

let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  api.get.mockImplementation((url: string) => {
    if (url === '/stats/overview') return Promise.resolve(OVERVIEW)
    return Promise.resolve({ from: null, to: null, currency: 'CNY', rows: [], total: { title_count: 0, copy_count: 0, amount: 0, copy_amount: 0, operator_count: 0 } })
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountPage() {
  wrapper = mount(Stats, { global: { stubs: { AppIcon: true, ConfirmDialog: true } } })
  await flushPromises()
  return wrapper
}

describe('统计页日期区间校验', () => {
  it('挂载后加载概览并渲染分馆数据', async () => {
    const w = await mountPage()
    expect(api.get).toHaveBeenCalledWith('/stats/overview', { library_id: undefined })
    expect(w.text()).toContain('测试图书库')
    expect(w.text()).toContain('12')
  })

  it('自定义区间起止倒置时提示错误、禁用查询与导出且不发起工作量请求', async () => {
    const w = await mountPage()
    const select = w.find('select[aria-label="统计口径"]')
    await select.setValue('custom')
    await flushPromises()

    const from = w.find('input[aria-label="开始日期"]')
    const to = w.find('input[aria-label="结束日期"]')
    await from.setValue('2026-12-20')
    await to.setValue('2026-12-01')
    await flushPromises()

    expect(w.find('.stats-date-error').text()).toContain('开始日期不能晚于结束日期')
    expect(w.find('.stats-date-error').attributes('role')).toBe('alert')
    for (const btn of [...w.findAll('.stats-workload-tools button')]) {
      expect(btn.attributes('disabled')).toBeDefined()
    }
    const workloadCalls = api.get.mock.calls.filter((call) => call[0] === '/stats/workload')
    expect(workloadCalls.length).toBe(0)
  })
})
