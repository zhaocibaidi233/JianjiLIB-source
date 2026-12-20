import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

/**
 * F2 管理端 A 组（导入导出 / 体检 / MARC 浏览器 / 字典 / 整班借阅 / 盘点 /
 * 书标 / 日志 / 预约 / 荐购 / 资源 / 采访 / 书目详情）本轮前端守卫回归：
 * - 整班借阅：超 200 册不得静默截断，提交前拦下；
 * - 采访：ISBN 格式 / 册数越界提交前拦下；
 * - 字典：默认币种不可删、代码重码不可保存；
 * - 精选推荐：只读账号编辑入口禁用。
 */

const api = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  downloadPost: vi.fn(),
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : '读取失败'),
}))
vi.mock('../src/lib/api', () => api)

const auth = vi.hoisted(() => ({ can: vi.fn((..._args: any[]) => true) }))
vi.mock('../src/lib/auth', () => ({ can: (...args: any[]) => auth.can(...args) }))

const libraries = vi.hoisted(() => ({
  libraryState: { items: [], currentId: null as number | null },
  loadLibraries: vi.fn(),
}))
vi.mock('../src/stores/libraries', () => libraries)

const { default: ClassLoans } = await import('../src/admin/views/ClassLoans.vue')
const { default: Acquisition } = await import('../src/admin/views/Acquisition.vue')
const { default: Dictionaries } = await import('../src/admin/views/Dictionaries.vue')
const { default: Recommendations } = await import('../src/admin/views/Recommendations.vue')

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })
}

let wrapper: ReturnType<typeof mount> | null = null

afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.clearAllMocks()
  document.body.innerHTML = ''
})

function el(w: ReturnType<typeof mount>): Element {
  return w.element as Element
}

function findButton(scope: ParentNode, text: string): HTMLButtonElement {
  return [...scope.querySelectorAll('button')].find((b) => b.textContent?.includes(text))!
}

async function mountPage(component: unknown, query = '') {
  const router = makeRouter()
  await router.push(`/${query}`)
  await router.isReady()
  wrapper = mount(component, { global: { plugins: [router], stubs: { AppIcon: true, BookCover: true } } })
  await flushPromises()
  return wrapper
}

describe('整班借阅 · 超量拦截', () => {
  beforeEach(() => {
    auth.can.mockReturnValue(true)
    api.get.mockResolvedValue({ items: [], page: 1, page_size: 50 })
    api.post.mockResolvedValue({ id: 1, items: [] })
  })

  it('条码超过 200 册时不提交，也不静默截断', async () => {
    const w = await mountPage(ClassLoans)

    await findButton(w.element, '新建整班借阅').click()
    await flushPromises()

    const nameInput = document.body.querySelector<HTMLInputElement>('#cl-class-name')!
    nameInput.value = '三年级1班'
    nameInput.dispatchEvent(new Event('input'))
    const barcodeInput = document.body.querySelector<HTMLInputElement>('#cl-barcodes')!
    const barcodes = Array.from({ length: 201 }, (_, i) => `BC${String(i).padStart(4, '0')}`).join('\n')
    barcodeInput.value = barcodes
    barcodeInput.dispatchEvent(new Event('input'))
    await flushPromises()

    await findButton(document.body, '登记借阅单').click()
    await flushPromises()

    expect(api.post).not.toHaveBeenCalledWith(
      '/circulation/class-loans',
      expect.objectContaining({ barcodes: expect.any(Array) }),
    )
  })
})

describe('采访荐购 · 备案留痕展示', () => {
  beforeEach(() => {
    auth.can.mockReturnValue(true)
  })

  it('备案操作人/时间独立展示，审议行仍显示 reviewed_by', async () => {
    api.get.mockResolvedValue({
      library: { id: 1, name: '本馆' },
      total: 1, page: 1, page_size: 20,
      counts: {}, stage_labels: { FILED: '已备案' }, source_labels: {},
      items: [{
        id: 1, library_id: 1, title: '备案图书', author: '张三', isbn: null,
        publisher: null, source_type: 'READER', source_type_label: '读者荐购',
        source_name: null, contact: null, quantity: 1, note: null,
        stage: 'FILED', stage_label: '已备案', source_checked: false,
        source_checked_at: null, source_checked_by: null, source_check_note: null,
        review_note: '同意采购', reviewed_by: '审议员甲',
        reviewed_at: '2026-12-18T02:00:00+00:00', filed_by: '备案员乙',
        filed_at: '2026-12-19T03:00:00+00:00', approval_ref: '批〔2026〕1号',
        created_by: '提出人', created_at: '2026-12-17T01:00:00+00:00',
        updated_at: '2026-12-19T03:00:00+00:00',
      }],
    })
    const w = await mountPage(Acquisition)
    const text = w.text()
    expect(text).toContain('备案：')
    expect(text).toContain('备案员乙')
    expect(text).toContain('审议员甲')
    expect(text).toContain('文号：批〔2026〕1号')
    expect(text).toContain('同意采购')
  })
})

describe('采访荐购 · 输入校验', () => {
  beforeEach(() => {
    auth.can.mockReturnValue(true)
    api.get.mockResolvedValue({
      library: { id: 1, name: '本馆' },
      total: 0, page: 1, page_size: 20,
      counts: {}, stage_labels: {}, source_labels: {}, items: [],
    })
    api.post.mockResolvedValue({ id: 1 })
  })

  it('ISBN 位数 / 字符非法时不提交', async () => {
    const w = await mountPage(Acquisition)

    await findButton(w.element, '登记荐购').click()
    await flushPromises()

    const title = document.body.querySelector<HTMLInputElement>('#acq-title')!
    title.value = '测试书'
    title.dispatchEvent(new Event('input'))
    const isbn = document.body.querySelector<HTMLInputElement>('#acq-isbn')!
    isbn.value = '12345'
    isbn.dispatchEvent(new Event('input'))

    await findButton(document.body, '登记').click()
    await flushPromises()

    expect(api.post).not.toHaveBeenCalledWith('/acquisitions', expect.any(Object))
  })

  it('册数超出 1–999 时不提交', async () => {
    const w = await mountPage(Acquisition)

    await findButton(w.element, '登记荐购').click()
    await flushPromises()

    const title = document.body.querySelector<HTMLInputElement>('#acq-title')!
    title.value = '测试书'
    title.dispatchEvent(new Event('input'))
    const qty = document.body.querySelector<HTMLInputElement>('#acq-quantity')!
    qty.value = '0'
    qty.dispatchEvent(new Event('input'))

    await findButton(document.body, '登记').click()
    await flushPromises()

    expect(api.post).not.toHaveBeenCalledWith('/acquisitions', expect.any(Object))
  })
})

describe('字典 · 默认币种与重码', () => {
  beforeEach(() => {
    auth.can.mockReturnValue(true)
    api.get.mockImplementation((url: string) => {
      if (url === '/dictionaries/currencies/default') return Promise.resolve({ code: 'CNY' })
      return Promise.resolve({
        types: [
          {
            key: 'currencies', label: '币种', kind: 'coded',
            items: [{ code: 'CNY', name: '人民币' }, { code: 'USD', name: '美元' }],
            count: 2, builtin_count: 2, customized: false,
          },
          {
            key: 'locations', label: '地点', kind: 'simple',
            items: ['书库'], count: 1, builtin_count: 1, customized: false,
          },
        ],
      })
    })
    api.put.mockResolvedValue({ items: [], count: 0 })
  })

  it('默认币种行不可删除', async () => {
    const w = await mountPage(Dictionaries, '?type=currencies')

    const removeButtons = [...w.element.querySelectorAll('button.text-link')]
    expect(removeButtons.length).toBe(2)
    // 第一行即默认币种 CNY
    await removeButtons[0].click()
    await flushPromises()

    expect(api.put).not.toHaveBeenCalled()
    // 两行（代码 + 名称共 4 个输入框）仍在
    const codeInputs = el(w).querySelectorAll<HTMLInputElement>('[aria-label="代码"]')
    expect(codeInputs.length).toBe(2)
  })

  it('代码改成重码后保存被拦下', async () => {
    const w = await mountPage(Dictionaries, '?type=currencies')

    const codeInputs = el(w).querySelectorAll<HTMLInputElement>('[aria-label="代码"]')
    // 第二行 USD 改成与第一行相同的 CNY
    codeInputs[1].value = 'CNY'
    codeInputs[1].dispatchEvent(new Event('input'))
    await flushPromises()

    await findButton(w.element, '保存字典').click()
    await flushPromises()

    expect(api.put).not.toHaveBeenCalled()
  })
})

describe('精选推荐 · 只读守卫', () => {
  it('只读账号下推荐语编辑按钮禁用', async () => {
    auth.can.mockReturnValue(false)
    api.get.mockResolvedValue({
      library_id: 1, library_name: '本馆',
      curated: [{
        record_id: 101, title: '精选书', author: '作者', publisher: '社', year: 2026,
        class_no: 'I1', isbn: null, call_no: null, shelf_no: null,
        active_count: 1, available_count: 1, recommendation_id: 9, note: '推荐语',
      }],
      popular: [], new_arrivals: [],
    })
    const w = await mountPage(Recommendations)

    // 切到「馆员精选」页签，再检查推荐语入口
    await findButton(w.element, '馆员精选').click()
    await flushPromises()

    const noteBtn = el(w).querySelector<HTMLButtonElement>('.recp-note')
    expect(noteBtn).not.toBeNull()
    expect(noteBtn!.disabled).toBe(true)
  })
})
