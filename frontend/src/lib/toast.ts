import { reactive } from 'vue'

export type ToastKind = 'success' | 'error' | 'info'

export interface ToastItem {
  id: number
  message: string
  kind: ToastKind
}

/** 同屏最多保留的 toast 条数：超出时最旧的一条先移出，避免连续扫码/批量操作时堆叠遮挡内容 */
export const MAX_TOASTS = 5

/** 成功/信息提示自动消失时长（毫秒） */
export const TOAST_DURATION = 3200

export const toasts = reactive<ToastItem[]>([])

let seq = 0

export function dismissToast(id: number) {
  const index = toasts.findIndex((item) => item.id === id)
  if (index >= 0) toasts.splice(index, 1)
}

/**
 * 弹出提示。
 * @param timeout 毫秒；省略时 success/info 3200ms 自动消失，error 不自动消失（需点 × 关闭，
 *                避免出错信息一闪而过）；显式传 0 也表示常驻，传正数按传入时长消失。
 */
export function toast(message: string, kind: ToastKind = 'success', timeout?: number) {
  const id = ++seq
  toasts.push({ id, message, kind })
  while (toasts.length > MAX_TOASTS) toasts.shift()
  const ttl = timeout ?? (kind === 'error' ? 0 : TOAST_DURATION)
  if (ttl > 0) window.setTimeout(() => dismissToast(id), ttl)
  return id
}

export function toastError(message: string, timeout = 0) {
  return toast(message, 'error', timeout)
}