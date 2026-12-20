import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, ref } from 'vue'
import { flushPromises, mount, shallowMount } from '@vue/test-utils'
import { ApiError } from '../src/lib/api'

// ===== 通用 mock（与 record-edit-safety-regression 同一套口径） =====
const mocks = vi.hoisted(() => ({ post: vi.fn(), put: vi.fn(), get: vi.fn(),
  getRecord: vi.fn(), update: vi.fn(), create: vi.fn(), add: vi.fn(), list: vi.fn(),
  confirm: vi.fn(), push: vi.fn(), replace: vi.fn(), leave: vi.fn(), routeUpdate: vi.fn() }))

vi.mock('vue-router', async () => {
  const { reactive } = await import('vue')
  const route = reactive({ params: { id: '1' }, path: '/admin/records/1/edit', query: {} })
  return { useRoute: () => route, useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
    onBeforeRouteLeave: mocks.leave, onBeforeRouteUpdate: mocks.routeUpdate }
})
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), info: vi.fn(), error: vi.fn(), warning: vi.fn() },
  ElMessageBox: { confirm: mocks.confirm },
}))
vi.mock('../src/legacy/api', () => ({ http: { get: mocks.get, post: mocks.post, put: mocks.put },
  getRecord: mocks.getRecord, updateRecord: mocks.update, createRecord: mocks.create,
  addHoldings: mocks.add, listHoldings: mocks.list,
  getDefaultCurrency: async () => ({ code: 'CNY' }), getMarcFields: async () => ({ fields: [] }),
  getShelfNoSetting: async () => ({ enabled: true }), putShelfNoSetting: vi.fn(),
  getDictionary: async () => ({ items: [] }), lookupLanguages: async () => ({ items: [] }),
  lookupPlaces: async () => ({ items: [] }), lookupPublisherByIsbn: async () => ({ found: false }),
  lookupPlaceByPublisher: async () => ({ found: false }), apiErrorText: () => '请求失败',
  deleteRecord: vi.fn(), deleteHolding: vi.fn(), catalogSearch: vi.fn(), quickEntry: vi.fn(),
}))

const { useRoute } = await import('vue-router')
const { default: RecordEdit } = await import('../src/legacy/views/RecordEdit.vue')
const { useBarcodeSequencer } = await import('../src/legacy/composables/useBarcodeSequencer')
const { useBarcodePreview } = await import('../src/legacy/composables/useBarcodePreview')
const { useRecordDraft } = await import('../src/legacy/composables/useRecordDraft')
const { useSimpleKeyNav } = await import('../src/legacy/composables/useSimpleKeyNav')
const { usePanelNav } = await import('../src/legacy/composables/usePanelNav')
const { normalizeBarcodeInput } = await import('../src/legacy/barcodeInput')

const route = useRoute() as any
const originalFields = [
  { tag: '010', i1: ' ', i2: ' ', sf: [['a', '9780000000000'], ['b', '平装'], ['d', 'USD12.00']] },
  { tag: '200', i1: '1', i2: ' ', sf: [['a', '原书名']] },
  { tag: '690', i1: ' ', i2: ' ', sf: [['a', 'I247']] },
]
function record(id = 1) {
  return { id, fields: structuredClone(originalFields), leader: '00000nam0 2200000   4500',
    library_id: 7, search: { class_no: 'I247' }, volume: '上册', volume_seq: 1,
    shelf_no: 'G-1', item_type: '中文图书', reader_level: 'cd ', book_no: '77' }
}

const wrappers: ReturnType<typeof shallowMount>[] = []
async function mountEditor() {
  const wrapper = shallowMount(RecordEdit, {
    global: { config: { warnHandler: () => {} },
      stubs: { ElCard: { template: '<div><slot /></div>' } }, directives: { loading: () => {} } } })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, state: (wrapper.vm.$ as any).setupState }
}

beforeEach(() => {
  vi.clearAllMocks()
  route.params = { id: '1' }
  route.path = '/admin/records/1/edit'
  route.query = {}
  localStorage.clear()
  sessionStorage.clear()
  localStorage.setItem('jianji.library', '3')
  mocks.getRecord.mockImplementation(async (id: number) => record(id))
  mocks.list.mockResolvedValue({ holdings: [{ id: 1, barcode: '00000001', call_no: 'I247/77' }] })
  mocks.get.mockImplementation(async (url: string) => ({ data: url === '/settings/optimize'
    ? { mode: 'manual' } : url === '/settings/barcode' ? { value: { digits: [8] } } : {} }))
  mocks.post.mockResolvedValue({ data: { ...record(), applied: [], findings: [] } })
  mocks.put.mockResolvedValue({ data: {} })
  mocks.update.mockImplementation(async (_id: number, payload: any) => ({ ...record(), ...payload }))
  mocks.create.mockImplementation(async (payload: any) => ({ ...record(9), ...payload }))
  mocks.add.mockResolvedValue({ created: 1 })
  mocks.confirm.mockResolvedValue('confirm')
  mocks.push.mockResolvedValue(undefined)
  mocks.replace.mockResolvedValue(undefined)
})
afterEach(() => { wrappers.splice(0).forEach(w => w.unmount()) })

// ===== 条码序号：BigInt / 前缀 / 上限 / 递减 / 下溢 =====
describe('条码续号精度与号段', () => {
  async function sequencer(last: any, digits = [8]) {
    const scope = effectScope()
    const api = scope.run(() => useBarcodeSequencer({
      currentLibId: ref(3), barcodeInputValue: ref(''), barcodeInput: ref(null),
    }))!
    mocks.get.mockResolvedValueOnce({ data: { last: last ?? null, num: null, library_num: null,
      library_last: null, barcode_digits: digits } })
    await api.refreshLastBarcode()
    return { api, scope }
  }

  it('normalize 保留前缀，BigInt 去前导零不丢精度', () => {
    expect(normalizeBarcodeInput('ABC123', 8)).toBe('ABC00000123')
    expect(normalizeBarcodeInput('00020022', 8)).toBe('00020022')
    // 16 位长号走 BigInt，Number 会舍入变号
    expect(normalizeBarcodeInput('2026000000000001', 16)).toBe('2026000000000001')
  })

  it('+N 续号保留前缀、递增，宽度沿用基准号', async () => {
    const { api, scope } = await sequencer('ABC000123', [6])
    expect(api.parseBarcodeInput('+3').codes).toEqual(['ABC000124', 'ABC000125', 'ABC000126'])
    scope.stop()
  })

  it('-N 递减并保留前缀；基准不足递减时给错误，不生成负号条码', async () => {
    const { api, scope } = await sequencer('00000003')
    expect(api.parseBarcodeInput('-2').codes).toEqual(['00000002', '00000001'])
    const underflow = api.parseBarcodeInput('-9')
    expect(underflow.error).toBeTruthy()
    expect(underflow.codes).toEqual([])
    scope.stop()
  })

  it('单次续号超过 500 册被拦下', async () => {
    const { api, scope } = await sequencer('00000001')
    const over = api.parseBarcodeInput('+501')
    expect(over.error).toContain('500')
    expect(over.codes).toEqual([])
    scope.stop()
  })

  it('16 位基准号 +1 不发生 Number 舍入', async () => {
    const { api, scope } = await sequencer('2026000000000001', [16])
    expect(api.parseBarcodeInput('+1').codes).toEqual(['2026000000000002'])
    scope.stop()
  })
})

// ===== 预览：传最小号；复位序号作废在途请求 =====
describe('条码预览', () => {
  it('-N 预览传排序后最小号而非首条（最大号）', async () => {
    const scope = effectScope()
    const seq = scope.run(() => useBarcodeSequencer({
      currentLibId: ref(3), barcodeInputValue: ref(''), barcodeInput: ref(null) }))!
    mocks.get.mockResolvedValueOnce({ data: { last: '00000005', num: 5, library_num: null,
      library_last: null, barcode_digits: [8] } })
    await seq.refreshLastBarcode()
    const input = ref('-3')
    const preview = scope.run(() => useBarcodePreview({
      barcodeInputValue: input, recordIdOrNull: ref(null), currentLibId: ref(3),
      parseBarcodeInput: seq.parseBarcodeInput,
    } as any))!
    mocks.get.mockResolvedValueOnce({ data: { conflicts: [] } })
    await preview.refreshBarcodePreview()
    const getCall = mocks.get.mock.calls.find(c => String(c[0]).includes('/holdings/preview'))
    expect(getCall?.[1]!.params.start).toBe('00000002')   // 5-3=2，最小号
    expect(getCall?.[1]!.params.count).toBe(3)
    scope.stop()
  })

  it('resetBarcodePreview 递增序号，在途旧响应不回写', async () => {
    const scope = effectScope()
    const input = ref('00000009')
    const preview = scope.run(() => useBarcodePreview({
      barcodeInputValue: input, recordIdOrNull: ref(null), currentLibId: ref(3),
      parseBarcodeInput: (v: string) => ({ codes: [v.trim()] }),
    } as any))!
    const deferred: { resolve: (v: any) => void } = { resolve: () => {} }
    const pending = new Promise<void>(r => { deferred.resolve = r })
    mocks.get.mockReturnValueOnce(pending)
    const req = preview.refreshBarcodePreview()
    preview.resetBarcodePreview()
    deferred.resolve({ data: { conflicts: ['00000009'] } })
    await req
    expect(preview.barcodeConflicts.value).toEqual([])
    expect(preview.barcodePreviewText.value).toBe('')
    scope.stop()
  })
})

// ===== 草稿：身份作用域隔离 + TTL + 卸载 flush =====
describe('本地草稿契约', () => {
  const SNAP = JSON.stringify({ fields: [{ tag: '200', sf: [['a', '书']] }], leader: 'l',
    extra: { shelfNo: 'G-99' }, location: '阅览室', barcode: '0001', priceDraft: '35.00' })

  function setupDraft(identity: () => any) {
    let api: ReturnType<typeof useRecordDraft> | undefined
    const Comp = { setup() { api = useRecordDraft({ identity, takeSnapshot: () => SNAP,
      isEmpty: () => false }); return () => null } }
    mount(Comp)
    return api!
  }

  it('不同账号/图书库作用域不串草稿', () => {
    const a = setupDraft(() => ({ kind: 'new', recordId: null, scope: '7:3' }))
    a.saveDraft()
    const b = setupDraft(() => ({ kind: 'new', recordId: null, scope: '7:4' }))
    expect(b.peekDraft()).toBeNull()
    const c = setupDraft(() => ({ kind: 'new', recordId: null, scope: '7:3' }))
    expect(c.peekDraft()).not.toBeNull()
  })

  it('超过 TTL 的草稿视为陈旧，不再恢复', () => {
    const d = setupDraft(() => ({ kind: 'new', recordId: null }))
    d.saveDraft()
    const key = 'jianji.record.draft.new'
    const raw = JSON.parse(localStorage.getItem(key)!)
    raw.savedAt = Date.now() - 8 * 24 * 60 * 60 * 1000
    localStorage.setItem(key, JSON.stringify(raw))
    expect(d.peekDraft()).toBeNull()
  })

  it('卸载前 flush 未落盘的草稿', () => {
    const wrapper = mount({ setup() { const draft = useRecordDraft({
      identity: () => ({ kind: 'new', recordId: null }), takeSnapshot: () => SNAP,
      isEmpty: () => false }); draft.scheduleSave(); return () => null } })
    wrapper.unmount()
    expect(localStorage.getItem('jianji.record.draft.new')).not.toBeNull()
  })
})

// ===== 键盘导航：IME 组词期间不接管 =====
describe('键盘导航 IME 守卫', () => {
  function keydown(key: string, target: any, isComposing = true) {
    const e = { key, target, isComposing, keyCode: isComposing ? 229 : 0,
      preventDefault: vi.fn(), } as any
    return e
  }

  it('简编导航在 IME 组词期间不 preventDefault、不跳转', () => {
    const scope = effectScope()
    const nav = scope.run(() => useSimpleKeyNav({ shelfNoEnabled: ref(true) }))!
    const target = { closest: () => null }
    const e = keydown('Enter', target)
    nav.onSimpleKeydown(e)
    expect(e.preventDefault).not.toHaveBeenCalled()
    scope.stop()
  })

  it('录入栏导航在 IME 组词期间不接管方向键', () => {
    const scope = effectScope()
    const refs = { isbnInput: ref(null), classNoInput: ref(null), bookNoInput: ref(null),
      volumeInput: ref(null), priceInput: ref(null), barcodeInput: ref(null) }
    const nav = scope.run(() => usePanelNav(refs))!
    const target = { closest: () => null }
    const e = keydown('ArrowDown', target)
    nav.onPanelArrow(e)
    expect(e.preventDefault).not.toHaveBeenCalled()
    scope.stop()
  })

  it('el-select 内的 ↑/↓ 不被录入栏导航劫持', () => {
    const scope = effectScope()
    const refs = { isbnInput: ref(null), classNoInput: ref(null), bookNoInput: ref(null),
      volumeInput: ref(null), priceInput: ref(null), barcodeInput: ref(null) }
    const nav = scope.run(() => usePanelNav(refs))!
    const field = { getAttribute: () => 'volume', closest: (s: string) => s === '.el-select' ? field : null }
    const e = { key: 'ArrowDown', target: { closest: (_s: string) => field },
      isComposing: false, keyCode: 0, preventDefault: vi.fn() } as any
    nav.onPanelArrow(e)
    expect(e.preventDefault).not.toHaveBeenCalled()
    scope.stop()
  })
})

// ===== 保存主流程：409 重放不绕 422；422 门槛 force 仅用于强制入库 =====
describe('保存冲突与质检门槛', () => {
  it('409「仍要覆盖」重放不带 force，不借冲突绕过质检门槛', async () => {
    const { state } = await mountEditor()
    mocks.update.mockRejectedValueOnce(new ApiError(409, '已被修改',
      { detail: { message: '这条书目已被修改', current_updated_at: '2026-01-01' } }))
    // 第一个确认框选「仍要覆盖」（cancel 分支）；第二个二次确认选「强制覆盖」
    mocks.confirm.mockRejectedValueOnce('cancel').mockResolvedValueOnce('confirm')
    await state.saveAndHoldings()
    await flushPromises()
    const calls = mocks.update.mock.calls
    expect(calls.length).toBe(2)
    const replayPayload = calls[1]![1]
    expect(replayPayload.force).toBeFalsy()
  })

  it('普通保存不带 force；422 门槛内强制入库才带 force', async () => {
    const { state } = await mountEditor()
    mocks.update.mockRejectedValueOnce(new ApiError(422, '质检未过',
      { detail: { errors: [{ level: 'ERROR' }] } }))
    await state.saveAndHoldings()
    expect(state.gateDlg).toBe(true)
    expect(mocks.update.mock.calls[0]![1].force).toBeFalsy()
    await state.forceSave()
    await flushPromises()
    const forced = mocks.update.mock.calls.at(-1)![1]
    expect(forced.force).toBe(true)
  })
})
