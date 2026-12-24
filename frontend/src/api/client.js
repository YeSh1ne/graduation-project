import { getStoredToken } from './storage'

export const API_BASE = (import.meta.env.VITE_API_BASE || '/api/v1').replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message, status = 0, code = 0, traceId = '', data = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.traceId = traceId
    this.data = data
  }
}

export function buildQuery(params = {}) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  const query = search.toString()
  return query ? `?${query}` : ''
}

export async function request(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData
  if (body !== undefined && !isFormData) headers['Content-Type'] = 'application/json'

  const token = getStoredToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body:
        body === undefined
          ? undefined
          : isFormData
            ? body
            : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError('无法连接后端服务，请确认 FastAPI 已在 8000 端口启动。', 0, 0, '')
  }

  const text = await response.text()
  let payload = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      if (response.ok) {
        throw new ApiError(
          '后端返回了无法解析的响应。',
          response.status,
          0,
          response.headers.get('X-Trace-Id') || '',
        )
      }
    }
  }

  if (!response.ok) {
    throw new ApiError(
      payload?.message || `请求失败（HTTP ${response.status}）`,
      response.status,
      payload?.code ?? response.status,
      payload?.trace_id || response.headers.get('X-Trace-Id') || '',
      payload?.data ?? null,
    )
  }

  if (!payload) return null
  return payload.data
}
