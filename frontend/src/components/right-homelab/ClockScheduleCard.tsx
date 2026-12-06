import { useEffect, useState } from 'react';
import { Calendar, ChevronRight } from 'lucide-react';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { ScheduleEvent } from '../../types/api';

interface ClockScheduleCardProps {
  schedule?: ScheduleEvent[];
}

function formatKoreanDate(d: Date): string {
  const days = ['일', '월', '화', '수', '목', '금', '토'];
  const m = d.getMonth() + 1;
  const date = d.getDate();
  const day = days[d.getDay()];
  return `${m}월 ${date}일 (${day})`;
}

function formatClock(d: Date): string {
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

function getDayDiffFromToday(iso: string, now: Date): number {
  const dt = new Date(iso);
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startEvent = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate()).getTime();
  return Math.round((startEvent - startToday) / 86_400_000);
}

function formatEventBadge(evt: ScheduleEvent, now: Date): { label: string; isToday: boolean } {
  const diff = getDayDiffFromToday(evt.startAt, now);
  if (diff <= 0) {
    if (evt.isAllDay) return { label: '종일', isToday: true };
    const dt = new Date(evt.startAt);
    return {
      label: `${String(dt.getHours()).padStart(2, '0')}:${String(dt.getMinutes()).padStart(2, '0')}`,
      isToday: true,
    };
  }
  if (diff === 1) {
    return { label: '내일', isToday: false };
  }
  const dt = new Date(evt.startAt);
  return {
    label: `${dt.getMonth() + 1}/${dt.getDate()}`,
    isToday: false,
  };
}

export function ClockScheduleCard({ schedule = [] }: ClockScheduleCardProps) {
  const haptic = useHaptic();
  const [now, setNow] = useState(() => new Date());
  const wakeLockActive = useUIStore((s) => s.wakeLockActive);
  const connectionState = useUIStore((s) => s.connectionState);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);

  // 분(minute) 변경 정각에만 정확히 1회 업데이트하여 리렌더링 최소화
  useEffect(() => {
    let intervalId: number | undefined;
    const alignTimer = window.setTimeout(
      () => {
        setNow(new Date());
        intervalId = window.setInterval(() => setNow(new Date()), 60_000);
      },
      Math.max(500, (60 - new Date().getSeconds()) * 1000),
    );

    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        setNow(new Date());
      }
    };
    document.addEventListener('visibilitychange', onVisible);

    return () => {
      window.clearTimeout(alignTimer);
      if (intervalId) window.clearInterval(intervalId);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, []);

  return (
    <div className="flex flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2">
      <div className="mb-1 flex items-center justify-between text-[10px] font-semibold">
        <span className="flex items-center gap-1 text-[var(--text-tertiary)]">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              wakeLockActive ? 'bg-[var(--status-online)]' : 'bg-[var(--status-inactive)]'
            }`}
          />
          {wakeLockActive ? '화면 유지' : '절전 허용'}
        </span>
        <span
          className={
            connectionState === 'CONNECTED'
              ? 'text-[var(--text-tertiary)]'
              : 'text-[var(--status-booting)]'
          }
        >
          {connectionState === 'CONNECTED' ? '연결됨' : '재연결 중'}
        </span>
      </div>

      <div className="flex items-baseline justify-between border-b border-[var(--border-subtle)] pb-1.5">
        <span className="tabular-nums text-[30px] font-bold leading-none tracking-tight text-[var(--text-primary)]">
          {formatClock(now)}
        </span>
        <span className="text-[12px] font-semibold text-[var(--text-secondary)]">
          {formatKoreanDate(now)}
        </span>
      </div>

      <button
        type="button"
        onClick={() => {
          haptic(10);
          setActiveSheet('SCHEDULE_WEEK');
        }}
        className="mt-1.5 flex flex-col gap-0.5 rounded-[10px] p-1 -m-1 text-left transition-colors active:bg-[var(--bg-interactive-pressed)]"
      >
        <div className="flex items-center justify-between text-[11px] font-semibold text-[var(--text-tertiary)]">
          <span className="flex items-center gap-1">
            <Calendar className="h-3 w-3" />
            <span>
              {schedule.some((evt) => getDayDiffFromToday(evt.startAt, now) <= 0)
                ? '오늘 일정'
                : '다가오는 일정'}
            </span>
          </span>
          <ChevronRight className="h-3 w-3 text-[var(--text-tertiary)]" />
        </div>

        {schedule.length === 0 ? (
          <div className="truncate py-0.5 text-[12px] text-[var(--text-tertiary)]">
            7일 내 예정된 일정이 없습니다
          </div>
        ) : (
          schedule.slice(0, 2).map((evt) => {
            const badge = formatEventBadge(evt, now);
            return (
              <div key={evt.id} className="flex items-center gap-1.5 text-[12px]">
                <span
                  className="h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{ backgroundColor: evt.color ?? 'var(--accent-primary)' }}
                />
                <span
                  className={`tabular-nums shrink-0 font-semibold ${
                    badge.isToday
                      ? 'text-[var(--accent-primary)]'
                      : 'text-[var(--text-secondary)]'
                  }`}
                >
                  {badge.label}
                </span>
                <span className="truncate font-medium text-[var(--text-primary)]">{evt.title}</span>
              </div>
            );
          })
        )}
      </button>
    </div>
  );
}
