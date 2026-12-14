import { useEffect, useRef, useState } from 'react'
import { Image as ImageIcon, RefreshCw, Trash2, UploadCloud } from 'lucide-react'
import { formatBytes, MAX_IMAGE_SIZE_MB, validateScreenshotFile } from '../../utils/formatters'

interface ScreenshotDropzoneProps {
  file: File | null
  onFileSelect: (file: File | null) => void
  validationError: string | null
  onValidationError: (msg: string | null) => void
  disabled?: boolean
}

export function ScreenshotDropzone({
  file,
  onFileSelect,
  validationError,
  onValidationError,
  disabled = false,
}: ScreenshotDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!file) {
      setPreviewUrl(null)
      return
    }
    const url = URL.createObjectURL(file)
    setPreviewUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  const handleCandidate = (candidate: File | undefined | null) => {
    if (!candidate) return
    const err = validateScreenshotFile(candidate)
    if (err) {
      onValidationError(err)
      return
    }
    onValidationError(null)
    onFileSelect(candidate)
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label htmlFor="screenshot-upload" className="text-sm font-medium text-slate-800">
          Interface Screenshot <span className="text-rose-600">*</span>
        </label>
        <span className="text-xs text-slate-500">
          PNG, JPG, JPEG, WEBP — max {MAX_IMAGE_SIZE_MB} MB
        </span>
      </div>

      <input
        ref={inputRef}
        id="screenshot-upload"
        type="file"
        accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
        disabled={disabled}
        className="sr-only"
        onChange={(e) => {
          handleCandidate(e.target.files?.[0])
          e.target.value = ''
        }}
      />

      {!file ? (
        <div
          role="button"
          tabIndex={disabled ? -1 : 0}
          aria-label="Upload interface screenshot by clicking or dropping a file"
          onClick={() => !disabled && inputRef.current?.click()}
          onKeyDown={(e) => {
            if (!disabled && (e.key === 'Enter' || e.key === ' ')) {
              e.preventDefault()
              inputRef.current?.click()
            }
          }}
          onDragOver={(e) => {
            e.preventDefault()
            if (!disabled) setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault()
            setIsDragging(false)
            if (!disabled) handleCandidate(e.dataTransfer.files?.[0])
          }}
          className={`rounded-xl border-2 border-dashed p-8 text-center transition-colors cursor-pointer ${
            isDragging
              ? 'border-blue-500 bg-blue-50/70'
              : 'border-slate-300 bg-slate-50/70 hover:border-blue-400 hover:bg-slate-100/70'
          } ${disabled ? 'opacity-60 cursor-not-allowed' : ''}`}
        >
          <div className="mx-auto h-12 w-12 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center mb-3">
            <UploadCloud className="h-6 w-6" aria-hidden="true" />
          </div>
          <p className="text-sm font-semibold text-slate-800">
            Drag and drop your UI screenshot here, or click to browse
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Web or mobile interface captures supported cleanly with lossless server validation
          </p>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-2xs">
          <div className="p-4 bg-slate-100 flex items-center justify-center max-h-96 overflow-hidden">
            {previewUrl ? (
              <img
                src={previewUrl}
                alt={`Preview of ${file.name}`}
                className="max-h-88 w-auto rounded-lg border border-slate-200 shadow-xs object-contain bg-white"
              />
            ) : (
              <ImageIcon className="h-12 w-12 text-slate-400" />
            )}
          </div>
          <div className="px-4 py-3 border-t border-slate-200 flex flex-wrap items-center justify-between gap-3 bg-white">
            <div className="min-w-0">
              <p className="text-sm font-medium text-slate-900 truncate">{file.name}</p>
              <p className="text-xs text-slate-500">{formatBytes(file.size)}</p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={disabled}
                onClick={() => inputRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Replace
              </button>
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  onValidationError(null)
                  onFileSelect(null)
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                Remove
              </button>
            </div>
          </div>
        </div>
      )}

      {validationError && (
        <p role="alert" className="text-xs font-medium text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
          {validationError}
        </p>
      )}
    </div>
  )
}
