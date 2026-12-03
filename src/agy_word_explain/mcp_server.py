"""Stdio MCP server that auto-launches and supervises the PySide6 word-explain tray daemon."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .agy_client import AgyConnectionConfig
from .config import default_config_path, load_config, save_config

logger = logging.getLogger("agy_word_explain.mcp")


def resolve_gui_python(python_exe: str | None = None) -> str:
    """Prefer sibling pythonw.exe on Windows so the tray daemon starts with no console window."""
    base = Path(python_exe or sys.executable)
    if sys.platform == "win32":
        pythonw = base.with_name("pythonw.exe")
        if pythonw.exists():
            return str(pythonw)
    return str(base)


class GuiDaemonSupervisor:
    """Launches and supervises scripts/run_sidecar.py alongside the AGY MCP lifecycle."""

    def __init__(
        self,
        run_sidecar_path: Path,
        python_exe: str | None = None,
        max_crash_restarts: int = 3,
    ) -> None:
        self.run_sidecar_path = Path(run_sidecar_path)
        self.python_exe = resolve_gui_python(python_exe)
        self.max_crash_restarts = max_crash_restarts

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._proc: subprocess.Popen[bytes] | None = None
        self._monitor_thread: threading.Thread | None = None
        self._restart_count = 0

    def start(self) -> None:
        """Start the GUI tray daemon and watch for unexpected crashes."""
        if self._monitor_thread and self._monitor_thread.is_alive():
            return
        self._stop_event.clear()
        self._spawn_once()
        self._monitor_thread = threading.Thread(
            target=self._watch_loop, name="AgyGuiSupervisor", daemon=True
        )
        self._monitor_thread.start()

    def stop(self) -> None:
        """Terminate the supervised tray daemon cleanly when AGY shuts down the MCP server."""
        self._stop_event.set()
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=2.0)

    def status_dict(self) -> dict[str, Any]:
        with self._lock:
            proc = self._proc
            running = proc is not None and proc.poll() is None
            pid = proc.pid if running and proc is not None else None
            return {
                "daemon_running": running,
                "daemon_pid": pid,
                "restart_count": self._restart_count,
            }

    def _spawn_once(self) -> None:
        if not self.run_sidecar_path.exists():
            logger.error("Sidecar script not found: %s", self.run_sidecar_path)
            return

        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        try:
            cmd = (
                [str(self.run_sidecar_path)]
                if self.run_sidecar_path.suffix.lower() == ".exe"
                else [self.python_exe, str(self.run_sidecar_path)]
            )
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=os.environ.copy(),
                creationflags=creationflags,
            )
            with self._lock:
                self._proc = proc
            logger.info("Spawned word-explain GUI daemon pid=%s", proc.pid)
        except Exception as exc:
            logger.exception("Failed to spawn word-explain GUI daemon: %s", exc)

    def _watch_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                proc = self._proc
            if proc is None:
                break
            ret = proc.poll()
            if ret is None:
                self._stop_event.wait(0.5)
                continue

            if self._stop_event.is_set():
                break

            # Exit code 0 means either single-instance mutex already active or user clicked Quit
            if ret == 0:
                logger.info("GUI daemon exited cleanly with code 0; not restarting.")
                break

            if self._restart_count >= self.max_crash_restarts:
                logger.error(
                    "GUI daemon crashed (code=%s) and reached max restarts (%d).",
                    ret,
                    self.max_crash_restarts,
                )
                break

            self._restart_count += 1
            logger.warning(
                "GUI daemon crashed (code=%s); restarting (%d/%d)...",
                ret,
                self._restart_count,
                self.max_crash_restarts,
            )
            if self._stop_event.wait(2.0):
                break
            self._spawn_once()


TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "word_explain_status",
        "description": "Inspect agy-word-explain background daemon status, AGY connection status, hotkey, default model, and blacklist.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "word_explain_toggle",
        "description": "Enable, disable, or toggle agy-word-explain automatic word-selection popups in config.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "enabled": {
                    "type": "boolean",
                    "description": "Set true to enable or false to pause. Omit to toggle the current setting.",
                }
            },
            "additionalProperties": False,
        },
    },
]


class McpStdioServer:
    """Minimal JSON-RPC 2.0 Stdio MCP server for Antigravity plugin lifecycle integration."""

    def __init__(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
        supervisor: GuiDaemonSupervisor | None = None,
        config_path: Path | None = None,
        log_dir: Path | None = None,
    ) -> None:
        self._stdin = stdin or sys.stdin
        self._stdout = stdout or sys.stdout
        self._supervisor = supervisor
        self._config_path = config_path or default_config_path()
        self._log_dir = log_dir
        self._write_lock = threading.Lock()

    def serve_forever(self) -> None:
        """Read newline-delimited JSON-RPC messages until stdin hits EOF."""
        for raw_line in self._stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self._send(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "Parse error"},
                    }
                )
                continue

            if not isinstance(msg, dict):
                continue
            resp = self.handle_message(msg)
            if resp is not None:
                self._send(resp)

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        """Dispatch one JSON-RPC 2.0 request/notification."""
        method = str(msg.get("method") or "")
        msg_id = msg.get("id")
        params = msg.get("params") or {}

        # Notifications have no id -> no response allowed
        if msg_id is None:
            return None

        if method == "initialize":
            client_ver = str(params.get("protocolVersion") or "2024-11-05")
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "agy-word-explain",
                        "version": __version__,
                    },
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": TOOLS_SPEC},
            }

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                args = {}
            result = self._call_tool(tool_name, args)
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "word_explain_status":
            cfg = load_config(self._config_path)
            conn = AgyConnectionConfig.from_env()
            sup = (
                self._supervisor.status_dict()
                if self._supervisor is not None
                else {"daemon_running": False, "daemon_pid": None, "restart_count": 0}
            )
            payload = {
                **sup,
                "agy_status": conn.masked_status(),
                "enabled": cfg.enabled,
                "auto_popup": cfg.auto_popup,
                "hotkey": cfg.hotkey,
                "default_model": cfg.default_model,
                "theme": cfg.theme,
                "blacklist": cfg.blacklist,
                "config_path": str(self._config_path),
                "log_dir": str(self._log_dir) if self._log_dir else "",
            }
            return {
                "content": [
                    {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                ],
                "isError": False,
            }

        if name == "word_explain_toggle":
            cfg = load_config(self._config_path)
            if "enabled" in args and isinstance(args["enabled"], bool):
                cfg.enabled = args["enabled"]
            else:
                cfg.enabled = not cfg.enabled
            save_config(cfg, self._config_path)
            payload = {
                "enabled": cfg.enabled,
                "config_path": str(self._config_path),
            }
            return {
                "content": [
                    {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                ],
                "isError": False,
            }

        return {
            "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
            "isError": True,
        }

    def _send(self, payload: dict[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._write_lock:
            self._stdout.write(line)
            self._stdout.flush()
