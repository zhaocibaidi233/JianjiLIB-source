/**
 * 路由懒加载 chunk 的空闲预取（P1-14 评估后的低风险落地）。
 *
 * 背景：全部页面组件都是 `() => import('./views/X.vue')`，Vite 会把每个页面拆成
 * 独立 chunk。首屏只下载 AdminShell + Dashboard，第一次点进「图书库」「借还台」等
 * 页面时还要现下载对应 chunk（本地局域网 30–120ms，慢链路可达数百毫秒）。
 *
 * 做法：进入后台并完成首屏渲染后，在浏览器空闲时按「当前账号有读权限」的路由
 * 逐批调用 vue-router 懒加载组件上的 `__asyncLoader()`——这正是真正导航时
 * router 会调用的同一个函数，因此只是把网络/解析工作提前，不改变任何路由语义；
 * 失败静默忽略（权限/网络变化时导航阶段仍会走正常加载与错误处理）。
 *
 * 刻意限制：
 * - 只在后台（/admin*）触发一次；
 * - 无权限的模块不预取，避免为无权访问的页面白下代码；
 * - 不用 `requestIdleCallback` 时退回 1.5s 后的 `setTimeout`，并在测试环境不再重试。
 */

export interface RouteLikeForPrefetch {
  path?: string
  components?: Record<string, unknown> | null
  meta?: Record<string, unknown> | null
}

export type PrefetchLoader = () => Promise<unknown>

type AuthCheck = (module: string | undefined, level?: 'read' | 'write') => boolean

/**
 * 从扁平化的路由记录里收集可预取的懒加载加载器：
 * - 只取默认导出组件上的 `__asyncLoader`（vue-router 对 `() => import()` 会自动挂上）；
 * - 路由声明了 `meta.module` 时，必须当前账号可读（写页要求 write 级，与守卫一致）；
 * - 不预取登录页/读者门户（读者门户是另一套会话，由门户自己按需加载）。
 */
export function collectRoutePrefetchLoaders(
  routes: readonly RouteLikeForPrefetch[],
  canAccess: AuthCheck,
): PrefetchLoader[] {
  const out: PrefetchLoader[] = []
  const seen = new Set<unknown>()
  for (const route of routes) {
    // 登录页与读者门户是另一套会话/布局，不随后台预取，避免一次进后台白下 30+ chunk。
    if (route.path === '/login' || route.path?.startsWith('/reader')) continue
    const meta = route.meta || {}
    const mod = typeof meta.module === 'string' ? meta.module : undefined
    const level: 'read' | 'write' = meta.write ? 'write' : 'read'
    if (mod && !canAccess(mod, level)) continue
    const comp = route.components?.default as
      | (() => Promise<unknown>)
      | { __asyncLoader?: () => Promise<unknown> }
      | undefined
    if (!comp) continue
    // 两种形态都要接住：
    // 1) 访问过的路由 / 已解析组件：vue-router 在组件上挂了 `__asyncLoader`；
    // 2) 尚未访问过的路由：`router.getRoutes()` 里往往还是路由表原始的
    //    `() => import('./views/X.vue')` 函数，直接调用它同样只会触发 chunk 下载。
    let loader: (() => Promise<unknown>) | null = null
    if (typeof comp === 'function') {
      const tagged = comp as unknown as { __asyncLoader?: () => Promise<unknown> }
      loader = typeof tagged.__asyncLoader === 'function' ? tagged.__asyncLoader : comp
    } else if (typeof comp.__asyncLoader === 'function') {
      loader = comp.__asyncLoader.bind(comp)
    }
    if (!loader || seen.has(loader)) continue
    seen.add(loader)
    out.push(() => loader())
  }
  return out
}

export interface IdlePrefetchOptions {
  /** requestIdleCallback 的兜底超时（毫秒），保证一直不空闲时也能在截止前执行 */
  idleTimeout?: number
  /** 没有 requestIdleCallback 时的回退延时（毫秒） */
  fallbackDelay?: number
}

/** 空闲时逐个执行加载器；返回取消函数（组件卸载/测试清理时可调用）。 */
export function scheduleIdlePrefetch(
  loaders: readonly PrefetchLoader[],
  options: IdlePrefetchOptions = {},
): () => void {
  const idleTimeout = options.idleTimeout ?? 3000
  const fallbackDelay = options.fallbackDelay ?? 1500
  let cancelled = false
  let idleId: number | null = null
  let timerId: ReturnType<typeof setTimeout> | null = null

  const run = () => {
    if (cancelled) return
    for (const load of loaders) {
      try {
        void Promise.resolve(load()).catch(() => {})
      } catch {
        /* 加载失败不打扰用户：真正导航时会重新加载并走正常错误处理 */
      }
    }
  }

  const w = typeof window !== 'undefined' ? window : undefined
  const idle = w && typeof (w as Window & { requestIdleCallback?: unknown }).requestIdleCallback === 'function'
    ? (w as Window & {
        requestIdleCallback: (cb: () => void, opts?: { timeout?: number }) => number
        cancelIdleCallback?: (id: number) => void
      })
    : null

  if (idle) {
    idleId = idle.requestIdleCallback(run, { timeout: idleTimeout })
  } else {
    timerId = setTimeout(run, fallbackDelay)
  }

  return () => {
    cancelled = true
    if (idleId !== null && idle?.cancelIdleCallback) idle.cancelIdleCallback(idleId)
    if (timerId !== null) clearTimeout(timerId)
  }
}