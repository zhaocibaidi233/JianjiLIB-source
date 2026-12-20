/**
 * 按布局动态引入样式（FE-04）。
 *
 * 此前 main.ts 静态引入全部 8 份 CSS，后台首屏背着读者门户与 legacy 样式一起下载。
 * 这里按路由布局分组按需加载：
 *  - admin：工作台外壳 + 业务页 + 统计/设置/用户
 *  - reader：读者门户两套样式，不进后台首屏
 *  - legacy：旧版编目/条码/书标（外壳样式随 admin 组先载）
 *
 * 基础令牌、重置、通用按钮与错误边界留在 base.css，始终随首屏。
 */
import type { RouteLocationNormalized } from 'vue-router'

export type Layout = 'admin' | 'reader' | 'legacy'

const loaded = new Set<Layout>()

const styleLoaders: Record<Layout, Array<() => Promise<unknown>>> = {
  admin: [
    () => import('../styles/admin.css'),
    () => import('../styles/app.css'),
    () => import('../styles/business.css'),
    () => import('../styles/stats-system.css'),
  ],
  reader: [
    () => import('../styles/reader.css'),
    () => import('../styles/reader-portal-v4.css'),
  ],
  legacy: [
    () => import('../styles/legacy.css'),
    () => import('../styles/legacy-new.css'),
  ],
}

/** legacy 页面嵌在工作台外壳里，外壳样式随 admin 组一起加载。 */
const layoutOrder: Record<Layout, Layout[]> = {
  admin: ['admin'],
  reader: ['reader'],
  legacy: ['admin', 'legacy'],
}

async function loadGroup(layout: Layout): Promise<void> {
  if (loaded.has(layout)) return
  // 组内样式按声明顺序串行注入：admin.css → app.css …… 并行加载存在覆盖顺序
  // 竞态（后下载完成的样式赢，与文件书写顺序无关），串行使后者稳定覆盖前者。
  for (const load of styleLoaders[layout]) {
    await load()
  }
  loaded.add(layout)
}

/** 确保当前布局的样式已加载；同组只载一次。路由守卫里 await，避免样式缺失闪烁。 */
export async function ensureLayoutStyles(layout: Layout): Promise<void> {
  for (const group of layoutOrder[layout]) {
    await loadGroup(group)
  }
}

/** 由路由判定布局：读者门户 → reader；meta.legacy → legacy；其余 → admin。 */
export function layoutForRoute(route: RouteLocationNormalized): Layout {
  if (route.path.startsWith('/reader')) return 'reader'
  if (route.meta.legacy) return 'legacy'
  return 'admin'
}
