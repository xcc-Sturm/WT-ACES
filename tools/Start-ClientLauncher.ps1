$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $RepoRoot
try {
    $env:PYTHONPATH = $RepoRoot
    & python -m control.client_join --gui @args
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
