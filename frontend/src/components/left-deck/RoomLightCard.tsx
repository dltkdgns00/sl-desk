import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Lightbulb, Loader2 } from 'lucide-react';
import { ApiHttpError, toggleRoomLight } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { DashboardSnapshot, RoomLightState } from '../../types/api';

interface RoomLightCardProps {
  roomLight?: RoomLightState;
}

export function RoomLightCard({ roomLight }: RoomLightCardProps) {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const showToast = useUIStore((s) => s.showToast);

  const configured = roomLight?.configured ?? false;
  const online = roomLight?.online ?? false;
  const isOn = roomLight?.isOn ?? false;
  const label = roomLight?.label ?? '방 불';

  const mutation = useMutation({
    mutationFn: (targetOn: boolean) => toggleRoomLight(targetOn),
    onMutate: async (targetOn: boolean) => {
      await queryClient.cancelQueries({ queryKey: DASHBOARD_QUERY_KEY });
      const previousSnapshot = queryClient.getQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY);
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev?.roomLight
          ? {
              ...prev,
              roomLight: { ...prev.roomLight, isOn: targetOn },
            }
          : prev,
      );
      return { previousSnapshot };
    },
    onSuccess: (updated) => {
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev ? { ...prev, roomLight: updated } : prev,
      );
      showToast('success', `${updated.label}을 ${updated.isOn ? '켰습니다' : '껐습니다'}.`);
    },
    onError: (err, _targetOn, context) => {
      if (context?.previousSnapshot) {
        queryClient.setQueryData(DASHBOARD_QUERY_KEY, context.previousSnapshot);
      }
      if (err instanceof ApiHttpError && err.code === 'HOMEBRIDGE_NOT_CONFIGURED') {
        showToast('info', 'config.yaml에 Homebridge 계정과 방 불 이름을 입력해 주세요.');
      } else {
        showToast('error', err instanceof Error ? err.message : '방 불 제어에 실패했습니다.');
      }
    },
  });

  const handleTap = () => {
    if (mutation.isPending) return;
    haptic(12);
    if (!configured) {
      showToast('info', 'config.yaml에 Homebridge 설정을 입력하면 바로 제어됩니다.');
      return;
    }
    mutation.mutate(!isOn);
  };

  const statusText = !configured
    ? '설정 필요'
    : !online
      ? '응답 없음'
      : isOn
        ? '켜짐'
        : '꺼짐';

  return (
    <button
      type="button"
      onClick={handleTap}
      className={`tds-btn flex h-[46px] !min-h-[46px] w-full shrink-0 items-center justify-between rounded-[14px] border px-2.5 text-left ${
        isOn && configured && online
          ? 'border-[#4D380E] bg-[#1F1809] active:bg-[#2B2008]'
          : 'border-[var(--border-subtle)] bg-[var(--bg-surface-1)] active:bg-[var(--bg-interactive-pressed)]'
      }`}
    >
      <div className="flex min-w-0 items-center gap-2">
        <div
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] ${
            isOn && configured && online
              ? 'bg-[#3D2C0A] text-[var(--status-booting)]'
              : 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]'
          }`}
        >
          {mutation.isPending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent-primary)]" />
          ) : (
            <Lightbulb className="h-3.5 w-3.5" />
          )}
        </div>
        <div className="flex min-w-0 items-baseline gap-1.5">
          <span className="truncate text-[13px] font-bold text-[var(--text-primary)]">{label}</span>
          <span className="shrink-0 text-[10px] font-medium text-[var(--text-tertiary)]">
            {statusText}
          </span>
        </div>
      </div>

      <span
        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
          !configured
            ? 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]'
            : isOn && online
              ? 'bg-[var(--status-booting)] text-[#000000]'
              : 'bg-[var(--bg-surface-2)] text-[var(--text-secondary)]'
        }`}
      >
        {!configured ? 'Homebridge' : isOn && online ? 'ON' : 'OFF'}
      </span>
    </button>
  );
}
