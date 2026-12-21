"""Lightweight, on-demand Windows system monitoring engine for VORA."""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

import psutil

from . import desktop_vision

_lock = threading.Lock()
_disk_cache: dict[str, Any] = {"timestamp": None, "data": None}
_net_prev: dict[str, Any] = {"timestamp": None, "bytes_sent": 0, "bytes_recv": 0}


def _bytes_to_gb(num_bytes: int | float) -> float:
    return round(float(num_bytes) / (1024 ** 3), 2)


def _get_disk_metrics(disk_ttl_seconds: float) -> tuple[float, float, float]:
    now = time.monotonic()
    with _lock:
        cached_ts = _disk_cache["timestamp"]
        cached_data = _disk_cache["data"]
        if (
            cached_ts is not None
            and cached_data is not None
            and disk_ttl_seconds > 0
            and (now - cached_ts) < disk_ttl_seconds
        ):
            return cached_data

    drive = os.path.splitdrive(os.getcwd())[0]
    root = f"{drive}\\" if drive else os.path.abspath(os.sep)
    du = psutil.disk_usage(root)
    result = (_bytes_to_gb(du.used), _bytes_to_gb(du.total), round(float(du.percent), 1))

    with _lock:
        _disk_cache["timestamp"] = now
        _disk_cache["data"] = result
    return result


def _get_network_metrics() -> tuple[float, float, int, int]:
    now = time.monotonic()
    counters = psutil.net_io_counters()
    bytes_sent = int(counters.bytes_sent) if counters else 0
    bytes_recv = int(counters.bytes_recv) if counters else 0

    with _lock:
        prev_ts = _net_prev["timestamp"]
        prev_sent = _net_prev["bytes_sent"]
        prev_recv = _net_prev["bytes_recv"]

        _net_prev["timestamp"] = now
        _net_prev["bytes_sent"] = bytes_sent
        _net_prev["bytes_recv"] = bytes_recv

    if prev_ts is None:
        return 0.0, 0.0, bytes_sent, bytes_recv

    elapsed = now - prev_ts
    if elapsed <= 0:
        return 0.0, 0.0, bytes_sent, bytes_recv

    sent_delta = max(0, bytes_sent - prev_sent)
    recv_delta = max(0, bytes_recv - prev_recv)
    upload_kbps = round((sent_delta / 1024.0) / elapsed, 2)
    download_kbps = round((recv_delta / 1024.0) / elapsed, 2)
    return upload_kbps, download_kbps, bytes_sent, bytes_recv


def reset_caches() -> None:
    """Reset internal disk and network delta caches (useful for testing)."""
    with _lock:
        _disk_cache["timestamp"] = None
        _disk_cache["data"] = None
        _net_prev["timestamp"] = None
        _net_prev["bytes_sent"] = 0
        _net_prev["bytes_recv"] = 0


def get_system_metrics(disk_ttl_seconds: float = 5.0) -> dict[str, Any]:
    """Collect real CPU, RAM, Disk (TTL-cached), Network delta, Battery, and Active Window metrics.

    On-demand only; spawns no background threads when idle.
    """
    if disk_ttl_seconds < 0:
        raise ValueError("disk_ttl_seconds must be non-negative.")

    cpu_percent = round(float(psutil.cpu_percent(interval=None)), 1)

    vm = psutil.virtual_memory()
    ram_used_gb = _bytes_to_gb(vm.used)
    ram_total_gb = _bytes_to_gb(vm.total)
    ram_available_gb = _bytes_to_gb(vm.available)
    ram_percent = round(float(vm.percent), 1)

    disk_used_gb, disk_total_gb, disk_percent = _get_disk_metrics(disk_ttl_seconds)
    net_upload_kbps, net_download_kbps, net_bytes_sent, net_bytes_recv = _get_network_metrics()

    bat = psutil.sensors_battery()
    if bat is not None:
        battery_available = True
        battery_percent: Optional[float] = round(float(bat.percent), 1)
        charging: Optional[bool] = bool(bat.power_plugged)
    else:
        battery_available = False
        battery_percent = None
        charging = None

    active_window_title = ""
    active_process = ""
    active_pid: Optional[int] = None
    try:
        win_info = desktop_vision.active_window()
        if isinstance(win_info, dict):
            active_window_title = str(win_info.get("title") or "")
            active_process = str(win_info.get("process_name") or "")
            raw_pid = win_info.get("pid")
            active_pid = int(raw_pid) if raw_pid else None
    except Exception:
        pass

    return {
        "ok": True,
        "cpu_percent": cpu_percent,
        "ram_used_gb": ram_used_gb,
        "ram_total_gb": ram_total_gb,
        "ram_available_gb": ram_available_gb,
        "ram_percent": ram_percent,
        "disk_used_gb": disk_used_gb,
        "disk_total_gb": disk_total_gb,
        "disk_percent": disk_percent,
        "net_upload_kbps": net_upload_kbps,
        "net_download_kbps": net_download_kbps,
        "net_bytes_sent": net_bytes_sent,
        "net_bytes_recv": net_bytes_recv,
        "battery_available": battery_available,
        "battery_percent": battery_percent,
        "charging": charging,
        "active_window_title": active_window_title,
        "active_process": active_process,
        "active_pid": active_pid,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
