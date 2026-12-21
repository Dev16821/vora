"""Physical smoke test of the desktop shell: window, position, global hotkey.

Run from the repository root with a desktop session available:
    py audit/desktop_smoke.py

Starts ``python -m desktop --smoke`` (auto-exits after 8 s), finds the VORA
window, sends Ctrl+Space with synthetic key events and checks that the window
visibility toggles both ways.
"""

from __future__ import annotations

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
        if not win32gui.IsWindowVisible(hwnd):
            return True
        if win32gui.GetWindowText(hwnd) == "VORA":
            found.append(hwnd)
            return False
        return True

    win32gui.EnumWindows(callback, None)
    return found[0] if found else None


def window_visible(hwnd: int) -> bool:
    import win32gui

    return bool(win32gui.IsWindowVisible(hwnd))


def send_ctrl_space() -> None:
    import win32api
    import win32con

    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_SPACE, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_SPACE, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)


def wait_for(predicate, timeout: float = 6.0, interval: float = 0.1):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def main() -> int:
    process = subprocess.Popen(
        [sys.executable, "-m", "desktop", "--smoke"],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        hwnd = wait_for(find_bar_window, timeout=10)
        if not hwnd:
            print("FAIL: VORA window never appeared")
            return 1
        import win32api
        import win32gui

        rect = win32gui.GetWindowRect(hwnd)
        screen_width = win32api.GetSystemMetrics(0)
        print(f"PASS: window found hwnd={hwnd} rect={rect} screen_width={screen_width}")
        print(f"      visible at start: {window_visible(hwnd)}")

        send_ctrl_space()
        hidden = wait_for(lambda: not window_visible(hwnd), timeout=3)
        print(("PASS" if hidden else "FAIL") + ": Ctrl+Space hides the bar")

        send_ctrl_space()
        shown = wait_for(lambda: window_visible(hwnd), timeout=3)
        print(("PASS" if shown else "FAIL") + ": Ctrl+Space shows the bar again")
        return 0 if (hidden and shown) else 2
    finally:
        try:
            remaining = 12 - time.monotonic()
            output, _ = process.communicate(timeout=max(1, remaining))
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
        print("--- app output ---")
        print((output or "").strip())


if __name__ == "__main__":
    raise SystemExit(main())
