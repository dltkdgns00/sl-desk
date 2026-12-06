# `sl-desk` 시스템 아키텍처 상세 설계서 (TDD) 및 단계별 구현 계획서

- **문서 버전:** `v1.2.0-production-ready` (호스트 서버 `homelab-host` 이전, `HDMI 2=MacBook`, `Windows PC` 반영)
- **대상 시스템:** SolidLab Desk Controller & Homelab Dashboard (`sl-desk`)
- **호스트 환경:** `homelab-host` (Ubuntu Linux 서버, `192.168.1.20`, `~/workspace/sl-desk`)
- **타겟 클라이언트:** Samsung Galaxy S22 (Landscape 고정, Standalone PWA, LAN & WireGuard VPN `10.10.0.8`)

---

## 1. 전체 시스템 아키텍처 및 데이터 흐름

### 1.1 물리적·논리적 네트워크 토폴로지

홈 네트워크(`192.168.1.0/24`)와 WireGuard VPN 서브넷(`10.10.0.0/24`)이 공존하는 하이브리드 로컬 토폴로지입니다. Galaxy S22에서 **Standalone PWA 설치, Service Worker 구동, `Screen Wake Lock API` 활성화를 위해서는 Secure Context(`HTTPS`)가 필수**이므로, 호스트 서버 앞단에 Caddy TLS 리버스 프록시를 배치합니다.

```mermaid
flowchart LR
    subgraph ClientZone["Client Zone (Galaxy S22)"]
        S22["Galaxy S22 PWA (2340x1080 Landscape)"]
    end

    subgraph VPNZone["VPN Gateway Node (vpn-gw)"]
        NUC_WG["WireGuard Server (10.10.0.1)"]
    end

    subgraph HostZone["Host Server: homelab-host (192.168.1.20)"]
        CADDY["Caddy Reverse Proxy (Cloudflare DNS-01 TLS :443 / IP ACL / Static PWA)"]
        FASTAPI["sl-desk API (FastAPI + Uvicorn 0.0.0.0:8080)"]
        SCHED["Async Health Scheduler (45s Normal / 3s Boost)"]
        CACHE["In-Memory Snapshot Store (ETag)"]
        SQLITE[("SQLite WAL (Memos / AI Quota / Config)")]
    end

    subgraph DeskNodes["Managed Homelab & Desk Nodes"]
        MBP["MacBook Pro M4 (192.168.1.10) - BetterDisplay HTTP (:55777)"]
        LG["LG 32UN650 4K Monitor (DP:Windows 208 / HDMI2:MacBook 145 / HDMI1:AUX 144)"]
        WIN["Windows PC (Windows 11 · 192.168.1.11 - Agentless WOL + ICMP/TCP Probe)"]
        LABPI["rpi-hub (Raspberry Pi · 192.168.1.15 - Flask WOL / Homebridge / CF Tunnel)"]
    end

    S22 -->|"Primary: Home Wi-Fi LAN (HTTPS)"| CADDY
    S22 -.->|"Fallback: WireGuard (10.10.0.8 -> 10.10.0.1)"| NUC_WG
    NUC_WG -.->|"LAN Routing"| CADDY

    CADDY -->|"/* Static Assets"| S22
    CADDY -->|"/api/* Proxy"| FASTAPI
    FASTAPI <--> CACHE
    FASTAPI <--> SQLITE
    SCHED -->|"Write Snapshot"| CACHE

    FASTAPI ==>|"UDP Magic Packet (:9 Broadcast) / Optional Legacy WOL"| WIN
    FASTAPI -->|"HTTP GET DDC Control (Timeout 1.5s)"| MBP
    MBP ==>|"DDC/CI (ddcAlt / inputSelectAlt)"| LG

    SCHED -->|"ICMP + TCP Probe"| WIN
    SCHED -->|"ICMP Probe"| NUC_WG
    SCHED -->|"ICMP + TCP Probe"| LABPI
    SCHED -->|"ICMP + HTTP Probe"| MBP
```

---

### 1.2 `rpi-hub` 내부 프로세스 구조 비교 및 최적안 선정

`rpi-hub`에는 이미 Cloudflare Tunnel, Homebridge, 기존 커스텀 Flask WOL 서버가 동작하고 있습니다. `sl-desk` 백엔드 구성 대안을 비교한 결과는 아래와 같습니다.

| 평가 항목 | 대안 A: 기존 Flask WOL 서버 직접 확장 | 대안 B: 독립 FastAPI 서비스 + Caddy Reverse Proxy (채택) |
| :--- | :--- | :--- |
| **비동기 I/O 처리** | WSGI 동기 모델 기반으로 다수 노드 Ping/HTTP 프로빙 시 워커 블로킹 발생 가능 | `asyncio` 네이티브 지원(`httpx.AsyncClient`, 비동기 TCP/ICMP)으로 RPi 4B에서 낮은 메모리(`~65MB`)로 병렬 프로빙 수행 |
| **장애 격리성** | 대시보드 수정/재시작 시 기존 Homebridge 및 외부 단축어 연동 WOL 엔드포인트까지 중단됨 | 기존 Flask WOL 서버는 무중단 유지. `sl-desk`는 설정(`legacy_flask_wol_url`)을 통해 선택적 프록시 호출 및 자체 UDP 병행 지원 |
| **PWA & HTTPS 요건** | Flask 단독으로 TLS 인증서 갱신 및 정적 에셋 캐시 헤더 제어가 번거로움 | **Caddy**가 Cloudflare DNS-01 TLS 종단, IP 대역 ACL, 압축, 정적 PWA 서빙을 단일 바이너리로 전담 |
| **스키마 & 유지보수** | 수동 JSON 검증 필요 | Pydantic v2 기반 엄격한 타입 검증 및 OpenAPI 3.0 명세 자동 일치 보장 |

#### 최종 아키텍처 결정 사항
1. **Reverse Proxy & Static Host (`Caddy`):** `443/tcp`에서 Cloudflare DNS-01 정규 TLS 인증서로 HTTPS를 종단하고, `/` 경로는 빌드된 정적 PWA 번들을 직접 서빙하며 `/api/*` 경로만 `127.0.0.1:8080`(FastAPI)으로 프록시합니다.
2. **Application Server (`FastAPI` + `Uvicorn` 단일 워커):** `lifespan` 컨텍스트에서 백그라운드 비동기 스케줄러를 구동하여 Lock-free 인메모리 스냅샷을 공유합니다.
3. **기존 Flask WOL 서버 공존 전략:** `legacy_flask_wol_url` 설정이 존재하면 기존 Flask 엔드포인트를 호출하고, 비어 있거나 보조 발송이 필요하면 Python UDP 매직 패킷(`6x 0xFF + 16x MAC`)을 직접 브로드캐스트합니다.

---

### 1.3 주요 통신 시퀀스 다이어그램

#### 시나리오 A: 평시 상태 스냅샷 조회 (백그라운드 캐시 분리형)

```mermaid
sequenceDiagram
    autonumber
    participant S22 as Galaxy S22 (PWA)
    participant Caddy as Caddy (:443 TLS)
    participant API as FastAPI (127.0.0.1:8080)
    participant Store as In-Memory Cache
    participant Worker as Async Probe Worker
    participant Nodes as LAN Nodes (MBP/Win/vpn-gw/homelab-host)

    loop Every 45s in Background
        Worker->>Nodes: Parallel Async Probe (TCP + ICMP, Timeout 1.2s)
        Nodes-->>Worker: Alive / Latency(ms)
        Worker->>Store: Atomic Update Snapshot + Generate ETag
    end

    Note over S22,Store: S22 Foreground Polling (Every 30s, If-None-Match)
    S22->>Caddy: GET /api/status (Origin: LAN or 10.10.0.8)
    Caddy->>Caddy: Verify Client IP in [127.0.0.1, 192.168.1.0/24, 10.10.0.0/24]
    Caddy->>API: Proxy GET /api/status (with X-Forwarded-For)
    API->>Store: Read Cached Snapshot (< 1ms)
    alt ETag Matched
        API-->>S22: 304 Not Modified (0 Byte Payload)
    else State Changed
        API-->>S22: 200 OK (Consolidated JSON Snapshot)
    end
```

#### 시나리오 B: 원클릭 복합 매크로 실행 (`[윈도우 전환 모드]`)

```mermaid
sequenceDiagram
    autonumber
    participant S22 as Galaxy S22 (PWA)
    participant API as FastAPI (:8080)
    participant WOL as WOL Dispatcher (UDP / Legacy Flask)
    participant MBP as MacBook Pro (192.168.1.10:55777)
    participant Win as Windows 11 Desktop
    participant Worker as Async Probe Worker

    S22->>S22: Haptic Feedback (12ms) + Optimistic UI ("BOOTING")
    S22->>API: POST /api/macro/desktop-mode

    par Parallel Pipeline (Max Wait 1.5s)
        API->>WOL: Send Magic Packet (Windows MAC)
        WOL->>Win: UDP Magic Packet (:9)
        WOL-->>API: Dispatched
    and
        API->>MBP: GET /command/set?nameLike=LG&ddcAlt&vcp=inputSelectAlt&value=144 (Timeout 1.5s)
        alt MacBook Online & Awake
            MBP-->>API: 200 OK (DDC Switched)
        else MacBook Sleeping / Away
            MBP--xAPI: ConnectTimeout (0.8s)
        end
    end

    API->>Worker: Trigger Boost Mode (Windows Probe: 45s -> 3s for 60s)
    alt Both Succeeded
        API-->>S22: 200 OK {overallStatus: "SUCCESS", wol: "SENT", monitor: "SWITCHED"}
    else WOL Succeeded, MBP Unreachable
        API-->>S22: 207 Multi-Status {overallStatus: "PARTIAL_SUCCESS", wol: "SENT", monitor: "SKIPPED_HOST_ASLEEP"}
    end

    loop Adaptive Fast Poll (Every 3s until ONLINE or 60s)
        S22->>API: GET /api/status
        API-->>S22: {windowsPower: {state: "BOOTING" -> "ONLINE"}}
    end
```

---

## 2. 백엔드 상세 설계 & OpenAPI 3.0 명세

### 2.1 핵심 도메인 모듈 및 하드웨어 제어 상세 설계

#### 1) LG 32UN650 & BetterDisplay 실증 프록시 제어기 (`MonitorController`)
실제 테스트로 검증된 BetterDisplay HTTP 서버 엔드포인트 규격을 그대로 적용합니다.
- **대상 호스트:** `http://192.168.1.10:55777`
- **입력 소스별 정확한 요청 URL 및 기기 매핑:**
  - **DP (`dp`, value `208` → `Windows PC`):** `http://192.168.1.10:55777/command/set?nameLike=LG&ddcAlt&vcp=inputSelectAlt&value=208`
  - **HDMI 2 (`hdmi2`, value `145` → `MacBook`):** `http://192.168.1.10:55777/command/set?nameLike=LG&ddcAlt&vcp=inputSelectAlt&value=145`
  - **HDMI 1 (`hdmi1`, value `144` → `AUX`):** `http://192.168.1.10:55777/command/set?nameLike=LG&ddcAlt&vcp=inputSelectAlt&value=144`
- **쿼리 문자열 조립 주의사항:** `ddcAlt`는 값이 없는 플래그 파라미터이므로 HTTP 클라이언트 라이브러리(`httpx`)의 딕셔너리 파라미터 직렬화(`ddcAlt=`)를 피하고, 직접 포맷된 URL 문자열을 생성하여 `GET` 요청을 전송합니다.
- **3포트 기기 별칭 노출:** `config.yaml`에서 각 논리 포트(`dp`, `hdmi1`, `hdmi2`)의 주 라벨(예: `MacBook`, `Windows`, `AUX`)과 보조 라벨(`DP`, `HDMI 1`, `HDMI 2`), 그리고 복합 매크로 시 전환할 타겟 포트(`macro_windows_input`)를 자유롭게 지정할 수 있습니다.
- **안전장치 (Fast-Fail & DDC Lockup 방지):**
  - `httpx.Timeout(connect=0.8, read=0.7, write=0.5, pool=0.5)` 적용으로 MacBook 절전/외출 시 최대 `1.5초` 내에 `HTTP 504`로 실패를 반환합니다.
  - `asyncio.Lock` 및 `1.5초` 쿨다운을 두어 연속 탭으로 인한 LG 모니터 DDC 펌웨어 일시 정지를 예방하고, 쿨다운 내 중복 요청은 `HTTP 429`로 차단합니다.

#### 2) Windows 11 Agentless 전원 상태 판정기 (`WindowsPowerTracker`)
Windows 내부에 별도의 에이전트나 SSH를 설치하지 않으므로 2단계 비동기 프로빙을 수행합니다.
1. `tcp_probe_ports` (`445`, `135`, `3389`)에 병렬로 비동기 TCP 연결(`0.7s` 타임아웃)을 시도합니다. 연결 성공뿐 아니라 **`ConnectionRefusedError`(`RST` 수신)** 역시 OS 네트워크 스택이 가동 중임을 의미하므로 즉시 `ONLINE`으로 판정합니다.
2. 모든 TCP 포트가 무응답일 경우 OS 플랫폼에 맞는 시스템 `ping` 서브프로세스(`1.0s` 상한)를 실행하여 ICMP 응답 여부를 확인합니다.
3. **Flap Damping:** `ONLINE -> OFFLINE` 하향 전이는 연속 `2회` 프로빙 실패 시에만 확정하고, `OFFLINE/BOOTING -> ONLINE` 상향 전이는 `1회` 성공 즉시 반영합니다.

#### 3) AI 할당량 및 사용량 3-Tier 하이브리드 수집 (`AIUsageService`)
- **Tier 1 (`POST /api/ai/telemetry`):** 외부 CLI/프록시 스크립트(`scripts/push-ai-quota.sh` 등)가 사용률 또는 토큰 잔여량을 푸시하면 즉시 SQLite 및 캐시에 반영합니다.
- **Tier 2 (자동 리셋 카운트다운):** 등록된 `resetAt` 시각이 현재 시각을 지나면 조회 시 자동으로 `usedPercent = 0.0`, `sourceType = "auto_reset"`으로 초기화합니다.
- **Tier 3 (원탭 수동 보정 `POST /api/ai/usage`):** 대시보드의 보정 바텀 시트에서 `[여유 20% 사용]`, `[절반 50% 사용]`, `[주의 80% 사용]`, `[소진 100%]` 프리셋과 리셋 잔여 시간을 2초 만에 업데이트할 수 있습니다.

#### 4) 오늘 일정 연동 (`ScheduleService`)
- 비공개 읽기 전용 iCal(`.ics`) URL을 `15분` 주기로 백그라운드 동기화하여 `Asia/Seoul` 기준 오늘 날짜의 단일/반복 일정 최대 `3건`을 반환합니다. 네트워크 실패 시 마지막으로 저장된 로컬 디스크 `.ics` 캐시를 사용합니다.

#### 5) 영속 데이터 저장소 (`SQLite 3` WAL 모드)
- `memos`: `id`, `content`, `category` (`memo` | `todo` | `expense`), `is_pinned`, `created_at`
- `ai_providers`: `provider_id`, `display_name`, `used_percent`, `remaining_label`, `reset_at`, `window_hours`, `source_type`, `updated_at`
- `system_state`: `key`, `value_json`, `updated_at` (마지막 활성 모니터 입력 소스 복원용)

---

### 2.2 백그라운드 헬스체크 스케줄러 및 캐싱 전략

| 스케줄러 잡 | 평시 주기 | 부스트 주기 및 발동 조건 | 타임아웃 상한 | 캐시 전략 |
| :--- | :--- | :--- | :--- | :--- |
| **Node Health Matrix** (`rpi-hub`, `vpn-gw`, `homelab-host`, `windows`, `macbook`) | `45초` | Windows WOL/매크로 실행 시 **60초간 Windows 노드만 `3초` 주기** (`ONLINE` 복귀 시 즉시 해제) | 노드당 `1.2초` 병렬 | 인메모리 스냅샷 원자적 교체 + SHA-1 약한 `ETag` |
| **Host Self Metrics** | `45초` | 없음 (`/sys/class/thermal/thermal_zone0/temp` 읽기) | `50ms` | 인메모리 스냅샷 병합 |
| **Today Schedule (`.ics`)** | `15분` | 수동 갱신 시 | `5.0초` | 메모리 + 로컬 `.ics` 파일 백업 |

---

### 2.3 OpenAPI 3.0.3 핵심 스키마 요약 (Ollama 제외)

- `GET /api/status` (`If-None-Match` 지원 -> `200 OK` / `304 Not Modified`):
  - `serverTime`, `pollRecommendedSec` (`30` 또는 부스팅 시 `3`), `monitor` (`model`, `activeSource`, `isAssumed`, `proxyHostOnline`, `availableInputs[]`, `updatedAt`), `windowsPower` (`state`, `wolSentAt`, `boostUntil`), `nodes[]`, `aiUsage[]`, `recentMemos[]`, `totalMemoCount`, `todaySchedule[]`
- `POST /api/monitor/source`: `{ "targetSource": "dp" | "hdmi1" | "hdmi2" }` -> `200 OK` / `429` / `502` / `504`
- `POST /api/power/wol`: `{ "target": "windows" }` -> `202 Accepted`
- `POST /api/macro/desktop-mode`: `{ "monitorTarget": "hdmi1" }` -> `200 OK` 또는 `207 Multi-Status` (WOL 전송 성공 + MacBook 절전으로 모니터 스킵 시)
- `GET/POST /api/ai/usage`, `POST /api/ai/telemetry`
- `GET/POST /api/memos`, `PATCH/DELETE /api/memos/{memoId}`
- `GET /api/auth/session`, `POST /api/auth/verify-pin`

---

## 3. 프론트엔드 아키텍처 & PWA 최적화

- **스택:** Vite + React 19 + TypeScript + Tailwind CSS v4 + TanStack Query v5 + Zustand + `vite-plugin-pwa`
- **Galaxy S22 가로 화면(`2340x1080`, DPR 3.0 기준 논리 뷰포트 `780x360`) 최적화:**
  - `100dvw x 100dvh`, `overflow: hidden`, `overscroll-behavior: none`, `viewport-fit=cover` + `env(safe-area-inset-left/right)`로 좌우 전면 카메라 펀치홀을 안전하게 회피합니다.
  - **가로 3단 비율:** `28fr : 42fr : 30fr` (`gap: 10px`), 세로 스크롤 `0px` 보장.
- **PWA & Screen Wake Lock & 3-Gear 폴링:**
  - `manifest.webmanifest`: `"display": "standalone"`, `"orientation": "landscape"`, `"background_color": "#000000"`, `"theme_color": "#000000"`.
  - Workbox 전략: App Shell(`Precache`), `/api/*`(`NetworkOnly`).
  - `useWakeLock`: 화면 점등 상태(`visibilityState === 'visible'`)에서 `navigator.wakeLock.request('screen')`을 유지하고, 전원 버튼으로 화면을 껐다 켜면 자동으로 재획득합니다.
  - 3-Gear 폴링: 평시 `30초` (`If-None-Match` 304 최적화) -> WOL 부팅 중 `3초` (최대 60초) -> 화면 Off(`hidden`) 시 `0Hz` 완전 정지.

---

## 4. UI/UX 디자인 시스템 & 와이어프레임 (TDS OLED 다크)

### 4.1 디자인 토큰
- **배경 계층:** `--bg-canvas: #000000`, `--bg-surface-1: #101013`, `--bg-surface-2: #17171C`, `--bg-surface-elevated: #1E1E26`, `--bg-interactive-pressed: #262730`, `--border-subtle: #22222A`
- **텍스트 & 강조:** `--text-primary: #F2F4F6`, `--text-secondary: #B0B8C1`, `--text-tertiary: #6B7684`, `--accent-primary: #3182F6`, `--accent-primary-soft: #1B2B48`
- **상태 색상:** `--status-online: #00C471`, `--status-booting: #FF9F0A`, `--status-offline: #F04452`, `--status-inactive: #4E5968` (의도된 꺼짐은 차분한 무채색으로 표시)
- **규격:** 모든 숫자 `tabular-nums`, 터치 타겟 최소 `48px` 이상, `:active` `scale(0.97)` + `navigator.vibrate?.(12)`.

### 4.2 가로 3단 화면 배치도 (Ollama 제거 반영)

```text
+--------------------------------------------------------------------------------------------------+
| [Safe Area]                                                                     [● 화면유지  LAN] |
| +--------------------------+ +--------------------------------------+ +------------------------+ |
| | [좌측 28%] 데스크 제어    | | [중앙 42%] AI 쿼터 & 빠른 메모        | | [우측 30%] 시계 & 홈랩  | |
| |                          | |                                      | |                        | |
| | LG 32UN650   [Mac 활성]  | | AI 사용량 모니터          [보정 ⚙]  | |  22:52     12월 5일(토) | |
| | +------+ +------+ +----+ | | Antigravity (Opus / Gemini)    36%남음| | ----------------------- | |
| | |MacBk | | Win  | |AUX | | | [█████████████░░░░░░░]  3h 22m 후 리셋| | 오늘 일정               | |
| | | DP   | |HDMI1 | |HDM2| | |                                      | | • 14:00 서버 정기 점검  | |
| | +------+ +------+ +----+ | | ------------------------------------ | | • 20:00 가족 저녁 식사  | |
| |        (3포트 별칭)      | | 빠른 메모                   [전체 12] | | ----------------------- | |
| | ------------------------ | | +----------------------------------+ | | 홈랩 헬스체크 (45s)    | |
| | Windows 11   [○ Offline] | | | 🎙 탭하여 음성·텍스트 빠른 메모   | | | +---------+ +---------+ | |
| | +----------------------+ | | +----------------------------------+ | | | ● labpi | | ● nuc   | | |
| | | ⏻  Windows 전원 켜기 | | | • 주말 WireGuard MTU 1420 점검       | | | 0.2ms46°| | 1.1ms   | | |
| | +----------------------+ | | • 커피 원두 주문 (28,000원)          | | +---------+ +---------+ | |
| | +----------------------+ | | • LG 모니터 자동전환 Off 확인        | | +---------+ +---------+ | |
| | | ⚡ 윈도우 전환 모드   | | |   (Ollama 제거 -> 최근 3건 여유표시) | | | ● panda | | ○ Win11 | | |
| | |   WOL + HDMI1 전환   | | |                                      | | | 2.4ms   | | Offline | | |
| | +----------------------+ | |                                      | | +---------+ +---------+ | |
| +--------------------------+ +--------------------------------------+ +------------------------+ |
+--------------------------------------------------------------------------------------------------+
```

---

## 5. 장애 및 예외 상황 대응 매트릭스

1. **MacBook Pro(`192.168.1.10`) 절전/외출:** `0.8s` Connect Timeout -> `1.5s` 내 `HTTP 504` 반환 -> UI 즉시 원상태 복구 및 상단 캡슐 토스트 안내.
2. **Windows 11 WOL 부팅 FSM:** `OFFLINE -> WOL_DISPATCHING -> BOOTING (3s 부스트 폴링, 경과초 표시, 최대 60s) -> ONLINE` (60초 초과 시 `OFFLINE` 복귀 및 점검 안내).
3. **로컬 LAN ↔ WireGuard(`10.10.0.8`) 순단:** 2회 연속 실패 시 `DEGRADED` 표시 + 지수 백오프 재연결 + `online` 이벤트 즉시 복구 + 오프라인 메모 `localStorage` Outbox 큐잉 후 자동 동기화.

---

## 6. 보안 및 로컬 네트워크 접근 제어

- **Layer 1 (`ufw` & Tunnel 격리):** `cloudflared`에 `sl-desk` 미노출, FastAPI는 `127.0.0.1:8080` 전용 바인딩, `ufw`에서 `192.168.1.0/24`와 `10.10.0.0/24`만 `443/tcp` 허용.
- **Layer 2 (Caddy Cloudflare DNS-01 TLS + L7 IP ACL):** 외부 포트 개방 없이 정규 Let's Encrypt 인증서 발급 + `@allowed remote_ip 192.168.1.0/24 10.10.0.0/24 127.0.0.1 ::1` 외 요청 `403` 차단.
- **Layer 3 (애플리케이션 보호):** Same-Origin 서빙, 엄격한 CORS, 선택적 기기 PIN(`HttpOnly; Secure; SameSite=Strict` 쿠키).

---

## 7. 단계별 구현 로드맵 및 S22 검증 체크리스트

- **Phase 1~2:** `backend/` FastAPI 코어, BetterDisplay 실증 프록시, WOL/ICMP+TCP 프로버, AI 3-Tier, 메모/캘린더 API 및 `pytest` 검증.
- **Phase 3~4:** `frontend/` Vite+React+TS TDS OLED 다크 3단 PWA, Wake Lock, 3-Gear 폴링 및 `deploy/Caddyfile`, `systemd`, `ufw` 배포 스크립트 완성.
- **실기기 체크리스트:** Standalone/펀치홀 회피, Zero-Scroll, Wake Lock 지속/복구, 발열·0Hz 정지, 3포트(208/144/145) 전환 및 디바운싱, MacBook 절전 Fast-Fail, Windows WOL 3s 부스트, S22 키보드 STT 메모, WireGuard(`10.10.0.8`) 접속, 외부망 차단 검증.
