/**
 * 后台任务轮询（FE-08）。
 *
 * 两条节奏按任务状态退避：
 *  - 有进行中任务（pending/running）：短间隔起步，逐轮渐进拉长，封顶不再暴涨；
 *  - 无任务：拉长到空闲间隔，避免空转。
 *
 * 可见性感知：页面切到后台（document.hidden）暂停定时器；回到前台立即拉一轮，
 * 不等到下一个间隔。组件卸载时清理全部定时器与监听。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'

export interface TaskPollingOptions {
  /** 拉取一轮；返回 true 表示仍有进行中任务（短节奏），false 表示空闲（长节奏）。 */
  tick: () => Promise<boolean>
  /** 进行中任务首期间隔（毫秒），默认 1500。 */
  activeInterval?: number
  /** 每轮在进行中节奏上叠加的间隔（毫秒），默认 300。 */
  activeStep?: number
  /** 进行中间隔封顶（毫秒），默认 3000。 */
  activeMax?: number
  /** 空闲间隔（毫秒），默认 30000。 */
  idleInterval?: number
}

/** 纯函数：按活跃状态与已轮次计算下一轮间隔。 */
export function pollingDelay(
  isActive: boolean,
  pollCount: number,
  options: Pick<TaskPollingOptions, 'activeInterval' | 'activeStep' | 'activeMax' | 'idleInterval'> = {},
): number {
  if (!isActive) return options.idleInterval ?? 30_000
  const base = options.activeInterval ?? 1500
  const step = options.activeStep ?? 300
  const max = options.activeMax ?? 3000
  return Math.min(max, base + step * pollCount)
}

export function useTaskPolling(options: TaskPollingOptions) {
  const active = ref(false)
  let timer: number | undefined
  let pollCount = 0
  // 初始值取当前可见性：挂载前页面可能已在后台，不能默认 false 立刻拉一轮。
  let hidden = typeof document !== 'undefined' && document.hidden
  let inflight = false
  let rerun = false
  let disposed = false

  function clearTimer() {
    if (timer !== undefined) {
      window.clearTimeout(timer)
      timer = undefined
    }
  }

  async function round() {
    if (hidden || disposed) return
    if (inflight) {
      // 上一轮 tick 还没回来（慢接口 / 手动刷新撞上定时轮询）：不并发叠请求，
      // 记下重跑标记，等当前轮结束后立刻补一轮。
      rerun = true
      return
    }
    inflight = true
    let stillActive: boolean
    try {
      stillActive = await options.tick()
    } catch {
      // 拉取失败保持上一轮的活跃判定，下一轮再退避；不把界面卡死。
      stillActive = active.value
    } finally {
      inflight = false
    }
    if (disposed) return
    active.value = stillActive
    const delay = pollingDelay(stillActive, pollCount, options)
    pollCount = stillActive ? pollCount + 1 : 0
    clearTimer()
    if (rerun) {
      rerun = false
      void round()
      return
    }
    if (!hidden) timer = window.setTimeout(round, delay)
  }

  /** 回到前台 / 手动刷新：立即拉一轮。 */
  function refreshNow() {
    clearTimer()
    void round()
  }

  function onVisibilityChange() {
    hidden = document.hidden
    if (hidden) {
      clearTimer()
      return
    }
    refreshNow()
  }

  onMounted(() => {
    document.addEventListener('visibilitychange', onVisibilityChange)
    refreshNow()
  })

  onBeforeUnmount(() => {
    disposed = true
    document.removeEventListener('visibilitychange', onVisibilityChange)
    clearTimer()
  })

  return { active, refreshNow }
}
