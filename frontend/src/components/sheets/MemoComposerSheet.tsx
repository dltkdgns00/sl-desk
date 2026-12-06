import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Send, X } from 'lucide-react';
import { createMemo } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { MemoCategory } from '../../types/api';

const CATEGORIES: { id: MemoCategory; label: string }[] = [
  { id: 'memo', label: '메모' },
  { id: 'todo', label: '할일' },
  { id: 'expense', label: '지출' },
];

export function MemoComposerSheet() {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const activeSheet = useUIStore((s) => s.activeSheet);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const enqueueOfflineMemo = useUIStore((s) => s.enqueueOfflineMemo);
  const showToast = useUIStore((s) => s.showToast);

  const [category, setCategory] = useState<MemoCategory>('memo');
  const [content, setContent] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (activeSheet === 'MEMO_COMPOSER') {
      const t = window.setTimeout(() => {
        inputRef.current?.focus();
      }, 40);
      return () => window.clearTimeout(t);
    }
  }, [activeSheet]);

  const mutation = useMutation({
    mutationFn: () => createMemo(content.trim(), category),
    onSuccess: () => {
      setContent('');
      setActiveSheet('NONE');
      showToast('success', '메모를 저장했습니다.');
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
    },
    onError: () => {
      // 네트워크 단절 시에도 유실 방지용 오프라인 큐 저장
      enqueueOfflineMemo(content.trim(), category);
      setContent('');
      setActiveSheet('NONE');
      showToast('warning', '오프라인 상태여서 임시 저장했습니다. 연결 시 자동 전송됩니다.');
    },
  });

  if (activeSheet !== 'MEMO_COMPOSER') return null;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!content.trim() || mutation.isPending) return;
    haptic(12);
    mutation.mutate();
  };

  return (
    <div
      className="fixed inset-0 z-40 flex items-start justify-center bg-black/75 pt-3 px-4"
      onClick={() => setActiveSheet('NONE')}
    >
      <form
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[540px] rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] p-3 shadow-2xl"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex gap-1.5">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                type="button"
                onClick={() => {
                  haptic(8);
                  setCategory(cat.id);
                  inputRef.current?.focus();
                }}
                className={`h-9 rounded-[10px] px-3 text-[12px] font-semibold ${
                  category === cat.id
                    ? 'bg-[var(--accent-primary)] text-white'
                    : 'bg-[var(--bg-surface-2)] text-[var(--text-secondary)]'
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            aria-label="닫기"
            onClick={() => setActiveSheet('NONE')}
            className="flex h-9 w-9 items-center justify-center rounded-[10px] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="키보드 마이크를 탭해 말하거나 입력하세요..."
            maxLength={500}
            enterKeyHint="done"
            autoFocus
            className="h-[48px] flex-1 rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] px-3.5 text-[14px] text-[var(--text-primary)] placeholder:text-[var(--text-tertiary)] focus:border-[var(--accent-primary)] focus:outline-none"
          />
          <button
            type="submit"
            disabled={!content.trim() || mutation.isPending}
            className="tds-btn flex h-[48px] items-center gap-1.5 rounded-[12px] bg-[var(--accent-primary)] px-4 text-[13px] font-bold text-white disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
            <span>저장</span>
          </button>
        </div>
      </form>
    </div>
  );
}
