import { computed, ref } from 'vue'
import { getStoredTheme } from '../theme/applyTheme'
import type { ThemeMode } from '../theme/constants'
import { toggleTheme as toggleThemeWithTransition } from '../theme/toggleTheme'

const theme = ref<ThemeMode>(getStoredTheme())

export function useTheme() {
  const isDark = computed(() => theme.value === 'dark')
  const isLight = computed(() => theme.value === 'light')

  const toggle = (event?: MouseEvent) => {
    theme.value = toggleThemeWithTransition(event)
  }

  const syncFromDocument = () => {
    theme.value = getStoredTheme()
  }

  return {
    theme,
    isDark,
    isLight,
    toggle,
    syncFromDocument,
  }
}
