from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Request

from ..db import utc_now
from ..schemas import AIProviderUsage, AITelemetryRequest, AIUsageUpdateRequest

router = APIRouter(prefix="/api/ai", tags=["ai"])


def _format_metrics_label(turns: int | None, output_tokens: int | None) -> str | None:
    if turns is None and output_tokens is None:
        return None
    if turns == 0 and (output_tokens is None or output_tokens == 0):
        return None
    parts: list[str] = []
    if turns is not None:
        parts.append(f"{turns}턴")
    if output_tokens is not None:
        if output_tokens >= 1000:
            parts.append(f"출력 {output_tokens / 1000:.1f}k")
        else:
            parts.append(f"출력 {output_tokens}")
    return " · ".join(parts)


@router.get("/usage", response_model=list[AIProviderUsage])
async def get_ai_usage(request: Request):
    ctx = request.app.state.ctx
    return ctx.db.list_ai_providers()


@router.post("/usage", response_model=AIProviderUsage)
async def update_ai_usage_manual(body: AIUsageUpdateRequest, request: Request):
    ctx = request.app.state.ctx
    reset_at = (
        utc_now() + timedelta(minutes=body.resetInMinutes)
        if body.resetInMinutes is not None
        else None
    )
    return ctx.db.upsert_ai_usage(
        provider_id=body.providerId,
        used_percent=body.usedPercent,
        reset_at=reset_at,
        source_type="manual",
        remaining_label=body.remainingLabel,
        preserve_metrics_if_none=True,
    )


@router.post("/telemetry", response_model=AIProviderUsage, status_code=202)
async def ingest_ai_telemetry(body: AITelemetryRequest, request: Request):
    ctx = request.app.state.ctx
    token_budget, manual_offset = ctx.db.get_ai_provider_meta(body.providerId)

    manual_override: float | None = None
    if body.usedPercent is not None:
        auto_used = body.usedPercent
        manual_override = 0.0
    elif body.remainingFraction is not None:
        auto_used = (1.0 - body.remainingFraction) * 100.0
        manual_override = 0.0
    elif body.tokensRemaining is not None and body.tokensLimit:
        used_ratio = 1.0 - (body.tokensRemaining / body.tokensLimit)
        auto_used = max(0.0, min(100.0, used_ratio * 100.0))
        manual_override = 0.0
    elif body.weightedTokens is not None:
        if body.weightedTokens == 0 and (body.turns is None or body.turns == 0):
            auto_used = 0.0
            manual_override = 0.0
        else:
            auto_used = max(0.0, min(100.0, (body.weightedTokens / max(1, token_budget)) * 100.0))
    else:
        auto_used = 0.0

    effective_offset = manual_override if manual_override is not None else manual_offset
    used_pct = max(0.0, min(100.0, auto_used + effective_offset))

    reset_at = body.resetAt
    if reset_at is None and body.resetInMinutes is not None:
        reset_at = utc_now() + timedelta(minutes=body.resetInMinutes)

    metrics_label = body.metricsLabel or _format_metrics_label(body.turns, body.outputTokens)

    return ctx.db.upsert_ai_usage(
        provider_id=body.providerId,
        used_percent=used_pct,
        reset_at=reset_at,
        source_type="telemetry",
        auto_used_percent=auto_used,
        manual_offset_percent=effective_offset,
        metrics_label=metrics_label,
    )
