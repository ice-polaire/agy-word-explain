"""Stdio MCP server that auto-launches and supervises the PySide6 word-explain tray daemon."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .agy_client import AgyConnectionConfig
from .config import default_config_path, load_config, save_config

logger = logging.getLogger("agy_word_explain.mcp")


def should_start_gui_supervisor(
    argv: Sequence[str],
    env: Mapping[str, str] | None = None,
) -> bool:
    """Return True when the MCP server should launch the GUI daemon subprocess.

    In AGY >= hub-2.40.0, Stdio MCP processes may no longer receive
    ``ANTIGRAVITY_LS_ADDRESS`` / ``ANTIGRAVITY_CSRF_TOKEN``. Starting a
    credentialless GUI daemon from MCP would acquire the single-instance mutex
    and block AGY's native plugin Sidecar from running.
    """
    if "--no-gui" in argv:
        return False
    if "--force-gui" in argv:
        return True
    source = env if env is not None else os.environ
    ls_address = (source.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf_token = (source.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    return bool(ls_address and csrf_token)


def default_daemon_status_path(config_path: Path | None = None) -> Path:
    """Return the runtime status JSON path sibling to config.json."""
    target = config_path or default_config_path()
    return target.with_name("daemon_status.json")


def is_pid_alive(pid: int) -> bool:
    """Return True when the given OS process ID is still active."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes.wintypes as wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        process_query_limited_information = 0x1000
        error_access_denied = 5
        still_active = 259

        handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return ctypes.get_last_error() == error_access_denied
        try:
            exit_code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def write_daemon_status(
    conn: AgyConnectionConfig,
    *,
    launch_source: str = "sidecar",
    status_path: Path | None = None,
    pid: int | None = None,
) -> Path:
    """Persist secret-free GUI daemon connection status for MCP diagnostics."""
    target = status_path or default_daemon_status_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": int(pid if pid is not None else os.getpid()),
        "started_at": time.time(),
        "launch_source": str(launch_source or "sidecar").strip() or "sidecar",
        "agy_connected": bool(conn.is_configured),
        "agy_status": conn.masked_status(),
        "has_ls_address": bool(conn.ls_address),
        "has_csrf_token": bool(conn.csrf_token),
    }
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(target)
    return target


def clear_daemon_status(
    status_path: Path | None = None,
    *,
    expected_pid: int | None = None,
) -> None:
    """Remove daemon_status.json on clean shutdown if owned by expected_pid."""
    target = status_path or default_daemon_status_path()
    if not target.exists():
        return
    try:
        if expected_pid is not None:
            data = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("pid") != expected_pid:
                return
        target.unlink()
    except (OSError, json.JSONDecodeError):
        return


def read_live_daemon_status(status_path: Path | None = None) -> dict[str, Any] | None:
    """Read daemon_status.json if present and referencing a still-alive process."""
    target = status_path or default_daemon_status_path()
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    pid = data.get("pid")
    if not isinstance(pid, int) or not is_pid_alive(pid):
        return None
    return data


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
            child_env = os.environ.copy()
            child_env["AGY_WORD_EXPLAIN_LAUNCH_SOURCE"] = "mcp_supervisor"
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=child_env,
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
            live_status = read_live_daemon_status(
                default_daemon_status_path(self._config_path)
            )
            if sup["daemon_running"]:
                daemon_mode = "mcp_supervisor"
                agy_status = (
                    str(live_status.get("agy_status"))
                    if (
                        live_status
                        and live_status.get("pid") == sup["daemon_pid"]
                        and live_status.get("agy_status")
                    )
                    else conn.masked_status()
                )
            elif live_status is not None:
                sup["daemon_running"] = True
                sup["daemon_pid"] = live_status["pid"]
                daemon_mode = str(live_status.get("launch_source") or "sidecar")
                agy_status = str(live_status.get("agy_status") or conn.masked_status())
            else:
                daemon_mode = "stopped"
                agy_status = (
                    conn.masked_status()
                    if conn.is_configured
                    else "MCP 进程未注入 AGY 会话凭据，等待 AGY 原生 Sidecar (agy-word-explain/word-explain-daemon) 启动"
                )

            payload = {
                **sup,
                "daemon_mode": daemon_mode,
                "agy_status": agy_status,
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
