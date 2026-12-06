#!/usr/bin/env bash
set -euo pipefail

# 모든 워크스페이스에서 Antigravity 턴 종료 시 자동으로 sl-desk AI 사용량을 푸시하도록
# 글로벌 ~/.gemini/config/hooks.json 에 Stop Hook을 안전하게 병합 등록합니다.

HOOK_TARGET="$HOME/.gemini/config/hooks.json"
SCRIPT_PATH="$(cd "$(dirname "$0")" && pwd)/agy_quota_sync.py"

mkdir -p "$(dirname "$HOOK_TARGET")"

python3 - "$HOOK_TARGET" "$SCRIPT_PATH" <<'PY'
import json
import sys
from pathlib import Path

target = Path(sys.argv[1])
script = sys.argv[2]

data = {}
if target.exists():
    try:
        loaded = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        pass

data["sl-desk-quota-sync"] = {
    "Stop": [
        {
            "type": "command",
            "command": f"python3 {script}",
            "timeout": 3,
        }
    ]
}

target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"글로벌 Stop Hook 등록 완료: {target}")
PY
