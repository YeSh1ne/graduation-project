import { API_BASE, ApiError } from './client'
import { createSseParser } from './sse'
import { getStoredToken } from './storage'

export async function streamChat(payload, { signal, onEvent } = {}) {
  const headers = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  }
  const token = getStoredToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(`${API_BASE}/chat/stream`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError('无法连接后端服务，请确认 FastAPI 已在 8000 端口启动。', 0, 0, '')
  }

  const contentType = response.headers.get('content-type') || ''
  if (!response.ok || !contentType.includes('text/event-stream')) {
    let body = null
    try {
      body = await response.json()
    } catch {
      // 非 JSON 错误响应，使用默认错误文案。
    }
    const message =
      body?.message || (response.ok ? '后端返回了非流式响应。' : `请求失败（HTTP ${response.status}）`)
    throw new ApiError(
      message,
      response.status,
      body?.code ?? response.status,
      body?.trace_id || response.headers.get('X-Trace-Id') || '',
      body?.data ?? null,
    )
  }

  if (!response.body) {
    throw new ApiError('当前浏览器不支持流式响应。', 0, 0, '')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  const parser = createSseParser((event, data) => onEvent?.(event, data))

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      parser.push(decoder.decode(value, { stream: true }))
    }
    parser.push(decoder.decode())
    parser.finish()
  } finally {
    try {
      reader.releaseLock()
    } catch {
      // 忽略释放锁失败。
    }
  }
}
