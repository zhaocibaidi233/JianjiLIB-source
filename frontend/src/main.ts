import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { initTheme } from './lib/theme'
import { reportFatalError } from './lib/errorBoundary'
// 程序式调用的 ElMessage / ElMessageBox 扫不到模板，样式必须显式引入
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/theme-chalk/dark/css-vars.css'
// 基础令牌 / 重置 / 通用按钮 / 错误边界随首屏；admin / reader / legacy 三套
// 布局样式由 router 守卫按路由动态引入（FE-04），不进后台首屏。
import './styles/base.css'

initTheme()

// PWA：仅生产构建注册 Service Worker（应用壳 + 静态资源缓存，API 不缓存）。
// 开发环境跳过：HMR 与 SW 缓存互相干扰；注册失败静默降级，不阻断应用。
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {})
  })
}

const app = createApp(App)
// 组件渲染链路之外的报错（事件处理器、watcher、生命周期回调等）由这里兜底，
// 与 App.vue 的 onErrorCaptured 写入同一份诊断记录。
app.config.errorHandler = (err, _instance, info) => {
  reportFatalError(err, info)
}
app.use(router).mount('#app')
