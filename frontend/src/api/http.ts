import axios from 'axios'
import { apiBaseURL } from '../config/api'

const http = axios.create({ baseURL: apiBaseURL })

/** Prefer DRF `message` / `detail`, then network / status hints for toasts. */
export function apiErrorMessage(err: unknown, fallback = '请求失败'): string {
  const e = err as {
    message?: string
    code?: string
    response?: { status?: number; data?: unknown }
  }
  const data = e?.response?.data
  if (typeof data === 'string' && data.trim()) {
    if (/Error occurred while trying to proxy|ECONNREFUSED|ECONNRESET|socket hang up/i.test(data)) {
      return '无法连接后端（请确认控制面 :8000 已启动）'
    }
  }
  const rawMsg =
    data && typeof data === 'object' && data !== null && 'message' in data
      ? (data as { message?: unknown }).message
      : undefined
  if (typeof rawMsg === 'string' && rawMsg.trim()) return rawMsg.trim()

  const detail =
    data && typeof data === 'object' && data !== null && 'detail' in data
      ? (data as { detail?: unknown }).detail
      : undefined
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((x) => (typeof x === 'string' ? x : JSON.stringify(x)))
      .filter(Boolean)
      .join('; ')
  }

  if (!e?.response) {
    if (e?.message === 'Network Error' || e?.code === 'ERR_NETWORK') {
      return '无法连接后端（请确认控制面 :8000 已启动）'
    }
    return (e?.message || '').trim() || fallback
  }

  const status = e.response.status
  if (status === 401) return '未登录或登录已过期，请重新登录'
  if (status === 403) return '无权限'
  if (status === 404) return '资源不存在'
  if (status && status >= 500) {
    if (/status code 5\d\d/i.test(e?.message || '')) {
      return '无法连接后端或服务器错误（请确认控制面 :8000 已启动）'
    }
    return `服务器错误 (${status})`
  }
  return (e?.message || '').trim() || fallback
}

/** 仅登录接口不带 token；/auth/me 需要 Bearer */
const PUBLIC_AUTH_PREFIXES = [
  '/api/v1/auth/admin-login',
  '/api/v1/auth/lark/start',
  '/api/v1/auth/lark/poll',
]

function requestPath(url: string): string {
  if (!url) return ''
  if (url.startsWith('http://') || url.startsWith('https://')) {
    try {
      return new URL(url).pathname
    } catch {
      return url
    }
  }
  return url.split('?')[0] || url
}

function clearAuthorization(headers: unknown) {
  if (!headers || typeof headers !== 'object') return
  const h = headers as { Authorization?: unknown; delete?: (key: string) => void }
  if (typeof h.delete === 'function') {
    h.delete('Authorization')
    return
  }
  if ('Authorization' in h) delete h.Authorization
}

http.interceptors.request.use((cfg) => {
  const path = requestPath(cfg.url || '')
  const token = localStorage.getItem('token')
  const isPublicAuth = PUBLIC_AUTH_PREFIXES.some((prefix) => path.startsWith(prefix))
  if (isPublicAuth) {
    clearAuthorization(cfg.headers)
    return cfg
  }
  if (token) cfg.headers.Authorization = `Bearer ${token}`
  return cfg
})

http.interceptors.response.use(
  (res) => res,
  (err) => {
    const status = err?.response?.status
    const path = requestPath(err?.config?.url || '')
    const isPublicAuth = PUBLIC_AUTH_PREFIXES.some((prefix) => path.startsWith(prefix))
    if (status === 401 && !isPublicAuth) {
      localStorage.removeItem('token')
      const here = window.location.pathname + window.location.search
      if (!window.location.pathname.startsWith('/login')) {
        window.location.href = `/login?next=${encodeURIComponent(here || '/home')}`
      }
    }
    return Promise.reject(err)
  },
)

export default http
