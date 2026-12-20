<script setup lang="ts">
import { ref, watch } from 'vue'

/**
 * 数值输入（整数 / 小数），`v-model:number` 绑定 `number | null`。
 *
 * - `integer` 时使用 `inputmode="numeric"`，失焦四舍五入；否则 `inputmode="decimal"`；
 * - `min` / `max` / `step` 直通原生控件，失焦时再按范围钳制；
 * - 空值与非法值向外发 `null`；`invalid` 挂 `aria-invalid` 与错误态边框。
 *
 * 控件自身不做错误文案，错误由外层 FormField 呈现。
 */
const props = withDefaults(defineProps<{
  modelValue: number | null
  min?: number
  max?: number
  step?: number
  placeholder?: string
  ariaLabel?: string
  disabled?: boolean
  id?: string
  integer?: boolean
  invalid?: boolean
  autocomplete?: string
  maxlength?: number
}>(), {
  min: undefined,
  max: undefined,
  step: undefined,
  placeholder: '',
  ariaLabel: '',
  disabled: false,
  id: '',
  integer: false,
  invalid: false,
  autocomplete: 'off',
  maxlength: 32,
})

const emit = defineEmits<{ 'update:modelValue': [value: number | null] }>()

const text = ref(props.modelValue == null ? '' : String(props.modelValue))

watch(
  () => props.modelValue,
  (value) => {
    const next = value == null ? '' : String(value)
    if (next !== text.value) text.value = next
  },
)

function onInput(event: Event) {
  const raw = (event.target as HTMLInputElement).value
  // 输入时按类型剔掉非法字符：整数只留数字与负号，小数允许小数点与科学计数记号
  const allowed = props.integer ? /[^0-9-]/g : /[^0-9.\-eE]/g
  const cleaned = raw.replace(allowed, '')
  text.value = cleaned
  if (cleaned.trim() === '') {
    emit('update:modelValue', null)
    return
  }
  const num = Number(cleaned)
  if (Number.isFinite(num)) emit('update:modelValue', normalize(num))
}

function normalize(num: number): number {
  let value = num
  if (props.min != null) value = Math.max(props.min, value)
  if (props.max != null) value = Math.min(props.max, value)
  if (props.integer) value = Math.round(value)
  return value
}

function onBlur() {
  const raw = text.value.trim()
  if (raw === '') {
    emit('update:modelValue', null)
    text.value = ''
    return
  }
  const num = Number(raw)
  if (!Number.isFinite(num)) {
    emit('update:modelValue', null)
    text.value = ''
    return
  }
  const value = normalize(num)
  emit('update:modelValue', value)
  text.value = String(value)
}
</script>

<template>
  <input
    :id="id || undefined"
    v-model="text"
    class="input"
    :class="{ 'is-invalid': invalid }"
    :type="'text'"
    :inputmode="props.integer ? 'numeric' : 'decimal'"
    :min="min"
    :max="max"
    :step="step"
    :placeholder="placeholder"
    :aria-label="ariaLabel || undefined"
    :aria-invalid="invalid || undefined"
    :disabled="disabled"
    :autocomplete="autocomplete"
    :maxlength="maxlength"
    @input="onInput"
    @blur="onBlur"
  >
</template>
