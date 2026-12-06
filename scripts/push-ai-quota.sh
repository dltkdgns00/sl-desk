#!/usr/bin/env bash
set -euo pipefail

# 사용법: ./scripts/push-ai-quota.sh <사용률_퍼센트> [리셋까지_남은_분] [공급자_ID]
# 예시:   ./scripts/push-ai-quota.sh 64 200 antigravity-main

USED_PERCENT="${1:?사용률(0~100)을 입력하세요. 예: ./scripts/push-ai-quota.sh 64 200}"
RESET_MINUTES="${2:-}"
PROVIDER_ID="${3:-antigravity-main}"
ENDPOINT="${SLDESK_URL:-http://127.0.0.1:8080}/api/ai/telemetry"
API_KEY="${SLDESK_KEY:-}"

if [ -n "$RESET_MINUTES" ]; then
  PAYLOAD=$(printf '{"providerId":"%s","usedPercent":%s,"resetInMinutes":%s}' "$PROVIDER_ID" "$USED_PERCENT" "$RESET_MINUTES")
else
  PAYLOAD=$(printf '{"providerId":"%s","usedPercent":%s}' "$PROVIDER_ID" "$USED_PERCENT")
fi

if [ -n "$API_KEY" ]; then
  curl -fsS -X POST "$ENDPOINT" \
    -H "Content-Type: application/json" \
    -H "X-SLDesk-Key: $API_KEY" \
    -d "$PAYLOAD"
else
  curl -fsS -X POST "$ENDPOINT" \
    -H "Content-Type: application/json" \
    -d "$PAYLOAD"
fi
echo ""
