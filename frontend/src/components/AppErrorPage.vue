<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from './AppIcon.vue'
import { clearFatalError, fatalError, formatDiagnostics, type FatalError } from '../lib/errorBoundary'

const emit = defineEmits<{ reset: [] }>()
const router = useRouter()

const copied = ref(false)
const copyError = ref('')

const error = computed<FatalError | null>(() => fatalError.error)

async function copyDiagnostics() {
  if (!error.value) return
  const text = formatDiagnostics(error.value)
  copyError.value = ''
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      // 旧浏览器 / 非安全上下文兜底：临时文本框选中文本复制。
      const textarea = document.createElement('textarea')
      textarea.value = text
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.append(textarea)
      textarea.select()
      document.execCommand('copy')
      textarea.remove()
    }
    copied.value = true
    window.setTimeout(() => {
      copied.value = false
    }, 2_000)
  } catch {
    copyError.value = '复制失败，请手动截图本页信息'
  }
}

function retry() {
  window.location.reload()
}

async function goHome() {
  clearFatalError()
  emit('reset')
  await router.push('/admin')
}
</script>

<template>
  <div class="error-boundary" role="alert" aria-live="assertive">
    <div class="error-boundary-card">
      <span class="error-boundary-icon" aria-hidden="true">
        <AppIcon name="alert" :size="28" />
      </span>
      <h1>页面出现异常</h1>
      <p class="error-boundary-desc">
        系统遇到一个未处理的错误。已填写的数据不会丢失，可先重试；若反复出现，请复制诊断信息联系管理员。
      </p>

      <dl v-if="error" class="error-boundary-diag">
        <div class="diag-row">
          <dt>错误信息</dt>
          <dd>{{ error.message }}</dd>
        </div>
        <div class="diag-row">
          <dt>错误位置</dt>
          <dd>{{ error.info }}</dd>
        </div>
        <div class="diag-row">
          <dt>路由</dt>
          <dd>{{ error.route || '未知' }}</dd>
        </div>
        <div class="diag-row">
          <dt>请求 ID</dt>
          <dd>{{ error.requestId || '无' }}</dd>
        </div>
        <div class="diag-row">
          <dt>版本 / 时间</dt>
          <dd>{{ error.version }} · {{ error.at }}</dd>
        </div>
      </dl>

      <p v-if="copyError" class="field-note is-error" role="alert">{{ copyError }}</p>

      <div class="error-boundary-actions">
        <button type="button" class="btn btn-outline" @click="copyDiagnostics">
          <AppIcon name="info" :size="15" />
          {{ copied ? '已复制诊断信息' : '复制诊断信息' }}
        </button>
        <button type="button" class="btn btn-ghost" @click="goHome">回到首页</button>
        <button type="button" class="btn btn-primary" @click="retry">重试</button>
      </div>
    </div>
  </div>
</template>
