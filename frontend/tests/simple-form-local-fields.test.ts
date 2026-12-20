import { describe, it, expect } from 'vitest'
import {
  BINDINGS, GROUPS, bindingsInGroup, buildFromSimple, colSpan,
  populateSimple, simpleFormRows, simpleKey,
} from '../src/legacy/simpleForm'

describe('简编表单：分辑号与本地 905 检索号', () => {
  it('题名组包含 200$h 分辑号，905$Z 著者号 / 905$S 四角号与文献属性合并同行（无独立分区）', () => {
    expect(BINDINGS.some(b => b.tag === '200' && b.code === 'h' && b.label === '分辑号')).toBe(true)
    expect(BINDINGS.filter(b => b.tag === '905').map(b => [b.code, b.label])).toEqual([
      ['Z', '著者号'],
      ['S', '四角号'],
    ])
    expect(GROUPS.some(g => g.key === 'local')).toBe(false)
    expect(bindingsInGroup('note').map(b => b.span)).toEqual([12, 12])
  })

  it('每组占宽是 24 的倍数（版面不出现半行）', () => {
    for (const g of GROUPS) {
      if (g.key === 'subject') continue
      const sum = bindingsInGroup(g.key).reduce((n, b) => n + colSpan(b), 0)
      expect(sum % 24, g.key).toBe(0)
    }
    expect(simpleFormRows(true).every(r => r.length > 0)).toBe(true)
  })

  it('populateSimple 读取 200$h 与首条 905 的 Z/S；buildFromSimple 只改首条 905 并保留其他 $ 与其余 905', () => {
    const fields = [
      { tag: '200', i1: '1', i2: ' ', sf: [['a', '现行铁路工程设计规范大全'], ['h', '第九册'], ['i', '房建、站场']] as Array<[string, string]> },
      { tag: '905', i1: ' ', i2: ' ', sf: [['a', '一库'], ['b', '00C09559721'], ['Z', 'Z654'], ['S', '5683']] as Array<[string, string]> },
      { tag: '905', i1: ' ', i2: ' ', sf: [['a', '一库'], ['b', '00C09559722']] as Array<[string, string]> },
    ]
    const simple: Record<string, string> = {}
    BINDINGS.forEach(b => { simple[simpleKey(b.tag, b.code)] = '' })
    populateSimple(fields, simple)
    expect(simple['200h']).toBe('第九册')
    expect(simple['200i']).toBe('房建、站场')
    expect(simple['905Z']).toBe('Z654')
    expect(simple['905S']).toBe('5683')

    simple['200h'] = '第十册'
    simple['905Z'] = 'T999'
    simple['905S'] = ''
    const out = buildFromSimple(fields, simple)
    const f200 = out.find(f => f.tag === '200')!
    expect(f200.sf?.find(s => s[0] === 'h')?.[1]).toBe('第十册')
    expect(f200.sf?.find(s => s[0] === 'i')?.[1]).toBe('房建、站场')
    const f905 = out.filter(f => f.tag === '905')
    expect(f905).toHaveLength(2)
    expect(f905[0].sf).toEqual([['a', '一库'], ['b', '00C09559721'], ['Z', 'T999']])
    expect(f905[1].sf).toEqual([['a', '一库'], ['b', '00C09559722']])
  })

  it('同一字段内同码重复子字段展示合并、未修改保存时原样保留重复副本', () => {
    const fields = [
      { tag: '200', i1: '1', i2: ' ', sf: [['a', '正题名'], ['a', '交替正题名'], ['h', '上册']] as Array<[string, string]> },
      { tag: '200', i1: '1', i2: ' ', sf: [['a', '第二条 200']] as Array<[string, string]> },
    ]
    const simple: Record<string, string> = {}
    BINDINGS.forEach(b => { simple[simpleKey(b.tag, b.code)] = '' })
    populateSimple(fields, simple)
    expect(simple['200a']).toBe('正题名；交替正题名')
    expect(simple['200h']).toBe('上册')

    // 未改：重复 $a 两个副本都原样保留，不被「；」合并压平
    const unchanged = buildFromSimple(fields, simple)
    const f200s = unchanged.filter(f => f.tag === '200')
    expect(f200s).toHaveLength(2)
    expect(f200s[0].sf).toEqual([['a', '正题名'], ['a', '交替正题名'], ['h', '上册']])
    expect(f200s[1].sf).toEqual([['a', '第二条 200']])

    // 改过：单输入框表达不了多值，写回首值、丢弃旧副本
    simple['200a'] = '修改后的正题名'
    const edited = buildFromSimple(fields, simple).find(f => f.tag === '200')!
    expect(edited.sf).toEqual([['a', '修改后的正题名'], ['h', '上册']])
  })
})