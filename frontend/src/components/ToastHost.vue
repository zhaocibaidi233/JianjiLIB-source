<script setup lang="ts">
import AppIcon from './AppIcon.vue'
import { dismissToast, toasts } from '../lib/toast'

const iconOf = (kind: string) =>
  kind === 'error' ? 'alert' : kind === 'info' ? 'info' : 'check-circle'
</script>

<template>
  <div class="toast-host" aria-live="polite" aria-atomic="false">
    <TransitionGroup name="toast">
      <div
        v-for="item in toasts"
        :key="item.id"
        class="toast toast-item"
        :class="item.kind"
        :role="item.kind === 'error' ? 'alert' : 'status'"
      >
        <AppIcon :name="iconOf(item.kind)" :size="18" />
        <span class="toast-text">{{ item.message }}</span>
        <button
          type="button"
          class="toast-close"
          aria-label="关闭提示"
          title="关闭提示"
          @click="dismissToast(item.id)"
        >
          <AppIcon name="x" :size="13" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-host {
  position: fixed;
  right: 22px;
  bottom: 22px;
  z-index: 1200;
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: flex-end;
  pointer-events: none;
}
.toast-item {
  pointer-events: auto;
  display: inline-flex;
  align-items: flex-start;
  gap: 9px;
  max-width: min(440px, calc(100vw - 44px));
  padding: 11px 12px 11px 16px;
  border-radius: 12px;
  background: var(--ink);
  color: var(--surface);
  box-shadow: var(--shadow-lg);
  font-size: 13px;
  text-align: left;
  cursor: default;
}
.toast-item > .icon {
  flex: none;
  margin-top: 2px;
}
.toast-text {
  flex: 1;
  line-height: 1.55;
  word-break: break-word;
}
.toast-close {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  margin: -1px -2px 0 0;
  border-radius: 6px;
  color: inherit;
  opacity: 0.72;
}
.toast-close:hover {
  opacity: 1;
  background: rgba(255, 255, 255, 0.16);
}
.toast-item.error { background: var(--danger-deep); }
.toast-item.info { background: var(--info); }
.toast-enter-active, .toast-leave-active { transition: all .22s var(--ease); }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(8px) scale(.98); }
@media (max-width: 640px) {
  .toast-host { right: 14px; bottom: 76px; left: 14px; align-items: stretch; }
  .toast-item { max-width: none; }
}
</style>