import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { pollingDelay, useTaskPolling } from '../src/lib/useTaskPolling'

const OPTIONS = { activeInterval: 1500, activeStep: 300, activeMax: 3000, idleInterval: 30_000 }

function makeHost(tick: () => Promise<boolean>) {
  return defineComponent({
    setup() {
      const polling = useTaskPolling({ tick, ...OPTIONS })
      return { active: polling.active, refreshNow: polling.refreshNow }
    },
    render() {
      return h('div')
    },
  })
}

describe('pollingDelay（FE-08 退避口径）', () => {
  it('进行中任务逐轮拉长并封顶 3000ms', () => {
    expect(pollingDelay(true, 0, OPTIONS)).toBe(1500)
    expect(pollingDelay(true, 1, OPTIONS)).toBe(1800)
    expect(pollingDelay(true, 2, OPTIONS)).toBe(2100)
    expect(pollingDelay(true, 5, OPTIONS)).toBe(3000)
    expect(pollingDelay(true, 20, OPTIONS)).toBe(3000)
  })

  it('空闲使用长间隔 30000ms', () => {
    expect(pollingDelay(false, 0, OPTIONS)).toBe(30_000)
    expect(pollingDelay(false, 99, OPTIONS)).toBe(30_000)
  })
})

describe('useTaskPolling（FE-08 生命周期与可见性）', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('进行中任务按短节奏连续拉取', async () => {
    const tick = vi.fn(async () => true)
    mount(makeHost(tick))
    await flushPromises()
    expect(tick).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(1500)
    expect(tick).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(1800)
    expect(tick).toHaveBeenCalledTimes(3)
  })

  it('无任务时拉长到空闲间隔', async () => {
    const tick = vi.fn(async () => false)
    mount(makeHost(tick))
    await flushPromises()
    expect(tick).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(29_999)
    expect(tick).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(tick).toHaveBeenCalledTimes(2)
  })

  it('切到后台暂停轮询，回到前台立即拉一轮', async () => {
    const tick = vi.fn(async () => true)
    mount(makeHost(tick))
    await flushPromises()
    expect(tick).toHaveBeenCalledTimes(1)

    Object.defineProperty(document, 'hidden', { value: true, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(tick).toHaveBeenCalledTimes(1)

    Object.defineProperty(document, 'hidden', { value: false, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(tick).toHaveBeenCalledTimes(2)
  })

  it('组件卸载时清理定时器', async () => {
    const tick = vi.fn(async () => true)
    const wrapper = mount(makeHost(tick))
    await flushPromises()
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    wrapper.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
