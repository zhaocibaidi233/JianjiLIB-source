/**
 * 全局后端连接状态（FE-07）。
 *
 * 后端不可达时顶部常驻提示并按退避自动重连；恢复后自动消隐。与工作台里
 * 「数据可能不是最新」的页面级横幅分工：那条说「数据旧了」，这条说「连不上」，
 * 两者不重复展示同一问题。
 */
import { reactive } from 'vue'
import { get } from './api'

export const connectivityState = reactive({
  /** 当前是否认为后端可达。 */
  online: true,
  /** 正在探测中（控制转圈 / 禁用按钮）。 */
  probing: false,
  /** 首次掉线时刻（离线提示用）。 */
  downSince: null as number | null,
  /** 最近一次探测时刻。 */
  lastChecked: null as number | null,
  consecutiveFailures: 0,
})

const ONLINE_PROBE_INTERVAL = 60_000
const BACKOFF_BASE = 5_000
const BACKOFF_CAP = 30_000

let timer: ReturnType<typeof setTimeout> | null = null
let started = false

function backoffMs(): number {
  const failures = Math.min(connectivityState.consecutiveFailures, 4)
  return Math.min(BACKOFF_CAP, BACKOFF_BASE * 2 ** failures)
}

function isNetworkFailure(err: unknown): boolean {
  const status = (err as { status?: number } | null)?.status
  if (status === undefined) return true
  return status === 0 || status >= 500
}

/** 路由切换主动取消的请求（含探活 /health）：不算后端掉线，避免弹红条。 */
function isCanceled(err: unknown): boolean {
  const e = err as { signal?: { aborted?: boolean }; code?: string } | null
  return Boolean(e?.signal?.aborted) || e?.code === 'ERR_CANCELED' || e?.code === 'CanceledError'
}

async function probe(): Promise<boolean> {
  connectivityState.probing = true
  try {
    await get('/health')
    connectivityState.online = true
    connectivityState.downSince = null
    connectivityState.consecutiveFailures = 0
    connectivityState.lastChecked = Date.now()
    return true
  } catch (err) {
    if (isCanceled(err)) return false
    if (isNetworkFailure(err)) {
      connectivityState.online = false
      connectivityState.consecutiveFailures += 1
      if (!connectivityState.downSince) connectivityState.downSince = Date.now()
      connectivityState.lastChecked = Date.now()
    }
    return false
  } finally {
    connectivityState.probing = false
  }
}

function schedule() {
  if (timer !== null) clearTimeout(timer)
  const delay = connectivityState.online ? ONLINE_PROBE_INTERVAL : backoffMs()
  timer = setTimeout(() => {
    void probe().then(schedule)
  }, delay)
}

/** 启动连接看门狗；幂等。 */
export function startConnectivityWatchdog(): void {
  if (started) return
  started = true
  void probe()
  schedule()
}

export function stopConnectivityWatchdog(): void {
  started = false
  if (timer !== null) {
    clearTimeout(timer)
    timer = null
  }
}

/**
 * 请求失败时上报：网络层失败 / 上游空 5xx 记为离线；4xx、401 不影响连接状态。
 */
export function reportRequestFailure(err: unknown): void {
  if (isCanceled(err)) return
  if (isNetworkFailure(err)) {
    connectivityState.online = false
    connectivityState.consecutiveFailures += 1
    if (!connectivityState.downSince) connectivityState.downSince = Date.now()
  }
}

/** 手动重连：立即探一次，成功则消隐；之后回到退避节奏。 */
export async function reconnectNow(): Promise<boolean> {
  const ok = await probe()
  schedule()
  return ok
}
