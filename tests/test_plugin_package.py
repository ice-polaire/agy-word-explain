"""Tests validating AGY plugin manifest, assets, skills, and install/uninstall scripts."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOWED_PLUGIN_TOP_LEVEL_KEYS = {
    "name",
    "description",
    "logo",
    "suggestedPrompts",
    "displayName",
    "version",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def test_plugin_manifest_and_assets_are_valid():
    manifest_path = REPO_ROOT / "plugin.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    unknown_keys = set(manifest.keys()) - ALLOWED_PLUGIN_TOP_LEVEL_KEYS
    assert unknown_keys == set(), f"Unexpected top-level keys in plugin.json: {unknown_keys}"
    assert manifest["name"] == "agy-word-explain"
    assert len(manifest.get("suggestedPrompts", [])) <= 3

    logo_path = REPO_ROOT / manifest["logo"]
    assert logo_path.exists()
    assert (REPO_ROOT / "skills" / "word-explain-config" / "SKILL.md").exists()


def test_install_and_uninstall_scripts_in_temp_dir(tmp_path: Path):
    target_dir = tmp_path / "plugins" / "agy-word-explain"
    install_ps1 = REPO_ROOT / "scripts" / "install.ps1"
    uninstall_ps1 = REPO_ROOT / "scripts" / "uninstall.ps1"
    dummy_pythonw = r"C:\DummyConda\envs\agy-word-explain\pythonw.exe"

    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(install_ps1),
            "-TargetDir",
            str(target_dir),
            "-PythonwPath",
            dummy_pythonw,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"install.ps1 failed:\n{res.stdout}\n{res.stderr}"

    assert (target_dir / "plugin.json").exists()
    assert (target_dir / "assets" / "logo.svg").exists()
    assert (target_dir / "skills" / "word-explain-config" / "SKILL.md").exists()

    mcp_json = target_dir / "mcp_config.json"
    assert mcp_json.exists()
    mcp_parsed = json.loads(mcp_json.read_text(encoding="utf-8"))
    server_cfg = mcp_parsed["mcpServers"]["word-explain"]
    assert server_cfg["command"] == r"C:\DummyConda\envs\agy-word-explain\python.exe"
    assert server_cfg["args"] == [str(REPO_ROOT / "scripts" / "run_mcp_server.py")]

    sidecar_json = target_dir / "sidecars" / "word-explain-daemon" / "sidecar.json"
    assert sidecar_json.exists()

    parsed = json.loads(sidecar_json.read_text(encoding="utf-8"))
    assert parsed["command"] == dummy_pythonw
    assert parsed["args"] == [str(REPO_ROOT / "scripts" / "run_sidecar.py")]
    assert parsed["restart_policy"] == "always"
    assert "display_name" in parsed

    res_un = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(uninstall_ps1),
            "-TargetDir",
            str(target_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_un.returncode == 0, f"uninstall.ps1 failed:\n{res_un.stdout}\n{res_un.stderr}"
    assert not target_dir.exists()


def test_install_script_standalone_binary_mode(tmp_path: Path):
    bin_dir = tmp_path / "release_bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "agy-word-explain-mcp.exe").write_bytes(b"MZ-mcp")
    (bin_dir / "agy-word-explain-daemon.exe").write_bytes(b"MZ-daemon")

    target_dir = tmp_path / "plugins" / "agy-word-explain"
    install_ps1 = REPO_ROOT / "scripts" / "install.ps1"

    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(install_ps1),
            "-TargetDir",
            str(target_dir),
            "-BinaryDir",
            str(bin_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"binary install failed:\n{res.stdout}\n{res.stderr}"

    installed_mcp = target_dir / "bin" / "agy-word-explain-mcp.exe"
    installed_daemon = target_dir / "bin" / "agy-word-explain-daemon.exe"
    assert installed_mcp.exists()
    assert installed_daemon.exists()

    mcp_parsed = json.loads((target_dir / "mcp_config.json").read_text(encoding="utf-8"))
    server_cfg = mcp_parsed["mcpServers"]["word-explain"]
    assert server_cfg["command"] == str(installed_mcp)
    assert server_cfg["args"] == []

    sidecar_parsed = json.loads(
        (target_dir / "sidecars" / "word-explain-daemon" / "sidecar.json").read_text(
            encoding="utf-8"
        )
    )
    assert sidecar_parsed["command"] == str(installed_daemon)
    assert sidecar_parsed["args"] == []


def test_install_script_copy_source_and_scripts_syntax(tmp_path: Path):
    spec_path = REPO_ROOT / "scripts" / "agy_word_explain.spec"
    compile(spec_path.read_text(encoding="utf-8"), str(spec_path), "exec")

    ps_parse_cmd = (
        "$ErrorActionPreference='Stop'; "
        "foreach ($p in @('scripts\\install.ps1','scripts\\uninstall.ps1','scripts\\build_release.ps1')) { "
        "$tokens=$null; $errors=$null; "
        "[void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $p), [ref]$tokens, [ref]$errors); "
        "if ($errors.Count -gt 0) { throw \"Parse error in $p\" } }"
    )
    res_syntax = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_parse_cmd],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_syntax.returncode == 0, f"{res_syntax.stdout}\n{res_syntax.stderr}"

    target_dir = tmp_path / "plugins_copy" / "agy-word-explain"
    dummy_python = r"C:\DummyVenv\Scripts\python.exe"
    res_copy = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(REPO_ROOT / "scripts" / "install.ps1"),
            "-TargetDir",
            str(target_dir),
            "-PythonPath",
            dummy_python,
            "-CopySource",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_copy.returncode == 0, f"copy source install failed:\n{res_copy.stdout}\n{res_copy.stderr}"
    assert (target_dir / "src" / "agy_word_explain" / "math_render.py").exists()
    assert (target_dir / "scripts" / "run_mcp_server.py").exists()
    assert (target_dir / "scripts" / "run_sidecar.py").exists()
