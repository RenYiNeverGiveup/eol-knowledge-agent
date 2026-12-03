/**
 * API 类型定义（与后端 Pydantic 模型镜像）
 */

export interface KbInfo {
  kb_id: string
  name: string
  description: string
  doc_count: number
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface DocumentInfo {
  doc_id: number
  kb_id: string
  title: string
  source: string
  mime_type: string
  chunk_count: number
  created_at: string
}

export interface UploadResponse {
  ok: boolean
  doc_id: number
  kb_id: string
  title: string
  chunks: number
  mime_type: string
  error?: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  agent_mode?: 'kb_rag' | 'react' | 'plan_execute'
  cited_doc_ids?: number[]
  streaming?: boolean
  error?: string
  attachments?: Attachment[]
  created_at: number
}

export interface Attachment {
  doc_id: number
  kb_id: string
  title: string
  mime_type: string
}

export interface Conversation {
  id: string
  title: string
  messages: ChatMessage[]
  created_at: number
  updated_at: number
  kb_id: string
}

export interface ChatStreamRequest {
  user_id: number
  query: string
  thread_id?: string
  chat_history?: any[]
  force_mode?: 'kb_rag' | 'react' | 'plan_execute'
  kb_id?: string
}