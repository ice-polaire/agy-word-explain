"""Main application coordinator bridging Win32 global hooks, capture, AGY RPC, and PySide6 UI."""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QThread, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from .agy_client import (
    AgyCancelledError,
    AgyConnectionConfig,
    AgyConversationClient,
    AgyReply,
)
from .config import (
    ActionItem,
    AppConfig,
    default_config_path,
    is_process_blacklisted,
    load_config,
    save_config,
)
from .prompts import build_action_prompt, build_followup_prompt
from .text_capture import SelectionCaptureEngine, normalize_and_validate_text
from .win32_hook import Win32GlobalInputMonitor
from .ui.popup import ExplanationPopup
from .ui.settings_dialog import SettingsDialog
from .ui.toolbar import FloatingToolbar
from .ui.tray import TrayController

logger = logging.getLogger("agy_word_explain")


class AgyWorker(QThread):
    """Background worker executing ConversationService calls without blocking Qt UI."""

    succeeded = Signal(int, object, str)  # request_id, AgyReply, followup_question
    failed = Signal(int, str)  # request_id, error_message

    def __init__(
        self,
        request_id: int,
        client: AgyConversationClient,
        prompt: str,
        model: str,
        title: str,
        cleanup_mode: str = "delete",
        followup_question: str = "",
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.client = client
        self.prompt = prompt
        self.model = model
        self.title = title
        self.cleanup_mode = cleanup_mode
        self.followup_question = followup_question
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            reply = self.client.ask(
                prompt_text=self.prompt,
                model=self.model,
                title=self.title,
                auto_archive=(self.cleanup_mode != "keep"),
                cleanup_mode=self.cleanup_mode,
                cancel_event=self.cancel_event,
            )
            self.succeeded.emit(self.request_id, reply, self.followup_question)
        except AgyCancelledError:
            return
        except Exception as exc:
            logger.exception("AGY request failed: %s", exc)
            self.failed.emit(self.request_id, str(exc))


class WordExplainApp(QObject):
    """Coordinates global text-selection triggers, UI popups, and AGY calls."""

    _selection_signal = Signal(int, int, str, str)
    _hotkey_signal = Signal(int, int, str)
    _outside_click_signal = Signal(int, int)
    _captured_signal = Signal(int, int, int, str, bool)  # gen, x, y, text, direct_explain

    def __init__(
        self,
        app: QApplication,
        config_path: Path | None = None,
        log_dir: Path | None = None,
        logo_path: Path | None = None,
        enable_hooks: bool = True,
    ) -> None:
        super().__init__()
        self._qt_app = app
        self._qt_app.setQuitOnLastWindowClosed(False)
        self._config_path = config_path or default_config_path()
        self._log_dir = log_dir
        self._logo_path = logo_path

        self._config: AppConfig = load_config(self._config_path)
        self._conn = AgyConnectionConfig.from_env()
        self._client = AgyConversationClient(self._conn)
        self._capture_engine = SelectionCaptureEngine()

        self._capture_gen = 0
        self._capture_lock = threading.Lock()
        self._request_id = 0
        self._current_worker: AgyWorker | None = None
        self._last_selected_text = ""
        self._last_action: ActionItem | None = None
        self._last_point = QPoint(400, 300)
        self._settings_dialog: SettingsDialog | None = None
        self._settings_closed_at: float = 0.0
        self._session_conv_ids: set[str] = set()
        self._kept_conv_ids: set[str] = set()

        self._toolbar = FloatingToolbar(self._config.actions, theme=self._config.theme)
        self._popup = ExplanationPopup(
            theme=self._config.theme,
            default_model=self._config.effective_model(),
            custom_model_id=self._config.custom_model_id,
        )
        self._tray = TrayController(logo_path=self._logo_path, parent=self)

        self._wire_signals()
        if self._config.show_tray_icon:
            self._tray.show()
        self._tray.update_status(self._conn.masked_status(), self._config.enabled)

        self._monitor: Win32GlobalInputMonitor | None = None
        if enable_hooks:
            self._monitor = Win32GlobalInputMonitor(
                hotkey=self._config.hotkey,
                on_selection_gesture=self._on_hook_selection,
                on_hotkey=self._on_hook_hotkey,
                on_outside_click=self._on_hook_outside_click,
                is_blacklisted=self._is_blacklisted,
            )
            self._monitor.start()

    def _wire_signals(self) -> None:
        self._selection_signal.connect(
            self._handle_selection_gesture, Qt.ConnectionType.QueuedConnection
        )
        self._hotkey_signal.connect(
            self._handle_hotkey, Qt.ConnectionType.QueuedConnection
        )
        self._outside_click_signal.connect(
            self._handle_outside_click, Qt.ConnectionType.QueuedConnection
        )
        self._captured_signal.connect(
            self._handle_captured_text, Qt.ConnectionType.QueuedConnection
        )

        self._toolbar.action_triggered.connect(self._on_toolbar_action)
        self._toolbar.copy_triggered.connect(self._on_toolbar_copy)
        self._toolbar.settings_triggered.connect(self.open_settings)

        self._popup.model_switched.connect(self._on_model_switched)
        self._popup.regenerate_requested.connect(self._on_regenerate)
        self._popup.cancel_requested.connect(self._cancel_active_worker)
        self._popup.keep_in_agy_requested.connect(self._on_keep_in_agy)
        self._popup.followup_submitted.connect(self._on_followup_submitted)
        self._popup.closed.connect(self._on_popup_closed)

        self._tray.toggle_pause_requested.connect(self._toggle_pause)
        self._tray.explain_clipboard_requested.connect(self._explain_current_clipboard)
        self._tray.open_settings_requested.connect(self.open_settings)
        self._tray.open_logs_requested.connect(self._open_log_dir)
        self._tray.quit_requested.connect(self.shutdown)

    def _is_blacklisted(self, proc_name: str) -> bool:
        return is_process_blacklisted(self._config, proc_name)

    def _on_hook_selection(self, x: int, y: int, proc_name: str, gesture_kind: str) -> None:
        self._selection_signal.emit(x, y, proc_name, gesture_kind)

    def _on_hook_hotkey(self, x: int, y: int, proc_name: str) -> None:
        self._hotkey_signal.emit(x, y, proc_name)

    def _on_hook_outside_click(self, x: int, y: int) -> None:
        self._outside_click_signal.emit(x, y)

    def _handle_outside_click(self, _x: int, _y: int) -> None:
        if self._settings_dialog is not None and self._settings_dialog.isVisible():
            return
        if (time.monotonic() - self._settings_closed_at) < 0.4:
            return
        if QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() is not None:
            return
        if self._popup.is_dropdown_recently_active(0.4):
            return

        pos = QCursor.pos()
        if self._toolbar.isVisible() and not self._toolbar.frameGeometry().contains(pos):
            self._toolbar.hide()
        if (
            self._popup.isVisible()
            and not self._popup.is_pinned
            and not self._popup.frameGeometry().contains(pos)
        ):
            self._popup.close_popup()

    def _handle_selection_gesture(
        self, x: int, y: int, proc_name: str, gesture_kind: str
    ) -> None:
        if not self._config.enabled or not self._config.auto_popup:
            return
        if is_process_blacklisted(self._config, proc_name):
            return
        logger.debug("Selection gesture=%s proc=%s at (%d,%d)", gesture_kind, proc_name, x, y)
        self._start_capture_async(x, y, direct_explain=False)

    def _handle_hotkey(self, x: int, y: int, proc_name: str) -> None:
        if not self._config.enabled:
            return
        logger.debug("Hotkey triggered proc=%s at (%d,%d)", proc_name, x, y)
        self._start_capture_async(x, y, direct_explain=True)

    def _start_capture_async(self, x: int, y: int, direct_explain: bool) -> None:
        with self._capture_lock:
            self._capture_gen += 1
            gen = self._capture_gen

        cfg = self._config

        def _worker() -> None:
            res = self._capture_engine.capture(
                min_chars_cjk=cfg.min_chars_cjk,
                min_chars_ascii=cfg.min_chars_ascii,
                max_chars=cfg.max_chars,
            )
            if not res:
                return
            self._captured_signal.emit(gen, x, y, res.text, direct_explain)

        threading.Thread(target=_worker, name="AgyCaptureWorker", daemon=True).start()

    def _handle_captured_text(
        self, gen: int, _x: int, _y: int, text: str, direct_explain: bool
    ) -> None:
        with self._capture_lock:
            if gen != self._capture_gen:
                return
        cursor_pos = QCursor.pos()
        lx, ly = cursor_pos.x(), cursor_pos.y()
        self._last_selected_text = text
        self._last_point = cursor_pos

        if direct_explain:
            action = self._first_enabled_action()
            if action:
                self._run_action(action, text, lx, ly)
            return

        self._toolbar.show_near(lx, ly)

    def _first_enabled_action(self) -> ActionItem | None:
        for action in self._config.actions:
            if action.enabled:
                return action
        return self._config.actions[0] if self._config.actions else None

    def _on_toolbar_action(self, action: ActionItem) -> None:
        if not self._last_selected_text:
            return
        self._run_action(
            action,
            self._last_selected_text,
            self._last_point.x(),
            self._last_point.y(),
        )

    def _on_toolbar_copy(self) -> None:
        if self._last_selected_text:
            QApplication.clipboard().setText(self._last_selected_text)

    def _run_action(
        self,
        action: ActionItem,
        text: str,
        x: int,
        y: int,
        model_override: str | None = None,
    ) -> None:
        self._cleanup_session_conversations()
        self._last_action = action
        self._last_selected_text = text
        model = model_override or self._popup.current_model or self._config.effective_model()
        self._popup.start_new_session(
            selected_text=text,
            action_label=action.label,
            action_icon=action.icon,
            model=model,
        )
        self._popup.show_near(x, y)

        prompt = build_action_prompt(action, text, max_chars=self._config.max_chars)
        short_preview = " ".join(text.split())[:24]
        title = f"{action.label}: {short_preview}"
        self._dispatch_agy_request(prompt=prompt, model=model, title=title)

    def _on_model_switched(self, new_model: str) -> None:
        if not self._last_selected_text:
            return
        action = self._last_action or self._first_enabled_action()
        if not action:
            return
        prompt = build_action_prompt(
            action, self._last_selected_text, max_chars=self._config.max_chars
        )
        self._popup.set_loading(True, f"切换至 {new_model} 重新生成...")
        self._dispatch_agy_request(
            prompt=prompt,
            model=new_model,
            title=f"{action.label}: 重新生成",
        )

    def _on_regenerate(self) -> None:
        if not self._last_selected_text:
            return
        action = self._last_action or self._first_enabled_action()
        if not action:
            return
        prompt = build_action_prompt(
            action, self._last_selected_text, max_chars=self._config.max_chars
        )
        self._popup.set_loading(True, "重新生成中...")
        self._dispatch_agy_request(
            prompt=prompt,
            model=self._popup.current_model,
            title=f"{action.label}: 重新生成",
        )

    def _on_followup_submitted(self, question: str) -> None:
        action_label = self._last_action.label if self._last_action else "解释"
        prompt = build_followup_prompt(
            selected_text=self._last_selected_text,
            action_label=action_label,
            history=self._popup.turns,
            question=question,
            max_chars=self._config.max_chars,
        )
        self._popup.set_loading(True, "AGY 正在回答追问...")
        self._dispatch_agy_request(
            prompt=prompt,
            model=self._popup.current_model,
            title=f"追问: {question[:20]}",
            followup_question=question,
        )

    def _dispatch_agy_request(
        self,
        prompt: str,
        model: str,
        title: str,
        followup_question: str = "",
    ) -> None:
        self._cancel_active_worker()
        self._request_id += 1
        req_id = self._request_id

        worker = AgyWorker(
            request_id=req_id,
            client=self._client,
            prompt=prompt,
            model=model,
            title=title,
            cleanup_mode=self._config.conversation_cleanup,
            followup_question=followup_question,
        )
        worker.succeeded.connect(self._on_worker_succeeded)
        worker.failed.connect(self._on_worker_failed)
        self._current_worker = worker
        worker.start()

    def _cancel_active_worker(self) -> None:
        if self._current_worker is not None:
            self._current_worker.cancel()
            self._current_worker = None

    def _on_worker_succeeded(
        self, req_id: int, reply: AgyReply, followup_question: str
    ) -> None:
        if req_id != self._request_id:
            return
        if reply.conversation_id:
            if not self._popup.isVisible() and self._config.conversation_cleanup == "delete":
                self._delete_conversations_async([reply.conversation_id])
            else:
                self._session_conv_ids.add(reply.conversation_id)
        self._popup.show_answer(
            markdown_text=reply.content,
            conversation_id=reply.conversation_id,
            followup_question=followup_question,
        )

    def _on_worker_failed(self, req_id: int, message: str) -> None:
        if req_id != self._request_id:
            return
        self._popup.show_error(message)

    def _on_keep_in_agy(self, conversation_id: str) -> None:
        self._kept_conv_ids.add(conversation_id)

        def _keep() -> None:
            try:
                self._client.keep_in_agy(conversation_id)
            except Exception as exc:
                logger.warning("Failed to keep conversation in AGY: %s", exc)

        threading.Thread(target=_keep, daemon=True).start()
        self._popup.mark_kept_in_agy()

    def _on_popup_closed(self) -> None:
        self._cleanup_session_conversations()

    def _delete_conversations_async(self, conv_ids: list[str]) -> None:
        if not conv_ids:
            return

        def _delete_all() -> None:
            for cid in conv_ids:
                try:
                    self._client.delete_conversation(cid)
                except Exception as exc:
                    logger.warning("Failed to delete temporary conversation %s: %s", cid, exc)

        threading.Thread(target=_delete_all, name="AgyCleanupWorker", daemon=True).start()

    def _cleanup_session_conversations(self, *, synchronous: bool = False) -> None:
        to_delete = list(self._session_conv_ids - self._kept_conv_ids)
        self._session_conv_ids.clear()
        self._kept_conv_ids.clear()
        if not to_delete or self._config.conversation_cleanup != "delete":
            return

        def _delete_all() -> None:
            for cid in to_delete:
                try:
                    self._client.delete_conversation(cid)
                except Exception as exc:
                    logger.warning("Failed to delete temporary conversation %s: %s", cid, exc)

        if synchronous:
            _delete_all()
        else:
            threading.Thread(target=_delete_all, name="AgyCleanupWorker", daemon=True).start()

    def _toggle_pause(self) -> None:
        self._config.enabled = not self._config.enabled
        save_config(self._config, self._config_path)
        self._tray.update_status(self._conn.masked_status(), self._config.enabled)
        if not self._config.enabled:
            self._toolbar.hide()

    def _explain_current_clipboard(self) -> None:
        raw = QApplication.clipboard().text()
        clean = normalize_and_validate_text(
            raw,
            min_chars_cjk=self._config.min_chars_cjk,
            min_chars_ascii=self._config.min_chars_ascii,
            max_chars=self._config.max_chars,
        )
        if not clean:
            return
        action = self._first_enabled_action()
        if not action:
            return
        pos = QCursor.pos()
        self._run_action(action, clean, pos.x(), pos.y())

    def open_settings(self) -> None:
        if self._settings_dialog and self._settings_dialog.isVisible():
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dlg = SettingsDialog(
            config=self._config,
            conn=self._conn,
            config_path=self._config_path,
            log_dir=self._log_dir,
        )
        dlg.config_saved.connect(self._on_config_saved)
        dlg.finished.connect(self._on_settings_finished)
        self._settings_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_settings_finished(self, _result: int) -> None:
        self._settings_closed_at = time.monotonic()

    def _on_config_saved(self, new_cfg: AppConfig) -> None:
        old_hotkey = self._config.hotkey
        self._config = new_cfg
        self._toolbar.set_actions(new_cfg.actions)
        self._toolbar.apply_theme(new_cfg.theme)
        if self._toolbar.isVisible():
            self._toolbar.adjustSize()
        self._popup.apply_theme(new_cfg.theme)
        self._popup.set_custom_model_id(new_cfg.custom_model_id)
        self._popup.set_model_selection(new_cfg.effective_model())
        if new_cfg.show_tray_icon:
            self._tray.show()
        else:
            self._tray.hide()
        self._tray.update_status(self._conn.masked_status(), new_cfg.enabled)
        if self._monitor and new_cfg.hotkey != old_hotkey:
            self._monitor.update_hotkey(new_cfg.hotkey)

    def _open_log_dir(self) -> None:
        if self._log_dir:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(self._log_dir))  # type: ignore[attr-defined]

    def shutdown(self) -> None:
        self._cancel_active_worker()
        if self._conn.is_configured and self._session_conv_ids:
            self._cleanup_session_conversations(synchronous=True)
        if self._monitor:
            self._monitor.stop()
        self._tray.hide()
        self._qt_app.quit()
