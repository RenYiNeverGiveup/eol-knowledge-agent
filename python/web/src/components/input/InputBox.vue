<template>
  <div class="input-area">
    <div class="input-card">
      <!-- 能力 toggles -->
      <div class="capability-row">
        <span
          class="capability-pill"
          :class="{ active: settings.deepThinking }"
          @click="settings.deepThinking = !settings.deepThinking"
        >
          🧠 深度思考
        </span>
        <span
          class="capability-pill"
          :class="{ active: settings.webSearch }"
          @click="settings.webSearch = !settings.webSearch"
        >
          🌐 联网搜索
        </span>
        <span class="capability-pill active" style="cursor: default;">
          📚 {{ currentKbName }}
        </span>
      </div>

      <!-- 附件预览 -->
      <div v-if="upload.attachments.value.length" class="attachment-bar">
        <div
          v-for="(att, i) in upload.attachments.value"
          :key="i"
          class="attachment-chip"
        >
          <span>📎 {{ att.file.name }}</span>
          <span v-if="att.uploading" style="color: var(--text-muted); font-size: 11px;">
            {{ att.progress }}%
          </span>
          <span class="remove" @click="upload.remove(i)">×</span>
        </div>
      </div>

      <!-- 文本输入 -->
      <textarea
        ref="textareaRef"
        v-model="text"
        placeholder="问问知识库里的任何问题…"
        :rows="2"
        @keydown="onKeyDown"
      />

      <div class="input-footer">
        <div class="input-tools">
          <button class="tool-btn" title="上传文件" @click="pickFile">
            📎
            <input
              ref="fileInputRef"
              type="file"
              multiple
              accept=".pdf,.doc,.docx,.xlsx,.xls,.pptx,.ppt,.md,.txt,.markdown,image/*"
              style="display: none;"
              @change="onFilePick"
            />
          </button>
        </div>
        <button
          class="tool-btn send-btn"
          :class="{ 'stop-btn': conv.streaming }"
          :title="conv.streaming ? '停止' : '发送'"
          @click="onSendOrStop"
        >
          <svg v-if="!conv.streaming" width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
            <path d="M2 21l21-9L2 3v7l15 2-15 2z" />
          </svg>
          <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
            <rect x="6" y="6" width="12" height="12" />
          </svg>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, nextTick } from 'vue'
import { useConversationStore } from '@/stores/conversationStore'
import { useSettingsStore } from '@/stores/settingsStore'
import { useKbStore } from '@/stores/kbStore'
import { useUpload } from '@/composables/useUpload'
import { uploadFile } from '@/api/kb'

const conv = useConversationStore()
const settings = useSettingsStore()
const kbStore = useKbStore()

const text = ref('')
const textareaRef = ref<HTMLTextAreaElement | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const upload = useUpload()

const currentKbName = computed(() => {
  const k = kbStore.kbList.find((x) => x.kb_id === settings.currentKbId)
  return k?.name || '默认知识库'
})

function pickFile() {
  fileInputRef.value?.click()
}

function onFilePick(e: Event) {
  const target = e.target as HTMLInputElement
  if (target.files) upload.add(target.files)
  target.value = '' // 允许重复选择同一文件
}

async function onSendOrStop() {
  if (conv.streaming) {
    conv.abort()
    return
  }
  const msg = text.value.trim()
  if (!msg && !upload.attachments.value.length) return

  // 1) 先上传附件
  const atts = upload.attachments.value
  if (atts.length) {
    for (const att of atts) {
      if (att.result || att.uploading) continue
      att.uploading = true
      try {
        const r = await uploadFile(
          settings.currentKbId,
          att.file,
          (p) => {
            att.progress = p
          }
        )
        att.result = r
      } catch (e: any) {
        att.error = e?.response?.data?.detail || e.message
      } finally {
        att.uploading = false
      }
    }
  }

  // 2) 发送消息
  await conv.sendMessage(msg || '请基于我上传的文件回答', settings.currentKbId)

  // 3) 清理
  text.value = ''
  upload.clear()
  await kbStore.fetchAll()
  await kbStore.fetchDocs(settings.currentKbId)
  await nextTick()
  textareaRef.value?.focus()
}

function onKeyDown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    onSendOrStop()
  }
}
</script>