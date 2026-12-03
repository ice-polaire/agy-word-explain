# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec building shared-runtime Windows executables for agy-word-explain."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent
SRC_DIR = REPO_ROOT / "src"

HIDDEN_IMPORTS = sorted(
    {
        "win32api",
        "win32clipboard",
        "win32con",
        "comtypes",
        "comtypes.client",
        "pygments.styles.default",
        "pygments.styles.monokai",
        *collect_submodules("markdown.extensions"),
        *collect_submodules("pygments.lexers"),
    }
)

EXCLUDES = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtWebSockets",
    "tkinter",
    "pytest",
]

mcp_analysis = Analysis(
    [str(REPO_ROOT / "scripts" / "run_mcp_server.py")],
    pathex=[str(SRC_DIR)],
    binaries=[],
    datas=[],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

daemon_analysis = Analysis(
    [str(REPO_ROOT / "scripts" / "run_sidecar.py")],
    pathex=[str(SRC_DIR)],
    binaries=[],
    datas=[(str(REPO_ROOT / "assets" / "logo.svg"), "assets")],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

MERGE(
    (mcp_analysis, "agy-word-explain-mcp", "agy-word-explain-mcp"),
    (daemon_analysis, "agy-word-explain-daemon", "agy-word-explain-daemon"),
)

mcp_pyz = PYZ(mcp_analysis.pure)
mcp_exe = EXE(
    mcp_pyz,
    mcp_analysis.scripts,
    [],
    exclude_binaries=True,
    name="agy-word-explain-mcp",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

daemon_pyz = PYZ(daemon_analysis.pure)
daemon_exe = EXE(
    daemon_pyz,
    daemon_analysis.scripts,
    [],
    exclude_binaries=True,
    name="agy-word-explain-daemon",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    mcp_exe,
    mcp_analysis.binaries,
    mcp_analysis.datas,
    daemon_exe,
    daemon_analysis.binaries,
    daemon_analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="agy-word-explain-bin",
)
