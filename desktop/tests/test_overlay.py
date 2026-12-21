import base64

from PySide6 import QtCore, QtGui

from desktop.overlay import Annotation, OverlayWindow


def _png_base64() -> str:
    pixmap = QtGui.QPixmap(8, 8)
    pixmap.fill(QtGui.QColor("#ff0000"))
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


def test_overlay_disabled_by_default(qapp):
    overlay = OverlayWindow()
    assert overlay.enabled is False
    assert overlay.isVisible() is False
    overlay.deleteLater()


def test_enable_show_and_clear(qapp):
    overlay = OverlayWindow()
    overlay.enable(True)
    assert overlay.enabled is True
    assert overlay.isVisible() is True
    overlay.enable(False)
    assert overlay.isVisible() is False
    overlay.deleteLater()


def test_notifications_expire(qapp):
    overlay = OverlayWindow()
    overlay.enable(True)
    overlay.notify("Title", "Body")
    assert len(overlay._notifications) == 1
    overlay._notifications[0].expires = 0
    overlay._tick()
    assert overlay._notifications == []
    overlay.deleteLater()


def test_screenshot_and_highlights_paint(qapp):
    overlay = OverlayWindow()
    overlay.enable(True)
    overlay.show_screenshot(_png_base64())
    assert overlay._screenshot is not None
    overlay.highlight([Annotation(x=10, y=10, width=120, height=60, text="Notepad")])
    assert overlay._highlights is not None
    pixmap = overlay.grab()  # forces paintEvent
    assert not pixmap.isNull()
    overlay.clear()
    assert overlay._screenshot is None and overlay._highlights is None
    overlay.deleteLater()


def test_invalid_screenshot_ignored(qapp):
    overlay = OverlayWindow()
    overlay.enable(True)
    overlay.show_screenshot("not-base64!!")
    assert overlay._screenshot is None
    overlay.deleteLater()
