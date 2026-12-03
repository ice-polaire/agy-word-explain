"""Prompt construction utilities for single-shot and follow-up word explanations."""

from __future__ import annotations

from typing import Sequence

from .config import ActionItem

FAST_DIRECT_GUARD = (
    "[系统指令 - 划词即时解释模式]\n"
    "请直接基于提供的内容在当前回复中作答，使用清晰、结构化的 Markdown。\n"
    "严格要求：不要调用任何工具、不要读取或写入本地文件、不要执行终端命令、不要联网搜索，"
    "直接在单步内给出完整且准确的回答。"
)


def truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    """Truncate overly long text while preserving readable boundaries."""
    cleaned = text.strip()
    if max_chars <= 0 or len(cleaned) <= max_chars:
        return cleaned, False
    return cleaned[:max_chars].rstrip() + "\n...(已截断过长选区)", True


def build_action_prompt(
    action: ActionItem,
    selected_text: str,
    max_chars: int = 6000,
) -> str:
    """Build the initial prompt for a floating toolbar action."""
    text_body, _ = truncate_text(selected_text, max_chars)
    template = action.prompt or "请解释以下内容：\n\n{{text}}"
    if "{{text}}" in template:
        body = template.replace("{{text}}", text_body)
    else:
        body = f"{template.rstrip()}\n\n选中内容：\n{text_body}"
    return f"{FAST_DIRECT_GUARD}\n\n{body}"


def build_followup_prompt(
    selected_text: str,
    action_label: str,
    history: Sequence[tuple[str, str]],
    question: str,
    max_history_turns: int = 6,
    max_chars: int = 6000,
) -> str:
    """Build a self-contained follow-up prompt carrying original selection and recent turns."""
    text_body, _ = truncate_text(selected_text, max_chars)
    recent_turns = list(history[-max_history_turns:]) if max_history_turns > 0 else []

    parts: list[str] = [
        FAST_DIRECT_GUARD,
        f"当前任务类型：{action_label}",
        f"原始划选文本：\n```\n{text_body}\n```",
    ]

    if recent_turns:
        history_lines: list[str] = ["已有对话上下文："]
        for idx, (user_q, assistant_a) in enumerate(recent_turns, start=1):
            clipped_a, _ = truncate_text(assistant_a, 1800)
            history_lines.append(f"[第 {idx} 轮] 用户：{user_q.strip()}")
            history_lines.append(f"[第 {idx} 轮] 助手：{clipped_a}")
        parts.append("\n".join(history_lines))

    parts.append(f"用户最新追问：\n{question.strip()}")
    return "\n\n".join(parts)
