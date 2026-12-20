<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { download, errorMessage, get } from '../../lib/api'
import { formatNumber } from '../../lib/format'
import { toastError } from '../../lib/toast'
import { libraryState, loadLibraries, setCurrentLibrary } from '../../stores/libraries'
import AppIcon from '../../components/AppIcon.vue'

/**
 * PRD-01 达标评估报表（/admin/assessment）。
 * 数据来自 GET /api/stats/assessment，导出走 GET /api/stats/assessment/export。
 * 后端响应未声明 Pydantic schema，这里按 docs/backend-assessment-report.md 自声明接口形状。
 */
interface MetricPart {
  [key: string]: number | undefined
}

interface AssessmentMetric {
  label: string
  value: number | null
  unit: string
  numerator: MetricPart
  denominator: MetricPart
  definition: string
}

interface AssessmentClassRow {
  key: string
  label: string
  titles: number
  copies: number
  percent: number
}

interface AssessmentReport {
  year: number
  library_id: number | null
  generated_at: string
  window: { start: string; end: string }
  counts: Record<string, number | undefined>
  metrics: Record<string, AssessmentMetric>
  class_share: { total_copies: number; rows: AssessmentClassRow[] }
  definitions: Record<string, string>
}

/** 指标展示顺序（与后端 DEFINITIONS 口径一致）。 */
const METRIC_ORDER = [
  'copies_per_reader',
  'new_copies_year',
  'circulation_rate',
  'reader_borrow_rate',
  'copies_per_reader_loan',
  'withdrawal_rate',
] as const

const COUNT_LABELS: Record<string, string> = {
  stock_copies: '在架馆藏册数',
  active_readers: '在册读者数',
  titles: '书目种数',
  new_copies_year: '年度新增册数',
  loans_year: '年度借出册次',
  borrowers_year: '年度借阅读者数',
  withdrawn_year: '年度剔旧册数',
  lost_year: '年度遗失册数',
  stock_begin_approx: '年初馆藏近似册数',
}

const currentYear = new Date().getFullYear()
const year = ref(currentYear)
const yearOptions = computed(() => Array.from({ length: 6 }, (_, i) => currentYear - i))

const report = ref<AssessmentReport | null>(null)
const loading = ref(false)
const error = ref('')
const exportBusy = ref(false)

const libraryName = computed(() =>
  libraryState.items.find((item) => item.id === libraryState.currentId)?.name || '全部图书库',
)

const metrics = computed(() =>
  METRIC_ORDER
    .filter((key) => report.value?.metrics[key])
    .map((key) => ({ key, ...report.value!.metrics[key] })),
)

const windowLabel = computed(() => {
  const w = report.value?.window
  if (!w) return '—'
  return `${w.start.slice(0, 10)} 至 ${w.end.slice(0, 10)}`
})

function onLibraryChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  // 切库统一走 currentId 监听刷新，避免这里再手动触发一次重复请求
  setCurrentLibrary(value ? Number(value) : null)
}

/** 指标值展示：比例型（unit=比例）按百分比 ×100；册数按整数；其余保留两位小数。 */
function formatMetric(metric: AssessmentMetric): string {
  if (metric.value === null || metric.value === undefined) return '—'
  if (metric.unit === '比例') return `${(metric.value * 100).toFixed(1)}%`
  if (metric.unit === '册') return formatNumber(metric.value)
  return metric.value.toFixed(2)
}

function numDenText(part: MetricPart): string {
  const entries = Object.entries(part).filter(([, v]) => typeof v === 'number')
  if (!entries.length) return '—'
  return entries
    .map(([key, v]) => `${formatNumber(v)} ${COUNT_LABELS[key] ?? key}`)
    .join('、')
}

type ShareSort = 'none' | 'desc' | 'asc'
const shareSort = ref<ShareSort>('none')

const shareRows = computed(() => {
  const rows = [...(report.value?.class_share.rows ?? [])]
  if (shareSort.value === 'desc') rows.sort((a, b) => b.percent - a.percent)
  else if (shareSort.value === 'asc') rows.sort((a, b) => a.percent - b.percent)
  return rows
})

function toggleShareSort() {
  shareSort.value = shareSort.value === 'none' ? 'desc' : shareSort.value === 'desc' ? 'asc' : 'none'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    report.value = await get<AssessmentReport>('/stats/assessment', {
      year: year.value,
      library_id: libraryState.currentId || undefined,
    })
  } catch (e) {
    error.value = errorMessage(e)
    // 已有报表时旧数据仍在屏上，错误只进 error 会被模板隐藏，这里同时弹 toast 兜底
    if (report.value) toastError(error.value)
  } finally {
    loading.value = false
  }
}

async function exportExcel() {
  if (exportBusy.value) return
  exportBusy.value = true
  try {
    await download(
      '/stats/assessment/export',
      {
        year: year.value,
        library_id: libraryState.currentId || undefined,
      },
      `达标评估报表-${year.value}年.xlsx`,
    )
  } catch (e) {
    error.value = errorMessage(e)
    // 导出失败不得静默吞掉：屏上已有报表时模板不展示错误条，走 toast 兜底提示
    toastError(error.value)
  } finally {
    exportBusy.value = false
  }
}

watch(year, () => void load())
// 全局库切换（外壳切换器）也要刷新报表，否则标题变了数据仍是旧库
watch(() => libraryState.currentId, () => void load())

onMounted(async () => {
  await loadLibraries()
  await load()
})
</script>

<template>
  <section class="view assessment-view">
    <div v-if="error && !report" class="card dash-error">
      <span class="error-icon"><AppIcon name="alert" /></span>
      <strong>无法读取达标评估报表</strong>
      <p>{{ error }}</p>
      <button class="btn btn-primary btn-sm" type="button" @click="load">重新加载</button>
    </div>

    <template v-else>
      <section class="assessment-banner">
        <div class="assessment-banner-head">
          <div>
            <span class="assessment-eyebrow">ASSESSMENT REPORT · {{ libraryName }}</span>
            <h2>达标评估报表</h2>
            <p>统计窗口：{{ windowLabel }}；指标口径与分子分母见卡片附注，可导出 Excel 交材料。</p>
          </div>
          <div class="assessment-banner-actions">
            <label class="assessment-filter">
              <span>年度</span>
              <select v-model.number="year" class="select" aria-label="统计年度">
                <option v-for="y in yearOptions" :key="y" :value="y">{{ y }} 年</option>
              </select>
            </label>
            <label class="assessment-filter">
              <span>图书库</span>
              <select :value="libraryState.currentId ?? ''" class="select" aria-label="图书库" @change="onLibraryChange">
                <option value="">全部图书库</option>
                <option v-for="lib in libraryState.items" :key="lib.id" :value="lib.id">{{ lib.name }}</option>
              </select>
            </label>
            <button class="btn btn-primary btn-sm" type="button" :disabled="exportBusy" @click="exportExcel">
              <AppIcon name="download" />{{ exportBusy ? '导出中…' : '导出 Excel' }}
            </button>
          </div>
        </div>

        <div v-if="loading && !report" class="assessment-skeleton">
          <span v-for="i in 6" :key="i" class="skeleton" style="height: 132px" />
        </div>
        <div v-else class="assessment-kpis">
          <article v-for="metric in metrics" :key="metric.key" class="assessment-kpi">
            <div class="assessment-kpi-head">
              <span class="assessment-kpi-label">{{ metric.label }}</span>
              <span class="assessment-tip" :title="metric.definition" aria-label="口径说明">?</span>
            </div>
            <strong class="assessment-kpi-value">{{ formatMetric(metric) }}<small>{{ metric.unit }}</small></strong>
            <div class="assessment-kpi-numden">分子：{{ numDenText(metric.numerator) }}</div>
            <div class="assessment-kpi-numden">分母：{{ numDenText(metric.denominator) }}</div>
          </article>
        </div>
      </section>

      <article class="card">
        <div class="card-head">
          <div>
            <div class="card-title">分类占比</div>
            <div class="card-sub">在架馆藏按中图法一级大类归并；占比 = 该大类册数 ÷ 在架总册数。</div>
          </div>
          <span class="badge badge-neutral no-dot">{{ shareRows.length }} 类 · {{ formatNumber(report?.class_share.total_copies) }} 册</span>
        </div>
        <div v-if="loading && !report" class="assessment-skeleton">
          <span class="skeleton" style="height: 240px" />
        </div>
        <div v-else-if="!shareRows.length" class="table-state">当前条件下没有分类占比数据</div>
        <div v-else class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th scope="col">大类</th>
                <th scope="col" class="num">种数</th>
                <th scope="col" class="num">册数</th>
                <th scope="col" class="num">
                  <button type="button" class="assessment-sort-btn" :aria-pressed="shareSort !== 'none'" @click="toggleShareSort">
                    占比<span class="assessment-sort-mark">{{ shareSort === 'desc' ? '↓' : shareSort === 'asc' ? '↑' : '·' }}</span>
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in shareRows" :key="row.key">
                <td>
                  <span class="assessment-class-label">{{ row.label }}</span>
                  <span class="assessment-class-key">{{ row.key }}</span>
                </td>
                <td class="num">{{ formatNumber(row.titles) }}</td>
                <td class="num">{{ formatNumber(row.copies) }}</td>
                <td class="num">
                  <div class="assessment-share-cell">
                    <span class="assessment-share-track"><span class="assessment-share-fill" :style="{ width: `${row.percent}%` }" /></span>
                    <span class="assessment-share-value">{{ row.percent.toFixed(1) }}%</span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <article class="card assessment-notes">
        <div class="card-head">
          <div>
            <div class="card-title">口径附注</div>
            <div class="card-sub">以下口径与指标卡片、Excel 导出保持一致。</div>
          </div>
        </div>
        <ul class="assessment-notes-list">
          <li v-for="(text, key) in report?.definitions ?? {}" :key="key">{{ text }}</li>
        </ul>
        <p v-if="(report?.counts.lost_year ?? 0) > 0" class="assessment-note-line">
          年度遗失 {{ formatNumber(report?.counts.lost_year) }} 册单列备查，不计入剔旧率分子；年初馆藏按「当前在架 + 本年剔旧 + 本年遗失」近似。
        </p>
      </article>
    </template>
  </section>
</template>

<style scoped>
.assessment-banner {
  position: relative;
  overflow: hidden;
  padding: 26px 28px 20px;
  border-radius: calc(var(--radius) + 2px);
  color: #f4f2e8;
  background:
    radial-gradient(720px 340px at 88% -24%, rgba(228, 162, 63, 0.24), transparent 62%),
    linear-gradient(132deg, #174f47 0%, #0d3b35 58%, #123f39 100%);
}

.assessment-banner-head {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 20px;
}

.assessment-eyebrow {
  font-size: var(--font-size-xs);
  font-weight: 600;
  letter-spacing: 0.16em;
  color: rgba(247, 245, 236, 0.5);
  text-transform: uppercase;
}

.assessment-banner h2 {
  margin-top: 8px;
  font-family: var(--font-serif);
  font-size: 26px;
  font-weight: 600;
  letter-spacing: var(--letter-spacing-normal);
  color: #f7f5ec;
}

.assessment-banner-head p {
  margin-top: 7px;
  max-width: 560px;
  font-size: var(--font-size-xs);
  line-height: 1.7;
  color: rgba(247, 245, 236, 0.85);
}

.assessment-banner-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  flex: none;
}

.assessment-banner .btn-primary {
  background: var(--accent);
  color: #2e230f;
}

.assessment-filter {
  display: flex;
  align-items: center;
  flex: none;
  gap: 6px;
  font-size: var(--font-size-xs);
  color: rgba(247, 245, 236, 0.75);
  white-space: nowrap;
}

.assessment-filter .select {
  width: auto;
  min-width: 110px;
  background: rgba(247, 245, 236, 0.1);
  border-color: rgba(247, 245, 236, 0.26);
  color: #f7f5ec;
}

.assessment-filter .select option {
  color: var(--ink);
  background: var(--surface, #fff);
}

.assessment-skeleton {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 16px;
  margin-top: 24px;
  padding-top: 18px;
}

.assessment-kpis {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 16px;
  margin-top: 24px;
  padding-top: 18px;
  border-top: 1px solid rgba(247, 245, 236, 0.14);
}

.assessment-kpi {
  padding: 0 16px;
  border-left: 1px solid rgba(247, 245, 236, 0.1);
}

.assessment-kpi:first-child {
  padding-left: 0;
  border-left: 0;
}

.assessment-kpi-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.assessment-kpi-label {
  font-size: var(--font-size-xs);
  letter-spacing: 0.05em;
  color: rgba(247, 245, 236, 0.55);
}

.assessment-tip {
  display: inline-grid;
  place-items: center;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  font-size: var(--font-size-xs);
  color: rgba(247, 245, 236, 0.55);
  border: 1px solid rgba(247, 245, 236, 0.3);
  cursor: help;
}

.assessment-kpi-value {
  display: block;
  margin-top: 6px;
  font-family: var(--font-serif);
  font-size: 26px;
  font-weight: 600;
  line-height: 1.15;
  color: #f7f5ec;
  font-variant-numeric: tabular-nums;
}

.assessment-kpi-value small {
  margin-left: 4px;
  font-family: var(--font-sans, sans-serif);
  font-size: var(--font-size-xs);
  font-weight: 400;
  color: rgba(247, 245, 236, 0.5);
}

.assessment-kpi-numden {
  margin-top: 4px;
  font-size: var(--font-size-xs);
  line-height: 1.5;
  color: rgba(247, 245, 236, 0.42);
}

.assessment-sort-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.assessment-sort-mark {
  font-size: var(--font-size-xs);
  color: var(--muted);
}

.assessment-class-label {
  font-weight: 500;
}

.assessment-class-key {
  margin-left: 8px;
  font-size: var(--font-size-xs);
  color: var(--faint);
}

.assessment-share-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  justify-content: flex-end;
}

.assessment-share-track {
  width: 96px;
  height: 6px;
  border-radius: 3px;
  background: var(--surface-soft);
  overflow: hidden;
}

.assessment-share-fill {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--primary);
}

.assessment-share-value {
  min-width: 52px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.assessment-notes-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding-left: 18px;
}

.assessment-notes-list li {
  font-size: 12px;
  line-height: 1.7;
  color: var(--muted);
}

.assessment-note-line {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
  font-size: 12px;
  line-height: 1.7;
  color: var(--muted);
}

@media (max-width: 1100px) {
  .assessment-kpis,
  .assessment-skeleton {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .assessment-banner-head {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
  }

  .assessment-kpis,
  .assessment-skeleton {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .table-wrap {
    overflow-x: auto;
  }
}

/* 1080P 桌面紧凑档：压横幅与指标区高度，让分类占比表完整进入首屏 */
@media (min-width: 1241px) and (max-height: 1080px) {
  .assessment-banner { padding: 13px 20px 11px; }
  .assessment-banner h2 { margin-top: 4px; font-size: 21px; }
  .assessment-banner-head p { margin-top: 3px; line-height: 1.55; }
  .assessment-banner .btn { height: 32px; padding: 0 12px; }
  .assessment-filter .select { height: 32px; }
  .assessment-kpis,
  .assessment-skeleton { gap: 12px; margin-top: 10px; padding-top: 10px; }
  .assessment-kpi { padding: 0 12px; }
  .assessment-kpi-value { margin-top: 2px; font-size: 23px; }
  .assessment-kpi-numden { margin-top: 1px; line-height: 1.4; }
  .assessment-share-track { width: 80px; }
  .assessment-notes-list { gap: 6px; }
  .assessment-note-line { margin-top: 6px; padding-top: 6px; }
}
</style>
