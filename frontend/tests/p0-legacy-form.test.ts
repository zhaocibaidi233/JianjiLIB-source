import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, ref } from 'vue'
import { flushPromises, shallowMount } from '@vue/test-utils'

// ── P0 回归：简编表单静默篡改指标符 / 跨实例串写 / 污染外币 / 压平重复子字段 ──
import {
  BINDINGS, buildFromSimple, joinPrice, populateSimple, simpleKey,
} from '../src/legacy/simpleForm'
import { stripIsbdField, stripIsbdTail } from '../src/legacy/isbd'

function blankSimple(): Record<string, string> {
  const simple: Record<string, string> = {}
  BINDINGS.forEach(b => { simple[simpleKey(b.tag, b.code)] = '' })
  return simple
}

describe('simpleForm：指标符保留', () => {
  it('已存在字段实例的 i1/i2 不被默认指标符抹平', () => {
    const fields = [
      { tag: '200', i1: '0', i2: '2', sf: [['a', '题']] as Array<[string, string]> },
      { tag: '101', i1: '1', i2: '1', sf: [['a', 'chi']] as Array<[string, string]> },
    ]
    const simple = blankSimple()
    populateSimple(fields, simple)
    const out = buildFromSimple(fields, simple)
    const f200 = out.find(f => f.tag === '200')!
    const f101 = out.find(f => f.tag === '101')!
    expect([f200.i1, f200.i2]).toEqual(['0', '2'])
    expect([f101.i1, f101.i2]).toEqual(['1', '1'])
  })
})

describe('simpleForm：多实例不串写', () => {
  it('读取与写回都锁定首个同 tag 实例，不把第二个实例的子字段复制到第一条', () => {
    const fields = [
      { tag: '200', i1: '1', i2: ' ', sf: [['a', '甲']] as Array<[string, string]> },
      { tag: '200', i1: '1', i2: ' ', sf: [['a', '乙'], ['e', '副题乙']] as Array<[string, string]> },
    ]
    const simple = blankSimple()
    populateSimple(fields, simple)
    // 首实例没有 $e：表单不该读到第二个实例的 $e
    expect(simple['200e']).toBe('')

    const out = buildFromSimple(fields, simple)
    const f200s = out.filter(f => f.tag === '200')
    expect(f200s).toHaveLength(2)
    expect(f200s[0].sf).toEqual([['a', '甲']])
    // 第二个实例原样保留
    expect(f200s[1].sf).toEqual([['a', '乙'], ['e', '副题乙']])
  })
})

describe('simpleForm：外币不被污染', () => {
  it('joinPrice 保留带空格的外币码，不再拼成 CNYUSD', () => {
    expect(joinPrice('USD 12.00', 'CNY')).toBe('USD 12.00')
    expect(joinPrice('USD12.00', 'CNY')).toBe('USD12.00')
    expect(joinPrice('CNY45.00', 'CNY')).toBe('CNY45.00')
    expect(joinPrice('45.00', 'CNY')).toBe('CNY45.00')
  })

  it('外币定价经 populate → build 往返原样保留', () => {
    const fields = [
      { tag: '010', i1: ' ', i2: ' ', sf: [['d', 'USD 12.00']] as Array<[string, string]> },
    ]
    const simple = blankSimple()
    populateSimple(fields, simple)
    expect(simple['010d']).toBe('USD 12.00')
    const out = buildFromSimple(fields, simple)
    expect(out[0].sf).toEqual([['d', 'USD 12.00']])
  })
})

describe('simpleForm：重复子字段与未改字段', () => {
  it('重复 010$d 未改时两个副本都保留，不合并成「；」拼接值', () => {
    const fields = [
      { tag: '010', i1: ' ', i2: ' ',
        sf: [['d', 'CNY45.00'], ['d', 'CNY50.00']] as Array<[string, string]> },
    ]
    const simple = blankSimple()
    populateSimple(fields, simple)
    const out = buildFromSimple(fields, simple)
    expect(out[0].sf).toEqual([['d', 'CNY45.00'], ['d', 'CNY50.00']])
  })

  it('未改的子字段（含未覆盖子字段）原位保留，不重排不压平', () => {
    const fields = [
      { tag: '200', i1: '1', i2: ' ',
        sf: [['a', '正题名'], ['a', '交替题名'], ['9', '不动'], ['h', '上册']] as Array<[string, string]> },
    ]
    const simple = blankSimple()
    populateSimple(fields, simple)
    const out = buildFromSimple(fields, simple)
    expect(out[0].sf).toEqual([['a', '正题名'], ['a', '交替题名'], ['9', '不动'], ['h', '上册']])
  })
})

describe('isbd：$d / $i 前导标点展示层剥离', () => {
  it('并列题名 $d 剥前导 =，分辑名 $i 剥前导逗号', () => {
    expect(stripIsbdField('= 西游记', 'd')).toBe('西游记')
    expect(stripIsbdField(', 上册', 'i')).toBe('上册')
    expect(stripIsbdField('. 第一册', 'h')).toBe('第一册')
  })

  it('尾标点剥离行为与旧版一致（向后兼容）', () => {
    expect(stripIsbdTail('红楼梦 /')).toBe('红楼梦')
    expect(stripIsbdField('红楼梦 :', 'a')).toBe('红楼梦')
  })
})

// ── 全字段 MARC 编辑器：tag 校验 / addField 任意 tag / maxlength ──

const catalogSearch = vi.fn()
const quickEntry = vi.fn()

vi.mock('../src/legacy/api', () => ({
  catalogSearch: (...a: unknown[]) => catalogSearch(...a),
  quickEntry: (...a: unknown[]) => quickEntry(...a),
  apiErrorText: (_e: unknown, what = '') => `${what}失败`,
}))
vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
  ElMessageBox: { confirm: vi.fn() },
}))

import MarcPane from '../src/legacy/components/MarcPane.vue'
import CatalogLookupDialog from '../src/legacy/components/CatalogLookupDialog.vue'
import { useCatalogLookup } from '../src/legacy/composables/useCatalogLookup'

function mountMarcPane(fields: any[]) {
  return shallowMount(MarcPane, {
    props: { fields, saving: false, fieldName: () => '', subfieldName: () => '' },
    global: { config: { warnHandler: () => {} }, stubs: { 'el-tag': true } },
  })
}

describe('MarcPane：tag 编辑与新增字段', () => {
  it('addField 可加入任意合法 3 位 tag，拒绝 905 与非数字', () => {
    const fields: any[] = [{ tag: '200', i1: '1', i2: ' ', sf: [['a', '题']] }]
    const wrapper = mountMarcPane(fields)
    const state = (wrapper.vm as any).$.setupState

    state.newTag = '210'
    state.addField()
    expect(fields).toHaveLength(2)
    expect(fields[1].tag).toBe('210')

    state.newTag = '905'
    state.addField()
    expect(fields).toHaveLength(2)

    state.newTag = 'ab'
    state.addField()
    expect(fields).toHaveLength(2)
  })

  it('指示符与子字段代码框带 maxlength=1', () => {
    const fields: any[] = [{ tag: '200', i1: '1', i2: ' ', sf: [['a', '题']] }]
    const wrapper = mountMarcPane(fields)
    const inputs = wrapper.findAll('el-input')
    const maxLen = inputs.map(i => i.attributes('maxlength'))
    expect(maxLen).toContain('1')
    // i1 / i2 / $code 三个定长 1 位框
    expect(maxLen.filter(m => m === '1')).toHaveLength(3)
  })
})

// ── 套录：翻页不合并 / 过期响应丢弃 / Enter 不双触发 ──

function buildLookup() {
  const onCataloged = vi.fn()
  const onQuickRecord = vi.fn()
  const api = useCatalogLookup({
    router: { push: vi.fn(), replace: vi.fn() } as any,
    isNew: computed(() => true),
    isTemp: computed(() => false),
    recordIdOrNull: computed(() => null),
    currentLibId: computed(() => 1),
    barcodeInput: ref(null),
    candOpenBtn: ref(null),
    onCataloged,
    onQuickRecord,
  })
  return { api, onCataloged }
}

beforeEach(() => {
  catalogSearch.mockReset()
  quickEntry.mockReset()
})

describe('useCatalogLookup：翻页与竞态', () => {
  it('gotoCandPage(0) 整页替换，不把第 0 页拼到上一页后面', async () => {
    const { api } = buildLookup()
    api.isbnLookup.value = '三体'
    catalogSearch.mockResolvedValueOnce({ candidates: [{ record_id: 1, title: '库内' }] })
    await api.lookupByIsbn(0)
    expect(api.candList.value.map((c: any) => c.title)).toEqual(['库内'])

    // 手动扩展检索：外部候选并入库内列表（旧行为保留）
    catalogSearch.mockResolvedValueOnce({ candidates: [{ title: '外部A', record: {} }] })
    await api.searchOtherSources(0, true)
    expect(api.candList.value.map((c: any) => c.title)).toEqual(['库内', '外部A'])

    // 翻页回第 0 页：整页替换
    catalogSearch.mockResolvedValueOnce({ candidates: [{ title: '外部B', record: {} }] })
    await api.gotoCandPage(0)
    expect(api.candList.value.map((c: any) => c.title)).toEqual(['外部B'])
  })

  it('换记录 / 新一轮检索后，晚到的旧响应被序号守卫丢弃', async () => {
    const { api } = buildLookup()
    api.isbnLookup.value = '三体'
    let resolveFirst!: (v: any) => void
    catalogSearch.mockReturnValueOnce(new Promise(r => { resolveFirst = r }))
    void api.lookupByIsbn(0)
    api.resetLookup()                       // 换记录：作废旧在途响应
    resolveFirst({ candidates: [{ record_id: 9, title: '旧响应' }] })
    await flushPromises()
    expect(api.candList.value).toEqual([])
    expect(api.candDlg.value).toBe(false)
  })
})

describe('CatalogLookupDialog：Enter 不双触发', () => {
  const candidate = { record_id: 1, title: '库内书' }

  function mountDialog() {
    return shallowMount(CatalogLookupDialog, {
      props: {
        modelValue: true, list: [candidate], selected: null, inLibrary: true,
        hasExternal: false, libraryHint: '', otherBusy: false, looking: false,
        page: 0, hasMore: false,
      },
      global: { config: { warnHandler: () => {} }, stubs: { 'el-tag': true, 'el-button': true } },
    })
  }

  it('焦点在内层按钮上按回车不触发 row confirm（交给原生 button）', () => {
    const wrapper = mountDialog()
    const state = (wrapper.vm as any).$.setupState
    state.onRowEnter(candidate, { target: { tagName: 'BUTTON' }, preventDefault: vi.fn() })
    expect(wrapper.emitted('confirm')).toBeUndefined()
  })

  it('焦点在行上按回车才发出 confirm', () => {
    const wrapper = mountDialog()
    const state = (wrapper.vm as any).$.setupState
    state.onRowEnter(candidate, { target: { tagName: 'DIV' }, preventDefault: vi.fn() })
    expect(wrapper.emitted('confirm')).toEqual([[candidate]])
  })
})
