<script setup lang="ts">
import type { InterfaceConversation, InterfaceMode } from '../types'

defineProps<{
  mode: InterfaceMode
  conversations: InterfaceConversation[]
  conversationsLoading?: boolean
  activeConversationId: number | null
}>()

const emit = defineEmits<{
  select: [id: number]
  remove: [id: number]
}>()

const conversationProjectLabel = (c: InterfaceConversation) => {
  const fromApi = (c.projectName || c.project_name || '').trim()
  if (fromApi) return fromApi
  const title = (c.title || '').trim()
  const dash = title.indexOf('-')
  if (dash > 0) return title.slice(0, dash).trim()
  return title
}

const sessionTooltip = (c: InterfaceConversation) => {
  const label = conversationProjectLabel(c)
  return c.owner ? `${label} · ${c.owner}` : label
}
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar__head">
      <div class="section-title">最近对话</div>
    </div>
    <div class="sidebar__scroll">
    <div v-if="conversationsLoading" class="tips tips--loading" role="status">
      <span class="tips-loading-ring" aria-hidden="true" />
      <span>加载中…</span>
    </div>
    <div v-else-if="!conversations.length" class="tips">暂无历史对话</div>
    <div v-for="c in conversations" :key="c.id" class="session-item">
      <div
        class="session-name"
        :class="{ active: mode === 'conversation' && c.id === activeConversationId }"
        @click="emit('select', c.id)"
      >
        <span class="session-title" :title="sessionTooltip(c)">
          <span class="session-title-text">{{ conversationProjectLabel(c) }}</span>
          <span v-if="c.owner" class="session-owner">{{ c.owner }}</span>
        </span>
        <button
          class="delete-icon"
          type="button"
          @click.stop="emit('remove', c.id)"
          title="删除对话"
          aria-label="删除对话"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M3 6h18" />
            <path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
            <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
            <path d="M10 11v6M14 11v6" />
          </svg>
        </button>
      </div>
    </div>
    </div>
  </aside>
</template>

<style scoped>
.sidebar {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-self: stretch;
  width: 172px;
  flex-shrink: 0;
  min-height: 0;
  height: 100%;
  max-height: 100%;
  padding: 18px 14px 20px;
  background: var(--surface-nav-sidebar);
  border-right: 1px solid var(--border-nav-sidebar);
  box-shadow: var(--shadow-nav-sidebar);
  overflow: hidden;
}
.sidebar__head {
  flex: 0 0 auto;
  flex-shrink: 0;
}
.sidebar__scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding-bottom: 8px;
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.sidebar__scroll::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
.section-title {
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-section);
  margin-bottom: 10px;
  padding-left: 4px;
}
.tips {
  font-size: 13px;
  color: var(--text-tips);
  padding: 8px 6px;
}
.tips--loading {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary);
}
.tips-loading-ring {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  border-radius: 50%;
  border: 2px solid var(--border-spinner);
  border-top-color: var(--accent-strong);
  animation: sidebar-spin 0.85s linear infinite;
}
@keyframes sidebar-spin {
  to {
    transform: rotate(360deg);
  }
}
.session-item {
  margin-bottom: 2px;
}
.session-name {
  position: relative;
  min-width: 0;
  padding: 11px 14px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 10px;
  color: var(--text-menu);
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  transition:
    background 0.2s ease,
    border-color 0.2s ease,
    color 0.2s ease;
}
.session-title {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: 2px 0;
  overflow: hidden;
}
.session-title-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.session-owner {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.session-name:hover {
  background: var(--surface-hover);
  color: var(--text-heading);
}
.session-name.active {
  background: var(--surface-hover-strong);
  border-color: var(--border-accent);
  color: var(--text-accent-strong);
}
[data-theme='light'] .session-name.active {
  background: var(--surface-sidebar-active);
  border-color: var(--border-default);
  color: var(--text-heading);
  box-shadow: none;
}
.session-name:hover .session-title-text,
.session-name:hover .session-owner {
  mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 36px), transparent 100%);
  -webkit-mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 36px), transparent 100%);
}
.delete-icon {
  position: absolute;
  top: 50%;
  right: 6px;
  z-index: 1;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 8px;
  background: var(--surface-hover);
  cursor: pointer;
  color: var(--text-danger-soft);
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translateY(-50%);
  transition:
    opacity 0.15s ease,
    background 0.15s ease,
    color 0.15s ease,
    visibility 0.15s ease;
}
.session-name:hover .delete-icon,
.delete-icon:focus-visible {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
}
.session-name.active:hover .delete-icon {
  background: var(--surface-hover-strong);
}
[data-theme='light'] .session-name.active:hover .delete-icon {
  background: var(--surface-sidebar-active);
}
.delete-icon:hover {
  background: var(--danger-hover-bg);
  color: var(--text-danger);
}
.delete-icon:active {
  color: var(--text-danger-soft);
}
</style>
