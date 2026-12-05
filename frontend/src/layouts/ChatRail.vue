<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api/http'

type NavChild = {
  label: string
  path?: string
  disabled?: boolean
}

type ConversationItem = {
  id: number
  title: string
  project_name?: string
  system_name?: string
}

const route = useRoute()
const router = useRouter()
const expanded = ref<string[]>(['interface', 'recent'])
const isOpen = (key: string) => expanded.value.includes(key)
const conversations = ref<ConversationItem[]>([])
const conversationsReady = ref(false)

const groups: { key: string; label: string; children: NavChild[] }[] = [
  {
    key: 'functional',
    label: '功能测试',
    children: [{ label: '筹备中', disabled: true }],
  },
  {
    key: 'interface',
    label: '接口测试',
    children: [
      { label: '参数管理', path: '/interface-auto?mode=params' },
      { label: '用例管理', path: '/interface-auto?mode=manage' },
    ],
  },
  {
    key: 'performance',
    label: '性能测试',
    children: [{ label: '筹备中', disabled: true }],
  },
]

const toggle = (key: string) => {
  expanded.value = isOpen(key)
    ? expanded.value.filter((item) => item !== key)
    : [...expanded.value, key]
}

const childActive = (child: NavChild) => {
  if (!child.path) return false
  const [pathname, search = ''] = child.path.split('?')
  if (route.path !== pathname) return false
  if (!search) return true
  const expected = new URLSearchParams(search)
  for (const [key, value] of expected.entries()) {
    if (String(route.query[key] || '') !== value) return false
  }
  return true
}

const groupActive = (key: string) => {
  const group = groups.find((item) => item.key === key)
  return Boolean(group?.children.some((child) => childActive(child)))
}

const conversationLabel = (item: ConversationItem) => {
  const project = (item.project_name || '').trim()
  const system = (item.system_name || '').trim()
  if (project && system) return `${project}-${system}`
  if (project || system) return project || system
  return (item.title || '').trim() || '未命名会话'
}

const loadConversations = async () => {
  if (!localStorage.getItem('token')) return
  try {
    const { data } = await http.get('/api/v1/interface-auto/conversations')
    conversations.value = data.items || []
  } catch {
    conversations.value = []
  } finally {
    conversationsReady.value = true
  }
}

const openConversation = (item: ConversationItem) => {
  router.push({
    path: '/interface-auto',
    query: { mode: 'conversation', cid: String(item.id) },
  })
}

const isSessionActive = (item: ConversationItem) => {
  const cid = String(route.query.cid || route.query.conversation_id || '')
  return route.path === '/interface-auto' && String(route.query.mode || '') === 'conversation' && cid === String(item.id)
}

const go = async (child: NavChild) => {
  if (child.disabled || !child.path) return
  await router.push(child.path)
}

const projectActive = () =>
  route.path === '/interface-auto' && String(route.query.mode || '') === 'project'

const createActive = () =>
  route.path === '/interface-auto' && String(route.query.mode || '') === 'create'

onMounted(loadConversations)

watch(
  () => route.fullPath,
  () => {
    const next = new Set(expanded.value)
    for (const group of groups) {
      if (groupActive(group.key)) next.add(group.key)
    }
    expanded.value = [...next]
    void loadConversations()
  },
  { immediate: true },
)
</script>

<template>
  <aside class="chat-rail" aria-label="测试类型">
    <nav class="chat-rail__nav">
      <button
        type="button"
        class="chat-rail__parent"
        :class="{ active: createActive() }"
        @click="router.push('/interface-auto?mode=create')"
      >
        <span>新建会话</span>
      </button>
      <button
        type="button"
        class="chat-rail__parent"
        :class="{ active: projectActive() }"
        @click="router.push('/interface-auto?mode=project')"
      >
        <span>项目管理</span>
      </button>
      <div v-for="group in groups" :key="group.key" class="chat-rail__group">
        <button
          type="button"
          class="chat-rail__parent"
          :class="{ open: isOpen(group.key) }"
          :aria-expanded="isOpen(group.key)"
          @click="toggle(group.key)"
        >
          <span>{{ group.label }}</span>
          <span class="chat-rail__caret" aria-hidden="true" />
        </button>
        <div v-if="isOpen(group.key)" class="chat-rail__children">
          <button
            v-for="child in group.children"
            :key="child.label"
            type="button"
            class="chat-rail__child"
            :class="{ active: childActive(child) }"
            :disabled="child.disabled"
            @click="go(child)"
          >
            {{ child.label }}
          </button>
        </div>
      </div>
      <div class="chat-rail__group">
        <button
          type="button"
          class="chat-rail__parent"
          :class="{ open: isOpen('recent') }"
          :aria-expanded="isOpen('recent')"
          @click="toggle('recent')"
        >
          <span>最近会话</span>
          <span class="chat-rail__caret" aria-hidden="true" />
        </button>
        <div v-if="isOpen('recent')" class="chat-rail__children">
          <div v-if="conversationsReady && !conversations.length" class="chat-rail__empty">暂无会话</div>
          <button
            v-for="item in conversations"
            :key="item.id"
            type="button"
            class="chat-rail__child"
            :class="{ active: isSessionActive(item) }"
            @click="openConversation(item)"
          >
            {{ conversationLabel(item) }}
          </button>
        </div>
      </div>
    </nav>
  </aside>
</template>

<style scoped>
.chat-rail {
  box-sizing: border-box;
  width: 100%;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 12px 8px;
  background: transparent;
}
.chat-rail__nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 0;
  overflow: auto;
}
.chat-rail__parent,
.chat-rail__child {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  border: 0;
  background: transparent;
  cursor: pointer;
  text-align: left;
}
.chat-rail__parent {
  height: 40px;
  padding: 0 12px;
  border-radius: 8px;
  color: var(--shell-nav-text, var(--text-primary));
  font-size: 14px;
  font-weight: 600;
}
.chat-rail__parent:hover {
  background: var(--shell-nav-hover-bg, var(--surface-hover));
  color: var(--shell-nav-text, var(--text-primary));
}
.chat-rail__parent.active {
  background: var(--shell-nav-active-bg, var(--surface-sidebar-active));
  color: var(--shell-nav-active-fg, var(--text-accent));
}
.chat-rail__caret {
  margin-left: auto;
  width: 0;
  height: 0;
  border-left: 4px solid transparent;
  border-right: 4px solid transparent;
  border-top: 5px solid currentColor;
  opacity: 0.7;
  transition: transform 0.15s ease;
}
.chat-rail__parent.open .chat-rail__caret {
  transform: rotate(180deg);
}
.chat-rail__children {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 2px 0 6px 12px;
}
.chat-rail__child {
  min-height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  color: var(--shell-nav-text-muted, var(--text-secondary));
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chat-rail__child:hover:not(:disabled) {
  background: var(--shell-nav-hover-bg, var(--surface-hover));
  color: var(--shell-nav-text, var(--text-primary));
}
.chat-rail__child.active {
  background: var(--shell-nav-active-bg, var(--surface-sidebar-active));
  color: var(--shell-nav-active-fg, var(--text-accent));
  font-weight: 600;
}
.chat-rail__child:disabled {
  cursor: default;
  opacity: 0.55;
}
.chat-rail__empty {
  padding: 6px 12px;
  color: var(--text-muted);
  font-size: 13px;
}
</style>
