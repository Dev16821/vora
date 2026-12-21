"""Offline-first Windows mouse and keyboard input control engine for VORA."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Any, Callable, Optional

_emergency_stop_checker: Optional[Callable[[], bool]] = None

# Windows mouse_event flags
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800

# Windows keybd_event / SendInput constants
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_WHEEL_DELTA = 120

_VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    **{f"f{i}": 0x70 + (i - 1) for i in range(1, 13)},
    **{chr(c): c for c in range(ord("0"), ord("9") + 1)},
    **{chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)},
}


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


def _user32() -> Any:
    return ctypes.windll.user32


def set_emergency_stop_checker(fn: Optional[Callable[[], bool]]) -> None:
    """Register a callback returning True when emergency stop is active."""
    global _emergency_stop_checker
    _emergency_stop_checker = fn


def _check_emergency_stop() -> None:
    if _emergency_stop_checker is not None and _emergency_stop_checker():
        raise RuntimeError("Emergency stop is active; input action aborted.")


def get_screen_bounds() -> tuple[int, int, int, int]:
    """Return virtual screen bounds as (min_x, min_y, max_x, max_y)."""
    u32 = _user32()
    min_x = int(u32.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
    min_y = int(u32.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
    width = int(u32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
    height = int(u32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
    if width <= 0 or height <= 0:
        width = int(u32.GetSystemMetrics(0)) or 1920
        height = int(u32.GetSystemMetrics(1)) or 1080
        return 0, 0, width - 1, height - 1
    return min_x, min_y, min_x + width - 1, min_y + height - 1


def _validate_coordinates(x: int, y: int) -> tuple[int, int]:
    if not isinstance(x, int) or not isinstance(y, int):
        raise ValueError("Coordinates x and y must be integers.")
    min_x, min_y, max_x, max_y = get_screen_bounds()
    if x < min_x or x > max_x or y < min_y or y > max_y:
        raise ValueError(
            f"Coordinates ({x}, {y}) are outside screen bounds ({min_x}..{max_x}, {min_y}..{max_y})."
        )
    return x, y


def move_mouse(x: int, y: int) -> dict[str, Any]:
    """Move the mouse cursor to (x, y) after bounds and emergency-stop checks."""
    _check_emergency_stop()
    vx, vy = _validate_coordinates(x, y)
    _user32().SetCursorPos(vx, vy)
    return {"ok": True, "action": "move_mouse", "x": vx, "y": vy}


def _button_flags(button: str) -> tuple[int, int]:
    btn = button.strip().lower()
    if btn == "left":
        return _MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP
    if btn == "right":
        return _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP
    if btn == "middle":
        return _MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP
    raise ValueError(f"Unsupported mouse button: {button}")


def click(
    x: Optional[int] = None,
    y: Optional[int] = None,
    clicks: int = 1,
    button: str = "left",
) -> dict[str, Any]:
    """Click the mouse at (x, y) or the current cursor position."""
    _check_emergency_stop()
    if clicks <= 0 or clicks > 5:
        raise ValueError("clicks must be between 1 and 5.")
    down_flag, up_flag = _button_flags(button)

    if (x is None) != (y is None):
        raise ValueError("Both x and y must be provided together, or neither.")
    if x is not None and y is not None:
        vx, vy = _validate_coordinates(x, y)
        _user32().SetCursorPos(vx, vy)

    u32 = _user32()
    for i in range(clicks):
        _check_emergency_stop()
        u32.mouse_event(down_flag, 0, 0, 0, 0)
        u32.mouse_event(up_flag, 0, 0, 0, 0)
        if i < clicks - 1:
            time.sleep(0.05)

    return {"ok": True, "action": "click", "x": x, "y": y, "clicks": clicks, "button": button.lower()}


def double_click(x: Optional[int] = None, y: Optional[int] = None, button: str = "left") -> dict[str, Any]:
    """Double-click the mouse at (x, y) or the current cursor position."""
    return click(x=x, y=y, clicks=2, button=button)


def right_click(x: Optional[int] = None, y: Optional[int] = None) -> dict[str, Any]:
    """Right-click the mouse at (x, y) or the current cursor position."""
    return click(x=x, y=y, clicks=1, button="right")


def scroll(clicks: int, x: Optional[int] = None, y: Optional[int] = None) -> dict[str, Any]:
    """Scroll the mouse wheel (positive=up, negative=down)."""
    _check_emergency_stop()
    if not isinstance(clicks, int) or clicks == 0:
        raise ValueError("clicks must be a non-zero integer.")
    if (x is None) != (y is None):
        raise ValueError("Both x and y must be provided together, or neither.")
    if x is not None and y is not None:
        vx, vy = _validate_coordinates(x, y)
        _user32().SetCursorPos(vx, vy)

    _user32().mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(clicks * _WHEEL_DELTA), 0)
    return {"ok": True, "action": "scroll", "clicks": clicks, "x": x, "y": y}


def drag(x: int, y: int, to_x: int, to_y: int, button: str = "left") -> dict[str, Any]:
    """Drag the mouse from (x, y) to (to_x, to_y)."""
    _check_emergency_stop()
    sx, sy = _validate_coordinates(x, y)
    ex, ey = _validate_coordinates(to_x, to_y)
    down_flag, up_flag = _button_flags(button)

    u32 = _user32()
    u32.SetCursorPos(sx, sy)
    u32.mouse_event(down_flag, 0, 0, 0, 0)
    try:
        time.sleep(0.03)
        _check_emergency_stop()
        u32.SetCursorPos(ex, ey)
        time.sleep(0.03)
    finally:
        u32.mouse_event(up_flag, 0, 0, 0, 0)

    return {
        "ok": True,
        "action": "drag",
        "from": {"x": sx, "y": sy},
        "to": {"x": ex, "y": ey},
        "button": button.lower(),
    }


def _send_unicode_char(ch: str) -> None:
    code = ord(ch)
    down = _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=None)),
    )
    up = _INPUT(
        type=_INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
        ),
    )
    arr = (_INPUT * 2)(down, up)
    _user32().SendInput(2, arr, ctypes.sizeof(_INPUT))


def type_text(text: str, interval: float = 0.0) -> dict[str, Any]:
    """Type Unicode text using Windows SendInput with emergency-stop checks."""
    _check_emergency_stop()
    if not isinstance(text, str) or not text:
        raise ValueError("text must be a non-empty string.")
    if len(text) > 5000:
        raise ValueError("text exceeds maximum safe length of 5000 characters.")

    for ch in text:
        _check_emergency_stop()
        if ch == "\n":
            _user32().keybd_event(_VK_MAP["enter"], 0, 0, 0)
            _user32().keybd_event(_VK_MAP["enter"], 0, _KEYEVENTF_KEYUP, 0)
        else:
            _send_unicode_char(ch)
        if interval > 0:
            time.sleep(interval)

    return {"ok": True, "action": "type_text", "length": len(text)}


def press_shortcut(keys: list[str]) -> dict[str, Any]:
    """Press and release a keyboard shortcut combination (e.g. ['ctrl', 'c'])."""
    _check_emergency_stop()
    if not keys:
        raise ValueError("keys must be a non-empty list of key names.")

    vk_codes: list[int] = []
    for raw_key in keys:
        norm = str(raw_key).strip().lower()
        if norm not in _VK_MAP:
            raise ValueError(f"Unsupported key in shortcut: {raw_key}")
        vk_codes.append(_VK_MAP[norm])

    u32 = _user32()
    pressed: list[int] = []
    try:
        for vk in vk_codes:
            _check_emergency_stop()
            u32.keybd_event(vk, 0, 0, 0)
            pressed.append(vk)
            time.sleep(0.01)
    finally:
        for vk in reversed(pressed):
            u32.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)

    return {"ok": True, "action": "press_shortcut", "keys": [str(k).lower() for k in keys]}


def select_all() -> dict[str, Any]:
    """Send Ctrl+A."""
    return press_shortcut(["ctrl", "a"])


def copy() -> dict[str, Any]:
    """Send Ctrl+C."""
    return press_shortcut(["ctrl", "c"])


def paste() -> dict[str, Any]:
    """Send Ctrl+V."""
    return press_shortcut(["ctrl", "v"])
