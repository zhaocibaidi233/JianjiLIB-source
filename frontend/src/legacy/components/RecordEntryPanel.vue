<template>
  <!-- 侧栏「录入面板 + 馆藏」（FE-09 从 RecordEdit.vue 拆出）。
       状态仍全部留在页面：本组件只负责版面、事件转发与焦点绑定；
       六个输入框的 ref 由页面持有（usePanelNav 靠它们做 ↑/↓ 与回车跳格）。 -->
  <el-card shadow="never" class="entry-panel">
    <template #header>
      <div style="display: flex; align-items: center; gap: 6px">
        <AppIcon name="edit" :size="16" /><span>录入</span>
      </div>
    </template>

    <ModeBar :catalog-mode="catalogMode" :shelf-no-enabled="shelfNoEnabled"
      :optimize-auto="optimizeAuto" :optimizing="optimizing"
      @toggle-catalog-mode="emit('toggleCatalogMode')" @toggle-shelf-no="emit('toggleShelfNo')"
      @toggle-optimize="emit('toggleOptimize')" @optimize="emit('optimize')" />
    <el-form label-width="70px" size="default" @submit.prevent @keydown="emit('panelArrow', $event)">
      <el-form-item label="馆藏地点">
        <el-select :model-value="location" filterable allow-create default-first-option
          placeholder="" style="width: 100%" data-jump="isbn" @blur="emit('locationBlur', $event)"
          :title="locationFromMemory ? '已记住上次选择' : '馆藏地点在「字典中心」维护，也可临时输入'"
          @update:model-value="emit('update:location', $event)">
          <el-option v-for="loc in locationOptions" :key="loc" :label="loc" :value="loc" />
        </el-select>
      </el-form-item>
      <!-- 分区细线：把「馆藏信息」与「套录」在视觉上分开，少一层脑内分组 -->
      <div class="panel-sep" />
      <!-- 就地套录：一个框吃三种输入 —— ISBN / 题名 / 责任者，由后端判断走哪条路。
           标签写「套录」（原为「ISBN」）——写「套录 ISBN」会在 70px 标签宽里折成两行。
           `data-field="isbn"` 保留旧 key：录入栏的 ↑/↓ 行移动与回车跳格链都按它认字段。 -->
      <el-form-item label="套录" class="lookup-item"
        @click="isbnInput?.value?.focus?.()">
        <el-input :ref="isbnInput" :model-value="isbnLookup" data-field="isbn"
          placeholder="ISBN / 题名 / 责任者" @keyup.enter.prevent="emit('lookupEnter', $event)"
          @update:model-value="emit('update:isbnLookup', $event)">
          <template #append>
            <!-- 单一入口：ISBN 走一键直取底稿，题名/责任者走通用候选检索。
                 Ctrl+Enter 始终走通用检索，保留比较多个来源的能力。 -->
            <el-button
              :loading="quickBusy || looking"
              :disabled="!isbnLookup.trim()"
              :aria-label="isIsbnLike ? '一键套录' : '套录检索'"
              :title="isIsbnLike
                ? '一键套录（ISBN）；Ctrl+Enter 查看全部候选来源'
                : '套录检索；Ctrl+Enter 查看全部候选来源'"
              @click="emit('primaryLookup')"
            >
              <AppIcon :name="isIsbnLike ? 'lightning' : 'search'" :size="16" />
            </el-button>
          </template>
        </el-input>
      </el-form-item>
      <!-- 分类号 + 书次号 + 卷册号 三站一行，直接读作索书号（I247.5/15[:上册]）。
           分类号是纯输入框；卷册号并进本行：三者同属"号"，视觉上应连读。 -->
      <el-form-item label="分类号">
        <div class="callno-row">
          <!-- 分类号 / 书次号 / 卷册号 / 排架号都显示 `simple`、`extra` 里的同一份状态（与简编表单组6
               同一个响应式属性，两处输入框天然同步），但本组件不直接改 prop 对象：
               一律 emit 回去由页面写回（Vue 单向数据流，vue/no-mutating-props）。 -->
          <el-input :ref="classNoInput" :model-value="simple['690a']" class="callno-cls"
            data-field="classNo" @keyup.enter="emit('classNoEnter')"
            @update:model-value="emit('update:simpleField', '690a', $event)" />
          <span class="callno-sep">/</span>
          <el-input :ref="bookNoInput" :model-value="extra.bookNo" class="callno-no"
            data-field="bookNo" placeholder="书次号" aria-label="书次号"
            @input="emit('bookNoTouch')" @keyup.enter="emit('bookNoEnter')"
            @update:model-value="emit('update:extraField', 'bookNo', $event)" />
          <!-- 卷册号：可手输 + 可下拉 + 可清空；选项与简编表单组6 同源 VOLUME_OPTIONS。 -->
          <el-select :ref="volumeInput" :model-value="extra.volume" filterable allow-create clearable
            class="callno-vol" data-field="volume" placeholder="卷册号"
            @blur="emit('volumeBlur', $event)" @keyup.enter="emit('volumeEnter')"
            @update:model-value="emit('update:extraField', 'volume', $event)">
            <el-option v-for="o in VOLUME_OPTIONS" :key="o.value"
              :label="o.value" :value="o.value" />
          </el-select>
        </div>
      </el-form-item>
      <!-- 排架号：记录级列（→ 905$c），手工录入；受上方开关控制。
           框尾 ± 是"同一排书架连编"的省事键：把结尾数字加减一；没有结尾数字时置灰。
           两个键必须 type="button"，否则在 el-form 里会当提交键。 -->
      <el-form-item v-if="shelfNoEnabled" label="排架号">
        <el-input :model-value="extra.shelfNo" class="shelfno-input" :title="shelfNoTitle"
          @keyup.enter="emit('shelfNoEnter')"
          @update:model-value="emit('update:extraField', 'shelfNo', $event)">
          <template #append>
            <span class="shelfno-step">
              <button type="button" class="shelfno-step__btn" :disabled="!shelfNoCanStep(-1)"
                title="结尾数字减一（G-2 → G-1）" @click="emit('shelfStep', -1)">−</button>
              <button type="button" class="shelfno-step__btn" :disabled="!shelfNoCanStep(1)"
                title="结尾数字加一（G-1 → G-2）" @click="emit('shelfStep', 1)">+</button>
            </span>
          </template>
        </el-input>
        <div v-if="shelfNoWarning" class="suggest-line">{{ shelfNoWarning }}</div>
      </el-form-item>
      <!-- 分区细线：把「索书号」与「价格/条码」分开 -->
      <div class="panel-sep" />
      <el-form-item label="价格">
        <!-- 价格框 + 结果浮层 + 失败提示整块搬进 components/PriceInput.vue。
             数据仍是页面的：priceDraft（草稿）+ 只读的 priceResult / priceCommitError。 -->
        <PriceInput :ref="priceInput" :model-value="priceDraft" :currency="currency"
          :result="priceResult" :error="priceCommitError"
          @update:model-value="emit('update:priceDraft', $event)"
          @commit="emit('priceCommit')" @enter="emit('priceEnter')" />
      </el-form-item>
      <el-form-item label="条码" required>
        <el-input :ref="barcodeInput" :model-value="barcodeInputValue" size="large"
          class="barcode-input" style="width: 100%" data-field="barcode"
          @keyup.enter="emit('barcodeEnter')"
          @update:model-value="emit('update:barcodeInputValue', $event)" />
        <!-- 预览行 + 冲突行搬进 components/BarcodePreviewLine.vue：
             两段文本都是 useBarcodePreview 算好的（250ms 去抖 + 最新值获胜），组件零状态。 -->
        <BarcodePreviewLine :preview-text="barcodePreviewText"
          :last-barcode="lastBarcode" :digits="barcodeDigits"
          :conflicts="barcodeConflicts" :library-last="barcodeLibraryLast" />
      </el-form-item>
    </el-form>
    <div v-if="optApplied.length" style="margin-top: 10px">
      <el-tag v-for="(a, i) in optApplied" :key="'o'+i" type="success" size="small"
        style="margin: 2px 4px 0 0">{{ a }}</el-tag>
    </div>

    <!-- 侧栏「馆藏列表」：整块搬到 components/HoldingList.vue（块 F）。
         三个动作都 emit 回本页：save/delete 要动记录字段与二次确认，
         print 走路由（组件不引 useRouter，可独立测）。 -->
    <HoldingList :holdings="holdings" :volume="String(extra.volume ?? '')"
      :shelf-no="String(extra.shelfNo ?? '')"
      :shelf-no-enabled="shelfNoEnabled"
      @save="emit('holdingSave', $event)" @delete="emit('holdingDelete', $event)"
      @print="emit('holdingPrint')" />
  </el-card>
</template>

<script setup lang="ts">
/**
 * 录入面板（拆自 RecordEdit.vue 侧栏）。
 *
 * ## 零状态原则
 * 面板本身不持有任何编辑态：表单值、草稿、结果提示、馆藏列表全部由页面传入，
 * 所有动作（套录、索书号、价格、条码、馆藏增删）都 emit 回页面处理。
 *
 * ## 焦点 ref 为什么从 props 传进来
 * 页面的 usePanelNav 用六个输入框 ref 做 ↑/↓ 行移动与回车跳格；这些 ref 归页面
 * 所有，本组件在模板上把元素绑回同一组 ref 对象。PriceInput 仍按组件实例 expose
 * 的 `.focus()` 调用。
 */
import type { Ref } from 'vue'
import AppIcon from '../../components/AppIcon.vue'
import ModeBar from './ModeBar.vue'
import PriceInput from './PriceInput.vue'
import BarcodePreviewLine from './BarcodePreviewLine.vue'
import HoldingList from './HoldingList.vue'
import { VOLUME_OPTIONS } from '../volume'

defineProps<{
  catalogMode: 'catalog' | 'barcode'
  shelfNoEnabled: boolean
  optimizeAuto: boolean
  optimizing: boolean
  location: string | null
  locationOptions: string[]
  locationFromMemory: boolean
  isbnLookup: string
  quickBusy: boolean
  looking: boolean
  isIsbnLike: boolean
  simple: Record<string, string>
  extra: Record<string, string | number | null>
  shelfNoCanStep: (dir: number) => boolean
  bookNoTouched: boolean
  shelfNoWarning: string | null
  shelfNoTitle: string
  priceDraft: string
  currency: string
  priceResult: string
  priceCommitError: boolean
  barcodeInputValue: string
  barcodePreviewText: string
  lastBarcode: string
  barcodeDigits: number[]
  barcodeConflicts: string[]
  barcodeLibraryLast?: string
  optApplied: string[]
  holdings: any[]
  isbnInput: Ref<any>
  classNoInput: Ref<any>
  bookNoInput: Ref<any>
  volumeInput: Ref<any>
  priceInput: Ref<any>
  barcodeInput: Ref<any>
}>()

const emit = defineEmits<{
  'update:location': [v: string]
  'update:isbnLookup': [v: string]
  'update:priceDraft': [v: string]
  'update:barcodeInputValue': [v: string]
  /** 分类号写回 simple['690a']（页面持有 simple，本组件不直接改 prop） */
  'update:simpleField': [key: string, value: string]
  /** 书次号 / 卷册号 / 排架号写回 extra 的记录级字段 */
  'update:extraField': [key: 'bookNo' | 'volume' | 'shelfNo', value: string | number | null]
  'toggleCatalogMode': []
  'toggleShelfNo': []
  'toggleOptimize': []
  'optimize': []
  'panelArrow': [e: KeyboardEvent]
  'locationBlur': [e: FocusEvent]
  'lookupEnter': [e: KeyboardEvent]
  'primaryLookup': []
  'classNoEnter': []
  'bookNoEnter': []
  'bookNoTouch': []
  'volumeEnter': []
  'volumeBlur': [e: FocusEvent]
  'shelfNoEnter': []
  'shelfStep': [dir: number]
  'priceCommit': []
  'priceEnter': []
  'barcodeEnter': []
  'holdingSave': [row: any]
  'holdingDelete': [row: any]
  'holdingPrint': []
}>()
</script>

<style scoped>
.entry-panel :deep(.el-form-item) { margin-bottom: 8px; }
/* 录入栏分区细线：馆藏信息 / 套录 / 索书号 / 价格条码，少一层脑内分组 */
.panel-sep { height: 1px; background: var(--primary-soft); margin: 0 0 8px; }

/* 占位提示更淡（EP 默认 --el-text-color-placeholder 在表单里偏显眼）。 */
.entry-panel {
  --el-text-color-placeholder: color-mix(in srgb, var(--app-text-muted) 72%, var(--app-surface));
}

/* 索书号一行（分类号 / 书次号 / 卷册号）：`/` 独立成窄元素，三格按理想宽收缩。 */
.callno-row { display: flex; gap: 6px; align-items: center; width: 100%; }
.callno-row .callno-cls { flex: 0 1 90px; min-width: 0; }
.callno-row .callno-sep {
  flex: 0 0 auto; padding: 0; color: var(--app-text-muted);
  font-family: Consolas, Menlo, monospace; font-size: 12px; line-height: 1;
}
.callno-row .callno-no  { flex: 0 1 70px; min-width: 0; }
.callno-row .callno-vol { flex: 0 1 92px; min-width: 0; }
.callno-row :deep(.el-input__inner),
.callno-row :deep(.el-select__wrapper) { font-size: 12px; }

/* 排架号框尾的 ± 调整键：压到最窄，无 padding、无边框。 */
.shelfno-input :deep(.el-input-group__append) { padding: 0 4px; }
.shelfno-step { display: inline-flex; align-items: center; gap: 2px; }
.shelfno-step__btn {
  width: 20px; height: 20px; padding: 0; border: 0; background: transparent;
  cursor: pointer; font-size: 14px; line-height: 1; color: var(--app-text);
}
.shelfno-step__btn:hover:not(:disabled) { color: var(--el-color-primary); }
.shelfno-step__btn:disabled { color: var(--el-text-color-placeholder); cursor: not-allowed; }

/* 警告/提示用的行内小字（排架号软校验） */
.suggest-line {
  display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px; line-height: 1;
}
</style>
