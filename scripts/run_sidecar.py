"""Antigravity Sidecar entrypoint for agy-word-explain."""

from __future__ import annotations

import ctypes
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

from PySide6.QtWidgets import QApplication  # noqa: E402

from agy_word_explain.agy_client import AgyConnectionConfig  # noqa: E402
from agy_word_explain.app import WordExplainApp  # noqa: E402
from agy_word_explain.mcp_server import (  # noqa: E402
    clear_daemon_status,
    write_daemon_status,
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
    log_file = log_dir / "sidecar.log"
    handler = RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    handler.setFormatter(formatter)

    root = logging.getLogger("agy_word_explain")
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(handler)


def acquire_single_instance_mutex() -> int | None:
    """Ensure only one daemon instance runs per Windows user session."""
    if sys.platform != "win32":
        return 1
    import ctypes.wintypes as wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.CreateMutexW(
        None, False, "Local\\AgyWordExplain_SingleInstance_Mutex"
    )
    error_already_exists = 183
    if ctypes.get_last_error() == error_already_exists:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return int(handle) if handle else 1


def _resolve_logo_path() -> Path | None:
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / "logo.svg")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "assets" / "logo.svg")
        candidates.append(exe_dir.parent / "assets" / "logo.svg")
    candidates.append(REPO_ROOT / "assets" / "logo.svg")
    for path in candidates:
        if path.exists():
            return path
    return None


def main() -> int:
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        return 0

    log_dir = resolve_log_dir()
    setup_logging(log_dir)
    logger = logging.getLogger("agy_word_explain")

    # Log only presence of AGY env var names, NEVER token values
    conn = AgyConnectionConfig.from_env()
    launch_source = (
        os.environ.get("AGY_WORD_EXPLAIN_LAUNCH_SOURCE") or "sidecar"
    ).strip() or "sidecar"
    logger.info(
        "Starting agy-word-explain sidecar (source=%s, ls_address=%s, csrf_token=%s)",
        launch_source,
        bool(conn.ls_address),
        bool(conn.csrf_token),
    )
    try:
        write_daemon_status(conn, launch_source=launch_source)
    except Exception as exc:
        logger.warning("Failed to write daemon_status.json: %s", exc)

    qt_app = QApplication(sys.argv)
    logo_path = _resolve_logo_path()
    controller = WordExplainApp(
        app=qt_app,
        log_dir=log_dir,
        logo_path=logo_path,
        enable_hooks=("--no-hooks" not in sys.argv),
    )

    try:
        return int(qt_app.exec())
    finally:
        controller.shutdown()
        clear_daemon_status(expected_pid=os.getpid())


if __name__ == "__main__":
    raise SystemExit(main())
