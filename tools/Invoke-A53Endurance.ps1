param(
    [string]$LanIp = '10.149.172.5',
    [int]$Port = 20010
)

$ErrorActionPreference = 'Stop'
$pyScript = Join-Path $PSScriptRoot 'Invoke-A53Endurance.py'

& python $pyScript --lan-ip $LanIp --port $Port
exit $LASTEXITCODE
