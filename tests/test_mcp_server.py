"""Unit and subprocess tests for the Stdio MCP server and GUI supervisor."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

from agy_word_explain.mcp_server import GuiDaemonSupervisor, McpStdioServer

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_mcp_stdio_in_process_handles_init_tools_toggle_and_masks_secret(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:59999")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "super-secret-token-value")
    cfg_path = tmp_path / "config.json"

    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05"},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "word_explain_status", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "word_explain_toggle", "arguments": {"enabled": False}},
        },
        {"jsonrpc": "2.0", "id": 6, "method": "unknown/method"},
    ]
    stdin_buf = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
    stdout_buf = io.StringIO()

    server = McpStdioServer(
        stdin=stdin_buf,
        stdout=stdout_buf,
        supervisor=None,
        config_path=cfg_path,
        log_dir=tmp_path / "logs",
    )
    server.serve_forever()

    lines = [json.loads(line) for line in stdout_buf.getvalue().splitlines() if line.strip()]
    assert [m["id"] for m in lines] == [1, 2, 3, 4, 5, 6]

    assert lines[0]["result"]["serverInfo"]["name"] == "agy-word-explain"
    assert lines[1]["result"] == {}

    tool_names = [t["name"] for t in lines[2]["result"]["tools"]]
    assert tool_names == ["word_explain_status", "word_explain_toggle"]

    status_text = lines[3]["result"]["content"][0]["text"]
    assert "super-secret-token-value" not in status_text
    status_data = json.loads(status_text)
    assert "127.0.0.1:59999" in status_data["agy_status"]
    assert status_data["enabled"] is True

    toggle_data = json.loads(lines[4]["result"]["content"][0]["text"])
    assert toggle_data["enabled"] is False
    assert json.loads(cfg_path.read_text(encoding="utf-8"))["enabled"] is False

    assert lines[5]["error"]["code"] == -32601


def test_run_mcp_server_subprocess_exits_cleanly_on_eof(tmp_path: Path):
    env = os.environ.copy()
    env["AGY_WORD_EXPLAIN_LOG_DIR"] = str(tmp_path / "logs")
    payload = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        + "\n"
    )
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "run_mcp_server.py"), "--no-gui"],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr.strip() == ""
    out_msgs = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(out_msgs) == 2
    assert out_msgs[0]["id"] == 1
    assert out_msgs[1]["id"] == 2
    assert (tmp_path / "logs" / "mcp.log").exists()


def test_gui_daemon_supervisor_launches_exe_directly_and_py_via_python(
    tmp_path: Path, monkeypatch
):
    spawned_cmds: list[list[str]] = []

    class DummyProc:
        pid = 12345

        def poll(self):
            return None

    def fake_popen(cmd, **_kwargs):
        spawned_cmds.append(list(cmd))
        return DummyProc()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    exe_path = tmp_path / "agy-word-explain-daemon.exe"
    exe_path.write_bytes(b"MZ")
    sup_exe = GuiDaemonSupervisor(run_sidecar_path=exe_path, python_exe=r"C:\Python\python.exe")
    sup_exe._spawn_once()
    assert spawned_cmds[-1] == [str(exe_path)]

    py_path = tmp_path / "run_sidecar.py"
    py_path.write_text("print('ok')\n", encoding="utf-8")
    sup_py = GuiDaemonSupervisor(run_sidecar_path=py_path, python_exe=r"C:\Python\python.exe")
    sup_py._spawn_once()
    assert spawned_cmds[-1] == [sup_py.python_exe, str(py_path)]
