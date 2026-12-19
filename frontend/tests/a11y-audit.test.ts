import { afterEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import axe from 'axe-core'
import AppErrorPage from '../src/components/AppErrorPage.vue'
import QualityGateDialog from '../src/legacy/components/QualityGateDialog.vue'
import { clearFatalError, reportFatalError } from '../src/lib/errorBoundary'

/** EP 组件在测试里以普通 div 外壳占位，保证插槽内容进入 DOM 供 axe 检查。 */
function passthrough() {
  return { template: '<div><slot /></div>' }
}

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin', component: { template: '<div />' } }],
  })
}

const BLOCKER_IMPACTS = new Set(['critical', 'serious'])

/** 只阻断 critical / serious；moderate / minor 记入归档文档跟踪。 */
function blockerViolations(results: axe.Result[]) {
  return results.filter((v) => BLOCKER_IMPACTS.has(v.impact ?? ''))
}

describe('axe-core 无障碍走查（FE-10）', () => {
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('全局错误边界页无 critical / serious 违规', async () => {
    clearFatalError()
    reportFatalError(new Error('查询馆藏失败'), 'render function')
    const router = makeRouter()
    mount(AppErrorPage, { global: { plugins: [router] } })

    const results = await axe.run(document.body, { resultTypes: ['violations'] })
    expect(blockerViolations(results.violations)).toEqual([])
  })

  it('质检门禁对话框无 critical / serious 违规', async () => {
    mount(QualityGateDialog, {
      props: {
        modelValue: true,
        errors: [{
          rule_id: 'isbn-check',
          rule_name: 'ISBN 校验位',
          level: 'error',
          tag: '010',
          plain: 'ISBN 号码对不上',
          message: '校验位不符',
          hint: '核对扫入的条码是否多打或少打一位',
        }],
        isNew: true,
        saving: false,
        optimizing: false,
      },
      global: {
        stubs: {
          'el-dialog': passthrough(),
          'el-alert': passthrough(),
          'el-tag': passthrough(),
          'el-button': passthrough(),
        },
      },
    })

    const results = await axe.run(document.body, { resultTypes: ['violations'] })
    expect(blockerViolations(results.violations)).toEqual([])
  })
})
