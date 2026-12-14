import type { SeverityLevel, StepStatus, ValidationFindingStatus } from '../types/analysis'

export const SUPPORTED_IMAGE_EXTENSIONS = ['png', 'jpg', 'jpeg', 'webp'] as const
export const SUPPORTED_MIME_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const

export const MAX_IMAGE_SIZE_MB = Number(import.meta.env.VITE_MAX_IMAGE_SIZE_MB || 10)
export const MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024

export function validateScreenshotFile(file: File): string | null {
  if (!file || file.size === 0) {
    return 'Uploaded image file is empty. Please select a valid PNG, JPG, JPEG, or WEBP screenshot.'
  }
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (!SUPPORTED_IMAGE_EXTENSIONS.includes(ext as (typeof SUPPORTED_IMAGE_EXTENSIONS)[number])) {
    return `Unsupported file format ".${ext || 'unknown'}". Allowed formats: PNG, JPG, JPEG, WEBP.`
  }
  if (file.type && !SUPPORTED_MIME_TYPES.includes(file.type as (typeof SUPPORTED_MIME_TYPES)[number])) {
    return `Unsupported MIME type "${file.type}". Please choose a PNG, JPG, JPEG, or WEBP image.`
  }
  if (file.size > MAX_IMAGE_SIZE_BYTES) {
    return `File size (${formatBytes(file.size)}) exceeds the maximum limit of ${MAX_IMAGE_SIZE_MB} MB.`
  }
  return null
}

export function validateOptionalUrl(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed) {
    return null
  }
  if (/\s/.test(trimmed)) {
    return 'Website URL must not contain spaces.'
  }
  try {
    const parsed = new URL(trimmed)
    if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname) {
      return 'Website URL must start with http:// or https:// and include a valid hostname.'
    }
    return null
  } catch {
    return 'Please enter a valid URL such as https://example.com.'
  }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatAgentLabel(name: string): string {
  const labels: Record<string, string> = {
    image_processing: 'Image Processing',
    perception: 'Perception Agent',
    visual_design: 'Visual Design Agent',
    usability: 'Usability Agent',
    accessibility: 'Accessibility Agent',
    ux_heuristics: 'UX Heuristics Agent',
    content_architecture: 'Content Architecture Agent',
    browser: 'Playwright Analysis',
    recommendation: 'Recommendation Agent',
    validation: 'Validation Pipeline',
  }
  return labels[name] ?? name.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function severityBadgeClass(severity: SeverityLevel | string): string {
  switch (severity.toLowerCase()) {
    case 'critical':
      return 'bg-rose-100 text-rose-800 border-rose-200'
    case 'high':
      return 'bg-orange-100 text-orange-800 border-orange-200'
    case 'medium':
      return 'bg-amber-100 text-amber-800 border-amber-200'
    case 'low':
      return 'bg-sky-100 text-sky-800 border-sky-200'
    default:
      return 'bg-slate-100 text-slate-700 border-slate-200'
  }
}

export function validationBadgeClass(status: ValidationFindingStatus | string): string {
  switch (status) {
    case 'validated':
      return 'bg-emerald-100 text-emerald-800 border-emerald-200'
    case 'needs_review':
      return 'bg-amber-100 text-amber-800 border-amber-200'
    case 'uncertain':
      return 'bg-yellow-100 text-yellow-800 border-yellow-200'
    case 'duplicate':
      return 'bg-indigo-100 text-indigo-800 border-indigo-200'
    case 'rejected':
      return 'bg-rose-100 text-rose-800 border-rose-200'
    default:
      return 'bg-slate-100 text-slate-700 border-slate-200'
  }
}

export function stepBadgeClass(status: StepStatus | string): string {
  switch (status) {
    case 'success':
      return 'bg-emerald-100 text-emerald-800 border-emerald-200'
    case 'running':
      return 'bg-blue-100 text-blue-800 border-blue-200'
    case 'failed':
      return 'bg-rose-100 text-rose-800 border-rose-200'
    case 'skipped':
      return 'bg-slate-100 text-slate-600 border-slate-200'
    case 'cancelled':
      return 'bg-orange-100 text-orange-800 border-orange-200'
    default:
      return 'bg-slate-50 text-slate-500 border-slate-200'
  }
}
