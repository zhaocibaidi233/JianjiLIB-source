#!/usr/bin/env node
// 排版棘轮检查：扫描 src/styles/*.css 与 src/**/*.vue，报告偏离排版规范的声明。
//
// 用法：
//   node scripts/check-typography.mjs            # 只报告，exit 0
//   node scripts/check-typography.mjs --strict   # 存在 BLOCK 级问题时 exit 1（可挂 CI）
//   node scripts/check-typography.mjs --list     # 打印全部问题明细（默认只打印前 20 条/类）
//
// 规范（与《优化路线图 · 排版收敛》一致）：
//   字号：整数 px，下限 12px，目标档位 12/13/14/16/18/21/24/29
//   字重：只用 400 / 500 / 600 / 700（600 属过渡期，提示收敛到 700 或 500）
//   字距：不允许负值（中文负字距会粘连）
//
// 装饰性例外见 ALLOWLIST：这些元素故意小于 12px，改动会破坏设计而非改善可读性。
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(fileURLToPath(new URL('.', import.meta.url)), '..')
const SRC = join(ROOT, 'src')

const MIN_SIZE = 12
const TARGET_SIZES = new Set([12, 13, 14, 16, 18, 21, 24, 29])
const ALLOWED_WEIGHTS = new Set([400, 500, 600, 700])
const TRANSITION_WEIGHTS = new Set([600])

// 选择器里含这些片段时，跳过「字号 < 12px」判定（装饰性/密度敏感元素）
const ALLOWLIST = [
  '.brand-en',      // 品牌英文小字，宽字距装饰
  '.amb-en',        // 移动端登录页的品牌英文小字，同上
  '.book-mini',     // 封面缩略图上的竖排字
  '.cover-text',    // 封面缩略图上的竖排字（另一套实现）
  '.avatar-sm',     // 头像首字
  '.chart-axis',    // SVG 坐标轴刻度，放大会挤在一起
  '.kbd',           // 键盘按键提示，固定 20px 高
]

// 负字距只允许出现在**纯数字/金额**的大号文字上（中文负字距会粘连）
const TRACK_ALLOWLIST = ['.stat-value', '.is-money']

const args = new Set(process.argv.slice(2))
const STRICT = args.has('--strict')
const LIST_ALL = args.has('--list')

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    const st = statSync(full)
    if (st.isDirectory()) walk(full, out)
    else if (/\.(css|vue)$/.test(name)) out.push(full)
  }
  return out
}

/** 取匹配位置所在声明块的选择器文本（用于白名单匹配）。 */
function selectorAt(text, index) {
  const open = text.lastIndexOf('{', index)
  if (open < 0) return ''
  const prevClose = text.lastIndexOf('}', open)
  const prevOpen = text.lastIndexOf('{', open - 1)
  const start = Math.max(prevClose, prevOpen, text.lastIndexOf(';', open)) + 1
  return text.slice(start, open).trim().slice(-120)
}

const findings = []
function push(kind, level, file, line, detail, selector) {
  findings.push({ kind, level, file, line, detail, selector })
}

const SIZE_RE = /font-size:\s*([^;}\n]+)/g
const WEIGHT_RE = /font-weight:\s*(\d{3})\b/g
const TRACK_RE = /letter-spacing:\s*(-?[0-9.]+)(em|px)/g

for (const file of walk(SRC)) {
  const rel = relative(ROOT, file).replace(/\\/g, '/')
  const text = readFileSync(file, 'utf8')
  const lineOf = (idx) => text.slice(0, idx).split('\n').length

  for (const m of text.matchAll(SIZE_RE)) {
    const raw = m[1].trim()
    const sel = selectorAt(text, m.index)
    const allowed = ALLOWLIST.some((s) => sel.includes(s))

    if (/^var\(--font-size/.test(raw)) continue        // 用令牌 = 合规，跳过
    if (allowed) continue                              // 装饰性例外：字号与半像素都不判
    if (/^[0-9.]+pt$/i.test(raw)) {                    // pt 只出现在打印排版（书标/条码物理尺寸）
      push('字号', 'WARN', rel, lineOf(m.index), `物理单位（打印）${raw}`, sel)
      continue
    }
    const compound = /clamp\(|calc\(|var\(|vw|vh|rem|em/.test(raw)

    if (compound) {
      push('字号', 'WARN', rel, lineOf(m.index), `复合/相对字号 ${raw}`, sel)
      continue
    }
    const px = Number.parseFloat(raw)
    if (!Number.isFinite(px)) continue
    if (!Number.isInteger(px)) {
      push('字号', 'BLOCK', rel, lineOf(m.index), `半像素字号 ${raw}`, sel)
      continue
    }
    if (px < MIN_SIZE && !allowed) {
      push('字号', 'BLOCK', rel, lineOf(m.index), `低于下限 ${raw}`, sel)
      continue
    }
    if (!TARGET_SIZES.has(px) && !allowed) {
      push('字号', 'WARN', rel, lineOf(m.index), `不在目标档位 ${raw}`, sel)
    }
  }

  for (const m of text.matchAll(WEIGHT_RE)) {
    const w = Number.parseInt(m[1], 10)
    const sel = selectorAt(text, m.index)
    if (!ALLOWED_WEIGHTS.has(w)) {
      push('字重', 'BLOCK', rel, lineOf(m.index), `非标准字重 ${w}`, sel)
    } else if (TRANSITION_WEIGHTS.has(w)) {
      push('字重', 'WARN', rel, lineOf(m.index), `过渡字重 ${w}（建议收敛到 700 或 500）`, sel)
    }
  }

  for (const m of text.matchAll(TRACK_RE)) {
    const v = Number.parseFloat(m[1])
    const sel = selectorAt(text, m.index)
    if (v < 0 && !TRACK_ALLOWLIST.some((s) => sel.includes(s))) {
      push('字距', 'BLOCK', rel, lineOf(m.index), `负字距 ${m[1]}${m[2]}`, sel)
    }
  }
}

// ---- 汇总 ----
const byKind = {}
for (const f of findings) {
  byKind[f.kind] ??= { BLOCK: 0, WARN: 0 }
  byKind[f.kind][f.level]++
}
const byFile = {}
for (const f of findings) {
  if (f.level !== 'BLOCK') continue
  byFile[f.file] = (byFile[f.file] || 0) + 1
}

const blocks = findings.filter((f) => f.level === 'BLOCK').length
console.log('排版检查（src/styles/*.css + src/**/*.vue）')
console.log('─'.repeat(52))
for (const [kind, c] of Object.entries(byKind)) {
  console.log(`  ${kind}  BLOCK ${String(c.BLOCK).padStart(4)}   WARN ${String(c.WARN).padStart(4)}`)
}
console.log('─'.repeat(52))
console.log(`  合计  BLOCK ${blocks}   WARN ${findings.length - blocks}`)

const topFiles = Object.entries(byFile).sort((a, b) => b[1] - a[1]).slice(0, 8)
if (topFiles.length) {
  console.log('\nBLOCK 最多的文件：')
  for (const [file, n] of topFiles) console.log(`  ${String(n).padStart(4)}  ${file}`)
}

const limit = LIST_ALL ? Infinity : 20
for (const kind of Object.keys(byKind)) {
  const rows = findings.filter((f) => f.kind === kind && f.level === 'BLOCK').slice(0, limit)
  if (!rows.length) continue
  console.log(`\n${kind} · BLOCK 明细${rows.length < findings.filter((f) => f.kind === kind && f.level === 'BLOCK').length ? `（前 ${rows.length} 条，--list 看全部）` : ''}：`)
  for (const r of rows) {
    console.log(`  ${r.file}:${r.line}  ${r.detail}${r.selector ? `   ← ${r.selector}` : ''}`)
  }
}

if (STRICT && blocks > 0) {
  console.error(`\n严格模式：存在 ${blocks} 处 BLOCK 级排版问题。`)
  process.exit(1)
}
console.log('\n（报告模式：exit 0；加 --strict 可在 CI 中阻断）')
