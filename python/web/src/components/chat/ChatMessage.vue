<template>
  <div class="msg-row" :class="message.role">
    <div class="avatar">{{ message.role === 'user' ? 'U' : 'AI' }}</div>
    <div class="bubble">
      <!-- 用户消息 -->
      <template v-if="message.role === 'user'">
        <div>{{ message.content }}</div>
        <div v-if="message.attachments?.length" style="margin-top: 8px;">
          <div
            v-for="(att, i) in message.attachments"
            :key="i"
            class="attachment-chip"
            style="margin-top: 4px;"
          >
            📎 {{ att.title }}
          </div>
        </div>
      </template>
      <!-- 助手消息 -->
      <template v-else>
        <div style="display: flex; gap: 6px; align-items: center; margin-bottom: 6px;">
          <span v-if="message.agent_mode" class="badge" :class="badgeClass(message.agent_mode)">
            {{ badgeText(message.agent_mode) }}
          </span>
          <span v-if="message.error" style="color: var(--danger); font-size: 12px;">
            ⚠ 出错：{{ message.error }}
          </span>
        </div>
        <MarkdownView :source="message.content" />
        <StreamingCaret :visible="!!message.streaming" />
        <div v-if="!message.streaming && message.cited_doc_ids?.length" class="meta-line">
          📑 引用：<span v-for="d in message.cited_doc_ids" :key="d" style="margin-right: 4px;">#{{ d }}</span>
        </div>
        <div v-if="!message.streaming" class="msg-actions">
          <button @click="copyText" title="复制">📋 复制</button>
          <button @click="$emit('regen')" title="重新生成">↻ 重新生成</button>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import MarkdownView from './MarkdownView.vue'
import StreamingCaret from './StreamingCaret.vue'
import type { ChatMessage } from '@/api/types'

defineProps<{ message: ChatMessage }>()
defineEmits<{ (e: 'regen'): void }>()

function badgeText(mode: string) {
  return { kb_rag: '📚 知识库', react: '⚡ ReAct', plan_execute: '📋 Plan' }[mode] || mode
}
function badgeClass(mode: string) {
  return { kb_rag: 'kb', react: 'react', plan_execute: 'plan' }[mode] || 'kb'
}

async function copyText(e: Event) {
  const btn = e.target as HTMLElement
  const row = btn.closest('.msg-row')
  const text = row?.querySelector('.markdown-body')?.textContent || ''
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.error('复制失败')
  }
}
</script>