import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const { login, logout } = vi.hoisted(() => ({ login: vi.fn(), logout: vi.fn() }))

vi.mock('../src/lib/auth', () => ({
  auth: reactive({ user: { username: 'zhang3', display_name: '张三' } }),
  login: (...args: unknown[]) => login(...args),
  logout: (...args: unknown[]) => logout(...args),
}))

import {
  clearSessionLock,
  configureSessionLock,
  disposeSessionLock,
  getLockSettings,
  initSessionLock,
  lockSession,
  lockState,
  unlockSession,
} from '../src/lib/sessionLock'
import SessionLockModal from '../src/admin/components/SessionLockModal.vue'

const STATE_KEY = 'jianji.lock.state'
const SETTINGS_KEY = 'jianji.lock.settings'

beforeEach(() => {
  localStorage.clear()
  disposeSessionLock()
  lockState.locked = false
  lockState.lockedAt = null
  lockState.trustedUntil = null
  lockState.lastActivity = Date.now()
})

afterEach(() => {
  disposeSessionLock()
  login.mockClear()
  logout.mockClear()
})

describe('空闲锁屏状态机', () => {
  it('超过空闲阈值后自动锁屏并持久化，不清令牌', () => {
    vi.useFakeTimers()
    initSessionLock()
    const idleMs = getLockSettings().idleMinutes * 60_000
    // 初始化会以「当前」重置空闲基线，回拨必须放在初始化之后
    lockState.lastActivity = Date.now() - idleMs - 1_000

    vi.advanceTimersByTime(10_000)

    expect(lockState.locked).toBe(true)
    const persisted = JSON.parse(localStorage.getItem(STATE_KEY)!)
    expect(persisted.locked).toBe(true)
    expect(persisted.lockedAt).toBeTypeOf('number')
    vi.useRealTimers()
  })

  it('窗口内有操作时不锁屏', () => {
    vi.useFakeTimers()
    initSessionLock()
    lockState.lastActivity = Date.now() - 60_000

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' }))
    vi.advanceTimersByTime(10_000)

    expect(lockState.locked).toBe(false)
    vi.useRealTimers()
  })

  it('本机信任窗口内即使空闲超阈值也不锁屏', () => {
    configureSessionLock({ trustDays: 1 })
    vi.useFakeTimers()
    initSessionLock()
    lockState.lastActivity = Date.now() - 2 * 86_400_000

    vi.advanceTimersByTime(10_000)

    expect(lockState.locked).toBe(false)
    expect(lockState.trustedUntil).not.toBeNull()
    vi.useRealTimers()
  })

  it('信任天数归零后清除信任窗口', () => {
    configureSessionLock({ trustDays: 7 })
    configureSessionLock({ trustDays: 0 })
    expect(lockState.trustedUntil).toBeNull()
    const persisted = JSON.parse(localStorage.getItem(STATE_KEY)!)
    expect(persisted.trustedUntil).toBeNull()
  })

  it('解锁后清除持久化锁屏状态并重置空闲基线', () => {
    lockSession()
    expect(lockState.locked).toBe(true)

    unlockSession()

    expect(lockState.locked).toBe(false)
    const persisted = JSON.parse(localStorage.getItem(STATE_KEY)!)
    expect(persisted.locked).toBe(false)
    expect(persisted.lockedAt).toBeNull()
    expect(persisted.trustedUntil).toBeNull()
    expect(typeof persisted.lastActivity).toBe('number')
  })

  it('退出登录 / 会话失效时清掉锁屏残留', () => {
    lockSession()
    clearSessionLock()
    expect(lockState.locked).toBe(false)
    expect(localStorage.getItem(STATE_KEY)).toBeNull()
  })
})

describe('多标签页一致性', () => {
  it('其它标签页锁定后本机同步锁定', () => {
    initSessionLock()
    localStorage.setItem(STATE_KEY, JSON.stringify({ locked: true, lockedAt: 1_700_000_000_000, trustedUntil: null }))
    window.dispatchEvent(new StorageEvent('storage', { key: STATE_KEY }))
    expect(lockState.locked).toBe(true)
  })

  it('其它标签页解锁后本机同步解锁', () => {
    initSessionLock()
    lockSession()
    localStorage.setItem(STATE_KEY, JSON.stringify({ locked: false, lockedAt: null, trustedUntil: null }))
    window.dispatchEvent(new StorageEvent('storage', { key: STATE_KEY }))
    expect(lockState.locked).toBe(false)
  })

  it('设置变更后本机重新读取阈值与信任天数', () => {
    initSessionLock()
    localStorage.setItem(SETTINGS_KEY, JSON.stringify({ idleMinutes: 7, trustDays: 3 }))
    window.dispatchEvent(new StorageEvent('storage', { key: SETTINGS_KEY }))
    expect(getLockSettings()).toEqual({ idleMinutes: 7, trustDays: 3 })
  })
})

async function mountLock() {
  lockSession()
  const wrapper = mount(SessionLockModal, { attachTo: document.body })
  await flushPromises()
  return wrapper
}

function dialog(): HTMLElement | null {
  return document.body.querySelector('[role="dialog"]')
}

describe('锁屏界面无障碍与交互', () => {
  it('渲染对话框并把焦点落到密码框', async () => {
    const wrapper = await mountLock()
    expect(dialog()).not.toBeNull()
    expect(dialog()!.getAttribute('aria-modal')).toBe('true')
    expect(document.activeElement?.id).toBe('session-lock-password')
    wrapper.unmount()
  })

  it('Esc 不能绕过锁屏，焦点被限制在面板内', async () => {
    const wrapper = await mountLock()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(lockState.locked).toBe(true)

    const outside = document.createElement('button')
    document.body.append(outside)
    outside.focus()
    const event = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    document.dispatchEvent(event)
    const panel = document.body.querySelector('.session-lock-panel')!
    expect(panel.contains(document.activeElement)).toBe(true)
    outside.remove()
    wrapper.unmount()
  })

  it('提交口令通过重新登录校验后解锁', async () => {
    const wrapper = await mountLock()
    const input = document.body.querySelector('#session-lock-password') as HTMLInputElement
    input.value = 'hunter2!'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()

    expect(login).toHaveBeenCalledWith('zhang3', 'hunter2!')
    expect(lockState.locked).toBe(false)
    expect(dialog()).toBeNull()
    wrapper.unmount()
  })

  it('口令错误时留在锁屏并展示可播报的错误', async () => {
    login.mockRejectedValueOnce(new Error('账号或密码不正确'))
    const wrapper = await mountLock()
    const input = document.body.querySelector('#session-lock-password') as HTMLInputElement
    input.value = 'wrong'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    document.body.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()

    expect(lockState.locked).toBe(true)
    const alert = document.body.querySelector('[role="alert"]')
    expect(alert).not.toBeNull()
    expect(alert!.textContent).toContain('账号或密码不正确')
    wrapper.unmount()
  })
})
