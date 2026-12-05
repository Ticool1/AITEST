<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http from '../api/http'
import AppHeader from './AppHeader.vue'
import ChatRail from './ChatRail.vue'
import {
  getStoredAvatarUrl,
  getStoredUsername,
  persistUserDisplay,
} from '../utils/userDisplay'

const router = useRouter()
const username = ref(getStoredUsername())
const avatarUrl = ref(getStoredAvatarUrl())

const syncUserFromApi = async () => {
  if (!localStorage.getItem('token')) return
  try {
    const { data } = await http.get('/api/v1/auth/me')
    persistUserDisplay(data)
    username.value = getStoredUsername()
    avatarUrl.value = getStoredAvatarUrl()
  } catch {
    /* 未登录或 token 失效 */
  }
}

onMounted(() => {
  void syncUserFromApi()
})
</script>

<template>
  <div class="home-page app-shell">
    <aside class="app-side">
      <button type="button" class="app-brand" @click="router.push('/home')">AITestSite</button>
      <ChatRail />
    </aside>
    <div class="app-rest">
      <AppHeader :username="username" :avatar-url="avatarUrl" />
      <main class="shell-main">
        <slot />
      </main>
    </div>
  </div>
</template>

<style scoped>
.app-shell {
  flex-direction: row;
}
.app-side {
  width: 220px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--shell-glass-border, var(--border-subtle));
  background: var(--shell-sidebar-bg, var(--surface-sidebar));
}
.app-brand {
  height: var(--app-header-height);
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  margin: 0;
  padding: 0 8px;
  border: 0;
  border-bottom: 1px solid var(--border-header);
  border-radius: 0;
  background: var(--surface-header);
  color: var(--text-brand);
  font-size: 28px;
  font-weight: 800;
  font-style: italic;
  letter-spacing: 0.4px;
  line-height: 1;
  cursor: pointer;
  filter: none;
}
.app-brand:hover,
.app-brand:focus-visible {
  background: var(--shell-nav-hover-bg, var(--surface-hover));
  color: var(--text-brand);
  filter: none;
}
.app-rest {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.shell-main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
</style>
