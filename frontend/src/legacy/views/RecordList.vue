<template>
  <el-card shadow="never" class="legacy-page legacy-list-page">
    <PageHeader icon="books" title="图书库"
      desc="编目成品库，按图书库管理。" />
    <!-- ① 图书库上下文 + 全局动作：本库选择靠左，「新建 / 导入导出」这类
         与勾选无关的动作靠右提上来，和下面「勾选才有意义」的批量动作分开。 -->
    <div class="rl-panel">
      <div class="rl-bar">
        <span class="rl-label">当前图书库</span>
        <el-select v-model="currentLibId" class="rl-lib" @change="onLibChange">
          <el-option v-for="l in libs" :key="l.id"
            :label="`${l.name}（${l.record_count}）`" :value="l.id" />
        </el-select>
        <el-button @click="openLibDlg">管理图书库</el-button>
        <div class="app-spacer" />
        <el-button @click="$router.push('/admin/io')">导入 / 导出</el-button>
        <el-button type="primary" @click="$router.push('/admin/records/new')">新建记录</el-button>
      </div>

      <div class="rl-query">
        <div class="rl-filters">
          <el-input v-model="f.q" placeholder="综合检索（题名 / 拼音首字母 / 条码）"
            class="rl-grow" clearable aria-label="综合检索（题名 / 拼音首字母 / 条码）"
            @keyup.enter="search" @clear="search"
            title="支持直接扫条码定位记录">
            <template #prefix><AppIcon name="search" :size="15" /></template>
          </el-input>
          <el-input v-model="f.isbn" placeholder="ISBN" class="rl-w-isbn" clearable
            aria-label="ISBN" @keyup.enter="search" />
          <el-input v-model="f.title" placeholder="题名" class="rl-w-title" clearable
            aria-label="题名" @keyup.enter="search" />
          <el-input v-model="f.author" placeholder="责任者" class="rl-w-author" clearable
            aria-label="责任者" @keyup.enter="search" />
          <div class="rl-filter-actions">
            <el-button type="primary" @click="search">检索</el-button>
            <el-button @click="resetFilters">重置</el-button>
          </div>
        </div>
        <div class="rl-filters">
          <el-select v-model="f.source" placeholder="来源" class="rl-w-src" clearable
            aria-label="来源" @change="search">
            <el-option v-for="s in facets.sources" :key="s" :label="sourceLabel(s)" :value="s" />
          </el-select>
          <el-select v-model="f.created_by" placeholder="编目员" class="rl-w-op" clearable
            aria-label="编目员" @change="search">
            <el-option v-for="o in facets.operators" :key="o" :label="o" :value="o" />
          </el-select>
          <el-input v-model="f.class_no" placeholder="分类号前缀，如 I247" class="rl-w-class"
            clearable aria-label="分类号前缀，如 I247" @keyup.enter="search" />
          <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD"
            start-placeholder="录入起" end-placeholder="录入止" class="rl-w-date"
            aria-label="录入时间范围" @change="search" />
          <div class="rl-checks">
            <el-checkbox v-model="noBarcode" @change="search"
              title="一条馆藏条码都没有的记录（多为历史遗留数据，或导入时未生成馆藏）">只看无条码</el-checkbox>
            <el-checkbox v-model="activeOnly" @change="search"
              title="默认仍可查到已全部注销的书；勾选后只看还有在架册的记录">只看在架</el-checkbox>
          </div>
        </div>
      </div>
    </div>

    <!-- ③ 批量操作：未选择时只保留状态与全选入口，选中后显示具体动作 -->
    <div class="rl-bar rl-actions">
      <span class="rl-count" :class="{ 'is-active': hasBatchSelection }">
        <template v-if="allFilterMode">已选全部 <strong>{{ total }}</strong> 条</template>
        <template v-else-if="sel.length">已勾选 <strong>{{ sel.length }}</strong> 条</template>
        <template v-else>当前条件共 <strong>{{ total }}</strong> 条</template>
      </span>
      <el-tag v-if="allFilterMode" size="small" type="warning" effect="plain">跨页</el-tag>
      <el-button v-if="allFilterMode" link size="small" @click="clearBatchSelection">取消全选</el-button>
      <el-button v-else-if="sel.length" link size="small" @click="clearBatchSelection">清除选择</el-button>
      <el-button v-else-if="total" link type="primary" size="small" @click="selectAllFiltered">
        全选筛选结果（{{ total }}）
      </el-button>
      <div class="app-spacer" />
      <ColumnPicker :columns="cols.columns" :hidden="cols.hidden" :shown="cols.shown"
        :visible-count="cols.visibleCount"
        @toggle="cols.toggle" @show-all="cols.showAll" @reset="cols.reset" />
      <template v-if="hasBatchSelection">
        <el-button :disabled="!sel.length" @click="printLabels"
          :title="allFilterMode ? '跨页全选没有具体册，无法打印书标；请逐页勾选' : ''">打印书标</el-button>
        <el-button @click="openTransfer">转库</el-button>
        <el-button type="danger" @click="batchDelete">
          批量删除{{ deleteCount ? `（${deleteCount}）` : '' }}
        </el-button>
      </template>
    </div>

    <el-alert v-if="allFilterMode" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
      :title="`已选筛选结果全部 ${total} 条（跨页）`"
      :description="`转库、删除将作用于筛选结果全部 ${total} 条，而非当前页。`" />

    <!-- 列表级错误：页内保留可重试入口（role="alert" 供读屏播报），不只一闪而过 -->
    <div v-if="listError" class="table-state-error" role="alert">
      <AppIcon name="alert" :size="18" />
      <span>{{ listError }}</span>
      <button type="button" class="btn btn-outline btn-sm" @click="load">重新加载</button>
    </div>

    <!-- 上方分页：条数统计 + 每页档位选择 -->
    <PagerBar v-if="!listError" :page="page" :page-size="pageSize" :total="total" noun="条"
      :page-sizes="PAGE_SIZES" aria-label="记录列表分页（上方）"
      @update:page="onPageChange" @update:page-size="onPageSizeChange" />

    <div v-if="canScrollX" class="table-scroll-hint">左右滑动查看完整表格</div>

    <el-table ref="tableRef" :max-height="tableMaxH" :data="items" v-loading="loading" border stripe @row-dblclick="(r: any) => open(r)"
      :row-class-name="() => (allFilterMode ? 'row-selected-all' : '')"
      @selection-change="(rows: any) => (sel = rows)" @sort-change="onSortChange">
      <el-table-column type="selection" width="44" />
      <el-table-column v-if="cols.isVisible('id')" prop="id" label="ID" width="64" sortable="custom" />
      <el-table-column v-if="cols.isVisible('isbn')" prop="isbn" label="ISBN" min-width="150" sortable="custom"
        label-class-name="isbn-head-th">
        <template #header>
          <span class="bc-copies-head">
            ISBN
            <button type="button" class="bc-copies bc-copies--head"
              :class="{ 'is-active': sortKey === 'copies' }"
              :title="sortKey === 'copies'
                ? (sortOrder === 'desc' ? '复本数降序，点击切换升序' : '复本数升序，点击切换降序')
                : '按复本数量排序'"
              @click.stop="toggleCopiesSort">
              ×N<span v-if="sortKey === 'copies'"
                class="bc-copies-arrow">{{ sortOrder === 'desc' ? '↓' : '↑' }}</span>
            </button>
          </span>
        </template>
        <template #default="{ row }">
          <span class="bc-isbn-cell">
            <span class="bc-isbn-text">{{ formatIsbn(row.isbn) || '—' }}</span>
            <span v-if="row.barcodes?.length > 1" class="bc-copies">×{{ row.barcodes.length }}</span>
          </span>
        </template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('title')" prop="title" label="题名" min-width="220" show-overflow-tooltip sortable="custom" />
      <el-table-column v-if="cols.isVisible('barcode')" prop="barcode" label="条码" width="200" sortable="custom">
        <template #default="{ row }">
          <el-tooltip v-if="row.barcodes?.length" :content="row.barcodes.join('、')"
            placement="top" :show-after="300">
            <span>{{ row.barcodes[0] }}</span>
          </el-tooltip>
          <el-tag v-else size="small" type="danger">无条码</el-tag>
          <!-- 在架册数 < 总册数 说明有注销/遗失；全为 0 说明整条已剔旧 -->
          <el-tag v-if="row.total_count && !row.active_count" size="small" type="info"
            style="margin-left: 4px">已全注销</el-tag>
          <el-tag v-else-if="row.active_count < row.total_count" size="small" type="warning"
            style="margin-left: 4px">已注销 {{ row.total_count - row.active_count }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('author')" prop="author" label="责任者" min-width="140" show-overflow-tooltip sortable="custom" />
      <el-table-column v-if="cols.isVisible('year')" prop="year" label="出版年" width="96" sortable="custom" />
      <!-- 索书号：`分类号/书次号[:卷册号]`（，卷册号用冒号）。
           索书号本体在馆藏册上、同种共用（README 规则 5），列表取一条在架册的值；
           该记录还没有册时退回只显示分类号 —— 不拼 `K209/:上册` 这种残缺形态。 -->
      <el-table-column v-if="cols.isVisible('call_no')" prop="call_no" label="索书号" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">
          <span>{{ row.call_no || row.class_no || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('class_no')" prop="class_no" label="分类号" width="110"
        show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ row.class_no || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('author_mark')" prop="author_mark" label="著者号" width="100"
        show-overflow-tooltip>
        <template #default="{ row }">{{ row.author_mark || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('four_corner')" prop="four_corner" label="四角号" width="100"
        show-overflow-tooltip>
        <template #default="{ row }">{{ row.four_corner || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('shelf_no')" prop="shelf_no" label="排架号" width="110"
        show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ row.shelf_no || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('volume')" prop="volume" label="分卷号" width="110"
        show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ row.volume || '—' }}</template>
      </el-table-column>
      <!-- 页数 / 尺寸来自 MARC 215$a、215$d，不是库里的独立列 -->
      <el-table-column v-if="cols.isVisible('pages')" prop="pages" label="页数" width="96"
        show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ row.pages || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('size')" prop="size" label="尺寸" width="96"
        show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ row.size || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('created_by')" prop="created_by" label="编目员" width="100" show-overflow-tooltip sortable="custom">
        <template #default="{ row }">
          <span v-if="row.created_by">{{ row.created_by }}</span>
          <span v-else style="color: var(--el-text-color-secondary)">—</span>
        </template>
      </el-table-column>
      <el-table-column v-if="cols.isVisible('source')" prop="source" label="来源" min-width="110" show-overflow-tooltip sortable="custom">
        <template #default="{ row }">{{ sourceLabel(row.source) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="88" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="open(row)">编辑</el-button>
        </template>
      </el-table-column>
      <template #empty>
        <div class="state-block" :data-empty-kind="hasFilter ? 'filter' : 'data'">
          <span class="state-title">{{ hasFilter ? '当前没有符合条件的记录' : '书库还没有记录' }}</span>
          <span v-if="hasFilter" class="state-hint">可调整检索条件后再查，或清除筛选。</span>
          <div class="state-actions">
            <button v-if="hasFilter" type="button" class="btn btn-outline btn-sm" @click="resetFilters">
              清除筛选
            </button>
            <button type="button" class="btn btn-primary btn-sm" @click="$router.push('/admin/records/new')">
              新建记录
            </button>
          </div>
        </div>
      </template>
    </el-table>

    <!-- 下方紧凑分页：与上方口径一致，方便在表格底部直接翻页 -->
    <PagerBar :page="page" :page-size="pageSize" :total="total" noun="条" compact
      aria-label="记录列表分页（下方）"
      @update:page="onPageChange" @update:page-size="onPageSizeChange" />

    <!-- 图书转库：选书范围沿用本页的勾选 / 按筛选整批 -->
    <TransferDialog v-model="transferDlg" :from-id="currentLibId" :from-name="currentLibName"
      :libs="libs" :ids="sel.map((r: any) => r.id)" :by-filter="allFilterMode"
      :filter="filterPayload()" :total="total" @done="afterTransfer" />

    <!-- 图书库管理对话框 -->
    <el-dialog v-model="libDlg" title="图书库管理（每个学校一个库，书次号按库独立）" width="760px">
      <el-table :data="editList" size="small" border>
        <el-table-column label="名称" min-width="180">
          <template #default="{ row }">
            <el-input v-model="row.name" size="small" />
          </template>
        </el-table-column>
        <el-table-column prop="record_count" label="记录数" width="76" />
        <!-- 条码位数：**按图书库**粒度（未单独设置时沿用全局默认），与排架号开关同一入口 -->
        <el-table-column label="条码位数" width="190">
          <template #default="{ row }">
            <el-select
              v-model="row.barcode_digits"
              multiple
              collapse-tags
              collapse-tags-tooltip
              :max-collapse-tags="2"
              size="small"
              :disabled="!row.id"
              :title="row.barcode_digits_custom ? '该图书库单独设置的条码位数' : '沿用全局默认条码位数；修改后保存即按库生效'"
              style="width: 100%"
              @change="row.barcode_digits_dirty = true"
            >
              <el-option v-for="d in barcodeDigitOptions" :key="d" :label="`${d} 位`" :value="d" />
            </el-select>
          </template>
        </el-table-column>
        <!-- 排架号开关：**按图书库**粒度，落在既有的「管理图书库」对话框里
             （不新增页面/菜单，守住 README 规则 15）。拨动即存。 -->
        <el-table-column label="排架号" width="110">
          <template #default="{ row }">
            <el-switch v-model="row.shelf_no_enabled" size="small"
              active-text="开" inactive-text="关" :disabled="!row.id"
              title="该图书库的编目界面是否显示「排架号」。关闭后仅不显示，已有排架号保留。"
              @change="toggleShelfNo(row)" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="126">
          <template #default="{ row, $index }">
            <el-button size="small" link type="primary" :disabled="!row.id" @click="saveLib(row)">保存</el-button>
            <el-button size="small" link type="danger" :disabled="!row.id" @click="delLib(row, $index)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="lib-add-row">
        <el-input v-model="newLibName" placeholder="新图书库名称，如 XX小学" size="small" style="width: 210px" />
        <el-select
          v-model="newLibDigits"
          multiple
          collapse-tags
          collapse-tags-tooltip
          :max-collapse-tags="2"
          size="small"
          placeholder="条码位数（留空沿用全局）"
          aria-label="新图书库条码位数"
          style="width: 190px"
        >
          <el-option v-for="d in barcodeDigitOptions" :key="d" :label="`${d} 位`" :value="d" />
        </el-select>
        <el-button size="small" @click="addLib">添加</el-button>
      </div>
      <p class="lib-dialog-hint">
        条码位数可多选（4~16 位，至少保留一个）；新建时留空即沿用「全局设置 → 条码位数」。
      </p>
    </el-dialog>
  </el-card>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '../components/PageHeader.vue'
import ColumnPicker from '../components/ColumnPicker.vue'
import TransferDialog from '../components/TransferDialog.vue'
import PagerBar from '../../components/PagerBar.vue'
import AppIcon from '../../components/AppIcon.vue'
import { useColumnPrefs } from '../composables/useColumnPrefs'
import { sourceLabel } from '../../lib/displayLabels'
import { scrollElementToTop } from '../../lib/scroll'
import { resetTableScroll, useTableFill } from '../composables/useTableFill'
import { formatIsbn } from '../../lib/format'
import { errorMessage } from '../../lib/api'
import { setCurrentLibrary } from '../../stores/libraries'
import { apiErrorText, batchDeleteRecords, getShelfNoSetting, http,
         listRecords, putShelfNoSetting, recordFacets } from '../api'

const router = useRouter()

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
// 表格是否真的出现横向滚动条：只在 scrollWidth > clientWidth 时显示滑动提示
const canScrollX = ref(false)
// 表头排序（服务端排 —— 分页列表只排"当前这一页"会骗人）。
// 键与后端 `RECORD_SORTS` 白名单一一对应；空 = 用后端默认（id desc）。
const sortKey = ref('')
const sortOrder = ref('')
const loading = ref(false)
const sel = ref<any[]>([])
const tableRef = ref<any>(null)
const { maxHeight: tableMaxH } = useTableFill(tableRef)
// 剔旧后整条记录都已注销的书默认仍可查到（编目记录要留底），
// 勾上「只看在架」才过滤掉，避免静默改变检索结果。
const activeOnly = ref(false)
// 常用筛选（2026-10-07 用户要求）：来源 / 编目员 / 分类号前缀 / 录入时间 / 无条码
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
  noBarcode.value || activeOnly.value || dateRange.value
))

// 图书库
const libs = ref<any[]>([])
const currentLibId = ref<number | null>(Number(localStorage.getItem('jianji.library')) || null)
const libDlg = ref(false)
const editList = ref<any[]>([])
const newLibName = ref('')
const barcodeDigitOptions = Array.from({ length: 13 }, (_, index) => index + 4)
const newLibDigits = ref<number[]>([])
// 图书转库
const transferDlg = ref(false)
const currentLibName = computed(
  () => libs.value.find((l: any) => l.id === currentLibId.value)?.name ?? '—')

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
  libs.value = (await http.get('/book-libraries')).data
  if (!currentLibId.value || !libs.value.some(l => l.id === currentLibId.value)) {
    currentLibId.value = libs.value[0]?.id ?? null
  }
  localStorage.setItem('jianji.library', String(currentLibId.value ?? ''))
  setCurrentLibrary(currentLibId.value)
}

/** 对话框里的行是副本（改名字不直接动列表数据），每行自带排架号开关的初值。 */
function cloneLibs(): any[] {
  return libs.value.map((l: any) => ({
    ...l,
    barcode_digits: Array.isArray(l.barcode_digits) && l.barcode_digits.length
      ? [...l.barcode_digits] : [7],
    barcode_digits_dirty: false,
    shelf_no_enabled: false,
  }))
}

async function refreshEditList() {
  editList.value = cloneLibs()
  await loadShelfNoSettings()
}

/** 打开「管理图书库」：先铺副本，再逐库拉一次排架号开关（失败静默降级 false）。 */
async function openLibDlg() {
  libDlg.value = true
  await refreshEditList()
}

async function loadShelfNoSettings() {
  for (const row of editList.value) {
    if (!row.id) continue
    try {
      row.shelf_no_enabled = !!(await getShelfNoSetting(row.id)).enabled
    } catch { row.shelf_no_enabled = false }
  }
}

/** 拨动即存（与对话框里「保存」改名并列）；失败把开关拨回去，别留下假状态。 */
async function toggleShelfNo(row: any) {
  if (!row.id) { row.shelf_no_enabled = false; return }
  try {
    await putShelfNoSetting(row.id, !!row.shelf_no_enabled)
  } catch (e: any) {
    row.shelf_no_enabled = !row.shelf_no_enabled
    ElMessage.error(apiErrorText(e, '保存排架号开关'))
  }
}

function onLibChange() {
  localStorage.setItem('jianji.library', String(currentLibId.value ?? ''))
  setCurrentLibrary(currentLibId.value)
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
  search()
}

async function load() {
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
    items.value = d.items
    total.value = d.total
  } catch (e: any) {
    listError.value = apiErrorText(e, '加载记录')
    ElMessage.error(listError.value)
  } finally {
    loading.value = false
    await nextTick()
    syncScrollHint()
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

// 横向滚动提示：el-table 表体是内部滚动容器（.el-scrollbar__wrap），
// 实测其内容宽度是否超出可视宽度，不按断点猜。
let scrollObserver: ResizeObserver | null = null
function scrollWrap(): HTMLElement | null {
  const el: HTMLElement | undefined = tableRef.value?.$el
  return el?.querySelector('.el-scrollbar__wrap') as HTMLElement | null
}
function syncScrollHint() {
  const wrap = scrollWrap()
  canScrollX.value = !!wrap && wrap.scrollWidth > wrap.clientWidth + 1
}

/** 翻页/改每页条数后：加载并把列表滚回顶部（否则新内容在上方、用户停在原地）。 */
async function loadFromPager() {
  await load()
  await nextTick()
  resetTableScroll(tableRef)   // 表体是内部滚动的，整页不动
  scrollElementToTop(tableRef.value?.$el as HTMLElement | null)
}

/**
 * 点表头排序。Element Plus 的 `order` 是 `'ascending' | 'descending' | null`
 * （再点一次会取消 → `null`，此时回退后端默认排序）。
 * ⚠️ 排序变了**必须回到第 1 页** —— 否则在第 5 页按题名升序，看到的是"新顺序的第 5 页"，
 * 和用户以为的"从头看"完全不是一回事。
 */
function onSortChange({ prop, order }: { prop: string | null; order: string | null }) {
  sortKey.value = order && prop ? prop : ''
  sortOrder.value = order === 'descending' ? 'desc' : (order ? 'asc' : '')
  page.value = 1
  load()
}

/** 复本数不在表头列上：点行内 ×N 胶囊切换排序，同时清掉表头残留的排序箭头。 */
function toggleCopiesSort() {
  tableRef.value?.clearSort()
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

function selectAllFiltered() {
  tableRef.value?.clearSelection()
  sel.value = []
  allFilterMode.value = true
}

function clearBatchSelection() {
  allFilterMode.value = false
  tableRef.value?.clearSelection()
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

function open(row: any) { router.push(`/admin/records/${row.id}/edit`) }

// 书标按"册"打，必须拿到具体 id —— 跨页全选没有 id 集合，所以该模式下禁用（提示见按钮 disabled）
function printLabels() {
  if (!sel.value.length) return
  router.push(`/admin/labels?ids=${sel.value.map(r => r.id).join(',')}`)
}

// 管理对话框
async function addLib() {
  const name = (newLibName.value || '').trim()
  if (!name) return ElMessage.warning('请输入图书库名称')
  try {
    const payload: Record<string, unknown> = { name }
    if (newLibDigits.value.length) payload.barcode_digits = newLibDigits.value
    await http.post('/book-libraries', payload)
    newLibName.value = ''
    newLibDigits.value = []
    await loadLibs()
    await refreshEditList()
    ElMessage.success(`图书库「${name}」已创建`)
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '创建失败')
  }
}
async function saveLib(row: any) {
  const name = (row.name || '').trim()
  if (!name) return ElMessage.warning('图书库名称不能为空')
  if (!Array.isArray(row.barcode_digits) || !row.barcode_digits.length) {
    return ElMessage.warning('条码位数至少保留一个')
  }
  try {
    const payload: Record<string, unknown> = { name, note: row.note }
    if (row.barcode_digits_dirty) payload.barcode_digits = row.barcode_digits
    await http.put(`/book-libraries/${row.id}`, payload)
    row.barcode_digits_dirty = false
    ElMessage.success('已保存')
    await loadLibs()
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '保存失败')
  }
}
async function delLib(row: any, index: number) {
  // 删除图书库不可逆；后端在该库仍有记录时会拒绝（400），文案据此说明，避免误导。
  try {
    await ElMessageBox.confirm(
      `确定删除图书库「${row.name}」？删除后不可恢复。` +
      `该库下仍有记录（当前 ${row.record_count ?? 0} 条）时无法删除，请先删除或迁移这些记录。`,
      '删除图书库', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch { return }        // 用户取消
  try {
    await http.delete(`/book-libraries/${row.id}`)
    editList.value.splice(index, 1)
    await loadLibs()
    ElMessage.success('已删除')
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '删除失败')
  }
}

onMounted(async () => {
  await loadLibs()
  await loadFacets()
  await load()
  await nextTick()
  syncScrollHint()
  // 窗口缩放 / 筛选条展开收起导致表格宽度变化时，重算是否可横向滚动
  const el: HTMLElement | undefined = tableRef.value?.$el
  const watchTarget = scrollWrap() ?? el?.parentElement ?? null
  if (watchTarget && typeof ResizeObserver !== 'undefined') {
    scrollObserver = new ResizeObserver(syncScrollHint)
    scrollObserver.observe(watchTarget)
  }
})

onBeforeUnmount(() => {
  scrollObserver?.disconnect()
  scrollObserver = null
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
.rl-w-date { width: 260px; }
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
.bc-copies-arrow { font-size: 10px; line-height: 1; }
.bc-copies-head { display: inline-flex; align-items: center; }
.bc-copies--head {
  position: absolute;
  right: 10px;
  top: 50%;
  transform: translateY(-50%);
  margin-left: 0;
  padding: 0 5px;
  font-size: 11px;
  cursor: pointer;
  transition: background 0.16s var(--ease), color 0.16s var(--ease);
}
.bc-copies--head:hover,
.bc-copies--head.is-active {
  background: color-mix(in srgb, var(--app-accent) 24%, transparent);
  color: var(--app-accent-deep);
}
:deep(.isbn-head-th) { position: relative; }

/* 窄屏：主检索独占一行，条件与操作各自成行，避免按钮被挤到空行右侧 */
@media (max-width: 1360px) {
  .rl-grow { flex: 1 1 100%; }
  .rl-checks { flex: 1 1 100%; }
}

/* 跨页全选时给行加淡底：否则用户看不出"选中的是筛选结果"而不是当前页 */
:deep(.row-selected-all) { background: var(--el-color-warning-light-9); }
.lib-add-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.lib-dialog-hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--muted);
}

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
  font-size: 11px;
  color: var(--faint);
  text-align: right;
}
</style>
