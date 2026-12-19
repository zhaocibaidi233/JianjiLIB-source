/**
 * 客户端配置（后端 `/api/auth/status` 的 `config` 字段 / `GET /api/config` 下发）。
 *
 * 背景：旧前端把会话寿命（30 天）、预警阈值（3 天）、请求超时（60s/120s/180s/30s）
 * 写死在多处常量里；现场用 JIANJI_SESSION_DAYS 等环境变量调了后端，前端那份不会
 * 跟着变——预警日期算错、超时仍是旧值。现在统一由后端 `core/config.py` 做唯一真源，
 * 前端启动拿到登录状态时一并应用；未拿到前使用与后端默认值一致的兜底。
 */
import { reactive } from 'vue'

/** 后端下发的会话到期时刻（ISO 8601）在 localStorage 里的键名。 */
export const EXPIRES_AT_KEY = 'jianji.token.expiresAt'

export interface ClientConfig {
  version: string
  sessionDays: number
  sessionWarnBeforeDays: number
  apiTimeoutMs: number
  apiLongTimeoutMs: number
  apiTransferTimeoutMs: number
  readerApiTimeoutMs: number
  pagination: {
    recordsDefault: number
    recordsMax: number
    listDefault: number
    listMax: number
  }
  uploadLimitsBytes: {
    iso: number
    xlsx: number
    readers: number
  }
  jsonBodyLimitBytes: number
  backupRetain: number
}

/** 与后端 `Settings` 默认值逐项对齐的兜底配置（仅在后端未下发时使用）。 */
export const DEFAULT_CLIENT_CONFIG: ClientConfig = {
  version: '',
  sessionDays: 30,
  sessionWarnBeforeDays: 3,
  apiTimeoutMs: 60_000,
  apiLongTimeoutMs: 120_000,
  apiTransferTimeoutMs: 180_000,
  readerApiTimeoutMs: 30_000,
  pagination: { recordsDefault: 20, recordsMax: 200, listDefault: 50, listMax: 500 },
  uploadLimitsBytes: { iso: 256 * 1024 * 1024, xlsx: 64 * 1024 * 1024, readers: 10 * 1024 * 1024 },
  jsonBodyLimitBytes: 1024 * 1024,
  backupRetain: 7,
}

export const clientConfig = reactive<ClientConfig>(cloneDefaults())

let loadedFromServer = false

function cloneDefaults(): ClientConfig {
  const d = DEFAULT_CLIENT_CONFIG
  return {
    ...d,
    pagination: { ...d.pagination },
    uploadLimitsBytes: { ...d.uploadLimitsBytes },
  }
}

function posInt(value: unknown, fallback: number): number {
  const n = Number(value)
  return Number.isFinite(n) && n >= 0 ? Math.floor(n) : fallback
}

function posNumber(value: unknown, fallback: number): number {
  const n = Number(value)
  return Number.isFinite(n) && n > 0 ? n : fallback
}

/**
 * 应用后端下发的配置（白名单逐项校验；未知/非法值保留当前值）。
 * 返回应用后的配置对象。
 */
export function applyClientConfig(raw: unknown): ClientConfig {
  if (!raw || typeof raw !== 'object') return clientConfig
  const data = raw as Record<string, unknown>
  const d = DEFAULT_CLIENT_CONFIG
  if (typeof data.version === 'string') clientConfig.version = data.version
  clientConfig.sessionDays = posNumber(data.session_days, clientConfig.sessionDays)
  clientConfig.sessionWarnBeforeDays = posInt(data.session_warn_before_days, clientConfig.sessionWarnBeforeDays)
  clientConfig.apiTimeoutMs = posNumber(data.api_timeout_ms, clientConfig.apiTimeoutMs)
  clientConfig.apiLongTimeoutMs = posNumber(data.api_long_timeout_ms, clientConfig.apiLongTimeoutMs)
  clientConfig.apiTransferTimeoutMs = posNumber(data.api_transfer_timeout_ms, clientConfig.apiTransferTimeoutMs)
  clientConfig.readerApiTimeoutMs = posNumber(data.reader_api_timeout_ms, clientConfig.readerApiTimeoutMs)
  clientConfig.jsonBodyLimitBytes = posNumber(data.json_body_limit_bytes, clientConfig.jsonBodyLimitBytes)
  clientConfig.backupRetain = posInt(data.backup_retain, clientConfig.backupRetain)

  const pag = data.pagination
  if (pag && typeof pag === 'object') {
    const p = pag as Record<string, unknown>
    clientConfig.pagination.recordsDefault = posNumber(p.records_default, clientConfig.pagination.recordsDefault)
    clientConfig.pagination.recordsMax = posNumber(p.records_max, clientConfig.pagination.recordsMax)
    clientConfig.pagination.listDefault = posNumber(p.list_default, clientConfig.pagination.listDefault)
    clientConfig.pagination.listMax = posNumber(p.list_max, clientConfig.pagination.listMax)
  }
  const upl = data.upload_limits_bytes
  if (upl && typeof upl === 'object') {
    const u = upl as Record<string, unknown>
    clientConfig.uploadLimitsBytes.iso = posNumber(u.iso, clientConfig.uploadLimitsBytes.iso)
    clientConfig.uploadLimitsBytes.xlsx = posNumber(u.xlsx, clientConfig.uploadLimitsBytes.xlsx)
    clientConfig.uploadLimitsBytes.readers = posNumber(u.readers, clientConfig.uploadLimitsBytes.readers)
  }
  // 兜底：若后端没给某些字段，保持默认值不变
  if (!clientConfig.version) clientConfig.version = d.version
  loadedFromServer = true
  return clientConfig
}

export function isClientConfigLoaded(): boolean {
  return loadedFromServer
}

/** 仅测试用：恢复默认并标记未加载。 */
export function resetClientConfig(): void {
  Object.assign(clientConfig, cloneDefaults())
  loadedFromServer = false
}

/** 把字节数格式化成友好的 MB 文案（上传上限提示用）。 */
export function formatLimitMb(bytes: number): string {
  return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`
}