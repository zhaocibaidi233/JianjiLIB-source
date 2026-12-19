<script setup lang="ts">
import { computed } from 'vue'

/**
 * 共享表单字段外壳：标签 + 控件插槽 + 提示 + 字段级错误。
 *
 * - `required` 渲染带 `aria-hidden` 的必填星号；
 * - `error` 渲染 `role="alert"` 的错误段落，id 为 `${forId}-error`，
 *   控件可用 `aria-describedby` 指向它完成关联；
 * - 间距 / 字号 / 颜色全部走设计令牌，样式 scoped。
 *
 *   <FormField label="借书证号" for-id="rf-card" required :error="errors.card_no">
 *     <input id="rf-card" v-model="form.card_no" class="input"
 *            :aria-invalid="Boolean(errors.card_no)"
 *            aria-describedby="rf-card-error" />
 *   </FormField>
 */
const props = withDefaults(defineProps<{
  label: string
  /** 关联控件的 id，同时用于生成错误/提示段落的 id */
  forId?: string
  required?: boolean
  hint?: string
  error?: string
}>(), {
  forId: '',
  required: false,
  hint: '',
  error: '',
})

const errorId = computed(() => (props.forId ? `${props.forId}-error` : ''))
const hintId = computed(() => (props.forId ? `${props.forId}-hint` : ''))
</script>

<template>
  <div class="form-field" :class="{ 'has-error': error }">
    <label v-if="label" :for="forId" class="form-field-label">
      {{ label }}<span v-if="required" class="req" aria-hidden="true">*</span>
    </label>
    <slot />
    <p v-if="hint" :id="hintId" class="form-field-hint">{{ hint }}</p>
    <p v-if="error" :id="errorId" class="form-field-error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.form-field {
  display: flex;
  flex-direction: column;
  gap: var(--space-2, 8px);
}

.form-field-label {
  font-size: var(--font-size-base, 13.5px);
  color: var(--text);
  line-height: 1.5;
}

.form-field-label .req {
  margin-left: var(--space-1, 4px);
  color: var(--danger);
}

.form-field-hint {
  font-size: var(--font-size-xs, 12px);
  line-height: 1.6;
  color: var(--muted);
}

.form-field-error {
  display: flex;
  align-items: flex-start;
  gap: var(--space-1, 4px);
  font-size: var(--font-size-xs, 12px);
  line-height: 1.6;
  color: var(--danger);
}
</style>
