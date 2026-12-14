import { AlertTriangle, CheckCircle2, Globe, Monitor, Terminal } from 'lucide-react'
import type { BrowserAnalysisResult } from '../../types/analysis'

interface BrowserResultsPanelProps {
  browser: BrowserAnalysisResult | null | undefined
  mode: string
}

export function BrowserResultsPanel({ browser, mode }: BrowserResultsPanelProps) {
  if (!browser) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
        {mode === 'screenshot_only'
          ? 'Playwright browser inspection was skipped because this evaluation ran in Screenshot Only mode.'
          : 'No Playwright browser inspection payload was recorded (check workflow errors if browser execution failed).'}
      </div>
    )
  }

  const pageInfo = browser.page_info
  const interactions = browser.interactions ?? []
  const navResults = browser.navigation_results ?? []
  const formResults = browser.form_results ?? []
  const consoleErrors = browser.console_errors ?? []
  const networkErrors = browser.network_errors ?? []

  return (
    <div className="space-y-5">
      {pageInfo && (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <Globe className="h-5 w-5 text-blue-600 shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-sm font-semibold text-slate-900 truncate">
                {pageInfo.title || 'Inspected Page'}
              </p>
              <p className="text-xs text-slate-500 truncate">{pageInfo.url}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
            {pageInfo.load_status !== undefined && (
              <span className="px-2.5 py-1 rounded-md bg-white border border-slate-200 font-medium">
                HTTP {pageInfo.load_status}
              </span>
            )}
            {pageInfo.viewport && (
              <span className="px-2.5 py-1 rounded-md bg-white border border-slate-200 inline-flex items-center gap-1">
                <Monitor className="h-3.5 w-3.5" aria-hidden="true" />
                {pageInfo.viewport.width}x{pageInfo.viewport.height}
              </span>
            )}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">
            UI Interactions ({interactions.length})
          </h3>
          {interactions.length === 0 ? (
            <p className="text-xs text-slate-500">No safe interactive button actions recorded.</p>
          ) : (
            <ul className="space-y-2">
              {interactions.map((item, idx) => (
                <li key={idx} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800">{item.element}</span>
                    <span className="px-2 py-0.5 rounded bg-white border border-slate-200 font-medium">
                      {item.action} / {item.status}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{item.observation}</p>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">
            Navigation Audit ({navResults.length})
          </h3>
          {navResults.length === 0 ? (
            <p className="text-xs text-slate-500">No navigation links analyzed.</p>
          ) : (
            <ul className="space-y-2">
              {navResults.map((nav, idx) => (
                <li key={idx} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-800 truncate">{nav.label}</span>
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-slate-200 font-medium">
                      {nav.status === 'ok' ? (
                        <CheckCircle2 className="h-3 w-3 text-emerald-600" aria-hidden="true" />
                      ) : (
                        <AlertTriangle className="h-3 w-3 text-amber-600" aria-hidden="true" />
                      )}
                      {nav.http_status ? `HTTP ${nav.http_status}` : nav.status}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{nav.observation}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">
            Forms Checked ({formResults.length})
          </h3>
          {formResults.length === 0 ? (
            <p className="text-xs text-slate-500">No HTML forms discovered on the inspected page.</p>
          ) : (
            <ul className="space-y-2">
              {formResults.map((form, idx) => (
                <li key={idx} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-800">{form.form_selector}</span>
                    <span className="text-slate-500">
                      {form.field_count} field(s) · {form.issues.length} issue(s)
                    </span>
                  </div>
                  {form.issues.map((iss, j) => (
                    <p key={j} className="text-amber-700 font-medium">
                      • {iss.issue}
                    </p>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Terminal className="h-4 w-4 text-slate-500" aria-hidden="true" />
            Console & Network Errors ({consoleErrors.length + networkErrors.length})
          </h3>
          {consoleErrors.length === 0 && networkErrors.length === 0 ? (
            <p className="text-xs text-emerald-700 font-medium">
              No console errors or HTTP network failures captured.
            </p>
          ) : (
            <ul className="space-y-2">
              {consoleErrors.map((err, idx) => (
                <li key={`c-${idx}`} className="rounded-lg border border-rose-100 bg-rose-50/70 p-2.5 text-xs">
                  <span className="font-semibold text-rose-800 uppercase">[{err.type}]</span>{' '}
                  <span className="text-slate-800">{err.message}</span>
                </li>
              ))}
              {networkErrors.map((err, idx) => (
                <li key={`n-${idx}`} className="rounded-lg border border-orange-100 bg-orange-50/70 p-2.5 text-xs">
                  <span className="font-semibold text-orange-800 uppercase">
                    [HTTP {err.status ?? 'FAILED'}]
                  </span>{' '}
                  <span className="text-slate-800">{err.url}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
