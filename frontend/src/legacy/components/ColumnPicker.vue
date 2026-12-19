<template>
  <SharedColumnPicker
    :columns="columns"
    :hidden="hidden"
    :shown="shown"
    :visible-count="visibleCount"
    @toggle="(key, on) => emit('toggle', key, on)"
    @show-all="emit('show-all')"
    @reset="emit('reset')"
  />
</template>

<script setup lang="ts">
/**
 * 旧入口薄包装：列选择器实现已下沉到共享组件 `components/ColumnPicker.vue`
 * （无 Element Plus 依赖）。Props / emits 与原先一致，调用方无需改动。
 */
import SharedColumnPicker from '../../components/ColumnPicker.vue'
import type { ColumnDef } from '../../lib/useColumnPrefs'

defineProps<{
  columns: ColumnDef[]
  hidden: string[]
  shown: string[]
  visibleCount: number
}>()

const emit = defineEmits<{
  (e: 'toggle', key: string, on: boolean): void
  (e: 'show-all'): void
  (e: 'reset'): void
}>()
</script>
