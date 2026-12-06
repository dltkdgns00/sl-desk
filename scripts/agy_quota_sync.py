#!/usr/bin/env python3
"""Antigravity 공식 `agy usage --json` CLI 기반(실패 시 transcript.jsonl 폴백) sl-desk 자동 동기화 스크립트."""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

WINDOW_HOURS = 5.0
CLAUDE_KEYWORDS = ("claude", "opus", "sonnet", "haiku", "gpt", "o1", "o3", "o4", "codex")


def classify_pool(model_name: str) -> str:
    lower = model_name.lower()
    if any(kw in lower for kw in CLAUDE_KEYWORDS):
        return "agy-claude"
    return "agy-gemini"


def parse_iso_utc(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def find_agy_binary() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/agy", "/usr/local/bin/agy"):
        if Path(candidate).is_file():
            return candidate
    return None


def collect_from_agy_cli() -> list[dict] | None:
    """공식 `agy usage --json` 명령으로 정확한 5시간/주간 잔여량과 리셋 시각을 수집합니다."""
    agy_bin = find_agy_binary()
    if not agy_bin:
        return None

    try:
        proc = subprocess.run(
            [agy_bin, "usage", "--json"],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
    except Exception:
        return None

    if proc.returncode != 0 or not proc.stdout.strip():
        return None

    try:
        doc = json.loads(proc.stdout)
        groups = doc["command"]["data"]["groups"]
    except Exception:
        return None

    payloads: list[dict] = []
    for group in groups:
        g_name = str(group.get("name", ""))
        provider_id = classify_pool(g_name)
        buckets = group.get("buckets") or []

        five_h = next((b for b in buckets if b.get("window") == "5h"), None)
        weekly = next((b for b in buckets if b.get("window") == "weekly"), None)

        primary = five_h or weekly
        if primary is None:
            continue

        rem_frac = float(primary.get("remaining_fraction", 1.0))
        rem_frac = max(0.0, min(1.0, rem_frac))

        reset_dt = parse_iso_utc(primary.get("reset_time"))
        # 1970-01-01T00:00:00Z 등 미활성 epoch 시각은 None 처리
        if reset_dt is not None and reset_dt.year <= 1971:
            reset_dt = None

        metrics_label: str | None = None
        if weekly is not None and weekly.get("remaining_fraction") is not None:
            weekly_pct = round(max(0.0, min(1.0, float(weekly["remaining_fraction"]))) * 100)
            metrics_label = f"주간 {weekly_pct}%"

        payloads.append(
            {
                "providerId": provider_id,
                "remainingFraction": rem_frac,
                "resetAt": reset_dt.isoformat() if reset_dt is not None else None,
                "metricsLabel": metrics_label,
                "_source": "agy-cli",
            }
        )

    return payloads if payloads else None


def collect_from_transcripts(extra_path: str | None = None) -> list[dict]:
    """오프라인 또는 agy CLI 미설치 환경용 transcript.jsonl 5시간 폴백 집계."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    cutoff_epoch = cutoff.timestamp()

    pools: dict[str, dict] = {
        "agy-gemini": {"turns": 0, "outputTokens": 0, "weightedTokens": 0, "firstAt": None},
        "agy-claude": {"turns": 0, "outputTokens": 0, "weightedTokens": 0, "firstAt": None},
    }

    paths: set[Path] = set()
    brain_root = Path.home() / ".gemini" / "antigravity" / "brain"
    for match in glob.glob(str(brain_root / "*" / ".system_generated" / "logs" / "transcript.jsonl")):
        p = Path(match)
        try:
            if p.stat().st_mtime >= cutoff_epoch:
                paths.add(p.resolve())
        except OSError:
            continue

    if extra_path:
        ep = Path(extra_path)
        if ep.is_file():
            paths.add(ep.resolve())

    for path in paths:
        try:
            with path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    model = item.get("model")
                    if not model:
                        continue
                    dt = parse_iso_utc(item.get("created_at"))
                    if dt is None or dt < cutoff:
                        continue

                    pool_id = classify_pool(str(model))
                    in_tok = int(item.get("input_tokens") or 0)
                    cache_tok = int(item.get("cache_read_tokens") or 0)
                    out_tok = int(item.get("output_tokens") or 0)
                    weighted = int(out_tok * 3.0 + in_tok * 0.15 + cache_tok * 0.01)

                    bucket = pools[pool_id]
                    bucket["turns"] += 1
                    bucket["outputTokens"] += out_tok
                    bucket["weightedTokens"] += weighted
                    if bucket["firstAt"] is None or dt < bucket["firstAt"]:
                        bucket["firstAt"] = dt
        except OSError:
            continue

    payloads: list[dict] = []
    for provider_id, stats in pools.items():
        reset_at = (
            (stats["firstAt"] + timedelta(hours=WINDOW_HOURS)).isoformat()
            if stats["firstAt"] is not None
            else None
        )
        payloads.append(
            {
                "providerId": provider_id,
                "weightedTokens": stats["weightedTokens"],
                "outputTokens": stats["outputTokens"],
                "turns": stats["turns"],
                "resetAt": reset_at,
                "_source": "transcript-fallback",
            }
        )
    return payloads


def push_telemetry(urls: list[str], payloads: list[dict], api_key: str) -> list[tuple[str, bool, str]]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    results: list[tuple[str, bool, str]] = []

    for base_url in urls:
        base = base_url.strip().rstrip("/")
        if not base:
            continue
        endpoint = f"{base}/api/ai/telemetry"
        all_ok = True
        detail = "ok"

        for raw_payload in payloads:
            body_dict = {k: v for k, v in raw_payload.items() if not k.startswith("_")}
            body_bytes = json.dumps(body_dict).encode("utf-8")

            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["X-SLDesk-Key"] = api_key

            req = urllib.request.Request(endpoint, data=body_bytes, headers=headers, method="POST")
            try:
                with opener.open(req, timeout=0.8) as resp:
                    if resp.status >= 400:
                        all_ok = False
                        detail = f"HTTP {resp.status}"
                        break
            except Exception as exc:
                all_ok = False
                detail = str(exc)
                break

        results.append((base, all_ok, detail))
    return results


def _resolve_default_urls() -> list[str]:
    """SLDESK_URLS 미지정 시 로컬 backend/config.yaml에서 기본 푸시 대상을 읽습니다."""
    cfg_path = Path(__file__).resolve().parent.parent / "backend" / "config.yaml"
    port = 8080
    first_host: str | None = None

    if cfg_path.is_file():
        try:
            text = cfg_path.read_text(encoding="utf-8")
            section: str | None = None
            for raw_line in text.splitlines():
                stripped = raw_line.split("#", 1)[0].rstrip()
                if not stripped.strip():
                    continue
                if not raw_line[0].isspace():
                    key = stripped.split(":", 1)[0].strip()
                    section = key
                    continue
                if section == "server":
                    m_port = re.match(r"^\s+port:\s*(\d+)", stripped)
                    if m_port:
                        port = int(m_port.group(1))
                elif section == "nodes" and first_host is None:
                    m_host = re.match(r'^\s+(?:-\s*)?host:\s*["\']?([^"\'\s]+)["\']?', stripped)
                    if m_host:
                        first_host = m_host.group(1)
        except Exception:
            pass

    urls: list[str] = []
    if first_host and first_host not in ("127.0.0.1", "localhost", "0.0.0.0"):
        urls.append(f"http://{first_host}:{port}")
    local_url = f"http://127.0.0.1:{port}"
    if local_url not in urls:
        urls.append(local_url)
    return urls


def run_sync(extra_transcript: str | None = None, *, verbose: bool = False) -> int:
    urls_env = os.environ.get("SLDESK_URLS", "")
    urls = (
        [u.strip() for u in urls_env.split(",") if u.strip()]
        if urls_env.strip()
        else _resolve_default_urls()
    )
    api_key = os.environ.get("SLDESK_KEY", "")

    payloads = collect_from_agy_cli()
    source_name = "agy usage --json (공식 실측)"
    if payloads is None:
        payloads = collect_from_transcripts(extra_transcript)
        source_name = "transcript.jsonl (오프라인 폴백)"

    push_results = push_telemetry(urls, payloads, api_key)

    if verbose:
        print(f"=== Antigravity 할당량 동기화 [{source_name}] ===")
        for item in payloads:
            pid = item["providerId"]
            reset_dt = parse_iso_utc(item.get("resetAt"))
            reset_str = reset_dt.astimezone().strftime("%H:%M") if reset_dt else "대기"
            if "remainingFraction" in item:
                rem_pct = round(item["remainingFraction"] * 100)
                extra = f" | {item['metricsLabel']}" if item.get("metricsLabel") else ""
                print(f"  - {pid}: 5시간 잔여 {rem_pct}%{extra} | 리셋 {reset_str}")
            else:
                print(
                    f"  - {pid}: {item['turns']}턴 | 출력 {item['outputTokens']:,} tok | "
                    f"가중 {item['weightedTokens']:,} | 리셋 {reset_str}"
                )
        print("=== sl-desk 전송 결과 ===")
        for target, ok, msg in push_results:
            print(f"  - {target}: {'성공' if ok else f'스킵 ({msg})'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Antigravity AI 사용량을 sl-desk로 푸시합니다.")
    parser.add_argument("--cli", action="store_true", help="동기 실행 및 요약 출력 모드")
    parser.add_argument("--worker", action="store_true", help="백그라운드 워커 내부 실행용")
    parser.add_argument("--transcript", default=None, help="추가 transcript 경로")
    args = parser.parse_args()

    if args.cli:
        try:
            return run_sync(args.transcript, verbose=True)
        except Exception as exc:
            print(f"오류: {exc}", file=sys.stderr)
            return 1

    if args.worker:
        try:
            run_sync(args.transcript, verbose=False)
        except Exception:
            pass
        return 0

    # Stop Hook 진입점: 에이전트 턴 종료를 지연시키지 않도록 백그라운드 워커로 즉시 분리
    extra_transcript: str | None = None
    if not sys.stdin.isatty():
        try:
            raw_stdin = sys.stdin.read().strip()
            if raw_stdin:
                hook_input = json.loads(raw_stdin)
                extra_transcript = hook_input.get("transcriptPath")
        except Exception:
            pass

    try:
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker"]
        if extra_transcript:
            cmd.extend(["--transcript", extra_transcript])
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception:
        pass

    # Stop Hook 계약: stdout에 반드시 JSON 빈 객체 출력 후 0 반환
    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
