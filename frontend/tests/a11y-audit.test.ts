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

/**
 * happy-dom 不计算 CSS 样式（getComputedStyle 全为空），axe 的 `color-contrast`
 * 规则拿不到前景/背景色，无法在本环境判定；这里显式关闭它——对比度改由本批 CSS
 * 整改（见 F4 报告 6.1 节）与人工走查兜底，不在测试里把「跳过」记成「通过」。
 * 同理，`el-dialog` 被 stub 成普通 div，对话框的 role="dialog" / aria-modal /
 * 焦点圈禁相关规则也不在此覆盖，仅检查插槽内静态内容的结构语义。
 */
const AXEE_OPTIONS: axe.RunOptions = {
  resultTypes: ['violations'],
  rules: {
    'color-contrast': { enabled: false },
  },
}

describe('axe-core 无障碍走查（FE-10，happy-dom 局限：对话框语义 / 颜色对比度未覆盖）', () => {
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('全局错误边界页无 critical / serious 违规（静态结构语义）', async () => {
    clearFatalError()
    reportFatalError(new Error('查询馆藏失败'), 'render function')
    const router = makeRouter()
    mount(AppErrorPage, { global: { plugins: [router] } })

    const results = await axe.run(document.body, AXEE_OPTIONS)
    expect(blockerViolations(results.violations)).toEqual([])
  })

  it('质检门禁对话框插槽内容无 critical / serious 违规（不含对话框自身语义与对比度）', async () => {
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

    const results = await axe.run(document.body, AXEE_OPTIONS)
    expect(blockerViolations(results.violations)).toEqual([])
  })
})
