import { watch } from 'vue'
import { useSession } from '../stores/session'
import { t } from '../i18n'
import type { LoginResponse } from './types'

/** 带 HTTP 状态码的接口错误；status 为 0 表示网络不可达 */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
  }
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return t('errors.generic')
}

type QueryValue = string | number | boolean | null | undefined
type QueryParams = Record<string, QueryValue>

interface RequestOptions {
  responseType?: 'blob'
  signal?: AbortSignal
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  query?: QueryParams
  body?: unknown
  /** 匿名请求：不附带 Authorization，401 也不触发会话过期处理 */
  anonymous?: boolean
}

function buildUrl(path: string, query?: QueryParams): string {
  let url = `/api/v1${path}`
  if (query) {
    const search = new URLSearchParams()
    for (const [key, value] of Object.entries(query)) {
      if (value === null || value === undefined || value === '') continue
      search.set(key, String(value))
    }
    const queryString = search.toString()
    if (queryString) url += `?${queryString}`
  }
  return url
}

function extractDetail(payload: unknown, response: Response): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail
    if (typeof detail === 'string' && detail) return detail
    if (Array.isArray(detail)) {
      const parts = detail.map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          const entry = item as { msg?: unknown; loc?: unknown }
          const message = typeof entry.msg === 'string' ? entry.msg : String(entry.msg)
          if (Array.isArray(entry.loc) && entry.loc.length > 1) {
            return `${entry.loc.slice(1).join('.')}: ${message}`
          }
          return message
        }
        return String(item)
      })
      const joined = parts.join(t('errors.detailSeparator'))
      if (joined) return joined
    }
  }
  return t('errors.requestFailed', { status: response.status })
}

const session = useSession()
let accountRequests = new AbortController()
let refreshInFlight: Promise<boolean> | null = null

// 切换账户或登出时，旧请求及其重试不能再使用新会话。
watch(
  () => session.user.value?.id,
  () => {
    accountRequests.abort(new DOMException(t('errors.sessionChanged'), 'AbortError'))
    accountRequests = new AbortController()
    refreshInFlight = null
  },
  { flush: 'sync' },
)

async function executeRequest<T>(path: string, options: RequestOptions, signal?: AbortSignal): Promise<T> {
  if (options.signal) {
    signal = signal ? AbortSignal.any([signal, options.signal]) : options.signal
  }
  const headers: Record<string, string> = {}
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  const token = session.token.value
  if (!options.anonymous && token) headers['Authorization'] = `Bearer ${token}`

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      signal,
      method: options.method ?? 'GET',
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
  } catch {
    signal?.throwIfAborted()
    throw new ApiError(0, t('errors.network'))
  }

  signal?.throwIfAborted()
  if (response.status === 204) return undefined as T

  if (response.ok && options.responseType === 'blob') {
    const blob = await response.blob()
    signal?.throwIfAborted()
    return blob as T
  }

  let payload: unknown = null
  const text = await response.text()
  signal?.throwIfAborted()
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = null
    }
  }

  if (!response.ok) throw new ApiError(response.status, extractDetail(payload, response))
  return (payload ?? undefined) as T
}

/** 同一账户并发的多个 401 共享同一次刷新，避免刷新令牌被重复消费 */
function refreshSession(signal: AbortSignal): Promise<boolean> {
  refreshInFlight ??= (async () => {
    const refreshToken = session.refreshToken.value
    if (!refreshToken) return false
    try {
      const result = await executeRequest<LoginResponse>(
        '/auth/refresh',
        { method: 'POST', body: { refresh_token: refreshToken }, anonymous: true },
        signal,
      )
      session.setTokens(result.access_token, result.expires_at, result.refresh_token, result.refresh_expires_at)
      return true
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error
      // 刷新令牌可能已被其他标签页轮换：若存储中已有新令牌则采纳，避免误登出
      return session.adoptStoredTokensIfChanged()
    }
  })().finally(() => {
    if (!signal.aborted) refreshInFlight = null
  })
  return refreshInFlight
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  if (options.anonymous) return executeRequest<T>(path, options)

  const { signal } = accountRequests
  try {
    return await executeRequest<T>(path, options, signal)
  } catch (error) {
    if ((error as ApiError).status !== 401) throw error

    const refreshed = await refreshSession(signal)
    signal.throwIfAborted()
    if (!refreshed) {
      session.handleUnauthorized()
      throw error
    }
    try {
      return await executeRequest<T>(path, options, signal)
    } catch (retryError) {
      if ((retryError as ApiError).status === 401) session.handleUnauthorized()
      throw retryError
    }
  }
}
