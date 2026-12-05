<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import http from '../../api/http'
const router = useRouter()
const error = ref('')

let opening: Promise<void> | null = null

const openLanding = () => {
  if (opening) return opening
  opening = (async () => {
    const { data } = await http.get('/api/v1/interface-auto/conversations')
    const first = (data.items || [])[0]
    if (first?.id) {
      await router.replace({
        path: '/interface-auto',
        query: { mode: 'conversation', cid: String(first.id) },
      })
      return
    }
    await router.replace({ path: '/interface-auto', query: { mode: 'create' } })
  })().finally(() => {
    opening = null
  })
  return opening
}

onMounted(async () => {
  try {
    await openLanding()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '打开对话失败'
  }
})
</script>

<template>
  <main class="landing">
    <p v-if="error" class="err">{{ error }}</p>
    <p v-else>正在打开最近的对话…</p>
  </main>
</template>

<style scoped>
.landing {
  height: 100%;
  display: grid;
  place-items: center;
  color: var(--text-secondary);
}
</style>
