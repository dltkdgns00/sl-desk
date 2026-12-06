import type { ReactNode } from 'react';
import { useUIStore } from '../../stores/useUIStore';

interface LandscapeShellProps {
  left: ReactNode;
  center: ReactNode;
  right: ReactNode;
}

export function LandscapeShell({ left, center, right }: LandscapeShellProps) {
  const toast = useUIStore((s) => s.toast);
  const clearToast = useUIStore((s) => s.clearToast);

  const toastToneClass =
    toast?.tone === 'error'
      ? 'border-[var(--status-offline)] text-[var(--text-primary)]'
      : toast?.tone === 'warning'
        ? 'border-[var(--status-booting)] text-[var(--text-primary)]'
        : toast?.tone === 'success'
          ? 'border-[var(--status-online)] text-[var(--text-primary)]'
          : 'border-[var(--accent-primary)] text-[var(--text-primary)]';

  const toastDotColor =
    toast?.tone === 'error'
      ? 'bg-[var(--status-offline)]'
      : toast?.tone === 'warning'
        ? 'bg-[var(--status-booting)]'
        : toast?.tone === 'success'
          ? 'bg-[var(--status-online)]'
          : 'bg-[var(--accent-primary)]';

  return (
    <main
      className="relative h-full w-full overflow-hidden bg-[var(--bg-canvas)]"
      style={{
        paddingTop: '6px',
        paddingBottom: 'max(6px, env(safe-area-inset-bottom))',
        paddingLeft: 'max(10px, env(safe-area-inset-left))',
        paddingRight: 'max(10px, env(safe-area-inset-right))',
      }}
    >
      {toast && (
        <button
          type="button"
          onClick={clearToast}
          className={`fixed top-2.5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full border bg-[var(--bg-surface-elevated)] px-3.5 py-1.5 text-[12px] font-medium shadow-lg ${toastToneClass}`}
        >
          <span className={`h-2 w-2 shrink-0 rounded-full ${toastDotColor}`} />
          <span className="max-w-[70vw] truncate">{toast.text}</span>
        </button>
      )}

      <div
        className="grid h-full w-full min-h-0 gap-2"
        style={{ gridTemplateColumns: '30fr 40fr 30fr' }}
      >
        <section className="flex min-h-0 flex-col gap-2">{left}</section>
        <section className="flex min-h-0 flex-col gap-2">{center}</section>
        <section className="flex min-h-0 flex-col gap-2">{right}</section>
      </div>
    </main>
  );
}
