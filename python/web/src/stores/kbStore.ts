/**
 * KB 仓库 store
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as kbApi from '@/api/kb'
import type { DocumentInfo, KbInfo } from '@/api/types'
import { ElMessage } from 'element-plus'

export const useKbStore = defineStore('kb', () => {
  const kbList = ref<KbInfo[]>([])
  const currentKbId = ref<string>('default')
  const currentDocs = ref<DocumentInfo[]>([])
  const loading = ref(false)

  async function fetchAll() {
    loading.value = true
    try {
      kbList.value = await kbApi.listKBs()
      // 确保 default 始终在首位
      kbList.value.sort((a, b) => {
        if (a.kb_id === 'default') return -1
        if (b.kb_id === 'default') return 1
        return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
      })
    } catch (e: any) {
      ElMessage.error('加载知识库失败：' + (e.message || e))
    } finally {
      loading.value = false
    }
  }

  async function create(name: string, description = '') {
    try {
      const kb = await kbApi.createKB(name, description)
      ElMessage.success(`已创建知识库「${kb.name}」`)
      await fetchAll()
      return kb
    } catch (e: any) {
      const msg = e?.response?.data?.detail || e.message
      ElMessage.error('创建失败：' + msg)
      return null
    }
  }

  async function remove(kbId: string) {
    if (kbId === 'default') {
      ElMessage.warning('默认知识库不可删除')
      return false
    }
    try {
      const r = await kbApi.deleteKB(kbId)
      ElMessage.success(`已删除知识库（${r.deleted_docs} 篇文档）`)
      if (currentKbId.value === kbId) currentKbId.value = 'default'
      await fetchAll()
      return true
    } catch (e: any) {
      ElMessage.error('删除失败：' + (e.message || e))
      return false
    }
  }

  async function fetchDocs(kbId: string) {
    try {
      currentDocs.value = await kbApi.listDocuments(kbId)
    } catch (e: any) {
      ElMessage.error('加载文档失败：' + (e.message || e))
    }
  }

  async function removeDoc(kbId: string, docId: number) {
    try {
      await kbApi.deleteDocument(kbId, docId)
      ElMessage.success('已删除文档')
      await fetchDocs(kbId)
      await fetchAll()
    } catch (e: any) {
      ElMessage.error('删除文档失败：' + (e.message || e))
    }
  }

  function selectKb(kbId: string) {
    currentKbId.value = kbId
    fetchDocs(kbId)
  }

  return {
    kbList,
    currentKbId,
    currentDocs,
    loading,
    fetchAll,
    create,
    remove,
    fetchDocs,
    removeDoc,
    selectKb
  }
})