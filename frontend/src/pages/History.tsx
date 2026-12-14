import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ExternalLink, Search, Trash2 } from 'lucide-react'
import { extractApiErrorMessage } from '../services/api'
import { deleteAnalysis, listAnalyses, resolveBackendAssetUrl } from '../services/analysisService'
import type { AnalysisSummaryItem } from '../types/analysis'
import { formatDateTime, stepBadgeClass } from '../utils/formatters'

export function History() {
  const [items, setItems] = useState<AnalysisSummaryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [confirmTarget, setConfirmTarget] = useState<AnalysisSummaryItem | null>(null)
  const [deleting, setDeleting] = useState(false)

  const loadHistory = async () => {
    try {
      setError(null)
      const res = await listAnalyses()
      setItems(res.analyses)
    } catch (err) {
      setError(extractApiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadHistory()
  }, [])

  const handleConfirmDelete = async () => {
    if (!confirmTarget) return
    try {
      setDeleting(true)
      await deleteAnalysis(confirmTarget.analysis_id)
      setItems((prev) => prev.filter((item) => item.analysis_id !== confirmTarget.analysis_id))
      setConfirmTarget(null)
    } catch (err) {
      setError(extractApiErrorMessage(err))
    } finally {
      setDeleting(false)
    }
  }

  const filtered = items.filter((item) => {
    const q = query.trim().toLowerCase()
    if (!q) return true
    return (
      item.filename.toLowerCase().includes(q) ||
      item.analysis_id.toLowerCase().includes(q) ||
      (item.website_url ?? '').toLowerCase().includes(q)
    )
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Analysis History</h2>
          <p className="text-sm text-slate-500">
            Browse previous UI/UX evaluations, inspect details, or permanently delete stored runs
          </p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search
            className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Filter analyses by filename, ID, or URL"
            placeholder="Search filename, ID, URL..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm text-slate-900"
          />
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-x-auto">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading analysis history...</div>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No matching analyses found.</div>
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 px-4">Screenshot</th>
                <th className="py-3 px-4">Mode / URL</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Quality Score</th>
                <th className="py-3 px-4">Findings</th>
                <th className="py-3 px-4">Created</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {filtered.map((item) => {
                const thumbUrl = resolveBackendAssetUrl(item.preview_url)
                const badgeTone = item.status === 'completed' ? 'success' : item.status
                return (
                  <tr key={item.analysis_id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-3">
                        {thumbUrl && (
                          <img
                            src={thumbUrl}
                            alt={item.filename}
                            className="h-10 w-12 rounded border border-slate-200 object-cover bg-slate-100 shrink-0"
                          />
                        )}
                        <div className="min-w-0">
                          <Link
                            to={`/analyses/${item.analysis_id}`}
                            className="font-semibold text-slate-900 hover:text-blue-600 block truncate max-w-52"
                          >
                            {item.filename}
                          </Link>
                          <span className="text-xs text-slate-400 font-mono">{item.analysis_id}</span>
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-600">
                      <p className="font-medium text-slate-800">
                        {item.mode === 'screenshot_and_url' ? 'Screenshot + URL' : 'Screenshot Only'}
                      </p>
                      {item.website_url && (
                        <p className="text-slate-500 truncate max-w-48">{item.website_url}</p>
                      )}
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={`inline-flex px-2.5 py-0.5 rounded-full border text-xs font-medium capitalize ${stepBadgeClass(
                          badgeTone,
                        )}`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-semibold text-slate-900 tabular-nums">
                      {item.quality_score !== null ? `${item.quality_score}/100` : '—'}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-700 tabular-nums">
                      {item.total_findings}
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-500">
                      {formatDateTime(item.created_at)}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          to={`/analyses/${item.analysis_id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                        >
                          Open <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </Link>
                        <button
                          type="button"
                          onClick={() => setConfirmTarget(item)}
                          aria-label={`Delete analysis ${item.filename}`}
                          className="p-1.5 rounded-lg border border-rose-200 text-rose-700 hover:bg-rose-50"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>

      {confirmTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
        >
          <div className="bg-white rounded-xl border border-slate-200 max-w-md w-full p-6 shadow-xl space-y-4">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-full bg-rose-100 text-rose-700 shrink-0">
                <AlertTriangle className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <h3 id="delete-dialog-title" className="text-base font-semibold text-slate-900">
                  Delete Analysis Run?
                </h3>
                <p className="mt-1 text-sm text-slate-600">
                  Are you sure you want to delete <strong>{confirmTarget.filename}</strong> (
                  <code>{confirmTarget.analysis_id}</code>)? This action cannot be undone.
                </p>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setConfirmTarget(null)}
                className="rounded-lg border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void handleConfirmDelete()}
                className="rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {deleting ? 'Deleting...' : 'Confirm Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
