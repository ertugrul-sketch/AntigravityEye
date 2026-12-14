$ErrorActionPreference = "Stop"

$ConfigDir = Join-Path $env:USERPROFILE ".gemini\config"
$HooksFile = Join-Path $ConfigDir "hooks.json"
$CollectorPath = (Resolve-Path (Join-Path $PSScriptRoot "hook_collector.py")).Path

if (-not (Test-Path $ConfigDir)) {
    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
}

$HooksObj = @{}
if (Test-Path $HooksFile) {
    $Raw = Get-Content $HooksFile -Raw -Encoding UTF8
    if ($Raw -and $Raw.Trim().Length -gt 0) {
        $Parsed = $Raw | ConvertFrom-Json
        foreach ($prop in $Parsed.PSObject.Properties) {
            $HooksObj[$prop.Name] = $prop.Value
        }
    }
}

$PythonCmd = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } else { "python" }
$Cmd = "$PythonCmd `"$CollectorPath`""

$TelemetryHook = @{
    enabled = $true
    SessionStart = @(@{ type = "command"; command = $Cmd; timeout = 5 })
    PreInvocation = @(@{ type = "command"; command = $Cmd; timeout = 5 })
    PostInvocation = @(@{ type = "command"; command = $Cmd; timeout = 5 })
    PostToolUse = @(@{ matcher = "*"; hooks = @(@{ type = "command"; command = $Cmd; timeout = 5 }) })
    Stop = @(@{ type = "command"; command = $Cmd; timeout = 5 })
}

$HooksObj["antigravity-eye-telemetry"] = $TelemetryHook

$JsonOut = $HooksObj | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($HooksFile, $JsonOut, [System.Text.UTF8Encoding]::new($false))

Write-Host "[AntigravityEye] Telemetry hooks installed into $HooksFile" -ForegroundColor Green
