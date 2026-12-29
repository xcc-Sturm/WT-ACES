@echo off
chcp 65001 >nul
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "$toolsDir = '%~dp0'.TrimEnd('\');" ^
  "$rootDir = Split-Path -Parent $toolsDir;" ^
  "$rtDir = Join-Path $rootDir 'runtime';" ^
  "New-Item -ItemType Directory -Path $rtDir -Force | Out-Null;" ^
  "$prefsPath = Join-Path $rtDir 'lobby_client_prefs.json';" ^
  "$prefs = @{ server_ip='127.0.0.1'; aces_path='' };" ^
  "if (Test-Path -LiteralPath $prefsPath) { try { $j = Get-Content -LiteralPath $prefsPath -Raw -Encoding UTF8 | ConvertFrom-Json; if ($j.server_ip) { $prefs.server_ip = [string]$j.server_ip }; if ($j.aces_path) { $prefs.aces_path = [string]$j.aces_path } } catch {} };" ^
  "Write-Host '=== WT ACES Server 大厅游玩端启动器 (2.63.0.47, 零改盘) ===' -ForegroundColor Cyan;" ^
  "$inIp = Read-Host ('请输入服务器 IP (回车使用上次: ' + $prefs.server_ip + ')');" ^
  "if ($inIp -and $inIp.Trim()) { $prefs.server_ip = $inIp.Trim() };" ^
  "$acesHint = if ($prefs.aces_path) { $prefs.aces_path } else { '自动探测' };" ^
  "$inAces = Read-Host ('请输入 win64\aces.exe 路径 (回车使用: ' + $acesHint + ')');" ^
  "if ($inAces -and $inAces.Trim()) { $prefs.aces_path = $inAces.Trim().Trim([char]34) };" ^
  "$prefs | ConvertTo-Json | Set-Content -LiteralPath $prefsPath -Encoding UTF8;" ^
  "$psArgs = @('-NoProfile','-ExecutionPolicy','Bypass','-File',(Join-Path $toolsDir 'Start-LobbyClient.ps1'),'-ServerIp',$prefs.server_ip);" ^
  "if ($prefs.aces_path) { $psArgs += @('-AcesPath',$prefs.aces_path) };" ^
  "& powershell @psArgs; exit $LASTEXITCODE"
if errorlevel 1 pause
