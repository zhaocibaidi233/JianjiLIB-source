/**
 * 表格横向溢出检测：只有当表格（或其滚动容器）内容宽度确实超出可视宽度时，
 * 才显示「左右滑动查看完整表格」提示；不按屏幕断点猜。
 *
 * 口径与上一轮 Circulation 台已落地的实现一致：
 *   - 判定用 `scrollWidth > clientWidth + 1`（1px 容差，避免亚像素抖动）；
 *   - ResizeObserver 监听容器尺寸变化（开窗缩放、筛选条收起展开都会触发重算）；
 *   - 数据变化（翻页 / 换筛选）后由调用方再调一次 `update()` 兜底。
 *
 * 纯判定 `isHorizontallyScrollable` 单独导出，便于单测。
 */
import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'

/** 元素内容是否横向溢出；空元素 / 未挂载时返回 false。 */
export function isHorizontallyScrollable(el: HTMLElement | null | undefined): boolean {
  if (!el) return false
  return el.scrollWidth > el.clientWidth + 1
}

/**
 * @param target 表格滚动容器的 ref（通常挂在 `.table-wrap` 上）
 * @returns `scrollable` 是否可横向滚动；`update()` 在数据变化后手动重算
 */
export function useTableOverflow(target: Ref<HTMLElement | null>) {
  const scrollable = ref(false)
  let observer: ResizeObserver | null = null

  function update(): void {
    scrollable.value = isHorizontallyScrollable(target.value)
  }

  onMounted(() => {
    // 老浏览器 / 测试环境没有 ResizeObserver 时退化为手动重算，不阻断渲染
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(update)
      if (target.value) observer.observe(target.value)
    }
    update()
  })

  onBeforeUnmount(() => {
    observer?.disconnect()
    observer = null
  })

  return { scrollable, update }
}
