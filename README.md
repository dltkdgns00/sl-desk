# `sl-desk` — SolidLab Desk Controller & Homelab Dashboard

Samsung **Galaxy S22 가로 거치 전용(2340×1080, Standalone PWA)** 데스크 컨트롤러 및 홈랩 통합 대시보드입니다.  
상세 아키텍처, OpenAPI 명세, 디자인 토큰, 장애 대응 매트릭스는 [TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md)를 참고하십시오.

---

## 주요 구성

- **좌측 패널 (데스크 제어):**
  - **LG 32UN650 모니터 입력 전환:** BetterDisplay HTTP 서버(`192.168.1.10:55777`) 프록시 제어 (`DP=Windows(208)`, `HDMI 2=MacBook(145)`, `HDMI 1=AUX(144)`, `1.5s` Fast-Fail & 디바운스).
  - **Homebridge 내 방 조명 토글:** Homebridge UI X API 연동을 통한 원탭 전등 On/Off 및 `45초` 주기 상태 동기화.
  - **Windows PC (Win 11) Agentless 제어:** 별도 에이전트 없이 Wake-on-LAN 발송 및 TCP/ICMP 하이브리드 프로빙 (`BOOTING` 중 `3초` 부스트 추적).
  - **원클릭 `[윈도우 전환 모드]` 매크로:** `Windows PC` WOL 발송과 `DP` 모니터 입력 전환을 병렬 실행하고 MacBook 절전 시 부분 성공(`207 Multi-Status`) 안내.
- **중앙 패널 (AI 사용량 & 빠른 메모):**
  - **AI 할당량 모니터 (`Gemini` / `Claude · GPT`):** Antigravity 공식 `agy usage --json` CLI + `Stop` Hook([agy_quota_sync.py](scripts/agy_quota_sync.py))으로 **5시간 잔여 % · 주간 잔여 % · 리셋 타이머**를 지연 없이 자동 동기화하고, 리셋 시각 도래 시 자동 초기화합니다. 오프라인 환경에서는 `transcript.jsonl` 폴백 및 수동 보정 시트를 지원합니다.
  - **빠른 메모:** Galaxy S22 키보드 음성 입력(STT) 친화형 상단 고정 컴포저, 최근 3건 노출, 전체 목록/상단 고정/오프라인 Outbox 자동 재전송 지원.
- **우측 패널 (시계·일정 & 홈랩 상태):**
  - **시계 & Apple iCloud CalDAV 일정:** 분 단위 독립 갱신 시계, `Screen Wake Lock API` 화면 꺼짐 방지, Apple ID + 앱 전용 암호 1개로 모든 iCloud 캘린더와 고유 색상을 일괄 자동 동기화. 오늘 일정 우선 + 오늘 일정이 없으면 향후 7일 다가오는 일정을 미리 표시하고 탭 시 주간 시트 열람.
  - **홈랩 노드 매트릭스:** `homelab-host`, `rpi-hub`, `vpn-gw`, `Windows PC` 4종 상태·지연시간(`45초` 주기) 및 로컬 노드 CPU/RAM/디스크/온도 상세 시트.

---

## 로컬 개발 환경 실행

### 1. 백엔드 실행 (Python 3.11+)
```bash
cd backend
cp config.example.yaml config.yaml   # MAC 주소, Homebridge, iCloud CalDAV 등 입력
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

### 2. 프론트엔드 실행 (Node 22 + pnpm)
```bash
cd frontend
pnpm install
pnpm dev
```

### 3. Antigravity 글로벌 AI 할당량 동기화 훅 등록 (선택)
```bash
bash scripts/install-agy-hook.sh
```
모든 워크스페이스에서 Antigravity 턴 종료 시 백그라운드 워커가 `agy usage --json` 결과를 대시보드로 자동 푸시합니다.

---

## LG 32UN650 모니터 권장 설정

LG 32UN650 물리 조이스틱 OSD 메뉴에서 아래 두 항목을 꺼 두면 입력 전환 및 절전 복귀가 안정적으로 동작합니다.

- `설정 > 일반 > 자동 입력 전환(Auto Input Switch)` → **`꺼짐(Off)`**
- `설정 > 일반 > 절전 모드(Deep Sleep)` → **`꺼짐(Off)`** *(권장)*

> **참고:** LG 32UN650 펌웨어는 DDC 원시 전원 코드(`0xD6 / powerMode`) 쓰기 시 화면 꺼짐/조이스틱 응답 지연 버그가 있어, 물리 전원을 끄지 않고 신호 없음 자동 절전(대기 전력 0.5W 미만)으로 사용하는 것을 권장합니다.

---

## 호스트 서버 (`192.168.1.20`, `~/workspace/sl-desk`) 프로덕션 배포

1. MacBook에서 `frontend/dist`를 빌드해 호스트 서버로 전송합니다:
   ```bash
   ./deploy/sync-to-host.sh <사용자>@192.168.1.20
   ```
2. 호스트 서버에 SSH 접속 후 초기 설치 스크립트를 실행하고 `backend/config.yaml`을 배치합니다:
   ```bash
   bash ~/workspace/sl-desk/deploy/install-host.sh
   ```
3. 서비스 실행(택 1):
   - **권장 (`systemd --user` 상시 자동 복구):** [sl-desk-user.service](deploy/sl-desk-user.service) 등록 + `sudo loginctl enable-linger $USER`
   - **또는 `tmux` 실행:** `bash ~/workspace/sl-desk/deploy/tmux-run.sh`
4. Cloudflare DNS 모듈이 포함된 Caddy에 [Caddyfile](deploy/Caddyfile)을 적용하면 **S22에 별도 인증서를 설치하지 않고도** 정규 HTTPS, 전체화면 Standalone PWA 설치, `Screen Wake Lock API`가 활성화됩니다.
5. Galaxy S22의 Samsung Internet 또는 Chrome에서 HTTPS 주소로 접속 후 **메뉴 → 현재 페이지 추가 → 홈 화면**으로 설치합니다.
