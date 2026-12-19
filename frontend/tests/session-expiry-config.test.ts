import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { flushPromises } from '@vue/test-utils'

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
  resetSessionWarn,
  sessionState,
  startSessionWatchdog,
  stopSessionWatchdog,
} from '../src/lib/session'
import { applyClientConfig, EXPIRES_AT_KEY, resetClientConfig } from '../src/lib/clientConfig'
import { toasts } from '../src/lib/toast'

const DAY = 86_400_000

beforeEach(() => {
  localStorage.clear()
  get.mockReset()
  get.mockResolvedValue({})
  resetClientConfig()
  resetSessionWarn()
  sessionState.reLoginOpen = false
  toasts.splice(0, toasts.length)
})

afterEach(() => {
  stopSessionWatchdog()
  resetClientConfig()
})

async function tick() {
  startSessionWatchdog()
  await flushPromises()
}

describe('会话到期预警由后端配置驱动', () => {
  it('优先使用后端下发的 expires_at：2 天后到期触发预警', async () => {
    localStorage.setItem(EXPIRES_AT_KEY, new Date(Date.now() + 2 * DAY).toISOString())
    await tick()
    expect(toasts.some((t) => t.message.includes('即将到期'))).toBe(true)
  })

  it('expires_at 还有 10 天时不预警', async () => {
    localStorage.setItem(EXPIRES_AT_KEY, new Date(Date.now() + 10 * DAY).toISOString())
    await tick()
    expect(toasts.some((t) => t.message.includes('即将到期'))).toBe(false)
  })

  it('后端把会话改为 7 天后，兜底估算按配置的 7 天/3 天计算', async () => {
    applyClientConfig({ session_days: 7, session_warn_before_days: 3 })
    localStorage.setItem('jianji.token.issuedAt', String(Date.now() - 5 * DAY))
    await tick()
    // 剩余 2 天 <= 3 天 → 预警；旧写死的 30 天/3 天阈值在 5 天前签发时不会预警
    expect(toasts.some((t) => t.message.includes('即将到期'))).toBe(true)
  })

  it('后端把会话改为 7 天后，刚签发 1 天不预警', async () => {
    applyClientConfig({ session_days: 7, session_warn_before_days: 3 })
    localStorage.setItem('jianji.token.issuedAt', String(Date.now() - 1 * DAY))
    await tick()
    expect(toasts.some((t) => t.message.includes('即将到期'))).toBe(false)
  })
})
