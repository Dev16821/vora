"""Global Ctrl+Space hotkey using the Win32 RegisterHotKey API."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

WM_HOTKEY = 0x0312
HOTKEY_ID = 0xB0BA
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20

try:
    user32 = ctypes.windll.user32
except AttributeError:  # non-Windows (tests/offscreen)
    user32 = None


def register(hwnd: int) -> bool:
    """Register Ctrl+Space for this window; False means it is already taken."""
    if user32 is None:
        return False
    return bool(user32.RegisterHotKey(hwnd, HOTKEY_ID, MOD_CONTROL | MOD_NOREPEAT, VK_SPACE))


def unregister(hwnd: int) -> None:
    if user32 is not None:
        user32.UnregisterHotKey(hwnd, HOTKEY_ID)


def is_hotkey_message(message_address: int) -> bool:
    """True when the raw Win32 MSG is our WM_HOTKEY."""
    if not message_address:
        return False
    try:
        msg = wintypes.MSG.from_address(int(message_address))
    except (TypeError, ValueError):
        return False
    return msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID
