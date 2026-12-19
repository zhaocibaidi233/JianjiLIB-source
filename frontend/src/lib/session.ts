/**
 * 会话失效保护（FE-02）。
 *
 * 旧行为：401 → 清令牌 → 直接跳登录页，正在编目的长表单与滚动位置全部丢失。
 * 新行为：
 *  1. 静默校验看门狗周期性探活；401 时**不跳走**，就地弹重登录模态框，
 *     底层表单与滚动位置原样保留；
 *  2. 重登成功刷新会话令牌后关闭模态框继续工作；放弃则走退出登录；
 *  3. 临近会话寿命时给一次软预警（当前后端不向下发 TTL，按令牌年龄估算，
 *     阈值常量见下；若现场调整 JIANJI_SESSION_DAYS，需同步这里）。
 */
import { reactive } from 'vue'
import { ApiError, get, getToken } from './api'
import { auth, logout } from './auth'
import { toast } from './toast'

/** 会话寿命天数（与后端默认 SESSION_DAYS 对齐；后端用环境变量覆盖时需同步）。 */
export const SESSION_DAYS = 30
/** 到期前多少天开始软预警。 */
export const WARN_BEFORE_DAYS = 3
/** 看门狗探测间隔（毫秒）。 */
const WATCHDOG_INTERVAL = 5 * 60_000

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

function tokenAgeMs(): number {
  const raw = Number(localStorage.getItem(ISSUED_AT_KEY))
  if (!Number.isFinite(raw) || raw <= 0) return 0
  return Date.now() - raw
}

function maybeWarn() {
  if (warned) return
  const warnAfter = (SESSION_DAYS - WARN_BEFORE_DAYS) * 86_400_000
  if (tokenAgeMs() >= warnAfter) {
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
  await logout()
  try {
    localStorage.removeItem(ISSUED_AT_KEY)
  } catch {
    /* 忽略存储异常 */
  }
}
