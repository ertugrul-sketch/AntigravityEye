$ErrorActionPreference = "Stop"

$ConfigDir = Join-Path $env:USERPROFILE ".gemini\config"
if (-not (Test-Path $ConfigDir)) {
    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
}
$OptOutFile = Join-Path $ConfigDir ".antigravity_eye_hooks_disabled"
[System.IO.File]::WriteAllText($OptOutFile, "1", [System.Text.UTF8Encoding]::new($false))

$HooksFile = Join-Path $ConfigDir "hooks.json"
if (-not (Test-Path $HooksFile)) {
    Write-Host "[AntigravityEye] hooks.json not found. Opt-out recorded." -ForegroundColor Yellow
    exit 0
}

$Raw = Get-Content $HooksFile -Raw -Encoding UTF8
if (-not $Raw -or $Raw.Trim().Length -eq 0) {
    exit 0
}

$Parsed = $Raw | ConvertFrom-Json
$HooksObj = @{}
foreach ($prop in $Parsed.PSObject.Properties) {
    if ($prop.Name -ne "antigravity-eye-telemetry") {
        $HooksObj[$prop.Name] = $prop.Value
    }
}

$JsonOut = $HooksObj | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($HooksFile, $JsonOut, [System.Text.UTF8Encoding]::new($false))

Write-Host "[AntigravityEye] Telemetry hooks removed from $HooksFile" -ForegroundColor Green
