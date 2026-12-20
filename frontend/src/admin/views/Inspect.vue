<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import PagerBar from '../../components/PagerBar.vue'
import TableState from '../../components/TableState.vue'
import { download, errorMessage, get, post } from '../../lib/api'
import { can } from '../../lib/auth'
import { sourceLabel } from '../../lib/displayLabels'
import { formatNumber } from '../../lib/format'
import { toast, toastError } from '../../lib/toast'
import { libraryState, loadLibraries } from '../../stores/libraries'

interface SummaryItem {
  key: string
  label: string
  /** 一句话解释：这两项的术语不看解释猜不出方向 */
  hint: string
  count: number
}

interface Summary {
  library_id: number | null
  record_total: number
  record_with_issue: number
  items: SummaryItem[]
}

interface RecordRow {
  id: number
  library_id: number
  title: string | null
  isbn: string | null
  author: string | null
  class_no: string | null
  year: number | null
  source: string | null
}

interface GapItem {
  library_id: number
  prefix?: string
  class_no?: string
  width?: number
  from: number
  to: number
  count: number
  label: string
}

interface RecordList {
  total: number
  page: number
  page_size: number
  items: RecordRow[]
}

interface Group {
  /** 冲突值：同书异号是 ISBN，异书同号是索书号 */
  key: string
  count: number
  records: RecordRow[]
}

interface GroupList {
  total: number
  page: number
  page_size: number
  groups: Group[]
}

interface GapList {
  library_id: number | null
  segment_count: number
  missing_count: number
  truncated: boolean
  items: GapItem[]
}

const route = useRoute()
const router = useRouter()
const libraryId = computed(() => libraryState.currentId)
const summary = ref<Summary | null>(null)
const scan = ref(String(route.query.scan || 'no-barcode'))

const PAGE_SIZE_KEY = 'jianji.inspect.pageSize'
const PAGE_SIZES = [10, 20, 50, 100]

function rememberedPageSize(): number {
  try {
    const saved = Number(localStorage.getItem(PAGE_SIZE_KEY))
    return PAGE_SIZES.includes(saved) ? saved : 20
  } catch {
    return 20
  }
}

const records = reactive({ items: [] as RecordRow[], total: 0, page: 1, pageSize: rememberedPageSize(), loading: false, error: '' })
const gaps = reactive({ data: null as GapList | null, loading: false, error: '' })
const groups = reactive({ items: [] as Group[], total: 0, loading: false, error: '' })
const loading = ref(true)
const error = ref('')
/** 明细请求序号：连续切换检查项时，旧请求晚返回不能覆盖新项的列表（竞态守卫）。 */
let scanSeq = 0

function syncQuery() {
  void router.replace({ query: scan.value ? { scan: scan.value } : {} })
}

watch(scan, () => syncQuery())

// 浏览器前进/后退或外部深链带 ?scan= 时，把本地选中项同步到 URL 参数所指的项。
watch(() => route.query.scan, (value) => {
  const next = typeof value === 'string' && value ? value : 'no-barcode'
  if (next !== scan.value) {
    scan.value = next
    records.page = 1
    void loadScan()
  }
})

const GAP_KEYS = new Set(['barcode-gaps', 'book-no-gaps'])
/**
 * 这两项按「冲突键」分组展示。
 *
 * 平铺列表看不出问题：同书异号要对比同 ISBN 下**不同**的分类号，异书同号要对比
 * 同索书号下**不同**的书——列表里连索书号这一列都没有，只能看到一堆孤立条目。
 */
const GROUP_KEYS = new Set(['same-isbn-diff-class', 'same-callno-diff-book'])
const isGap = computed(() => GAP_KEYS.has(scan.value))
const isGrouped = computed(() => GROUP_KEYS.has(scan.value))
/** 分组时组头那个值叫什么 */
const groupKeyLabel = computed(() =>
  scan.value === 'same-isbn-diff-class' ? 'ISBN' : '索书号')
const activeItem = computed(() => summary.value?.items.find((item) => item.key === scan.value) || null)
const iconFor: Record<string, string> = {
  'no-barcode': 'barcode',
  'no-class': 'tag',
  'bad-class': 'alert',
  'same-isbn-diff-class': 'layers',
  'same-callno-diff-book': 'list',
  'barcode-gaps': 'barcode',
  'book-no-gaps': 'list',
  '905-drift': 'shield',
}

async function loadSummary() {
  summary.value = await get<Summary>('/inspect/summary', {
    library_id: libraryId.value || undefined,
  })
}

async function loadScan() {
  const seq = ++scanSeq
  const stale = () => seq !== scanSeq
  if (isGap.value) {
    gaps.loading = true
    gaps.error = ''
    try {
      const data = await get<GapList>(`/inspect/${scan.value}`, {
        library_id: libraryId.value || undefined,
        max_segments: 500,
      })
      if (stale()) return
      gaps.data = data
    } catch (e) {
      if (stale()) return
      gaps.data = null
      gaps.error = errorMessage(e)
    } finally {
      if (!stale()) gaps.loading = false
    }
    return
  }
  if (isGrouped.value) {
    groups.loading = true
    groups.error = ''
    try {
      const data = await get<GroupList>(`/inspect/${scan.value}`, {
        library_id: libraryId.value || undefined,
        page: records.page,
        page_size: records.pageSize,
        grouped: true,
      })
      if (stale()) return
      groups.items = data.groups
      groups.total = data.total
    } catch (e) {
      if (stale()) return
      groups.error = errorMessage(e)
      groups.items = []
      groups.total = 0
    } finally {
      if (!stale()) groups.loading = false
    }
    return
  }
  records.loading = true
  records.error = ''
  try {
    const data = await get<RecordList>(`/inspect/${scan.value}`, {
      library_id: libraryId.value || undefined,
      page: records.page,
      page_size: records.pageSize,
    })
    if (stale()) return
    records.items = data.items
    records.total = data.total
  } catch (e) {
    if (stale()) return
    records.error = errorMessage(e)
    records.items = []
    records.total = 0
  } finally {
    if (!stale()) records.loading = false
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await loadSummary()
    await loadScan()
  } catch (e) {
    error.value = errorMessage(e)
  } finally {
    loading.value = false
  }
}

function chooseScan(key: string) {
  if (key === scan.value) return
  scan.value = key
  records.page = 1
  void loadScan()
}

// —— 维护工具：书次号计数器重算 ——
// 计数器是独立表，直接改库/历史遗留会让它低于馆藏真实最大号，之后自动取号撞号。
// 后端按馆藏扫描、只升不降（POST /api/cataloging/callno-resync，records write 档）；
// 这里只负责触发与播报结果，扫描项照常刷新（重算不改变馆藏本身，但保险起见）。
const resyncing = ref(false)
/** 重算前的二次确认：计数器只升不降，属于维护动作，不能点到就执行。 */
const resyncConfirm = ref(false)
const canResync = computed(() => can('records', 'write'))

async function resyncCallno() {
  if (resyncing.value) return
  resyncing.value = true
  try {
    const d = await post<{ keys: number; raised: { key: string; from: number; to: number }[];
      already_ok: number }>('/cataloging/callno-resync', {
      // 按当前图书库隔离；后端暂为全库扫描时该参数被忽略，见跨组需求。
      library_id: libraryId.value || undefined,
    })
    if (!d.raised.length) {
      toast(`书次号计数器全部正常（核对 ${d.keys} 个键），无需修正`)
    } else {
      toast(`已抬升 ${d.raised.length} 个计数器：` +
        d.raised.slice(0, 3).map((r) => `${r.key} ${r.from}→${r.to}`).join('、') +
        (d.raised.length > 3 ? ` 等 ${d.raised.length} 个` : ''))
      void loadSummary()
    }
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    resyncing.value = false
    resyncConfirm.value = false
  }
}

function setPage(page: number) {
  records.page = page
  void loadScan()
}

function onPageSizeChange(size: number) {
  records.pageSize = size
  try { localStorage.setItem(PAGE_SIZE_KEY, String(size)) } catch { /* 隐私模式：仅本次会话生效 */ }
  records.page = 1
  void loadScan()
}

async function exportCurrent() {
  try {
    await download('/inspect/export', {
      scan: scan.value,
      library_id: libraryId.value || undefined,
    }, `数据体检-${activeItem.value?.label || scan.value}.xlsx`)
  } catch (e) {
    toastError(errorMessage(e))
  }
}

watch(libraryId, () => {
  records.page = 1
  void load()
})

onMounted(async () => {
  await loadLibraries()
  await load()
})
</script>

<template>
  <section class="view">
    <div v-if="loading" class="card" aria-busy="true">
      <div class="skeleton" style="height: 100px; margin: 16px" />
      <div class="skeleton" style="height: 300px; margin: 16px" />
    </div>

    <div v-else-if="error" class="card dash-error">
      <span class="error-icon"><AppIcon name="alert" /></span>
      <strong>无法读取体检结果</strong>
      <p>{{ error }}</p>
      <button class="btn btn-primary btn-sm" type="button" @click="load">重新加载</button>
    </div>

    <template v-else-if="summary">
      <div class="page-tools">
        <span class="page-tools-note">
          <AppIcon name="shield" />
          已扫描 {{ formatNumber(summary.record_total) }} 种书目，{{ formatNumber(summary.record_with_issue) }} 种存在质量问题。
        </span>
        <span class="spacer" />
        <button
          v-if="canResync"
          class="btn btn-sm"
          type="button"
          :disabled="resyncing"
          title="按馆藏索书号重算书次号计数器（只升不降）。计数器低于实际最大号时使用。"
          @click="resyncConfirm = true"
        >
          <AppIcon name="rotate" />
          {{ resyncing ? '重算中…' : '重算书次号计数器' }}
        </button>
        <span class="page-tools-note">断号项以缺口段计数，其他项以书目条数计数</span>
      </div>

      <div class="scan-grid">
        <button
          v-for="item in summary.items"
          :key="item.key"
          class="scan-card"
          :class="{ 'is-active': scan === item.key, 'has-issue': item.count > 0 }"
          type="button"
          @click="chooseScan(item.key)"
        >
          <span class="metric-icon" :class="{ amber: item.count > 0 }"><AppIcon :name="iconFor[item.key] || 'alert'" /></span>
          <span class="scan-card-main">
            <span class="scan-card-label">{{ item.label }}</span>
            <span class="scan-card-hint">{{ item.hint }}</span>
            <span class="scan-card-value">{{ formatNumber(item.count) }}</span>
          </span>
          <span class="scan-card-mark">{{ scan === item.key ? '查看中' : '查看' }}<AppIcon name="chevron-right" /></span>
        </button>
      </div>

      <article class="data-card">
        <div class="card-head">
          <div>
            <div class="card-title">{{ activeItem?.label || '体检明细' }}</div>
            <div class="card-sub">
              <template v-if="isGap && gaps.data">
                共 {{ formatNumber(gaps.data.segment_count) }} 段，缺号 {{ formatNumber(gaps.data.missing_count) }} 个
                <span v-if="gaps.data.truncated"> · 仅显示前 500 段</span>
              </template>
              <template v-else-if="isGrouped">
                共 {{ formatNumber(groups.total) }} 组，涉及 {{ formatNumber(activeItem?.count || 0) }} 条书目
                · 每组就是同一个{{ groupKeyLabel }}下的冲突
              </template>
              <template v-else-if="!isGap">共 {{ formatNumber(records.total) }} 条书目 · 点击题名进入编目修改</template>
            </div>
          </div>
          <button class="btn btn-outline btn-sm" type="button" @click="exportCurrent">
            <AppIcon name="download" />导出当前项
          </button>
        </div>

        <!-- 分组分页条不能塞进 .card-sub 副标题里：那是行内文字容器，分页条的按钮与
             页码会被压扁/换行错乱，放到卡片头部下方独立成行。 -->
        <PagerBar
          v-if="isGrouped"
          :page="records.page"
          :page-size="records.pageSize"
          :total="groups.total"
          noun="组"
          aria-label="冲突分组分页"
          @update:page="setPage"
        />

        <template v-if="isGap">
          <div v-if="gaps.loading" class="table-state"><span class="spinner" />正在计算断号…</div>
          <div v-else-if="gaps.error" class="table-state" role="alert">{{ gaps.error }}</div>
          <div v-else-if="!gaps.data?.items.length" class="empty-state">
            <AppIcon name="check-circle" />
            <strong>没有发现断号</strong>
            <p>该序列在当前图书库内连续完整。</p>
          </div>
          <div v-else class="gap-list">
            <div v-for="(item, index) in gaps.data.items" :key="`${item.label}-${index}`" class="gap-row">
              <span class="gap-index">{{ index + 1 }}</span>
              <div class="gap-main">
                <strong>{{ item.label }}</strong>
                <span>{{ item.prefix !== undefined ? `条码前缀 ${item.prefix || '（无前缀）'} · ${item.width} 位` : `分类号 ${item.class_no}` }}</span>
              </div>
              <span class="gap-count">{{ formatNumber(item.count) }}<small>个缺号</small></span>
            </div>
          </div>
        </template>

        <template v-else-if="isGrouped">
          <div v-if="groups.loading" class="table-state"><span class="spinner" />正在读取…</div>
          <div v-else-if="groups.error" class="table-state" role="alert">{{ groups.error }}</div>
          <div v-else-if="!groups.items.length" class="empty-state">
            <AppIcon name="check-circle" />
            <strong>没有发现冲突</strong>
            <p>同一{{ groupKeyLabel }}下没有互相矛盾的书目。</p>
          </div>
          <div v-else class="group-list">
            <div v-for="group in groups.items" :key="group.key" class="group-card">
              <div class="group-head">
                <span class="group-key-label">{{ groupKeyLabel }}</span>
                <strong class="group-key">{{ group.key }}</strong>
                <span class="group-count">{{ group.count }} 条</span>
              </div>
              <div v-for="row in group.records" :key="row.id" class="group-row">
                <div class="group-title-wrap">
                  <RouterLink class="group-title" :to="`/admin/records/${row.id}/edit`">
                    {{ row.title || '未知题名' }}
                  </RouterLink>
                  <div class="cell-sub">记录 #{{ row.id }}<template v-if="row.year"> · {{ row.year }}</template></div>
                </div>
                <span class="group-meta">
                  <span class="code-chip">{{ row.isbn || '无 ISBN' }}</span>
                  <span class="group-class">分类号 {{ row.class_no || '—' }}</span>
                  <span class="group-author">{{ row.author || '—' }}</span>
                  <span class="badge badge-neutral no-dot">{{ sourceLabel(row.source) }}</span>
                </span>
                <RouterLink class="text-link" :to="`/admin/records/${row.id}/edit`">编目定位</RouterLink>
              </div>
            </div>
          </div>
        </template>

        <template v-else>
          <PagerBar
            :page="records.page"
            :page-size="records.pageSize"
            :total="records.total"
            noun="条书目"
            :page-sizes="PAGE_SIZES"
            aria-label="体检明细分页（上方）"
            @update:page="setPage"
            @update:page-size="onPageSizeChange"
          />
          <div class="table-wrap">
            <table class="table">
              <thead>
                <tr><th scope="col">书目</th><th scope="col" class="col-hide-md">ISBN</th><th scope="col">责任者</th><th scope="col">分类号</th><th scope="col" class="col-hide-md">来源</th><th scope="col">操作</th></tr>
              </thead>
              <tbody>
                <template v-if="records.loading && !records.items.length && !records.error">
                  <tr v-for="row in 6" :key="`skeleton-${row}`">
                    <td :colspan="6" class="table-state">
                      <div class="skeleton-row-cells" aria-hidden="true">
                        <span v-for="cell in 6" :key="cell" class="skeleton-line" />
                      </div>
                    </td>
                  </tr>
                </template>
                <TableState
                  v-else-if="records.error || !records.items.length"
                  :colspan="6"
                  :list="{ loading: records.loading, error: records.error, items: records.items }"
                  empty="该项没有需要处理的记录"
                  empty-hint="当前图书库在该检查项上未发现问题"
                  :retry="loadScan"
                >
                  <template #empty-action>
                    <button class="btn btn-outline btn-sm" type="button" @click="loadScan">刷新</button>
                  </template>
                </TableState>
                <template v-else>
                  <tr v-for="row in records.items" :key="row.id">
                    <td>
                      <RouterLink class="cell-main" :to="`/admin/records/${row.id}/edit`">{{ row.title || '未知题名' }}</RouterLink>
                      <div class="cell-sub">记录 #{{ row.id }}<template v-if="row.year"> · {{ row.year }}</template></div>
                    </td>
                    <td class="col-hide-md"><span class="code-chip">{{ row.isbn || '无 ISBN' }}</span></td>
                    <td>{{ row.author || '—' }}</td>
                    <td>{{ row.class_no || '—' }}</td>
                    <td class="col-hide-md"><span class="badge badge-neutral no-dot">{{ sourceLabel(row.source) }}</span></td>
                    <td><RouterLink class="text-link" :to="`/admin/records/${row.id}/edit`">编目定位</RouterLink></td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
          <PagerBar
            compact
            :page="records.page"
            :page-size="records.pageSize"
            :total="records.total"
            noun="条书目"
            aria-label="体检明细分页（下方）"
            @update:page="setPage"
            @update:page-size="onPageSizeChange"
          />
        </template>
      </article>
    </template>

    <ConfirmDialog
      :open="resyncConfirm"
      title="重算书次号计数器"
      message="将按当前图书库馆藏索书号重算书次号计数器（只升不降）。计数器低于馆藏最大号时使用，是否继续？"
      confirm-text="开始重算"
      :busy="resyncing"
      @confirm="resyncCallno"
      @cancel="resyncConfirm = false"
    />
  </section>
</template>

<style scoped>
.scan-card-hint {
  font-size: var(--font-size-xs);
  line-height: 1.4;
  color: var(--text-tertiary);
}
.group-list { display: flex; flex-direction: column; gap: 10px; padding: 4px 18px 14px; }
.group-card { border: 1px solid var(--line); border-radius: var(--radius-sm); overflow: hidden; }
.group-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 8px 12px;
  background: var(--surface-soft);
  border-bottom: 1px solid var(--line);
}
.group-key-label { font-size: var(--font-size-xs); color: var(--text-tertiary); }
.group-key { font-size: 13px; font-weight: 600; color: var(--text); }
.group-count { margin-left: auto; font-size: 12px; color: var(--text-secondary); }
.group-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  border-top: 1px solid var(--line-lighter, #f0f2ee);
}
.group-row:first-of-type { border-top: 0; }
.group-title-wrap { flex: 1 1 auto; min-width: 0; }
.group-title { display: block; font-size: 13px; font-weight: 500; color: var(--text); }
.group-title:hover { color: var(--primary); }
.cell-sub { margin-top: 2px; font-size: var(--font-size-xs); color: var(--text-tertiary); }
.group-meta {
  display: flex; align-items: center; gap: 10px; flex: 0 0 auto;
  font-size: 12px; color: var(--text-secondary);
}
.group-class { font-variant-numeric: tabular-nums; }
.group-author { max-width: 140px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
</style>
