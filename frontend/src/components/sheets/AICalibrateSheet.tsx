import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { updateAIUsageManual } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { AIProviderUsage } from '../../types/api';

interface AICalibrateSheetProps {
  providers?: AIProviderUsage[];
}

const REMAINING_PRESETS = [
  { label: '여유 80%', remaining: 80 },
  { label: '절반 50%', remaining: 50 },
  { label: '주의 20%', remaining: 20 },
  { label: '소진 0%', remaining: 0 },
];

const RESET_PRESETS = [
  { label: '+1시간', mins: 60 },
  { label: '+3시간', mins: 180 },
  { label: '+5시간', mins: 300 },
  { label: '타이머 없음', mins: null },
];

export function AICalibrateSheet({ providers = [] }: AICalibrateSheetProps) {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const activeSheet = useUIStore((s) => s.activeSheet);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const selectedAIProviderId = useUIStore((s) => s.selectedAIProviderId);
  const setSelectedAIProviderId = useUIStore((s) => s.setSelectedAIProviderId);
  const showToast = useUIStore((s) => s.showToast);

  const activeProvider =
    providers.find((p) => p.providerId === selectedAIProviderId) ?? providers[0];

  const [selectedRemaining, setSelectedRemaining] = useState<number>(80);
  const [resetMins, setResetMins] = useState<number | null>(300);

  useEffect(() => {
    if (activeSheet === 'AI_CALIBRATE' && activeProvider) {
      setSelectedRemaining(Math.max(0, Math.round(100 - activeProvider.usedPercent)));
    }
  }, [activeSheet, activeProvider?.providerId]);

  const mutation = useMutation({
    mutationFn: () =>
      updateAIUsageManual({
        providerId: activeProvider?.providerId ?? 'agy-gemini',
        usedPercent: Math.max(0, Math.min(100, 100 - selectedRemaining)),
        resetInMinutes: resetMins,
      }),
    onSuccess: () => {
      setActiveSheet('NONE');
      showToast('success', `${activeProvider?.displayName ?? 'AI'} 할당량을 보정했습니다.`);
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: () => {
      showToast('error', '할당량 보정 저장에 실패했습니다.');
    },
  });

  if (activeSheet !== 'AI_CALIBRATE') return null;

  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 p-3"
      onClick={() => setActiveSheet('NONE')}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[520px] rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] p-3.5 shadow-2xl"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {providers.map((p) => (
              <button
                key={p.providerId}
                type="button"
                onClick={() => {
                  haptic(8);
                  setSelectedAIProviderId(p.providerId);
                  setSelectedRemaining(Math.max(0, Math.round(100 - p.usedPercent)));
                }}
                className={`h-9 rounded-[10px] px-2.5 text-[12px] font-bold ${
                  activeProvider?.providerId === p.providerId
                    ? 'bg-[var(--accent-primary)] text-white'
                    : 'bg-[var(--bg-surface-2)] text-[var(--text-secondary)]'
                }`}
              >
                {p.displayName}
              </button>
            ))}
          </div>
          <button
            type="button"
            aria-label="닫기"
            onClick={() => setActiveSheet('NONE')}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mb-2.5">
          <div className="mb-1 text-[11px] font-semibold text-[var(--text-secondary)]">
            현재 잔여 쿼터 선택
          </div>
          <div className="grid grid-cols-4 gap-1.5">
            {REMAINING_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  haptic(10);
                  setSelectedRemaining(p.remaining);
                }}
                className={`tds-btn rounded-[10px] border text-[12px] font-bold ${
                  selectedRemaining === p.remaining
                    ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)] text-[var(--text-primary)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-surface-1)] text-[var(--text-secondary)]'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mb-3">
          <div className="mb-1 text-[11px] font-semibold text-[var(--text-secondary)]">
            다음 리셋 타이머
          </div>
          <div className="grid grid-cols-4 gap-1.5">
            {RESET_PRESETS.map((r) => (
              <button
                key={r.label}
                type="button"
                onClick={() => {
                  haptic(10);
                  setResetMins(r.mins);
                }}
                className={`tds-btn rounded-[10px] border text-[12px] font-semibold ${
                  resetMins === r.mins
                    ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)] text-[var(--text-primary)]'
                    : 'border-[var(--border-subtle)] bg-[var(--bg-surface-1)] text-[var(--text-secondary)]'
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>

        <button
          type="button"
          disabled={mutation.isPending}
          onClick={() => {
            haptic(14);
            mutation.mutate();
          }}
          className="tds-btn w-full rounded-[12px] bg-[var(--accent-primary)] text-[14px] font-bold text-white"
        >
          {mutation.isPending ? '저장 중...' : `잔여 ${selectedRemaining}% 적용하기`}
        </button>
      </div>
    </div>
  );
}
