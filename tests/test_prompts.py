"""Unit tests for prompt building and multi-turn follow-up context."""

from agy_word_explain.config import ActionItem
from agy_word_explain.prompts import (
    FAST_DIRECT_GUARD,
    build_action_prompt,
    build_followup_prompt,
    truncate_text,
)


def test_truncate_text_marks_overflow():
    text, truncated = truncate_text("hello world", 5)
    assert truncated is True
    assert text.startswith("hello")
    assert "截断" in text


def test_build_action_prompt_replaces_placeholder_and_adds_guard():
    action = ActionItem(
        id="custom",
        label="自定义",
        icon="✨",
        prompt="请分析以下术语：\n{{text}}\n要求简明。",
    )
    prompt = build_action_prompt(action, "  idempotency  ")
    assert FAST_DIRECT_GUARD in prompt
    assert "请分析以下术语：\nidempotency\n要求简明。" in prompt


def test_build_action_prompt_appends_text_when_placeholder_missing():
    action = ActionItem(
        id="no_placeholder",
        label="无占位符",
        icon="✨",
        prompt="请把内容翻成英文：",
    )
    prompt = build_action_prompt(action, "你好世界")
    assert "请把内容翻成英文：\n\n选中内容：\n你好世界" in prompt


def test_build_followup_prompt_keeps_recent_history():
    history = [
        ("它和幂等有什么区别？", "第一轮回答"),
        ("能举个HTTP例子吗？", "PUT 通常是幂等的"),
    ]
    prompt = build_followup_prompt(
        selected_text="Idempotency",
        action_label="解释",
        history=history,
        question="POST 为什么通常不幂等？",
        max_history_turns=1,
    )
    assert "原始划选文本：\n```\nIdempotency\n```" in prompt
    assert "第一轮回答" not in prompt
    assert "能举个HTTP例子吗？" in prompt
    assert "POST 为什么通常不幂等？" in prompt
