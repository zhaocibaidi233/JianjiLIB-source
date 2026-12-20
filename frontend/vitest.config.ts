import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  test: {
    environment: 'happy-dom',
    include: ['tests/**/*.test.ts'],
    // vmThreads 池在本项目全量约 25s，默认 forks 池约 260s；巨型 SFC 首次懒加载
    // 在 happy-dom 下偏慢，给用例留 15s 余量（仍能在卡死时及时失败）。
    pool: 'vmThreads',
    testTimeout: 15000,
    hookTimeout: 30000,
  },
})
