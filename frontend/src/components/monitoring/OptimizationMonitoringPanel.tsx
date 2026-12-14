import { useState } from 'react'
import { Activity, Cpu, Database, Gauge, KeyRound, ScanText } from 'lucide-react'
import type { OptimizationMetrics } from '../../types/analysis'
import { formatAgentLabel, stepBadgeClass } from '../../utils/formatters'

interface OptimizationMonitoringPanelProps {
  metrics: OptimizationMetrics | null | undefined
}

type MonitorTab =
  | 'api_status'
  | 'token_usage'
  | 'rate_limits'
  | 'context'
  | 'ocr'
  | 'execution'

const MONITOR_TABS: Array<{ key: MonitorTab; label: string }> = [
  { key: 'api_status', label: 'Agent API Status' },
  { key: 'token_usage', label: 'Token Usage' },
  { key: 'rate_limits', label: 'Rate Limits' },
  { key: 'context', label: 'Context Controller' },
  { key: 'ocr', label: 'OCR Optimization' },
  { key: 'execution', label: 'Agent Execution' },
]

export function OptimizationMonitoringPanel({ metrics }: OptimizationMonitoringPanelProps) {
  const [tab, setTab] = useState<MonitorTab>('api_status')

  if (!metrics) {
    return null
  }

  const agents = metrics.agents ?? []
  const contextByAgent = new Map(
    (metrics.context_controller ?? []).map((item) => [item.agent_name, item]),
  )

  const runningCount = agents.filter((a) => a.execution_status === 'running').length
  const completedCount = agents.filter((a) => a.execution_status === 'success').length
  const failedCount = agents.filter((a) => a.execution_status === 'failed').length
  const pendingCount = agents.filter((a) => a.execution_status === 'pending').length

  return (
    <section className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <Gauge className="h-5 w-5 text-blue-600" aria-hidden="true" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              API Isolation, Context & Token Telemetry
            </h2>
            <p className="text-xs text-slate-500">
              Measured execution metrics per agent — zero raw API keys exposed
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600 tabular-nums">
          <span className="px-2.5 py-1 rounded-md bg-slate-50 border border-slate-200">
            Tokens: <strong>{metrics.token_usage.total_tokens}</strong>
          </span>
          <span className="px-2.5 py-1 rounded-md bg-slate-50 border border-slate-200">
            Requests: <strong>{metrics.token_usage.total_requests}</strong>
          </span>
          <span className="px-2.5 py-1 rounded-md bg-slate-50 border border-slate-200">
            429/413:{' '}
            <strong>
              {metrics.rate_limits.total_http_429}/{metrics.rate_limits.total_http_413}
            </strong>
          </span>
        </div>
      </div>

      <div
        role="tablist"
        aria-label="Optimization Monitoring Sections"
        className="flex flex-wrap gap-1.5 px-5 py-3 bg-slate-50 border-b border-slate-200"
      >
        {MONITOR_TABS.map((t) => {
          const active = tab === t.key
          return (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                active
                  ? 'bg-slate-900 text-white shadow-2xs'
                  : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-100'
              }`}
            >
              {t.label}
            </button>
          )
        })}
      </div>

      <div role="tabpanel" className="p-5">
        {tab === 'api_status' && (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500 uppercase">
                  <th className="py-2 pr-4">Agent</th>
                  <th className="py-2 px-4">Assigned Model</th>
                  <th className="py-2 px-4">API Key Isolation</th>
                  <th className="py-2 px-4">Connection</th>
                  <th className="py-2 pl-4">Execution</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {agents.map((a) => (
                  <tr key={a.agent_name}>
                    <td className="py-2.5 pr-4 font-semibold text-slate-900">
                      {formatAgentLabel(a.agent_name)}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-slate-700">
                      {a.model || 'unconfigured'}
                    </td>
                    <td className="py-2.5 px-4">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-slate-200 bg-slate-50 text-slate-700">
                        <KeyRound className="h-3 w-3 text-blue-600" aria-hidden="true" />
                        {a.has_dedicated_key ? 'Dedicated Key' : 'Shared Fallback'} ({a.key_group})
                      </span>
                    </td>
                    <td className="py-2.5 px-4 capitalize text-slate-700">{a.connection_status}</td>
                    <td className="py-2.5 pl-4">
                      <span
                        className={`px-2 py-0.5 rounded-full border capitalize font-medium ${stepBadgeClass(
                          a.execution_status,
                        )}`}
                      >
                        {a.execution_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'token_usage' && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">Input Tokens</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.token_usage.total_input_tokens}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">Output Tokens</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.token_usage.total_output_tokens}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">Total Tokens</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.token_usage.total_tokens}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">Total Requests</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.token_usage.total_requests}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 uppercase">
                    <th className="py-2 pr-4">Agent</th>
                    <th className="py-2 px-3">Input</th>
                    <th className="py-2 px-3">Output</th>
                    <th className="py-2 px-3">Total</th>
                    <th className="py-2 px-3">Requests</th>
                    <th className="py-2 px-3">Avg Latency</th>
                    <th className="py-2 pl-3">Budget Utilization</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {agents.map((a) => (
                    <tr key={a.agent_name}>
                      <td className="py-2 pr-4 font-semibold text-slate-900">
                        {formatAgentLabel(a.agent_name)}
                      </td>
                      <td className="py-2 px-3">{a.input_tokens}</td>
                      <td className="py-2 px-3">{a.output_tokens}</td>
                      <td className="py-2 px-3 font-semibold">{a.total_tokens}</td>
                      <td className="py-2 px-3">{a.request_count}</td>
                      <td className="py-2 px-3">{a.avg_execution_ms} ms</td>
                      <td className="py-2 pl-3">
                        <div className="flex items-center gap-2">
                          <div className="w-20 h-2 rounded-full bg-slate-100 overflow-hidden">
                            <div
                              className="h-full bg-blue-600"
                              style={{ width: `${Math.min(100, a.budget_utilization_pct)}%` }}
                            />
                          </div>
                          <span>{a.budget_utilization_pct}%</span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'rate_limits' && (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">HTTP 429 Rate Limits</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.rate_limits.total_http_429}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">HTTP 413 Payload Too Large</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.rate_limits.total_http_413}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-500">Retries Executed</p>
                <p className="text-lg font-bold text-slate-900 tabular-nums">
                  {metrics.rate_limits.total_retries}
                </p>
              </div>
            </div>

            <div>
              <h3 className="font-semibold text-slate-900 mb-2">Per-Key Request Queues</h3>
              {metrics.rate_limits.queues.length === 0 ? (
                <p className="text-slate-500">No external API key queues were invoked in this run.</p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {metrics.rate_limits.queues.map((q) => (
                    <div key={q.key_group} className="rounded-lg border border-slate-200 p-3 space-y-1">
                      <p className="font-mono font-semibold text-slate-900">Key {q.key_group}</p>
                      <p className="text-slate-600 tabular-nums">
                        Requests: {q.request_count} · Max Concurrent: {q.max_concurrent} · Active:{' '}
                        {q.active_requests}
                      </p>
                      <p className="text-slate-600 tabular-nums">
                        429: {q.http_429_count} · 413: {q.http_413_count} · Cooldown:{' '}
                        {q.in_cooldown ? 'Active' : 'Clear'}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {metrics.rate_limits.events.length > 0 && (
              <div>
                <h3 className="font-semibold text-slate-900 mb-2">Rate-Limit & Shrink Events</h3>
                <ul className="space-y-1.5">
                  {metrics.rate_limits.events.map((ev, i) => (
                    <li
                      key={i}
                      className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-amber-900"
                    >
                      <strong>[{ev.agent}]</strong> HTTP {ev.status_code ?? '—'} — {ev.action}
                      {ev.backoff_s !== undefined ? ` (backoff ${ev.backoff_s}s)` : ''}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {tab === 'context' && (
          <div className="overflow-x-auto text-xs">
            {(metrics.context_controller ?? []).length === 0 ? (
              <p className="text-slate-500 flex items-center gap-2">
                <Database className="h-4 w-4" aria-hidden="true" />
                No Context Controller projection records were captured (mocked agent overrides ran directly).
              </p>
            ) : (
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 uppercase">
                    <th className="py-2 pr-4">Agent</th>
                    <th className="py-2 px-3">Context Bytes</th>
                    <th className="py-2 px-3">Est. Tokens / Budget</th>
                    <th className="py-2 px-3">Actual Input Tokens</th>
                    <th className="py-2 px-3">Filtered Items</th>
                    <th className="py-2 px-3">Removed Dups</th>
                    <th className="py-2 pl-3">Validation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {metrics.context_controller.map((c) => {
                    const actual = agents.find((a) => a.agent_name === c.agent_name)?.input_tokens ?? 0
                    return (
                      <tr key={c.agent_name}>
                        <td className="py-2 pr-4 font-semibold text-slate-900">
                          {formatAgentLabel(c.agent_name)}
                        </td>
                        <td className="py-2 px-3">{c.payload_bytes} B</td>
                        <td className="py-2 px-3">
                          {c.estimated_tokens} / {c.token_budget} ({c.budget_utilization_pct}%)
                        </td>
                        <td className="py-2 px-3">{actual}</td>
                        <td className="py-2 px-3">{c.filtered_items_count}</td>
                        <td className="py-2 px-3">{c.removed_duplicates}</td>
                        <td className="py-2 pl-3 capitalize">{c.validation_status.replace(/_/g, ' ')}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
          </div>
        )}

        {tab === 'ocr' && (
          <div className="text-xs">
            {!metrics.ocr_metrics ? (
              <p className="text-slate-500 flex items-center gap-2">
                <ScanText className="h-4 w-4" aria-hidden="true" />
                OCR optimization telemetry is unavailable for this run.
              </p>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 tabular-nums">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Original Dimensions</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.original_dimensions.width}x
                    {metrics.ocr_metrics.original_dimensions.height}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">OCR Text Size</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.optimized_text_chars} /{' '}
                    {metrics.ocr_metrics.original_text_chars} chars
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Detected Components</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.detected_components ?? 0}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Filtered Elements</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.filtered_element_count}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Removed Duplicates</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.removed_duplicates}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="text-slate-500">Processing Duration</p>
                  <p className="text-sm font-bold text-slate-900 mt-1">
                    {metrics.ocr_metrics.processing_time_ms} ms
                  </p>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'execution' && (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
              <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-3">
                <p className="text-blue-800">Running</p>
                <p className="text-lg font-bold text-blue-900">{runningCount}</p>
              </div>
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
                <p className="text-emerald-800">Completed</p>
                <p className="text-lg font-bold text-emerald-900">{completedCount}</p>
              </div>
              <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3">
                <p className="text-rose-800">Failed</p>
                <p className="text-lg font-bold text-rose-900">{failedCount}</p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-slate-700">Pending</p>
                <p className="text-lg font-bold text-slate-900">{pendingCount}</p>
              </div>
            </div>

            <div className="space-y-2">
              {agents.map((a) => {
                const ctx = contextByAgent.get(a.agent_name)
                return (
                  <div
                    key={a.agent_name}
                    className="rounded-lg border border-slate-200 px-3 py-2.5 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="flex items-center gap-2">
                      <Cpu className="h-4 w-4 text-slate-500" aria-hidden="true" />
                      <span className="font-semibold text-slate-900">
                        {formatAgentLabel(a.agent_name)}
                      </span>
                      {ctx && (
                        <span className="text-slate-500 tabular-nums">
                          ({ctx.estimated_tokens} est. tokens)
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-slate-600 tabular-nums">{a.avg_execution_ms} ms</span>
                      <span
                        className={`px-2 py-0.5 rounded-full border capitalize font-medium ${stepBadgeClass(
                          a.execution_status,
                        )}`}
                      >
                        {a.execution_status}
                      </span>
                    </div>
                    {a.last_error && (
                      <p className="w-full text-rose-700 mt-1 flex items-center gap-1">
                        <Activity className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        {a.last_error}
                      </p>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
