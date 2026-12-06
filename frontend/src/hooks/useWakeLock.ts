import { useEffect, useRef } from 'react';
import { useUIStore } from '../stores/useUIStore';

/**
 * Galaxy S22 거치 중 화면 꺼짐을 방지하고,
 * 사용자가 화면을 껐다가 다시 켤 때 Wake Lock을 자동 재획득합니다.
 */
export function useWakeLock(enabled: boolean) {
  const sentinelRef = useRef<WakeLockSentinel | null>(null);
  const setWakeLockState = useUIStore((s) => s.setWakeLockState);

  useEffect(() => {
    const supported = typeof navigator !== 'undefined' && 'wakeLock' in navigator;
    if (!supported || !enabled) {
      setWakeLockState(supported, false);
      return;
    }

    let cancelled = false;

    const acquire = async () => {
      if (cancelled || document.visibilityState !== 'visible') {
        return;
      }
      if (sentinelRef.current && !sentinelRef.current.released) {
        return;
      }
      try {
        const sentinel = await navigator.wakeLock.request('screen');
        if (cancelled) {
          await sentinel.release().catch(() => {});
          return;
        }
        sentinelRef.current = sentinel;
        setWakeLockState(true, true);
        sentinel.addEventListener('release', () => {
          sentinelRef.current = null;
          setWakeLockState(true, false);
        });
      } catch {
        setWakeLockState(true, false);
      }
    };

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        void acquire();
      }
    };

    void acquire();
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      cancelled = true;
      document.removeEventListener('visibilitychange', handleVisibility);
      if (sentinelRef.current && !sentinelRef.current.released) {
        void sentinelRef.current.release().catch(() => {});
      }
      sentinelRef.current = null;
    };
  }, [enabled, setWakeLockState]);
}
