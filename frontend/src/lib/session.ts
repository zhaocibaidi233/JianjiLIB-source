/**
 * 会话失效保护（FE-02）。
 *
 * 旧行为：401 → 清令牌 → 直接跳登录页，正在编目的长表单与滚动位置全部丢失。
 * 新行为：
 *  1. 静默校验看门狗周期性探活；401 时**不跳走**，就地弹重登录模态框，
 *     底层表单与滚动位置原样保留；
 *  2. 重登成功刷新会话令牌后关闭模态框继续工作；放弃则走退出登录；
 *  3. 临近会话寿命时给一次软预警：优先用后端下发的 `expires_at`（登录响应 /
 *     `/auth/status`），没有时按「签发时刻 + 后端配置的会话天数」估算。会话天数
 *     与预警天数来自 `clientConfig`（后端 `core/config.py` 唯一真源），不再写死。
 */
import { reactive } from 'vue'
import { ApiError, get, getToken } from './api'
import { auth, logout } from './auth'
import { clientConfig, EXPIRES_AT_KEY } from './clientConfig'
import { toast } from './toast'

/** 兜底会话寿命天数（仅在 clientConfig 尚未从后端加载时使用）。 */
export const SESSION_DAYS = 30
/** 兜底预警天数（同上）。 */
export const WARN_BEFORE_DAYS = 3
/** 看门狗探测间隔（毫秒）。 */
const WATCHDOG_INTERVAL = 5 * 60_000
const DAY_MS = 86_400_000

const ISSUED_AT_KEY = 'jianji.token.issuedAt'

export const sessionState = reactive({
  /** 就地重登录模态框是否打开。 */
  reLoginOpen: false,
  /** 展示给用户的失效原因。 */
  reason: '',
  /** 最近一次成功探活时间戳。 */
  checkedAt: null as number | null,
})

let watchdog: ReturnType<typeof setInterval> | null = null
let warned = false

function expiresAtMs(): number {
  // 1) 优先用后端下发的到期时刻（来自会话表 expires_at，滑动续期后也准确）
  let raw: string | null = null
  try {
    raw = localStorage.getItem(EXPIRES_AT_KEY)
  } catch {
    raw = null
  }
  if (raw) {
    const at = Date.parse(raw)
    if (Number.isFinite(at) && at > 0) return at
  }
  // 2) 兜底：签发时刻 + 后端配置的会话天数
  let issued = 0
  try {
    issued = Number(localStorage.getItem(ISSUED_AT_KEY))
  } catch {
    issued = 0
  }
  if (!Number.isFinite(issued) || issued <= 0) return 0
  return issued + clientConfig.sessionDays * DAY_MS
}

function maybeWarn() {
  if (warned) return
  const remaining = expiresAtMs() - Date.now()
  const warnBefore = clientConfig.sessionWarnBeforeDays * DAY_MS
  if (remaining > 0 && remaining <= warnBefore) {
    warned = true
    toast('登录会话即将到期，建议保存当前工作后重新登录', 'info')
  }
}

/** 打开就地重登录模态框；不清令牌、不跳路由。 */
export function openReLogin(reason: string) {
  sessionState.reLoginOpen = true
  sessionState.reason = reason
}

/** 关闭模态框（重登成功后调用）。 */
export function closeReLogin() {
  sessionState.reLoginOpen = false
  sessionState.reason = ''
}

/** 重置「已预警」标记（重新登录 / 测试用）。 */
export function resetSessionWarn() {
  warned = false
}

async function validateSession() {
  if (!getToken() || !auth.authenticated) return
  try {
    await get('/auth/me')
    sessionState.checkedAt = Date.now()
    maybeWarn()
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      openReLogin('登录已过期，请重新验证身份后继续工作')
    }
    // 网络不可达交给全局连接状态条（FE-07），这里不打断页面。
  }
}

function onSessionExpired() {
  openReLogin('登录已过期，请重新验证身份后继续工作')
}

/** 启动看门狗；幂等。401 事件监听挂在模块加载期，与探活定时器解耦。 */
export function startSessionWatchdog() {
  if (watchdog === null) {
    void validateSession()
    watchdog = setInterval(validateSession, WATCHDOG_INTERVAL)
  }
}

export function stopSessionWatchdog() {
  if (watchdog !== null) {
    clearInterval(watchdog)
    watchdog = null
  }
}

// 401 统一入口：就地弹框，不清令牌、不跳路由。
if (typeof window !== 'undefined') {
  window.addEventListener('jianji:session-expired', onSessionExpired)
}

/** 退出登录并清掉会话相关残留。 */
export async function signOutAndClear(): Promise<void> {
  stopSessionWatchdog()
  closeReLogin()
  resetSessionWarn()
  await logout()
  try {
    localStorage.removeItem(ISSUED_AT_KEY)
  } catch {
    /* 忽略存储异常 */
  }
}
