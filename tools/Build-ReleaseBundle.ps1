param(
    [string]$OutDir = "",
    [string]$Version = "v1.0",
    [string]$VerifyDir = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ScriptPath = Join-Path $PSScriptRoot "Build-ReleaseBundle.py"

$pyArgs = @($ScriptPath, "--repo-root", $RepoRoot, "--version", $Version)
if ($OutDir) {
    $pyArgs += @("--out-dir", $OutDir)
}
if ($VerifyDir) {
    $pyArgs = @($ScriptPath, "--verify-dir", $VerifyDir)
}

& python @pyArgs
exit $LASTEXITCODE
