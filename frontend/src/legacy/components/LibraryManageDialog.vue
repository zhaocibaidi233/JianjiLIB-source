<script setup lang="ts">
/**
 * 图书库管理对话框（FE-09 从 RecordList 拆出的自包含区块）。
 * 负责：库名称改名、按库条码位数、排架号开关、新建/删除库；改动后由父级刷新库列表。
 */
import { ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { apiErrorText, getShelfNoSetting, http, putShelfNoSetting } from '../api'
import { errorMessage } from '../../lib/api'

const props = defineProps<{
  modelValue: boolean
  libs: any[]
}>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'changed'): void
}>()

const barcodeDigitOptions = Array.from({ length: 13 }, (_, index) => index + 4)

const libDlg = ref(props.modelValue)
const editList = ref<any[]>([])
const newLibName = ref('')
const newLibDigits = ref<number[]>([])

watch(
  () => props.modelValue,
  (open) => {
    libDlg.value = open
    if (open) void refreshEditList()
  },
  { immediate: true },
)

watch(libDlg, (open) => {
  if (!open) emit('update:modelValue', false)
})

/** 对话框里的行是副本（改名字不直接动列表数据），每行自带排架号开关的初值。 */
function cloneLibs(): any[] {
  return props.libs.map((l: any) => ({
    ...l,
    barcode_digits: Array.isArray(l.barcode_digits) && l.barcode_digits.length
      ? [...l.barcode_digits] : [7],
    barcode_digits_dirty: false,
    shelf_no_enabled: false,
  }))
}

async function refreshEditList() {
  editList.value = cloneLibs()
  await loadShelfNoSettings()
}

async function loadShelfNoSettings() {
  // 并行拉各库排架号开关，避免 N 个库串行 await 的 N+1 往返。
  await Promise.all(editList.value.map(async (row) => {
    if (!row.id) return
    try {
      row.shelf_no_enabled = !!(await getShelfNoSetting(row.id)).enabled
    } catch {
      row.shelf_no_enabled = false
    }
  }))
}

/** 拨动即存（与对话框里「保存」改名并列）；失败把开关拨回去，别留下假状态。 */
async function toggleShelfNo(row: any) {
  if (!row.id) { row.shelf_no_enabled = false; return }
  try {
    await putShelfNoSetting(row.id, !!row.shelf_no_enabled)
  } catch (e: any) {
    row.shelf_no_enabled = !row.shelf_no_enabled
    ElMessage.error(apiErrorText(e, '保存排架号开关'))
  }
}

async function addLib() {
  const name = (newLibName.value || '').trim()
  if (!name) return ElMessage.warning('请输入图书库名称')
  try {
    const payload: Record<string, unknown> = { name }
    if (newLibDigits.value.length) payload.barcode_digits = newLibDigits.value
    const d = (await http.post('/book-libraries', payload)).data ?? {}
    // 乐观追加本行：父级 changed 刷新前，弹窗列表里就能看到新库；
    // 旧写法回读 props.libs，父级尚未重拉时新库会从列表里消失。
    editList.value.push({
      id: d.id, name, note: null, record_count: 0,
      barcode_digits: Array.isArray(d.barcode_digits) && d.barcode_digits.length
        ? [...d.barcode_digits] : [7],
      barcode_digits_custom: !!d.barcode_digits_custom,
      barcode_digits_dirty: false,
      shelf_no_enabled: false,
    })
    newLibName.value = ''
    newLibDigits.value = []
    ElMessage.success(`图书库「${name}」已创建`)
    emit('changed')
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '创建失败')
  }
}

async function saveLib(row: any) {
  const name = (row.name || '').trim()
  if (!name) return ElMessage.warning('图书库名称不能为空')
  if (!Array.isArray(row.barcode_digits) || !row.barcode_digits.length) {
    return ElMessage.warning('条码位数至少保留一个')
  }
  try {
    const payload: Record<string, unknown> = { name, note: row.note }
    if (row.barcode_digits_dirty) payload.barcode_digits = row.barcode_digits
    await http.put(`/book-libraries/${row.id}`, payload)
    row.barcode_digits_dirty = false
    ElMessage.success('已保存')
    emit('changed')
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '保存失败')
  }
}

async function delLib(row: any, index: number) {
  // 删除图书库不可逆；后端在该库仍有记录时会拒绝（400），文案据此说明，避免误导。
  try {
    await ElMessageBox.confirm(
      `确定删除图书库「${row.name}」？删除后不可恢复。` +
      `该库下仍有记录（当前 ${row.record_count ?? 0} 条）时无法删除，请先删除或迁移这些记录。`,
      '删除图书库', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await http.delete(`/book-libraries/${row.id}`)
    editList.value.splice(index, 1)
    ElMessage.success('已删除')
    emit('changed')
  } catch (e: any) {
    ElMessage.error(errorMessage(e) || '删除失败')
  }
}
</script>

<template>
  <el-dialog v-model="libDlg" title="图书库管理（每个学校一个库，书次号按库独立）" width="760px">
    <el-table :data="editList" size="small" border>
      <el-table-column label="名称" min-width="180">
        <template #default="{ row }">
          <el-input v-model="row.name" size="small" />
        </template>
      </el-table-column>
      <el-table-column prop="record_count" label="记录数" width="76" />
      <!-- 条码位数：**按图书库**粒度（未单独设置时沿用全局默认），与排架号开关同一入口 -->
      <el-table-column label="条码位数" width="190">
        <template #default="{ row }">
          <el-select
            v-model="row.barcode_digits"
            multiple
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="2"
            size="small"
            :disabled="!row.id"
            :title="row.barcode_digits_custom ? '该图书库单独设置的条码位数' : '沿用全局默认条码位数；修改后保存即按库生效'"
            style="width: 100%"
            @change="row.barcode_digits_dirty = true"
          >
            <el-option v-for="d in barcodeDigitOptions" :key="d" :label="`${d} 位`" :value="d" />
          </el-select>
        </template>
      </el-table-column>
      <!-- 排架号开关：**按图书库**粒度，落在既有的「管理图书库」对话框里
           （不新增页面/菜单，守住 README 规则 15）。拨动即存。 -->
      <el-table-column label="排架号" width="110">
        <template #default="{ row }">
          <el-switch v-model="row.shelf_no_enabled" size="small"
            active-text="开" inactive-text="关" :disabled="!row.id"
            title="该图书库的编目界面是否显示「排架号」。关闭后仅不显示，已有排架号保留。"
            @change="toggleShelfNo(row)" />
        </template>
      </el-table-column>
      <el-table-column label="操作" width="126">
        <template #default="{ row, $index }">
          <el-button size="small" link type="primary" :disabled="!row.id" @click="saveLib(row)">保存</el-button>
          <el-button size="small" link type="danger" :disabled="!row.id" @click="delLib(row, $index)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <div class="lib-add-row">
      <el-input v-model="newLibName" placeholder="新图书库名称，如 XX小学" size="small" style="width: 210px" />
      <el-select
        v-model="newLibDigits"
        multiple
        collapse-tags
        collapse-tags-tooltip
        :max-collapse-tags="2"
        size="small"
        placeholder="条码位数（留空沿用全局）"
        aria-label="新图书库条码位数"
        style="width: 190px"
      >
        <el-option v-for="d in barcodeDigitOptions" :key="d" :label="`${d} 位`" :value="d" />
      </el-select>
      <el-button size="small" @click="addLib">添加</el-button>
    </div>
    <p class="lib-dialog-hint">
      条码位数可多选（4~16 位，至少保留一个）；新建时留空即沿用「全局设置 → 条码位数」。
    </p>
  </el-dialog>
</template>

<style scoped>
.lib-add-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
}
.lib-dialog-hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--muted);
}
</style>
