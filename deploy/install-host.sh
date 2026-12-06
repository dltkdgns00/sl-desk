#!/usr/bin/env bash
set -euo pipefail

# 홈랩 호스트 서버 ~/workspace/sl-desk 설치 및 방화벽 설정 스크립트
APP_DIR="${SLDESK_APP_DIR:-$HOME/workspace/sl-desk}"
LAN_CIDR="${SLDESK_LAN_CIDR:-192.168.1.0/24}"
VPN_CIDR="${SLDESK_VPN_CIDR:-10.10.0.0/24}"

echo "[1/4] 백엔드 Python 가상환경 및 의존성 설치..."
mkdir -p "$APP_DIR/backend/data"
if [ ! -d "$APP_DIR/backend/.venv" ]; then
  python3 -m venv "$APP_DIR/backend/.venv"
fi
"$APP_DIR/backend/.venv/bin/pip" install --upgrade pip
"$APP_DIR/backend/.venv/bin/pip" install -r "$APP_DIR/backend/requirements.txt"

if [ ! -f "$APP_DIR/backend/config.yaml" ]; then
  cp "$APP_DIR/backend/config.example.yaml" "$APP_DIR/backend/config.yaml"
  echo "  -> $APP_DIR/backend/config.yaml 생성 완료 (MAC/IP/iCal 설정을 확인하세요)."
fi

echo "[2/4] 프론트엔드 빌드 산출물(frontend/dist) 확인..."
if [ ! -f "$APP_DIR/frontend/dist/index.html" ]; then
  echo "  -> frontend/dist가 없어 로컬 빌드를 시도합니다..."
  if command -v pnpm >/dev/null 2>&1; then
    (cd "$APP_DIR/frontend" && pnpm install --frozen-lockfile && pnpm run build)
  else
    (cd "$APP_DIR/frontend" && npm install && npm run build)
  fi
fi

echo "[3/4] UFW 방화벽 서브넷 화이트리스트($LAN_CIDR + WireGuard $VPN_CIDR)..."
if command -v ufw >/dev/null 2>&1; then
  sudo ufw allow from "$LAN_CIDR" to any port 443 proto tcp comment "sl-desk LAN HTTPS"
  sudo ufw allow from "$VPN_CIDR" to any port 443 proto tcp comment "sl-desk WireGuard HTTPS"
  sudo ufw allow from "$LAN_CIDR" to any port 8080 proto tcp comment "sl-desk LAN API"
  sudo ufw allow from "$VPN_CIDR" to any port 8080 proto tcp comment "sl-desk WireGuard API"
fi

echo "[4/4] 실행 방법 안내:"
echo "  - 권장 (systemd --user 상시 자동 복구):"
echo "      mkdir -p ~/.config/systemd/user"
echo "      cp $APP_DIR/deploy/sl-desk-user.service ~/.config/systemd/user/sl-desk.service"
echo "      systemctl --user daemon-reload && systemctl --user enable --now sl-desk.service"
echo "      sudo loginctl enable-linger $USER"
echo "  - 또는 tmux 실행:"
echo "      bash $APP_DIR/deploy/tmux-run.sh"
