from __future__ import annotations

import time

from fastapi import APIRouter, Request, Response

from ..schemas import DashboardSnapshot, NodeStatus, ScheduleEvent

router = APIRouter(prefix="/api", tags=["status"])

_last_nodes_refresh_mono = 0.0


@router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status", response_model=DashboardSnapshot)
async def get_dashboard_status(request: Request, response: Response):
    ctx = request.app.state.ctx
    windows_power = ctx.windows_mgr.get_status()
    poll_sec = (
        ctx.cfg.windows.boost_poll_sec
        if ctx.windows_mgr.is_boost_active()
        else 30
    )

    snapshot, etag = ctx.store.build_snapshot(
        monitor_state=ctx.monitor.get_state(),
        room_light=ctx.homebridge.get_state(),
        windows_power=windows_power,
        today_schedule=ctx.calendar.get_preview_events(limit=3),
        poll_recommended_sec=poll_sec,
    )

    if_none_match = request.headers.get("if-none-match")
    if if_none_match and if_none_match.strip() == etag:
        return Response(status_code=304, headers={"ETag": etag})

    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "no-store"
    return snapshot


@router.post("/nodes/refresh", response_model=list[NodeStatus])
async def refresh_nodes_now(request: Request):
    global _last_nodes_refresh_mono
    ctx = request.app.state.ctx
    now_mono = time.monotonic()
    if now_mono - _last_nodes_refresh_mono >= 3.0:
        _last_nodes_refresh_mono = now_mono
        await ctx.scheduler._probe_all_nodes()
    return ctx.store.get_nodes()


@router.get("/schedule/upcoming", response_model=list[ScheduleEvent])
async def get_upcoming_schedule(request: Request):
    ctx = request.app.state.ctx
    return ctx.calendar.get_upcoming_events()


@router.post("/schedule/refresh", response_model=list[ScheduleEvent])
async def refresh_schedule_now(request: Request):
    ctx = request.app.state.ctx
    await ctx.calendar.refresh(force=True)
    return ctx.calendar.get_upcoming_events()
