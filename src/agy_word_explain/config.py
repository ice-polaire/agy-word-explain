"""Configuration management for agy-word-explain."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

VALID_MODELS = ("flash_lite", "flash", "pro")
VALID_THEMES = ("light", "dark")
VALID_THINKING_LEVELS = ("low", "medium", "high", "extra")
VALID_CONVERSATION_CLEANUP_MODES = ("delete", "archive", "keep")

CONVERSATION_CLEANUP_OPTIONS: tuple[tuple[str, str], ...] = (
    ("delete", "关闭卡片后自动删除（推荐，零占用）"),
    ("archive", "完成后自动归档（隐藏但保留记录）"),
    ("keep", "保留在 AGY 侧边栏"),
)

# (model_id, display_label, supports_thinking_level)
MODEL_PRESETS: tuple[tuple[str, str, bool], ...] = (
    ("flash_lite", "自动极速 (flash_lite)", False),
    ("flash", "自动均衡 (flash)", False),
    ("pro", "自动深度 (pro)", False),
    ("gemini-4-hydrogen", "Gemini 4 Hydrogen", True),
    ("gemini-4-neon", "Gemini 4 Neon", True),
    ("gemini-4-carbon", "Gemini 4 Carbon", True),
)

POPUP_MODEL_LABELS: dict[str, str] = {
    "flash_lite": "极速",
    "flash": "均衡",
    "pro": "深度",
    "gemini-4-hydrogen": "G4 Hydrogen",
    "gemini-4-neon": "G4 Neon",
    "gemini-4-carbon": "G4 Carbon",
}

THINKING_LEVELS: tuple[tuple[str, str], ...] = (
    ("low", "低 (Low)"),
    ("medium", "中 (Medium)"),
    ("high", "高 (High)"),
    ("extra", "极高 (Extra)"),
)

THINKING_CAPABLE_MODELS: frozenset[str] = frozenset(
    m_id for m_id, _label, supports in MODEL_PRESETS if supports
)


def resolve_effective_model(
    model: str,
    thinking_level: str = "low",
    custom_model_id: str = "",
) -> str:
    """Resolve UI model selection + thinking level into an AGY ConversationService model ID."""
    cleaned_model = str(model or "").strip()
    level = (
        thinking_level
        if thinking_level in VALID_THINKING_LEVELS
        else "low"
    )
    if cleaned_model == "custom":
        custom = str(custom_model_id or "").strip()
        return custom if custom else "flash"
    if cleaned_model in THINKING_CAPABLE_MODELS:
        return f"{cleaned_model}-{level}"
    return cleaned_model or "flash"


def split_model_and_thinking(effective_model: str) -> tuple[str, str]:
    """Split a resolved model ID (e.g. 'gemini-4-neon-high') into (base_model, thinking_level)."""
    cleaned = str(effective_model or "").strip() or "flash"
    if cleaned in THINKING_CAPABLE_MODELS:
        return cleaned, "low"
    for base in THINKING_CAPABLE_MODELS:
        prefix = f"{base}-"
        if cleaned.startswith(prefix):
            suffix = cleaned[len(prefix) :]
            if suffix in VALID_THINKING_LEVELS:
                return base, suffix
    return cleaned, "low"


@dataclass
class ActionItem:
    """Represents a single quick-action button on the floating toolbar."""

    id: str
    label: str
    icon: str
    prompt: str
    enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionItem:
        """Create an ActionItem from a dictionary, filling safe defaults."""
        action_id = str(data.get("id") or "custom").strip() or "custom"
        label = str(data.get("label") or action_id).strip() or action_id
        icon = str(data.get("icon") or "✨").strip() or "✨"
        prompt = str(data.get("prompt") or "请解释以下内容：\n\n{{text}}")
        enabled = bool(data.get("enabled", True))
        return cls(id=action_id, label=label, icon=icon, prompt=prompt, enabled=enabled)


def default_actions() -> list[ActionItem]:
    """Return the default core skill actions."""
    return [
        ActionItem(
            id="explain",
            label="解释",
            icon="💡",
            prompt=(
                "请用通俗清晰、条理分明的中文解释下面选中的内容：\n"
                "1. 先给出核心释义（一句话讲清是什么）；\n"
                "2. 再补充关键背景、原理或使用场景要点；\n"
                "3. 如有必要，给出一个简短易懂的例子。\n\n"
                "选中内容：\n{{text}}"
            ),
            enabled=True,
        ),
        ActionItem(
            id="translate",
            label="翻译",
            icon="🌐",
            prompt=(
                "请对下面选中的内容进行高质量中英智能互译：\n"
                "- 若原文主要为外文，请翻译成自然流畅的简体中文；\n"
                "- 若原文主要为中文，请翻译成地道自然的英文；\n"
                "- 对关键专业术语或地道短语可附简短注释。\n\n"
                "原文：\n{{text}}"
            ),
            enabled=True,
        ),
        ActionItem(
            id="summarize",
            label="总结",
            icon="📝",
            prompt=(
                "请提炼下面选中内容的核心观点与关键结论，用简洁的项目符号分点总结：\n\n"
                "{{text}}"
            ),
            enabled=True,
        ),
        ActionItem(
            id="code_explain",
            label="代码解析",
            icon="💻",
            prompt=(
                "请解析下面选中的代码、命令行或报错信息：\n"
                "1. 说明这段内容的作用或问题原因；\n"
                "2. 拆解关键逻辑或参数含义；\n"
                "3. 指出潜在风险、常见坑或改进建议。\n\n"
                "```\n{{text}}\n```"
            ),
            enabled=True,
        ),
    ]


@dataclass
class AppConfig:
    """Top-level persistent user configuration."""

    enabled: bool = True
    auto_popup: bool = True
    hotkey: str = "Alt+E"
    default_model: str = "flash"
    thinking_level: str = "low"
    custom_model_id: str = ""
    conversation_cleanup: str = "delete"
    auto_archive: bool = True
    show_tray_icon: bool = False
    theme: str = "light"
    blacklist: list[str] = field(default_factory=list)
    min_chars_cjk: int = 1
    min_chars_ascii: int = 2
    max_chars: int = 6000
    actions: list[ActionItem] = field(default_factory=default_actions)

    def normalize(self) -> AppConfig:
        """Sanitize configuration bounds and fall back invalid enums."""
        self.default_model = str(self.default_model or "").strip() or "flash"
        if self.thinking_level not in VALID_THINKING_LEVELS:
            self.thinking_level = "low"
        self.custom_model_id = str(self.custom_model_id or "").strip()
        if self.conversation_cleanup not in VALID_CONVERSATION_CLEANUP_MODES:
            self.conversation_cleanup = "delete"
        self.auto_archive = self.conversation_cleanup != "keep"
        if self.theme not in VALID_THEMES:
            self.theme = "light"
        if not self.hotkey or not str(self.hotkey).strip():
            self.hotkey = "Alt+E"
        self.min_chars_cjk = max(1, int(self.min_chars_cjk))
        self.min_chars_ascii = max(1, int(self.min_chars_ascii))
        self.max_chars = max(200, min(30000, int(self.max_chars)))
        self.blacklist = [
            _normalize_process_name(p)
            for p in (self.blacklist or [])
            if str(p).strip()
        ]
        if not self.actions:
            self.actions = default_actions()
        return self

    def effective_model(self) -> str:
        """Return the resolved model ID to send to AGY ConversationService."""
        return resolve_effective_model(
            self.default_model,
            self.thinking_level,
            self.custom_model_id,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a JSON-friendly dictionary."""
        return {
            "enabled": self.enabled,
            "auto_popup": self.auto_popup,
            "hotkey": self.hotkey,
            "default_model": self.default_model,
            "thinking_level": self.thinking_level,
            "custom_model_id": self.custom_model_id,
            "conversation_cleanup": self.conversation_cleanup,
            "auto_archive": self.auto_archive,
            "show_tray_icon": self.show_tray_icon,
            "theme": self.theme,
            "blacklist": list(self.blacklist),
            "min_chars_cjk": self.min_chars_cjk,
            "min_chars_ascii": self.min_chars_ascii,
            "max_chars": self.max_chars,
            "actions": [asdict(a) for a in self.actions],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        """Deserialize configuration from dictionary safely."""
        raw_actions = data.get("actions")
        actions: list[ActionItem]
        if isinstance(raw_actions, list) and raw_actions:
            actions = [
                ActionItem.from_dict(item)
                for item in raw_actions
                if isinstance(item, dict)
            ]
        else:
            actions = default_actions()

        raw_blacklist = data.get("blacklist", [])
        blacklist = (
            [str(x) for x in raw_blacklist if str(x).strip()]
            if isinstance(raw_blacklist, list)
            else []
        )

        if "conversation_cleanup" in data:
            conversation_cleanup = str(data.get("conversation_cleanup") or "delete").strip()
        elif "auto_archive" in data and not bool(data.get("auto_archive")):
            conversation_cleanup = "keep"
        else:
            conversation_cleanup = "delete"

        cfg = cls(
            enabled=bool(data.get("enabled", True)),
            auto_popup=bool(data.get("auto_popup", True)),
            hotkey=str(data.get("hotkey", "Alt+E") or "Alt+E"),
            default_model=str(data.get("default_model", "flash") or "flash"),
            thinking_level=str(data.get("thinking_level", "low") or "low"),
            custom_model_id=str(data.get("custom_model_id", "") or ""),
            conversation_cleanup=conversation_cleanup,
            auto_archive=(conversation_cleanup != "keep"),
            show_tray_icon=bool(data.get("show_tray_icon", False)),
            theme=str(data.get("theme", "light") or "light"),
            blacklist=blacklist,
            min_chars_cjk=_safe_int(data.get("min_chars_cjk"), 1),
            min_chars_ascii=_safe_int(data.get("min_chars_ascii"), 2),
            max_chars=_safe_int(data.get("max_chars"), 6000),
            actions=actions,
        )
        return cfg.normalize()


def _safe_int(val: Any, default: int) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _normalize_process_name(name: str) -> str:
    cleaned = str(name).strip().lower()
    if not cleaned:
        return ""
    if not cleaned.endswith(".exe"):
        cleaned = f"{cleaned}.exe"
    return cleaned


def default_config_path() -> Path:
    """Return the user config file path under Antigravity app data dir."""
    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    base = Path(app_data) if app_data else Path.home() / ".gemini" / "antigravity"
    return base / "agy-word-explain" / "config.json"


def load_config(path: Path | None = None) -> AppConfig:
    """Load config from disk, falling back gracefully to defaults if missing or invalid."""
    target = path or default_config_path()
    if not target.exists():
        return AppConfig().normalize()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig().normalize()
        return AppConfig.from_dict(raw)
    except Exception:
        return AppConfig().normalize()


def save_config(cfg: AppConfig, path: Path | None = None) -> Path:
    """Atomically write configuration JSON to disk."""
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    cfg.normalize()
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(target)
    return target


def is_process_blacklisted(cfg: AppConfig, process_name: str) -> bool:
    """Check whether a foreground process name matches the user's blacklist."""
    norm = _normalize_process_name(process_name)
    if not norm:
        return False
    blacklist_norm = {_normalize_process_name(item) for item in cfg.blacklist}
    return norm in blacklist_norm
