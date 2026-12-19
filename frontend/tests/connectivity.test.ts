import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.fn()

vi.mock('../src/lib/api', () => ({
  get: (...args: unknown[]) => get(...args),
}))

import {
  connectivityState,
  reconnectNow,
  reportRequestFailure,
  startConnectivityWatchdog,
  stopConnectivityWatchdog,
} from '../src/lib/connectivity'

function resetState() {
  connectivityState.online = true
  connectivityState.probing = false
  connectivityState.downSince = null
  connectivityState.lastChecked = null
  connectivityState.consecutiveFailures = 0
}

beforeEach(() => {
  get.mockReset()
  resetState()
})

afterEach(() => {
  stopConnectivityWatchdog()
})

describe('探活与离线判定', () => {
  it('探活成功：保持在线并复位失败计数', async () => {
    get.mockResolvedValueOnce({ ok: true })
    startConnectivityWatchdog()
    await vi.waitFor(() => expect(connectivityState.lastChecked).not.toBeNull())

    expect(connectivityState.online).toBe(true)
    expect(connectivityState.consecutiveFailures).toBe(0)
    expect(connectivityState.downSince).toBeNull()
  })

  it('网络失败：标记离线、累计失败次数、记录掉线时刻', async () => {
    get.mockRejectedValueOnce({ status: 0, message: '无法连接后端服务' })
    startConnectivityWatchdog()
    await vi.waitFor(() => expect(connectivityState.online).toBe(false))

    expect(connectivityState.consecutiveFailures).toBe(1)
    expect(connectivityState.downSince).not.toBeNull()
  })

  it('4xx 不影响在线状态；5xx 记为离线', () => {
    reportRequestFailure({ status: 404, message: '未找到' })
    expect(connectivityState.online).toBe(true)

    reportRequestFailure({ status: 502, message: '上游空响应' })
    expect(connectivityState.online).toBe(false)
  })

  it('无法识别的错误对象按网络失败处理', () => {
    reportRequestFailure(new Error('Network Error'))
    expect(connectivityState.online).toBe(false)
  })
})

describe('手动重连', () => {
  it('先失败后恢复：reconnectNow 把状态翻回在线并消隐', async () => {
    get.mockRejectedValueOnce({ status: 0, message: '断了' })
    expect(await reconnectNow()).toBe(false)
    expect(connectivityState.online).toBe(false)

    get.mockResolvedValueOnce({ ok: true })
    expect(await reconnectNow()).toBe(true)
    expect(connectivityState.online).toBe(true)
    expect(connectivityState.downSince).toBeNull()
  })
})
