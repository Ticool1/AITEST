import { apiBaseURL } from '../../../config/api'

export type ChatSseEvent =
  | {
      type: 'meta'
      conversation_id: number
      title: string
      owner?: string
      skip_case_enrichment?: boolean
      expect_case_json?: boolean
      edit_case_id?: number | null
    }
  | { type: 'status'; phase: string; label: string }
  | { type: 'token'; delta: string }
  | {
      type: 'done'
      assistant: string
      skip_case_enrichment?: boolean
      needs_enrichment?: boolean
    }
  | { type: 'enriching' }
  | { type: 'final'; assistant: string; enrich_failed?: boolean }
  | { type: 'end'; conversation_id: number }
  | { type: 'error'; message: string }

export type StreamConversationSendOptions = {
  conversationId?: number | null
  content: string
  signal?: AbortSignal
  onEvent: (evt: ChatSseEvent) => void
}

function parseSseBlock(block: string, onRaw: (eventName: string, data: Record<string, unknown>) => void) {
  let eventName = ''
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith(':')) continue
    if (trimmed.startsWith('event:')) {
      eventName = trimmed.slice(6).trim()
      continue
    }
    if (trimmed.startsWith('data:')) {
      dataLines.push(trimmed.slice(5).trim())
    }
  }
  if (!dataLines.length) return
  const raw = dataLines.join('\n')
  if (!raw || raw === '[DONE]') return
  try {
    onRaw(eventName, JSON.parse(raw) as Record<string, unknown>)
  } catch {
    onRaw(eventName || 'error', { message: raw })
  }
}

function normalizeChatEvent(eventName: string, data: Record<string, unknown>): ChatSseEvent {
  const type = (eventName || (data.type as string) || '').trim().toLowerCase()
  if (type === 'meta') {
    return {
      type: 'meta',
      conversation_id: Number(data.conversation_id),
      title: String(data.title || ''),
      owner: typeof data.owner === 'string' ? data.owner : undefined,
      skip_case_enrichment: Boolean(data.skip_case_enrichment),
      expect_case_json: Boolean(data.expect_case_json),
      edit_case_id:
        data.edit_case_id === null || data.edit_case_id === undefined
          ? null
          : Number(data.edit_case_id) || null,
    }
  }
  if (type === 'status') {
    return {
      type: 'status',
      phase: String(data.phase ?? ''),
      label: String(data.label ?? ''),
    }
  }
  if (type === 'token') {
    return { type: 'token', delta: String(data.delta ?? '') }
  }
  if (type === 'done') {
    return {
      type: 'done',
      assistant: String(data.assistant ?? ''),
      skip_case_enrichment: Boolean(data.skip_case_enrichment),
      needs_enrichment: Boolean(data.needs_enrichment),
    }
  }
  if (type === 'enriching') {
    return { type: 'enriching' }
  }
  if (type === 'final') {
    return {
      type: 'final',
      assistant: String(data.assistant ?? ''),
      enrich_failed: Boolean(data.enrich_failed),
    }
  }
  if (type === 'end') {
    return { type: 'end', conversation_id: Number(data.conversation_id) }
  }
  return { type: 'error', message: String(data.message || '流式请求失败') }
}

async function readErrorMessage(res: Response): Promise<string> {
  if (res.status === 406) {
    return '服务端不支持流式响应（Accept 协商失败），请确认后端已更新并重启 Django'
  }
  const text = await res.text()
  if (!text) return `请求失败 HTTP ${res.status}`
  try {
    const data = JSON.parse(text) as { message?: string; detail?: unknown }
    if (data.message) return data.message
    if (data.detail) return typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
  } catch {
    /* plain */
  }
  return text.slice(0, 500)
}

export async function streamConversationSend(options: StreamConversationSendOptions): Promise<void> {
  const token = localStorage.getItem('token')
  const res = await fetch(`${apiBaseURL}/api/v1/interface-auto/conversations/send/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream, application/json;q=0.9, */*;q=0.8',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      conversation_id: options.conversationId ?? null,
      content: options.content,
    }),
    signal: options.signal,
  })

  if (!res.ok) {
    throw new Error(await readErrorMessage(res))
  }

  const reader = res.body?.getReader()
  if (!reader) {
    throw new Error('浏览器不支持流式响应')
  }

  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() ?? ''
    for (const block of parts) {
      if (!block.trim()) continue
      parseSseBlock(block, (eventName, data) => {
        options.onEvent(normalizeChatEvent(eventName, data))
      })
    }
  }
  buffer += decoder.decode()
  if (buffer.trim()) {
    parseSseBlock(`${buffer}\n\n`, (eventName, data) => {
      options.onEvent(normalizeChatEvent(eventName, data))
    })
  }
}
