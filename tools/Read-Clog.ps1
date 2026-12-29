param(
    [Parameter(Mandatory = $true)]
    [string]$Path,

    [string]$AcesPath = 'D:\Program Files (x86)\WarThunder\win64\aces.exe',

    [int]$Tail = 100,

    [string]$Filter = ''
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $Path)) {
    throw "Clog file not found: $Path"
}
if (-not (Test-Path -LiteralPath $AcesPath)) {
    throw "Aces executable not found: $AcesPath"
}

$fs = [System.IO.File]::OpenRead($AcesPath)
try {
    $pe = New-Object byte[] 4096
    [void]$fs.Read($pe, 0, 4096)
    $peOff = [BitConverter]::ToInt32($pe, 0x3C)
    $numSec = [BitConverter]::ToUInt16($pe, $peOff + 6)
    $optSize = [BitConverter]::ToUInt16($pe, $peOff + 20)
    $secOff = $peOff + 24 + $optSize
    $keyRva = [uint32]0x7244140
    $key = $null

    for ($i = 0; $i -lt $numSec; $i++) {
        $o = $secOff + $i * 40
        $va = [BitConverter]::ToUInt32($pe, $o + 12)
        $rs = [BitConverter]::ToUInt32($pe, $o + 16)
        $rp = [BitConverter]::ToUInt32($pe, $o + 20)
        if ($keyRva -ge $va -and $keyRva -lt ($va + $rs)) {
            $fs.Position = $rp + ($keyRva - $va)
            $key = New-Object byte[] 128
            [void]$fs.Read($key, 0, 128)
            break
        }
    }
    if (-not $key) {
        throw "Failed to locate XOR key at RVA 0x7244140 in $AcesPath"
    }
} finally {
    $fs.Dispose()
}

$clog = [System.IO.File]::ReadAllBytes($Path)
$out = New-Object byte[] $clog.Length
for ($i = 0; $i -lt $clog.Length; $i++) {
    $out[$i] = $clog[$i] -bxor $key[$i -band 127]
}

$txt = [System.Text.Encoding]::UTF8.GetString($out)
$lines = $txt -split "`r?`n"

if ($Filter) {
    $lines = $lines | Where-Object { $_ -match $Filter }
}

if ($Tail -gt 0) {
    $lines | Select-Object -Last $Tail
} else {
    $lines
}
