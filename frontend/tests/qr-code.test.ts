import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

/**
 * 借阅证二维码组件回归：非空标识生成 SVG 二维码；空标识不渲染。
 * 二维码只编码证号 / id，组件不接触密码与令牌。
 */
const { default: QrCode } = await import('../src/components/QrCode.vue')

describe('QrCode', () => {
  it('非空文本生成 SVG 二维码', () => {
    const wrapper = mount(QrCode, { props: { text: 'JIANJI|RR0001|7' } })
    expect(wrapper.find('svg').exists()).toBe(true)
  })

  it('空文本不渲染二维码图形', () => {
    const wrapper = mount(QrCode, { props: { text: '' } })
    expect(wrapper.find('svg').exists()).toBe(false)
  })
})

vi.restoreAllMocks()
