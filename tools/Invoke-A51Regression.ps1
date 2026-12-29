param(
    [int]$Rounds = 2,
    [int]$Port = 20010,
    [string]$RunPrefix = 'a51',
    [switch]$SkipDamage
)

$ErrorActionPreference = 'Stop'
$pyScript = Join-Path $PSScriptRoot 'Invoke-A51Regression.py'

$pyArgs = @($pyScript, '--rounds', $Rounds, '--port', $Port, '--run-prefix', $RunPrefix)
if ($SkipDamage) {
    $pyArgs += '--skip-damage'
}

& python @pyArgs
exit $LASTEXITCODE
