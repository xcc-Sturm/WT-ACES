param([string]$Root = 'E:\WTX')

$ErrorActionPreference = 'Stop'
$client = & (Join-Path $PSScriptRoot 'Get-ClientInfo.ps1') -Path (Join-Path $Root 'win64\aces.exe')
$app = Join-Path $Root '.wtx\app'
$stageRoot = Join-Path $app 'qa\battle-worker'
$records = if (Test-Path -LiteralPath $stageRoot -PathType Container) {
    Get-ChildItem -LiteralPath $stageRoot -Recurse -File -Filter 'worker-stage.json'
}

$manifest = Get-Content -LiteralPath (Join-Path $app 'isolated\metadata\experiment-patches.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$pin = Select-String -LiteralPath (Join-Path $app 'patch_client.py') -Pattern '^EXPECTED\s*=\s*"([a-fA-F0-9]{64})"' | Select-Object -First 1

# File presence cannot establish whether a worker runs without a renderer.
[pscustomobject]@{
    Version = $client.FileVersion
    BaselineMatches = ($client.FileVersion -eq '2.63.0.47' -and
        $client.SHA256 -eq 'DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8')
    WorkerLauncherPresent = Test-Path -LiteralPath (Join-Path $app 'launch_battle_worker.py') -PathType Leaf
    WorkerSourcePresent = Test-Path -LiteralPath (Join-Path $app 'native-hall\backups\aces-pristine-analysis.bin') -PathType Leaf
    ManifestMatchesClient = $manifest.patched_sha256 -eq $client.SHA256
    WorkerPinMatchesSource = $(if ($pin) { $manifest.source_sha256 -eq $pin.Matches[0].Groups[1].Value } else { $false })
    StageRecordCount = @($records | Where-Object { $null -ne $_ }).Count
}
