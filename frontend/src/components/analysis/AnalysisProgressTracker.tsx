import { CheckCircle2, Clock, Loader2, MinusCircle, XCircle } from 'lucide-react'
import type { AnalysisStatusResponse, StepStatus, WorkflowStepKey } from '../../types/analysis'
import { formatAgentLabel, stepBadgeClass } from '../../utils/formatters'

interface AnalysisProgressTrackerProps {
  statusData: AnalysisStatusResponse
  cancelling?: boolean
  onCancel?: () => void
}

const ORDERED_STEPS: WorkflowStepKey[] = [
  'image_processing',
  'perception',
  'visual_design',
  'usability',
  'accessibility',
  'ux_heuristics',
  'content_architecture',
  'browser',
  'recommendation',
  'validation',
]

function StepIcon({ status }: { status: StepStatus | string }) {
  switch (status) {
    case 'success':
      return <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" aria-hidden="true" />
    case 'running':
      return <Loader2 className="h-4 w-4 text-blue-600 animate-spin shrink-0" aria-hidden="true" />
    case 'failed':
      return <XCircle className="h-4 w-4 text-rose-600 shrink-0" aria-hidden="true" />
    case 'skipped':
    case 'cancelled':
      return <MinusCircle className="h-4 w-4 text-slate-400 shrink-0" aria-hidden="true" />
    default:
      return <Clock className="h-4 w-4 text-slate-400 shrink-0" aria-hidden="true" />
  }
}

export function AnalysisProgressTracker({
  statusData,
  cancelling = false,
  onCancel,
}: AnalysisProgressTrackerProps) {
  const isActive = ['queued', 'running', 'cancelling'].includes(statusData.status)

  return (
    <section
      aria-live="polite"
      className="bg-white rounded-xl border border-slate-200 p-5 shadow-2xs space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Backend Workflow Progress</h2>
          <p className="text-xs text-slate-500">
            Live state from LangGraph execution ({statusData.completed_steps}/{statusData.total_steps}{' '}
            stages settled)
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold text-slate-800 tabular-nums">
            {statusData.progress_percent}%
          </span>
          {statusData.can_cancel && onCancel && (
            <button
              type="button"
              disabled={cancelling}
              onClick={onCancel}
              className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
            >
              {cancelling ? 'Cancelling...' : 'Cancel Analysis'}
            </button>
          )}
        </div>
      </div>

      <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-300 ${
            statusData.status === 'failed'
              ? 'bg-rose-600'
              : statusData.status === 'cancelled'
                ? 'bg-orange-500'
                : isActive
                  ? 'bg-blue-600'
                  : 'bg-emerald-600'
          }`}
          style={{ width: `${statusData.progress_percent}%` }}
        />
      </div>

      <ol className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
        {ORDERED_STEPS.map((key, index) => {
          const st = (statusData.steps?.[key] ?? 'pending') as StepStatus
          return (
            <li
              key={key}
              className="rounded-lg border border-slate-200 bg-slate-50/60 px-3 py-2.5 flex items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2 min-w-0">
                <StepIcon status={st} />
                <div className="min-w-0">
                  <p className="text-[11px] text-slate-400 font-medium">Step {index + 1}</p>
                  <p className="text-xs font-semibold text-slate-800 truncate">
                    {formatAgentLabel(key)}
                  </p>
                </div>
              </div>
              <span
                className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-medium capitalize shrink-0 ${stepBadgeClass(
                  st,
                )}`}
              >
                {st}
              </span>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
