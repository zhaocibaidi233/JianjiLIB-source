/**
 * 把底层异常 / 英文系统报错翻成用户可读的中文提示。
 *
 * 界面不应直接展示 `[Errno 2] No such file or directory: 'C:\\...'` 或
 * `Request failed with status code 500` 这类技术原文；能识别的常见错误在这里
 * 统一转成原因 + 处理建议，已经是中文的业务提示原样保留。
 */
const CJK_RE = /[\u3400-\u9fff]/

export function friendlyErrorText(raw: unknown): string {
  const text = String(raw ?? '').trim()
  if (!text) return '处理失败，请稍后重试。'
  if (CJK_RE.test(text)) return text
  if (/^[-+]?\d+(?:\.\d+)?$/.test(text)) return text

  const low = text.toLowerCase()

  // 文件系统 / 任务上传文件
  if (/.job-data/.test(low) || /[\\/]\d+\.bin(?:['"]?$)/.test(low)) {
    return '上传的导入文件已丢失或已被系统清理，请重新选择原文件再导入。'
  }
  if (/\[errno 2\]|no such file or directory|filenotfounderror/.test(low)) {
    return '找不到所需的文件，请确认文件未被移动或删除后再试。'
  }
  if (/\[errno 13\]|permission denied|access is denied|permissionerror/.test(low)) {
    return '没有读写文件的权限，请检查文件是否被其他程序占用，或目录权限是否足够。'
  }
  if (/\[errno 28\]|no space left on device/.test(low)) {
    return '磁盘空间不足，无法保存上传文件，请清理磁盘空间后重试。'
  }
  if (/file name too long/.test(low)) {
    return '文件名或路径过长，请缩短文件名后重试。'
  }

  // 文件格式 / 编码
  if (/badzipfile|file is not a zip file|not a zip file/.test(low)) {
    return '文件已损坏或不是有效的 Excel（.xlsx）文件，请用 Excel 重新保存后上传。'
  }
  if (/invalidfileexception|openpyxl does not support|unsupported file format|invalid file format/.test(low)) {
    return '文件格式不受支持，请上传 .xlsx 格式的 Excel 文件。'
  }
  if (/unicodedecodeerror|codec can't decode|invalid start byte|invalid continuation byte/.test(low)) {
    return '文件编码无法识别，请将文件另存为 UTF-8 编码后重试。'
  }
  if (/jsondecodeerror|expecting value|expecting property name/.test(low)) {
    return '文件内容格式不正确，无法解析，请检查文件后重试。'
  }

  // 数据内容
  if (/indexerror|list index out of range/.test(low)) {
    return '文件内容不完整，缺少必要的列或行，请检查表格后重试。'
  }
  if (/keyerror/.test(low)) {
    return '文件缺少必要的字段或列，请检查表头与列映射后重试。'
  }
  if (/duplicate key value violates unique constraint/.test(low)) {
    return '数据已存在，请勿重复提交相同内容。'
  }
  if (/invalid input syntax for type|could not convert string to float/.test(low)) {
    return '输入的数据格式不正确，请检查表格中的数字/日期列。'
  }
  if (/value too long for type|stringdatarighttruncation/.test(low)) {
    return '某列内容超过允许长度，请缩短后重试。'
  }

  // 网络 / 请求 / 服务
  if (/network error|err_network|econnrefused|failed to fetch|connection refused/.test(low)) {
    return '网络连接失败，请确认后端服务正在运行后重试。'
  }
  if (/econnaborted|timeout of \d+ms exceeded|timed out|timeouterror|请求超时/.test(low)) {
    return '请求超时，请稍后重试；文件较大时可拆分后再导入。'
  }
  const status = /request failed with status code (\d{3})/.exec(low)?.[1]
  if (status) {
    const map: Record<string, string> = {
      '400': '请求参数有误，请检查填写内容。',
      '401': '登录已过期，请重新登录。',
      '403': '没有权限执行该操作。',
      '404': '请求的资源不存在。',
      '409': '数据冲突，请刷新页面后重试。',
      '413': '文件过大，无法上传，请拆分后再试。',
      '429': '操作过于频繁，请稍后再试。',
      '500': '服务器内部错误，请稍后重试。',
      '502': '服务暂时不可用，请稍后重试。',
      '503': '服务暂时不可用，请稍后重试。',
      '504': '服务响应超时，请稍后重试。',
    }
    return map[status] || `请求失败（状态码 ${status}），请稍后重试。`
  }
  if (/deadlock detected|database is locked/.test(low)) {
    return '数据库繁忙，请稍后重试。'
  }
  if (/could not connect|connection reset|server closed the connection|operationalerror/.test(low)) {
    return '数据库或依赖服务连接异常，请稍后重试；如持续出现请联系管理员。'
  }

  // 未识别的英文底层报错收口成中文兜底；原始内容仍在后端运行日志中。
  return '处理失败，请稍后重试；如问题持续出现，请联系管理员查看运行日志。'
}
