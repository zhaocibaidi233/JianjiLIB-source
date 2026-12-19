<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '../../components/AppIcon.vue'
import { errorMessage } from '../../lib/api'
import { auth, login, logout } from '../../lib/auth'
import {
  configureSessionLock,
  getLockSettings,
  lockState,
  unlockSession,
} from '../../lib/sessionLock'

const router = useRouter()

const password = ref('')
const error = ref('')
const busy = ref(false)
const trustDays = ref<number>(getLockSettings().trustDays)

const panel = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
let released = true

const username = computed(() => auth.user?.username || '')
const displayName = computed(() => auth.user?.display_name || auth.user?.username || '馆员')

const TRUST_OPTIONS = [
  { value: 0, label: '本次不记住' },
  { value: 1, label: '信任本机 1 天' },
  { value: 3, label: '信任本机 3 天' },
  { value: 7, label: '信任本机 7 天' },
  { value: 30, label: '信任本机 30 天' },
]

function focusableElements(): HTMLElement[] {
  return Array.from(panel.value?.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not([type="hidden"]):not(:disabled), select:not(:disabled), [tabindex]:not([tabindex="-1"]):not(:disabled)',
  ) || []).filter((element) => {
    const style = getComputedStyle(element)
    return !element.closest('[hidden], [inert]') && style.display !== 'none' && style.visibility !== 'hidden'
  })
}

function onKeydown(event: KeyboardEvent) {
  if (!lockState.locked || !panel.value) return
  // 锁屏不能用 Esc / 点遮罩绕过：必须重新输入密码。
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
  () => lockState.locked,
  async (locked) => {
    if (!locked) {
      release()
      return
    }
    released = false
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    password.value = ''
    error.value = ''
    busy.value = false
    await nextTick()
    if (!lockState.locked || !panel.value) return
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
    // 重新登录校验口令：成功后刷新滑动会话令牌，再解除锁屏。
    await login(username.value, password.value)
    configureSessionLock({ trustDays: Number(trustDays.value) })
    unlockSession()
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
    await logout()
    release()
    await router.push('/login')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="lockState.locked" class="session-lock-overlay" role="presentation">
      <section
        ref="panel"
        class="session-lock-panel"
        role="dialog"
        aria-modal="true"
        aria-label="会话已锁定"
        aria-describedby="session-lock-desc"
        tabindex="-1"
      >
        <span class="session-lock-icon" aria-hidden="true">
          <AppIcon name="lock" :size="26" />
        </span>
        <h2>会话已锁定</h2>
        <p id="session-lock-desc" class="session-lock-desc">
          因长时间空闲已自动锁屏。已提交的数据不受影响，重新输入当前账号密码即可继续工作。
        </p>

        <p class="session-lock-user" aria-label="当前账号">
          <AppIcon name="key" :size="14" />
          <span>{{ displayName }}</span>
        </p>

        <form class="session-lock-form" @submit.prevent="submit">
          <div class="field">
            <label for="session-lock-password">登录密码</label>
            <input
              id="session-lock-password"
              v-model="password"
              class="input"
              type="password"
              autocomplete="current-password"
              :aria-invalid="Boolean(error) || undefined"
              aria-describedby="session-lock-error"
              @input="clearError"
            >
            <p v-if="error" id="session-lock-error" class="field-note is-error" role="alert">
              {{ error }}
            </p>
          </div>

          <div class="field">
            <label for="session-lock-trust">本机信任</label>
            <select id="session-lock-trust" v-model="trustDays" class="select">
              <option v-for="option in TRUST_OPTIONS" :key="option.value" :value="option.value">
                {{ option.label }}
              </option>
            </select>
            <p class="hint">信任窗口内不再因空闲锁屏；离开公用机器请选择「本次不记住」。</p>
          </div>

          <div class="session-lock-actions">
            <button type="button" class="btn btn-ghost" :disabled="busy" @click="signOut">
              退出登录
            </button>
            <button type="submit" class="btn btn-primary" :disabled="busy">
              <span v-if="busy" class="spinner" aria-hidden="true" />
              {{ busy ? '正在验证…' : '解锁继续' }}
            </button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>
