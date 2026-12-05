export type ImportFileKind = 'swagger' | 'apifox' | 'postman'

const KIND_LABEL: Record<ImportFileKind, string> = {
  swagger: 'Swagger 导入',
  apifox: 'Apifox 导入',
  postman: 'Postman 导入',
}

export const IMPORT_KIND_SHORT: Record<ImportFileKind, string> = {
  swagger: 'Swagger',
  apifox: 'Apifox',
  postman: 'Postman',
}

export type ImportAttachmentDisplay = {
  kind: ImportFileKind
  kindShort: string
  fileName: string
  endpointCount: number
}

export type UserMessageDisplay = {
  note: string
  attachment: ImportAttachmentDisplay | null
}

/** 单条发送给 LLM 的文档正文上限（字符） */
const MAX_BODY_CHARS = 96_000

const HTTP_METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options'])

const readFileAsText = (file: File): Promise<string> =>
  new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(new Error('读取文件失败'))
    reader.readAsText(file, 'utf-8')
  })

const parseJsonSafe = (text: string): unknown | null => {
  const trimmed = text.trim()
  if (!trimmed) return null
  try {
    return JSON.parse(trimmed) as unknown
  } catch {
    return null
  }
}

const summarizeOpenApiPaths = (doc: unknown): string | null => {
  if (!doc || typeof doc !== 'object') return null
  const paths = (doc as { paths?: Record<string, unknown> }).paths
  if (!paths || typeof paths !== 'object') return null
  const lines: string[] = []
  for (const [path, item] of Object.entries(paths)) {
    if (!item || typeof item !== 'object') continue
    for (const [method, op] of Object.entries(item)) {
      if (!HTTP_METHODS.has(method.toLowerCase())) continue
      const operation = op && typeof op === 'object' ? (op as { summary?: string; operationId?: string }) : {}
      const tag = operation.summary || operation.operationId || ''
      lines.push(`${method.toUpperCase()} ${path}${tag ? ` — ${tag}` : ''}`)
    }
  }
  return lines.length ? lines.join('\n') : null
}

type PostmanUrl = string | { raw?: string; path?: string | string[] }

type PostmanItem = {
  name?: string
  request?: { method?: string; url?: PostmanUrl }
  item?: PostmanItem[]
}

const postmanUrlToPath = (url: PostmanUrl | undefined): string => {
  if (!url) return ''
  if (typeof url === 'string') {
    try {
      const u = new URL(url)
      return u.pathname + u.search
    } catch {
      return url
    }
  }
  if (url.raw) {
    try {
      const u = new URL(url.raw)
      return u.pathname + u.search
    } catch {
      return url.raw
    }
  }
  if (Array.isArray(url.path)) return `/${url.path.filter(Boolean).join('/')}`
  return ''
}

const walkPostmanItems = (items: PostmanItem[] | undefined, lines: string[]) => {
  if (!items?.length) return
  for (const it of items) {
    if (it.item?.length) {
      walkPostmanItems(it.item, lines)
      continue
    }
    const req = it.request
    if (!req?.method) continue
    const path = postmanUrlToPath(req.url)
    const name = (it.name || '').trim()
    lines.push(`${req.method.toUpperCase()} ${path}${name ? ` — ${name}` : ''}`)
  }
}

const summarizePostmanCollection = (doc: unknown): string | null => {
  if (!doc || typeof doc !== 'object') return null
  const items = (doc as { item?: PostmanItem[] }).item
  const lines: string[] = []
  walkPostmanItems(items, lines)
  return lines.length ? lines.join('\n') : null
}

const truncateBody = (raw: string): { body: string; truncated: boolean } => {
  if (raw.length <= MAX_BODY_CHARS) return { body: raw, truncated: false }
  return {
    body: `${raw.slice(0, MAX_BODY_CHARS)}\n\n…（文档过长，已截断，请优先根据上方接口清单生成用例）`,
    truncated: true,
  }
}

const langForFile = (name: string, parsed: unknown): string => {
  const lower = name.toLowerCase()
  if (lower.endsWith('.yaml') || lower.endsWith('.yml')) return 'yaml'
  if (parsed !== null) return 'json'
  return 'text'
}

const IMPORT_HEADER_RE =
  /【(Swagger(?: \/ OpenAPI)?(?: 导入)?|Apifox (?:导出|导入)|Postman(?: Collection)?(?: 导入)?)：([^】]+)】/

export type ImportFilePayload = {
  kind: ImportFileKind
  fileName: string
  /** 发给 Agent 的完整正文 */
  fullMessage: string
  /** 输入框中的简短提示 */
  draftPreview: string
  endpointCount: number
}

/**
 * 读取导入文件，生成完整发送正文与输入框预览。
 */
export async function buildImportFilePayload(
  kind: ImportFileKind,
  file: File,
): Promise<ImportFilePayload> {
  const label = KIND_LABEL[kind]
  const raw = await readFileAsText(file)
  if (!raw.trim()) {
    throw new Error('文件为空，请选择有效的导入文件')
  }

  const parsed = parseJsonSafe(raw)
  const summary =
    kind === 'postman'
      ? summarizePostmanCollection(parsed)
      : summarizeOpenApiPaths(parsed)

  const endpointCount = summary ? summary.split('\n').filter(Boolean).length : 0
  const { body, truncated } = truncateBody(raw.trim())
  const lang = langForFile(file.name, parsed)

  const parts: string[] = [
    `【${label}：${file.name}】请解析以下文档中的接口，为每个接口生成测试用例。`,
  ]
  if (summary) {
    parts.push('', `接口清单（共 ${endpointCount} 条）：`, summary)
  }
  if (truncated) {
    parts.push('', '（注意：原始文档较长，正文已截断；请结合接口清单与可见正文生成用例。）')
  }
  parts.push('', '文档内容：', '```' + lang, body, '```')

  const countHint = endpointCount > 0 ? `（${endpointCount} 个接口）` : ''
  const draftPreview = `【${label}：${file.name}】已加载文档${countHint}`

  return {
    kind,
    fileName: file.name,
    fullMessage: parts.join('\n'),
    draftPreview,
    endpointCount,
  }
}

/** @deprecated 使用 buildImportFilePayload */
export async function buildImportFileMessage(kind: ImportFileKind, file: File): Promise<string> {
  const payload = await buildImportFilePayload(kind, file)
  return payload.fullMessage
}

const normalizeImportLabel = (raw: string): ImportFileKind | null => {
  if (/apifox/i.test(raw)) return 'apifox'
  if (/postman/i.test(raw)) return 'postman'
  if (/swagger|openapi/i.test(raw)) return 'swagger'
  return null
}

const attachmentFromHeader = (
  kind: ImportFileKind,
  fileName: string,
  endpointCount: number,
): ImportAttachmentDisplay => ({
  kind,
  kindShort: IMPORT_KIND_SHORT[kind],
  fileName,
  endpointCount,
})

/** 解析用户消息用于气泡展示（不展示文档正文） */
export function parseUserMessageDisplay(content: string): UserMessageDisplay {
  const trimmed = content.trim()
  if (!trimmed) return { note: '', attachment: null }

  const headerMatch = trimmed.match(IMPORT_HEADER_RE)
  const hasDocBody = /文档内容[：:]/.test(trimmed)
  const hasEndpointList = /接口清单（共 \d+ 条）/.test(trimmed)

  if (headerMatch && (hasDocBody || hasEndpointList)) {
    const headerIdx = trimmed.indexOf(headerMatch[0])
    const note = headerIdx > 0 ? trimmed.slice(0, headerIdx).trim() : ''
    const kind = normalizeImportLabel(headerMatch[1]) ?? 'apifox'
    const fileName = headerMatch[2]
    const countMatch = trimmed.match(/接口清单（共 (\d+) 条）/)
    const endpointCount = countMatch ? Number(countMatch[1]) : 0
    return { note, attachment: attachmentFromHeader(kind, fileName, endpointCount) }
  }

  const sentMatch = trimmed.match(
    /^(.*?)(?:\n\n)?【([^】]+)：([^】]+)】已发送(?:（(\d+) 个接口）)?\s*$/s,
  )
  if (sentMatch) {
    const note = sentMatch[1].trim()
    const kind = normalizeImportLabel(sentMatch[2]) ?? 'apifox'
    const fileName = sentMatch[3]
    const endpointCount = sentMatch[4] ? Number(sentMatch[4]) : 0
    return { note, attachment: attachmentFromHeader(kind, fileName, endpointCount) }
  }

  return { note: trimmed, attachment: null }
}

/** 合并用户输入与待发送的导入正文 */
export function mergeImportDraft(
  userNote: string,
  pending: ImportFilePayload,
): { apiContent: string; display: UserMessageDisplay } {
  const note = userNote.trim()
  const apiContent = note ? `${note}\n\n${pending.fullMessage}` : pending.fullMessage
  return {
    apiContent,
    display: {
      note,
      attachment: attachmentFromHeader(
        pending.kind,
        pending.fileName,
        pending.endpointCount,
      ),
    },
  }
}
