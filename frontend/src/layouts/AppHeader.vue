<script setup lang="ts">
import ThemeToggle from '../components/ThemeToggle.vue'
import UserMenu from '../components/UserMenu.vue'

defineProps<{
  username: string
  avatarUrl: string
}>()

</script>

<template>
  <header class="app-topbar">
    <div class="app-topbar__user">
      <ThemeToggle />
      <UserMenu :username="username" :avatar-url="avatarUrl" />
    </div>
  </header>
</template>

<style scoped>
.app-topbar {
  height: var(--app-header-height);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 0 16px;
  border-bottom: 1px solid var(--border-header);
  background: var(--surface-header);
}
.app-topbar__user {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
