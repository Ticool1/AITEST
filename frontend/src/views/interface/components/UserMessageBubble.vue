<script setup lang="ts">
import type { UserMessageDisplay } from '../utils/buildImportFileMessage'

defineProps<{
  display: UserMessageDisplay
}>()
</script>

<template>
  <div class="user-msg">
    <p v-if="display.note" class="user-msg__note">{{ display.note }}</p>
    <div v-if="display.attachment" class="user-msg__attach" role="status">
      <span class="user-msg__attach-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.75">
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" stroke-linejoin="round" />
          <path d="M14 2v6h6M8 13h8M8 17h5" stroke-linecap="round" />
        </svg>
      </span>
      <div class="user-msg__attach-body">
        <span class="user-msg__attach-kind">{{ display.attachment.kindShort }}</span>
        <span class="user-msg__attach-name" :title="display.attachment.fileName">{{
          display.attachment.fileName
        }}</span>
        <span v-if="display.attachment.endpointCount > 0" class="user-msg__attach-meta">
          {{ display.attachment.endpointCount }} 个接口
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.user-msg {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.user-msg__note {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.55;
}
.user-msg__attach {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--surface-import-attach);
  border: 1px solid var(--border-import-attach);
}
.user-msg__attach-icon {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--surface-import-attach-icon);
  color: var(--text-accent-strong);
}
.user-msg__attach-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 10px;
}
.user-msg__attach-kind {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: var(--text-accent-strong);
}
.user-msg__attach-name {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-heading);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.user-msg__attach-meta {
  font-size: 12px;
  color: var(--text-muted);
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface-import-attach-meta);
}
</style>
