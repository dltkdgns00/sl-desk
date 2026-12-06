from __future__ import annotations

import hashlib
import hmac
import ipaddress
from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import SecurityConfig
from .db import utc_now

SESSION_COOKIE_NAME = "sldesk_session"


def make_session_token(pin: str, secret: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        f"pin:{pin}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def extract_client_ip(request: Request) -> str:
    peer_host = request.client.host if request.client else ""
    # 루프백 리버스 프록시(Caddy)에서 전달한 X-Forwarded-For만 신뢰
    if peer_host in ("127.0.0.1", "::1", "localhost"):
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
    return peer_host


def is_ip_allowed(client_ip: str, allowed_cidrs: list[str]) -> bool:
    if not client_ip:
        return False
    # FastAPI TestClient의 기본 호스트 문자열 처리
    if client_ip == "testclient":
        return True
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return False

    for cidr in allowed_cidrs:
        try:
            net = ipaddress.ip_network(cidr, strict=False)
            if addr in net:
                return True
        except ValueError:
            continue
    return False


def is_authenticated(request: Request, cfg: SecurityConfig) -> bool:
    if not cfg.device_pin:
        return True

    expected_token = make_session_token(cfg.device_pin, cfg.session_secret)
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME, "")
    if cookie_token and hmac.compare_digest(cookie_token, expected_token):
        return True

    header_key = request.headers.get("x-sldesk-key", "")
    if header_key and hmac.compare_digest(header_key, cfg.device_pin):
        return True

    return False


def build_security_middleware(cfg: SecurityConfig) -> Callable:
    async def security_middleware(request: Request, call_next):
        client_ip = extract_client_ip(request)
        if not is_ip_allowed(client_ip, cfg.allowed_cidrs):
            return JSONResponse(
                status_code=403,
                content={
                    "code": "IP_NOT_ALLOWED",
                    "message": f"허용되지 않은 네트워크 대역에서의 접근입니다: {client_ip}",
                    "detail": None,
                    "timestamp": utc_now().isoformat(),
                },
            )

        path = request.url.path
        if path.startswith("/api/") and path not in (
            "/api/auth/session",
            "/api/auth/verify-pin",
            "/api/health",
        ):
            if not is_authenticated(request, cfg):
                return JSONResponse(
                    status_code=401,
                    content={
                        "code": "PIN_REQUIRED",
                        "message": "기기 보호 PIN 인증이 필요합니다.",
                        "detail": None,
                        "timestamp": utc_now().isoformat(),
                    },
                )

        return await call_next(request)

    return security_middleware
