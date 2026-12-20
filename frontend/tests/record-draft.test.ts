import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { useRecordDraft, type DraftKind, type RecordDraft } from '../src/legacy/composables/useRecordDraft'

interface Identity { kind: DraftKind; recordId: number | null }

function setupDraft(identity: () => Identity, snapshot: () => string, isEmpty: (s: string) => boolean,
  shouldSave?: () => boolean) {
  let api: ReturnType<typeof useRecordDraft> | undefined
  const Comp = defineComponent({
    setup() {
      api = useRecordDraft({ identity, takeSnapshot: snapshot, isEmpty, shouldSave })
      return () => h('div')
    },
  })
  mount(Comp)
  return api!
}

const NON_EMPTY = JSON.stringify({
  fields: [{ tag: '200', sf: [['a', '平凡的世界']] }],
  leader: 'abc',
  extra: { bookNo: 'I247.57' },
  location: '阅览室',
  barcode: '0001',
  priceDraft: '35.00',
})

beforeEach(() => {
  localStorage.clear()
})

describe('草稿存取与身份隔离', () => {
  it('非空快照落草稿，peek 回读内容与时间', () => {
    const identity = () => ({ kind: 'new' as const, recordId: null })
    const draft = setupDraft(identity, () => NON_EMPTY, () => false)

    draft.saveDraft()
    const peeked = draft.peekDraft()
    expect(peeked).not.toBeNull()
    expect(peeked!.kind).toBe('new')
    expect(peeked!.snapshot).toBe(NON_EMPTY)
    expect(peeked!.savedAt).toBeTypeOf('number')
  })

  it('shouldSave 为 false 时不落草稿（新建页初始默认值不算草稿）', () => {
    const draft = setupDraft(
      () => ({ kind: 'new', recordId: null }),
      () => NON_EMPTY,
      () => false,
      () => false,
    )
    draft.saveDraft()
    expect(localStorage.getItem('jianji.record.draft.new')).toBeNull()
  })

  it('arm(currentSnapshot) 自动清理与干净基线一致的旧草稿', () => {
    const identity = () => ({ kind: 'new' as const, recordId: null })
    const seed = setupDraft(identity, () => NON_EMPTY, () => false)
    seed.saveDraft()
    expect(localStorage.getItem('jianji.record.draft.new')).not.toBeNull()

    const draft = setupDraft(identity, () => NON_EMPTY, () => false)
    draft.arm(NON_EMPTY)
    expect(draft.draftAvailable.value).toBeNull()
    expect(localStorage.getItem('jianji.record.draft.new')).toBeNull()
  })

  it('空表单不落草稿', () => {
    const empty = JSON.stringify({ fields: [], extra: {}, location: '', barcode: '', priceDraft: '' })
    const draft = setupDraft(
      () => ({ kind: 'new', recordId: null }),
      () => empty,
      () => true,
    )
    draft.saveDraft()
    expect(localStorage.getItem('jianji.record.draft.new')).toBeNull()
  })

  it('记录身份不匹配时不恢复别人的草稿', () => {
    const other = () => ({ kind: 'record' as const, recordId: 5 })
    const seed = setupDraft(other, () => NON_EMPTY, () => false)
    seed.saveDraft()

    const current = () => ({ kind: 'record' as const, recordId: 6 })
    const draft = setupDraft(current, () => NON_EMPTY, () => false)
    expect(draft.peekDraft()).toBeNull()
  })

  it('保存成功后清除本身份草稿', () => {
    const identity = () => ({ kind: 'record' as const, recordId: 7 })
    const draft = setupDraft(identity, () => NON_EMPTY, () => false)
    draft.saveDraft()
    expect(localStorage.getItem('jianji.record.draft.record:7')).not.toBeNull()

    draft.clearDraft()
    expect(localStorage.getItem('jianji.record.draft.record:7')).toBeNull()
    expect(draft.draftAvailable.value).toBeNull()
  })

  it('arm 读取已有草稿，markRestored / clearDraft 复位标记', () => {
    const identity = () => ({ kind: 'temp' as const, recordId: null })
    const seed = setupDraft(identity, () => NON_EMPTY, () => false)
    seed.saveDraft()

    const draft = setupDraft(identity, () => NON_EMPTY, () => false)
    draft.arm()
    expect(draft.draftAvailable.value?.kind).toBe('temp')
    draft.markRestored()
    expect(draft.draftAvailable.value).toBeNull()
  })
})

describe('防抖落草稿', () => {
  it('连续输入只在停顿后写一次', () => {
    vi.useFakeTimers()
    const snapshot = ref(NON_EMPTY)
    const draft = setupDraft(
      () => ({ kind: 'new' as const, recordId: null }),
      () => snapshot.value,
      () => false,
    )

    draft.scheduleSave()
    draft.scheduleSave()
    expect(localStorage.getItem('jianji.record.draft.new')).toBeNull()

    vi.advanceTimersByTime(1_500)
    expect(localStorage.getItem('jianji.record.draft.new')).not.toBeNull()
    vi.useRealTimers()
  })

  it('watchForm 监听编辑态变化并防抖保存', () => {
    vi.useFakeTimers()
    const simple = ref('')
    const draft = setupDraft(
      () => ({ kind: 'new' as const, recordId: null }),
      () => NON_EMPTY,
      () => false,
    )
    draft.watchForm([simple])

    simple.value = '改了分类号'
    vi.advanceTimersByTime(1_500)
    expect(localStorage.getItem('jianji.record.draft.new')).not.toBeNull()
    vi.useRealTimers()
  })
})

// 类型守护：确保 RecordDraft 形状可构造
const _sample: RecordDraft = {
  kind: 'record',
  recordId: 1,
  savedAt: 1_700_000_000_000,
  snapshot: NON_EMPTY,
}
void _sample
