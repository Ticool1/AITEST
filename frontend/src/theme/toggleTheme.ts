import { applyTheme, getStoredTheme, persistTheme } from './applyTheme'
import type { ThemeMode } from './constants'

function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * 从点击位置圆形扩散切换主题（View Transitions API）。
 * 不支持时直接切换。
 */
export function toggleTheme(event?: MouseEvent): ThemeMode {
  const next: ThemeMode = getStoredTheme() === 'dark' ? 'light' : 'dark'

  const commit = () => {
    applyTheme(next)
    persistTheme(next)
  }

  const startTransition = document.startViewTransition?.bind(document)
  if (!startTransition || !event || prefersReducedMotion()) {
    commit()
    return next
  }

  const x = event.clientX
  const y = event.clientY
  const endRadius =
    Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y)) + 24

  let transition: ViewTransition
  try {
    transition = startTransition(commit)
  } catch {
    commit()
    return next
  }

  transition.ready
    .then(() => {
      document.documentElement.animate(
        {
          clipPath: [
            `circle(0px at ${x}px ${y}px)`,
            `circle(${endRadius}px at ${x}px ${y}px)`,
          ],
        },
        {
          duration: 520,
          easing: 'cubic-bezier(0.4, 0, 0.2, 1)',
          pseudoElement: '::view-transition-new(root)',
        },
      )
    })
    .catch(() => {
      /* 动画失败不影响主题已切换 */
    })

  return next
}
