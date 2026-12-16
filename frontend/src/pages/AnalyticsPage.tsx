import React, { useCallback, useEffect, useState } from 'react';
import {
  TrendingDown,
  Smartphone,
  Monitor,
  Sparkles,
  ArrowRight,
  Download,
  RefreshCw,
  AlertCircle,
  ShieldCheck,
} from 'lucide-react';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts';
import { Card } from '../components/common/Card';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { FormattedCurrency } from '../components/common/FormattedCurrency';
import { LoadingSkeleton } from '../components/common/LoadingSkeleton';
import { apiClient } from '../api/client';
import { AnalyticsBreakdownResponse } from '../types/api';

const CATEGORY_COLORS = ['#ef4444', '#10b981', '#3b82f6', '#8b5cf6', '#006c49'];

export const AnalyticsPage: React.FC<{ onNavigateToAI?: () => void }> = ({ onNavigateToAI }) => {
  const [breakdown, setBreakdown] = useState<AnalyticsBreakdownResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const fetchBreakdown = useCallback(async (silent = false, signal?: AbortSignal) => {
    if (silent) {
      setIsRefreshing(true);
    } else {
      setIsLoading(true);
    }
    setLoadError(null);

    try {
      const data = await apiClient.getAnalyticsBreakdown(signal);
      setBreakdown(data);
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      setLoadError(err?.message || 'Unable to load live analytics breakdown from backend.');
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchBreakdown(false, controller.signal);
    return () => controller.abort();
  }, [fetchBreakdown]);

  const handleExportMetrics = () => {
    if (!breakdown) return;
    const blob = new Blob([JSON.stringify(breakdown, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `paypilot_analytics_breakdown_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const summary = breakdown?.summary;
  const deviceComp = breakdown?.device_comparison;
  const topRefundCat = breakdown?.category_refunds?.[0];
  const primaryDropStep =
    breakdown?.funnel?.reduce(
      (worst, s) => (s.drop_pct > worst.drop_pct ? s : worst),
      breakdown.funnel[0] || { step: 'Completed Order', count: 0, conversion_pct: 0, drop_pct: 0 }
    ) || null;

  return (
    <div className="space-y-8 animate-fadeIn">
      {/* Header */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <h2 className="text-2xl lg:text-3xl font-extrabold text-slate-900 tracking-tight">
              Diagnostic Analytics Hub
            </h2>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-100 text-emerald-800 border border-emerald-300">
              LIVE CSV DATASET
            </span>
          </div>
          <p className="text-xs sm:text-sm font-medium text-slate-500 mt-1">
            Multidimensional funnel breakdown, checkout conversion drops, device friction, and refund anomalies from merchant_transactions.csv.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => fetchBreakdown(true)}
            isLoading={isRefreshing}
            leftIcon={<RefreshCw className="w-3.5 h-3.5" />}
          >
            Refresh
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={handleExportMetrics}
            disabled={!breakdown}
            leftIcon={<Download className="w-3.5 h-3.5" />}
          >
            Export Metrics
          </Button>
        </div>
      </div>

      {isLoading && !breakdown && (
        <div className="space-y-6" data-testid="analytics-loading-skeleton">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            {[0, 1, 2, 3].map((idx) => (
              <Card key={idx} className="p-5">
                <LoadingSkeleton rows={2} />
              </Card>
            ))}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card className="p-6">
              <LoadingSkeleton rows={4} />
            </Card>
            <Card className="p-6">
              <LoadingSkeleton rows={4} />
            </Card>
          </div>
        </div>
      )}

      {!isLoading && loadError && !breakdown && (
        <Card className="p-6 border-red-200 bg-red-50/70">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-red-600 flex-shrink-0 mt-0.5" />
              <div>
                <h3 className="text-sm font-bold text-red-900">Analytics breakdown unavailable</h3>
                <p className="text-xs text-red-700 mt-0.5">{loadError}</p>
              </div>
            </div>
            <Button variant="secondary" size="sm" onClick={() => fetchBreakdown(false)}>
              Retry
            </Button>
          </div>
        </Card>
      )}

      {breakdown && summary && deviceComp && (
        <>
          {/* Top 4 Insight Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <Card className="flex flex-col justify-between">
              <div>
                <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
                  Funnel Conversion Rate
                </span>
                <h3 className="text-2xl font-extrabold text-slate-900 mt-1 font-mono">
                  {summary.overall_success_rate_pct}%
                </h3>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-amber-600 font-semibold mt-3">
                <TrendingDown className="w-3.5 h-3.5" />
                <span>
                  {summary.failed_transactions.toLocaleString()} non-completed of{' '}
                  {summary.total_transactions.toLocaleString()} attempts
                </span>
              </div>
            </Card>

            <Card className="flex flex-col justify-between">
              <div>
                <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
                  Mobile vs Desktop Gap
                </span>
                <h3 className="text-2xl font-extrabold text-red-600 mt-1 font-mono">
                  {deviceComp.mobile_desktop_gap_pct}%
                </h3>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-slate-500 font-medium mt-3">
                <span>
                  Mobile {deviceComp.mobile_conversion_rate_pct}% vs Desktop{' '}
                  {deviceComp.desktop_conversion_rate_pct}%
                </span>
              </div>
            </Card>

            <Card className="flex flex-col justify-between">
              <div>
                <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
                  Total Lost GTV
                </span>
                <h3 className="text-2xl font-extrabold text-slate-900 mt-1">
                  <FormattedCurrency amountInINR={summary.gross_failed_value_inr} />
                </h3>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-emerald-700 font-semibold mt-3">
                <Sparkles className="w-3.5 h-3.5" />
                <span>
                  <FormattedCurrency amountInINR={summary.recoverable_opportunity_inr} /> recoverable
                </span>
              </div>
            </Card>

            <Card className="flex flex-col justify-between">
              <div>
                <span className="text-xs font-bold text-slate-400 uppercase tracking-wider">
                  High Refund Category
                </span>
                <h3 className="text-2xl font-extrabold text-amber-600 mt-1 font-mono">
                  {topRefundCat ? `${topRefundCat.refund_rate_pct}%` : '—'}
                </h3>
              </div>
              <div className="flex items-center gap-1.5 text-xs text-slate-500 font-medium mt-3">
                <span>
                  {topRefundCat
                    ? `${topRefundCat.category.replace(/_/g, ' ')} (${topRefundCat.refunded_orders_count} refunds)`
                    : 'No refund data'}
                </span>
              </div>
            </Card>
          </div>

          {/* Funnel & Device Split Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Checkout Conversion Funnel */}
            <Card className="flex flex-col justify-between">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">Checkout Conversion Funnel</h3>
                  <p className="text-xs text-slate-500">
                    Step-by-step attempt progression across payment initiation & completion
                  </p>
                </div>
                <Badge variant="neutral" size="sm">
                  {summary.total_transactions.toLocaleString()} Total Attempts
                </Badge>
              </div>

              <div className="space-y-4 my-2">
                {breakdown.funnel.map((step, idx) => (
                  <div key={step.step} className="space-y-1.5">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-800 flex items-center gap-2">
                        <span className="w-5 h-5 rounded-full bg-slate-100 text-slate-700 flex items-center justify-center font-mono text-[10px]">
                          {idx + 1}
                        </span>
                        {step.step}
                      </span>
                      <div className="flex items-center gap-3">
                        <span className="text-slate-500 font-mono">
                          {step.count.toLocaleString()} txns
                        </span>
                        <span className="font-mono font-bold text-slate-900">
                          {step.conversion_pct}%
                        </span>
                        {step.drop_pct > 0 && (
                          <span className="text-[11px] text-red-600 font-semibold">
                            -{step.drop_pct}%
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="w-full bg-slate-100 rounded-full h-2.5 overflow-hidden">
                      <div
                        className="bg-primary h-2.5 rounded-full transition-all duration-300"
                        style={{ width: `${step.conversion_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600">
                <span>
                  Primary Drop-Off:{' '}
                  <strong>
                    {primaryDropStep ? `${primaryDropStep.step} (-${primaryDropStep.drop_pct}%)` : '—'}
                  </strong>
                </span>
                {onNavigateToAI && (
                  <button
                    onClick={onNavigateToAI}
                    className="text-primary font-bold hover:underline flex items-center gap-1"
                  >
                    <span>Investigate with AI</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                )}
              </div>
            </Card>

            {/* Device Performance Disparity */}
            <Card className="flex flex-col justify-between">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">Device Channel Conversion Gap</h3>
                  <p className="text-xs text-slate-500">Mobile friction analysis vs. Desktop benchmark</p>
                </div>
                <Badge variant="error" size="sm">
                  {deviceComp.mobile_desktop_gap_pct}% Gap
                </Badge>
              </div>

              <div className="grid grid-cols-2 gap-4 my-2">
                {/* Mobile Card */}
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 flex flex-col justify-between">
                  <div className="flex items-center gap-2 mb-2 text-slate-700">
                    <Smartphone className="w-5 h-5 text-primary" />
                    <h4 className="text-sm font-bold">Mobile Devices</h4>
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs text-slate-500">Conversion Rate</p>
                    <h5 className="text-xl font-extrabold text-slate-900 font-mono">
                      {deviceComp.mobile.conversion_rate_pct}%
                    </h5>
                  </div>
                  <div className="mt-3 pt-2 border-t border-slate-200 text-[11px] text-slate-600 space-y-0.5">
                    <div>
                      Attempts:{' '}
                      <span className="font-mono font-bold">
                        {deviceComp.mobile.sessions.toLocaleString()}
                      </span>
                    </div>
                    <div>
                      Completed:{' '}
                      <span className="font-mono font-bold">
                        {deviceComp.mobile.completed.toLocaleString()}
                      </span>
                    </div>
                    <div className="text-red-600 font-semibold">
                      Failure Rate: {deviceComp.mobile.failure_rate_pct}%
                    </div>
                  </div>
                </div>

                {/* Desktop Card */}
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 flex flex-col justify-between">
                  <div className="flex items-center gap-2 mb-2 text-slate-700">
                    <Monitor className="w-5 h-5 text-slate-600" />
                    <h4 className="text-sm font-bold">Desktop Browser</h4>
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs text-slate-500">Conversion Rate</p>
                    <h5 className="text-xl font-extrabold text-emerald-700 font-mono">
                      {deviceComp.desktop.conversion_rate_pct}%
                    </h5>
                  </div>
                  <div className="mt-3 pt-2 border-t border-slate-200 text-[11px] text-slate-600 space-y-0.5">
                    <div>
                      Attempts:{' '}
                      <span className="font-mono font-bold">
                        {deviceComp.desktop.sessions.toLocaleString()}
                      </span>
                    </div>
                    <div>
                      Completed:{' '}
                      <span className="font-mono font-bold">
                        {deviceComp.desktop.completed.toLocaleString()}
                      </span>
                    </div>
                    <div className="text-emerald-700 font-semibold">
                      Failure Rate: {deviceComp.desktop.failure_rate_pct}%
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 pt-3 border-t border-slate-100 bg-red-50/50 -mx-5 -mb-5 p-4 rounded-b-xl border border-red-100 flex items-center justify-between text-xs">
                <span className="text-red-800 font-medium">
                  Estimated Mobile Lost Revenue:{' '}
                  <FormattedCurrency
                    amountInINR={deviceComp.lost_revenue_mobile_inr}
                    className="font-bold"
                  />
                </span>
              </div>
            </Card>
          </div>

          {/* Payment Method Performance & Daily Success Trend */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <Card>
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">
                    Payment Method Decline & Share Comparison
                  </h3>
                  <p className="text-xs text-slate-500">
                    Success rate, failure rate, and failed GTV by payment rail
                  </p>
                </div>
                <Badge variant="neutral" size="sm">
                  {breakdown.payment_methods.length} Rails
                </Badge>
              </div>
              <div className="space-y-3">
                {breakdown.payment_methods.map((pm) => (
                  <div key={pm.method} className="p-3 bg-slate-50 border border-slate-200/80 rounded-xl">
                    <div className="flex justify-between items-center text-xs mb-1.5">
                      <span className="font-bold text-slate-900">
                        {pm.method.replace(/_/g, ' ')}{' '}
                        <span className="text-slate-400 font-mono font-normal">
                          ({pm.share_pct}% share)
                        </span>
                      </span>
                      <div className="flex items-center gap-3">
                        <span className="font-mono text-emerald-700 font-bold">
                          {pm.success_rate_pct}% ok
                        </span>
                        <span className="font-mono text-red-600 font-bold">
                          <FormattedCurrency amountInINR={pm.lost_inr} hideDecimals /> lost
                        </span>
                      </div>
                    </div>
                    <div className="w-full bg-slate-200 rounded-full h-1.5 overflow-hidden">
                      <div
                        className="h-1.5 rounded-full bg-primary"
                        style={{ width: `${Math.min(pm.success_rate_pct, 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="flex flex-col justify-between">
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">
                    Daily Payment Success Rate Trend
                  </h3>
                  <p className="text-xs text-slate-500">
                    Recent daily completion rate (%) and retry recovery opportunity
                  </p>
                </div>
                <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded-lg">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  Recoverable Pool: <FormattedCurrency amountInINR={breakdown.retry_recovery.recoverable_opportunity_estimate_inr} hideDecimals />
                </span>
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={breakdown.daily_trend}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#64748b' }} minTickGap={16} />
                    <YAxis domain={[60, 100]} tick={{ fontSize: 10, fill: '#64748b' }} unit="%" />
                    <Tooltip />
                    <Area
                      type="monotone"
                      dataKey="success_rate_pct"
                      name="Success Rate (%)"
                      stroke="#006c49"
                      fill="#10b981"
                      fillOpacity={0.18}
                      strokeWidth={2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          {/* Failure Reasons & Category Refunds */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Failure Reasons Breakdown */}
            <Card>
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">Top Payment Failure Reasons</h3>
                  <p className="text-xs text-slate-500">Technical & issuer decline taxonomy</p>
                </div>
              </div>

              <div className="space-y-3">
                {breakdown.failure_reasons.map((f) => (
                  <div
                    key={f.failure_reason}
                    className="p-3 bg-slate-50 border border-slate-200/80 rounded-xl flex items-center justify-between"
                  >
                    <div>
                      <h4 className="text-xs font-bold text-slate-900 font-mono">
                        {f.failure_reason}
                      </h4>
                      <p className="text-[11px] text-slate-500 font-mono mt-0.5">
                        {f.count.toLocaleString()} failed transactions ({f.share_of_failures_pct}%)
                      </p>
                    </div>
                    <div className="text-right">
                      <span className="text-xs font-bold text-red-600 font-mono">
                        <FormattedCurrency amountInINR={f.lost_revenue_inr} />
                      </span>
                      <p className="text-[10px] text-slate-400">Lost GTV</p>
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            {/* Product Category Refund Heatmap */}
            <Card>
              <div className="flex justify-between items-center mb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-900">Product Category Refund Rates</h3>
                  <p className="text-xs text-slate-500">Return rates and refunded value across catalog</p>
                </div>
                {topRefundCat && (
                  <Badge variant="warning" size="sm">
                    {topRefundCat.category.replace(/_/g, ' ')} Outlier
                  </Badge>
                )}
              </div>

              <div className="space-y-3">
                {breakdown.category_refunds.map((cat, idx) => (
                  <div key={cat.category} className="p-3 bg-slate-50 border border-slate-200/80 rounded-xl">
                    <div className="flex justify-between items-center text-xs mb-1.5">
                      <span className="font-bold text-slate-900">
                        {cat.category.replace(/_/g, ' ')}
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="text-[11px] text-slate-500">
                          Refunded:{' '}
                          <FormattedCurrency amountInINR={cat.refunded_amount_inr} hideDecimals />
                        </span>
                        <span
                          className={`font-mono font-bold ${
                            cat.refund_rate_pct > 10 ? 'text-red-600' : 'text-slate-700'
                          }`}
                        >
                          {cat.refund_rate_pct}%
                        </span>
                      </div>
                    </div>
                    <div className="w-full bg-slate-200 rounded-full h-1.5 overflow-hidden">
                      <div
                        className="h-1.5 rounded-full"
                        style={{
                          width: `${Math.min(cat.refund_rate_pct * 5, 100)}%`,
                          backgroundColor: CATEGORY_COLORS[idx % CATEGORY_COLORS.length],
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
};
