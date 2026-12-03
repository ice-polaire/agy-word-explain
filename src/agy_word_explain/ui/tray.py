"""System tray icon and menu controller for agy-word-explain."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def create_tray_icon(logo_path: Path | None = None) -> QIcon:
    """Load SVG logo if present, otherwise draw a crisp fallback badge icon."""
    if logo_path and logo_path.exists():
        icon = QIcon(str(logo_path))
        if not icon.isNull():
            return icon

    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#1677FF"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)
    painter.setPen(QColor("#FFFFFF"))
    painter.setFont(QFont("Microsoft YaHei UI", 26, QFont.Weight.Bold))
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "译")
    painter.end()
    return QIcon(pix)


class TrayController(QObject):
    """Manages the Windows system tray icon and context actions."""

    toggle_pause_requested = Signal()
    explain_clipboard_requested = Signal()
    open_settings_requested = Signal()
    open_logs_requested = Signal()
    quit_requested = Signal()

    def __init__(self, logo_path: Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(create_tray_icon(logo_path), self)
        self._menu = QMenu()

        self._status_action = QAction("AGY 划词解释：初始化中", self._menu)
        self._status_action.setEnabled(False)
        self._menu.addAction(self._status_action)
        self._menu.addSeparator()

        self._pause_action = QAction("暂停自动划词", self._menu)
        self._pause_action.triggered.connect(self.toggle_pause_requested.emit)
        self._menu.addAction(self._pause_action)

        self._clip_action = QAction("立即解释当前剪贴板", self._menu)
        self._clip_action.triggered.connect(self.explain_clipboard_requested.emit)
        self._menu.addAction(self._clip_action)

        self._settings_action = QAction("设置与自定义技能...", self._menu)
        self._settings_action.triggered.connect(self.open_settings_requested.emit)
        self._menu.addAction(self._settings_action)

        self._logs_action = QAction("打开日志目录", self._menu)
        self._logs_action.triggered.connect(self.open_logs_requested.emit)
        self._menu.addAction(self._logs_action)

        self._menu.addSeparator()
        self._quit_action = QAction("退出", self._menu)
        self._quit_action.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(self._quit_action)

        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)

    def show(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def update_status(self, agy_status: str, enabled: bool) -> None:
        state_label = "运行中" if enabled else "已暂停"
        self._status_action.setText(f"{state_label} | {agy_status}")
        self._pause_action.setText("暂停自动划词" if enabled else "恢复自动划词")
        self._tray.setToolTip(f"AGY 划词解释 ({state_label})\n{agy_status}")

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_settings_requested.emit()
