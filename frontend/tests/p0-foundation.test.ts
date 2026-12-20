/**
 * P0 底座合同回归（F4）。
 * 钉住方案 4.2 / 5.3 / 7.2 中最容易静默回退的底座契约：
 *  - ApiError 保留后端机器码 code
 *  - 预取过滤登录页与读者门户
 *  - 导航板块顺序（编目先于借阅）与编目录入/套录直达入口
 *  - daysBetween 本地日历解析、非法输入兜底 0
 *  - 在途请求取消只中止可取消项，提交类保留
 *  - 主题切换双轨（data-theme + html.dark）同步
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { ApiError } from '../src/lib/api'
import { collectRoutePrefetchLoaders } from '../src/lib/routePrefetch'
import { BOARD_ORDER, NAV_ITEMS, navForPath } from '../src/lib/nav'
import { addDaysIso, daysBetween, todayIso } from '../src/lib/format'
import { pendingRequests } from '../src/lib/pendingRequests'
import { applyTheme, themeState, toggleTheme } from '../src/lib/theme'

describe('ApiError 机器码', () => {
  it('保留后端 detail.code / code 字段，文案与机器码互不影响', () => {
    const err = new ApiError(409, '馆藏册数不足', { detail: { code: 'COPIES_INSUFFICIENT' } }, 'COPIES_INSUFFICIENT')
    expect(err.status).toBe(409)
    expect(err.detail).toBe('馆藏册数不足')
    expect(err.code).toBe('COPIES_INSUFFICIENT')
    expect(err.raw).toEqual({ detail: { code: 'COPIES_INSUFFICIENT' } })
  })

  it('无机器码时 code 为 undefined，不抛异常', () => {
    const err = new ApiError(500, '服务内部错误')
    expect(err.code).toBeUndefined()
  })
})

describe('路由预取过滤', () => {
  function loader() {
    return Promise.resolve({})
  }

  it('跳过 /login 与 /reader/* 路由，后台有权限路由正常收集', () => {
    const routes = [
      { path: '/login', components: { default: { __asyncLoader: loader } }, meta: {} },
      { path: '/reader/books', components: { default: { __asyncLoader: loader } }, meta: {} },
      { path: '/admin/records', components: { default: { __asyncLoader: loader } }, meta: { module: 'records' } },
    ]
    const loaders = collectRoutePrefetchLoaders(routes, () => true)
    expect(loaders).toHaveLength(1)
  })
})

describe('导航板块与直达入口', () => {
  it('板块顺序：编目排在借阅之前', () => {
    expect(BOARD_ORDER.map((b) => b.key)).toEqual(['catalog', 'circulation'])
  })

  it('侧栏不常驻编目录入与套录底稿，避免菜单被挤出滚动条', () => {
    const paths = NAV_ITEMS.map((i) => i.to)
    expect(paths).not.toContain('/admin/records/new')
    expect(paths).not.toContain('/admin/records/temp')
    expect(paths).toContain('/admin/records')
  })

  it('达标评估报表与登录账收进全局设置，不再常驻侧栏', () => {
    const paths = NAV_ITEMS.map((i) => i.to)
    expect(paths).not.toContain('/admin/assessment')
    expect(paths).not.toContain('/admin/accession')
    expect(paths).toContain('/admin/stats')
    expect(paths).toContain('/admin/property')
    expect(paths).toContain('/admin/settings')
  })

  it('navForPath 将编目录入 / 套录底稿归到图书库导航', () => {
    expect(navForPath('/admin/records/new')?.to).toBe('/admin/records')
    expect(navForPath('/admin/records/temp')?.to).toBe('/admin/records')
    expect(navForPath('/admin/records/1001')?.to).toBe('/admin/records')
  })
})

describe('daysBetween 本地日历解析', () => {
  it('今天为 0、未来 N 天为 N、过去为负', () => {
    expect(daysBetween(todayIso())).toBe(0)
    expect(daysBetween(addDaysIso(7))).toBe(7)
    expect(daysBetween(addDaysIso(-3))).toBe(-3)
  })

  it('缺失 / 非法输入返回 0，不产生 NaN', () => {
    expect(daysBetween(null)).toBe(0)
    expect(daysBetween('not-a-date')).toBe(0)
    expect(Number.isNaN(daysBetween('not-a-date'))).toBe(false)
  })
})

describe('在途请求取消', () => {
  afterEach(() => pendingRequests.abortCancelable())

  it('只中止可取消的 GET，提交类 POST 登记保留', () => {
    const getController = new AbortController()
    const postController = new AbortController()
    pendingRequests.register(getController, true)
    pendingRequests.register(postController, false)

    pendingRequests.abortCancelable()

    expect(getController.signal.aborted).toBe(true)
    expect(postController.signal.aborted).toBe(false)
  })
})

describe('主题双轨同步', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  it('applyTheme 同时写 data-theme 与 html.dark，并落本地存储', () => {
    applyTheme('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem('jianji.theme')).toBe('dark')
    applyTheme('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })

  it('toggleTheme 在亮 / 暗之间翻转', () => {
    applyTheme('light')
    toggleTheme()
    expect(themeState.mode).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    toggleTheme()
    expect(themeState.mode).toBe('light')
  })
})
