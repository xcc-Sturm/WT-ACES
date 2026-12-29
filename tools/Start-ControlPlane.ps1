$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$env:PYTHONPATH = $RepoRoot
Push-Location $RepoRoot
try {
    & python -m control.cli serve @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
