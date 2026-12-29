param(
    [string]$OutDir = (Join-Path (Split-Path $PSScriptRoot -Parent) 'build')
)

$ErrorActionPreference = 'Stop'
$fwDir = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319'
$csc = Join-Path $fwDir 'csc.exe'
$wpfDir = Join-Path $fwDir 'WPF'
if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) {
    throw ".NET Framework csc.exe not found at $csc"
}

New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$src = Join-Path $PSScriptRoot 'wt_aces_gui_launcher.cs'
$outExe = Join-Path $OutDir 'wt_aces_gui_launcher.exe'

Write-Host "Building $outExe..."
& $csc /nologo /target:winexe /platform:x64 /optimize+ /utf8output `
    "/out:$outExe" `
    "/r:$wpfDir\PresentationFramework.dll" `
    "/r:$wpfDir\PresentationCore.dll" `
    "/r:$wpfDir\WindowsBase.dll" `
    "/r:$fwDir\System.Xaml.dll" `
    "/r:$fwDir\System.Web.Extensions.dll" `
    "/r:$fwDir\System.Windows.Forms.dll" `
    "/r:$fwDir\System.Drawing.dll" `
    $src
if ($LASTEXITCODE -ne 0) {
    throw "Failed to build wt_aces_gui_launcher.exe ($LASTEXITCODE)"
}

Get-Item -LiteralPath $outExe | Select-Object FullName, Length, LastWriteTime
