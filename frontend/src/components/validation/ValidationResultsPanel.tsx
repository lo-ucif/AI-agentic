import { useState } from 'react'
import { AlertCircle, CheckCircle2, Copy, GitCompare, ShieldAlert } from 'lucide-react'
import type { ValidationFindingStatus, ValidationResult } from '../../types/analysis'
import { formatAgentLabel, severityBadgeClass, validationBadgeClass } from '../../utils/formatters'

interface ValidationResultsPanelProps {
  validation: ValidationResult | null | undefined
}

type BucketFilter = 'all' | ValidationFindingStatus

export function ValidationResultsPanel({ validation }: ValidationResultsPanelProps) {
  const [filter, setFilter] = useState<BucketFilter>('all')

  if (!validation) {
    return (
      <section className="bg-white rounded-xl border border-slate-200 p-6 text-sm text-slate-500">
        Validation results are not available yet.
      </section>
    )
  }

  if (validation.validation_status === 'failed') {
    return (
      <section className="bg-rose-50 rounded-xl border border-rose-200 p-5 space-y-2">
        <div className="flex items-center gap-2 text-rose-800 font-semibold text-sm">
          <AlertCircle className="h-5 w-5" aria-hidden="true" />
          <span>Validation Pipeline Failed (Original Agent Outputs Preserved)</span>
        </div>
        <p className="text-xs text-rose-700">{validation.summary}</p>
      </section>
    )
  }

  const findings = validation.validated_findings ?? []
  const filteredFindings =
    filter === 'all' ? findings : findings.filter((f) => f.validation_status === filter)

  const qualityMetrics = validation.quality_metrics
  const metricBars = [
    { label: 'Evidence Completeness', value: qualityMetrics?.evidence_completeness ?? 0 },
    { label: 'Confidence Quality', value: qualityMetrics?.confidence_quality ?? 0 },
    { label: 'Finding Consistency', value: qualityMetrics?.finding_consistency ?? 0 },
    { label: 'Uniqueness Score', value: qualityMetrics?.uniqueness_score ?? 0 },
    { label: 'Recommendation Relevance', value: qualityMetrics?.recommendation_relevance ?? 0 },
    { label: 'Validation Coverage', value: qualityMetrics?.validation_coverage ?? 0 },
  ]

  return (
    <section className="bg-white rounded-xl border border-slate-200 shadow-2xs p-5 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Validation & Quality Assurance Audit
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">{validation.summary}</p>
        </div>
        <div className="text-right">
          <p className="text-xs uppercase tracking-wider text-slate-500 font-medium">
            Analysis Quality Score
          </p>
          <p className="text-2xl font-bold text-slate-900 tabular-nums">
            {validation.overall_quality_score}
            <span className="text-sm font-normal text-slate-500">/100</span>
          </p>
          <p className="text-[11px] text-slate-500">
            Measures analysis reliability, not website UX score
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <button
          type="button"
          onClick={() => setFilter('validated')}
          className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-3 text-left hover:bg-emerald-100/70"
        >
          <p className="text-xs font-medium text-emerald-800 flex items-center gap-1">
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> Validated
          </p>
          <p className="text-xl font-bold text-emerald-900 mt-1 tabular-nums">
            {validation.metrics.validated_findings}
          </p>
        </button>
        <button
          type="button"
          onClick={() => setFilter('needs_review')}
          className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-left hover:bg-amber-100/70"
        >
          <p className="text-xs font-medium text-amber-800 flex items-center gap-1">
            <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" /> Needs Review
          </p>
          <p className="text-xl font-bold text-amber-900 mt-1 tabular-nums">
            {validation.metrics.needs_review}
          </p>
        </button>
        <button
          type="button"
          onClick={() => setFilter('duplicate')}
          className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3 text-left hover:bg-indigo-100/70"
        >
          <p className="text-xs font-medium text-indigo-800 flex items-center gap-1">
            <Copy className="h-3.5 w-3.5" aria-hidden="true" /> Duplicates
          </p>
          <p className="text-xl font-bold text-indigo-900 mt-1 tabular-nums">
            {validation.metrics.duplicate_findings}
          </p>
        </button>
        <button
          type="button"
          onClick={() => setFilter('rejected')}
          className="rounded-lg border border-rose-200 bg-rose-50/70 p-3 text-left hover:bg-rose-100/70"
        >
          <p className="text-xs font-medium text-rose-800 flex items-center gap-1">
            <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" /> Rejected
          </p>
          <p className="text-xl font-bold text-rose-900 mt-1 tabular-nums">
            {validation.metrics.rejected_findings}
          </p>
        </button>
        <button
          type="button"
          onClick={() => setFilter('all')}
          className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-left hover:bg-slate-100"
        >
          <p className="text-xs font-medium text-slate-700">Show All</p>
          <p className="text-xl font-bold text-slate-900 mt-1 tabular-nums">
            {validation.metrics.total_findings}
          </p>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-xl border border-slate-200 p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Analysis Quality Metrics</h3>
          <div className="space-y-2.5">
            {metricBars.map((m) => {
              const pct = Math.round(Math.max(0, Math.min(1, m.value)) * 100)
              return (
                <div key={m.label} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-600">{m.label}</span>
                    <span className="font-semibold text-slate-900 tabular-nums">{pct}%</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                    <div className="h-full rounded-full bg-blue-600" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-slate-500" aria-hidden="true" />
            Duplicates & Contradictions
          </h3>
          {(validation.duplicate_groups?.length ?? 0) === 0 &&
          (validation.contradictions?.length ?? 0) === 0 ? (
            <p className="text-xs text-slate-500">
              No cross-agent duplicates or contradictions flagged.
            </p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {validation.duplicate_groups?.map((g) => (
                <div
                  key={g.group_id}
                  className="rounded-lg border border-indigo-100 bg-indigo-50/60 p-3 text-xs space-y-1"
                >
                  <p className="font-semibold text-indigo-900">
                    {g.group_id}: Merged {g.duplicate_finding_ids.join(', ')} into {g.primary_finding_id}
                  </p>
                  <p className="text-indigo-800">{g.canonical_issue}</p>
                  <p className="text-indigo-700">
                    Sources: {g.source_agents.map(formatAgentLabel).join(', ')}
                  </p>
                </div>
              ))}
              {validation.contradictions?.map((c) => (
                <div
                  key={c.contradiction_id}
                  className={`rounded-lg border p-3 text-xs space-y-1 ${
                    c.functional_vs_usability
                      ? 'border-sky-100 bg-sky-50/60'
                      : 'border-amber-200 bg-amber-50/70'
                  }`}
                >
                  <p className="font-semibold text-slate-900">
                    {c.contradiction_id} ({c.contradiction_type.replace(/_/g, ' ')})
                  </p>
                  <p className="text-slate-700">{c.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">
            Audited Findings ({filteredFindings.length})
          </h3>
          {filter !== 'all' && (
            <button
              type="button"
              onClick={() => setFilter('all')}
              className="text-xs font-medium text-blue-600 hover:underline"
            >
              Clear filter ({filter.replace('_', ' ')})
            </button>
          )}
        </div>

        {filteredFindings.length === 0 ? (
          <p className="text-xs text-slate-500 py-3">No findings match the active filter.</p>
        ) : (
          <div className="space-y-2.5">
            {filteredFindings.map((item) => (
              <div
                key={`${item.finding_id}-${item.source_agent}`}
                className="rounded-lg border border-slate-200 p-3.5 text-xs space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">
                    [{item.finding_id}] {item.issue}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`px-2 py-0.5 rounded-full border font-medium capitalize ${severityBadgeClass(
                        item.severity,
                      )}`}
                    >
                      {item.severity}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full border font-medium capitalize ${validationBadgeClass(
                        item.validation_status,
                      )}`}
                    >
                      {item.validation_status.replace('_', ' ')}
                    </span>
                  </div>
                </div>
                <p className="text-slate-600">
                  Sources: <strong className="text-slate-800">{item.source_agents.map(formatAgentLabel).join(', ')}</strong> ·
                  Evidence: <strong className="text-slate-800">{item.evidence_quality}</strong> ({item.evidence_source}) ·
                  Estimated Confidence:{' '}
                  <strong className="text-slate-800">
                    {item.confidence !== null ? `${Math.round(item.confidence * 100)}%` : 'N/A'} ({item.confidence_tier})
                  </strong>
                </p>
                {item.validation_reasons.length > 0 && (
                  <ul className="text-slate-600 list-disc list-inside space-y-0.5">
                    {item.validation_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
