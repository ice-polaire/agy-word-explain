"""Draggable Markdown explanation popup with model switch and follow-up."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    MODEL_PRESETS,
    POPUP_MODEL_LABELS,
    THINKING_CAPABLE_MODELS,
    resolve_effective_model,
    split_model_and_thinking,
)
from ..markdown_render import render_markdown_html
from .theme import build_popup_qss

THINKING_PILLS: tuple[tuple[str, str], ...] = (
    ("low", "低"),
    ("medium", "中"),
    ("high", "高"),
    ("extra", "极"),
)


class _ModelComboBox(QComboBox):
    """QComboBox tracking dropdown open state so choosing an item doesn't dismiss the popup."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._popup_open = False
        self._popup_closed_at = 0.0

    def showPopup(self) -> None:  # noqa: N802
        self._popup_open = True
        super().showPopup()

    def hidePopup(self) -> None:  # noqa: N802
        super().hidePopup()
        self._popup_open = False
        self._popup_closed_at = time.monotonic()

    def is_recently_active(self, grace_s: float = 0.4) -> bool:
        return self._popup_open or (time.monotonic() - self._popup_closed_at) < grace_s


class ExplanationPopup(QWidget):
    """Floating result card supporting Markdown, model switching, pin, AGY keep, and follow-up."""

    model_switched = Signal(str)
    regenerate_requested = Signal()
    cancel_requested = Signal()
    keep_in_agy_requested = Signal(str)
    followup_submitted = Signal(str)
    closed = Signal()

    def __init__(
        self,
        theme: str = "light",
        default_model: str = "flash",
        custom_model_id: str = "",
    ) -> None:
        super().__init__(None)
        self._theme = theme
        self._base_model, self._thinking_level = split_model_and_thinking(default_model)
        self._custom_model_id = custom_model_id.strip()
        self._current_model = resolve_effective_model(
            self._base_model, self._thinking_level, self._custom_model_id
        )
        self._pinned = False
        self._drag_offset: QPoint | None = None
        self._conversation_id: str = ""
        self._kept_in_agy = False
        self._selected_text: str = ""
        self._action_label: str = "解释"
        self._quote_expanded = False
        self._turns: list[tuple[str, str]] = []  # (question_or_empty, markdown_answer)
        self._latest_answer: str = ""
        self._base_status: str = "AGY 思考中"
        self._loading_dots: int = 0

        self._loading_timer = QTimer(self)
        self._loading_timer.setInterval(350)
        self._loading_timer.timeout.connect(self._tick_loading_dots)

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(380, 300)
        self.resize(480, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)

        self._card = QFrame(self)
        self._card.setObjectName("PopupCard")
        root.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        # 1. Header bar (draggable)
        self._header = QWidget(self._card)
        self._header.setObjectName("HeaderBar")
        self._header.setFixedHeight(42)
        h_layout = QHBoxLayout(self._header)
        h_layout.setContentsMargins(12, 4, 8, 4)
        h_layout.setSpacing(4)

        self._title_badge = QLabel("💡 解释", self._header)
        self._title_badge.setObjectName("TitleBadge")
        h_layout.addWidget(self._title_badge)
        h_layout.addStretch(1)

        self._model_combo = _ModelComboBox(self._header)
        self._model_combo.setObjectName("ModelCombo")
        self._model_combo.setToolTip("选择模型")
        self._model_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._model_combo.setMinimumWidth(92)
        self._model_combo.setMaximumWidth(128)
        self._model_combo.currentIndexChanged.connect(self._on_model_combo_changed)
        h_layout.addWidget(self._model_combo)

        self._thinking_buttons: dict[str, QPushButton] = {}
        for level_id, label in THINKING_PILLS:
            btn = QPushButton(label, self._header)
            btn.setObjectName("ModelPill")
            btn.setCheckable(True)
            btn.setToolTip(f"思考强度: {level_id}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda _=False, lvl=level_id: self._on_thinking_clicked(lvl)
            )
            self._thinking_buttons[level_id] = btn
            h_layout.addWidget(btn)

        self._rebuild_model_combo()
        self.set_model_selection(self._current_model)

        self._keep_btn = QPushButton("保留到 AGY", self._header)
        self._keep_btn.setObjectName("HeaderToolBtn")
        self._keep_btn.setToolTip("取消自动清理并在 AGY 侧边栏加星保留")
        self._keep_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._keep_btn.setEnabled(False)
        self._keep_btn.clicked.connect(self._on_keep_clicked)
        h_layout.addWidget(self._keep_btn)

        self._pin_btn = QPushButton("📌", self._header)
        self._pin_btn.setObjectName("HeaderToolBtn")
        self._pin_btn.setCheckable(True)
        self._pin_btn.setToolTip("固定窗口（点击其他位置时不关闭）")
        self._pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_btn.toggled.connect(self._on_pin_toggled)
        h_layout.addWidget(self._pin_btn)

        close_btn = QPushButton("✕", self._header)
        close_btn.setObjectName("HeaderToolBtn")
        close_btn.setToolTip("关闭 (Esc)")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close_popup)
        h_layout.addWidget(close_btn)

        card_layout.addWidget(self._header)

        # 2. Collapsible selected-text quote bar
        self._quote_box = QFrame(self._card)
        self._quote_box.setObjectName("QuoteBox")
        q_layout = QHBoxLayout(self._quote_box)
        q_layout.setContentsMargins(12, 6, 10, 6)
        q_layout.setSpacing(6)

        self._quote_scroll = QScrollArea(self._quote_box)
        self._quote_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._quote_scroll.setWidgetResizable(True)
        self._quote_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._quote_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._quote_scroll.setStyleSheet("background: transparent;")
        self._quote_scroll.viewport().setStyleSheet("background: transparent;")

        self._quote_label = QLabel("", self._quote_scroll)
        self._quote_label.setObjectName("QuoteLabel")
        self._quote_label.setWordWrap(True)
        self._quote_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._quote_scroll.setWidget(self._quote_label)
        q_layout.addWidget(self._quote_scroll, 1)

        self._quote_toggle = QPushButton("展开", self._quote_box)
        self._quote_toggle.setObjectName("HeaderToolBtn")
        self._quote_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quote_toggle.clicked.connect(self._toggle_quote)
        q_layout.addWidget(self._quote_toggle, 0, Qt.AlignmentFlag.AlignTop)
        card_layout.addWidget(self._quote_box)

        # 3. Lightweight loading indicator strip (avoids 60fps QProgressBar repaints)
        self._loading_bar = QWidget(self._card)
        l_layout = QHBoxLayout(self._loading_bar)
        l_layout.setContentsMargins(14, 5, 14, 3)
        l_layout.setSpacing(8)

        self._status_label = QLabel("AGY 思考中...", self._loading_bar)
        self._status_label.setObjectName("StatusLabel")
        l_layout.addWidget(self._status_label, 1)

        self._cancel_btn = QPushButton("取消", self._loading_bar)
        self._cancel_btn.setObjectName("CancelBtn")
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self.cancel_requested.emit)
        l_layout.addWidget(self._cancel_btn)

        self._loading_bar.hide()
        card_layout.addWidget(self._loading_bar)

        # 4. Content area
        self._browser = QTextBrowser(self._card)
        self._browser.setObjectName("ContentView")
        self._browser.setOpenExternalLinks(True)
        card_layout.addWidget(self._browser, 1)

        # 5. Footer bar (copy, retry, follow-up input)
        self._footer = QFrame(self._card)
        self._footer.setObjectName("FooterBar")
        f_layout = QHBoxLayout(self._footer)
        f_layout.setContentsMargins(10, 7, 10, 7)
        f_layout.setSpacing(6)

        self._copy_btn = QPushButton("复制结果", self._footer)
        self._copy_btn.setObjectName("SecondaryBtn")
        self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_btn.clicked.connect(self._copy_latest_answer)
        f_layout.addWidget(self._copy_btn)

        self._retry_btn = QPushButton("重生成", self._footer)
        self._retry_btn.setObjectName("SecondaryBtn")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self.regenerate_requested.emit)
        f_layout.addWidget(self._retry_btn)

        self._followup_input = QLineEdit(self._footer)
        self._followup_input.setObjectName("FollowupInput")
        self._followup_input.setPlaceholderText("继续追问… (回车发送)")
        self._followup_input.returnPressed.connect(self._submit_followup)
        f_layout.addWidget(self._followup_input, 1)

        self._send_btn = QPushButton("发送", self._footer)
        self._send_btn.setObjectName("PrimaryBtn")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._submit_followup)
        f_layout.addWidget(self._send_btn)

        grip = QSizeGrip(self._footer)
        grip.setFixedSize(12, 12)
        f_layout.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom)

        card_layout.addWidget(self._footer)

        self.apply_theme(theme)

    @property
    def is_pinned(self) -> bool:
        return self._pinned

    @property
    def current_model(self) -> str:
        return self._current_model

    @property
    def conversation_id(self) -> str:
        return self._conversation_id

    @property
    def turns(self) -> list[tuple[str, str]]:
        return list(self._turns)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        self.setStyleSheet(build_popup_qss(theme))
        self._rerender_turns()

    def set_custom_model_id(self, custom_model_id: str) -> None:
        self._custom_model_id = (custom_model_id or "").strip()
        self._rebuild_model_combo()
        self.set_model_selection(self._current_model)

    def _rebuild_model_combo(self, extra_model_id: str = "") -> None:
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        known_ids: set[str] = set()
        for m_id, _label, _supports in MODEL_PRESETS:
            short_label = POPUP_MODEL_LABELS.get(m_id, m_id)
            self._model_combo.addItem(short_label, m_id)
            known_ids.add(m_id)

        if self._custom_model_id and self._custom_model_id not in known_ids:
            self._model_combo.addItem(
                f"自定义({self._custom_model_id[:10]})",
                self._custom_model_id,
            )
            known_ids.add(self._custom_model_id)

        if extra_model_id and extra_model_id not in known_ids:
            self._model_combo.addItem(extra_model_id[:14], extra_model_id)
        self._model_combo.blockSignals(False)

    def set_model_selection(self, model: str) -> None:
        base_model, thinking_level = split_model_and_thinking(model)
        self._base_model = base_model
        if base_model in THINKING_CAPABLE_MODELS:
            self._thinking_level = thinking_level
        self._current_model = resolve_effective_model(
            self._base_model, self._thinking_level, self._custom_model_id
        )

        idx = self._model_combo.findData(self._base_model)
        if idx < 0:
            self._rebuild_model_combo(extra_model_id=self._base_model)
            idx = self._model_combo.findData(self._base_model)

        self._model_combo.blockSignals(True)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        self._model_combo.blockSignals(False)

        show_thinking = self._base_model in THINKING_CAPABLE_MODELS
        for lvl, btn in self._thinking_buttons.items():
            btn.setVisible(show_thinking)
            btn.setChecked(lvl == self._thinking_level)

    def start_new_session(
        self,
        selected_text: str,
        action_label: str,
        action_icon: str,
        model: str,
    ) -> None:
        """Reset popup state for a brand new selection explanation."""
        self._selected_text = selected_text
        self._action_label = action_label
        self._conversation_id = ""
        self._kept_in_agy = False
        self._turns.clear()
        self._latest_answer = ""
        self._quote_expanded = False

        self._title_badge.setText(f"{action_icon} {action_label}".strip())
        self.set_model_selection(model)
        self._keep_btn.setText("保留到 AGY")
        self._keep_btn.setEnabled(False)
        self._copy_btn.setText("复制结果")
        self._update_quote_display()
        self.set_loading(True, "AGY 正在生成回答")
        self._browser.setHtml(render_markdown_html("*正在思考中，请稍候…*", self._theme))

    def set_loading(self, loading: bool, status_text: str = "AGY 思考中") -> None:
        self._base_status = status_text.rstrip(".")
        self._loading_dots = 0
        self._status_label.setText(f"{self._base_status}...")
        self._loading_bar.setVisible(loading)
        if loading:
            self._loading_timer.start()
        else:
            self._loading_timer.stop()
        self._followup_input.setEnabled(not loading)
        self._send_btn.setEnabled(not loading)
        self._retry_btn.setEnabled(not loading)

    def _tick_loading_dots(self) -> None:
        self._loading_dots = (self._loading_dots % 3) + 1
        self._status_label.setText(f"{self._base_status}{'.' * self._loading_dots}")

    def show_answer(
        self,
        markdown_text: str,
        conversation_id: str = "",
        followup_question: str = "",
    ) -> None:
        """Append and render a completed Markdown answer."""
        self.set_loading(False)
        if conversation_id:
            self._conversation_id = conversation_id
            self._kept_in_agy = False
            self._keep_btn.setText("保留到 AGY")
            self._keep_btn.setEnabled(True)

        self._latest_answer = markdown_text
        self._turns.append((followup_question, markdown_text))
        self._rerender_turns()

    def show_error(self, message: str) -> None:
        """Display an actionable error message without closing the popup."""
        self.set_loading(False)
        error_md = f"> **未能获取 AGY 回答**\n>\n> {message}"
        if self._turns:
            self._turns.append(("请求失败", error_md))
            self._rerender_turns()
        else:
            self._browser.setHtml(render_markdown_html(error_md, self._theme))

    def mark_kept_in_agy(self) -> None:
        self._kept_in_agy = True
        self._keep_btn.setText("已保留 ✓")
        self._keep_btn.setEnabled(False)

    def show_near(self, x: int, y: int) -> None:
        screen = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            tx = min(max(x - self.width() // 2, avail.left() + 12), avail.right() - self.width() - 12)
            ty = y + 18
            if ty + self.height() > avail.bottom() - 12:
                ty = max(avail.top() + 12, y - self.height() - 18)
            self.move(tx, ty)
        else:
            self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def is_dropdown_recently_active(self, grace_s: float = 0.4) -> bool:
        """Return True while the model dropdown is open or just closed."""
        return self._model_combo.is_recently_active(grace_s)

    def close_popup(self) -> None:
        self._loading_timer.stop()
        self.cancel_requested.emit()
        self.hide()
        self.closed.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        card_rect = self._card.geometry()
        if card_rect.isValid():
            for step, alpha in ((5, 8), (4, 12), (3, 16), (2, 22), (1, 28)):
                r = card_rect.adjusted(-step, -step + 2, step, step + 2)
                painter.setBrush(QColor(0, 0, 0, alpha))
                painter.drawRoundedRect(r, 14 + step, 14 + step)
        super().paintEvent(event)

    def _rerender_turns(self) -> None:
        if not self._turns:
            return
        chunks: list[str] = []
        for idx, (question, answer) in enumerate(self._turns):
            if idx > 0:
                chunks.append("\n\n---\n\n")
            if question:
                chunks.append(f"**追问：{question}**\n\n")
            chunks.append(answer)
        combined = "".join(chunks)
        self._browser.setHtml(render_markdown_html(combined, self._theme))
        scrollbar = self._browser.verticalScrollBar()
        if len(self._turns) > 1:
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(0)

    def _update_quote_display(self) -> None:
        single_line = " ".join(self._selected_text.split())
        is_long = len(single_line) > 72 or "\n" in self._selected_text
        self._quote_toggle.setVisible(is_long)
        if not is_long:
            self._quote_label.setText(f"原文：{single_line}")
            self._quote_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self._quote_scroll.setFixedHeight(22)
        elif self._quote_expanded:
            self._quote_label.setText(f"原文：{self._selected_text[:1000]}")
            self._quote_toggle.setText("收起")
            self._quote_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
            hint_h = self._quote_label.heightForWidth(max(220, self._quote_scroll.width() - 8))
            target_h = min(110, max(44, hint_h + 4))
            self._quote_scroll.setFixedHeight(target_h)
        else:
            self._quote_label.setText(f"原文：{single_line[:70]}…")
            self._quote_toggle.setText("展开")
            self._quote_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            self._quote_scroll.setFixedHeight(22)

        self._quote_box.adjustSize()
        self._card.update()
        self.update()

    def _toggle_quote(self) -> None:
        self._quote_expanded = not self._quote_expanded
        self._update_quote_display()

    def _on_model_combo_changed(self) -> None:
        selected = str(self._model_combo.currentData() or "flash")
        new_effective = resolve_effective_model(
            selected, self._thinking_level, self._custom_model_id
        )
        if new_effective == self._current_model:
            self.set_model_selection(new_effective)
            return
        self.set_model_selection(new_effective)
        self.model_switched.emit(self._current_model)

    def _on_thinking_clicked(self, level_id: str) -> None:
        self._thinking_level = level_id
        new_effective = resolve_effective_model(
            self._base_model, self._thinking_level, self._custom_model_id
        )
        if new_effective == self._current_model:
            self.set_model_selection(new_effective)
            return
        self.set_model_selection(new_effective)
        self.model_switched.emit(self._current_model)

    def _on_pin_toggled(self, checked: bool) -> None:
        self._pinned = checked
        self._pin_btn.setText("📍" if checked else "📌")

    def _on_keep_clicked(self) -> None:
        if self._conversation_id and not self._kept_in_agy:
            self.keep_in_agy_requested.emit(self._conversation_id)

    def _copy_latest_answer(self) -> None:
        if self._latest_answer:
            QApplication.clipboard().setText(self._latest_answer)
            self._copy_btn.setText("已复制 ✓")
            QTimer.singleShot(1500, lambda: self._copy_btn.setText("复制结果"))

    def _submit_followup(self) -> None:
        text = self._followup_input.text().strip()
        if not text:
            return
        self._followup_input.clear()
        self.followup_submitted.emit(text)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape and not self._pinned:
            self.close_popup()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._header.geometry().contains(
            self._card.mapFromParent(event.position().toPoint())
        ):
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        super().mouseReleaseEvent(event)
