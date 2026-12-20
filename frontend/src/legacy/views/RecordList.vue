<template>
  <el-card shadow="never" class="legacy-page legacy-list-page">
    <PageHeader icon="books" title="图书库"
      desc="编目成品库，按图书库管理。" />
    <!-- ① 图书库上下文 + 全局动作：本库选择靠左，「新建 / 导入导出」这类
         与勾选无关的动作靠右提上来，和下面「勾选才有意义」的批量动作分开。 -->
    <div class="rl-bar page-tools">
      <span class="rl-label">当前图书库</span>
      <select v-model="currentLibId" class="select rl-lib" aria-label="当前图书库" @change="onLibChange">
        <option v-for="l in libs" :key="l.id"
          :label="`${l.name}（${l.record_count}）`" :value="l.id" />
      </select>
      <button class="btn btn-outline btn-sm" type="button" @click="libDlg = true">管理图书库</button>
      <span class="spacer" />
      <button class="btn btn-outline btn-sm" type="button" @click="$router.push('/admin/io')">导入 / 导出</button>
      <button class="btn btn-primary btn-sm" type="button" @click="$router.push('/admin/records/new')">新建记录</button>
    </div>

    <div class="rl-query">
      <div class="rl-filters">
        <div class="input-icon search-field rl-grow">
          <input v-model="f.q" class="input" placeholder="综合检索（题名 / 拼音首字母 / 条码）"
            aria-label="综合检索（题名 / 拼音首字母 / 条码）" title="支持直接扫条码定位记录"
            @keydown.enter.prevent="search" />
          <AppIcon name="search" />
        </div>
        <input v-model="f.isbn" class="input rl-w-isbn" placeholder="ISBN" aria-label="ISBN"
          @keydown.enter.prevent="search" />
        <input v-model="f.title" class="input rl-w-title" placeholder="题名" aria-label="题名"
          @keydown.enter.prevent="search" />
        <input v-model="f.author" class="input rl-w-author" placeholder="责任者" aria-label="责任者"
          @keydown.enter.prevent="search" />
        <div class="rl-filter-actions">
          <button class="btn btn-primary btn-sm" type="button" @click="search">检索</button>
          <button class="btn btn-outline btn-sm" type="button" @click="resetFilters">重置</button>
        </div>
      </div>
      <div class="rl-filters">
        <select v-model="f.source" class="select rl-w-src" aria-label="来源" @change="search">
          <option value="">全部来源</option>
          <option v-for="s in facets.sources" :key="s" :label="sourceLabel(s)" :value="s" />
        </select>
        <select v-model="f.created_by" class="select rl-w-op" aria-label="编目员" @change="search">
          <option value="">全部编目员</option>
          <option v-for="o in facets.operators" :key="o" :label="o" :value="o" />
        </select>
        <input v-model="f.class_no" class="input rl-w-class" placeholder="分类号前缀，如 I247"
          aria-label="分类号前缀，如 I247" @keydown.enter.prevent="search" />
        <input class="input rl-w-date" type="date" :value="dateRange?.[0] ?? ''"
          aria-label="录入起始日期" @change="onDateFrom" />
        <input class="input rl-w-date" type="date" :value="dateRange?.[1] ?? ''"
          aria-label="录入结束日期" @change="onDateTo" />
        <label class="rl-check">
          <input type="checkbox" v-model="noBarcode"
            title="一条馆藏条码都没有的记录（多为历史遗留数据，或导入时未生成馆藏）" @change="search" />
          只看无条码
        </label>
        <label class="rl-check">
          <input type="checkbox" v-model="activeOnly"
            title="默认仍可查到已全部注销的书；勾选后只看还有在架册的记录" @change="search" />
          只看在架
        </label>
      </div>
    </div>

    <!-- ③ 批量操作：未选择时只保留状态与全选入口，选中后显示具体动作 -->
    <div class="bulk-bar rl-actions">
      <span class="rl-count" :class="{ 'is-active': hasBatchSelection }">
        <template v-if="allFilterMode">已选全部 <strong>{{ total }}</strong> 条</template>
        <template v-else-if="sel.length">已勾选 <strong>{{ sel.length }}</strong> 条</template>
        <template v-else>当前条件共 <strong>{{ total }}</strong> 条</template>
      </span>
      <span v-if="allFilterMode" class="batch-tag">跨页</span>
      <button v-if="canWrite && allFilterMode" class="btn btn-ghost btn-sm" type="button" @click="clearBatchSelection">取消全选</button>
      <button v-else-if="canWrite && sel.length" class="btn btn-ghost btn-sm" type="button" @click="clearBatchSelection">清除选择</button>
      <button v-else-if="canWrite && total" class="btn btn-ghost btn-sm" type="button" @click="selectAllFiltered">
        全选筛选结果（{{ total }}）
      </button>
      <span class="spacer" />
      <ColumnPicker :columns="cols.columns" :hidden="cols.hidden" :shown="cols.shown"
        :visible-count="cols.visibleCount"
        @toggle="cols.toggle" @show-all="cols.showAll" @reset="cols.reset" />
      <template v-if="hasBatchSelection && canWrite">
        <button class="btn btn-outline btn-sm" type="button" :disabled="!sel.length"
          :title="allFilterMode ? '跨页全选没有具体册，无法打印书标；请逐页勾选' : ''"
          @click="printLabels">打印书标</button>
        <button class="btn btn-outline btn-sm" type="button" @click="openTransfer">转库</button>
        <button class="btn btn-danger btn-sm" type="button" @click="batchDelete">
          批量删除{{ deleteCount ? `（${deleteCount}）` : '' }}
        </button>
      </template>
    </div>

    <div v-if="allFilterMode" class="state-block rl-alert" role="alert">
      <span class="state-title"><AppIcon name="alert" :size="16" />已选筛选结果全部 {{ total }} 条（跨页）</span>
      <span class="state-hint">转库、删除将作用于筛选结果全部 {{ total }} 条，而非当前页。</span>
    </div>

    <!-- 列表级错误由共享 TableState 统一渲染（含重试入口），这里不再另起一份 alert，避免报错渲染两遍。 -->

    <!-- 上方分页：条数统计 + 每页档位选择 -->
    <PagerBar v-if="!listError" :page="page" :page-size="pageSize" :total="total" noun="条"
      :page-sizes="PAGE_SIZES" aria-label="记录列表分页（上方）"
      @update:page="onPageChange" @update:page-size="onPageSizeChange" />

    <div v-if="canScrollX" class="table-scroll-hint" role="status">左右滑动查看完整表格</div>

    <div ref="tableWrap" class="table-wrap">
      <table class="table is-striped">
        <thead>
          <tr>
            <th v-if="canWrite" scope="col" class="th-check">
              <input class="row-check" type="checkbox" :checked="allChecked"
                aria-label="全选本页记录" @change="toggleAll" />
            </th>
            <ThSort v-if="cols.isVisible('id')" label="ID" sort-key="id"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <th v-if="cols.isVisible('isbn')" scope="col" class="isbn-head-th"
              :aria-sort="sortKey === 'isbn' ? (sortOrder === 'asc' ? 'ascending' : 'descending') : 'none'">
              <button type="button" class="th-sort"
                :class="{ 'is-active': sortKey === 'isbn', 'is-asc': sortKey === 'isbn' && sortOrder === 'asc' }"
                @click="setSort('isbn')">
                ISBN
                <AppIcon name="chevron-down" :size="13" class="th-sort-caret" />
              </button>
              <button type="button" class="bc-copies bc-copies--head"
                :class="{ 'is-active': sortKey === 'copies' }"
                :title="sortKey === 'copies'
                  ? (sortOrder === 'desc' ? '复本数降序，点击切换升序' : '复本数升序，点击切换降序')
                  : '按复本数量排序'"
                @click.stop="toggleCopiesSort">
                ×N<span v-if="sortKey === 'copies'"
                  class="bc-copies-arrow">{{ sortOrder === 'desc' ? '↓' : '↑' }}</span>
              </button>
            </th>
            <ThSort v-if="cols.isVisible('title')" label="题名" sort-key="title"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('barcode')" label="条码" sort-key="barcode"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('author')" label="责任者" sort-key="author"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('year')" label="出版年" sort-key="year"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <th v-if="cols.isVisible('call_no')" scope="col">索书号</th>
            <ThSort v-if="cols.isVisible('class_no')" label="分类号" sort-key="class_no"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <th v-if="cols.isVisible('author_mark')" scope="col">著者号</th>
            <th v-if="cols.isVisible('four_corner')" scope="col">四角号</th>
            <ThSort v-if="cols.isVisible('shelf_no')" label="排架号" sort-key="shelf_no"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('volume')" label="分卷号" sort-key="volume"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('pages')" label="页数" sort-key="pages"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('size')" label="尺寸" sort-key="size"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('created_by')" label="编目员" sort-key="created_by"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <ThSort v-if="cols.isVisible('source')" label="来源" sort-key="source"
              :current="sortKey" :order="sortOrder" @sort="setSort" />
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <!-- 首次加载（loading 且此前无数据）用骨架行替代 spinner；错误与空态走 TableState -->
          <template v-if="loading && !items.length && !listError">
            <tr v-for="row in 6" :key="`skeleton-${row}`">
              <td :colspan="1 + cols.visibleCount" class="table-state">
                <div class="skeleton-row-cells" aria-hidden="true">
                  <span v-for="cell in cols.visibleCount" :key="cell" class="skeleton-line" />
                </div>
              </td>
            </tr>
          </template>
          <TableState v-else-if="listError || !items.length"
            :colspan="1 + cols.visibleCount" :list="tableState"
            :empty-kind="hasFilter ? 'filter' : 'data'"
            :empty="hasFilter ? '当前没有符合条件的记录' : '书库还没有记录'"
            :empty-hint="hasFilter ? '可调整检索条件后再查，或清除筛选。' : undefined"
            :retry="load">
            <template #empty-action>
              <button v-if="hasFilter" type="button" class="btn btn-outline btn-sm" @click="resetFilters">
                清除筛选
              </button>
              <button v-if="canWrite" type="button" class="btn btn-primary btn-sm" @click="$router.push('/admin/records/new')">
                新建记录
              </button>
            </template>
          </TableState>
          <template v-else>
            <tr v-for="row in items" :key="row.id"
              :class="{ 'row-selected-all': allFilterMode }"
              @dblclick="open(row)">
              <td v-if="canWrite">
                <input class="row-check" type="checkbox"
                  :checked="sel.some(s => s.id === row.id)"
                  :aria-label="`选择记录 ${row.title || row.id}`" @change="toggleOne(row)" />
              </td>
              <td v-if="cols.isVisible('id')" class="num">{{ row.id }}</td>
              <td v-if="cols.isVisible('isbn')">
                <span class="bc-isbn-cell">
                  <span class="bc-isbn-text">{{ formatIsbn(row.isbn) || '—' }}</span>
                  <span v-if="row.barcodes?.length > 1" class="bc-copies">×{{ row.barcodes.length }}</span>
                </span>
              </td>
              <td v-if="cols.isVisible('title')" class="cell-main">{{ row.title || '—' }}</td>
              <td v-if="cols.isVisible('barcode')">
                <template v-if="row.barcodes?.length">
                  <span :title="row.barcodes.join('、')">{{ row.barcodes[0] }}</span>
                  <span v-if="row.barcodes.length > 1" class="cell-sub">（等 {{ row.barcodes.length }} 册）</span>
                </template>
                <span v-else class="cell-sub is-danger">无条码</span>
                <!-- 在架册数 < 总册数 说明有注销/遗失；全为 0 说明整条已剔旧 -->
                <span v-if="row.total_count && !row.active_count" class="cell-sub is-warn">已全注销</span>
                <span v-else-if="row.active_count < row.total_count" class="cell-sub is-warn">
                  已注销 {{ row.total_count - row.active_count }}
                </span>
              </td>
              <td v-if="cols.isVisible('author')" class="cell-main">{{ row.author || '—' }}</td>
              <td v-if="cols.isVisible('year')" class="cell-date">{{ row.year || '—' }}</td>
              <!-- 索书号：`分类号/书次号[:卷册号]`，卷册号用冒号。
                   索书号本体在馆藏册上、同种共用，列表取一条在架册的值；
                   该记录还没有册时退回只显示分类号 —— 不拼残缺形态。 -->
              <td v-if="cols.isVisible('call_no')">{{ row.call_no || row.class_no || '—' }}</td>
              <td v-if="cols.isVisible('class_no')">{{ row.class_no || '—' }}</td>
              <td v-if="cols.isVisible('author_mark')">{{ row.author_mark || '—' }}</td>
              <td v-if="cols.isVisible('four_corner')">{{ row.four_corner || '—' }}</td>
              <td v-if="cols.isVisible('shelf_no')" class="cell-date">{{ row.shelf_no || '—' }}</td>
              <td v-if="cols.isVisible('volume')" class="cell-date">{{ row.volume || '—' }}</td>
              <!-- 页数 / 尺寸来自 MARC 215$a、215$d，不是库里的独立列 -->
              <td v-if="cols.isVisible('pages')" class="cell-date">{{ row.pages || '—' }}</td>
              <td v-if="cols.isVisible('size')" class="cell-date">{{ row.size || '—' }}</td>
              <td v-if="cols.isVisible('created_by')">
                <span v-if="row.created_by">{{ row.created_by }}</span>
                <span v-else class="cell-sub">—</span>
              </td>
              <td v-if="cols.isVisible('source')">{{ sourceLabel(row.source) }}</td>
              <td class="actions-cell">
                <button v-if="canWrite" class="btn btn-ghost btn-sm" type="button" @click="open(row)">编辑</button>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <!-- 下方紧凑分页：与上方口径一致，方便在表格底部直接翻页 -->
    <PagerBar :page="page" :page-size="pageSize" :total="total" noun="条" compact
      aria-label="记录列表分页（下方）"
      @update:page="onPageChange" @update:page-size="onPageSizeChange" />

    <!-- 图书转库：选书范围沿用本页的勾选 / 按筛选整批 -->
    <TransferDialog v-model="transferDlg" :from-id="currentLibId" :from-name="currentLibName"
      :libs="libs" :ids="sel.map((r: any) => r.id)" :by-filter="allFilterMode"
      :filter="filterPayload()" :total="total" @done="afterTransfer" />

    <!-- 图书库管理对话框（FE-09 拆入 LibraryManageDialog.vue） -->
    <LibraryManageDialog v-model="libDlg" :libs="libs" @changed="loadLibs" />
  </el-card>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import ColumnPicker from '../../components/ColumnPicker.vue'
import TransferDialog from '../components/TransferDialog.vue'
import LibraryManageDialog from '../components/LibraryManageDialog.vue'
import PagerBar from '../../components/PagerBar.vue'
import TableState from '../../components/TableState.vue'
import ThSort from '../../components/ThSort.vue'
import AppIcon from '../../components/AppIcon.vue'
import { useColumnPrefs } from '../composables/useColumnPrefs'
import { sourceLabel } from '../../lib/displayLabels'
import { scrollElementToTop } from '../../lib/scroll'
import { useTableOverflow } from '../../lib/useTableOverflow'
import { formatIsbn } from '../../lib/format'
import { setCurrentLibrary } from '../../stores/libraries'
import { can } from '../../lib/auth'
import { apiErrorText, batchDeleteRecords, http,
         listRecords, recordFacets } from '../api'

const router = useRouter()
// 写权限门控：只读角色隐藏新建/编辑/转库/删除等写动作（后端同样强制）。
const canWrite = computed(() => can('records', 'write'))

/**
 * 可隐藏的列。`key` 必须稳定：它同时是 localStorage 里偏好的键，
 * 改 key 等于把所有人的设置清空一次；改 `label` 只影响下拉里的文案。
 * 勾选列与「操作」列不在其中——那两列没有「要不要看」的余地。
 */
const cols = useColumnPrefs('records', [
  { key: 'id', label: 'ID' },
  { key: 'isbn', label: 'ISBN' },
  { key: 'title', label: '题名' },
  { key: 'barcode', label: '条码' },
  { key: 'author', label: '责任者' },
  { key: 'year', label: '出版年' },
  { key: 'call_no', label: '索书号' },
  // 下面这些是"偶尔才要瞄一眼"的字段：默认隐藏，需要时在「列」里勾出来。
  // 默认隐藏而不是删掉，是因为排架、分卷、页数/尺寸都属于查架核对时要看的，
  // 常驻又太挤（13328 条一屏本来就塞不下）。
  { key: 'class_no', label: '分类号', defaultHidden: true },
  { key: 'author_mark', label: '著者号', defaultHidden: true },
  { key: 'four_corner', label: '四角号', defaultHidden: true },
  { key: 'shelf_no', label: '排架号', defaultHidden: true },
  { key: 'volume', label: '分卷号', defaultHidden: true },
  { key: 'pages', label: '页数', defaultHidden: true },
  { key: 'size', label: '尺寸', defaultHidden: true },
  { key: 'created_by', label: '编目员' },
  { key: 'source', label: '来源' },
])
const f = reactive({ q: '', isbn: '', title: '', author: '',
                     source: '', created_by: '', class_no: '' })
const items = ref<any[]>([])
const total = ref(0)
const page = ref(1)
// 每页条数：档位与共享 PagerBar 一致，选择记在本地（刷新/返回仍记得）
const PAGE_SIZE_KEY = 'jianji.records.pageSize'
const PAGE_SIZES = [10, 20, 50, 100]
function readStoredPageSize(): number {
  const n = Number(localStorage.getItem(PAGE_SIZE_KEY))
  return PAGE_SIZES.includes(n) ? n : 20
}
const pageSize = ref(readStoredPageSize())
// 列表级错误（与 toast 并行：页内保留可重试入口，不只一闪而过）
const listError = ref('')
// 表头排序（服务端排 —— 分页列表只排"当前这一页"会骗人）。
// 键与后端 `RECORD_SORTS` 白名单一一对应；空 = 用后端默认（id desc）。
const sortKey = ref('')
const sortOrder = ref<'' | 'asc' | 'desc'>('')
const loading = ref(false)
const sel = ref<any[]>([])
// 剔旧后整条记录都已注销的书默认仍可查到（编目记录要留底），
// 勾上「只看在架」才过滤掉，避免静默改变检索结果。
const activeOnly = ref(false)
// 常用筛选：来源 / 编目员 / 分类号前缀 / 录入时间 / 无条码
const noBarcode = ref(false)
const dateRange = ref<[string, string] | null>(null)
const facets = ref<{ sources: string[]; operators: string[] }>({ sources: [], operators: [] })
// 「选中当前筛选的全部 N 条」：跨页整批选中，删除走 filter 分支（带 expected_total）
const allFilterMode = ref(false)
const hasBatchSelection = computed(() => allFilterMode.value || sel.value.length > 0)
const deleteCount = computed(() => (allFilterMode.value ? total.value : sel.value.length))
// 是否带着检索条件（区分"无数据"与"被筛选挡住"两类空态）
const hasFilter = computed(() => !!(
  f.q || f.isbn || f.title || f.author || f.source || f.created_by || f.class_no ||
  noBarcode.value || activeOnly.value ||
  (dateRange.value && (dateRange.value[0] || dateRange.value[1]))
))

// 图书库
const libs = ref<any[]>([])
const currentLibId = ref<number | null>(Number(localStorage.getItem('jianji.library')) || null)
const libDlg = ref(false)
// 图书转库
const transferDlg = ref(false)
const currentLibName = computed(
  () => libs.value.find((l: any) => l.id === currentLibId.value)?.name ?? '—')

/** 表格三态（加载 / 错误 / 空）喂给共享 TableState 的形状。 */
const tableState = computed(() => ({
  loading: loading.value,
  error: listError.value,
  items: items.value,
}))

// 表格是否真的出现横向滚动条：只在实际溢出时显示滑动提示
const tableWrap = ref<HTMLElement | null>(null)
const { scrollable: canScrollX, update: updateScrollHint } = useTableOverflow(tableWrap)

watch(() => [items.value.length, page.value, cols.visibleCount],
  () => nextTick(updateScrollHint))

function openTransfer() {
  if (!currentLibId.value) return ElMessage.warning('请先选择一个图书库')
  transferDlg.value = true
}
/** 转完要回到本库重新看：记录可能已被删、册数已变。 */
function afterTransfer() {
  allFilterMode.value = false
  load()
  loadLibs()
}

async function loadLibs() {
  try {
    libs.value = (await http.get('/book-libraries')).data
    if (!currentLibId.value || !libs.value.some(l => l.id === currentLibId.value)) {
      currentLibId.value = libs.value[0]?.id ?? null
    }
    localStorage.setItem('jianji.library', String(currentLibId.value ?? ''))
    setCurrentLibrary(currentLibId.value)
  } catch {
    libs.value = []
  }
}

function onLibChange() {
  localStorage.setItem('jianji.library', String(currentLibId.value ?? ''))
  setCurrentLibrary(currentLibId.value)
  loadFacets()
  search()
}

/** 把界面上的筛选条件整理成后端参数（列表与「按筛选删」共用同一份）。 */
function filterPayload() {
  return {
    library_id: currentLibId.value || undefined,
    q: f.q || undefined, isbn: f.isbn || undefined, title: f.title || undefined,
    author: f.author || undefined, source: f.source || undefined,
    created_by: f.created_by || undefined, class_no: f.class_no || undefined,
    no_barcode: noBarcode.value || undefined,
    active_only: activeOnly.value || undefined,
    created_from: dateRange.value?.[0] || undefined,
    created_to: dateRange.value?.[1] || undefined,
  }
}

/** 改检索条件后必须回到第 1 页：否则在第 5 页搜一个只有 1 页的关键词会得到空表。 */
function search() {
  page.value = 1
  allFilterMode.value = false       // 条件变了，"全选"就不成立了
  load()
}

function resetFilters() {
  f.q = ''; f.isbn = ''; f.title = ''; f.author = ''
  f.source = ''; f.created_by = ''; f.class_no = ''
  noBarcode.value = false; activeOnly.value = false; dateRange.value = null
  // 排序一并复位：只清筛选留下旧排序会让"无筛选空态"和结果口径不一致。
  sortKey.value = ''; sortOrder.value = ''
  search()
}

/** 日期段归一：两端都空时记为 null，避免 `['','']` 让 hasFilter 误判为有筛选。 */
function normalizeDateRange(from: string, to: string) {
  dateRange.value = (from || to) ? [from, to] : null
}

function onDateFrom(e: Event) {
  const v = (e.target as HTMLInputElement).value
  normalizeDateRange(v, dateRange.value?.[1] ?? '')
  search()
}

function onDateTo(e: Event) {
  const v = (e.target as HTMLInputElement).value
  normalizeDateRange(dateRange.value?.[0] ?? '', v)
  search()
}

let loadSeq = 0

async function load() {
  const seq = ++loadSeq
  loading.value = true
  listError.value = ''
  sel.value = []            // 重新加载后清空勾选，避免删到上一屏/别的书库的记录
  const payload = {
    ...filterPayload(), page: page.value, page_size: pageSize.value,
    sort: sortKey.value || undefined, order: sortOrder.value || undefined,
  }
  // 把当前筛选条件记到会话存储，供详情页面包屑返回时恢复列表口径
  try {
    sessionStorage.setItem('jianji.records.lastQuery', JSON.stringify(payload))
  } catch { /* 会话存储不可用时不影响列表 */ }
  try {
    const d = await listRecords(payload)
    if (seq !== loadSeq) return        // 慢响应被更新的查询顶掉：不回写新列表
    items.value = d.items
    total.value = d.total
  } catch (e: any) {
    listError.value = apiErrorText(e, '加载记录')
    ElMessage.error(listError.value)
  } finally {
    loading.value = false
    await nextTick()
    updateScrollHint()
  }
}

/** 翻页：页码变化后重载并把列表滚回顶部（复用既有分页处理）。 */
function onPageChange(next: number) {
  page.value = next
  loadFromPager()
}

/** 每页条数变化：回到第 1 页，选择落本地记忆。 */
function onPageSizeChange(next: number) {
  pageSize.value = next
  try { localStorage.setItem(PAGE_SIZE_KEY, String(next)) } catch { /* 忽略 */ }
  page.value = 1
  loadFromPager()
}

/** 翻页/改每页条数后：加载并把列表滚回顶部（否则新内容在上方、用户停在原地）。 */
async function loadFromPager() {
  await load()
  await nextTick()
  scrollElementToTop(tableWrap.value)
}

/**
 * 点表头排序：asc → desc → 默认顺序 三态循环（与共享 ThSort 的口径一致）。
 * ⚠️ 排序变了**必须回到第 1 页** —— 否则在第 5 页按题名升序，看到的是"新顺序的第 5 页"，
 * 和用户以为的"从头看"完全不是一回事。
 */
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
  page.value = 1
  load()
}

/** 复本数不在表头列上：点行内 ×N 胶囊切换排序。 */
function toggleCopiesSort() {
  if (sortKey.value === 'copies') {
    sortOrder.value = sortOrder.value === 'desc' ? 'asc' : 'desc'
  } else {
    sortKey.value = 'copies'
    sortOrder.value = 'desc'
  }
  page.value = 1
  load()
}

async function loadFacets() {
  try {
    facets.value = await recordFacets(currentLibId.value)
  } catch { facets.value = { sources: [], operators: [] } }
}

const allChecked = computed(() =>
  items.value.length > 0 && items.value.every(r => sel.value.some(s => s.id === r.id)))

function toggleAll() {
  if (allChecked.value) sel.value = []
  else sel.value = [...items.value]
}

function toggleOne(row: any) {
  const i = sel.value.findIndex(s => s.id === row.id)
  if (i >= 0) sel.value.splice(i, 1)
  else sel.value.push(row)
}

function selectAllFiltered() {
  sel.value = []
  allFilterMode.value = true
}

function clearBatchSelection() {
  allFilterMode.value = false
  sel.value = []
}

// 批量删除：图书库以条码为核心，删记录会连带删掉其馆藏条码，必须明确告知
async function batchDelete() {
  const byFilter = allFilterMode.value
  const ids = sel.value.map((r: any) => r.id)
  const n = byFilter ? total.value : ids.length
  if (!n) return
  const sample = byFilter
    ? '（按当前筛选条件整批处理，跨页生效）'
    : sel.value.slice(0, 3).map((r: any) => `《${r.title ?? '—'}》`).join('、')
      + (ids.length > 3 ? ` 等 ${ids.length} 条` : '')
  try {
    await ElMessageBox.confirm(
      `确定删除 ${byFilter ? '筛选出的' : '勾选的'} ${n} 条记录？\n\n` +
      `${sample}\n\n记录下的馆藏条码会一并删除，不可恢复。`,
      '批量删除', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }        // 用户取消
  try {
    const d = byFilter
      ? await batchDeleteRecords({ filter: filterPayload(), expected_total: total.value })
      : await batchDeleteRecords({ ids })
    ElMessage.success(`已删除 ${d.deleted} 条记录`)
    allFilterMode.value = false
    // 删空当前页就往前翻：否则停在 total 已变小的空页上
    const remaining = Math.max(0, total.value - d.deleted)
    const lastPage = Math.max(1, Math.ceil(remaining / pageSize.value))
    if (page.value > lastPage) page.value = lastPage
    load()
    loadFacets()
  } catch (e: any) {
    ElMessage.error(apiErrorText(e, '批量删除'))
  }
}

function open(row: any) {
  if (!canWrite.value) {
    ElMessage.warning('当前账号没有编目写权限，不能打开编辑')
    return
  }
  router.push(`/admin/records/${row.id}/edit`)
}

// 书标按"册"打，必须拿到具体 id —— 跨页全选没有 id 集合，所以该模式下禁用（提示见按钮 disabled）
function printLabels() {
  if (!sel.value.length) return
  router.push(`/admin/labels?ids=${sel.value.map(r => r.id).join(',')}`)
}

onMounted(async () => {
  await loadLibs()
  await loadFacets()
  await load()
  await nextTick()
  updateScrollHint()
})
</script>

<style scoped>
/* 列表页工具栏：库上下文 / 筛选 / 批量动作三档，宽度统一收在这里 */
.rl-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.rl-filters { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.rl-actions { min-height: 32px; }
.rl-label { font-size: 13px; color: var(--app-text-muted); }
.rl-count { font-size: 12px; color: var(--app-text-muted); }
.rl-count.is-active { color: var(--app-text); font-weight: 500; }
.rl-count strong { font-variant-numeric: tabular-nums; }

.rl-grow { flex: 1 1 300px; min-width: 200px; }
.rl-w-isbn { width: 160px; }
.rl-w-title { width: 160px; }
.rl-w-author { width: 140px; }
.rl-w-src { width: 140px; }
.rl-w-op { width: 130px; }
.rl-w-class { width: 170px; }
.rl-w-date { width: 160px; }
.rl-check { display: inline-flex; align-items: center; gap: 6px; font-size: var(--font-size-sm);
  color: var(--app-text-muted); white-space: nowrap; }

.bulk-bar .batch-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--warning-soft, color-mix(in srgb, var(--accent) 16%, transparent));
  color: var(--accent-deep);
  font-size: var(--font-size-xs);
}

.rl-alert { max-width: 640px; margin: 10px 0; }

.bc-isbn-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}
.bc-isbn-text { white-space: nowrap; }
.bc-copies {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-left: auto;
  padding: 1px 6px;
  border: 0;
  border-radius: 999px;
  background: color-mix(in srgb, var(--app-accent) 14%, transparent);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
  color: color-mix(in srgb, var(--app-accent-deep) 85%, transparent);
}
.bc-copies-arrow { font-size: var(--font-size-xs); line-height: 1; }
.bc-copies-head { display: inline-flex; align-items: center; }
.bc-copies--head {
  position: absolute;
  /* 排在排序箭头左侧：原先 right:10px 压在 th-sort 箭头上面，两层图标叠在一起。 */
  right: 32px;
  top: 50%;
  transform: translateY(-50%);
  margin-left: 0;
  padding: 0 5px;
  font-size: var(--font-size-xs);
  cursor: pointer;
  transition: background 0.16s var(--ease), color 0.16s var(--ease);
}
.isbn-head-th .th-sort { padding-right: 44px; }
.bc-copies--head:hover,
.bc-copies--head.is-active {
  background: color-mix(in srgb, var(--app-accent) 24%, transparent);
  color: var(--app-accent-deep);
}
.isbn-head-th { position: relative; }

/* 窄屏：主检索独占一行，条件与操作各自成行，避免按钮被挤到空行右侧 */
@media (max-width: 1360px) {
  .rl-grow { flex: 1 1 100%; }
  .rl-check { flex: 1 1 100%; }
}

/* 跨页全选时给行加淡底：否则用户看不出"选中的是筛选结果"而不是当前页 */
.row-selected-all { background: color-mix(in srgb, var(--accent) 9%, transparent); }

/* 列表级错误行：alert 口径，带重试入口 */
.table-state-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  margin-bottom: 10px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
  color: var(--text);
  font-size: 13px;
}
.state-block {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  max-width: 420px;
  white-space: normal;
}
.state-title { display: inline-flex; align-items: center; gap: 6px; }
.state-hint { color: var(--muted); font-size: var(--font-size-xs, 12px); line-height: 1.6; }
.state-actions {
  display: inline-flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 2px;
}
/* 横向滚动提示：仅在表格实际可横向滚动时由 v-if 渲染 */
.table-scroll-hint {
  padding: 4px 2px 0;
  font-size: var(--font-size-xs);
  color: var(--muted);
  text-align: right;
}
</style>
