#!/usr/bin/env bash
set -euo pipefail

# 홈랩 호스트 서버의 ~/workspace/sl-desk 에서 tmux 세션으로 단일 프로세스 서버 실행
APP_DIR="${SLDESK_APP_DIR:-$HOME/workspace/sl-desk}"
SESSION_NAME="sl-desk"
LOG_FILE="$APP_DIR/backend/data/sl-desk.log"

mkdir -p "$APP_DIR/backend/data"

if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
  echo "기존 tmux 세션($SESSION_NAME)이 실행 중입니다. 재시작하려면 먼저 'tmux kill-session -t $SESSION_NAME'을 실행하세요."
  exit 0
fi

# 프로세스 비정상 종료 시 2초 후 자동 재시작되는 래퍼 루프
CMD="cd '$APP_DIR/backend' && while true; do \
  echo \"[\$(date '+%Y-%m-%d %H:%M:%S')] sl-desk 서버 시작...\"; \
  '$APP_DIR/backend/.venv/bin/uvicorn' app.main:app --host 0.0.0.0 --port 8080 --workers 1 2>&1 | tee -a '$LOG_FILE'; \
  echo \"[\$(date '+%Y-%m-%d %H:%M:%S')] 비정상 종료 감지. 2초 후 재기동합니다...\"; \
  sleep 2; \
done"

tmux new-session -d -s "$SESSION_NAME" "bash -lc \"$CMD\""
echo "tmux 세션 '$SESSION_NAME'이 백그라운드에서 시작되었습니다."
echo "로그 보기: tmux attach -t $SESSION_NAME (나갈 때: Ctrl+B 누른 뒤 D)"
