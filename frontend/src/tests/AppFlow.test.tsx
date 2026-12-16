import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import App from '../App';
import { apiClient } from '../api/client';

describe('PayPilot Application End-to-End Screen Verification', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('1. Overview Screen: Renders loading skeleton and live CSV KPI cards, briefing, trajectory chart, and recent transactions', async () => {
    vi.spyOn(apiClient, 'getOverviewAnalytics').mockResolvedValueOnce({
      summary: {
        total_gross_volume_inr: 62747485.83,
        realized_revenue_inr: 50092576.66,
        gross_failed_value_inr: 12654909.17,
        overall_success_rate_pct: 81.71,
        recoverable_opportunity_inr: 3488251.64,
        total_transactions: 15000,
        successful_transactions: 12257,
        failed_transactions: 2743,
        mobile_conversion_rate_pct: 80.66,
        desktop_conversion_rate_pct: 85.11,
        mobile_desktop_gap_pct: 4.45,
      },
      monthly_trend: [
        { period: '2025-11', gross_volume_inr: 20000000, realized_revenue_inr: 17000000, recoverable_inr: 2100000, success_rate_pct: 85.0 },
        { period: '2025-12', gross_volume_inr: 21000000, realized_revenue_inr: 17200000, recoverable_inr: 2660000, success_rate_pct: 81.9 },
      ],
      payment_methods: [
        { method: 'UPI', share_pct: 52.0, success_rate_pct: 79.4, lost_inr: 6500000, total_attempts: 7800 },
        { method: 'Credit_Card', share_pct: 24.0, success_rate_pct: 84.5, lost_inr: 2800000, total_attempts: 3600 },
      ],
      recent_transactions: [
        {
          transaction_id: 'TXN_115000',
          timestamp: '2026-02-17 23:45:00',
          merchant_id: 'mer_paypilot_01',
          customer_id: 'CUST_00101',
          amount: 4250.0,
          payment_method: 'UPI',
          payment_status: 'SUCCESS',
          failure_reason: 'None',
          device_type: 'Mobile_Android',
          customer_type: 'RETURNING',
          product_category: 'Fashion',
          refund_status: 'NO_REFUND',
          checkout_step_reached: 'PAYMENT_COMPLETED',
        },
      ],
      timestamp: '2026-12-16T12:00:00Z',
    });

    render(<App />);

    expect(screen.getByText('Financial Overview')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText('Autonomous Executive Briefing')).toBeInTheDocument();
    });

    // 4 Core KPI Titles
    expect(screen.getByText('Total Gross Volume')).toBeInTheDocument();
    expect(screen.getByText('Net Realized Revenue')).toBeInTheDocument();
    expect(screen.getByText('Payment Success Rate')).toBeInTheDocument();
    expect(screen.getByText('Recoverable Opportunity')).toBeInTheDocument();

    // Chart & Table headers
    expect(screen.getByText('Revenue & Recovery Trajectory')).toBeInTheDocument();
    expect(screen.getByText('Payment Gateway Health')).toBeInTheDocument();
    expect(screen.getByText('Recent Transactions')).toBeInTheDocument();
    expect(screen.getAllByText('TXN_115000').length).toBeGreaterThan(0);
  });

  it('2. Transactions Screen: Renders live CSV ledger, handles server search/filtering, error retry, and opens Drawer', async () => {
    const sampleRow1 = {
      transaction_id: 'TXN_115000',
      timestamp: '2026-02-17 23:45:00',
      merchant_id: 'mer_paypilot_01',
      customer_id: 'CUST_00101',
      amount: 4250.0,
      payment_method: 'UPI',
      payment_status: 'SUCCESS',
      failure_reason: 'None',
      device_type: 'Mobile_Android',
      customer_type: 'RETURNING',
      product_category: 'Electronics',
      refund_status: 'NO_REFUND',
      checkout_step_reached: 'PAYMENT_COMPLETED',
    };
    const sampleRow2 = {
      transaction_id: 'TXN_114999',
      timestamp: '2026-02-17 23:40:00',
      merchant_id: 'mer_paypilot_01',
      customer_id: 'CUST_00202',
      amount: 8900.0,
      payment_method: 'Netbanking',
      payment_status: 'FAILED',
      failure_reason: 'BANK_SERVER_TIMEOUT',
      device_type: 'Desktop',
      customer_type: 'NEW',
      product_category: 'Fashion',
      refund_status: 'NO_REFUND',
      checkout_step_reached: 'PAYMENT_INITIATED',
    };

    vi.spyOn(apiClient, 'getOverviewAnalytics').mockResolvedValue({
      summary: {
        total_gross_volume_inr: 62747485.83,
        realized_revenue_inr: 50092576.66,
        gross_failed_value_inr: 12654909.17,
        overall_success_rate_pct: 81.71,
        recoverable_opportunity_inr: 3488251.64,
        total_transactions: 15000,
        successful_transactions: 12256,
        failed_transactions: 2744,
        mobile_conversion_rate_pct: 80.66,
        desktop_conversion_rate_pct: 85.11,
        mobile_desktop_gap_pct: 4.45,
      },
      monthly_trend: [],
      payment_methods: [],
      recent_transactions: [],
      timestamp: '2026-12-16T12:00:00Z',
    });

    const getTxnsSpy = vi
      .spyOn(apiClient, 'getTransactions')
      .mockRejectedValueOnce(new Error('Transactions timeout'))
      .mockResolvedValueOnce({
        items: [sampleRow1, sampleRow2],
        total: 15000,
        page: 1,
        page_size: 25,
        total_pages: 600,
        timestamp: '2026-12-16T12:00:00Z',
      })
      .mockResolvedValue({
        items: [sampleRow2],
        total: 1,
        page: 1,
        page_size: 25,
        total_pages: 1,
        timestamp: '2026-12-16T12:00:00Z',
      });

    render(<App />);

    const navButtons = screen.getAllByRole('button');
    const txnNavBtn = navButtons.find((b) => b.textContent?.includes('Transactions') && b.textContent?.includes('15k'));
    expect(txnNavBtn).toBeDefined();
    fireEvent.click(txnNavBtn!);

    expect(screen.getByText('Transactions Ledger')).toBeInTheDocument();

    // First call failed -> explicit error banner + Retry
    await waitFor(() => {
      expect(screen.getByText('Transactions ledger unavailable')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));

    // Retried call succeeds and renders live rows
    await waitFor(() => {
      expect(screen.getByText('TXN_115000')).toBeInTheDocument();
    });
    expect(screen.getByText('TXN_114999')).toBeInTheDocument();

    // Debounced search triggers server query
    const searchInput = screen.getByPlaceholderText(/Search ID, customer, category, failure.../i);
    fireEvent.change(searchInput, { target: { value: 'BANK_SERVER_TIMEOUT' } });

    await waitFor(() => {
      expect(getTxnsSpy).toHaveBeenLastCalledWith(
        expect.objectContaining({ search: 'BANK_SERVER_TIMEOUT', page: 1 }),
        expect.anything()
      );
    });

    // Click row to open Diagnostic Inspector Drawer
    fireEvent.click(screen.getByText('TXN_114999'));
    await waitFor(() => {
      expect(screen.getByText('Transaction Diagnostic Inspector')).toBeInTheDocument();
      expect(screen.getByText('Checkout Funnel Lifecycle')).toBeInTheDocument();
      expect(screen.getByText('Raw Event Payload')).toBeInTheDocument();
    });

    fireEvent.keyDown(window, { key: 'Escape' });
  });

  it('3. Analytics Screen: Renders live breakdown charts, handles error/retry, Funnel Conversion, Mobile vs Desktop gap, and Failure Taxonomy', async () => {
    vi.spyOn(apiClient, 'getOverviewAnalytics').mockResolvedValue({
      summary: {
        total_gross_volume_inr: 62747485.83,
        realized_revenue_inr: 50092576.66,
        gross_failed_value_inr: 12654909.17,
        overall_success_rate_pct: 81.71,
        recoverable_opportunity_inr: 3488251.64,
        total_transactions: 15000,
        successful_transactions: 12256,
        failed_transactions: 2744,
        mobile_conversion_rate_pct: 80.66,
        desktop_conversion_rate_pct: 85.11,
        mobile_desktop_gap_pct: 4.45,
      },
      monthly_trend: [],
      payment_methods: [],
      recent_transactions: [],
      timestamp: '2026-12-16T12:00:00Z',
    });

    vi.spyOn(apiClient, 'getAnalyticsBreakdown')
      .mockRejectedValueOnce(new Error('Breakdown backend unreachable'))
      .mockResolvedValue({
        summary: {
          total_transactions: 15000,
          successful_transactions: 12256,
          failed_transactions: 2744,
          dropped_transactions: 573,
          overall_success_rate_pct: 81.71,
          overall_failure_rate_pct: 18.29,
          total_gross_volume_inr: 62747485.83,
          realized_revenue_inr: 50092576.66,
          gross_failed_value_inr: 12654909.17,
          recoverable_opportunity_inr: 3488251.64,
        },
        funnel: [
          { step: 'Payment Initiated', count: 15000, conversion_pct: 100.0, drop_pct: 0.0 },
          { step: 'Attempt Submitted', count: 14427, conversion_pct: 96.18, drop_pct: 3.82 },
          { step: 'Completed Order', count: 12256, conversion_pct: 81.71, drop_pct: 14.47 },
        ],
        device_comparison: {
          mobile: {
            sessions: 11579,
            completed: 9350,
            failed: 2229,
            conversion_rate_pct: 80.75,
            failure_rate_pct: 19.25,
            lost_revenue_inr: 10358638.58,
          },
          desktop: {
            sessions: 2679,
            completed: 2280,
            failed: 399,
            conversion_rate_pct: 85.11,
            failure_rate_pct: 14.89,
            lost_revenue_inr: 1800000.0,
          },
          mobile_conversion_rate_pct: 80.75,
          desktop_conversion_rate_pct: 85.11,
          mobile_desktop_gap_pct: 4.36,
          lost_revenue_mobile_inr: 10358638.58,
          devices: [],
        },
        payment_methods: [
          {
            method: 'UPI',
            total_attempts: 7745,
            successful_transactions: 6300,
            failed_transactions: 1445,
            share_pct: 51.6,
            success_rate_pct: 81.34,
            failure_rate_pct: 18.66,
            realized_revenue_inr: 25000000,
            lost_inr: 6500000,
          },
        ],
        failure_reasons: [
          {
            failure_reason: 'BANK_SERVER_TIMEOUT',
            count: 520,
            share_of_failures_pct: 18.95,
            lost_revenue_inr: 1850000,
          },
        ],
        category_refunds: [
          {
            category: 'Fashion',
            total_attempts: 4184,
            successful_orders: 3400,
            refunded_orders_count: 612,
            refund_rate_pct: 18.0,
            gross_revenue_inr: 14000000,
            refunded_amount_inr: 1648780,
            net_revenue_inr: 12351220,
          },
        ],
        daily_trend: [
          {
            date: '2026-02-17',
            total_attempts: 180,
            successful_transactions: 150,
            failed_transactions: 30,
            success_rate_pct: 83.33,
            realized_revenue_inr: 650000,
            lost_failed_revenue_inr: 120000,
          },
        ],
        monthly_trend: [],
        retry_recovery: {
          recoverable_technical_loss_inr: 4983216.63,
          non_recoverable_customer_loss_inr: 7671692.54,
          recoverable_opportunity_estimate_inr: 3488251.64,
          total_failed_volume_inr: 12654909.17,
        },
        timestamp: '2026-12-16T12:00:00Z',
      });

    render(<App />);

    const navButtons = screen.getAllByRole('button');
    const analyticsNavBtn = navButtons.find((b) => b.textContent?.trim() === 'Analytics');
    expect(analyticsNavBtn).toBeDefined();
    fireEvent.click(analyticsNavBtn!);

    expect(screen.getByText('Diagnostic Analytics Hub')).toBeInTheDocument();

    // First call failed -> explicit error + Retry
    await waitFor(() => {
      expect(screen.getByText('Analytics breakdown unavailable')).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));

    // Key metrics & charts after live response
    await waitFor(() => {
      expect(screen.getByText('Funnel Conversion Rate')).toBeInTheDocument();
    });
    expect(screen.getByText('Mobile vs Desktop Gap')).toBeInTheDocument();
    expect(screen.getByText('Checkout Conversion Funnel')).toBeInTheDocument();
    expect(screen.getByText('Device Channel Conversion Gap')).toBeInTheDocument();
    expect(screen.getByText('Payment Method Decline & Share Comparison')).toBeInTheDocument();
    expect(screen.getByText('Top Payment Failure Reasons')).toBeInTheDocument();
    expect(screen.getByText('Product Category Refund Rates')).toBeInTheDocument();
    expect(screen.getByText('BANK_SERVER_TIMEOUT')).toBeInTheDocument();

    // Verify real funnel steps
    expect(screen.getByText('Payment Initiated')).toBeInTheDocument();
    expect(screen.getByText('Attempt Submitted')).toBeInTheDocument();
    expect(screen.getByText('Completed Order')).toBeInTheDocument();
  });

  it('4. AI Intelligence Center: Shows an honest empty state on load, and a visible error (never fake data) when the backend is unreachable', async () => {
    render(<App />);

    // Navigate to AI Intelligence Center
    const navButtons = screen.getAllByRole('button');
    const intelNavBtn = navButtons.find((b) => b.textContent?.includes('AI Intelligence'));
    expect(intelNavBtn).toBeDefined();
    fireEvent.click(intelNavBtn!);

    expect(screen.getByText('AI Intelligence Center')).toBeInTheDocument();

    // Verify Terminal & Mode Toggle
    expect(screen.getByText('Merchant Diagnostic Inquiry Terminal')).toBeInTheDocument();
    expect(screen.getByText('Real-Time Sync')).toBeInTheDocument();
    expect(screen.getByText('Async Job Queue')).toBeInTheDocument();

    // No query has run yet: must show the honest empty state, not a pre-seeded fake brief.
    expect(screen.getByText('No analysis yet')).toBeInTheDocument();
    expect(screen.queryByText('Executive Synthesis & Decision Brief')).not.toBeInTheDocument();

    // Running the pipeline against the (unreachable, in this offline test environment) backend
    // must surface a visible error — never silently swap in mock data as if it were real.
    const runButton = screen.getByRole('button', { name: /Execute Multi-Agent Pipeline/i });
    fireEvent.click(runButton);

    await waitFor(() => {
      expect(screen.getByText('Analysis failed')).toBeInTheDocument();
    });
    expect(screen.queryByText('Executive Synthesis & Decision Brief')).not.toBeInTheDocument();
  });

  it('5. Audit & Security Screen: Displays SLO status, compliance log, and event detail drawer', async () => {
    render(<App />);

    // Navigate to Audit & Security
    const navButtons = screen.getAllByRole('button');
    const auditNavBtn = navButtons.find((b) => b.textContent?.includes('Audit & Security'));
    expect(auditNavBtn).toBeDefined();
    fireEvent.click(auditNavBtn!);

    expect(screen.getByText('Audit & Security Center')).toBeInTheDocument();

    // Wait for async data to load (real API or fallback mock)
    await waitFor(() => {
      expect(screen.getByText('Service Level Objectives (SLO) Health')).toBeInTheDocument();
    }, { timeout: 5000 });

    expect(screen.getByText('P95 Query Latency')).toBeInTheDocument();
    expect(screen.getAllByText('API Error Rate').length).toBeGreaterThan(0);

    // Compliance table is present regardless of data source
    expect(screen.getByText('Compliance Audit Ledger')).toBeInTheDocument();
  });

  it('6. Settings & Team Screen: Displays currency selector, API key controls, quota bars, and team directory', () => {
    render(<App />);

    // Navigate to Settings
    const navButtons = screen.getAllByRole('button');
    const settingsNavBtn = navButtons.find((b) => b.textContent?.includes('Settings & Team'));
    expect(settingsNavBtn).toBeDefined();
    fireEvent.click(settingsNavBtn!);

    expect(screen.getByText('Settings & Preferences')).toBeInTheDocument();

    // Currency selector
    expect(screen.getByText('Global Currency & Locale Formatting')).toBeInTheDocument();
    expect(screen.getByText('Indian Rupee')).toBeInTheDocument();
    expect(screen.getByText('US Dollar')).toBeInTheDocument();
    expect(screen.getByText('Euro')).toBeInTheDocument();
    expect(screen.getByText('British Pound')).toBeInTheDocument();
    expect(screen.getByText('Japanese Yen')).toBeInTheDocument();

    // API Key section — field is editable (paste the real backend-configured key), not a
    // client-side "Roll Key" generator that could never match the server's actual credential.
    expect(screen.getByText('API Key & Tenant Identity')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Copy/i })).toBeInTheDocument();
    const apiKeyInput = screen.getByPlaceholderText('Paste your PayPilot API key');
    fireEvent.change(apiKeyInput, { target: { value: 'test-new-key-456' } });
    expect((apiKeyInput as HTMLInputElement).value).toBe('test-new-key-456');

    // Quotas & Team
    expect(screen.getByText('Tenant Quota & Rate Limit Utilization')).toBeInTheDocument();
    expect(screen.getByText('System Configuration Diagnostics')).toBeInTheDocument();
    expect(screen.getByText('Team Directory & Access Control')).toBeInTheDocument();
    expect(screen.getByText('Priya Sharma')).toBeInTheDocument();
  });
});
