import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Mic, Pin, Trash2 } from 'lucide-react';
import { deleteMemo } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { MemoCategory, MemoItem } from '../../types/api';

interface QuickMemoCardProps {
  memos?: MemoItem[];
  totalCount?: number;
}

const CATEGORY_LABEL: Record<MemoCategory, string> = {
  memo: '메모',
  todo: '할일',
  expense: '지출',
};

export function QuickMemoCard({ memos = [], totalCount = 0 }: QuickMemoCardProps) {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const memoOutbox = useUIStore((s) => s.memoOutbox);
  const showToast = useUIStore((s) => s.showToast);

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteMemo(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: () => {
      showToast('error', '메모 삭제에 실패했습니다.');
    },
  });

  return (
    <div className="flex flex-1 min-h-0 flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="mb-1.5 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="text-[12px] font-semibold text-[var(--text-secondary)]">빠른 메모</span>
          {memoOutbox.length > 0 && (
            <span className="rounded-[6px] bg-[#2B2008] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--status-booting)]">
              전송대기 {memoOutbox.length}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => {
            haptic(10);
            setActiveSheet('MEMO_LIST');
          }}
          className="rounded-[8px] px-2 py-1 text-[11px] font-semibold text-[var(--accent-primary)] active:bg-[var(--bg-surface-2)]"
        >
          전체 {totalCount + memoOutbox.length}
        </button>
      </div>

      <button
        type="button"
        onClick={() => {
          haptic(12);
          setActiveSheet('MEMO_COMPOSER');
        }}
        className="tds-btn mb-1.5 flex h-[42px] !min-h-[42px] w-full shrink-0 items-center gap-2 rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-2)] px-2.5 text-left text-[12px] font-medium text-[var(--text-secondary)] active:bg-[var(--bg-interactive-pressed)]"
      >
        <Mic className="h-4 w-4 shrink-0 text-[var(--accent-primary)]" />
        <span className="truncate">탭하여 음성 · 텍스트 빠른 메모 남기기</span>
      </button>

      <div className="flex flex-1 min-h-0 flex-col justify-start gap-1.5 overflow-hidden">
        {memoOutbox.slice(0, 1).map((queued) => (
          <div
            key={queued.localId}
            className="flex items-center justify-between gap-2 rounded-[10px] border border-[#4D380E] bg-[#1B1609] px-2.5 py-1.5"
          >
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="shrink-0 rounded bg-[#2B2008] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--status-booting)]">
                대기
              </span>
              <span className="truncate text-[12px] text-[var(--text-primary)]">{queued.content}</span>
            </div>
          </div>
        ))}

        {memos.length === 0 && memoOutbox.length === 0 ? (
          <div className="flex flex-1 items-center justify-center text-[12px] text-[var(--text-tertiary)]">
            기록된 메모가 없습니다
          </div>
        ) : (
          memos.slice(0, 3).map((memo) => (
            <div
              key={memo.id}
              className="flex items-center justify-between gap-2 rounded-[10px] bg-[var(--bg-surface-2)] px-2.5 py-1.5"
            >
              <div className="flex min-w-0 items-center gap-1.5">
                {memo.isPinned && <Pin className="h-3 w-3 shrink-0 text-[var(--accent-primary)]" />}
                <span className="shrink-0 rounded bg-[var(--bg-surface-elevated)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--text-secondary)]">
                  {CATEGORY_LABEL[memo.category]}
                </span>
                <span className="truncate text-[12px] font-medium text-[var(--text-primary)]">
                  {memo.content}
                </span>
              </div>
              <button
                type="button"
                aria-label="메모 삭제"
                onClick={() => {
                  haptic(10);
                  deleteMutation.mutate(memo.id);
                }}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] text-[var(--text-tertiary)] active:bg-[var(--bg-interactive-pressed)] active:text-[var(--status-offline)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
