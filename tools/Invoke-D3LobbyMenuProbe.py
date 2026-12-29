"""Quick probe: dismiss spotlight overlays, click '战斗' menu, capture dropdown & Custom Battles list."""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def http_json(url: str, *, timeout: float = 2.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_lobby_ready(timeout_sec: float = 12.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            d = http_json("http://127.0.0.1:43173/health", timeout=1.0)
            if d.get("ok"):
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("lobby_server not ready")


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinCapM {
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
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
[WinCapM]::SetProcessDPIAware() | Out-Null
$rect = [WinCapM]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
Start-Sleep -Milliseconds 150
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
"""
    sp = out_path.parent / "_cap_m.ps1"
    sp.write_text(ps, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sp),
             "-TargetPid", str(target_pid), "-OutPath", str(out_path)],
            capture_output=True, text=True, timeout=15,
        )
        return proc.returncode == 0 and out_path.exists()
    finally:
        try:
            sp.unlink()
        except OSError:
            pass


def click_rel(target_pid: int, rel_x: float, rel_y: float) -> None:
    ps = r"""
param([int]$TargetPid, [double]$RelX, [double]$RelY)
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinClickM {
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
[WinClickM]::SetProcessDPIAware() | Out-Null
$rect = [WinClickM]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 120
[WinClickM]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 60
[WinClickM]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 50
[WinClickM]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
"""
    sp = REPO_ROOT / "runtime" / "_click_m.ps1"
    sp.write_text(ps, encoding="utf-8")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sp),
             "-TargetPid", str(target_pid), "-RelX", str(rel_x), "-RelY", str(rel_y)],
            capture_output=True, text=True, timeout=15,
        )
    finally:
        try:
            sp.unlink()
        except OSError:
            pass


def press_key(target_pid: int, vk: int, hold_ms: int = 80) -> None:
    ps = r"""
param([int]$TargetPid, [int]$Vk, [int]$HoldMs)
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinKeyM {
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [StructLayout(LayoutKind.Sequential)] public struct INPUT { public uint type; public INPUTUNION u; }
    [StructLayout(LayoutKind.Explicit)] public struct INPUTUNION { [FieldOffset(0)] public KEYBDINPUT ki; [FieldOffset(0)] public MOUSEINPUT mi; }
    [StructLayout(LayoutKind.Sequential)] public struct KEYBDINPUT { public ushort wVk; public ushort wScan; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Sequential)] public struct MOUSEINPUT { public int dx; public int dy; public uint mouseData; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern uint MapVirtualKeyW(uint uCode, uint uMapType);
    [DllImport("user32.dll")] public static extern uint SendInput(uint nInputs, INPUT[] pInputs, int cbSize);
    public static void FocusAndSend(uint targetPid, ushort vk, int holdMs) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((h, l) => {
            uint wp = 0; GetWindowThreadProcessId(h, out wp);
            if (wp == targetPid && IsWindowVisible(h)) { found = h; return false; }
            return true;
        }, IntPtr.Zero);
        if (found != IntPtr.Zero) SetForegroundWindow(found);
        System.Threading.Thread.Sleep(80);
        ushort scan = (ushort)MapVirtualKeyW(vk, 0);
        INPUT[] down = new INPUT[1];
        down[0].type = 1; down[0].u.ki.wScan = scan; down[0].u.ki.dwFlags = 0x0008;
        SendInput(1, down, Marshal.SizeOf(typeof(INPUT)));
        System.Threading.Thread.Sleep(holdMs);
        INPUT[] up = new INPUT[1];
        up[0].type = 1; up[0].u.ki.wScan = scan; up[0].u.ki.dwFlags = 0x0008 | 0x0002;
        SendInput(1, up, Marshal.SizeOf(typeof(INPUT)));
    }
}
"@
[WinKeyM]::FocusAndSend([uint32]$TargetPid, [uint16]$Vk, $HoldMs)
"""
    sp = REPO_ROOT / "runtime" / "_key_m.ps1"
    sp.write_text(ps, encoding="utf-8")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sp),
             "-TargetPid", str(target_pid), "-Vk", str(vk), "-HoldMs", str(hold_ms)],
            capture_output=True, text=True, timeout=15,
        )
    finally:
        try:
            sp.unlink()
        except OSError:
            pass


def main() -> int:
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO_ROOT / "runtime" / "d3-runs" / f"d3-menu-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    stop_file = lobby_rt / "stop.flag"
    for p in (run_dir, lobby_rt, client_rt):
        p.mkdir(parents=True, exist_ok=True)

    lobby_fh = (run_dir / "lobby_stdout.txt").open("wb")
    client_fh = (run_dir / "client_stdout.txt").open("wb")
    lobby_proc = None
    client_proc = None
    try:
        lobby_proc = subprocess.Popen(
            [
                sys.executable, "-u", str(REPO_ROOT / "lobby" / "lobby_server.py"),
                "--runtime-dir", str(lobby_rt),
                "--db", str(lobby_rt / "wt_lobby.sqlite3"),
                "--stop-file", str(stop_file),
            ],
            cwd=str(REPO_ROOT),
            stdout=lobby_fh,
            stderr=subprocess.STDOUT,
        )
        wait_lobby_ready()
        client_proc = subprocess.Popen(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(REPO_ROOT / "tools" / "Start-LobbyClient.ps1"),
                "-ServerIp", "127.0.0.1",
                "-PubCfgPort", "43173",
                "-Resolution", "1280x720",
                "-Quality", "low",
                "-NoSound",
                "-TimeoutSec", "90",
                "-RuntimeDir", str(client_rt),
            ],
            cwd=str(REPO_ROOT),
            stdout=client_fh,
            stderr=subprocess.STDOUT,
        )
        child_pid = None
        t0 = time.monotonic()
        login_clicked = False
        hangar_t = None
        done = False
        while client_proc.poll() is None:
            el = time.monotonic() - t0
            if child_pid is None and (run_dir / "client_stdout.txt").exists():
                m = re.search(r"Child PID=(\d+)", (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace"))
                if m:
                    child_pid = int(m.group(1))
            st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
            if child_pid and el >= 31.0 and not login_clicked:
                login_clicked = True
                click_rel(child_pid, 0.21, 0.59)
            if child_pid and st.get("mgate_logins", 0) >= 1 and hangar_t is None:
                hangar_t = time.monotonic()
            if hangar_t is not None and not done and (time.monotonic() - hangar_t) >= 20.0:
                done = True
                # 1. Dismiss decals popup ("显示其他玩家载具的贴花" -> 拒绝/开启/X)
                click_rel(child_pid, 0.71, 0.19)
                time.sleep(1.0)
                capture_window_png(child_pid, run_dir / "d3_hangar_ready.png")
                # 2. Click "战斗" at top-left
                click_rel(child_pid, 0.068, 0.088)
                time.sleep(1.0)
                capture_window_png(child_pid, run_dir / "d3_battles_dropdown.png")
                # 3. Click "自定义战斗" (probe row y=0.22 inside Battles dropdown)
                click_rel(child_pid, 0.11, 0.22)
                time.sleep(2.0)
                capture_window_png(child_pid, run_dir / "d3_after_dropdown_click.png")
                print(f"[MenuProbe] captured all screenshots in {run_dir}", flush=True)
                (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")
            time.sleep(0.5)
        client_proc.wait(timeout=15)
    finally:
        if client_proc and client_proc.poll() is None:
            client_proc.kill()
        if lobby_proc and lobby_proc.poll() is None:
            stop_file.write_text("stop\n", encoding="utf-8")
            try:
                lobby_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                lobby_proc.kill()
        lobby_fh.close()
        client_fh.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
