import pluginVue from 'eslint-plugin-vue'
import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript'

export default defineConfigWithVueTs(
  // 构建产物不入库也不进 lint
  { ignores: ['dist/**', 'node_modules/**', 'coverage/**'] },
  pluginVue.configs['flat/essential'],
  vueTsConfigs.recommended,
  {
    rules: {
      // 视图文件是单词名（Labels / Stats / Seats…），中文产品语境不改名
      'vue/multi-word-component-names': 'off',
      // v-html 是 XSS 注入面：默认关闭允许，新代码必须走文本插值；
      // 现有两处本地可信 SVG（QrCode / IconSprite）如保留需在文件内联禁用并注明理由。
      'vue/no-v-html': 'error',
      // legacy 代码面大量使用 any（老 axios 封装的迁移期产物）。门禁先拦"真 bug"
      // （未定义变量、漏挂组件、v-html 注入面），不在类型风格上拦人——要收紧
      // 时再开，配专项提交。
      '@typescript-eslint/no-explicit-any': 'off',
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_' },
      ],
    },
  },
  {
    // MarcPane 是「共享可变草稿」设计：fields 数组由 RecordEdit 持有，本组件
    // 就地增删改（删字段 splice、加字段 push、v-model 直接改字段值），父组件
    // 拿同一份引用负责版本协议与脏状态。改成 emit 事件流要连动 RecordEdit 的
    // 整条保存链——留给拆分 RecordEdit 的专项，这里明确豁免。
    files: ['src/legacy/components/MarcPane.vue'],
    rules: { 'vue/no-mutating-props': 'off' },
  },
  {
    // 两处 v-html 渲染的都是本地代码生成的可信 SVG（图标精灵体 / 二维码），
    // 不含任何用户输入文本；对外不可控内容仍走文本插值。这里按文件豁免并注明理由，
    // 新代码不得再新增 v-html（全局规则为 error）。
    files: ['src/components/IconSprite.vue', 'src/components/QrCode.vue'],
    rules: { 'vue/no-v-html': 'off' },
  },
)
