<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import BaseModal from '../../components/BaseModal.vue'
import ColumnPicker from '../../components/ColumnPicker.vue'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import PagerBar from '../../components/PagerBar.vue'
import TableState from '../../components/TableState.vue'
import ThSort from '../../components/ThSort.vue'
import { can } from '../../lib/auth'
import { del, downloadPost, errorMessage, get, post } from '../../lib/api'
import { sourceLabel } from '../../lib/displayLabels'
import { formatDate, formatIsbn, formatNumber } from '../../lib/format'
import { useColumnPrefs } from '../../lib/useColumnPrefs'
import { useTableOverflow } from '../../lib/useTableOverflow'
import { toast, toastError } from '../../lib/toast'
import { loadLibraries as loadLibraryStore } from '../../stores/libraries'

interface ResourceLibrary {
  id: number
  name: string
  origin: string | null
  record_count: number
  enabled: boolean
}

interface ResourceRecord {
  id: number
  title: string | null
  isbn: string | null
  author: string | null
  year: number | null
  class_no: string | null
  source_tag: string | null
  updated_at: string | null
}

interface RecordList {
  total: number
  page: number
  page_size: number
  items: ResourceRecord[]
}

interface Facets {
  source_tags: Array<{ value: string; count: number }>
  years: number[]
  total: number
}

interface MarcField {
  tag: string
  i1?: string
  i2?: string
  data?: string
  sf?: Array<[string, string]>
}

const route = useRoute()
const router = useRouter()
const canWrite = computed(() => can('resources', 'write'))
const canIo = computed(() => can('io', 'write'))
const libraries = ref<ResourceLibrary[]>([])
const selectedId = ref<number | null>(null)
const selectedLibrary = computed(() => libraries.value.find((item) => item.id === selectedId.value) || null)

const PAGE_SIZE_KEY = 'jianji.resources.pageSize'
const PAGE_SIZES = [10, 20, 50, 100]

function readPageSize(): number {
  try {
    const raw = Number(localStorage.getItem(PAGE_SIZE_KEY))
    return PAGE_SIZES.includes(raw) ? raw : 10
  } catch {
    return 10
  }
}

const records = reactive({ items: [] as ResourceRecord[], total: 0, page: 1, pageSize: readPageSize(), loading: false, error: '' })

// 列显示偏好：主标识列与操作入口锁定，来源 / 更新时间这类次要列默认收起。
const cols = useColumnPrefs('admin-resources', [
  { key: 'title', label: '书目', locked: true },
  { key: 'isbn', label: 'ISBN' },
  { key: 'class_no', label: '分类号' },
  { key: 'source', label: '来源', defaultHidden: true },
  { key: 'updated_at', label: '更新时间', defaultHidden: true },
  { key: 'actions', label: '操作', locked: true },
])

// 表格是否真的出现横向滚动条：只在实际溢出时显示滑动提示。
const tableWrap = ref<HTMLElement | null>(null)
const { scrollable: tableScrollable, update: updateTableScrollable } = useTableOverflow(tableWrap)

watch(
  () => [records.items.length, records.page, cols.visibleCount],
  () => nextTick(updateTableScrollable),
)
const facets = ref<Facets>({ source_tags: [], years: [], total: 0 })
const yearRange = computed(() => {
  const years = facets.value.years.filter((year) => year > 0)
  if (!years.length) return '—'
  const min = Math.min(...years)
  const max = Math.max(...years)
  return min === max ? String(min) : `${min}–${max}`
})
const filters = reactive({
  q: String(route.query.q || ''),
  sourceTag: String(route.query.source_tag || ''),
  hasIsbn: String(route.query.has_isbn || ''),
  classNo: String(route.query.class_no || ''),
  year: String(route.query.year || ''),
})
const selected = ref<number[]>([])
const loading = ref(true)
const error = ref('')
let searchTimer = 0

const createOpen = ref(false)
const createForm = reactive({ name: '', origin: '' })
const createBusy = ref(false)
const createError = ref('')

const importOpen = ref(false)
const importFile = ref<File | null>(null)
const importBusy = ref(false)
const importResult = ref<{ added: number; updated: number; parse_errors: Array<{ index: number; error: string }> } | null>(null)
const importError = ref('')
const importInput = ref<HTMLInputElement | null>(null)

const deleteTarget = ref<ResourceLibrary | null>(null)
const clearTarget = ref<ResourceLibrary | null>(null)
const actionBusy = ref(false)
const deleteSelectedOpen = ref(false)

const preview = ref<{ id: number; record: { leader: string; fields: MarcField[] } } | null>(null)
const previewBusy = ref(false)
const exportMenu = ref<HTMLDetailsElement | null>(null)

async function loadLibraries() {
  try {
    libraries.value = await get<ResourceLibrary[]>('/resource-libraries')
    if (!selectedId.value && libraries.value.length) {
      selectedId.value = libraries.value[0].id
    } else if (selectedId.value && !libraries.value.some((item) => item.id === selectedId.value)) {
      selectedId.value = libraries.value[0]?.id || null
    }
  } catch (e) {
    error.value = errorMessage(e)
  }
}

async function loadFacets() {
  if (!selectedId.value) {
    facets.value = { source_tags: [], years: [], total: 0 }
    return
  }
  try {
    facets.value = await get<Facets>(`/resource-libraries/${selectedId.value}/facets`)
  } catch {
    facets.value = { source_tags: [], years: [], total: 0 }
  }
}

// 表头排序（后端 RESOURCE_SORTS 白名单；三态循环口径与 usePagedList.setSort 一致。
// 这个表是资源库详情的嵌套列表，状态本就自有一份 reactive，排序也留在这里）。
const sortKey = ref('')
const sortOrder = ref<'' | 'asc' | 'desc'>('')
function setSort(key: string) {
  if (sortKey.value !== key) {
    sortKey.value = key
    sortOrder.value = 'asc'
  } else if (sortOrder.value === 'asc') {
    sortOrder.value = 'desc'
  } else {
    sortKey.value = ''
    sortOrder.value = ''
  }
  records.page = 1
  void loadRecords()
}

async function loadRecords() {
  if (!selectedId.value) {
    records.items = []
    records.total = 0
    return
  }
  records.loading = true
  records.error = ''
  try {
    const data = await get<RecordList>(`/resource-libraries/${selectedId.value}/records`, {
      q: filters.q.trim() || undefined,
      source_tag: filters.sourceTag || undefined,
      has_isbn: filters.hasIsbn === '' ? undefined : filters.hasIsbn === 'yes',
      class_no: filters.classNo.trim() || undefined,
      year: filters.year || undefined,
      sort: sortKey.value || undefined,
      order: sortOrder.value || undefined,
      page: records.page,
      page_size: records.pageSize,
    })
    records.items = data.items
    records.total = data.total
    selected.value = selected.value.filter((id) => data.items.some((row) => row.id === id))
  } catch (e) {
    records.error = errorMessage(e)
    records.items = []
    records.total = 0
  } finally {
    records.loading = false
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await loadLibraries()
    await Promise.all([loadFacets(), loadRecords()])
  } finally {
    loading.value = false
  }
}

function resetPageAndLoad() {
  records.page = 1
  void loadRecords()
}

function onSearchInput() {
  syncQuery()
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(resetPageAndLoad, 280)
}

function setPage(page: number) {
  records.page = page
  void loadRecords()
}

function onPageSizeChange(size: number) {
  records.pageSize = size
  records.page = 1
  try { localStorage.setItem(PAGE_SIZE_KEY, String(size)) } catch { /* 隐私模式：仅本次会话生效 */ }
  void loadRecords()
}

/** 任一筛选条件生效。 */
const hasFilter = computed(() =>
  filters.q.trim() !== '' || filters.sourceTag !== '' || filters.hasIsbn !== ''
  || filters.classNo.trim() !== '' || filters.year !== '')

/** 把当前筛选回写路由 query：刷新、书签、返回后都能恢复同一口径。 */
function syncQuery() {
  const query: Record<string, string> = {}
  if (filters.q.trim()) query.q = filters.q.trim()
  if (filters.sourceTag) query.source_tag = filters.sourceTag
  if (filters.hasIsbn) query.has_isbn = filters.hasIsbn
  if (filters.classNo.trim()) query.class_no = filters.classNo.trim()
  if (filters.year) query.year = filters.year
  void router.replace({ query })
}

function clearFilters() {
  filters.q = ''
  filters.sourceTag = ''
  filters.hasIsbn = ''
  filters.classNo = ''
  filters.year = ''
  records.page = 1
  syncQuery()
  void loadRecords()
}

function onFilterChange() {
  syncQuery()
  resetPageAndLoad()
}

function chooseLibrary(id: number) {
  if (selectedId.value === id) return
  selectedId.value = id
  records.page = 1
  selected.value = []
  filters.sourceTag = ''
  filters.year = ''
  syncQuery()
  void Promise.all([loadFacets(), loadRecords()])
}

watch(selectedId, () => {
  if (selectedId.value) {
    void loadFacets()
    records.page = 1
    void loadRecords()
  }
})

const allChecked = computed(() =>
  records.items.length > 0 && records.items.every((row) => selected.value.includes(row.id)),
)
const selectedCount = computed(() => selected.value.length)

function toggleAll() {
  selected.value = allChecked.value ? [] : records.items.map((row) => row.id)
}

function toggleOne(id: number) {
  const index = selected.value.indexOf(id)
  if (index >= 0) selected.value.splice(index, 1)
  else selected.value.push(id)
}

/* ---------------- create ---------------- */
function openCreate() {
  createForm.name = ''
  createForm.origin = ''
  createError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  if (!createForm.name.trim()) {
    createError.value = '请填写资源库名称'
    return
  }
  createBusy.value = true
  try {
    const data = await post<{ id: number; name: string }>('/resource-libraries', undefined, {
      params: { name: createForm.name.trim(), origin: createForm.origin.trim() },
    })
    toast('资源库已创建')
    createOpen.value = false
    await loadLibraries()
    selectedId.value = data.id
    await Promise.all([loadFacets(), loadRecords()])
  } catch (e) {
    createError.value = errorMessage(e)
  } finally {
    createBusy.value = false
  }
}

/* ---------------- import ISO ---------------- */
function openImport() {
  importFile.value = null
  importResult.value = null
  importError.value = ''
  importOpen.value = true
}

function pickImportFile(event: Event) {
  const input = event.target as HTMLInputElement
  importFile.value = input.files?.[0] || null
}

async function submitImport() {
  if (!selectedId.value || !importFile.value) {
    importError.value = '请选择资源库与书目文件'
    return
  }
  importBusy.value = true
  importError.value = ''
  try {
    const form = new FormData()
    form.append('file', importFile.value)
    importResult.value = await post(`/resource-libraries/${selectedId.value}/import-iso`, form)
    toast(`资源库导入完成：新增 ${importResult.value?.added ?? 0}，更新 ${importResult.value?.updated ?? 0}`)
    await Promise.all([loadLibraries(), loadFacets(), loadRecords()])
  } catch (e) {
    importError.value = errorMessage(e)
  } finally {
    importBusy.value = false
  }
}

/* ---------------- remove / clear ---------------- */
async function submitDeleteLibrary() {
  const target = deleteTarget.value
  if (!target) return
  actionBusy.value = true
  try {
    await del(`/resource-libraries/${target.id}`)
    toast('资源库已删除')
    deleteTarget.value = null
    selectedId.value = null
    await load()
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    actionBusy.value = false
  }
}

async function submitClear() {
  const target = clearTarget.value
  if (!target) return
  actionBusy.value = true
  try {
    const data = await post<{ cleared: number }>(`/resource-libraries/${target.id}/clear`)
    toast(`已清空 ${data.cleared} 条记录`)
    clearTarget.value = null
    await Promise.all([loadLibraries(), loadFacets(), loadRecords()])
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    actionBusy.value = false
  }
}

async function deleteRecords() {
  if (!selected.value.length) return
  actionBusy.value = true
  try {
    await post('/resource-records/bulk-delete', { ids: selected.value })
    toast(`已删除 ${selected.value.length} 条资源记录`)
    selected.value = []
    deleteSelectedOpen.value = false
    await Promise.all([loadLibraries(), loadFacets(), loadRecords()])
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    actionBusy.value = false
  }
}

/* ---------------- preview / export ---------------- */
const loadBusy = ref<number | null>(null)

async function loadToEditor(row: ResourceRecord) {
  if (loadBusy.value) return
  loadBusy.value = row.id
  try {
    const full = await get<{ id: number; record: { leader: string; fields: MarcField[] } }>(
      `/resource-records/${row.id}`,
    )
    const prep = await post<{ record: unknown }>('/cataloging/prepare', {
      record: full.record,
      agency: 'LOCAL',
    })
    sessionStorage.setItem('cataloging_temp', JSON.stringify(prep.record))
    await router.push('/admin/records/temp?from=resource')
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    loadBusy.value = null
  }
}

async function openPreview(row: ResourceRecord) {
  previewBusy.value = true
  try {
    preview.value = await get<{ id: number; record: { leader: string; fields: MarcField[] } }>(
      `/resource-records/${row.id}`,
    )
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    previewBusy.value = false
  }
}

function fieldText(field: MarcField): string {
  if (field.data) return field.data
  return (field.sf || []).map((pair) => `$${pair[0]} ${pair[1]}`).join('  ')
}

async function exportResource(format: 'excel' | 'iso') {
  if (!selectedId.value) return
  try {
    const body = {
      ids: selected.value.length ? selected.value : [],
      library_id: selected.value.length ? undefined : selectedId.value,
      encoding: 'utf-8',
    }
    await downloadPost(`/export/resource-${format}`, body, `资源库.${format === 'excel' ? 'xlsx' : 'iso'}`)
  } catch (e) {
    toastError(errorMessage(e))
  }
}

function pickExport(format: 'excel' | 'iso') {
  exportMenu.value?.removeAttribute('open')
  void exportResource(format)
}

function pickFile() {
  importInput.value?.click()
}

onMounted(async () => {
  await loadLibraryStore()
  await loadLibraries()
  await Promise.all([loadFacets(), loadRecords()])
  loading.value = false
})

onBeforeUnmount(() => window.clearTimeout(searchTimer))
</script>

<template>
  <section class="view">
    <div v-if="loading" class="card" aria-busy="true"><div class="skeleton skeleton-card" /></div>
    <div v-else-if="error" class="card dash-error">
      <span class="error-icon"><AppIcon name="alert" /></span>
      <strong>无法读取资源库</strong>
      <p>{{ error }}</p>
      <button class="btn btn-primary btn-sm" type="button" @click="load">重新加载</button>
    </div>

    <div v-else class="resource-layout">
      <aside class="card resource-libs">
        <div class="card-head">
          <div>
            <div class="card-title">数据来源</div>
            <div class="card-sub">{{ libraries.length }} 个来源 · 不参与馆藏统计</div>
          </div>
          <button v-if="canWrite" class="btn btn-primary btn-sm" type="button" @click="openCreate">
            <AppIcon name="plus" />新建
          </button>
        </div>
        <div class="resource-lib-list">
          <button
            v-for="lib in libraries"
            :key="lib.id"
            class="resource-lib"
            :class="{ 'is-active': selectedId === lib.id }"
            type="button"
            @click="chooseLibrary(lib.id)"
          >
            <span class="metric-icon"><AppIcon name="database" /></span>
            <span class="resource-lib-info">
              <strong>{{ lib.name }}</strong>
              <small>{{ lib.origin || '本地资源库' }}<template v-if="!lib.enabled"> · 已停用</template></small>
            </span>
            <span class="resource-lib-count">{{ formatNumber(lib.record_count) }}</span>
          </button>
          <div v-if="!libraries.length" class="empty-card">当前没有资源库</div>
        </div>
        <div v-if="selectedLibrary" class="resource-summary">
          <div class="resource-summary-row">
            <span>记录数</span><strong>{{ formatNumber(selectedLibrary.record_count) }} 条</strong>
          </div>
          <div class="resource-summary-row">
            <span>年份</span><strong>{{ yearRange }}</strong>
          </div>
          <div class="resource-summary-row">
            <span>状态</span><strong>{{ selectedLibrary.enabled ? '启用中' : '已停用' }}</strong>
          </div>
        </div>
        <div v-if="selectedLibrary && canWrite" class="resource-lib-actions">
          <button class="btn btn-outline btn-sm" type="button" @click="openImport">
            <AppIcon name="upload" />导入机读目录
          </button>
          <button class="btn btn-ghost btn-sm" type="button" @click="clearTarget = selectedLibrary">清空</button>
          <button class="btn btn-ghost btn-sm" type="button" @click="deleteTarget = selectedLibrary">删除库</button>
        </div>
      </aside>

      <article class="data-card">
        <div class="toolbar">
          <div class="input-icon search-field">
            <input
              v-model="filters.q"
              class="input"
              placeholder="搜索题名、ISBN 或责任者"
              aria-label="搜索资源记录"
              autocomplete="off"
              @input="onSearchInput"
              @keydown.enter.prevent="resetPageAndLoad"
            >
            <AppIcon name="search" />
          </div>
          <select v-model="filters.sourceTag" class="select" aria-label="来源标签" @change="onFilterChange">
            <option value="">全部来源</option>
            <option v-for="item in facets.source_tags" :key="item.value" :value="item.value">{{ item.value }}（{{ item.count }}）</option>
          </select>
          <select v-model="filters.hasIsbn" class="select" aria-label="ISBN 状态" @change="onFilterChange">
            <option value="">ISBN 不限</option>
            <option value="yes">有 ISBN</option>
            <option value="no">无 ISBN</option>
          </select>
          <input v-model="filters.classNo" class="input is-compact" placeholder="分类号前缀" aria-label="分类号前缀" @input="onSearchInput">
          <select v-model="filters.year" class="select" aria-label="出版年" @change="onFilterChange">
            <option value="">全部年份</option>
            <option v-for="year in facets.years" :key="year" :value="year">{{ year }}</option>
          </select>
          <span v-if="hasFilter" class="filter-chip" role="status">
            <template v-if="filters.sourceTag">
              <span>来源：{{ filters.sourceTag }}</span>
              <button type="button" class="filter-chip-remove" aria-label="移除来源筛选" @click="filters.sourceTag = ''; onFilterChange">×</button>
            </template>
            <template v-if="filters.hasIsbn">
              <span>ISBN：{{ filters.hasIsbn === 'yes' ? '有' : '无' }}</span>
              <button type="button" class="filter-chip-remove" aria-label="移除 ISBN 筛选" @click="filters.hasIsbn = ''; onFilterChange">×</button>
            </template>
            <template v-if="filters.classNo.trim()">
              <span>分类号：{{ filters.classNo.trim() }}</span>
              <button type="button" class="filter-chip-remove" aria-label="移除分类号筛选" @click="filters.classNo = ''; onFilterChange">×</button>
            </template>
            <template v-if="filters.year">
              <span>年份：{{ filters.year }}</span>
              <button type="button" class="filter-chip-remove" aria-label="移除年份筛选" @click="filters.year = ''; onFilterChange">×</button>
            </template>
            <template v-if="filters.q.trim()">
              <span>关键词：{{ filters.q.trim() }}</span>
              <button type="button" class="filter-chip-remove" aria-label="移除关键词" @click="filters.q = ''; onFilterChange">×</button>
            </template>
          </span>
          <span class="toolbar-spacer" />
          <ColumnPicker
            :columns="cols.columns"
            :hidden="cols.hidden"
            :shown="cols.shown"
            :visible-count="cols.visibleCount"
            @toggle="cols.toggle"
            @show-all="cols.showAll"
            @reset="cols.reset"
          />
          <button v-if="hasFilter" class="btn btn-outline btn-sm" type="button" @click="clearFilters">清除筛选</button>
          <span class="toolbar-count">共 <strong>{{ formatNumber(records.total) }}</strong> 条</span>
          <details v-if="canIo" ref="exportMenu" class="export-menu">
            <summary class="btn btn-outline btn-sm export-trigger">
              <AppIcon name="download" />导出<AppIcon name="chevron-down" :size="13" />
            </summary>
            <div class="export-menu-pop">
              <button type="button" :disabled="!selectedId" @click="pickExport('excel')">导出 Excel</button>
              <button type="button" :disabled="!selectedId" @click="pickExport('iso')">导出机读目录</button>
            </div>
          </details>
        </div>

        <div v-if="selectedCount" class="bulk-bar">
          <span>已选 <strong>{{ selectedCount }}</strong> 条资源记录</span>
          <span class="spacer" />
          <button v-if="canWrite" class="btn btn-ghost btn-sm" type="button" @click="deleteSelectedOpen = true">删除所选</button>
          <button class="btn btn-ghost btn-sm" type="button" @click="selected = []">取消选择</button>
        </div>

        <div v-if="tableScrollable" class="table-scroll-hint" role="status">左右滑动查看完整表格与操作</div>
        <PagerBar :page="records.page" :page-size="records.pageSize" :total="records.total" noun="条资源记录"
          :page-sizes="PAGE_SIZES" @update:page="setPage" @update:page-size="onPageSizeChange" />
        <div ref="tableWrap" class="table-wrap">
          <table class="table is-striped">
            <thead><tr>
              <th scope="col" class="th-check"><input class="row-check" type="checkbox" :checked="allChecked" aria-label="全选资源记录" @change="toggleAll"></th>
              <ThSort v-if="cols.isVisible('title')" label="书目" sort-key="title" :current="sortKey" :order="sortOrder" @sort="setSort" />
              <ThSort v-if="cols.isVisible('isbn')" label="ISBN" sort-key="isbn" :current="sortKey" :order="sortOrder" @sort="setSort" />
              <ThSort v-if="cols.isVisible('class_no')" label="分类号" sort-key="class_no" :current="sortKey" :order="sortOrder" @sort="setSort" />
              <ThSort v-if="cols.isVisible('source')" class="col-hide-md" label="来源" sort-key="source_tag" :current="sortKey" :order="sortOrder" @sort="setSort" />
              <ThSort v-if="cols.isVisible('updated_at')" class="col-hide-md" label="更新时间" sort-key="updated_at" :current="sortKey" :order="sortOrder" @sort="setSort" />
              <th v-if="cols.isVisible('actions')" scope="col">操作</th>
            </tr></thead>
            <tbody>
              <template v-if="records.loading && !records.items.length">
                <tr v-for="i in 5" :key="`sk-${i}`" class="skeleton-row" aria-hidden="true">
                  <td :colspan="1 + cols.visibleCount"><div class="skeleton-row-cells">
                    <div v-for="cell in cols.visibleCount" :key="cell" class="skeleton-line" />
                  </div></td>
                </tr>
              </template>
              <TableState v-else-if="records.error || !records.items.length"
                          :colspan="1 + cols.visibleCount" :list="records" loading-text="正在读取资源库…"
                          empty="该资源库当前没有记录"
                          :empty-kind="hasFilter ? 'filter' : 'data'"
                          :retry="loadRecords">
                <template #empty-action>
                  <button v-if="hasFilter" class="btn btn-outline btn-sm" type="button" @click="clearFilters">清除筛选</button>
                  <button v-else-if="canWrite" class="btn btn-primary btn-sm" type="button" @click="openCreate">
                    <AppIcon name="plus" />新增数据源
                  </button>
                </template>
              </TableState>
              <template v-else>
                <tr v-for="row in records.items" :key="row.id">
                  <td><input class="row-check" type="checkbox" :checked="selected.includes(row.id)" :aria-label="`选择 ${row.title || row.id}`" @change="toggleOne(row.id)"></td>
                  <td v-if="cols.isVisible('title')">
                    <div class="cell-main">{{ row.title || '未知题名' }}</div>
                    <div class="cell-sub">{{ row.author || '佚名' }}<template v-if="row.year"> · {{ row.year }}</template></div>
                  </td>
                  <td v-if="cols.isVisible('isbn')"><span class="code-chip">{{ formatIsbn(row.isbn) || '无 ISBN' }}</span></td>
                  <td v-if="cols.isVisible('class_no')">{{ row.class_no || '—' }}</td>
                  <td v-if="cols.isVisible('source')" class="col-hide-md"><span class="badge badge-neutral no-dot">{{ sourceLabel(row.source_tag) }}</span></td>
                  <td v-if="cols.isVisible('updated_at')" class="col-hide-md cell-date">{{ formatDate(row.updated_at) }}</td>
                  <td v-if="cols.isVisible('actions')">
                    <div class="row-actions">
                      <button class="text-link is-secondary" type="button" :disabled="previewBusy" @click="openPreview(row)">查看 MARC</button>
                      <button v-if="canWrite" class="text-link" type="button" :disabled="loadBusy === row.id" @click="loadToEditor(row)">
                        {{ loadBusy === row.id ? '载入中…' : '载入编目' }}
                      </button>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <div class="table-pager-bottom">
          <PagerBar
            :page="records.page"
            :page-size="records.pageSize"
            :total="records.total"
            noun="条资源记录"
            compact
            aria-label="表格底部分页"
            @update:page="setPage"
          />
        </div>
      </article>
    </div>

    <BaseModal :open="createOpen" title="新建资源库" size="sm" @close="createOpen = false">
      <div class="field">
        <label for="rl-name">资源库名称</label>
        <input id="rl-name" v-model="createForm.name" class="input" maxlength="128" placeholder="如 2026 秋季书商数据">
      </div>
      <div class="field field-gap">
        <label for="rl-origin">来源说明</label>
        <input id="rl-origin" v-model="createForm.origin" class="input" maxlength="256" placeholder="书商、批次或数据说明">
      </div>
      <p v-if="createError" class="field-note is-error field-note-gap" role="alert">{{ createError }}</p>
      <template #footer>
        <button class="btn btn-ghost" type="button" :disabled="createBusy" @click="createOpen = false">取消</button>
        <button class="btn btn-primary" type="button" :disabled="createBusy" @click="submitCreate">
          {{ createBusy ? '创建中…' : '创建资源库' }}
        </button>
      </template>
    </BaseModal>

    <BaseModal :open="importOpen" :title="`导入机读目录 · ${selectedLibrary?.name || ''}`" size="sm" @close="importOpen = false">
      <input ref="importInput" type="file" accept=".iso,.mrc,.marc" class="file-input-hidden" @change="pickImportFile">
      <div class="import-drop" tabindex="0" @click="pickFile" @keydown.enter.prevent="pickFile">
        <AppIcon name="upload" />
        <strong>{{ importFile?.name || '选择机读目录文件' }}</strong>
        <span>按 ISBN 更新，重复导入不会产生重复记录</span>
      </div>
      <div v-if="importResult" class="import-result">
        新增 {{ importResult.added }} 条，更新 {{ importResult.updated }} 条。
        <p v-if="importResult.parse_errors.length" class="field-note is-error">{{ importResult.parse_errors.length }} 条解析失败</p>
      </div>
      <p v-if="importError" class="field-note is-error field-note-gap" role="alert">{{ importError }}</p>
      <template #footer>
        <button class="btn btn-ghost" type="button" :disabled="importBusy" @click="importOpen = false">关闭</button>
        <button class="btn btn-primary" type="button" :disabled="importBusy || !importFile" @click="submitImport">
          {{ importBusy ? '导入中…' : '开始导入' }}
        </button>
      </template>
    </BaseModal>

    <BaseModal :open="Boolean(preview)" title="资源记录 MARC" :subtitle="`资源记录 #${preview?.id || ''}`" size="lg" @close="preview = null">
      <div v-if="preview" class="marc-list">
        <div v-for="(field, index) in preview.record.fields" :key="`${field.tag}-${index}`" class="marc-row">
          <span class="tag">{{ field.tag }}</span>
          <span class="ind">{{ field.data ? '    ' : `${field.i1 || ' '}${field.i2 || ' '}` }}</span>
          <span class="value">{{ fieldText(field) }}</span>
        </div>
      </div>
      <template #footer>
        <button class="btn btn-primary" type="button" @click="preview = null">关闭</button>
      </template>
    </BaseModal>

    <ConfirmDialog
      :open="deleteSelectedOpen"
      title="删除资源记录"
      :message="`确认删除选中的 ${selectedCount} 条资源记录？馆藏与图书库不受影响。此操作不可恢复。`"
      confirm-text="删除"
      danger
      :busy="actionBusy"
      @cancel="deleteSelectedOpen = false"
      @confirm="deleteRecords"
    />

    <ConfirmDialog
      :open="Boolean(deleteTarget)"
      title="删除资源库"
      :message="deleteTarget ? `确认删除资源库「${deleteTarget.name}」及其中 ${deleteTarget.record_count} 条记录？此操作不可恢复。` : ''"
      confirm-text="删除资源库"
      danger
      :busy="actionBusy"
      @cancel="deleteTarget = null"
      @confirm="submitDeleteLibrary"
    />

    <ConfirmDialog
      :open="Boolean(clearTarget)"
      title="清空资源库"
      :message="clearTarget ? `确认清空「${clearTarget.name}」中的 ${clearTarget.record_count} 条记录？资源库本身会保留，此操作不可恢复。` : ''"
      confirm-text="清空记录"
      danger
      :busy="actionBusy"
      @cancel="clearTarget = null"
      @confirm="submitClear"
    />
  </section>
</template>

<style scoped>
.resource-layout {
  display: grid;
  grid-template-columns: minmax(260px, 0.55fr) minmax(0, 1.45fr);
  gap: 16px;
  align-items: stretch;
}
.resource-libs {
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.resource-lib-list { flex: 1; min-height: 0; overflow-y: auto; padding: 6px 10px 10px; }
.resource-lib {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 11px;
  border-radius: 9px;
  text-align: left;
  color: var(--muted);
}
.resource-lib:hover { background: var(--surface-soft); }
.resource-lib.is-active { background: var(--primary-soft); color: var(--primary-deep); }
.resource-lib .metric-icon { width: 30px; height: 30px; }
.resource-lib-info { min-width: 0; flex: 1; }
.resource-lib-info strong { display: block; font-size: 12.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.resource-lib-info small { display: block; margin-top: 1px; font-size: 10px; color: var(--faint); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.resource-lib-count { flex: none; font-size: 11px; color: var(--faint); font-variant-numeric: tabular-nums; }
.resource-lib.is-active .resource-lib-count { color: var(--primary); font-weight: 600; }
.resource-summary {
  display: grid;
  gap: 6px;
  margin-top: auto;
  padding: 10px 22px;
  border-top: 1px solid var(--line);
}
.resource-summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--muted);
}
.resource-summary-row strong { color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }
.resource-lib-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 10px 12px;
  border-top: 1px solid var(--line);
}
.toolbar { gap: 8px; }
.toolbar .search-field { width: 210px; height: 36px; }
.toolbar .search-field .input { height: 36px; }
.toolbar .select { width: 108px; height: 36px; }
.toolbar > .input.is-compact { width: 110px; height: 36px; }
.toolbar .btn { height: 36px; }
.toolbar-count {
  display: inline-flex;
  align-items: center;
  height: 36px;
}
.filter-chip {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  padding: 4px 10px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface-soft);
  font-size: 12px;
  color: var(--muted);
}
.filter-chip-remove {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  padding: 2px 4px;
}
.filter-chip-remove:hover { color: var(--text); }
.skeleton-row td { padding: 14px 18px; }
.skeleton-card { height: 400px; margin: 16px; }
.field-gap { margin-top: 12px; }
.field-note-gap { margin-top: 10px; }
.file-input-hidden { display: none; }
.table-pager-bottom .table-foot {
  border-top: 1px solid var(--line);
  border-bottom: 0;
}
.text-link.is-secondary { color: var(--muted); }
.text-link.is-secondary:hover { color: var(--text); }
.export-menu { position: relative; }
.export-trigger { list-style: none; cursor: pointer; gap: 5px; }
.export-trigger::-webkit-details-marker { display: none; }
.export-menu[open] .export-trigger { border-color: var(--primary); color: var(--primary); }
.export-menu-pop {
  position: absolute;
  right: 0;
  top: calc(100% + 6px);
  z-index: 30;
  min-width: 128px;
  padding: 5px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 10px;
  box-shadow: var(--shadow-md);
}
.export-menu-pop button {
  display: block;
  width: 100%;
  padding: 7px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  font-size: 12.5px;
  color: var(--text);
  text-align: left;
  cursor: pointer;
}
.export-menu-pop button:hover:not(:disabled) { background: var(--surface-soft); color: var(--ink); }
.export-menu-pop button:disabled { color: var(--faint); cursor: default; }
@media (max-width: 1024px) {
  .resource-layout { grid-template-columns: 1fr; }
  .toolbar { gap: 8px; }
  .toolbar .search-field { flex: 1 1 200px; }
  .toolbar .select { width: auto; }
}
@media (max-width: 760px) {
  .toolbar > .input.is-compact { width: 100%; }
  .toolbar-count { display: none; }
}
</style>
