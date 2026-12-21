"""Unit tests for Phase 2 system_monitor engine."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from engines import system_monitor


def test_get_system_metrics_real_schema() -> None:
    system_monitor.reset_caches()
    metrics = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)
    assert metrics["ok"] is True

    expected_keys = {
        "ok",
        "cpu_percent",
        "ram_used_gb",
        "ram_total_gb",
        "ram_available_gb",
        "ram_percent",
        "disk_used_gb",
        "disk_total_gb",
        "disk_percent",
        "net_upload_kbps",
        "net_download_kbps",
        "net_bytes_sent",
        "net_bytes_recv",
        "battery_available",
        "battery_percent",
        "charging",
        "active_window_title",
        "active_process",
        "active_pid",
        "timestamp",
    }
    assert expected_keys.issubset(metrics.keys())
    assert 0.0 <= metrics["cpu_percent"] <= 100.0
    assert metrics["ram_total_gb"] > 0
    assert 0.0 <= metrics["ram_percent"] <= 100.0
    assert metrics["disk_total_gb"] > 0
    assert 0.0 <= metrics["disk_percent"] <= 100.0
    assert metrics["net_upload_kbps"] >= 0.0
    assert metrics["net_download_kbps"] >= 0.0


def test_disk_ttl_caching() -> None:
    system_monitor.reset_caches()
    fake_disk = SimpleNamespace(used=50 * (1024**3), total=100 * (1024**3), percent=50.0)

    with patch("engines.system_monitor.psutil.disk_usage", return_value=fake_disk) as disk_spy, patch(
        "engines.system_monitor.time.monotonic", side_effect=[100.0, 100.0, 102.0, 102.0, 110.0, 110.0]
    ):
        m1 = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)
        m2 = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)
        m3 = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)

    assert m1["disk_percent"] == 50.0
    assert m2["disk_percent"] == 50.0
    assert m3["disk_percent"] == 50.0
    assert disk_spy.call_count == 2


def test_network_delta_throughput() -> None:
    system_monitor.reset_caches()
    c1 = SimpleNamespace(bytes_sent=10_000, bytes_recv=20_000)
    # +2048 bytes sent, +4096 bytes recv over 2.0s => 1.0 KB/s up, 2.0 KB/s down
    c2 = SimpleNamespace(bytes_sent=12_048, bytes_recv=24_096)

    with patch("engines.system_monitor.psutil.net_io_counters", side_effect=[c1, c2]), patch(
        "engines.system_monitor.time.monotonic", side_effect=[10.0, 10.0, 12.0, 12.0]
    ):
        first = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)
        second = system_monitor.get_system_metrics(disk_ttl_seconds=5.0)

    assert first["net_upload_kbps"] == 0.0
    assert first["net_download_kbps"] == 0.0
    assert second["net_upload_kbps"] == 1.0
    assert second["net_download_kbps"] == 2.0


def test_battery_absent_and_active_window_fallback() -> None:
    system_monitor.reset_caches()
    with patch("engines.system_monitor.psutil.sensors_battery", return_value=None), patch(
        "engines.system_monitor.desktop_vision.active_window", side_effect=RuntimeError("no gui")
    ):
        metrics = system_monitor.get_system_metrics()

    assert metrics["battery_available"] is False
    assert metrics["battery_percent"] is None
    assert metrics["charging"] is None
    assert metrics["active_window_title"] == ""
    assert metrics["active_process"] == ""
    assert metrics["active_pid"] is None


def test_invalid_disk_ttl_raises() -> None:
    with pytest.raises(ValueError):
        system_monitor.get_system_metrics(disk_ttl_seconds=-1.0)
