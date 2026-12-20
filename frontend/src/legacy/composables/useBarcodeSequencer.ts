import { ref } from 'vue'
import type { Ref } from 'vue'
import { http } from '../api'
import { barcodeDigitsAllowed, barcodeWidth, normalizeBarcodeInput } from '../barcodeInput'
import { ElMessage } from 'element-plus'

/**
 * 条码续号 / 解析 / 收集（RecordEdit 录入栏）的唯一实现。
 *
 * 三种输入形态：`+N`（本人基准号续 N 册）、`-N`（反向 N 册）、绝对条码号。
 * 位数校验对齐**当前图书库**的允许位数（按库设置优先，未设置回落全局；后端是权威）。
 * 续号基准是**当前编目员**的最后一条条码（不是全库最大值——多人并行录入时
 * 各续各的号段，见 `/holdings/last-barcode` 的 scope=operator）。
 *
 * 之前这套逻辑长在 RecordEdit 里；`useBarcodePreview` 需要 `parseBarcodeInput`
 * 作为注入依赖，抽出后 RecordEdit 改为从这里取再传下去。
 */
export function useBarcodeSequencer(opts: {
  currentLibId: Ref<number | undefined>
  barcodeInputValue: Ref<string>
  /** 条码输入框（校验失败时把焦点拉回去） */
  barcodeInput: Ref<{ focus?: () => void } | null>
}) {
  const { currentLibId, barcodeInputValue, barcodeInput } = opts

  // 单次续号册数上限（与后端注销/分页 500 口径对齐）：误扫长号或手滑多敲零位时
  // 不会一口气生成上百上千册，也避免预览请求被后端 400 拦下。
  const MAX_BATCH = 500

  // **当前图书库**允许的条码位数（可多个，如 [7,8]）：手工输入的短号按它左补零，
  // 且补零后的位数必须落在其中，否则不允许保存（后端有同一套硬校验）。
  // 初始值先放 8，`refreshLastBarcode` 会从 `/holdings/last-barcode` 拿到该库实际生效值。
  const barcodeDigits = ref<number[]>([8])
  const lastBarcode = ref('')
  // **全库**最后条码：只在"高于本人续号基准"时才有值，供条码框下方提示"别撞号"。
  // 导入进来的记录没有编目员归属——只显示本人的号会让人以为库里就那么大。
  const barcodeLibraryLast = ref('')

  // 基准号拆成「前缀 + 数字部分」。数字部分用 BigInt：条码允许 4–16 位，
  // Number 对 >15–16 位会舍入变号（见方案 §4.1 条码精度条目）。
  let lastPrefix = ''
  let lastNum: bigint | null = null
  let lastWidth = 8

  async function refreshLastBarcode() {
    try {
      // 默认 scope=operator：续号基准是**当前编目员**最后一条条码（不是全库最大值）——
      // 多个编目员并行录入时各续各的号段。后端在该编目员还没录过时回落到全库最大值，
      // 并用 `scope_used` 说明用了哪个。
      const d = (await http.get('/holdings/last-barcode',
                                { params: { library_id: currentLibId.value } })).data
      if (Array.isArray(d.barcode_digits) && d.barcode_digits.length) {
        barcodeDigits.value = d.barcode_digits
      }
      lastBarcode.value = d.last ?? ''
      const m = (d.last ?? '').match(/^(\D*?)(\d+)$/)
      lastPrefix = m?.[1] ?? ''
      lastNum = m ? BigInt(m[2]) : null
      lastWidth = m ? m[2].length : 8
      // 全库最大值**高于**本人基准号时才提示（导入的记录没有编目员归属，很容易出现
      // "本人还在 00000003、库里已经用到 0025265" 这种情况，不提示就是让人往坑里走）。
      barcodeLibraryLast.value = (d.library_num != null && d.library_num > (d.num ?? -1)
                                  && d.library_last && d.library_last !== d.last)
        ? String(d.library_last) : ''
    } catch {
      lastBarcode.value = ''; lastPrefix = ''; lastNum = null; lastWidth = 8; barcodeLibraryLast.value = ''
    }
  }

  /**
   * 当前图书库只允许「设置的条码位数」，不符就不给保存。
   * 返回错误文案；全部合规返回 undefined。**前后端都有这道校验**（后端是权威）。
   */
  function digitsError(codes: string[]): string | undefined {
    const bad = codes.find(c => !barcodeDigitsAllowed(c, barcodeDigits.value))
    if (!bad) return undefined
    const allowed = barcodeDigits.value.join(' / ')
    return `条码 ${bad} 为 ${barcodeWidth(bad)} 位，不在当前图书库的条码位数（${allowed} 位）内，不能保存。` +
           `如需使用，请先到「图书库管理」或导入页把该位数加入允许范围。`
  }

  function parseBarcodeInput(input: string): { codes: string[]; error?: string } {
    const v = input.trim()
    if (!v) return { codes: [], error: 'empty' }
    // +N：生成 N 册（last+1 .. last+N）；-N：last-1 起 N 册递减
    const rel = v.match(/^([+-])(\d+)$/)
    if (rel) {
      if (lastNum === null) return { codes: [], error: '尚无历史条码，无法使用 +/-' }
      const n = BigInt(rel[2])
      if (n > BigInt(MAX_BATCH)) {
        return { codes: [], error: `单次续号最多 ${MAX_BATCH} 册，本次请求 ${n} 册` }
      }
      const dir = rel[1] === '+' ? 1n : -1n
      if (dir === -1n && lastNum - n < 0n) {
        return { codes: [], error: `基准条码 ${lastBarcode.value} 不足 ${n} 册递减，无法生成负号条码` }
      }
      // 续号沿用**上一条条码的前缀与宽度**——前缀原样保留；历史条码的宽度未必还在
      // 允许集合里，一并交给 digitsError 拦下。数字部分 BigInt 推算，避免长号舍入变号。
      const codes = Array.from(
        { length: Number(n) }, (_, i) =>
          `${lastPrefix}${(lastNum! + dir * BigInt(i + 1)).toString().padStart(lastWidth, '0')}`)
      const err = digitsError(codes)
      return err ? { codes: [], error: err } : { codes }
    }
    // 绝对条码（单册，支持前缀+数字）：按当前图书库的位数左补零
    const code = normalizeBarcodeInput(v, barcodeDigits.value)
    if (code === null) return { codes: [], error: `条码无法识别：${v}` }
    const err = digitsError([code])
    return err ? { codes: [], error: err } : { codes: [code] }
  }

  // 图书库以条码号为核心：入库前必须能解析出至少一个条码。
  // 返回 null 表示校验未通过（已给出提示），调用方应中止保存。
  function collectBarcodes(): string[] | null {
    const parsed = parseBarcodeInput(barcodeInputValue.value)
    if (parsed.error && parsed.error !== 'empty') {
      ElMessage.error(parsed.error)          // 文案（识别失败 / 位数不符）由 parse 自带
      barcodeInput.value?.focus?.()
      return null
    }
    if (!parsed.codes.length) {
      ElMessage.warning('请先在下方「馆藏」处填写条码，再保存')
      barcodeInput.value?.focus?.()
      return null
    }
    return parsed.codes
  }

  return {
    barcodeDigits, lastBarcode, barcodeLibraryLast,
    refreshLastBarcode, parseBarcodeInput, collectBarcodes,
  }
}
