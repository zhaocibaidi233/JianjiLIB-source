import { reactive } from 'vue'

export type ThemeMode = 'light' | 'dark'

const KEY = 'jianji.theme'

/**
 * 隐私模式 / 存储被策略禁用时，`localStorage` 读写会直接抛 SecurityError。
 * 主题读取发生在错误边界安装之前，这里必须兜住，不能让白屏。
 */
function safeStorage(): Storage | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

function initial(): ThemeMode {
  let saved: string | null = null
  try {
    saved = safeStorage()?.getItem(KEY) ?? null
  } catch {
    saved = null
  }
  if (saved === 'dark' || saved === 'light') return saved
  try {
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export const themeState = reactive<{ mode: ThemeMode }>({ mode: 'light' })

export function applyTheme(mode: ThemeMode) {
  themeState.mode = mode
  document.documentElement.dataset.theme = mode
  // 旧版 Element Plus 页面按 html.dark 切换暗色，与新主题保持同步
  document.documentElement.classList.toggle('dark', mode === 'dark')
  document.documentElement.style.colorScheme = mode
  try {
    safeStorage()?.setItem(KEY, mode)
  } catch {
    /* 存储不可用时只保留内存主题，不阻断界面 */
  }
}

export function toggleTheme() {
  applyTheme(themeState.mode === 'dark' ? 'light' : 'dark')
}

export function initTheme() {
  applyTheme(initial())
}
