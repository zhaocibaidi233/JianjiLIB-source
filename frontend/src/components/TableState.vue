<script setup lang="ts">
import AppIcon from './AppIcon.vue'

/**
 * 列表表格的三态行（加载中 / 出错 / 空），usePagedList 的配套组件。
 *
 * 用法：组件外层挂 v-if（有状态行才渲染），数据行用 v-else 跟在后面——
 * `v-else` 必须紧跟带 v-if 的兄弟节点，所以条件要在页面写一遍：
 *
 *   <TableState v-if="list.loading || list.error || !list.items.length"
 *               :colspan="8" :list="list" empty="当前没有符合条件的读者"
 *               :empty-kind="hasFilter ? 'filter' : 'data'"
 *               :retry="load">
 *     <template #empty-action>
 *       <button v-if="hasFilter" class="btn btn-outline btn-sm" @click="clearFilters">清除筛选</button>
 *       <button v-else class="btn btn-primary btn-sm" @click="openCreate">新增读者</button>
 *     </template>
 *   </TableState>
 *
 * `emptyKind` 区分两类空态：'data'（库/筛选范围里一条都没有 → 引导新建/导入）
 * 与 'filter'（有数据但被筛选条件挡住 → 引导清除条件）。默认 'data' 兼容旧调用。
 * `retry` 不传则错误行只有提示没有按钮（资源库嵌套列表等场景）。
 */
withDefaults(defineProps<{
  colspan: number
  list: { loading: boolean; error: string; items: unknown[] }
  empty: string
  emptyHint?: string
  emptyKind?: 'data' | 'filter'
  loadingText?: string
  retry?: () => void
}>(), {
  emptyKind: 'data',
})
</script>

<template>
  <tr v-if="list.loading">
    <td :colspan="colspan" class="table-state">
      <span class="spinner" />{{ loadingText ?? '正在读取…' }}
    </td>
  </tr>
  <tr v-else-if="list.error">
    <td :colspan="colspan" class="table-state">
      <div class="state-block" role="alert">
        <span class="state-title"><AppIcon name="alert" />{{ list.error }}</span>
        <button v-if="retry" class="btn btn-outline btn-sm" type="button" @click="retry">重新加载</button>
      </div>
    </td>
  </tr>
  <tr v-else-if="!list.items.length">
    <td :colspan="colspan" class="table-state">
      <div class="state-block" :data-empty-kind="emptyKind">
        <span class="state-title">{{ empty }}</span>
        <span v-if="emptyHint" class="state-hint">{{ emptyHint }}</span>
        <div v-if="$slots['empty-action']" class="state-actions">
          <slot name="empty-action" />
        </div>
      </div>
    </td>
  </tr>
</template>

<style scoped>
.state-block {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  max-width: 420px;
  white-space: normal;
}
.state-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.state-hint {
  color: var(--muted);
  font-size: var(--font-size-xs, 12px);
  line-height: 1.6;
}
.state-actions {
  display: inline-flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 2px;
}
</style>