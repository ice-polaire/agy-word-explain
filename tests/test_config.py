"""Unit tests for configuration loading, saving, defaults, and blacklist matching."""

from pathlib import Path

from agy_word_explain.config import (
    ActionItem,
    AppConfig,
    is_process_blacklisted,
    load_config,
    resolve_effective_model,
    save_config,
    split_model_and_thinking,
)


def test_default_config_has_empty_blacklist_and_four_actions(tmp_path: Path):
    cfg = load_config(tmp_path / "missing.json")
    assert cfg.enabled is True
    assert cfg.auto_popup is True
    assert cfg.default_model == "flash"
    assert cfg.conversation_cleanup == "delete"
    assert cfg.auto_archive is True
    assert cfg.show_tray_icon is False
    assert cfg.blacklist == []
    assert [a.id for a in cfg.actions] == [
        "explain",
        "translate",
        "summarize",
        "code_explain",
    ]


def test_corrupted_json_falls_back_gracefully(tmp_path: Path):
    bad_file = tmp_path / "config.json"
    bad_file.write_text("{not valid json!!!", encoding="utf-8")
    cfg = load_config(bad_file)
    assert cfg.default_model == "flash"
    assert len(cfg.actions) == 4


def test_save_and_reload_roundtrip_with_custom_action_and_blacklist(tmp_path: Path):
    target = tmp_path / "nested" / "config.json"
    cfg = AppConfig(
        hotkey="Ctrl+Shift+E",
        default_model="pro",
        theme="dark",
        blacklist=["Game.exe", "photoshop"],
        actions=[
            ActionItem(
                id="polish",
                label="润色",
                icon="✍️",
                prompt="请润色：\n{{text}}",
                enabled=True,
            )
        ],
    )
    save_config(cfg, target)
    loaded = load_config(target)

    assert loaded.hotkey == "Ctrl+Shift+E"
    assert loaded.default_model == "pro"
    assert loaded.theme == "dark"
    assert loaded.blacklist == ["game.exe", "photoshop.exe"]
    assert len(loaded.actions) == 1
    assert loaded.actions[0].label == "润色"


def test_invalid_enum_values_normalize_to_defaults():
    cfg = AppConfig.from_dict(
        {
            "default_model": "   ",
            "thinking_level": "ultra",
            "conversation_cleanup": "invalid_mode",
            "theme": "rainbow",
            "max_chars": 10,
        }
    )
    assert cfg.default_model == "flash"
    assert cfg.thinking_level == "low"
    assert cfg.conversation_cleanup == "delete"
    assert cfg.theme == "light"
    assert cfg.max_chars == 200


def test_conversation_cleanup_migration_and_roundtrip(tmp_path: Path):
    legacy_keep = AppConfig.from_dict({"auto_archive": False})
    assert legacy_keep.conversation_cleanup == "keep"
    assert legacy_keep.auto_archive is False

    target = tmp_path / "cleanup_cfg.json"
    save_config(AppConfig(conversation_cleanup="archive"), target)
    loaded = load_config(target)
    assert loaded.conversation_cleanup == "archive"
    assert loaded.auto_archive is True

    save_config(AppConfig(conversation_cleanup="keep"), target)
    loaded_keep = load_config(target)
    assert loaded_keep.conversation_cleanup == "keep"
    assert loaded_keep.auto_archive is False


def test_gemini_model_and_thinking_level_resolution(tmp_path: Path):
    assert resolve_effective_model("flash", "high") == "flash"
    assert resolve_effective_model("gemini-4-neon", "high") == "gemini-4-neon-high"
    assert resolve_effective_model("gemini-4-carbon", "extra") == "gemini-4-carbon-extra"
    assert resolve_effective_model("custom", "low", "my-custom-gemini") == "my-custom-gemini"

    assert split_model_and_thinking("gemini-4-neon-high") == ("gemini-4-neon", "high")
    assert split_model_and_thinking("flash_lite") == ("flash_lite", "low")

    cfg = AppConfig(default_model="gemini-4-neon", thinking_level="high")
    assert cfg.effective_model() == "gemini-4-neon-high"
    target = tmp_path / "cfg.json"
    save_config(cfg, target)
    loaded = load_config(target)
    assert loaded.default_model == "gemini-4-neon"
    assert loaded.thinking_level == "high"
    assert loaded.effective_model() == "gemini-4-neon-high"


def test_blacklist_matching_is_case_and_suffix_insensitive():
    cfg = AppConfig(blacklist=["Code.exe", "notepad"])
    assert is_process_blacklisted(cfg, "code.exe") is True
    assert is_process_blacklisted(cfg, "CODE") is True
    assert is_process_blacklisted(cfg, "NotePad.EXE") is True
    assert is_process_blacklisted(cfg, "chrome.exe") is False
    assert is_process_blacklisted(cfg, "") is False
