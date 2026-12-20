/**
 * 编目表单本地草稿自动保存（FE-02）。
 *
 * 会话失效 / 浏览器意外关闭后，长表单不该丢稿：编辑态按「记录身份」落到
 * localStorage，保存成功后清掉；再次进入同一记录时提示恢复。
 *
 * 身份口径：
 *  - 新建（/records/new）→ `new`
 *  - 套录底稿（/records/temp）→ `temp`
 *  - 已入库记录 → `record:<id>`
 * 草稿内额外记 recordId，防止 A 记录的草稿被恢复到 B 记录上。
 */
import { onBeforeUnmount, ref, watch, type WatchSource } from 'vue'

export type DraftKind = 'new' | 'temp' | 'record'

export interface RecordDraft {
  kind: DraftKind
  recordId: number | null
  savedAt: number
  /** 账号 / 图书库隔离段（可选，缺省为空串）。 */
  scope?: string
  /** `editSnapshot()` 序列化后的编辑态 JSON 字符串。 */
  snapshot: string
}

const DRAFT_PREFIX = 'jianji.record.draft.'
/** 输入停止后多久落草稿（毫秒）。 */
const SAVE_DEBOUNCE = 1_500
/** 草稿有效期：超过就视为陈旧草稿，不再提示恢复（公用电脑 / 隔日复编场景）。 */
const DRAFT_TTL_MS = 7 * 24 * 60 * 60 * 1_000

function storageKey(kind: DraftKind, recordId: number | null, scope?: string): string {
  const base = `${DRAFT_PREFIX}${kind === 'record' ? `record:${recordId}` : kind}`
  // 身份作用域（编目员 id + 图书库 id）：公用电脑上不同账号 / 不同库之间不串稿。
  // 缺省为空串时沿用旧键，保持已有草稿与测试兼容。
  return scope ? `${base}:${scope}` : base
}

export interface RecordDraftOptions {
  /** 当前记录身份；`scope` 为可选的账号/图书库隔离段。 */
  identity: () => { kind: DraftKind; recordId: number | null; scope?: string }
  /** 取当前编辑快照（同 RecordEdit 的 editSnapshot）。 */
  takeSnapshot: () => string
  /** 快照是否为空：空表单不落草稿，避免把初始态存成"待恢复草稿"。 */
  isEmpty: (snapshot: string) => boolean
  /**
   * 当前是否真的需要保存草稿（可选；缺省始终允许）。
   * RecordEdit 用 `draftReady && isDirty` 防止「刚加载的默认值」被当成用户草稿：
   * 之前新建页一加载就落草稿，导致每次进入都弹恢复提示。
   */
  shouldSave?: () => boolean
}

export function useRecordDraft(options: RecordDraftOptions) {
  /** 当前可恢复的草稿（已通过身份校验）；无则为 null。 */
  const draftAvailable = ref<RecordDraft | null>(null)
  let timer: ReturnType<typeof setTimeout> | null = null

  function persist(draft: RecordDraft) {
    try {
      localStorage.setItem(storageKey(draft.kind, draft.recordId, draft.scope), JSON.stringify(draft))
    } catch {
      /* 隐私模式 / 存储满：草稿不落盘，不阻断编辑 */
    }
  }

  /** 读取当前身份对应的草稿；身份不匹配 / 已过期时返回 null。 */
  function peekDraft(): RecordDraft | null {
    const { kind, recordId, scope } = options.identity()
    try {
      const raw = localStorage.getItem(storageKey(kind, recordId, scope))
      if (!raw) return null
      const parsed = JSON.parse(raw) as Partial<RecordDraft>
      if (parsed.kind !== kind) return null
      if (kind === 'record' && parsed.recordId !== recordId) return null
      if (typeof parsed.snapshot !== 'string' || typeof parsed.savedAt !== 'number') return null
      // TTL：陈旧草稿不再提示恢复（避免隔日复编捞回上一次的旧稿）。
      if (Date.now() - parsed.savedAt > DRAFT_TTL_MS) return null
      return {
        kind,
        recordId: typeof parsed.recordId === 'number' ? parsed.recordId : null,
        savedAt: parsed.savedAt,
        snapshot: parsed.snapshot,
      }
    } catch {
      return null
    }
  }

  /** 立即落草稿（非空且确有用户修改才写）。 */
  function saveDraft() {
    if (options.shouldSave && !options.shouldSave()) return
    const snapshot = options.takeSnapshot()
    if (options.isEmpty(snapshot)) return
    const { kind, recordId, scope } = options.identity()
    persist({ kind, recordId, scope, savedAt: Date.now(), snapshot })
  }

  /** 防抖落草稿：连续输入只在停顿后写一次。 */
  function scheduleSave() {
    if (timer !== null) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      saveDraft()
    }, SAVE_DEBOUNCE)
  }

  /** 保存成功后清除本身份草稿。 */
  function clearDraft() {
    const { kind, recordId, scope } = options.identity()
    try {
      localStorage.removeItem(storageKey(kind, recordId, scope))
    } catch {
      /* 忽略存储异常 */
    }
    draftAvailable.value = null
  }

  /**
   * 进入页面后挂接：读取已有草稿。页面据此弹恢复确认；
   * 确认恢复后调用 `markRestored()`，放弃则 `clearDraft()`。
   *
   * 传入 `currentSnapshot` 时，若旧草稿与当前刚加载的干净基线完全一致
   * （旧版本把默认值/初始态存成了草稿），直接清掉，不再打扰用户。
   */
  function arm(currentSnapshot?: string) {
    const found = peekDraft()
    if (found && currentSnapshot !== undefined && found.snapshot === currentSnapshot) {
      clearDraft()
      return
    }
    draftAvailable.value = found
  }

  function markRestored() {
    draftAvailable.value = null
  }

  /** 监听编辑态变化并防抖落草稿（ref / reactive / computed 混合传入）。 */
  function watchForm(sources: unknown[]) {
    watch(
      sources as WatchSource[],
      () => scheduleSave(),
      { deep: true, flush: 'sync' },
    )
  }

  onBeforeUnmount(() => {
    // 卸载前先把防抖未落盘的草稿 flush 一次：只清定时器会丢掉停顿前最后一次编辑。
    saveDraft()
    if (timer !== null) { clearTimeout(timer); timer = null }
  })

  return { draftAvailable, arm, peekDraft, saveDraft, scheduleSave, clearDraft, markRestored, watchForm }
}
