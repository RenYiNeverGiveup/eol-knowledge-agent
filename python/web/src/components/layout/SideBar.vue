<template>
  <div class="sidebar-area">
    <div class="sidebar-header">
      <button class="new-chat-btn" @click="onNewChat">
        <span style="font-size: 16px;">+</span>
        <span>新建对话</span>
      </button>
      <button class="collapse-btn" @click="settings.toggleSidebar()" title="折叠侧栏">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M15 18l-6-6 6-6" />
        </svg>
      </button>
    </div>
    <div class="sidebar-content">
      <!-- 会话列表 -->
      <div class="section">
        <div class="section-title">最近对话</div>
        <div
          v-for="conv in conversations"
          :key="conv.id"
          class="conversation-item"
          :class="{ active: conv.id === activeId }"
          @click="convStore.selectConversation(conv.id)"
        >
          <span class="title">{{ conv.title || '新对话' }}</span>
          <div class="actions">
            <button
              class="tool-btn"
              style="width: 22px; height: 22px; font-size: 12px;"
              title="删除"
              @click.stop="onDeleteConv(conv.id)"
            >
              ×
            </button>
          </div>
        </div>
      </div>

      <!-- KB 列表 -->
      <div class="section">
        <div class="section-title" style="display: flex; justify-content: space-between; align-items: center;">
          <span>知识库</span>
          <button
            class="tool-btn"
            style="width: 22px; height: 22px; font-size: 14px;"
            title="新建知识库"
            @click="showCreateKb = true"
          >
            +
          </button>
        </div>
        <div
          v-for="kb in kbStore.kbList"
          :key="kb.kb_id"
          class="kb-item"
          :class="{ active: kb.kb_id === settings.currentKbId }"
          @click="onSelectKb(kb.kb_id)"
        >
          <span class="kb-name">📚 {{ kb.name }}</span>
          <span class="kb-count">{{ kb.doc_count }}</span>
        </div>
      </div>

      <!-- 当前 KB 文档 -->
      <div v-if="kbStore.currentDocs.length" class="section">
        <div class="section-title">当前知识库文档</div>
        <div class="doc-list">
          <div
            v-for="doc in kbStore.currentDocs"
            :key="doc.doc_id"
            class="doc-item"
          >
            <span class="doc-name" :title="doc.title">📄 {{ doc.title }}</span>
            <span class="doc-del" @click="onDeleteDoc(doc.doc_id)">删除</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 新建 KB 对话框 -->
    <el-dialog v-model="showCreateKb" title="新建知识库" width="420px">
      <el-form @submit.prevent="onCreateKb">
        <el-form-item label="知识库名称">
          <el-input v-model="newKbName" placeholder="例如：产品手册" />
        </el-form-item>
        <el-form-item label="描述（可选）">
          <el-input v-model="newKbDesc" type="textarea" :rows="2" placeholder="一句话说明" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreateKb = false">取消</el-button>
        <el-button type="primary" @click="onCreateKb">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useConversationStore } from '@/stores/conversationStore'
import { useKbStore } from '@/stores/kbStore'
import { useSettingsStore } from '@/stores/settingsStore'
import { ElMessageBox } from 'element-plus'

const convStore = useConversationStore()
const kbStore = useKbStore()
const settings = useSettingsStore()

const conversations = convStore.conversations
const activeId = convStore.activeId

const showCreateKb = ref(false)
const newKbName = ref('')
const newKbDesc = ref('')

function onNewChat() {
  convStore.newConversation(settings.currentKbId)
}

async function onDeleteConv(id: string) {
  try {
    await ElMessageBox.confirm('确认删除该对话？', '提示', { type: 'warning' })
    convStore.deleteConversation(id)
  } catch {
    /* cancel */
  }
}

function onSelectKb(kbId: string) {
  settings.currentKbId = kbId
  kbStore.selectKb(kbId)
}

async function onCreateKb() {
  if (!newKbName.value.trim()) return
  const kb = await kbStore.create(newKbName.value.trim(), newKbDesc.value.trim())
  if (kb) {
    showCreateKb.value = false
    newKbName.value = ''
    newKbDesc.value = ''
  }
}

async function onDeleteDoc(docId: number) {
  try {
    await ElMessageBox.confirm('确认删除该文档？', '提示', { type: 'warning' })
    await kbStore.removeDoc(settings.currentKbId, docId)
  } catch {
    /* cancel */
  }
}

onMounted(async () => {
  await kbStore.fetchAll()
  await kbStore.fetchDocs(settings.currentKbId)
})
</script>