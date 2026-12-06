import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Power, RotateCw, Zap } from 'lucide-react';
import { runDesktopModeMacro, sendWolPacket } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { DashboardSnapshot, WindowsPowerStatus } from '../../types/api';

interface WindowsPowerCardProps {
  windowsPower?: WindowsPowerStatus;
  pcName?: string;
}

export function WindowsPowerCard({ windowsPower, pcName }: WindowsPowerCardProps) {
  const displayName = pcName || 'Windows PC';
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const macroRunning = useUIStore((s) => s.macroRunning);
  const setMacroRunning = useUIStore((s) => s.setMacroRunning);
  const optimisticBootUntil = useUIStore((s) => s.optimisticBootUntil);
  const setOptimisticBootUntil = useUIStore((s) => s.setOptimisticBootUntil);
  const showToast = useUIStore((s) => s.showToast);

  const [elapsedSec, setElapsedSec] = useState(0);

  const serverState = windowsPower?.state ?? 'OFFLINE';
  const isBooting =
    serverState === 'BOOTING' ||
    (serverState === 'OFFLINE' &&
      optimisticBootUntil !== null &&
      Date.now() < optimisticBootUntil);

  const effectiveState = isBooting ? 'BOOTING' : serverState;

  useEffect(() => {
    if (effectiveState !== 'BOOTING') {
      setElapsedSec(0);
      return;
    }
    const startMs = windowsPower?.wolSentAt
      ? new Date(windowsPower.wolSentAt).getTime()
      : Date.now();
    const update = () => {
      setElapsedSec(Math.max(1, Math.floor((Date.now() - startMs) / 1000)));
    };
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [effectiveState, windowsPower?.wolSentAt]);

  const wolMutation = useMutation({
    mutationFn: () => sendWolPacket(),
    onMutate: () => {
      setOptimisticBootUntil(Date.now() + 60_000);
    },
    onSuccess: (res) => {
      showToast('info', 'Windows WOL 신호를 보냈습니다. 부팅 상태를 추적합니다.');
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev
          ? {
              ...prev,
              pollRecommendedSec: res.boostPollSec,
              windowsPower: {
                state: 'BOOTING',
                wolSentAt: res.wolSentAt,
                boostUntil: new Date(Date.now() + 60_000).toISOString(),
              },
            }
          : prev,
      );
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: (err) => {
      setOptimisticBootUntil(null);
      showToast('error', err instanceof Error ? err.message : 'WOL 전송에 실패했습니다.');
    },
  });

  const macroMutation = useMutation({
    mutationFn: () => runDesktopModeMacro(),
    onMutate: () => {
      setMacroRunning(true);
      setOptimisticBootUntil(Date.now() + 60_000);
    },
    onSuccess: (res) => {
      if (res.overallStatus === 'PARTIAL_SUCCESS') {
        showToast(
          'warning',
          res.userHint ?? 'Windows 부팅 신호를 보냈습니다 (Mac 절전으로 모니터 전환 생략).',
        );
      } else {
        showToast('success', '윈도우 부팅 및 모니터 입력 전환을 완료했습니다.');
      }
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev
          ? {
              ...prev,
              pollRecommendedSec: 3,
              monitor: res.monitorState,
              windowsPower: {
                state: res.windowsState,
                wolSentAt: new Date().toISOString(),
                boostUntil: new Date(Date.now() + 60_000).toISOString(),
              },
            }
          : prev,
      );
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: (err) => {
      setOptimisticBootUntil(null);
      showToast('error', err instanceof Error ? err.message : '복합 매크로 실행에 실패했습니다.');
    },
    onSettled: () => {
      setMacroRunning(false);
    },
  });

  const badgeStyle =
    effectiveState === 'ONLINE'
      ? 'bg-[#0C2B1D] text-[var(--status-online)]'
      : effectiveState === 'BOOTING'
        ? 'bg-[#2B2008] text-[var(--status-booting)]'
        : 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]';

  const badgeLabel =
    effectiveState === 'ONLINE'
      ? 'Online'
      : effectiveState === 'BOOTING'
        ? `Booting ${elapsedSec}s`
        : 'Offline';

  return (
    <div className="flex flex-1 min-h-0 flex-col justify-between rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="flex items-center justify-between">
        <span className="text-[12px] font-semibold text-[var(--text-secondary)]">
          {displayName} (Win 11)
        </span>
        <span className={`tabular-nums rounded-[6px] px-2 py-0.5 text-[11px] font-semibold ${badgeStyle}`}>
          {badgeLabel}
        </span>
      </div>

      <div className="flex flex-col gap-1.5">
        <div className="flex gap-1.5">
          <button
            type="button"
            disabled={wolMutation.isPending || effectiveState === 'BOOTING' || effectiveState === 'ONLINE'}
            onClick={() => {
              haptic(12);
              wolMutation.mutate();
            }}
            className={`tds-btn flex h-[44px] !min-h-[44px] flex-1 items-center justify-center gap-1.5 rounded-[12px] border px-2 text-[13px] font-semibold ${
              effectiveState === 'ONLINE'
                ? 'border-[#163B2A] bg-[#0C2B1D] text-[var(--status-online)]'
                : effectiveState === 'BOOTING'
                  ? 'border-[#4D380E] bg-[#2B2008] text-[var(--status-booting)]'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-surface-2)] text-[var(--text-primary)] active:bg-[var(--bg-interactive-pressed)]'
            }`}
          >
            <Power className="h-4 w-4 shrink-0" />
            <span className="truncate">
              {effectiveState === 'ONLINE'
                ? '가동 중'
                : effectiveState === 'BOOTING'
                  ? `부팅 중 ${elapsedSec}s`
                  : `${displayName} 켜기`}
            </span>
          </button>

          {effectiveState === 'BOOTING' && (
            <button
              type="button"
              aria-label="WOL 재전송"
              onClick={() => {
                haptic(12);
                wolMutation.mutate();
              }}
              className="tds-btn flex h-[44px] !min-h-[44px] w-[44px] shrink-0 items-center justify-center rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-2)] text-[var(--text-secondary)] active:bg-[var(--bg-interactive-pressed)]"
            >
              <RotateCw className="h-4 w-4" />
            </button>
          )}
        </div>

        <button
          type="button"
          disabled={macroRunning}
          onClick={() => {
            haptic(18);
            macroMutation.mutate();
          }}
          className="tds-btn flex h-[48px] flex-col items-center justify-center rounded-[12px] bg-[var(--accent-primary)] px-3 text-center text-[#FFFFFF] active:opacity-90 disabled:opacity-60"
        >
          <div className="flex items-center gap-1.5 text-[14px] font-bold leading-tight">
            <Zap className="h-4 w-4 shrink-0 fill-current" />
            <span>{macroRunning ? '전환 실행 중...' : '윈도우 전환 모드'}</span>
          </div>
          <span className="mt-0.5 text-[10px] font-medium text-white/80">
            WOL 발송 + 모니터 자동 전환
          </span>
        </button>
      </div>
    </div>
  );
}
