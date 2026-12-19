import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

/**
 * PRD-04 门户自助借还回归：借书 / 还书请求、逾期提示、错误记录、空条码禁用。
 */
const api = vi.hoisted(() => ({
  readerPost: vi.fn(),
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : '操作失败'),
}))
vi.mock('../src/lib/api', () => api)
vi.mock('../src/lib/toast', () => ({ toast: vi.fn(), toastError: vi.fn() }))

const { default: SelfService } = await import('../src/reader/SelfService.vue')

let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountPage() {
  wrapper = mount(SelfService, { global: { stubs: { AppIcon: true } } })
  await flushPromises()
  return wrapper
}

describe('自助借还', () => {
  it('借书成功：调用 /portal/loans 并在记录区展示题名与应还日期', async () => {
    api.readerPost.mockResolvedValue({
      loan: {
        id: 1, reader_id: 7, holding_id: 101, record_id: 201,
        barcode: 'BC001', title: '童话集', status: 'ACTIVE',
        due_on: '2027-01-19', returned_at: null, fine_amount: null, fine_status: null,
      },
    })
    const w = await mountPage()
    await w.find('input[aria-label="馆藏条码"]').setValue('BC001')
    const borrowBtn = w.findAll('button').find((b) => b.text().includes('借书'))!
    await borrowBtn.trigger('click')
    await flushPromises()

    expect(api.readerPost).toHaveBeenCalledWith('/portal/loans', { barcode: 'BC001' })
    expect(w.text()).toContain('童话集')
    expect(w.text()).toContain('2027-01-19')
  })

  it('还书成功且逾期时展示逾期提示', async () => {
    api.readerPost.mockResolvedValue({
      loan: {
        id: 2, reader_id: 7, holding_id: 102, record_id: 202,
        barcode: 'BC002', title: '科普', status: 'RETURNED',
        due_on: '2026-11-01', returned_at: '2026-12-20', fine_amount: null, fine_status: null,
      },
      overdue: true,
    })
    const w = await mountPage()
    await w.find('input[aria-label="馆藏条码"]').setValue('BC002')
    const returnBtn = w.findAll('button').find((b) => b.text().includes('还书'))!
    await returnBtn.trigger('click')
    await flushPromises()

    expect(api.readerPost).toHaveBeenCalledWith('/portal/returns', { barcode: 'BC002' })
    expect(w.text()).toContain('归还时已逾期')
  })

  it('借书失败：错误写入记录区并提示', async () => {
    api.readerPost.mockRejectedValue(new Error('该册已借出'))
    const w = await mountPage()
    await w.find('input[aria-label="馆藏条码"]').setValue('BC003')
    const borrowBtn = w.findAll('button').find((b) => b.text().includes('借书'))!
    await borrowBtn.trigger('click')
    await flushPromises()

    expect(w.text()).toContain('该册已借出')
  })

  it('条码为空时借还按钮禁用', async () => {
    const w = await mountPage()
    const buttons = w.findAll('button')
    expect(buttons.every((b) => b.attributes('disabled') !== undefined)).toBe(true)
  })
})
