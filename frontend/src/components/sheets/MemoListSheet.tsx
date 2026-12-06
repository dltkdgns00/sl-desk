import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pin, Trash2, X } from 'lucide-react';
import { deleteMemo, listAllMemos, patchMemoPin } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { MemoCategory } from '../../types/api';

const CATEGORY_LABEL: Record<MemoCategory, string> = {
  memo: '메모',
  todo: '할일',
  expense: '지출',
};

export function MemoListSheet() {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const activeSheet = useUIStore((s) => s.activeSheet);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);

  const isOpen = activeSheet === 'MEMO_LIST';

  const { data: memos = [], isLoading } = useQuery({
    queryKey: ['memos', 'all'],
    queryFn: listAllMemos,
    enabled: isOpen,
  });

  const pinMutation = useMutation({
    mutationFn: ({ id, isPinned }: { id: string; isPinned: boolean }) => patchMemoPin(id, isPinned),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['memos', 'all'] });
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteMemo(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['memos', 'all'] });
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
  });

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 p-3"
      onClick={() => setActiveSheet('NONE')}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88dvh] w-full max-w-[560px] flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] p-3 shadow-2xl"
      >
        <div className="mb-2.5 flex items-center justify-between">
          <span className="text-[14px] font-bold text-[var(--text-primary)]">
            전체 빠른 메모 ({memos.length})
          </span>
          <button
            type="button"
            aria-label="닫기"
            onClick={() => setActiveSheet('NONE')}
            className="flex h-9 w-9 items-center justify-center rounded-[10px] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="sheet-scroll flex flex-1 flex-col gap-1.5 pr-1">
          {isLoading ? (
            <div className="py-8 text-center text-[13px] text-[var(--text-tertiary)]">
              불러오는 중...
            </div>
          ) : memos.length === 0 ? (
            <div className="py-8 text-center text-[13px] text-[var(--text-tertiary)]">
              저장된 메모가 없습니다.
            </div>
          ) : (
            memos.map((memo) => (
              <div
                key={memo.id}
                className="flex items-center justify-between gap-2 rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] px-3 py-2"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="rounded bg-[var(--bg-surface-2)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--text-secondary)]">
                      {CATEGORY_LABEL[memo.category]}
                    </span>
                    <span className="truncate text-[13px] font-medium text-[var(--text-primary)]">
                      {memo.content}
                    </span>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    aria-label="상단 고정"
                    onClick={() => {
                      haptic(10);
                      pinMutation.mutate({ id: memo.id, isPinned: !memo.isPinned });
                    }}
                    className={`flex h-9 w-9 items-center justify-center rounded-[10px] ${
                      memo.isPinned
                        ? 'bg-[var(--accent-primary-soft)] text-[var(--accent-primary)]'
                        : 'bg-[var(--bg-surface-2)] text-[var(--text-tertiary)]'
                    }`}
                  >
                    <Pin className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    aria-label="삭제"
                    onClick={() => {
                      haptic(10);
                      deleteMutation.mutate(memo.id);
                    }}
                    className="flex h-9 w-9 items-center justify-center rounded-[10px] bg-[var(--bg-surface-2)] text-[var(--text-tertiary)] active:text-[var(--status-offline)]"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
