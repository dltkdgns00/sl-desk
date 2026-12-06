from __future__ import annotations

import asyncio
import contextlib

from .adapters.betterdisplay import MonitorController
from .adapters.calendar_ics import CalendarService
from .adapters.homebridge import HomebridgeLightController
from .adapters.probe import is_self_host, probe_host, read_local_cpu_temp_c, read_local_system_metrics
from .adapters.wol_power import WindowsPowerManager
from .config import AppConfig, NodeConfig
from .db import utc_now
from .schemas import NodeStatus, PowerState
from .state_store import StateStore


class HealthScheduler:
    """45초 평시 프로빙 및 3초 WOL 부스트 모드를 관리하는 비동기 스케줄러."""

    def __init__(
        self,
        *,
        cfg: AppConfig,
        store: StateStore,
        monitor: MonitorController,
        homebridge: HomebridgeLightController,
        windows_mgr: WindowsPowerManager,
        calendar: CalendarService,
    ) -> None:
        self._cfg = cfg
        self._store = store
        self._monitor = monitor
        self._homebridge = homebridge
        self._windows_mgr = windows_mgr
        self._calendar = calendar
        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._last_full_probe_mono = 0.0
        self._node_fail_streak: dict[str, int] = {}
        self._prev_node_state: dict[str, PowerState] = {}

    def start(self) -> None:
        if self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._loop(), name="sl-desk-health-scheduler")

    async def stop(self) -> None:
        self._running = False
        self._wakeup.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def trigger_boost(self) -> None:
        """WOL 발송 직후 스케줄러를 즉시 깨워 3초 주기 감시를 시작합니다."""
        self._wakeup.set()

    async def run_once_now(self) -> None:
        await self._probe_all_nodes()
        await self._calendar.refresh(force=False)

    async def _loop(self) -> None:
        # 초기 기동 시 즉시 1회 수집
        with contextlib.suppress(Exception):
            await self.run_once_now()

        while self._running:
            boost = self._windows_mgr.is_boost_active()
            sleep_sec = self._cfg.windows.boost_poll_sec if boost else 45

            self._wakeup.clear()
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=sleep_sec)
            except asyncio.TimeoutError:
                pass

            if not self._running:
                break

            now_mono = asyncio.get_running_loop().time()
            if self._windows_mgr.is_boost_active():
                await self._probe_windows_only()
                if now_mono - self._last_full_probe_mono >= 45.0:
                    await self._probe_all_nodes()
            else:
                await self._probe_all_nodes()

            await self._calendar.refresh(force=False)

    async def _probe_single_node(self, node: NodeConfig) -> NodeStatus:
        alive, latency = await probe_host(
            node.host,
            node.tcp_ports,
            is_local=node.is_local,
            timeout=1.2,
        )
        now = utc_now()

        if node.id == "windows":
            status = self._windows_mgr.update_from_probe(alive)
        else:
            prev = self._prev_node_state.get(node.id, "OFFLINE")
            if alive:
                self._node_fail_streak[node.id] = 0
                status = "ONLINE"
            elif prev == "ONLINE":
                streak = self._node_fail_streak.get(node.id, 0) + 1
                self._node_fail_streak[node.id] = streak
                status = "ONLINE" if streak < 2 else "OFFLINE"
            else:
                status = "OFFLINE"
            self._prev_node_state[node.id] = status

        self_host = is_self_host(node.host, is_local=node.is_local)
        sys_metrics = read_local_system_metrics() if self_host else None
        cpu_temp = sys_metrics.cpuTempC if sys_metrics else None
        return NodeStatus(
            id=node.id,
            name=node.name,
            host=node.host,
            status=status,
            latencyMs=latency if alive else None,
            cpuTempC=cpu_temp,
            isSelf=self_host,
            systemMetrics=sys_metrics,
            checkedAt=now,
        )

    async def _probe_all_nodes(self) -> None:
        tasks = [self._probe_single_node(n) for n in self._cfg.nodes]
        # MacBook Pro BetterDisplay 호스트 응답 가능 여부 및 Homebridge 방 불 상태 병렬 확인
        mbp_task = probe_host(
            self._cfg.monitor.host,
            [self._cfg.monitor.port],
            timeout=1.0,
        )
        hb_task = self._homebridge.refresh_state()
        results = await asyncio.gather(*tasks, mbp_task, hb_task, return_exceptions=True)

        node_results: list[NodeStatus] = []
        for idx, node in enumerate(self._cfg.nodes):
            res = results[idx]
            if isinstance(res, NodeStatus):
                node_results.append(res)
            else:
                node_results.append(
                    NodeStatus(
                        id=node.id,
                        name=node.name,
                        host=node.host,
                        status="OFFLINE",
                        latencyMs=None,
                        cpuTempC=None,
                        checkedAt=utc_now(),
                    )
                )

        mbp_res = results[-2]
        if isinstance(mbp_res, tuple):
            self._monitor.set_proxy_online(bool(mbp_res[0]))

        self._store.update_nodes(node_results)
        self._last_full_probe_mono = asyncio.get_running_loop().time()

    async def _probe_windows_only(self) -> None:
        win_cfg = next((n for n in self._cfg.nodes if n.id == "windows"), None)
        if win_cfg is None:
            return
        updated_win = await self._probe_single_node(win_cfg)
        current = self._store.get_nodes()
        merged = [updated_win if n.id == "windows" else n for n in current]
        self._store.update_nodes(merged)
