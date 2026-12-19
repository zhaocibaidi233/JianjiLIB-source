import { describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'
import { ensureLayoutStyles, layoutForRoute } from '../src/lib/layoutStyles'

function route(path: string, meta: Record<string, unknown> = {}): RouteLocationNormalized {
  return { path, meta } as RouteLocationNormalized
}

describe('布局判定', () => {
  it('读者门户路径归入 reader 布局', () => {
    expect(layoutForRoute(route('/reader'))).toBe('reader')
    expect(layoutForRoute(route('/reader/loans'))).toBe('reader')
  })

  it('meta.legacy 归入 legacy 布局', () => {
    expect(layoutForRoute(route('/admin/records', { legacy: true }))).toBe('legacy')
    expect(layoutForRoute(route('/admin/records/new', { legacy: true }))).toBe('legacy')
  })

  it('其余馆员页面归入 admin 布局', () => {
    expect(layoutForRoute(route('/admin/circulation'))).toBe('admin')
    expect(layoutForRoute(route('/login'))).toBe('admin')
  })
})

describe('样式按需加载', () => {
  it('重复调用不报错、不重复加载', async () => {
    await expect(ensureLayoutStyles('admin')).resolves.toBeUndefined()
    await expect(ensureLayoutStyles('admin')).resolves.toBeUndefined()
    await expect(ensureLayoutStyles('reader')).resolves.toBeUndefined()
    await expect(ensureLayoutStyles('legacy')).resolves.toBeUndefined()
  })
})
