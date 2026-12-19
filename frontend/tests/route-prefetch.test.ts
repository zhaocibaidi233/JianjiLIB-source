import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  collectRoutePrefetchLoaders,
  scheduleIdlePrefetch,
  type RouteLikeForPrefetch,
} from '../src/lib/routePrefetch'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  delete (window as unknown as { requestIdleCallback?: unknown }).requestIdleCallback
  delete (window as unknown as { cancelIdleCallback?: unknown }).cancelIdleCallback
})

describe('collectRoutePrefetchLoaders', () => {
  it('收集有权限路由的懒加载函数，并过滤无权限模块', () => {
    const calls: string[] = []
    const recordsLoader = () => {
      calls.push('records')
      return Promise.resolve({})
    }
    const settingsLoader = () => {
      calls.push('settings')
      return Promise.resolve({})
    }
    const dashboard = { __asyncLoader: () => Promise.resolve({}) }

    const routes: RouteLikeForPrefetch[] = [
      { components: { default: dashboard }, meta: { module: 'dashboard' } },
      { components: { default: recordsLoader }, meta: { module: 'records' } },
      { components: { default: settingsLoader }, meta: { module: 'settings', write: true } },
      { components: { default: () => Promise.resolve({}) } }, // 无 module：兜底可见
      { components: { default: { render: () => null } } }, // 已解析且无 loader：跳过
    ]
    const canAccess = (mod: string | undefined, level?: 'read' | 'write') =>
      mod !== 'settings' || level !== 'write' ? mod !== 'none' : false

    const loaders = collectRoutePrefetchLoaders(routes, canAccess)
    // dashboard + records + 无 module 的兜底路由 = 3 个；settings(write) 无权被过滤
    expect(loaders).toHaveLength(3)

    for (const load of loaders) void load()
    expect(calls).toEqual(['records'])
  })

  it('对 write 级页面按 write 权限判定，只读账号不预取写页', () => {
    const seen: Array<[string | undefined, string | undefined]> = []
    const loaders = collectRoutePrefetchLoaders(
      [
        { components: { default: () => Promise.resolve(1) }, meta: { module: 'records' } },
        { components: { default: () => Promise.resolve(2) }, meta: { module: 'records', write: true } },
      ],
      (mod, level) => {
        seen.push([mod, level])
        return level === 'read'
      },
    )
    expect(seen).toEqual([
      ['records', 'read'],
      ['records', 'write'],
    ])
    expect(loaders).toHaveLength(1)
  })

  it('同一 loader 只收集一次（子路由与别名去重）', () => {
    const shared = () => Promise.resolve(1)
    const routes: RouteLikeForPrefetch[] = [
      { components: { default: shared } },
      { components: { default: shared } },
    ]
    expect(collectRoutePrefetchLoaders(routes, () => true)).toHaveLength(1)
  })
})

describe('scheduleIdlePrefetch', () => {
  it('有 requestIdleCallback 时在空闲回调里执行全部加载器，失败静默', async () => {
    const idle: { cb: (() => void) | null } = { cb: null }
    const cancel = vi.fn()
    ;(window as unknown as { requestIdleCallback: unknown }).requestIdleCallback = (
      cb: () => void,
    ) => {
      idle.cb = cb
      return 7
    }
    ;(window as unknown as { cancelIdleCallback: unknown }).cancelIdleCallback = cancel

    const ok = vi.fn(() => Promise.resolve('ok'))
    const boom = vi.fn(() => Promise.reject(new Error('network')))
    const stop = scheduleIdlePrefetch([ok, boom])
    expect(ok).not.toHaveBeenCalled()
    idle.cb?.()
    expect(ok).toHaveBeenCalledTimes(1)
    expect(boom).toHaveBeenCalledTimes(1)
    await Promise.resolve()
    stop()
    expect(cancel).toHaveBeenCalledWith(7)
  })

  it('取消后即使空闲回调被触发也不执行', () => {
    const idle: { cb: (() => void) | null } = { cb: null }
    ;(window as unknown as { requestIdleCallback: unknown }).requestIdleCallback = (
      cb: () => void,
    ) => {
      idle.cb = cb
      return 9
    }
    ;(window as unknown as { cancelIdleCallback: unknown }).cancelIdleCallback = vi.fn()
    const loader = vi.fn(() => Promise.resolve())
    const stop = scheduleIdlePrefetch([loader])
    stop()
    idle.cb?.()
    expect(loader).not.toHaveBeenCalled()
  })

  it('无 requestIdleCallback 时退回定时器执行；取消后不执行', () => {
    vi.useFakeTimers()
    const loader = vi.fn(() => Promise.resolve())
    scheduleIdlePrefetch([loader], { fallbackDelay: 1200 })
    vi.advanceTimersByTime(1199)
    expect(loader).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(loader).toHaveBeenCalledTimes(1)

    const other = vi.fn(() => Promise.resolve())
    const stop = scheduleIdlePrefetch([other], { fallbackDelay: 500 })
    stop()
    vi.advanceTimersByTime(1000)
    expect(other).not.toHaveBeenCalled()
  })
})