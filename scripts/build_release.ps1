<#
.SYNOPSIS
    Build a standalone zero-Python Windows release zip for agy-word-explain using PyInstaller.
#>
[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [string]$OutputZip = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($OutputZip)) {
    $OutputZip = Join-Path $RepoRoot "dist\agy-word-explain-windows-x64.zip"
}

$SpecPath = Join-Path $RepoRoot "scripts\agy_word_explain.spec"
$WorkPath = Join-Path $RepoRoot "build\pyinstaller"
$DistDir = Join-Path $RepoRoot "dist"
$StageRoot = Join-Path $RepoRoot "build\release-stage\agy-word-explain"

& $PythonExe -m PyInstaller --noconfirm --clean --distpath $DistDir --workpath $WorkPath $SpecPath
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 构建失败，退出码: $LASTEXITCODE"
}

$BuiltBinDir = Join-Path $DistDir "agy-word-explain-bin"
if (-not (Test-Path (Join-Path $BuiltBinDir "agy-word-explain-mcp.exe"))) {
    throw "未生成预期的可执行文件: $BuiltBinDir"
}

if (Test-Path $StageRoot) {
    Remove-Item -Recurse -Force $StageRoot
}
New-Item -ItemType Directory -Force -Path `
    $StageRoot, `
    (Join-Path $StageRoot "assets"), `
    (Join-Path $StageRoot "skills"), `
    (Join-Path $StageRoot "sidecars\word-explain-daemon"), `
    (Join-Path $StageRoot "scripts"), `
    (Join-Path $StageRoot "bin") | Out-Null

Copy-Item -Path (Join-Path $RepoRoot "plugin.json") -Destination (Join-Path $StageRoot "plugin.json") -Force
Copy-Item -Path (Join-Path $RepoRoot "mcp_config.template.json") -Destination (Join-Path $StageRoot "mcp_config.template.json") -Force
Copy-Item -Path (Join-Path $RepoRoot "sidecars\word-explain-daemon\sidecar.template.json") -Destination (Join-Path $StageRoot "sidecars\word-explain-daemon\sidecar.template.json") -Force
Copy-Item -Path (Join-Path $RepoRoot "assets\*") -Destination (Join-Path $StageRoot "assets") -Recurse -Force
Copy-Item -Path (Join-Path $RepoRoot "skills\*") -Destination (Join-Path $StageRoot "skills") -Recurse -Force
Copy-Item -Path (Join-Path $RepoRoot "scripts\install.ps1") -Destination (Join-Path $StageRoot "scripts\install.ps1") -Force
Copy-Item -Path (Join-Path $RepoRoot "scripts\uninstall.ps1") -Destination (Join-Path $StageRoot "scripts\uninstall.ps1") -Force
Copy-Item -Path (Join-Path $RepoRoot "README.md") -Destination (Join-Path $StageRoot "README.md") -Force
Copy-Item -Path (Join-Path $RepoRoot "LICENSE") -Destination (Join-Path $StageRoot "LICENSE") -Force
Copy-Item -Path (Join-Path $BuiltBinDir "*") -Destination (Join-Path $StageRoot "bin") -Recurse -Force

$InstallBat = "@echo off`r`nsetlocal`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0scripts\install.ps1`"`r`npause`r`n"
$UninstallBat = "@echo off`r`nsetlocal`r`npowershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0scripts\uninstall.ps1`"`r`npause`r`n"
[System.IO.File]::WriteAllText((Join-Path $StageRoot "install.bat"), $InstallBat, [System.Text.Encoding]::ASCII)
[System.IO.File]::WriteAllText((Join-Path $StageRoot "uninstall.bat"), $UninstallBat, [System.Text.Encoding]::ASCII)

$OutParent = Split-Path $OutputZip -Parent
if (-not [string]::IsNullOrWhiteSpace($OutParent)) {
    New-Item -ItemType Directory -Force -Path $OutParent | Out-Null
}
if (Test-Path $OutputZip) {
    Remove-Item -Force $OutputZip
}

Compress-Archive -Path $StageRoot -DestinationPath $OutputZip -Force
Write-Host "已生成免 Python 独立发布包: $OutputZip" -ForegroundColor Green
