param(
    [string]$OutDir = (Join-Path (Split-Path $PSScriptRoot -Parent) 'build')
)

$ErrorActionPreference = 'Stop'
$gpp = 'C:\Program Files (x86)\Dev-Cpp\MinGW64\bin\x86_64-w64-mingw32-g++.exe'
if (-not (Test-Path -LiteralPath $gpp -PathType Leaf)) {
    throw "MinGW64 g++ not found at $gpp"
}

if (-not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

$dllSrc = Join-Path $PSScriptRoot 'wt_aces_headless.cpp'
$dllOut = Join-Path $OutDir 'wt_aces_headless.dll'
$exeSrc = Join-Path $PSScriptRoot 'wt_aces_launcher.cpp'
$exeOut = Join-Path $OutDir 'wt_aces_launcher.exe'

Write-Output "Building $dllOut..."
& $gpp -std=c++11 -O2 -fno-optimize-sibling-calls -D__USE_MINGW_ANSI_STDIO=1 -ftemplate-depth=512 -Wall -Wextra -Wno-unused-parameter -shared -static-libgcc -static-libstdc++ `
    $dllSrc -o $dllOut -lkernel32 -luser32 -lpsapi -lws2_32
if ($LASTEXITCODE -ne 0) { throw "Failed to build wt_aces_headless.dll ($LASTEXITCODE)" }

Write-Output "Building $exeOut..."
& $gpp -std=c++11 -O2 -D__USE_MINGW_ANSI_STDIO=1 -Wall -Wextra -Wno-unused-parameter -static-libgcc -static-libstdc++ `
    $exeSrc -o $exeOut -lkernel32 -luser32
if ($LASTEXITCODE -ne 0) { throw "Failed to build wt_aces_launcher.exe ($LASTEXITCODE)" }

Write-Output "Build succeeded:"
Get-Item -LiteralPath $dllOut, $exeOut | Select-Object FullName, Length, LastWriteTime
