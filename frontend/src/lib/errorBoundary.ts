/**
 * 全局错误边界状态（FE-03）。
 *
 * 此前任一组件渲染 / 事件处理抛错都会整页白屏，现场只能截图猜。这里把致命错误
 * 收敛到一个响应式状态：根组件 `onErrorCaptured` 与 `app.config.errorHandler`
 * 都写入同一份记录，错误页据此渲染「复制诊断信息 / 重试 / 回首页」，不再白屏。
 */
import { reactive } from 'vue'
import { ApiError, getLastRequestId } from './api'

/** 前端版本号：构建期可由 VITE_APP_VERSION 覆盖，兜底取 package.json 版本。 */
export const APP_VERSION = import.meta.env.VITE_APP_VERSION || '1.1.28'

export interface FatalError {
  message: string
  /** Vue 报错信息位置（如 render function / v-on handler / watcher）。 */
  info: string
  stack: string
  requestId: string
  route: string
  version: string
  at: string
}

export const fatalError = reactive<{ error: FatalError | null }>({ error: null })

function messageOf(err: unknown): string {
  if (err instanceof ApiError) return err.detail || `请求失败（HTTP ${err.status}）`
  if (err instanceof Error) return err.message
  return String(err)
}

function stackOf(err: unknown): string {
  if (err instanceof Error && typeof err.stack === 'string') return err.stack
  return ''
}

/** 记录一次致命错误；重复报错覆盖旧记录。 */
export function reportFatalError(err: unknown, info: string) {
  fatalError.error = {
    message: messageOf(err),
    info: info || '未知错误位置',
    stack: stackOf(err),
    requestId: getLastRequestId(),
    route: typeof window !== 'undefined' ? window.location.pathname : '',
    version: APP_VERSION,
    at: new Date().toISOString(),
  }
}

/** 清除致命错误状态（错误页「回到首页 / 重试」后调用）。 */
export function clearFatalError() {
  fatalError.error = null
}

/** 拼接诊断信息文本（复制到剪贴板 / 报障单）。 */
export function formatDiagnostics(error: FatalError): string {
  const lines = [
    `简籍前端错误报告`,
    `版本：${error.version}`,
    `路由：${error.route || '未知'}`,
    `请求 ID：${error.requestId || '无'}`,
    `时间：${error.at}`,
    `错误位置：${error.info}`,
    `错误信息：${error.message}`,
  ]
  if (error.stack) lines.push('', '堆栈：', error.stack)
  return lines.join('\n')
}
