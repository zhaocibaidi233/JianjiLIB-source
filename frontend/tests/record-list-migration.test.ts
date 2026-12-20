import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

/**
 * FE-09 收尾：RecordList 从 el-table / el-input / el-select 迁到共享组件
 * （TableState / ThSort / PagerBar / ColumnPicker / 原生 input/select/button）。
 * 本文件覆盖迁移后必须不变的核心行为：行渲染、勾选与批量条、表头排序、
 * 检索触发、空态区分（data / filter）、跨页全选口径。
 */
const api = vi.hoisted(() => ({
  http: { get: vi.fn() },
  listRecords: vi.fn(),
  recordFacets: vi.fn(),
  batchDeleteRecords: vi.fn(),
  apiErrorText: (e: unknown, what = '加载记录') =>
    e instanceof Error ? e.message : `${what}失败`,
}))
vi.mock('../src/legacy/api', () => api)
vi.mock('../src/stores/libraries', () => ({
  setCurrentLibrary: vi.fn(),
  libraryState: { items: [], loaded: false },
}))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), info: vi.fn(), error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: vi.fn() },
}))

const { default: RecordList } = await import('../src/legacy/views/RecordList.vue')

const LIB = [{ id: 1, name: '默认图书库', record_count: 2 }]
const ROWS = [
  { id: 11, title: '原书名', author: '张三', isbn: '9780000000000',
    barcodes: ['00000001'], active_count: 1, total_count: 1 },
  { id: 12, title: '另一册', author: '李四', isbn: '9781111111111',
    barcodes: ['00000002', '00000003'], active_count: 2, total_count: 2 },
]

let wrapper: ReturnType<typeof shallowMount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  sessionStorage.clear()
  api.http.get.mockResolvedValue({ data: LIB })
  api.recordFacets.mockResolvedValue({ sources: [], operators: [] })
  api.listRecords.mockResolvedValue({ items: ROWS, total: ROWS.length })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountList() {
  wrapper = shallowMount(RecordList, {
    global: {
      config: { warnHandler: () => {} },
      mocks: { $router: { push: vi.fn() } },
      stubs: {
        PageHeader: true,
        TransferDialog: true,
        LibraryManageDialog: true,
        // 共享表格组件保留真实实现，便于断言排序 / 空态 / 勾选
        PagerBar: false,
        TableState: false,
        ThSort: false,
        ColumnPicker: false,
        AppIcon: false,
      },
    },
  })
  await flushPromises()
  return wrapper
}

function dataRows(w: NonNullable<typeof wrapper>) {
  return w.findAll('table tbody tr').filter(tr => !tr.classes('table-state')
    && !tr.classes('skeleton-row-cells'))
}

describe('RecordList 共享组件迁移回归', () => {
  it('挂载后按接口渲染两行记录，批量条显示当前条件条数', async () => {
    const w = await mountList()
    expect(api.listRecords).toHaveBeenCalled()
    expect(dataRows(w)).toHaveLength(2)
    expect(w.text()).toContain('原书名')
    expect(w.text()).toContain('另一册')
    expect(w.text()).toContain('当前条件共 2 条')
    // 复本数只由 ISBN 列的 ×N 胶囊表达，条码后不再重复「（等 N 册）」撑高行。
    expect(dataRows(w)[1]!.find('.bc-copies').text()).toBe('×2')
    expect(w.text()).not.toContain('（等 2 册）')
  })

  it('勾选一行后批量条给出已选计数，并出现打印书标 / 转库 / 批量删除入口', async () => {
    const w = await mountList()
    const rows = dataRows(w)
    await rows[0]!.find('input.row-check').trigger('change')
    expect(w.text()).toContain('已勾选 1 条')
    const buttons = w.findAll('button').map(b => b.text())
    expect(buttons).toContain('打印书标')
    expect(buttons).toContain('转库')
    expect(buttons.some(t => t.startsWith('批量删除'))).toBe(true)
  })

  it('表头全选勾选当前页两行，取消则清空选择', async () => {
    const w = await mountList()
    const headCheck = w.find('th.th-check input.row-check')
    await headCheck.trigger('change')
    expect(w.text()).toContain('已勾选 2 条')
    await headCheck.trigger('change')
    expect(w.text()).toContain('当前条件共 2 条')
  })

  it('点表头排序按三态循环重查，回到第 1 页并带上 sort/order', async () => {
    const w = await mountList()
    const sortBtn = w.findAll('th').find(th =>
      th.find('button.th-sort').exists() && th.text().includes('题名'))
    expect(sortBtn).toBeTruthy()
    await sortBtn!.find('button.th-sort').trigger('click')
    let last = api.listRecords.mock.calls.at(-1)![0]
    expect(last.sort).toBe('title')
    expect(last.order).toBe('asc')
    expect(last.page).toBe(1)
    // 再点一次：升序 → 降序
    await sortBtn!.find('button.th-sort').trigger('click')
    last = api.listRecords.mock.calls.at(-1)![0]
    expect(last.sort).toBe('title')
    expect(last.order).toBe('desc')
  })

  it('综合检索框回车按关键词重查', async () => {
    const w = await mountList()
    const input = w.find('input[aria-label="综合检索（题名 / 拼音首字母 / 条码）"]')
    await input.setValue('三体')
    await input.trigger('keydown.enter.prevent')
    expect(api.listRecords).toHaveBeenLastCalledWith(expect.objectContaining({
      q: '三体', page: 1,
    }))
  })

  it('无数据空态与被筛选挡住空态文案区分', async () => {
    api.listRecords.mockResolvedValue({ items: [], total: 0 })
    const w = await mountList()
    expect(w.text()).toContain('书库还没有记录')

    const input = w.find('input[aria-label="综合检索（题名 / 拼音首字母 / 条码）"]')
    await input.setValue('不存在的书')
    await input.trigger('keydown.enter.prevent')
    await flushPromises()
    expect(w.text()).toContain('当前没有符合条件的记录')
    expect(w.text()).toContain('清除筛选')
  })

  it('跨页全选后批量条标注「跨页」，打印书标入口禁用（没有具体册）', async () => {
    const w = await mountList()
    const selectAll = w.findAll('button').find(b => b.text().startsWith('全选筛选结果'))
    expect(selectAll).toBeTruthy()
    await selectAll!.trigger('click')
    expect(w.text()).toContain('已选全部 2 条')
    expect(w.text()).toContain('跨页')
    const printBtn = w.findAll('button').find(b => b.text().includes('打印书标'))
    expect(printBtn!.attributes('disabled')).toBeDefined()
  })
})
