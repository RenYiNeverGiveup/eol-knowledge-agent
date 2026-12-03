/**
 * 文件上传 composable
 */
import { ref } from 'vue'
import { uploadFile } from '@/api/kb'
import { ElMessage } from 'element-plus'
import type { UploadResponse } from '@/api/types'

export interface UploadAttachment {
  file: File
  uploading: boolean
  progress: number
  result?: UploadResponse
  error?: string
}

export function useUpload() {
  const attachments = ref<UploadAttachment[]>([])

  function add(files: FileList | File[]) {
    for (const f of Array.from(files)) {
      if (attachments.value.find((a) => a.file.name === f.name && a.file.size === f.size)) continue
      attachments.value.push({
        file: f,
        uploading: false,
        progress: 0
      })
    }
  }

  function remove(idx: number) {
    attachments.value.splice(idx, 1)
  }

  function clear() {
    attachments.value = []
  }

  async function uploadAll(kbId: string): Promise<UploadResponse[]> {
    const results: UploadResponse[] = []
    for (const att of attachments.value) {
      if (att.result) {
        results.push(att.result)
        continue
      }
      att.uploading = true
      att.error = undefined
      try {
        const r = await uploadFile(kbId, att.file, (pct) => {
          att.progress = pct
        })
        if (!r.ok) {
          att.error = r.error || '上传失败'
          ElMessage.error(`${att.file.name}: ${att.error}`)
        } else {
          att.result = r
          results.push(r)
          ElMessage.success(`已上传 ${att.file.name}`)
        }
      } catch (e: any) {
        att.error = e?.response?.data?.detail || e.message || '上传失败'
        ElMessage.error(`${att.file.name}: ${att.error}`)
      } finally {
        att.uploading = false
      }
    }
    return results
  }

  return { attachments, add, remove, clear, uploadAll }
}