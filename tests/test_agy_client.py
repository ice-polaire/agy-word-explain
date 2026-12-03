"""Unit tests for AGY ConversationService client using local mock HTTP server."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from agy_word_explain.agy_client import (
    AgyCancelledError,
    AgyClientError,
    AgyConnectionConfig,
    AgyConversationClient,
    AgyNotConnectedError,
)


class MockAgyServer:
    """Thread-safe mock of Antigravity ConversationService + transcript writer."""

    def __init__(self, app_data_dir: Path) -> None:
        self.app_data_dir = app_data_dir
        self.requests: list[tuple[str, dict[str, Any], dict[str, str]]] = []
        self.annotations_history: list[dict[str, Any]] = []
        self.listed_conversations: list[dict[str, Any]] = []
        self.deleted_ids: list[str] = []
        self.on_get_conversation: Any = None
        self.run_state_sequence = ["RUN_STATE_RUNNING", "RUN_STATE_IDLE"]
        self.get_count = 0
        self.write_transcript_on_create = True
        self.use_truncated_full = False
        self.conv_id = "conv-test-123"
        self.expected_token = "secret-csrf-token"

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                body = json.loads(raw)
                headers = {k.lower(): v for k, v in self.headers.items()}
                outer.requests.append((self.path, body, headers))

                if headers.get("x-antigravity-csrf-token") != outer.expected_token:
                    self.send_response(403)
                    self.end_headers()
                    self.wfile.write(b'{"error":"invalid csrf"}')
                    return

                if self.path.endswith("/ListConversations"):
                    include_archived = bool(body.get("includeArchived", False))
                    req_tags = set(body.get("tags") or [])
                    items = []
                    for conv in outer.listed_conversations:
                        ann = conv.get("annotations") or {}
                        if not include_archived and ann.get("archived") is True:
                            continue
                        meta_tags = set((conv.get("metadata") or {}).get("tags") or [])
                        if req_tags and not req_tags.issubset(meta_tags):
                            continue
                        items.append(conv)
                    resp = {"conversations": items, "nextPageToken": ""}
                elif self.path.endswith("/CreateConversation"):
                    if outer.write_transcript_on_create:
                        outer._write_transcript()
                    resp = {
                        "conversation": {
                            "id": outer.conv_id,
                            "state": {"runState": "RUN_STATE_RUNNING"},
                        }
                    }
                elif self.path.endswith("/GetConversation"):
                    if outer.on_get_conversation is not None:
                        outer.on_get_conversation()
                    idx = min(outer.get_count, len(outer.run_state_sequence) - 1)
                    state = outer.run_state_sequence[idx]
                    outer.get_count += 1
                    resp = {
                        "conversation": {
                            "id": outer.conv_id,
                            "state": {"runState": state},
                        }
                    }
                elif self.path.endswith("/UpdateConversation"):
                    outer.annotations_history.append(body.get("annotations", {}))
                    resp = {
                        "conversation": {
                            "id": outer.conv_id,
                            "annotations": body.get("annotations", {}),
                        }
                    }
                elif self.path.endswith("/DeleteConversation"):
                    outer.deleted_ids.append(str(body.get("conversationId") or ""))
                    resp = {}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return

                encoded = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def address(self) -> str:
        host, port = self._server.server_address
        return f"{host}:{port}"

    def _write_transcript(self) -> None:
        logs_dir = (
            self.app_data_dir
            / "brain"
            / self.conv_id
            / ".system_generated"
            / "logs"
        )
        logs_dir.mkdir(parents=True, exist_ok=True)
        compact = logs_dir / "transcript.jsonl"
        full = logs_dir / "transcript_full.jsonl"

        if self.use_truncated_full:
            compact_rows = [
                {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT"},
                {
                    "step_index": 1,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "status": "DONE",
                    "content": "truncated...",
                    "truncated_fields": ["content"],
                },
            ]
            full_rows = [
                {
                    "step_index": 1,
                    "source": "MODEL",
                    "type": "PLANNER_RESPONSE",
                    "status": "DONE",
                    "content": "完整回复来自 transcript_full.jsonl",
                }
            ]
            compact.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in compact_rows),
                encoding="utf-8",
            )
            full.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in full_rows),
                encoding="utf-8",
            )
        else:
            rows = [
                '{"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT"}',
                "{malformed line while flushing",
                json.dumps(
                    {
                        "step_index": 1,
                        "source": "MODEL",
                        "type": "PLANNER_RESPONSE",
                        "status": "DONE",
                        "content": "## 解释\n这是一个测试回答。",
                    },
                    ensure_ascii=False,
                ),
            ]
            compact.write_text("\n".join(rows), encoding="utf-8")

    def __enter__(self) -> MockAgyServer:
        self._thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self._server.shutdown()
        self._server.server_close()


def test_missing_env_reports_not_connected(tmp_path: Path):
    conn = AgyConnectionConfig.from_env(
        {"ANTIGRAVITY_APP_DATA_DIR": str(tmp_path)}
    )
    assert conn.is_configured is False
    assert "缺少 ANTIGRAVITY_LS_ADDRESS" in conn.masked_status()

    client = AgyConversationClient(conn)
    assert client.ping() is False
    with pytest.raises(AgyNotConnectedError):
        client.ask("hello")


def test_ask_reads_reply_and_auto_archives(tmp_path: Path):
    with MockAgyServer(tmp_path) as server:
        conn = AgyConnectionConfig(
            ls_address=server.address,
            csrf_token=server.expected_token,
            app_data_dir=tmp_path,
        )
        assert "secret-csrf-token" not in conn.masked_status()
        client = AgyConversationClient(conn)
        assert client.ping() is True

        reply = client.ask(
            "解释一下幂等",
            model="flash",
            title="解释: 幂等",
            auto_archive=True,
            poll_interval_s=0.05,
        )
        assert reply.conversation_id == "conv-test-123"
        assert "这是一个测试回答" in reply.content
        assert reply.archived is True
        assert {"archived": True} in server.annotations_history

        client.keep_in_agy(reply.conversation_id)
        assert {"archived": False, "starred": True} in server.annotations_history


def test_ask_reads_full_transcript_when_content_truncated(tmp_path: Path):
    with MockAgyServer(tmp_path) as server:
        server.use_truncated_full = True
        conn = AgyConnectionConfig(
            ls_address=server.address,
            csrf_token=server.expected_token,
            app_data_dir=tmp_path,
        )
        client = AgyConversationClient(conn)
        reply = client.ask("test", auto_archive=False, poll_interval_s=0.05)
        assert reply.content == "完整回复来自 transcript_full.jsonl"
        assert reply.archived is False
        assert server.annotations_history == []


def test_ask_supports_cancellation(tmp_path: Path):
    with MockAgyServer(tmp_path) as server:
        server.write_transcript_on_create = False
        conn = AgyConnectionConfig(
            ls_address=server.address,
            csrf_token=server.expected_token,
            app_data_dir=tmp_path,
        )
        client = AgyConversationClient(conn)
        cancel = threading.Event()
        cancel.set()

        with pytest.raises(AgyCancelledError):
            client.ask("test", cancel_event=cancel)


def test_cleanup_archived_word_explain_conversations_skips_starred_and_pinned(
    tmp_path: Path,
):
    with MockAgyServer(tmp_path) as server:
        server.listed_conversations = [
            {
                "id": "conv-archived-plain",
                "metadata": {"tags": ["word-explain"]},
                "annotations": {"archived": True},
            },
            {
                "id": "conv-archived-starred",
                "metadata": {"tags": ["word-explain"]},
                "annotations": {"archived": True, "starred": True},
            },
            {
                "id": "conv-archived-pinned",
                "metadata": {"tags": ["word-explain"]},
                "annotations": {"archived": True, "pinned": True},
            },
            {
                "id": "conv-active",
                "metadata": {"tags": ["word-explain"]},
                "annotations": {"archived": False},
            },
            {
                "id": "conv-other-tag",
                "metadata": {"tags": ["automation"]},
                "annotations": {"archived": True},
            },
        ]
        conn = AgyConnectionConfig(
            ls_address=server.address,
            csrf_token=server.expected_token,
            app_data_dir=tmp_path,
        )
        client = AgyConversationClient(conn)
        deleted = client.cleanup_archived_word_explain_conversations()
        assert deleted == 1
        assert server.deleted_ids == ["conv-archived-plain"]


def test_ask_delete_mode_deletes_on_cancel_and_timeout(tmp_path: Path):
    with MockAgyServer(tmp_path) as server:
        server.write_transcript_on_create = False
        server.run_state_sequence = ["RUN_STATE_RUNNING"]
        cancel = threading.Event()
        server.on_get_conversation = cancel.set
        conn = AgyConnectionConfig(
            ls_address=server.address,
            csrf_token=server.expected_token,
            app_data_dir=tmp_path,
        )
        client = AgyConversationClient(conn)

        with pytest.raises(AgyCancelledError):
            client.ask(
                "test cancel",
                cleanup_mode="delete",
                cancel_event=cancel,
                poll_interval_s=0.05,
            )
        assert server.deleted_ids == ["conv-test-123"]

        server.deleted_ids.clear()
        server.on_get_conversation = None
        with pytest.raises(AgyClientError):
            client.ask(
                "test timeout",
                cleanup_mode="delete",
                timeout_s=0.08,
                poll_interval_s=0.05,
            )
        assert server.deleted_ids == ["conv-test-123"]
