import axios, { AxiosError, type AxiosRequestConfig } from 'axios'
import { clientConfig, EXPIRES_AT_KEY } from './clientConfig'
import { friendlyErrorText } from './errorText'

const TOKEN_KEY = 'jianji.token'
const OPERATOR_KEY = 'jianji.operator'
const READER_TOKEN_KEY = 'jianji.reader.token'
/** 令牌签发时刻：后端未下发 expires_at 时的兜底估算依据（见 lib/session.ts）。 */
const ISSUED_AT_KEY = 'jianji.token.issuedAt'

/** 隐私模式 / 存储被禁用时 localStorage 读写会抛 SecurityError，统一兜住。 */
function safeStorage(): Storage | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

export function getToken(): string | null {
  return safeStorage()?.getItem(TOKEN_KEY) ?? null
}

/**
 * 保存/清除登录令牌。
 * @param expiresAt 后端登录响应里的 `expires_at`（ISO 时间）；不传则退回按签发时刻估算。
 */
export function setToken(token: string | null, expiresAt?: string | null) {
  const store = safeStorage()
  if (!store) return
  if (token) {
    store.setItem(TOKEN_KEY, token)
    store.setItem(ISSUED_AT_KEY, String(Date.now()))
    if (expiresAt) store.setItem(EXPIRES_AT_KEY, expiresAt)
    else store.removeItem(EXPIRES_AT_KEY)
  } else {
    store.removeItem(TOKEN_KEY)
    store.removeItem(ISSUED_AT_KEY)
    store.removeItem(EXPIRES_AT_KEY)
    // 署名跟着会话走：退出后下一位馆员登录不应继承上一位的 X-Operator
    store.removeItem(OPERATOR_KEY)
  }
}

export function getOperator(): string {
  return safeStorage()?.getItem(OPERATOR_KEY) || ''
}

export function setOperator(name: string) {
  try {
    safeStorage()?.setItem(OPERATOR_KEY, name)
  } catch {
    /* 存储不可用时忽略署名 */
  }
}

export function getReaderToken(): string | null {
  return safeStorage()?.getItem(READER_TOKEN_KEY) ?? null
}

export function setReaderToken(token: string | null) {
  const store = safeStorage()
  if (!store) return
  if (token) store.setItem(READER_TOKEN_KEY, token)
  else store.removeItem(READER_TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  detail: string
  /** 后端结构化错误码（`detail.code` / `code`）；无机器码时为 undefined。 */
  code?: string
  raw: unknown

  constructor(status: number, detail: string, raw?: unknown, code?: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.code = code
    this.raw = raw
  }
}

/** 从后端结构化错误体里提取机器码；文案仍走 `detailOf`，互不影响。 */
function codeOf(payload: unknown): string | undefined {
  if (!payload || typeof payload !== 'object') return undefined
  const data = payload as Record<string, unknown>
  const detail = data.detail ?? data.message
  if (detail && typeof detail === 'object') {
    const row = detail as Record<string, unknown>
    if (typeof row.code === 'string' && row.code) return row.code
  }
  if (typeof data.code === 'string' && data.code) return data.code
  return undefined
}

function detailOf(payload: unknown): string {
  if (!payload) return ''
  if (typeof payload === 'string') return payload
  if (typeof payload !== 'object') return String(payload)
  const data = payload as Record<string, unknown>
  const detail = data.detail ?? data.message
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const row = item as Record<string, unknown>
          const loc = Array.isArray(row.loc) ? row.loc.slice(1).join('.') : ''
          const msg = typeof row.msg === 'string' ? row.msg : ''
          return loc ? `${loc}：${msg}` : msg
        }
        return ''
      })
      .filter(Boolean)
      .join('；')
  }
  // 结构化 detail：`{message, hint, ...}`。乐观锁 409、905 冲突等都用这个形状——
  // 不认它的话用户只看到 "Request failed with status code 409"（2026-10-25）。
  if (detail && typeof detail === 'object') {
    const row = detail as Record<string, unknown>
    const msg = typeof row.message === 'string' ? row.message : ''
    const hint = typeof row.hint === 'string' ? row.hint : ''
    if (msg) return hint ? `${msg}：${hint}` : msg
  }
  return ''
}

// 默认超时取 clientConfig 的初始兜底值（与后端默认一致）；运行时后端下发
// `config.api_timeout_ms` 等后，请求拦截器会把「仍等于旧默认值」的超时同步到新值，
// 显式按请求覆盖的超时（如导入 120s/180s）不受影响。
let lastApiDefault = clientConfig.apiTimeoutMs
let lastReaderDefault = clientConfig.readerApiTimeoutMs

/** 下载类请求出错时，把 Blob 形态的 JSON 错误体还原成普通对象，供 detailOf 提取。 */
async function decodeBlobErrorBody(error: AxiosError): Promise<void> {
  const data = error.response?.data
  if (!data || typeof Blob === 'undefined' || !(data instanceof Blob)) return
  try {
    const text = await data.text()
    if (!text) {
      error.response!.data = null
      return
    }
    try {
      error.response!.data = JSON.parse(text)
    } catch {
      // 代理返回的 HTML / 纯文本错误页：保留文本（截断），总比空响应好
      error.response!.data = text.slice(0, 500)
    }
  } catch {
    /* Blob 读取失败时保持原样，走默认错误文案 */
  }
}

export const http = axios.create({
  baseURL: '/api',
  // 默认 60s（后端可配）：与旧 legacy 层同一默认（后端卡死时页面不至于挂两分钟）。
  // 已知慢的接口（套录 / 转库 / 快速录入）各自按请求覆盖长超时。
  timeout: clientConfig.apiTimeoutMs,
})

export const readerHttp = axios.create({
  baseURL: '/api',
  timeout: clientConfig.readerApiTimeoutMs,
})

/**
 * 最近一次请求的 `X-Request-Id`（后端 main.py 为每个请求生成并回写响应头）。
 * 错误页复制诊断信息时带上它，现场报障可直接按 ID 对上后端请求日志。
 */
let lastRequestId = ''

export function getLastRequestId(): string {
  return lastRequestId
}

function captureRequestId(headers: unknown) {
  const record = headers as Record<string, unknown> | null
  const raw = record?.['x-request-id'] ?? record?.['X-Request-Id']
  if (typeof raw === 'string' && raw.trim()) lastRequestId = raw.trim()
}

// —— 在途请求登记（FE-06）：路由切换时只取消可安全取消的 GET，提交类请求保留 ——
import { pendingRequests } from './pendingRequests'
import { reportRequestFailure } from './connectivity'

/** 幂等 GET 网络错误最多重试次数；退避 300ms → 600ms。 */
const MAX_RETRY = 2
const RETRY_BASE_DELAY = 300
const RETRYABLE_METHODS = new Set(['get'])

/** 路由切换时调用：中止所有可取消的在途 GET（列表 / 详情拉取），提交类不受影响。 */
export function abortCancelableRequests(): void {
  pendingRequests.abortCancelable()
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

http.interceptors.request.use((config) => {
  // 后端下发的新超时要同步进 axios defaults：否则下一次请求仍读到创建实例时
  // 捕获的旧默认值，配置只对第一个请求生效。显式按请求覆盖的超时（导入 120s/
  // 180s）与旧默认值不同，保持原样不动。
  if (config.timeout === undefined || config.timeout === lastApiDefault) {
    config.timeout = clientConfig.apiTimeoutMs
  }
  if (clientConfig.apiTimeoutMs !== lastApiDefault) {
    lastApiDefault = clientConfig.apiTimeoutMs
    http.defaults.timeout = lastApiDefault
  }
  const method = (config.method || 'get').toLowerCase()
  const controller = new AbortController()
  // 合并调用方传入的外部 AbortSignal：外部 abort 时内部控制器一并中止；
  // 直接覆盖 config.signal 会把调用方的取消链路丢掉。
  const external = config.signal
  if (external) {
    if (external.aborted) {
      controller.abort()
    } else {
      external.addEventListener?.('abort', () => controller.abort(), { once: true })
    }
  }
  config.signal = controller.signal
  const id = pendingRequests.register(controller, method === 'get')
  ;(config as unknown as Record<string, unknown>)._pendingId = id

  const token = getToken()
  if (token) {
    // FE-05：前端只发 `Authorization: Bearer`。登录令牌与 agent 长期令牌都由
    // 后端 services/auth.py 的 token_from_request 从 Authorization 解析；
    // 不再把登录令牌复制到 `X-Access-Token`（那头只服务于部署级共享密钥的
    // 直连脚本，Web 界面不需要）。共享密钥部署的 agent 客户端同样走
    // Authorization 持长期令牌。
    config.headers.Authorization = `Bearer ${token}`
  }
  const operator = getOperator()
  if (operator) {
    try {
      // HTTP 头字段值只能是 ASCII，中文署名必须 percent-encode（后端 unquote 还原）
      config.headers['X-Operator'] = encodeURIComponent(operator)
    } catch {
      /* localStorage 里是坏值时忽略署名，不阻断请求 */
    }
  }
  return config
})

http.interceptors.response.use(
  (response) => {
    captureRequestId(response.headers)
    const id = (response.config as unknown as Record<string, unknown>)?._pendingId as number | undefined
    pendingRequests.eject(id)
    return response
  },
  async (error: AxiosError) => {
    captureRequestId(error.response?.headers)
    const errId = (error.config as unknown as Record<string, unknown>)?._pendingId as number | undefined
    pendingRequests.eject(errId)
    // 路由切换主动取消：直接拒绝，不进重试、不弹会话失效。
    if (axios.isCancel(error)) {
      return Promise.reject(error)
    }
    // 文件下载（responseType: 'blob'）失败时，FastAPI 的 JSON 错误体也会被包成 Blob，
    // 不还原的话用户只看到 "Request failed with status code 400" 而不是「无数据可导出」。
    await decodeBlobErrorBody(error)
    const method = (error.config?.method || 'get').toLowerCase()
    // 重试计数留在内部配置属性上：不向服务端发 `x-retry-count` 头。
    const retryCount = Number((error.config as unknown as Record<string, unknown>)?._retryCount ?? 0)
    // 只对幂等 GET 的网络错误（无响应）有限次退避重试；4xx/5xx 与非幂等方法不重试。
    if (RETRYABLE_METHODS.has(method) && !error.response && retryCount < MAX_RETRY) {
      const retryConfig = error.config!
      ;(retryConfig as unknown as Record<string, unknown>)._retryCount = retryCount + 1
      const delay = RETRY_BASE_DELAY * 2 ** retryCount
      return sleep(delay).then(() => {
        // 退避醒来后请求可能已被路由切换取消：不再重发，直接按取消拒绝。
        if (retryConfig.signal?.aborted) return Promise.reject(error)
        return http.request(retryConfig)
      })
    }
    reportRequestFailure(error)
    const status = error.response?.status ?? 0
    const url = error.config?.url || ''
    let message: string
    if (detailOf(error.response?.data)) {
      message = detailOf(error.response?.data)
    } else if (error.code === 'ECONNABORTED' || /timeout/i.test(error.message || '')) {
      message = '请求超时：服务响应过慢，请稍后重试'
    } else if (status === 0) {
      message = '无法连接后端服务，请确认服务已启动'
    } else if (status === 401) {
      message = '登录已过期，请重新登录'
    } else if (status === 403) {
      message = '没有权限执行此操作'
    } else if (status >= 500 && !error.response?.data) {
      // ⚠️ 「5xx 且响应体为空」= **代理没连上后端**，不是后端自己报错：
      // FastAPI 的 500 一定带 JSON detail；vite dev / nginx 在上游拒连时
      // 自己回一个空 5xx。别把人指去"查看后端日志"——后端根本没跑起来。
      message = `无法连接后端服务（HTTP ${status} 空响应）：请确认后端已启动，或检查前端代理配置`
    } else {
      message = error.message || '请求失败'
    }

    if (status === 401 && !url.includes('/auth/login')) {
      // FE-02：不清令牌、不跳路由——由会话模块就地弹重登录框，保留表单与滚动位置。
      window.dispatchEvent(new CustomEvent('jianji:session-expired'))
    }
    return Promise.reject(new ApiError(status, message, error.response?.data, codeOf(error.response?.data)))
  },
)

readerHttp.interceptors.request.use((config) => {
  if (config.timeout === undefined || config.timeout === lastReaderDefault) {
    config.timeout = clientConfig.readerApiTimeoutMs
  }
  if (clientConfig.readerApiTimeoutMs !== lastReaderDefault) {
    lastReaderDefault = clientConfig.readerApiTimeoutMs
    readerHttp.defaults.timeout = lastReaderDefault
  }
  const token = getReaderToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

readerHttp.interceptors.response.use(
  (response) => {
    captureRequestId(response.headers)
    return response
  },
  async (error: AxiosError) => {
    captureRequestId(error.response?.headers)
    // 读者门户同样可能把 JSON 错误体包成 Blob，先还原再提取文案。
    await decodeBlobErrorBody(error)
    const status = error.response?.status ?? 0
    const url = error.config?.url || ''
    const message =
      detailOf(error.response?.data) ||
      (status === 0
        ? '无法连接后端服务，请稍后重试'
        : status === 401
          ? '登录已过期，请重新登录'
          : status === 403
            ? '没有权限执行此操作'
            : error.message || '请求失败')
    if (status === 401 && !url.includes('/portal/auth/login')) {
      setReaderToken(null)
      window.dispatchEvent(new CustomEvent('jianji:reader-unauthorized'))
    }
    return Promise.reject(new ApiError(status, message, error.response?.data, codeOf(error.response?.data)))
  },
)

export async function get<T>(url: string, params?: Record<string, unknown>, config?: AxiosRequestConfig): Promise<T> {
  const response = await http.get<T>(url, { params, ...config })
  return response.data
}

export async function post<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const response = await http.post<T>(url, body, config)
  return response.data
}

export async function put<T>(url: string, body?: unknown, config?: AxiosRequestConfig): Promise<T> {
  const response = await http.put<T>(url, body, config)
  return response.data
}

export async function del<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  const response = await http.delete<T>(url, config)
  return response.data
}

export async function readerGet<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  const response = await readerHttp.get<T>(url, { params })
  return response.data
}

export async function readerPost<T>(url: string, body?: unknown): Promise<T> {
  const response = await readerHttp.post<T>(url, body)
  return response.data
}

export async function readerDelete<T>(url: string): Promise<T> {
  const response = await readerHttp.delete<T>(url)
  return response.data
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return friendlyErrorText(error.detail)
  if (error instanceof Error) return friendlyErrorText(error.message)
  return friendlyErrorText(String(error))
}

function filenameFrom(disposition: string | undefined, fallback: string): string {
  if (!disposition) return fallback
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1])
    } catch {
      return fallback
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  return plain ? plain[1] : fallback
}

export async function download(
  url: string,
  params?: Record<string, unknown>,
  fallbackName = '导出文件',
): Promise<void> {
  const response = await http.get(url, { params, responseType: 'blob' })
  saveBlob(response, fallbackName)
}

export async function downloadPost(
  url: string,
  body: unknown,
  fallbackName = '导出文件',
): Promise<void> {
  const response = await http.post(url, body, { responseType: 'blob' })
  saveBlob(response, fallbackName)
}

function saveBlob(response: { data: unknown; headers: Record<string, unknown> }, fallbackName: string) {
  const name = filenameFrom(
    String(response.headers['content-disposition'] || ''),
    fallbackName,
  )
  const href = URL.createObjectURL(response.data as Blob)
  const link = document.createElement('a')
  link.href = href
  link.download = name
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(href)
}
