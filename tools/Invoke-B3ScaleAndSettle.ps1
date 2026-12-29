param(
    [string]$LanIp = '10.149.172.5',
    [int]$Port = 20010,
    [string]$Only = ''
)

$ErrorActionPreference = 'Stop'
$pyScript = Join-Path $PSScriptRoot 'Invoke-B3ScaleAndSettle.py'

if ($Only) {
    & python $pyScript --lan-ip $LanIp --port $Port --only $Only
} else {
    & python $pyScript --lan-ip $LanIp --port $Port
}
exit $LASTEXITCODE
