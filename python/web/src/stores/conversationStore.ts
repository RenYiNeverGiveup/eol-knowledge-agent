/**
 * 会话 store（含消息流 + 流式状态）
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { streamChat } from '@/api/chat'
import type { ChatMessage, Conversation } from '@/api/types'

const STORAGE_KEY = 'eol-conversations-v1'

function genId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

export const useConversationStore = defineStore('conversation', () => {
  // 从 localStorage 恢复
  let initialConvs: Conversation[] = []
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) initialConvs = JSON.parse(raw)
  } catch {
    /* ignore */
  }
  if (initialConvs.length === 0) {
    initialConvs = [
      {
        id: genId('c'),
        title: '新对话',
        messages: [],
        created_at: Date.now(),
        updated_at: Date.now(),
        kb_id: 'default'
      }
    ]
  }

  const conversations = ref<Conversation[]>(initialConvs)
  const activeId = ref<string>(initialConvs[0]?.id || genId('c'))
  const streaming = ref(false)
  const streamController = ref<AbortController | null>(null)

  const activeConv = computed(() =>
    conversations.value.find((c) => c.id === activeId.value)
  )

  function persist() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations.value))
    } catch {
      /* ignore */
    }
  }

  function newConversation(kbId = 'default') {
    const conv: Conversation = {
      id: genId('c'),
      title: '新对话',
      messages: [],
      created_at: Date.now(),
      updated_at: Date.now(),
      kb_id: kbId
    }
    conversations.value.unshift(conv)
    activeId.value = conv.id
    persist()
    return conv
  }

  function selectConversation(id: string) {
    activeId.value = id
  }

  function deleteConversation(id: string) {
    const idx = conversations.value.findIndex((c) => c.id === id)
    if (idx >= 0) conversations.value.splice(idx, 1)
    if (conversations.value.length === 0) {
      newConversation()
    } else if (activeId.value === id) {
      activeId.value = conversations.value[0].id
    }
    persist()
  }

  function appendUserMessage(text: string) {
    const conv = activeConv.value
    if (!conv) return null
    const msg: ChatMessage = {
      id: genId('m'),
      role: 'user',
      content: text,
      created_at: Date.now()
    }
    conv.messages.push(msg)
    conv.updated_at = Date.now()
    // 自动以首条 user 消息命名
    if (conv.title === '新对话' && text) {
      conv.title = text.slice(0, 20) + (text.length > 20 ? '…' : '')
    }
    persist()
    return msg
  }

  function appendAssistantPlaceholder(): ChatMessage {
    const conv = activeConv.value
    if (!conv) throw new Error('no active conversation')
    const msg: ChatMessage = {
      id: genId('m'),
      role: 'assistant',
      content: '',
      streaming: true,
      agent_mode: 'kb_rag',
      cited_doc_ids: [],
      created_at: Date.now()
    }
    conv.messages.push(msg)
    persist()
    return msg
  }

  function appendToken(msgId: string, token: string) {
    const conv = activeConv.value
    if (!conv) return
    const msg = conv.messages.find((m) => m.id === msgId)
    if (msg) {
      msg.content += token
      conv.updated_at = Date.now()
    }
  }

  function finalizeMessage(
    msgId: string,
    info: { agent_mode?: string; cited_doc_ids?: number[]; error?: string }
  ) {
    const conv = activeConv.value
    if (!conv) return
    const msg = conv.messages.find((m) => m.id === msgId)
    if (msg) {
      msg.streaming = false
      msg.agent_mode = (info.agent_mode as any) || msg.agent_mode
      msg.cited_doc_ids = info.cited_doc_ids || msg.cited_doc_ids
      if (info.error) msg.error = info.error
      persist()
    }
  }

  async function sendMessage(text: string, kbId: string) {
    if (streaming.value) return
    if (!text.trim()) return

    const userMsg = appendUserMessage(text)
    if (!userMsg) return
    const assistantMsg = appendAssistantPlaceholder()

    streaming.value = true
    const ctrl = new AbortController()
    streamController.value = ctrl

    try {
      await streamChat(
        {
          user_id: 1,
          query: text,
          thread_id: activeConv.value?.id,
          kb_id: kbId,
          force_mode: 'kb_rag' // 由后端 Router 决策即可
        },
        {
          onMeta: (meta) => {
            assistantMsg.agent_mode = meta.agent_mode as any
            assistantMsg.cited_doc_ids = meta.cited_doc_ids
          },
          onToken: (tok) => {
            appendToken(assistantMsg.id, tok)
          },
          onError: (err) => {
            finalizeMessage(assistantMsg.id, { error: err })
          },
          onDone: (info) => {
            finalizeMessage(assistantMsg.id, {
              agent_mode: info.agent_mode,
              cited_doc_ids: info.cited_doc_ids
            })
          }
        },
        ctrl.signal
      )
    } catch (e: any) {
      if (e.name === 'AbortError') {
        finalizeMessage(assistantMsg.id, { agent_mode: assistantMsg.agent_mode })
      } else {
        finalizeMessage(assistantMsg.id, { error: e.message || String(e) })
      }
    } finally {
      streaming.value = false
      streamController.value = null
      // 滚动到底部
      requestAnimationFrame(() => {
        const el = document.getElementById('chat-scroll')
        el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
      })
    }
  }

  function abort() {
    streamController.value?.abort()
  }

  return {
    conversations,
    activeId,
    activeConv,
    streaming,
    newConversation,
    selectConversation,
    deleteConversation,
    sendMessage,
    abort
  }
})