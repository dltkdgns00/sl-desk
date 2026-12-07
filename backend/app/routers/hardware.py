from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..adapters.betterdisplay import MonitorError
from ..adapters.homebridge import HomebridgeError
from ..adapters.wol_power import WindowsPowerError
from ..db import utc_now
from ..schemas import (
    MacroDesktopRequest,
    MacroResult,
    MacroStepsResult,
    MonitorState,
    MonitorSwitchRequest,
    RoomLightState,
    RoomLightToggleRequest,
    WindowsPowerStatus,
    WolRequest,
    WolResponse,
)

router = APIRouter(prefix="/api", tags=["hardware"])


@router.post("/monitor/source", response_model=MonitorState)
async def switch_monitor_source(body: MonitorSwitchRequest, request: Request):
    ctx = request.app.state.ctx
    try:
        return await ctx.monitor.switch_source(
            body.targetSource,
            transport=ctx.monitor_transport,
        )
    except MonitorError as err:
        return JSONResponse(
            status_code=err.status_code,
            content={
                "code": err.code,
                "message": err.message,
                "detail": None,
                "timestamp": utc_now().isoformat(),
            },
        )


@router.post("/power/wol", response_model=WolResponse, status_code=202)
async def send_wol_packet(request: Request, body: WolRequest | None = None):
    _ = body
    ctx = request.app.state.ctx
    win_status = await ctx.windows_mgr.trigger_wol(transport=ctx.wol_transport)
    ctx.scheduler.trigger_boost()
    return WolResponse(
        state=win_status.state,
        boostPollSec=ctx.cfg.windows.boost_poll_sec,
        boostDurationSec=ctx.cfg.windows.boost_duration_sec,
        wolSentAt=win_status.wolSentAt or utc_now(),
    )


@router.post("/power/shutdown", response_model=WindowsPowerStatus)
async def shutdown_windows_pc(request: Request):
    ctx = request.app.state.ctx
    try:
        return await ctx.windows_mgr.trigger_shutdown(transport=ctx.wol_transport)
    except WindowsPowerError as err:
        return JSONResponse(
            status_code=err.status_code,
            content={
                "code": err.code,
                "message": err.message,
                "detail": None,
                "timestamp": utc_now().isoformat(),
            },
        )


@router.post("/macro/desktop-mode", response_model=MacroResult)
async def run_desktop_mode_macro(
    request: Request,
    response: Response,
    body: MacroDesktopRequest | None = None,
):
    ctx = request.app.state.ctx
    target_input = (
        body.monitorTarget
        if body and body.monitorTarget
        else ctx.cfg.monitor.macro_windows_input
    )

    wol_task = ctx.windows_mgr.trigger_wol(transport=ctx.wol_transport)
    mon_task = ctx.monitor.switch_source(
        target_input,
        transport=ctx.monitor_transport,
    )

    win_status, mon_result = await asyncio.gather(
        wol_task,
        mon_task,
        return_exceptions=True,
    )
    ctx.scheduler.trigger_boost()

    if isinstance(win_status, Exception):
        win_state = ctx.windows_mgr.get_status().state
    else:
        win_state = win_status.state

    if isinstance(mon_result, MonitorError):
        response.status_code = 207
        monitor_step = (
            "DEBOUNCE_SKIPPED"
            if mon_result.status_code == 429
            else "SKIPPED_HOST_ASLEEP"
        )
        return MacroResult(
            overallStatus="PARTIAL_SUCCESS",
            steps=MacroStepsResult(wol="SENT", monitor=monitor_step),
            userHint=(
                "Windows 부팅 신호는 전송했습니다. MacBook이 절전 또는 오프라인 상태여서 "
                "모니터 자동 전환은 건너뛰었습니다."
            ),
            windowsState=win_state,
            monitorState=ctx.monitor.get_state(),
        )

    if isinstance(mon_result, Exception):
        response.status_code = 207
        return MacroResult(
            overallStatus="PARTIAL_SUCCESS",
            steps=MacroStepsResult(wol="SENT", monitor="FAILED"),
            userHint="Windows 부팅 신호는 전송했으나 모니터 전환 중 예기치 않은 오류가 발생했습니다.",
            windowsState=win_state,
            monitorState=ctx.monitor.get_state(),
        )

    return MacroResult(
        overallStatus="SUCCESS",
        steps=MacroStepsResult(wol="SENT", monitor="SWITCHED"),
        userHint=None,
        windowsState=win_state,
        monitorState=mon_result,
    )


@router.post("/homebridge/light", response_model=RoomLightState)
async def toggle_homebridge_light(
    request: Request,
    body: RoomLightToggleRequest | None = None,
):
    ctx = request.app.state.ctx
    target_on = body.on if body else None
    try:
        return await ctx.homebridge.set_power(
            target_on,
            transport=ctx.homebridge_transport,
        )
    except HomebridgeError as err:
        return JSONResponse(
            status_code=err.status_code,
            content={
                "code": err.code,
                "message": err.message,
                "detail": None,
                "timestamp": utc_now().isoformat(),
            },
        )
