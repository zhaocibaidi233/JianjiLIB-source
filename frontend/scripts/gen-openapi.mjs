#!/usr/bin/env node
// 重新生成 backend/openapi.json（跨平台）。
//
// 旧实现写死 `.venv/Scripts/python.exe`，在 macOS / Linux / CI 上直接失败。
// 解释器选择顺序：JIANJI_PYTHON 环境变量 → backend/.venv 对应平台的 python
// → PATH 上的 python3 / python。生成命令在 backend 目录下执行，保证 `app` 可导入。
import { spawnSync } from 'node:child_process'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const backend = resolve(here, '..', '..', 'backend')
const isWin = process.platform === 'win32'

function pickPython() {
  const candidates = [
    process.env.JIANJI_PYTHON,
    isWin ? join(backend, '.venv', 'Scripts', 'python.exe') : join(backend, '.venv', 'bin', 'python'),
    isWin ? 'python' : 'python3',
    'python',
  ].filter(Boolean)
  for (const bin of candidates) {
    const probe = spawnSync(bin, ['-c', 'import sys; print(sys.version_info[0])'], { stdio: 'pipe' })
    if (probe.status === 0) return bin
  }
  return null
}

const python = pickPython()
if (!python) {
  console.error('[gen:openapi] 找不到可用的 Python 解释器；请设置 JIANJI_PYTHON 指向后端虚拟环境的 python')
  process.exit(1)
}

const code = "import json;from app.main import app;open('openapi.json','w',encoding='utf-8').write(json.dumps(app.openapi(),ensure_ascii=False,indent=1))"
const result = spawnSync(python, ['-c', code], { cwd: backend, stdio: 'inherit' })
if (result.status !== 0) {
  console.error('[gen:openapi] 生成失败（请确认后端依赖已安装且 JIANJI_DATABASE_URL 可导入 app.main）')
  process.exit(result.status ?? 1)
}
console.log(`[gen:openapi] 已更新 ${join(backend, 'openapi.json')}`)
