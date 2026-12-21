"""Windows system-tray icon and menu."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets


def make_icon(size: int = 32) -> QtGui.QIcon:
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor("#14121F"))
    painter.drawRoundedRect(0, 0, size, size, size * 0.28, size * 0.28)

    pen = QtGui.QPen(QtGui.QColor("#8B7CFF"), max(2.0, size * 0.10))
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(QtCore.QPointF(size * 0.26, size * 0.30), QtCore.QPointF(size * 0.50, size * 0.70))
    painter.drawLine(QtCore.QPointF(size * 0.50, size * 0.70), QtCore.QPointF(size * 0.74, size * 0.30))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor("#55D6BE"))
    painter.drawEllipse(QtCore.QPointF(size * 0.50, size * 0.70), size * 0.06, size * 0.06)
    painter.end()
    return QtGui.QIcon(pixmap)


class VoraTray(QtCore.QObject):
    open_requested = QtCore.Signal()
    hide_requested = QtCore.Signal()
    settings_requested = QtCore.Signal()
    dashboard_requested = QtCore.Signal()
    overlay_requested = QtCore.Signal()
    emergency_requested = QtCore.Signal()
    exit_requested = QtCore.Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.tray: QtWidgets.QSystemTrayIcon | None = None
        if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
            return

        self.tray = QtWidgets.QSystemTrayIcon(make_icon(), parent)
        self.tray.setToolTip("VORA - Ctrl+Space")
        menu = QtWidgets.QMenu()
        self._add(menu, "Open VORA", self.open_requested)
        self._add(menu, "Hide", self.hide_requested)
        menu.addSeparator()
        self._add(menu, "Settings…", self.settings_requested)
        self._add(menu, "Open dashboard", self.dashboard_requested)
        self._add(menu, "Overlay: preview screen", self.overlay_requested)
        menu.addSeparator()
        self._add(menu, "Emergency stop", self.emergency_requested)
        menu.addSeparator()
        self._add(menu, "Exit", self.exit_requested)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.show()

    @staticmethod
    def _add(menu: QtWidgets.QMenu, label: str, signal: QtCore.Signal) -> None:
        action = menu.addAction(label)
        action.triggered.connect(signal.emit)

    def _on_activated(self, reason) -> None:
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.open_requested.emit()

    def notify(self, title: str, message: str) -> None:
        if self.tray is not None:
            self.tray.showMessage(
                title, message, QtWidgets.QSystemTrayIcon.MessageIcon.Information, 4000
            )
