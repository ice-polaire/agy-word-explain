"""Headless PySide6 UI smoke tests using QT_QPA_PLATFORM=offscreen."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from agy_word_explain.agy_client import AgyConnectionConfig
from agy_word_explain.config import AppConfig, load_config
from agy_word_explain.ui.popup import ExplanationPopup
from agy_word_explain.ui.settings_dialog import SettingsDialog
from agy_word_explain.ui.toolbar import FloatingToolbar


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_toolbar_emits_action_and_positions_cleanly():
    _ensure_qapp()
    cfg = AppConfig()
    toolbar = FloatingToolbar(cfg.actions, theme="light")
    clicked = []
    toolbar.action_triggered.connect(clicked.append)

    toolbar.show_near(300, 300)
    assert toolbar.isVisible()

    # Click the first action button via internal trigger simulation
    toolbar._on_action_clicked(cfg.actions[0])
    assert len(clicked) == 1
    assert clicked[0].id == "explain"
    assert not toolbar.isVisible()


def test_popup_renders_markdown_switches_model_pins_and_tracks_turns():
    _ensure_qapp()
    popup = ExplanationPopup(theme="dark", default_model="flash")
    switched = []
    followups = []
    popup.model_switched.connect(switched.append)
    popup.followup_submitted.connect(followups.append)

    popup.start_new_session("idempotency", "解释", "💡", "flash")
    popup.show_answer("### 核心释义\n幂等性。", conversation_id="conv-1")
    assert popup.conversation_id == "conv-1"
    assert len(popup.turns) == 1

    popup._pin_btn.setChecked(True)
    assert popup.is_pinned is True

    neon_idx = popup._model_combo.findData("gemini-4-neon")
    assert neon_idx >= 0
    popup._model_combo.setCurrentIndex(neon_idx)
    popup._thinking_buttons["high"].click()
    assert popup.current_model == "gemini-4-neon-high"
    assert switched == ["gemini-4-neon-low", "gemini-4-neon-high"]

    popup._followup_input.setText("举个例子")
    popup._submit_followup()
    assert followups == ["举个例子"]
    popup.close()


def test_settings_dialog_saves_changes_to_temp_config(tmp_path: Path):
    _ensure_qapp()
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig()
    conn = AgyConnectionConfig.from_env({})
    dlg = SettingsDialog(config=cfg, conn=conn, config_path=cfg_path)

    dlg._hotkey_edit.setText("Ctrl+Alt+X")
    neon_idx = dlg._model_combo.findData("gemini-4-neon")
    assert neon_idx >= 0
    dlg._model_combo.setCurrentIndex(neon_idx)
    high_idx = dlg._thinking_combo.findData("high")
    assert high_idx >= 0
    dlg._thinking_combo.setCurrentIndex(high_idx)
    dlg._blacklist_input.setText("notepad")
    dlg._add_blacklist_item()
    archive_idx = dlg._cleanup_combo.findData("archive")
    assert archive_idx >= 0
    dlg._cleanup_combo.setCurrentIndex(archive_idx)
    dlg._on_save()

    reloaded = load_config(cfg_path)
    assert reloaded.hotkey == "Ctrl+Alt+X"
    assert reloaded.default_model == "gemini-4-neon"
    assert reloaded.thinking_level == "high"
    assert reloaded.effective_model() == "gemini-4-neon-high"
    assert reloaded.conversation_cleanup == "archive"
    assert reloaded.blacklist == ["notepad.exe"]


def test_word_explain_app_imports_and_initializes_without_hooks(tmp_path: Path):
    from agy_word_explain.app import WordExplainApp

    qt_app = _ensure_qapp()
    controller = WordExplainApp(
        app=qt_app,
        config_path=tmp_path / "config.json",
        log_dir=tmp_path / "logs",
        enable_hooks=False,
    )
    assert controller._config.enabled is True
    assert controller._config.show_tray_icon is False
    assert controller._tray._tray.isVisible() is False
    assert controller._toolbar is not None
    assert controller._popup is not None
    controller.shutdown()


def test_dark_theme_qss_styles_labels_checkboxes_and_live_previews(tmp_path: Path):
    from agy_word_explain.ui.theme import build_dialog_qss

    qss = build_dialog_qss("dark")
    for selector in (
        "QLabel {",
        "QCheckBox {",
        "QComboBox QAbstractItemView {",
        "QListWidget::item {",
    ):
        assert selector in qss
    assert "#E6EDF3" in qss

    _ensure_qapp()
    dlg = SettingsDialog(
        config=AppConfig(theme="light"),
        conn=AgyConnectionConfig.from_env({}),
        config_path=tmp_path / "config.json",
    )
    dark_idx = dlg._theme_combo.findData("dark")
    assert dark_idx >= 0
    dlg._theme_combo.setCurrentIndex(dark_idx)
    assert "#1E2025" in dlg.styleSheet()
    assert "#E6EDF3" in dlg.styleSheet()
    dlg.close()


def test_no_graphics_drop_shadow_effect_and_quote_toggle_clean():
    _ensure_qapp()
    cfg = AppConfig()
    toolbar = FloatingToolbar(cfg.actions, theme="light")
    assert toolbar._card.graphicsEffect() is None

    popup = ExplanationPopup(theme="light", default_model="flash")
    assert popup._card.graphicsEffect() is None

    long_text = " ".join(["imitation learning policies hinge on datasets"] * 6)
    popup.start_new_session(long_text, "翻译", "🌐", "flash_lite")
    popup.show()
    assert popup._quote_toggle.isVisible()
    assert popup._quote_toggle.text() == "展开"
    popup._toggle_quote()
    assert popup._quote_toggle.text() == "收起"
    popup._toggle_quote()
    assert popup._quote_toggle.text() == "展开"
    popup.close_popup()


def test_toolbar_settings_click_hides_toolbar():
    _ensure_qapp()
    cfg = AppConfig()
    toolbar = FloatingToolbar(cfg.actions, theme="light")
    triggered = []
    toolbar.settings_triggered.connect(lambda: triggered.append(True))

    toolbar.show_near(300, 300)
    assert toolbar.isVisible()

    toolbar._on_settings_clicked()
    assert triggered == [True]
    assert not toolbar.isVisible()


def test_outside_click_closes_unpinned_popup_and_deletes_unkept_on_close(
    tmp_path: Path, monkeypatch
):
    import time
    from agy_word_explain.agy_client import AgyReply
    from agy_word_explain.app import WordExplainApp

    qt_app = _ensure_qapp()
    controller = WordExplainApp(
        app=qt_app,
        config_path=tmp_path / "config.json",
        log_dir=tmp_path / "logs",
        enable_hooks=False,
    )

    deleted: list[str] = []
    kept: list[str] = []
    monkeypatch.setattr(
        controller._client, "delete_conversation", lambda cid: deleted.append(cid)
    )
    monkeypatch.setattr(
        controller._client, "keep_in_agy", lambda cid: kept.append(cid)
    )

    controller._toolbar.move(400, 400)
    controller._toolbar.show()
    controller._popup.move(400, 400)
    controller._popup.start_new_session("test", "解释", "💡", "flash")
    controller._popup.show()

    controller._on_worker_succeeded(
        controller._request_id,
        AgyReply(conversation_id="conv-unkept", content="ans1", model="flash", archived=True),
        "",
    )
    controller._on_worker_succeeded(
        controller._request_id,
        AgyReply(conversation_id="conv-kept", content="ans2", model="flash", archived=True),
        "追问",
    )
    controller._on_keep_in_agy("conv-kept")

    # Pinned popup stays open on outside click while toolbar hides
    controller._popup._pin_btn.setChecked(True)
    controller._handle_outside_click(10, 10)
    assert not controller._toolbar.isVisible()
    assert controller._popup.isVisible()

    # Unpinned popup closes immediately on outside click and deletes unkept conv only
    controller._popup._pin_btn.setChecked(False)
    controller._handle_outside_click(10, 10)
    assert not controller._popup.isVisible()

    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline and ("conv-unkept" not in deleted or "conv-kept" not in kept):
        time.sleep(0.02)

    assert deleted == ["conv-unkept"]
    assert kept == ["conv-kept"]
    controller.shutdown()


def test_clamp_to_screen_avoids_native_selection_popup_above_cursor():
    from PySide6.QtGui import QGuiApplication
    from agy_word_explain.ui.toolbar import clamp_to_screen

    _ensure_qapp()
    screen = QGuiApplication.primaryScreen()
    assert screen is not None
    avail = screen.availableGeometry()

    mid_x = avail.left() + avail.width() // 2
    mid_y = avail.top() + avail.height() // 2
    width, height = 320, 48

    normal_pos = clamp_to_screen(mid_x, mid_y, width, height)
    assert normal_pos.y() >= mid_y + 20

    bottom_y = avail.bottom() - 12
    flipped_pos = clamp_to_screen(mid_x, bottom_y, width, height)
    assert flipped_pos.y() + height <= bottom_y


def test_toolbar_auto_hides_after_timeout_unless_hovered(monkeypatch):
    import time
    from PySide6.QtCore import QEvent, QPoint, QPointF
    from PySide6.QtGui import QCursor, QEnterEvent
    from PySide6.QtTest import QTest

    qt_app = _ensure_qapp()
    cfg = AppConfig()
    toolbar = FloatingToolbar(cfg.actions, theme="light", auto_hide_ms=60)

    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(0, 0)))
    toolbar.show_near(300, 300)
    assert toolbar.isVisible()

    deadline = time.monotonic() + 0.3
    while time.monotonic() < deadline and toolbar.isVisible():
        qt_app.processEvents()
        QTest.qWait(15)
    assert not toolbar.isVisible()

    toolbar.show_near(300, 300)
    assert toolbar.isVisible()
    center = toolbar.frameGeometry().center()
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: center))
    enter_evt = QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(center))
    toolbar.enterEvent(enter_evt)

    deadline2 = time.monotonic() + 0.16
    while time.monotonic() < deadline2:
        qt_app.processEvents()
        QTest.qWait(15)
    assert toolbar.isVisible()

    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(0, 0)))
    toolbar.leaveEvent(QEvent(QEvent.Type.Leave))
    deadline3 = time.monotonic() + 0.3
    while time.monotonic() < deadline3 and toolbar.isVisible():
        qt_app.processEvents()
        QTest.qWait(15)
    assert not toolbar.isVisible()
