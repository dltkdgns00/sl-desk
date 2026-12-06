import { useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiHttpError, createMemo, fetchDashboardSnapshot } from '../api/client';
import { useUIStore } from '../stores/useUIStore';
import type { DashboardSnapshot } from '../types/api';

export const DASHBOARD_QUERY_KEY = ['dashboard', 'snapshot'] as const;

export function useDashboardQuery(enabled: boolean) {
  const queryClient = useQueryClient();
  const markSyncSuccess = useUIStore((s) => s.markSyncSuccess);
  const markSyncFailure = useUIStore((s) => s.markSyncFailure);
  const setOptimisticBootUntil = useUIStore((s) => s.setOptimisticBootUntil);
  const memoOutbox = useUIStore((s) => s.memoOutbox);
  const removeQueuedMemo = useUIStore((s) => s.removeQueuedMemo);

  const query = useQuery<DashboardSnapshot, ApiHttpError>({
    queryKey: DASHBOARD_QUERY_KEY,
    enabled,
    queryFn: async () => {
      try {
        const snap = await fetchDashboardSnapshot();
        markSyncSuccess();
        if (snap.windowsPower.state === 'ONLINE') {
          setOptimisticBootUntil(null);
        }
        return snap;
      } catch (err) {
        markSyncFailure();
        throw err;
      }
    },
    refetchInterval: (q) => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return false;
      }
      const recommended = q.state.data?.pollRecommendedSec ?? 30;
      const optBoot = useUIStore.getState().optimisticBootUntil;
      if (optBoot && Date.now() < optBoot) {
        return 3000;
      }
      return recommended * 1000;
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    retry: (failCount, error) => {
      if (error?.status === 401 || error?.status === 403) {
        return false;
      }
      return failCount < 1;
    },
  });

  // 네트워크 복구 또는 화면 재점등 시 즉시 리페치
  useEffect(() => {
    if (!enabled) return;

    const handleWakeOrOnline = () => {
      if (document.visibilityState === 'visible') {
        void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
      }
    };

    document.addEventListener('visibilitychange', handleWakeOrOnline);
    window.addEventListener('online', handleWakeOrOnline);
    return () => {
      document.removeEventListener('visibilitychange', handleWakeOrOnline);
      window.removeEventListener('online', handleWakeOrOnline);
    };
  }, [enabled, queryClient]);

  // 오프라인 메모 Outbox 자동 동기화
  useEffect(() => {
    if (!enabled || query.status !== 'success' || memoOutbox.length === 0) {
      return;
    }

    let cancelled = false;
    const flush = async () => {
      for (const item of [...memoOutbox].reverse()) {
        if (cancelled) break;
        try {
          await createMemo(item.content, item.category);
          removeQueuedMemo(item.localId);
        } catch {
          break;
        }
      }
      if (!cancelled) {
        void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
      }
    };

    void flush();
    return () => {
      cancelled = true;
    };
  }, [enabled, query.status, memoOutbox, removeQueuedMemo, queryClient]);

  return query;
}
