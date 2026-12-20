import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(),
  downloadPost: vi.fn(), download: vi.fn(),
}))
const toastMock = vi.hoisted(() => vi.fn())
const toastErrorMock = vi.hoisted(() => vi.fn())
vi.mock('../src/lib/api', () => ({
  ...api,
  errorMessage: (error: unknown) => error instanceof Error ? error.message : String(error),
}))
vi.mock('../src/lib/toast', () => ({ toast: toastMock, toastError: toastErrorMock }))
vi.mock('../src/lib/auth', () => ({ can: () => true }))

const { default: ImportExport } = await import('../src/admin/views/ImportExport.vue')
const { libraryState } = await import('../src/stores/libraries')

let wrapper: ReturnType<typeof shallowMount> | null = null

beforeEach(() => {
  vi.clearAllMocks()
  libraryState.items = []
  libraryState.loaded = false
  libraryState.loading = false
  api.get.mockImplementation(async (url: string) => {
    if (url === '/book-libraries') {
      return [{ id: 1, name: '默认图书库', note: null, record_count: 0, barcode_digits: [7], barcode_digits_custom: false }]
    }
    if (url === '/resource-libraries') return []
    if (url === '/settings/barcode') return { value: { digits: [7] } }
    if (url === '/jobs') return []
    if (url.startsWith('/jobs/')) return { id: 7, type: 'import-iso', status: 'pending', progress: 0, params: {} }
    return []
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountState() {
  wrapper = shallowMount(ImportExport, {
    global: { config: { warnHandler: () => {} }, stubs: { AppIcon: true, BaseModal: true } },
  })
  await flushPromises()
  return (wrapper.vm as any).$.setupState
}

describe('后台导入任务：后端在途去重响应衔接', () => {
  it('ISO：deduplicated=true 时提示复用并沿用原 job_id 轮询', async () => {
    const state = await mountState()
    state.isoFile = new File(['iso'], 'a.iso')
    api.post.mockImplementation(async (url: string) => {
      if (url === '/jobs/import-iso') {
        return { job_id: 7, status: 'pending', deduplicated: true, library_id: 1, library_name: '默认图书库' }
      }
      return {}
    })
    await state.startIsoImport()
    await flushPromises()
    expect(toastMock).toHaveBeenCalledWith(expect.stringContaining('已复用任务 #7'))
    expect(state.mode).toBe('jobs')
    expect(state.activeJobId).toBe(7)
    expect(api.get).toHaveBeenCalledWith('/jobs/7')
  })

  it('发货清单：deduplicated=true 时提示复用并沿用原 job_id 轮询', async () => {
    const state = await mountState()
    api.post.mockImplementation(async (url: string) => {
      if (url === '/import/delivery-inspect') {
        return {
          sheets: ['Sheet1'], sheet: 'Sheet1', header_row: 0,
          columns: [{ index: 0, name: '编号', sample: '1234567' }],
          mapping: { '0': 'barcode' },
          fields: [{ key: 'barcode', label: '条码', required: true }],
          preview: [], sheets_info: [], data_rows: 1, barcode_widths: [7],
        }
      }
      if (url === '/jobs/import-delivery-excel') {
        return { job_id: 8, status: 'pending', deduplicated: true, library_id: 1, library_name: '默认图书库' }
      }
      return { rows: [], read_rows: 1, summary: { total: 1, summary_rows: 0, with_warnings: 0, warnings: [] } }
    })
    const tab = wrapper!.findAll('button').find((item) => item.text() === '发货清单')
    if (!tab) throw new Error('missing excel tab')
    await tab.trigger('click')
    await flushPromises()
    const input = wrapper!.get('input[type="file"]')
    Object.defineProperty(input.element, 'files', { configurable: true, value: [new File(['x'], '清单.xlsx')] })
    await input.trigger('change')
    await flushPromises()
    await state.parseExcel(true)
    await flushPromises()
    expect(toastMock).toHaveBeenCalledWith(expect.stringContaining('已复用任务 #8'))
    expect(state.mode).toBe('jobs')
    expect(state.deliveryPending.has(8)).toBe(true)
  })

  it('批量套录：deduplicated=true 时提示复用并沿用原 job_id', async () => {
    const state = await mountState()
    state.batchFile = new File(['x'], '清单.xlsx')
    api.post.mockImplementation(async (url: string) => {
      if (url === '/jobs/batch-cataloging') {
        return { job_id: 9, status: 'pending', deduplicated: true }
      }
      return {}
    })
    await state.startBatch()
    await flushPromises()
    expect(toastMock).toHaveBeenCalledWith(expect.stringContaining('已复用任务 #9'))
    expect(state.mode).toBe('jobs')
    expect(state.activeJobId).toBe(9)
  })

  it('后台任务失败提示翻译底层 Errno 原文', async () => {
    const state = await mountState()
    const failed = {
      id: 16, type: 'import-iso', status: 'error', progress: 0,
      error: "[Errno 2] No such file or directory: 'C:\\\\x\\\\.job-data\\\\16.bin'",
      created_at: '2026-12-20 16:00:00',
    }
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') {
        return [{ id: 1, name: '默认图书库', note: null, record_count: 0, barcode_digits: [7], barcode_digits_custom: false }]
      }
      if (url === '/jobs') return [failed]
      if (url === '/jobs/16') return failed
      return []
    })
    await state.pollJob(16)
    const msg = String(toastErrorMock.mock.calls[0]?.[0] || '')
    expect(msg).toContain('重新选择原文件')
    expect(msg).not.toContain('Errno')
  })

  it('已结束任务可删除并从列表移除', async () => {
    const state = await mountState()
    const failed = {
      id: 21, type: 'import-delivery-excel', status: 'error', progress: 0,
      error: "上传的导入文件已丢失或已被系统清理，请重新选择原文件再导入。",
      created_at: '2026-12-20 16:10:00',
    }
    let rows = [failed]
    api.get.mockImplementation(async (url: string) => {
      if (url === '/book-libraries') {
        return [{ id: 1, name: '默认图书库', note: null, record_count: 0, barcode_digits: [7], barcode_digits_custom: false }]
      }
      if (url === '/jobs') return rows
      return []
    })
    api.del.mockImplementation(async () => {
      rows = []
      return { deleted: true, job_id: 21 }
    })
    await state.loadJobs()
    await flushPromises()
    expect(state.jobs).toHaveLength(1)
    state.askDelete(failed)
    expect(state.deleteTarget?.id).toBe(21)
    await state.confirmDelete()
    await flushPromises()
    expect(api.del).toHaveBeenCalledWith('/jobs/21')
    expect(toastMock).toHaveBeenCalledWith('已删除任务 #21')
    expect(state.deleteTarget).toBeNull()
    expect(state.jobs).toEqual([])
  })
})
