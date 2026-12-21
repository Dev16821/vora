"""Real-desktop chat smoke test.

Submits a prompt through the floating bar (diagnostic hook), waits for the
streamed reply and captures the window as evidence.

Run from the repository root with an interactive desktop session:
    py audit/desktop_chat_smoke.py
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "audit" / "artifacts"
PROMPT = "Reply with the single word BANANA."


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


def wait_for(predicate, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.1)
    return None


def main() -> int:
    import win32gui
    from PIL import Image, ImageGrab

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, VORA_SMOKE_SECONDS="22")
    process = subprocess.Popen(
        [sys.executable, "-m", "desktop", "--smoke", f"--smoke-prompt={PROMPT}"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        hwnd = wait_for(find_bar_window)
        if not hwnd:
            print("FAIL: VORA window never appeared")
            return 1
        # The prompt is submitted 1.2 s after start; leave time for the stream.
        time.sleep(16)
        rect = win32gui.GetWindowRect(hwnd)
        win32gui.SetWindowPos(
            hwnd,
            -1,  # HWND_TOPMOST
            0,
            0,
            0,
            0,
            0x0001 | 0x0002 | 0x0040,  # NOSIZE | NOMOVE | SHOWWINDOW
        )
        time.sleep(0.5)
        image = ImageGrab.grab(bbox=rect)
        shot = ARTIFACTS / "desktop_chat.png"
        image.save(shot)
        print(f"screenshot: {shot}")

        import win32ui

        width, height = rect[2] - rect[0], rect[3] - rect[1]
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        printed = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)
        info = bitmap.GetInfo()
        raw = bitmap.GetBitmapBits(True)
        window_shot = ARTIFACTS / "desktop_chat_window.png"
        Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), raw, "raw", "BGRX", 0, 1).save(window_shot)
        win32gui.DeleteObject(bitmap.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)
        print(f"window capture: {window_shot} (PrintWindow={printed})")
        print(f"window rect: {rect} foreground={win32gui.GetForegroundWindow()} bar={hwnd}")
        return 0
    finally:
        try:
            output, _ = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
        print("--- app output ---")
        print((output or "").strip())


if __name__ == "__main__":
    raise SystemExit(main())
