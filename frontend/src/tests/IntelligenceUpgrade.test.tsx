import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { IntelligencePage } from '../pages/IntelligencePage';
import { CurrencyProvider } from '../context/CurrencyContext';
import { AuthProvider, useAuth } from '../context/AuthContext';
import { SLOProvider, useSLO } from '../context/SLOContext';
import { BackendWarmupBanner } from '../components/layout/BackendWarmupBanner';
import { apiClient, RateLimitError, resetSessionToken } from '../api/client';
import { AnalyzeResponse } from '../types/api';

const makeAnalyzeResponse = (overrides: Partial<AnalyzeResponse> = {}): AnalyzeResponse => ({
  query: 'Analyze top payment failure root causes and quantify revenue at risk.',
  intent: 'payment',
  agents_participated: ['payment_agent', 'recovery_agent'],
  key_facts: {
    total_revenue_inr: 50092576.66,
    identified_recoverable_opportunity_inr: 3488251.64,
    payment_success_rate_pct: 81.71,
    highest_failure_method: { method: 'Netbanking', failure_rate_pct: 21.57 },
  },
  revenue_leaks: ['Payment Method Friction: Netbanking failure rate is 21.57%.'],
  prioritized_actions: [
    {
      rank: 1,
      action: 'Deploy Dynamic Gateway Routing',
      problem: 'Bank server timeouts',
      affected_area: 'UPI Stack',
      estimated_revenue_impact_inr: 1241965.81,
      observed_loss_inr: 3104914.53,
      confidence: 0.95,
      effort: 'Low',
      urgency: 'High',
      priority_score: 91.5,
      reasoning: 'Dynamic routing recovers transient timeouts.',
    },
  ],
  executive_recommendation: 'Execute P1 immediately.',
  final_answer:
    'BUSINESS DIAGNOSIS\nRealized Revenue: INR 50,092,576.66\n\nTOP REVENUE LEAKS\n1. Netbanking friction\n\nPRIORITIZED ACTIONS\nP1 — Deploy Dynamic Gateway Routing\n\nEXPECTED UPSIDE\nEstimated Recoverable Opportunity: INR 3,488,251.64\n\nEXECUTIVE RECOMMENDATION\nExecute P1 immediately.',
  estimated_recovery: {
    estimated_recovery_from_prioritized_actions_inr: 1241965.81,
    identified_recoverable_opportunity_inr: 3488251.64,
  },
  llm_provider: 'nvidia-nemotron',
  provider_used: 'nvidia-nemotron',
  fallback_triggered: false,
  llm_latency_ms: 840,
  model: 'nvidia/nemotron-3-super-120b-a12b',
  is_live_llm: true,
  numbers_verified: true,
  verified_metric_count: 6,
  unverified_claims: [],
  execution_metadata: {
    request_id: 'req-1',
    trace_id: 'tr-1',
    query: 'Analyze top payment failure root causes and quantify revenue at risk.',
    detected_intent: 'payment',
    executed_agents: ['payment_agent', 'recovery_agent'],
    execution_duration_ms: 910,
    llm_provider: 'nvidia-nemotron',
    provider_used: 'nvidia-nemotron',
    fallback_triggered: false,
    llm_latency_ms: 840,
    model: 'nvidia/nemotron-3-super-120b-a12b',
    is_live_llm: true,
    success: true,
    timestamp: '2026-12-16T12:00:00Z',
  },
  ...overrides,
});

describe('Phase 2 & 3: IntelligencePage Brief, Reliability Badge, Presets, Async Polling & Cold-Start Banner', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    resetSessionToken();
    localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('shows cold-start banner on delayed /health, transitions to Backend live, and auto-dismisses', async () => {
    vi.useFakeTimers();

    let resolveHealth!: (val: any) => void;
    const healthPromise = new Promise((resolve) => {
      resolveHealth = resolve;
    });
    vi.spyOn(apiClient, 'pingHealth').mockReturnValue(healthPromise as any);

    const onHealthChange = vi.fn();
    const { unmount } = render(
      <BackendWarmupBanner onHealthChange={onHealthChange} slowThresholdMs={1500} />
    );

    // Before 1.5s: banner stays hidden
    expect(screen.queryByRole('status')).not.toBeInTheDocument();

    // Advance past 1.5s slow threshold -> cold-start banner appears
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    expect(
      screen.getByText(/Waking up Render backend \(free tier cold start, ~20–40s\)/i)
    ).toBeInTheDocument();

    // Resolve /health -> transitions to "Backend live"
    await act(async () => {
      resolveHealth({
        status: 'healthy',
        service: 'paypilot',
        llm_provider: 'nvidia',
        model: 'nvidia/nemotron-3-super-120b-a12b',
        is_live_llm: true,
        timestamp: new Date().toISOString(),
      });
    });

    expect(screen.getByText('Backend live')).toBeInTheDocument();
    expect(onHealthChange).toHaveBeenCalledWith(true);

    // Auto-dismiss after 2.5s
    await act(async () => {
      vi.advanceTimersByTime(2600);
    });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    unmount();
  });

  it('renders final_answer cleanly and displays Primary vs Failover Active reliability badge', async () => {
    const primaryResp = makeAnalyzeResponse({
      provider_used: 'nvidia-nemotron',
      fallback_triggered: false,
      llm_latency_ms: 840,
    });
    const failoverResp = makeAnalyzeResponse({
      llm_provider: 'groq',
      provider_used: 'groq',
      fallback_triggered: true,
      llm_latency_ms: 1420,
    });

    const analyzeSpy = vi
      .spyOn(apiClient, 'analyze')
      .mockResolvedValueOnce(primaryResp)
      .mockResolvedValueOnce(failoverResp);

    render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    // Switch to Real-Time Sync for direct analyze() check
    fireEvent.click(screen.getByRole('button', { name: 'Real-Time Sync' }));
    fireEvent.click(screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i }));

    await waitFor(() => {
      expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
    });
    expect(screen.getByText(/Realized Revenue: INR 50,092,576\.66/)).toBeInTheDocument();
    const badge1 = screen.getByTestId('reliability-badge');
    expect(badge1).toHaveTextContent('Primary');
    expect(badge1).toHaveTextContent('nvidia-nemotron');
    expect(badge1).toHaveTextContent('840 ms');

    // Run second analysis simulating Tier 2 failover
    fireEvent.click(screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i }));
    await waitFor(() => {
      const badge2 = screen.getByTestId('reliability-badge');
      expect(badge2).toHaveTextContent('Failover Active');
      expect(badge2).toHaveTextContent('groq');
      expect(badge2).toHaveTextContent('1.4s');
    });

    expect(analyzeSpy).toHaveBeenCalledTimes(2);
  });

  it('clicking a demo preset triggers async job submission + polling and cleans up on unmount', async () => {
    const presetText = 'Compare gateway decline rates and recommend routing adjustments.';
    const completedPayload = makeAnalyzeResponse({ query: presetText });

    const submitSpy = vi.spyOn(apiClient, 'submitJob').mockResolvedValue({
      job_id: 'job_poll_123',
      task_type: 'async_analysis',
      client_id: 'merchant_enterprise_01',
      role: 'analyst',
      status: 'queued',
      created_at: '2026-12-16T12:00:00Z',
    });

    const getJobSpy = vi
      .spyOn(apiClient, 'getJobStrict')
      .mockResolvedValueOnce({
        job_id: 'job_poll_123',
        task_type: 'async_analysis',
        client_id: 'merchant_enterprise_01',
        role: 'analyst',
        status: 'running',
        created_at: '2026-12-16T12:00:00Z',
      })
      .mockResolvedValueOnce({
        job_id: 'job_poll_123',
        task_type: 'async_analysis',
        client_id: 'merchant_enterprise_01',
        role: 'analyst',
        status: 'completed',
        created_at: '2026-12-16T12:00:00Z',
        duration_ms: 450,
        result: completedPayload as any,
      });

    const { unmount } = render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: 'Async Job Queue' }));
    const presetBtn = screen.getByRole('button', { name: presetText });
    fireEvent.click(presetBtn);

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledTimes(1);
    });

    await waitFor(
      () => {
        expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
      },
      { timeout: 10000 }
    );

    expect(getJobSpy).toHaveBeenCalledWith('job_poll_123', expect.any(AbortSignal));
    unmount();
  }, 12000);

  it('polls first 3 ticks at 1000ms then steps back to 2500ms', async () => {
    vi.useFakeTimers();

    const presetText = 'Break down UPI vs card failure patterns and immediate recovery actions.';
    const completedPayload = makeAnalyzeResponse({ query: presetText });

    vi.spyOn(apiClient, 'submitJob').mockResolvedValue({
      job_id: 'job_cadence_456',
      task_type: 'async_analysis',
      client_id: 'merchant_enterprise_01',
      role: 'analyst',
      status: 'queued',
      created_at: '2026-12-16T12:00:00Z',
    });

    const getJobSpy = vi
      .spyOn(apiClient, 'getJobStrict')
      .mockResolvedValueOnce({ job_id: 'job_cadence_456', task_type: 'async_analysis', client_id: 'm1', role: 'analyst', status: 'running', created_at: '2026-12-16T12:00:00Z' })
      .mockResolvedValueOnce({ job_id: 'job_cadence_456', task_type: 'async_analysis', client_id: 'm1', role: 'analyst', status: 'running', created_at: '2026-12-16T12:00:00Z' })
      .mockResolvedValueOnce({ job_id: 'job_cadence_456', task_type: 'async_analysis', client_id: 'm1', role: 'analyst', status: 'running', created_at: '2026-12-16T12:00:00Z' })
      .mockResolvedValueOnce({
        job_id: 'job_cadence_456',
        task_type: 'async_analysis',
        client_id: 'm1',
        role: 'analyst',
        status: 'completed',
        created_at: '2026-12-16T12:00:00Z',
        result: completedPayload as any,
      });

    const { unmount } = render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: 'Async Job Queue' }));
    fireEvent.click(screen.getByRole('button', { name: presetText }));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    // Ticks 1-3 fire at 1000ms intervals
    for (let i = 1; i <= 3; i += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
      expect(getJobSpy).toHaveBeenCalledTimes(i);
    }

    // Tick 4 steps back to 2500ms (still 3 calls at +1500ms, completes at +2500ms)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(getJobSpy).toHaveBeenCalledTimes(3);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(getJobSpy).toHaveBeenCalledTimes(4);
    expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
    unmount();
  });

  it('caches sessionAuthUnavailable on 403 and only re-attempts /auth/session on 401', async () => {
    let sessionCallCount = 0;
    let protectedCallCount = 0;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/session')) {
        sessionCallCount += 1;
        if (sessionCallCount === 1) {
          return new Response(JSON.stringify({ detail: 'Unavailable' }), {
            status: 403,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response(
          JSON.stringify({ session_token: 'pps_recovered_token', expires_in_seconds: 3600 }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }

      if (url.includes('/api/v1/analytics/overview')) {
        protectedCallCount += 1;
        // 3rd protected call returns 401 to trigger single session re-bootstrap
        if (protectedCallCount === 3) {
          return new Response(JSON.stringify({ detail: 'Unauthorized' }), {
            status: 401,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response(
          JSON.stringify({
            summary: {
              total_gross_volume_inr: 100,
              realized_revenue_inr: 90,
              gross_failed_value_inr: 10,
              overall_success_rate_pct: 90,
              recoverable_opportunity_inr: 5,
              total_transactions: 10,
              successful_transactions: 9,
              failed_transactions: 1,
              mobile_conversion_rate_pct: 80,
              desktop_conversion_rate_pct: 85,
              mobile_desktop_gap_pct: 5,
            },
            monthly_trend: [],
            payment_methods: [],
            recent_transactions: [],
            timestamp: '2026-12-16T12:00:00Z',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }

      return new Response('{}', { status: 404 });
    });

    // Call 1: hits /auth/session -> 403 -> caches unavailable -> overview succeeds (no auth)
    await apiClient.getOverviewAnalytics();
    // Call 2: must NOT hit /auth/session again
    await apiClient.getOverviewAnalytics();
    expect(sessionCallCount).toBe(1);

    // Call 3: returns 401 -> re-attempts /auth/session once -> retries overview with token -> succeeds
    await apiClient.getOverviewAnalytics();
    expect(sessionCallCount).toBe(2);
    expect(protectedCallCount).toBe(4);
  });

  it('backs off on HTTP 429 during job polling and completes without aborting', async () => {
    vi.useFakeTimers();
    const completedPayload = makeAnalyzeResponse({ query: '429 backoff test' });

    vi.spyOn(apiClient, 'submitJob').mockResolvedValue({
      job_id: 'job_429_test',
      task_type: 'async_analysis',
      client_id: 'merchant_enterprise_01',
      role: 'analyst',
      status: 'queued',
      created_at: '2026-12-16T12:00:00Z',
    });

    const getJobSpy = vi
      .spyOn(apiClient, 'getJobStrict')
      .mockRejectedValueOnce(new RateLimitError('Rate limited', 5))
      .mockResolvedValueOnce({
        job_id: 'job_429_test',
        task_type: 'async_analysis',
        client_id: 'merchant_enterprise_01',
        role: 'analyst',
        status: 'completed',
        created_at: '2026-12-16T12:00:00Z',
        duration_ms: 300,
        result: completedPayload as any,
      });

    render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: 'Async Job Queue' }));
    fireEvent.click(screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i }));

    // Flush submitJob promise
    await act(async () => {
      await Promise.resolve();
    });

    // First poll at 1000ms -> throws RateLimitError (5s backoff)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(getJobSpy).toHaveBeenCalledTimes(1);
    expect(screen.queryByText('Analysis failed')).not.toBeInTheDocument();

    // Advance 5000ms backoff -> second poll succeeds and completes
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100);
    });
    expect(getJobSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
  });

  it('AuthContext defaults to analyst and SLOProvider skips /admin/slo with isAdminRestricted=true', async () => {
    const sloSpy = vi.spyOn(apiClient, 'getSLOStatus');

    const Probe = () => {
      const { role } = useAuth();
      const { isAdminRestricted, sloLoading, sloData } = useSLO();
      return (
        <div>
          <span data-testid="auth-role">{role}</span>
          <span data-testid="slo-restricted">{String(isAdminRestricted)}</span>
          <span data-testid="slo-loading">{String(sloLoading)}</span>
          <span data-testid="slo-data">{String(sloData)}</span>
        </div>
      );
    };

    render(
      <AuthProvider>
        <SLOProvider>
          <Probe />
        </SLOProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('slo-loading')).toHaveTextContent('false');
    });
    expect(screen.getByTestId('auth-role')).toHaveTextContent('analyst');
    expect(screen.getByTestId('slo-restricted')).toHaveTextContent('true');
    expect(screen.getByTestId('slo-data')).toHaveTextContent('null');
    expect(sloSpy).not.toHaveBeenCalled();
  });

  it('streams SSE step, token, and complete events cleanly and renders pipeline stepper + Numbers Verified pill', async () => {
    const completePayload = makeAnalyzeResponse({
      numbers_verified: true,
      verified_metric_count: 8,
      unverified_claims: [],
    });

    const encoder = new TextEncoder();
    const sseChunks = [
      'event: step\ndata: {"stage":"supervisor","status":"completed","intent":"revenue","duration_ms":0.4}\n\n',
      'event: step\ndata: {"stage":"specialists","status":"completed","agents":["revenue_agent","payment_agent"],"duration_ms":52}\n\n',
      'event: step\ndata: {"stage":"aggregator","status":"completed","duration_ms":0.2}\n\n',
      'event: step\ndata: {"stage":"recovery","status":"streaming"}\n\n',
      'event: token\ndata: {"delta":"BUSINESS DIAGNOSIS\\nRealized Revenue: INR 50,092,576.66."}\n\n',
      `event: complete\ndata: ${JSON.stringify(completePayload)}\n\n`,
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/v1/auth/session')) {
        return new Response(JSON.stringify({ session_token: null, auth_required: false }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/analyze/stream')) {
        const stream = new ReadableStream({
          start(controller) {
            for (const c of sseChunks) {
              controller.enqueue(encoder.encode(c));
            }
            controller.close();
          },
        });
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      return new Response('{}', { status: 404 });
    });

    render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i }));

    await waitFor(() => {
      expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
    });

    const stepper = screen.getByTestId('agent-pipeline-stepper');
    expect(stepper).toHaveTextContent('Supervisor');
    expect(stepper).toHaveTextContent('4 Pandas Specialists');
    expect(stepper).toHaveTextContent('Aggregator');
    expect(stepper).toHaveTextContent('Recovery Synthesis');

    const groundingBadge = screen.getByTestId('grounding-badge');
    expect(groundingBadge).toHaveTextContent('Numbers Verified (8 metrics)');
  });

  it('automatically falls back to POST /api/v1/jobs polling on SSE stream failure and shows unverified warning when flagged', async () => {
    vi.spyOn(apiClient, 'analyzeStream').mockRejectedValueOnce(new Error('Proxy interrupted stream'));

    const unverifiedPayload = makeAnalyzeResponse({
      numbers_verified: false,
      verified_metric_count: 2,
      unverified_claims: ['INR 9,999,999.00'],
    });

    const submitSpy = vi.spyOn(apiClient, 'submitJob').mockResolvedValue({
      job_id: 'job_stream_fallback_1',
      task_type: 'async_analysis',
      client_id: 'merchant_enterprise_01',
      role: 'analyst',
      status: 'completed',
      created_at: '2026-12-16T12:00:00Z',
      result: unverifiedPayload as any,
    });

    render(
      <CurrencyProvider defaultCurrency="INR">
        <IntelligencePage />
      </CurrencyProvider>
    );

    fireEvent.click(screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText('Synthesized Executive Brief')).toBeInTheDocument();
    });

    const groundingBadge = screen.getByTestId('grounding-badge');
    expect(groundingBadge).toHaveTextContent('Review Unverified Figures');
  });
});
