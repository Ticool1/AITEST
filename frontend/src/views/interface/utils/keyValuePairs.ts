export type KeyValueRow = {
  id: string
  key: string
  value: string
}

let _kvSeq = 0

export const newKvRow = (key = '', value = ''): KeyValueRow => ({
  id: `kv-${Date.now()}-${++_kvSeq}`,
  key,
  value,
})

export const rowsToObject = (rows: KeyValueRow[]): Record<string, string> => {
  const out: Record<string, string> = {}
  for (const row of rows) {
    const k = row.key.trim()
    if (!k) continue
    const existing = Object.keys(out).find((key) => key.toLowerCase() === k.toLowerCase())
    if (existing) delete out[existing]
    out[k] = row.value ?? ''
  }
  return out
}

export const objectToRows = (obj: Record<string, string> | null | undefined): KeyValueRow[] => {
  if (!obj || typeof obj !== 'object') return []
  return Object.entries(obj).map(([key, value]) => newKvRow(key, String(value ?? '')))
}

export const parseHeadersJson = (raw: string): KeyValueRow[] => {
  const text = (raw || '').trim()
  if (!text) return []
  try {
    const parsed = JSON.parse(text) as unknown
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return objectToRows(parsed as Record<string, string>)
    }
  } catch {
    /* fall through */
  }
  return []
}

export const serializeHeadersRows = (rows: KeyValueRow[]): string => {
  const obj = rowsToObject(rows)
  return Object.keys(obj).length ? JSON.stringify(obj, null, 2) : '{}'
}

export const BODY_TYPE_OPTIONS = [
  { value: 'none', label: 'none' },
  { value: 'json', label: 'JSON' },
  { value: 'form-urlencoded', label: 'x-www-form-urlencoded' },
  { value: 'form-data', label: 'form-data' },
  { value: 'text', label: 'Text' },
] as const

export type BodyType = (typeof BODY_TYPE_OPTIONS)[number]['value']

export const defaultBodyType = (): BodyType => 'json'

export const formBodyFromRows = (rows: KeyValueRow[]): string => {
  const obj = rowsToObject(rows)
  return JSON.stringify(obj, null, 2)
}

export const rowsFromFormBody = (raw: string): KeyValueRow[] => {
  const text = (raw || '').trim()
  if (!text) return [newKvRow()]
  try {
    const parsed = JSON.parse(text) as unknown
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      const rows = objectToRows(parsed as Record<string, string>)
      return rows.length ? rows : [newKvRow()]
    }
  } catch {
    /* ignore */
  }
  return [newKvRow()]
}
