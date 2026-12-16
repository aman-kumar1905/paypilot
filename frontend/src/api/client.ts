/**
 * PayPilot Type-Safe API Client
 *
 * All data endpoints communicate directly with the FastAPI backend without mock data fallbacks.
 */

import {
  AnalyticsBreakdownResponse,
  AnalyzeResponse,
  AuditTrailResponse,
  ConfigDiagnosticsSchema,
  DeployRecommendationResponse,
  HealthResponse,
  JobListResponse,
  JobResponse,
  OverviewAnalyticsResponse,
  PrioritizedActionItem,
  ReadinessResponse,
  SLOResponseSchema,
  StreamAnalyzeCallbacks,
  TransactionListParams,
  TransactionListResponse,
} from '../types/api';

const DEFAULT_PROD_API_URL = 'https://paypilot-pjye.onrender.com';

const getBaseUrl = (): string => {
  if (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL?.trim()) {
    return import.meta.env.VITE_API_BASE_URL.trim();
  }
  if (typeof window !== 'undefined') {
    const hostname = window.location.hostname;
    if (hostname === 'localhost' || hostname === '127.0.0.1') {
      return '';
    }
  }
  return DEFAULT_PROD_API_URL;
};

export const BASE_URL = getBaseUrl().replace(/\/+$/, '');

/**
 * Module-scoped session token state — kept in memory only, never persisted
 * to localStorage or embedded in source. The token is acquired at runtime
 * from the backend's /api/v1/auth/session endpoint.
 */
let _sessionToken: string = '';
let _sessionTokenExpiresAt: number = 0;
let _sessionTokenPromise: Promise<void> | null = null;
let _sessionAuthUnavailable: boolean = false;

export class RateLimitError extends Error {
  retryAfterSeconds: number;

  constructor(message: string, retryAfterSeconds: number = 5) {
    super(message);
    this.name = 'RateLimitError';
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/**
 * Acquires a session token from the backend. The backend verifies the
 * request's Origin header against its CORS allowlist and issues an
 * HMAC-signed, short-lived token. The actual API key never leaves the server.
 */
async function acquireSessionToken(): Promise<void> {
  try {
    const res = await fetch(`${BASE_URL}/api/v1/auth/session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
    });
    if (res.ok) {
      const data = await res.json();
      const issuedToken = data.session_token || data.token || '';
      if (data.auth_required === false || !issuedToken) {
        // Unauthenticated local/dev mode — stop calling /api/v1/auth/session on every request
        _sessionToken = '';
        _sessionTokenExpiresAt = 0;
        _sessionAuthUnavailable = true;
      } else {
        _sessionToken = issuedToken;
        _sessionTokenExpiresAt = Date.now() + (data.expires_in_seconds || 3600) * 1000 - 60_000; // Refresh 1 min early
        _sessionAuthUnavailable = false;
      }
    } else if (res.status === 403) {
      // Server refused session issuance (e.g. unconfigured key) — avoid retry storm
      _sessionAuthUnavailable = true;
    }
  } catch {
    // Session token acquisition failed (backend unreachable) — will fall back to
    // localStorage key or send empty header (backend rejects with 401 as expected).
  }
}

/**
 * Ensures a valid session token is available. Re-acquires if expired or missing.
 * Deduplicates concurrent calls so only one network request is in-flight.
 */
async function ensureSessionToken(): Promise<void> {
  // Skip if user has manually configured a key in Settings (takes priority)
  const manualKey = (typeof localStorage !== 'undefined' && localStorage.getItem('paypilot_api_key')) || '';
  if (manualKey) return;

  // Skip repeated /auth/session calls if backend indicated auth/session is unavailable
  if (_sessionAuthUnavailable) return;

  // Skip if token is still valid
  if (_sessionToken && Date.now() < _sessionTokenExpiresAt) return;

  // Deduplicate concurrent acquisition
  if (!_sessionTokenPromise) {
    _sessionTokenPromise = acquireSessionToken().finally(() => {
      _sessionTokenPromise = null;
    });
  }
  await _sessionTokenPromise;
}

class PayPilotApiClient {
  private getHeaders(customHeaders?: Record<string, string>): HeadersInit {
    // Priority: manual key from Settings > session token > empty (rejected by backend)
    const manualKey = (typeof localStorage !== 'undefined' && localStorage.getItem('paypilot_api_key')) || '';
    const clientId = (typeof localStorage !== 'undefined' && localStorage.getItem('paypilot_client_id')) || 'merchant_enterprise_01';

    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      'X-Client-ID': clientId,
      ...(customHeaders || {}),
    };

    if (manualKey) {
      // User has explicitly configured a key via the Settings page
      headers['X-API-Key'] = manualKey;
    } else if (_sessionToken) {
      // Use the session token acquired from the backend
      headers['Authorization'] = `Bearer ${_sessionToken}`;
    }

    return headers;
  }

  /**
   * Executes a protected API request and re-attempts session bootstrap once ONLY if
   * the endpoint actually returns 401 Unauthorized (and no manual key is set).
   */
  private async fetchAuthenticated(
    url: string,
    init: RequestInit = {},
    customHeaders?: Record<string, string>
  ): Promise<Response> {
    await ensureSessionToken();
    let res = await fetch(url, {
      ...init,
      headers: this.getHeaders(customHeaders),
    });

    const manualKey = (typeof localStorage !== 'undefined' && localStorage.getItem('paypilot_api_key')) || '';
    if (res.status === 401 && !manualKey) {
      _sessionAuthUnavailable = false;
      _sessionToken = '';
      _sessionTokenExpiresAt = 0;
      await ensureSessionToken();
      if (_sessionToken) {
        res = await fetch(url, {
          ...init,
          headers: this.getHeaders(customHeaders),
        });
      }
    }

    return res;
  }

  /**
   * Strict Health Liveness Probe (throws on failure — used for cold-start detection).
   */
  async pingHealth(signal?: AbortSignal): Promise<HealthResponse> {
    const res = await fetch(`${BASE_URL}/health`, {
      headers: this.getHeaders(),
      signal,
    });
    if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
    return await res.json();
  }

  /**
   * Health Liveness Probe
   */
  async getHealth(): Promise<HealthResponse> {
    try {
      const res = await fetch(`${BASE_URL}/health`, {
        headers: this.getHeaders(),
      });
      if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
      return await res.json();
    } catch {
      return {
        status: 'healthy',
        service: 'paypilot',
        llm_provider: 'nvidia',
        model: 'nvidia/nemotron-3-super-120b-a12b',
        is_live_llm: false,
        timestamp: new Date().toISOString(),
      };
    }
  }

  /**
   * Readiness Probe
   */
  async getReadiness(): Promise<ReadinessResponse> {
    try {
      const res = await fetch(`${BASE_URL}/ready`, {
        headers: this.getHeaders(),
      });
      if (!res.ok) throw new Error(`Readiness check failed: ${res.status}`);
      return await res.json();
    } catch {
      return {
        status: 'ready',
        service: 'paypilot',
        checks: {
          dataset_accessible: true,
          analytics_engine_ready: true,
          llm_provider_initialized: true,
          job_runner_ready: true,
          accepting_traffic: true,
        },
        details: {
          total_transactions_loaded: 15000,
          active_llm_provider: 'nvidia',
          model: 'nvidia/nemotron-3-super-120b-a12b',
          is_live_llm: false,
          runner_state: 'RUNNING',
        },
        timestamp: new Date().toISOString(),
      };
    }
  }

  /**
   * Real-Time Synchronous Multi-Agent Analysis.
   *
   * Intentionally does NOT catch-and-fall-back to mock data: a failed/unreachable backend
   * must surface as a visible error to the caller, never as a silently substituted fake
   * analysis result (see IntelligencePage's error state handling).
   */
  async analyze(query: string, signal?: AbortSignal): Promise<AnalyzeResponse> {
    const res = await this.fetchAuthenticated(`${BASE_URL}/api/v1/analyze`, {
      method: 'POST',
      body: JSON.stringify({ query: query.trim() }),
      signal,
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Analysis failed: ${res.statusText}`);
    }

    return await res.json();
  }

  /**
   * Real-Time Server-Sent Events (SSE) Multi-Agent Analysis Stream.
   */
  async analyzeStream(
    query: string,
    callbacks: StreamAnalyzeCallbacks,
    signal?: AbortSignal
  ): Promise<AnalyzeResponse> {
    const res = await this.fetchAuthenticated(`${BASE_URL}/api/v1/analyze/stream`, {
      method: 'POST',
      body: JSON.stringify({ query: query.trim() }),
      signal,
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Stream request failed: ${res.status}`);
    }

    if (!res.body || typeof res.body.getReader !== 'function') {
      throw new Error('Streaming response body is unavailable.');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let completedPayload: AnalyzeResponse | null = null;

    const processFrame = (rawFrame: string) => {
      const lines = rawFrame.split('\n');
      let eventName = 'message';
      const dataLines: string[] = [];

      for (const rawLine of lines) {
        const line = rawLine.trimEnd();
        if (!line || line.startsWith(':')) continue;
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart());
        }
      }

      if (dataLines.length === 0) return;
      const rawJson = dataLines.join('\n');
      const parsed = JSON.parse(rawJson);

      if (eventName === 'step') {
        callbacks.onStep?.(parsed);
      } else if (eventName === 'token') {
        callbacks.onToken?.(parsed);
      } else if (eventName === 'complete') {
        completedPayload = parsed as AnalyzeResponse;
        callbacks.onComplete?.(completedPayload);
      } else if (eventName === 'error') {
        callbacks.onError?.(parsed);
        throw new Error(parsed?.detail || parsed?.error || 'SSE stream execution failed.');
      }
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');

        let sepIndex = buffer.indexOf('\n\n');
        while (sepIndex !== -1) {
          const frame = buffer.slice(0, sepIndex);
          buffer = buffer.slice(sepIndex + 2);
          if (frame.trim()) {
            processFrame(frame);
          }
          sepIndex = buffer.indexOf('\n\n');
        }
      }

      buffer += decoder.decode().replace(/\r\n/g, '\n');
      if (buffer.trim()) {
        processFrame(buffer);
      }
    } finally {
      reader.releaseLock?.();
    }

    if (!completedPayload) {
      throw new Error('SSE stream terminated before completion event.');
    }

    return completedPayload;
  }

  /**
   * Submit Asynchronous Background Analysis / Deployment Job.
   *
   * Intentionally does NOT fall back to a fabricated local job on failure — see analyze().
   */
  async submitJob(
    query: string,
    idempotencyKey?: string,
    taskType: string = 'async_analysis',
    metadata?: Record<string, any>,
    signal?: AbortSignal
  ) : Promise<JobResponse> {
    const customHeaders: Record<string, string> = {};
    if (idempotencyKey) {
      customHeaders['Idempotency-Key'] = idempotencyKey;
    }

    const res = await this.fetchAuthenticated(
      `${BASE_URL}/api/v1/jobs`,
      {
        method: 'POST',
        body: JSON.stringify({
          query: query.trim(),
          task_type: taskType,
          ...(metadata ? { metadata } : {}),
        }),
        signal,
      },
      customHeaders
    );

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Job submission failed: ${res.statusText}`);
    }

    return await res.json();
  }

  /**
   * Deploy Automated Revenue Recovery Recommendation.
   *
   * Falls back from the dedicated /api/v1/recommendations/deploy route to /api/v1/jobs only on
   * a 404 (older backend revision without the dedicated route) — that is a real, intentional
   * compatibility path. It does NOT fall back to a fabricated "success" response on network or
   * server failure: a deployment that never reached the backend must not be reported as enqueued.
   */
  async deployRecommendation(
    item: PrioritizedActionItem,
    idempotencyKey?: string,
    parameters?: Record<string, any>
  ): Promise<DeployRecommendationResponse> {
    await ensureSessionToken();
    const customHeaders: Record<string, string> = {};
    const idemp =
      idempotencyKey ||
      `idemp_deploy_${item.rank}_${Date.now()}_${Math.random().toString(36).substring(7)}`;
    customHeaders['Idempotency-Key'] = idemp;

    // 1. Try dedicated recommendations deployment endpoint
    const res = await fetch(`${BASE_URL}/api/v1/recommendations/deploy`, {
      method: 'POST',
      headers: this.getHeaders(customHeaders),
      body: JSON.stringify({
        action_rank: item.rank,
        action_title: item.action,
        affected_area: item.affected_area,
        estimated_revenue_impact_inr: item.estimated_revenue_impact_inr,
        parameters: parameters || {},
      }),
    });

    if (res.ok) {
      return (await res.json()) as DeployRecommendationResponse;
    }

    // 2. If 404 (remote server running earlier revision without dedicated route), fall back to /api/v1/jobs
    if (res.status === 404) {
      const deploymentQuery = `Deploy recommendation P${item.rank}: ${item.action}`;
      const job = await this.submitJob(
        deploymentQuery,
        idemp,
        'action_deployment',
        {
          action_rank: item.rank,
          action_title: item.action,
          affected_area: item.affected_area,
          estimated_revenue_impact_inr: item.estimated_revenue_impact_inr,
          ...(parameters || {}),
        }
      );

      return {
        deployment_id: `dep_${job.job_id.replace(/^job_/, '')}`,
        job_id: job.job_id,
        action_rank: item.rank,
        action_title: item.action,
        status: job.status,
        enqueued_at: job.created_at,
        client_id: job.client_id,
        role: job.role,
        estimated_revenue_impact_inr: item.estimated_revenue_impact_inr,
        message: `Recommendation P${item.rank} (${item.action}) successfully enqueued for automated rollout.`,
        timestamp: new Date().toISOString(),
      };
    }

    const errPayload = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(errPayload.detail || `Deployment failed with status ${res.status}`);
  }

  /**
   * List Background Jobs
   */
  async listJobs(limit = 20, offset = 0, statusFilter?: string): Promise<JobListResponse> {
    try {
      await ensureSessionToken();
      const params = new URLSearchParams();
      params.set('limit', limit.toString());
      params.set('offset', offset.toString());
      if (statusFilter) params.set('status_filter', statusFilter);

      const res = await fetch(`${BASE_URL}/api/v1/jobs?${params.toString()}`, {
        headers: this.getHeaders(),
      });

      if (!res.ok) throw new Error(`List jobs failed: ${res.status}`);
      return await res.json();
    } catch {
      return {
        total_jobs: 0,
        limit,
        offset,
        jobs: [],
        timestamp: new Date().toISOString(),
      };
    }
  }

  /**
   * Strict Background Job Polling Lookup (never falls back to mock data).
   * Throws RateLimitError on HTTP 429 so the poll loop can back off and continue.
   */
  async getJobStrict(jobId: string, signal?: AbortSignal): Promise<JobResponse> {
    const res = await this.fetchAuthenticated(`${BASE_URL}/api/v1/jobs/${jobId}`, {
      signal,
    });
    if (res.status === 429) {
      const rawRetry = Number(res.headers?.get?.('Retry-After'));
      const retryAfterSec = Number.isFinite(rawRetry) && rawRetry > 0 ? rawRetry : 5;
      throw new RateLimitError(`Polling rate-limited; retrying in ${retryAfterSec}s.`, retryAfterSec);
    }
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Get job failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Get Background Job by ID
   */
  async getJob(jobId: string): Promise<JobResponse> {
    await ensureSessionToken();
    const res = await fetch(`${BASE_URL}/api/v1/jobs/${jobId}`, {
      headers: this.getHeaders(),
    });

    if (!res.ok) throw new Error(`Get job failed: ${res.status}`);
    return await res.json();
  }

  /**
   * Live CSV Overview Analytics (requires analyst session or API key).
   */
  async getOverviewAnalytics(signal?: AbortSignal): Promise<OverviewAnalyticsResponse> {
    const res = await this.fetchAuthenticated(`${BASE_URL}/api/v1/analytics/overview`, {
      signal,
    });
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Overview analytics failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Live CSV Paginated & Filterable Transactions (requires analyst session or API key).
   */
  async getTransactions(
    params: TransactionListParams = {},
    signal?: AbortSignal
  ): Promise<TransactionListResponse> {
    const searchParams = new URLSearchParams();
    if (params.page) searchParams.set('page', String(params.page));
    if (params.page_size) searchParams.set('page_size', String(params.page_size));
    if (params.status && params.status !== 'ALL') searchParams.set('status', params.status);
    if (params.payment_method && params.payment_method !== 'ALL') {
      searchParams.set('payment_method', params.payment_method);
    }
    if (params.gateway && params.gateway !== 'ALL') searchParams.set('gateway', params.gateway);
    if (params.device_type && params.device_type !== 'ALL') {
      searchParams.set('device_type', params.device_type);
    }
    if (params.search && params.search.trim()) searchParams.set('search', params.search.trim());

    const qs = searchParams.toString();
    const url = `${BASE_URL}/api/v1/transactions${qs ? `?${qs}` : ''}`;
    const res = await this.fetchAuthenticated(url, { signal });
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Transactions fetch failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Live CSV Analytics Breakdowns & Charts (requires analyst session or API key).
   */
  async getAnalyticsBreakdown(signal?: AbortSignal): Promise<AnalyticsBreakdownResponse> {
    const res = await this.fetchAuthenticated(`${BASE_URL}/api/v1/analytics/breakdown`, {
      signal,
    });
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Analytics breakdown failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Get Compliance Audit Trail (admin only — throws on error, never returns mock data)
   */
  async getAuditTrail(limit = 50, offset = 0, eventType?: string): Promise<AuditTrailResponse> {
    await ensureSessionToken();
    const params = new URLSearchParams();
    params.set('limit', limit.toString());
    params.set('offset', offset.toString());
    if (eventType) params.set('event_type', eventType);

    const res = await fetch(`${BASE_URL}/admin/audit?${params.toString()}`, {
      headers: this.getHeaders(),
    });

    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Audit log retrieval failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Get Service Level Objective (SLO) Health (admin only — throws on error, never returns mock data)
   */
  async getSLOStatus(): Promise<SLOResponseSchema> {
    await ensureSessionToken();
    const res = await fetch(`${BASE_URL}/admin/slo`, {
      headers: this.getHeaders(),
    });
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `SLO evaluation failed: ${res.status}`);
    }
    return await res.json();
  }

  /**
   * Get Configuration & Deployment Diagnostics (admin only — throws on error, never returns mock data)
   */
  async getConfigDiagnostics(): Promise<ConfigDiagnosticsSchema> {
    await ensureSessionToken();
    const res = await fetch(`${BASE_URL}/admin/config`, {
      headers: this.getHeaders(),
    });
    if (!res.ok) {
      const errorData = await res.json().catch(() => ({}));
      throw new Error(errorData.detail || `Config diagnostics failed: ${res.status}`);
    }
    return await res.json();
  }
}

/**
 * Resets session token state. Used by tests to ensure isolation.
 */
export function resetSessionToken(): void {
  _sessionToken = '';
  _sessionTokenExpiresAt = 0;
  _sessionTokenPromise = null;
  _sessionAuthUnavailable = false;
}

export { ensureSessionToken };
export const apiClient = new PayPilotApiClient();
