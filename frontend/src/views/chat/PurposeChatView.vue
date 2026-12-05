<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import http from '../../api/http'
import { streamConversationSend } from '../interface/utils/streamConversationSend'

const route = useRoute()
const draft = ref('')
const sending = ref(false)
const error = ref('')
const title = ref('')
const messages = ref<Array<{ id: number; role: string; content: string }>>([])

const copy: Record<string, { title: string; lead: string }> = {
  functional: {
    title: '功能测试',
    lead: '这个对话已锁定为功能测试。当前只保留目标、范围和风险的基本说明，具体步骤以后再做。',
  },
  performance: {
    title: '性能测试',
    lead: '这个对话已锁定为性能测试。当前只保留场景、指标和关注点，压测脚本以后再做。',
  },
  other: {
    title: '其他',
    lead: '这个对话不绑定某一种测试。直接说你想处理的事。',
  },
}

const purpose = () => String(route.params.purpose || 'other')
const conversationId = () => {
  const raw = route.query.cid
  const value = Number(Array.isArray(raw) ? raw[0] : raw)
  return Number.isFinite(value) && value > 0 ? value : null
}

const load = async () => {
  const id = conversationId()
  messages.value = []
  error.value = ''
  title.value = copy[purpose()]?.title || '对话'
  if (!id) return
  const { data } = await http.get(`/api/v1/interface-auto/conversations/${id}`)
  title.value = data.title || title.value
  messages.value = data.messages || []
}

const send = async () => {
  const content = draft.value.trim()
  const id = conversationId()
  if (!content || !id || sending.value) return
  sending.value = true
  error.value = ''
  draft.value = ''
  messages.value.push({ id: Date.now(), role: 'user', content })
  const reply = { id: Date.now() + 1, role: 'assistant', content: '' }
  messages.value.push(reply)
  try {
    await streamConversationSend({
      conversationId: id,
      content,
      onEvent: (evt) => {
        if (evt.type === 'token') reply.content += evt.delta
        if (evt.type === 'done' || evt.type === 'final') reply.content = evt.assistant || reply.content
        if (evt.type === 'error') error.value = evt.message
      },
    })
  } catch (err) {
    error.value = err instanceof Error ? err.message : '发送失败'
  } finally {
    sending.value = false
  }
}

onMounted(load)
watch(() => route.fullPath, load)
</script>

<template>
  <section class="purpose-chat">
    <header class="purpose-chat__head">
      <h1>{{ title }}</h1>
      <p>{{ copy[purpose()]?.lead }}</p>
    </header>
    <div class="purpose-chat__log">
      <article v-for="item in messages" :key="item.id" class="purpose-chat__bubble" :data-role="item.role">
        {{ item.content }}
      </article>
    </div>
    <p v-if="error" class="err">{{ error }}</p>
    <form class="purpose-chat__form" @submit.prevent="send">
      <textarea v-model="draft" rows="3" placeholder="说说这个对话要处理的内容" />
      <button type="submit" :disabled="sending">发送</button>
    </form>
  </section>
</template>

<style scoped>
.purpose-chat {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  padding: 20px 24px 16px;
  gap: 12px;
}
.purpose-chat__head h1 {
  margin: 0;
  color: var(--text-heading);
  font-size: 22px;
}
.purpose-chat__head p {
  margin: 8px 0 0;
  color: var(--text-secondary);
  line-height: 1.6;
}
.purpose-chat__log {
  flex: 1;
  min-height: 0;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.purpose-chat__bubble {
  max-width: 760px;
  padding: 12px 14px;
  border-radius: 12px;
  white-space: pre-wrap;
  line-height: 1.6;
  color: var(--text-primary);
  background: var(--surface-panel);
  border: 1px solid var(--border-subtle);
}
.purpose-chat__bubble[data-role='user'] {
  align-self: flex-end;
  background: var(--surface-hover-strong);
}
.purpose-chat__form {
  display: flex;
  gap: 10px;
  align-items: flex-end;
}
.purpose-chat__form textarea {
  flex: 1;
  resize: vertical;
  border-radius: 12px;
  border: 1px solid var(--border-default);
  background: var(--surface-input);
  color: var(--text-primary);
  padding: 10px 12px;
}
.purpose-chat__form button {
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: 999px;
  background: var(--text-brand);
  color: var(--text-on-accent);
  font-weight: 700;
  cursor: pointer;
}
</style>
