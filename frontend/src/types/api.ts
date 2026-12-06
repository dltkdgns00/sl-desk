export type PowerState = 'ONLINE' | 'BOOTING' | 'OFFLINE';
export type MonitorSourceId = 'dp' | 'hdmi1' | 'hdmi2';
export type MemoCategory = 'memo' | 'todo' | 'expense';
export type AIStatus = 'NORMAL' | 'WARNING' | 'EXHAUSTED';

export interface MonitorInputOption {
  id: MonitorSourceId;
  label: string;
  sublabel: string;
  vcpValue: number;
}

export interface MonitorState {
  model: string;
  activeSource: MonitorSourceId;
  isAssumed: boolean;
  proxyHostOnline: boolean;
  availableInputs: MonitorInputOption[];
  updatedAt: string;
}

export interface WindowsPowerStatus {
  state: PowerState;
  wolSentAt: string | null;
  boostUntil: string | null;
}

export interface RoomLightState {
  configured: boolean;
  online: boolean;
  isOn: boolean;
  label: string;
  accessoryName: string | null;
  updatedAt: string;
}

export interface HostSystemMetrics {
  cpuTempC: number | null;
  loadAvg1m: number | null;
  memoryUsedPercent: number | null;
  memoryTotalGb: number | null;
  diskUsedPercent: number | null;
  diskTotalGb: number | null;
}

export interface NodeStatus {
  id: string;
  name: string;
  host: string;
  status: PowerState;
  latencyMs: number | null;
  cpuTempC: number | null;
  isSelf: boolean;
  systemMetrics: HostSystemMetrics | null;
  checkedAt: string;
}

export interface AIProviderUsage {
  providerId: string;
  displayName: string;
  usedPercent: number;
  remainingLabel: string | null;
  metricsLabel: string | null;
  resetAt: string | null;
  resetInSeconds: number | null;
  status: AIStatus;
  sourceType: 'telemetry' | 'manual' | 'auto_reset';
  updatedAt: string;
}

export interface MemoItem {
  id: string;
  content: string;
  category: MemoCategory;
  isPinned: boolean;
  createdAt: string;
}

export interface ScheduleEvent {
  id: string;
  title: string;
  startAt: string;
  endAt: string | null;
  isAllDay: boolean;
  calendarName: string | null;
  color: string | null;
}

export interface DashboardSnapshot {
  serverTime: string;
  pollRecommendedSec: number;
  monitor: MonitorState;
  roomLight: RoomLightState;
  windowsPower: WindowsPowerStatus;
  nodes: NodeStatus[];
  aiUsage: AIProviderUsage[];
  recentMemos: MemoItem[];
  totalMemoCount: number;
  todaySchedule: ScheduleEvent[];
}

export interface MacroResult {
  overallStatus: 'SUCCESS' | 'PARTIAL_SUCCESS';
  steps: {
    wol: string;
    monitor: string;
  };
  userHint: string | null;
  windowsState: PowerState;
  monitorState: MonitorState;
}

export interface AuthSessionStatus {
  pinRequired: boolean;
  authenticated: boolean;
}
