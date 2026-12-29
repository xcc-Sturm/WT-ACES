"""Phase D1 live verification: Zero-disk-modify War Thunder aces.exe 2.63.0.47 -> local lobby_server.py.

Checks:
  1. Unmodified E:\\WTX\\* and Windows hosts file SHA-256 unchanged before/after.
  2. Unified lobby_server.py serves /public-configs/production/network.blk, HTTPS /login.php, /char, TCP mgate :7853.
  3. In-process hooks: RSA DER+PEM patched, DNS redirected, vanilla VROMFS redirected, ca-bundle redirected, config.blk redirected.
  4. Captures DX11 window screenshot(s) and inspects decoded .clog for errors.
  5. Clean shutdown: 0 remaining aces.exe, ports 443/43173/7853 released.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WTX_EXE = Path(r"D:\Program Files (x86)\WarThunder\win64\aces.exe")
PROTECTED_FILES = [
    WTX_EXE,
    Path(r"D:\Program Files (x86)\WarThunder\config.blk"),
    Path(r"D:\Program Files (x86)\WarThunder\ca-bundle.crt"),
    Path(r"D:\Program Files (x86)\WarThunder\gui.vromfs.bin"),
    Path(r"D:\Program Files (x86)\WarThunder\game.vromfs.bin"),
    Path(r"D:\Program Files (x86)\WarThunder\char.vromfs.bin"),
    Path(r"C:\Windows\System32\drivers\etc\hosts"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def count_aces_processes() -> int:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "@(Get-Process -Name 'aces' -ErrorAction SilentlyContinue).Count"],
        capture_output=True, text=True, timeout=10,
    )
    try:
        return int((proc.stdout or "0").strip())
    except ValueError:
        return -1


def http_get_json(url: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            if r.status == 200:
                return json.loads(r.read().decode("utf-8"))
    except Exception:
        pass
    return None


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinCapD1 {
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Auto)] public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    public static int[] FindRect(uint targetPid) {
        int bestArea = 0;
        int[] best = null;
        IntPtr bestHwnd = IntPtr.Zero;
        StringBuilder sb = new StringBuilder(64);
        EnumWindows((h, l) => {
            uint wp = 0;
            GetWindowThreadProcessId(h, out wp);
            if ((wp == targetPid || targetPid == 0) && IsWindowVisible(h)) {
                sb.Clear();
                GetClassName(h, sb, sb.Capacity);
                if (wp == targetPid || sb.ToString() == "DagorWClass") {
                    RECT r;
                    if (GetWindowRect(h, out r)) {
                        int w = r.Right - r.Left;
                        int ht = r.Bottom - r.Top;
                        if (w >= 200 && ht >= 150 && w * ht > bestArea) {
                            bestArea = w * ht;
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
[WinCapD1]::SetProcessDPIAware() | Out-Null
$rect = [WinCapD1]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) {
    $rect = [WinCapD1]::FindRect([uint32]0)
}
if ($null -eq $rect) {
    Write-Output "NO_WINDOW"
    exit 2
}
Start-Sleep -Milliseconds 150
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("OK {0}x{1}" -f $rect[2], $rect[3])
"""
    script_path = out_path.parent / "_cap_tmp.ps1"
    script_path.write_text(ps, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path),
             "-TargetPid", str(target_pid), "-OutPath", str(out_path)],
            capture_output=True, text=True, timeout=15,
        )
        return proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 1000
    finally:
        try:
            script_path.unlink()
        except OSError:
            pass


def click_window_rel(target_pid: int, rel_x: float, rel_y: float) -> bool:
    ps = r"""
param([int]$TargetPid, [double]$RelX, [double]$RelY)
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinClickD1 {
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    public static int[] FindRect(uint targetPid) {
        int bestArea = 0; int[] best = null; IntPtr bestHwnd = IntPtr.Zero;
        EnumWindows((h, l) => {
            uint wp = 0; GetWindowThreadProcessId(h, out wp);
            if (wp == targetPid && IsWindowVisible(h)) {
                RECT r;
                if (GetWindowRect(h, out r)) {
                    int w = r.Right - r.Left, ht = r.Bottom - r.Top;
                    if (w >= 400 && ht >= 300 && w * ht > bestArea) {
                        bestArea = w * ht; best = new int[] { r.Left, r.Top, w, ht }; bestHwnd = h;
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
[WinClickD1]::SetProcessDPIAware() | Out-Null
$rect = [WinClickD1]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 200
[WinClickD1]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 100
[WinClickD1]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 60
[WinClickD1]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
Write-Output ("CLICKED {0},{1} in {2}x{3}" -f $cx, $cy, $rect[2], $rect[3])
"""
    script_path = REPO_ROOT / "runtime" / "_click_tmp.ps1"
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(ps, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path),
             "-TargetPid", str(target_pid), "-RelX", str(rel_x), "-RelY", str(rel_y)],
            capture_output=True, text=True, timeout=15,
        )
        print(f"[D1] click({rel_x:.2f},{rel_y:.2f}) rc={proc.returncode} out={(proc.stdout or '').strip()}", flush=True)
        return proc.returncode == 0
    finally:
        try:
            script_path.unlink()
        except OSError:
            pass


def click_login_button(target_pid: int) -> bool:
    return click_window_rel(target_pid, 0.21, 0.59)


def decode_clog(clog_path: Path) -> str:
    with WTX_EXE.open("rb") as f:
        f.seek(0x3C)
        pe_off = struct.unpack("<I", f.read(4))[0]
        f.seek(pe_off + 6)
        n_sec = struct.unpack("<H", f.read(2))[0]
        f.seek(pe_off + 20)
        opt_sz = struct.unpack("<H", f.read(2))[0]
        sec_off = pe_off + 24 + opt_sz
        key = None
        for i in range(n_sec):
            f.seek(sec_off + i * 40)
            hdr = f.read(40)
            va, rs, rp = struct.unpack("<III", hdr[12:24])
            if va <= 0x72B5700 < va + rs:
                f.seek(rp + (0x72B5700 - va))
                key = f.read(128)
                break
    if not key:
        return ""
    raw = clog_path.read_bytes()
    return bytes(b ^ key[i & 127] for i, b in enumerate(raw)).decode("utf-8", "replace")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-sec", type=int, default=65)
    parser.add_argument("--auto-login", action="store_true")
    parser.add_argument("--no-auto-submit", action="store_true")
    args = parser.parse_args()

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO_ROOT / "runtime" / "d1-runs" / f"d1-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    run_dir.mkdir(parents=True, exist_ok=True)
    lobby_rt.mkdir(parents=True, exist_ok=True)
    client_rt.mkdir(parents=True, exist_ok=True)

    pre_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    stop_lobby = lobby_rt / "stop.flag"
    lobby_stdout_path = run_dir / "lobby_stdout.txt"
    client_stdout_path = run_dir / "client_stdout.txt"

    lobby_fh = lobby_stdout_path.open("wb")
    client_fh = client_stdout_path.open("wb")
    lobby_proc = None
    client_proc = None
    shots: list[str] = []

    try:
        # 1. Start unified lobby server
        lobby_proc = subprocess.Popen(
            [
                sys.executable, "-u", str(REPO_ROOT / "lobby" / "lobby_server.py"),
                "--runtime-dir", str(lobby_rt),
                "--stop-file", str(stop_lobby),
            ],
            cwd=str(REPO_ROOT),
            stdout=lobby_fh,
            stderr=subprocess.STDOUT,
        )
        health = None
        for _ in range(40):
            health = http_get_json("http://127.0.0.1:43173/health", timeout=1.0)
            if health and health.get("ok"):
                break
            time.sleep(0.2)
        if not health or not health.get("ok"):
            raise RuntimeError("lobby_server.py failed to start on :43173")
        print(f"[D1] lobby_server READY: {health}", flush=True)

        # 2. Start zero-disk-modify lobby client
        ps_cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(REPO_ROOT / "tools" / "Start-LobbyClient.ps1"),
            "-ServerIp", "127.0.0.1",
            "-PubCfgPort", "43173",
            "-Resolution", "1280x720",
            "-Quality", "low",
            "-NoSound",
            "-TimeoutSec", str(args.timeout_sec),
            "-RuntimeDir", str(client_rt),
        ]
        if args.auto_login:
            ps_cmd.append("-AutoLogin")
        client_proc = subprocess.Popen(ps_cmd, cwd=str(REPO_ROOT), stdout=client_fh, stderr=subprocess.STDOUT)

        child_pid = None
        t0 = time.monotonic()
        shot_login = False
        login_clicked = False
        shot_hangar = False
        hangar_wait_start = None
        last_status = None
        last_print = 0.0

        while client_proc.poll() is None:
            elapsed = time.monotonic() - t0
            if child_pid is None and client_stdout_path.exists():
                txt = client_stdout_path.read_text(encoding="utf-8", errors="replace")
                m = re.search(r"Child PID=(\d+)", txt)
                if m:
                    child_pid = int(m.group(1))
                    print(f"[D1] client Child PID={child_pid}", flush=True)

            st = http_get_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
            if st:
                last_status = st
            if elapsed - last_print >= 3.0 and st:
                last_print = elapsed
                print(
                    f"[D1 +{elapsed:4.1f}s] pubcfg={st['pubcfg_hits']} login={st['login_ok_count']} "
                    f"char={st['char_total_hits']} mgate_acc={st['mgate_accepts']} "
                    f"mgate_log={st['mgate_logins']} rpcs={len(st['mgate_rpc_counts'])}",
                    flush=True,
                )

            if child_pid and elapsed >= 31.0 and not shot_login:
                shot_login = True
                p1 = run_dir / "d1_login.png"
                if capture_window_png(child_pid, p1):
                    shots.append(str(p1))
                    print(f"[D1] captured {p1.name}", flush=True)
                if not args.no_auto_submit and (not st or st.get("login_ok_count", 0) == 0):
                    ok_click = click_login_button(child_pid)
                    login_clicked = True
                    print(f"[D1] clicked login button -> {ok_click}", flush=True)

            if child_pid and login_clicked and elapsed >= 38.0 and st and st.get("login_ok_count", 0) == 0:
                # One retry click in case window focus needed an extra moment
                login_clicked = False
                ok_click = click_login_button(child_pid)
                print(f"[D1] retry clicked login button -> {ok_click}", flush=True)

            if child_pid and st and st.get("mgate_logins", 0) >= 1 and len(st.get("mgate_rpc_counts", {})) >= 2 and not shot_hangar:
                if hangar_wait_start is None:
                    hangar_wait_start = time.monotonic()
                    print(f"[D1] mgate login + RPCs detected! waiting 18s for 3D hangar to finish rendering...", flush=True)
                elif (time.monotonic() - hangar_wait_start) >= 18.0:
                    # Dismiss first-run UI scale popup ("确定") before capturing crisp hangar shot
                    click_window_rel(child_pid, 0.50, 0.51)
                    time.sleep(1.5)
                    shot_hangar = True
                    p3 = run_dir / "d1_hangar.png"
                    if capture_window_png(child_pid, p3):
                        shots.append(str(p3))
                        print(f"[D1] captured {p3.name}", flush=True)
                    (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")

            time.sleep(0.5)

        client_proc.wait(timeout=15)
        print(f"[D1] client exited rc={client_proc.returncode}", flush=True)

    finally:
        if client_proc and client_proc.poll() is None:
            client_proc.kill()
        if lobby_proc and lobby_proc.poll() is None:
            stop_lobby.write_text("stop\n", encoding="utf-8")
            try:
                lobby_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                lobby_proc.kill()
        lobby_fh.close()
        client_fh.close()

    time.sleep(1.0)
    post_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    env_unchanged = (pre_hashes == post_hashes)
    changed_files = [k for k in pre_hashes if pre_hashes.get(k) != post_hashes.get(k)]

    report_path = client_rt / "a1-probe-report.json"
    probe_report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    ms = probe_report.get("milestones", {})

    # Decode .clog and extract key events / errors
    clogs = sorted((client_rt / "game_logs").glob("*.clog")) if (client_rt / "game_logs").is_dir() else []
    clog_summary = {"found": False, "path": None, "wtx_local_play_errors": -1, "tls_errors": 0, "hangar_hits": 0, "key_lines": []}
    if clogs:
        cp = clogs[-1]
        text = decode_clog(cp)
        lines = text.splitlines()
        wtx_errs = [l for l in lines if "Ordinary local play" in l or "offline/local-play.blk" in l]
        tls_errs = [l for l in lines if any(k in l for k in ("SSL certificate", "CURLE_SSL", "peer certificate", "certificate verify failed", "SEC_E_"))]
        hangar_hits = [l for l in lines if any(k in l for k in ("hangar", "MainMenu", "HANGAR_LOADED", "PROFILE_RECEIVED", "showHangar"))]
        net_lines = [l for l in lines if any(k in l for k in ("pubcfg", "network.blk", "login.php", "auth", "mgate", "matching", "char", "Error", "[E]", "SQRL AN ERROR", "GuiManager: load handler", "LOGIN_STATE"))]
        clog_summary = {
            "found": True,
            "path": str(cp),
            "total_lines": len(lines),
            "wtx_local_play_errors": len(wtx_errs),
            "tls_errors": len(tls_errs),
            "hangar_hits": len(hangar_hits),
            "tls_error_samples": tls_errs[:10],
            "wtx_error_samples": wtx_errs[:10],
            "key_lines": [l[:200] for l in net_lines[:100]],
        }
        (run_dir / "clog_key_lines.txt").write_text("\n".join(clog_summary["key_lines"]), encoding="utf-8")

    rem_aces = count_aces_processes()
    ports_free = {str(p): (not port_in_use(p)) for p in (443, 43173, 7853)}

    summary = {
        "run_dir": str(run_dir),
        "timestamp": ts,
        "env_unchanged": env_unchanged,
        "changed_files": changed_files,
        "remaining_aces_count": rem_aces,
        "ports_free": ports_free,
        "screenshots": shots,
        "lobby_status": last_status,
        "client_milestones": {
            "dns_redirects": ms.get("dns_redirects", 0),
            "lobby_vrom_redirects": ms.get("lobby_vrom_redirects", 0),
            "ca_bundle_redirects": ms.get("ca_bundle_redirects", 0),
            "config_blk_redirects": ms.get("config_blk_redirects", 0),
            "rsa_der_patched": ms.get("rsa_der_patched", 0),
            "rsa_pem_patched": ms.get("rsa_pem_patched", 0),
            "act_scene_ticks": ms.get("act_scene_ticks", 0),
            "exception_count": ms.get("exception_count", -1),
            "last_exception_rva": ms.get("last_exception_rva", "0x0"),
        },
        "clog": {k: v for k, v in clog_summary.items() if k != "key_lines"},
        "d1_checks": {
            "env_unchanged": env_unchanged,
            "cleanup_pass": (rem_aces == 0 and all(ports_free.values())),
            "rsa_patched": (ms.get("rsa_der_patched", 0) == 1 and ms.get("rsa_pem_patched", 0) == 1),
            "vanilla_vrom_redirected": ms.get("lobby_vrom_redirects", 0) >= 3,
            "config_blk_redirected": ms.get("config_blk_redirects", 0) >= 1,
            "pubcfg_fetched": (last_status or {}).get("pubcfg_hits", 0) >= 1,
            "zero_wtx_local_play_errors": clog_summary.get("wtx_local_play_errors", -1) == 0,
            "zero_tls_errors": clog_summary.get("tls_errors", -1) == 0,
            "zero_exceptions": ms.get("exception_count", -1) == 0,
            "login_ok": (last_status or {}).get("login_ok_count", 0) >= 1,
            "mgate_login_ok": (last_status or {}).get("mgate_logins", 0) >= 1,
        },
    }
    summary["overall_pass"] = all(summary["d1_checks"].values())
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== D1 RUN SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
