import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  searchHoldings: vi.fn(),
  listWithdrawn: vi.fn(),
  listBookLibraries: vi.fn(),
  holdingLocations: vi.fn(),
  updateHolding: vi.fn(),
  deleteHolding: vi.fn(),
  batchDeleteHoldings: vi.fn(),
  batchUpdateLocation: vi.fn(),
  withdrawHoldings: vi.fn(),
  restoreHoldings: vi.fn(),
  suspendHoldings: vi.fn(),
  releaseHoldings: vi.fn(),
}))
vi.mock('../src/legacy/api', () => ({ ...api, apiErrorText: () => '请求失败' }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), info: vi.fn(), error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: vi.fn(), prompt: vi.fn() },
}))

const { default: Barcodes } = await import('../src/legacy/views/Barcodes.vue')
let wrapper: ReturnType<typeof shallowMount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  api.searchHoldings.mockResolvedValue({ items: [], total: 0 })
  api.listWithdrawn.mockResolvedValue({ items: [], total: 0 })
  api.listBookLibraries.mockResolvedValue([])
  api.holdingLocations.mockResolvedValue({ locations: [] })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

const elStubs = {
  'el-card': true, 'el-table': true, 'el-table-column': true,
  'el-select': true, 'el-option': true, 'el-input': true, 'el-button': true,
  'el-date-picker': true, 'el-pagination': true, 'el-dialog': true,
  'el-icon': true, 'el-tag': true, 'el-form': true, 'el-form-item': true,
}

async function mountPage() {
  wrapper = shallowMount(Barcodes, {
    global: { config: { warnHandler: () => {} }, stubs: elStubs },
  })
  await flushPromises()
  return (wrapper.vm as any).$.setupState
}

describe('条码管理页按号段搜索', () => {
  it('查询时把起止条码传给 /holdings，重置时清空', async () => {
    const state = await mountPage()
    state.barcodeFrom = ' 00C09557478 '
    state.barcodeTo = '00C09557482'
    state.reload()
    await flushPromises()

    const params = api.searchHoldings.mock.calls.at(-1)![0]
    expect(params.barcode_from).toBe('00C09557478')
    expect(params.barcode_to).toBe('00C09557482')

    state.reset()
    await flushPromises()
    const resetParams = api.searchHoldings.mock.calls.at(-1)![0]
    expect(resetParams.barcode_from).toBeUndefined()
    expect(resetParams.barcode_to).toBeUndefined()
    expect(state.barcodeFrom).toBe('')
    expect(state.barcodeTo).toBe('')
  })

  it('已注销视图同样带上号段条件', async () => {
    const state = await mountPage()
    state.status = 'WITHDRAWN'
    state.barcodeFrom = '00C09557478'
    state.barcodeTo = '00C09557482'
    state.reload()
    await flushPromises()

    const params = api.listWithdrawn.mock.calls.at(-1)![0]
    expect(params.barcode_from).toBe('00C09557478')
    expect(params.barcode_to).toBe('00C09557482')
  })
})