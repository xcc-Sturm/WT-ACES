param(
    [string]$HttpsHost = '0.0.0.0',
    [int]$HttpsPort = 443,
    [string]$PubCfgHost = '0.0.0.0',
    [int]$PubCfgPort = 43173,
    [string]$MgateHost = '0.0.0.0',
    [int]$MgatePort = 7853,
    [string]$LanIp = '',
    [string]$RuntimeDir = '',
    [string]$DbPath = '',
    [string]$BattleBindIp = '',
    [string]$BattleAdvertiseIp = '',
    [int]$BattlePort = 20010,
    [string]$AdminToken = '',
    [string]$AcesPath = '',
    [switch]$NoBattleBridge,
    [switch]$NoAutoRegister,
    [string]$StopFile = ''
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $RuntimeDir) {
    $RuntimeDir = Join-Path $repoRoot 'runtime\lobby'
}
$scriptPath = Join-Path $repoRoot 'lobby\lobby_server.py'

$pyArgs = @(
    '-u', $scriptPath,
    '--https-host', $HttpsHost,
    '--https-port', "$HttpsPort",
    '--pubcfg-host', $PubCfgHost,
    '--pubcfg-port', "$PubCfgPort",
    '--mgate-host', $MgateHost,
    '--mgate-port', "$MgatePort",
    '--battle-port', "$BattlePort",
    '--runtime-dir', $RuntimeDir
)
if ($DbPath) {
    $pyArgs += @('--db', $DbPath)
}
if ($BattleBindIp) {
    $pyArgs += @('--battle-bind-ip', $BattleBindIp)
}
if ($BattleAdvertiseIp) {
    $pyArgs += @('--battle-advertise-ip', $BattleAdvertiseIp)
}
if ($AdminToken) {
    $pyArgs += @('--admin-token', $AdminToken)
}
if ($AcesPath) {
    $pyArgs += @('--aces', $AcesPath)
}
if ($NoBattleBridge) {
    $pyArgs += '--no-battle-bridge'
}
if ($NoAutoRegister) {
    $pyArgs += '--no-auto-register'
}
if ($LanIp) {
    $pyArgs += @('--lan-ip', $LanIp)
}
if ($StopFile) {
    $pyArgs += @('--stop-file', $StopFile)
}

Write-Host "Starting lobby_server.py (https=$HttpsPort, pubcfg=$PubCfgPort, mgate=$MgatePort, battle_port=$BattlePort)..."
& python @pyArgs
exit $LASTEXITCODE
