<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import BaseModal from '../../components/BaseModal.vue'
import AppIcon from '../../components/AppIcon.vue'
import FormField from '../../components/FormField.vue'
import { ApiError, errorMessage, post, put } from '../../lib/api'
import type { ReaderRecord } from '../../lib/readerTypes'
import { toast, toastError } from '../../lib/toast'

const props = defineProps<{
  open: boolean
  reader?: ReaderRecord | null
  libraryId: number | null
}>()

const emit = defineEmits<{ close: []; saved: [reader: ReaderRecord] }>()

type FieldKey =
  | 'card_no'
  | 'name'
  | 'reader_type'
  | 'grade'
  | 'class_name'
  | 'phone'
  | 'status'
  | 'note'

const fieldIds: Record<FieldKey, string> = {
  card_no: 'rf-card',
  name: 'rf-name',
  reader_type: 'rf-type',
  grade: 'rf-grade',
  class_name: 'rf-class',
  phone: 'rf-phone',
  status: 'rf-status',
  note: 'rf-note',
}

// 参与必填 / 格式校验的字段，按首错聚焦顺序排列。
const validatedFields: FieldKey[] = ['card_no', 'name', 'phone', 'grade', 'class_name']

const form = reactive({
  card_no: '',
  name: '',
  reader_type: 'student',
  grade: '',
  class_name: '',
  phone: '',
  status: 'ACTIVE',
  note: '',
})

const errors = reactive<Record<FieldKey, string>>({
  card_no: '',
  name: '',
  reader_type: '',
  grade: '',
  class_name: '',
  phone: '',
  status: '',
  note: '',
})

const busy = ref(false)
// 无法映射到具体字段的汇总错误（notice-strip 风格）。
const summaryError = ref('')

function clearErrors() {
  ;(Object.keys(errors) as FieldKey[]).forEach((key) => {
    errors[key] = ''
  })
  summaryError.value = ''
}

function reset() {
  const reader = props.reader
  form.card_no = reader?.card_no || ''
  form.name = reader?.name || ''
  form.reader_type = reader?.reader_type || 'student'
  form.grade = reader?.grade || ''
  form.class_name = reader?.class_name || ''
  form.phone = reader?.phone || ''
  form.status = reader?.status || 'ACTIVE'
  form.note = reader?.note || ''
  clearErrors()
}

watch(
  () => [props.open, props.reader?.id],
  ([open]) => {
    if (open) reset()
  },
)

function validateField(key: FieldKey): string {
  switch (key) {
    case 'card_no': {
      const value = form.card_no.trim()
      if (!value) return '请填写借书证号'
      if (!/^[\w-]{1,32}$/.test(value)) return '借书证号仅支持字母、数字、下划线或短横线'
      return ''
    }
    case 'name':
      return form.name.trim() ? '' : '请填写姓名'
    case 'phone': {
      const value = form.phone.trim()
      if (!value) return ''
      if (!/^[0-9+()\-\s]{5,32}$/.test(value)) return '联系电话格式不正确'
      return ''
    }
    default:
      return ''
  }
}

function onBlur(key: FieldKey) {
  errors[key] = validateField(key)
}

function validateAll(): boolean {
  let ok = true
  for (const key of validatedFields) {
    errors[key] = validateField(key)
    if (errors[key]) ok = false
  }
  return ok
}

function focusFirstError() {
  const first = validatedFields.find((key) => errors[key])
  if (!first) return
  document.getElementById(fieldIds[first])?.focus()
}

/** 后端错误按字段名 / 关键字映射回字段；无法映射时返回汇总文案。 */
function applyBackendError(error: unknown): string {
  const message = errorMessage(error)
  const raw = error instanceof ApiError ? error.raw : null
  const detail = raw && typeof raw === 'object'
    ? (raw as Record<string, unknown>).detail
    : null

  const assign = (key: FieldKey, msg: string) => {
    errors[key] = msg
  }

  if (Array.isArray(detail)) {
    for (const item of detail) {
      if (!item || typeof item !== 'object') continue
      const row = item as Record<string, unknown>
      const msg = typeof row.msg === 'string' ? row.msg : ''
      if (!msg) continue
      const loc = Array.isArray(row.loc) ? row.loc.map(String) : []
      const field = loc.length ? loc[loc.length - 1] : ''
      if (field in errors) assign(field as FieldKey, msg)
      else {
        const mapped = mapMessageToField(msg)
        if (mapped) assign(mapped, msg)
      }
    }
    return ''
  }

  const mapped = mapMessageToField(message)
  if (mapped) {
    assign(mapped, message)
    return ''
  }
  return message
}

function mapMessageToField(message: string): FieldKey | null {
  if (/证号|卡号|借书证/.test(message)) return 'card_no'
  if (/姓名/.test(message)) return 'name'
  if (/电话|手机/.test(message)) return 'phone'
  if (/年级/.test(message)) return 'grade'
  if (/班级|部门/.test(message)) return 'class_name'
  if (/备注|note/i.test(message)) return 'note'
  return null
}

async function submit() {
  if (busy.value) return
  clearErrors()
  if (!validateAll()) {
    focusFirstError()
    return
  }
  busy.value = true
  const payload = {
    card_no: form.card_no.trim(),
    name: form.name.trim(),
    reader_type: form.reader_type,
    grade: form.grade.trim(),
    class_name: form.class_name.trim(),
    phone: form.phone.trim(),
    status: form.status,
    note: form.note.trim(),
  }
  try {
    let saved: ReaderRecord
    if (props.reader) {
      saved = await put<ReaderRecord>(`/readers/${props.reader.id}`, payload)
      toast('读者资料已保存')
    } else {
      saved = await post<ReaderRecord>('/readers', {
        library_id: props.libraryId || undefined,
        ...payload,
      })
      toast('读者已建立')
    }
    emit('saved', saved)
    emit('close')
  } catch (e) {
    const unmapped = applyBackendError(e)
    if (unmapped) {
      summaryError.value = unmapped
      toastError(unmapped)
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <BaseModal
    :open="open"
    :busy="busy"
    :title="reader ? '编辑读者' : '新增读者'"
    :subtitle="reader ? `${reader.card_no} · ${reader.name}` : '借书证号在本图书库内唯一'"
    @close="emit('close')"
  >
    <p v-if="summaryError" class="form-notice" role="alert">
      <AppIcon name="alert" />
      <span>{{ summaryError }}</span>
    </p>

    <div class="form-grid">
      <FormField
        class="field"
        label="借书证号"
        for-id="rf-card"
        required
        :error="errors.card_no"
      >
        <input
          id="rf-card"
          v-model="form.card_no"
          class="input"
          maxlength="32"
          autocomplete="off"
          :aria-invalid="Boolean(errors.card_no) || undefined"
          aria-describedby="rf-card-error"
          @blur="onBlur('card_no')"
        >
      </FormField>

      <FormField
        class="field"
        label="姓名"
        for-id="rf-name"
        required
        :error="errors.name"
      >
        <input
          id="rf-name"
          v-model="form.name"
          class="input"
          maxlength="64"
          autocomplete="off"
          :aria-invalid="Boolean(errors.name) || undefined"
          aria-describedby="rf-name-error"
          @blur="onBlur('name')"
        >
      </FormField>

      <FormField class="field" label="读者类型" for-id="rf-type">
        <select id="rf-type" v-model="form.reader_type" class="select">
          <option value="student">学生</option>
          <option value="teacher">教师</option>
          <option value="staff">职工</option>
          <option value="other">其他</option>
        </select>
      </FormField>

      <FormField class="field" label="状态" for-id="rf-status">
        <select id="rf-status" v-model="form.status" class="select">
          <option value="ACTIVE">正常</option>
          <option value="SUSPENDED">暂停借阅</option>
          <option value="INACTIVE">已注销</option>
        </select>
      </FormField>

      <FormField class="field" label="年级" for-id="rf-grade" :error="errors.grade">
        <input
          id="rf-grade"
          v-model="form.grade"
          class="input"
          maxlength="32"
          placeholder="如 七年级"
          :aria-invalid="Boolean(errors.grade) || undefined"
          aria-describedby="rf-grade-error"
          @blur="onBlur('grade')"
        >
      </FormField>

      <FormField class="field" label="班级 / 部门" for-id="rf-class" :error="errors.class_name">
        <input
          id="rf-class"
          v-model="form.class_name"
          class="input"
          maxlength="64"
          placeholder="如 七年级(3)班"
          :aria-invalid="Boolean(errors.class_name) || undefined"
          aria-describedby="rf-class-error"
          @blur="onBlur('class_name')"
        >
      </FormField>

      <FormField class="field span-2" label="联系电话" for-id="rf-phone" :error="errors.phone">
        <input
          id="rf-phone"
          v-model="form.phone"
          class="input"
          maxlength="32"
          inputmode="tel"
          autocomplete="off"
          :aria-invalid="Boolean(errors.phone) || undefined"
          aria-describedby="rf-phone-error"
          @blur="onBlur('phone')"
        >
      </FormField>

      <FormField
        class="field span-2"
        label="备注"
        for-id="rf-note"
        hint="可记录暂停或注销的原因。状态变更会同步取消其进行中的预约。"
      >
        <textarea
          id="rf-note"
          v-model="form.note"
          class="textarea"
          rows="3"
          maxlength="256"
        />
      </FormField>
    </div>

    <template #footer>
      <button class="btn btn-ghost" type="button" :disabled="busy" @click="emit('close')">取消</button>
      <button class="btn btn-primary" type="button" :disabled="busy" @click="submit">
        {{ busy ? '保存中…' : reader ? '保存修改' : '建立读者' }}
      </button>
    </template>
  </BaseModal>
</template>

<style scoped>
.form-notice {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2, 8px);
  padding: var(--space-3, 12px) var(--space-4, 16px);
  margin-bottom: var(--space-4, 16px);
  border: 1px solid color-mix(in srgb, var(--danger) 32%, var(--line));
  border-radius: var(--radius-sm, 10px);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: var(--font-size-sm, 12.5px);
  line-height: 1.6;
}

.form-notice .icon {
  flex: none;
  margin-top: 2px;
}

.form-notice span {
  min-width: 0;
}
</style>
