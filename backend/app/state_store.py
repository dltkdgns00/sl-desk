from __future__ import annotations

import hashlib
from datetime import datetime

from .config import AppConfig
from .db import Database, utc_now
from .schemas import DashboardSnapshot, NodeStatus


class StateStore:
    """백그라운드 프로빙 결과와 DB 데이터를 결합하는 인메모리 스냅샷 스토어."""

    def __init__(self, cfg: AppConfig, db: Database) -> None:
        self._cfg = cfg
        self._db = db
        now = utc_now()
        self._nodes: list[NodeStatus] = [
            NodeStatus(
                id=n.id,
                name=n.name,
                host=n.host,
                status="ONLINE" if n.is_local else "OFFLINE",
                latencyMs=0.1 if n.is_local else None,
                cpuTempC=None,
                checkedAt=now,
            )
            for n in cfg.nodes
        ]

    def update_nodes(self, nodes: list[NodeStatus]) -> None:
        self._nodes = list(nodes)

    def get_nodes(self) -> list[NodeStatus]:
        return list(self._nodes)

    def build_snapshot(
        self,
        *,
        monitor_state,
        room_light,
        windows_power,
        today_schedule,
        poll_recommended_sec: int,
    ) -> tuple[DashboardSnapshot, str]:
        snapshot = DashboardSnapshot(
            serverTime=utc_now(),
            pollRecommendedSec=poll_recommended_sec,
            monitor=monitor_state,
            roomLight=room_light,
            windowsPower=windows_power,
            nodes=self.get_nodes(),
            aiUsage=self._db.list_ai_providers(),
            recentMemos=self._db.list_memos(limit=3),
            totalMemoCount=self._db.count_memos(),
            todaySchedule=today_schedule,
        )

        # serverTime 및 checkedAt 미세 타임스탬프를 제외한 핵심 상태만으로 ETag 계산
        etag_basis = snapshot.model_copy(
            update={
                "serverTime": datetime.fromtimestamp(0),
                "nodes": [
                    n.model_copy(update={"checkedAt": datetime.fromtimestamp(0)})
                    for n in snapshot.nodes
                ],
                "aiUsage": [
                    a.model_copy(update={"resetInSeconds": None})
                    for a in snapshot.aiUsage
                ],
            }
        ).model_dump_json()
        digest = hashlib.sha1(etag_basis.encode("utf-8")).hexdigest()[:16]
        etag = f'W/"{digest}"'
        return snapshot, etag
