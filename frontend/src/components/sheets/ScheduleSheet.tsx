import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Calendar, RefreshCw, X } from 'lucide-react';
import { fetchUpcomingSchedule, refreshScheduleNow } from '../../api/client';
import { DASHBOARD_QUERY_KEY } from '../../hooks/useDashboardQuery';
import { useHaptic } from '../../hooks/useHaptic';
import { useUIStore } from '../../stores/useUIStore';
import type { ScheduleEvent } from '../../types/api';

function formatDayHeader(dateKey: string): string {
  const [y, m, d] = dateKey.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  const today = new Date();
  const todayKey = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  const days = ['일', '월', '화', '수', '목', '금', '토'];
  const prefix = dateKey === todayKey ? '오늘 · ' : '';
  return `${prefix}${m}월 ${d}일 (${days[dt.getDay()]})`;
}

function toLocalDateKey(iso: string): string {
  const dt = new Date(iso);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

function formatTimeRange(evt: ScheduleEvent): string {
  if (evt.isAllDay) return '종일';
  const s = new Date(evt.startAt);
  const startStr = `${String(s.getHours()).padStart(2, '0')}:${String(s.getMinutes()).padStart(2, '0')}`;
  if (!evt.endAt) return startStr;
  const e = new Date(evt.endAt);
  const endStr = `${String(e.getHours()).padStart(2, '0')}:${String(e.getMinutes()).padStart(2, '0')}`;
  return `${startStr}~${endStr}`;
}

export function ScheduleSheet() {
  const queryClient = useQueryClient();
  const haptic = useHaptic();
  const activeSheet = useUIStore((s) => s.activeSheet);
  const setActiveSheet = useUIStore((s) => s.setActiveSheet);
  const showToast = useUIStore((s) => s.showToast);

  const isOpen = activeSheet === 'SCHEDULE_WEEK';

  const { data: events = [], isLoading } = useQuery({
    queryKey: ['schedule', 'upcoming'],
    queryFn: fetchUpcomingSchedule,
    enabled: isOpen,
  });

  const refreshMutation = useMutation({
    mutationFn: refreshScheduleNow,
    onSuccess: (updated) => {
      queryClient.setQueryData(['schedule', 'upcoming'], updated);
      void queryClient.invalidateQueries({ queryKey: DASHBOARD_QUERY_KEY });
      showToast('success', '캘린더 일정을 새로고침했습니다.');
    },
    onError: () => {
      showToast('error', '캘린더 동기화에 실패했습니다.');
    },
  });

  if (!isOpen) return null;

  const grouped = new Map<string, ScheduleEvent[]>();
  for (const evt of events) {
    const key = toLocalDateKey(evt.startAt);
    const list = grouped.get(key) ?? [];
    list.push(evt);
    grouped.set(key, list);
  }
  const dayKeys = Array.from(grouped.keys()).sort();

  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 p-3"
      onClick={() => setActiveSheet('NONE')}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88dvh] w-full max-w-[560px] flex-col rounded-[16px] border border-[var(--border-subtle)] bg-[var(--bg-surface-elevated)] p-3 shadow-2xl"
      >
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-[var(--accent-primary)]" />
            <span className="text-[14px] font-bold text-[var(--text-primary)]">
              향후 7일 일정
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={refreshMutation.isPending}
              onClick={() => {
                haptic(10);
                refreshMutation.mutate();
              }}
              className="flex h-8 items-center gap-1 rounded-[9px] bg-[var(--bg-surface-2)] px-2.5 text-[11px] font-semibold text-[var(--text-secondary)] active:bg-[var(--bg-interactive-pressed)]"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshMutation.isPending ? 'animate-spin' : ''}`}
              />
              <span>새로고침</span>
            </button>
            <button
              type="button"
              aria-label="닫기"
              onClick={() => setActiveSheet('NONE')}
              className="flex h-8 w-8 items-center justify-center rounded-[9px] bg-[var(--bg-surface-2)] text-[var(--text-secondary)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="sheet-scroll flex flex-1 flex-col gap-2 pr-1">
          {isLoading ? (
            <div className="py-8 text-center text-[13px] text-[var(--text-tertiary)]">
              일정을 불러오는 중...
            </div>
          ) : dayKeys.length === 0 ? (
            <div className="rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-4 text-center">
              <div className="text-[13px] font-semibold text-[var(--text-secondary)]">
                표시할 일정이 없습니다
              </div>
              <div className="mt-1 text-[11px] leading-relaxed text-[var(--text-tertiary)]">
                config.yaml의 calendar.caldav에 Apple ID와 앱 전용 암호를 등록하면 모든 iCloud
                캘린더와 색상이 자동으로 동기화됩니다.
              </div>
            </div>
          ) : (
            dayKeys.map((key) => (
              <div
                key={key}
                className="rounded-[12px] border border-[var(--border-subtle)] bg-[var(--bg-surface-1)] p-2.5"
              >
                <div className="mb-1.5 text-[11px] font-bold text-[var(--accent-primary)]">
                  {formatDayHeader(key)}
                </div>
                <div className="flex flex-col gap-1">
                  {grouped.get(key)?.map((evt) => (
                    <div key={evt.id} className="flex items-center justify-between gap-2 text-[12px]">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: evt.color ?? 'var(--accent-primary)' }}
                        />
                        <span className="tabular-nums shrink-0 font-semibold text-[var(--text-secondary)]">
                          {formatTimeRange(evt)}
                        </span>
                        <span className="truncate font-medium text-[var(--text-primary)]">
                          {evt.title}
                        </span>
                      </div>
                      {evt.calendarName && (
                        <span className="shrink-0 rounded bg-[var(--bg-surface-2)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-tertiary)]">
                          {evt.calendarName}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
