import type { LocationQuery } from 'vue-router'
import type { InterfaceMode } from '../types'

const STORAGE_KEY = 'interface-auto-nav'

const TOP_MODES: InterfaceMode[] = ['manage', 'project', 'params', 'create']

export type InterfaceNavState = {
  mode: InterfaceMode
  conversationId: number | null
}

function readStoredNav(): InterfaceNavState | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const data = JSON.parse(raw) as { mode?: string; conversationId?: number | null }
    if (!data.mode) return null
    return {
      mode: data.mode as InterfaceMode,
      conversationId:
        typeof data.conversationId === 'number' && data.conversationId > 0
          ? data.conversationId
          : null,
    }
  } catch {
    return null
  }
}

export function saveInterfaceNav(state: InterfaceNavState): void {
  try {
    sessionStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        mode: state.mode,
        conversationId: state.conversationId,
      }),
    )
  } catch {
    /* private mode / quota */
  }
}

/** 从 URL 解析；无 query 时回退 sessionStorage，再默认「创建对话」 */
export function parseInterfaceNav(query: LocationQuery): InterfaceNavState {
  const modeRaw = String(query.mode ?? '').trim()
  const cidRaw = query.cid ?? query.conversation_id
  const cidNum = cidRaw != null && cidRaw !== '' ? Number(cidRaw) : NaN
  const conversationId = Number.isFinite(cidNum) && cidNum > 0 ? cidNum : null

  if (modeRaw === 'conversation' && conversationId) {
    return { mode: 'conversation', conversationId }
  }
  if (TOP_MODES.includes(modeRaw as InterfaceMode)) {
    return { mode: modeRaw as InterfaceMode, conversationId: null }
  }

  const stored = readStoredNav()
  if (stored) return stored

  return { mode: 'create', conversationId: null }
}

export function buildInterfaceQuery(state: InterfaceNavState): Record<string, string> {
  const q: Record<string, string> = { mode: state.mode }
  if (state.mode === 'conversation' && state.conversationId) {
    q.cid = String(state.conversationId)
  }
  return q
}
