<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import BaseModal from '../components/BaseModal.vue'
import GlobalSearchPalette from './components/GlobalSearchPalette.vue'
import SessionLockModal from './components/SessionLockModal.vue'
import ReLoginModal from './components/ReLoginModal.vue'
import { auth, can, ensureAuthReady, logout } from '../lib/auth'
import { BOARD_ORDER, NAV_GROUPS, boardHome, boardOfPath, navForPath } from '../lib/nav'
import type { Board, NavItem } from '../lib/nav'
import { themeState, toggleTheme } from '../lib/theme'
import { currentLibrary, libraryState, loadLibraries, setCurrentLibrary } from '../stores/libraries'
import { dashboardState, loadDashboard, overdueCount } from '../stores/dashboard'
import { useTopbarHeight } from '../lib/useTopbarHeight'
import { clearSessionLock, disposeSessionLock, initSessionLock, lockState } from '../lib/sessionLock'
import { sessionState, startSessionWatchdog, stopSessionWatchdog } from '../lib/session'
import {
  connectivityState,
  reconnectNow,
  startConnectivityWatchdog,
  stopConnectivityWatchdog,
} from '../lib/connectivity'

const route = useRoute()
const router = useRouter()

const mobileOpen = ref(false)
const notificationsOpen = ref(false)
const userMenuOpen = ref(false)
const notificationsRead = ref(false)
const notifRef = ref<HTMLElement | null>(null)
const userRef = ref<HTMLElement | null>(null)

/* ---------- 全局检索 / 命令面板、快捷键弹窗、更多菜单 ---------- */
const paletteOpen = ref(false)
const shortcutsOpen = ref(false)
const moreOpen = ref(false)
const moreRef = ref<HTMLElement | null>(null)

/* ---------- 侧栏分组折叠（记忆 localStorage，按分组 label） ---------- */
const COLLAPSE_KEY = 'jianji.nav.collapsed'

function readCollapsed(): Set<string> {
  try {
    const raw = localStorage.getItem(COLLAPSE_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [])
  } catch {
    return new Set()
  }
}

const collapsed = ref<Set<string>>(readCollapsed())

function persistCollapsed() {
  try {
    localStorage.setItem(COLLAPSE_KEY, JSON.stringify([...collapsed.value]))
  } catch {
    /* 存储不可用时静默忽略 */
  }
}

function toggleGroup(label: string) {
  const next = new Set(collapsed.value)
  if (next.has(label)) next.delete(label)
  else next.add(label)
  collapsed.value = next
  persistCollapsed()
}

/** 当前激活项所在分组始终展开，不随折叠记忆收起。 */
function groupOpen(label: string, items: NavItem[]): boolean {
  if (!collapsed.value.has(label)) return true
  return items.some((item) => isActive(item.to))
}

/* ---------- 侧栏收起为图标栏（localStorage 记忆） ----------
 * 宽屏（>1100px）由顶栏按钮手动收起 / 展开；
 * 901–1100px 自动收成图标栏（沿用旧断点）；≤900px 侧栏改抽屉，始终展开。 */
const SIDE_KEY = 'jianji.nav.sideCollapsed'

function readSideCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDE_KEY) === '1'
  } catch {
    return false
  }
}

const sideCollapsed = ref(readSideCollapsed())
const sideAutoRail = ref(false)
const sideDrawer = ref(false)
let railMq: MediaQueryList | null = null
let drawerMq: MediaQueryList | null = null

function onRailMq(event: MediaQueryList | MediaQueryListEvent) {
  sideAutoRail.value = event.matches
}

function onDrawerMq(event: MediaQueryList | MediaQueryListEvent) {
  sideDrawer.value = event.matches
}

/** 是否渲染成图标栏：手动收起或窄视口自动收起；手机抽屉里始终展开。 */
const sideRail = computed(() => !sideDrawer.value && (sideCollapsed.value || sideAutoRail.value))

function toggleSideCollapsed() {
  sideCollapsed.value = !sideCollapsed.value
  try {
    localStorage.setItem(SIDE_KEY, sideCollapsed.value ? '1' : '0')
  } catch {
    /* 存储不可用时静默忽略 */
  }
}

/* ---------- 常用页收藏（钉到「总览」组，localStorage 记忆） ---------- */
const FAV_KEY = 'jianji.nav.favorites'

function readFavorites(): Set<string> {
  try {
    const raw = localStorage.getItem(FAV_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [])
  } catch {
    return new Set()
  }
}

const favorites = ref<Set<string>>(readFavorites())

function persistFavorites() {
  try {
    localStorage.setItem(FAV_KEY, JSON.stringify([...favorites.value]))
  } catch {
    /* 存储不可用时静默忽略 */
  }
}

function toggleFavorite(to: string) {
  const next = new Set(favorites.value)
  if (next.has(to)) next.delete(to)
  else next.add(to)
  favorites.value = next
  persistFavorites()
}

function isFavorite(to: string): boolean {
  return favorites.value.has(to)
}

const BOARD_KEY = 'jianji.board'
const savedBoard = localStorage.getItem(BOARD_KEY)
const initialBoard: Board = boardOfPath(route.path)
  ?? (savedBoard === 'catalog' || savedBoard === 'circulation' ? savedBoard : null)
  ?? 'catalog'
const board = ref<Board>(initialBoard)

const catalogHasPages = computed(() =>
  ['records', 'barcodes', 'labels', 'resources', 'io', 'inspect', 'dictionaries', 'stats']
    .some((module) => can(module)),
)
const circHasPages = computed(() =>
  ['circulation', 'readers'].some((module) => can(module)),
)
const showBoardSwitch = computed(() => catalogHasPages.value && circHasPages.value)

const visibleGroups = computed(() =>
  NAV_GROUPS
    .filter((group) => group.board === 'shared' || group.board === board.value)
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => can(item.module)),
    }))
    .filter((group) => group.items.length),
)

interface DisplayGroup {
  label: string
  icon: string
  rest: NavItem[]
  pinned: NavItem[]
}

/**
 * 收藏项从原分组挪到「总览」组展示；取消收藏自动恢复原分组。
 * 权限过滤在 visibleGroups 已完成，这里只做分组与钉选的排列。
 */
const displayGroups = computed<DisplayGroup[]>(() => {
  const all = visibleGroups.value
  const byTo = new Map(all.flatMap((group) => group.items).map((item) => [item.to, item]))
  const pinnedItems = [...favorites.value]
    .map((to) => byTo.get(to))
    .filter((item): item is NavItem => Boolean(item))
  return all.map((group) => {
    const rest = group.items.filter((item) => !favorites.value.has(item.to))
    const pinned = group.label === '总览'
      ? [
          ...group.items.filter((item) => favorites.value.has(item.to)),
          ...pinnedItems.filter((item) => !group.items.some((g) => g.to === item.to)),
        ]
      : []
    return { label: group.label, icon: group.icon, rest, pinned }
  })
})

function switchBoard(target: Board) {
  if (target === board.value) return
  if (target === 'catalog' ? !catalogHasPages.value : !circHasPages.value) return
  board.value = target
  localStorage.setItem(BOARD_KEY, target)
  const current = boardOfPath(route.path)
  if (current && current !== target) {
    void router.push(boardHome(target, (module) => can(module)))
  }
}

watch(
  () => route.path,
  (path) => {
    const target = boardOfPath(path)
    if (target && target !== board.value) {
      board.value = target
      localStorage.setItem(BOARD_KEY, target)
    }
  },
)

// 权限异步就绪后，若当前板块一个页面都没有而另一块有，自动落到可用板块
watch([catalogHasPages, circHasPages], ([hasCatalog, hasCirc]) => {
  if (board.value === 'catalog' && !hasCatalog && hasCirc) {
    board.value = 'circulation'
  } else if (board.value === 'circulation' && !hasCirc && hasCatalog) {
    board.value = 'catalog'
  }
}, { immediate: true })

const displayName = computed(() => auth.user?.display_name || '馆员')
const roleTitle = computed(() => auth.user?.role_title || auth.user?.role_name || '馆员')
const avatarText = computed(() => {
  const name = displayName.value.trim()
  return name.length > 2 ? name.slice(-2) : name || '馆'
})
const overdue = computed(() => overdueCount())
const activeLibraryName = computed(
  () => currentLibrary()?.name || dashboardState.data?.library?.name || '全部图书库',
)

function isActive(path: string): boolean {
  return path === '/admin' ? route.path === '/admin' : route.path.startsWith(path)
}

function greeting(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '凌晨好'
  if (hour < 11) return '上午好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

const pageTitle = computed(() => (route.meta.title as string) || '工作台')
const pageSubtitle = computed(() => {
  if (route.path === '/admin') {
    const due = overdue.value
    return due > 0
      ? `${greeting()}，${displayName.value}。今天有 ${due} 册图书逾期需要处理。`
      : `${greeting()}，${displayName.value}。今天没有逾期图书。`
  }
  return (route.meta.subtitle as string) || navForPath(route.path)?.description || ''
})

const dateLabel = computed(() => {
  const now = new Date()
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()]
  return `${now.getMonth() + 1}月${now.getDate()}日 · ${week}`
})

interface NotificationRow {
  icon: string
  tone: string
  text: string
  meta: string
  link: string
}

const notifications = computed<NotificationRow[]>(() => {
  const data = dashboardState.data
  if (!data) return []
  const rows: NotificationRow[] = data.overdue_items.map((item) => ({
    icon: 'alert',
    tone: 'danger',
    text: `《${item.title || '未知题名'}》已逾期 ${item.days_late} 天`,
    meta: `${item.reader_name || item.reader_card_no || '读者'} · 请提醒归还`,
    link: '/admin/circulation?tab=overdue',
  }))
  for (const todo of data.todos) {
    if (todo.kind === 'overdue') continue
    rows.push({
      icon: todo.kind === 'compensation' ? 'receipt' : todo.kind === 'ready_reservation' ? 'bookmark' : 'users',
      tone: 'info',
      text: todo.label,
      meta: todo.detail,
      link: todo.link,
    })
  }
  return rows.slice(0, 4)
})

const hasUnread = computed(() => notifications.value.length > 0 && !notificationsRead.value)

function closePopovers() {
  notificationsOpen.value = false
  userMenuOpen.value = false
  moreOpen.value = false
}

function toggleMore() {
  notificationsOpen.value = false
  userMenuOpen.value = false
  moreOpen.value = !moreOpen.value
}

function onDocumentClick(event: MouseEvent) {
  const target = event.target as Node
  if (notifRef.value && !notifRef.value.contains(target)) notificationsOpen.value = false
  if (userRef.value && !userRef.value.contains(target)) userMenuOpen.value = false
  if (moreRef.value && !moreRef.value.contains(target)) moreOpen.value = false
}

function onDocumentKey(event: KeyboardEvent) {
  if (event.key === 'Escape') closePopovers()
}

/**
 * 全局快捷键：
 *  - Ctrl/⌘+K 唤起 / 收起全局检索面板；
 *  - `/` 聚焦全局检索（输入框、下拉、可编辑区聚焦时不拦截，避免抢走默认行为）。
 */
function onGlobalKey(event: KeyboardEvent) {
  // 锁屏 / 重登态下禁用全局快捷键，避免遮罩层背后还能唤起检索面板
  if (lockState.locked || sessionState.reLoginOpen) return
  const target = event.target as HTMLElement | null
  if (!target) return
  const editable = (
    target.tagName === 'INPUT'
    || target.tagName === 'TEXTAREA'
    || target.tagName === 'SELECT'
    || target.isContentEditable
  )
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    paletteOpen.value = !paletteOpen.value
    return
  }
  if (event.key === '/' && !editable && !paletteOpen.value) {
    event.preventDefault()
    paletteOpen.value = true
  }
}

function openNotifications() {
  userMenuOpen.value = false
  notificationsOpen.value = !notificationsOpen.value
}

function openUserMenu() {
  notificationsOpen.value = false
  userMenuOpen.value = !userMenuOpen.value
}

function markRead() {
  notificationsRead.value = true
  notificationsOpen.value = false
}

async function onLibraryChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  setCurrentLibrary(value ? Number(value) : null)
}

async function signOut() {
  await logout()
  clearSessionLock()
  closePopovers()
  await router.push('/login')
}

watch(
  () => route.fullPath,
  () => {
    mobileOpen.value = false
    closePopovers()
    paletteOpen.value = false
  },
)

watch(
  () => libraryState.currentId,
  async (id, old) => {
    // 切回「全部图书库」(id=null) 也要刷新工作台，不能只在切到具体库时重载
    if (id !== old) await loadDashboard(true)
  },
)

useTopbarHeight('.topbar')

onMounted(async () => {
  window.addEventListener('click', onDocumentClick)
  window.addEventListener('keydown', onDocumentKey)
  window.addEventListener('keydown', onGlobalKey)
  railMq = window.matchMedia('(min-width: 901px) and (max-width: 1100px)')
  drawerMq = window.matchMedia('(max-width: 900px)')
  onRailMq(railMq)
  onDrawerMq(drawerMq)
  railMq.addEventListener('change', onRailMq)
  drawerMq.addEventListener('change', onDrawerMq)
  initSessionLock()
  startSessionWatchdog()
  startConnectivityWatchdog()
  await ensureAuthReady()
  await loadLibraries()
  await loadDashboard()
})

onBeforeUnmount(() => {
  window.removeEventListener('click', onDocumentClick)
  window.removeEventListener('keydown', onDocumentKey)
  window.removeEventListener('keydown', onGlobalKey)
  railMq?.removeEventListener('change', onRailMq)
  drawerMq?.removeEventListener('change', onDrawerMq)
  railMq = null
  drawerMq = null
  disposeSessionLock()
  stopSessionWatchdog()
  stopConnectivityWatchdog()
})
</script>

<template>
  <div class="app" :class="{ 'is-collapsed': sideRail }">
    <a class="skip-link" href="#main-content">跳转到主内容</a>

    <!-- FE-07：后端不可达时顶部常驻提示，退避自动重连，恢复后消隐 -->
    <div v-if="!connectivityState.online" class="connectivity-strip" role="alert" aria-live="assertive">
      <AppIcon name="alert" :size="15" />
      <span>{{ connectivityState.probing ? '正在重连后端服务…' : '无法连接后端服务，将自动重试' }}</span>
      <button type="button" class="btn btn-ghost" :disabled="connectivityState.probing" @click="reconnectNow">
        立即重连
      </button>
    </div>

    <div v-if="mobileOpen" class="sidebar-scrim" @click="mobileOpen = false" />

    <aside id="admin-sidebar" class="sidebar" :class="{ 'is-open': mobileOpen }">
      <div class="side-head">
        <RouterLink class="brand" to="/admin" title="简籍工作台">
          <svg class="brand-mark" viewBox="0 0 34 34" fill="none" aria-hidden="true">
            <rect width="34" height="34" rx="10" fill="#175E54" />
            <path d="M17 10.6c-2.1-1.4-4.7-2-7.8-2v14.8c3.1 0 5.7.6 7.8 2 2.1-1.4 4.7-2 7.8-2V8.6c-3.1 0-5.7.6-7.8 2Z" stroke="#F7F5EC" stroke-width="1.4" stroke-linejoin="round" />
            <path d="M17 10.6v14.8" stroke="#F7F5EC" stroke-width="1.4" stroke-linecap="round" />
            <path d="M13 14.6c1-.2 1.9-.2 2.8 0M13 18c1-.2 1.9-.2 2.8 0" stroke="#E4A23F" stroke-width="1.2" stroke-linecap="round" />
          </svg>
          <span class="brand-text">
            <span class="brand-name">简籍</span>
            <span class="brand-en">JIANJI LIBRARY</span>
          </span>
        </RouterLink>
        <div class="side-head-actions">
          <button
            v-if="!sideCollapsed"
            class="icon-btn sidebar-collapse-btn side-collapse-btn"
            type="button"
            title="收起侧栏"
            aria-label="收起侧栏"
            :aria-expanded="!sideRail"
            aria-controls="admin-sidebar"
            @click="toggleSideCollapsed"
          >
            <AppIcon name="chevron-left" :size="16" />
          </button>
          <button
            class="icon-btn sidebar-theme-btn"
            type="button"
            :title="themeState.mode === 'dark' ? '切换到亮色' : '切换到暗色'"
            aria-label="切换主题"
            @click="toggleTheme"
          >
            <AppIcon :name="themeState.mode === 'dark' ? 'sun' : 'moon'" :size="16" />
          </button>
        </div>
        <!-- 品牌头下沿的金色波浪线（纯装饰）。三条路径由同一条正弦中线生成：
             主线 = 两端收尖的香槟金墨带、高光 = 顶部细亮边、回声 = 下方浅金细线。 -->
        <svg class="brand-wave" viewBox="0 0 248 18" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="brandWaveGold" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0" class="bw-stop-1" />
              <stop offset=".5" class="bw-stop-2" />
              <stop offset="1" class="bw-stop-3" />
            </linearGradient>
          </defs>
          <path class="w-gold-echo" d="M0.0 14.2 L7.8 13.0 L15.5 12.1 L23.3 11.6 L31.0 11.7 L38.8 12.3 L46.5 13.3 L54.3 14.3 L62.0 15.3 L69.8 15.8 L77.5 15.8 L85.3 15.3 L93.0 14.4 L100.8 13.3 L108.5 12.2 L116.3 11.4 L124.0 11.2 L131.8 11.4 L139.5 12.2 L147.3 13.3 L155.0 14.4 L162.8 15.3 L170.5 15.8 L178.3 15.8 L186.0 15.3 L193.8 14.3 L201.5 13.3 L209.3 12.3 L217.0 11.7 L224.8 11.6 L232.5 12.1 L240.3 13.0 L248.0 14.2 L248.0 14.2 L240.3 13.2 L232.5 12.5 L224.8 12.2 L217.0 12.4 L209.3 13.2 L201.5 14.2 L193.8 15.4 L186.0 16.4 L178.3 17.0 L170.5 17.1 L162.8 16.7 L155.0 15.8 L147.3 14.7 L139.5 13.7 L131.8 12.9 L124.0 12.7 L116.3 12.9 L108.5 13.7 L100.8 14.7 L93.0 15.8 L85.3 16.7 L77.5 17.1 L69.8 17.0 L62.0 16.4 L54.3 15.4 L46.5 14.2 L38.8 13.2 L31.0 12.4 L23.3 12.2 L15.5 12.5 L7.8 13.2 L0.0 14.2Z" />
          <path class="w-gold" d="M0.0 8.8 L7.8 7.2 L15.5 6.0 L23.3 5.4 L31.0 5.5 L38.8 6.3 L46.5 7.5 L54.3 8.9 L62.0 10.0 L69.8 10.7 L77.5 10.8 L85.3 10.1 L93.0 8.9 L100.8 7.4 L108.5 6.0 L116.3 5.0 L124.0 4.7 L131.8 5.0 L139.5 6.0 L147.3 7.4 L155.0 8.9 L162.8 10.1 L170.5 10.8 L178.3 10.7 L186.0 10.0 L193.8 8.9 L201.5 7.5 L209.3 6.3 L217.0 5.5 L224.8 5.4 L232.5 6.0 L240.3 7.2 L248.0 8.8 L248.0 8.8 L240.3 7.6 L232.5 6.6 L224.8 6.2 L217.0 6.6 L209.3 7.5 L201.5 8.9 L193.8 10.5 L186.0 11.8 L178.3 12.6 L170.5 12.7 L162.8 12.2 L155.0 11.0 L147.3 9.6 L139.5 8.3 L131.8 7.3 L124.0 7.0 L116.3 7.3 L108.5 8.3 L100.8 9.6 L93.0 11.0 L85.3 12.2 L77.5 12.7 L69.8 12.6 L62.0 11.8 L54.3 10.5 L46.5 8.9 L38.8 7.5 L31.0 6.6 L23.3 6.2 L15.5 6.6 L7.8 7.6 L0.0 8.8Z" />
          <path class="w-gold-shine" d="M0.0 8.2 L7.8 6.7 L15.5 5.6 L23.3 5.1 L31.0 5.3 L38.8 6.1 L46.5 7.4 L54.3 8.9 L62.0 10.1 L69.8 10.8 L77.5 10.9 L85.3 10.3 L93.0 9.1 L100.8 7.6 L108.5 6.3 L116.3 5.3 L124.0 4.9 L131.8 5.3 L139.5 6.3 L147.3 7.6 L155.0 9.1 L162.8 10.3 L170.5 10.9 L178.3 10.8 L186.0 10.1 L193.8 8.9 L201.5 7.4 L209.3 6.1 L217.0 5.3 L224.8 5.1 L232.5 5.6 L240.3 6.7 L248.0 8.2 L248.0 8.2 L240.3 6.8 L232.5 5.8 L224.8 5.3 L217.0 5.6 L209.3 6.4 L201.5 7.8 L193.8 9.3 L186.0 10.5 L178.3 11.3 L170.5 11.4 L162.8 10.8 L155.0 9.6 L147.3 8.2 L139.5 6.8 L131.8 5.8 L124.0 5.5 L116.3 5.8 L108.5 6.8 L100.8 8.2 L93.0 9.6 L85.3 10.8 L77.5 11.4 L69.8 11.3 L62.0 10.5 L54.3 9.3 L46.5 7.8 L38.8 6.4 L31.0 5.6 L23.3 5.3 L15.5 5.8 L7.8 6.8 L0.0 8.2Z" />
        </svg>
      </div>

      <div
        v-if="showBoardSwitch"
        class="board-switch"
        role="group"
        aria-label="工作板块"
        :style="{ '--board-index': board === 'circulation' ? 1 : 0 }"
      >
        <button
          v-for="item in BOARD_ORDER"
          :key="item.key"
          type="button"
          :class="{ 'is-active': board === item.key }"
          :aria-pressed="board === item.key"
          :title="item.key === 'circulation' ? '借还、读者与流通' : '采编、馆藏与统计'"
          @click="switchBoard(item.key)"
        >
          <AppIcon :name="item.icon" :size="15" />
          <span>{{ item.label }}</span>
        </button>
      </div>

      <nav class="sidebar-nav" aria-label="工作台导航">
        <div v-for="group in displayGroups" :key="group.label" class="nav-group">
          <button
            type="button"
            class="nav-group-head"
            :aria-expanded="groupOpen(group.label, [...group.rest, ...group.pinned])"
            @click="toggleGroup(group.label)"
          >
            <AppIcon :name="group.icon" :size="13" class="group-icon" />
            <span class="nav-label-text">{{ group.label }}</span>
            <AppIcon
              name="chevron-down"
              :size="13"
              class="group-chevron"
              :class="{ 'is-closed': !groupOpen(group.label, [...group.rest, ...group.pinned]) }"
            />
          </button>

          <div
            v-show="groupOpen(group.label, [...group.rest, ...group.pinned])"
            class="nav-group-items"
          >
            <!-- 链接与收藏按钮必须是兄弟节点：把 <button> 嵌在 <a> 里属于非法嵌套，
                 真实指针点击星标时浏览器仍会跟随外层 <a> 的 href 跳转（实测会误跳页面）。 -->
            <div
              v-for="item in [...group.rest, ...group.pinned]"
              :key="item.to"
              class="nav-item"
              :class="{ 'is-active': isActive(item.to), 'is-pinned': isFavorite(item.to) }"
            >
              <RouterLink
                :to="item.to"
                class="nav-link"
                :title="item.label"
                :aria-label="item.label"
              >
                <AppIcon :name="item.icon" />
                <span class="nav-text">{{ item.label }}</span>
              </RouterLink>
              <button
                type="button"
                class="nav-pin"
                :class="{ 'is-on': isFavorite(item.to) }"
                :title="isFavorite(item.to) ? '取消收藏，恢复原分组' : '收藏到总览'"
                :aria-label="`${isFavorite(item.to) ? '取消收藏' : '收藏'} ${item.label}`"
                @click.stop.prevent="toggleFavorite(item.to)"
              >
                <AppIcon :name="isFavorite(item.to) ? 'star' : 'bookmark'" :size="13" />
              </button>
              <span
                v-if="item.badge === 'overdue' && overdue > 0"
                class="nav-badge"
              >{{ overdue }}</span>
            </div>
          </div>
        </div>
      </nav>

      <div class="sidebar-foot">
        <div class="user-chip" @click.stop="openUserMenu">
          <span class="avatar av-3">{{ avatarText }}</span>
          <div class="user-meta">
            <strong>{{ displayName }}</strong>
            <span>{{ roleTitle }}</span>
          </div>
          <button
            v-if="auth.enabled"
            class="icon-btn logout"
            type="button"
            title="退出登录"
            aria-label="退出登录"
            @click.stop="signOut"
          >
            <AppIcon name="logout" :size="17" />
          </button>
        </div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar" :class="{ 'topbar--legacy': route.meta.legacy, 'topbar--wide': route.meta.wide }">
        <button class="icon-btn mobile-menu-btn" type="button" aria-label="打开导航" @click="mobileOpen = true">
          <AppIcon name="menu" :size="20" />
        </button>
        <button
          v-if="sideCollapsed"
          class="icon-btn sidebar-collapse-btn"
          type="button"
          title="展开侧栏"
          aria-label="展开侧栏"
          :aria-expanded="!sideRail"
          aria-controls="admin-sidebar"
          @click="toggleSideCollapsed"
        >
          <AppIcon name="chevron-right" :size="18" />
        </button>
        <div class="topbar-title">
          <h1>{{ pageTitle }}</h1>
          <p class="topbar-sub">{{ pageSubtitle }}</p>
        </div>

        <div class="topbar-actions">
          <button
            class="search-trigger"
            type="button"
            aria-label="全局检索（Ctrl+K）"
            title="全局检索（Ctrl+K）"
            @click="paletteOpen = true"
          >
            <AppIcon name="search" :size="16" />
            <span class="search-trigger-text">搜索图书、读者…</span>
            <kbd class="kbd">⌘K</kbd>
          </button>

          <RouterLink
            v-if="board === 'catalog' && can('records', 'write')"
            class="btn btn-primary btn-sm quick-circulation"
            to="/admin/records/new"
            title="套录编目"
            aria-label="套录编目"
          >
            <AppIcon name="plus" :size="16" />
            <span>套录编目</span>
          </RouterLink>
          <RouterLink
            v-else-if="board === 'circulation' && can('circulation')"
            class="btn btn-primary btn-sm quick-circulation"
            to="/admin/circulation"
            title="快速借还"
            aria-label="快速借还"
          >
            <AppIcon name="swap" :size="16" />
            <span>快速借还</span>
          </RouterLink>

          <div v-if="libraryState.items.length > 1" class="library-switch">
            <AppIcon name="building" :size="15" />
            <select :value="libraryState.currentId ?? ''" aria-label="切换图书库" @change="onLibraryChange">
              <option v-for="lib in libraryState.items" :key="lib.id" :value="lib.id">
                {{ lib.name }}
              </option>
            </select>
          </div>
          <div v-else class="library-chip" :title="activeLibraryName">
            <AppIcon name="building" :size="15" />
            <span>{{ activeLibraryName }}</span>
          </div>

          <div class="date-chip">
            <AppIcon name="calendar" :size="15" />
            <span>{{ dateLabel }}</span>
          </div>

          <div
            class="ops-status-dot"
            :class="{ danger: !!dashboardState.error }"
            role="status"
            :title="dashboardState.error ? '数据连接异常' : '系统运行正常'"
          >
            <span class="dot" />
            <span class="sr-only">{{ dashboardState.error ? '数据连接异常' : '系统运行正常' }}</span>
          </div>

          <button
            class="icon-btn"
            type="button"
            aria-label="快捷键"
            title="快捷键"
            @click="shortcutsOpen = true"
          >
            <AppIcon name="help" :size="18" />
          </button>

          <div ref="moreRef" class="more-wrap">
            <button
              class="icon-btn"
              type="button"
              aria-label="更多操作"
              :aria-expanded="moreOpen"
              @click.stop="toggleMore"
            >
              <AppIcon name="more" :size="18" />
            </button>
            <div v-if="moreOpen" class="more-pop">
              <RouterLink
                v-if="board === 'catalog' && can('records', 'write')"
                class="more-item"
                to="/admin/records/new"
                @click="closePopovers"
              >
                <AppIcon name="plus" :size="15" /> 套录编目
              </RouterLink>
              <RouterLink
                v-else-if="board === 'circulation' && can('circulation')"
                class="more-item"
                to="/admin/circulation"
                @click="closePopovers"
              >
                <AppIcon name="swap" :size="15" /> 快速借还
              </RouterLink>
              <div class="more-item more-static">
                <AppIcon name="calendar" :size="15" /><span>{{ dateLabel }}</span>
              </div>
              <div class="more-item more-static" :title="dashboardState.error ? '数据连接异常' : '系统运行正常'">
                <span class="dot" :class="{ danger: !!dashboardState.error }" />
                <span>{{ dashboardState.error ? '数据连接异常' : '系统运行正常' }}</span>
              </div>
            </div>
          </div>

          <div ref="notifRef" class="notif-wrap">
            <button
              class="icon-btn"
              type="button"
              aria-label="通知"
              :aria-expanded="notificationsOpen"
              @click.stop="openNotifications"
            >
              <AppIcon name="bell" :size="19" />
              <span v-if="hasUnread" class="dot-indicator" />
            </button>
            <div v-if="notificationsOpen" class="notif-pop">
              <div class="notif-head">
                <strong>通知</strong>
                <button type="button" @click="markRead">全部已读</button>
              </div>
              <template v-if="notifications.length">
                <RouterLink
                  v-for="(item, index) in notifications"
                  :key="`${item.text}-${index}`"
                  class="notif-item"
                  :to="item.link"
                  @click="closePopovers"
                >
                  <span class="notif-icon" :class="item.tone">
                    <AppIcon :name="item.icon" :size="17" />
                  </span>
                  <div class="notif-text">
                    <p>{{ item.text }}</p>
                    <span>{{ item.meta }}</span>
                  </div>
                </RouterLink>
              </template>
              <div v-else class="notif-empty">当前没有新的提醒</div>
              <div class="notif-foot">
                <RouterLink to="/admin/circulation?tab=overdue" @click="closePopovers">
                  前往借还台处理
                </RouterLink>
              </div>
            </div>
          </div>

          <div ref="userRef" class="avatar-wrap">
            <button class="topbar-avatar" type="button" :title="`${displayName} · ${roleTitle}`" @click.stop="openUserMenu">
              {{ avatarText }}
            </button>
            <div v-if="userMenuOpen" class="user-pop">
              <div class="user-pop-head">
                <strong>{{ displayName }}</strong>
                <span>{{ roleTitle }}<template v-if="auth.enabled"> · {{ auth.user?.username }}</template></span>
              </div>
              <RouterLink to="/admin/account" class="user-pop-item" @click="closePopovers">
                <AppIcon name="users" :size="16" /> 我的账号
              </RouterLink>
              <button type="button" class="user-pop-item" @click="shortcutsOpen = true">
                <AppIcon name="help" :size="16" /> 快捷键
              </button>
              <button type="button" class="user-pop-item" @click="toggleTheme">
                <AppIcon :name="themeState.mode === 'dark' ? 'sun' : 'moon'" :size="16" />
                {{ themeState.mode === 'dark' ? '切换到亮色' : '切换到暗色' }}
              </button>
              <button v-if="auth.enabled" type="button" class="user-pop-item danger" @click="signOut">
                <AppIcon name="logout" :size="16" /> 退出登录
              </button>
            </div>
          </div>
        </div>
      </header>

      <main
        id="main-content"
        tabindex="-1"
        class="content"
        :class="{ 'content--legacy': route.meta.legacy, 'content--wide': route.meta.wide }"
      >
        <RouterView />
      </main>
    </div>

    <GlobalSearchPalette
      :open="paletteOpen"
      :can-records="can('records')"
      :can-readers="can('readers')"
      @close="paletteOpen = false"
    />

    <SessionLockModal />
    <ReLoginModal />

    <BaseModal
      :open="shortcutsOpen"
      title="快捷键"
      subtitle="馆员工作台常用键盘操作"
      @close="shortcutsOpen = false"
    >
      <ul class="shortcut-list">
        <li>
          <span class="shortcut-key"><kbd class="kbd">Enter</kbd></span>
          <span>提交表单 / 进入下一步</span>
        </li>
        <li>
          <span class="shortcut-key"><kbd class="kbd">Esc</kbd></span>
          <span>关闭弹窗或命令面板</span>
        </li>
        <li>
          <span class="shortcut-key"><kbd class="kbd">B</kbd> <kbd class="kbd">R</kbd></span>
          <span>借还台切换借书 / 归还（借还台输入框聚焦时生效）</span>
        </li>
        <li>
          <span class="shortcut-key"><kbd class="kbd">Ctrl</kbd>+<kbd class="kbd">K</kbd> 或 <kbd class="kbd">/</kbd></span>
          <span>聚焦全局检索</span>
        </li>
      </ul>
    </BaseModal>
  </div>
</template>
