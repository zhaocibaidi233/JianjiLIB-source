<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import { scrollElementToTop } from '../lib/scroll'

const props = defineProps<{
  page: number
  pageSize: number
  total: number
  noun?: string
  /** 传入可选档位（如 [10, 20, 50, 100]）即显示每页条数选择器；不传保持旧行为 */
  pageSizes?: number[]
  /** 紧凑模式：只显示区间统计 + 页码，不渲染每页条数选择（用于表格下方重复出现的分页栏） */
  compact?: boolean
  /** 无障碍名称：同一页面出现两个分页栏时用于区分 */
  ariaLabel?: string
}>()

const emit = defineEmits<{
  'update:page': [page: number]
  'update:pageSize': [pageSize: number]
}>()

const rootEl = ref<HTMLElement | null>(null)

/** 计数单位。前后两处共用同一个 noun，避免「第 1–20 条，共 80 种图书」这类量词混用。 */
const unit = computed(() => props.noun || '条')
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
const from = computed(() => (props.total === 0 ? 0 : (props.page - 1) * props.pageSize + 1))
const to = computed(() => Math.min(props.total, props.page * props.pageSize))
const showSizePicker = computed(() => !props.compact && !!props.pageSizes?.length)

const visible = computed<Array<number | '…'>>(() => {
  const total = pages.value
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1)
  const current = props.page
  const rows: Array<number | '…'> = [1]
  if (current > 4) rows.push('…')
  const start = Math.max(2, current - 1)
  const end = Math.min(total - 1, current + 1)
  for (let i = start; i <= end; i += 1) rows.push(i)
  if (current < total - 3) rows.push('…')
  rows.push(total)
  return rows
})

function go(page: number) {
  if (page < 1 || page > pages.value || page === props.page) return
  emit('update:page', page)
  // 翻页后把**分页栏自己**滚到视口顶（右侧紧接新内容）。
  // 分页栏在列表上方，滚到它等于"从新一页的开头看起"；用户若已滚到列表深处，
  // 点不了它，所以这里只在能点到的场景生效，不做额外跳转。
  scrollElementToTop(rootEl.value)
}

// 总条数变少（筛选 / 撤销后）当前页可能超出末页：自动回收到末页，避免停在空页
watch(
  () => [pages.value, props.page] as const,
  ([pageCount, current]) => {
    if (current > pageCount) emit('update:page', pageCount)
  },
)

function onSizeChange(event: Event) {
  const next = Number((event.target as HTMLSelectElement).value)
  if (!Number.isFinite(next) || next <= 0 || next === props.pageSize) return
  emit('update:pageSize', next)
}
</script>

<template>
  <div ref="rootEl" class="table-foot">
    <span v-if="total">第 {{ from }}–{{ to }} {{ unit }}，共 {{ total }} {{ unit }}</span>
    <span v-else>共 0 {{ unit }}</span>
    <label v-if="showSizePicker" class="pager-size">
      <span class="pager-size-label">每页</span>
      <select :value="pageSize" aria-label="每页显示条数" @change="onSizeChange">
        <option v-for="size in pageSizes" :key="size" :value="size">{{ size }}</option>
      </select>
      <span class="pager-size-label">条</span>
    </label>
    <nav v-if="pages > 1" class="pager" :aria-label="ariaLabel || '分页'">
      <button type="button" aria-label="上一页" :disabled="page <= 1" @click="go(page - 1)">
        <AppIcon name="chevron-left" :size="15" />
      </button>
      <template v-for="(item, index) in visible" :key="`${item}-${index}`">
        <span v-if="item === '…'" class="pager-gap">…</span>
        <button
          v-else
          type="button"
          :class="{ 'is-active': item === page }"
          :aria-current="item === page ? 'page' : undefined"
          @click="go(item)"
        >{{ item }}</button>
      </template>
      <button type="button" aria-label="下一页" :disabled="page >= pages" @click="go(page + 1)">
        <AppIcon name="chevron-right" :size="15" />
      </button>
    </nav>
  </div>
</template>

<style scoped>
.pager-gap {
  min-width: 20px;
  text-align: center;
  color: var(--faint);
}
.pager-size {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  font-size: 12px;
  color: var(--muted);
  white-space: nowrap;
}
.pager-size select {
  height: 28px;
  padding: 0 6px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--surface);
  color: var(--text);
  font-size: 12px;
}
</style>