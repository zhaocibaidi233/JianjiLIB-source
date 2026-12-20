/**
 * 空闲锁屏 / 自动锁定（FE-01）。
 *
 * 共用机器（借还台、编目机）上馆员离开后，会话令牌仍可被继任者直接使用。
 * 本模块在空闲超过可配阈值后进入锁屏：界面整体遮罩，必须重新输入当前账号
 * 密码解锁；**不清令牌、不影响已提交的数据**——锁屏只是交互层阻断，后端
 * 会话仍然有效，解锁后继续使用。
 *
 * 多标签页一致性：锁定 / 解锁状态与设置都持久化到 localStorage，本模块监听
 * `storage` 事件，其它标签页锁定或解锁后本机同步跟随。滑动续期冲突：空闲
 * 计时只认「最后一次真实操作」，标签页后台活动不会续期；解锁走重新登录，
 * 顺带刷新滑动会话。
 */
import { reactive } from 'vue'

const STATE_KEY = 'jianji.lock.state'
const SETTINGS_KEY = 'jianji.lock.settings'

const DEFAULT_IDLE_MINUTES = 15
const MIN_IDLE_MINUTES = 1
const MAX_IDLE_MINUTES = 240
/** 探测间隔（秒）：阈值判断不需要高频，10s 粒度对现场体验无差别。 */
const TICK_SECONDS = 10

export interface LockSettings {
  /** 空闲多少分钟后锁屏；默认 15，夹在 1–240 之间。 */
  idleMinutes: number
  /** 「本机信任」天数：>0 时在该窗口内不触发空闲锁屏；0 = 每次空闲都锁。 */
  trustDays: number
}

interface PersistedState {
  locked: boolean
  lockedAt: number | null
  trustedUntil: number | null
  /** 最近一次真实操作时刻；跨标签页同步，避免后台空闲标签页按旧基线把前台页锁死。 */
  lastActivity: number | null
}

const DEFAULTS: LockSettings = { idleMinutes: DEFAULT_IDLE_MINUTES, trustDays: 0 }

function clampIdle(minutes: number): number {
  if (!Number.isFinite(minutes)) return DEFAULT_IDLE_MINUTES
  return Math.min(MAX_IDLE_MINUTES, Math.max(MIN_IDLE_MINUTES, Math.round(minutes)))
}

function readSettings(): LockSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return { ...DEFAULTS }
    const parsed = JSON.parse(raw) as Partial<LockSettings>
    return {
      idleMinutes: clampIdle(Number(parsed.idleMinutes ?? DEFAULT_IDLE_MINUTES)),
      trustDays: Number(parsed.trustDays ?? 0) >= 0 ? Math.floor(Number(parsed.trustDays ?? 0)) : 0,
    }
  } catch {
    return { ...DEFAULTS }
  }
}

function persistSettings(settings: LockSettings) {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings))
  } catch {
    /* 存储不可用时只用内存值，不阻断锁屏 */
  }
}

function readState(): PersistedState {
  const fallback: PersistedState = { locked: false, lockedAt: null, trustedUntil: null, lastActivity: null }
  try {
    const raw = localStorage.getItem(STATE_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<PersistedState>
    return {
      locked: !!parsed.locked,
      lockedAt: typeof parsed.lockedAt === 'number' ? parsed.lockedAt : null,
      trustedUntil: typeof parsed.trustedUntil === 'number' ? parsed.trustedUntil : null,
      lastActivity: typeof parsed.lastActivity === 'number' ? parsed.lastActivity : null,
    }
  } catch {
    return fallback
  }
}

function persistState(state: PersistedState) {
  try {
    localStorage.setItem(STATE_KEY, JSON.stringify(state))
  } catch {
    /* 存储不可用时仍保持内存状态 */
  }
}

/** 锁屏响应式状态；组件直接读 `lockState.locked` 渲染遮罩。 */
export const lockState = reactive<{
  locked: boolean
  lockedAt: number | null
  lastActivity: number
  trustedUntil: number | null
}>({
  locked: false,
  lockedAt: null,
  lastActivity: Date.now(),
  trustedUntil: null,
})

let settings: LockSettings = readSettings()
let timer: ReturnType<typeof setInterval> | null = null
let disposed = false
let unlockedListeners: Array<() => void> = []

function syncFromPersisted() {
  const persisted = readState()
  lockState.locked = persisted.locked
  lockState.lockedAt = persisted.lockedAt
  lockState.trustedUntil = persisted.trustedUntil
  if (persisted.locked) {
    // 已锁定标签页不更新空闲基线；解锁后再重置。
  } else {
    lockState.lastActivity = persisted.lastActivity ?? Date.now()
  }
}

function checkIdle() {
  if (disposed || lockState.locked) return
  const now = Date.now()
  if (lockState.trustedUntil && now < lockState.trustedUntil) return
  const threshold = settings.idleMinutes * 60_000
  if (now - lockState.lastActivity >= threshold) lockSession()
}

function onStorage(event: StorageEvent) {
  if (event.key === STATE_KEY) {
    syncFromPersisted()
    if (!lockState.locked) unlockedListeners.forEach((fn) => fn())
  } else if (event.key === SETTINGS_KEY) {
    settings = readSettings()
  }
}

const ACTIVITY_EVENTS = ['pointerdown', 'keydown', 'touchstart', 'wheel', 'mousemove'] as const

function onActivity() {
  touchActivity()
}

/** 记录一次用户操作；已锁定时不续期（必须密码解锁）。 */
export function touchActivity() {
  if (disposed || lockState.locked) return
  lockState.lastActivity = Date.now()
}

/** 进入锁屏：持久化状态，不清令牌、不清表单。 */
export function lockSession() {
  lockState.locked = true
  lockState.lockedAt = Date.now()
  persistState({
    locked: true,
    lockedAt: lockState.lockedAt,
    trustedUntil: lockState.trustedUntil,
    lastActivity: lockState.lastActivity,
  })
}

/** 解锁：清除持久化状态，重置空闲基线。 */
export function unlockSession() {
  lockState.locked = false
  lockState.lockedAt = null
  lockState.lastActivity = Date.now()
  persistState({ locked: false, lockedAt: null, trustedUntil: lockState.trustedUntil, lastActivity: lockState.lastActivity })
  unlockedListeners.forEach((fn) => fn())
}

/** 退出登录 / 会话失效时清掉锁屏残留，避免下次进入还挂着遮罩。 */
export function clearSessionLock() {
  lockState.locked = false
  lockState.lockedAt = null
  lockState.trustedUntil = null
  lockState.lastActivity = Date.now()
  try {
    localStorage.removeItem(STATE_KEY)
  } catch {
    /* 忽略存储异常 */
  }
}

export function getLockSettings(): LockSettings {
  return { ...settings }
}

/**
 * 配置空闲阈值与本机信任天数。`trustDays > 0` 时写入信任截止时刻；
 * `trustDays = 0` 清除信任窗口。
 */
export function configureSessionLock(patch: Partial<LockSettings>): LockSettings {
  settings = {
    idleMinutes: clampIdle(Number(patch.idleMinutes ?? settings.idleMinutes)),
    trustDays: Math.max(0, Math.floor(Number(patch.trustDays ?? settings.trustDays))),
  }
  persistSettings(settings)
  if (settings.trustDays > 0) {
    lockState.trustedUntil = Date.now() + settings.trustDays * 86_400_000
  } else {
    lockState.trustedUntil = null
  }
  persistState({
    locked: lockState.locked,
    lockedAt: lockState.lockedAt,
    trustedUntil: lockState.trustedUntil,
    lastActivity: lockState.lastActivity,
  })
  return settings
}

/** 注册解锁回调（用于组件关闭遮罩、归还焦点）。返回注销函数。 */
export function onSessionUnlock(fn: () => void): () => void {
  unlockedListeners.push(fn)
  return () => {
    unlockedListeners = unlockedListeners.filter((x) => x !== fn)
  }
}

/**
 * 启动锁屏监听。幂等：重复调用只起一套定时器与事件监听。
 * 返回 dispose 供测试 / 卸载清理。
 */
export function initSessionLock(): () => void {
  if (disposed) {
    disposed = false
  }
  syncFromPersisted()
  if (timer === null) {
    timer = setInterval(checkIdle, TICK_SECONDS * 1_000)
  }
  window.addEventListener('storage', onStorage)
  for (const eventName of ACTIVITY_EVENTS) {
    window.addEventListener(eventName, onActivity, { passive: true })
  }
  return () => disposeSessionLock()
}

export function disposeSessionLock() {
  disposed = true
  if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
  window.removeEventListener('storage', onStorage)
  for (const eventName of ACTIVITY_EVENTS) {
    window.removeEventListener(eventName, onActivity)
  }
  unlockedListeners = []
}
