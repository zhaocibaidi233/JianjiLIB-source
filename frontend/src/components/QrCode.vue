<script setup lang="ts">
import { computed } from 'vue'
import qrcode from 'qrcode-generator'

/**
 * 纯前端二维码（qrcode-generator，无外部服务、无网络请求）。
 * 只编码非敏感标识（如借书证号 / 读者 id），不写入密码或会话令牌。
 */
const props = defineProps<{
  text: string
  title?: string
}>()

const svg = computed(() => {
  if (!props.text) return ''
  const qr = qrcode(0, 'M')
  qr.addData(props.text)
  qr.make()
  return qr.createSvgTag({ cellSize: 3, margin: 2, scalable: true })
})
</script>

<template>
  <div class="qr-code" :title="title">
    <div v-html="svg" class="qr-code-svg" aria-hidden="true" />
    <slot />
  </div>
</template>

<style scoped>
.qr-code {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.qr-code-svg {
  display: inline-block;
  line-height: 0;
}

.qr-code-svg :deep(svg) {
  width: 148px;
  height: 148px;
  border-radius: 8px;
  background: var(--surface);
}
</style>
