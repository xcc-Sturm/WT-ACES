param(
    [string]$LanIp = '10.149.172.5',
    [int]$Port = 20010
)

$ErrorActionPreference = 'Stop'
$pyScript = Join-Path $PSScriptRoot 'Invoke-B1TickBenchmark.py'

& python $pyScript --lan-ip $LanIp --port $Port
exit $LASTEXITCODE
