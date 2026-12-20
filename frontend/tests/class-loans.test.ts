import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

/**
 * PRD-02 整班借阅前端回归：列表 / 状态筛选 / 新建成单 / 逐册归还 /
 * 整班归还 / 清单导出。
 */
const api = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  download: vi.fn(),
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : '读取失败'),
}))
vi.mock('../src/lib/api', () => api)

const libraries = vi.hoisted(() => ({
  libraryState: { items: [], currentId: null },
  loadLibraries: vi.fn(),
  setCurrentLibrary: vi.fn(),
}))
vi.mock('../src/stores/libraries', () => libraries)

const ORDER = {
  id: 1,
  class_name: '三年级1班',
  note: '图书角',
  status: 'ACTIVE' as const,
  due_on: '2026-12-31',
  loaned_at: '2026-12-01T00:00:00',
  returned_at: null,
  item_count: 2,
  returned_count: 0,
  created_by: 'admin',
  items: [
    { id: 11, holding_id: 101, record_id: 201, barcode: 'BC001', title: '童话集', call_no: 'I1', status: 'ACTIVE', returned_at: null },
    { id: 12, holding_id: 102, record_id: 202, barcode: 'BC002', title: '科普', call_no: 'N2', status: 'ACTIVE', returned_at: null },
  ],
}

const { default: ClassLoans } = await import('../src/admin/views/ClassLoans.vue')

let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  api.get.mockImplementation((url: string) =>
    url === '/circulation/class-loans'
      ? Promise.resolve({ items: [ORDER], page: 1, page_size: 50 })
      : Promise.resolve(ORDER),
  )
  api.post.mockResolvedValue(ORDER)
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  document.body.innerHTML = ''
})

async function mountPage() {
  wrapper = mount(ClassLoans, { global: { stubs: { AppIcon: true } } })
  await flushPromises()
  return wrapper
}

function findButton(scope: ParentNode, text: string): HTMLButtonElement {
  return [...scope.querySelectorAll('button')].find((b) => b.textContent?.includes(text))!
}

describe('整班借阅', () => {
  it('挂载后渲染借阅单列表与册数进度', async () => {
    const w = await mountPage()
    expect(w.text()).toContain('三年级1班')
    expect(w.text()).toContain('0/2')
    expect(api.get).toHaveBeenCalledWith('/circulation/class-loans', expect.objectContaining({
      page: 1,
      page_size: 50,
    }))
  })

  it('切换状态筛选后带上 status 参数重新请求', async () => {
    const w = await mountPage()
    const tabs = w.findAll('.filter-tabs button')
    const activeTab = tabs.find((b) => b.text().includes('在借'))!
    await activeTab.trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('/circulation/class-loans', expect.objectContaining({
      status: 'ACTIVE',
      page: 1,
      page_size: 50,
    }))
  })

  it('新建单据：填入班级与条码去重保序，提交后成单并打开明细', async () => {
    const w = await mountPage()
    const createBtn = w.findAll('button').find((b) => b.text().includes('新建整班借阅'))!
    await createBtn.trigger('click')
    await flushPromises()

    const body = document.body
    const nameInput = body.querySelector<HTMLInputElement>('#cl-class-name')!
    nameInput.value = '三年级2班'
    nameInput.dispatchEvent(new Event('input'))
    const barcodeInput = body.querySelector<HTMLInputElement>('#cl-barcodes')!
    barcodeInput.value = 'BC001\nBC002 BC001,BC003'
    barcodeInput.dispatchEvent(new Event('input'))
    await flushPromises()

    await findButton(body, '登记借阅单').click()
    await flushPromises()

    expect(api.post).toHaveBeenCalledWith('/circulation/class-loans', {
      class_name: '三年级2班',
      barcodes: ['BC001', 'BC002', 'BC003'],
      due_on: undefined,
      note: undefined,
    })
    expect(body.textContent).toContain('童话集')
  })

  it('明细内逐册归还调用对应单册归还端点', async () => {
    const w = await mountPage()
    const openBtn = w.findAll('button').find((b) => b.text().includes('查看明细'))!
    await openBtn.trigger('click')
    await flushPromises()

    const body = document.body
    await findButton(body, '归还本册').click()
    await flushPromises()
    // 单册归还不可撤销：先弹确认框，未确认前不得发请求
    expect(api.post).not.toHaveBeenCalled()
    const confirmBtn = [...body.querySelectorAll<HTMLButtonElement>('.modal-foot button')].find((b) =>
      b.textContent?.includes('归还本册'))!
    await confirmBtn.click()
    await flushPromises()

    expect(api.post).toHaveBeenCalledWith('/circulation/class-loans/1/items/11/return')
  })

  it('单册归还确认框点取消不发请求', async () => {
    const w = await mountPage()
    const openBtn = w.findAll('button').find((b) => b.text().includes('查看明细'))!
    await openBtn.trigger('click')
    await flushPromises()

    const body = document.body
    await findButton(body, '归还本册').click()
    await flushPromises()
    const cancelBtn = [...body.querySelectorAll<HTMLButtonElement>('.modal-foot button')].find((b) =>
      b.textContent?.includes('取消'))!
    await cancelBtn.click()
    await flushPromises()
    expect(api.post).not.toHaveBeenCalled()
  })

  it('整班归还经确认弹窗后调用整单归还端点', async () => {
    const w = await mountPage()
    const openBtn = w.findAll('button').find((b) => b.text().includes('查看明细'))!
    await openBtn.trigger('click')
    await flushPromises()

    const body = document.body
    await findButton(body, '整班归还').click()
    await flushPromises()

    // 确认弹窗 footer 内的确认按钮（明细按钮在 .detail-actions，不在 .modal-foot）
    const confirmBtn = [...body.querySelectorAll<HTMLButtonElement>('.modal-foot button')].find((b) =>
      b.textContent?.includes('整班归还'))!
    await confirmBtn.click()
    await flushPromises()

    expect(api.post).toHaveBeenCalledWith('/circulation/class-loans/1/return')
  })

  it('导出清单调用导出端点并带班级文件名', async () => {
    const w = await mountPage()
    const openBtn = w.findAll('button').find((b) => b.text().includes('查看明细'))!
    await openBtn.trigger('click')
    await flushPromises()

    const body = document.body
    await findButton(body, '导出清单').click()
    await flushPromises()

    expect(api.download).toHaveBeenCalledWith(
      '/circulation/class-loans/1/export',
      {},
      '整班借阅清单-三年级1班-1.xlsx',
    )
  })

  it('列表为空时展示空态', async () => {
    api.get.mockResolvedValue({ items: [], page: 1, page_size: 50 })
    const w = await mountPage()
    expect(w.text()).toContain('当前条件下没有整班借阅单')
  })
})
