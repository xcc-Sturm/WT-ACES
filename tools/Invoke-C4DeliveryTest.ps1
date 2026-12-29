param(
    [string]$LanIp = "10.149.172.5",
    [int]$Port = 20010,
    [int]$ApiPort = 18183,
    [string]$ApiToken = "c4-admin",
    [string]$RoomKey = "c4key"
)
$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $RepoRoot
try {
    $env:PYTHONPATH = $RepoRoot
    & python (Join-Path $RepoRoot "tools\Invoke-C4DeliveryTest.py") --lan-ip $LanIp --port $Port --api-port $ApiPort --api-token $ApiToken --room-key $RoomKey
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
