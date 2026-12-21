"""Measure desktop-shell startup, idle CPU and RAM.

Run from the repository root:
    py audit/desktop_perf.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def find_bar_window() -> int | None:
    import win32gui

    found: list[int] = []

    def callback(hwnd: int, _extra) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "VORA":
            found.append(hwnd)
            return False
        return True

    win32gui.EnumWindows(callback, None)
    return found[0] if found else None


def main() -> int:
    import psutil

    env = dict(os.environ, VORA_SMOKE_SECONDS="18")
    started = time.perf_counter()
    process = subprocess.Popen(
        [sys.executable, "-m", "desktop", "--smoke"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        handle = None
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            handle = find_bar_window()
            if handle:
                break
            time.sleep(0.05)
        startup_s = time.perf_counter() - started
        if not handle:
            print(json.dumps({"error": "window never appeared"}))
            return 1

        proc = psutil.Process(process.pid)
        proc.cpu_percent(None)
        time.sleep(10)
        cpu = proc.cpu_percent(None)
        memory = proc.memory_info()
        result = {
            "startup_to_window_s": round(startup_s, 2),
            "idle_cpu_percent_over_10s": cpu,
            "rss_mb": round(memory.rss / (1024 * 1024), 1),
            "private_mb": round(memory.private / (1024 * 1024), 1),
            "threads": proc.num_threads(),
            "handles": proc.num_handles() if hasattr(proc, "num_handles") else None,
            "children": [child.name() for child in proc.children()],
        }
        print(json.dumps(result, indent=2))
        return 0
    finally:
        try:
            process.wait(timeout=25)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
