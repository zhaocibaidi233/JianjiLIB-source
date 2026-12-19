import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

const get = vi.fn()
const logout = vi.fn()

vi.mock('../src/lib/api', () => ({
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  },
  get: (...args: unknown[]) => get(...args),
  getToken: () => 'staff-token',
  errorMessage: (err: unknown) => (err instanceof Error ? err.message : String(err)),
}))

vi.mock('../src/lib/auth', () => ({
  auth: reactive({ authenticated: true, user: { username: 'zhang3', display_name: '张三' } }),
  login: vi.fn().mockResolvedValue(undefined),
  logout: (...args: unknown[]) => logout(...args),
}))

import {
  closeReLogin,
  openReLogin,
  sessionState,
  signOutAndClear,
  startSessionWatchdog,
  stopSessionWatchdog,
} from '../src/lib/session'
import { toasts } from '../src/lib/toast'
import ReLoginModal from '../src/admin/components/ReLoginModal.vue'

beforeEach(() => {
  localStorage.clear()
  get.mockReset()
  logout.mockReset()
  closeReLogin()
  toasts.splice(0, toasts.length)
})

afterEach(() => {
  stopSessionWatchdog()
})

describe('就地重登录状态', () => {
  it('打开 / 关闭模态框并记录原因', () => {
    openReLogin('登录已过期')
    expect(sessionState.reLoginOpen).toBe(true)
    expect(sessionState.reason).toBe('登录已过期')
    closeReLogin()
    expect(sessionState.reLoginOpen).toBe(false)
    expect(sessionState.reason).toBe('')
  })

  it('收到 401 事件后就地弹框，不跳路由', () => {
    startSessionWatchdog()
    window.dispatchEvent(new CustomEvent('jianji:session-expired'))
    expect(sessionState.reLoginOpen).toBe(true)
    expect(sessionState.reason).toContain('登录已过期')
  })

  it('静默校验遇到 401 打开模态框；网络失败不打断页面', async () => {
    const { ApiError } = await import('../src/lib/api')
    get.mockRejectedValueOnce(new ApiError(401, '登录已过期'))
    startSessionWatchdog()
    await flushPromises()
    expect(sessionState.reLoginOpen).toBe(true)

    closeReLogin()
    get.mockRejectedValueOnce(new ApiError(0, '无法连接后端服务'))
    startSessionWatchdog()
    await flushPromises()
    expect(sessionState.reLoginOpen).toBe(false)
  })

  it('临近会话寿命给一次软预警', async () => {
    // 把签发时刻拨到 28 天前（阈值 27 天）
    localStorage.setItem('jianji.token.issuedAt', String(Date.now() - 28 * 86_400_000))
    get.mockResolvedValueOnce({})
    startSessionWatchdog()
    await flushPromises()
    expect(toasts.some((t) => t.message.includes('即将到期'))).toBe(true)
  })

  it('退出登录停止看门狗并清掉模态框', async () => {
    openReLogin('过期')
    await signOutAndClear()
    expect(logout).toHaveBeenCalledTimes(1)
    expect(sessionState.reLoginOpen).toBe(false)
  })
})

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin', component: { template: '<div />' } },
      { path: '/login', component: { template: '<div />' } },
    ],
  })
}

describe('重登录模态框', () => {
  async function mountModal() {
    openReLogin('登录已过期，请重新验证身份后继续工作')
    const router = makeRouter()
    await router.push('/admin')
    await router.isReady()
    const wrapper = mount(ReLoginModal, { global: { plugins: [router] }, attachTo: document.body })
    await flushPromises()
    return { wrapper, router }
  }

  it('渲染对话框并聚焦密码框，Esc 不能绕过', async () => {
    const { wrapper } = await mountModal()
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    expect(document.activeElement?.id).toBe('relogin-password')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(sessionState.reLoginOpen).toBe(true)
    wrapper.unmount()
  })

  it('验证成功后关闭模态框', async () => {
    const { wrapper } = await mountModal()
    const input = document.body.querySelector('#relogin-password') as HTMLInputElement
    input.value = 'hunter2!'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(sessionState.reLoginOpen).toBe(false)
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    wrapper.unmount()
  })

  it('验证失败留在模态框并展示错误', async () => {
    const { login } = await import('../src/lib/auth')
    vi.mocked(login).mockRejectedValueOnce(new Error('账号或密码不正确'))
    const { wrapper } = await mountModal()
    const input = document.body.querySelector('#relogin-password') as HTMLInputElement
    input.value = 'wrong'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(sessionState.reLoginOpen).toBe(true)
    const alert = document.body.querySelector('[role="alert"]')
    expect(alert).not.toBeNull()
    expect(alert!.textContent).toContain('账号或密码不正确')
    wrapper.unmount()
  })

  it('退出登录后跳转登录页', async () => {
    const { wrapper, router } = await mountModal()
    const signOutBtn = Array.from(document.body.querySelectorAll('button'))
      .find((b) => b.textContent?.trim() === '退出登录')!
    signOutBtn.dispatchEvent(new Event('click', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(logout).toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/login')
    wrapper.unmount()
  })
})
