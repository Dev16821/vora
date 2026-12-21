"""Render the settings window and overlay with live backend data to PNG files.

Run from the repository root with the backend running:
    py audit/desktop_visual_smoke.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
ARTIFACTS = ROOT / "audit" / "artifacts"

from PySide6 import QtCore, QtWidgets  # noqa: E402

from desktop.api_client import ApiClient  # noqa: E402
from desktop.config import DesktopConfig  # noqa: E402
from desktop.overlay import Annotation, OverlayWindow  # noqa: E402
from desktop.settings_window import SettingsWindow  # noqa: E402


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication([])
    client = ApiClient()
    config = DesktopConfig(ARTIFACTS / "desktop-visual.json")

    settings = SettingsWindow(client, config)
    settings.resize(820, 600)
    settings.show()

    overlay = OverlayWindow()
    overlay.enable(True)

    def capture() -> None:
        settings.grab().save(str(ARTIFACTS / "desktop_settings.png"))
        overlay.notify("VORA approval needed", "Close Notepad (PID 1234) requested by the assistant.")
        overlay.highlight(
            [
                Annotation(x=80, y=120, width=420, height=180, text="Notepad - Untitled"),
                Annotation(x=560, y=360, width=300, height=140, text="Task Manager"),
            ]
        )
        overlay.grab().save(str(ARTIFACTS / "desktop_overlay.png"))
        print(f"saved {ARTIFACTS / 'desktop_settings.png'}")
        print(f"saved {ARTIFACTS / 'desktop_overlay.png'}")
        overlay.enable(False)
        settings.close()
        app.quit()

    QtCore.QTimer.singleShot(4000, capture)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
