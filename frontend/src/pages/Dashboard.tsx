import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertOctagon,
  Award,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Layers,
  PlusCircle,
} from 'lucide-react'
import { SeverityChart } from '../components/dashboard/SeverityChart'
import { StatCard } from '../components/dashboard/StatCard'
import { extractApiErrorMessage } from '../services/api'
import {
  getSystemAgentsStatus,
  listAnalyses,
  resolveBackendAssetUrl,
} from '../services/analysisService'
import type {
  AgentApiStatusItem,
  AnalysesListResponse,
  SeverityCounts,
} from '../types/analysis'
import { formatAgentLabel, formatDateTime, stepBadgeClass } from '../utils/formatters'

export function Dashboard() {
  const [data, setData] = useState<AnalysesListResponse | null>(null)
  const [agentStatuses, setAgentStatuses] = useState<AgentApiStatusItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    listAnalyses()
      .then((res) => {
        if (active) setData(res)
      })
      .catch((err) => {
        if (active) setError(extractApiErrorMessage(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    getSystemAgentsStatus()
      .then((res) => {
        if (active) setAgentStatuses(res.agents ?? [])
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const aggregatedSeverity = useMemo<SeverityCounts>(() => {
    const acc: SeverityCounts = { critical: 0, high: 0, medium: 0, low: 0, info: 0 }
    for (const item of data?.analyses ?? []) {
      acc.critical += item.severity_counts?.critical ?? 0
      acc.high += item.severity_counts?.high ?? 0
      acc.medium += item.severity_counts?.medium ?? 0
      acc.low += item.severity_counts?.low ?? 0
      acc.info += item.severity_counts?.info ?? 0
    }
    return acc
  }, [data])

  const overview = data?.overview
  const recent = (data?.analyses ?? []).slice(0, 5)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Overview</h2>
          <p className="text-sm text-slate-500">
            Monitor screenshot evaluations, analysis reliability scores, and recent runs
          </p>
        </div>
        <Link
          to="/analyze"
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 shadow-2xs"
        >
          <PlusCircle className="h-4 w-4" aria-hidden="true" />
          Start New Evaluation
        </Link>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Analyses"
          value={loading ? '—' : overview?.total_analyses ?? 0}
          subtitle="Persisted runs"
          icon={Layers}
          tone="blue"
        />
        <StatCard
          label="Completed"
          value={loading ? '—' : overview?.completed_analyses ?? 0}
          subtitle="Finished evaluations"
          icon={CheckCircle2}
          tone="emerald"
        />
        <StatCard
          label="Failed"
          value={loading ? '—' : overview?.failed_analyses ?? 0}
          subtitle="Errored runs"
          icon={AlertOctagon}
          tone="rose"
        />
        <StatCard
          label="Avg Quality Score"
          value={
            loading
              ? '—'
              : overview?.average_quality_score !== null && overview?.average_quality_score !== undefined
                ? `${overview.average_quality_score}/100`
                : 'N/A'
          }
          subtitle="Validation reliability score"
          icon={Award}
          tone="indigo"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Recent Analyses</h2>
            <Link to="/history" className="text-xs font-medium text-blue-600 hover:underline">
              View all
            </Link>
          </div>

          {loading ? (
            <div className="p-8 text-center text-sm text-slate-500">Loading recent analyses...</div>
          ) : recent.length === 0 ? (
            <div className="p-8 text-center space-y-3">
              <p className="text-sm text-slate-600">No usability analyses have been run yet.</p>
              <Link
                to="/analyze"
                className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800"
              >
                Upload your first screenshot
              </Link>
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {recent.map((item) => {
                const thumbUrl = resolveBackendAssetUrl(item.preview_url)
                const badgeStatus = item.status === 'completed' ? 'success' : item.status
                return (
                  <div
                    key={item.analysis_id}
                    className="px-5 py-3.5 flex items-center justify-between gap-4 hover:bg-slate-50/80"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      {thumbUrl && (
                        <img
                          src={thumbUrl}
                          alt={item.filename}
                          className="h-11 w-14 rounded-md border border-slate-200 object-cover bg-slate-100 shrink-0"
                        />
                      )}
                      <div className="min-w-0">
                        <Link
                          to={`/analyses/${item.analysis_id}`}
                          className="text-sm font-semibold text-slate-900 hover:text-blue-600 truncate block"
                        >
                          {item.filename}
                        </Link>
                        <p className="text-xs text-slate-500 truncate">
                          {formatDateTime(item.created_at)} ·{' '}
                          {item.mode === 'screenshot_and_url' ? 'Screenshot + URL' : 'Screenshot Only'}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 shrink-0">
                      <div className="text-right hidden sm:block">
                        <p className="text-xs font-semibold text-slate-800 tabular-nums">
                          {item.quality_score !== null ? `${item.quality_score}/100` : '—'}
                        </p>
                        <p className="text-[11px] text-slate-500 tabular-nums">
                          {item.total_findings} finding(s)
                        </p>
                      </div>
                      <span
                        className={`px-2.5 py-0.5 rounded-full border text-xs font-medium capitalize ${stepBadgeClass(
                          badgeStatus,
                        )}`}
                      >
                        {item.status}
                      </span>
                      <Link
                        to={`/analyses/${item.analysis_id}`}
                        aria-label={`Inspect ${item.filename}`}
                        className="p-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
                      >
                        <ExternalLink className="h-4 w-4" />
                      </Link>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        <SeverityChart counts={aggregatedSeverity} title="Findings Across All Runs" />
      </div>

      {agentStatuses.length > 0 && (
        <section className="bg-white rounded-xl border border-slate-200 shadow-2xs p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-blue-600" aria-hidden="true" />
              Agent API Key Isolation & Budget Configuration
            </h2>
            <span className="text-xs text-slate-500">
              {agentStatuses.filter((a) => a.has_dedicated_key).length}/{agentStatuses.length}{' '}
              dedicated keys configured
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 uppercase">
                  <th className="py-2 pr-4">Agent</th>
                  <th className="py-2 px-3">Provider / Model</th>
                  <th className="py-2 px-3">Key Isolation</th>
                  <th className="py-2 px-3">Token Budgets (In / Out)</th>
                  <th className="py-2 pl-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {agentStatuses.map((ag) => (
                  <tr key={ag.agent_name}>
                    <td className="py-2 pr-4 font-semibold text-slate-900">
                      {formatAgentLabel(ag.agent_name)}
                    </td>
                    <td className="py-2 px-3 font-mono text-slate-700">
                      {ag.provider} / {ag.model}
                    </td>
                    <td className="py-2 px-3">
                      {ag.has_dedicated_key ? 'Dedicated Key' : 'Shared Fallback'} ({ag.key_group})
                    </td>
                    <td className="py-2 px-3 tabular-nums">
                      {ag.input_token_budget} / {ag.output_token_budget}
                    </td>
                    <td className="py-2 pl-3">
                      <span
                        className={`px-2 py-0.5 rounded-full border capitalize font-medium ${stepBadgeClass(
                          ag.api_key_configured ? 'success' : 'failed',
                        )}`}
                      >
                        {ag.connection_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
