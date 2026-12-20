<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import AppIcon from '../../components/AppIcon.vue'
import BaseModal from '../../components/BaseModal.vue'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import { download, errorMessage, get, post } from '../../lib/api'
import { can } from '../../lib/auth'
import { formatDate } from '../../lib/format'
import { toast, toastError } from '../../lib/toast'
import { libraryState, loadLibraries } from '../../stores/libraries'

interface ClassLoanItem {
  id: number
  holding_id: number
  record_id: number
  barcode: string
  title: string
  call_no: string | null
  status: string
  returned_at: string | null
}

interface ClassLoanOrder {
  id: number
  library_id: number | null
  class_name: string
  note: string | null
  status: 'ACTIVE' | 'RETURNED'
  due_on: string
  loaned_at: string
  returned_at: string | null
  item_count: number
  returned_count: number
  created_by: string
  items?: ClassLoanItem[]
}

type StatusFilter = '' | 'ACTIVE' | 'RETURNED'

const PAGE_SIZE = 50

const list = reactive<{
  items: ClassLoanOrder[]
  page: number
  loading: boolean
  error: string
  hasMore: boolean
}>({ items: [], page: 1, loading: false, error: '', hasMore: false })

const statusFilter = ref<StatusFilter>('')
const detail = ref<ClassLoanOrder | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const returningOrder = ref(false)
const returningItemId = ref<number | null>(null)
const exporting = ref(false)
const confirmReturn = ref<ClassLoanOrder | null>(null)
const confirmItemReturn = ref<ClassLoanItem | null>(null)

const createOpen = ref(false)
const creating = ref(false)
const form = reactive({ class_name: '', due_on: '', note: '', barcodes: '' })

const libraryId = computed(() => libraryState.currentId)
const canWrite = computed(() => can('circulation', 'write'))

const statusLabel = (status: string) => (status === 'ACTIVE' ? '在借' : '已归还')

const MAX_ITEMS = 200
const parsedBarcodes = computed(() => {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of form.barcodes.split(/[\s,，;；]+/)) {
    const barcode = raw.trim()
    if (!barcode || seen.has(barcode)) continue
    seen.add(barcode)
    out.push(barcode)
  }
  // 不在此处静默截断：超限由提交前校验明确报错，避免用户以为 200 册以外的也登记了。
  return out
})
const barcodeOverflow = computed(() => parsedBarcodes.value.length > MAX_ITEMS)

async function loadList() {
  list.loading = true
  list.error = ''
  try {
    const data = await get<{ items: ClassLoanOrder[]; page: number; page_size: number }>(
      '/circulation/class-loans',
      {
        status: statusFilter.value || undefined,
        library_id: libraryId.value || undefined,
        page: list.page,
        page_size: PAGE_SIZE,
      },
    )
    list.items = data.items
    list.hasMore = data.items.length === PAGE_SIZE
  } catch (e) {
    list.error = errorMessage(e)
    list.items = []
  } finally {
    list.loading = false
  }
}

function chooseStatus(status: StatusFilter) {
  if (statusFilter.value === status) return
  statusFilter.value = status
  list.page = 1
  void loadList()
}

function setPage(page: number) {
  list.page = page
  void loadList()
}

async function openDetail(order: ClassLoanOrder) {
  detail.value = order
  detailLoading.value = true
  detailError.value = ''
  try {
    detail.value = await get<ClassLoanOrder>(`/circulation/class-loans/${order.id}`)
  } catch (e) {
    detailError.value = errorMessage(e)
  } finally {
    detailLoading.value = false
  }
}

async function submitCreate() {
  if (creating.value) return
  if (!canWrite.value) {
    toastError('当前账号没有「借还台」的读写权限')
    return
  }
  if (!form.class_name.trim()) {
    toastError('请填写班级 / 图书角名称')
    return
  }
  if (!parsedBarcodes.value.length) {
    toastError('请至少填写一个馆藏条码')
    return
  }
  if (barcodeOverflow.value) {
    toastError(`一张整班借阅单最多 ${MAX_ITEMS} 册，当前识别 ${parsedBarcodes.value.length} 个，请拆分后提交`)
    return
  }
  creating.value = true
  try {
    const order = await post<ClassLoanOrder>('/circulation/class-loans', {
      class_name: form.class_name.trim(),
      barcodes: parsedBarcodes.value,
      due_on: form.due_on || undefined,
      note: form.note.trim() || undefined,
      // 按当前图书库隔离；后端据此拦跨库借出。
      library_id: libraryId.value || undefined,
    })
    toast(`已为「${order.class_name}」登记 ${order.item_count} 册`)
    createOpen.value = false
    form.class_name = ''
    form.due_on = ''
    form.note = ''
    form.barcodes = ''
    void loadList()
    await openDetail(order)
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    creating.value = false
  }
}

async function returnOrder() {
  if (!detail.value || returningOrder.value) return
  if (!canWrite.value) {
    toastError('当前账号没有「借还台」的读写权限')
    return
  }
  returningOrder.value = true
  try {
    detail.value = await post<ClassLoanOrder>(`/circulation/class-loans/${detail.value.id}/return`)
    toast('整班归还完成')
    void loadList()
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    returningOrder.value = false
  }
}

async function returnItem(item: ClassLoanItem) {
  if (!detail.value || returningItemId.value) return
  if (!canWrite.value) {
    toastError('当前账号没有「借还台」的读写权限')
    return
  }
  returningItemId.value = item.id
  try {
    detail.value = await post<ClassLoanOrder>(
      `/circulation/class-loans/${detail.value.id}/items/${item.id}/return`,
    )
    toast(`已归还《${item.title}》`)
    void loadList()
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    returningItemId.value = null
  }
}

async function exportOrder() {
  if (!detail.value || exporting.value) return
  exporting.value = true
  try {
    await download(
      `/circulation/class-loans/${detail.value.id}/export`,
      {},
      `整班借阅清单-${detail.value.class_name}-${detail.value.id}.xlsx`,
    )
  } catch (e) {
    toastError(errorMessage(e))
  } finally {
    exporting.value = false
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
    <div class="page-tools">
      <div>
        <h2>整班借阅</h2>
        <p class="page-tools-note">班级图书角：一次扫一摞、挂在班级名下，可逐册归还或整班归还，清单可导出交材料。</p>
      </div>
      <span class="spacer" />
      <button v-if="canWrite" class="btn btn-primary btn-sm" type="button" @click="createOpen = true">
        <AppIcon name="plus" />新建整班借阅
      </button>
    </div>

    <div class="filter-tabs" role="tablist" aria-label="单据状态">
      <button
        type="button"
        role="tab"
        :aria-selected="statusFilter === ''"
        :class="{ 'is-active': statusFilter === '' }"
        @click="chooseStatus('')"
      >全部</button>
      <button
        type="button"
        role="tab"
        :aria-selected="statusFilter === 'ACTIVE'"
        :class="{ 'is-active': statusFilter === 'ACTIVE' }"
        @click="chooseStatus('ACTIVE')"
      >在借</button>
      <button
        type="button"
        role="tab"
        :aria-selected="statusFilter === 'RETURNED'"
        :class="{ 'is-active': statusFilter === 'RETURNED' }"
        @click="chooseStatus('RETURNED')"
      >已归还</button>
    </div>

    <article class="card">
      <div v-if="list.loading && !list.items.length" class="table-state"><span class="spinner" />正在读取整班借阅单…</div>
      <div v-else-if="list.error" class="table-state" role="alert">{{ list.error }}</div>
      <div v-else-if="!list.items.length" class="empty-state">
        <AppIcon name="books" />
        <strong>当前条件下没有整班借阅单</strong>
        <p>点击右上角「新建整班借阅」开始登记班级图书角。</p>
      </div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th scope="col">单号</th>
              <th scope="col">班级 / 图书角</th>
              <th scope="col" class="num">册数</th>
              <th scope="col">应还日期</th>
              <th scope="col">借出日期</th>
              <th scope="col">状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="order in list.items" :key="order.id">
              <td>#{{ order.id }}</td>
              <td>
                <strong>{{ order.class_name }}</strong>
                <span v-if="order.note" class="row-sub">{{ order.note }}</span>
              </td>
              <td class="num">{{ order.returned_count }}/{{ order.item_count }}</td>
              <td>{{ order.due_on }}</td>
              <td>{{ formatDate(order.loaned_at) }}</td>
              <td><span class="badge" :class="order.status === 'ACTIVE' ? 'badge-neutral' : 'badge-neutral no-dot'">{{ statusLabel(order.status) }}</span></td>
              <td><button class="text-link" type="button" @click="openDetail(order)">查看明细</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="list.items.length" class="table-foot">
        <button class="btn btn-outline btn-sm" type="button" :disabled="list.page <= 1" @click="setPage(list.page - 1)">
          <AppIcon name="chevron-left" />上一页
        </button>
        <span>第 {{ list.page }} 页</span>
        <button class="btn btn-outline btn-sm" type="button" :disabled="!list.hasMore" @click="setPage(list.page + 1)">
          下一页<AppIcon name="chevron-right" />
        </button>
      </div>
    </article>

    <!-- 新建整班借阅单 -->
    <BaseModal :open="createOpen" title="新建整班借阅" subtitle="扫码或手输馆藏条码，一次成单挂在班级名下" :busy="creating" @close="createOpen = false">
      <form class="class-loan-form" @submit.prevent="submitCreate">
        <div class="field">
          <label for="cl-class-name">班级 / 图书角名称</label>
          <input
            id="cl-class-name"
            v-model="form.class_name"
            type="text"
            maxlength="64"
            placeholder="如：三年级1班 图书角"
          />
        </div>
        <div class="field-row">
          <div class="field">
            <label for="cl-due-on">应还日期（缺省今天 + 30 天）</label>
            <input id="cl-due-on" v-model="form.due_on" type="date" />
          </div>
          <div class="field">
            <label for="cl-note">备注（可选）</label>
            <input id="cl-note" v-model="form.note" type="text" maxlength="256" placeholder="图书角 / 漂流书架…" />
          </div>
        </div>
        <div class="field">
          <label for="cl-barcodes">馆藏条码（每行一个，也可用空格 / 逗号分隔；自动去重保序，最多 200 册）</label>
          <textarea
            id="cl-barcodes"
            v-model="form.barcodes"
            rows="6"
            placeholder="BC000001&#10;BC000002&#10;…"
          />
          <span class="field-hint" :class="{ 'is-error': barcodeOverflow }">已识别 {{ parsedBarcodes.length }} 个条码<template v-if="barcodeOverflow">（超过 {{ MAX_ITEMS }} 册上限，请拆分后提交）</template></span>
        </div>
        <div class="modal-actions">
          <button class="btn btn-outline btn-sm" type="button" @click="createOpen = false">取消</button>
          <button class="btn btn-primary btn-sm" type="submit" :disabled="creating">
            {{ creating ? '登记中…' : '登记借阅单' }}
          </button>
        </div>
      </form>
    </BaseModal>

    <!-- 单据详情 -->
    <BaseModal :open="!!detail" :title="detail ? `借阅单 #${detail.id} · ${detail.class_name}` : '借阅单详情'" size="lg" @close="detail = null">
      <div v-if="detailLoading" class="table-state"><span class="spinner" />正在读取明细…</div>
      <div v-else-if="detailError" class="table-state" role="alert">{{ detailError }}</div>
      <div v-else-if="detail" class="class-loan-detail">
        <div class="detail-meta">
          <span>状态：{{ statusLabel(detail.status) }}</span>
          <span>册数：{{ detail.returned_count }}/{{ detail.item_count }}</span>
          <span>应还：{{ detail.due_on }}</span>
          <span>借出：{{ formatDate(detail.loaned_at) }}</span>
          <span>登记人：{{ detail.created_by }}</span>
        </div>

        <div class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th scope="col">条码</th>
                <th scope="col">题名</th>
                <th scope="col">索书号</th>
                <th scope="col">状态</th>
                <th scope="col">归还时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in detail.items || []" :key="item.id">
                <td><span class="code-chip">{{ item.barcode }}</span></td>
                <td>{{ item.title }}</td>
                <td>{{ item.call_no || '—' }}</td>
                <td>{{ statusLabel(item.status) }}</td>
                <td>{{ item.returned_at ? formatDate(item.returned_at) : '—' }}</td>
                <td>
                  <button
                    v-if="item.status === 'ACTIVE' && canWrite"
                    class="btn btn-outline btn-sm"
                    type="button"
                    :disabled="returningItemId === item.id"
                    @click="confirmItemReturn = item"
                  >
                    {{ returningItemId === item.id ? '归还中…' : '归还本册' }}
                  </button>
                  <span v-else-if="item.status === 'RETURNED'" class="row-sub">已还</span>
                  <!-- 只读态下在借册不能显示「已还」：按钮被权限隐藏后，else 分支会误标成已还。 -->
                  <span v-else class="row-sub">在借</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="detail-actions">
          <button
            class="btn btn-outline btn-sm"
            type="button"
            :disabled="exporting"
            @click="exportOrder"
          >
            <AppIcon name="download" />{{ exporting ? '导出中…' : '导出清单' }}
          </button>
          <button
            v-if="detail.status === 'ACTIVE' && canWrite"
            class="btn btn-primary btn-sm"
            type="button"
            :disabled="returningOrder"
            @click="confirmReturn = detail"
          >
            <AppIcon name="check" />{{ returningOrder ? '归还中…' : '整班归还' }}
          </button>
        </div>
      </div>
    </BaseModal>

    <ConfirmDialog
      :open="!!confirmReturn"
      title="整班归还"
      message="将把本单全部在册册置为已还，单据结清。是否继续？"
      confirm-text="整班归还"
      :busy="returningOrder"
      @confirm="returnOrder(); confirmReturn = null"
      @cancel="confirmReturn = null"
    />
    <ConfirmDialog
      :open="!!confirmItemReturn"
      title="归还本册"
      :message="confirmItemReturn ? `确认将《${confirmItemReturn.title}》（${confirmItemReturn.barcode}）标记为已还？` : ''"
      confirm-text="归还本册"
      :busy="!!returningItemId"
      @confirm="confirmItemReturn && returnItem(confirmItemReturn); confirmItemReturn = null"
      @cancel="confirmItemReturn = null"
    />
  </section>
</template>

<style scoped>
.page-tools {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
}

.page-tools h2 {
  font-family: var(--font-serif);
  font-size: 20px;
  color: var(--ink);
}

.page-tools-note {
  margin-top: 3px;
  font-size: 12px;
  color: var(--muted);
}

.filter-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  padding: 4px;
  margin-bottom: 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-soft);
  width: fit-content;
}

.filter-tabs button {
  padding: 6px 14px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  cursor: pointer;
}

.filter-tabs button.is-active {
  background: var(--surface);
  color: var(--text);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}

.row-sub {
  display: block;
  font-size: 12px;
  color: var(--faint);
}

.table-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 18px;
}

.class-loan-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.field label {
  font-size: 12px;
  color: var(--text-secondary);
}

.field input,
.field textarea {
  width: 100%;
}

.field-hint {
  font-size: 12px;
  color: var(--faint);
}

.field-hint.is-error {
  color: var(--danger);
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.detail-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 12px;
  font-size: 12px;
  color: var(--text-secondary);
}

.detail-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.code-chip {
  font-variant-numeric: tabular-nums;
}
</style>
