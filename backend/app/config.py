from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

MonitorSourceId = Literal["dp", "hdmi1", "hdmi2"]


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8080
    timezone: str = "Asia/Seoul"


class SecurityConfig(BaseModel):
    allowed_cidrs: list[str] = Field(
        default_factory=lambda: [
            "127.0.0.1/32",
            "::1/128",
            "192.168.1.0/24",
            "10.10.0.0/24",
        ]
    )
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    device_pin: str = ""
    session_secret: str = "sl-desk-local-session-key"


class MonitorInputConfig(BaseModel):
    id: MonitorSourceId
    label: str
    sublabel: str
    vcp_value: int


class MonitorConfig(BaseModel):
    model: str = "LG 32UN650"
    host: str = "192.168.1.10"
    port: int = 55777
    name_like: str = "LG"
    connect_timeout_sec: float = 0.8
    read_timeout_sec: float = 0.7
    debounce_sec: float = 1.5
    macro_windows_input: MonitorSourceId = "dp"
    inputs: list[MonitorInputConfig] = Field(
        default_factory=lambda: [
            MonitorInputConfig(id="dp", label="Windows", sublabel="DP", vcp_value=208),
            MonitorInputConfig(id="hdmi2", label="MacBook", sublabel="HDMI 2", vcp_value=145),
            MonitorInputConfig(id="hdmi1", label="AUX", sublabel="HDMI 1", vcp_value=144),
        ]
    )


class WindowsConfig(BaseModel):
    host: str = "192.168.1.11"
    mac: str = "AA:BB:CC:DD:EE:FF"
    broadcast_ip: str = "192.168.1.255"
    wol_port: int = 9
    legacy_flask_wol_url: str = ""
    shutdown_url: str = ""
    tcp_probe_ports: list[int] = Field(default_factory=lambda: [445, 135, 3389])
    boost_poll_sec: int = 3
    boost_duration_sec: int = 60


class NodeConfig(BaseModel):
    id: str
    name: str
    host: str
    tcp_ports: list[int] = Field(default_factory=list)
    is_local: bool = False


class AIProviderConfig(BaseModel):
    provider_id: str
    display_name: str
    window_hours: float = 5.0
    token_budget: int = 800000


class CalendarSourceConfig(BaseModel):
    name: str = "Apple"
    url: str
    color: str = "#3182F6"


class CalDavConfig(BaseModel):
    enabled: bool = False
    url: str = "https://caldav.icloud.com"
    username: str = ""
    app_password: str = ""
    include_calendars: list[str] = Field(default_factory=list)
    exclude_calendars: list[str] = Field(default_factory=lambda: ["Tasks", "Reminders", "미리 알림"])


class CalendarConfig(BaseModel):
    ics_url: str = ""
    sources: list[CalendarSourceConfig] = Field(default_factory=list)
    caldav: CalDavConfig = Field(default_factory=CalDavConfig)
    refresh_minutes: int = 15
    upcoming_days: int = 7
    timezone: str = "Asia/Seoul"


class HomebridgeConfig(BaseModel):
    enabled: bool = False
    base_url: str = "http://192.168.1.15:8581"
    username: str = ""
    password: str = ""
    accessory_name: str = "방 불"
    unique_id: str = ""
    label: str = "방 불"
    timeout_sec: float = 1.5


class StorageConfig(BaseModel):
    db_path: str = "./data/sldesk.db"
    ics_cache_path: str = "./data/calendar_cache.ics"


class AppConfig(BaseModel):
    server: ServerConfig = Field(default_factory=ServerConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    monitor: MonitorConfig = Field(default_factory=MonitorConfig)
    windows: WindowsConfig = Field(default_factory=WindowsConfig)
    nodes: list[NodeConfig] = Field(
        default_factory=lambda: [
            NodeConfig(id="host", name="homelab-host", host="192.168.1.20", tcp_ports=[22]),
            NodeConfig(id="rpi", name="rpi-hub", host="192.168.1.15", tcp_ports=[22]),
            NodeConfig(id="vpn", name="vpn-gw", host="10.10.0.1"),
            NodeConfig(id="windows", name="Windows PC", host="192.168.1.11", tcp_ports=[445, 135, 3389]),
        ]
    )
    ai_providers: list[AIProviderConfig] = Field(
        default_factory=lambda: [
            AIProviderConfig(
                provider_id="agy-gemini",
                display_name="Gemini",
                window_hours=5.0,
                token_budget=5350000,
            ),
            AIProviderConfig(
                provider_id="agy-claude",
                display_name="Claude · GPT",
                window_hours=5.0,
                token_budget=2700000,
            ),
        ]
    )
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    homebridge: HomebridgeConfig = Field(default_factory=HomebridgeConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)


def load_config(config_path: str | Path | None = None) -> AppConfig:
    """YAML 설정 파일과 환경변수를 병합하여 애플리케이션 설정을 로드합니다."""
    base_dir = Path(__file__).resolve().parent.parent
    env_path = os.getenv("SLDESK_CONFIG")
    target_path = Path(config_path) if config_path else (Path(env_path) if env_path else base_dir / "config.yaml")

    raw_data: dict = {}
    if target_path.exists():
        with target_path.open("r", encoding="utf-8") as fp:
            loaded = yaml.safe_load(fp)
            if isinstance(loaded, dict):
                raw_data = loaded

    cfg = AppConfig.model_validate(raw_data)

    # 주요 환경변수 오버라이드 지원
    if os.getenv("SLDESK_DB_PATH"):
        cfg.storage.db_path = os.environ["SLDESK_DB_PATH"]
    if os.getenv("SLDESK_ICS_CACHE_PATH"):
        cfg.storage.ics_cache_path = os.environ["SLDESK_ICS_CACHE_PATH"]
    if os.getenv("SLDESK_DEVICE_PIN") is not None:
        cfg.security.device_pin = os.environ["SLDESK_DEVICE_PIN"]
    if os.getenv("SLDESK_ICS_URL") is not None:
        cfg.calendar.ics_url = os.environ["SLDESK_ICS_URL"]
    if os.getenv("SLDESK_HB_USERNAME") is not None:
        cfg.homebridge.username = os.environ["SLDESK_HB_USERNAME"]
    if os.getenv("SLDESK_HB_PASSWORD") is not None:
        cfg.homebridge.password = os.environ["SLDESK_HB_PASSWORD"]
    if os.getenv("SLDESK_ICLOUD_USER") is not None:
        cfg.calendar.caldav.username = os.environ["SLDESK_ICLOUD_USER"]
    if os.getenv("SLDESK_ICLOUD_APP_PASSWORD") is not None:
        cfg.calendar.caldav.app_password = os.environ["SLDESK_ICLOUD_APP_PASSWORD"]
    if os.getenv("SLDESK_WINDOWS_SHUTDOWN_URL") is not None:
        cfg.windows.shutdown_url = os.environ["SLDESK_WINDOWS_SHUTDOWN_URL"]

    # 상대 저장소 경로를 backend 루트 기준 절대 경로로 정규화
    db_p = Path(cfg.storage.db_path)
    if not db_p.is_absolute():
        cfg.storage.db_path = str((base_dir / db_p).resolve())

    ics_p = Path(cfg.storage.ics_cache_path)
    if not ics_p.is_absolute():
        cfg.storage.ics_cache_path = str((base_dir / ics_p).resolve())

    return cfg
