import { useMutation, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Server, X } from 'lucide-react';
import { refreshNodesNow } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { DashboardSnapshot, NodeStatus } from '../../types/api';

interface NodeDetailSheetProps {
  nodes?: NodeStatus[];
}

function formatCheckedTime(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '-';
  return dt.toLocaleTimeString('ko-KR', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

export function NodeDetailSheet({ nodes = [] }: NodeDetailSheetProps) {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const activeSheet = useUIStore((s) => s.activeSheet);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const selectedNodeId = useUIStore((s) => s.selectedNodeId);
  const setSelectedNodeId = useUIStore((s) => s.setSelectedNodeId);
  const showToast = useUIStore((s) => s.showToast);

  const isOpen = activeSheet === 'NODE_DETAIL';
  const node = nodes.find((n) => n.id === selectedNodeId) ?? nodes[0];

  const refreshMutation = useMutation({
    mutationFn: refreshNodesNow,
    onSuccess: (updatedNodes) => {
      queryClient.setQueryData<DashboardSnapshot>(DASHBOARD_QUERY_KEY, (prev) =>
        prev ? { ...prev, nodes: updatedNodes } : prev,
      );
      showToast('success', '홈랩 노드 상태를 다시 확인했습니다.');
    },
    onError: () => {
      showToast('error', '노드 재확인에 실패했습니다.');
    },
  });

  if (!isOpen || !node) return null;

  const badgeStyle =
    node.status === 'ONLINE'
      ? 'bg-[#0C2B1D] text-[var(--status-online)]'
      : node.status === 'BOOTING'
        ? 'bg-[#2B2008] text-[var(--status-booting)]'
        : node.id === 'windows'
          ? 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]'
          : 'bg-[#2C1014] text-[var(--status-offline)]';

  const metrics = node.systemMetrics;

  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 p-3"
      onClick={() => setActiveSheet('NONE')}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[540px] rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] p-3.5 shadow-2xl"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {nodes.map((n) => (
              <button
                key={n.id}
                type="button"
                onClick={() => {
                  haptic(8);
                  setSelectedNodeId(n.id);
                }}
                className={`h-8 rounded-[9px] px-2.5 text-[12px] font-bold ${
                  node.id === n.id
                    ? 'bg-[var(--accent-primary)] text-white'
                    : 'bg-[var(--bg-surface-2)] text-[var(--text-secondary)]'
                }`}
              >
                {n.name}
              </button>
            ))}
          </div>
          <button
            type="button"
            aria-label="닫기"
            onClick={() => setActiveSheet('NONE')}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mb-2.5 flex items-center justify-between rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] px-3 py-2.5">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-[var(--accent-primary)]" />
            <div>
              <div className="flex items-center gap-1.5">
                <span className="text-[14px] font-bold text-[var(--text-primary)]">{node.name}</span>
                {node.isSelf && (
                  <span className="rounded bg-[var(--accent-primary-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--accent-primary)]">
                    현재 호스트
                  </span>
                )}
              </div>
              <div className="tabular-nums text-[11px] text-[var(--text-tertiary)]">
                IP: {node.host} · 확인: {formatCheckedTime(node.checkedAt)}
              </div>
            </div>
          </div>

          <div className="flex flex-col items-end gap-1">
            <span className={`rounded-[6px] px-2 py-0.5 text-[11px] font-bold ${badgeStyle}`}>
              {node.status}
            </span>
            <span className="tabular-nums text-[11px] font-medium text-[var(--text-secondary)]">
              {node.latencyMs !== null ? `${node.latencyMs}ms` : '응답 없음'}
            </span>
          </div>
        </div>

        {metrics && (
          <div className="mb-2.5 grid grid-cols-4 gap-1.5">
            <div className="rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
              <div className="text-[10px] text-[var(--text-tertiary)]">CPU 온도</div>
              <div className="tabular-nums mt-0.5 text-[13px] font-bold text-[var(--text-primary)]">
                {metrics.cpuTempC !== null ? `${metrics.cpuTempC}°C` : '-'}
              </div>
            </div>
            <div className="rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
              <div className="text-[10px] text-[var(--text-tertiary)]">Load (1m)</div>
              <div className="tabular-nums mt-0.5 text-[13px] font-bold text-[var(--text-primary)]">
                {metrics.loadAvg1m !== null ? metrics.loadAvg1m : '-'}
              </div>
            </div>
            <div className="rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
              <div className="text-[10px] text-[var(--text-tertiary)]">메모리</div>
              <div className="tabular-nums mt-0.5 text-[13px] font-bold text-[var(--text-primary)]">
                {metrics.memoryUsedPercent !== null
                  ? `${metrics.memoryUsedPercent}%`
                  : '-'}
              </div>
            </div>
            <div className="rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
              <div className="text-[10px] text-[var(--text-tertiary)]">디스크</div>
              <div className="tabular-nums mt-0.5 text-[13px] font-bold text-[var(--text-primary)]">
                {metrics.diskUsedPercent !== null
                  ? `${metrics.diskUsedPercent}%`
                  : '-'}
              </div>
            </div>
          </div>
        )}

        <button
          type="button"
          disabled={refreshMutation.isPending}
          onClick={() => {
            haptic(12);
            refreshMutation.mutate();
          }}
          className="tds-btn flex h-[44px] !min-h-[44px] w-full items-center justify-center gap-1.5 rounded-[12px] bg-[var(--accent-primary)] text-[13px] font-bold text-white disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${refreshMutation.isPending ? 'animate-spin' : ''}`} />
          <span>{refreshMutation.isPending ? '전체 노드 확인 중...' : '전체 노드 지금 다시 확인'}</span>
        </button>
      </div>
    </div>
  );
}
