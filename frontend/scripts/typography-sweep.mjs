#!/usr/bin/env node
// 排版收敛工具：把半像素字号与低于下限的字号改成令牌/整数档。
//
// 默认只预览，不改文件：
//   node scripts/typography-sweep.mjs src/styles/admin.css
//   node scripts/typography-sweep.mjs src/styles/admin.css --apply
//   node scripts/typography-sweep.mjs src/styles/admin.css --apply --bump-sub12
//   node scripts/typography-sweep.mjs src/admin/views/Labels.vue --apply --bump-sub12
//
// 支持 .css 与 .vue（.vue 只处理 <style> 块内的 CSS；scss/less/stylus 块跳过）。
//
// 规则（按顺序）：
//   1. 已是 var()/clamp()/calc()/rem/em 的声明不动。
//   2. 选择器命中 ALLOWLIST（装饰性/密度敏感）的不动。
//   3. 半像素且目标 ≥12px：11.5→--font-size-xs(12) 12.5→--font-size-sm(13)
//      13.5→--font-size-base(14) 14.5→15px 15.5→16px
//   4. 其余半像素（<12px）：取整到最近的整数（只消除半像素，不抬高到 12px）
//   5. --bump-sub12：把 <12px 的整数档抬到 --font-size-xs(12)，
//      但同一规则里有 height/min-height ≤ 22px 的固定高度元素跳过（会溢出）。
//
// 实现方式：用 postcss 只读解析定位声明，再按偏移量做字符串替换，
// 不经过 postcss 序列化，避免重排格式与行尾。
import { readFileSync, writeFileSync } from 'node:fs'
import { basename } from 'node:path'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const postcss = require('postcss')

const ALLOWLIST = [
  '.brand-en', '.amb-en', '.book-mini', '.cover-text', '.avatar-sm', '.chart-axis', '.kbd',
]

const TOKEN_MAP = {
  11.5: 'var(--font-size-xs)',
  12.5: 'var(--font-size-sm)',
  13.5: 'var(--font-size-base)',
  14.5: '15px',
  15.5: '16px',
}

const args = process.argv.slice(2)
const APPLY = args.includes('--apply')
const BUMP_SUB12 = args.includes('--bump-sub12')
const SHOW_ALL = args.includes('--all')
const excludeArg = args.find((a) => a.startsWith('--exclude='))
const EXCLUDE = excludeArg ? new RegExp(excludeArg.slice('--exclude='.length)) : null
const files = args.filter((a) => !a.startsWith('--'))

if (!files.length) {
  console.error('用法：node scripts/typography-sweep.mjs <css|vue 文件...> [--apply] [--bump-sub12] [--all] [--exclude=<正则>]')
  process.exit(2)
}

function ruleOf(decl) {
  let node = decl.parent
  while (node && node.type !== 'rule') node = node.parent
  return node
}

function hasTightFixedHeight(rule) {
  if (!rule) return false
  for (const d of rule.nodes || []) {
    if (d.type !== 'decl') continue
    if (d.prop !== 'height' && d.prop !== 'min-height') continue
    const m = /^([0-9.]+)px$/.exec(d.value.trim())
    if (m && Number.parseFloat(m[1]) <= 22) return true
  }
  return false
}

// .css 整文件即一个块；.vue 拆出每个 <style> 块并记录其在文件中的起始偏移。
function styleBlocks(source, file) {
  if (!file.endsWith('.vue')) return [{ css: source, offset: 0 }]
  const blocks = []
  const re = /<style([^>]*)>([\s\S]*?)<\/style>/g
  let m
  while ((m = re.exec(source))) {
    const attrs = m[1] || ''
    if (/lang\s*=\s*["'](scss|sass|less|stylus)["']/.test(attrs)) {
      blocks.push({ css: null, why: `样式块使用${attrs.trim()}，未编译，暂不处理` })
      continue
    }
    const open = m[0].indexOf('>')
    const offset = m.index + open + 1
    // 独立打印文档（win.document.write(`...<style>…`）里没有 app 的自定义属性，
    // 把 px 换成 var() 会让声明失效并回退到继承字号，必须跳过。
    const backticksBefore = (source.slice(0, offset).match(/`/g) || []).length
    if (backticksBefore % 2 === 1) {
      blocks.push({ css: null, why: '位于 JS 模板字符串（独立打印文档）内，改动会脱离令牌' })
      continue
    }
    blocks.push({ css: m[2], offset })
  }
  if (!blocks.length) blocks.push({ css: null, why: '文件里没有 <style> 块' })
  return blocks
}

let totalChanged = 0

for (const file of files) {
  const source = readFileSync(file, 'utf8')
  const edits = []
  const skipped = []

  for (const block of styleBlocks(source, file)) {
    if (!block.css) {
      skipped.push({ selector: '(style 块)', raw: '-', why: block.why })
      continue
    }
    let root
    try {
      root = postcss.parse(block.css, { from: file })
    } catch (e) {
      skipped.push({ selector: '(解析)', raw: '-', why: `解析失败：${String(e.message).slice(0, 60)}` })
      continue
    }

    root.walkDecls('font-size', (decl) => {
      const raw = decl.value.trim()
      if (!/^[0-9.]+px$/.test(raw)) return
      const px = Number.parseFloat(raw)
      const rule = ruleOf(decl)
      const selector = rule ? rule.selector : '(unknown)'

      if (ALLOWLIST.some((s) => selector.includes(s))) {
        skipped.push({ selector, raw, why: '白名单（装饰性）' })
        return
      }

      if (EXCLUDE && EXCLUDE.test(selector)) {
        skipped.push({ selector, raw, why: '被 --exclude 排除' })
        return
      }

      let next = null
      if (px in TOKEN_MAP) {
        next = TOKEN_MAP[px]
      } else if (!Number.isInteger(px)) {
        next = `${Math.round(px)}px`            // 规则 4：只取整
      } else if (BUMP_SUB12 && px < 12) {
        if (hasTightFixedHeight(rule)) {
          skipped.push({ selector, raw, why: '固定高度 ≤22px，抬到 12px 会溢出' })
          return
        }
        next = 'var(--font-size-xs)'
      }

      if (!next || next === raw) return

      // 只在**本条声明自身**的文本里定位值，避免同规则里出现相同数值时
      // `indexOf` 命中后面的声明而误替换。`decl.toString()` 即源码里的原样文本
      // （保留 raws.between 等间距），font-size 的值不会和属性名重名。
      const declStart = block.offset + decl.source.start.offset
      const declText = decl.toString()
      const rel = declText.lastIndexOf(raw)
      if (rel < 0) {
        skipped.push({ selector, raw, why: '定位失败' })
        return
      }
      const valueStart = declStart + rel
      edits.push({ start: valueStart, end: valueStart + raw.length, from: raw, to: next, selector })
    })
  }

  console.log(`\n${basename(file)}：可改 ${edits.length} 处，跳过 ${skipped.length} 处`)
  const shown = SHOW_ALL ? edits : edits.slice(0, 40)
  for (const e of shown) {
    console.log(`  ${e.from.padEnd(8)} → ${e.to.padEnd(24)} ${e.selector.replace(/\s+/g, ' ').slice(0, 70)}`)
  }
  if (edits.length > shown.length) console.log(`  … 另有 ${edits.length - shown.length} 处（加 --all 看全部）`)
  for (const s of skipped.slice(0, 15)) {
    console.log(`  跳过 ${s.raw.padEnd(8)} ${s.why}  ← ${s.selector.slice(0, 60)}`)
  }
  if (skipped.length > 15) console.log(`  … 另有 ${skipped.length - 15} 处跳过`)

  if (!APPLY || !edits.length) continue

  // 按偏移量倒序替换，避免位置漂移
  let out = source
  for (const e of [...edits].sort((a, b) => b.start - a.start)) {
    out = out.slice(0, e.start) + e.to + out.slice(e.end)
  }
  writeFileSync(file, out, 'utf8')
  totalChanged += edits.length
  console.log(`  已写入 ${file}`)
}

if (APPLY) console.log(`\n合计改动 ${totalChanged} 处。`)
else console.log('\n（预览模式：加 --apply 才会写文件）')
