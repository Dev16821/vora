"""On-demand Windows desktop vision and optional local OCR engine for VORA."""

from __future__ import annotations

import base64
import io
import os
import shutil
from pathlib import Path
from typing import Any, Optional

import psutil


def _find_tesseract_cmd() -> Optional[str]:
    which_hit = shutil.which("tesseract")
    if which_hit:
        return which_hit
    default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_win.exists():
        return str(default_win)
    return None


def _run_local_ocr(pil_image: Any) -> dict[str, Any]:
    """Run optional local Tesseract OCR with optional OpenCV preprocessing."""
    try:
        import pytesseract
    except ImportError:
        return {
            "ocr_available": False,
            "ocr_text": "",
            "ocr_error": "pytesseract package is not installed.",
        }

    tesseract_cmd = _find_tesseract_cmd()
    if not tesseract_cmd:
        return {
            "ocr_available": False,
            "ocr_text": "",
            "ocr_error": "Tesseract binary is not installed locally.",
        }

    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    target_img = pil_image

    try:
        import cv2
        import numpy as np

        arr = np.array(pil_image.convert("RGB"))
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        target_img = thresh
    except ImportError:
        pass

    try:
        text = pytesseract.image_to_string(target_img).strip()
        return {"ocr_available": True, "ocr_text": text, "ocr_error": None}
    except Exception as exc:
        return {"ocr_available": False, "ocr_text": "", "ocr_error": str(exc)}


def capture_screenshot(
    save_path: Optional[str] = None,
    ocr: bool = False,
    region: Optional[tuple[int, int, int, int]] = None,
    include_base64: bool = False,
) -> dict[str, Any]:
    """Capture a single on-demand screenshot (never polls or records continuously)."""
    if region is not None:
        left, top, width, height = region
        if width <= 0 or height <= 0:
            raise ValueError("region width and height must be positive.")

    img = None
    backend = "pillow"
    try:
        import mss
        from PIL import Image

        backend = "mss"
        with mss.mss() as sct:
            if region is not None:
                monitor = {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
            else:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(monitor)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
    except ImportError:
        from PIL import ImageGrab

        bbox = None
        if region is not None:
            left, top, width, height = region
            bbox = (left, top, left + width, top + height)
        img = ImageGrab.grab(bbox=bbox)

    saved_file: Optional[str] = None
    if save_path:
        out_path = Path(save_path).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path), format="PNG")
        saved_file = str(out_path)

    b64_data: Optional[str] = None
    if include_base64 or not saved_file:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    result: dict[str, Any] = {
        "ok": True,
        "backend": backend,
        "width": img.width,
        "height": img.height,
        "path": saved_file,
    }
    if b64_data is not None:
        result["image_base64"] = b64_data

    if ocr:
        result.update(_run_local_ocr(img))
    else:
        result["ocr_available"] = _find_tesseract_cmd() is not None
        result["ocr_text"] = ""
        result["ocr_error"] = None

    return result


def _process_name_for_pid(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return ""


def _window_info_from_hwnd(hwnd: int) -> Optional[dict[str, Any]]:
    import win32gui
    import win32process

    title = win32gui.GetWindowText(hwnd)
    if not title or not title.strip():
        return None
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    return {
        "hwnd": int(hwnd),
        "title": title.strip(),
        "pid": int(pid),
        "process_name": _process_name_for_pid(int(pid)),
        "minimized": bool(win32gui.IsIconic(hwnd)),
        "rect": {
            "left": int(left),
            "top": int(top),
            "right": int(right),
            "bottom": int(bottom),
            "width": max(0, int(right - left)),
            "height": max(0, int(bottom - top)),
        },
    }


def list_windows() -> list[dict[str, Any]]:
    """List visible top-level desktop windows on Windows."""
    try:
        import win32gui
    except ImportError:
        return []

    windows: list[dict[str, Any]] = []

    def _enum_cb(hwnd: int, _: Any) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        info = _window_info_from_hwnd(hwnd)
        if info is not None:
            windows.append(info)
        return True

    win32gui.EnumWindows(_enum_cb, None)
    return windows


def active_window() -> dict[str, Any]:
    """Return metadata for the currently active foreground window."""
    try:
        import win32gui
    except ImportError:
        return {"ok": False, "error": "pywin32 is not installed."}

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return {"ok": False, "hwnd": 0, "title": "", "pid": 0, "process_name": ""}

    info = _window_info_from_hwnd(hwnd)
    if info is None:
        return {"ok": True, "hwnd": int(hwnd), "title": "", "pid": 0, "process_name": ""}
    return {"ok": True, **info}


def inspect_ui_elements(hwnd: Optional[int] = None, max_elements: int = 100) -> list[dict[str, Any]]:
    """Inspect child UI elements of the target or active foreground window."""
    if max_elements <= 0:
        raise ValueError("max_elements must be positive.")

    try:
        import uiautomation as auto

        root = auto.ControlFromHandle(hwnd) if hwnd else auto.GetForegroundControl()
        if root is None:
            return []
        elements: list[dict[str, Any]] = []
        for child in root.GetChildren():
            rect = child.BoundingRectangle
            elements.append(
                {
                    "name": child.Name or "",
                    "control_type": child.ControlTypeName or "",
                    "automation_id": child.AutomationId or "",
                    "class_name": child.ClassName or "",
                    "enabled": bool(child.IsEnabled),
                    "rect": {
                        "left": int(rect.left),
                        "top": int(rect.top),
                        "right": int(rect.right),
                        "bottom": int(rect.bottom),
                    },
                }
            )
            if len(elements) >= max_elements:
                break
        return elements
    except ImportError:
        pass

    try:
        import win32gui
    except ImportError:
        return []

    target_hwnd = hwnd or win32gui.GetForegroundWindow()
    if not target_hwnd:
        return []

    elements = []

    def _child_cb(child_hwnd: int, _: Any) -> bool:
        if len(elements) >= max_elements:
            return False
        try:
            left, top, right, bottom = win32gui.GetWindowRect(child_hwnd)
            elements.append(
                {
                    "hwnd": int(child_hwnd),
                    "class_name": win32gui.GetClassName(child_hwnd) or "",
                    "name": (win32gui.GetWindowText(child_hwnd) or "").strip(),
                    "visible": bool(win32gui.IsWindowVisible(child_hwnd)),
                    "enabled": bool(win32gui.IsWindowEnabled(child_hwnd)),
                    "rect": {
                        "left": int(left),
                        "top": int(top),
                        "right": int(right),
                        "bottom": int(bottom),
                    },
                }
            )
        except Exception:
            pass
        return len(elements) < max_elements

    try:
        win32gui.EnumChildWindows(target_hwnd, _child_cb, None)
    except Exception:
        pass
    return elements
