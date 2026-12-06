import { useState } from 'react';
import { Lock } from 'lucide-react';
import { verifyDevicePin } from '../api/client';
import { useHaptic } from '../hooks/useHaptic';

interface PinGateProps {
  onAuthenticated: () => void;
}

export function PinGate({ onAuthenticated }: PinGateProps) {
  const haptic = useHaptic();
  const [pin, setPin] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pin.trim() || submitting) return;
    haptic(12);
    setSubmitting(true);
    setError(null);
    try {
      const res = await verifyDevicePin(pin.trim());
      if (res.authenticated) {
        onAuthenticated();
      }
    } catch {
      setError('PIN 번호가 일치하지 않습니다.');
      setPin('');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex h-dvh w-dvw items-center justify-center bg-[var(--bg-canvas)] p-4">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-[340px] rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-4"
      >
        <div className="mb-3 flex items-center gap-2">
          <Lock className="h-4 w-4 text-[var(--accent-primary)]" />
          <span className="text-[14px] font-bold text-[var(--text-primary)]">
            sl-desk 기기 인증
          </span>
        </div>

        <input
          type="password"
          inputMode="numeric"
          value={pin}
          onChange={(e) => setPin(e.target.value)}
          placeholder="PIN 번호 입력"
          autoFocus
          className="mb-2.5 h-[48px] w-full rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-2)] px-3.5 text-center text-[16px] tracking-widest text-[var(--text-primary)] focus:border-[var(--accent-primary)] focus:outline-none"
        />

        {error && (
          <div className="mb-2 text-center text-[12px] font-medium text-[var(--status-offline)]">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={!pin.trim() || submitting}
          className="tds-btn w-full rounded-[12px] bg-[var(--accent-primary)] text-[14px] font-bold text-white disabled:opacity-50"
        >
          {submitting ? '확인 중...' : '잠금 해제'}
        </button>
      </form>
    </div>
  );
}
