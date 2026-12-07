import type {
  AIProviderUsage,
  AuthSessionStatus,
  DashboardSnapshot,
  MacroResult,
  MemoCategory,
  MemoItem,
  MonitorSourceId,
  MonitorState,
  NodeStatus,
  RoomLightState,
  ScheduleEvent,
  WindowsPowerStatus,
} from '../types/api';

export class ApiHttpError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

let lastEtag: string | null = null;
let lastSnapshot: DashboardSnapshot | null = null;

async function requestJson<T>(
  input: string,
  init: RequestInit = {},
  timeoutMs = 3000,
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(input, {
      ...init,
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(init.headers ?? {}),
      },
      signal: controller.signal,
    });

    if (res.status === 204) {
      return undefined as T;
    }

    const body = await res.json().catch(() => null);
    if (!res.ok) {
      const code = body?.code ?? `HTTP_${res.status}`;
      const message =
        body?.message ?? body?.detail ?? `요청 처리 중 오류가 발생했습니다. (${res.status})`;
      throw new ApiHttpError(res.status, code, message);
    }

    return body as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiHttpError(504, 'CLIENT_TIMEOUT', '서버 응답 시간이 초과되었습니다.');
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function fetchDashboardSnapshot(): Promise<DashboardSnapshot> {
  const headers: Record<string, string> = {};
  if (lastEtag && lastSnapshot) {
    headers['If-None-Match'] = lastEtag;
  }

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 3500);

  try {
    const res = await fetch('/api/status', {
      method: 'GET',
      credentials: 'include',
      headers,
      signal: controller.signal,
    });

    if (res.status === 304 && lastSnapshot) {
      return lastSnapshot;
    }

    const data = await res.json().catch(() => null);
    if (!res.ok) {
      throw new ApiHttpError(
        res.status,
        data?.code ?? `HTTP_${res.status}`,
        data?.message ?? '대시보드 상태를 불러오지 못했습니다.',
      );
    }

    const etag = res.headers.get('ETag');
    if (etag) {
      lastEtag = etag;
    }
    lastSnapshot = data as DashboardSnapshot;
    return lastSnapshot;
  } finally {
    window.clearTimeout(timer);
  }
}

export function switchMonitorSource(targetSource: MonitorSourceId): Promise<MonitorState> {
  return requestJson<MonitorState>(
    '/api/monitor/source',
    {
      method: 'POST',
      body: JSON.stringify({ targetSource }),
    },
    2200,
  );
}

export function sendWolPacket(): Promise<{ state: string; boostPollSec: number; wolSentAt: string }> {
  return requestJson('/api/power/wol', {
    method: 'POST',
    body: JSON.stringify({ target: 'windows' }),
  });
}

export function shutdownWindowsPc(): Promise<WindowsPowerStatus> {
  return requestJson<WindowsPowerStatus>(
    '/api/power/shutdown',
    {
      method: 'POST',
    },
    5000,
  );
}

export function runDesktopModeMacro(monitorTarget?: MonitorSourceId): Promise<MacroResult> {
  return requestJson<MacroResult>(
    '/api/macro/desktop-mode',
    {
      method: 'POST',
      body: JSON.stringify(monitorTarget ? { monitorTarget } : {}),
    },
    2500,
  );
}

export function updateAIUsageManual(payload: {
  providerId: string;
  usedPercent: number;
  resetInMinutes?: number | null;
}): Promise<AIProviderUsage> {
  return requestJson<AIProviderUsage>('/api/ai/usage', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function listAllMemos(): Promise<MemoItem[]> {
  return requestJson<MemoItem[]>('/api/memos?limit=100');
}

export function createMemo(content: string, category: MemoCategory): Promise<MemoItem> {
  return requestJson<MemoItem>('/api/memos', {
    method: 'POST',
    body: JSON.stringify({ content, category }),
  });
}

export function patchMemoPin(memoId: string, isPinned: boolean): Promise<MemoItem> {
  return requestJson<MemoItem>(`/api/memos/${memoId}`, {
    method: 'PATCH',
    body: JSON.stringify({ isPinned }),
  });
}

export function deleteMemo(memoId: string): Promise<void> {
  return requestJson<void>(`/api/memos/${memoId}`, {
    method: 'DELETE',
  });
}

export function fetchSessionStatus(): Promise<AuthSessionStatus> {
  return requestJson<AuthSessionStatus>('/api/auth/session');
}

export function verifyDevicePin(pin: string): Promise<AuthSessionStatus> {
  return requestJson<AuthSessionStatus>('/api/auth/verify-pin', {
    method: 'POST',
    body: JSON.stringify({ pin }),
  });
}

export function toggleRoomLight(on?: boolean): Promise<RoomLightState> {
  return requestJson<RoomLightState>(
    '/api/homebridge/light',
    {
      method: 'POST',
      body: JSON.stringify(on === undefined ? {} : { on }),
    },
    2200,
  );
}

export function refreshNodesNow(): Promise<NodeStatus[]> {
  return requestJson<NodeStatus[]>(
    '/api/nodes/refresh',
    {
      method: 'POST',
    },
    3000,
  );
}

export function fetchUpcomingSchedule(): Promise<ScheduleEvent[]> {
  return requestJson<ScheduleEvent[]>('/api/schedule/upcoming');
}

export function refreshScheduleNow(): Promise<ScheduleEvent[]> {
  return requestJson<ScheduleEvent[]>(
    '/api/schedule/refresh',
    {
      method: 'POST',
    },
    5000,
  );
}
