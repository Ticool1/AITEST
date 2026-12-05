import { apiBaseURL } from '../../../config/api'
import { formatCaseJsonDisplay } from './parseCaseJson'

export type DebugSseEvent = {
  type: string
  execution_id?: string
  ts?: string
  [key: string]: unknown
}

export type BatchDebugOptions = {
  env?: string
  signal?: AbortSignal
}

function normalizeEventType(raw: DebugSseEvent, sseEventName: string): string {
  const t =
    raw.type ??
    raw.event ??
    raw.kind ??
    raw.phase ??
    (typeof raw.event_type === 'string' ? raw.event_type : '') ??
    sseEventName
  return String(t || '').trim().toLowerCase()
}

function parseSseBlock(block: string, onEvent: (evt: DebugSseEvent) => void): void {
  let sseEventName = ''
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith(':')) continue
    if (trimmed.startsWith('event:')) {
      sseEventName = trimmed.slice(6).trim()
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
    const data = JSON.parse(raw) as DebugSseEvent
    const type = normalizeEventType(data, sseEventName)
    onEvent({ ...data, type: type || 'unknown' })
  } catch {
    onEvent({
      type: sseEventName || 'log',
      message: raw,
    })
  }
}

function parseSseChunk(buffer: string, onEvent: (evt: DebugSseEvent) => void): string {
  const parts = buffer.split('\n\n')
  const rest = parts.pop() ?? ''
  for (const block of parts) {
    if (block.trim()) parseSseBlock(block, onEvent)
  }
  return rest
}

const ENGINE_CONNECT_MSG_RE = /^执行引擎未启动或无法连接（[^）]+）/

/** 将后端/网络原始错误转为批量调试弹窗可读文案 */
export function formatBatchDebugErrorMessage(raw: string): string {
  const msg = (raw || '').trim()
  if (!msg) return '批量调试失败，请稍后重试。'
  const connectShort = msg.match(ENGINE_CONNECT_MSG_RE)
  if (connectShort) return connectShort[0]
  if (msg.includes('HTTPConnectionPool') || msg.includes('Max retries exceeded') || msg.includes('NewConnectionError')) {
    const hostMatch = msg.match(/host='([^']+)'|host=([^,\s)]+)/i)
    const host = hostMatch ? (hostMatch[1] || hostMatch[2]) : '10.15.6.140:8001'
    const base = host.includes('://') ? host : `http://${host}`
    return `执行引擎未启动或无法连接（${base}）`
  }
  if (msg.startsWith('无法连接执行引擎:') || msg.startsWith('无法连接执行引擎：')) {
    return formatBatchDebugErrorMessage(msg.replace(/^无法连接执行引擎[:：]\s*/, ''))
  }
  if (msg === 'Failed to fetch') {
    return '无法连接测试平台后端'
  }
  return msg
}

async function readErrorMessage(res: Response): Promise<string> {
  if (res.status === 406) {
    return '服务端不支持流式响应（Accept 协商失败），请确认后端已更新并重启 Django'
  }
  const text = await res.text()
  if (!text) return `请求失败 HTTP ${res.status}`
  try {
    const data = JSON.parse(text) as { message?: unknown; detail?: unknown }
    const msg = data.message
    if (typeof msg === 'string' && msg.trim()) return formatBatchDebugErrorMessage(msg)
    if (Array.isArray(msg)) {
      const joined = msg.map((x) => String(x)).filter(Boolean).join('; ')
      if (joined) return formatBatchDebugErrorMessage(joined)
    }
    const detail = data.detail
    if (typeof detail === 'string' && detail.trim()) return detail
    if (Array.isArray(detail)) {
      const joined = detail.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join('; ')
      if (joined) return joined
    }
  } catch {
    /* plain text */
  }
  return text.slice(0, 500)
}

/** 调用平台代理接口，消费执行引擎转发的 SSE 事件流 */
export async function streamBatchDebug(
  caseIds: number[],
  onEvent: (evt: DebugSseEvent) => void,
  options: BatchDebugOptions = {},
): Promise<void> {
  const token = localStorage.getItem('token')
  const res = await fetch(`${apiBaseURL}/api/v1/interface-auto/cases/debug/batch`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream, application/json;q=0.9, */*;q=0.8',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      case_ids: caseIds,
      env: options.env || 'test',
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
    buffer = parseSseChunk(buffer, onEvent)
  }
  buffer += decoder.decode()
  if (buffer.trim()) parseSseChunk(`${buffer}\n\n`, onEvent)
}

export type DebugLogLevel = 'info' | 'ok' | 'warn' | 'error' | 'muted'

export type DebugCaseStatus = 'passed' | 'failed' | 'error' | 'skipped'

function isUnsuccessfulCaseStatus(status?: DebugCaseStatus): boolean {
  return status === 'failed' || status === 'error'
}

function resolveCaseStatus(st: string): DebugCaseStatus {
  if (st === 'passed') return 'passed'
  if (st === 'skipped') return 'skipped'
  if (st === 'error') return 'error'
  return 'failed'
}

function pickCaseEndErrorMessage(evt: DebugSseEvent): string {
  for (const key of ['error_message', 'error', 'reason', 'message', 'msg']) {
    const raw = evt[key]
    if (typeof raw === 'string' && raw.trim()) return raw.trim()
  }
  return ''
}

export type DebugLogLine = {
  id: number
  level: DebugLogLevel
  text: string
  /** 所属用例 ID（run_start / run_end 等全局行无此字段） */
  caseId?: number
  /** case_end 后回填，用于「仅失败」筛选 */
  caseStatus?: DebugCaseStatus
  /** 精简显示时隐藏（请求头 / 请求体 / 响应体） */
  compactHidden?: boolean
  /** 开始执行汇总行，便于结束后校正总条数 */
  isRunStart?: boolean
  /** 用例开始行，便于校正 [当前/总数] */
  isCaseStart?: boolean
}

let logSeq = 0

function nextId(): number {
  return ++logSeq
}

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

function formatLogTimestamp(ts?: string): string {
  const tryParse = (value: string) => {
    const d = new Date(value)
    return Number.isNaN(d.getTime()) ? null : d
  }
  const d = (ts && tryParse(ts)) || tryParse(new Date().toISOString())!
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`
}

function infoLine(ts: string, message: string): DebugLogLine {
  return { id: nextId(), level: 'info', text: `${ts} [    INFO] ${message}` }
}

function plainInfoLine(text: string): DebugLogLine {
  const trimmed = text.trim()
  if (/^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s+\[/.test(trimmed)) {
    return { id: nextId(), level: 'info', text: trimmed }
  }
  const ts = formatLogTimestamp()
  return infoLine(ts, trimmed)
}

function pickEventMessage(evt: DebugSseEvent): string {
  const raw = evt.message ?? evt.msg ?? evt.text ?? evt.log ?? evt.content
  return typeof raw === 'string' ? raw.trim() : ''
}

function pickRequestHeaders(req: DebugSseEvent | null): Record<string, unknown> | null {
  if (!req) return null
  const raw = req.headers ?? req.request_headers ?? req.requestHeaders
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  return raw as Record<string, unknown>
}

function formatRequestHeaders(headers: Record<string, unknown>): string {
  return formatCaseJsonDisplay(headers as Record<string, unknown>)
}

function pickRequestBody(req: DebugSseEvent | null): string {
  if (!req) return ''
  const raw =
    req.body ??
    req.request_body ??
    req.request_json ??
    req.json ??
    req.params ??
    req.request_params
  if (raw === undefined || raw === null) return ''
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (!trimmed) return ''
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      return formatCaseJsonDisplay(raw)
    }
    return trimmed
  }
  return formatCaseJsonDisplay(raw as Record<string, unknown>)
}

function pickResponseBody(res: DebugSseEvent): string {
  const preview = res.body_preview ?? res.bodyPreview
  if (typeof preview === 'string' && preview.length > 0) {
    const trimmed = preview.trim()
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      return formatCaseJsonDisplay(preview)
    }
    return preview
  }

  const rawText = res.response_text ?? res.responseText
  if (typeof rawText === 'string' && rawText) {
    const trimmed = rawText.trim()
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      return formatCaseJsonDisplay(rawText)
    }
    return rawText
  }

  const raw =
    res.response_body ??
    res.responseBody ??
    res.body ??
    res.response_json ??
    res.response
  if (typeof raw === 'string') {
    const trimmed = raw.trim()
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      return formatCaseJsonDisplay(raw)
    }
    return raw
  }
  if (raw !== undefined && raw !== null) return formatCaseJsonDisplay(raw as Record<string, unknown>)
  return ''
}

function formatHttpLines(req: DebugSseEvent | null, res: DebugSseEvent): DebugLogLine[] {
  const ts = formatLogTimestamp(
    typeof res.ts === 'string' ? res.ts : typeof req?.ts === 'string' ? req.ts : undefined,
  )
  const method = String(req?.method ?? res.method ?? 'GET').toUpperCase()
  const url = String(req?.url ?? res.url ?? '')
  const status = res.status_code ?? res.status ?? '?'
  const lines: DebugLogLine[] = [infoLine(ts, `${method} ${url} - Status: ${status}`)]
  const reqHeaders = pickRequestHeaders(req)
  if (reqHeaders && Object.keys(reqHeaders).length) {
    lines.push({ ...infoLine(ts, 'Request Headers:'), compactHidden: true })
    for (const line of formatRequestHeaders(reqHeaders).split('\n')) {
      lines.push({ id: nextId(), level: 'info', text: `  ${line}`, compactHidden: true })
    }
  }
  const reqBody = pickRequestBody(req)
  if (reqBody) {
    lines.push({ ...infoLine(ts, 'Request JSON:'), compactHidden: true })
    for (const line of reqBody.split('\n')) {
      lines.push({ id: nextId(), level: 'info', text: `  ${line}`, compactHidden: true })
    }
  }
  const bodyText = pickResponseBody(res)
  if (bodyText) {
    lines.push({ ...infoLine(ts, 'Response Body:'), compactHidden: true })
    for (const line of bodyText.split('\n')) {
      lines.push({ id: nextId(), level: 'info', text: `  ${line}`, compactHidden: true })
    }
  }
  return lines
}

type AssertDetail = {
  field?: string
  rule?: string
  expected?: unknown
  actual?: unknown
  passed?: boolean
}

function formatAssertValue(value: unknown): string {
  if (value === undefined || value === null) return '—'
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

function collectFailedAssertItems(evt: DebugSseEvent | null): AssertDetail[] {
  if (!evt || evt.passed === true) return []
  const buckets: unknown[] = []
  for (const key of ['details', 'results', 'assert_results', 'failures', 'assert_failures']) {
    const raw = evt[key]
    if (Array.isArray(raw)) buckets.push(...raw)
  }
  const failed: AssertDetail[] = []
  for (const d of buckets) {
    if (!d || typeof d !== 'object') continue
    const item = d as AssertDetail
    if (item.passed === true) continue
    failed.push(item)
  }
  return failed
}

function formatOneAssertFailure(item: AssertDetail): string {
  const field = item.field ?? '?'
  const rule = item.rule ?? 'equals'
  const expected = formatAssertValue(item.expected)
  let actual = formatAssertValue(item.actual)
  if (item.actual === undefined || item.actual === null) {
    actual = rule === 'contains' ? '（响应正文未包含期望片段）' : '（无该字段或为空）'
  }
  return `${field}（${rule}）期望 ${expected}，实际 ${actual}`
}

function buildAssertFailureLogLines(evt: DebugSseEvent | null): DebugLogLine[] {
  const failed = collectFailedAssertItems(evt)
  return failed.map((item) => ({
    id: nextId(),
    level: 'error' as DebugLogLevel,
    text: `  ${formatOneAssertFailure(item)}`,
  }))
}

/** 将 SSE 事件格式化为控制台风格日志（对齐执行引擎控制台） */
export class DebugEventFormatter {
  private pendingRequest: DebugSseEvent | null = null
  private lastAssert: DebugSseEvent | null = null
  private currentCaseId: number | null = null
  /** 本 run 内已开始的用例序号（前端自增，不依赖引擎 index） */
  private caseSeq = 0
  /** run_end 后确认的实际执行条数 */
  private confirmedTotal = 0

  reset(): void {
    this.pendingRequest = null
    this.lastAssert = null
    this.currentCaseId = null
    this.caseSeq = 0
    this.confirmedTotal = 0
    logSeq = 0
  }

  getCaseSeq(): number {
    return this.caseSeq
  }

  getCurrentCaseId(): number | null {
    return this.currentCaseId
  }

  setConfirmedTotal(total: number): void {
    const n = Number(total)
    if (n > 0) this.confirmedTotal = n
  }

  private displayTotal(): number {
    return Math.max(this.confirmedTotal, this.caseSeq, 1)
  }

  private formatCaseStartText(evt: DebugSseEvent): string {
    const id = evt.case_id ?? evt.db_id ?? ''
    const title = evt.title ?? ''
    return `[${this.caseSeq}/${this.displayTotal()}] 用例ID ${id} ${title}`.trim()
  }

  private attachCaseMeta(line: DebugLogLine, extra?: Partial<DebugLogLine>): DebugLogLine {
    const merged = { ...line, ...extra }
    if (this.currentCaseId != null && merged.caseId == null) {
      merged.caseId = this.currentCaseId
    }
    return merged
  }

  private attachCaseMetaAll(lines: DebugLogLine[], extra?: Partial<DebugLogLine>): DebugLogLine[] {
    return lines.map((line) => this.attachCaseMeta(line, extra))
  }

  format(evt: DebugSseEvent): DebugLogLine | DebugLogLine[] | null {
    const t = String(evt.type || '').toLowerCase()

    if (t === 'log' || t === 'info' || t === 'stdout' || t === 'console') {
      const msg = pickEventMessage(evt)
      return msg ? plainInfoLine(msg) : null
    }

    switch (t) {
      case 'run_start':
        return {
          id: nextId(),
          level: 'info',
          isRunStart: true,
          text: `开始执行 · env=${evt.env ?? 'test'}`,
        }
      case 'case_start': {
        const id = Number(evt.case_id ?? evt.db_id)
        this.currentCaseId = id > 0 ? id : null
        this.caseSeq += 1
        return this.attachCaseMeta({
          id: nextId(),
          level: 'info',
          isCaseStart: true,
          text: this.formatCaseStartText(evt),
        })
      }
      case 'case_skipped': {
        const id = Number(evt.case_id ?? evt.db_id)
        if (id > 0) this.currentCaseId = id
        return this.attachCaseMeta(
          {
            id: nextId(),
            level: 'warn',
            text: `skipped: ${evt.reason ?? '已跳过'}`,
          },
          { caseStatus: 'skipped' },
        )
      }
      case 'request':
      case 'http_request':
        this.pendingRequest = evt
        return null
      case 'response':
      case 'http_response': {
        const lines = formatHttpLines(this.pendingRequest, evt)
        this.pendingRequest = null
        return this.attachCaseMetaAll(lines)
      }
      case 'http':
      case 'http_done': {
        const lines = formatHttpLines(this.pendingRequest, evt)
        this.pendingRequest = null
        return this.attachCaseMetaAll(lines)
      }
      case 'assert':
      case 'assertion':
        this.lastAssert = evt
        return null
      case 'extract': {
        const vars = evt.vars && typeof evt.vars === 'object' ? JSON.stringify(evt.vars) : ''
        if (!vars) return null
        const ts = formatLogTimestamp(typeof evt.ts === 'string' ? evt.ts : undefined)
        return this.attachCaseMeta(infoLine(ts, `Extracted vars: ${vars}`))
      }
      case 'case_error':
      case 'case_end':
      case 'case_done': {
        const lines: DebugLogLine[] = []
        if (this.pendingRequest) {
          lines.push(
            this.attachCaseMeta({
              id: nextId(),
              level: 'warn',
              text: '（收到 case_end 但未收到 response 事件，请确认执行引擎 SSE 协议）',
            }),
          )
          this.pendingRequest = null
        }
        const st = String(evt.status ?? '').toLowerCase()
        const level: DebugLogLevel =
          st === 'passed' ? 'ok' : st === 'skipped' ? 'warn' : 'error'
        const label = st || 'failed'
        const caseStatus = resolveCaseStatus(st)
        const assertSource = this.lastAssert ?? (st === 'failed' ? evt : null)
        const failureLines = buildAssertFailureLogLines(assertSource)
        this.lastAssert = null
        if (label === 'passed') {
          lines.push(this.attachCaseMeta({ id: nextId(), level, text: label }, { caseStatus }))
        } else if (failureLines.length) {
          lines.push(this.attachCaseMeta({ id: nextId(), level, text: label }, { caseStatus }))
          lines.push(...this.attachCaseMetaAll(failureLines, { caseStatus }))
        } else {
          const detail = pickCaseEndErrorMessage(evt)
          const text =
            st === 'error'
              ? detail
                ? `error — ${detail}`
                : 'error'
              : detail
                ? `${label} — ${detail}`
                : '断言未通过（执行引擎未返回明细，请升级引擎或查看服务端日志）'
          lines.push(this.attachCaseMeta({ id: nextId(), level, text }, { caseStatus }))
        }
        const caseId = Number(evt.case_id ?? evt.db_id)
        if (caseId > 0) this.currentCaseId = caseId
        return lines
      }
      case 'run_end':
      case 'run_done': {
        const finalTotal = countRunEndTotal(evt) || this.caseSeq
        if (finalTotal > 0) this.confirmedTotal = finalTotal
        return {
          id: nextId(),
          level: 'info',
          text: `全部完成：通过 ${evt.passed ?? 0} · 失败 ${evt.failed ?? 0} · 跳过 ${evt.skipped ?? 0} · 错误 ${evt.error ?? 0} · 耗时 ${evt.duration_ms ?? 0}ms`,
        }
      }
      case 'error':
        return {
          id: nextId(),
          level: 'error',
          text: formatBatchDebugErrorMessage(String(evt.message ?? '未知错误')),
        }
      case 'parse_error':
        return { id: nextId(), level: 'error', text: `SSE 解析失败：${pickEventMessage(evt)}` }
      default: {
        const msg = pickEventMessage(evt)
        if (msg) return plainInfoLine(msg)
        const url = evt.url ?? evt.api_url
        const status = evt.status_code ?? evt.status
        if (url && status != null) {
          return formatHttpLines(this.pendingRequest, { ...evt, url, status_code: status })
        }
        if (import.meta.env.DEV && t && t !== 'unknown') {
          return {
            id: nextId(),
            level: 'muted',
            text: `[未映射事件 type=${t}] ${JSON.stringify(evt).slice(0, 400)}`,
          }
        }
        return null
      }
    }
  }
}

export function countRunEndTotal(evt: DebugSseEvent): number {
  return [evt.passed, evt.failed, evt.skipped, evt.error]
    .map((x) => Number(x) || 0)
    .reduce((sum, n) => sum + n, 0)
}

/** run_end 后按实际执行条数统一校正「开始执行」与 [当前/总数] */
export function retagDebugRunProgress(lines: DebugLogLine[], total: number): DebugLogLine[] {
  if (!(total > 0)) return lines
  let seq = 0
  return lines.map((line) => {
    if (line.isRunStart) {
      const envMatch = line.text.match(/env=\S+/)
      const envPart = envMatch ? ` · ${envMatch[0]}` : ''
      return {
        ...line,
        text: `开始执行，共 ${total} 条${envPart}`,
      }
    }
    const isCaseStart =
      line.isCaseStart || /^\[\d+\/\d+\]\s+用例ID/.test(line.text)
    if (!isCaseStart) return line
    seq += 1
    const rest = line.text.replace(/^\[\d+\/\d+\]\s+/, '')
    return { ...line, isCaseStart: true, text: `[${seq}/${total}] ${rest}` }
  })
}

export function createDebugEventFormatter(): DebugEventFormatter {
  return new DebugEventFormatter()
}

/** 按「仅失败 / 精简」筛选批量调试日志行 */
export function filterDebugLogLines(
  lines: DebugLogLine[],
  options: { failedOnly?: boolean; compact?: boolean },
): DebugLogLine[] {
  let out = lines
  if (options.failedOnly) {
    out = out.filter((line) => {
      if (line.caseId == null) return true
      return isUnsuccessfulCaseStatus(line.caseStatus)
    })
  }
  if (options.compact) {
    out = out.filter((line) => !line.compactHidden)
  }
  return out
}

/** case_end 后把同用例较早行也标上状态，便于「仅失败」筛选 */
export function tagDebugLogsCaseStatus(
  lines: DebugLogLine[],
  caseId: number,
  status: DebugCaseStatus,
): DebugLogLine[] {
  if (!(caseId > 0)) return lines
  return lines.map((line) => (line.caseId === caseId ? { ...line, caseStatus: status } : line))
}

/** @deprecated 请使用 createDebugEventFormatter */
export function formatDebugEvent(evt: DebugSseEvent): DebugLogLine | DebugLogLine[] | null {
  return createDebugEventFormatter().format(evt)
}
