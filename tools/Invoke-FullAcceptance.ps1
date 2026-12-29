param(
    [string]$LanIp = "10.149.172.5",
    [int]$GamePort = 20010,
    [int]$ApiPort = 18183
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Invoke-Step([string]$Label, [scriptblock]$Action) {
    Write-Output "=== [$Label] ==="
    & $Action
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Step failed ($Label) with exit code $LASTEXITCODE"
        exit $LASTEXITCODE
    }
}

Invoke-Step "1/5 LAN Readiness" {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "tools\Test-LanReadiness.ps1") -GamePort $GamePort -ApiPort $ApiPort -Summary
}
Invoke-Step "2/5 C4 Delivery & Relocated E2E" {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "tools\Invoke-C4DeliveryTest.ps1") -LanIp $LanIp -Port $GamePort -ApiPort $ApiPort
}
Invoke-Step "3/5 A5.1/A3 Regression" {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "tools\Invoke-A51Regression.ps1") -Rounds 1
}
Invoke-Step "4/5 Client Baseline Check" {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "tools\Get-ClientInfo.ps1") -Path "D:\Program Files (x86)\WarThunder\win64\aces.exe"
}
Invoke-Step "5/5 Port & Process Cleanup Check" {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $RepoRoot "tools\Test-Cleanup.ps1") -Port $GamePort
}

Write-Output "=== ALL ACCEPTANCE CHECKS PASSED ==="
exit 0
