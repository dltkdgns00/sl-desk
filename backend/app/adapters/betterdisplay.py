from __future__ import annotations

import asyncio
import time
from urllib.parse import quote

import httpx

from ..config import MonitorConfig, MonitorInputConfig, MonitorSourceId
from ..db import Database, utc_now
from ..schemas import MonitorInputOption, MonitorState


class MonitorError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class MonitorController:
    """LG 32UN650 BetterDisplay HTTP 프록시 제어기."""

    def __init__(self, cfg: MonitorConfig, db: Database) -> None:
        self._cfg = cfg
        self._db = db
        self._lock = asyncio.Lock()
        self._last_command_monotonic = 0.0
        self._inputs_by_id: dict[MonitorSourceId, MonitorInputConfig] = {
            item.id: item for item in cfg.inputs
        }

        saved_source = db.get_state("active_monitor_source")
        default_source: MonitorSourceId = (
            saved_source
            if saved_source in self._inputs_by_id
            else (cfg.inputs[0].id if cfg.inputs else "dp")
        )
        self._active_source: MonitorSourceId = default_source
        self._proxy_online: bool = False
        self._updated_at = utc_now()

    def set_proxy_online(self, online: bool) -> None:
        self._proxy_online = online

    def get_state(self) -> MonitorState:
        return MonitorState(
            model=self._cfg.model,
            activeSource=self._active_source,
            isAssumed=True,
            proxyHostOnline=self._proxy_online,
            availableInputs=[
                MonitorInputOption(
                    id=item.id,
                    label=item.label,
                    sublabel=item.sublabel,
                    vcpValue=item.vcp_value,
                )
                for item in self._cfg.inputs
            ],
            updatedAt=self._updated_at,
        )

    def build_command_url(self, target_source: MonitorSourceId) -> str:
        """BetterDisplay 실증 규격 URL 조립 (값 없는 ddcAlt 플래그 보존)."""
        if target_source not in self._inputs_by_id:
            raise MonitorError(
                400,
                "INVALID_MONITOR_SOURCE",
                f"지원하지 않는 모니터 입력 소스입니다: {target_source}",
            )
        target_cfg = self._inputs_by_id[target_source]
        encoded_name = quote(self._cfg.name_like, safe="")
        return (
            f"http://{self._cfg.host}:{self._cfg.port}/command/set"
            f"?nameLike={encoded_name}&ddcAlt&vcp=inputSelectAlt&value={target_cfg.vcp_value}"
        )

    async def switch_source(
        self,
        target_source: MonitorSourceId,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> MonitorState:
        async with self._lock:
            now_mono = time.monotonic()
            elapsed = now_mono - self._last_command_monotonic
            if self._last_command_monotonic > 0 and elapsed < self._cfg.debounce_sec:
                remaining = round(self._cfg.debounce_sec - elapsed, 2)
                raise MonitorError(
                    429,
                    "MONITOR_DEBOUNCE_ACTIVE",
                    f"모니터 보호를 위해 {remaining}초 후 다시 전환할 수 있습니다.",
                )

            url = self.build_command_url(target_source)
            self._last_command_monotonic = now_mono

            # 전체 요청 시간 상한을 1.5초 이내로 제한
            total_budget = min(
                1.5,
                max(0.2, self._cfg.connect_timeout_sec + self._cfg.read_timeout_sec),
            )
            timeout = httpx.Timeout(
                connect=self._cfg.connect_timeout_sec,
                read=self._cfg.read_timeout_sec,
                write=0.3,
                pool=0.3,
            )

            try:
                async with httpx.AsyncClient(
                    timeout=timeout,
                    transport=transport,
                    trust_env=False,
                ) as client:
                    resp = await asyncio.wait_for(client.get(url), timeout=total_budget)
            except (
                asyncio.TimeoutError,
                httpx.ConnectTimeout,
                httpx.ReadTimeout,
                httpx.ConnectError,
                httpx.NetworkError,
            ) as exc:
                self._proxy_online = False
                raise MonitorError(
                    504,
                    "MONITOR_HOST_UNREACHABLE",
                    (
                        f"MacBook Pro({self._cfg.host})가 절전 또는 오프라인 상태여서 "
                        "모니터 입력을 전환할 수 없습니다."
                    ),
                ) from exc
            except httpx.HTTPError as exc:
                raise MonitorError(
                    502,
                    "MONITOR_PROXY_ERROR",
                    f"BetterDisplay 프록시 호출 중 네트워크 오류가 발생했습니다: {exc}",
                ) from exc

            if resp.status_code >= 400:
                raise MonitorError(
                    502,
                    "MONITOR_BAD_GATEWAY",
                    f"BetterDisplay가 HTTP {resp.status_code} 오류를 반환했습니다.",
                )

            self._proxy_online = True
            self._active_source = target_source
            self._updated_at = utc_now()
            self._db.set_state("active_monitor_source", target_source)
            return self.get_state()
