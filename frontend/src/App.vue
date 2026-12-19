<script setup lang="ts">
import { onErrorCaptured } from 'vue'
import { RouterView } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import IconSprite from './components/IconSprite.vue'
import ToastHost from './components/ToastHost.vue'
import AppErrorPage from './components/AppErrorPage.vue'
import { clearFatalError, fatalError, reportFatalError } from './lib/errorBoundary'

// 组件渲染 / 子链路报错在这里兜底：记录诊断信息后渲染错误页，不再整页白屏。
// 返回 false 阻止错误继续向上层冒泡，保留应用外壳。
onErrorCaptured((err, _instance, info) => {
  reportFatalError(err, info)
  return false
})
</script>

<template>
  <AppErrorPage v-if="fatalError.error" @reset="clearFatalError" />
  <template v-else>
    <IconSprite />
    <el-config-provider :locale="zhCn">
      <RouterView />
    </el-config-provider>
    <ToastHost />
  </template>
</template>
