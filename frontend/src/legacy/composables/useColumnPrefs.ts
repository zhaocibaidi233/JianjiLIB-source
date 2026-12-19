/**
 * 列显示偏好（旧入口，保留以兼容既有 import 与测试）。
 *
 * 逻辑已下沉到共享实现 `lib/useColumnPrefs.ts`，本文件只做 re-export：
 * storage key、对外 API 与原先一致，已有用户的本地偏好不受影响。
 */
export { useColumnPrefs } from '../../lib/useColumnPrefs'
export type { ColumnDef } from '../../lib/useColumnPrefs'
