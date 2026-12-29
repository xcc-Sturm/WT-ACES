param(
    [int]$Port = 20010,
    [string]$OutPath = ""
)

$ErrorActionPreference = 'Stop'

$procs = @(Get-Process -Name 'aces' -ErrorAction SilentlyContinue)
$procPids = @($procs | ForEach-Object { [int]$_.Id })

$udp = @(Get-NetUDPEndpoint -LocalPort $Port -ErrorAction SilentlyContinue)
$udpPids = @($udp | ForEach-Object { [int]$_.OwningProcess } | Sort-Object -Unique)

$result = [ordered]@{
    timestamp_utc        = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffZ')
    udp_port             = $Port
    remaining_aces_count = $procPids.Count
    remaining_aces_pids  = $procPids
    udp_port_in_use      = ($udp.Count -gt 0)
    udp_port_pids        = $udpPids
    cleanup_pass         = (($procPids.Count -eq 0) -and ($udp.Count -eq 0))
}

$json = $result | ConvertTo-Json -Depth 4
Write-Output $json

if ($OutPath) {
    $parent = Split-Path -Path $OutPath -Parent
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    Set-Content -LiteralPath $OutPath -Value $json -Encoding UTF8
}

if (-not $result.cleanup_pass) {
    exit 1
}
exit 0
