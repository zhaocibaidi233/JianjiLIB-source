import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(),
  getShelfNoSetting: vi.fn(), putShelfNoSetting: vi.fn(),
}))
vi.mock('../src/legacy/api', () => ({
  http: { get: mocks.get, post: mocks.post, put: mocks.put, delete: mocks.del },
  getShelfNoSetting: mocks.getShelfNoSetting,
  putShelfNoSetting: mocks.putShelfNoSetting,
  apiErrorText: (_e: unknown, what = '请求') => `${what}失败`,
}))
vi.mock('../src/lib/api', () => ({
  errorMessage: (e: unknown) => e instanceof Error ? e.message : String(e),
}))

import LibraryManageDialog from '../src/legacy/components/LibraryManageDialog.vue'

let wrapper: ReturnType<typeof shallowMount> | null = null
let libraries: any[] = []

const elStubs = {
  'el-dialog': true, 'el-table': true, 'el-table-column': true,
  'el-select': true, 'el-option': true, 'el-input': true,
  'el-button': true, 'el-switch': true,
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  libraries = [{
    id: 1, name: '甲校', note: null, record_count: 2,
    barcode_digits: [7], barcode_digits_custom: false,
  }]
  mocks.get.mockImplementation(async (url: string) => {
    if (url === '/book-libraries') return { data: libraries }
    return { data: {} }
  })
  mocks.post.mockImplementation(async (url: string, payload: any) => {
    if (url === '/book-libraries') {
      libraries.push({
        id: libraries.length + 1, name: payload.name, note: null, record_count: 0,
        barcode_digits: payload.barcode_digits, barcode_digits_custom: true,
      })
    }
    return { data: {} }
  })
  mocks.put.mockResolvedValue({ data: {} })
  mocks.getShelfNoSetting.mockResolvedValue({ enabled: false })
  mocks.putShelfNoSetting.mockResolvedValue({ saved: true })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountDialog() {
  wrapper = shallowMount(LibraryManageDialog, {
    props: { modelValue: true, libs: libraries },
    global: { config: { warnHandler: () => {} }, stubs: elStubs },
  })
  await flushPromises()
  return (wrapper.vm as any).$.setupState
}

describe('图书库管理对话框里的条码位数设置', () => {
  it('打开对话框时带出各库条码位数，保存时提交修改后的位数', async () => {
    const state = await mountDialog()
    expect(state.editList[0].barcode_digits).toEqual([7])

    state.editList[0].barcode_digits = [7, 8]
    state.editList[0].barcode_digits_dirty = true
    await state.saveLib(state.editList[0])
    expect(mocks.put).toHaveBeenCalledWith('/book-libraries/1', {
      name: '甲校', note: null, barcode_digits: [7, 8],
    })
  })

  it('新建图书库未选条码位数时不传 barcode_digits，沿用全局默认', async () => {
    const state = await mountDialog()
    expect(state.newLibDigits).toEqual([])
    state.newLibName = '丙校'
    await state.addLib()
    expect(mocks.post).toHaveBeenCalledWith('/book-libraries', { name: '丙校' })
    expect(state.newLibDigits).toEqual([])
  })

  it('新建图书库时带上快捷选择的条码位数', async () => {
    const state = await mountDialog()
    state.newLibName = '乙校'
    state.newLibDigits = [10, 11]
    await state.addLib()
    expect(mocks.post).toHaveBeenCalledWith('/book-libraries', {
      name: '乙校', barcode_digits: [10, 11],
    })
    expect(state.newLibName).toBe('')
    expect(state.editList.some((row: any) => row.name === '乙校')).toBe(true)
  })
})
