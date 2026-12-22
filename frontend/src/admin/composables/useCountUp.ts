import { onBeforeUnmount, ref, watch, type Ref } from 'vue'

/**
 * 数字滚动：数据到位时从旧值缓动到新值，用在 KPI、累计值这类「读数」上。
 *
 * - 尊重 `prefers-reduced-motion`：系统开启减少动效时直接落终值，不做动画。
 * - 测试环境（`MODE === 'test'`）不动画：jsdom 里 rAF 时序不可靠，断言要拿到终值。
 * - 只在数值真的变化时播放；首次渲染若数据已在缓存里（source 初值即终值）则不闪一下。
 */
export function useCountUp(source: Ref<number>, duration = 620): Ref<number> {
  const display = ref(source.value)
  let raf = 0

  const canAnimate =
    import.meta.env.MODE !== 'test' &&
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    !window.matchMedia('(prefers-reduced-motion: reduce)').matches

  function settle(to: number) {
    cancelAnimationFrame(raf)
    display.value = to
  }

  function run(to: number, from: number) {
    cancelAnimationFrame(raf)
    if (!canAnimate || from === to || duration <= 0) {
      settle(to)
      return
    }
    const start = performance.now()
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration)
      const eased = 1 - (1 - t) ** 3
      display.value = Math.round(from + (to - from) * eased)
      if (t < 1) {
        raf = requestAnimationFrame(tick)
      } else {
        display.value = to
      }
    }
    raf = requestAnimationFrame(tick)
  }

  watch(source, (to, prev) => {
    run(to, canAnimate && prev === 0 ? 0 : display.value)
  })

  onBeforeUnmount(() => cancelAnimationFrame(raf))

  return display
}
