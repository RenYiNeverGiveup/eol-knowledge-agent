/**
 * Chat 流式 API（SSE）
 *
 * 使用 fetch + ReadableStream 解析 SSE 帧，支持 POST body。
 */
import type { ChatStreamRequest } from './types'

export interface StreamCallbacks {
  onMeta?: (meta: { agent_mode: string; cited_doc_ids: number[] }) => void
  onToken?: (token: string) => void
  onStep?: (step: any) => void
  onError?: (err: string) => void
  onDone?: (info: { agent_mode: string; cited_doc_ids: number[]; total_chars: number }) => void
}

export async function streamChat(
  req: ChatStreamRequest,
  cb: StreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const resp = await fetch('/agent/chat/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
    signal
  })
  if (!resp.ok || !resp.body) {
    throw new Error(`HTTP ${resp.status}`)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    // 解析 SSE 帧（以 \n\n 分隔）
    const frames = buffer.split('\n\n')
    buffer = frames.pop() || ''
    for (const frame of frames) {
      if (!frame.trim()) continue
      const lines = frame.split('\n')
      let event = 'message'
      let data = ''
      for (const line of lines) {
        if (line.startsWith('event:')) {
          event = line.slice(6).trim()
        } else if (line.startsWith('data:')) {
          data += line.slice(5).trim()
        }
      }
      if (event === '[DONE]') continue
      try {
        const payload = data ? JSON.parse(data) : {}
        if (event === 'meta' && cb.onMeta) {
          cb.onMeta(payload)
        } else if (event === 'token' && cb.onToken) {
          cb.onToken(payload.token || '')
        } else if (event === 'step' && cb.onStep) {
          cb.onStep(payload)
        } else if (event === 'error' && cb.onError) {
          cb.onError(payload.error || 'unknown error')
        } else if (event === 'done' && cb.onDone) {
          cb.onDone(payload)
        }
      } catch (e) {
        console.warn('[streamChat] 帧解析失败:', frame, e)
      }
    }
  }
}