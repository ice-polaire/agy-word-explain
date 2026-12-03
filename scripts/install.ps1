<#
.SYNOPSIS
    Install agy-word-explain plugin, rendered mcp_config.json, and sidecar.json into Antigravity plugins directory.
    Supports both standalone zero-Python binary bundles (-BinaryDir / bin\) and Python source environments (venv / Conda).
#>
[CmdletBinding()]
param(
    [string]$CondaEnv = "agy-word-explain",
    [string]$TargetDir = "",
    [string]$PythonPath = "",
    [string]$PythonwPath = "",
    [string]$BinaryDir = "",
    [switch]$CopySource
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($TargetDir)) {
    $TargetDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\agy-word-explain"
}

function Resolve-VenvDir {
    param([string]$RootDir)

    foreach ($name in @(".venv", "venv")) {
        $cand = Join-Path $RootDir $name
        if (Test-Path (Join-Path $cand "Scripts\python.exe")) {
            return $cand
        }
    }
    return ""
}

function Resolve-CondaEnvDir {
    param([string]$EnvName)

    $condaCmd = Get-Command conda -ErrorAction SilentlyContinue
    if ($condaCmd) {
        try {
            $envLines = & $condaCmd.Source info --envs 2>$null
            foreach ($line in $envLines) {
                if ($line -match "^\s*$([regex]::Escape($EnvName))\s+\*?\s*(.+?)\s*$") {
                    $envDir = $Matches[1].Trim()
                    if (Test-Path $envDir) { return $envDir }
                }
            }
        } catch {}
    }

    $candidates = @(
        (Join-Path $env:USERPROFILE "anaconda3\envs\$EnvName"),
        (Join-Path $env:USERPROFILE "miniconda3\envs\$EnvName"),
        (Join-Path $env:USERPROFILE "miniforge3\envs\$EnvName"),
        (Join-Path $env:LOCALAPPDATA "anaconda3\envs\$EnvName"),
        (Join-Path $env:LOCALAPPDATA "miniconda3\envs\$EnvName"),
        (Join-Path $env:LOCALAPPDATA "miniforge3\envs\$EnvName")
    )
    foreach ($cand in $candidates) {
        if (Test-Path $cand) {
            return $cand
        }
    }

    return ""
}

$ExplicitPython = (-not [string]::IsNullOrWhiteSpace($PythonPath)) -or (-not [string]::IsNullOrWhiteSpace($PythonwPath))
$DefaultBinDir = Join-Path $RepoRoot "bin"
$UseBinaryMode = $false
$ResolvedBinaryDir = ""

if (-not [string]::IsNullOrWhiteSpace($BinaryDir)) {
    $UseBinaryMode = $true
    $ResolvedBinaryDir = (Resolve-Path $BinaryDir).Path
} elseif ((-not $ExplicitPython) -and (Test-Path (Join-Path $DefaultBinDir "agy-word-explain-mcp.exe"))) {
    $UseBinaryMode = $true
    $ResolvedBinaryDir = $DefaultBinDir
}

# Create plugin directories
$TargetAssets = Join-Path $TargetDir "assets"
$TargetSkills = Join-Path $TargetDir "skills"
$TargetSidecarDir = Join-Path $TargetDir "sidecars\word-explain-daemon"

New-Item -ItemType Directory -Force -Path $TargetDir, $TargetAssets, $TargetSkills, $TargetSidecarDir | Out-Null

# Copy manifest, logo, and skills
Copy-Item -Path (Join-Path $RepoRoot "plugin.json") -Destination (Join-Path $TargetDir "plugin.json") -Force
Copy-Item -Path (Join-Path $RepoRoot "assets\*") -Destination $TargetAssets -Recurse -Force
Copy-Item -Path (Join-Path $RepoRoot "skills\*") -Destination $TargetSkills -Recurse -Force

$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$McpTemplatePath = Join-Path $RepoRoot "mcp_config.template.json"
$McpObj = Get-Content -Path $McpTemplatePath -Raw -Encoding UTF8 | ConvertFrom-Json
$TemplatePath = Join-Path $RepoRoot "sidecars\word-explain-daemon\sidecar.template.json"
$TemplateObj = Get-Content -Path $TemplatePath -Raw -Encoding UTF8 | ConvertFrom-Json

if ($UseBinaryMode) {
    $SrcMcpExe = Join-Path $ResolvedBinaryDir "agy-word-explain-mcp.exe"
    $SrcDaemonExe = Join-Path $ResolvedBinaryDir "agy-word-explain-daemon.exe"
    if (-not (Test-Path $SrcMcpExe)) {
        throw "未找到 MCP 可执行文件: $SrcMcpExe"
    }
    if (-not (Test-Path $SrcDaemonExe)) {
        throw "未找到后台守护可执行文件: $SrcDaemonExe"
    }

    $TargetBinDir = Join-Path $TargetDir "bin"
    if (Test-Path $TargetBinDir) {
        Remove-Item -Recurse -Force $TargetBinDir
    }
    New-Item -ItemType Directory -Force -Path $TargetBinDir | Out-Null
    Copy-Item -Path (Join-Path $ResolvedBinaryDir "*") -Destination $TargetBinDir -Recurse -Force

    $TargetMcpExe = Join-Path $TargetBinDir "agy-word-explain-mcp.exe"
    $TargetDaemonExe = Join-Path $TargetBinDir "agy-word-explain-daemon.exe"

    $McpObj.mcpServers.'word-explain'.command = $TargetMcpExe
    $McpObj.mcpServers.'word-explain'.args = @()
    $TemplateObj.command = $TargetDaemonExe
    $TemplateObj.args = @()
} else {
    if (-not [string]::IsNullOrWhiteSpace($PythonPath)) {
        $ResolvedPython = $PythonPath
        $ResolvedPythonw = if (-not [string]::IsNullOrWhiteSpace($PythonwPath)) {
            $PythonwPath
        } else {
            Join-Path (Split-Path $PythonPath -Parent) "pythonw.exe"
        }
    } elseif (-not [string]::IsNullOrWhiteSpace($PythonwPath)) {
        $ResolvedPythonw = $PythonwPath
        $ResolvedPython = Join-Path (Split-Path $PythonwPath -Parent) "python.exe"
    } else {
        $VenvDir = Resolve-VenvDir -RootDir $RepoRoot
        if (-not [string]::IsNullOrWhiteSpace($VenvDir)) {
            $ResolvedPython = Join-Path $VenvDir "Scripts\python.exe"
            $ResolvedPythonw = Join-Path $VenvDir "Scripts\pythonw.exe"
            if (-not (Test-Path $ResolvedPythonw)) {
                $ResolvedPythonw = $ResolvedPython
            }
        } else {
            $EnvDir = Resolve-CondaEnvDir -EnvName $CondaEnv
            if ([string]::IsNullOrWhiteSpace($EnvDir)) {
                throw "未找到可用 Python 环境（.venv / venv 或 Conda 环境 '$CondaEnv'）。请先创建 venv (`python -m venv .venv` 并安装 requirements.txt) 或 Conda 环境，或通过 -PythonPath / -BinaryDir 指定路径。"
            }
            $ResolvedPython = Join-Path $EnvDir "python.exe"
            $ResolvedPythonw = Join-Path $EnvDir "pythonw.exe"
            if (-not (Test-Path $ResolvedPython)) {
                throw "在 '$EnvDir' 中未找到 python.exe。"
            }
            if (-not (Test-Path $ResolvedPythonw)) {
                $ResolvedPythonw = $ResolvedPython
            }
        }
    }

    $RunSidecarScript = Join-Path $RepoRoot "scripts\run_sidecar.py"
    $RunMcpScript = Join-Path $RepoRoot "scripts\run_mcp_server.py"

    if ($CopySource) {
        $TargetScriptsDir = Join-Path $TargetDir "scripts"
        $TargetSrcDir = Join-Path $TargetDir "src"
        New-Item -ItemType Directory -Force -Path $TargetScriptsDir | Out-Null
        Copy-Item -Path $RunSidecarScript -Destination (Join-Path $TargetScriptsDir "run_sidecar.py") -Force
        Copy-Item -Path $RunMcpScript -Destination (Join-Path $TargetScriptsDir "run_mcp_server.py") -Force
        if (Test-Path $TargetSrcDir) { Remove-Item -Recurse -Force $TargetSrcDir }
        Copy-Item -Path (Join-Path $RepoRoot "src") -Destination $TargetSrcDir -Recurse -Force
        $RunSidecarScript = Join-Path $TargetScriptsDir "run_sidecar.py"
        $RunMcpScript = Join-Path $TargetScriptsDir "run_mcp_server.py"
    }

    $McpObj.mcpServers.'word-explain'.command = $ResolvedPython
    $McpObj.mcpServers.'word-explain'.args = @($RunMcpScript)
    $TemplateObj.command = $ResolvedPythonw
    $TemplateObj.args = @($RunSidecarScript)
}

$McpJsonPath = Join-Path $TargetDir "mcp_config.json"
[System.IO.File]::WriteAllText($McpJsonPath, ($McpObj | ConvertTo-Json -Depth 6), $Utf8NoBom)

$SidecarJsonPath = Join-Path $TargetSidecarDir "sidecar.json"
[System.IO.File]::WriteAllText($SidecarJsonPath, ($TemplateObj | ConvertTo-Json -Depth 5), $Utf8NoBom)

Write-Host "==========================================================" -ForegroundColor Green
Write-Host "agy-word-explain 插件已部署到: $TargetDir" -ForegroundColor Green
if ($UseBinaryMode) {
    Write-Host "运行模式: 独立免 Python 可执行包 ($TargetBinDir)"
} else {
    Write-Host "运行模式: Python 源码环境 ($ResolvedPython)"
    Write-Host "MCP 入口脚本: $RunMcpScript"
    Write-Host "GUI 守护脚本: $RunSidecarScript"
}
Write-Host ""
Write-Host "下一步：启动或重启 Google Antigravity 桌面端并启用 agy-word-explain 插件即可自动运行。" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Green
