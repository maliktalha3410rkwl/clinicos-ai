const ORIGIN = (import.meta.env.VITE_API_ORIGIN || '').replace(/\/+$/, '')
const API = (import.meta.env.VITE_API_URL || (ORIGIN ? `${ORIGIN}/api/v1` : 'http://127.0.0.1:8000/api/v1')).replace(/\/+$/, '')

export type ApiError = {
  error?: { message?: string }
  detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>
  message?: string
}

function endpoint(path: string): string {
  return `${API}/${path.replace(/^\/+/, '')}`
}

function validationMessage(detail: ApiError['detail']): string | undefined {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      const field = item.loc?.filter((part) => part !== 'body').join('.')
      return field ? `${field}: ${item.msg || 'Invalid value'}` : item.msg || 'Invalid value'
    }).join('; ')
  }
  return undefined
}

async function readPayload(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined
  const text = await response.text()
  if (!text) return undefined
  try { return JSON.parse(text) as unknown } catch { return text }
}

function requestHeaders(options: RequestInit, token?: string): Headers {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) {
    if (options.body instanceof URLSearchParams) headers.set('Content-Type', 'application/x-www-form-urlencoded;charset=UTF-8')
    else if (!(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  }
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return headers
}

let refreshInFlight: Promise<string | null> | null = null

async function performTokenRefresh(): Promise<string | null> {
  const refreshToken = sessionStorage.getItem('clinicos_refresh_token')
  if (!refreshToken) return null
  try {
    const response = await fetch(endpoint('/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    })
    const payload = await readPayload(response) as { access_token?: string; refresh_token?: string } | undefined
    if (!response.ok || !payload?.access_token || !payload.refresh_token) throw new Error('Session expired')
    sessionStorage.setItem('clinicos_access_token', payload.access_token)
    sessionStorage.setItem('clinicos_refresh_token', payload.refresh_token)
    return payload.access_token
  } catch {
    sessionStorage.removeItem('clinicos_access_token')
    sessionStorage.removeItem('clinicos_refresh_token')
    return null
  }
}

function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = performTokenRefresh().finally(() => { refreshInFlight = null })
  }
  return refreshInFlight
}

export async function authenticatedFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const url = endpoint(path)
  const isAuthRequest = /^\/?auth\/(token|refresh)$/.test(path)
  let token = sessionStorage.getItem('clinicos_access_token') || undefined
  let response: Response

  try {
    response = await fetch(url, { ...options, headers: requestHeaders(options, token) })
  } catch {
    throw new Error(`Cannot connect to ClinicOS API at ${API}. Start FastAPI and check VITE_API_URL.`)
  }

  if (response.status === 401 && !isAuthRequest && token) {
    const refreshed = await refreshAccessToken()
    if (refreshed) {
      token = refreshed
      try {
        response = await fetch(url, { ...options, headers: requestHeaders(options, token) })
      } catch {
        throw new Error(`Cannot reconnect to ClinicOS API at ${API}.`)
      }
    } else {
      sessionStorage.removeItem('clinicos_access_token')
      sessionStorage.removeItem('clinicos_refresh_token')
      window.dispatchEvent(new Event('clinicos:auth-expired'))
    }
  }

  if (response.status === 401 && !isAuthRequest) {
    sessionStorage.removeItem('clinicos_access_token')
    sessionStorage.removeItem('clinicos_refresh_token')
    window.dispatchEvent(new Event('clinicos:auth-expired'))
  }
  return response
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await authenticatedFetch(path, options)
  if (response.status === 204) return undefined as T
  const payload = await readPayload(response)
  if (!response.ok) {
    const errorPayload = (payload && typeof payload === 'object' ? payload : {}) as ApiError
    const message = errorPayload.error?.message || validationMessage(errorPayload.detail) || errorPayload.message
    throw new Error(message || (typeof payload === 'string' ? payload : `Request failed (${response.status})`))
  }
  return payload as T
}

export const get = <T>(path: string) => api<T>(path)
export const post = <T>(path: string, body: unknown) => api<T>(path, { method: 'POST', body: JSON.stringify(body) })
export const patch = <T>(path: string, body: unknown) => api<T>(path, { method: 'PATCH', body: JSON.stringify(body) })
export const put = <T>(path: string, body: unknown) => api<T>(path, { method: 'PUT', body: JSON.stringify(body) })
export const apiBaseUrl = API
