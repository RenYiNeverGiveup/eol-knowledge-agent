/**
 * KB 管理 API
 */
import client from './client'
import type { DocumentInfo, KbInfo, UploadResponse } from './types'

export async function listKBs(): Promise<KbInfo[]> {
  const { data } = await client.post<KbInfo[]>('/kb/list')
  return data
}

export async function createKB(name: string, description = ''): Promise<KbInfo> {
  const { data } = await client.post<KbInfo>('/kb/create', { name, description })
  return data
}

export async function deleteKB(kbId: string): Promise<{ ok: boolean; deleted_docs: number }> {
  const { data } = await client.post(`/kb/${kbId}/delete`)
  return data
}

export async function listDocuments(kbId: string): Promise<DocumentInfo[]> {
  const { data } = await client.post<DocumentInfo[]>(`/kb/${kbId}/documents`)
  return data
}

export async function deleteDocument(kbId: string, docId: number): Promise<{ ok: boolean }> {
  const { data } = await client.post(`/kb/${kbId}/documents/${docId}/delete`)
  return data
}

export async function uploadFile(
  kbId: string,
  file: File,
  onProgress?: (pct: number) => void
): Promise<UploadResponse> {
  const form = new FormData()
  form.append('file', file)
  form.append('kb_id', kbId)
  form.append('user_id', '1')
  const { data } = await client.post<UploadResponse>('/kb/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e) => {
      if (e.total && onProgress) {
        onProgress(Math.round((e.loaded * 100) / e.total))
      }
    }
  })
  return data
}