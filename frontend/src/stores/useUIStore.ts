import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import type { MemoCategory, MonitorSourceId } from '../types/api';

export type ActiveSheet =
  | 'NONE'
  | 'MEMO_COMPOSER'
  | 'MEMO_LIST'
  | 'AI_CALIBRATE'
  | 'NODE_DETAIL'
  | 'SCHEDULE_WEEK';
export type ConnectionState = 'CONNECTED' | 'DEGRADED' | 'OFFLINE';

export interface QueuedMemo {
  localId: string;
  content: string;
  category: MemoCategory;
  createdAt: string;
}

export interface ToastMessage {
  id: number;
  tone: 'info' | 'success' | 'warning' | 'error';
  text: string;
}

interface UIStoreState {
  connectionState: ConnectionState;
  lastSuccessfulSyncAt: number | null;
  consecutiveFailures: number;
  pendingMonitorTarget: MonitorSourceId | null;
  macroRunning: boolean;
  optimisticBootUntil: number | null;
  activeSheet: ActiveSheet;
  selectedAIProviderId: string | null;
  selectedNodeId: string | null;
  wakeLockSupported: boolean;
  wakeLockActive: boolean;
  toast: ToastMessage | null;
  memoOutbox: QueuedMemo[];

  markSyncSuccess: () => void;
  markSyncFailure: () => void;
  setPendingMonitorTarget: (target: MonitorSourceId | null) => void;
  setMacroRunning: (running: boolean) => void;
  setOptimisticBootUntil: (epochMs: number | null) => void;
  setActiveSheet: (sheet: ActiveSheet) => void;
  setSelectedAIProviderId: (providerId: string | null) => void;
  setSelectedNodeId: (nodeId: string | null) => void;
  setWakeLockState: (supported: boolean, active: boolean) => void;
  showToast: (tone: ToastMessage['tone'], text: string, durationMs?: number) => void;
  clearToast: () => void;
  enqueueOfflineMemo: (content: string, category: MemoCategory) => void;
  removeQueuedMemo: (localId: string) => void;
}

let toastTimer: number | undefined;

export const useUIStore = create<UIStoreState>()(
  persist(
    (set, get) => ({
      connectionState: 'CONNECTED',
      lastSuccessfulSyncAt: null,
      consecutiveFailures: 0,
      pendingMonitorTarget: null,
      macroRunning: false,
      optimisticBootUntil: null,
      activeSheet: 'NONE',
      selectedAIProviderId: null,
      selectedNodeId: null,
      wakeLockSupported: typeof navigator !== 'undefined' && 'wakeLock' in navigator,
      wakeLockActive: false,
      toast: null,
      memoOutbox: [],

      markSyncSuccess: () =>
        set({
          connectionState: 'CONNECTED',
          lastSuccessfulSyncAt: Date.now(),
          consecutiveFailures: 0,
        }),

      markSyncFailure: () => {
        const nextFails = get().consecutiveFailures + 1;
        set({
          consecutiveFailures: nextFails,
          connectionState: nextFails >= 2 ? 'DEGRADED' : get().connectionState,
        });
      },

      setPendingMonitorTarget: (target) => set({ pendingMonitorTarget: target }),
      setMacroRunning: (running) => set({ macroRunning: running }),
      setOptimisticBootUntil: (epochMs) => set({ optimisticBootUntil: epochMs }),
      setActiveSheet: (sheet) => set({ activeSheet: sheet }),
      setSelectedAIProviderId: (providerId) => set({ selectedAIProviderId: providerId }),
      setSelectedNodeId: (nodeId) => set({ selectedNodeId: nodeId }),
      setWakeLockState: (supported, active) =>
        set({ wakeLockSupported: supported, wakeLockActive: active }),

      showToast: (tone, text, durationMs) => {
        if (toastTimer) {
          window.clearTimeout(toastTimer);
        }
        const id = Date.now();
        set({ toast: { id, tone, text } });
        const ttl = durationMs ?? (tone === 'error' || tone === 'warning' ? 3800 : 2400);
        toastTimer = window.setTimeout(() => {
          if (get().toast?.id === id) {
            set({ toast: null });
          }
        }, ttl);
      },

      clearToast: () => set({ toast: null }),

      enqueueOfflineMemo: (content, category) =>
        set((state) => ({
          memoOutbox: [
            {
              localId: `local-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              content,
              category,
              createdAt: new Date().toISOString(),
            },
            ...state.memoOutbox,
          ],
        })),

      removeQueuedMemo: (localId) =>
        set((state) => ({
          memoOutbox: state.memoOutbox.filter((item) => item.localId !== localId),
        })),
    }),
    {
      name: 'sl-desk-ui-storage',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ memoOutbox: state.memoOutbox }),
    },
  ),
);
