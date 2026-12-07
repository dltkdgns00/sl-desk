from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.calendar_ics import CalendarService
from app.config import (
    AppConfig,
    CalDavConfig,
    CalendarConfig,
    CalendarSourceConfig,
    HomebridgeConfig,
    MonitorConfig,
    NodeConfig,
    SecurityConfig,
    StorageConfig,
    WindowsConfig,
)
from app.main import create_app


def _make_test_config(tmp_path: Path, **overrides) -> AppConfig:
    base = AppConfig(
        security=SecurityConfig(
            allowed_cidrs=["127.0.0.1/32", "::1/128", "192.168.1.0/24", "10.10.0.0/24"],
            cors_origins=["http://localhost:5173"],
            device_pin=overrides.get("device_pin", ""),
        ),
        monitor=MonitorConfig(
            host="192.168.1.10",
            port=55777,
            name_like="LG",
            connect_timeout_sec=0.25,
            read_timeout_sec=0.25,
            debounce_sec=overrides.get("debounce_sec", 0.3),
        ),
        windows=WindowsConfig(
            host="127.0.0.1",
            mac="AA:BB:CC:DD:EE:FF",
            broadcast_ip="127.0.0.1",
            wol_port=9,
            boost_poll_sec=3,
            boost_duration_sec=60,
        ),
        storage=StorageConfig(
            db_path=str(tmp_path / "test.db"),
            ics_cache_path=str(tmp_path / "calendar.ics"),
        ),
    )
    return base


def test_status_and_etag_304(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False)
    with TestClient(app) as client:
        res1 = client.get("/api/status")
        assert res1.status_code == 200
        data = res1.json()
        assert data["pollRecommendedSec"] == 30
        assert data["monitor"]["model"] == "LG 32UN650"
        assert len(data["monitor"]["availableInputs"]) == 3
        assert "ollama" not in data

        etag = res1.headers.get("ETag")
        assert etag is not None

        res2 = client.get("/api/status", headers={"If-None-Match": etag})
        assert res2.status_code == 304


def test_monitor_betterdisplay_exact_url_and_debounce(tmp_path: Path) -> None:
    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(200, text="OK")

    transport = httpx.MockTransport(handler)
    cfg = _make_test_config(tmp_path, debounce_sec=1.0)
    app = create_app(cfg, enable_scheduler=False, monitor_transport=transport)

    with TestClient(app) as client:
        res = client.post("/api/monitor/source", json={"targetSource": "hdmi1"})
        assert res.status_code == 200
        assert res.json()["activeSource"] == "hdmi1"
        assert captured_urls == [
            "http://192.168.1.10:55777/command/set?nameLike=LG&ddcAlt&vcp=inputSelectAlt&value=144"
        ]

        # 쿨다운 내 즉시 재호출 시 429 디바운스
        res_dup = client.post("/api/monitor/source", json={"targetSource": "dp"})
        assert res_dup.status_code == 429
        assert res_dup.json()["code"] == "MONITOR_DEBOUNCE_ACTIVE"


def test_monitor_fast_fail_within_1_5_seconds(tmp_path: Path) -> None:
    async def slow_handler(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3.0)
        return httpx.Response(200, text="OK")

    transport = httpx.MockTransport(slow_handler)
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False, monitor_transport=transport)

    with TestClient(app) as client:
        started = time.perf_counter()
        res = client.post("/api/monitor/source", json={"targetSource": "dp"})
        elapsed = time.perf_counter() - started

        assert res.status_code == 504
        assert res.json()["code"] == "MONITOR_HOST_UNREACHABLE"
        assert elapsed < 1.5


def test_macro_desktop_mode_207_partial_success_and_boost(tmp_path: Path) -> None:
    def unreachable_handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("host asleep")

    transport = httpx.MockTransport(unreachable_handler)
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False, monitor_transport=transport)

    with TestClient(app) as client:
        res = client.post("/api/macro/desktop-mode", json={"monitorTarget": "hdmi1"})
        assert res.status_code == 207
        payload = res.json()
        assert payload["overallStatus"] == "PARTIAL_SUCCESS"
        assert payload["steps"]["wol"] == "SENT"
        assert payload["steps"]["monitor"] == "SKIPPED_HOST_ASLEEP"
        assert payload["windowsState"] == "BOOTING"

        status_res = client.get("/api/status")
        assert status_res.status_code == 200
        assert status_res.json()["pollRecommendedSec"] == 3
        assert status_res.json()["windowsPower"]["state"] == "BOOTING"


def test_memos_crud_and_pin_ordering(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False)

    with TestClient(app) as client:
        m1 = client.post("/api/memos", json={"content": "첫 번째 메모", "category": "memo"})
        m2 = client.post("/api/memos", json={"content": "원두 구매 28000원", "category": "expense"})
        assert m1.status_code == 201
        assert m2.status_code == 201

        id1 = m1.json()["id"]
        id2 = m2.json()["id"]

        # 첫 번째 메모를 핀 고정하면 목록 맨 위로 올라와야 함
        pin_res = client.patch(f"/api/memos/{id1}", json={"isPinned": True})
        assert pin_res.status_code == 200
        assert pin_res.json()["isPinned"] is True

        listed = client.get("/api/memos").json()
        assert [item["id"] for item in listed] == [id1, id2]

        del_res = client.delete(f"/api/memos/{id2}")
        assert del_res.status_code == 204
        assert client.delete(f"/api/memos/{id2}").status_code == 404


def test_ai_usage_manual_telemetry_and_auto_reset(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False)

    with TestClient(app) as client:
        # 수동 보정
        upd = client.post(
            "/api/ai/usage",
            json={"providerId": "antigravity-main", "usedPercent": 80, "resetInMinutes": 120},
        )
        assert upd.status_code == 200
        assert upd.json()["status"] == "WARNING"
        assert upd.json()["usedPercent"] == 80.0

        # 과거 시각 resetAt으로 텔레메트리 전송 시 다음 조회에서 auto_reset 동작 확인
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        tel = client.post(
            "/api/ai/telemetry",
            json={"providerId": "antigravity-main", "usedPercent": 95, "resetAt": past},
        )
        assert tel.status_code == 202

        items = client.get("/api/ai/usage").json()
        main_item = next(i for i in items if i["providerId"] == "antigravity-main")
        assert main_item["usedPercent"] == 0.0
        assert main_item["sourceType"] == "auto_reset"


def test_ai_weighted_tokens_and_manual_offset_preservation(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path)
    app = create_app(cfg, enable_scheduler=False)

    with TestClient(app) as client:
        # 1) 가중 토큰 1,337,500 / 기본 예산 5,350,000 = 25%
        res1 = client.post(
            "/api/ai/telemetry",
            json={"providerId": "agy-gemini", "weightedTokens": 1337500, "outputTokens": 50000, "turns": 12},
        )
        assert res1.status_code == 202
        d1 = res1.json()
        assert d1["usedPercent"] == 25.0
        assert d1["metricsLabel"] == "12턴 · 출력 50.0k"

        # 2) 수동 보정으로 체감 50% 사용 맞춤 -> 오프셋 +25% 기록
        cal = client.post(
            "/api/ai/usage",
            json={"providerId": "agy-gemini", "usedPercent": 50.0, "resetInMinutes": 180},
        )
        assert cal.status_code == 200
        assert cal.json()["usedPercent"] == 50.0
        assert cal.json()["metricsLabel"] == "12턴 · 출력 50.0k"

        # 3) 다음 턴 훅에서 가중 토큰 1,605,000(30%)가 오면 오프셋(+25%)이 유지되어 55%가 됨
        res2 = client.post(
            "/api/ai/telemetry",
            json={"providerId": "agy-gemini", "weightedTokens": 1605000, "outputTokens": 65000, "turns": 15},
        )
        assert res2.status_code == 202
        assert res2.json()["usedPercent"] == 55.0
        assert res2.json()["metricsLabel"] == "15턴 · 출력 65.0k"

        # 4) remainingFraction 호환 확인 (0.85 -> 15% 사용)
        res3 = client.post(
            "/api/ai/telemetry",
            json={"providerId": "agy-claude", "remainingFraction": 0.85},
        )
        assert res3.status_code == 202
        assert res3.json()["usedPercent"] == 15.0


def test_security_ip_acl_and_pin_auth(tmp_path: Path) -> None:
    cfg = _make_test_config(tmp_path, device_pin="2580")
    app = create_app(cfg, enable_scheduler=False)

    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        # 미허용 외부 IP 차단 확인 (Caddy 프록시 X-Forwarded-For 위장 차단 테스트 포함)
        blocked = client.get("/api/status", headers={"X-Forwarded-For": "203.0.113.55"})
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "IP_NOT_ALLOWED"

        # WireGuard VPN(10.10.0.8) 대역 허용 -> PIN 미인증 시 401
        unauth = client.get("/api/status", headers={"X-Forwarded-For": "10.10.0.8"})
        assert unauth.status_code == 401

        # PIN 검증 후 쿠키로 정상 접근
        verify = client.post(
            "/api/auth/verify-pin",
            json={"pin": "2580"},
            headers={"X-Forwarded-For": "10.10.0.8"},
        )
        assert verify.status_code == 200
        assert verify.json()["authenticated"] is True

        ok = client.get("/api/status", headers={"X-Forwarded-For": "10.10.0.8"})
        assert ok.status_code == 200


def test_homebridge_light_not_configured_and_toggle(tmp_path: Path) -> None:
    # 1) 미설정 시 400 반환
    cfg_empty = _make_test_config(tmp_path)
    app_empty = create_app(cfg_empty, enable_scheduler=False)
    with TestClient(app_empty) as client:
        res = client.post("/api/homebridge/light")
        assert res.status_code == 400
        assert res.json()["code"] == "HOMEBRIDGE_NOT_CONFIGURED"

    # 2) Mock Homebridge 로그인 -> 조회 -> 토글 성공
    calls: list[tuple[str, str]] = []

    def hb_handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/api/auth/login":
            return httpx.Response(200, json={"access_token": "fake-jwt"})
        if request.method == "GET" and request.url.path == "/api/accessories":
            return httpx.Response(
                200,
                json=[
                    {
                        "uniqueId": "light-1",
                        "type": "Lightbulb",
                        "serviceName": "방 불",
                        "values": {"On": False},
                    }
                ],
            )
        if request.method == "PUT" and request.url.path == "/api/accessories/light-1":
            return httpx.Response(200, json={"uniqueId": "light-1", "values": {"On": True}})
        return httpx.Response(404)

    cfg_hb = _make_test_config(tmp_path)
    cfg_hb.homebridge = HomebridgeConfig(
        enabled=True,
        base_url="http://192.168.1.15:8581",
        username="admin",
        password="secret",
        accessory_name="방 불",
    )
    app_hb = create_app(cfg_hb, enable_scheduler=False, homebridge_transport=httpx.MockTransport(hb_handler))
    with TestClient(app_hb) as client:
        res = client.post("/api/homebridge/light")
        assert res.status_code == 200
        payload = res.json()
        assert payload["configured"] is True
        assert payload["online"] is True
        assert payload["isOn"] is True
        assert ("PUT", "/api/accessories/light-1") in calls

        # 명시적 목표 상태(on=False) 요청 시 GET /api/accessories 재조회 없이 즉시 PUT 전송
        calls.clear()
        res_off = client.post("/api/homebridge/light", json={"on": False})
        assert res_off.status_code == 200
        assert res_off.json()["isOn"] is False
        assert calls == [("PUT", "/api/accessories/light-1")]


async def test_calendar_webcal_multi_source_and_nodes_refresh(tmp_path: Path) -> None:
    now_local = datetime.now(timezone(timedelta(hours=9)))
    today_str = now_local.strftime("%Y%m%d")
    tomorrow_str = (now_local + timedelta(days=2)).strftime("%Y%m%d")

    apple_ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:apple-1\r\n"
        f"DTSTART:{today_str}T190000\r\nDTEND:{today_str}T200000\r\n"
        "SUMMARY:애플 메인 일정\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:apple-2\r\n"
        f"DTSTART:{tomorrow_str}T100000\r\nDTEND:{tomorrow_str}T110000\r\n"
        "SUMMARY:이틀 뒤 주간 일정\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    ).encode("utf-8")

    requested_urls: list[str] = []

    def cal_handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, content=apple_ics)

    cal_cfg = CalendarConfig(
        sources=[
            CalendarSourceConfig(
                name="Apple",
                url="webcal://caldav.icloud.com/published/2/demo",
                color="#3182F6",
            )
        ],
        upcoming_days=7,
    )
    svc = CalendarService(cal_cfg, tmp_path / "cal.ics")
    today_events = await svc.refresh(force=True, transport=httpx.MockTransport(cal_handler))
    assert requested_urls == ["https://caldav.icloud.com/published/2/demo"]
    assert len(today_events) == 1
    assert today_events[0].title == "애플 메인 일정"
    assert today_events[0].calendarName == "Apple"

    upcoming = svc.get_upcoming_events()
    assert len(upcoming) == 2

    # 로컬 노드 refresh 및 systemMetrics 확인
    cfg = _make_test_config(tmp_path)
    cfg.nodes = [NodeConfig(id="self-node", name="Self", host="127.0.0.1", is_local=True)]
    app = create_app(cfg, enable_scheduler=False)
    with TestClient(app) as client:
        res = client.post("/api/nodes/refresh")
        assert res.status_code == 200
        nodes = res.json()
        assert nodes[0]["isSelf"] is True
        assert nodes[0]["systemMetrics"] is not None
        assert nodes[0]["systemMetrics"]["diskTotalGb"] is not None


async def test_icloud_caldav_multi_calendar_discovery_and_colors(tmp_path: Path) -> None:
    now_local = datetime.now(timezone(timedelta(hours=9)))
    today_str = now_local.strftime("%Y%m%d")
    next_day_str = (now_local + timedelta(days=1)).strftime("%Y%m%d")

    def caldav_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "PROPFIND" and path == "/":
            return httpx.Response(
                207,
                text=(
                    '<d:multistatus xmlns:d="DAV:"><d:response><d:propstat><d:prop>'
                    '<d:current-user-principal><d:href>/1001/principal/</d:href></d:current-user-principal>'
                    "</d:prop></d:propstat></d:response></d:multistatus>"
                ),
            )
        if request.method == "PROPFIND" and path == "/1001/principal/":
            return httpx.Response(
                207,
                text=(
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    "<d:response><d:propstat><d:prop>"
                    "<c:calendar-home-set><d:href>https://p42-caldav.icloud.com/1001/calendars/</d:href></c:calendar-home-set>"
                    "</d:prop></d:propstat></d:response></d:multistatus>"
                ),
            )
        if request.method == "PROPFIND" and path == "/1001/calendars/":
            return httpx.Response(
                207,
                text=(
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">'
                    '<d:response><d:href>/1001/calendars/personal/</d:href><d:propstat><d:prop>'
                    "<d:displayname>개인</d:displayname>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                    '<c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set>'
                    "<a:calendar-color>#1BADF8FF</a:calendar-color>"
                    "</d:prop></d:propstat></d:response>"
                    '<d:response><d:href>/1001/calendars/church/</d:href><d:propstat><d:prop>'
                    "<d:displayname>교회</d:displayname>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                    '<c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set>'
                    "<a:calendar-color>#FF9500FF</a:calendar-color>"
                    "</d:prop></d:propstat></d:response>"
                    '<d:response><d:href>/1001/calendars/reminders/</d:href><d:propstat><d:prop>'
                    "<d:displayname>할일목록</d:displayname>"
                    "<d:resourcetype><d:collection/><c:calendar/></d:resourcetype>"
                    '<c:supported-calendar-component-set><c:comp name="VTODO"/></c:supported-calendar-component-set>'
                    "</d:prop></d:propstat></d:response>"
                    "</d:multistatus>"
                ),
            )
        if request.method == "REPORT" and path == "/1001/calendars/personal/":
            ics = (
                "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:p-1\r\n"
                f"DTSTART:{today_str}T213000\r\nDTEND:{today_str}T223000\r\n"
                "SUMMARY:홈랩 정리\r\nEND:VEVENT\r\nEND:VCALENDAR"
            )
            return httpx.Response(
                207,
                text=(
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    f"<d:response><d:propstat><d:prop><c:calendar-data>{ics}</c:calendar-data></d:prop></d:propstat></d:response>"
                    "</d:multistatus>"
                ),
            )
        if request.method == "REPORT" and path == "/1001/calendars/church/":
            ics = (
                "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:c-1\r\n"
                f"DTSTART:{next_day_str}T110000\r\nDTEND:{next_day_str}T123000\r\n"
                "SUMMARY:주일 모임\r\nEND:VEVENT\r\nEND:VCALENDAR"
            )
            return httpx.Response(
                207,
                text=(
                    '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    f"<d:response><d:propstat><d:prop><c:calendar-data>{ics}</c:calendar-data></d:prop></d:propstat></d:response>"
                    "</d:multistatus>"
                ),
            )
        return httpx.Response(404)

    cal_cfg = CalendarConfig(
        caldav=CalDavConfig(
            enabled=True,
            url="https://caldav.icloud.com",
            username="user@icloud.com",
            app_password="abcd-efgh-ijkl-mnop",
        ),
        upcoming_days=7,
    )
    svc = CalendarService(cal_cfg, tmp_path / "cal.ics")
    today = await svc.refresh(force=True, transport=httpx.MockTransport(caldav_handler))
    upcoming = svc.get_upcoming_events()

    assert len(today) == 1
    assert today[0].title == "홈랩 정리"
    assert today[0].calendarName == "개인"
    assert today[0].color == "#1BADF8"

    assert len(upcoming) == 2
    assert {e.calendarName for e in upcoming} == {"개인", "교회"}
    church_evt = next(e for e in upcoming if e.calendarName == "교회")
    assert church_evt.color == "#FF9500"
    assert len(svc.get_preview_events(limit=3)) == 2


def test_windows_shutdown_not_configured_and_success(tmp_path: Path) -> None:
    cfg_empty = _make_test_config(tmp_path)
    app_empty = create_app(cfg_empty, enable_scheduler=False)
    with TestClient(app_empty) as client:
        res = client.post("/api/power/shutdown")
        assert res.status_code == 400
        assert res.json()["code"] == "SHUTDOWN_NOT_CONFIGURED"

    called: list[tuple[str, str]] = []

    def wol_handler(request: httpx.Request) -> httpx.Response:
        called.append((request.method, str(request.url)))
        return httpx.Response(200, json={"ok": True})

    cfg = _make_test_config(tmp_path)
    cfg.windows.shutdown_url = "https://wol.example.com/pc/off?token=demo"
    app = create_app(cfg, enable_scheduler=False, wol_transport=httpx.MockTransport(wol_handler))
    with TestClient(app) as client:
        res = client.post("/api/power/shutdown")
        assert res.status_code == 200
        assert res.json()["state"] == "OFFLINE"
        assert called == [("GET", "https://wol.example.com/pc/off?token=demo")]
