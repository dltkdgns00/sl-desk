from __future__ import annotations

import hmac

from fastapi import APIRouter, HTTPException, Request, Response

from ..schemas import AuthSessionStatus, PinVerifyRequest
from ..security import SESSION_COOKIE_NAME, is_authenticated, make_session_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/session", response_model=AuthSessionStatus)
async def get_session_status(request: Request):
    cfg = request.app.state.ctx.cfg.security
    return AuthSessionStatus(
        pinRequired=bool(cfg.device_pin),
        authenticated=is_authenticated(request, cfg),
    )


@router.post("/verify-pin", response_model=AuthSessionStatus)
async def verify_pin(body: PinVerifyRequest, request: Request, response: Response):
    cfg = request.app.state.ctx.cfg.security
    if not cfg.device_pin:
        return AuthSessionStatus(pinRequired=False, authenticated=True)

    if not hmac.compare_digest(body.pin, cfg.device_pin):
        raise HTTPException(status_code=401, detail="PIN 번호가 일치하지 않습니다.")

    token = make_session_token(cfg.device_pin, cfg.session_secret)
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=31536000,
        httponly=True,
        secure=is_https,
        samesite="strict",
        path="/",
    )
    return AuthSessionStatus(pinRequired=True, authenticated=True)
