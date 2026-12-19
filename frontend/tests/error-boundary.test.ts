import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
import AppErrorPage from '../src/components/AppErrorPage.vue'
import {
  APP_VERSION,
  clearFatalError,
  fatalError,
  formatDiagnostics,
  reportFatalError,
} from '../src/lib/errorBoundary'
import { ApiError } from '../src/lib/api'

beforeEach(() => {
  clearFatalError()
})

describe('致命错误记录', () => {
  it('记录消息、位置、路由、版本与时间', () => {
    reportFatalError(new Error('boom'), 'render function')
    const e = fatalError.error!
    expect(e.message).toBe('boom')
    expect(e.info).toBe('render function')
    expect(e.version).toBe(APP_VERSION)
    expect(e.route).toBe(window.location.pathname)
    expect(e.at).toBeTypeOf('string')
  })

  it('优先采用 ApiError 的后端 detail', () => {
    reportFatalError(new ApiError(403, '没有该模块的权限'), 'v-on handler')
    expect(fatalError.error!.message).toBe('没有该模块的权限')
  })

  it('把诊断信息拼成可复制的文本（版本 / 路由 / 错误信息 / 堆栈）', () => {
    const error = new Error('查询馆藏失败')
    error.stack = 'Error: 查询馆藏失败\n    at Records.vue:1'
    reportFatalError(error, 'watcher')
    const text = formatDiagnostics(fatalError.error!)
    expect(text).toContain(`版本：${APP_VERSION}`)
    expect(text).toContain('路由：')
    expect(text).toContain('错误信息：查询馆藏失败')
    expect(text).toContain('at Records.vue:1')
  })
})

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin', component: { template: '<div />' } },
      { path: '/', redirect: '/admin' },
    ],
  })
}

async function mountErrorPage() {
  reportFatalError(new Error('书目列表渲染失败'), 'render function')
  const router = makeRouter()
  await router.push('/admin')
  await router.isReady()
  const wrapper = mount(AppErrorPage, { global: { plugins: [router] }, attachTo: document.body })
  await flushPromises()
  return { wrapper, router }
}

describe('错误页交互', () => {
  it('展示诊断字段并标记为可播报告警', async () => {
    const { wrapper } = await mountErrorPage()
    const dialog = wrapper.find('[role="alert"]')
    expect(dialog.exists()).toBe(true)
    expect(wrapper.text()).toContain('书目列表渲染失败')
    expect(wrapper.text()).toContain('render function')
    wrapper.unmount()
  })

  it('复制诊断信息到剪贴板', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    const { wrapper } = await mountErrorPage()

    await wrapper.findAll('button').find((b) => b.text().includes('复制诊断信息'))!.trigger('click')
    await flushPromises()

    expect(writeText).toHaveBeenCalledTimes(1)
    expect(writeText.mock.calls[0][0]).toContain('书目列表渲染失败')
    expect(wrapper.text()).toContain('已复制诊断信息')
    wrapper.unmount()
  })

  it('「回到首页」清除错误状态并跳转工作台', async () => {
    const { wrapper, router } = await mountErrorPage()
    await wrapper.findAll('button').find((b) => b.text() === '回到首页')!.trigger('click')
    await flushPromises()

    expect(fatalError.error).toBeNull()
    expect(router.currentRoute.value.path).toBe('/admin')
    wrapper.unmount()
  })
})

describe('App 根组件错误边界', () => {
  it('子页面渲染抛错时渲染错误页而不是白屏', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/admin',
          // 模板里取不存在对象的属性，渲染期抛 TypeError
          component: { template: '<div>{{ missing.deep }}</div>' },
        },
        { path: '/', redirect: '/admin' },
      ],
    })
    await router.push('/admin')
    await router.isReady()

    const wrapper = mount(App, { global: { plugins: [router] } })
    await flushPromises()

    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('页面出现异常')
    wrapper.unmount()
  })
})
