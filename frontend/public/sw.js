/*
 * 简籍 PWA Service Worker（应用壳 + 静态资源缓存）。
 * 口径：
 * - /api/** 一律不缓存，走网络；离线时接口失败由页面提示；
 * - 导航（HTML）网络优先，失败回退缓存的应用壳，保证首页/门户可离线打开；
 * - 同源静态资源（/assets/**、图标、字体等）缓存优先，后台回填；
 * - 非 GET、跨源请求直接放行，不做拦截。
 */
const CACHE_NAME = 'jianji-shell-v1'
const SHELL_ASSETS = ['/', '/index.html', '/favicon.svg', '/manifest.webmanifest']

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return

  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  if (url.pathname.startsWith('/api/')) return // API 数据不缓存

  // 导航请求：网络优先，离线回退应用壳
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone()
          void caches.open(CACHE_NAME).then((cache) => cache.put('/index.html', copy))
          return response
        })
        .catch(() => caches.match('/index.html')),
    )
    return
  }

  // 静态资源：缓存优先，未命中时取网络并回填
  event.respondWith(
    caches.match(request).then(
      (cached) =>
        cached ||
        fetch(request).then((response) => {
          if (response.ok) {
            const copy = response.clone()
            void caches.open(CACHE_NAME).then((cache) => cache.put(request, copy))
          }
          return response
        }),
    ),
  )
})
