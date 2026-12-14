param(
    [int]$Port = 8765,
    [switch]$Demo,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $IsAdmin) {
    $Fwd = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Port", "$Port")
    if ($Demo) { $Fwd += "-Demo" }
    if ($NoBrowser) { $Fwd += "-NoBrowser" }
    Write-Host "[AntigravityEye] Requesting Administrator privileges..." -ForegroundColor Yellow
    Start-Process powershell.exe -Verb RunAs -ArgumentList $Fwd
    exit 0
}

Set-Location $PSScriptRoot

$ArgsList = @("backend\server.py", "--port", "$Port")
if ($Demo) { $ArgsList += "--demo" }
if ($NoBrowser) { $ArgsList += "--no-browser" }

Write-Host "[AntigravityEye] Starting (Administrator) on http://127.0.0.1:$Port ..." -ForegroundColor Cyan

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 @ArgsList
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python @ArgsList
} else {
    Write-Error "Python 3.9+ not found in PATH."
}
