"""Stdio MCP entrypoint launched automatically by Antigravity Desktop."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if not getattr(sys, "frozen", False):
    SRC_DIR = REPO_ROOT / "src"
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))

from agy_word_explain.mcp_server import (  # noqa: E402
    GuiDaemonSupervisor,
    McpStdioServer,
    should_start_gui_supervisor,
)


def resolve_log_dir() -> Path:
    override = (os.environ.get("AGY_WORD_EXPLAIN_LOG_DIR") or "").strip()
    if override:
        return Path(override)
    app_data = (os.environ.get("ANTIGRAVITY_APP_DATA_DIR") or "").strip()
    base = Path(app_data) if app_data else Path.home() / ".gemini" / "antigravity"
    return base / "agy-word-explain" / "logs"


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "mcp.log"
    handler = RotatingFileHandler(
        log_file, maxBytes=1024 * 1024, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    root = logging.getLogger("agy_word_explain")
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)


def main() -> int:
    # Ensure strict UTF-8 newline-delimited JSON-RPC over stdio on Windows
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    log_dir = resolve_log_dir()
    setup_logging(log_dir)
    logger = logging.getLogger("agy_word_explain.mcp")

    ls_present = bool((os.environ.get("ANTIGRAVITY_LS_ADDRESS") or "").strip())
    csrf_present = bool((os.environ.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip())
    logger.info(
        "Starting word-explain MCP server (ls_address=%s, csrf_token=%s)",
        ls_present,
        csrf_present,
    )

    supervisor: GuiDaemonSupervisor | None = None
    if should_start_gui_supervisor(sys.argv[1:], os.environ):
        daemon_target = (
            Path(sys.executable).resolve().parent / "agy-word-explain-daemon.exe"
            if getattr(sys, "frozen", False)
            else REPO_ROOT / "scripts" / "run_sidecar.py"
        )
        supervisor = GuiDaemonSupervisor(
            run_sidecar_path=daemon_target,
            python_exe=sys.executable,
        )
        supervisor.start()
    elif "--no-gui" not in sys.argv:
        logger.info(
            "MCP env lacks ANTIGRAVITY_LS_ADDRESS/ANTIGRAVITY_CSRF_TOKEN; deferring GUI daemon lifecycle to AGY native Sidecar (agy-word-explain/word-explain-daemon)."
        )

    server = McpStdioServer(
        stdin=sys.stdin,
        stdout=sys.stdout,
        supervisor=supervisor,
        log_dir=log_dir,
    )
    try:
        server.serve_forever()
    finally:
        if supervisor is not None:
            supervisor.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
