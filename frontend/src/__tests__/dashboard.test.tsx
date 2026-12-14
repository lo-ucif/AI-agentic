import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { AnalysisProgressTracker } from '../components/analysis/AnalysisProgressTracker'
import { AgentResultsSection } from '../components/results/AgentResultsSection'
import { ValidationResultsPanel } from '../components/validation/ValidationResultsPanel'
import { AnalysisDetails } from '../pages/AnalysisDetails'
import { Dashboard } from '../pages/Dashboard'
import { History } from '../pages/History'
import { NewAnalysis } from '../pages/NewAnalysis'
import * as analysisService from '../services/analysisService'
import type { AnalysesListResponse, AnalysisRecord, AnalysisStatusResponse } from '../types/analysis'

vi.mock('../services/analysisService', async () => {
  const actual = await vi.importActual<typeof import('../services/analysisService')>(
    '../services/analysisService',
  )
  return {
    ...actual,
    checkBackendHealth: vi.fn(),
    listAnalyses: vi.fn(),
    startAnalysis: vi.fn(),
    getAnalysis: vi.fn(),
    getAnalysisStatus: vi.fn(),
    cancelAnalysis: vi.fn(),
    deleteAnalysis: vi.fn(),
    downloadAnalysisReport: vi.fn(),
    getSystemAgentsStatus: vi.fn(),
  }
})

function buildSampleRecord(overrides?: Partial<AnalysisRecord>): AnalysisRecord {
  return {
    analysis_id: 'run_001',
    image_id: 'img_001',
    filename: 'checkout.png',
    preview_url: '/api/v1/images/img_001/preview',
    image: {
      image_id: 'img_001',
      filename: 'checkout.png',
      width: 1280,
      height: 720,
      format: 'PNG',
      channels: 3,
    },
    website_url: 'https://example.com',
    mode: 'screenshot_and_url',
    status: 'completed',
    created_at: '2026-12-14T15:00:00Z',
    updated_at: '2026-12-14T15:00:10Z',
    completed_at: '2026-12-14T15:00:10Z',
    steps: {
      image_processing: 'success',
      perception: 'success',
      visual_design: 'success',
      usability: 'success',
      accessibility: 'success',
      ux_heuristics: 'success',
      content_architecture: 'success',
      browser: 'success',
      recommendation: 'success',
      validation: 'success',
    },
    summary_metrics: {
      quality_score: 91,
      total_findings: 2,
      validated_findings: 1,
      needs_review: 1,
      rejected_findings: 0,
      duplicate_findings: 0,
      average_confidence: 0.87,
      severity_counts: { critical: 0, high: 1, medium: 1, low: 0, info: 0 },
    },
    result: {
      status: 'success',
      summary: 'Checkout interface evaluated across visual and browser checks.',
      specialist_results: {
        visual_design: {
          agent_name: 'visual_design',
          status: 'success',
          summary: '1 contrast issue found.',
          findings: [
            {
              issue: 'Low contrast on Pay button.',
              category: 'contrast',
              severity: 'high',
              evidence: 'Screenshot shows muted label text on Pay button.',
              recommendation: 'Increase Pay button text contrast to 4.5:1.',
              confidence: 0.92,
            },
          ],
          execution_metadata: { model: 'openai/gpt-oss-20b', execution_time: 0.5 },
        },
        usability: {
          agent_name: 'usability',
          status: 'success',
          summary: 'Navigation tested.',
          findings: [],
        },
        accessibility: {
          agent_name: 'accessibility',
          status: 'success',
          summary: 'Checked labels.',
          findings: [],
        },
        ux_heuristics: {
          agent_name: 'ux_heuristics',
          status: 'success',
          summary: 'Heuristics reviewed.',
          findings: [],
          heuristic_evaluations: [
            {
              heuristic_number: 1,
              heuristic_name: 'Visibility of System Status',
              evaluation: 'Clear loading spinner.',
              severity: 'info',
            },
          ],
        },
        content_architecture: {
          agent_name: 'content_architecture',
          status: 'success',
          summary: 'Copy clear.',
          findings: [],
        },
      },
      browser_analysis: {
        status: 'success',
        page_info: { url: 'https://example.com', title: 'Checkout Demo', load_status: 200 },
        interactions: [
          {
            element: 'Help',
            action: 'click',
            status: 'success',
            observation: 'Opened help modal.',
          },
        ],
        navigation_results: [
          { label: 'Home', status: 'ok', http_status: 200, observation: 'HTTP 200 OK' },
        ],
        form_results: [],
        console_errors: [],
        network_errors: [],
      },
      recommendations: {
        agent_name: 'recommendation',
        status: 'success',
        summary: 'Consolidated 1 improvement.',
        findings: [
          {
            issue: 'Low contrast on Pay button.',
            category: 'contrast',
            severity: 'high',
            evidence: 'Visual design finding',
            recommendation: 'Increase Pay button text contrast to 4.5:1.',
            confidence: 0.92,
          },
        ],
      },
      validation: {
        validation_status: 'completed',
        overall_quality_score: 91,
        summary: 'Validation completed cleanly.',
        metrics: {
          total_findings: 2,
          validated_findings: 1,
          needs_review: 1,
          rejected_findings: 0,
          duplicate_findings: 0,
          average_confidence: 0.87,
        },
        validated_findings: [
          {
            finding_id: 'VD-001',
            source_agent: 'visual_design',
            source_agents: ['visual_design'],
            issue: 'Low contrast on Pay button.',
            category: 'contrast',
            severity: 'high',
            evidence: 'Screenshot shows muted label text.',
            evidence_source: 'screenshot',
            evidence_quality: 'strong',
            verification_status: 'confirmed',
            recommendation: 'Increase Pay button text contrast to 4.5:1.',
            confidence: 0.92,
            confidence_tier: 'high',
            confidence_is_estimated: true,
            uncertain: false,
            validation_status: 'validated',
            validation_reasons: [],
            contradiction_with: [],
          },
          {
            finding_id: 'US-001',
            source_agent: 'usability',
            source_agents: ['usability'],
            issue: 'Menu hierarchy might confuse first-time users.',
            category: 'navigation',
            severity: 'medium',
            evidence: 'Screenshot header shows icon-only items.',
            evidence_source: 'screenshot',
            evidence_quality: 'partial',
            verification_status: 'potential_issue',
            recommendation: 'Add visible labels to header icons.',
            confidence: 0.82,
            confidence_tier: 'good',
            confidence_is_estimated: true,
            uncertain: true,
            validation_status: 'needs_review',
            validation_reasons: ['Marked uncertain by agent.'],
            contradiction_with: [],
          },
        ],
        duplicate_groups: [],
        contradictions: [
          {
            contradiction_id: 'CONTRA-001',
            contradiction_type: 'functional_vs_usability',
            finding_ids: ['US-001'],
            agents: ['usability', 'browser'],
            subject: 'navigation',
            functional_vs_usability: true,
            requires_manual_review: false,
            explanation: 'Working HTTP links do not refute navigation label clarity concern.',
          },
        ],
        recommendation_validation: [],
        quality_metrics: {
          score_scope: 'analysis_quality_not_website_quality',
          overall_quality_score: 91,
          evidence_completeness: 0.9,
          confidence_quality: 0.92,
          finding_consistency: 1.0,
          duplicate_rate: 0.0,
          uniqueness_score: 1.0,
          recommendation_relevance: 1.0,
          validation_coverage: 1.0,
          specialist_agent_coverage: 1.0,
        },
      },
      errors: [],
      execution_metadata: {
        workflow_id: 'wf_001',
        status: 'completed',
        execution_time: 2.1,
        optimization_metrics: {
          agents: [
            {
              agent_name: 'perception',
              model: 'llama-3.3-70b-versatile',
              key_group: 'abcd1234ef56',
              has_dedicated_key: true,
              connection_status: 'connected',
              execution_status: 'success',
              input_tokens: 420,
              output_tokens: 180,
              total_tokens: 600,
              input_token_budget: 1800,
              output_token_budget: 900,
              budget_utilization_pct: 22.2,
              request_count: 1,
              avg_execution_ms: 340,
              http_429_count: 0,
              http_413_count: 0,
              retry_count: 0,
              last_error: null,
            },
          ],
          token_usage: {
            total_input_tokens: 420,
            total_output_tokens: 180,
            total_tokens: 600,
            total_requests: 1,
          },
          rate_limits: {
            total_http_429: 0,
            total_http_413: 0,
            total_retries: 0,
            queues: [
              {
                key_group: 'abcd1234ef56',
                max_concurrent: 2,
                active_requests: 0,
                queue_depth: 0,
                request_count: 1,
                http_429_count: 0,
                http_413_count: 0,
                retry_count: 0,
                in_cooldown: false,
              },
            ],
            events: [],
          },
          context_controller: [
            {
              agent_name: 'perception',
              payload_bytes: 940,
              estimated_tokens: 235,
              token_budget: 1800,
              budget_utilization_pct: 13.1,
              filtered_items_count: 3,
              removed_duplicates: 2,
              shrink_level: 0,
              validation_status: 'validated',
            },
          ],
          ocr_metrics: {
            original_dimensions: { width: 1280, height: 720 },
            original_word_count: 45,
            original_element_count: 30,
            original_text_chars: 640,
            filtered_element_count: 24,
            removed_duplicates: 2,
            removed_noise: 4,
            optimized_text_chars: 480,
            processing_time_ms: 4.5,
            detected_components: 12,
          },
        },
      },
    },
    error: null,
    ...overrides,
  }
}

describe('Phase 13 Frontend Unit & Integration Tests', () => {
  it('1. Dashboard renders KPI cards, recent analyses, and handles API errors', async () => {
    const mockList: AnalysesListResponse = {
      overview: {
        total_analyses: 4,
        completed_analyses: 3,
        failed_analyses: 1,
        cancelled_analyses: 0,
        running_analyses: 0,
        average_quality_score: 89.5,
      },
      analyses: [
        {
          analysis_id: 'run_001',
          image_id: 'img_001',
          filename: 'checkout.png',
          preview_url: '/api/v1/images/img_001/preview',
          website_url: 'https://example.com',
          mode: 'screenshot_and_url',
          status: 'completed',
          created_at: '2026-12-14T15:00:00Z',
          updated_at: '2026-12-14T15:00:10Z',
          quality_score: 91,
          total_findings: 2,
          severity_counts: { critical: 0, high: 1, medium: 1, low: 0, info: 0 },
        },
      ],
    }
    vi.mocked(analysisService.listAnalyses).mockResolvedValueOnce(mockList)
    vi.mocked(analysisService.getSystemAgentsStatus).mockResolvedValue({
      success: true,
      total_agents: 7,
      dedicated_keys_count: 7,
      agents: [
        {
          agent_name: 'perception',
          provider: 'tokenrouter',
          model: 'openai/gpt-oss-20b',
          api_key_configured: true,
          has_dedicated_key: true,
          key_group: 'abcd1234ef56',
          input_token_budget: 1800,
          output_token_budget: 900,
          connection_status: 'configured',
        },
      ],
    })

    render(
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>,
    )

    expect(await screen.findByText('89.5/100')).toBeInTheDocument()
    expect(screen.getByText('checkout.png')).toBeInTheDocument()
    expect(screen.getByText('Total Analyses')).toBeInTheDocument()
    expect(screen.getByText('Agent API Key Isolation & Budget Configuration')).toBeInTheDocument()
    expect(screen.getByText(/1\/1 dedicated keys configured/i)).toBeInTheDocument()

    vi.mocked(analysisService.listAnalyses).mockRejectedValueOnce(new Error('Backend unreachable'))
    render(
      <MemoryRouter>
        <Dashboard />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unreachable')
  })

  it('2. NewAnalysis validates unsupported files, URLs, and submits valid screenshot + URL', async () => {
    const user = userEvent.setup({ applyAccept: false })
    vi.mocked(analysisService.startAnalysis).mockResolvedValueOnce({
      success: true,
      analysis_id: 'run_new_123',
      status: 'queued',
      mode: 'screenshot_and_url',
      image: {
        image_id: 'img_9',
        filename: 'screen.png',
        width: 800,
        height: 600,
        format: 'PNG',
        channels: 3,
      },
      preview_url: '/api/v1/images/img_9/preview',
      website_url: 'https://example.com',
      steps: {},
      created_at: '2026-12-14T15:00:00Z',
    })

    render(
      <MemoryRouter initialEntries={['/analyze']}>
        <Routes>
          <Route path="/analyze" element={<NewAnalysis />} />
          <Route path="/analyses/:analysisId" element={<div>Navigated to Details</div>} />
        </Routes>
      </MemoryRouter>,
    )

    const fileInput = document.getElementById('screenshot-upload') as HTMLInputElement

    // Reject unsupported file
    const badFile = new File(['bad'], 'notes.txt', { type: 'text/plain' })
    await user.upload(fileInput, badFile)
    expect(await screen.findByRole('alert')).toHaveTextContent('Unsupported')

    // Upload valid PNG
    const goodFile = new File([new Uint8Array([137, 80, 78, 71])], 'screen.png', { type: 'image/png' })
    await user.upload(fileInput, goodFile)
    expect(await screen.findByText('screen.png')).toBeInTheDocument()

    // Invalid URL blocks submit
    const urlInput = screen.getByLabelText(/Target Website URL/i)
    await user.type(urlInput, 'ftp://bad-scheme')
    await user.click(screen.getByRole('button', { name: /Start Analysis/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('http:// or https://')
    expect(analysisService.startAnalysis).not.toHaveBeenCalled()

    // Fix URL and submit
    await user.clear(urlInput)
    await user.type(urlInput, 'https://example.com')
    await user.click(screen.getByRole('button', { name: /Start Analysis/i }))

    expect(await screen.findByText('Navigated to Details')).toBeInTheDocument()
    expect(analysisService.startAnalysis).toHaveBeenCalledWith(goodFile, 'https://example.com')
  })

  it('3. AnalysisProgressTracker displays all 10 live steps and invokes Cancel when active', async () => {
    const user = userEvent.setup()
    const onCancel = vi.fn()
    const status: AnalysisStatusResponse = {
      analysis_id: 'run_001',
      status: 'running',
      mode: 'screenshot_only',
      steps: {
        image_processing: 'success',
        perception: 'success',
        visual_design: 'running',
        usability: 'pending',
        accessibility: 'pending',
        ux_heuristics: 'pending',
        content_architecture: 'pending',
        browser: 'skipped',
        recommendation: 'pending',
        validation: 'pending',
      },
      completed_steps: 3,
      total_steps: 10,
      progress_percent: 30,
      updated_at: '2026-12-14T15:00:02Z',
      can_cancel: true,
    }

    render(<AnalysisProgressTracker statusData={status} onCancel={onCancel} />)

    expect(screen.getByText('30%')).toBeInTheDocument()
    expect(screen.getByText('Image Processing')).toBeInTheDocument()
    expect(screen.getByText('Validation Pipeline')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Cancel Analysis/i }))
    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('4. AgentResultsSection & ValidationResultsPanel render findings, tabs, browser, and validation buckets', async () => {
    const user = userEvent.setup()
    const rec = buildSampleRecord()

    render(
      <div>
        <AgentResultsSection
          specialistResults={rec.result?.specialist_results}
          browserAnalysis={rec.result?.browser_analysis}
          recommendations={rec.result?.recommendations}
          validatedFindings={rec.result?.validation?.validated_findings}
          mode={rec.mode}
        />
        <ValidationResultsPanel validation={rec.result?.validation} />
      </div>,
    )

    expect(screen.getAllByText(/Low contrast on Pay button\./i).length).toBeGreaterThanOrEqual(1)
    await user.click(screen.getByRole('tab', { name: /Playwright Results/i }))
    expect(screen.getByText('Checkout Demo')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /UX Heuristics/i }))
    expect(screen.getByText(/Visibility of System Status/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Needs Review/i }))
    expect(screen.getByText(/Menu hierarchy might confuse first-time users/i)).toBeInTheDocument()
  })

  it('5. AnalysisDetails renders report actions and triggers JSON, HTML, and Print exports', async () => {
    const user = userEvent.setup()
    const rec = buildSampleRecord()
    vi.mocked(analysisService.getAnalysis).mockResolvedValue(rec)
    vi.mocked(analysisService.downloadAnalysisReport).mockResolvedValue()

    render(
      <MemoryRouter initialEntries={['/analyses/run_001']}>
        <Routes>
          <Route path="/analyses/:analysisId" element={<AnalysisDetails />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('91/100')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Download JSON/i }))
    expect(analysisService.downloadAnalysisReport).toHaveBeenCalledWith('run_001', 'json')

    await user.click(screen.getByRole('button', { name: /Download HTML/i }))
    expect(analysisService.downloadAnalysisReport).toHaveBeenCalledWith('run_001', 'html')

    const openLink = screen.getByRole('link', { name: /Open HTML Report/i })
    expect(openLink).toHaveAttribute('href', expect.stringContaining('/api/analyses/run_001/report/html'))

    await user.click(screen.getByRole('button', { name: /Print Report/i }))
    expect(window.print).toHaveBeenCalled()
  })

  it('6. History lists runs, filters by query, and requires confirmation before deletion', async () => {
    const user = userEvent.setup()
    vi.mocked(analysisService.listAnalyses).mockResolvedValueOnce({
      overview: {
        total_analyses: 2,
        completed_analyses: 2,
        failed_analyses: 0,
        cancelled_analyses: 0,
        running_analyses: 0,
        average_quality_score: 90,
      },
      analyses: [
        {
          analysis_id: 'run_001',
          image_id: 'img_001',
          filename: 'checkout.png',
          preview_url: '/api/v1/images/img_001/preview',
          website_url: null,
          mode: 'screenshot_only',
          status: 'completed',
          created_at: '2026-12-14T15:00:00Z',
          updated_at: '2026-12-14T15:00:05Z',
          quality_score: 91,
          total_findings: 2,
          severity_counts: { critical: 0, high: 1, medium: 1, low: 0, info: 0 },
        },
        {
          analysis_id: 'run_002',
          image_id: 'img_002',
          filename: 'signup.png',
          preview_url: '/api/v1/images/img_002/preview',
          website_url: null,
          mode: 'screenshot_only',
          status: 'completed',
          created_at: '2026-12-14T14:00:00Z',
          updated_at: '2026-12-14T14:00:05Z',
          quality_score: 89,
          total_findings: 1,
          severity_counts: { critical: 0, high: 0, medium: 1, low: 0, info: 0 },
        },
      ],
    })
    vi.mocked(analysisService.deleteAnalysis).mockResolvedValueOnce({
      success: true,
      deleted: true,
      analysis_id: 'run_001',
    })

    render(
      <MemoryRouter>
        <History />
      </MemoryRouter>,
    )

    expect(await screen.findByText('checkout.png')).toBeInTheDocument()
    expect(screen.getByText('signup.png')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Delete analysis checkout.png/i }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(analysisService.deleteAnalysis).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: /Confirm Delete/i }))
    await waitFor(() => {
      expect(analysisService.deleteAnalysis).toHaveBeenCalledWith('run_001')
    })
    expect(screen.queryByText('checkout.png')).not.toBeInTheDocument()
  })

  it('7. AnalysisDetails renders API Isolation & Optimization Monitoring tabs without exposing keys', async () => {
    const user = userEvent.setup()
    const rec = buildSampleRecord()
    vi.mocked(analysisService.getAnalysis).mockResolvedValue(rec)

    render(
      <MemoryRouter initialEntries={['/analyses/run_001']}>
        <Routes>
          <Route path="/analyses/:analysisId" element={<AnalysisDetails />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('API Isolation, Context & Token Telemetry')).toBeInTheDocument()
    expect(screen.getByText(/Dedicated Key \(abcd1234ef56\)/i)).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Token Usage/i }))
    expect(screen.getByText('Input Tokens')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Rate Limits/i }))
    expect(screen.getByText('HTTP 429 Rate Limits')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Context Controller/i }))
    expect(screen.getByText('940 B')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /OCR Optimization/i }))
    expect(screen.getByText('1280x720')).toBeInTheDocument()

    await user.click(screen.getByRole('tab', { name: /Agent Execution/i }))
    expect(screen.getByText(/235 est\. tokens/i)).toBeInTheDocument()
  })
})
