<template>
  <div ref="rootEl" class="col-picker">
    <button
      type="button"
      class="btn btn-outline btn-sm col-picker-btn"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :title="tip"
      @click="toggleOpen"
    >
      <AppIcon name="columns" :size="15" />
      <span>列</span>
      <span v-if="customized" class="col-picker-count">{{ visibleCount }}/{{ columns.length }}</span>
    </button>

    <div v-if="open" class="col-picker-pop" role="dialog" aria-label="显示哪些列">
      <div class="col-picker-head">
        <span>显示哪些列</span>
        <button
          type="button"
          class="btn-link"
          :disabled="!customized"
          @click="emit('reset')"
        >
          恢复默认
        </button>
      </div>
      <div class="col-picker-list">
        <label v-for="c in columns" :key="c.key" class="col-picker-item">
          <input
            type="checkbox"
            :checked="visible(c.key)"
            :disabled="visible(c.key) && (visibleCount <= 1 || c.locked)"
            @change="(e: Event) => emit('toggle', c.key, Boolean((e.target as HTMLInputElement).checked))"
          />
          <span>{{ c.label }}</span>
        </label>
      </div>
      <div class="col-picker-foot">
        <button
          type="button"
          class="btn-link"
          :disabled="visibleCount === columns.length"
          @click="emit('show-all')"
        >
          全部显示
        </button>
        <span class="col-picker-note">设置记在这台电脑的浏览器里</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 表格列选择器（共享版，无 Element Plus 依赖）。
 *
 * 勾选要显示的列：用户看的是结果，勾上 = 看得到，心智负担更低。状态存在本地
 * （见 `lib/useColumnPrefs.ts`）。默认隐藏的列在列表里与其它列一视同仁，只是
 * 默认不勾——不额外加标记，勾上就能看到。
 *
 * 最后一个可见列不允许取消——只剩表头的表格看起来像页面坏了。
 *
 * Props / emits 与旧 `legacy/components/ColumnPicker.vue` 保持一致，旧入口为薄包装。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import type { ColumnDef } from '../lib/useColumnPrefs'

const props = defineProps<{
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

const rootEl = ref<HTMLElement | null>(null)
const open = ref(false)

/** 与 composable 同一套判定：默认隐藏的看 shown，其余看 hidden */
function visible(key: string): boolean {
  const def = props.columns.find((c) => c.key === key)
  if (!def) return false
  return def.defaultHidden ? props.shown.includes(key) : !props.hidden.includes(key)
}

/** 有任何偏离默认的改动，才算"自定义过"，才显示计数与「恢复默认」 */
const customized = computed(() => props.hidden.length > 0 || props.shown.length > 0)

const tip = computed(() => {
  const off = props.columns.filter((c) => !visible(c.key)).map((c) => c.label)
  if (!off.length) return '选择要显示哪些列'
  return `已隐藏 ${off.length} 列：${off.join('、')}`
})

function toggleOpen() {
  open.value = !open.value
}

function onDocumentClick(e: MouseEvent) {
  if (!rootEl.value?.contains(e.target as Node)) open.value = false
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') open.value = false
}

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.col-picker { position: relative; display: inline-flex; }
.col-picker-btn { gap: 6px; }
.col-picker-count {
  margin-left: 2px;
  font-size: 12px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.col-picker-pop {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 30;
  width: 252px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
  box-shadow: 0 12px 28px -12px rgba(20, 40, 36, 0.35);
}
.col-picker-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 6px;
  margin-bottom: 6px;
  border-bottom: 1px solid var(--line);
  font-size: 13px;
  color: var(--text);
}
.col-picker-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 340px;
  overflow-y: auto;
}
.col-picker-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 2px;
  font-size: 13px;
  color: var(--text);
  cursor: pointer;
}
.col-picker-item input[type='checkbox'] {
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: var(--primary);
}
.col-picker-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px solid var(--line);
}
.col-picker-note {
  font-size: var(--font-size-xs);
  color: var(--muted);
}
.btn-link {
  border: 0;
  padding: 2px 4px;
  background: transparent;
  color: var(--primary);
  font-size: var(--font-size-sm);
  cursor: pointer;
}
.btn-link:disabled { color: var(--faint); cursor: not-allowed; }
</style>
