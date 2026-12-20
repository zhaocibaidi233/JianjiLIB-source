import { describe, expect, it } from 'vitest'
import { ApiError, errorMessage } from '../src/lib/api'
import { friendlyErrorText } from '../src/lib/errorText'

describe('friendlyErrorText', () => {
  it('把任务文件缺失的 Errno 2 原文翻成可操作的中文提示', () => {
    const raw = "[Errno 2] No such file or directory: 'C:\\\\Users\\\\mushi\\\\jjlib\\\\stage\\\\backend\\\\.job-data\\\\1.bin'"
    const out = friendlyErrorText(raw)
    expect(out).toContain('重新选择原文件')
    expect(out).not.toMatch(/Errno|No such file|C:\\\\/)
  })

  it('翻译 Excel 损坏、编码、超时与网络错误', () => {
    expect(friendlyErrorText('File is not a zip file')).toContain('Excel')
    expect(friendlyErrorText("'gbk' codec can't decode byte 0x81")).toContain('UTF-8')
    expect(friendlyErrorText('timeout of 60000ms exceeded')).toContain('超时')
    expect(friendlyErrorText('Network Error')).toContain('网络连接失败')
  })

  it('翻译 Axios 状态码错误', () => {
    expect(friendlyErrorText('Request failed with status code 500')).toContain('服务器内部错误')
    expect(friendlyErrorText('Request failed with status code 403')).toContain('没有权限')
  })

  it('保留已经中文化的业务提示与纯数字', () => {
    expect(friendlyErrorText('表格缺少 ISBN 列，请检查列映射')).toBe('表格缺少 ISBN 列，请检查列映射')
    expect(friendlyErrorText('42')).toBe('42')
  })

  it('errorMessage 对底层英文错误也统一翻译', () => {
    expect(errorMessage(new ApiError(500, '[Errno 13] Permission denied: a.xlsx'))).toContain('权限')
    expect(errorMessage(new Error('Request failed with status code 502'))).toContain('暂时不可用')
  })
})
