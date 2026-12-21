"""Desktop perception: screen geometry, DPI, active window and window list."""

from __future__ import annotations

import ctypes
from typing import Any, Optional

from backend.engines import desktop_vision

from .schemas import Observation

_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79
_LOGPIXELSX = 88

_dpi_ready = False


def ensure_dpi_awareness() -> bool:
    """Make this process DPI-aware so coordinates match physical pixels."""
    global _dpi_ready
    if _dpi_ready:
        return True
    try:
        user32 = ctypes.windll.user32
        try:
            # PER_MONITOR_AWARE_V2
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                _dpi_ready = True
                return True
        except (AttributeError, OSError):
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            _dpi_ready = True
            return True
        except (AttributeError, OSError):
            pass
        user32.SetProcessDPIAware()
        _dpi_ready = True
        return True
    except (AttributeError, OSError):
        return False


def _get_dpi() -> int:
    user32 = ctypes.windll.user32
    try:
        dpi = int(user32.GetDpiForSystem())
        if dpi > 0:
            return dpi
    except (AttributeError, OSError):
        pass
    try:
        gdi32 = ctypes.windll.gdi32
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.GetDC.restype = ctypes.c_void_p
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi32.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gdi32.GetDeviceCaps.restype = ctypes.c_int
        hdc = user32.GetDC(None)
        try:
            return int(gdi32.GetDeviceCaps(hdc, _LOGPIXELSX)) or 96
        finally:
            user32.ReleaseDC(None, hdc)
    except (AttributeError, OSError, ctypes.ArgumentError):
        return 96


def screen_info() -> dict[str, Any]:
    """Primary screen size plus virtual-desktop bounds and DPI scale."""
    ensure_dpi_awareness()
    try:
        user32 = ctypes.windll.user32
        width = int(user32.GetSystemMetrics(_SM_CXSCREEN))
        height = int(user32.GetSystemMetrics(_SM_CYSCREEN))
        virtual = {
            "x": int(user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)),
            "y": int(user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)),
            "width": int(user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN)),
            "height": int(user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN)),
        }
    except (AttributeError, OSError):
        width = height = 0
        virtual = {"x": 0, "y": 0, "width": 0, "height": 0}
    dpi = _get_dpi()
    return {
        "width": width,
        "height": height,
        "virtual": virtual,
        "dpi": dpi,
        "scale": round(dpi / 96.0, 2),
        "dpi_aware": _dpi_ready,
    }


def observe(include_windows: bool = True) -> Observation:
    """Read the current desktop state (no screenshot unless asked)."""
    try:
        active = desktop_vision.active_window()
    except Exception as exc:  # noqa: BLE001 - engine should not crash the API
        active = {"ok": False, "error": str(exc)}
    windows: list[dict[str, Any]] = []
    if include_windows:
        try:
            windows = desktop_vision.list_windows()
        except Exception:  # noqa: BLE001
            windows = []
    return Observation(screen=screen_info(), active_window=active, windows=windows)


def screenshot(save_path: Optional[str] = None) -> dict[str, Any]:
    """Capture one screenshot on demand (never continuously)."""
    result = desktop_vision.capture_screenshot(save_path=save_path, include_base64=save_path is None)
    return result
