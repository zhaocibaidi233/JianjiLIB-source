import { reactive } from 'vue'
import { get, post, setToken, getToken, ApiError } from './api'
import { applyClientConfig, EXPIRES_AT_KEY } from './clientConfig'
import { clearSessionLock } from './sessionLock'
import { resetDashboardCache } from '../stores/dashboard'
import { resetLibrariesCache } from '../stores/libraries'
import { clearSearchHistory } from './commandSearch'

export interface AuthUser {
  id: number
  username: string
  display_name: string
  enabled: boolean
  role_id: number | null
  role_name: string | null
  role_title: string | null
  permissions: Record<string, string>
  levels: Record<string, string>
  is_admin: boolean
  last_login_at: string | null
  created_at: string | null
}

interface AuthState {
  ready: boolean
  enabled: boolean
  needsSetup: boolean
  authenticated: boolean
  /**
   * 状态探测失败（瞬时 502 / 超时等）：后端不可达时不把鉴权开关放开，
   * 路由守卫据此拒绝进入后台，保持 Fail-Closed（4.2 Fail-Open 修复）。
   */
  unavailable: boolean
  /** 管理员是否打开了「允许自助注册」。开着时登录页才显示「申请开通」入口。 */
  registrationOpen: boolean
  user: AuthUser | null
  error: string
}

export const auth = reactive<AuthState>({
  ready: false,
  enabled: false,
  needsSetup: false,
  authenticated: false,
  unavailable: false,
  registrationOpen: false,
  user: null,
  error: '',
})

let readyPromise: Promise<void> | null = null

interface StatusResponse {
  enabled: boolean
  needs_setup: boolean
  authenticated: boolean
  user: AuthUser | null
  registration_open?: boolean
  session_days?: number
  expires_at?: string | null
  config?: unknown
}

interface TokenResponse {
  token: string
  user: AuthUser
  message?: string
  expires_at?: string | null
}

export function ensureAuthReady(force = false): Promise<void> {
  if (auth.ready && !force) return Promise.resolve()
  if (readyPromise && !force) return readyPromise
  if (force) readyPromise = null
  readyPromise = (async () => {
    try {
      const data = await get<StatusResponse>('/auth/status')
      auth.unavailable = false
      auth.enabled = !!data.enabled
      auth.needsSetup = !!data.needs_setup
      auth.authenticated = !!data.authenticated
      // 后端已经算好「登录已启用 **且** 管理员开了开关」；前端不要再自己拼条件，
      // 否则两边口径迟早分叉（漏一个就变成"开关开了但入口不出现"）。
      auth.registrationOpen = !!data.registration_open
      auth.user = data.user
      auth.error = ''
      // 后端下发的非敏感客户端配置（超时 / 会话天数 / 分页默认值 / 上传上限…）
      if (data.config) applyClientConfig(data.config)
      if (data.authenticated && data.expires_at) {
        try {
          localStorage.setItem(EXPIRES_AT_KEY, data.expires_at)
        } catch {
          /* 存储不可用时忽略到期时刻，会话兜底走签发时刻估算 */
        }
      }
      if (!data.authenticated) setToken(null)
    } catch (error) {
      // 后端瞬时不可达（502 / 超时 / 断网）：不把 `enabled` 放开——否则后台路由与
      // 写按钮会在没有鉴权依据的情况下全部放行（Fail-Open）。只标记 unavailable，
      // 路由守卫据此拒绝后台；登录页据此展示重试。已有本地会话状态保留到下次探测。
      auth.unavailable = true
      auth.error = error instanceof ApiError ? error.detail : '无法连接后端服务'
    } finally {
      auth.ready = true
    }
  })()
  return readyPromise
}

export async function login(username: string, password: string): Promise<void> {
  const data = await post<TokenResponse>('/auth/login', {
    username,
    password,
  })
  setToken(data.token, data.expires_at ?? null)
  auth.enabled = true
  auth.unavailable = false
  auth.needsSetup = false
  auth.authenticated = true
  auth.user = data.user
  auth.error = ''
  // 新会话重新计空闲时间；清掉上一轮可能残留的锁屏遮罩。
  clearSessionLock()
}

export async function setupAdmin(
  username: string,
  password: string,
  displayName: string,
): Promise<void> {
  const data = await post<TokenResponse>('/auth/setup', {
    username,
    password,
    display_name: displayName || null,
  })
  setToken(data.token, data.expires_at ?? null)
  auth.enabled = true
  auth.unavailable = false
  auth.needsSetup = false
  auth.authenticated = true
  auth.user = data.user
  auth.error = ''
}

/**
 * 提交自助注册**申请**（不产生账号、不会登录）。
 *
 * 只在 `auth.registrationOpen` 为真时才有入口，但**不能只靠前端判断**：
 * 后端 `/api/auth/register` 自己会再校验一次开关（前端判断只是不给死按钮）。
 * 管理员可能在页面打开后才把开关关掉，这时后端返 403，把 detail 原样带给用户即可。
 */
export async function register(
  username: string,
  password: string,
  note = '',
): Promise<string> {
  const data = await post<{ ok: boolean; id: number; message: string }>('/auth/register', {
    username,
    password,
    note: note.trim() || null,
  })
  return data.message || '申请已提交，管理员批准后即可用这个账号和密码登录'
}

export async function logout(): Promise<void> {
  try {
    await post('/auth/logout')
  } catch {
    /* 令牌已失效也应清掉本地状态 */
  }
  setToken(null)
  auth.authenticated = false
  auth.user = null
  auth.unavailable = false
  clearSessionLock()
  // 公用电脑：登出时一并清掉工作台 KPI/逾期名单、图书库列表与全局检索历史，
  // 下一位馆员登录看不到前人的业务数据。
  resetDashboardCache()
  resetLibrariesCache()
  clearSearchHistory()
  // 丢掉缓存：登录页会重新取一次 /auth/status。管理员是在**别的**会话里
  // 改「允许自助注册」开关的，不重新取的话这里永远显示的是登录前的旧值
  // ——「开关明明开了、登录页却没有申请入口」有一半是这么来的。
  auth.ready = false
  readyPromise = null
}

export async function refreshMe(): Promise<void> {
  if (!getToken()) return
  try {
    auth.user = await get<AuthUser>('/auth/me')
    auth.authenticated = true
  } catch (error) {
    // 只有 401（令牌明确失效）才清登录态；网络抖动 / 5xx 等临时失败保留上一份
    // 用户信息，避免一次瞬时故障把已登录馆员踢回登录页。
    if (error instanceof ApiError && error.status === 401) {
      auth.authenticated = false
      auth.user = null
    }
  }
}

export function isLoggedIn(): boolean {
  return !auth.enabled || auth.authenticated
}

export function can(module: string | undefined, level: 'read' | 'write' = 'read'): boolean {
  if (!module) return true
  if (!auth.enabled) return true
  if (!auth.user) return false
  if (auth.user.is_admin) return true
  const granted = auth.user.levels?.[module] || 'none'
  return level === 'read' ? granted === 'read' || granted === 'write' : granted === 'write'
}

export function defaultRoute(): string {
  return '/admin'
}

// 会话失效统一走 lib/session.ts 的 `jianji:session-expired`（就地弹重登录框，
// 保留表单）；旧的 `jianji:unauthorized` 已无任何派发方，不再保留死监听。
