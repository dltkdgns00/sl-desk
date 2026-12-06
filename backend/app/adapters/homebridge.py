from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from ..config import HomebridgeConfig
from ..db import utc_now
from ..schemas import RoomLightState


class HomebridgeError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class HomebridgeLightController:
    """Homebridge UI X REST API를 통해 방 불 액세서리를 조회·제어합니다."""

    def __init__(self, cfg: HomebridgeConfig) -> None:
        self._cfg = cfg
        self._lock = asyncio.Lock()
        self._token: str | None = None
        self._resolved_unique_id: str | None = cfg.unique_id.strip() or None
        self._resolved_name: str | None = None
        self._online: bool = False
        self._is_on: bool = False
        self._last_control_mono: float = 0.0
        self._updated_at = utc_now()

    def is_configured(self) -> bool:
        return bool(
            self._cfg.enabled
            and self._cfg.base_url.strip()
            and self._cfg.username.strip()
            and self._cfg.password
            and (self._cfg.unique_id.strip() or self._cfg.accessory_name.strip())
        )

    def get_state(self) -> RoomLightState:
        return RoomLightState(
            configured=self.is_configured(),
            online=self._online if self.is_configured() else False,
            isOn=self._is_on if self.is_configured() else False,
            label=self._cfg.label or "방 불",
            accessoryName=self._resolved_name or (self._cfg.accessory_name or None),
            updatedAt=self._updated_at,
        )

    def _timeout(self) -> httpx.Timeout:
        total = max(0.8, self._cfg.timeout_sec)
        connect = min(1.0, max(0.8, total * 0.5))
        read = max(2.5, total)
        return httpx.Timeout(connect=connect, read=read, write=0.5, pool=0.5)

    def _base_url(self) -> str:
        return self._cfg.base_url.strip().rstrip("/")

    async def _login(self, client: httpx.AsyncClient) -> str:
        resp = await client.post(
            f"{self._base_url()}/api/auth/login",
            json={"username": self._cfg.username, "password": self._cfg.password},
        )
        if resp.status_code >= 400:
            raise HomebridgeError(
                502,
                "HOMEBRIDGE_AUTH_FAILED",
                f"Homebridge 로그인에 실패했습니다. (HTTP {resp.status_code})",
            )
        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            raise HomebridgeError(
                502,
                "HOMEBRIDGE_AUTH_FAILED",
                "Homebridge 응답에 access_token이 없습니다.",
            )
        self._token = str(token)
        return self._token

    async def _request_with_auth(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        if not self._token:
            await self._login(client)

        url = f"{self._base_url()}{path}"
        resp = await client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {self._token}"},
            json=json_body,
        )
        if resp.status_code == 401:
            await self._login(client)
            resp = await client.request(
                method,
                url,
                headers={"Authorization": f"Bearer {self._token}"},
                json=json_body,
            )
        return resp

    def _match_accessory(self, items: list[dict[str, Any]]) -> dict[str, Any] | None:
        target_uid = (self._resolved_unique_id or self._cfg.unique_id).strip()
        if target_uid:
            for item in items:
                if str(item.get("uniqueId", "")).strip() == target_uid:
                    return item

        keyword = self._cfg.accessory_name.strip().lower()
        if not keyword:
            return None

        preferred_types = {"lightbulb", "switch", "outlet"}
        fallback_match: dict[str, Any] | None = None
        for item in items:
            service_name = str(item.get("serviceName") or "")
            info_name = str((item.get("accessoryInformation") or {}).get("Name") or "")
            combined = f"{service_name} {info_name}".lower()
            if keyword in combined:
                item_type = str(item.get("type") or "").lower()
                if item_type in preferred_types:
                    return item
                if fallback_match is None:
                    fallback_match = item
        return fallback_match

    @staticmethod
    def _extract_on_value(item: dict[str, Any]) -> bool:
        values = item.get("values") or {}
        if "On" in values:
            return bool(values["On"])
        for char in item.get("serviceCharacteristics") or []:
            if char.get("type") == "On":
                return bool(char.get("value"))
        return False

    async def refresh_state(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> RoomLightState:
        if not self.is_configured():
            self._online = False
            return self.get_state()

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout(),
                transport=transport,
                trust_env=False,
            ) as client:
                resp = await self._request_with_auth(client, "GET", "/api/accessories")
                if resp.status_code >= 400:
                    self._online = False
                    return self.get_state()

                items = resp.json()
                if not isinstance(items, list):
                    self._online = False
                    return self.get_state()

                matched = self._match_accessory(items)
                if matched is None:
                    self._online = False
                    return self.get_state()

                self._resolved_unique_id = str(matched.get("uniqueId") or "") or None
                self._resolved_name = str(
                    matched.get("serviceName")
                    or (matched.get("accessoryInformation") or {}).get("Name")
                    or self._cfg.accessory_name
                )
                if time.monotonic() - self._last_control_mono >= 6.0:
                    self._is_on = self._extract_on_value(matched)
                self._online = True
                self._updated_at = utc_now()
        except Exception:
            self._online = False
        return self.get_state()

    async def set_power(
        self,
        on: bool | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> RoomLightState:
        if not self.is_configured():
            raise HomebridgeError(
                400,
                "HOMEBRIDGE_NOT_CONFIGURED",
                "config.yaml에 Homebridge 계정과 방 불 액세서리를 먼저 설정해 주세요.",
            )

        async with self._lock:
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout(),
                    transport=transport,
                    trust_env=False,
                ) as client:
                    recent_control = (time.monotonic() - self._last_control_mono) < 6.0
                    need_lookup = (not self._resolved_unique_id) or (on is None and not recent_control)
                    if need_lookup:
                        acc_resp = await self._request_with_auth(client, "GET", "/api/accessories")
                        if acc_resp.status_code >= 400:
                            raise HomebridgeError(
                                502,
                                "HOMEBRIDGE_BAD_GATEWAY",
                                f"Homebridge 액세서리 조회 실패 (HTTP {acc_resp.status_code})",
                            )
                        matched = self._match_accessory(acc_resp.json())
                        if matched is None:
                            raise HomebridgeError(
                                404,
                                "HOMEBRIDGE_ACCESSORY_NOT_FOUND",
                                f"Homebridge에서 '{self._cfg.accessory_name}' 액세서리를 찾지 못했습니다.",
                            )
                        self._resolved_unique_id = str(matched.get("uniqueId") or "")
                        self._resolved_name = str(
                            matched.get("serviceName")
                            or (matched.get("accessoryInformation") or {}).get("Name")
                            or self._cfg.accessory_name
                        )
                        self._is_on = self._extract_on_value(matched)

                    target_on = (not self._is_on) if on is None else bool(on)
                    put_resp = await self._request_with_auth(
                        client,
                        "PUT",
                        f"/api/accessories/{self._resolved_unique_id}",
                        json_body={"characteristicType": "On", "value": target_on},
                    )
                    if put_resp.status_code >= 400:
                        raise HomebridgeError(
                            502,
                            "HOMEBRIDGE_CONTROL_FAILED",
                            f"Homebridge 조명 제어에 실패했습니다. (HTTP {put_resp.status_code})",
                        )

                    self._is_on = target_on
                    self._last_control_mono = time.monotonic()
                    self._online = True
                    self._updated_at = utc_now()
                    return self.get_state()
            except HomebridgeError:
                raise
            except (
                asyncio.TimeoutError,
                httpx.ConnectTimeout,
                httpx.ReadTimeout,
                httpx.ConnectError,
                httpx.NetworkError,
            ) as exc:
                self._online = False
                raise HomebridgeError(
                    504,
                    "HOMEBRIDGE_UNREACHABLE",
                    "Homebridge 서버에 연결할 수 없습니다. (타임아웃)",
                ) from exc
            except httpx.HTTPError as exc:
                raise HomebridgeError(
                    502,
                    "HOMEBRIDGE_BAD_GATEWAY",
                    f"Homebridge 통신 오류: {exc}",
                ) from exc
