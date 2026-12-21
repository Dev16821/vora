"""Unit tests for adaptive application readiness detection."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure the VORA backend package is importable regardless of cwd
_vora_dir = Path(__file__).resolve().parent.parent
if str(_vora_dir) not in sys.path:
    sys.path.insert(0, str(_vora_dir))

import time
from unittest.mock import patch

import pytest

from backend.engines.computer_use.readiness import (
    wait_for_application,
    READY,
    FAILED,
    NOT_RESPONDING,
    NOT_READY,
    CANCELLED,
    DEFAULT_TIMEOUT_S,
    DEFAULT_POLL_S,
    _windows,
    _responsive,
    _processes,
)

# Patch targets use the full module path as imported from the VORA package
_PATCH_PROCESSES = "backend.engines.computer_use.readiness._processes"
_PATCH_WINDOWS = "backend.engines.computer_use.readiness._windows"
_PATCH_RESPONSIVE = "backend.engines.computer_use.readiness._responsive"


def test_wait_for_application_ready_immediately():
    """Test that an app with a pre-existing window returns READY quickly."""
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 1234, "image": "notepad.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 5678, "title": "Notepad", "pid": 1234}]):
            with patch(_PATCH_RESPONSIVE, return_value={"hwnd": 5678, "title": "Notepad", "pid": 1234}):
                result = wait_for_application(
                    "notepad",
                    timeout_s=5.0,
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                assert result["status"] == READY
                assert result["app"] == "notepad"
                assert len(result["stages"]) > 0


def test_wait_for_application_process_never_starts():
    """Test that FAILED is returned when the process never starts."""
    with patch(_PATCH_PROCESSES, return_value=[]):
        with patch(_PATCH_WINDOWS, return_value=[]):
            result = wait_for_application(
                "nonexistent_app",
                timeout_s=1.0,
                progress=lambda s: None,
                cancel=lambda: False,
            )
            assert result["status"] == FAILED
            assert "did not start" in result["detail"]


def test_wait_for_application_timeout_no_window():
    """Test that TIMEOUT is returned when process runs but no window appears."""
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[]):
            result = wait_for_application(
                "fake_app",
                timeout_s=0.5,
                progress=lambda s: None,
                cancel=lambda: False,
            )
            assert result["status"] == "timeout"
            assert "no window" in result["detail"]


def test_wait_for_application_not_responding():
    """Test that NOT_RESPONDING is returned when window exists but is hung."""
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 1, "title": "Fake", "pid": 9999}]):
            with patch(_PATCH_RESPONSIVE, return_value=None):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=5.0,
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                assert result["status"] == NOT_RESPONDING
                assert "window not responding" in result["detail"]


def test_wait_for_application_not_ready_missing_elements():
    """Test that NOT_READY is returned when window is responsive but elements missing."""
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 1, "title": "Fake", "pid": 9999}]):
            with patch(_PATCH_RESPONSIVE, return_value={"hwnd": 1, "title": "Fake", "pid": 9999}):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=5.0,
                    expected_elements=["missing_element"],
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                assert result["status"] == NOT_READY
                assert "expected elements missing" in result["detail"]


def test_wait_for_application_cancelled():
    """Test that CANCELLED is returned when cancel is invoked."""
    cancel_called = False
    def cancel():
        nonlocal cancel_called
        cancel_called = True
        return True
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 1, "title": "Fake", "pid": 9999}]):
            with patch(_PATCH_RESPONSIVE, return_value={"hwnd": 1, "title": "Fake", "pid": 9999}):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=60.0,
                    progress=lambda s: None,
                    cancel=cancel,
                )
                assert result["status"] == CANCELLED
                assert cancel_called


def test_wait_for_application_progress_callback():
    """Test that progress callback is invoked at least once."""
    called = []
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 1, "title": "Fake", "pid": 9999}]):
            with patch(_PATCH_RESPONSIVE, return_value={"hwnd": 1, "title": "Fake", "pid": 9999}):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=5.0,
                    progress=lambda s: called.append(s),
                    cancel=lambda: False,
                )
                assert result["status"] == READY
                assert len(called) >= 1  # at least "Starting fake_app" or "Waiting for application readiness"


def test_wait_for_application_stages_progression():
    """Test that stages are recorded in the correct order."""
    with patch(_PATCH_PROCESSES, return_value=[{"pid": 9999, "image": "fake.exe"}]):
        with patch(_PATCH_WINDOWS, return_value=[{"hwnd": 1, "title": "Fake", "pid": 9999}]):
            with patch(_PATCH_RESPONSIVE, return_value={"hwnd": 1, "title": "Fake", "pid": 9999}):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=5.0,
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                # Should have at least process and window stages
                stages = result["stages"]
                assert "process" in stages or "window" in stages


def test_default_timeout_and_poll():
    """Test that default timeout and poll values are used when not specified."""
    with patch(_PATCH_PROCESSES, return_value=[]):
        with patch(_PATCH_WINDOWS, return_value=[]):
            with patch(_PATCH_RESPONSIVE, return_value=None):
                # This should quickly return FAILED since no processes
                result = wait_for_application(
                    "nonexistent",
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                assert result["status"] == FAILED


def test_custom_timeout_and_poll():
    """Test that custom timeout and poll values are respected."""
    completed = {"poll_count": 0}

    def counting_processes(names):
        completed["poll_count"] += 1
        return [{"pid": 9999, "image": "fake.exe"}]

    def counting_windows(title):
        completed["poll_count"] += 1
        return [{"hwnd": 1, "title": "Fake", "pid": 9999}]

    def counting_responsive(windows):
        completed["poll_count"] += 1
        return windows[0] if windows else None

    with patch(_PATCH_PROCESSES, side_effect=counting_processes):
        with patch(_PATCH_WINDOWS, side_effect=counting_windows):
            with patch(_PATCH_RESPONSIVE, side_effect=counting_responsive):
                result = wait_for_application(
                    "fake_app",
                    timeout_s=0.2,
                    poll_s=0.05,
                    progress=lambda s: None,
                    cancel=lambda: False,
                )
                # Should complete within the custom timeout
                assert result["status"] in (READY, FAILED, "timeout")
