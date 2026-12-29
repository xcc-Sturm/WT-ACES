param(
    [string]$AcesPath = "D:\Program Files (x86)\WarThunder\win64\aces.exe",
    [int]$GamePort = 20010,
    [int]$ApiPort = 18080,
    [switch]$ApplyFirewall,
    [switch]$Summary
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ExpectedSha = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"
$ExpectedVer = "2.63.0.47"

if ($ApplyFirewall) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    $isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $isAdmin) {
        $errObj = [ordered]@{
            ok = $false
            error = "Administrator privileges required to apply Windows Firewall rules."
            hint = "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -GamePort $GamePort -ApiPort $ApiPort -ApplyFirewall'"
        }
        $errObj | ConvertTo-Json -Depth 4
        exit 2
    }
    $udpName = "WT-ACES-Server-UDP-$GamePort"
    $tcpName = "WT-ACES-Server-TCP-$ApiPort"
    foreach ($spec in @(
        @{ Name = $udpName; Protocol = "UDP"; Port = $GamePort; Desc = "Allow WT ACES Server LAN game UDP traffic" },
        @{ Name = $tcpName; Protocol = "TCP"; Port = $ApiPort;  Desc = "Allow WT ACES Server control plane / Web UI TCP traffic" }
    )) {
        $existing = Get-NetFirewallRule -DisplayName $spec.Name -ErrorAction SilentlyContinue
        if ($existing) {
            Remove-NetFirewallRule -DisplayName $spec.Name -ErrorAction SilentlyContinue
        }
        New-NetFirewallRule -DisplayName $spec.Name -Direction Inbound -Action Allow -Protocol $spec.Protocol -LocalPort $spec.Port -Profile Any -Description $spec.Desc | Out-Null
    }
}

# 1. aces.exe baseline check
$acesInfo = [ordered]@{
    path = $AcesPath
    exists = $false
    version = ""
    size_bytes = 0
    sha256 = ""
    baseline_ok = $false
}
if (Test-Path -LiteralPath $AcesPath) {
    $fi = Get-Item -LiteralPath $AcesPath
    $ver = $fi.VersionInfo.FileVersion
    $sha = (Get-FileHash -LiteralPath $AcesPath -Algorithm SHA256).Hash.ToUpper()
    $acesInfo.exists = $true
    $acesInfo.version = [string]$ver
    $acesInfo.size_bytes = [int64]$fi.Length
    $acesInfo.sha256 = $sha
    $acesInfo.baseline_ok = ($sha -eq $ExpectedSha)
}

# 2. Required binaries and asset catalogs
$reqFiles = @(
    "build\wt_aces_launcher.exe",
    "build\wt_aces_headless.dll",
    "config\maps.json",
    "config\vehicles.json"
)
$missingFiles = @()
foreach ($rel in $reqFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $RepoRoot $rel))) {
        $missingFiles += $rel
    }
}
$binariesOk = ($missingFiles.Count -eq 0)

# 3. Python 3 and tkinter check
$pythonOk = $false
$pythonVer = ""
$tkinterOk = $false
try {
    $pyOut = & python -c "import sys; print(sys.version.split()[0])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $pyOut) {
        $pythonVer = ($pyOut | Select-Object -First 1).ToString().Trim()
        $pythonOk = $true
    }
    $tkOut = & python -c "import tkinter; print('ok')" 2>$null
    if ($LASTEXITCODE -eq 0 -and ($tkOut -match "ok")) {
        $tkinterOk = $true
    }
} catch {}

# 4. Active non-loopback IPv4 LAN adapters
$lanIps = @()
try {
    $upAliases = @{}
    Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq "Up" } | ForEach-Object {
        $upAliases[$_.InterfaceAlias] = $_.InterfaceDescription
    }
    $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
        $_.IPAddress -notlike "127.*" -and
        $_.IPAddress -notlike "169.254.*" -and
        $upAliases.ContainsKey($_.InterfaceAlias)
    }
    foreach ($ip in $ips) {
        $lanIps += [ordered]@{
            alias = $ip.InterfaceAlias
            ip = $ip.IPAddress
            prefix = [int]$ip.PrefixLength
            description = $upAliases[$ip.InterfaceAlias]
        }
    }
} catch {}
$recIp = if ($lanIps.Count -gt 0) { $lanIps[0].ip } else { "" }

# 5. Port availability checks
$udpInUse = $false
$udpPids = @()
try {
    $uEps = @(Get-NetUDPEndpoint -LocalPort $GamePort -ErrorAction SilentlyContinue)
    if ($uEps.Count -gt 0) {
        $udpInUse = $true
        $udpPids = @($uEps | Select-Object -ExpandProperty OwningProcess -Unique)
    }
} catch {}

$tcpInUse = $false
$tcpPids = @()
try {
    $tEps = @(Get-NetTCPConnection -State Listen -LocalPort $ApiPort -ErrorAction SilentlyContinue)
    if ($tEps.Count -gt 0) {
        $tcpInUse = $true
        $tcpPids = @($tEps | Select-Object -ExpandProperty OwningProcess -Unique)
    }
} catch {}

# 6. Windows Firewall inbound rule inspection
$fwUdp = @()
$fwTcp = @()
$fwError = ""
try {
    $allowRules = @(Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True -ErrorAction Stop)
    foreach ($r in $allowRules) {
        $pf = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $r -ErrorAction SilentlyContinue
        if ($null -eq $pf) { continue }
        $lp = [string]$pf.LocalPort
        if ($pf.Protocol -eq "UDP" -and ($lp -eq "$GamePort" -or $lp -eq "Any")) {
            $fwUdp += $r.DisplayName
        } elseif ($pf.Protocol -eq "TCP" -and ($lp -eq "$ApiPort" -or $lp -eq "Any")) {
            $fwTcp += $r.DisplayName
        }
    }
} catch {
    $fwError = $_.Exception.Message
}

$udpFree = (-not $udpInUse)
$apiFree = (-not $tcpInUse)
$ready = ($acesInfo.baseline_ok -and $binariesOk -and $pythonOk -and $udpFree -and $apiFree -and ($lanIps.Count -gt 0))

$result = [ordered]@{
    timestamp_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.fffZ")
    repo_root = $RepoRoot
    ready = $ready
    aces = $acesInfo
    aces_baseline_ok = $acesInfo.baseline_ok
    expected_aces_version = $ExpectedVer
    expected_aces_sha256 = $ExpectedSha
    binaries_ok = $binariesOk
    missing_files = $missingFiles
    python_ok = $pythonOk
    python_version = $pythonVer
    tkinter_ok = $tkinterOk
    lan_ips = $lanIps
    recommended_bind_ip = $recIp
    game_port = $GamePort
    udp_port_free = $udpFree
    udp_port_pids = $udpPids
    api_port = $ApiPort
    api_port_free = $apiFree
    api_port_pids = $tcpPids
    firewall = [ordered]@{
        query_error = $fwError
        udp_inbound_allowed = ($fwUdp.Count -gt 0)
        udp_rules = @($fwUdp | Select-Object -Unique)
        tcp_inbound_allowed = ($fwTcp.Count -gt 0)
        tcp_rules = @($fwTcp | Select-Object -Unique)
    }
}

if ($Summary) {
    Write-Output "=== WT ACES Server LAN Readiness ==="
    Write-Output ("Ready:          {0}" -f $result.ready)
    Write-Output ("aces.exe:       {0} (ver={1}, ok={2})" -f $acesInfo.path, $acesInfo.version, $acesInfo.baseline_ok)
    Write-Output ("Binaries/Data:  ok={0} missing=[{1}]" -f $binariesOk, ($missingFiles -join ", "))
    Write-Output ("Python/tkinter: py={0} (ok={1}), tkinter={2}" -f $pythonVer, $pythonOk, $tkinterOk)
    Write-Output ("LAN IP(s):      {0}" -f (($lanIps | ForEach-Object { "$($_.alias)=$($_.ip)" }) -join "; "))
    Write-Output ("Ports free:     UDP {0}={1}, TCP {2}={3}" -f $GamePort, $udpFree, $ApiPort, $apiFree)
    Write-Output ("Firewall allow: UDP {0}={1}, TCP {2}={3}" -f $GamePort, $result.firewall.udp_inbound_allowed, $ApiPort, $result.firewall.tcp_inbound_allowed)
} else {
    $result | ConvertTo-Json -Depth 6
}

if ($ready) { exit 0 } else { exit 1 }
