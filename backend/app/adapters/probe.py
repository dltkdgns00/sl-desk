from __future__ import annotations

import asyncio
import functools
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from ..schemas import HostSystemMetrics

_PING_RTT_RE = re.compile(r"time[=<]\s*([0-9]+(?:\.[0-9]+)?)\s*ms", re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _get_local_ips() -> frozenset[str]:
    ips: set[str] = {"127.0.0.1", "::1", "localhost"}
    try:
        hostname = socket.gethostname()
        ips.add(hostname.lower())
        for info in socket.getaddrinfo(hostname, None):
            ips.add(info[4][0])
    except OSError:
        pass

    # 기본 아웃바운드 LAN 인터페이스 IP 탐지 (실제 패킷 전송 없음)
    for target in ("192.168.1.1", "1.1.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((target, 80))
                ips.add(s.getsockname()[0])
        except OSError:
            pass

    if sys.platform.startswith("linux"):
        try:
            out = subprocess.check_output(["hostname", "-I"], text=True, timeout=1.0)
            for token in out.split():
                ips.add(token.strip().lower())
        except Exception:
            pass
    return frozenset(ips)


def is_self_host(host: str, *, is_local: bool = False) -> bool:
    """설정된 노드 주소가 현재 서버(예: homelab-host 또는 Raspberry Pi) 자신인지 판별합니다."""
    if is_local:
        return True
    normalized = host.strip().lower()
    return normalized in _get_local_ips()


async def _tcp_probe_once(host: str, port: int, timeout: float = 0.7) -> tuple[bool, float | None]:
    started = time.perf_counter()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=timeout,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, elapsed_ms
    except ConnectionRefusedError:
        # RST 패킷 응답은 호스트 OS 네트워크 스택이 살아 있음을 의미함
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return True, elapsed_ms
    except (asyncio.TimeoutError, OSError):
        return False, None


async def _icmp_ping_once(host: str, timeout: float = 1.0) -> tuple[bool, float | None]:
    if sys.platform == "darwin":
        cmd = ["ping", "-c", "1", "-W", "800", host]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", host]

    started = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except (asyncio.TimeoutError, FileNotFoundError, OSError):
        return False, None

    if proc.returncode != 0:
        return False, None

    text = stdout.decode("utf-8", errors="ignore")
    match = _PING_RTT_RE.search(text)
    if match:
        return True, round(float(match.group(1)), 2)

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return True, elapsed_ms


async def probe_host(
    host: str,
    tcp_ports: list[int] | None = None,
    *,
    is_local: bool = False,
    timeout: float = 1.0,
) -> tuple[bool, float | None]:
    """TCP 우선(RST 포함) + ICMP 폴백 비동기 호스트 생존 확인."""
    if is_self_host(host, is_local=is_local):
        return True, 0.1

    ports = tcp_ports or []
    if ports:
        tasks = [_tcp_probe_once(host, port, timeout=min(0.7, timeout)) for port in ports]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        latencies = [
            res[1]
            for res in results
            if isinstance(res, tuple) and res[0] and res[1] is not None
        ]
        if any(isinstance(res, tuple) and res[0] for res in results):
            return True, min(latencies) if latencies else 0.5

    return await _icmp_ping_once(host, timeout=timeout)


def read_local_cpu_temp_c() -> float | None:
    """x86(homelab-host) 및 ARM(Raspberry Pi) 열 센서에서 CPU 섭씨 온도를 읽습니다."""
    thermal_root = Path("/sys/class/thermal")
    if not thermal_root.exists():
        return None

    zones = sorted(thermal_root.glob("thermal_zone*"))
    preferred_types = ("x86_pkg_temp", "cpu-thermal", "acpitz")

    for target_type in preferred_types:
        for zone in zones:
            try:
                zone_type = (zone / "type").read_text(encoding="utf-8").strip()
                if zone_type == target_type:
                    raw = (zone / "temp").read_text(encoding="utf-8").strip()
                    return round(int(raw) / 1000.0, 1)
            except (ValueError, OSError):
                continue

    fallback = thermal_root / "thermal_zone0" / "temp"
    if fallback.exists():
        try:
            raw = fallback.read_text(encoding="utf-8").strip()
            return round(int(raw) / 1000.0, 1)
        except (ValueError, OSError):
            return None
    return None


def read_local_system_metrics() -> HostSystemMetrics:
    """로컬 호스트(homelab-host 등)의 CPU 온도, Load, 메모리, 디스크 사용률을 수집합니다."""
    cpu_temp = read_local_cpu_temp_c()

    load_1m: float | None = None
    try:
        load_1m = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass

    mem_used_pct: float | None = None
    mem_total_gb: float | None = None
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            vals: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = parts[1].strip().split()[0]
                    vals[parts[0]] = int(num)
            total_kb = vals.get("MemTotal")
            avail_kb = vals.get("MemAvailable", vals.get("MemFree"))
            if total_kb and avail_kb is not None and total_kb > 0:
                mem_total_gb = round(total_kb / (1024 * 1024), 1)
                mem_used_pct = round(((total_kb - avail_kb) / total_kb) * 100.0, 1)
        except (ValueError, OSError):
            pass

    disk_used_pct: float | None = None
    disk_total_gb: float | None = None
    try:
        du = shutil.disk_usage("/")
        if du.total > 0:
            disk_total_gb = round(du.total / (1024**3), 1)
            disk_used_pct = round((du.used / du.total) * 100.0, 1)
    except OSError:
        pass

    return HostSystemMetrics(
        cpuTempC=cpu_temp,
        loadAvg1m=load_1m,
        memoryUsedPercent=mem_used_pct,
        memoryTotalGb=mem_total_gb,
        diskUsedPercent=disk_used_pct,
        diskTotalGb=disk_total_gb,
    )
