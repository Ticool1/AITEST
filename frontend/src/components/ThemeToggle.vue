<script setup lang="ts">
import { useTheme } from '../composables/useTheme'

const { isDark, toggle } = useTheme()

const onClick = (event: MouseEvent) => {
  toggle(event)
}
</script>

<template>
  <button
    type="button"
    class="btn-icon-theme"
    :aria-label="isDark ? '切换为浅色模式' : '切换为深色模式'"
    :title="isDark ? '浅色模式' : '深色模式'"
    @click="onClick"
  >
    <svg
      v-if="isDark"
      class="theme-svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="4" />
      <path
        d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"
      />
    </svg>
    <svg
      v-else
      class="theme-svg"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
    </svg>
  </button>
</template>

<style scoped>
.btn-icon-theme {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  padding: 0;
  border-radius: 10px;
  border: 1px solid var(--border-accent);
  background: var(--surface-btn-icon);
  color: var(--text-accent);
  cursor: pointer;
  transition:
    background 0.2s ease,
    color 0.2s ease,
    border-color 0.2s ease,
    box-shadow 0.2s ease;
}
.btn-icon-theme:hover {
  background: var(--surface-hover-strong);
  color: var(--text-primary);
  border-color: var(--border-accent-hover);
  box-shadow: 0 0 14px var(--accent-shadow);
}
.theme-svg {
  width: 22px;
  height: 22px;
}
</style>
