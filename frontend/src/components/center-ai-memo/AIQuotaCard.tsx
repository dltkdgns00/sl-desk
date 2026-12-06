import { useEffect, useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { AIProviderUsage } from '../../types/api';

interface AIQuotaCardProps {
  providers?: AIProviderUsage[];
}

function formatResetShort(resetAt: string | null, fallbackSeconds: number | null, nowMs: number): string {
  const seconds =
    resetAt !== null
      ? Math.max(0, Math.floor((new Date(resetAt).getTime() - nowMs) / 1000))
      : fallbackSeconds;
  if (seconds === null) return '대기';
  if (seconds <= 0) return '리셋 중';
  const hours = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${Math.max(1, mins)}m`;
}

export function AIQuotaCard({ providers = [] }: AIQuotaCardProps) {
  const haptic = useHaptic();
  const [nowMs, setNowMs] = useState(() => Date.now());
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const setSelectedAIProviderId = useUIStore((s) => s.setSelectedAIProviderId);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, []);

  const visibleProviders =
    providers.length > 0
      ? providers.slice(0, 3)
      : [
          {
            providerId: 'agy-gemini',
            displayName: 'Gemini',
            usedPercent: 0,
            remainingLabel: '잔여 100% · 여유',
            metricsLabel: null,
            resetAt: null,
            resetInSeconds: null,
            status: 'NORMAL' as const,
            sourceType: 'manual' as const,
            updatedAt: '',
          },
          {
            providerId: 'agy-claude',
            displayName: 'Claude · GPT',
            usedPercent: 0,
            remainingLabel: '잔여 100% · 여유',
            metricsLabel: null,
            resetAt: null,
            resetInSeconds: null,
            status: 'NORMAL' as const,
            sourceType: 'manual' as const,
            updatedAt: '',
          },
        ];

  const openCalibrate = (providerId?: string) => {
    haptic(10);
    setSelectedAIProviderId(providerId ?? visibleProviders[0]?.providerId ?? null);
    setActiveSheet('AI_CALIBRATE');
  };

  return (
    <div className="flex flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="text-[12px] font-semibold text-[var(--text-secondary)]">
          AI 할당량 모니터
        </span>
        <button
          type="button"
          onClick={() => openCalibrate()}
          className="flex h-6 shrink-0 items-center gap-1 rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-surface-2)] px-2 text-[11px] font-semibold text-[var(--text-secondary)] active:bg-[var(--bg-interactive-pressed)]"
        >
          <SlidersHorizontal className="h-3 w-3" />
          <span>보정</span>
        </button>
      </div>

      <div className="flex flex-col gap-1">
        {visibleProviders.map((item) => {
          const remaining = Math.max(0, Math.round(100 - item.usedPercent));
          const barColor =
            item.status === 'EXHAUSTED'
              ? 'bg-[var(--status-offline)]'
              : item.status === 'WARNING'
                ? 'bg-[var(--status-booting)]'
                : 'bg-[var(--accent-primary)]';
          const textColor =
            item.status === 'EXHAUSTED'
              ? 'text-[var(--status-offline)]'
              : item.status === 'WARNING'
                ? 'text-[var(--status-booting)]'
                : 'text-[var(--status-online)]';

          return (
            <button
              key={item.providerId}
              type="button"
              onClick={() => openCalibrate(item.providerId)}
              className="flex flex-col rounded-[10px] bg-[var(--bg-surface-2)] px-2 py-1 text-left active:bg-[var(--bg-interactive-pressed)]"
            >
              <div className="mb-1 flex items-baseline justify-between gap-1.5">
                <div className="flex min-w-0 items-baseline gap-1.5">
                  <span className="shrink-0 text-[12px] font-bold text-[var(--text-primary)]">
                    {item.displayName}
                  </span>
                  {item.metricsLabel && (
                    <span className="tabular-nums truncate text-[10px] font-medium text-[var(--text-tertiary)]">
                      {item.metricsLabel}
                    </span>
                  )}
                </div>

                <div className="flex shrink-0 items-baseline gap-1.5">
                  <span className="tabular-nums text-[10px] font-medium text-[var(--text-secondary)]">
                    {formatResetShort(item.resetAt, item.resetInSeconds, nowMs)}
                  </span>
                  <span className={`tabular-nums text-[13px] font-bold ${textColor}`}>
                    {remaining}%
                  </span>
                </div>
              </div>

              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-surface-1)]">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                  style={{ width: `${Math.min(100, Math.max(2, remaining))}%` }}
                />
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
