import type {
  AnalysesListResponse,
  AnalysisRecord,
  AnalysisStatusResponse,
  StartAnalysisResponse,
  SystemAgentsStatusResponse,
} from '../types/analysis'
import { API_BASE_URL, apiClient } from './api'

export function resolveBackendAssetUrl(relativePath?: string | null): string | null {
  if (!relativePath) return null
  if (/^https?:\/\//i.test(relativePath)) return relativePath
  return `${API_BASE_URL}${relativePath.startsWith('/') ? '' : '/'}${relativePath}`
}

export async function checkBackendHealth(): Promise<{ status: string; project: string; phase: string }> {
  const { data } = await apiClient.get<{ status: string; project: string; phase: string }>('/health')
  return data
}

export async function getSystemAgentsStatus(): Promise<SystemAgentsStatusResponse> {
  const { data } = await apiClient.get<SystemAgentsStatusResponse>('/api/system/agents-status')
  return data
}

export async function startAnalysis(
  file: File,
  websiteUrl?: string,
): Promise<StartAnalysisResponse> {
  const formData = new FormData()
  formData.append('file', file)
  if (websiteUrl && websiteUrl.trim()) {
    formData.append('website_url', websiteUrl.trim())
  }

  const { data } = await apiClient.post<StartAnalysisResponse>('/api/analyze', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function listAnalyses(): Promise<AnalysesListResponse> {
  const { data } = await apiClient.get<AnalysesListResponse>('/api/analyses')
  return data
}

export async function getAnalysis(analysisId: string): Promise<AnalysisRecord> {
  const { data } = await apiClient.get<AnalysisRecord>(`/api/analyses/${encodeURIComponent(analysisId)}`)
  return data
}

export async function getAnalysisStatus(analysisId: string): Promise<AnalysisStatusResponse> {
  const { data } = await apiClient.get<AnalysisStatusResponse>(
    `/api/analyses/${encodeURIComponent(analysisId)}/status`,
  )
  return data
}

export async function cancelAnalysis(
  analysisId: string,
): Promise<{ success: boolean; analysis_id: string; status: string; message: string }> {
  const { data } = await apiClient.post<{
    success: boolean
    analysis_id: string
    status: string
    message: string
  }>(`/api/analyses/${encodeURIComponent(analysisId)}/cancel`)
  return data
}

export async function deleteAnalysis(
  analysisId: string,
): Promise<{ success: boolean; deleted: boolean; analysis_id: string }> {
  const { data } = await apiClient.delete<{
    success: boolean
    deleted: boolean
    analysis_id: string
  }>(`/api/analyses/${encodeURIComponent(analysisId)}`)
  return data
}

export function getHtmlReportUrl(analysisId: string): string {
  return `${API_BASE_URL}/api/analyses/${encodeURIComponent(analysisId)}/report/html`
}

export async function downloadAnalysisReport(
  analysisId: string,
  format: 'json' | 'html',
): Promise<void> {
  const response = await apiClient.get<Blob>(
    `/api/analyses/${encodeURIComponent(analysisId)}/report/${format}`,
    {
      params: { download: true },
      responseType: 'blob',
    },
  )
  const blobUrl = URL.createObjectURL(response.data)
  const anchor = document.createElement('a')
  anchor.href = blobUrl
  anchor.download = `report_${analysisId}.${format}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(blobUrl)
}
