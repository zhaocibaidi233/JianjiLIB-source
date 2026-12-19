<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import { errorMessage } from '../../lib/api'
import { auth, login } from '../../lib/auth'
import { closeReLogin, sessionState, signOutAndClear } from '../../lib/session'

const router = useRouter()

const password = ref('')
const error = ref('')
const busy = ref(false)

const panel = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
let released = true

const username = computed(() => auth.user?.username || '')
const displayName = computed(() => auth.user?.display_name || auth.user?.username || '馆员')

function focusableElements(): HTMLElement[] {
  return Array.from(panel.value?.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not([type="hidden"]):not(:disabled), select:not(:disabled), [tabindex]:not([tabindex="-1"]):not(:disabled)',
  ) || []).filter((element) => {
    const style = getComputedStyle(element)
    return !element.closest('[hidden], [inert]') && style.display !== 'none' && style.visibility !== 'hidden'
  })
}

function onKeydown(event: KeyboardEvent) {
  if (!sessionState.reLoginOpen || !panel.value) return
  // 重登录框不能用 Esc / 点遮罩绕过：要么验证身份，要么退出登录。
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopImmediatePropagation()
    return
  }
  if (event.key !== 'Tab') return
  const focusable = focusableElements()
  if (!focusable.length) {
    event.preventDefault()
    panel.value.focus()
    return
  }
  const first = focusable[0]!
  const last = focusable[focusable.length - 1]!
  const outside = !panel.value.contains(document.activeElement)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.value || outside)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === panel.value || outside)) {
    event.preventDefault()
    first.focus()
  }
}

function release() {
  if (released) return
  released = true
  document.body.classList.remove('no-scroll')
  document.removeEventListener('keydown', onKeydown)
  if (previousFocus?.isConnected) previousFocus.focus()
  previousFocus = null
}

watch(
  () => sessionState.reLoginOpen,
  async (open) => {
    if (!open) {
      release()
      return
    }
    released = false
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    password.value = ''
    error.value = ''
    busy.value = false
    await nextTick()
    if (!sessionState.reLoginOpen || !panel.value) return
    document.body.classList.add('no-scroll')
    document.addEventListener('keydown', onKeydown)
    const target = focusableElements().find((el) => el instanceof HTMLInputElement)
    ;(target || panel.value).focus()
  },
  { immediate: true, flush: 'post' },
)

onBeforeUnmount(release)

function clearError() {
  error.value = ''
}

async function submit() {
  if (busy.value) return
  if (!username.value) {
    error.value = '当前会话缺少账号信息，请退出后重新登录'
    return
  }
  if (!password.value) {
    error.value = '请输入当前账号密码'
    return
  }
  busy.value = true
  clearError()
  try {
    await login(username.value, password.value)
    closeReLogin()
    password.value = ''
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    busy.value = false
  }
}

async function signOut() {
  if (busy.value) return
  busy.value = true
  try {
    await signOutAndClear()
    release()
    await router.push('/login')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="sessionState.reLoginOpen" class="session-lock-overlay" role="presentation">
      <section
        ref="panel"
        class="session-lock-panel"
        role="dialog"
        aria-modal="true"
        aria-label="重新登录"
        aria-describedby="relogin-desc"
        tabindex="-1"
      >
        <span class="session-lock-icon" aria-hidden="true">
          <AppIcon name="shield" :size="26" />
        </span>
        <h2>登录已过期</h2>
        <p id="relogin-desc" class="session-lock-desc">
          {{ sessionState.reason || '会话已失效，请重新验证身份。当前填写的内容会保留。' }}
        </p>

        <p class="session-lock-user" aria-label="当前账号">
          <AppIcon name="key" :size="14" />
          <span>{{ displayName }}</span>
        </p>

        <form class="session-lock-form" @submit.prevent="submit">
          <div class="field">
            <label for="relogin-password">登录密码</label>
            <input
              id="relogin-password"
              v-model="password"
              class="input"
              type="password"
              autocomplete="current-password"
              :aria-invalid="Boolean(error) || undefined"
              aria-describedby="relogin-error"
              @input="clearError"
            >
            <p v-if="error" id="relogin-error" class="field-note is-error" role="alert">
              {{ error }}
            </p>
          </div>

          <div class="session-lock-actions">
            <button type="button" class="btn btn-ghost" :disabled="busy" @click="signOut">
              退出登录
            </button>
            <button type="submit" class="btn btn-primary" :disabled="busy">
              <span v-if="busy" class="spinner" aria-hidden="true" />
              {{ busy ? '正在验证…' : '重新登录' }}
            </button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>
