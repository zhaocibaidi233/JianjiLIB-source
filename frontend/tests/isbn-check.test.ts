import { describe, expect, it } from 'vitest'
import {
  isValidIsbn10,
  isValidIsbn13,
  isbnCheckProblem,
} from '../src/legacy/isbnCheck'

describe('ISBN-10 校验位', () => {
  it('合法 ISBN-10 通过', () => {
    expect(isValidIsbn10('0306406152')).toBe(true)
  })

  it('末位为 X（=10）的合法 ISBN-10 通过', () => {
    expect(isValidIsbn10('123456789X')).toBe(true)
    expect(isValidIsbn10('123456789x')).toBe(true)
  })

  it('带连字符 / 空格的 ISBN-10 归一后校验', () => {
    expect(isValidIsbn10('0-306-40615-2')).toBe(true)
    expect(isValidIsbn10('123456789 X')).toBe(true)
  })

  it('校验位错误返回 false', () => {
    expect(isValidIsbn10('0306406153')).toBe(false)
  })

  it('X 出现在非末位、或长度不符返回 false', () => {
    expect(isValidIsbn10('X234567890')).toBe(false)
    expect(isValidIsbn10('123456789')).toBe(false)
    expect(isValidIsbn10('12345678901')).toBe(false)
  })
})

describe('ISBN-13 校验位', () => {
  it('合法 ISBN-13 通过', () => {
    expect(isValidIsbn13('9780306406157')).toBe(true)
  })

  it('带连字符 / 空格的 ISBN-13 归一后校验', () => {
    expect(isValidIsbn13('978-0-306-40615-7')).toBe(true)
    expect(isValidIsbn13('978 0 306 40615 7')).toBe(true)
  })

  it('校验位错误、含非数字、长度不符返回 false', () => {
    expect(isValidIsbn13('9780306406158')).toBe(false)
    expect(isValidIsbn13('978030640615X')).toBe(false)
    expect(isValidIsbn13('978030640615')).toBe(false)
  })
})

describe('isbnCheckProblem 软预检（不拦截）', () => {
  it('合法号码不提示，返回 null', () => {
    expect(isbnCheckProblem('0306406152')).toBeNull()
    expect(isbnCheckProblem('123456789X')).toBeNull()
    expect(isbnCheckProblem('978-0-306-40615-7')).toBeNull()
  })

  it('长度不符 / 不完整 / 非法字符不提示，返回 null', () => {
    expect(isbnCheckProblem('')).toBeNull()
    expect(isbnCheckProblem('978030640615')).toBeNull()
    expect(isbnCheckProblem('12345')).toBeNull()
    expect(isbnCheckProblem('030640615!')).toBeNull()
    expect(isbnCheckProblem('ISBN 待定')).toBeNull()
  })

  it('长度与字符像合法 ISBN 但校验位不符时返回提示（不拦截保存）', () => {
    const p10 = isbnCheckProblem('0306406153')
    expect(p10).not.toBeNull()
    expect(p10!.kind).toBe('isbn10')
    expect(p10!.message).toContain('校验位')

    const p13 = isbnCheckProblem('9780306406158')
    expect(p13).not.toBeNull()
    expect(p13!.kind).toBe('isbn13')
    expect(p13!.message).toContain('校验位')
  })
})
