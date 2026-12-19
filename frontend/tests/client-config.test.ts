import { beforeEach, describe, expect, it } from 'vitest'
import {
  applyClientConfig,
  clientConfig,
  DEFAULT_CLIENT_CONFIG,
  EXPIRES_AT_KEY,
  formatLimitMb,
  isClientConfigLoaded,
  resetClientConfig,
} from '../src/lib/clientConfig'
import { http, setToken, getToken } from '../src/lib/api'

beforeEach(() => {
  resetClientConfig()
  localStorage.clear()
})

describe('客户端配置（后端 /api/config 下发）', () => {
  it('默认兜底值与后端 Settings 默认值一致', () => {
    expect(DEFAULT_CLIENT_CONFIG.sessionDays).toBe(30)
    expect(DEFAULT_CLIENT_CONFIG.sessionWarnBeforeDays).toBe(3)
    expect(DEFAULT_CLIENT_CONFIG.apiTimeoutMs).toBe(60_000)
    expect(DEFAULT_CLIENT_CONFIG.apiLongTimeoutMs).toBe(120_000)
    expect(DEFAULT_CLIENT_CONFIG.apiTransferTimeoutMs).toBe(180_000)
    expect(DEFAULT_CLIENT_CONFIG.readerApiTimeoutMs).toBe(30_000)
    expect(DEFAULT_CLIENT_CONFIG.pagination.recordsDefault).toBe(20)
    expect(DEFAULT_CLIENT_CONFIG.uploadLimitsBytes.iso).toBe(256 * 1024 * 1024)
  })

  it('把后端的蛇形字段映射到前端配置，非法值保留当前值', () => {
    applyClientConfig({
      version: '9.9.9',
      session_days: 7,
      session_warn_before_days: 2,
      api_timeout_ms: 15000,
      api_long_timeout_ms: 'bad',
      pagination: { records_default: 50, records_max: 300 },
      upload_limits_bytes: { xlsx: 1048576 },
      backup_retain: 3,
    })
    expect(isClientConfigLoaded()).toBe(true)
    expect(clientConfig.version).toBe('9.9.9')
    expect(clientConfig.sessionDays).toBe(7)
    expect(clientConfig.sessionWarnBeforeDays).toBe(2)
    expect(clientConfig.apiTimeoutMs).toBe(15000)
    // 非法值不覆盖
    expect(clientConfig.apiLongTimeoutMs).toBe(120_000)
    expect(clientConfig.pagination.recordsDefault).toBe(50)
    expect(clientConfig.pagination.recordsMax).toBe(300)
    expect(clientConfig.pagination.listDefault).toBe(50)
    expect(clientConfig.uploadLimitsBytes.xlsx).toBe(1048576)
    expect(clientConfig.uploadLimitsBytes.iso).toBe(256 * 1024 * 1024)
    expect(clientConfig.backupRetain).toBe(3)
  })

  it('忽略空/非对象输入，不抛异常', () => {
    expect(() => applyClientConfig(null)).not.toThrow()
    expect(() => applyClientConfig('oops')).not.toThrow()
    expect(clientConfig.sessionDays).toBe(30)
    expect(isClientConfigLoaded()).toBe(false)
  })

  it('formatLimitMb 把字节数格式化成 MB', () => {
    expect(formatLimitMb(64 * 1024 * 1024)).toBe('64 MB')
  })
})

describe('请求超时随配置动态生效', () => {
  it('默认超时跟随 api_timeout_ms，显式按请求覆盖的保持不变', async () => {
    const seen: Array<number | undefined> = []
    const adapter = async (config: any) => {
      seen.push(config.timeout)
      return { data: {}, status: 200, statusText: 'OK', headers: {}, config }
    }
    await http.get('/ping', { adapter })
    applyClientConfig({ api_timeout_ms: 15000 })
    await http.get('/ping', { adapter })
    await http.get('/ping', { adapter, timeout: 180000 })
    expect(seen).toEqual([60_000, 15000, 180000])
  })
})

describe('令牌到期时刻存取', () => {
  it('setToken 保存 expires_at；清除令牌时一并清掉', () => {
    setToken('t1', '2027-01-01T00:00:00+00:00')
    expect(localStorage.getItem(EXPIRES_AT_KEY)).toBe('2027-01-01T00:00:00+00:00')
    setToken(null)
    expect(getToken()).toBeNull()
    expect(localStorage.getItem(EXPIRES_AT_KEY)).toBeNull()
  })
})
