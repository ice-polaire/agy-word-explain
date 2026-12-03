"""Zero-CLI Antigravity ConversationService HTTP client and transcript reader."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class AgyClientError(RuntimeError):
    """Base error for AGY ConversationService interactions."""


class AgyNotConnectedError(AgyClientError):
    """Raised when AGY desktop environment variables are missing or server is unreachable."""


class AgyCancelledError(AgyClientError):
    """Raised when an in-flight explanation request is cancelled by the user."""


@dataclass(frozen=True)
class AgyConnectionConfig:
    """Connection parameters injected by Antigravity Desktop Sidecar runtime."""

    ls_address: str
    csrf_token: str
    app_data_dir: Path
    project_id: str | None = None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> AgyConnectionConfig:
        """Build connection config from environment variables without logging secrets."""
        source = env if env is not None else os.environ
        ls_address = (source.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
        csrf_token = (source.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
        app_data_raw = (source.get("ANTIGRAVITY_APP_DATA_DIR") or "").strip()
        app_data_dir = (
            Path(app_data_raw)
            if app_data_raw
            else Path.home() / ".gemini" / "antigravity"
        )
        project_id = (source.get("ANTIGRAVITY_PROJECT_ID") or "").strip() or None
        return cls(
            ls_address=ls_address,
            csrf_token=csrf_token,
            app_data_dir=app_data_dir,
            project_id=project_id,
        )

    @property
    def is_configured(self) -> bool:
        """Return True when both LS address and CSRF token are present."""
        return bool(self.ls_address and self.csrf_token)

    def masked_status(self) -> str:
        """Return a human-readable connection status without revealing token material."""
        if not self.ls_address:
            return "未检测到 AGY 桌面端会话 (缺少 ANTIGRAVITY_LS_ADDRESS)"
        if not self.csrf_token:
            return f"检测到地址 {self.ls_address}，但缺少 CSRF 凭据"
        return f"已连接 AGY 桌面端 ({self.ls_address})"


@dataclass
class AgyReply:
    """Result returned by ConversationService + transcript extraction."""

    conversation_id: str
    content: str
    model: str
    archived: bool


class AgyConversationClient:
    """Client for Antigravity's local Connect HTTP+JSON ConversationService."""

    SERVICE_PREFIX = "product.v1.ConversationService"

    def __init__(
        self,
        conn: AgyConnectionConfig | None = None,
        request_timeout_s: float = 10.0,
    ) -> None:
        self.conn = conn or AgyConnectionConfig.from_env()
        self.request_timeout_s = request_timeout_s

    def _call_rpc(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.conn.is_configured:
            raise AgyNotConnectedError(
                "未连接到 Antigravity 桌面端，请从 AGY 桌面端启用并启动本插件。"
            )
        url = f"http://{self.conn.ls_address}/{self.SERVICE_PREFIX}/{method}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url=url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Connect-Protocol-Version": "1",
                "x-antigravity-csrf-token": self.conn.csrf_token,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.request_timeout_s) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:200]
            except Exception:
                pass
            raise AgyClientError(f"AGY RPC {method} 返回 HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise AgyNotConnectedError(
                f"无法连接 AGY 桌面端本地服务 ({self.conn.ls_address}): {exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise AgyClientError(f"调用 AGY RPC {method} 超时") from exc

    def ping(self) -> bool:
        """Check whether AGY ConversationService responds cleanly."""
        if not self.conn.is_configured:
            return False
        try:
            self._call_rpc("ListConversations", {"pageSize": 1})
            return True
        except AgyClientError:
            return False

    def create_conversation(
        self,
        prompt_text: str,
        model: str = "flash",
        title: str = "",
        tags: list[str] | None = None,
    ) -> str:
        """Create a new AGY conversation with an initial prompt and return its ID."""
        payload: dict[str, Any] = {
            "model": model,
            "tags": tags if tags is not None else ["word-explain"],
            "prompt": [{"text": prompt_text}],
        }
        if title:
            payload["title"] = title
        if self.conn.project_id:
            payload["projectId"] = self.conn.project_id

        data = self._call_rpc("CreateConversation", payload)
        conv = data.get("conversation") or {}
        conv_id = str(conv.get("id") or "").strip()
        if not conv_id:
            raise AgyClientError("CreateConversation 未返回有效的 conversation.id")
        return conv_id

    def get_conversation(self, conversation_id: str) -> dict[str, Any]:
        """Fetch conversation metadata and run state."""
        return self._call_rpc("GetConversation", {"conversationId": conversation_id})

    def update_conversation(
        self, conversation_id: str, annotations: dict[str, Any]
    ) -> dict[str, Any]:
        """Update conversation annotations such as archived/starred/title."""
        return self._call_rpc(
            "UpdateConversation",
            {
                "conversationId": conversation_id,
                "annotations": annotations,
            },
        )

    def archive_conversation(self, conversation_id: str) -> None:
        """Archive a temporary word-explain conversation so it stays out of AGY sidebar."""
        self.update_conversation(conversation_id, {"archived": True})

    def keep_in_agy(self, conversation_id: str) -> None:
        """Unarchive and star a conversation so the user can find it in AGY sidebar."""
        self.update_conversation(conversation_id, {"archived": False, "starred": True})

    def list_conversations(
        self,
        *,
        tags: list[str] | None = None,
        include_archived: bool = False,
        page_size: int = 100,
        page_token: str = "",
    ) -> tuple[list[dict[str, Any]], str]:
        """List conversations matching optional tags and archive state."""
        payload: dict[str, Any] = {
            "pageSize": max(1, min(100, int(page_size))),
            "includeArchived": bool(include_archived),
        }
        if tags:
            payload["tags"] = list(tags)
        if page_token:
            payload["pageToken"] = page_token
        data = self._call_rpc("ListConversations", payload)
        return list(data.get("conversations") or []), str(data.get("nextPageToken") or "")

    def delete_conversation(self, conversation_id: str) -> None:
        """Permanently delete a conversation and all of its local data."""
        self._call_rpc("DeleteConversation", {"conversationId": conversation_id})

    def cleanup_archived_word_explain_conversations(
        self, tag: str = "word-explain"
    ) -> int:
        """Delete old archived temporary word-explain conversations, keeping starred/pinned ones."""
        deleted = 0
        page_token = ""
        seen_tokens: set[str] = set()
        while True:
            convs, next_token = self.list_conversations(
                tags=[tag] if tag else None,
                include_archived=True,
                page_size=100,
                page_token=page_token,
            )
            for conv in convs:
                cid = str(conv.get("id") or "").strip()
                if not cid:
                    continue
                ann = conv.get("annotations") or {}
                if (
                    ann.get("archived") is True
                    and not ann.get("starred")
                    and not ann.get("pinned")
                ):
                    self.delete_conversation(cid)
                    deleted += 1
            if not next_token or next_token in seen_tokens:
                break
            seen_tokens.add(next_token)
            page_token = next_token
        return deleted

    def transcript_paths(self, conversation_id: str) -> tuple[Path, Path]:
        """Return (transcript.jsonl, transcript_full.jsonl) paths for a conversation."""
        logs_dir = (
            self.conn.app_data_dir
            / "brain"
            / conversation_id
            / ".system_generated"
            / "logs"
        )
        return logs_dir / "transcript.jsonl", logs_dir / "transcript_full.jsonl"

    def read_assistant_reply(self, conversation_id: str) -> str | None:
        """Extract the latest completed model response from transcript.jsonl/full."""
        compact_path, full_path = self.transcript_paths(conversation_id)
        if not compact_path.exists():
            return None

        latest_entry: dict[str, Any] | None = None
        for entry in _iter_jsonl_safe(compact_path):
            if (
                entry.get("source") == "MODEL"
                and entry.get("type") == "PLANNER_RESPONSE"
                and entry.get("status") == "DONE"
                and str(entry.get("content") or "").strip()
            ):
                latest_entry = entry

        if latest_entry is None:
            return None

        truncated = latest_entry.get("truncated_fields") or []
        if "content" in truncated and full_path.exists():
            target_step = latest_entry.get("step_index")
            for full_entry in _iter_jsonl_safe(full_path):
                if (
                    target_step is not None
                    and full_entry.get("step_index") == target_step
                    and str(full_entry.get("content") or "").strip()
                ):
                    return str(full_entry["content"]).strip()

        return str(latest_entry["content"]).strip()

    def ask(
        self,
        prompt_text: str,
        model: str = "flash",
        title: str = "划词解释",
        auto_archive: bool = True,
        cleanup_mode: str | None = None,
        cancel_event: threading.Event | None = None,
        timeout_s: float = 90.0,
        poll_interval_s: float = 0.25,
    ) -> AgyReply:
        """Send a prompt to AGY ConversationService, wait for reply, and optionally archive."""
        if cancel_event and cancel_event.is_set():
            raise AgyCancelledError("请求已取消")

        should_archive = auto_archive if cleanup_mode is None else (cleanup_mode != "keep")
        delete_on_abort = cleanup_mode == "delete"

        conv_id = self.create_conversation(
            prompt_text=prompt_text,
            model=model,
            title=title,
            tags=["word-explain"],
        )

        def _cleanup_on_abort() -> None:
            if delete_on_abort:
                _best_effort_delete(self, conv_id)
            elif should_archive:
                _best_effort_archive(self, conv_id)

        deadline = time.monotonic() + timeout_s
        interval = max(0.05, poll_interval_s)
        saw_running = False

        while time.monotonic() < deadline:
            if cancel_event and cancel_event.is_set():
                _cleanup_on_abort()
                raise AgyCancelledError("请求已取消")

            reply_text = self.read_assistant_reply(conv_id)
            if reply_text:
                archived = _best_effort_archive(self, conv_id) if should_archive else False
                return AgyReply(
                    conversation_id=conv_id,
                    content=reply_text,
                    model=model,
                    archived=archived,
                )

            conv_data = self.get_conversation(conv_id)
            conv_obj = conv_data.get("conversation") or conv_data
            state = conv_obj.get("state") or {}
            run_state = str(state.get("runState") or "")

            if run_state == "RUN_STATE_RUNNING":
                saw_running = True
            elif run_state == "RUN_STATE_IDLE" and saw_running:
                # Give transcript filesystem flush up to 2 seconds
                flush_deadline = time.monotonic() + 2.0
                while time.monotonic() < flush_deadline:
                    if cancel_event and cancel_event.is_set():
                        _cleanup_on_abort()
                        raise AgyCancelledError("请求已取消")
                    reply_text = self.read_assistant_reply(conv_id)
                    if reply_text:
                        archived = (
                            _best_effort_archive(self, conv_id) if should_archive else False
                        )
                        return AgyReply(
                            conversation_id=conv_id,
                            content=reply_text,
                            model=model,
                            archived=archived,
                        )
                    time.sleep(0.1)
                break
            elif run_state == "RUN_STATE_IDLE":
                # Also check transcript once more in case it finished before first poll
                reply_text = self.read_assistant_reply(conv_id)
                if reply_text:
                    archived = (
                        _best_effort_archive(self, conv_id) if should_archive else False
                    )
                    return AgyReply(
                        conversation_id=conv_id,
                        content=reply_text,
                        model=model,
                        archived=archived,
                    )

            time.sleep(interval)
            interval = min(0.6, interval * 1.15)

        final_text = self.read_assistant_reply(conv_id)
        if final_text:
            archived = _best_effort_archive(self, conv_id) if should_archive else False
            return AgyReply(
                conversation_id=conv_id,
                content=final_text,
                model=model,
                archived=archived,
            )

        _cleanup_on_abort()
        raise AgyClientError("等待 AGY 回复超时或会话结束但未生成文本结果")


def _best_effort_archive(client: AgyConversationClient, conv_id: str) -> bool:
    try:
        client.archive_conversation(conv_id)
        return True
    except Exception:
        return False


def _best_effort_delete(client: AgyConversationClient, conv_id: str) -> bool:
    try:
        client.delete_conversation(conv_id)
        return True
    except Exception:
        return False


def _iter_jsonl_safe(path: Path):
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    yield obj
    except OSError:
        return
