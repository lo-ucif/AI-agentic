import { FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Globe, Loader2, Play } from 'lucide-react'
import { ScreenshotDropzone } from '../components/upload/ScreenshotDropzone'
import { extractApiErrorMessage } from '../services/api'
import { startAnalysis } from '../services/analysisService'
import { validateOptionalUrl, validateScreenshotFile } from '../utils/formatters'

export function NewAnalysis() {
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [websiteUrl, setWebsiteUrl] = useState('')
  const [fileError, setFileError] = useState<string | null>(null)
  const [urlError, setUrlError] = useState<string | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setSubmitError(null)

    const fErr = file ? validateScreenshotFile(file) : 'Please upload a screenshot before starting analysis.'
    const uErr = validateOptionalUrl(websiteUrl)
    setFileError(fErr)
    setUrlError(uErr)
    if (fErr || uErr || !file) return

    try {
      setSubmitting(true)
      const created = await startAnalysis(file, websiteUrl.trim() || undefined)
      navigate(`/analyses/${created.analysis_id}`)
    } catch (err) {
      setSubmitError(extractApiErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900">New Usability Analysis</h2>
        <p className="text-sm text-slate-500">
          Upload an interface screenshot and optionally supply a live URL for Playwright interaction simulation
        </p>
      </div>

      <form
        onSubmit={handleSubmit}
        noValidate
        className="bg-white rounded-xl border border-slate-200 shadow-2xs p-6 space-y-6"
      >
        <ScreenshotDropzone
          file={file}
          onFileSelect={setFile}
          validationError={fileError}
          onValidationError={setFileError}
          disabled={submitting}
        />

        <div className="space-y-2">
          <label htmlFor="website-url" className="block text-sm font-medium text-slate-800">
            Target Website URL <span className="text-xs font-normal text-slate-500">(Optional)</span>
          </label>
          <div className="relative">
            <Globe
              className="h-4 w-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
            <input
              id="website-url"
              type="url"
              value={websiteUrl}
              disabled={submitting}
              onChange={(e) => {
                setWebsiteUrl(e.target.value)
                if (urlError) setUrlError(validateOptionalUrl(e.target.value))
              }}
              onBlur={() => setUrlError(validateOptionalUrl(websiteUrl))}
              placeholder="https://example.com"
              className="w-full rounded-lg border border-slate-300 pl-10 pr-4 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 disabled:bg-slate-50"
            />
          </div>
          <p className="text-xs text-slate-500">
            Leave blank for <strong>Screenshot Only</strong> mode, or enter an{' '}
            <code>http://</code> / <code>https://</code> URL to run Playwright behavioral checks.
          </p>
          {urlError && (
            <p role="alert" className="text-xs font-medium text-rose-700 bg-rose-50 border border-rose-200 rounded-lg px-3 py-2">
              {urlError}
            </p>
          )}
        </div>

        {submitError && (
          <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {submitError}
          </div>
        )}

        <div className="flex items-center justify-end gap-3 pt-2 border-t border-slate-100">
          <button
            type="submit"
            disabled={submitting || !file}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Starting Analysis...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" aria-hidden="true" />
                Start Analysis
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  )
}
