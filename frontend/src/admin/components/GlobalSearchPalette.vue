<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import {
  loadSearchHistory,
  pushSearchHistory,
  searchCatalog,
  searchReader,
  type ReaderHit,
  type RecordHit,
} from '../../lib/commandSearch'

const props = withDefaults(defineProps<{
  open: boolean
  /** 是否有书目检索权限（can('records')）；false 时不查书目组 */
  canRecords?: boolean
  /** 是否有读者检索权限（can('readers')）；false 时不查读者组 */
  canReaders?: boolean
}>(), {
  canRecords: true,
  canReaders: true,
})

const emit = defineEmits<{ close: [] }>()

const router = useRouter()

const inputRef = ref<HTMLInputElement | null>(null)
const panelRef = ref<HTMLElement | null>(null)
/** 打开前聚焦的元素，关闭 / Esc 时归还焦点（与 BaseModal 行为对齐） */
let previousFocus: HTMLElement | null = null

const query = ref('')
const loading = ref(false)
const records = ref<RecordHit[]>([])
const readers = ref<ReaderHit[]>([])
const activeIndex = ref(0)
const history = ref<string[]>(loadSearchHistory())

let searchTimer: ReturnType<typeof setTimeout> | null = null
let requestSeq = 0

interface Hit {
  kind: 'record' | 'reader'
  id: number
  title: string
  sub: string
  meta: string
  to: string
}

const recordHits = computed<Hit[]>(() =>
  records.value.map((r) => ({
    kind: 'record' as const,
    id: r.id,
    title: r.title || '未题名著录',
    sub: [r.author, r.isbn].filter(Boolean).join(' · '),
    meta: r.barcodes?.[0] ? `条码 ${r.barcodes[0]}` : '',
    to: `/admin/records/${r.id}`,
  })),
)

const readerHits = computed<Hit[]>(() =>
  readers.value.map((r) => ({
    kind: 'reader' as const,
    id: r.id,
    title: r.name,
    sub: r.card_no,
    meta: [r.reader_type_label, r.class_name].filter(Boolean).join(' · '),
    to: `/admin/readers/${r.id}`,
  })),
)

const hits = computed<Hit[]>(() => [...recordHits.value, ...readerHits.value])

function clearTimer() {
  if (searchTimer) {
    clearTimeout(searchTimer)
    searchTimer = null
  }
}

async function runSearch() {
  const seq = ++requestSeq
  const q = query.value
  loading.value = true
  try {
    const tasks: Promise<unknown>[] = []
    if (props.canRecords) {
      tasks.push(searchCatalog(q).then((items) => { records.value = items }))
    }
    if (props.canReaders) {
      tasks.push(searchReader(q).then((items) => { readers.value = items }))
    }
    await Promise.all(tasks)
    if (seq !== requestSeq) return
  } catch {
    if (seq !== requestSeq) return
    records.value = []
    readers.value = []
  } finally {
    if (seq === requestSeq) loading.value = false
  }
  activeIndex.value = 0
}

function scheduleSearch() {
  clearTimer()
  searchTimer = setTimeout(() => { void runSearch() }, 180)
}

function applyHistory(term: string) {
  query.value = term
  history.value = pushSearchHistory(term)
  void runSearch()
}

function clearQuery() {
  query.value = ''
  records.value = []
  readers.value = []
  activeIndex.value = 0
  inputRef.value?.focus()
}

function navigate(hit: Hit) {
  history.value = pushSearchHistory(query.value)
  emit('close')
  void router.push(hit.to)
}

function onPanelKey(event: KeyboardEvent) {
  onTabKey(event)
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (hits.value.length === 0) return
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value + 1) % hits.value.length
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    activeIndex.value = (activeIndex.value - 1 + hits.value.length) % hits.value.length
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const hit = hits.value[activeIndex.value]
    if (hit) navigate(hit)
    else history.value = pushSearchHistory(query.value)
  }
}

function onTabKey(event: KeyboardEvent) {
  if (event.key !== 'Tab') return
  const focusables = panelRef.value?.querySelectorAll<HTMLElement>(
    'button, input, a[href]',
  )
  if (!focusables || focusables.length === 0) return
  const first = focusables[0]!
  const last = focusables[focusables.length - 1]!
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
      await nextTick()
      inputRef.value?.focus()
    } else {
      clearTimer()
      requestSeq += 1
      query.value = ''
      records.value = []
      readers.value = []
      activeIndex.value = 0
      loading.value = false
      if (previousFocus?.isConnected) previousFocus.focus()
      previousFocus = null
    }
  },
)

watch(activeIndex, async (index) => {
  await nextTick()
  panelRef.value?.querySelector<HTMLElement>(`[data-index="${index}"]`)?.scrollIntoView({ block: 'nearest' })
})

onBeforeUnmount(clearTimer)
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="gsp-overlay" @mousedown.self="emit('close')">
      <section
        ref="panelRef"
        class="gsp-panel"
        role="dialog"
        aria-modal="true"
        aria-label="全局检索"
        @keydown="onPanelKey"
      >
        <div class="gsp-input-wrap">
          <AppIcon name="search" :size="16" />
          <input
            ref="inputRef"
            v-model="query"
            type="text"
            placeholder="题名 / ISBN / 条码 / 证号 / 读者姓名"
            aria-label="全局检索"
            autocomplete="off"
            role="combobox"
            aria-expanded="true"
            aria-controls="gsp-list"
            @input="scheduleSearch"
          >
          <button
            v-if="query"
            type="button"
            class="gsp-clear"
            aria-label="清空输入"
            @click="clearQuery"
          >
            <AppIcon name="x" :size="14" />
          </button>
        </div>

        <div class="gsp-body" id="gsp-list" role="listbox">
          <template v-if="!query.trim()">
            <p v-if="history.length" class="gsp-section-label">最近搜索</p>
            <button
              v-for="(term, index) in history"
              :key="term"
              type="button"
              class="gsp-history-item"
              role="option"
              :data-index="index"
              @click="applyHistory(term)"
            >
              <AppIcon name="clock" :size="14" />
              <span>{{ term }}</span>
            </button>
            <p v-if="!history.length" class="gsp-empty-hint">输入关键字检索图书与读者</p>
          </template>

          <template v-else>
            <p v-if="loading" class="gsp-empty-hint">正在检索…</p>

            <template v-else>
              <div v-if="canRecords" class="gsp-section">
                <p class="gsp-section-label">图书书目</p>
                <button
                  v-for="(hit, idx) in recordHits"
                  :key="`record-${hit.id}`"
                  type="button"
                  class="gsp-item"
                  :class="{ 'is-active': idx === activeIndex }"
                  role="option"
                  :aria-selected="idx === activeIndex"
                  :data-index="idx"
                  @click="navigate(hit)"
                  @mouseenter="activeIndex = idx"
                >
                  <span class="gsp-item-icon"><AppIcon name="books" :size="15" /></span>
                  <span class="gsp-item-body">
                    <span class="gsp-item-title">{{ hit.title }}</span>
                    <span class="gsp-item-sub">{{ hit.sub || hit.meta }}</span>
                  </span>
                  <span v-if="hit.meta" class="gsp-item-meta">{{ hit.meta }}</span>
                </button>
                <p v-if="!recordHits.length" class="gsp-empty-hint">未找到匹配图书</p>
              </div>

              <div v-if="canReaders" class="gsp-section">
                <p class="gsp-section-label">读者</p>
                <button
                  v-for="(hit, idx) in readerHits"
                  :key="`reader-${hit.id}`"
                  type="button"
                  class="gsp-item"
                  :class="{ 'is-active': recordHits.length + idx === activeIndex }"
                  role="option"
                  :aria-selected="recordHits.length + idx === activeIndex"
                  :data-index="recordHits.length + idx"
                  @click="navigate(hit)"
                  @mouseenter="activeIndex = recordHits.length + idx"
                >
                  <span class="gsp-item-icon"><AppIcon name="users" :size="15" /></span>
                  <span class="gsp-item-body">
                    <span class="gsp-item-title">{{ hit.title }}</span>
                    <span class="gsp-item-sub">{{ hit.sub || hit.meta }}</span>
                  </span>
                  <span v-if="hit.meta" class="gsp-item-meta">{{ hit.meta }}</span>
                </button>
                <p v-if="!readerHits.length" class="gsp-empty-hint">未找到匹配读者</p>
              </div>

              <div v-if="!recordHits.length && !readerHits.length" class="gsp-suggest">
                <RouterLink v-if="canRecords" to="/admin/records" @click="emit('close')">前往图书库检索</RouterLink>
                <RouterLink v-if="canReaders" to="/admin/readers" @click="emit('close')">未找到读者，前往新建读者</RouterLink>
              </div>
            </template>
          </template>
        </div>

        <div class="gsp-foot">
          <span><kbd class="kbd">↑</kbd><kbd class="kbd">↓</kbd> 选择</span>
          <span><kbd class="kbd">Enter</kbd> 打开</span>
          <span><kbd class="kbd">Esc</kbd> 关闭</span>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.gsp-overlay {
  position: fixed;
  inset: 0;
  z-index: 2200;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 10vh var(--space-4, 16px) 0;
  background: rgba(20, 30, 26, 0.42);
  backdrop-filter: blur(2px);
}

.gsp-panel {
  width: min(620px, 100%);
  max-height: 68vh;
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius, 14px);
  box-shadow: var(--shadow-lg);
  overflow: hidden;
}

.gsp-input-wrap {
  display: flex;
  align-items: center;
  gap: var(--space-2, 8px);
  padding: var(--space-3, 12px) var(--space-4, 16px);
  border-bottom: 1px solid var(--line);
  color: var(--faint);
}

.gsp-input-wrap input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: var(--font-size-base, 13.5px);
  color: var(--ink);
}

.gsp-input-wrap input::placeholder { color: var(--faint); }

.gsp-clear {
  display: inline-grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  color: var(--faint);
}

.gsp-clear:hover { background: var(--surface-soft); color: var(--ink); }

.gsp-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding: var(--space-2, 8px) var(--space-3, 12px);
}

.gsp-section + .gsp-section { margin-top: var(--space-3, 12px); }

.gsp-section-label {
  padding: var(--space-1, 4px) var(--space-2, 8px);
  font-size: var(--font-size-xs, 12px);
  font-weight: 600;
  letter-spacing: 0.1em;
  color: var(--muted);
}

.gsp-history-item {
  display: flex;
  align-items: center;
  gap: var(--space-2, 8px);
  width: 100%;
  padding: var(--space-2, 8px) var(--space-3, 12px);
  border-radius: 10px;
  font-size: var(--font-size-sm, 12.5px);
  color: var(--text);
  text-align: left;
}

.gsp-history-item:hover { background: var(--surface-soft); }

.gsp-history-item span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.gsp-item {
  display: flex;
  align-items: center;
  gap: var(--space-3, 12px);
  width: 100%;
  padding: var(--space-2, 8px) var(--space-3, 12px);
  border-radius: 10px;
  text-align: left;
}

.gsp-item.is-active,
.gsp-item:hover { background: var(--primary-soft); }

.gsp-item-icon {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex: none;
  border-radius: 8px;
  background: var(--surface-soft);
  color: var(--muted);
}

.gsp-item.is-active .gsp-item-icon,
.gsp-item:hover .gsp-item-icon { background: var(--surface); color: var(--primary); }

.gsp-item-body {
  flex: 1 1 auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.gsp-item-title {
  font-size: var(--font-size-sm, 12.5px);
  font-weight: 600;
  color: var(--ink);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.gsp-item-sub {
  font-size: var(--font-size-xs, 12px);
  color: var(--muted);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.gsp-item-meta {
  flex: none;
  font-size: var(--font-size-xs, 12px);
  color: var(--muted);
  white-space: nowrap;
}

.gsp-empty-hint {
  padding: var(--space-2, 8px) var(--space-3, 12px);
  font-size: var(--font-size-sm, 12.5px);
  color: var(--muted);
}

.gsp-suggest {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2, 8px);
  padding: var(--space-2, 8px) var(--space-3, 12px);
}

.gsp-suggest a {
  padding: 6px 12px;
  border-radius: 9px;
  background: var(--surface-soft);
  font-size: var(--font-size-sm, 12.5px);
  color: var(--primary-deep);
}

.gsp-suggest a:hover { background: var(--primary-soft); }

.gsp-foot {
  display: flex;
  align-items: center;
  gap: var(--space-4, 16px);
  padding: var(--space-2, 8px) var(--space-4, 16px);
  border-top: 1px solid var(--line);
  font-size: var(--font-size-xs, 12px);
  color: var(--muted);
}

.gsp-foot span { display: inline-flex; align-items: center; gap: 4px; }
</style>
