<script setup lang="ts">
import { ref, watch } from 'vue'

/**
 * 金额输入：两位小数、`inputmode="decimal"`，失焦自动补两位小数。
 * `v-model:number` 绑定 `number | null`；空值 / 非法值向外发 `null`。
 * `invalid` 挂 `aria-invalid` 与错误态边框，错误文案由外层 FormField 呈现。
 */
const props = withDefaults(defineProps<{
  modelValue: number | null
  min?: number
  placeholder?: string
  ariaLabel?: string
  disabled?: boolean
  id?: string
  invalid?: boolean
  autocomplete?: string
}>(), {
  min: 0,
  placeholder: '0.00',
  ariaLabel: '',
  disabled: false,
  id: '',
  invalid: false,
  autocomplete: 'off',
})

const emit = defineEmits<{ 'update:modelValue': [value: number | null] }>()

const text = ref(props.modelValue == null ? '' : props.modelValue.toFixed(2))

watch(
  () => props.modelValue,
  (value) => {
    const next = value == null ? '' : value.toFixed(2)
    if (next !== text.value) text.value = next
  },
)

function onInput(event: Event) {
  const raw = (event.target as HTMLInputElement).value
  // 输入时先剔掉非数字 / 小数点 / 负号，避免脏字符留在框内只在失焦时兜底
  const cleaned = raw.replace(/[^0-9.\-]/g, '')
  text.value = cleaned
  if (cleaned.trim() === '') {
    emit('update:modelValue', null)
    return
  }
  const num = Number(cleaned)
  if (Number.isFinite(num)) emit('update:modelValue', num)
}

function onBlur() {
  const raw = text.value.trim()
  if (raw === '') {
    emit('update:modelValue', null)
    text.value = ''
    return
  }
  let num = Number(raw)
  if (!Number.isFinite(num)) {
    emit('update:modelValue', null)
    text.value = ''
    return
  }
  if (props.min != null) num = Math.max(props.min, num)
  const fixed = num.toFixed(2)
  emit('update:modelValue', Number(fixed))
  text.value = fixed
}
</script>

<template>
  <input
    :id="id || undefined"
    v-model="text"
    class="input"
    :class="{ 'is-invalid': invalid }"
    type="text"
    inputmode="decimal"
    :min="min"
    :placeholder="placeholder"
    :aria-label="ariaLabel || undefined"
    :aria-invalid="invalid || undefined"
    :disabled="disabled"
    :autocomplete="autocomplete"
    maxlength="16"
    @input="onInput"
    @blur="onBlur"
  >
</template>
