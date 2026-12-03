<#
.SYNOPSIS
    Uninstall agy-word-explain plugin directory from Antigravity plugins folder.
#>
[CmdletBinding()]
param(
    [string]$TargetDir = ""
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($TargetDir)) {
    $TargetDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\agy-word-explain"
}

if (Test-Path $TargetDir) {
    Remove-Item -Path $TargetDir -Recurse -Force
    Write-Host "已移除插件目录: $TargetDir" -ForegroundColor Yellow
} else {
    Write-Host "未找到目标插件目录，无需卸载: $TargetDir"
}
