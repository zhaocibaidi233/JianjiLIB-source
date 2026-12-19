<script setup lang="ts">
/**
 * 质检未通过对话框（FE-09 从 RecordEdit 拆出的自包含区块）。
 * 只负责呈现 ERROR 清单与三个出口：返回修改 / 强制入库 / 自动修复；
 * 判定与保存动作仍在父级 useQualityGate 状态机里。
 */
import type { Finding } from '../api'

defineProps<{
  modelValue: boolean
  errors: Finding[]
  isNew: boolean
  saving: boolean
  optimizing: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'force-save'): void
  (e: 'optimize'): void
}>()
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    title="质检未通过，尚未保存"
    width="600px"
    @update:model-value="(value: boolean) => emit('update:modelValue', value)"
  >
    <el-alert type="error" :closable="false" show-icon
      title="以下各项须修正后才能入库"
      :description="`共 ${errors.length} 项。`" />
    <div style="margin-top: 12px">
      <div v-for="(e, i) in errors" :key="i"
        style="display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid var(--app-border)">
        <el-tag size="small" type="danger" style="flex: 0 0 auto">
          {{ e.rule_name || e.rule_id }}
        </el-tag>
        <div style="min-width: 0">
          <!-- 主行说人话（plain，如「这个 ISBN 号码对不上」）；技术细节（哪个字段、什么值）
               降为小灰字跟在后面，专业用户可以核对、非专业用户不必读。 -->
          <div style="font-size: 13px; line-height: 1.5">
            {{ e.plain || e.message }}
            <span v-if="e.plain" style="color: var(--app-text-muted); font-size: 12px">（{{ e.message }}）</span>
          </div>
          <div v-if="e.hint" style="font-size: 12px; color: var(--app-text-muted); line-height: 1.5; margin-top: 2px">
            {{ e.hint }}
          </div>
        </div>
      </div>
    </div>
    <el-alert v-if="isNew" type="info" :closable="false" style="margin-top: 12px"
      title="尚未入库，可先尝试自动修复"
      description="只改当前编辑内容；仍不能通过时可强制入库。" />
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">返回修改</el-button>
      <el-button type="warning" :loading="saving" @click="emit('force-save')">仍要保存（强制入库）</el-button>
      <el-button type="primary" :loading="optimizing" @click="emit('optimize')">
        尝试自动修复
      </el-button>
    </template>
  </el-dialog>
</template>
