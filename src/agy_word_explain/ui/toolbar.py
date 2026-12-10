"""Non-focus-stealing floating selection toolbar (pill bar)."""

from __future__ import annotations

import sys

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QWidget,
)

from ..config import ActionItem
from .theme import build_toolbar_qss


def _apply_win32_no_activate(widget: QWidget) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        hwnd = int(widget.winId())
        if not hwnd:
            return
        gwl_exstyle = -20
        ws_ex_noactivate = 0x08000000
        ws_ex_toolwindow = 0x00000080
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = wintypes.LONG
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        user32.SetWindowLongW.restype = wintypes.LONG
        cur = user32.GetWindowLongW(hwnd, gwl_exstyle)
        user32.SetWindowLongW(hwnd, gwl_exstyle, cur | ws_ex_noactivate | ws_ex_toolwindow)
    except Exception:
        pass


def clamp_to_screen(x: int, y: int, width: int, height: int, margin: int = 10) -> QPoint:
    """Position a floating window near (x, y) while staying inside the active screen."""
    screen = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
    if not screen:
        return QPoint(x, y)
    avail = screen.availableGeometry()

    target_x = x - width // 2
    if target_x + width > avail.right() - margin:
        target_x = avail.right() - width - margin
    if target_x < avail.left() + margin:
        target_x = avail.left() + margin

    # Prefer placing below the cursor so native selection popups above text stay unobstructed
    target_y = y + 22
    if target_y + height > avail.bottom() - margin:
        # Leave extra vertical clearance above native mini-menus when flipping upward
        target_y = y - height - 52
    if target_y < avail.top() + margin:
        target_y = avail.top() + margin
    if target_y + height > avail.bottom() - margin:
        target_y = avail.bottom() - height - margin

    return QPoint(target_x, target_y)


class FloatingToolbar(QWidget):
    """Frameless rounded floating pill toolbar shown near selected text."""

    action_triggered = Signal(object)  # ActionItem
    copy_triggered = Signal()
    settings_triggered = Signal()

    def __init__(
        self,
        actions: list[ActionItem],
        theme: str = "light",
        auto_hide_ms: int = 2000,
    ) -> None:
        super().__init__(None)
        self._actions: list[ActionItem] = []
        self._theme = theme
        self._auto_hide_ms = max(0, int(auto_hide_ms))

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._on_auto_hide_timeout)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)

        self._card = QFrame(self)
        self._card.setObjectName("ToolbarCard")

        self._card_layout = QHBoxLayout(self._card)
        self._card_layout.setContentsMargins(8, 4, 8, 4)
        self._card_layout.setSpacing(2)
        outer.addWidget(self._card)

        self.set_actions(actions)
        self.apply_theme(theme)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        card_rect = self._card.geometry()
        if card_rect.isValid():
            for step, alpha in ((4, 8), (3, 12), (2, 18), (1, 24)):
                r = card_rect.adjusted(-step, -step + 1, step, step + 1)
                painter.setBrush(QColor(0, 0, 0, alpha))
                painter.drawRoundedRect(r, 18 + step, 18 + step)
        super().paintEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        _apply_win32_no_activate(self)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self.isVisible() and self._auto_hide_ms > 0:
            self._auto_hide_timer.start(self._auto_hide_ms)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._auto_hide_timer.stop()
        super().hideEvent(event)

    def _on_auto_hide_timeout(self) -> None:
        if not self.isVisible():
            return
        if self.underMouse() or self.frameGeometry().contains(QCursor.pos()):
            return
        self.hide()

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        self.setStyleSheet(build_toolbar_qss(theme))

    def set_actions(self, actions: list[ActionItem]) -> None:
        self._actions = [a for a in actions if a.enabled]
        while self._card_layout.count():
            item = self._card_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for action in self._actions:
            btn = QPushButton(f"{action.icon} {action.label}".strip(), self._card)
            btn.setObjectName("ActionBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _=False, a=action: self._on_action_clicked(a))
            self._card_layout.addWidget(btn)

        divider = QFrame(self._card)
        divider.setObjectName("Divider")
        self._card_layout.addWidget(divider)

        copy_btn = QPushButton("📋", self._card)
        copy_btn.setObjectName("IconBtn")
        copy_btn.setToolTip("复制选中文本")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        copy_btn.clicked.connect(self._on_copy_clicked)
        self._card_layout.addWidget(copy_btn)

        cfg_btn = QPushButton("⚙", self._card)
        cfg_btn.setObjectName("IconBtn")
        cfg_btn.setToolTip("设置")
        cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cfg_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cfg_btn.clicked.connect(self._on_settings_clicked)
        self._card_layout.addWidget(cfg_btn)

        self.adjustSize()

    def _on_action_clicked(self, action: ActionItem) -> None:
        self.hide()
        self.action_triggered.emit(action)

    def _on_copy_clicked(self) -> None:
        self.hide()
        self.copy_triggered.emit()

    def _on_settings_clicked(self) -> None:
        self.hide()
        self.settings_triggered.emit()

    def show_near(self, x: int, y: int) -> None:
        self.adjustSize()
        pos = clamp_to_screen(x, y, self.width(), self.height())
        self.move(pos)
        self.show()
        self.raise_()
        if self._auto_hide_ms > 0:
            self._auto_hide_timer.start(self._auto_hide_ms)
