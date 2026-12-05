/** 全站主题标识，与 localStorage / data-theme 一致 */
export type ThemeMode = 'dark' | 'light'

export const THEME_STORAGE_KEY = 'aitestsite-theme'

export const DEFAULT_THEME: ThemeMode = 'light'
