import { Server } from 'lucide-react';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { NodeStatus } from '../../types/api';

interface NodeMatrixCardProps {
  nodes?: NodeStatus[];
}

export function NodeMatrixCard({ nodes = [] }: NodeMatrixCardProps) {
  const haptic = useHaptic();
  const setSelectedNodeId = useUIStore((s) => s.setSelectedNodeId);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);

  return (
    <div className="flex flex-1 min-h-0 flex-col justify-between rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="mb-1 flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <Server className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
          <span className="text-[12px] font-semibold text-[var(--text-secondary)]">홈랩 노드</span>
        </div>
        <span className="text-[10px] font-medium text-[var(--text-tertiary)]">탭하여 상세</span>
      </div>

      <div className="grid flex-1 grid-cols-2 gap-1.5">
        {nodes.slice(0, 4).map((node) => {
          const dotColor =
            node.status === 'ONLINE'
              ? 'bg-[var(--status-online)]'
              : node.status === 'BOOTING'
                ? 'bg-[var(--status-booting)]'
                : node.id === 'windows'
                  ? 'bg-[var(--status-inactive)]'
                  : 'bg-[var(--status-offline)]';

          const metaText =
            node.status === 'ONLINE'
              ? [
                  node.latencyMs !== null ? `${node.latencyMs}ms` : 'Online',
                  node.cpuTempC !== null ? `${node.cpuTempC}°` : null,
                ]
                  .filter(Boolean)
                  .join(' · ')
              : node.status === 'BOOTING'
                ? 'Booting'
                : 'Offline';

          return (
            <button
              key={node.id}
              type="button"
              onClick={() => {
                haptic(10);
                setSelectedNodeId(node.id);
                setActiveSheet('NODE_DETAIL');
              }}
              className="flex flex-col justify-center rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface-2)] px-2 py-1 text-left transition-transform active:scale-[0.97] active:bg-[var(--bg-interactive-pressed)]"
            >
              <div className="flex items-center gap-1.5">
                <span className={`h-2 w-2 shrink-0 rounded-full ${dotColor}`} />
                <span className="truncate text-[12px] font-bold text-[var(--text-primary)]">
                  {node.name}
                </span>
              </div>
              <span className="tabular-nums mt-0.5 truncate pl-3.5 text-[10px] font-medium text-[var(--text-tertiary)]">
                {metaText}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
