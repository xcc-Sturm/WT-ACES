#!/usr/bin/env python3
"""C3 end-to-end verification: public join APIs, one-click DX11 client launcher, GUI smoke test, and windowed natural settlement."""

import argparse
from datetime import datetime
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
JOIN_PS1 = os.path.join(REPO_ROOT, "tools", "Join-Server.ps1")
CLEANUP_PS1 = os.path.join(REPO_ROOT, "tools", "Test-Cleanup.ps1")
EXPECTED_ACES_SHA256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_c3", A51_PATH)


def api_call(base_url, method, path, token="", body=None, timeout=65.0):
    url = base_url.rstrip("/") + path
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"error": raw}
        return exc.code, payload


def wait_api_health(base_url, token, timeout_sec=15.0):
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            code, data = api_call(base_url, "GET", "/api/health", token=token, timeout=2.0)
            if code == 200 and data.get("ok"):
                return True, data
        except Exception:
            pass
        time.sleep(0.25)
    return False, None


def wait_players_spawned(base_url, token, expected_nicks, timeout_sec=70.0):
    deadline = time.monotonic() + timeout_sec
    last = None
    want = set(expected_nicks)
    while time.monotonic() < deadline:
        code, data = api_call(base_url, "GET", "/api/players", token=token)
        if code == 200:
            last = data
            ready = {
                p.get("nick")
                for p in data.get("players", [])
                if p.get("active") and p.get("unit") and p.get("dm_total_parts", 0) > 0
            }
            if want.issubset(ready):
                return True, data
        time.sleep(0.5)
    return False, last


def start_peer_via_join_ps1(server_url, nick, room_key, runtime_dir, *, headless=False, resolution="800x600", quality="low", timeout_sec=55, exit_on_settle_sec=-1):
    os.makedirs(os.path.dirname(runtime_dir), exist_ok=True)
    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", JOIN_PS1,
        "--server", server_url,
        "--nick", nick,
        "--room-key", room_key,
        "--runtime-dir", runtime_dir,
        "--timeout-sec", str(timeout_sec),
    ]
    if headless:
        cmd += ["--headless"]
    else:
        cmd += ["--resolution", resolution, "--quality", quality]
    if exit_on_settle_sec >= 0:
        cmd += ["--exit-on-settle-sec", str(exit_on_settle_sec)]
    out_fh = open(runtime_dir + ".stdout.txt", "wb")
    err_fh = open(runtime_dir + ".stderr.txt", "wb")
    proc = subprocess.Popen(cmd, cwd=REPO_ROOT, stdout=out_fh, stderr=err_fh)
    return proc, out_fh, err_fh


def parse_child_pid_from_stdout(stdout_path):
    if not os.path.exists(stdout_path):
        return None
    text = open(stdout_path, encoding="utf-8", errors="replace").read()
    m = re.search(r"Child PID=(\d+)", text)
    return int(m.group(1)) if m else None


def wait_log_substring(log_path, needle, timeout_sec=40.0):
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if os.path.exists(log_path):
            try:
                text = open(log_path, encoding="utf-8", errors="replace").read()
                if needle in text:
                    return True
            except OSError:
                pass
        time.sleep(0.4)
    return False


def check_dx11_clog_transition_errors(rt_dir):
    gl = os.path.join(rt_dir, "game_logs")
    clogs = sorted(
        os.path.join(gl, f) for f in os.listdir(gl) if f.lower().endswith(".clog")
    ) if os.path.isdir(gl) else []
    if not clogs:
        return {
            "clog_found": False,
            "clog_path": None,
            "local_play_err_count": -1,
            "loading_handler_err_count": -1,
            "debrief_err_count": -1,
            "ok": False,
        }
    clog_path = clogs[-1]
    read_clog_ps1 = os.path.join(REPO_ROOT, "tools", "Read-Clog.ps1")
    proc = subprocess.run(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", read_clog_ps1,
            "-Path", clog_path,
            "-Tail", "50000",
            "-Filter", "Failed to load 'offline/local-play.blk'|Error on init handler /\\*handlerName = gui_handlers\\.LoadingHandler|Failed to call squirrel function \\(debriefingFull\\.nut:1568\\)",
        ],
        capture_output=True, text=True, timeout=30,
    )
    out = proc.stdout or ""
    lp_cnt = out.count("Failed to load 'offline/local-play.blk'")
    lh_cnt = out.count("Error on init handler /*handlerName = gui_handlers.LoadingHandler")
    db_cnt = out.count("Failed to call squirrel function (debriefingFull.nut:1568)")
    return {
        "clog_found": True,
        "clog_path": clog_path,
        "read_clog_rc": proc.returncode,
        "local_play_err_count": lp_cnt,
        "loading_handler_err_count": lh_cnt,
        "debrief_err_count": db_cnt,
        "debrief_note": "informational (pre-existing missionCustomState.nut:44 null-rules warning when no online mission info)",
        "ok": (proc.returncode == 0 and lp_cnt == 0 and lh_cnt == 0),
    }


def capture_dx11_burst(pid, out_paths, trigger_log="", trigger_needle="", trigger_timeout_sec=95.0, initial_delay_ms=200, interval_ms=350):
    paths_joined = "|".join(out_paths)
    ps_script = r"""
param(
    [int]$TargetPid,
    [string]$OutPathsJoined,
    [string]$TriggerLog = "",
    [string]$TriggerNeedle = "",
    [int]$TriggerTimeoutMs = 95000,
    [int]$InitialDelayMs = 200,
    [int]$IntervalMs = 350
)
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinCapBurst {
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Auto)] public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    public static int[] FindLargestRect(uint targetPid) {
        int bestArea = 0;
        int[] best = null;
        IntPtr bestHwnd = IntPtr.Zero;
        EnumWindows((h, l) => {
            uint wp = 0;
            GetWindowThreadProcessId(h, out wp);
            if (wp == targetPid && IsWindowVisible(h)) {
                RECT r;
                if (GetWindowRect(h, out r)) {
                    int w = r.Right - r.Left;
                    int ht = r.Bottom - r.Top;
                    int area = w * ht;
                    if (w >= 200 && ht >= 150 && area > bestArea) {
                        bestArea = area;
                        best = new int[] { r.Left, r.Top, w, ht };
                        bestHwnd = h;
                    }
                }
            }
            return true;
        }, IntPtr.Zero);
        if (bestHwnd != IntPtr.Zero) { SetForegroundWindow(bestHwnd); }
        return best;
    }
    public static int[] FindDagorWindowRect() {
        int bestArea = 0;
        int[] best = null;
        IntPtr bestHwnd = IntPtr.Zero;
        StringBuilder sb = new StringBuilder(64);
        EnumWindows((h, l) => {
            if (IsWindowVisible(h)) {
                sb.Clear();
                GetClassName(h, sb, sb.Capacity);
                if (sb.ToString() == "DagorWClass") {
                    RECT r;
                    if (GetWindowRect(h, out r)) {
                        int w = r.Right - r.Left;
                        int ht = r.Bottom - r.Top;
                        int area = w * ht;
                        if (w >= 200 && ht >= 150 && area > bestArea) {
                            bestArea = area;
                            best = new int[] { r.Left, r.Top, w, ht };
                            bestHwnd = h;
                        }
                    }
                }
            }
            return true;
        }, IntPtr.Zero);
        if (bestHwnd != IntPtr.Zero) { SetForegroundWindow(bestHwnd); }
        return best;
    }
}
"@
[WinCapBurst]::SetProcessDPIAware() | Out-Null
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$triggered = $true
if ($TriggerLog -and $TriggerNeedle) {
    $triggered = $false
    while ($sw.ElapsedMilliseconds -lt $TriggerTimeoutMs) {
        if (Test-Path -LiteralPath $TriggerLog) {
            try {
                $fs = [System.IO.File]::Open($TriggerLog, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
                $sr = New-Object System.IO.StreamReader($fs)
                $txt = $sr.ReadToEnd()
                $sr.Dispose()
                $fs.Dispose()
                if ($txt.Contains($TriggerNeedle)) {
                    $triggered = $true
                    break
                }
            } catch {}
        }
        Start-Sleep -Milliseconds 35
    }
}
if (-not $triggered) {
    Write-Output "[]"
    exit 2
}
$t0 = [System.Diagnostics.Stopwatch]::StartNew()
if ($InitialDelayMs -gt 0) { Start-Sleep -Milliseconds $InitialDelayMs }
$src = "window"
$rect = $null
if ($TargetPid -gt 0) {
    $rect = [WinCapBurst]::FindLargestRect([uint32]$TargetPid)
}
if ($null -eq $rect) {
    $rect = [WinCapBurst]::FindDagorWindowRect()
    if ($null -ne $rect) { $src = "window_dagor_class" }
}
if ($null -eq $rect) {
    $src = "primary_screen"
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $rect = @($b.Left, $b.Top, $b.Width, $b.Height)
}
$x = [int]$rect[0]; $y = [int]$rect[1]; $w = [int]$rect[2]; $h = [int]$rect[3]
$paths = $OutPathsJoined.Split('|')
$results = @()
for ($i = 0; $i -lt $paths.Length; $i++) {
    $outP = $paths[$i]
    if ($i -gt 0 -and $IntervalMs -gt 0) { Start-Sleep -Milliseconds $IntervalMs }
    $bmp = New-Object System.Drawing.Bitmap($w, $h)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($x, $y, 0, 0, $bmp.Size)
    $elapsed = [int64]$t0.ElapsedMilliseconds
    $bmp.Save($outP, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    $fi = Get-Item $outP
    $results += [pscustomobject]@{
        ok = $true
        source = $src
        path = $outP
        width = $w
        height = $h
        size_bytes = [int64]$fi.Length
        elapsed_ms = $elapsed
    }
}
ConvertTo-Json -InputObject $results -Compress
"""
    tmp_ps = out_paths[0] + ".burst.ps1"
    with open(tmp_ps, "w", encoding="utf-8") as f:
        f.write(ps_script)
    try:
        proc = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", tmp_ps,
                "-TargetPid", str(pid or 0),
                "-OutPathsJoined", paths_joined,
                "-TriggerLog", trigger_log,
                "-TriggerNeedle", trigger_needle,
                "-TriggerTimeoutMs", str(int(trigger_timeout_sec * 1000)),
                "-InitialDelayMs", str(int(initial_delay_ms)),
                "-IntervalMs", str(int(interval_ms)),
            ],
            capture_output=True, text=True, timeout=max(30, int(trigger_timeout_sec) + 25),
        )
        if proc.returncode != 0:
            return []
        line = proc.stdout.strip().splitlines()[-1]
        data = json.loads(line)
        return data if isinstance(data, list) else [data]
    except Exception:
        return []
    finally:
        try:
            os.remove(tmp_ps)
        except OSError:
            pass


def capture_dx11_screenshot(pid, out_png):
    ps_script = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinCapHelper {
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Auto)] public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    public static int[] FindLargestRect(uint targetPid) {
        int bestArea = 0;
        int[] best = null;
        IntPtr bestHwnd = IntPtr.Zero;
        EnumWindows((h, l) => {
            uint wp = 0;
            GetWindowThreadProcessId(h, out wp);
            if (wp == targetPid && IsWindowVisible(h)) {
                RECT r;
                if (GetWindowRect(h, out r)) {
                    int w = r.Right - r.Left;
                    int ht = r.Bottom - r.Top;
                    int area = w * ht;
                    if (w >= 200 && ht >= 150 && area > bestArea) {
                        bestArea = area;
                        best = new int[] { r.Left, r.Top, w, ht };
                        bestHwnd = h;
                    }
                }
            }
            return true;
        }, IntPtr.Zero);
        if (bestHwnd != IntPtr.Zero) { SetForegroundWindow(bestHwnd); }
        return best;
    }
    public static int[] FindDagorWindowRect() {
        int bestArea = 0;
        int[] best = null;
        IntPtr bestHwnd = IntPtr.Zero;
        StringBuilder sb = new StringBuilder(64);
        EnumWindows((h, l) => {
            if (IsWindowVisible(h)) {
                sb.Clear();
                GetClassName(h, sb, sb.Capacity);
                if (sb.ToString() == "DagorWClass") {
                    RECT r;
                    if (GetWindowRect(h, out r)) {
                        int w = r.Right - r.Left;
                        int ht = r.Bottom - r.Top;
                        int area = w * ht;
                        if (w >= 200 && ht >= 150 && area > bestArea) {
                            bestArea = area;
                            best = new int[] { r.Left, r.Top, w, ht };
                            bestHwnd = h;
                        }
                    }
                }
            }
            return true;
        }, IntPtr.Zero);
        if (bestHwnd != IntPtr.Zero) { SetForegroundWindow(bestHwnd); }
        return best;
    }
}
"@
[WinCapHelper]::SetProcessDPIAware() | Out-Null
$src = "window"
$rect = $null
if ($TargetPid -gt 0) {
    $rect = [WinCapHelper]::FindLargestRect([uint32]$TargetPid)
    if ($null -ne $rect) { Start-Sleep -Milliseconds 350 }
}
if ($null -eq $rect) {
    $rect = [WinCapHelper]::FindDagorWindowRect()
    if ($null -ne $rect) {
        $src = "window_dagor_class"
        Start-Sleep -Milliseconds 350
    }
}
if ($null -eq $rect) {
    $src = "primary_screen"
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $rect = @($b.Left, $b.Top, $b.Width, $b.Height)
}
$x = [int]$rect[0]; $y = [int]$rect[1]; $w = [int]$rect[2]; $h = [int]$rect[3]
$bmp = New-Object System.Drawing.Bitmap($w, $h)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($x, $y, 0, 0, $bmp.Size)
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose()
$bmp.Dispose()
$fi = Get-Item $OutPath
@{ ok = $true; source = $src; path = $OutPath; x = $x; y = $y; width = $w; height = $h; size_bytes = [int64]$fi.Length } | ConvertTo-Json -Compress
"""
    tmp_ps = out_png + ".cap.ps1"
    with open(tmp_ps, "w", encoding="utf-8") as f:
        f.write(ps_script)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmp_ps, "-TargetPid", str(pid or 0), "-OutPath", out_png],
            capture_output=True, text=True, timeout=25,
        )
        if proc.returncode != 0:
            return {"ok": False, "path": out_png, "error": (proc.stderr or proc.stdout).strip()}
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:
        return {"ok": False, "path": out_png, "error": str(exc)}
    finally:
        try:
            os.remove(tmp_ps)
        except OSError:
            pass


def write_stop_flag(rt_dir):
    if os.path.isdir(rt_dir):
        with open(os.path.join(rt_dir, "graceful_stop.flag"), "w", encoding="utf-8") as f:
            f.write("stop\n")


def wait_proc_finish(proc, out_fh, err_fh, timeout_sec=25.0):
    try:
        rc = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            rc = proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait(timeout=5.0)
    try:
        out_fh.close()
        err_fh.close()
    except Exception:
        pass
    return rc


def slim_node(n):
    return {k: v for k, v in n.items() if k not in ("report", "metrics_rows")}


def inspect_host_node(rt_dir):
    n = a51.inspect_node(rt_dir, "host", "none")
    inner_stdout = os.path.join(rt_dir, "stdout.txt")
    if os.path.exists(inner_stdout):
        fin = a51.parse_launcher_finished(inner_stdout)
        n["launcher_finished"] = fin
        n["failure_reasons"] = [
            r for r in n["failure_reasons"]
            if not r.startswith("host_nonzero_windows(")
        ]
        if n.get("window_count_for_pid", -1) != 0 or fin.get("max_os_windows", -1) != 0:
            n["failure_reasons"].append(
                f"host_nonzero_windows(rep={n.get('window_count_for_pid')},max={fin.get('max_os_windows')})"
            )
        n["node_pass"] = len(n["failure_reasons"]) == 0
    return n


def inspect_windowed_peer(rt_dir):
    rep_path = os.path.join(rt_dir, "a1-probe-report.json")
    fin = a51.parse_launcher_finished(rt_dir + ".stdout.txt")
    rep = json.load(open(rep_path, encoding="utf-8")) if os.path.exists(rep_path) else {}
    ms = rep.get("milestones", {})
    gpu = rep.get("loaded_graphics_dlls", {})
    dmps = [f for f in os.listdir(rt_dir) if f.lower().endswith(".dmp")] if os.path.isdir(rt_dir) else []
    log_dmps = []
    gl = os.path.join(rt_dir, "game_logs")
    if os.path.isdir(gl):
        log_dmps = [f for f in os.listdir(gl) if f.lower().endswith(".dmp")]
    all_dmps = dmps + log_dmps
    exc_count = int(ms.get("exception_count", -1))
    d3d11_loaded = bool(gpu.get("d3d11.dll", False))
    max_wins = int(fin.get("max_os_windows", 0))
    win_mode = bool(rep.get("windowed_mode", False))
    reasons = []
    if not os.path.exists(rep_path):
        reasons.append("missing_report")
    if not win_mode:
        reasons.append("windowed_mode_false")
    if max_wins < 1:
        reasons.append(f"max_os_windows={max_wins}")
    if not d3d11_loaded:
        reasons.append("d3d11_not_loaded")
    if exc_count != 0:
        reasons.append(f"exception_count={exc_count}")
    if len(all_dmps) != 0:
        reasons.append(f"dmp_count={len(all_dmps)}")
    return {
        "runtime_dir": rt_dir,
        "report": rep,
        "windowed_mode": win_mode,
        "max_os_windows": max_wins,
        "d3d11_loaded": d3d11_loaded,
        "loaded_graphics_dlls": gpu,
        "exception_count": exc_count,
        "dmp_count": len(all_dmps),
        "settled_mission_status": int(ms.get("settled_mission_status", 0)),
        "quit_to_debriefing_passed": int(ms.get("quit_to_debriefing_passed", 0)),
        "quit_to_debriefing_suppressed": int(ms.get("quit_to_debriefing_suppressed", 0)),
        "exit_code": fin.get("exit_code"),
        "node_pass": len(reasons) == 0,
        "failure_reasons": reasons,
    }


def vec_dist(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def find_unit_by_nick(rep, nick):
    for u in rep.get("tracked_units", []):
        if u.get("nick") == nick:
            return u
    return None


def run_c3_suite(run_dir, lan_ip, udp_port, api_port, api_token, room_key):
    base_url = f"http://127.0.0.1:{api_port}"
    runs_root = os.path.join(run_dir, "control-runs")
    os.makedirs(runs_root, exist_ok=True)
    d_out = open(os.path.join(run_dir, "daemon.stdout.txt"), "wb")
    d_err = open(os.path.join(run_dir, "daemon.stderr.txt"), "wb")

    daemon_cmd = [
        sys.executable, "-m", "control.cli", "serve",
        "--api-host", "127.0.0.1",
        "--api-port", str(api_port),
        "--api-token", api_token,
        "--bind-ip", lan_ip,
        "--port", str(udp_port),
        "--room-key", room_key,
        "--runs-root", runs_root,
        "--disconnect-cleanup-sec", "5",
        "--metrics-interval-sec", "2",
    ]
    print(f"  [daemon] Starting control plane on {base_url} (game {lan_ip}:{udp_port}, key=ON)...", flush=True)
    daemon_proc = subprocess.Popen(daemon_cmd, cwd=REPO_ROOT, stdout=d_out, stderr=d_err)

    scenarios = []
    aborted = False
    try:
        ok_h, _ = wait_api_health(base_url, api_token, 15.0)
        if not ok_h:
            return [{"scenario": "daemon-boot", "pass": False, "abort": True, "failure_reasons": ["health_timeout"]}], True

        # --- Case 1: c3-1-join-api-and-dx11-play ---
        s1_dir = os.path.join(run_dir, "c3-1-join-api-and-dx11-play")
        os.makedirs(s1_dir, exist_ok=True)
        r1 = []
        details1 = {}

        code_unauth, _ = api_call(base_url, "GET", "/api/status", token="")
        if code_unauth != 401:
            r1.append(f"status_unauth_expected_401_got_{code_unauth}")

        code_ji_idle, ji_idle = api_call(base_url, "GET", "/api/join-info", token="")
        if code_ji_idle != 200 or ji_idle.get("ready") is not False or ji_idle.get("requires_key") is not True:
            r1.append(f"join_info_idle_bad(code={code_ji_idle},data={ji_idle})")
        if "room_key" in ji_idle or room_key in json.dumps(ji_idle):
            r1.append("join_info_idle_leaked_room_key")
        if ji_idle.get("aces_sha256") != EXPECTED_ACES_SHA256:
            r1.append("join_info_idle_sha256_mismatch")

        code_j_idle, _ = api_call(base_url, "POST", "/api/join", token="", body={"nick": "Early", "room_key": room_key})
        if code_j_idle != 409:
            r1.append(f"join_idle_expected_409_got_{code_j_idle}")

        print("  [c3-1] Starting generated Poland ww2_mid match via admin API...", flush=True)
        code_st, st_res = api_call(
            base_url, "POST", "/api/match/start", token=api_token,
            body={
                "mission_spec": {
                    "map_id": "poland",
                    "preset": "ww2_mid",
                    "slots_per_team": 1,
                    "time_limit_min": 15,
                },
                "wait_ready": True,
                "wait_ready_timeout_sec": 55.0,
            },
            timeout=70.0,
        )
        if code_st != 200 or st_res.get("state") != "RUNNING" or not st_res.get("active_match"):
            r1.append(f"match_start_failed(code={code_st},res={st_res})")
            scenarios.append({"scenario": "c3-1-join-api-and-dx11-play", "pass": False, "abort": True, "failure_reasons": r1})
            return scenarios, True

        host1_rt = st_res["active_match"]["runtime_dir"]
        details1["session_id"] = st_res["active_match"]["session_id"]

        code_ji, ji_live = api_call(base_url, "GET", "/api/join-info", token="")
        if (code_ji != 200 or ji_live.get("ready") is not True or
                ji_live.get("connect_ip") != lan_ip or ji_live.get("port") != udp_port or
                ji_live.get("requires_key") is not True):
            r1.append(f"join_info_live_bad(code={code_ji},data={ji_live})")
        if "room_key" in ji_live or room_key in json.dumps(ji_live):
            r1.append("join_info_live_leaked_room_key")

        code_badk, _ = api_call(base_url, "POST", "/api/join", token="", body={"nick": "AliceDX11", "room_key": "wrong"})
        if code_badk != 403:
            r1.append(f"join_wrong_key_expected_403_got_{code_badk}")

        code_okj, okj = api_call(base_url, "POST", "/api/join", token="", body={"nick": "AliceDX11", "room_key": room_key})
        if (code_okj != 200 or not okj.get("ok") or
                int(okj.get("user_id", 0)) < 10000 or
                okj.get("aces_sha256") != EXPECTED_ACES_SHA256):
            r1.append(f"join_valid_bad(code={code_okj},data={okj})")
        details1["join_ticket"] = {k: v for k, v in okj.items() if k != "room_key"}

        p1_rt = os.path.join(s1_dir, "peer1-dx11")
        p2_rt = os.path.join(s1_dir, "peer2-headless")
        print("  [c3-1] Launching DX11 windowed Peer (AliceDX11) & headless Peer (BobHeadless) via Join-Server.ps1...", flush=True)
        p1_proc, p1_out, p1_err = start_peer_via_join_ps1(
            base_url, "AliceDX11", room_key, p1_rt, headless=False, resolution="800x600", quality="low", timeout_sec=85
        )
        p2_proc, p2_out, p2_err = start_peer_via_join_ps1(
            base_url, "BobHeadless", room_key, p2_rt, headless=True, timeout_sec=85
        )

        # Capture initial match-entry loading screen (~6s after p1 PID is live, before WorldRenderer resumes)
        p1_pid_early = None
        pid_deadline = time.monotonic() + 10.0
        while time.monotonic() < pid_deadline:
            p1_pid_early = parse_child_pid_from_stdout(p1_rt + ".stdout.txt")
            if p1_pid_early:
                break
            time.sleep(0.25)
        time.sleep(6.0)
        shot_load_path = os.path.join(run_dir, "c3_dx11_loading_enter.png")
        shot_load = capture_dx11_screenshot(p1_pid_early, shot_load_path)
        details1["screenshot_loading_enter"] = shot_load
        print(f"  [c3-1] Screenshot loading_enter: ok={shot_load.get('ok')} src={shot_load.get('source')} bytes={shot_load.get('size_bytes')}", flush=True)
        if not shot_load.get("ok") or int(shot_load.get("size_bytes", 0)) <= 10240:
            r1.append(f"screenshot_loading_enter_invalid({shot_load})")

        ok_sp, pl_snap = wait_players_spawned(base_url, api_token, ["AliceDX11", "BobHeadless"], timeout_sec=75.0)
        details1["players_ready"] = ok_sp
        if not ok_sp:
            r1.append("players_spawn_timeout")
        else:
            p1_log = os.path.join(p1_rt, "headless.log")
            render_resumed = wait_log_substring(p1_log, "resuming native DX11 WorldRenderer::render!", timeout_sec=40.0)
            details1["dx11_render_resumed"] = render_resumed
            print(f"  [c3-1] DX11 WorldRenderer resumed: {render_resumed}", flush=True)
            if not render_resumed:
                r1.append("dx11_render_resume_timeout")
            time.sleep(3.5)
            p1_pid = parse_child_pid_from_stdout(p1_rt + ".stdout.txt")
            shot1_path = os.path.join(run_dir, "c3_dx11_ingame.png")
            shot1 = capture_dx11_screenshot(p1_pid, shot1_path)
            details1["screenshot_ingame"] = shot1
            print(f"  [c3-1] Screenshot ingame: ok={shot1.get('ok')} src={shot1.get('source')} bytes={shot1.get('size_bytes')}", flush=True)
            if not shot1.get("ok") or int(shot1.get("size_bytes", 0)) <= 10240:
                r1.append(f"screenshot_ingame_invalid({shot1})")
            if shot1.get("source") not in ("window", "window_dagor_class"):
                r1.append(f"screenshot_ingame_not_window({shot1.get('source')})")

        write_stop_flag(p1_rt)
        write_stop_flag(p2_rt)
        wait_proc_finish(p1_proc, p1_out, p1_err, timeout_sec=30.0)
        wait_proc_finish(p2_proc, p2_out, p2_err, timeout_sec=30.0)
        time.sleep(1.5)

        p1_info = inspect_windowed_peer(p1_rt)
        p2_info = a51.inspect_node(p2_rt, "peer", "none")
        p1_clog_chk = check_dx11_clog_transition_errors(p1_rt)
        details1["p1_clog_transition_check"] = p1_clog_chk
        print(f"  [c3-1] Clog transition check: {p1_clog_chk}", flush=True)
        if not p1_clog_chk["ok"]:
            r1.append(f"p1_clog_transition_errors({p1_clog_chk})")
        if not p1_info["node_pass"]:
            r1.extend([f"p1:{x}" for x in p1_info["failure_reasons"]])
        if not p2_info["node_pass"]:
            r1.extend([f"p2:{x}" for x in p2_info["failure_reasons"]])

        # Check live Host vs DX11 Peer AliceDX11 position sync via headless.log steady window
        if ok_sp:
            alice_live = next((p for p in (pl_snap or {}).get("players", []) if p.get("nick") == "AliceDX11"), None)
            if not alice_live or int(alice_live.get("dm_total_parts", 0)) <= 0:
                r1.append("host_missing_alice_dm")
            else:
                details1["alice_dm_parts"] = alice_live.get("dm_total_parts")
                details1["alice_unit"] = alice_live.get("unit")
                pid_a = int(alice_live.get("pid", 1))
                log_h = a51.parse_tank_log(os.path.join(host1_rt, "headless.log"))
                log_p1 = a51.parse_tank_log(os.path.join(p1_rt, "headless.log"))
                h_s = log_h["by_pid"].get(pid_a, [])
                p1_s = log_p1["by_pid"].get(pid_a, [])
                if not h_s or not p1_s:
                    r1.append(f"missing_tank_samples_for_alice(h={len(h_s)},p1={len(p1_s)})")
                else:
                    w_end = min(h_s[-1][0], p1_s[-1][0])
                    w_start = w_end - 2.0
                    h_win = [r for r in h_s if w_start <= r[0] <= w_end]
                    p1_win = [r for r in p1_s if w_start <= r[0] <= w_end]
                    errs = [a51.dist3d(min(h_win, key=lambda r: abs(r[0] - mt_v))[1], pos_b) for mt_v, pos_b in p1_win if h_win]
                    if not errs:
                        r1.append("no_overlapping_sync_samples_for_alice")
                    else:
                        max_err = max(errs)
                        details1["host_vs_dx11_sync_m"] = round(max_err, 4)
                        details1["host_vs_dx11_sync_samples"] = len(errs)
                        if max_err > 0.05:
                            r1.append(f"host_vs_dx11_sync_exceeded({max_err:.4f}m)")

        details1["p1_dx11"] = {k: v for k, v in p1_info.items() if k != "report"}
        details1["p2_headless"] = slim_node(p2_info)

        # Wait for Host disconnect cleanup before switching
        time.sleep(1.5)
        scenarios.append({
            "scenario": "c3-1-join-api-and-dx11-play",
            "pass": len(r1) == 0,
            "abort": False,
            "failure_reasons": r1,
            "details": details1,
        })
        print(f"  [c3-1] Result: {'PASS' if not r1 else 'FAIL'} {r1}", flush=True)

        # --- Case 2: c3-2-windowed-dx11-natural-settlement ---
        s2_dir = os.path.join(run_dir, "c3-2-windowed-dx11-natural-settlement")
        os.makedirs(s2_dir, exist_ok=True)
        r2 = []
        details2 = {}

        print("  [c3-2] Switching to b3_poland_settle_timelimit.blk (exit_on_settle_sec=10)...", flush=True)
        code_sw, sw_res = api_call(
            base_url, "POST", "/api/match/switch", token=api_token,
            body={
                "mission": "b3_poland_settle_timelimit.blk",
                "exit_on_settle_sec": 10,
                "room_key": room_key,
                "auto_rotate": False,
                "wait_ready": True,
                "wait_ready_timeout_sec": 55.0,
            },
            timeout=80.0,
        )
        if code_sw != 200 or sw_res.get("state") != "RUNNING" or not sw_res.get("active_match"):
            r2.append(f"match_switch_failed(code={code_sw},res={sw_res})")
            scenarios.append({"scenario": "c3-2-windowed-dx11-natural-settlement", "pass": False, "abort": True, "failure_reasons": r2})
            return scenarios, True

        host1_info = inspect_host_node(host1_rt)
        details1["host1"] = slim_node(host1_info)
        if not host1_info["node_pass"]:
            scenarios[0]["failure_reasons"].extend([f"host1:{x}" for x in host1_info["failure_reasons"]])
            scenarios[0]["pass"] = False

        host2_rt = sw_res["active_match"]["runtime_dir"]
        details2["session_id"] = sw_res["active_match"]["session_id"]

        p1b_rt = os.path.join(s2_dir, "peer1-dx11")
        p2b_rt = os.path.join(s2_dir, "peer2-headless")
        print("  [c3-2] Launching DX11 windowed Peer (WinSettle) & headless Peer (HeadlessSettle)...", flush=True)
        p1b_proc, p1b_out, p1b_err = start_peer_via_join_ps1(
            base_url, "WinSettle", room_key, p1b_rt, headless=False, resolution="800x600", quality="low", timeout_sec=115
        )
        p2b_proc, p2b_out, p2b_err = start_peer_via_join_ps1(
            base_url, "HeadlessSettle", room_key, p2b_rt, headless=True, timeout_sec=115, exit_on_settle_sec=3
        )

        ok_sp2, _ = wait_players_spawned(base_url, api_token, ["WinSettle", "HeadlessSettle"], timeout_sec=75.0)
        details2["players_ready"] = ok_sp2
        if not ok_sp2:
            r2.append("c3_2_players_spawn_timeout")

        print("  [c3-2] Arming pre-compiled burst screenshot watcher on PASSTHROUGH setQuitToDebriefing...", flush=True)
        p1b_pid = None
        pid_dl = time.monotonic() + 10.0
        while time.monotonic() < pid_dl:
            p1b_pid = parse_child_pid_from_stdout(p1b_rt + ".stdout.txt")
            if p1b_pid:
                break
            time.sleep(0.25)

        p1b_log = os.path.join(p1b_rt, "headless.log")
        trans_paths = [os.path.join(run_dir, f"c3_dx11_transition_{i}.png") for i in range(4)]
        trans_shots = capture_dx11_burst(
            p1b_pid,
            trans_paths,
            trigger_log=p1b_log,
            trigger_needle="PASSTHROUGH setQuitToDebriefing",
            trigger_timeout_sec=95.0,
            initial_delay_ms=250,
            interval_ms=350,
        )
        t_settled = time.monotonic()
        details2["screenshot_transitions"] = trans_shots
        if len(trans_shots) != 4:
            r2.append(f"transition_burst_incomplete(got={len(trans_shots)})")
        else:
            for idx, ts_res in enumerate(trans_shots):
                print(
                    f"  [c3-2] Transition shot {idx} (+{ts_res.get('elapsed_ms')}ms): "
                    f"ok={ts_res.get('ok')} src={ts_res.get('source')} bytes={ts_res.get('size_bytes')}",
                    flush=True,
                )
                if not ts_res.get("ok") or int(ts_res.get("size_bytes", 0)) <= 10240:
                    r2.append(f"screenshot_transition_{idx}_invalid({ts_res})")
                if ts_res.get("source") not in ("window", "window_dagor_class"):
                    r2.append(f"screenshot_transition_{idx}_not_window({ts_res.get('source')})")

        settled_seen = False
        sc, sdata = api_call(base_url, "GET", "/api/status", token=api_token)
        if sc == 200:
            am = sdata.get("active_match") or {}
            if am.get("settled_mission_status") in (2, 3) and int(am.get("mp_result_broadcasts", 0)) >= 1:
                settled_seen = True
                details2["settle_status_snapshot"] = {
                    "mission_time": am.get("mission_time"),
                    "settled_mission_status": am.get("settled_mission_status"),
                    "mp_result_broadcasts": am.get("mp_result_broadcasts"),
                    "team1_tickets": am.get("team1_tickets"),
                    "team2_tickets": am.get("team2_tickets"),
                }
        if not settled_seen:
            settle_deadline = time.monotonic() + 10.0
            last_status = None
            while time.monotonic() < settle_deadline:
                sc, sdata = api_call(base_url, "GET", "/api/status", token=api_token)
                if sc == 200:
                    last_status = sdata
                    am = sdata.get("active_match") or {}
                    if am.get("settled_mission_status") in (2, 3) and int(am.get("mp_result_broadcasts", 0)) >= 1:
                        settled_seen = True
                        details2["settle_status_snapshot"] = {
                            "mission_time": am.get("mission_time"),
                            "settled_mission_status": am.get("settled_mission_status"),
                            "mp_result_broadcasts": am.get("mp_result_broadcasts"),
                            "team1_tickets": am.get("team1_tickets"),
                            "team2_tickets": am.get("team2_tickets"),
                        }
                        break
                time.sleep(0.25)
        if not settled_seen:
            r2.append("natural_settlement_timeout")

        time.sleep(3.2)
        shot2_path = os.path.join(run_dir, "c3_dx11_debriefing.png")
        shot2 = capture_dx11_screenshot(p1b_pid, shot2_path)
        details2["screenshot_debriefing"] = shot2
        print(f"  [c3-2] Screenshot debriefing: ok={shot2.get('ok')} src={shot2.get('source')} bytes={shot2.get('size_bytes')}", flush=True)
        if not shot2.get("ok") or int(shot2.get("size_bytes", 0)) <= 10240:
            r2.append(f"screenshot_debriefing_invalid({shot2})")
        if shot2.get("source") not in ("window", "window_dagor_class"):
            r2.append(f"screenshot_debriefing_not_window({shot2.get('source')})")

        # Wait for Host auto-exit (exit_on_settle_sec=10)
        host_exit_deadline = time.monotonic() + 25.0
        while time.monotonic() < host_exit_deadline:
            sc, sdata = api_call(base_url, "GET", "/api/status", token=api_token)
            if sc == 200 and sdata.get("state") == "IDLE":
                break
            time.sleep(0.5)

        # Wait briefly for Peers to exit via PEER_HOST_LOST / auto-exit, else stop gracefully
        try:
            p1b_proc.wait(timeout=12.0)
        except subprocess.TimeoutExpired:
            write_stop_flag(p1b_rt)
        try:
            p2b_proc.wait(timeout=6.0)
        except subprocess.TimeoutExpired:
            write_stop_flag(p2b_rt)

        wait_proc_finish(p1b_proc, p1b_out, p1b_err, timeout_sec=25.0)
        wait_proc_finish(p2b_proc, p2b_out, p2b_err, timeout_sec=25.0)

        host2_info = inspect_host_node(host2_rt)
        p1b_info = inspect_windowed_peer(p1b_rt)
        p2b_info = a51.inspect_node(p2b_rt, "peer", "none")
        p2b_ms = (p2b_info.get("report") or {}).get("milestones", {})
        p1b_clog_chk = check_dx11_clog_transition_errors(p1b_rt)
        details2["p1b_clog_transition_check"] = p1b_clog_chk
        print(f"  [c3-2] Clog transition check: {p1b_clog_chk}", flush=True)
        if not p1b_clog_chk["ok"]:
            r2.append(f"p1b_clog_transition_errors({p1b_clog_chk})")

        details2["host2"] = slim_node(host2_info)
        details2["p1_dx11"] = {k: v for k, v in p1b_info.items() if k != "report"}
        details2["p2_headless"] = slim_node(p2b_info)

        h2_ms = (host2_info.get("report") or {}).get("milestones", {})
        if not host2_info["node_pass"]:
            r2.extend([f"host2:{x}" for x in host2_info["failure_reasons"]])
        if int(h2_ms.get("settled_mission_status", 0)) not in (2, 3):
            r2.append(f"host2_settled_status={h2_ms.get('settled_mission_status')}")
        if int(h2_ms.get("mp_result_broadcasts", 0)) < 1:
            r2.append(f"host2_mp_result_broadcasts={h2_ms.get('mp_result_broadcasts')}")

        if not p1b_info["node_pass"]:
            r2.extend([f"p1b:{x}" for x in p1b_info["failure_reasons"]])
        if p1b_info["settled_mission_status"] not in (2, 3):
            r2.append(f"p1b_settled_status={p1b_info['settled_mission_status']}")
        if p1b_info["quit_to_debriefing_passed"] < 1:
            r2.append(f"p1b_quit_to_debriefing_passed={p1b_info['quit_to_debriefing_passed']}")
        if p1b_info["quit_to_debriefing_suppressed"] != 0:
            r2.append(f"p1b_quit_to_debriefing_suppressed={p1b_info['quit_to_debriefing_suppressed']}")

        if not p2b_info["node_pass"]:
            r2.extend([f"p2b:{x}" for x in p2b_info["failure_reasons"]])
        if int(p2b_ms.get("settled_mission_status", 0)) not in (2, 3):
            r2.append(f"p2b_settled_status={p2b_ms.get('settled_mission_status')}")
        if int(p2b_ms.get("quit_to_debriefing_suppressed", 0)) < 1:
            r2.append(f"p2b_quit_to_debriefing_suppressed={p2b_ms.get('quit_to_debriefing_suppressed')}")

        scenarios.append({
            "scenario": "c3-2-windowed-dx11-natural-settlement",
            "pass": len(r2) == 0,
            "abort": False,
            "failure_reasons": r2,
            "details": details2,
        })
        print(f"  [c3-2] Result: {'PASS' if not r2 else 'FAIL'} {r2}", flush=True)

    finally:
        try:
            api_call(base_url, "POST", "/api/match/stop", token=api_token, body={"wait_sec": 8.0}, timeout=15.0)
        except Exception:
            pass
        daemon_proc.terminate()
        try:
            daemon_proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            daemon_proc.kill()
            daemon_proc.wait(timeout=5.0)
        try:
            d_out.close()
            d_err.close()
        except Exception:
            pass

    return scenarios, aborted


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lan-ip", default="10.149.172.5")
    parser.add_argument("--port", type=int, default=20010)
    parser.add_argument("--api-port", type=int, default=18182)
    parser.add_argument("--api-token", default="c3-admin")
    parser.add_argument("--room-key", default="c3pass")
    args = parser.parse_args()

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(REPO_ROOT, "runtime", "c3-runs", f"c3-{ts}")
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== C3 Client Join & DX11 Settlement Suite: {run_dir} ===", flush=True)

    # Pre-check 1: GUI smoke test
    gui_proc = subprocess.run(
        [sys.executable, "-m", "control.client_join", "--gui-smoke-test"],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=15,
    )
    gui_smoke_ok = (gui_proc.returncode == 0 and '"gui_smoke_test": true' in gui_proc.stdout.lower())
    print(f"  [pre] GUI smoke test: ok={gui_smoke_ok} rc={gui_proc.returncode}", flush=True)

    # Pre-check 2: Baseline snapshot
    env_before = a51.capture_env_snapshot()

    scenarios, aborted = run_c3_suite(run_dir, args.lan_ip, args.port, args.api_port, args.api_token, args.room_key)

    # Post-check 1: UDP port cleanup
    cl_rc, cleanup_data, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-post.json"))
    cleanup_ok = (cl_rc == 0 and bool((cleanup_data or {}).get("cleanup_pass", False)))

    # Post-check 2: Environment diff
    env_after = a51.capture_env_snapshot()
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    env_pass = bool(env_diff.get("env_check_pass", False))

    all_pass = (
        gui_smoke_ok
        and not aborted
        and cleanup_ok
        and env_pass
        and all(s.get("pass") for s in scenarios)
    )
    summary = {
        "suite": "C3",
        "run_dir": run_dir,
        "verdict": "PASS" if all_pass else "FAIL",
        "gui_smoke_ok": gui_smoke_ok,
        "gui_smoke_stdout": gui_proc.stdout.strip(),
        "gui_smoke_stderr": gui_proc.stderr.strip(),
        "cleanup_pass": cleanup_ok,
        "cleanup": cleanup_data,
        "env_check_pass": env_pass,
        "env_diff": env_diff,
        "scenarios": scenarios,
    }
    sum_path = os.path.join(run_dir, "run_summary.json")
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"=== C3 Verdict: {summary['verdict']} -> {sum_path} ===", flush=True)
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
