"""Visual 4-tab Settings Dialog for agy-word-explain."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..agy_client import AgyConnectionConfig, AgyConversationClient
from ..config import (
    CONVERSATION_CLEANUP_OPTIONS,
    MODEL_PRESETS,
    THINKING_CAPABLE_MODELS,
    THINKING_LEVELS,
    ActionItem,
    AppConfig,
    default_config_path,
    resolve_effective_model,
    save_config,
)
from .theme import build_dialog_qss


class _CleanupWorker(QThread):
    """Background worker deleting archived word-explain temporary conversations."""

    finished_count = Signal(int)
    failed = Signal(str)

    def __init__(self, conn: AgyConnectionConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._conn = conn

    def run(self) -> None:
        try:
            client = AgyConversationClient(self._conn)
            count = client.cleanup_archived_word_explain_conversations()
            self.finished_count.emit(count)
        except Exception as exc:
            self.failed.emit(str(exc))


class SettingsDialog(QDialog):
    """Configuration dialog allowing customization of hotkeys, actions, blacklist, and diagnostics."""

    config_saved = Signal(object)  # AppConfig

    def __init__(
        self,
        config: AppConfig,
        conn: AgyConnectionConfig,
        config_path: Path | None = None,
        log_dir: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = AppConfig.from_dict(copy.deepcopy(config.to_dict()))
        self._conn = conn
        self._config_path = config_path or default_config_path()
        self._log_dir = log_dir
        self._current_action_row = -1
        self._cleanup_worker: _CleanupWorker | None = None

        self.setWindowTitle("AGY 划词解释 - 设置")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(620, 500)
        self.setStyleSheet(build_dialog_qss(self._config.theme))

        main_layout = QVBoxLayout(self)
        self._tabs = QTabWidget(self)
        main_layout.addWidget(self._tabs, 1)

        self._build_general_tab()
        self._build_actions_tab()
        self._build_blacklist_tab()
        self._build_diagnostics_tab()

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("取消", self)
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("保存并生效", self)
        save_btn.setObjectName("SaveBtn")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        main_layout.addLayout(btn_row)

        self._load_fields_from_config()

    def _build_general_tab(self) -> None:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setSpacing(12)

        self._enabled_chk = QCheckBox("启用划词解释服务")
        self._auto_popup_chk = QCheckBox("鼠标划选后自动弹出迷你工具条（关闭后仍可用快捷键触发）")
        self._hotkey_edit = QLineEdit()
        self._hotkey_edit.setPlaceholderText("例如 Alt+E 或 Ctrl+Shift+E")

        self._model_combo = QComboBox()
        for m_id, label, _supports in MODEL_PRESETS:
            self._model_combo.addItem(label, m_id)
        self._model_combo.addItem("自定义模型 ID...", "custom")
        self._model_combo.currentIndexChanged.connect(self._update_model_controls_state)

        self._thinking_combo = QComboBox()
        for lvl_id, lvl_label in THINKING_LEVELS:
            self._thinking_combo.addItem(lvl_label, lvl_id)
        self._thinking_combo.currentIndexChanged.connect(self._update_model_controls_state)

        self._custom_model_edit = QLineEdit()
        self._custom_model_edit.setPlaceholderText("输入模型 ID，例如 gemini-4-neon-high")
        self._custom_model_edit.textEdited.connect(self._update_model_controls_state)

        self._effective_model_preview = QLabel("")

        self._theme_combo = QComboBox()
        self._theme_combo.addItem("浅色 (Light)", "light")
        self._theme_combo.addItem("暗色 (Dark)", "dark")
        self._theme_combo.currentIndexChanged.connect(self._on_theme_preview)

        self._cleanup_combo = QComboBox()
        for mode_id, mode_label in CONVERSATION_CLEANUP_OPTIONS:
            self._cleanup_combo.addItem(mode_label, mode_id)
        self._cleanup_now_btn = QPushButton("清理旧临时会话")
        self._cleanup_now_btn.clicked.connect(self._on_cleanup_old_conversations)
        cleanup_row = QHBoxLayout()
        cleanup_row.setSpacing(8)
        cleanup_row.addWidget(self._cleanup_combo, 1)
        cleanup_row.addWidget(self._cleanup_now_btn)

        self._show_tray_chk = QCheckBox("在 Windows 系统托盘显示图标（关闭时静默后台运行）")

        form.addRow("总开关：", self._enabled_chk)
        form.addRow("自动弹窗：", self._auto_popup_chk)
        form.addRow("全局快捷键：", self._hotkey_edit)
        form.addRow("默认模型：", self._model_combo)
        form.addRow("思考强度：", self._thinking_combo)
        form.addRow("自定义模型 ID：", self._custom_model_edit)
        form.addRow("实际请求模型：", self._effective_model_preview)
        form.addRow("界面主题：", self._theme_combo)
        form.addRow("临时会话清理：", cleanup_row)
        form.addRow("系统托盘：", self._show_tray_chk)

        self._tabs.addTab(tab, "常规")

    def _build_actions_tab(self) -> None:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        layout.setSpacing(10)

        left = QVBoxLayout()
        self._action_list = QListWidget()
        self._action_list.currentRowChanged.connect(self._on_action_selected)
        left.addWidget(self._action_list, 1)

        list_btns = QHBoxLayout()
        add_btn = QPushButton("新增")
        del_btn = QPushButton("删除")
        up_btn = QPushButton("上移")
        down_btn = QPushButton("下移")
        add_btn.clicked.connect(self._add_action)
        del_btn.clicked.connect(self._delete_action)
        up_btn.clicked.connect(lambda: self._move_action(-1))
        down_btn.clicked.connect(lambda: self._move_action(1))
        for b in (add_btn, del_btn, up_btn, down_btn):
            list_btns.addWidget(b)
        left.addLayout(list_btns)
        layout.addLayout(left, 2)

        right = QFormLayout()
        self._action_enabled_chk = QCheckBox("在工具条上显示")
        self._action_icon_edit = QLineEdit()
        self._action_label_edit = QLineEdit()
        self._action_prompt_edit = QPlainTextEdit()
        self._action_prompt_edit.setPlaceholderText("使用 {{text}} 作为划中文字的占位符")

        self._action_enabled_chk.toggled.connect(self._commit_current_action)
        self._action_icon_edit.textEdited.connect(self._commit_current_action)
        self._action_label_edit.textEdited.connect(self._commit_current_action)
        self._action_prompt_edit.textChanged.connect(self._commit_current_action)

        right.addRow("启用：", self._action_enabled_chk)
        right.addRow("图标：", self._action_icon_edit)
        right.addRow("名称：", self._action_label_edit)
        right.addRow("Prompt 模板：", self._action_prompt_edit)
        hint = QLabel("提示：模板中用 {{text}} 代表鼠标划选中的文本。")
        right.addRow("", hint)
        layout.addLayout(right, 3)

        self._tabs.addTab(tab, "划词技能")

    def _build_blacklist_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(
            QLabel(
                "默认黑名单为空，所有桌面软件与浏览器均可划词。\n"
                "如需在特定软件（如全屏游戏、Photoshop）中禁用自动弹出，可在此添加进程名："
            )
        )

        row = QHBoxLayout()
        self._blacklist_input = QLineEdit()
        self._blacklist_input.setPlaceholderText("输入进程名，例如 photoshop.exe")
        add_btn = QPushButton("添加")
        add_btn.clicked.connect(self._add_blacklist_item)
        row.addWidget(self._blacklist_input, 1)
        row.addWidget(add_btn)
        layout.addLayout(row)

        self._blacklist_list = QListWidget()
        layout.addWidget(self._blacklist_list, 1)

        rem_btn = QPushButton("移除选中进程")
        rem_btn.clicked.connect(self._remove_blacklist_item)
        layout.addWidget(rem_btn)

        self._tabs.addTab(tab, "应用黑名单")

    def _build_diagnostics_tab(self) -> None:
        tab = QWidget()
        form = QFormLayout(tab)

        self._diag_status_label = QLabel(self._conn.masked_status())
        self._diag_python_label = QLabel(sys.executable)
        self._diag_python_label.setWordWrap(True)
        self._diag_cfg_label = QLabel(str(self._config_path))
        self._diag_cfg_label.setWordWrap(True)
        self._diag_log_label = QLabel(str(self._log_dir or "默认日志目录"))
        self._diag_log_label.setWordWrap(True)

        test_btn = QPushButton("测试 AGY 桌面端连通性")
        test_btn.clicked.connect(self._test_agy_connection)

        form.addRow("AGY 连接状态：", self._diag_status_label)
        form.addRow("Python 运行环境：", self._diag_python_label)
        form.addRow("配置文件路径：", self._diag_cfg_label)
        form.addRow("日志目录：", self._diag_log_label)
        form.addRow("", test_btn)

        self._tabs.addTab(tab, "关于与诊断")

    def _load_fields_from_config(self) -> None:
        self._enabled_chk.setChecked(self._config.enabled)
        self._auto_popup_chk.setChecked(self._config.auto_popup)
        self._hotkey_edit.setText(self._config.hotkey)
        idx_m = self._model_combo.findData(self._config.default_model)
        if idx_m >= 0:
            self._model_combo.setCurrentIndex(idx_m)
        else:
            custom_idx = self._model_combo.findData("custom")
            if custom_idx >= 0:
                self._model_combo.setCurrentIndex(custom_idx)
            self._custom_model_edit.setText(
                self._config.custom_model_id or self._config.default_model
            )
        if self._config.default_model == "custom":
            self._custom_model_edit.setText(self._config.custom_model_id)

        idx_lvl = self._thinking_combo.findData(self._config.thinking_level)
        if idx_lvl >= 0:
            self._thinking_combo.setCurrentIndex(idx_lvl)

        self._update_model_controls_state()

        idx_t = self._theme_combo.findData(self._config.theme)
        if idx_t >= 0:
            self._theme_combo.setCurrentIndex(idx_t)
        idx_c = self._cleanup_combo.findData(self._config.conversation_cleanup)
        if idx_c >= 0:
            self._cleanup_combo.setCurrentIndex(idx_c)
        self._show_tray_chk.setChecked(self._config.show_tray_icon)

        self._refresh_action_list(select_row=0)
        self._blacklist_list.clear()
        for proc in self._config.blacklist:
            self._blacklist_list.addItem(proc)

    def _refresh_action_list(self, select_row: int = 0) -> None:
        self._action_list.blockSignals(True)
        self._action_list.clear()
        for a in self._config.actions:
            prefix = "✓" if a.enabled else "○"
            self._action_list.addItem(QListWidgetItem(f"{prefix} {a.icon} {a.label}"))
        self._action_list.blockSignals(False)
        if self._config.actions:
            row = max(0, min(select_row, len(self._config.actions) - 1))
            self._action_list.setCurrentRow(row)
            self._on_action_selected(row)

    def _on_action_selected(self, row: int) -> None:
        self._current_action_row = row
        if row < 0 or row >= len(self._config.actions):
            return
        action = self._config.actions[row]
        for w in (
            self._action_enabled_chk,
            self._action_icon_edit,
            self._action_label_edit,
            self._action_prompt_edit,
        ):
            w.blockSignals(True)
        self._action_enabled_chk.setChecked(action.enabled)
        self._action_icon_edit.setText(action.icon)
        self._action_label_edit.setText(action.label)
        self._action_prompt_edit.setPlainText(action.prompt)
        for w in (
            self._action_enabled_chk,
            self._action_icon_edit,
            self._action_label_edit,
            self._action_prompt_edit,
        ):
            w.blockSignals(False)

    def _commit_current_action(self) -> None:
        row = self._current_action_row
        if row < 0 or row >= len(self._config.actions):
            return
        action = self._config.actions[row]
        action.enabled = self._action_enabled_chk.isChecked()
        action.icon = self._action_icon_edit.text().strip() or "✨"
        action.label = self._action_label_edit.text().strip() or action.id
        action.prompt = self._action_prompt_edit.toPlainText()
        item = self._action_list.item(row)
        if item:
            prefix = "✓" if action.enabled else "○"
            item.setText(f"{prefix} {action.icon} {action.label}")

    def _add_action(self) -> None:
        idx = len(self._config.actions) + 1
        new_action = ActionItem(
            id=f"custom_{idx}",
            label=f"自定义技能{idx}",
            icon="✨",
            prompt="请针对以下内容给出专业解答：\n\n{{text}}",
            enabled=True,
        )
        self._config.actions.append(new_action)
        self._refresh_action_list(select_row=len(self._config.actions) - 1)

    def _delete_action(self) -> None:
        if len(self._config.actions) <= 1:
            QMessageBox.information(self, "提示", "至少保留一个划词技能。")
            return
        row = self._action_list.currentRow()
        if 0 <= row < len(self._config.actions):
            self._config.actions.pop(row)
            self._refresh_action_list(select_row=max(0, row - 1))

    def _move_action(self, delta: int) -> None:
        row = self._action_list.currentRow()
        new_row = row + delta
        if 0 <= row < len(self._config.actions) and 0 <= new_row < len(self._config.actions):
            actions = self._config.actions
            actions[row], actions[new_row] = actions[new_row], actions[row]
            self._refresh_action_list(select_row=new_row)

    def _add_blacklist_item(self) -> None:
        name = self._blacklist_input.text().strip().lower()
        if not name:
            return
        if not name.endswith(".exe"):
            name = f"{name}.exe"
        existing = {
            self._blacklist_list.item(i).text().lower()
            for i in range(self._blacklist_list.count())
        }
        if name not in existing:
            self._blacklist_list.addItem(name)
        self._blacklist_input.clear()

    def _remove_blacklist_item(self) -> None:
        row = self._blacklist_list.currentRow()
        if row >= 0:
            self._blacklist_list.takeItem(row)

    def _test_agy_connection(self) -> None:
        client = AgyConversationClient(self._conn)
        ok = client.ping()
        if ok:
            self._diag_status_label.setText(f"{self._conn.masked_status()} [连通正常]")
            QMessageBox.information(self, "连接测试", "AGY 桌面端本地服务响应正常！")
        else:
            self._diag_status_label.setText(f"{self._conn.masked_status()} [未连通]")
            QMessageBox.warning(
                self,
                "连接测试",
                "暂未检测到 AGY 桌面端本地服务，请确认插件已由 AGY 桌面端启动。",
            )

    def _on_cleanup_old_conversations(self) -> None:
        if self._cleanup_worker is not None and self._cleanup_worker.isRunning():
            return
        self._cleanup_now_btn.setEnabled(False)
        self._cleanup_now_btn.setText("清理中...")
        worker = _CleanupWorker(self._conn, self)
        worker.finished_count.connect(self._on_cleanup_finished)
        worker.failed.connect(self._on_cleanup_failed)
        self._cleanup_worker = worker
        worker.start()

    def _on_cleanup_finished(self, count: int) -> None:
        self._cleanup_now_btn.setEnabled(True)
        self._cleanup_now_btn.setText("清理旧临时会话")
        if count > 0:
            QMessageBox.information(
                self, "清理完成", f"已彻底清理 {count} 条旧的划词临时归档会话。"
            )
        else:
            QMessageBox.information(
                self, "清理完成", "没有需要清理的旧临时归档会话。"
            )

    def _on_cleanup_failed(self, message: str) -> None:
        self._cleanup_now_btn.setEnabled(True)
        self._cleanup_now_btn.setText("清理旧临时会话")
        QMessageBox.warning(self, "清理失败", f"未能清理旧临时会话：{message}")

    def _on_theme_preview(self) -> None:
        theme = str(self._theme_combo.currentData() or "light")
        self.setStyleSheet(build_dialog_qss(theme))

    def _update_model_controls_state(self) -> None:
        model_id = str(self._model_combo.currentData() or "flash")
        thinking_lvl = str(self._thinking_combo.currentData() or "low")
        custom_text = self._custom_model_edit.text().strip()

        is_thinking = model_id in THINKING_CAPABLE_MODELS
        is_custom = model_id == "custom"
        self._thinking_combo.setEnabled(is_thinking)
        self._custom_model_edit.setEnabled(is_custom)

        effective = resolve_effective_model(model_id, thinking_lvl, custom_text)
        hint = "" if is_thinking else "（当前模型不使用思考强度后缀）"
        self._effective_model_preview.setText(f"{effective} {hint}".strip())

    def build_updated_config(self) -> AppConfig:
        """Assemble the edited AppConfig from UI controls."""
        self._commit_current_action()
        self._config.enabled = self._enabled_chk.isChecked()
        self._config.auto_popup = self._auto_popup_chk.isChecked()
        self._config.hotkey = self._hotkey_edit.text().strip() or "Alt+E"
        self._config.default_model = str(self._model_combo.currentData() or "flash")
        self._config.thinking_level = str(self._thinking_combo.currentData() or "low")
        self._config.custom_model_id = self._custom_model_edit.text().strip()
        self._config.theme = str(self._theme_combo.currentData() or "light")
        cleanup_mode = str(self._cleanup_combo.currentData() or "delete")
        self._config.conversation_cleanup = cleanup_mode
        self._config.auto_archive = cleanup_mode != "keep"
        self._config.show_tray_icon = self._show_tray_chk.isChecked()
        self._config.blacklist = [
            self._blacklist_list.item(i).text()
            for i in range(self._blacklist_list.count())
        ]
        return self._config.normalize()

    def _on_save(self) -> None:
        updated = self.build_updated_config()
        save_config(updated, self._config_path)
        self.config_saved.emit(updated)
        self.accept()
