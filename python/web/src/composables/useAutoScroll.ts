/**
 * 自动滚动 composable
 */
import { nextTick } from 'vue'

export function useAutoScroll(containerRef: () => HTMLElement | null) {
  function scrollToBottom(behavior: ScrollBehavior = 'smooth') {
    nextTick(() => {
      const el = containerRef()
      if (!el) return
      // 仅在用户接近底部时自动滚动
      const distance = el.scrollHeight - el.scrollTop - el.clientHeight
      if (distance < 200) {
        el.scrollTo({ top: el.scrollHeight, behavior })
      }
    })
  }
  return { scrollToBottom }
}