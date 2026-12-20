<script setup lang="ts">
import { computed, ref } from 'vue'
import AppIcon from '../components/AppIcon.vue'
import { errorMessage, readerPost } from '../lib/api'
import { formatDate } from '../lib/format'
import { toast, toastError } from '../lib/toast'

interface PortalLoan {
  id: number
  reader_id: number
  holding_id: number
  record_id: number
  barcode: string
  title: string | null
  status: string
  due_on: string | null
  returned_at: string | null
  fine_amount: number | null
  fine_status: string | null
}

interface BorrowResult { loan: PortalLoan }
interface ReturnResult { loan: PortalLoan; overdue: boolean }

interface ResultEntry {
  kind: 'borrow' | 'return'
  barcode: string
  title: string | null
  due_on: string | null
  status: string
  overdue: boolean
  error: string
}

const barcode = ref('')
const busy = ref<'borrow' | 'return' | null>(null)
const results = ref<ResultEntry[]>([])

const canSubmit = computed(() => barcode.value.trim().length > 0 && !busy.value)

function normalize(): string {
  return barcode.value.trim()
}

async function borrow() {
  if (busy.value) return
  const code = normalize()
  if (!code) {
    toastError('请输入馆藏条码')
    return
  }
  busy.value = 'borrow'
  try {
    const data = await readerPost<BorrowResult>('/portal/loans', { barcode: code })
    const loan = data.loan
    results.value.unshift({
      kind: 'borrow',
      barcode: loan.barcode || code,
      title: loan.title,
      due_on: loan.due_on,
      status: loan.status,
      overdue: false,
      error: '',
    })
    toast(`借出《${loan.title || '未题名'}》，应还 ${loan.due_on || '—'}`)
    barcode.value = ''
  } catch (e) {
    const message = errorMessage(e)
    results.value.unshift({
      kind: 'borrow', barcode: code, title: null, due_on: null,
      status: '', overdue: false, error: message,
    })
    toastError(message)
  } finally {
    busy.value = null
  }
}

async function giveBack() {
  if (busy.value) return
  const code = normalize()
  if (!code) {
    toastError('请输入馆藏条码')
    return
  }
  busy.value = 'return'
  try {
    const data = await readerPost<ReturnResult>('/portal/returns', { barcode: code })
    const loan = data.loan
    results.value.unshift({
      kind: 'return',
      barcode: loan.barcode || code,
      title: loan.title,
      due_on: loan.due_on,
      status: loan.status,
      overdue: !!data.overdue,
      error: '',
    })
    toast(data.overdue ? '归还完成：该书已逾期，可能产生罚款' : '归还完成')
    barcode.value = ''
  } catch (e) {
    const message = errorMessage(e)
    results.value.unshift({
      kind: 'return', barcode: code, title: null, due_on: null,
      status: '', overdue: false, error: message,
    })
    toastError(message)
  } finally {
    busy.value = null
  }
}

function onKeydown(event: KeyboardEvent) {
  // IME 组词 / 候选选中阶段不触发回车提交，避免中文输入法把上屏误当成扫码确认
  if (event.isComposing) return
  if (event.key === 'Enter') void borrow()
}
</script>

<template>
  <div class="reader-view">
    <header class="reader-page-head">
      <div>
        <h1>自助借还</h1>
        <p>扫码或输入馆藏条码，一键借书 / 还书；规则与馆员台一致。</p>
      </div>
    </header>

    <section class="reader-panel self-service-panel">
      <div class="self-service-input">
        <AppIcon name="scan" :size="18" />
        <input
          v-model="barcode"
          class="input"
          type="text"
          placeholder="扫描或输入馆藏条码"
          aria-label="馆藏条码"
          @keydown="onKeydown"
        />
      </div>
      <div class="self-service-actions">
        <button class="btn btn-primary" type="button" :disabled="!canSubmit" @click="borrow">
          <AppIcon name="arrow-up" />{{ busy === 'borrow' ? '借出中…' : '借书' }}
        </button>
        <button class="btn btn-outline" type="button" :disabled="!canSubmit" @click="giveBack">
          <AppIcon name="arrow-down" />{{ busy === 'return' ? '归还中…' : '还书' }}
        </button>
      </div>
      <p class="self-service-hint">回车默认借书；还书只归还挂在你名下的在册册。</p>
    </section>

    <section class="reader-panel" style="margin-top: 14px">
      <h2 class="self-service-title">本次操作记录</h2>
      <div v-if="!results.length" class="reader-empty" role="status">
        <AppIcon name="books" />
        <strong>还没有操作记录</strong>
        <p>借出与归还会按时间倒序显示在这里。</p>
      </div>
      <div v-else class="self-service-results">
        <article v-for="(item, index) in results" :key="`${item.barcode}-${index}`" class="self-service-result">
          <span class="self-service-kind" :class="item.kind">{{ item.kind === 'borrow' ? '借' : '还' }}</span>
          <div class="self-service-main">
            <strong>{{ item.title || '未知题名' }}</strong>
            <span>{{ item.barcode }}<template v-if="item.due_on"> · 应还 {{ item.due_on }}</template></span>
          </div>
          <div class="self-service-state">
            <span v-if="item.error" class="is-danger">{{ item.error }}</span>
            <span v-else-if="item.kind === 'return' && item.overdue" class="is-danger">归还时已逾期</span>
            <span v-else>{{ item.kind === 'borrow' ? `借出成功 · ${formatDate(item.due_on) || '—'}` : '归还成功' }}</span>
          </div>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.self-service-panel {
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.self-service-input {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-tertiary);
}

.self-service-input .input {
  flex: 1;
}

.self-service-actions {
  display: flex;
  gap: 10px;
}

.self-service-hint {
  font-size: 12px;
  color: var(--muted);
}

.self-service-title {
  font-size: 15px;
  margin-bottom: 10px;
}

.self-service-results {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.self-service-result {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
}

.self-service-kind {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  font-size: 13px;
  font-weight: 600;
}

.self-service-kind.borrow {
  background: var(--primary-soft, rgba(23, 94, 84, 0.12));
  color: var(--primary);
}

.self-service-kind.return {
  background: var(--surface-soft);
  color: var(--text-secondary);
}

.self-service-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.self-service-main strong {
  font-size: 13px;
}

.self-service-main span {
  font-size: 12px;
  color: var(--muted);
}

.self-service-state {
  font-size: 12px;
  color: var(--text-secondary);
}

.is-danger {
  color: var(--danger);
}
</style>
