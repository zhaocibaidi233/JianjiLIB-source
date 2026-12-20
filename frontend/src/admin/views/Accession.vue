<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import PagerBar from '../../components/PagerBar.vue'
import TableState from '../../components/TableState.vue'
import { download, errorMessage, get } from '../../lib/api'
import { formatDate, formatMoneyIn, formatNumber } from '../../lib/format'
import { toastError } from '../../lib/toast'
import { libraryState, loadLibraries } from '../../stores/libraries'

interface BatchRow {
  batch_no: string
  titles: number
  copies: number
  amount: number
  first_at: string | null
  last_at: string | null
}
interface AccessionSummary {
  library: { id: number; name: string }
  summary: { batches: number; titles: number; copies: number; amount: number }
  batches: BatchRow[]
}
interface AccessionItem {
  id: number
  accession_no: string | null
  barcode: string | null
  record_id: number
  title: string
  call_no: string | null
  price: number | null
  acquired_at: string | null
  source: string | null
  location: string | null
  status: string
}
interface AccessionItems {
  library: { id: number; name: string }
  total: number
  items: AccessionItem[]
}

type Tab = 'summary' | 'items'

const route = useRoute()
const router = useRouter()
const libraryId = computed(() => libraryState.currentId)
const today = new Date()
const DEFAULT_FROM = `${today.getFullYear()}-01-01`
const DEFAULT_TO = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
// 本页有两种挂载位置：独立路由 /admin/accession，以及嵌在「全局设置」的登录账分区里。
// 嵌入设置页时不能把筛选条件写进宿主 URL，否则会污染设置页地址（同 Logs.vue 的约定）。
const embedded = computed(() => route.path.startsWith('/admin/settings'))
// 筛选条件：独立页初始值来自路由 query，刷新 / 返回后保持；嵌入态用默认日期。
const filters = reactive({
  dateFrom: String((embedded.value ? '' : route.query.dateFrom) || DEFAULT_FROM),
  dateTo: String((embedded.value ? '' : route.query.dateTo) || DEFAULT_TO),
})
const tab = ref<Tab>('summary')
const summary = ref<AccessionSummary | null>(null)
const summaryLoading = ref(true)
const items = ref<AccessionItems | null>(null)
const itemsLoading = ref(false)
const itemsError = ref('')
/** 「未分批」筛选哨兵：后端需把该值解释为 batch_no IS NULL（跨组需求见报告） */
const NONE_BATCH = '__none__'

const batchNo = ref(embedded.value ? '' : String(route.query.batchNo || ''))
const page = ref(1)
const error = ref('')
const exportBusy = ref(false)

const PAGE_SIZE_KEY = 'jianji.accession.pageSize'
const PAGE_SIZES = [10, 20, 50, 100]

function rememberedPageSize(): number {
  try {
    const saved = Number(localStorage.getItem(PAGE_SIZE_KEY))
    return PAGE_SIZES.includes(saved) ? saved : 50
  } catch {
    return 50
  }
}

const pageSize = ref(rememberedPageSize())

const hasFilter = computed(() => Boolean(
  batchNo.value || filters.dateFrom !== DEFAULT_FROM || filters.dateTo !== DEFAULT_TO,
))

const batchLabel = computed(() =>
  batchNo.value === NONE_BATCH ? '未分批' : batchNo.value,
)

/** 日期区间校验：起始日晚于结束日时不发请求，避免后端返回空结果被误读为「无入藏」 */
const rangeInvalid = computed(() => Boolean(
  filters.dateFrom && filters.dateTo && filters.dateFrom > filters.dateTo,
))

function sanitizedQuery(): Record<string, string> {
  const query: Record<string, string> = {}
  if (filters.dateFrom && filters.dateFrom !== DEFAULT_FROM) query.dateFrom = filters.dateFrom
  if (filters.dateTo && filters.dateTo !== DEFAULT_TO) query.dateTo = filters.dateTo
  if (batchNo.value) query.batchNo = batchNo.value
  return query
}

function syncQuery() {
  if (embedded.value) return
  void router.replace({ query: sanitizedQuery() })
}

function clearFilters() {
  filters.dateFrom = DEFAULT_FROM
  filters.dateTo = DEFAULT_TO
  batchNo.value = ''
  page.value = 1
  void search()
}

function onPageSizeChange(size: number) {
  pageSize.value = size
  try { localStorage.setItem(PAGE_SIZE_KEY, String(size)) } catch { /* 隐私模式：仅本次会话生效 */ }
  page.value = 1
  void loadItems()
}

watch([filters, batchNo], () => syncQuery())

const currency = computed(() => 'CNY')
const money = (value: number) => formatMoneyIn(currency.value, value)
const statusLabel = (status: string) => {
  const map: Record<string, string> = {
    AVAILABLE: '在架', SUSPENDED: '停流通', WITHDRAWN: '已注销', LOST: '已遗失',
  }
  return map[status] || '未知状态'
}
const statusTone = (status: string) => {
  if (status === 'AVAILABLE') return 'ok'
  if (status === 'LOST') return 'danger'
  if (status === 'SUSPENDED') return 'warn'
  return 'muted'
}

function baseParams() {
  return {
    library_id: libraryId.value || undefined,
    date_from: filters.dateFrom || undefined,
    date_to: filters.dateTo || undefined,
  }
}

async function loadSummary() {
  if (rangeInvalid.value) {
    error.value = '开始日期不能晚于结束日期'
    summaryLoading.value = false
    return
  }
  summaryLoading.value = true
  error.value = ''
  try {
    summary.value = await get<AccessionSummary>('/accession/summary', baseParams())
  } catch (e) {
    error.value = errorMessage(e)
    summary.value = null
  } finally {
    summaryLoading.value = false
  }
}

async function loadItems() {
  if (rangeInvalid.value) {
    itemsError.value = '开始日期不能晚于结束日期'
    toastError(itemsError.value)
    itemsLoading.value = false
    return
  }
  itemsLoading.value = true
  itemsError.value = ''
  try {
    items.value = await get<AccessionItems>('/accession/items', {
      ...baseParams(),
      batch_no: batchNo.value || undefined,
      limit: pageSize.value,
      offset: (page.value - 1) * pageSize.value,
    })
  } catch (e) {
    itemsError.value = errorMessage(e)
    toastError(itemsError.value)
    items.value = null
  } finally {
    itemsLoading.value = false
  }
}

async function search() {
  page.value = 1
  batchNo.value = ''
  await loadSummary()
  if (tab.value === 'items') await loadItems()
}

async function openBatch(row: BatchRow) {
  batchNo.value = row.batch_no === '未分批' ? NONE_BATCH : row.batch_no
  page.value = 1
  tab.value = 'items'
  await loadItems()
}

async function switchTab(next: Tab) {
  tab.value = next
  if (next === 'items' && !items.value) await loadItems()
}

function onPage(next: number) {
  page.value = next
  void loadItems()
}

async function exportLedger() {
  if (exportBusy.value) return
  exportBusy.value = true
  try {
    await download('/accession/export', {
      ...baseParams(),
      batch_no: batchNo.value || undefined,
    }, '登录账.xlsx')
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    exportBusy.value = false
  }
}

watch(libraryId, async () => {
  page.value = 1
  batchNo.value = ''
  items.value = null
  await loadSummary()
  if (tab.value === 'items') await loadItems()
})

onMounted(async () => {
  await loadLibraries()
  await loadSummary()
})
</script>

<template>
  <section class="view">
    <div class="metric-grid">
      <div class="metric-card">
        <span class="metric-icon"><AppIcon name="receipt" /></span>
        <div class="metric-body">
          <div class="metric-label">入藏批次</div>
          <div class="metric-value">{{ formatNumber(summary?.summary.batches) }}<small>批</small></div>
          <div class="metric-meta">总括登录按批次汇总</div>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon blue"><AppIcon name="books" /></span>
        <div class="metric-body">
          <div class="metric-label">入藏种数</div>
          <div class="metric-value">{{ formatNumber(summary?.summary.titles) }}<small>种</small></div>
          <div class="metric-meta">按书目去重</div>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon amber"><AppIcon name="archive" /></span>
        <div class="metric-body">
          <div class="metric-label">入藏册数</div>
          <div class="metric-value">{{ formatNumber(summary?.summary.copies) }}<small>册</small></div>
          <div class="metric-meta">含已注销 / 遗失 / 停流通</div>
        </div>
      </div>
      <div class="metric-card">
        <span class="metric-icon neutral"><AppIcon name="chart" /></span>
        <div class="metric-body">
          <div class="metric-label">入藏金额</div>
          <div class="metric-value">{{ money(summary?.summary.amount || 0) }}</div>
          <div class="metric-meta">按册单价合计</div>
        </div>
      </div>
    </div>

    <article class="data-card">
      <div class="toolbar">
        <span class="date-field">
          <input v-model="filters.dateFrom" type="date" class="input is-compact" aria-label="入藏开始日期">
        </span>
        <span class="faint">至</span>
        <span class="date-field">
          <input v-model="filters.dateTo" type="date" class="input is-compact" aria-label="入藏结束日期">
        </span>
        <button class="btn btn-primary btn-sm" type="button" :disabled="summaryLoading" @click="search">
          {{ summaryLoading ? '查询中…' : '查询' }}
        </button>
        <button
          v-if="hasFilter"
          class="btn btn-ghost btn-sm"
          type="button"
          :disabled="summaryLoading"
          @click="clearFilters"
        >
          <AppIcon name="x" />清除筛选
        </button>
        <span class="toolbar-spacer" />
        <button class="btn btn-outline btn-sm" type="button" :disabled="exportBusy" @click="exportLedger">
          <AppIcon name="download" />{{ exportBusy ? '导出中…' : '导出登录账' }}
        </button>
      </div>

      <div class="tabs card-tabs" role="tablist">
        <button class="tab" type="button" :class="{ 'is-active': tab === 'summary' }" @click="switchTab('summary')">
          总括登录 <span class="count">{{ summary?.batches.length || 0 }}</span>
        </button>
        <button class="tab" type="button" :class="{ 'is-active': tab === 'items' }" @click="switchTab('items')">
          个别登录 <span v-if="items" class="count">{{ formatNumber(items.total) }}</span>
        </button>
      </div>

      <div v-if="error" class="dash-banner" style="margin: 14px 18px" role="alert">
        <AppIcon name="alert" />
        <span>{{ error }}</span>
        <button type="button" @click="loadSummary">重试</button>
      </div>

      <div v-if="tab === 'summary'" class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th scope="col">批次号</th>
              <th scope="col" class="num">种数</th>
              <th scope="col" class="num">册数</th>
              <th scope="col" class="num">金额</th>
              <th scope="col">首次入藏</th>
              <th scope="col">最后入藏</th>
            </tr>
          </thead>
          <tbody>
            <template v-if="summaryLoading && !summary?.batches.length && !error">
              <tr v-for="row in 6" :key="`skeleton-${row}`">
                <td :colspan="6" class="table-state">
                  <div class="skeleton-row-cells" aria-hidden="true">
                    <span v-for="cell in 6" :key="cell" class="skeleton-line" />
                  </div>
                </td>
              </tr>
            </template>
            <TableState
              v-else-if="error || !summary?.batches.length"
              :colspan="6"
              :list="{ loading: summaryLoading, error: error, items: summary?.batches || [] }"
              :empty-kind="hasFilter ? 'filter' : 'data'"
              empty="当前条件下没有入藏记录"
              :empty-hint="hasFilter ? '可调整日期范围或批次条件后重试' : '可在书目编目完成录入后再查看登录账'"
              :retry="loadSummary"
            >
              <template #empty-action>
                <button v-if="hasFilter" class="btn btn-outline btn-sm" type="button" @click="clearFilters">清除筛选</button>
                <button class="btn btn-outline btn-sm" type="button" @click="loadSummary">刷新</button>
              </template>
            </TableState>
            <template v-else>
              <tr v-for="row in summary.batches" :key="row.batch_no" class="row-clickable" @click="openBatch(row)">
                <td><span class="cell-main">{{ row.batch_no }}</span></td>
                <td class="num">{{ formatNumber(row.titles) }}</td>
                <td class="num">{{ formatNumber(row.copies) }}</td>
                <td class="num">{{ money(row.amount) }}</td>
                <td class="cell-date">{{ formatDate(row.first_at) || '—' }}</td>
                <td class="cell-date">{{ formatDate(row.last_at) || '—' }}</td>
              </tr>
            </template>
          </tbody>
          <tfoot v-if="summary?.batches.length">
            <tr>
              <td>合计</td>
              <td class="num">{{ formatNumber(summary.summary.titles) }}</td>
              <td class="num">{{ formatNumber(summary.summary.copies) }}</td>
              <td class="num">{{ money(summary.summary.amount) }}</td>
              <td colspan="2" />
            </tr>
          </tfoot>
        </table>
      </div>

      <template v-else>
        <div class="toolbar">
          <span class="toolbar-count">
            {{ batchNo ? `批次 ${batchLabel}` : '全部批次' }} · 共
            <strong>{{ formatNumber(items?.total) }}</strong> 册
          </span>
          <span class="toolbar-spacer" />
          <button v-if="batchNo" class="btn btn-ghost btn-sm" type="button" @click="batchNo = ''; page = 1; loadItems()">
            清除批次筛选
          </button>
        </div>
        <PagerBar
          v-if="items?.total"
          :page="page"
          :page-size="pageSize"
          :total="items.total"
          noun="册"
          :page-sizes="PAGE_SIZES"
          aria-label="个别登录分页（上方）"
          @update:page="onPage"
          @update:page-size="onPageSizeChange"
        />
        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th scope="col">登录号</th>
                <th scope="col">书目</th>
                <th scope="col">索书号</th>
                <th scope="col" class="num">价格</th>
                <th scope="col">入藏日期</th>
                <th scope="col">来源 / 馆藏地</th>
                <th scope="col">状态</th>
              </tr>
            </thead>
            <tbody>
              <template v-if="itemsLoading && !items?.items.length && !itemsError">
                <tr v-for="row in 6" :key="`skeleton-${row}`">
                  <td :colspan="7" class="table-state">
                    <div class="skeleton-row-cells" aria-hidden="true">
                      <span v-for="cell in 7" :key="cell" class="skeleton-line" />
                    </div>
                  </td>
                </tr>
              </template>
              <TableState
                v-else-if="itemsError || !items?.items.length"
                :colspan="7"
                :list="{ loading: itemsLoading, error: itemsError, items: items?.items || [] }"
                :empty-kind="hasFilter ? 'filter' : 'data'"
                empty="当前条件下没有个别登录记录"
                :empty-hint="hasFilter ? '可调整批次或日期范围后重试' : '当前范围还没有入藏明细'"
                :retry="loadItems"
              >
                <template #empty-action>
                  <button v-if="hasFilter" class="btn btn-outline btn-sm" type="button" @click="clearFilters">清除筛选</button>
                  <button class="btn btn-outline btn-sm" type="button" @click="loadItems">刷新</button>
                </template>
              </TableState>
              <template v-else>
                <tr v-for="row in items.items" :key="row.id">
                  <td class="num">{{ row.accession_no || row.barcode || '—' }}</td>
                  <td>
                    <RouterLink class="cell-main" :to="`/admin/records/${row.record_id}`">{{ row.title || '未知题名' }}</RouterLink>
                    <div class="cell-sub">{{ row.barcode || '—' }}</div>
                  </td>
                  <td class="cell-date">{{ row.call_no || '—' }}</td>
                  <td class="num">{{ row.price == null ? '—' : money(row.price) }}</td>
                  <td class="cell-date">{{ formatDate(row.acquired_at) || '—' }}</td>
                  <td>
                    <div class="cell-main" style="font-size: var(--font-size-sm)">{{ row.source || '—' }}</div>
                    <div class="cell-sub">{{ row.location || '—' }}</div>
                  </td>
                  <td>
                    <span class="status-text" :class="statusTone(row.status)">
                      <span class="dot" />{{ statusLabel(row.status) }}
                    </span>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <PagerBar
          v-if="items?.total"
          compact
          :page="page"
          :page-size="pageSize"
          :total="items.total"
          noun="册"
          aria-label="个别登录分页（下方）"
          @update:page="onPage"
          @update:page-size="onPageSizeChange"
        />
      </template>

      <p class="field-note" style="margin: 12px 18px 16px">
        登录账是资产台账：包含已注销、遗失与停流通的册；905 只含可流通册，两者口径不同。
      </p>
    </article>
  </section>
</template>

<style scoped>
.date-field { display: inline-flex; flex: none; width: 128px; }
.date-field .input { width: 100%; height: 38px; font-size: var(--font-size-sm); }
.row-clickable { cursor: pointer; }
.row-clickable:hover { background: var(--surface-soft); }
.table th.num, .table td.num { text-align: right; }
</style>
