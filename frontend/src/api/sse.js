const SEPARATOR = /\r?\n\r?\n/

/**
 * 解析 text/event-stream 文本块。后端每次发送 event + data + 空行。
 * 对跨网络分片、CRLF 和多行 data 都做了兼容。
 */
export function createSseParser(onEvent) {
  let buffer = ''

  function emit(block) {
    if (!block.trim()) return

    let eventName = 'message'
    const dataLines = []

    for (const rawLine of block.split(/\r?\n/)) {
      if (!rawLine || rawLine.startsWith(':')) continue
      const colonIndex = rawLine.indexOf(':')
      const field = colonIndex === -1 ? rawLine : rawLine.slice(0, colonIndex)
      let value = colonIndex === -1 ? '' : rawLine.slice(colonIndex + 1)
      if (value.startsWith(' ')) value = value.slice(1)

      if (field === 'event') {
        eventName = value || 'message'
      } else if (field === 'data') {
        dataLines.push(value)
      }
    }

    if (!dataLines.length) return

    const rawData = dataLines.join('\n')
    let data = rawData
    try {
      data = rawData === '' ? null : JSON.parse(rawData)
    } catch {
      data = { raw: rawData }
    }
    onEvent?.(eventName, data)
  }

  return {
    push(chunk) {
      if (!chunk) return
      buffer += chunk
      let match = SEPARATOR.exec(buffer)
      while (match) {
        const block = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        emit(block)
        match = SEPARATOR.exec(buffer)
      }
    },
    finish() {
      if (buffer.trim()) emit(buffer)
      buffer = ''
    },
  }
}
