import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
// @ts-expect-error Node 内置模块：测试运行在 Node 中读源码样式做静态核对（@types/node 只是 vite 传递依赖，不在 tsconfig.types）
import fs from 'node:fs'
declare const process: { cwd(): string }

/**
 * 2026-12 遗留问题清零回归（前端侧）：
 *  - 对比度：白字/纸白字实底主按钮与门户 chip 必须走 `--primary-solid`（亮/暗两套令牌），
 *    用 WCAG 公式实算对比度 ≥ 4.5:1；并扫描全部样式，禁止再出现「var(--primary) 实底 + 白字」；
 *  - reader.css 死样式：旧门户 v3 的 rp-* 规则已清空且不再被任何组件引用；
 *  - 借还台逾期名单按钮受 `readers` 读权限门控（PII 模块归属对齐后端 perm.py）。
 */

const SRC_ROOT = `${process.cwd()}/src`

function css(name: string): string {
  return fs.readFileSync(`${SRC_ROOT}/styles/${name}`, 'utf-8') as string
}
function cssFiles(): Array<[string, string]> {
  return (fs.readdirSync(`${SRC_ROOT}/styles`) as string[])
    .filter((f) => f.endsWith('.css'))
    .map((f) => [f, css(f)])
}

function hexRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as [number, number, number]
}
function luminance([r, g, b]: [number, number, number]): number {
  const f = (v: number) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
  }
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}
function contrast(fg: [number, number, number], bg: [number, number, number]): number {
  const a = luminance(fg), b = luminance(bg)
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
}
/** 半透明白字（rgba(255,255,255,.9)）按 alpha 叠在实底上后的有效前景色。 */
function blendWhite(alpha: number, bg: [number, number, number]): [number, number, number] {
  return bg.map((c) => Math.round(255 * alpha + c * (1 - alpha))) as [number, number, number]
}
function token(source: string, name: string): string {
  const m = source.match(new RegExp(`${name}:\\s*(#[0-9a-fA-F]{3,6})\\s*;`))
  if (!m) throw new Error(`missing token ${name}`)
  return m[1]
}

const WHITE = hexRgb('#ffffff')
const CREAM = hexRgb('#f7f5ec')

describe('对比度令牌（亮/暗实底主色）', () => {
  it('亮色 --primary-solid 配白字/纸白字 ≥ 7:1（远高于 AA 4.5）', () => {
    const light = css('base.css')
    const solid = hexRgb(token(light, '--primary-solid'))
    const hover = hexRgb(token(light, '--primary-solid-hover'))
    expect(solid).toEqual(hexRgb('#175e54'))
    // 白 on #175e54 ≈ 7.59:1；纸白 #f7f5ec on #175e54 ≈ 6.95:1（均远超 AA 4.5）
    expect(contrast(WHITE, solid)).toBeGreaterThanOrEqual(7)
    expect(contrast(CREAM, solid)).toBeGreaterThanOrEqual(6.5)
    expect(contrast(WHITE, hover)).toBeGreaterThanOrEqual(7)
  })

  it('暗色 app.css / reader.css 的 --primary-solid 与 hover 配白字、纸白字、90% 白字均 ≥ 4.5:1', () => {
    for (const name of ['app.css', 'reader.css']) {
      const source = css(name)
      const solidHex = token(source, '--primary-solid')
      const hoverHex = token(source, '--primary-solid-hover')
      const solid = hexRgb(solidHex)
      expect(solidHex.toLowerCase()).toBe('#237666')
      expect(hoverHex.toLowerCase()).toBe('#1d685a')
      expect(contrast(WHITE, solid)).toBeGreaterThanOrEqual(4.5)
      expect(contrast(CREAM, solid)).toBeGreaterThanOrEqual(4.5)
      expect(contrast(blendWhite(0.9, solid), solid)).toBeGreaterThanOrEqual(4.5)
      expect(contrast(WHITE, hexRgb(hoverHex))).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('白字实底主按钮 / 门户 chip 全部引用 --primary-solid（不再直接 var(--primary)）', () => {
    const expectations: Array<[string, RegExp]> = [
      ['base.css', /\.btn-primary\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['base.css', /\.skip-link\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['legacy-new.css', /\.el-button--primary[^{]*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['legacy-new.css', /:hover\s*\{[^}]*background:\s*var\(--primary-solid-hover\)/],
      ['reader-portal-v4.css', /\.cat-chip\.is-on\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['reader-portal-v4.css', /\.cat-chip\.is-on span\s*\{[^}]*rgba\(255,\s*255,\s*255,\s*0?\.9\)/],
      ['reader-portal-v4.css', /\.dsc-btn-p\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['reader-portal-v4.css', /\.dsc-flag\.new\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['reader.css', /\.seat-cell\.is-mine\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['stats-system.css', /\.settings-digit\.is-active\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['stats-system.css', /\.users-tab\.is-active\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['business.css', /\.recp-btn-primary\s*\{[^}]*background:\s*var\(--primary-solid\)/],
      ['business.css', /\.recp-note-btn\.primary\s*\{[^}]*background:\s*var\(--primary-solid\)/],
    ]
    for (const [file, pattern] of expectations) {
      expect(css(file), `${file} 应匹配 ${pattern}`).toMatch(pattern)
    }
  })

  it('全站样式禁止「var(--primary) 实底 + 白/纸白文字」写法', () => {
    const offenders: string[] = []
    for (const [file, source] of cssFiles()) {
      // 去掉注释，逐条规则块检查（仅顶层/嵌套单层简单块，足够拦住按钮类写法）
      const cleaned = source.replace(/\/\*[\s\S]*?\*\//g, '')
      const blockRe = /([^{}]+)\{([^{}]*)\}/g
      let m: RegExpExecArray | null
      while ((m = blockRe.exec(cleaned))) {
        const selector = m[1].trim().split('\n').pop()!.trim()
        const body = m[2]
        const bg = body.match(/background(?:-color)?:\s*(?:var\(--primary\)|#2f8d7c)\s*(?:;|$)/)
        const whiteText = /(?:^|[;\s])color:\s*(?:#fff(?:fff)?|var\(--cream\)|rgba\(255,\s*255,\s*255)/.test(body)
        if (bg && whiteText) offenders.push(`${file} → ${selector}`)
      }
    }
    expect(offenders).toEqual([])
  })
})

describe('reader.css v3 死样式清理', () => {
  it('旧门户 v3 的 rp-* 规则全部清除，活跃样式与暗色令牌保留', () => {
    const reader = css('reader.css')
    expect(reader).not.toMatch(/\.rp-[a-z]/)
    expect(reader).not.toContain('门户 v3 首屏')
    expect(reader).toContain('.reader-app {')
    expect(reader).toContain('.seat-cell.is-mine')
    expect(reader).toContain('--primary-solid: #237666')
    expect(reader).toContain('@media (max-height: 1000px)')
  })

  it('src 下没有任何组件/脚本引用 rp-* 类名（死样式清理后无悬空引用）', () => {
    const hits: string[] = []
    const walk = (dir: string) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true }) as Array<{ name: string; isDirectory(): boolean }>) {
        const full = `${dir}/${entry.name}`
        if (entry.isDirectory()) walk(full)
        else if (/\.(vue|ts|html)$/.test(entry.name)) {
          const text = fs.readFileSync(full, 'utf-8') as string
          if (/\brp-[a-z][a-z0-9-]*\b/.test(text)) hits.push(full.slice(SRC_ROOT.length))
        }
      }
    }
    walk(SRC_ROOT)
    expect(hits).toEqual([])
  })
})

const mocks = vi.hoisted(() => ({
  can: vi.fn((_module: string, _level: string) => true),
  toast: vi.fn(),
  toastError: vi.fn(),
  download: vi.fn(async () => undefined),
}))
vi.mock('../src/lib/auth', () => ({ can: (...args: [string, string]) => mocks.can(...args) }))
vi.mock('../src/lib/toast', () => ({
  toast: (...a: unknown[]) => mocks.toast(...a),
  toastError: (...a: unknown[]) => mocks.toastError(...a),
}))
const api = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), readerGet: vi.fn(), readerPost: vi.fn(),
  downloadPost: vi.fn(),
  download: (...args: unknown[]) => mocks.download(...(args as [])),
  errorMessage: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}))
vi.mock('../src/lib/api', () => api)
const libraries = vi.hoisted(() => ({
  libraryState: { items: [{ id: 1, name: '甲库', note: null }], currentId: 1, loaded: true, loading: false },
  loadLibraries: vi.fn(),
}))
vi.mock('../src/stores/libraries', () => libraries)
const { default: Circulation } = await import('../src/admin/views/Circulation.vue')

describe('借还台逾期名单按 readers 读权限门控', () => {
let wrapper: ReturnType<typeof mount> | null = null

beforeEach(() => {
vi.clearAllMocks()
api.get.mockImplementation(async (url: string) => {
  if (url === '/circulation/rules') return { rules: { fines: { enabled: false } } }
  if (url === '/circulation/stats') {
    return { summary: { today_borrowed: 0, today_returned: 0, active: 0, overdue: 0, readers_active: 0, lost: 0 } }
  }
  return { items: [], total: 0, page: 1, page_size: 20 }
})
})
afterEach(() => {
wrapper?.unmount()
wrapper = null
})

async function openOverdue(canImpl: (module: string, level: string) => boolean) {
mocks.can.mockImplementation(canImpl)
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/page', component: Circulation }, { path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
})
await router.push('/page?tab=overdue')
await router.isReady()
wrapper = mount(Circulation, {
  global: {
    plugins: [router],
    stubs: { AppIcon: true, BookCover: true, BarcodeSvg: true, BaseModal: true, ConfirmDialog: true, PagerBar: true },
  },
})
await flushPromises()
return (wrapper.vm as any).$.setupState
}

it('只有 circulation 权限（无 readers 读）：逾期页不渲染导出/打印按钮，调用也被拦下', async () => {
const state = await openOverdue((module) => module === 'circulation')
expect(state.canReadOverdue).toBe(false)
const texts = wrapper!.findAll('button').map((b) => b.text())
expect(texts.some((t) => t.includes('导出 Excel'))).toBe(false)
expect(texts.some((t) => t.includes('打印催还单'))).toBe(false)

await state.exportOverdue()
await state.printOverdue()
expect(mocks.download).not.toHaveBeenCalled()
expect(api.get).not.toHaveBeenCalledWith('/circulation/overdue/notices', expect.anything())
expect(mocks.toastError).toHaveBeenCalledTimes(2)
expect(String(mocks.toastError.mock.calls[0][0])).toContain('读者管理')
})

it('有 readers 读权限：逾期页渲染导出/打印按钮并放行', async () => {
const state = await openOverdue((module, level) => module === 'circulation' || (module === 'readers' && level === 'read'))
expect(state.canReadOverdue).toBe(true)
const texts = wrapper!.findAll('button').map((b) => b.text())
expect(texts.some((t) => t.includes('导出 Excel'))).toBe(true)
expect(texts.some((t) => t.includes('打印催还单'))).toBe(true)

await state.exportOverdue()
expect(mocks.download).toHaveBeenCalledWith('/circulation/overdue/export', expect.objectContaining({ library_id: 1 }), '逾期清单.xlsx')
})
})
