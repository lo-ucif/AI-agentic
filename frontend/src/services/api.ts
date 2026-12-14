import axios, { AxiosError } from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '')
export const API_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS || 30000)

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: API_TIMEOUT_MS,
})

export function extractApiErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{ detail?: string; message?: string; error?: string }>
    if (axiosErr.code === 'ECONNABORTED') {
      return 'Request timed out while waiting for the backend server.'
    }
    if (!axiosErr.response) {
      return `Cannot reach the backend API at ${API_BASE_URL}. Make sure FastAPI is running.`
    }
    const data = axiosErr.response.data
    if (data && typeof data === 'object') {
      return data.detail || data.message || `Server error (${axiosErr.response.status}).`
    }
    return `Server returned HTTP ${axiosErr.response.status}.`
  }
  if (error instanceof Error) {
    return error.message
  }
  return 'An unexpected network error occurred.'
}
