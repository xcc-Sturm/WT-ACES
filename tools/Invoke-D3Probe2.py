"""Phase D3 Probe 2:
  1. Verify ROLE_HOST --respawn-mode with 0x40000 cleared sends peer into pstate=6 (IN_RESPAWN)
     instead of jumping 4->7 into dummy_plane, and capture peer/host logs + HOST_RESPAWN_RX.
  2. Launch real ROLE_LOBBY client, dismiss first-run popups, capture crisp d3_hangar_clean.png
     (showing D2 SL/GE & unlocked crews) and click top-left '战斗' menu to capture d3_battles_menu.png.
"""
from __future__ import annotations

import base64
import datetime as dt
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

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lobby.gateway.stream import (
    ENCRYPTED_HEADER,
    PREFIX_EVENT,
    EncryptedFrame,
    build_login_frame,
    decode_rpc_message,
    decrypt_encrypted_frame,
    encode_rpc_message,
    encrypt_payload_frame,
)

WTX_EXE = Path(r"D:\Program Files (x86)\WarThunder\win64\aces.exe")
RSA_PUB_PEM = REPO_ROOT / "lobby" / "data" / "certs" / "test-rsa-public.pem"


def http_json(url: str, *, method: str = "GET", payload: dict | None = None, timeout: float = 5.0) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def wait_lobby_ready(timeout_sec: float = 12.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            code, data = http_json("http://127.0.0.1:43173/health", timeout=1.0)
            if code == 200 and data.get("ok"):
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("lobby_server.py not ready")


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinCapD32 {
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
[WinCapD32]::SetProcessDPIAware() | Out-Null
$rect = [WinCapD32]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
Start-Sleep -Milliseconds 150
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
"""
    sp = out_path.parent / "_cap_d32.ps1"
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
public static class WinClickD32 {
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
[WinClickD32]::SetProcessDPIAware() | Out-Null
$rect = [WinClickD32]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 120
[WinClickD32]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 80
[WinClickD32]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 60
[WinClickD32]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
"""
    sp = REPO_ROOT / "runtime" / "_click_d32.ps1"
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


class MgateProbeClient:
    def __init__(self, host: str, port: int, user_id: int, nick: str, chard_token: int) -> None:
        self.sock = socket.create_connection((host, port), timeout=10.0)
        self.sock.settimeout(60.0)
        self.session_key = os.urandom(16)
        self.req_id = 1
        pub_key = serialization.load_pem_public_key(RSA_PUB_PEM.read_bytes())
        key_blob = json.dumps(
            {
                "session_key_evp": base64.b64encode(self.session_key).decode("ascii"),
                "chard_token": str(chard_token),
            }
        ).encode("utf-8")
        enc_key = pub_key.encrypt(key_blob, padding.PKCS1v15())
        login_msg = {
            "type": 52,
            "id": self.req_id,
            "data": {
                "name": "mlogin.login",
                "data": {
                    "protocol": 436,
                    "user_id": str(user_id),
                    "name": nick,
                    "login": base64.b64encode(enc_key).decode("ascii"),
                },
            },
        }
        payload = bytes([PREFIX_EVENT]) + json.dumps(login_msg, separators=(",", ":")).encode("utf-8")
        self.sock.sendall(build_login_frame(0x01, payload))
        _p, resp = self._recv_one()
        if resp.get("error", -1) != 0:
            raise RuntimeError(f"mgate login failed: {resp}")

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("mgate closed")
            buf.extend(chunk)
        return bytes(buf)

    def _recv_one(self) -> tuple[int, dict]:
        hdr = self._recv_exact(ENCRYPTED_HEADER)
        ln = struct.unpack_from("<I", hdr, 0)[0]
        iv = hdr[4:16]
        rest = self._recv_exact(ln)
        pkt = decrypt_encrypted_frame(EncryptedFrame(ln, iv, rest), self.session_key)
        return decode_rpc_message(pkt.payload)

    def call(self, name: str, data: dict) -> tuple[dict, list[dict]]:
        self.req_id += 1
        rid = self.req_id
        msg = {"type": 52, "id": rid, "data": {"name": name, "data": data}}
        self.sock.sendall(encrypt_payload_frame(encode_rpc_message(msg, prefix=PREFIX_EVENT), self.session_key))
        notes: list[dict] = []
        while True:
            _p, obj = self._recv_one()
            if obj.get("type") == 50 and obj.get("id") == rid:
                self.sock.settimeout(0.5)
                try:
                    while True:
                        _p2, o2 = self._recv_one()
                        if o2.get("type") == 49:
                            notes.append(o2)
                except (socket.timeout, TimeoutError):
                    pass
                finally:
                    self.sock.settimeout(60.0)
                return obj, notes
            elif obj.get("type") == 49:
                notes.append(obj)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def main() -> int:
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO_ROOT / "runtime" / "d3-runs" / f"d3-probe2-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    peer_rt = run_dir / "peer-headless"
    db_path = lobby_rt / "wt_lobby.sqlite3"
    stop_file = lobby_rt / "stop.flag"
    for p in (run_dir, lobby_rt, client_rt, peer_rt):
        p.mkdir(parents=True, exist_ok=True)

    lobby_fh = (run_dir / "lobby_stdout.txt").open("wb")
    client_fh = (run_dir / "client_stdout.txt").open("wb")
    peer_fh = (run_dir / "peer_stdout.txt").open("wb")
    lobby_proc = None
    client_proc = None
    peer_proc = None
    mg = None

    try:
        lobby_proc = subprocess.Popen(
            [
                sys.executable, "-u", str(REPO_ROOT / "lobby" / "lobby_server.py"),
                "--runtime-dir", str(lobby_rt),
                "--db", str(db_path),
                "--battle-bind-ip", "127.0.0.1",
                "--battle-advertise-ip", "127.0.0.1",
                "--battle-port", "20010",
                "--stop-file", str(stop_file),
            ],
            cwd=str(REPO_ROOT),
            stdout=lobby_fh,
            stderr=subprocess.STDOUT,
        )
        wait_lobby_ready()

        # Part A: Create custom room on poland_Dom -> auto-launch ROLE_HOST --respawn-mode
        http_json(
            "http://127.0.0.1:43173/api/accounts/register",
            method="POST",
            payload={"login": "hostop@lan.local", "password": "HostOpPass123", "nick": "RoomHostOp"},
        )
        _, login = http_json(
            "http://127.0.0.1:43173/api/accounts/login",
            method="POST",
            payload={"login": "hostop@lan.local", "password": "HostOpPass123"},
        )
        sess = login["session"]
        mg = MgateProbeClient("127.0.0.1", 7853, sess["user_id"], sess["nick"], sess["chard_token"])
        r_cr, _ = mg.call(
            "mrooms.create_room",
            {
                "size": 16,
                "group": "custom-lobby",
                "public": {
                    "title": "D3 Poland Respawn",
                    "cluster": "EU",
                    "mission": {
                        "name": "poland_Dom",
                        "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                    },
                },
            },
        )
        room_id = r_cr["data"]["data"]["roomId"]
        r_st, _ = mg.call("mrooms.start_session", {"roomId": room_id})
        _, bstat = http_json("http://127.0.0.1:43173/api/battle-status")
        host_rt = Path(bstat["runtime_dir"])
        sid = bstat["session_id"]
        rkey = (r_st.get("data") or {}).get("data", {}).get("public", {}).get("room_key", "")
        print(f"[Probe2] Host RUNNING sid={sid} rkey={rkey} rt={host_rt}", flush=True)

        # Quick headless peer check to confirm 0x40000 cleared -> pstate enters 6 (IN_RESPAWN)
        peer_proc = subprocess.Popen(
            [
                str(REPO_ROOT / "build" / "wt_aces_launcher.exe"),
                "--aces", str(WTX_EXE),
                "--role", "peer",
                "--connect-ip", "127.0.0.1",
                "--port", "20010",
                "--session-id", str(sid),
                "--key", rkey,
                "--user-id", "200201",
                "--nick", "RespawnProbe",
                "--runtime", str(peer_rt),
                "--timeout-sec", "38",
            ],
            cwd=str(REPO_ROOT),
            stdout=peer_fh,
            stderr=subprocess.STDOUT,
        )
        peer_proc.wait(timeout=55)
        hl_lines = (host_rt / "headless.log").read_text(encoding="utf-8", errors="replace").splitlines()
        pstate_lines = [l for l in hl_lines if any(k in l for k in ("Host 0x60 assigned", "HOST_PSTATE_CHG", "HOST_RESPAWN_RX"))]
        print("[Probe2] Host pstate/rx lines (headless peer):", flush=True)
        for l in pstate_lines[:35]:
            print(" ", l, flush=True)

        # Part B: Launch real ROLE_LOBBY client -> clean 3D Hangar -> click '战斗' menu
        _, base_st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
        base_mgate_logins = int(base_st.get("mgate_logins", 0))
        base_login_oks = int(base_st.get("login_ok_count", 0))
        ps_cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(REPO_ROOT / "tools" / "Start-LobbyClient.ps1"),
            "-ServerIp", "127.0.0.1",
            "-PubCfgPort", "43173",
            "-Resolution", "1280x720",
            "-Quality", "low",
            "-NoSound",
            "-TimeoutSec", "90",
            "-RuntimeDir", str(client_rt),
        ]
        client_proc = subprocess.Popen(ps_cmd, cwd=str(REPO_ROOT), stdout=client_fh, stderr=subprocess.STDOUT)
        child_pid = None
        t0 = time.monotonic()
        login_clicked = False
        retry_clicked = False
        hangar_t = None
        step = 0
        while client_proc.poll() is None:
            el = time.monotonic() - t0
            if child_pid is None and (run_dir / "client_stdout.txt").exists():
                txt = (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace")
                m = re.search(r"Child PID=(\d+)", txt)
                if m:
                    child_pid = int(m.group(1))
                    print(f"[Probe2] ROLE_LOBBY Child PID={child_pid}", flush=True)
            _, st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
            if child_pid and el >= 31.0 and not login_clicked:
                login_clicked = True
                click_rel(child_pid, 0.21, 0.59)
                print("[Probe2] clicked login", flush=True)
            if child_pid and login_clicked and not retry_clicked and el >= 38.0 and st.get("login_ok_count", 0) <= base_login_oks:
                retry_clicked = True
                click_rel(child_pid, 0.21, 0.59)
                print("[Probe2] retry clicked login", flush=True)
            if child_pid and st.get("mgate_logins", 0) > base_mgate_logins and hangar_t is None:
                hangar_t = time.monotonic()
                print("[Probe2] ROLE_LOBBY entered lobby; waiting 20s for Hangar...", flush=True)
            if hangar_t is not None:
                he = time.monotonic() - hangar_t
                if step == 0 and he >= 20.0:
                    step = 1
                    # Dismiss UI-scale popup ("确定")
                    click_rel(child_pid, 0.50, 0.495)
                    time.sleep(1.5)
                    capture_window_png(child_pid, run_dir / "d3_step1_after_scale.png")
                    # Dismiss tutorial modal X button (top-right of modal)
                    click_rel(child_pid, 0.692, 0.145)
                    time.sleep(1.5)
                    capture_window_png(child_pid, run_dir / "d3_hangar_clean.png")
                    print("[Probe2] captured d3_step1_after_scale.png & d3_hangar_clean.png", flush=True)
                elif step == 1 and he >= 26.0:
                    step = 2
                    # Dismiss any spotlight overlay click if present
                    click_rel(child_pid, 0.50, 0.50)
                    time.sleep(0.8)
                    # Click top-left "战斗" menu
                    click_rel(child_pid, 0.068, 0.088)
                    time.sleep(1.2)
                    capture_window_png(child_pid, run_dir / "d3_battles_menu.png")
                    print("[Probe2] captured d3_battles_menu.png", flush=True)
                    (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")
            time.sleep(0.5)
        client_proc.wait(timeout=15)

        # Save decoded host & peer clogs
        hclogs = sorted((host_rt / "game_logs").glob("*.clog")) if (host_rt / "game_logs").is_dir() else []
        if hclogs:
            (run_dir / "host_clog_decoded.txt").write_text(decode_clog(hclogs[-1]), encoding="utf-8")
        mg.call("mrooms.leave_room", {"roomId": room_id})
        (run_dir / "probe2_summary.json").write_text(
            json.dumps({"run_dir": str(run_dir), "host_rt": str(host_rt), "pstate_lines": pstate_lines}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"[Probe2] DONE: {run_dir}", flush=True)
    finally:
        if mg is not None:
            mg.close()
        if peer_proc and peer_proc.poll() is None:
            peer_proc.kill()
        if client_proc and client_proc.poll() is None:
            client_proc.kill()
        if lobby_proc and lobby_proc.poll() is None:
            stop_file.write_text("stop\n", encoding="utf-8")
            try:
                lobby_proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                lobby_proc.kill()
        lobby_fh.close()
        client_fh.close()
        peer_fh.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
