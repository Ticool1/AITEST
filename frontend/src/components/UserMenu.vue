<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import UserAvatar from './UserAvatar.vue'
import { clearUserDisplay } from '../utils/userDisplay'

defineProps<{
  username: string
  avatarUrl: string
}>()

const router = useRouter()
const rootRef = ref<HTMLElement | null>(null)
const menuOpen = ref(false)

const toggle = () => {
  menuOpen.value = !menuOpen.value
}

const logout = () => {
  menuOpen.value = false
  localStorage.removeItem('token')
  clearUserDisplay()
  router.push('/login')
}

const onDocumentClick = (e: MouseEvent) => {
  if (!menuOpen.value) return
  if (rootRef.value?.contains(e.target as Node)) return
  menuOpen.value = false
}

onMounted(() => document.addEventListener('click', onDocumentClick))
onBeforeUnmount(() => document.removeEventListener('click', onDocumentClick))
</script>

<template>
  <div ref="rootRef" class="user-menu" :class="{ 'is-open': menuOpen }">
    <button
      type="button"
      class="user-menu-trigger"
      :aria-expanded="menuOpen"
      aria-haspopup="menu"
      @click.stop="toggle"
    >
      <UserAvatar :src="avatarUrl" :size="32" />
      <span class="user-menu-name">{{ username }}</span>
      <span class="user-menu-caret" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5">
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </span>
    </button>
    <ul v-if="menuOpen" class="user-menu-dropdown" role="menu" @click.stop>
      <li role="none">
        <button type="button" class="user-menu-item" role="menuitem" @click="logout">退出登录</button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.user-menu {
  position: relative;
  flex-shrink: 0;
}
.user-menu-trigger {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 4px 6px 4px 4px;
  margin: 0;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: var(--text-user);
  cursor: pointer;
  transition: background 0.2s ease;
}
.user-menu-trigger:hover,
.user-menu.is-open .user-menu-trigger {
  background: var(--surface-hover);
}
.user-menu-name {
  font-size: 20px;
  font-weight: 700;
  white-space: nowrap;
  max-width: min(28vw, 240px);
  overflow: hidden;
  text-overflow: ellipsis;
}
.user-menu-caret {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: var(--text-muted);
  transition: transform 0.2s ease;
}
.user-menu.is-open .user-menu-caret {
  transform: rotate(180deg);
}
.user-menu-dropdown {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 200;
  margin: 0;
  padding: 6px;
  min-width: 140px;
  list-style: none;
  border-radius: 10px;
  border: 1px solid var(--border-accent);
  background: var(--surface-dropdown);
  box-shadow: var(--shadow-dropdown);
  box-sizing: border-box;
}
.user-menu-item {
  width: 100%;
  display: block;
  padding: 10px 14px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-heading);
  font-size: 14px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s ease;
}
.user-menu-item:hover {
  background: var(--surface-hover-strong);
  color: var(--text-danger-soft);
}
</style>
