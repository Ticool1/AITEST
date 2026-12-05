import { parseCaseJsonFromContent, type InterfaceCaseDraft } from './parseCaseJson'

/** 是否处于用例 JSON 生成流（不向用户展示原始 token） */
export function isCaseJsonStreamMessage(m: {
  role: string
  streamMode?: 'text' | 'cases'
  content?: string
}): boolean {
  if (m.role !== 'assistant') return false
  if (m.streamMode === 'cases') return true
  if (m.streamMode === 'text') return false
  return /```case-json|"\s*cases\s*"\s*:/i.test(m.content || '')
}

export function casesForAssistantMessage(m: {
  role: string
  content: string
  status?: string
  streamMode?: 'text' | 'cases'
}): InterfaceCaseDraft[] {
  if (m.role !== 'assistant') return []
  if (m.status === 'thinking') return []
  return parseCaseJsonFromContent(m.content)
}

export function shouldRenderCaseCards(m: {
  role: string
  content: string
  status?: string
  streamMode?: 'text' | 'cases'
}): boolean {
  if (m.role !== 'assistant') return false
  if (m.status === 'thinking') return false
  if (casesForAssistantMessage(m).length > 0) return true
  // 仅生成用例过程中展示阶段文案；纯闲聊完成态走普通气泡
  if (
    m.streamMode === 'cases' &&
    (m.status === 'streaming' || m.status === 'enriching')
  ) {
    return true
  }
  return false
}
