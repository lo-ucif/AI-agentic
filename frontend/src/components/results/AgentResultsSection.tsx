import { useMemo, useState } from 'react'
import { Bot, Sparkles } from 'lucide-react'
import type {
  BrowserAnalysisResult,
  SpecialistAgentResult,
  SpecialistFinding,
  ValidatedFinding,
} from '../../types/analysis'
import { formatAgentLabel, severityBadgeClass, validationBadgeClass } from '../../utils/formatters'
import { BrowserResultsPanel } from './BrowserResultsPanel'

interface AgentResultsSectionProps {
  specialistResults?: Record<string, SpecialistAgentResult | null>
  browserAnalysis?: BrowserAnalysisResult | null
  recommendations?: SpecialistAgentResult | null
  validatedFindings?: ValidatedFinding[]
  mode: string
}

type TabKey =
  | 'visual_design'
  | 'usability'
  | 'accessibility'
  | 'ux_heuristics'
  | 'content_architecture'
  | 'browser'
  | 'recommendation'

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'visual_design', label: 'Visual Design' },
  { key: 'usability', label: 'Usability' },
  { key: 'accessibility', label: 'Accessibility' },
  { key: 'ux_heuristics', label: 'UX Heuristics' },
  { key: 'content_architecture', label: 'Content Architecture' },
  { key: 'browser', label: 'Playwright Results' },
  { key: 'recommendation', label: 'Recommendations' },
]

function FindingCard({
  finding,
  sourceAgent,
  validationRecord,
}: {
  finding: SpecialistFinding
  sourceAgent: string
  validationRecord?: ValidatedFinding
}) {
  const valStatus = validationRecord?.validation_status ?? 'unvalidated'

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1 min-w-0">
          <h3 className="text-sm font-semibold text-slate-900">{finding.issue}</h3>
          <p className="text-xs text-slate-500">
            Category: <span className="font-medium text-slate-700">{finding.category}</span> · Source:{' '}
            <span className="font-medium text-slate-700">{formatAgentLabel(sourceAgent)}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <span
            className={`px-2.5 py-0.5 rounded-full border text-xs font-semibold capitalize ${severityBadgeClass(
              finding.severity,
            )}`}
          >
            {finding.severity}
          </span>
          <span
            className={`px-2.5 py-0.5 rounded-full border text-xs font-medium capitalize ${validationBadgeClass(
              valStatus,
            )}`}
          >
            {valStatus.replace('_', ' ')}
          </span>
          <span className="px-2.5 py-0.5 rounded-full border border-slate-200 bg-slate-50 text-xs font-medium text-slate-700 tabular-nums">
            Conf: {Math.round((finding.confidence ?? 0) * 100)}%
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        <div className="rounded-lg bg-slate-50 border border-slate-100 p-3">
          <p className="font-semibold text-slate-700 uppercase tracking-wider text-[11px] mb-1">
            Supporting Evidence
          </p>
          <p className="text-slate-600 leading-relaxed">{finding.evidence}</p>
        </div>
        <div className="rounded-lg bg-blue-50/50 border border-blue-100 p-3">
          <p className="font-semibold text-blue-900 uppercase tracking-wider text-[11px] mb-1">
            Recommendation
          </p>
          <p className="text-slate-700 leading-relaxed">{finding.recommendation}</p>
        </div>
      </div>
    </article>
  )
}

export function AgentResultsSection({
  specialistResults,
  browserAnalysis,
  recommendations,
  validatedFindings = [],
  mode,
}: AgentResultsSectionProps) {
  const [activeTab, setActiveTab] = useState<TabKey>('visual_design')

  const validationLookup = useMemo(() => {
    const map = new Map<string, ValidatedFinding>()
    for (const v of validatedFindings) {
      map.set(`${v.source_agent}::${v.issue}`, v)
    }
    return map
  }, [validatedFindings])

  const getTabCount = (key: TabKey): number => {
    if (key === 'browser') {
      return (
        (browserAnalysis?.interactions?.length ?? 0) +
        (browserAnalysis?.navigation_results?.length ?? 0) +
        (browserAnalysis?.form_results?.length ?? 0)
      )
    }
    if (key === 'recommendation') {
      return recommendations?.findings?.length ?? 0
    }
    return specialistResults?.[key]?.findings?.length ?? 0
  }

  const activeAgentPayload: SpecialistAgentResult | null | undefined =
    activeTab === 'recommendation'
      ? recommendations
      : activeTab === 'browser'
        ? null
        : specialistResults?.[activeTab]

  return (
    <section className="bg-white rounded-xl border border-slate-200 shadow-2xs overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <Bot className="h-5 w-5 text-blue-600" aria-hidden="true" />
          <h2 className="text-base font-semibold text-slate-900">Agent & Browser Results</h2>
        </div>
        <span className="text-xs text-slate-500">Select a specialist domain to inspect evidence</span>
      </div>

      <div
        role="tablist"
        aria-label="Analysis Result Sections"
        className="flex flex-wrap gap-1.5 px-5 py-3 bg-slate-50 border-b border-slate-200"
      >
        {TABS.map((tab) => {
          const isSelected = activeTab === tab.key
          const count = getTabCount(tab.key)
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={isSelected}
              onClick={() => setActiveTab(tab.key)}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                isSelected
                  ? 'bg-blue-600 text-white shadow-2xs'
                  : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-100'
              }`}
            >
              <span>{tab.label}</span>
              <span
                className={`px-1.5 py-0.2 rounded-full text-[11px] tabular-nums ${
                  isSelected ? 'bg-blue-500 text-white' : 'bg-slate-100 text-slate-600'
                }`}
              >
                {count}
              </span>
            </button>
          )
        })}
      </div>

      <div role="tabpanel" className="p-5 space-y-4">
        {activeTab === 'browser' ? (
          <BrowserResultsPanel browser={browserAnalysis} mode={mode} />
        ) : !activeAgentPayload ? (
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
            No result available for {formatAgentLabel(activeTab)}.
          </div>
        ) : (
          <>
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {formatAgentLabel(activeTab)} Summary
                </p>
                {activeAgentPayload.execution_metadata?.model && (
                  <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    {activeAgentPayload.execution_metadata.model}
                  </span>
                )}
              </div>
              <p className="text-sm text-slate-800">{activeAgentPayload.summary}</p>
              {activeAgentPayload.limitations && activeAgentPayload.limitations.length > 0 && (
                <ul className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 space-y-0.5">
                  {activeAgentPayload.limitations.map((lim, idx) => (
                    <li key={idx}>Note: {lim}</li>
                  ))}
                </ul>
              )}
            </div>

            {activeAgentPayload.findings.length === 0 ? (
              <p className="text-sm text-slate-500 py-4 text-center">
                No issues reported by {formatAgentLabel(activeTab)}.
              </p>
            ) : (
              <div className="space-y-3">
                {activeAgentPayload.findings.map((finding, idx) => (
                  <FindingCard
                    key={idx}
                    finding={finding}
                    sourceAgent={activeTab}
                    validationRecord={validationLookup.get(`${activeTab}::${finding.issue}`)}
                  />
                ))}
              </div>
            )}

            {activeTab === 'ux_heuristics' &&
              activeAgentPayload.heuristic_evaluations &&
              activeAgentPayload.heuristic_evaluations.length > 0 && (
                <div className="pt-2 space-y-3">
                  <h3 className="text-sm font-semibold text-slate-900">
                    Nielsen 10 Heuristics Breakdown
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {activeAgentPayload.heuristic_evaluations.map((h) => (
                      <div
                        key={h.heuristic_number}
                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">
                            {h.heuristic_number}. {h.heuristic_name}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full border text-[11px] font-medium capitalize ${severityBadgeClass(
                              h.severity,
                            )}`}
                          >
                            {h.severity}
                          </span>
                        </div>
                        <p className="text-slate-600">{h.evaluation}</p>
                        {h.detected_issue && (
                          <p className="text-rose-700 font-medium">Issue: {h.detected_issue}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
          </>
        )}
      </div>
    </section>
  )
}
