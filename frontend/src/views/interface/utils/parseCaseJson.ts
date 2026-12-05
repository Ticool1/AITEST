import { sanitizeAssistantIntro } from './assistantIntroSanitize'

export { sanitizeAssistantIntro } from './assistantIntroSanitize'

export type InterfaceCaseDraft = {
  title: string
  url: string
  method: string
  bodyType?: 'none' | 'json' | 'form-urlencoded' | 'form-data' | 'text'
  requestParams: string | Record<string, unknown>
  responseAssert: string | Record<string, unknown>
  responseSummary?: string | Record<string, unknown>
  probeError?: string
  extractData?: string
  preCase?: string
  skipped?: boolean
  waitSeconds?: number
  /** 已入库用例 ID；保存时按 ID 更新而非新增 */
  caseId?: number
  /** 用例级请求头（WMS /stdapi 靠其中的 method 区分同 URL 接口） */
  caseRequestHeaders?: string
}

export function isStdapiCaseUrl(url: string): boolean {
  return (url || '').toLowerCase().includes('/stdapi')
}

export function stdapiGatewayMethodFromHeaders(headersRaw?: string | null): string {
  if (!headersRaw?.trim()) return ''
  try {
    const parsed = JSON.parse(headersRaw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return ''
    for (const [key, val] of Object.entries(parsed)) {
      if (key.toLowerCase() === 'method' && val != null && String(val).trim()) {
        return String(val).trim()
      }
    }
  } catch {
    /* ignore */
  }
  return ''
}

const IDENTITY_HEADER_EXCLUDE = new Set([
  'cookie',
  'authorization',
  'accept',
  'accept-language',
  'user-agent',
  'referer',
  'origin',
  'priority',
  'sec-ch-ua',
  'sec-ch-ua-mobile',
  'sec-ch-ua-platform',
  'sec-fetch-dest',
  'sec-fetch-mode',
  'sec-fetch-site',
  'x-requested-with',
])

function headersDictFromRaw(headersRaw?: string | null): Record<string, string> {
  if (!headersRaw?.trim()) return {}
  try {
    const parsed = JSON.parse(headersRaw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return {}
    const out: Record<string, string> = {}
    for (const [key, val] of Object.entries(parsed)) {
      const k = String(key).trim()
      if (!k) continue
      out[k] = val == null ? '' : String(val)
    }
    return out
  } catch {
    return {}
  }
}

export function headersIdentityFingerprint(headersRaw?: string | null): string {
  const headers = headersDictFromRaw(headersRaw)
  const filtered: Record<string, string> = {}
  for (const key of Object.keys(headers).sort()) {
    if (IDENTITY_HEADER_EXCLUDE.has(key.toLowerCase())) continue
    const text = (headers[key] || '').trim()
    if (text) filtered[key] = text
  }
  if (!Object.keys(filtered).length) return ''
  return JSON.stringify(filtered)
}

export function requestParamsIdentityFingerprint(
  paramsRaw: string | Record<string, unknown> | undefined | null,
  bodyType = 'json',
): string {
  const bt = (bodyType || 'json').trim().toLowerCase()
  if (paramsRaw == null) return ''
  const text =
    typeof paramsRaw === 'object'
      ? JSON.stringify(paramsRaw)
      : String(paramsRaw).trim()
  if (!text || text === '{}') return ''

  if (bt === 'text') return text

  if (bt === 'form-urlencoded') {
    try {
      const parsed = JSON.parse(text) as unknown
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        const obj = parsed as Record<string, unknown>
        const ordered = Object.keys(obj)
          .sort()
          .reduce<Record<string, unknown>>((acc, key) => {
            acc[key] = obj[key]
            return acc
          }, {})
        return JSON.stringify(ordered)
      }
    } catch {
      /* fall through */
    }
    try {
      const params = new URLSearchParams(text)
      const ordered: Record<string, string> = {}
      ;[...params.entries()]
        .sort(([a], [b]) => a.localeCompare(b))
        .forEach(([k, v]) => {
          ordered[k] = v
        })
      if (Object.keys(ordered).length) return JSON.stringify(ordered)
    } catch {
      /* ignore */
    }
    return text
  }

  return stableNormalizeJsonField(paramsRaw)
}

type CaseIdentityInput = Pick<
  InterfaceCaseDraft,
  'method' | 'url' | 'title' | 'requestParams' | 'bodyType' | 'caseRequestHeaders'
>

export function casesHaveSameIdentity(
  draft: CaseIdentityInput,
  row: CaseDraftSyncRow,
): boolean {
  const method = (draft.method || 'GET').trim().toUpperCase()
  const url = (draft.url || '').trim()
  const title = (draft.title || '').trim()
  if (
    method !== (row.method || 'GET').trim().toUpperCase() ||
    url !== row.url.trim() ||
    title !== row.title.trim()
  ) {
    return false
  }
  const draftHeaders = headersIdentityFingerprint(draft.caseRequestHeaders)
  const rowHeaders = headersIdentityFingerprint(row.caseRequestHeaders)
  if (draftHeaders && draftHeaders !== rowHeaders) return false
  const draftParams = requestParamsIdentityFingerprint(
    draft.requestParams,
    draft.bodyType || 'json',
  )
  const rowParams = requestParamsIdentityFingerprint(
    row.requestParams,
    row.bodyType || 'json',
  )
  return draftParams === rowParams
}

/** 对话内用例草稿唯一键（用于保存条勾选/已保存态，与库内 id 无关） */
export function caseDraftKey(
  c: CaseIdentityInput,
) {
  const method = (c.method || 'GET').trim().toUpperCase()
  const url = (c.url || '').trim()
  const title = (c.title || '').trim()
  const parts = [method, url, title]
  const hdr = headersIdentityFingerprint(c.caseRequestHeaders)
  if (hdr) parts.push(`h:${hdr}`)
  const params = requestParamsIdentityFingerprint(c.requestParams, c.bodyType || 'json')
  if (params) parts.push(`p:${params}`)
  return parts.join('|')
}

const BLOCK_RE = /```(?:case-json|json)\s*([\s\S]*?)```/i

/** 从 `{` 起按括号平衡截取 JSON，避免尾部文字导致 parse 失败 */
function extractBalancedJsonObject(text: string, start: number): string {
  if (start < 0 || start >= text.length || text[start] !== '{') return ''
  let depth = 0
  let inString = false
  let escape = false
  for (let i = start; i < text.length; i++) {
    const ch = text[i]
    if (inString) {
      if (escape) escape = false
      else if (ch === '\\') escape = true
      else if (ch === '"') inString = false
      continue
    }
    if (ch === '"') {
      inString = true
      continue
    }
    if (ch === '{') depth++
    else if (ch === '}') {
      depth--
      if (depth === 0) return text.slice(start, i + 1)
    }
  }
  return text.slice(start).trim()
}

function extractCasesJsonRaw(content: string): string {
  const match = content.match(BLOCK_RE)
  if (match?.[1]) return match[1].trim()
  const start = content.indexOf('{"cases"')
  if (start >= 0) return extractBalancedJsonObject(content, start)
  const brace = content.indexOf('{')
  if (brace >= 0) return extractBalancedJsonObject(content, brace)
  return ''
}

/** 无 title 时按路径生成展示用标题（与后端 build_case_title 规则近似） */
export function fallbackCaseTitle(url: string, method = 'POST'): string {
  const path = (url || '').trim().split('?')[0] || ''
  const segments = path
    .split('/')
    .filter(Boolean)
    .filter((s) => !/^v\d+$/i.test(s) && !['api', 'openapi'].includes(s.toLowerCase()))
  const resource = segments[segments.length - 1] || '接口'
  const m = (method || 'POST').trim().toUpperCase()
  const action =
    m === 'GET' ? '查询' : m === 'POST' ? '提交' : m === 'PUT' || m === 'PATCH' ? '更新' : m === 'DELETE' ? '删除' : '请求'
  return `${resource}${action}`
}

const CASE_ITEM_KNOWN_KEYS = new Set([
  'title',
  'url',
  'method',
  'bodyType',
  'body_type',
  'requestParams',
  'request_params',
  'responseAssert',
  'response_assert',
  'responseSummary',
  'response_summary',
  'probeError',
  'probe_error',
  'extractData',
  'extract_data',
  'preCase',
  'pre_case',
  'skipped',
  'waitSeconds',
  'wait_seconds',
  'caseId',
  'case_id',
])

function requestParamsIsEmpty(value: unknown): boolean {
  if (value === undefined || value === null || value === '') return true
  if (typeof value === 'string') {
    const s = value.trim()
    return !s || s === '{}'
  }
  if (typeof value === 'object' && !Array.isArray(value)) return Object.keys(value).length === 0
  return false
}

/** 模型常把业务字段与 title/url 平级；归并到 requestParams */
export function normalizeCaseItemShape(item: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...item }
  const loose: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(out)) {
    if (CASE_ITEM_KNOWN_KEYS.has(key)) continue
    loose[key] = value
    delete out[key]
  }
  if (!Object.keys(loose).length) return out
  const existing = out.requestParams ?? out.request_params
  if (requestParamsIsEmpty(existing)) {
    out.requestParams = loose
  } else if (existing && typeof existing === 'object' && !Array.isArray(existing)) {
    out.requestParams = { ...(existing as Record<string, unknown>), ...loose }
  } else {
    out.requestParams = loose
  }
  delete out.request_params
  return out
}

function closeJsonBrackets(raw: string): string {
  let inString = false
  let escape = false
  const stack: Array<'{' | '['> = []
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i]
    if (inString) {
      if (escape) escape = false
      else if (ch === '\\') escape = true
      else if (ch === '"') inString = false
      continue
    }
    if (ch === '"') {
      inString = true
      continue
    }
    if (ch === '{' || ch === '[') stack.push(ch)
    else if (ch === '}' || ch === ']') stack.pop()
  }
  let suffix = ''
  for (let i = stack.length - 1; i >= 0; i--) {
    suffix += stack[i] === '{' ? '}' : ']'
  }
  return raw + suffix
}

/** 截断在 templateContent/content 等超大字段中时，尽量补全可解析 JSON */
function repairTruncatedCasesJson(raw: string): string | null {
  const candidates = new Set<string>()
  for (const marker of ['"templateContent"', '"content"']) {
    const idx = raw.indexOf(marker)
    if (idx > 0) {
      candidates.add(closeJsonBrackets(raw.slice(0, idx).replace(/,\s*$/, '')))
    }
  }
  candidates.add(closeJsonBrackets(raw))
  for (const candidate of candidates) {
    try {
      JSON.parse(candidate)
      return candidate
    } catch {
      /* try next */
    }
  }
  return null
}

function salvageCaseDraftsFromBrokenJson(raw: string): InterfaceCaseDraft[] {
  const titleMatch = raw.match(/"title"\s*:\s*"((?:\\.|[^"\\])*)"/)
  const urlMatch = raw.match(/"url"\s*:\s*"((?:\\.|[^"\\])*)"/)
  const methodMatch = raw.match(/"method"\s*:\s*"((?:\\.|[^"\\])*)"/i)
  const url = urlMatch?.[1]?.replace(/\\"/g, '"').trim()
  if (!url) return []
  const title = titleMatch?.[1]?.replace(/\\"/g, '"').trim() || fallbackCaseTitle(url, methodMatch?.[1] || 'POST')
  const method = (methodMatch?.[1] || 'POST').trim()
  return [
    {
      title,
      url,
      method,
      bodyType: 'json',
      requestParams: {},
      responseAssert: {},
      extractData: '',
      preCase: '',
      skipped: false,
      waitSeconds: 0,
    },
  ]
}

function parseCasesJsonPayload(raw: string): Record<string, unknown> | null {
  const tryParse = (text: string) => JSON.parse(text) as Record<string, unknown>
  try {
    return tryParse(raw)
  } catch {
    const repaired = repairTruncatedCasesJson(raw)
    if (repaired) {
      try {
        return tryParse(repaired)
      } catch {
        /* salvage below */
      }
    }
    return null
  }
}

function mapRawCaseItem(item: Record<string, unknown>): InterfaceCaseDraft {
  const normalized = normalizeCaseItemShape(item)
  const url = String(normalized.url || '').trim()
  const method = String(normalized.method || 'POST').trim()
  const title =
    String(normalized.title || '').trim() || (url ? fallbackCaseTitle(url, method) : '')
  return {
    title,
    url,
    method,
    bodyType: (['none', 'json', 'form-urlencoded', 'form-data', 'text'].includes(
      String(normalized.bodyType ?? normalized.body_type ?? 'json'),
    )
      ? String(normalized.bodyType ?? normalized.body_type ?? 'json')
      : 'json') as InterfaceCaseDraft['bodyType'],
    requestParams: (normalized.requestParams ?? normalized.request_params ?? '{}') as
      | string
      | Record<string, unknown>,
    responseAssert: (normalized.responseAssert ?? normalized.response_assert ?? '{}') as
      | string
      | Record<string, unknown>,
    responseSummary: (normalized.responseSummary ?? normalized.response_summary ?? undefined) as
      | string
      | Record<string, unknown>
      | undefined,
    probeError: String(normalized.probeError ?? normalized.probe_error ?? '').trim() || undefined,
    extractData: String(normalized.extractData ?? normalized.extract_data ?? '').trim(),
    preCase: String(normalized.preCase ?? normalized.pre_case ?? '').trim(),
    skipped: Boolean(normalized.skipped),
    waitSeconds: Number(normalized.waitSeconds ?? normalized.wait_seconds ?? 0) || 0,
    caseId: (() => {
      const idRaw = normalized.caseId ?? normalized.case_id
      if (idRaw === undefined || idRaw === null || idRaw === '') return undefined
      const n = Number(idRaw)
      return Number.isFinite(n) && n > 0 ? n : undefined
    })(),
  }
}

/** 从助手消息中拆出铺垫文案与用例列表（不修改原始 content，供展示用） */
export function splitAssistantCaseContent(content: string): {
  intro: string
  cases: InterfaceCaseDraft[]
} {
  const cases = parseCaseJsonFromContent(content)
  if (!cases.length) {
    return { intro: sanitizeAssistantIntro(content?.trim() || '', false), cases: [] }
  }

  let intro = (content || '').trim()
  const blockMatch = /```(?:case-json|json)\s*[\s\S]*?```/i.exec(content)
  if (blockMatch?.index !== undefined) {
    intro = content.slice(0, blockMatch.index).trim()
  } else {
    const start = content.indexOf('{"cases"')
    if (start >= 0) intro = content.slice(0, start).trim()
  }
  intro = sanitizeAssistantIntro(intro, true)
  return { intro, cases }
}

export function isEmptyJsonField(value: string | Record<string, unknown> | undefined | null): boolean {
  if (value === undefined || value === null) return true
  if (typeof value === 'string') {
    const s = value.trim()
    if (!s) return true
    try {
      return isEmptyJsonField(JSON.parse(s) as Record<string, unknown>)
    } catch {
      return false
    }
  }
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'object') return Object.keys(value).length === 0
  return false
}

/** GET 参数通常在 URL 上，不单独展示请求体 JSON */
export function shouldShowRequestParams(c: Pick<InterfaceCaseDraft, 'method' | 'requestParams'>): boolean {
  if ((c.method || '').trim().toUpperCase() === 'GET') return false
  return !isEmptyJsonField(c.requestParams)
}

export function shouldShowPreCase(c: Pick<InterfaceCaseDraft, 'preCase'>): boolean {
  return Boolean((c.preCase || '').trim())
}

export function shouldShowExtractData(c: Pick<InterfaceCaseDraft, 'extractData'>): boolean {
  return Boolean((c.extractData || '').trim())
}

export function hasResponseSummaryField(
  c: Pick<InterfaceCaseDraft, 'responseSummary'>,
): boolean {
  const v = c.responseSummary
  if (v === undefined || v === null) return false
  if (typeof v === 'string' && !v.trim()) return false
  return true
}

export function shouldShowResponseSummary(
  c: Pick<InterfaceCaseDraft, 'responseSummary'>,
): boolean {
  return hasResponseSummaryField(c) && !isEmptyJsonField(c.responseSummary)
}

export function isProbeFailedSummary(
  summary: string | Record<string, unknown> | undefined,
  probeError?: string,
): boolean {
  if ((probeError || '').trim()) return true
  if (!summary) return false
  if (typeof summary === 'object') return Boolean(summary.probe_error)
  try {
    const o = JSON.parse(summary) as Record<string, unknown>
    return Boolean(o.probe_error)
  } catch {
    return false
  }
}

/** 摘要中用于展示的响应原文（探针失败时） */
export function getResponsePreviewFromSummary(
  summary: string | Record<string, unknown> | undefined,
): string {
  if (!summary) return ''
  const o =
    typeof summary === 'object'
      ? summary
      : (() => {
          try {
            return JSON.parse(summary) as Record<string, unknown>
          } catch {
            return null
          }
        })()
  if (!o?.response_preview) return ''
  return typeof o.response_preview === 'string'
    ? o.response_preview
    : JSON.stringify(o.response_preview, null, 2)
}

function parseSummaryObject(
  summary: string | Record<string, unknown> | undefined,
): Record<string, unknown> | null {
  if (!summary) return null
  if (typeof summary === 'object') return { ...summary }
  try {
    return { ...JSON.parse(summary) }
  } catch {
    return null
  }
}

/** 展示用摘要（去掉 response_preview，避免与下方重复） */
export function formatSummaryForDisplay(
  summary: string | Record<string, unknown>,
): string {
  const o = parseSummaryObject(summary)
  if (!o) return String(summary)
  delete o.response_preview
  return JSON.stringify(o, null, 2)
}

/** 探针响应体：完整内容 + JSON 缩进格式化，兼容旧版摘要对象 */
export function formatProbeSummaryForDisplay(
  summary: string | Record<string, unknown>,
): string {
  if (typeof summary === 'string') return formatCaseJsonDisplay(summary)
  if (!summary || typeof summary !== 'object') return String(summary ?? '')

  if ('body_preview' in summary && summary.body_preview !== undefined && summary.body_preview !== null) {
    return formatCaseJsonDisplay(summary.body_preview as string | Record<string, unknown>)
  }

  if ('body' in summary) {
    return formatCaseJsonDisplay(summary.body as string | Record<string, unknown>)
  }

  const preview = getResponsePreviewFromSummary(summary)
  if (preview) return formatCaseJsonDisplay(preview)

  const err = summary.probe_error
  if (err !== undefined && err !== null && String(err).trim()) {
    return String(err).trim()
  }

  return formatCaseJsonDisplay(summary)
}

/** 有探针摘要时展示断言区 */
export function shouldShowResponseAssert(
  c: Pick<InterfaceCaseDraft, 'responseAssert' | 'responseSummary'>,
): boolean {
  return shouldShowResponseSummary(c) || !isEmptyJsonField(c.responseAssert)
}

export function formatCaseJsonDisplay(value: string | Record<string, unknown>): string {
  if (value && typeof value === 'object') {
    return JSON.stringify(value, null, 2)
  }
  const s = String(value ?? '').trim()
  if (!s) return ''
  try {
    return JSON.stringify(JSON.parse(s), null, 2)
  } catch {
    return s
  }
}

export function normalizeJsonField(
  value: string | Record<string, unknown> | undefined | null,
): string {
  if (value === undefined || value === null) return '{}'
  const raw = typeof value === 'object' ? JSON.stringify(value) : String(value).trim() || '{}'
  try {
    return JSON.stringify(JSON.parse(raw))
  } catch {
    return raw
  }
}

export type CaseDraftSyncRow = {
  title: string
  url: string
  method: string
  bodyType?: InterfaceCaseDraft['bodyType']
  requestParams: string
  responseAssert: string
  caseRequestHeaders?: string
  extractData?: string
  preCase?: string
  skipped?: boolean
  waitSeconds?: number
}

export type CaseRowForDraftMatch = CaseDraftSyncRow & {
  id: number
  conversationId?: number | null
}

function sortJsonValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortJsonValue)
  if (value && typeof value === 'object') {
    const obj = value as Record<string, unknown>
    return Object.keys(obj)
      .sort()
      .reduce<Record<string, unknown>>((acc, key) => {
        acc[key] = sortJsonValue(obj[key])
        return acc
      }, {})
  }
  return value
}

/** 稳定序列化 JSON 字段（键序无关），便于草稿与库内字符串对比 */
export function stableNormalizeJsonField(
  value: string | Record<string, unknown> | undefined | null,
): string {
  const base = normalizeJsonField(value)
  try {
    return JSON.stringify(sortJsonValue(JSON.parse(base)))
  } catch {
    return base
  }
}

export function caseEndpointKey(c: Pick<InterfaceCaseDraft, 'method' | 'url'>) {
  return `${(c.method || 'GET').trim().toUpperCase()}|${(c.url || '').trim()}`
}

export type FindCaseRowOptions = {
  caseKeyToId?: Record<string, number>
  activeEditCaseId?: number | null
  conversationId?: number | null
  /** 全量用例 id 映射；草稿带 caseId 但不在 scopedRows 时仍可命中 */
  allCasesById?: Record<number, CaseRowForDraftMatch>
}

function pickCaseRowById(
  id: number | undefined | null,
  scopedRows: CaseRowForDraftMatch[],
  allCasesById?: Record<number, CaseRowForDraftMatch>,
): CaseRowForDraftMatch | undefined {
  if (!id || id <= 0) return undefined
  const inScoped = scopedRows.find((r) => r.id === id)
  if (inScoped) return inScoped
  return allCasesById?.[id]
}

function pickSyncedEndpointRow(
  draft: InterfaceCaseDraft,
  rows: CaseRowForDraftMatch[],
  conversationId?: number | null,
): CaseRowForDraftMatch | undefined {
  if (!rows.length) return undefined
  const synced = rows.filter((r) => isCaseDraftSyncedWithRow(draft, r))
  if (synced.length === 1) return synced[0]
  if (conversationId && synced.length > 1) {
    const inConv = synced.filter((r) => r.conversationId === conversationId)
    if (inConv.length === 1) return inConv[0]
  }
  return undefined
}

function filterIdentityMatches(
  draft: InterfaceCaseDraft,
  scopedRows: CaseRowForDraftMatch[],
): CaseRowForDraftMatch[] {
  const method = (draft.method || 'GET').trim().toUpperCase()
  const url = (draft.url || '').trim()
  const title = (draft.title || '').trim()
  const base = scopedRows.filter(
    (r) =>
      r.url.trim() === url &&
      (r.method || 'GET').trim().toUpperCase() === method &&
      r.title.trim() === title,
  )
  return base.filter((r) => casesHaveSameIdentity(draft, r))
}

/** 在已限定项目/系统范围内的用例库行中，解析草稿对应的库内记录 */
export function findCaseRowForDraft(
  draft: InterfaceCaseDraft,
  scopedRows: CaseRowForDraftMatch[],
  options?: FindCaseRowOptions,
): CaseRowForDraftMatch | undefined {
  const allById = options?.allCasesById
  const pickById = (id: number | undefined | null) =>
    pickCaseRowById(id, scopedRows, allById)

  const fromDraftId = pickById(draft.caseId)
  if (fromDraftId) return fromDraftId

  const fromEdit = pickById(options?.activeEditCaseId)
  if (fromEdit) return fromEdit

  const key = caseDraftKey(draft)
  const convId = options?.conversationId
  const identityMatches = filterIdentityMatches(draft, scopedRows)

  const syncedIdentity = pickSyncedEndpointRow(draft, identityMatches, convId)
  if (syncedIdentity) return syncedIdentity

  const mappedId = options?.caseKeyToId?.[key]
  const fromMap = pickById(mappedId)
  if (fromMap && isCaseDraftSyncedWithRow(draft, fromMap)) return fromMap

  const exact = scopedRows.find((r) => caseDraftKey(r) === key)
  if (exact && isCaseDraftSyncedWithRow(draft, exact)) return exact

  if (identityMatches.length === 1) return identityMatches[0]

  if (convId && identityMatches.length > 1) {
    const inConv = identityMatches.filter((r) => r.conversationId === convId)
    if (inConv.length === 1) return inConv[0]
    const syncedInConv = pickSyncedEndpointRow(draft, inConv, convId)
    if (syncedInConv) return syncedInConv
  }

  if (fromMap) return fromMap
  if (exact) return exact

  return pickSyncedEndpointRow(draft, identityMatches, convId)
}

/** 保存后将 caseId 写回助手消息内的 case-json，便于刷新后识别已入库记录 */
export function embedCaseIdsInAssistantContent(
  content: string,
  idByKey: Record<string, number>,
): string {
  const match = content.match(BLOCK_RE)
  if (!match?.[1]) return content
  try {
    const data = JSON.parse(match[1].trim()) as { cases?: unknown[] }
    const cases = Array.isArray(data.cases) ? data.cases : []
    let changed = false
    for (const raw of cases) {
      if (!raw || typeof raw !== 'object') continue
      const item = raw as Record<string, unknown>
      const key = caseDraftKey({
        method: String(item.method || 'POST'),
        url: String(item.url || ''),
        title: String(item.title || ''),
        caseRequestHeaders: String(
          item.caseRequestHeaders ?? item.case_request_headers ?? '',
        ),
        requestParams: String(item.requestParams ?? item.request_params ?? '{}'),
        bodyType: String(item.bodyType ?? item.body_type ?? 'json') as InterfaceCaseDraft['bodyType'],
      })
      const id = idByKey[key]
      if (!id) continue
      const existing = item.caseId ?? item.case_id
      if (Number(existing) === id) continue
      item.caseId = id
      delete item.case_id
      changed = true
    }
    if (!changed) return content
    const block = '```case-json\n' + JSON.stringify({ cases }, null, 2) + '\n```'
    return content.replace(BLOCK_RE, block)
  } catch {
    return content
  }
}

/** 草稿与用例库同 ID 记录是否一致（用于编辑后「已保存」判断） */
export function isCaseDraftSyncedWithRow(
  draft: InterfaceCaseDraft,
  row: CaseDraftSyncRow,
): boolean {
  return (
    casesHaveSameIdentity(draft, row) &&
    stableNormalizeJsonField(draft.responseAssert) === stableNormalizeJsonField(row.responseAssert) &&
    (draft.extractData || '').trim() === (row.extractData || '').trim() &&
    (draft.preCase || '').trim() === (row.preCase || '').trim() &&
    Boolean(draft.skipped) === Boolean(row.skipped) &&
    (Number(draft.waitSeconds) || 0) === (Number(row.waitSeconds) || 0)
  )
}

export function parseCaseJsonFromContent(content: string): InterfaceCaseDraft[] {
  if (!content?.trim()) return []
  const raw = extractCasesJsonRaw(content)
  if (!raw) return []
  const data = parseCasesJsonPayload(raw)
  if (data) {
    const list = Array.isArray(data.cases) ? data.cases : Array.isArray(data) ? data : []
    const cases = list
      .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
      .map((item) => mapRawCaseItem(item))
      .filter((x) => x.url)
    if (cases.length) return cases
  }
  return salvageCaseDraftsFromBrokenJson(raw).filter((x) => x.url)
}
