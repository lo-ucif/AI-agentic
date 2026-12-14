export type SeverityLevel = 'critical' | 'high' | 'medium' | 'low' | 'info'

export type WorkflowStepKey =
  | 'image_processing'
  | 'perception'
  | 'visual_design'
  | 'usability'
  | 'accessibility'
  | 'ux_heuristics'
  | 'content_architecture'
  | 'browser'
  | 'recommendation'
  | 'validation'

export type StepStatus = 'pending' | 'running' | 'success' | 'failed' | 'skipped' | 'cancelled'

export type RunStatus = 'queued' | 'running' | 'cancelling' | 'completed' | 'failed' | 'cancelled'

export type ValidationFindingStatus =
  | 'validated'
  | 'needs_review'
  | 'rejected'
  | 'duplicate'
  | 'uncertain'

export interface SeverityCounts {
  critical: number
  high: number
  medium: number
  low: number
  info: number
}

export interface ImageInfo {
  image_id: string
  filename: string
  width: number
  height: number
  format: string
  channels: number
}

export interface SpecialistFinding {
  issue: string
  category: string
  severity: SeverityLevel
  evidence: string
  recommendation: string
  confidence: number
  uncertain?: boolean
}

export interface HeuristicEvaluationItem {
  heuristic_number: number
  heuristic_name: string
  evaluation: string
  detected_issue?: string | null
  severity: SeverityLevel
  recommendation?: string | null
  uncertain?: boolean
}

export interface SpecialistAgentResult {
  agent_name: string
  status: 'success' | 'partial' | 'error'
  summary: string
  findings: SpecialistFinding[]
  heuristic_evaluations?: HeuristicEvaluationItem[]
  limitations?: string[]
  execution_metadata?: {
    model?: string
    execution_time?: number
    vision_used?: boolean
    input_tokens?: number | null
    output_tokens?: number | null
  }
}

export interface BrowserInteractionItem {
  element: string
  selector?: string
  action: string
  status: string
  evidence_status?: string
  observation: string
  before_url?: string
  after_url?: string
}

export interface BrowserNavigationItem {
  label: string
  href?: string | null
  final_url?: string
  http_status?: number
  redirected?: boolean
  destination_type?: string
  status: string
  evidence_status?: string
  observation: string
}

export interface BrowserFormItem {
  form_selector: string
  method: string
  external_action?: boolean
  field_count: number
  has_submit_button: boolean
  submit_disabled: boolean
  checks: Record<string, unknown>
  issues: Array<{ field?: string; issue: string; severity?: string }>
}

export interface BrowserAnalysisResult {
  status: string
  page_info?: {
    url: string
    title: string
    load_status?: number
    viewport?: { width: number; height: number }
    page_dimensions?: { scroll_width: number; scroll_height: number }
  }
  elements?: Record<string, Array<Record<string, unknown>>>
  interactions?: BrowserInteractionItem[]
  navigation_results?: BrowserNavigationItem[]
  form_results?: BrowserFormItem[]
  console_errors?: Array<{ type: string; severity: string; message: string }>
  network_errors?: Array<{ type: string; severity: string; url: string; method?: string; status?: number | null }>
  screenshots?: Array<{ label: string; filename: string; path: string; full_page: boolean; url: string }>
  execution_metadata?: {
    browser_type?: string
    headless?: boolean
    execution_time?: number
  }
}

export interface ValidatedFinding {
  finding_id: string
  source_agent: string
  source_agents: string[]
  issue: string
  category: string
  severity: SeverityLevel | string
  recommended_severity?: string | null
  severity_assessment?: string
  evidence: string
  evidence_source: string
  evidence_quality: string
  verification_status: string
  recommendation: string
  confidence: number | null
  confidence_tier: string
  confidence_is_estimated: boolean
  uncertain: boolean
  validation_status: ValidationFindingStatus
  validation_reasons: string[]
  duplicate_of?: string | null
  contradiction_with: string[]
}

export interface DuplicateGroup {
  group_id: string
  primary_finding_id: string
  duplicate_finding_ids: string[]
  source_agents: string[]
  canonical_issue: string
  similarity_score: number
  reason: string
}

export interface ContradictionItem {
  contradiction_id: string
  contradiction_type: string
  finding_ids: string[]
  agents: string[]
  subject: string
  functional_vs_usability: boolean
  requires_manual_review: boolean
  explanation: string
}

export interface RecommendationValidationItem {
  recommendation_id: string
  recommendation: string
  category: string
  severity: string
  impact_priority: string
  addressed_finding_ids: string[]
  is_generic: boolean
  is_unrelated: boolean
  contradicts_recommendation_ids: string[]
  status: string
  reasons: string[]
}

export interface QualityMetrics {
  score_scope: string
  overall_quality_score: number
  evidence_completeness: number
  confidence_quality: number
  finding_consistency: number
  duplicate_rate: number
  uniqueness_score: number
  recommendation_relevance: number
  validation_coverage: number
  specialist_agent_coverage: number
  weights?: Record<string, number>
  formula?: string
}

export interface ValidationResult {
  validation_status: 'completed' | 'failed'
  overall_quality_score: number
  summary: string
  metrics: {
    total_findings: number
    validated_findings: number
    needs_review: number
    uncertain_findings?: number
    rejected_findings: number
    duplicate_findings: number
    average_confidence: number
  }
  validated_findings: ValidatedFinding[]
  duplicate_groups: DuplicateGroup[]
  contradictions: ContradictionItem[]
  recommendation_validation: RecommendationValidationItem[]
  quality_metrics: QualityMetrics
  error?: { message?: string; error_code?: string }
}

export interface WorkflowErrorItem {
  agent: string
  stage: string
  error_code: string
  status_code?: number | null
  message: string
  timestamp?: string
}

export interface WorkflowResultPayload {
  status: 'success' | 'partial_success' | 'failed'
  summary: string
  perception?: {
    agent_name: string
    status: string
    interface_description?: string
    interface_regions?: Array<Record<string, unknown>>
    components?: Array<Record<string, unknown>>
    limitations?: string[]
  } | null
  specialist_results?: Record<string, SpecialistAgentResult | null>
  browser_analysis?: BrowserAnalysisResult | null
  recommendations?: SpecialistAgentResult | null
  validation?: ValidationResult | null
  errors?: WorkflowErrorItem[]
  execution_metadata?: {
    workflow_id?: string
    mode?: string
    status?: string
    started_at?: string
    completed_at?: string
    execution_time?: number
    browser?: string
    validation?: string
    agents?: Record<string, string>
    optimization_metrics?: OptimizationMetrics | null
  }
}

export interface AgentApiStatusItem {
  agent_name: string
  provider: string
  model: string
  api_key_configured: boolean
  has_dedicated_key: boolean
  key_group: string
  input_token_budget: number
  output_token_budget: number
  connection_status: string
}

export interface SystemAgentsStatusResponse {
  success: boolean
  agents: AgentApiStatusItem[]
  total_agents: number
  dedicated_keys_count: number
}

export interface AgentTelemetryItem {
  agent_name: string
  model: string
  key_group: string
  has_dedicated_key: boolean
  connection_status: string
  execution_status: string
  input_tokens: number
  output_tokens: number
  total_tokens: number
  input_token_budget: number
  output_token_budget: number
  budget_utilization_pct: number
  request_count: number
  avg_execution_ms: number
  http_429_count: number
  http_413_count: number
  retry_count: number
  last_error?: string | null
}

export interface RateLimitEventItem {
  timestamp: string
  agent: string
  key_group: string
  status_code?: number | null
  retry_after?: number | null
  backoff_s?: number
  attempt?: number
  action: string
  detail?: string
}

export interface KeyQueueStatus {
  key_group: string
  max_concurrent: number
  active_requests: number
  queue_depth: number
  request_count: number
  http_429_count: number
  http_413_count: number
  retry_count: number
  in_cooldown: boolean
}

export interface ContextAuditItem {
  agent_name: string
  payload_bytes: number
  estimated_tokens: number
  token_budget: number
  budget_utilization_pct: number
  filtered_items_count: number
  removed_duplicates: number
  shrink_level: number
  validation_status: string
}

export interface OcrOptimizationMetrics {
  original_dimensions: { width: number; height: number }
  original_word_count: number
  original_element_count: number
  original_text_chars: number
  filtered_element_count: number
  removed_duplicates: number
  removed_noise: number
  optimized_text_chars: number
  processing_time_ms: number
  detected_components?: number
}

export interface OptimizationMetrics {
  agents: AgentTelemetryItem[]
  token_usage: {
    total_input_tokens: number
    total_output_tokens: number
    total_tokens: number
    total_requests: number
  }
  rate_limits: {
    total_http_429: number
    total_http_413: number
    total_retries: number
    queues: KeyQueueStatus[]
    events: RateLimitEventItem[]
  }
  context_controller: ContextAuditItem[]
  ocr_metrics?: OcrOptimizationMetrics | null
}

export interface SummaryMetrics {
  quality_score: number | null
  total_findings: number
  validated_findings: number
  needs_review: number
  rejected_findings: number
  duplicate_findings: number
  average_confidence: number
  severity_counts: SeverityCounts
}

export interface AnalysisSummaryItem {
  analysis_id: string
  image_id: string
  filename: string
  preview_url: string
  website_url?: string | null
  mode: 'screenshot_only' | 'screenshot_and_url'
  status: RunStatus
  created_at: string
  updated_at: string
  completed_at?: string | null
  quality_score: number | null
  total_findings: number
  severity_counts: SeverityCounts
  error?: string | null
}

export interface AnalysisRecord {
  analysis_id: string
  image_id: string
  filename: string
  preview_url: string
  image: ImageInfo
  website_url?: string | null
  mode: 'screenshot_only' | 'screenshot_and_url'
  status: RunStatus
  created_at: string
  updated_at: string
  completed_at?: string | null
  steps: Record<WorkflowStepKey | string, StepStatus>
  summary_metrics: SummaryMetrics
  result?: WorkflowResultPayload | null
  error?: string | null
}

export interface AnalysisStatusResponse {
  analysis_id: string
  status: RunStatus
  mode: 'screenshot_only' | 'screenshot_and_url'
  website_url?: string | null
  steps: Record<WorkflowStepKey | string, StepStatus>
  completed_steps: number
  total_steps: number
  progress_percent: number
  updated_at: string
  completed_at?: string | null
  error?: string | null
  can_cancel: boolean
}

export interface DashboardOverview {
  total_analyses: number
  completed_analyses: number
  failed_analyses: number
  cancelled_analyses: number
  running_analyses: number
  average_quality_score: number | null
}

export interface AnalysesListResponse {
  overview: DashboardOverview
  analyses: AnalysisSummaryItem[]
}

export interface StartAnalysisResponse {
  success: boolean
  analysis_id: string
  status: RunStatus
  mode: 'screenshot_only' | 'screenshot_and_url'
  image: ImageInfo
  preview_url: string
  website_url?: string | null
  steps: Record<string, StepStatus>
  created_at: string
}
