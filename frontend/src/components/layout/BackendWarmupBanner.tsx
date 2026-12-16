import React, { useEffect, useState } from 'react';
import { CheckCircle2, Loader2 } from 'lucide-react';
import { apiClient } from '../../api/client';

interface BackendWarmupBannerProps {
  onHealthChange?: (healthy: boolean) => void;
  slowThresholdMs?: number;
}

type BannerState = 'hidden' | 'waking' | 'live';

const RETRY_BACKOFF_MS = [2000, 4000, 6000, 8000, 10000];
const MAX_WARMUP_MS = 90000;

export const BackendWarmupBanner: React.FC<BackendWarmupBannerProps> = ({
  onHealthChange,
  slowThresholdMs = 1500,
}) => {
  const [bannerState, setBannerState] = useState<BannerState>('hidden');

  useEffect(() => {
    let cancelled = false;
    let activeController: AbortController | null = null;
    let slowTimer: ReturnType<typeof setTimeout> | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let dismissTimer: ReturnType<typeof setTimeout> | null = null;
    const startedAt = Date.now();
    let shownWaking = false;
    let attempt = 0;

    const showWaking = () => {
      if (cancelled) return;
      shownWaking = true;
      setBannerState('waking');
      onHealthChange?.(false);
    };

    const probe = async () => {
      if (cancelled) return;
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;

      slowTimer = setTimeout(() => {
        showWaking();
      }, slowThresholdMs);

      try {
        await apiClient.pingHealth(controller.signal);
        if (slowTimer) clearTimeout(slowTimer);
        if (cancelled) return;

        onHealthChange?.(true);
        if (shownWaking) {
          setBannerState('live');
          dismissTimer = setTimeout(() => {
            if (!cancelled) setBannerState('hidden');
          }, 2500);
        } else {
          setBannerState('hidden');
        }
      } catch (err: any) {
        if (slowTimer) clearTimeout(slowTimer);
        if (cancelled || err?.name === 'AbortError') return;

        showWaking();
        const elapsed = Date.now() - startedAt;
        if (elapsed < MAX_WARMUP_MS) {
          const delay = RETRY_BACKOFF_MS[Math.min(attempt, RETRY_BACKOFF_MS.length - 1)];
          attempt += 1;
          retryTimer = setTimeout(probe, delay);
        }
      }
    };

    probe();

    return () => {
      cancelled = true;
      activeController?.abort();
      if (slowTimer) clearTimeout(slowTimer);
      if (retryTimer) clearTimeout(retryTimer);
      if (dismissTimer) clearTimeout(dismissTimer);
    };
  }, [onHealthChange, slowThresholdMs]);

  if (bannerState === 'hidden') {
    return null;
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={`border-b px-6 py-2 text-xs font-semibold flex items-center justify-center gap-2 transition-colors ${
        bannerState === 'live'
          ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
          : 'bg-amber-50 border-amber-200 text-amber-900'
      }`}
    >
      {bannerState === 'waking' ? (
        <>
          <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-600 flex-shrink-0" />
          <span>Waking up Render backend (free tier cold start, ~20–40s)...</span>
        </>
      ) : (
        <>
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" />
          <span>Backend live</span>
        </>
      )}
    </div>
  );
};
