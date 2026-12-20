<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import BaseModal from '../../components/BaseModal.vue'
import ColumnPicker from '../../components/ColumnPicker.vue'
import PagerBar from '../../components/PagerBar.vue'
import TableState from '../../components/TableState.vue'
import { can } from '../../lib/auth'
import { errorMessage, get, post } from '../../lib/api'
import { formatDate, formatNumber } from '../../lib/format'
import { useColumnPrefs } from '../../lib/useColumnPrefs'
import { useTableOverflow } from '../../lib/useTableOverflow'
import { toast, toastError } from '../../lib/toast'
import { usePagedList } from '../../lib/usePagedList'
import { libraryState, loadLibraries } from '../../stores/libraries'
import { isbnCheckProblem } from '../../legacy/isbnCheck'

interface AcqRow {
  id: number
  library_id: number
  title: string
  author: string | null
  isbn: string | null
  publisher: string | null
  source_type: string
  source_type_label: string
  source_name: string | null
  contact: string | null
  quantity: number
  note: string | null
  stage: string
  stage_label: string
  source_checked: boolean
  source_checked_at: string | null
  source_checked_by: string | null
  source_check_note: string | null
  review_note: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  filed_by: string | null
  filed_at: string | null
  approval_ref: string | null
  created_by: string | null
  created_at: string | null
}

interface AcqList {
  library: { id: number; name: string }
  total: number
  page: number
  page_size: number
  counts: Record<string, number>
  stage_labels: Record<string, string>
  source_labels: Record<string, string>
  items: AcqRow[]
}

const PAGE_SIZE_KEY = 'jianji.acquisitions.pageSize'
const PAGE_SIZES = [10, 20, 50, 100]
const STAGES = ['PROPOSED', 'REVIEWED', 'APPROVED', 'FILED', 'REJECTED'] as const
const SOURCE_TYPES = ['READER', 'TEACHER', 'DONATION', 'PURCHASE'] as const

const route = useRoute()
const router = useRouter()
const canWrite = computed(() => can('circulation', 'write'))
const libraryId = computed(() => libraryState.currentId)

function readPageSize(): number {
  try {
    const raw = Number(localStorage.getItem(PAGE_SIZE_KEY))
    return PAGE_SIZES.includes(raw) ? raw : 20
  } catch {
    return 20
  }
}

const stage = ref<'all' | string>(String(route.query.stage || 'all'))
const sourceType = ref(String(route.query.source_type || ''))
const q = ref(String(route.query.q || ''))
const busy = ref(false)

const { list, load: loadList, setPage, onSearchInput } = usePagedList<AcqRow, AcqList>({
  pageSize: readPageSize(),
  onLoaded: (data) => { meta.value = data },
  fetch: ({ page, pageSize }) => get<AcqList>('/acquisitions', {
    library_id: libraryId.value || undefined,
    stage: stage.value === 'all' ? undefined : stage.value,
    source_type: sourceType.value || undefined,
    q: q.value.trim() || undefined,
    page,
    page_size: pageSize,
  }),
})

// 列显示偏好：主标识列与操作入口锁定，登记时间这类次要列默认收起。
const cols = useColumnPrefs('admin-acquisitions', [
  { key: 'title', label: '题名 / 责任者', locked: true },
  { key: 'source', label: '来源' },
  { key: 'quantity', label: '册数' },
  { key: 'stage', label: '阶段' },
  { key: 'review', label: '审核 / 备案' },
  { key: 'created', label: '登记', defaultHidden: true },
  { key: 'actions', label: '操作', locked: true },
])

// 表格是否真的出现横向滚动条：只在实际溢出时显示滑动提示。
const tableWrap = ref<HTMLElement | null>(null)
const { scrollable: tableScrollable, update: updateTableScrollable } = useTableOverflow(tableWrap)

watch(
  () => [list.items.length, list.page, stage.value, sourceType.value, cols.visibleCount],
  () => nextTick(updateTableScrollable),
)

// 接口返回的阶段/来源字典与计数随首屏一起带回，列表行之外（页签徽标）也要读。
const meta = ref<AcqList | null>(null)
const counts = computed(() => meta.value?.counts || {})
const stageLabels = computed(() => meta.value?.stage_labels || {})
const sourceLabels = computed(() => meta.value?.source_labels || {})

/** 任一筛选条件生效（阶段非「全部」、来源非空、关键词非空）。 */
const hasFilter = computed(() => stage.value !== 'all' || sourceType.value !== '' || q.value.trim() !== '')

/** 把当前筛选回写路由 query：刷新、书签、返回后都能恢复同一口径。 */
function syncQuery() {
  const query: Record<string, string> = {}
  if (stage.value !== 'all') query.stage = stage.value
  if (sourceType.value) query.source_type = sourceType.value
  if (q.value.trim()) query.q = q.value.trim()
  void router.replace({ query })
}

function clearFilters() {
  stage.value = 'all'
  sourceType.value = ''
  q.value = ''
  list.page = 1
  syncQuery()
  void loadList()
}

function stageTone(value: string): string {
  if (value === 'APPROVED' || value === 'FILED') return 'badge-ok'
  if (value === 'REJECTED') return 'badge-neutral'
  if (value === 'REVIEWED') return 'badge-warn'
  return 'badge-neutral'
}

function setStage(next: string) {
  if (stage.value === next) return
  stage.value = next
  list.page = 1
  syncQuery()
  void loadList()
}

function onQInput() {
  syncQuery()
  onSearchInput()
}

function search() {
  list.page = 1
  syncQuery()
  void loadList()
}

function onPageSizeChange(size: number) {
  list.pageSize = size
  list.page = 1
  try { localStorage.setItem(PAGE_SIZE_KEY, String(size)) } catch { /* 隐私模式：仅本次会话生效 */ }
  void loadList()
}

const createOpen = ref(false)
const createError = ref('')
const form = reactive({
  title: '', author: '', isbn: '', publisher: '',
  source_type: 'READER', source_name: '', contact: '',
  quantity: 1, note: '',
})

const actionTarget = ref<{ row: AcqRow; kind: 'REVIEWED' | 'APPROVED' | 'FILED' | 'REJECTED' } | null>(null)
const actionNote = ref('')
const actionRef = ref('')

const checkTarget = ref<AcqRow | null>(null)
const checkNote = ref('')

function openCreate() {
  Object.assign(form, {
    title: '', author: '', isbn: '', publisher: '',
    source_type: 'READER', source_name: '', contact: '',
    quantity: 1, note: '',
  })
  createError.value = ''
  createOpen.value = true
}

async function submitCreate() {
  // 重复提交守卫：保存请求在途时挡掉二次点击，避免登记两条重复荐购。
  if (busy.value) return
  if (!canWrite.value) {
    createError.value = '当前账号没有荐购登记权限'
    return
  }
  if (!form.title.trim()) {
    createError.value = '题名不能为空'
    return
  }
  if (!Number.isInteger(form.quantity) || form.quantity < 1 || form.quantity > 999) {
    createError.value = '册数应为 1–999 的整数'
    return
  }
  const isbn = form.isbn.trim()
  if (isbn) {
    const normalized = isbn.replace(/[^0-9Xx]/g, '')
    if (normalized.length !== 10 && normalized.length !== 13) {
      createError.value = 'ISBN 应为 10 或 13 位数字（末位可为 X）'
      return
    }
    const problem = isbnCheckProblem(isbn)
    if (problem) {
      createError.value = problem.message
      return
    }
  }
  if (form.source_type === 'DONATION' && !form.source_name.trim()) {
    createError.value = '捐赠必须填写捐赠方'
    return
  }
  busy.value = true
  createError.value = ''
  try {
    await post('/acquisitions', {
      library_id: libraryId.value || undefined,
      title: form.title.trim(),
      author: form.author.trim() || undefined,
      isbn: form.isbn.trim() || undefined,
      publisher: form.publisher.trim() || undefined,
      source_type: form.source_type,
      source_name: form.source_name.trim() || undefined,
      contact: form.contact.trim() || undefined,
      quantity: form.quantity,
      note: form.note.trim() || undefined,
    })
    toast('已登记')
    createOpen.value = false
    list.page = 1
    await loadList()
  } catch (e) {
    createError.value = errorMessage(e)
  } finally {
    busy.value = false
  }
}

function startAction(row: AcqRow, kind: 'REVIEWED' | 'APPROVED' | 'FILED' | 'REJECTED') {
  actionTarget.value = { row, kind }
  actionNote.value = ''
  actionRef.value = ''
}

async function submitAction() {
  const target = actionTarget.value
  if (!target || busy.value || !canWrite.value) return
  if (target.kind === 'REJECTED' && !actionNote.value.trim()) {
    toastError('不予采纳必须填写审议意见')
    return
  }
  if (target.kind === 'FILED' && !actionRef.value.trim()) {
    toastError('备案必须填写审批/备案文号')
    return
  }
  busy.value = true
  try {
    await post(`/acquisitions/${target.row.id}/stage`, {
      stage: target.kind,
      note: actionNote.value.trim() || undefined,
      approval_ref: actionRef.value.trim() || undefined,
    })
    toast('阶段已更新')
    actionTarget.value = null
    await loadList()
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    busy.value = false
  }
}

function startCheck(row: AcqRow) {
  checkTarget.value = row
  checkNote.value = row.source_check_note || ''
}

async function submitCheck() {
  const row = checkTarget.value
  if (!row || busy.value || !canWrite.value) return
  busy.value = true
  try {
    await post(`/acquisitions/${row.id}/source-check`, {
      checked: true, note: checkNote.value.trim() || undefined,
    })
    toast('来源审核已记录')
    checkTarget.value = null
    await loadList()
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    busy.value = false
  }
}

watch(libraryId, () => {
  list.page = 1
  void loadList()
})

onMounted(async () => {
  await loadLibraries()
  await loadList()
})
</script>

<template>
  <section class="view">
    <div class="metric-grid">
      <div v-for="key in ['PROPOSED', 'REVIEWED', 'APPROVED', 'FILED']" :key="key" class="metric-card">
        <span class="metric-icon" :class="key === 'FILED' ? 'neutral' : key === 'APPROVED' ? 'blue' : key === 'REVIEWED' ? 'amber' : ''">
          <AppIcon :name="key === 'FILED' ? 'archive' : key === 'APPROVED' ? 'check' : key === 'REVIEWED' ? 'filter' : 'bookmark'" />
        </span>
        <div class="metric-body">
          <div class="metric-label">{{ stageLabels[key] || key }}</div>
          <div class="metric-value">{{ formatNumber(counts[key] || 0) }}<small>条</small></div>
          <div class="metric-meta">
            {{ key === 'PROPOSED' ? '登记待审议' : key === 'REVIEWED' ? '审议待确认' : key === 'APPROVED' ? '确认待备案' : '已完成流程' }}
          </div>
        </div>
      </div>
    </div>

    <article class="data-card">
      <div class="toolbar">
        <div class="input-icon search-field">
          <input v-model="q" class="input" placeholder="搜索题名、责任者、ISBN 或来源" aria-label="搜索荐购记录" autocomplete="off" @input="onQInput" @keydown.enter.prevent="search">
          <AppIcon name="search" />
        </div>
        <select v-model="sourceType" class="select" aria-label="来源类型" @change="search">
          <option value="">全部来源</option>
          <option v-for="key in SOURCE_TYPES" :key="key" :value="key">{{ sourceLabels[key] || key }}</option>
        </select>
        <button class="btn btn-primary btn-sm" type="button" @click="search">查询</button>
        <span v-if="hasFilter" class="filter-chip" role="status">
          <template v-if="stage !== 'all'">
            <span>阶段：{{ stageLabels[stage] || stage }}</span>
            <button type="button" class="filter-chip-remove" aria-label="移除阶段筛选" @click="stage = 'all'; search()">×</button>
          </template>
          <template v-if="sourceType">
            <span>来源：{{ sourceLabels[sourceType] || sourceType }}</span>
            <button type="button" class="filter-chip-remove" aria-label="移除来源筛选" @click="sourceType = ''; search()">×</button>
          </template>
          <template v-if="q.trim()">
            <span>关键词：{{ q.trim() }}</span>
            <button type="button" class="filter-chip-remove" aria-label="移除关键词" @click="q = ''; search()">×</button>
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
        <span class="toolbar-count">共 <strong>{{ formatNumber(list.total) }}</strong> 条</span>
        <button v-if="canWrite" class="btn btn-primary btn-sm" type="button" @click="openCreate">
          <AppIcon name="plus" />登记荐购 / 受赠
        </button>
      </div>

      <div class="tabs card-tabs" role="tablist" aria-label="荐购阶段">
        <button class="tab" type="button" :class="{ 'is-active': stage === 'all' }" @click="setStage('all')">
          全部 <span class="count">{{ formatNumber(list.total) }}</span>
        </button>
        <button v-for="key in STAGES" :key="key" class="tab" type="button"
          :class="{ 'is-active': stage === key }" @click="setStage(key)">
          {{ stageLabels[key] || key }} <span class="count">{{ counts[key] || 0 }}</span>
        </button>
      </div>

      <div v-if="tableScrollable" class="table-scroll-hint" role="status">左右滑动查看完整表格与操作</div>
      <PagerBar :page="list.page" :page-size="list.pageSize" :total="list.total" noun="条"
        :page-sizes="PAGE_SIZES" @update:page="setPage" @update:page-size="onPageSizeChange" />
      <div ref="tableWrap" class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th v-if="cols.isVisible('title')" scope="col">题名 / 责任者</th>
              <th v-if="cols.isVisible('source')" scope="col">来源</th>
              <th v-if="cols.isVisible('quantity')" scope="col" class="num">册数</th>
              <th v-if="cols.isVisible('stage')" scope="col">阶段</th>
              <th v-if="cols.isVisible('review')" scope="col">审核 / 备案</th>
              <th v-if="cols.isVisible('created')" scope="col" class="col-hide-md">登记</th>
              <th v-if="cols.isVisible('actions')" scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-if="list.loading && !list.items.length">
              <tr v-for="i in 5" :key="`sk-${i}`" class="skeleton-row" aria-hidden="true">
                <td :colspan="cols.visibleCount"><div class="skeleton-row-cells">
                  <div v-for="cell in cols.visibleCount" :key="cell" class="skeleton-line" />
                </div></td>
              </tr>
            </template>
            <TableState v-else-if="list.error || !list.items.length"
                        :colspan="cols.visibleCount" :list="list" loading-text="正在读取荐购记录…"
                        empty="当前条件下没有荐购/受赠记录"
                        :empty-kind="hasFilter ? 'filter' : 'data'"
                        :retry="loadList">
              <template #empty-action>
                <button v-if="hasFilter" class="btn btn-outline btn-sm" type="button" @click="clearFilters">清除筛选</button>
                <button v-else-if="canWrite" class="btn btn-primary btn-sm" type="button" @click="openCreate">
                  <AppIcon name="plus" />登记荐购 / 受赠
                </button>
              </template>
            </TableState>
            <template v-else>
              <tr v-for="row in list.items" :key="row.id">
                <td v-if="cols.isVisible('title')">
                  <div class="cell-main">{{ row.title }}</div>
                  <div class="cell-sub">{{ row.author || '—' }}<template v-if="row.isbn"> · {{ row.isbn }}</template></div>
                  <div v-if="row.note" class="cell-sub">{{ row.note }}</div>
                </td>
                <td v-if="cols.isVisible('source')">
                  <div class="cell-main source-cell-main">{{ row.source_type_label }}</div>
                  <div class="cell-sub">{{ row.source_name || '—' }}</div>
                </td>
                <td v-if="cols.isVisible('quantity')" class="num">{{ row.quantity }}</td>
                <td v-if="cols.isVisible('stage')">
                  <span class="badge no-dot" :class="stageTone(row.stage)">{{ row.stage_label }}</span>
                  <div v-if="row.review_note" class="cell-sub cell-sub-gap">{{ row.review_note }}</div>
                </td>
                <td v-if="cols.isVisible('review')">
                  <template v-if="row.source_type === 'DONATION'">
                    <span class="status-text" :class="row.source_checked ? 'ok' : 'danger'">
                      <span class="dot" />{{ row.source_checked ? '来源已审核' : '来源未审核' }}
                    </span>
                    <div v-if="row.source_checked_at" class="cell-sub">{{ formatDate(row.source_checked_at) }} · {{ row.source_checked_by || '—' }}</div>
                  </template>
                  <div v-else class="cell-sub">非捐赠</div>
                  <div v-if="row.approval_ref" class="cell-sub">文号：{{ row.approval_ref }}</div>
                  <div v-if="row.reviewed_at" class="cell-sub">{{ formatDate(row.reviewed_at) }} · {{ row.reviewed_by || '—' }}</div>
                  <div v-if="row.filed_at" class="cell-sub">备案：{{ formatDate(row.filed_at) }} · {{ row.filed_by || '—' }}</div>
                </td>
                <td v-if="cols.isVisible('created')">
                  <div class="cell-sub">{{ formatDate(row.created_at) || '—' }}</div>
                  <div class="cell-sub">{{ row.created_by || '—' }}</div>
                </td>
                <td v-if="cols.isVisible('actions')">
                  <div v-if="canWrite" class="row-actions">
                    <button v-if="row.source_type === 'DONATION' && !row.source_checked && row.stage !== 'FILED' && row.stage !== 'REJECTED'"
                      class="text-link" type="button" :disabled="busy" @click="startCheck(row)">来源审核</button>
                    <button v-if="row.stage === 'PROPOSED'" class="text-link" type="button" :disabled="busy"
                      @click="startAction(row, 'REVIEWED')">送审</button>
                    <button v-if="row.stage === 'REVIEWED'" class="text-link" type="button" :disabled="busy"
                      @click="startAction(row, 'APPROVED')">确认</button>
                    <button v-if="row.stage === 'APPROVED'" class="text-link" type="button" :disabled="busy"
                      @click="startAction(row, 'FILED')">备案</button>
                    <button v-if="row.stage === 'PROPOSED' || row.stage === 'REVIEWED'" class="text-link danger"
                      type="button" :disabled="busy" @click="startAction(row, 'REJECTED')">不予采纳</button>
                  </div>
                  <span v-else class="cell-sub">只读</span>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <div class="table-pager-bottom">
        <PagerBar
          :page="list.page"
          :page-size="list.pageSize"
          :total="list.total"
          noun="条"
          compact
          aria-label="表格底部分页"
          @update:page="setPage"
        />
      </div>

      <p class="field-note table-footnote">
        荐购/受赠登记不是采购单，也不产生书目或馆藏。捐赠须先通过来源审核才能确认；不得冒用官方推荐或指定名义。
      </p>
    </article>

    <BaseModal :open="createOpen" title="登记荐购 / 受赠" subtitle="来源与流程记录会进入台账" @close="createOpen = false">
      <div class="auth-form auth-form-gap">
        <div class="field">
          <label for="acq-title">题名</label>
          <input id="acq-title" v-model="form.title" class="input" placeholder="必填" @input="createError = ''">
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="acq-author">责任者</label>
            <input id="acq-author" v-model="form.author" class="input">
          </div>
          <div class="field">
            <label for="acq-isbn">ISBN</label>
            <input id="acq-isbn" v-model="form.isbn" class="input">
          </div>
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="acq-publisher">出版者</label>
            <input id="acq-publisher" v-model="form.publisher" class="input">
          </div>
          <div class="field">
            <label for="acq-quantity">册数</label>
            <input id="acq-quantity" v-model.number="form.quantity" class="input" type="number" min="1" max="999">
          </div>
        </div>
        <div class="form-grid">
          <div class="field">
            <label for="acq-source">来源</label>
            <select id="acq-source" v-model="form.source_type" class="select">
              <option v-for="key in SOURCE_TYPES" :key="key" :value="key">{{ sourceLabels[key] || key }}</option>
            </select>
          </div>
          <div class="field">
            <label for="acq-source-name">{{ form.source_type === 'DONATION' ? '捐赠方' : '推荐人 / 来源' }}</label>
            <input id="acq-source-name" v-model="form.source_name" class="input" :placeholder="form.source_type === 'DONATION' ? '必填' : '选填'">
          </div>
        </div>
        <div class="field">
          <label for="acq-note">说明</label>
          <textarea id="acq-note" v-model="form.note" class="input" rows="3" />
        </div>
        <p v-if="createError" class="field-note is-error">{{ createError }}</p>
      </div>
      <template #footer>
        <button class="btn btn-ghost" type="button" @click="createOpen = false">取消</button>
        <button class="btn btn-primary" type="button" :disabled="busy" @click="submitCreate">
          {{ busy ? '保存中…' : '登记' }}
        </button>
      </template>
    </BaseModal>

    <BaseModal
      :open="Boolean(actionTarget)"
      :title="actionTarget?.kind === 'REJECTED' ? '不予采纳' : actionTarget?.kind === 'FILED' ? '备案' : actionTarget?.kind === 'APPROVED' ? '确认荐购' : '送交审议'"
      :subtitle="actionTarget?.row.title || ''"
      size="sm"
      @close="actionTarget = null"
    >
      <div class="auth-form auth-form-gap">
        <div v-if="actionTarget?.kind === 'FILED'" class="field">
          <label for="acq-ref">审批 / 备案文号</label>
          <input id="acq-ref" v-model="actionRef" class="input" placeholder="例：校图〔2026〕3号">
        </div>
        <div class="field">
          <label for="acq-action-note">{{ actionTarget?.kind === 'REJECTED' ? '审议意见' : '备注' }}</label>
          <textarea id="acq-action-note" v-model="actionNote" class="input" rows="3"
            :placeholder="actionTarget?.kind === 'REJECTED' ? '必填' : '选填'" />
        </div>
      </div>
      <template #footer>
        <button class="btn btn-ghost" type="button" @click="actionTarget = null">取消</button>
        <button class="btn btn-primary" type="button" :disabled="busy" @click="submitAction">
          {{ busy ? '处理中…' : '确认' }}
        </button>
      </template>
    </BaseModal>

    <BaseModal
      :open="Boolean(checkTarget)"
      title="捐赠来源审核"
      :subtitle="checkTarget ? `${checkTarget.title} · ${checkTarget.source_name || '未填捐赠方'}` : ''"
      size="sm"
      @close="checkTarget = null"
    >
      <div class="auth-form auth-form-gap">
        <p class="field-note">确认来源正规、未发现负面清单问题；审核通过后该捐赠才能进入确认/备案。</p>
        <div class="field">
          <label for="acq-check-note">审核说明</label>
          <textarea id="acq-check-note" v-model="checkNote" class="input" rows="3" placeholder="选填：来源渠道、审核依据" />
        </div>
      </div>
      <template #footer>
        <button class="btn btn-ghost" type="button" @click="checkTarget = null">取消</button>
        <button class="btn btn-primary" type="button" :disabled="busy" @click="submitCheck">
          {{ busy ? '保存中…' : '确认审核通过' }}
        </button>
      </template>
    </BaseModal>
  </section>
</template>

<style scoped>
.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
@media (max-width: 640px) { .form-grid { grid-template-columns: 1fr; } }
.table th.num, .table td.num { text-align: right; }
.filter-chip {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 10px;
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
.auth-form-gap { gap: 14px; }
.source-cell-main { font-size: var(--font-size-sm); }
.cell-sub-gap { margin-top: 4px; }
.table-footnote { margin: 12px 18px 16px; }
.table-pager-bottom .table-foot {
  border-top: 1px solid var(--line);
  border-bottom: 0;
}
@media (max-width: 1024px) {
  .toolbar { gap: 8px; }
  .toolbar .search-field { flex: 1 1 200px; }
}
@media (max-width: 760px) {
  .filter-chip { height: auto; padding: 6px 10px; }
  .toolbar-count { display: none; }
}
</style>
