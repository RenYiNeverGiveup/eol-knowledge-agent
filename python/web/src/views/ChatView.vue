<template>
  <div class="app-shell" :class="{ 'sidebar-collapsed': settings.sidebarCollapsed }">
    <SideBar class="sidebar-area" />
    <TopBar class="topbar-area" />
    <div class="main-area">
      <div class="chat-scroll" id="chat-scroll" ref="scrollRef">
        <div class="chat-container">
          <!-- 空状态 -->
          <div v-if="!hasMessages" class="empty-state">
            <div class="emoji">💬</div>
            <div class="title">你好，我是 eol 知识库助手</div>
            <div class="subtitle">
              基于企业内部知识库问答，支持文件上传、自定义知识库、流式输出
            </div>
            <div class="quick-chips">
              <span class="quick-chip" @click="quickAsk('查询我的年假还剩几天')">📅 查 HR 政策</span>
              <span class="quick-chip" @click="quickAsk('帮我算一下 365*24')">📊 算 365×24</span>
              <span class="quick-chip" @click="quickAsk('介绍 eol-knowledge-agent')">📚 项目介绍</span>
              <span class="quick-chip" @click="quickAsk('现在的北京时间几点')">⏰ 当前时间</span>
            </div>
          </div>
          <!-- 消息列表 -->
          <ChatMessage
            v-for="msg in messages"
            :key="msg.id"
            :message="msg"
          />
        </div>
      </div>
      <InputBox />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import SideBar from '@/components/layout/SideBar.vue'
import TopBar from '@/components/layout/TopBar.vue'
import ChatMessage from '@/components/chat/ChatMessage.vue'
import InputBox from '@/components/input/InputBox.vue'
import { useConversationStore } from '@/stores/conversationStore'
import { useSettingsStore } from '@/stores/settingsStore'

const convStore = useConversationStore()
const settings = useSettingsStore()
const messages = computed(() => convStore.activeConv?.messages || [])
const hasMessages = computed(() => messages.value.length > 0)
const scrollRef = ref<HTMLElement | null>(null)

function quickAsk(q: string) {
  convStore.sendMessage(q, settings.currentKbId)
}

// 消息变化时滚动
watch(
  () => messages.value.map((m) => m.content.length).join(','),
  () => {
    nextTick(() => {
      const el = document.getElementById('chat-scroll')
      el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
    })
  }
)
</script>

<style>
@import '@/styles/tokens.css';
@import '@/styles/doubao.css';
</style>