import { beforeEach, describe, expect, it } from 'vitest'
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import {
  abortCancelableRequests,
  ApiError,
  get,
  http,
  post,
  setToken,
} from '../src/lib/api'
import { pendingRequests } from '../src/lib/pendingRequests'

function networkError(config: InternalAxiosRequestConfig): AxiosError {
  return new AxiosError('网络断了', 'ERR_NETWORK', config)
}

function httpError(config: InternalAxiosRequestConfig, status: number, detail: string): AxiosError {
  return new AxiosError(
    `Request failed with status code ${status}`,
    String(status),
    config,
    undefined,
    { status, data: { detail }, headers: {}, config } as AxiosResponse,
  )
}

function ok(config: InternalAxiosRequestConfig): AxiosResponse {
  return { data: { ok: true }, status: 200, statusText: 'OK', headers: {}, config }
}

beforeEach(() => {
  localStorage.clear()
  pendingRequests.abortCancelable()
  http.defaults.adapter = undefined
})

describe('幂等 GET 网络错误退避重试', () => {
  it('网络错误最多重试 2 次，随后仍按 ApiError 拒绝', async () => {
    let calls = 0
    http.defaults.adapter = async (config) => {
      calls += 1
      throw networkError(config)
    }
    await expect(get('/records')).rejects.toBeInstanceOf(ApiError)
    expect(calls).toBe(3)
  })

  it('4xx 不重试，只发一次', async () => {
    let calls = 0
    http.defaults.adapter = async (config) => {
      calls += 1
      throw httpError(config, 404, '未找到记录')
    }
    await expect(get('/missing')).rejects.toMatchObject({ status: 404 })
    expect(calls).toBe(1)
  })

  it('非幂等方法（POST）网络错误不重试', async () => {
    let calls = 0
    http.defaults.adapter = async (config) => {
      calls += 1
      throw networkError(config)
    }
    await expect(post('/records', { title: 'x' })).rejects.toBeInstanceOf(ApiError)
    expect(calls).toBe(1)
  })
})

describe('令牌传输收敛（FE-05）', () => {
  it('只发 Authorization，不把登录令牌复制到 X-Access-Token', async () => {
    setToken('staff-secret')
    let captured: Record<string, unknown> = {}
    http.defaults.adapter = async (config) => {
      captured = config.headers as Record<string, unknown>
      return { data: { ok: true }, status: 200, statusText: 'OK', headers: {}, config }
    }
    await get('/records')
    expect(captured.Authorization).toBe('Bearer staff-secret')
    expect(captured['X-Access-Token']).toBeUndefined()
    setToken(null)
  })
})

describe('路由切换取消在途请求', () => {
  it('只中止可取消的 GET，提交类 POST 保留', () => {
    const getController = new AbortController()
    const postController = new AbortController()
    pendingRequests.register(getController, true)
    pendingRequests.register(postController, false)

    abortCancelableRequests()

    expect(getController.signal.aborted).toBe(true)
    expect(postController.signal.aborted).toBe(false)
  })
})
