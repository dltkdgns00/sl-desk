from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .adapters.betterdisplay import MonitorController
from .adapters.calendar_ics import CalendarService
from .adapters.homebridge import HomebridgeLightController
from .adapters.wol_power import WindowsPowerManager
from .config import AppConfig, load_config
from .db import Database
from .routers import ai, auth, hardware, memos, status
from .scheduler import HealthScheduler
from .security import build_security_middleware
from .state_store import StateStore


@dataclass
class AppContext:
    cfg: AppConfig
    db: Database
    store: StateStore
    monitor: MonitorController
    homebridge: HomebridgeLightController
    windows_mgr: WindowsPowerManager
    calendar: CalendarService
    scheduler: HealthScheduler
    monitor_transport: httpx.AsyncBaseTransport | None = None
    homebridge_transport: httpx.AsyncBaseTransport | None = None
    wol_transport: httpx.AsyncBaseTransport | None = None


def create_app(
    cfg: AppConfig | None = None,
    *,
    enable_scheduler: bool = True,
    monitor_transport: httpx.AsyncBaseTransport | None = None,
    homebridge_transport: httpx.AsyncBaseTransport | None = None,
    wol_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    resolved_cfg = cfg or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(resolved_cfg.storage.db_path)
        db.seed_ai_providers(resolved_cfg.ai_providers)

        store = StateStore(resolved_cfg, db)
        monitor = MonitorController(resolved_cfg.monitor, db)
        homebridge = HomebridgeLightController(resolved_cfg.homebridge)
        windows_mgr = WindowsPowerManager(resolved_cfg.windows)
        calendar = CalendarService(resolved_cfg.calendar, resolved_cfg.storage.ics_cache_path)
        scheduler = HealthScheduler(
            cfg=resolved_cfg,
            store=store,
            monitor=monitor,
            homebridge=homebridge,
            windows_mgr=windows_mgr,
            calendar=calendar,
        )

        app.state.ctx = AppContext(
            cfg=resolved_cfg,
            db=db,
            store=store,
            monitor=monitor,
            homebridge=homebridge,
            windows_mgr=windows_mgr,
            calendar=calendar,
            scheduler=scheduler,
            monitor_transport=monitor_transport,
            homebridge_transport=homebridge_transport,
            wol_transport=wol_transport,
        )

        if enable_scheduler:
            scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()
            db.close()

    app = FastAPI(
        title="sl-desk API",
        version="1.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_cfg.security.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-SLDesk-Key", "If-None-Match"],
    )
    app.middleware("http")(build_security_middleware(resolved_cfg.security))

    app.include_router(status.router)
    app.include_router(hardware.router)
    app.include_router(ai.router)
    app.include_router(memos.router)
    app.include_router(auth.router)

    # 빌드된 프론트엔드 PWA(frontend/dist)가 존재하면 단일 프로세스로 정적 서빙 지원
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    index_file = dist_dir / "index.html"
    if index_file.exists():
        assets_dir = dist_dir / "assets"
        icons_dir = dist_dir / "icons"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="pwa-assets")
        if icons_dir.exists():
            app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="pwa-icons")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_pwa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")

            if full_path:
                candidate = (dist_dir / full_path).resolve()
                if candidate.is_relative_to(dist_dir.resolve()) and candidate.is_file():
                    media_type = (
                        "application/manifest+json"
                        if candidate.name == "manifest.webmanifest"
                        else None
                    )
                    return FileResponse(candidate, media_type=media_type)

            return FileResponse(index_file)

    return app


app = create_app()
