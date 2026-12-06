import { useCallback } from 'react';

export function useHaptic() {
  return useCallback((ms = 12) => {
    if (typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function') {
      navigator.vibrate(ms);
    }
  }, []);
}
