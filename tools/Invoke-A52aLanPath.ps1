param(
    [string]$LanIp = '10.149.172.5',
    [int]$Port = 20010,
    [switch]$SkipWindowed
)

$ErrorActionPreference = 'Stop'
$pyScript = Join-Path $PSScriptRoot 'Invoke-A52aLanPath.py'

$pyArgs = @($pyScript, '--lan-ip', $LanIp, '--port', $Port)
if ($SkipWindowed) {
    $pyArgs += '--skip-windowed'
}

& python @pyArgs
exit $LASTEXITCODE
