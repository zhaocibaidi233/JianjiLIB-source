import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, nextTick, ref } from 'vue'
import { isHorizontallyScrollable, useTableOverflow } from '../src/lib/useTableOverflow'

/** 给元素打桩 scrollWidth / clientWidth（happy-dom 默认返回 0）。 */
function stubBox(el: HTMLElement, scrollWidth: number, clientWidth: number): void {
  Object.defineProperty(el, 'scrollWidth', { value: scrollWidth, configurable: true })
  Object.defineProperty(el, 'clientWidth', { value: clientWidth, configurable: true })
}

describe('isHorizontallyScrollable 纯判定', () => {
  it('空元素 / 未挂载返回 false', () => {
    expect(isHorizontallyScrollable(null)).toBe(false)
    expect(isHorizontallyScrollable(undefined)).toBe(false)
  })

  it('内容宽度不超出可视宽度时不可滚动', () => {
    const el = document.createElement('div')
    expect(isHorizontallyScrollable(el)).toBe(false)
    stubBox(el, 100, 100)
    expect(isHorizontallyScrollable(el)).toBe(false)
  })

  it('只超出 1px 不算溢出，超出 1px 以上才判定可滚动', () => {
    const el = document.createElement('div')
    stubBox(el, 101, 100)
    expect(isHorizontallyScrollable(el)).toBe(false)
    stubBox(el, 220, 100)
    expect(isHorizontallyScrollable(el)).toBe(true)
  })
})

describe('useTableOverflow composable', () => {
  let observed: HTMLElement[]

  beforeEach(() => {
    observed = []
    vi.stubGlobal('ResizeObserver', class {
      observe(el: HTMLElement) { observed.push(el) }
      disconnect() { /* 桩实现 */ }
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('挂载后按容器宽度判定，并把容器交给 ResizeObserver 监听', async () => {
    const wrap = ref<HTMLElement | null>(null)
    const Comp = defineComponent({
      setup() {
        const { scrollable, update } = useTableOverflow(wrap)
        return { wrap, scrollable, update }
      },
      template: '<div ref="wrap" class="wrap" />',
    })

    const wrapper = mount(Comp)
    await nextTick()
    const vm = wrapper.vm as unknown as { scrollable: boolean; update: () => void }

    // 初始 0/0 → 不可滚动
    expect(vm.scrollable).toBe(false)
    expect(observed).toHaveLength(1)

    // 模拟内容变宽后手动重算（翻页 / 换筛选的兜底路径）
    const el = wrapper.find('.wrap').element as HTMLElement
    stubBox(el, 300, 120)
    vm.update()
    expect(vm.scrollable).toBe(true)

    wrapper.unmount()
  })

  it('没有 ResizeObserver 的环境退化为手动重算，不阻断挂载', async () => {
    vi.unstubAllGlobals()
    const wrap = ref<HTMLElement | null>(null)
    const Comp = defineComponent({
      setup() {
        const { scrollable, update } = useTableOverflow(wrap)
        return { wrap, scrollable, update }
      },
      template: '<div ref="wrap" class="wrap" />',
    })

    const wrapper = mount(Comp)
    await nextTick()
    const vm = wrapper.vm as unknown as { scrollable: boolean; update: () => void }
    expect(vm.scrollable).toBe(false)

    const el = wrapper.find('.wrap').element as HTMLElement
    stubBox(el, 260, 100)
    vm.update()
    expect(vm.scrollable).toBe(true)
    wrapper.unmount()
  })
})
