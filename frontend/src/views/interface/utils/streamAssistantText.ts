import type { Ref } from 'vue'
import type { InterfaceMessage } from '../types'

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

const patchMessage = (
  messages: Ref<InterfaceMessage[]>,
  id: number,
  patch: Partial<InterfaceMessage>,
) => {
  messages.value = messages.value.map((m) => (m.id === id ? { ...m, ...patch } : m))
}

/** 将助手完整回复以自上而下方式流式写入消息（按行优先，否则按字符） */
export async function streamAssistantText(
  messages: Ref<InterfaceMessage[]>,
  messageId: number,
  fullText: string,
  onTick?: () => void,
) {
  const text = fullText || '抱歉，AI 暂时无法响应，请稍后重试。'
  patchMessage(messages, messageId, { content: '', status: 'streaming' })

  const lines = text.split('\n')
  if (lines.length > 1) {
    let acc = ''
    for (let i = 0; i < lines.length; i++) {
      acc += (i > 0 ? '\n' : '') + lines[i]
      patchMessage(messages, messageId, { content: acc, status: 'streaming' })
      onTick?.()
      await sleep(i === 0 ? 120 : 72)
    }
  } else {
    const len = text.length
    const step = len > 1200 ? 8 : len > 400 ? 5 : 3
    const interval = len > 1200 ? 10 : len > 400 ? 14 : 18
    for (let i = step; i < len + step; i += step) {
      patchMessage(messages, messageId, {
        content: text.slice(0, Math.min(i, len)),
        status: 'streaming',
      })
      onTick?.()
      await sleep(interval)
    }
  }

  patchMessage(messages, messageId, { content: text, status: 'done' })
}
