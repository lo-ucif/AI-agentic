import { useCallback, useEffect, useState } from 'react'
import { extractApiErrorMessage } from '../services/api'
import { cancelAnalysis, getAnalysis, getAnalysisStatus } from '../services/analysisService'
import type { AnalysisRecord, AnalysisStatusResponse } from '../types/analysis'

interface UseAnalysisPollingReturn {
  record: AnalysisRecord | null
  liveStatus: AnalysisStatusResponse | null
  loading: boolean
  cancelling: boolean
  error: string | null
  refresh: () => Promise<void>
  handleCancel: () => Promise<void>
}

export function useAnalysisPolling(analysisId: string | undefined): UseAnalysisPollingReturn {
  const [record, setRecord] = useState<AnalysisRecord | null>(null)
  const [liveStatus, setLiveStatus] = useState<AnalysisStatusResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [cancelling, setCancelling] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    if (!analysisId) return
    try {
      setError(null)
      const data = await getAnalysis(analysisId)
      setRecord(data)
      const steps = data.steps || {}
      const totalSteps = Object.keys(steps).length || 10
      const completedSteps = Object.values(steps).filter((s) =>
        ['success', 'failed', 'skipped', 'cancelled'].includes(s),
      ).length
      setLiveStatus({
        analysis_id: data.analysis_id,
        status: data.status,
        mode: data.mode,
        website_url: data.website_url,
        steps: data.steps,
        completed_steps: completedSteps,
        total_steps: totalSteps,
        progress_percent: Math.round((completedSteps / totalSteps) * 100),
        updated_at: data.updated_at,
        completed_at: data.completed_at,
        error: data.error,
        can_cancel: data.status === 'queued' || data.status === 'running',
      })
    } catch (err) {
      setError(extractApiErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [analysisId])

  useEffect(() => {
    setLoading(true)
    void refresh()
  }, [refresh])

  useEffect(() => {
    if (!analysisId || !liveStatus) return
    const isActive = ['queued', 'running', 'cancelling'].includes(liveStatus.status)
    if (!isActive) return

    const timer = window.setInterval(async () => {
      try {
        const st = await getAnalysisStatus(analysisId)
        setLiveStatus(st)
        if (!['queued', 'running', 'cancelling'].includes(st.status)) {
          const full = await getAnalysis(analysisId)
          setRecord(full)
        }
      } catch (err) {
        setError(extractApiErrorMessage(err))
      }
    }, 1200)

    return () => window.clearInterval(timer)
  }, [analysisId, liveStatus?.status])

  const handleCancel = useCallback(async () => {
    if (!analysisId) return
    try {
      setCancelling(true)
      await cancelAnalysis(analysisId)
      await refresh()
    } catch (err) {
      setError(extractApiErrorMessage(err))
    } finally {
      setCancelling(false)
    }
  }, [analysisId, refresh])

  return {
    record,
    liveStatus,
    loading,
    cancelling,
    error,
    refresh,
    handleCancel,
  }
}
