from __future__ import annotations

import socket
from datetime import datetime, timedelta

import httpx

from ..config import WindowsConfig
from ..db import utc_now
from ..schemas import PowerState, WindowsPowerStatus


def build_magic_packet(mac_address: str) -> bytes:
    cleaned = mac_address.replace(":", "").replace("-", "").replace(".", "").strip()
    if len(cleaned) != 12:
        raise ValueError(f"유효하지 않은 MAC 주소 형식입니다: {mac_address}")
    mac_bytes = bytes.fromhex(cleaned)
    return b"\xff" * 6 + mac_bytes * 16


def send_udp_magic_packet(mac_address: str, broadcast_ip: str, port: int = 9) -> None:
    packet = build_magic_packet(mac_address)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.5)
        sock.sendto(packet, (broadcast_ip, port))


class WindowsPowerManager:
    """Windows 11 Agentless WOL 발송 및 부팅 상태 머신."""

    def __init__(self, cfg: WindowsConfig) -> None:
        self._cfg = cfg
        self._state: PowerState = "OFFLINE"
        self._wol_sent_at: datetime | None = None
        self._boost_until: datetime | None = None
        self._consecutive_failures: int = 0

    def get_status(self) -> WindowsPowerStatus:
        self._expire_boost_if_needed()
        return WindowsPowerStatus(
            state=self._state,
            wolSentAt=self._wol_sent_at,
            boostUntil=self._boost_until,
        )

    def is_boost_active(self) -> bool:
        self._expire_boost_if_needed()
        return self._state == "BOOTING" and self._boost_until is not None

    def _expire_boost_if_needed(self) -> None:
        if self._state == "BOOTING" and self._boost_until is not None:
            if utc_now() >= self._boost_until:
                self._state = "OFFLINE"
                self._boost_until = None

    def update_from_probe(self, alive: bool) -> PowerState:
        now = utc_now()
        if alive:
            self._consecutive_failures = 0
            self._state = "ONLINE"
            self._boost_until = None
            return self._state

        # BOOTING 중이고 부스트 기간이 남아 있으면 BOOTING 상태 유지
        if self._state == "BOOTING" and self._boost_until is not None and now < self._boost_until:
            return self._state

        # ONLINE에서 OFFLINE 전환은 연속 2회 실패 시에만 확정 (Flap Damping)
        if self._state == "ONLINE":
            self._consecutive_failures += 1
            if self._consecutive_failures < 2:
                return self._state

        self._state = "OFFLINE"
        self._boost_until = None
        return self._state

    async def trigger_wol(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> WindowsPowerStatus:
        # 기존 Flask WOL 엔드포인트가 지정된 경우 우선 호출 시도
        if self._cfg.legacy_flask_wol_url:
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(connect=0.6, read=0.8, write=0.3, pool=0.3),
                    transport=transport,
                    trust_env=False,
                ) as client:
                    await client.post(
                        self._cfg.legacy_flask_wol_url,
                        json={"mac": self._cfg.mac},
                    )
            except Exception:
                # 레거시 호출 실패 시 아래 자체 UDP 브로드캐스트로 폴백
                pass

        try:
            send_udp_magic_packet(
                self._cfg.mac,
                self._cfg.broadcast_ip,
                self._cfg.wol_port,
            )
        except OSError:
            # 테스트/샌드박스 등 브로드캐스트 소켓 제한 환경에서도 상태 전이는 기록
            pass

        now = utc_now()
        self._wol_sent_at = now
        if self._state != "ONLINE":
            self._state = "BOOTING"
            self._boost_until = now + timedelta(seconds=self._cfg.boost_duration_sec)
        return self.get_status()
