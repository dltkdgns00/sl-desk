import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Loader2, Monitor } from 'lucide-react';
import { ApiHttpError, switchMonitorSource } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { DashboardSnapshot, MonitorSourceId, MonitorState } from '../../types/api';

interface MonitorSwitchCardProps {
  monitor?: MonitorState;
}

export function MonitorSwitchCard({ monitor }: MonitorSwitchCardProps) {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const pendingTarget = useUIStore((s) => s.pendingMonitorTarget);
  const setPendingTarget = useUIStore((s) => s.setPendingMonitorTarget);
  const showToast = useUIStore((s) => s.showToast);

  const inputs = monitor?.availableInputs ?? [
    { id: 'dp' as const, label: 'MacBook', sublabel: 'DP', vcpValue: 208 },
    { id: 'hdmi1' as const, label: 'Windows', sublabel: 'HDMI 1', vcpValue: 144 },
    { id: 'hdmi2' as const, label: 'AUX', sublabel: 'HDMI 2', vcpValue: 145 },
  ];

  const mutation = useMutation({
    mutationFn: (target: MonitorSourceId) => switchMonitorSource(target),
    onMutate: (target) => {
      setPendingTarget(target);
    },
    onSuccess: (updatedMonitor) => {
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev ? { ...prev, monitor: updatedMonitor } : prev,
      );
      const matched = updatedMonitor.availableInputs.find(
        (i) => i.id === updatedMonitor.activeSource,
      );
      showToast('success', `${matched?.label ?? updatedMonitor.activeSource} (${matched?.sublabel ?? ''})로 전환했습니다.`);
    },
    onError: (err) => {
      if (err instanceof ApiHttpError && err.status === 504) {
        showToast(
          'warning',
          'MacBook이 절전/외출 중입니다. 모니터 조이스틱 또는 자동감지를 이용하세요.',
        );
      } else {
        showToast('error', err instanceof Error ? err.message : '모니터 전환에 실패했습니다.');
      }
    },
    onSettled: () => {
      setPendingTarget(null);
    },
  });

  const handleTap = (id: MonitorSourceId) => {
    if (pendingTarget) return;
    haptic(12);
    mutation.mutate(id);
  };

  return (
    <div className="flex flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <Monitor className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
          <span className="text-[12px] font-semibold tracking-tight text-[var(--text-secondary)]">
            {monitor?.model ?? 'LG 32UN650'}
          </span>
        </div>
        <span
          className={`rounded-[6px] px-1.5 py-0.5 text-[10px] font-semibold ${
            monitor?.proxyHostOnline
              ? 'bg-[#0C2B1D] text-[var(--status-online)]'
              : 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]'
          }`}
        >
          {monitor?.proxyHostOnline ? 'Mac 연결됨' : 'Mac 절전'}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-1.5">
        {inputs.map((item) => {
          const isActive = monitor?.activeSource === item.id;
          const isLoading = pendingTarget === item.id;
          return (
            <button
              key={item.id}
              type="button"
              disabled={pendingTarget !== null}
              onClick={() => handleTap(item.id)}
              className={`tds-btn flex h-[48px] flex-col items-center justify-center rounded-[12px] border px-1 text-center ${
                isActive
                  ? 'border-[var(--accent-primary)] bg-[var(--accent-primary-soft)] text-[var(--text-primary)]'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-surface-2)] text-[var(--text-secondary)] active:bg-[var(--bg-interactive-pressed)]'
              } ${!monitor?.proxyHostOnline ? 'opacity-75' : ''}`}
            >
              {isLoading ? (
                <Loader2 className="h-4 w-4 animate-spin text-[var(--accent-primary)]" />
              ) : (
                <>
                  <span className="w-full truncate text-[11px] font-bold leading-tight tracking-tight text-[var(--text-primary)]">
                    {item.label}
                  </span>
                  <span className="mt-0.5 text-[9.5px] font-medium text-[var(--text-tertiary)]">
                    {item.sublabel}
                  </span>
                </>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
