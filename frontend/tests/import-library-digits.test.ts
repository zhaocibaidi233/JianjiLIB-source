import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import { nextTick } from 'vue'

const api = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(),
  downloadPost: vi.fn(), download: vi.fn(),
}))
vi.mock('../src/lib/api', () => ({
  ...api,
  errorMessage: (error: unknown) => error instanceof Error ? error.message : String(error),
}))
vi.mock('../src/lib/toast', () => ({ toast: vi.fn(), toastError: vi.fn() }))
vi.mock('../src/lib/auth', () => ({ can: () => true }))

const { default: ImportExport } = await import('../src/admin/views/ImportExport.vue')
const { libraryState } = await import('../src/stores/libraries')

let libraries: any[] = []
let wrapper: ReturnType<typeof shallowMount> | null = null

const inspect = {
  sheets: ['Sheet1'], sheet: 'Sheet1', header_row: 0,
  columns: [{ index: 0, name: '编号', sample: '12345678901' }],
  mapping: { '0': 'barcode' },
  fields: [{ key: 'barcode', label: '条码', required: true }],
  preview: [], sheets_info: [], data_rows: 1, barcode_widths: [11],
}

beforeEach(() => {
  vi.clearAllMocks()
  libraries = [
    { id: 1, name: '默认图书库', note: null, record_count: 2, barcode_digits: [7], barcode_digits_custom: false },
  ]
  libraryState.items = []
  libraryState.loaded = false
  libraryState.loading = false
  api.get.mockImplementation(async (url: string) => {
    if (url === '/book-libraries') return libraries
    if (url === '/resource-libraries') return []
    if (url === '/settings/barcode') return { value: { digits: [7] } }
    if (url === '/jobs') return []
    return []
  })
  api.post.mockImplementation(async (url: string) => {
    if (url === '/import/delivery-inspect') return inspect
    return { rows: [], read_rows: 1, summary: { total: 1, summary_rows: 0, with_warnings: 0, warnings: [] } }
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function openExcelPage() {
  wrapper = shallowMount(ImportExport, {
    global: { config: { warnHandler: () => {} }, stubs: { AppIcon: true, BaseModal: true } },
  })
  await flushPromises()
  const tab = wrapper.findAll('button').find((item) => item.text() === '发货清单')
  if (!tab) throw new Error('missing excel tab')
  await tab.trigger('click')
  await flushPromises()
  const input = wrapper.get('input[type="file"]')
  Object.defineProperty(input.element, 'files', { configurable: true, value: [new File(['x'], '清单.xlsx')] })
  await input.trigger('change')
  await flushPromises()
  return (wrapper.vm as any).$.setupState
}

describe('导入时新建图书库与快捷条码位数', () => {
  it('选择新建图书库时自动采用清单识别到的条码位数，并随后台导入任务参数提交', async () => {
    const state = await openExcelPage()
    state.excelTarget = 'records'
    await nextTick()
    expect(state.excelBarcodeDigits).toEqual([7])

    state.excelLibrary = '__new__'
    await nextTick()
    expect(state.excelBarcodeDigits).toEqual([11])

    state.excelNewLibraryName = '新校区'
    const createdResult = {
      target: 'records', library: '新校区', library_id: 2, imported: 1, copies: 1,
      updated: 0, skipped: 0, error_count: 0, errors: [], rows_total: 1, sheet: 'Sheet1',
    }
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/11') return { id: 11, type: 'import-delivery-excel', status: 'done', progress: 100, message: '完成', result: createdResult, error: null }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/import/delivery-inspect') return inspect
      if (url === '/jobs/import-delivery-excel') {
        libraries = [...libraries, {
          id: 2, name: '新校区', note: null, record_count: 0,
          barcode_digits: [11], barcode_digits_custom: true,
        }]
        return { job_id: 11, status: 'pending', library_id: 2, library_name: '新校区' }
      }
      return { rows: [], read_rows: 1, summary: { total: 0, summary_rows: 0, with_warnings: 0, warnings: [] } }
    })
    await state.parseExcel(true)
    const call = api.post.mock.calls.find(([url]) => url === '/jobs/import-delivery-excel')!
    expect(call[2].params).toMatchObject({
      target: 'records',
      new_library_name: '新校区',
      barcode_digits: '[11]',
    })
    expect(call[2].params.library_id).toBeUndefined()
    expect(call[2].params.create).toBeUndefined()
    expect(state.mode).toBe('jobs')
    await state.pollJob(11)
    await flushPromises()
    expect(state.excelLibrary).toBe(2)
    expect(state.excelNewLibraryName).toBe('')
    expect(state.excelParse?.created?.library_id).toBe(2)
  })

  it('导入到已有图书库且未改位数时不提交 barcode_digits，避免把继承改成自定义覆盖', async () => {
    const state = await openExcelPage()
    state.excelTarget = 'records'
    await nextTick()
    state.excelLibrary = 1
    await nextTick()
    expect(state.excelDigitsDirty).toBe(false)
    const createdResult = {
      target: 'records', library: '默认图书库', library_id: 1, imported: 1, copies: 1,
      updated: 0, skipped: 0, error_count: 0, errors: [], rows_total: 1, sheet: 'Sheet1',
    }
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/12') return { id: 12, type: 'import-delivery-excel', status: 'done', progress: 100, message: '完成', result: createdResult, error: null }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/import/delivery-inspect') return inspect
      if (url === '/jobs/import-delivery-excel') return { job_id: 12, status: 'pending', library_id: 1, library_name: '默认图书库' }
      return { rows: [], read_rows: 1, summary: { total: 0, summary_rows: 0, with_warnings: 0, warnings: [] } }
    })
    await state.parseExcel(true)
    const call = api.post.mock.calls.find(([url]) => url === '/jobs/import-delivery-excel')!
    expect(call[2].params.library_id).toBe(1)
    expect(call[2].params.barcode_digits).toBeUndefined()
    await state.pollJob(12)
    await flushPromises()
    expect(state.excelParse?.created?.imported).toBe(1)
  })

  it('ISO 导入到已有图书库且未改位数时同样不覆盖该库设置', async () => {
    wrapper = shallowMount(ImportExport, {
      global: { config: { warnHandler: () => {} }, stubs: { AppIcon: true, BaseModal: true } },
    })
    await flushPromises()
    const state = (wrapper.vm as any).$.setupState
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/6') return { id: 6, type: 'import-iso', status: 'done', progress: 100, message: '完成', result: null, error: null }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/jobs/import-iso') return { job_id: 6, status: 'pending', library_id: 1 }
      return {}
    })
    state.isoFile = new File(['x'], 'a.iso')
    state.iso.target = 'records'
    await nextTick()
    state.iso.libraryId = 1
    await nextTick()
    expect(state.isoDigitsDirty).toBe(false)
    await state.startIsoImport()
    const call = api.post.mock.calls.find(([url]) => url === '/jobs/import-iso')!
    expect(call[2].params.library_id).toBe(1)
    expect(call[2].params.barcode_digits).toBeUndefined()
  })

  it('清单条码位数不在所选馆允许范围时给出提示，点选该位数即可消除', async () => {
    const state = await openExcelPage()
    state.excelTarget = 'records'
    await nextTick()
    state.excelLibrary = 1
    await nextTick()
    expect(state.excelWidthMismatch).toEqual([11])
    state.toggleExcelDigit(11)
    expect(state.excelBarcodeDigits).toEqual([7, 11])
    expect(state.excelWidthMismatch).toEqual([])
  })

  it('ISO 导入也可新建图书库并带上快捷条码位数', async () => {
    wrapper = shallowMount(ImportExport, {
      global: { config: { warnHandler: () => {} }, stubs: { AppIcon: true, BaseModal: true } },
    })
    await flushPromises()
    const state = (wrapper.vm as any).$.setupState
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/5') return { id: 5, type: 'import-iso', status: 'done', progress: 100, message: '完成', result: null, error: null }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/jobs/import-iso') {
        libraries = [...libraries, {
          id: 2, name: 'ISO新库', note: null, record_count: 0,
          barcode_digits: [7], barcode_digits_custom: true,
        }]
        return { job_id: 5, status: 'pending', library_id: 2, library_name: 'ISO新库' }
      }
      return {}
    })
    state.isoFile = new File(['x'], 'a.iso')
    state.iso.target = 'records'
    await nextTick()
    state.iso.libraryId = '__new__'
    await nextTick()
    state.isoNewLibraryName = 'ISO新库'
    state.toggleIsoDigit(8)
    await state.startIsoImport()
    const call = api.post.mock.calls.find(([url]) => url === '/jobs/import-iso')!
    expect(call[1].get('file') instanceof File).toBe(true)
    expect(call[2].params).toMatchObject({
      target: 'records',
      new_library_name: 'ISO新库',
      barcode_digits: '[7,8]',
    })
    expect(call[2].params.library_id).toBeUndefined()
    expect(state.iso.libraryId).toBe(2)
  })

  it('发货清单后台任务新建库全部失败时保留新建名称与所选位数，便于重试', async () => {
    const state = await openExcelPage()
    state.excelTarget = 'records'
    await nextTick()
    state.excelLibrary = '__new__'
    await nextTick()
    state.excelNewLibraryName = '失败新库'
    const failedResult = {
      target: 'records', library: '失败新库', library_id: null, library_discarded: true,
      imported: 0, copies: 0, updated: 0, skipped: 1, error_count: 1, rows_total: 1,
      sheet: 'Sheet1', errors: [{ row: '1', reason: '条码位数不在范围' }],
    }
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/13') return { id: 13, type: 'import-delivery-excel', status: 'done', progress: 100, message: '完成（未导入有效记录，新建空图书库已回收）', result: failedResult, error: null }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/import/delivery-inspect') return inspect
      if (url === '/jobs/import-delivery-excel') return { job_id: 13, status: 'pending', library_id: 2, library_name: '失败新库' }
      return { rows: [], read_rows: 1, summary: { total: 0, summary_rows: 0, with_warnings: 0, warnings: [] } }
    })
    await state.parseExcel(true)
    await state.pollJob(13)
    await flushPromises()
    expect(state.excelLibrary).toBe('__new__')
    expect(state.excelNewLibraryName).toBe('失败新库')
    expect(state.excelBarcodeDigits).toEqual([11])
    expect(state.excelParse?.created?.library_discarded).toBe(true)
  })

  it('ISO 后台任务新建库失败且空库被回收时恢复新建表单', async () => {
    wrapper = shallowMount(ImportExport, {
      global: { config: { warnHandler: () => {} }, stubs: { AppIcon: true, BaseModal: true } },
    })
    await flushPromises()
    const state = (wrapper.vm as any).$.setupState
    let jobStatus = 'running'
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') return libraries
      if (url === '/resource-libraries') return []
      if (url === '/settings/barcode') return { value: { digits: [7] } }
      if (url === '/jobs') return []
      if (url === '/jobs/7') {
        return jobStatus === 'running'
          ? { id: 7, type: 'import-iso', status: 'running', progress: 50, message: '导入中', result: null, error: null }
          : { id: 7, type: 'import-iso', status: 'error', progress: 100, message: '失败', result: { imported: 0, library_discarded: true, library_id: null }, error: '写库失败' }
      }
      return []
    })
    api.post.mockImplementation(async (url: string) => {
      if (url === '/jobs/import-iso') {
        libraries = [...libraries, {
          id: 2, name: 'ISO失败新库', note: null, record_count: 0,
          barcode_digits: [7, 8], barcode_digits_custom: true,
        }]
        return { job_id: 7, status: 'pending', library_id: 2, library_name: 'ISO失败新库' }
      }
      return {}
    })
    state.isoFile = new File(['x'], 'a.iso')
    state.iso.target = 'records'
    await nextTick()
    state.iso.libraryId = '__new__'
    await nextTick()
    state.isoNewLibraryName = 'ISO失败新库'
    state.toggleIsoDigit(8)
    await state.startIsoImport()
    await nextTick()
    expect(state.iso.libraryId).toBe(2)
    expect(state.isoNewLibraryName).toBe('')
    // 后台任务失败：空库回收后，界面回到「新建图书库」并恢复名称/位数
    libraries = libraries.filter((item: any) => item.id !== 2)
    jobStatus = 'error'
    await state.pollJob(7)
    await flushPromises()
    expect(state.iso.libraryId).toBe('__new__')
    expect(state.isoNewLibraryName).toBe('ISO失败新库')
    expect(state.isoBarcodeDigits).toEqual([7, 8])
  })
})