/**
 * PayPilot Frontend TypeScript API Types & Models
 * Perfectly aligned with backend Pydantic models in backend/api/schemas.py
 */

export type CurrencyCode = 'INR' | 'USD' | 'GBP' | 'EUR' | 'JPY';

export interface CurrencyConfig {
  code: CurrencyCode;
  symbol: string;
  name: string;
  exchangeRateToINR: number; // 1 Base Currency = X INR (e.g. 1 USD = 86.5 INR)
  locale: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  llm_provider: string;
  provider_used?: string;
  fallback_triggered?: boolean;
  llm_latency_ms?: number;
  model: string;
  is_live_llm: boolean;
  timestamp: string;
}

export interface ReadinessResponse {
  status: string;
  service: string;
  checks: {
    dataset_accessible?: boolean;
    analytics_engine_ready?: boolean;
    llm_provider_initialized?: boolean;
    job_runner_ready?: boolean;
    accepting_traffic?: boolean;
    [key: string]: boolean | undefined;
  };
  details: {
    total_transactions_loaded?: number;
    active_llm_provider?: string;
    model?: string;
    is_live_llm?: boolean;
    runner_state?: string;
    [key: string]: any;
  };
  timestamp: string;
}

export interface PrioritizedActionItem {
  rank: number;
  action: string;
  problem: string;
  affected_area: string;
  estimated_revenue_impact_inr: number;
  observed_loss_inr: number;
  confidence: number;
  effort: 'Low' | 'Medium' | 'High' | string;
  urgency: 'Low' | 'Medium' | 'High' | string;
  priority_score: number;
  reasoning: string;
  metrics?: Record<string, any> | null;
}

export interface ExecutionMetadata {
  request_id: string;
  trace_id?: string | null;
  query: string;
  detected_intent: string;
  executed_agents: string[];
  execution_duration_ms: number;
  llm_provider: string;
  provider_used?: string;
  fallback_triggered?: boolean;
  llm_latency_ms?: number;
  model: string;
  is_live_llm: boolean;
  success: boolean;
  timestamp: string;
}

export interface AnalyzeResponse {
  query: string;
  intent: string;
  agents_participated: string[];
  key_facts: Record<string, any>;
  revenue_leaks: string[];
  prioritized_actions: PrioritizedActionItem[];
  executive_recommendation: string;
  final_answer: string;
  estimated_recovery: Record<string, any>;
  llm_provider: string;
  provider_used?: string;
  fallback_triggered?: boolean;
  llm_latency_ms?: number;
  model: string;
  is_live_llm: boolean;
  node_models?: Record<string, string> | null;
  numbers_verified?: boolean;
  verified_metric_count?: number;
  unverified_claims?: string[];
  execution_metadata: ExecutionMetadata;
}

export type PipelineStageKey = 'supervisor' | 'specialists' | 'aggregator' | 'recovery';

export interface StreamStepEvent {
  stage: PipelineStageKey;
  status: 'pending' | 'running' | 'streaming' | 'completed' | string;
  intent?: string;
  agents?: string[];
  duration_ms?: number;
}

export interface StreamTokenEvent {
  delta: string;
}

export interface StreamErrorEvent {
  error?: string;
  detail?: string;
  status_code?: number;
}

export interface StreamAnalyzeCallbacks {
  onStep?: (step: StreamStepEvent) => void;
  onToken?: (token: StreamTokenEvent) => void;
  onComplete?: (payload: AnalyzeResponse) => void;
  onError?: (err: StreamErrorEvent) => void;
}

export interface DeployRecommendationRequest {
  action_rank: number;
  action_title: string;
  affected_area?: string;
  estimated_revenue_impact_inr?: number;
  parameters?: Record<string, any>;
}

export interface DeployRecommendationResponse {
  deployment_id: string;
  job_id: string;
  action_rank: number;
  action_title: string;
  status: string;
  enqueued_at: string;
  client_id: string;
  role: string;
  estimated_revenue_impact_inr: number;
  message: string;
  timestamp: string;
}

export interface JobResponse {
  job_id: string;
  task_type: string;
  client_id: string;
  role: string;
  request_id?: string | null;
  trace_id?: string | null;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | string;
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
  query_summary?: string | null;
  result?: {
    intent?: string;
    executed_agents?: string[];
    priority_actions?: PrioritizedActionItem[];
    recovery_actions?: PrioritizedActionItem[];
    final_answer?: string;
    estimated_recovery?: Record<string, any>;
    key_facts?: Record<string, any>;
    [key: string]: any;
  } | null;
  error?: Record<string, any> | null;
}

export interface JobListResponse {
  total_jobs: number;
  limit: number;
  offset: number;
  jobs: JobResponse[];
  timestamp: string;
}

export interface AuditEventSchema {
  event_id: string;
  event_type: string;
  timestamp: string;
  request_id: string;
  endpoint: string;
  http_method: string;
  client_id: string;
  role: string;
  status: string;
  status_code: number;
  duration_ms?: number | null;
  intent?: string | null;
  executed_agents?: string[] | null;
  llm_provider?: string | null;
  model?: string | null;
  retry_count?: number | null;
  fallback_used?: boolean | null;
  error_category?: string | null;
  query_summary?: string | null;
}

export interface AuditTrailResponse {
  total_events_retained: number;
  total_events?: number | null;
  limit: number;
  offset: number;
  events: AuditEventSchema[];
  timestamp: string;
}

export interface SLOBreachSchema {
  slo_name: string;
  observed_value: number;
  target_value: number;
  unit: string;
  status: 'healthy' | 'warning' | 'breached' | string;
  severity: string;
  timestamp: string;
  details: Record<string, any>;
}

export interface SLOResponseSchema {
  overall_status: 'HEALTHY' | 'BREACHED' | string;
  total_slos_evaluated: number;
  active_breaches_count: number;
  new_alerts_emitted_count: number;
  evaluated_slos: SLOBreachSchema[];
  active_breaches: SLOBreachSchema[];
  /** May be empty array or absent — always guard before iteration */
  new_alerts_emitted?: SLOBreachSchema[] | null;
  /** May be null or absent from older backend versions */
  metrics_evaluated?: Record<string, number | null> | null;
  timestamp: string;
}

export interface ConfigDiagnosticsSchema {
  status: string;
  environment: string;
  llm_provider: string;
  provider_used?: string;
  fallback_triggered?: boolean;
  llm_latency_ms?: number;
  model: string;
  database_backend: string;
  job_store: string;
  rate_limit_backend: string;
  tracing: string;
  secrets_status: Record<string, string>;
  snapshot: Record<string, any>;
  timestamp: string;
}

export interface TransactionRecord {
  transaction_id: string;
  timestamp: string;
  merchant_id: string;
  customer_id: string;
  amount: number; // in INR
  payment_method: 'UPI' | 'Credit_Card' | 'Debit_Card' | 'Net_Banking' | 'Wallet' | string;
  payment_status: 'SUCCESS' | 'FAILED' | 'PENDING' | 'REFUNDED' | string;
  failure_reason: string;
  device_type: 'Mobile' | 'Desktop' | 'Tablet' | string;
  customer_type: 'New' | 'Returning' | 'VIP' | string;
  product_category: 'Electronics' | 'Fashion' | 'Beauty' | 'Home' | 'Grocery' | string;
  refund_status: 'NO_REFUND' | 'REFUNDED' | 'PENDING' | string;
  checkout_step_reached: 'CART' | 'SHIPPING' | 'PAYMENT' | 'PAYMENT_COMPLETED' | string;
}

export interface OverviewSummarySchema {
  total_gross_volume_inr: number;
  realized_revenue_inr: number;
  gross_failed_value_inr: number;
  overall_success_rate_pct: number;
  recoverable_opportunity_inr: number;
  total_transactions: number;
  successful_transactions: number;
  failed_transactions: number;
  mobile_conversion_rate_pct: number;
  desktop_conversion_rate_pct: number;
  mobile_desktop_gap_pct: number;
}

export interface OverviewMonthlyPoint {
  period: string;
  gross_volume_inr: number;
  realized_revenue_inr: number;
  recoverable_inr: number;
  success_rate_pct: number;
}

export interface OverviewPaymentMethodHealth {
  method: string;
  share_pct: number;
  success_rate_pct: number;
  lost_inr: number;
  total_attempts: number;
}

export interface OverviewAnalyticsResponse {
  summary: OverviewSummarySchema;
  monthly_trend: OverviewMonthlyPoint[];
  payment_methods: OverviewPaymentMethodHealth[];
  recent_transactions: TransactionRecord[];
  timestamp: string;
}

export interface TransactionListParams {
  page?: number;
  page_size?: number;
  status?: string;
  payment_method?: string;
  gateway?: string;
  device_type?: string;
  search?: string;
}

export interface TransactionListResponse {
  items: TransactionRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  timestamp: string;
}

export interface AnalyticsFunnelStep {
  step: string;
  count: number;
  conversion_pct: number;
  drop_pct: number;
}

export interface AnalyticsDeviceChannelStats {
  sessions: number;
  completed: number;
  failed: number;
  conversion_rate_pct: number;
  failure_rate_pct: number;
  lost_revenue_inr: number;
}

export interface AnalyticsDeviceDetail {
  device: string;
  total_attempts: number;
  successful_count: number;
  failed_count: number;
  dropped_count: number;
  conversion_rate_pct: number;
  failure_rate_pct: number;
  realized_revenue_inr: number;
  lost_failed_value_inr: number;
}

export interface AnalyticsDeviceComparison {
  mobile: AnalyticsDeviceChannelStats;
  desktop: AnalyticsDeviceChannelStats;
  mobile_conversion_rate_pct: number;
  desktop_conversion_rate_pct: number;
  mobile_desktop_gap_pct: number;
  lost_revenue_mobile_inr: number;
  devices: AnalyticsDeviceDetail[];
}

export interface AnalyticsPaymentMethodBreakdown {
  method: string;
  total_attempts: number;
  successful_transactions: number;
  failed_transactions: number;
  share_pct: number;
  success_rate_pct: number;
  failure_rate_pct: number;
  realized_revenue_inr: number;
  lost_inr: number;
}

export interface AnalyticsFailureReasonItem {
  failure_reason: string;
  count: number;
  share_of_failures_pct: number;
  lost_revenue_inr: number;
}

export interface AnalyticsCategoryRefundItem {
  category: string;
  total_attempts: number;
  successful_orders: number;
  refunded_orders_count: number;
  refund_rate_pct: number;
  gross_revenue_inr: number;
  refunded_amount_inr: number;
  net_revenue_inr: number;
}

export interface AnalyticsDailyPoint {
  date: string;
  total_attempts: number;
  successful_transactions: number;
  failed_transactions: number;
  success_rate_pct: number;
  realized_revenue_inr: number;
  lost_failed_revenue_inr: number;
}

export interface AnalyticsRetryRecovery {
  recoverable_technical_loss_inr: number;
  non_recoverable_customer_loss_inr: number;
  recoverable_opportunity_estimate_inr: number;
  total_failed_volume_inr: number;
}

export interface AnalyticsBreakdownSummary {
  total_transactions: number;
  successful_transactions: number;
  failed_transactions: number;
  dropped_transactions: number;
  overall_success_rate_pct: number;
  overall_failure_rate_pct: number;
  total_gross_volume_inr: number;
  realized_revenue_inr: number;
  gross_failed_value_inr: number;
  recoverable_opportunity_inr: number;
}

export interface AnalyticsBreakdownResponse {
  summary: AnalyticsBreakdownSummary;
  funnel: AnalyticsFunnelStep[];
  device_comparison: AnalyticsDeviceComparison;
  payment_methods: AnalyticsPaymentMethodBreakdown[];
  failure_reasons: AnalyticsFailureReasonItem[];
  category_refunds: AnalyticsCategoryRefundItem[];
  daily_trend: AnalyticsDailyPoint[];
  monthly_trend: OverviewMonthlyPoint[];
  retry_recovery: AnalyticsRetryRecovery;
  timestamp: string;
}
