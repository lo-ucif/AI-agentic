import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  Award,
  Bug,
  Download,
  ExternalLink,
  FileCode2,
  FileText,
  Flame,
  Info,
  Printer,
  RefreshCw,
} from 'lucide-react'
import { AnalysisProgressTracker } from '../components/analysis/AnalysisProgressTracker'
import { SeverityChart } from '../components/dashboard/SeverityChart'
import { StatCard } from '../components/dashboard/StatCard'
import { AgentResultsSection } from '../components/results/AgentResultsSection'
import { OptimizationMonitoringPanel } from '../components/monitoring/OptimizationMonitoringPanel'
import { ValidationResultsPanel } from '../components/validation/ValidationResultsPanel'
import { useAnalysisPolling } from '../hooks/useAnalysisPolling'
import { extractApiErrorMessage } from '../services/api'
import {
  downloadAnalysisReport,
  getHtmlReportUrl,
  resolveBackendAssetUrl,
} from '../services/analysisService'
import { formatDateTime, stepBadgeClass } from '../utils/formatters'

export function AnalysisDetails() {
  const { analysisId } = useParams<{ analysisId: string }>()
  const { record, liveStatus, loading, cancelling, error, refresh, handleCancel } =
    useAnalysisPolling(analysisId)
  const [downloadingFmt, setDownloadingFmt] = useState<'json' | 'html' | null>(null)
  const [reportError, setReportError] = useState<string | null>(null)

  if (loading && !record) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-sm text-slate-500">
        Loading analysis details...
      </div>
    )
  }

  if (error && !record) {
    return (
      <div className="space-y-4">
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800">
          {error}
        </div>
        <Link to="/history" className="inline-flex items-center gap-2 text-sm font-medium text-blue-600 hover:underline">
          <ArrowLeft className="h-4 w-4" /> Back to History
        </Link>
      </div>
    )
  }

  if (!record || !liveStatus) return null

  const previewUrl = resolveBackendAssetUrl(record.preview_url)
  const metrics = record.summary_metrics
  const sevCounts = metrics?.severity_counts ?? { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
  const result = record.result
  const badgeTone = liveStatus.status === 'completed' ? 'success' : liveStatus.status
  const reportsReady = Boolean(result) && !['queued', 'running', 'cancelling'].includes(liveStatus.status)

  const handleDownload = async (format: 'json' | 'html') => {
    try {
      setReportError(null)
      setDownloadingFmt(format)
      await downloadAnalysisReport(record.analysis_id, format)
    } catch (err) {
      setReportError(extractApiErrorMessage(err))
    } finally {
      setDownloadingFmt(null)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1 min-w-0">
          <Link
            to="/history"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" /> Back to History
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-xl font-bold text-slate-900 truncate">{record.filename}</h2>
            <span
              className={`px-2.5 py-0.5 rounded-full border text-xs font-semibold capitalize ${stepBadgeClass(
                badgeTone,
              )}`}
            >
              {liveStatus.status}
            </span>
          </div>
          <p className="text-xs text-slate-500">
            ID: <code>{record.analysis_id}</code> · Started {formatDateTime(record.created_at)} ·
            Mode: {record.mode === 'screenshot_and_url' ? 'Screenshot + Website URL' : 'Screenshot Only'}
          </p>
          {record.website_url && (
            <a
              href={record.website_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline"
            >
              {record.website_url} <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          )}
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!reportsReady || downloadingFmt !== null}
            onClick={() => void handleDownload('json')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />
            {downloadingFmt === 'json' ? 'Downloading...' : 'Download JSON'}
          </button>
          <button
            type="button"
            disabled={!reportsReady || downloadingFmt !== null}
            onClick={() => void handleDownload('html')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {downloadingFmt === 'html' ? 'Downloading...' : 'Download HTML'}
          </button>
          {reportsReady ? (
            <a
              href={getHtmlReportUrl(record.analysis_id)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs font-medium text-blue-700 hover:bg-blue-100"
            >
              <FileText className="h-3.5 w-3.5" aria-hidden="true" /> Open HTML Report
            </a>
          ) : (
            <button
              type="button"
              disabled
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-400 cursor-not-allowed"
            >
              <FileText className="h-3.5 w-3.5" aria-hidden="true" /> Open HTML Report
            </button>
          )}
          <button
            type="button"
            disabled={!reportsReady}
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden="true" /> Print Report
          </button>
          <button
            type="button"
            onClick={() => void refresh()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Refresh
          </button>
        </div>
      </div>

      {(error || reportError) && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {reportError || error}
        </div>
      )}

      <AnalysisProgressTracker
        statusData={liveStatus}
        cancelling={cancelling}
        onCancel={() => void handleCancel()}
      />

      {record.error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <strong>Execution Notice:</strong> {record.error}
        </div>
      )}

      {result && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white rounded-xl border border-slate-200 p-4 shadow-2xs flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">Uploaded Screenshot</h3>
                <span className="text-xs text-slate-500">
                  {record.image.width}x{record.image.height} {record.image.format}
                </span>
              </div>
              {previewUrl && (
                <div className="rounded-lg border border-slate-200 bg-slate-100 p-2 flex items-center justify-center max-h-64 overflow-hidden">
                  <img
                    src={previewUrl}
                    alt={record.filename}
                    className="max-h-56 w-auto object-contain rounded"
                  />
                </div>
              )}
              <p className="text-xs text-slate-600 leading-relaxed">{result.summary}</p>
            </div>

            <div className="lg:col-span-2 space-y-4">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
                <StatCard
                  label="Quality Score"
                  value={
                    metrics?.quality_score !== null && metrics?.quality_score !== undefined
                      ? `${metrics.quality_score}/100`
                      : 'N/A'
                  }
                  subtitle="Analysis reliability"
                  icon={Award}
                  tone="indigo"
                />
                <StatCard
                  label="Total Findings"
                  value={metrics?.total_findings ?? 0}
                  subtitle={`${metrics?.validated_findings ?? 0} validated`}
                  icon={Bug}
                  tone="blue"
                />
                <StatCard
                  label="Critical Issues"
                  value={sevCounts.critical}
                  icon={Flame}
                  tone="rose"
                />
                <StatCard
                  label="High Priority"
                  value={sevCounts.high}
                  icon={AlertTriangle}
                  tone="rose"
                />
                <StatCard
                  label="Medium Priority"
                  value={sevCounts.medium}
                  icon={Info}
                  tone="indigo"
                />
                <StatCard
                  label="Low Priority"
                  value={sevCounts.low}
                  icon={Info}
                  tone="slate"
                />
              </div>

              <SeverityChart counts={sevCounts} title="Validated Issues by Severity" />
            </div>
          </div>

          <AgentResultsSection
            specialistResults={result.specialist_results}
            browserAnalysis={result.browser_analysis}
            recommendations={result.recommendations}
            validatedFindings={result.validation?.validated_findings}
            mode={record.mode}
          />

          <ValidationResultsPanel validation={result.validation} />

          <OptimizationMonitoringPanel
            metrics={result.execution_metadata?.optimization_metrics}
          />

          {result.errors && result.errors.length > 0 && (
            <section className="bg-white rounded-xl border border-amber-200 p-5 space-y-3">
              <h3 className="text-sm font-semibold text-amber-900">
                Agent / Tool Warnings & Errors ({result.errors.length})
              </h3>
              <ul className="space-y-2">
                {result.errors.map((errItem, idx) => (
                  <li
                    key={idx}
                    className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900"
                  >
                    <strong className="uppercase">[{errItem.stage}]</strong> {errItem.error_code}:{' '}
                    {errItem.message}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  )
}
