param(
    [string]$ServerIp = '127.0.0.1',
    [int]$PubCfgPort = 43173,
    [string]$AcesPath = '',
    [string]$VanillaDir = '',
    [string]$Resolution = '1280x720',
    [ValidateSet('ultralow','low','medium','high')]
    [string]$Quality = 'medium',
    [switch]$NoSound,
    [switch]$AutoLogin,
    [switch]$SkipHashCheck,
    [int]$TimeoutSec = 0,
    [string]$RuntimeDir = ''
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$expectedSha256 = 'DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8'

# Auto-detect official unmodified 2.63.0.47 aces.exe when -AcesPath is omitted
if (-not $AcesPath) {
    $parentDir = Split-Path -Parent $repoRoot
    $candidates = @(
        (Join-Path $parentDir 'win64\aces.exe'),
        (Join-Path $repoRoot 'win64\aces.exe'),
        (Join-Path $repoRoot 'WarThunder-2.63.0.47\win64\aces.exe'),
        (Join-Path $parentDir 'WarThunder-2.63.0.47\win64\aces.exe'),
        'D:\Program Files (x86)\WarThunder\win64\aces.exe',
        'C:\Program Files (x86)\Steam\steamapps\common\War Thunder\win64\aces.exe',
        'D:\SteamLibrary\steamapps\common\War Thunder\win64\aces.exe'
    )
    foreach ($cand in $candidates) {
        if (Test-Path -LiteralPath $cand -PathType Leaf) {
            $AcesPath = $cand
            Write-Host "Auto-detected aces.exe: $AcesPath"
            break
        }
    }
}
if (-not $AcesPath -or -not (Test-Path -LiteralPath $AcesPath -PathType Leaf)) {
    Write-Host "错误：未找到 War Thunder 2.63.0.47 的 win64\aces.exe。请使用 -AcesPath 指定正确路径。" -ForegroundColor Red
    exit 2
}
if (-not $SkipHashCheck) {
    $actualSha = (Get-FileHash -LiteralPath $AcesPath -Algorithm SHA256).Hash.ToUpper()
    if ($actualSha -ne $expectedSha256) {
        Write-Host "错误：aces.exe 版本指纹不匹配！" -ForegroundColor Red
        Write-Host "  路径: $AcesPath"
        Write-Host "  期望 SHA-256 (2.63.0.47): $expectedSha256"
        Write-Host "  实际 SHA-256:             $actualSha"
        Write-Host "请确认游戏为官方未修改版 2.63.0.47（不要用官方 launcher.exe 更新），或调试时加 -SkipHashCheck。"
        exit 3
    }
}

if (-not $RuntimeDir) {
    $ts = Get-Date -Format 'yyyyMMdd-HHmmss'
    $RuntimeDir = Join-Path $repoRoot "runtime\lobby-sessions\client-$ts"
}
New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null

# Derive game root (parent of win64) for read-only ca-bundle.crt copy
$win64Dir = Split-Path -Parent $AcesPath
$gameRoot = Split-Path -Parent $win64Dir
$origCa = Join-Path $gameRoot 'ca-bundle.crt'
$localCa = Join-Path $repoRoot 'lobby\data\certs\ca.pem'
$mergedCa = Join-Path $RuntimeDir 'ca-bundle.crt'

[byte[]]$baseBytes = if (Test-Path -LiteralPath $origCa) { [IO.File]::ReadAllBytes($origCa) } else { [byte[]]@() }
[byte[]]$caBytes = [IO.File]::ReadAllBytes($localCa)
[byte[]]$merged = New-Object byte[] ($baseBytes.Length + 1 + $caBytes.Length)
if ($baseBytes.Length -gt 0) {
    [Array]::Copy($baseBytes, 0, $merged, 0, $baseBytes.Length)
}
$merged[$baseBytes.Length] = 10
[Array]::Copy($caBytes, 0, $merged, $baseBytes.Length + 1, $caBytes.Length)
[IO.File]::WriteAllBytes($mergedCa, $merged)

# Seed clean global.blk on fresh runtime so players skip first-run UI-scale & tutorial spotlight popups
$defaultGlobal = Join-Path $repoRoot 'lobby\data\default_global.blk'
$lastGlobal = Join-Path $RuntimeDir 'user\Saves\last\production\global.blk'
if ((Test-Path -LiteralPath $defaultGlobal) -and -not (Test-Path -LiteralPath $lastGlobal)) {
    foreach ($sub in @('user\Saves\last\production', 'user\Saves\150226579\production')) {
        $dstDir = Join-Path $RuntimeDir $sub
        New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
        Copy-Item -LiteralPath $defaultGlobal -Destination (Join-Path $dstDir 'global.blk') -Force
    }
}

# Seed default_machine.blk on fresh runtimes and idempotently enable tank MG ammo HUD option
$defaultMachine = Join-Path $repoRoot 'lobby\data\default_machine.blk'
$lastMachine = Join-Path $RuntimeDir 'user\Saves\last\production\machine.blk'
if ((Test-Path -LiteralPath $defaultMachine) -and -not (Test-Path -LiteralPath $lastMachine)) {
    foreach ($sub in @('user\Saves\last\production', 'user\Saves\150226579\production')) {
        $dstDir = Join-Path $RuntimeDir $sub
        New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
        $dstMachine = Join-Path $dstDir 'machine.blk'
        if (-not (Test-Path -LiteralPath $dstMachine)) {
            Copy-Item -LiteralPath $defaultMachine -Destination $dstMachine -Force
        }
    }
}

$savesRoot = Join-Path $RuntimeDir 'user\Saves'
if (Test-Path -LiteralPath $savesRoot) {
    Get-ChildItem -LiteralPath $savesRoot -Filter 'machine.blk' -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
        $mPath = $_.FullName
        $mText = [IO.File]::ReadAllText($mPath, [Text.Encoding]::UTF8)
        if ($mText -match 'OPTIONS_MODE_GAMEPLAY\{' -and $mText -notmatch 'USEROPT_HUD_SHOW_TANK_GUNS_AMMO') {
            $newline = if ($mText.Contains("`r`n")) { "`r`n" } else { "`n" }
            $updated = $mText -replace '(OPTIONS_MODE_GAMEPLAY\{)', "`$1$newline      USEROPT_HUD_SHOW_TANK_GUNS_AMMO:b=yes"
            if ($updated -ne $mText) {
                [IO.File]::WriteAllText($mPath, $updated, [Text.Encoding]::UTF8)
                Write-Host "Enabled USEROPT_HUD_SHOW_TANK_GUNS_AMMO:b=yes in $mPath"
            }
        }
    }
}

$launcher = Join-Path $repoRoot 'build\wt_aces_launcher.exe'
$rsaDer = Join-Path $repoRoot 'lobby\data\certs\test-rsa-public.der'
$rsaPem = Join-Path $repoRoot 'lobby\data\certs\test-rsa-public.pem'

$launchArgs = @(
    '--aces', $AcesPath,
    '--role', 'lobby',
    '--windowed',
    '--resolution', $Resolution,
    '--quality', $Quality,
    '--lobby-server-ip', $ServerIp,
    '--pubcfg-port', "$PubCfgPort",
    '--ca-bundle', $mergedCa,
    '--rsa-der', $rsaDer,
    '--rsa-pem', $rsaPem,
    '--runtime', $RuntimeDir,
    '--timeout-sec', "$TimeoutSec"
)
if ($VanillaDir) {
    $launchArgs += @('--vanilla-dir', $VanillaDir)
}
if (-not $NoSound) {
    $launchArgs += '--sound'
}
if ($AutoLogin) {
    $launchArgs += '--auto-login'
}

Write-Host "Launching zero-disk-modify lobby client -> $ServerIp (runtime=$RuntimeDir)"
& $launcher @launchArgs
exit $LASTEXITCODE
