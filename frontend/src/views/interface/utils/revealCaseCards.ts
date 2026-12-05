/** 用例卡片逐条展开；历史消息一次性展示，流式生成时做短延迟动画。 */
export function applyVisibleCaseCount(
  visibleCount: { value: number },
  n: number,
  prev: number | undefined,
  animate: boolean,
): void {
  if (n <= 0) {
    visibleCount.value = 0
    return
  }
  const prevN = prev ?? 0
  if (!animate || n <= prevN) {
    visibleCount.value = n
    return
  }
  const start = Math.max(visibleCount.value, prevN)
  for (let i = start; i < n; i++) {
    const idx = i
    window.setTimeout(() => {
      visibleCount.value = Math.max(visibleCount.value, idx + 1)
    }, (idx - start) * 100)
  }
}
