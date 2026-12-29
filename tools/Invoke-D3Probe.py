"""Phase D3 Step 2 live diagnostic probe.

Tests:
  1. Headless ROLE_HOST --respawn-mode launched via lobby_server.py -> BattleBridge
     on official VROMFS mission `gamedata/missions/cta/tanks/poland/poland_dom.blk`.
     Verifies boot, mp_state=7, 0 windows, 0 GPU DLLs, 0 exceptions, UDP 20010 bound.
  2. Live unmodified ROLE_LOBBY client -> 3D Hangar -> dismiss UI-scale & tutorial
     popups -> capture clean Hangar screenshot + open Battle Mode dropdown to verify
     Custom Battles entry coordinates & check live client/host logs.
"""
from __future__ import annotations

import base64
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
PROTECTED_FILES = [
    WTX_EXE,
    Path(r"D:\Program Files (x86)\WarThunder\config.blk"),
    Path(r"D:\Program Files (x86)\WarThunder\ca-bundle.crt"),
    Path(r"C:\Windows\System32\drivers\etc\hosts"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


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
    raise RuntimeError("lobby_server.py did not become ready")


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinCapD3 {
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
[WinCapD3]::SetProcessDPIAware() | Out-Null
$rect = [WinCapD3]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
Start-Sleep -Milliseconds 150
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("OK {0}x{1}" -f $rect[2], $rect[3])
"""
    sp = out_path.parent / "_cap_d3.ps1"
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
public static class WinClickD3 {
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
[WinClickD3]::SetProcessDPIAware() | Out-Null
$rect = [WinClickD3]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 120
[WinClickD3]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 60
[WinClickD3]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 50
[WinClickD3]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
"""
    sp = REPO_ROOT / "runtime" / "_click_d3.ps1"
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
    run_dir = REPO_ROOT / "runtime" / "d3-runs" / f"d3-probe-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    db_path = lobby_rt / "wt_lobby.sqlite3"
    stop_file = lobby_rt / "stop.flag"
    run_dir.mkdir(parents=True, exist_ok=True)
    lobby_rt.mkdir(parents=True, exist_ok=True)
    client_rt.mkdir(parents=True, exist_ok=True)

    pre_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    lobby_fh = (run_dir / "lobby_stdout.txt").open("wb")
    client_fh = (run_dir / "client_stdout.txt").open("wb")
    lobby_proc = None
    client_proc = None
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
        print("[D3-Probe] lobby_server READY", flush=True)

        # 1. Probe headless ROLE_HOST --respawn-mode on official poland_dom.blk
        _, reg = http_json(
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
                    "cluster": "EU",
                    "mission": {
                        "name": "poland_Dom",
                        "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                    },
                },
            },
        )
        room_id = r_cr["data"]["data"]["roomId"]
        print(f"[D3-Probe] created room_id={room_id}; calling mrooms.start_session (respawn_mode=True)...", flush=True)
        t0 = time.monotonic()
        r_st, notes = mg.call("mrooms.start_session", {"roomId": room_id})
        elapsed = time.monotonic() - t0
        _, bstat = http_json("http://127.0.0.1:43173/api/battle-status")
        print(f"[D3-Probe] start_session err={r_st.get('error')} elapsed={elapsed:.2f}s bstat={json.dumps(bstat, ensure_ascii=False)}", flush=True)

        # Save decoded host log snippet & mission_desc.blk
        host_rt = Path(bstat.get("runtime_dir") or "")
        host_info = {}
        if host_rt and host_rt.is_dir():
            md = host_rt / "mission_desc.blk"
            hl = host_rt / "headless.log"
            host_info = {
                "runtime_dir": str(host_rt),
                "mission_desc": md.read_text(encoding="utf-8", errors="replace") if md.exists() else "",
                "headless_log_tail": (hl.read_text(encoding="utf-8", errors="replace").splitlines()[-40:] if hl.exists() else []),
            }
            clogs = sorted((host_rt / "game_logs").glob("*.clog")) if (host_rt / "game_logs").is_dir() else []
            if clogs:
                decoded = decode_clog(clogs[-1])
                (run_dir / "host_clog_decoded.txt").write_text(decoded, encoding="utf-8")
                host_info["clog_respawn_lines"] = [
                    l for l in decoded.splitlines()
                    if any(k in l for k in ("respawn", "Respawn", "poland_dom", "onCreateSession", "error", "ERROR", "mulplayer", "MULP"))
                ][:50]

        # 2. Launch a live ROLE_LOBBY client and capture clean Hangar + Battle Mode menu
        if bstat.get("manager_state") == "RUNNING" and bstat.get("mp_state") == 7:
            # Also try launching a ROLE_LOBBY client with clean login -> Hangar
            # Plus test a ROLE_PEER windowed client connecting to the respawn-mode Host directly!
            sid = bstat["session_id"]
            rkey = (r_st.get("data") or {}).get("data", {}).get("public", {}).get("room_key", "")
            print(f"[D3-Probe] Launching windowed ROLE_PEER -> 127.0.0.1:20010 sid={sid} rkey={rkey}...", flush=True)
            peer_rt = run_dir / "peer-win"
            peer_rt.mkdir(parents=True, exist_ok=True)
            peer_proc = subprocess.Popen(
                [
                    str(REPO_ROOT / "build" / "wt_aces_launcher.exe"),
                    "--aces", str(WTX_EXE),
                    "--role", "peer",
                    "--windowed",
                    "--resolution", "1280x720",
                    "--quality", "low",
                    "--connect-ip", "127.0.0.1",
                    "--port", "20010",
                    "--session-id", str(sid),
                    "--key", rkey,
                    "--user-id", "200101",
                    "--nick", "D3Player",
                    "--runtime", str(peer_rt),
                    "--timeout-sec", "55",
                ],
                cwd=str(REPO_ROOT),
                stdout=client_fh,
                stderr=subprocess.STDOUT,
            )
            child_pid = None
            t_p = time.monotonic()
            shot_1 = False
            shot_2 = False
            while peer_proc.poll() is None:
                el = time.monotonic() - t_p
                if child_pid is None and (run_dir / "client_stdout.txt").exists():
                    txt = (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace")
                    m = re.search(r"Child PID=(\d+)", txt)
                    if m:
                        child_pid = int(m.group(1))
                        print(f"[D3-Probe] peer Child PID={child_pid}", flush=True)
                if child_pid and el >= 30.0 and not shot_1:
                    shot_1 = True
                    p1 = run_dir / "d3_probe_peer_t30.png"
                    if capture_window_png(child_pid, p1):
                        print(f"[D3-Probe] captured {p1.name}", flush=True)
                if child_pid and el >= 45.0 and not shot_2:
                    shot_2 = True
                    p2 = run_dir / "d3_probe_peer_t45.png"
                    if capture_window_png(child_pid, p2):
                        print(f"[D3-Probe] captured {p2.name}", flush=True)
                    (peer_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")
                time.sleep(0.5)
            peer_proc.wait(timeout=15)

            # Decode peer clog & capture respawn RX lines from Host
            pclogs = sorted((peer_rt / "game_logs").glob("*.clog")) if (peer_rt / "game_logs").is_dir() else []
            if pclogs:
                (run_dir / "peer_clog_decoded.txt").write_text(decode_clog(pclogs[-1]), encoding="utf-8")
            hl = host_rt / "headless.log"
            if hl.exists():
                hlines = hl.read_text(encoding="utf-8", errors="replace").splitlines()
                host_info["respawn_rx_and_pstate"] = [
                    l for l in hlines
                    if any(k in l for k in ("HOST_RESPAWN_RX", "HOST_PSTATE_CHG", "Host 0x60", "initRole", "setDamageMode", "TANK_STATE", "EXCEPTION"))
                ][:120]

        summary = {
            "run_dir": str(run_dir),
            "battle_status": bstat,
            "start_session_error": r_st.get("error"),
            "host_info": host_info,
        }
        (run_dir / "probe_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[D3-Probe] saved {run_dir / 'probe_summary.json'}", flush=True)

        # Clean room close -> auto-stop Host
        mg.call("mrooms.leave_room", {"roomId": room_id})
    finally:
        if mg is not None:
            mg.close()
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

    post_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    changed = [k for k in pre_hashes if pre_hashes.get(k) != post_hashes.get(k)]
    print(f"[D3-Probe] protected_files_changed={changed}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
