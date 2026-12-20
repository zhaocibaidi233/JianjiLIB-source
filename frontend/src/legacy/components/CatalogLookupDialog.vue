<template>
  <el-dialog :model-value="modelValue" :title="inLibrary ? '图书库已有记录' : '套录命中，请选择'"
    class="cand-dlg" width="780px" @keydown="onKeydown" @opened="onOpened" @closed="onClosed">
    <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
      :title="inLibrary
        ? libraryHint
        : `共 ${list.length} 条候选。选定后作为新记录进入套录编辑，填条码回车即可入库。`" />
    <!-- 库里已有 ≠ 只能用它。库内那条可能是多年前手编的、字段残缺，或者
         干脆不是同一本书——给一个明确的出口去看外部源怎么著录。 -->
    <div v-if="inLibrary && !hasExternal" class="cand-more">
      <span class="cand-more-hint">
        当前仅检索本馆图书库。需参考外部编目源的著录时，点此扩展检索。
      </span>
      <el-button :loading="otherBusy" data-cand-focus @click="emit('search-other')">
        <AppIcon name="search" :size="16" style="margin-right: 6px" />同时检索资源库 / Z39.50
      </el-button>
    </div>
    <div v-for="(c, i) in list" :key="i" class="cand-item" role="option"
      :tabindex="0" :aria-selected="selected === c" data-cand-focus
      :class="{ 'cand-item--on': selected === c }"
      @click="emit('row-click', c)" @focus="emit('row-focus', c)"
      @keydown.enter="onRowEnter(c, $event)" @keydown.space.prevent="emit('row-click', c)">
      <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
        <el-tag size="small" :type="c.record_id ? 'warning' : 'info'">{{ sourceLabel(c.source) }}</el-tag>
        <b style="font-size: 14px">{{ c.title || '（无题名）' }}</b>
        <span style="color: var(--app-text-muted); font-size: 13px">{{ c.author }}</span>
        <div style="flex: 1" />
        <!-- 图书库候选：点行是**选中**（还要再决定打开还是另编）；
             外部源候选（含"手动拉来的"）：点行即套录，保留按钮语义。 -->
        <el-tag v-if="c.record_id" size="small"
          :type="selected === c ? 'success' : 'info'">
          {{ selected === c ? '已选' : '选择' }}
        </el-tag>
        <el-button v-else size="small" type="primary">选用</el-button>
      </div>
      <div class="cand-meta">
        <span v-if="c.record_id">记录 #{{ c.record_id }}</span>
        <span v-if="c.volume">卷册号 {{ c.volume }}</span>
        <span v-if="c.publisher">出版者 {{ c.publisher }}</span>
        <span v-if="c.year">出版年 {{ c.year }}</span>
        <span v-if="c.isbn">ISBN {{ c.isbn }}</span>
        <span v-if="c.class_no">分类号 {{ c.class_no }}</span>
      </div>
    </div>
    <!-- 分页：只在"还有下一页"或已经翻过页时出现，避免单条命中时多一行噪音 -->
    <div v-if="page > 0 || hasMore" class="cand-pager">
      <span>第 {{ page + 1 }} 页</span>
      <el-button size="small" :disabled="page === 0 || looking || otherBusy"
        @click="emit('prev-page')">上一页</el-button>
      <el-button size="small" :disabled="!hasMore || looking || otherBusy"
        @click="emit('next-page')">下一页</el-button>
    </div>
    <template #footer>
      <template v-if="inLibrary">
        <el-button @click="emit('update:modelValue', false)">取消</el-button>
        <el-button :disabled="!selected" @click="emit('catalog-as-new')">
          作为新记录编目（另编一册）
        </el-button>
        <el-button ref="openBtn" type="primary" :disabled="!selected"
          @click="emit('open-selected')">
          打开已有条目（加复本）
        </el-button>
      </template>
      <el-button v-else @click="emit('update:modelValue', false)">取消</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
/**
 * 套录命中候选弹窗（FE-09 从 RecordEdit.vue 拆出）。
 *
 * 本组件只负责弹窗的呈现与键盘焦点行为；检索 / 候选选择 / 打开已有条目 /
 * 另编一册的编排仍留在页面的 useCatalogLookup。父子之间靠 props + 事件对齐：
 * 选中哪条、是否库内命中、外部源是否已拉取、翻页状态都是页面算好的只读值；
 * 点行、确认、翻页、扩展检索等动作全部 emit 回页面。
 *
 * 焦点行为与拆分前一致：弹窗打开后只在"库内命中"时聚焦主按钮「打开已有条目」；
 * 方向键在卡片 / 按钮间移动焦点，按钮上回车 / 空格 = 执行该按钮。
 */
import { nextTick, ref } from 'vue'
import AppIcon from '../../components/AppIcon.vue'
import { sourceLabel } from '../../lib/displayLabels'
import { moveFocus } from '../composables/candFocus'

const props = defineProps<{
  modelValue: boolean
  list: any[]
  selected: any | null
  inLibrary: boolean
  hasExternal: boolean
  libraryHint: string
  otherBusy: boolean
  looking: boolean
  page: number
  hasMore: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [v: boolean]
  'row-click': [c: any]
  'row-focus': [c: any]
  'confirm': [c: any]
  'open-selected': []
  'catalog-as-new': []
  'search-other': []
  'prev-page': []
  'next-page': []
  'closed': []
}>()

const openBtn = ref<any>(null)

/** 弹窗打开后聚焦主按钮「打开已有条目」：只有一条命中时回车即可打开（常用路径）。 */
function onOpened() {
  if (!props.inLibrary) return
  nextTick(() => {
    // el-button 实例可能暴露 $el（原生 button），焦点回退两级都试一遍。
    const el: any = openBtn.value
    ;(el?.$el ?? el)?.focus?.()
  })
}

/**
 * 卡片回车确认。焦点落在行内「选用」按钮上时**不**在这里重复触发——
 * 按钮的回车交给原生 button 行为，避免 row confirm 与按钮 click 叠加成双重选用。
 */
function onRowEnter(c: any, e: KeyboardEvent) {
  if ((e.target as HTMLElement)?.tagName === 'BUTTON') return
  e.preventDefault()
  emit('confirm', c)
}

/**
 * 弹窗内方向键移动焦点（具体"下一个是谁"在 candFocus.ts，纯函数单独可测）。
 * 按钮上的回车 / 空格走原生 button 默认动作，这里不再手动 `active.click()`，
 * 否则原生 click 与手动 click 叠加成双重选用。
 */
function onKeydown(e: KeyboardEvent) {
  if (moveFocus(document.querySelector('.cand-dlg'), e.key)) { e.preventDefault(); return }
}
</script>

<style scoped>
/* 套录候选条目：整行可点，悬停高亮 */
.cand-item {
  border: 1px solid var(--app-border); border-radius: 6px; padding: 10px 12px;
  margin-bottom: 8px; cursor: pointer;
}
.cand-item:hover { border-color: var(--el-color-primary); background: color-mix(in srgb, var(--app-primary) 5%, var(--app-surface)); }
/* 键盘走到哪一条要看得出来。用 :focus-visible —— 鼠标点出来的焦点不画圈，
   免得点一下满屏都是框。 */
.cand-item:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}
/* 图书库候选的选中态（点行选中，再用底部按钮决定"打开已有"还是"另编一册"） */
.cand-item--on { border-color: var(--el-color-primary); background: var(--app-menu-active-bg); box-shadow: 0 0 0 1px var(--el-color-primary) inset; }
/* 「库里已有」时的扩展检索入口：做成带边框的动作区，而不是行内链接——
   链接样式太弱，新编目员看不出那里能点。 */
/* 说明文字靠左、按钮靠右：按钮是动作，落在右下角光标自然停留的位置。
   用 `space-between` 而不是给按钮加 `margin-left:auto`——后者要穿透 ElButton 的
   内部结构（scoped 样式选不中），换 DOM 顺序 + 容器对齐更稳，也不依赖子组件实现。 */
.cand-more {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin: -2px 0 12px;
  padding: 10px 12px;
  border: 1px dashed var(--app-border);
  border-radius: 8px;
}
.cand-more-hint { font-size: var(--font-size-sm); color: var(--app-text-muted); flex: 1 1 260px; }
/* 候选分页：靠右，与底部按钮同侧 */
.cand-pager {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 10px;
  font-size: var(--font-size-sm);
  color: var(--app-text-muted);
}
.cand-meta {
  display: flex; gap: 16px; flex-wrap: wrap;
  font-size: 12px; color: var(--app-text-muted); margin-top: 6px;
}
</style>
