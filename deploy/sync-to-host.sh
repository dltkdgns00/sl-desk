#!/usr/bin/env bash
set -euo pipefail

# MacBook 로컬에서 빌드 후 호스트 서버의 ~/workspace/sl-desk 로 원클릭 동기화
# 사용법: ./deploy/sync-to-host.sh [ssh_target]
# 예시:   ./deploy/sync-to-host.sh user@192.168.1.20
TARGET_HOST="${1:-user@192.168.1.20}"
REMOTE_DIR="~/workspace/sl-desk"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "[1/3] 로컬 프론트엔드 PWA 프로덕션 빌드..."
(cd "$ROOT_DIR/frontend" && ./node_modules/.bin/tsc -b && ./node_modules/.bin/vite build)

echo "[2/3] 원격 디렉토리 생성 ($TARGET_HOST:$REMOTE_DIR)..."
ssh "$TARGET_HOST" "mkdir -p $REMOTE_DIR/backend/data"

echo "[3/3] rsync 파일 동기화 (.venv, node_modules, config.yaml, DB 보존)..."
rsync -avz --delete \
  --exclude '.git' \
  --exclude 'backend/.venv' \
  --exclude 'backend/data' \
  --exclude 'backend/config.yaml' \
  --exclude 'backend/.pytest_cache' \
  --exclude 'backend/__pycache__' \
  --exclude 'frontend/node_modules' \
  --exclude '.pnpm-store' \
  "$ROOT_DIR/" "$TARGET_HOST:$REMOTE_DIR/"

echo ""
echo "동기화 완료! 호스트 서버에서 최초 1회 실행할 명령:"
echo "  ssh $TARGET_HOST"
echo "  bash ~/workspace/sl-desk/deploy/install-host.sh"
