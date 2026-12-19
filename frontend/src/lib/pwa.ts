/**
 * PWA 状态探测：是否已以独立安装模式打开（standalone / 原生应用外壳）。
 * 用于在门户隐藏「添加到主屏幕」之类的安装提示。
 */
export function isStandalone(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  if (window.matchMedia('(display-mode: standalone)').matches) return true
  const nav = window.navigator as unknown as { standalone?: boolean }
  return nav.standalone === true
}
