import type { SeverityCounts } from '../../types/analysis'

interface SeverityChartProps {
  counts: SeverityCounts
  title?: string
}

const ROWS: Array<{ key: keyof SeverityCounts; label: string; barColor: string }> = [
  { key: 'critical', label: 'Critical', barColor: 'bg-rose-600' },
  { key: 'high', label: 'High', barColor: 'bg-orange-500' },
  { key: 'medium', label: 'Medium', barColor: 'bg-amber-500' },
  { key: 'low', label: 'Low', barColor: 'bg-sky-500' },
  { key: 'info', label: 'Info', barColor: 'bg-slate-400' },
]

export function SeverityChart({
  counts,
  title = 'Findings by Severity',
}: SeverityChartProps) {
  const maxVal = Math.max(1, ...ROWS.map((r) => counts[r.key] ?? 0))
  const total = ROWS.reduce((sum, r) => sum + (counts[r.key] ?? 0), 0)

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-2xs">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        <span className="text-xs text-slate-500 tabular-nums">{total} total</span>
      </div>
      <div className="space-y-3">
        {ROWS.map((row) => {
          const val = counts[row.key] ?? 0
          const widthPct = total === 0 ? 0 : Math.round((val / maxVal) * 100)
          return (
            <div key={row.key} className="space-y-1">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-700">{row.label}</span>
                <span className="font-semibold text-slate-900 tabular-nums">{val}</span>
              </div>
              <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${row.barColor}`}
                  style={{ width: `${widthPct}%` }}
                />
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
