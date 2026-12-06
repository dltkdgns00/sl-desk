from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

PowerState = Literal["ONLINE", "BOOTING", "OFFLINE"]
MonitorSourceId = Literal["dp", "hdmi1", "hdmi2"]
MemoCategory = Literal["memo", "todo", "expense"]
AIStatus = Literal["NORMAL", "WARNING", "EXHAUSTED"]
AISourceType = Literal["telemetry", "manual", "auto_reset"]


class ErrorResponse(BaseModel):
    code: str
    message: str
    detail: dict[str, Any] | None = None
    timestamp: datetime


class MonitorInputOption(BaseModel):
    id: MonitorSourceId
    label: str
    sublabel: str
    vcpValue: int


class MonitorState(BaseModel):
    model: str
    activeSource: MonitorSourceId
    isAssumed: bool = True
    proxyHostOnline: bool = False
    availableInputs: list[MonitorInputOption]
    updatedAt: datetime


class MonitorSwitchRequest(BaseModel):
    targetSource: MonitorSourceId


class WindowsPowerStatus(BaseModel):
    state: PowerState
    wolSentAt: datetime | None = None
    boostUntil: datetime | None = None


class WolRequest(BaseModel):
    target: Literal["windows"] = "windows"


class WolResponse(BaseModel):
    state: PowerState
    boostPollSec: int
    boostDurationSec: int
    wolSentAt: datetime


class MacroDesktopRequest(BaseModel):
    monitorTarget: MonitorSourceId | None = None


class MacroStepsResult(BaseModel):
    wol: str
    monitor: str


class MacroResult(BaseModel):
    overallStatus: Literal["SUCCESS", "PARTIAL_SUCCESS"]
    steps: MacroStepsResult
    userHint: str | None = None
    windowsState: PowerState
    monitorState: MonitorState


class RoomLightState(BaseModel):
    configured: bool = False
    online: bool = False
    isOn: bool = False
    label: str = "방 불"
    accessoryName: str | None = None
    updatedAt: datetime


class RoomLightToggleRequest(BaseModel):
    on: bool | None = None


class HostSystemMetrics(BaseModel):
    cpuTempC: float | None = None
    loadAvg1m: float | None = None
    memoryUsedPercent: float | None = None
    memoryTotalGb: float | None = None
    diskUsedPercent: float | None = None
    diskTotalGb: float | None = None


class NodeStatus(BaseModel):
    id: str
    name: str
    host: str
    status: PowerState
    latencyMs: float | None = None
    cpuTempC: float | None = None
    isSelf: bool = False
    systemMetrics: HostSystemMetrics | None = None
    checkedAt: datetime


class AIProviderUsage(BaseModel):
    providerId: str
    displayName: str
    usedPercent: float = Field(ge=0, le=100)
    remainingLabel: str | None = None
    metricsLabel: str | None = None
    resetAt: datetime | None = None
    resetInSeconds: int | None = None
    status: AIStatus
    sourceType: AISourceType
    updatedAt: datetime


class AIUsageUpdateRequest(BaseModel):
    providerId: str
    usedPercent: float = Field(ge=0, le=100)
    resetInMinutes: int | None = Field(default=None, ge=1, le=10080)
    remainingLabel: str | None = Field(default=None, max_length=60)


class AITelemetryRequest(BaseModel):
    providerId: str
    usedPercent: float | None = Field(default=None, ge=0, le=100)
    remainingFraction: float | None = Field(default=None, ge=0.0, le=1.0)
    tokensRemaining: int | None = Field(default=None, ge=0)
    tokensLimit: int | None = Field(default=None, ge=1)
    weightedTokens: int | None = Field(default=None, ge=0)
    outputTokens: int | None = Field(default=None, ge=0)
    turns: int | None = Field(default=None, ge=0)
    metricsLabel: str | None = Field(default=None, max_length=60)
    resetAt: datetime | None = None
    resetInMinutes: int | None = Field(default=None, ge=1, le=10080)


class MemoItem(BaseModel):
    id: str
    content: str = Field(min_length=1, max_length=500)
    category: MemoCategory = "memo"
    isPinned: bool = False
    createdAt: datetime


class MemoCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    category: MemoCategory = "memo"


class MemoPatchRequest(BaseModel):
    isPinned: bool | None = None
    content: str | None = Field(default=None, min_length=1, max_length=500)
    category: MemoCategory | None = None


class ScheduleEvent(BaseModel):
    id: str
    title: str
    startAt: datetime
    endAt: datetime | None = None
    isAllDay: bool = False
    calendarName: str | None = None
    color: str | None = None


class DashboardSnapshot(BaseModel):
    serverTime: datetime
    pollRecommendedSec: int
    monitor: MonitorState
    roomLight: RoomLightState
    windowsPower: WindowsPowerStatus
    nodes: list[NodeStatus]
    aiUsage: list[AIProviderUsage]
    recentMemos: list[MemoItem]
    totalMemoCount: int
    todaySchedule: list[ScheduleEvent]


class AuthSessionStatus(BaseModel):
    pinRequired: bool
    authenticated: bool


class PinVerifyRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=32)
