from __future__ import annotations

import asyncio
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
import icalendar
import recurring_ical_events

from ..config import CalDavConfig, CalendarConfig, CalendarSourceConfig
from ..schemas import ScheduleEvent

_NS_DAV = "DAV:"
_NS_CALDAV = "urn:ietf:params:xml:ns:caldav"
_NS_APPLE = "http://apple.com/ns/ical/"

_PROPFIND_PRINCIPAL_XML = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:">
  <d:prop>
    <d:current-user-principal/>
  </d:prop>
</d:propfind>"""

_PROPFIND_HOME_XML = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
  <d:prop>
    <c:calendar-home-set/>
  </d:prop>
</d:propfind>"""

_PROPFIND_CALENDARS_XML = """<?xml version="1.0" encoding="utf-8"?>
<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">
  <d:prop>
    <d:displayname/>
    <d:resourcetype/>
    <c:supported-calendar-component-set/>
    <a:calendar-color/>
  </d:prop>
</d:propfind>"""


def normalize_ics_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("webcal://"):
        return "https://" + url[len("webcal://") :]
    if url.startswith("webcals://"):
        return "https://" + url[len("webcals://") :]
    return url


def _normalize_color(raw: str | None) -> str:
    if not raw:
        return "#3182F6"
    color = raw.strip()
    if color.startswith("#") and len(color) == 9:
        # Apple #RRGGBBAA -> #RRGGBB
        return color[:7]
    if color.startswith("#") and len(color) in (4, 7):
        return color
    return "#3182F6"


@dataclass
class _DiscoveredCalendar:
    name: str
    url: str
    color: str


def _parse_first_href(xml_text: str, prop_ns: str, prop_local: str) -> str | None:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    prop = root.find(f".//{{{prop_ns}}}{prop_local}")
    if prop is None:
        return None
    href = prop.find(f".//{{{_NS_DAV}}}href")
    if href is not None and href.text:
        return href.text.strip()
    return None


def _parse_calendar_list(xml_text: str, home_url: str, cfg: CalDavConfig) -> list[_DiscoveredCalendar]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    include_set = {x.strip().lower() for x in cfg.include_calendars if x.strip()}
    exclude_set = {x.strip().lower() for x in cfg.exclude_calendars if x.strip()}

    discovered: list[_DiscoveredCalendar] = []
    seen_urls: set[str] = set()

    for resp in root.findall(f".//{{{_NS_DAV}}}response"):
        href_el = resp.find(f"{{{_NS_DAV}}}href")
        if href_el is None or not href_el.text:
            continue
        cal_url = urljoin(home_url, href_el.text.strip())
        if cal_url.rstrip("/") == home_url.rstrip("/") or cal_url in seen_urls:
            continue

        # resourcetype에 <c:calendar/>가 있는지 확인
        res_type = resp.find(f".//{{{_NS_DAV}}}resourcetype")
        if res_type is None or res_type.find(f"{{{_NS_CALDAV}}}calendar") is None:
            continue

        # supported-calendar-component-set이 존재하면 VEVENT 지원 캘린더만 선택 (VTODO 미리알림 제외)
        comp_set = resp.find(f".//{{{_NS_CALDAV}}}supported-calendar-component-set")
        if comp_set is not None:
            comps = [
                (c.attrib.get("name") or "").upper()
                for c in comp_set.findall(f"{{{_NS_CALDAV}}}comp")
            ]
            if comps and "VEVENT" not in comps:
                continue

        name_el = resp.find(f".//{{{_NS_DAV}}}displayname")
        name = (name_el.text or "").strip() if name_el is not None else ""
        if not name:
            continue

        name_lower = name.lower()
        if include_set and name_lower not in include_set:
            continue
        if name_lower in exclude_set:
            continue

        color_el = resp.find(f".//{{{_NS_APPLE}}}calendar-color")
        color = _normalize_color(color_el.text if color_el is not None else None)

        seen_urls.add(cal_url)
        discovered.append(_DiscoveredCalendar(name=name, url=cal_url, color=color))

    return discovered


def _extract_calendar_data_blocks(xml_text: str) -> list[bytes]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    blocks: list[bytes] = []
    for data_el in root.findall(f".//{{{_NS_CALDAV}}}calendar-data"):
        if data_el.text and data_el.text.strip():
            blocks.append(data_el.text.strip().encode("utf-8"))
    return blocks


class CalendarService:
    """Apple iCloud CalDAV 및 다중 iCal(.ics / webcal://) 읽기 전용 7일 일정 동기화기."""

    def __init__(self, cfg: CalendarConfig, cache_path: str | Path) -> None:
        self._cfg = cfg
        self._cache_path = Path(cache_path)
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._caldav_cache_path = self._cache_path.with_name("caldav_cache.json")
        self._tz = ZoneInfo(cfg.timezone)
        self._today_events: list[ScheduleEvent] = []
        self._upcoming_events: list[ScheduleEvent] = []
        self._last_sync_at: datetime | None = None

    def _resolved_sources(self) -> list[CalendarSourceConfig]:
        sources: list[CalendarSourceConfig] = []
        seen_urls: set[str] = set()

        for src in self._cfg.sources:
            norm = normalize_ics_url(src.url)
            if norm and norm not in seen_urls:
                seen_urls.add(norm)
                sources.append(CalendarSourceConfig(name=src.name, url=norm, color=src.color))

        if self._cfg.ics_url:
            norm = normalize_ics_url(self._cfg.ics_url)
            if norm and norm not in seen_urls:
                seen_urls.add(norm)
                sources.append(CalendarSourceConfig(name="일정", url=norm, color="#3182F6"))

        return sources

    def _is_caldav_enabled(self) -> bool:
        c = self._cfg.caldav
        return bool(c.enabled and c.url.strip() and c.username.strip() and c.app_password.strip())

    def get_today_events(self) -> list[ScheduleEvent]:
        return list(self._today_events)

    def get_upcoming_events(self) -> list[ScheduleEvent]:
        return list(self._upcoming_events)

    def get_preview_events(self, limit: int = 3) -> list[ScheduleEvent]:
        """대시보드 카드용 일정 미리보기: 오늘 일정 우선, 없으면 향후 7일 내 가까운 일정 반환."""
        return list(self._upcoming_events[:limit])

    def _source_cache_file(self, idx: int) -> Path:
        if idx == 0:
            return self._cache_path
        return self._cache_path.with_name(f"{self._cache_path.stem}_{idx}{self._cache_path.suffix}")

    async def refresh(
        self,
        *,
        force: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> list[ScheduleEvent]:
        now_tz = datetime.now(self._tz)
        if (
            not force
            and self._last_sync_at is not None
            and (now_tz - self._last_sync_at) < timedelta(minutes=self._cfg.refresh_minutes)
        ):
            return self.get_today_events()

        sources = self._resolved_sources()
        caldav_on = self._is_caldav_enabled()
        if not sources and not caldav_on:
            self._today_events = []
            self._upcoming_events = []
            self._last_sync_at = now_tz
            return []

        all_upcoming: list[ScheduleEvent] = []

        # 1) Apple iCloud CalDAV (모든 캘린더 일괄 동기화)
        if caldav_on:
            caldav_events = await self._fetch_caldav_events(now_tz, transport=transport)
            all_upcoming.extend(caldav_events)

        # 2) 추가 외부 .ics / webcal:// 소스 동기화
        if sources:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=2.0, read=4.0, write=1.0, pool=1.0),
                follow_redirects=True,
                transport=transport,
            ) as client:
                for idx, src in enumerate(sources):
                    cache_file = self._source_cache_file(idx)
                    ics_bytes: bytes | None = None
                    try:
                        resp = await client.get(src.url)
                        if resp.status_code == 200 and resp.content:
                            ics_bytes = resp.content
                            cache_file.write_bytes(ics_bytes)
                    except Exception:
                        ics_bytes = None

                    if ics_bytes is None and cache_file.exists():
                        try:
                            ics_bytes = cache_file.read_bytes()
                        except OSError:
                            ics_bytes = None

                    if ics_bytes:
                        parsed = await asyncio.to_thread(
                            self._parse_upcoming_events,
                            ics_bytes,
                            now_tz,
                            self._cfg.upcoming_days,
                            src.name,
                            src.color,
                        )
                        all_upcoming.extend(parsed)

        # 중복 ID 제거 및 날짜·시간순 정렬
        deduped: dict[str, ScheduleEvent] = {}
        for evt in all_upcoming:
            deduped[evt.id] = evt
        sorted_events = sorted(
            deduped.values(),
            key=lambda e: (e.startAt.date(), not e.isAllDay, e.startAt),
        )

        day_start = now_tz.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        self._upcoming_events = sorted_events
        self._today_events = [
            evt for evt in sorted_events if day_start <= evt.startAt < day_end
        ][:3]
        self._last_sync_at = now_tz
        return self.get_today_events()

    async def _fetch_caldav_events(
        self,
        now_tz: datetime,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> list[ScheduleEvent]:
        c = self._cfg.caldav
        base_url = c.url.strip().rstrip("/") + "/"
        auth = httpx.BasicAuth(c.username.strip(), c.app_password.strip())
        xml_headers = {"Content-Type": "application/xml; charset=utf-8"}

        try:
            async with httpx.AsyncClient(
                auth=auth,
                timeout=httpx.Timeout(connect=3.0, read=10.0, write=2.0, pool=2.0),
                follow_redirects=True,
                transport=transport,
            ) as client:
                # Step 1: current-user-principal 조회
                r1 = await client.request(
                    "PROPFIND",
                    base_url,
                    headers={**xml_headers, "Depth": "0"},
                    content=_PROPFIND_PRINCIPAL_XML.encode("utf-8"),
                )
                if r1.status_code not in (200, 207):
                    return self._load_caldav_cache(now_tz)

                principal_href = _parse_first_href(r1.text, _NS_DAV, "current-user-principal")
                if not principal_href:
                    return self._load_caldav_cache(now_tz)
                principal_url = urljoin(str(r1.url), principal_href)

                # Step 2: calendar-home-set 조회 (iCloud 리전 서버 pXX-caldav URL 획득)
                r2 = await client.request(
                    "PROPFIND",
                    principal_url,
                    headers={**xml_headers, "Depth": "0"},
                    content=_PROPFIND_HOME_XML.encode("utf-8"),
                )
                if r2.status_code not in (200, 207):
                    return self._load_caldav_cache(now_tz)

                home_href = _parse_first_href(r2.text, _NS_CALDAV, "calendar-home-set")
                if not home_href:
                    return self._load_caldav_cache(now_tz)
                home_url = urljoin(str(r2.url), home_href)

                # Step 3: 사용자 캘린더 목록 및 색상 조회
                r3 = await client.request(
                    "PROPFIND",
                    home_url,
                    headers={**xml_headers, "Depth": "1"},
                    content=_PROPFIND_CALENDARS_XML.encode("utf-8"),
                )
                if r3.status_code not in (200, 207):
                    return self._load_caldav_cache(now_tz)

                calendars = _parse_calendar_list(r3.text, str(r3.url), c)
                if not calendars:
                    self._save_caldav_cache([])
                    return []

                # Step 4: 각 캘린더의 오늘~향후 N일 VEVENT를 병렬 REPORT 쿼리
                day_start = now_tz.replace(hour=0, minute=0, second=0, microsecond=0)
                query_start_utc = (day_start - timedelta(days=1)).astimezone(timezone.utc)
                query_end_utc = (
                    day_start + timedelta(days=max(1, self._cfg.upcoming_days) + 1)
                ).astimezone(timezone.utc)

                report_xml = (
                    '<?xml version="1.0" encoding="utf-8"?>'
                    '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                    "<d:prop><d:getetag/><c:calendar-data/></d:prop>"
                    "<c:filter>"
                    '<c:comp-filter name="VCALENDAR">'
                    '<c:comp-filter name="VEVENT">'
                    f'<c:time-range start="{query_start_utc.strftime("%Y%m%dT%H%M%SZ")}" '
                    f'end="{query_end_utc.strftime("%Y%m%dT%H%M%SZ")}"/>'
                    "</c:comp-filter>"
                    "</c:comp-filter>"
                    "</c:filter>"
                    "</c:calendar-query>"
                ).encode("utf-8")

                async def query_one(cal_info: _DiscoveredCalendar) -> list[ScheduleEvent]:
                    resp = await client.request(
                        "REPORT",
                        cal_info.url,
                        headers={**xml_headers, "Depth": "1"},
                        content=report_xml,
                    )
                    if resp.status_code not in (200, 207):
                        return []
                    ics_blocks = _extract_calendar_data_blocks(resp.text)
                    events_for_cal: list[ScheduleEvent] = []
                    for block in ics_blocks:
                        parsed = await asyncio.to_thread(
                            self._parse_upcoming_events,
                            block,
                            now_tz,
                            self._cfg.upcoming_days,
                            cal_info.name,
                            cal_info.color,
                        )
                        events_for_cal.extend(parsed)
                    return events_for_cal

                per_cal_results = await asyncio.gather(
                    *(query_one(cal_info) for cal_info in calendars),
                    return_exceptions=True,
                )
                merged: list[ScheduleEvent] = []
                for res in per_cal_results:
                    if isinstance(res, list):
                        merged.extend(res)

                self._save_caldav_cache(merged)
                return merged
        except Exception:
            return self._load_caldav_cache(now_tz)

    def _save_caldav_cache(self, events: list[ScheduleEvent]) -> None:
        try:
            payload = [e.model_dump(mode="json") for e in events]
            self._caldav_cache_path.write_text(
                json.dumps(payload, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _load_caldav_cache(self, now_tz: datetime) -> list[ScheduleEvent]:
        if not self._caldav_cache_path.exists():
            return []
        try:
            raw = json.loads(self._caldav_cache_path.read_text(encoding="utf-8"))
            day_start = now_tz.replace(hour=0, minute=0, second=0, microsecond=0)
            range_end = day_start + timedelta(days=max(1, self._cfg.upcoming_days))
            loaded: list[ScheduleEvent] = []
            for item in raw:
                evt = ScheduleEvent.model_validate(item)
                if day_start <= evt.startAt < range_end:
                    loaded.append(evt)
            return loaded
        except Exception:
            return []

    def _parse_upcoming_events(
        self,
        ics_bytes: bytes,
        now_tz: datetime,
        upcoming_days: int,
        calendar_name: str,
        color: str,
    ) -> list[ScheduleEvent]:
        try:
            cal = icalendar.Calendar.from_ical(ics_bytes)
        except Exception:
            return []

        range_start = now_tz.replace(hour=0, minute=0, second=0, microsecond=0)
        range_end = range_start + timedelta(days=max(1, upcoming_days))

        try:
            occurring = recurring_ical_events.of(cal).between(range_start, range_end)
        except Exception:
            return []

        parsed: list[ScheduleEvent] = []
        for idx, comp in enumerate(occurring):
            summary = str(comp.get("SUMMARY", "제목 없는 일정")).strip() or "제목 없는 일정"
            uid = str(comp.get("UID", f"evt-{idx}"))
            dtstart_prop = comp.get("DTSTART")
            if dtstart_prop is None:
                continue

            raw_start = dtstart_prop.dt
            dtend_prop = comp.get("DTEND")
            raw_end = dtend_prop.dt if dtend_prop is not None else None

            if isinstance(raw_start, datetime):
                start_dt = (
                    raw_start.astimezone(self._tz)
                    if raw_start.tzinfo
                    else raw_start.replace(tzinfo=self._tz)
                )
                end_dt = None
                if isinstance(raw_end, datetime):
                    end_dt = (
                        raw_end.astimezone(self._tz)
                        if raw_end.tzinfo
                        else raw_end.replace(tzinfo=self._tz)
                    )
                is_all_day = False
            else:
                start_dt = datetime.combine(raw_start, datetime.min.time(), tzinfo=self._tz)
                end_dt = None
                is_all_day = True

            parsed.append(
                ScheduleEvent(
                    id=f"{calendar_name}-{uid}-{start_dt.isoformat()}",
                    title=summary,
                    startAt=start_dt,
                    endAt=end_dt,
                    isAllDay=is_all_day,
                    calendarName=calendar_name,
                    color=color,
                )
            )

        return parsed
