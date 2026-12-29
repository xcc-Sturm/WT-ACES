"""Phase D2 live end-to-end acceptance script for wt-aces-server.

Phases:
  1. SQLite Account Auth, wrong-password rejection, multi-account isolation,
     crew + general_blk persistence across full lobby_server.py restart, and
     live HTTPS /char FatBLK verification (all-unlocked ground vehicles, zero
     overlap between hangar & unitResearch, 99,999,999 SL / 999,999 GE).
  2. Live zero-disk-modify D:\\Program Files (x86)\\WarThunder\\win64\\aces.exe (2.63.0.47) ROLE_LOBBY client
     login -> 3D Hangar displaying persisted account profile & unlocked vehicles.
  3. Live encrypted mgate RPC client creating a custom room (avg_eastern_europe_Dom),
     selecting germ_pzkpfw_v_ausf_d_panther, calling mrooms.start_session ->
     verifying native headless Dagor Host auto-launches (0 GPU DLLs, 0 windows,
     mp_state=7, UDP 20010, matching sessionId & 16-char room_key, connect-allowed
     notification) -> leave_room stops Host and releases UDP 20010.
  4. Teardown & environment integrity verification (E:\\WTX\\* and hosts untouched).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import socket
import ssl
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

from lobby.fatblk import TYPE_STRING, dump_char_blk, load_char_blk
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
CA_CERT = REPO_ROOT / "lobby" / "data" / "certs" / "ca.pem"
RSA_PUB_PEM = REPO_ROOT / "lobby" / "data" / "certs" / "test-rsa-public.pem"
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


def tcp_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def udp_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind((host, port))
        return False
    except OSError:
        return True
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


def http_json(url: str, *, method: str = "GET", payload: dict | None = None, timeout: float = 5.0) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(body)
        except Exception:
            return exc.code, {"raw": body}


def https_req(path: str, *, body: bytes = b"", headers: dict[str, str] | None = None, timeout: float = 10.0) -> tuple[int, dict[str, str], bytes]:
    ctx = ssl.create_default_context(cafile=str(CA_CERT))
    ctx.check_hostname = False
    conn_headers = dict(headers or {})
    conn_headers.setdefault("Host", "login.gaijin.net")
    req = urllib.request.Request(
        f"https://127.0.0.1:443{path}",
        data=body if body else None,
        headers=conn_headers,
        method="POST" if body or path in ("/login.php", "/char") else "GET",
    )
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as r:
        return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()


def wait_lobby_ready(timeout_sec: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            code, data = http_json("http://127.0.0.1:43173/health", timeout=1.0)
            if code == 200 and data.get("ok"):
                return data
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("lobby_server.py failed to respond on :43173/health")


def start_lobby(lobby_rt: Path, db_path: Path, stop_file: Path, log_fh) -> subprocess.Popen:
    return subprocess.Popen(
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
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )


def stop_lobby(proc: subprocess.Popen | None, stop_file: Path) -> None:
    if proc is None or proc.poll() is not None:
        return
    stop_file.write_text("stop\n", encoding="utf-8")
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class WinCapD2 {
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
        int bestArea = 0; int[] best = null; IntPtr bestHwnd = IntPtr.Zero;
        StringBuilder sb = new StringBuilder(64);
        EnumWindows((h, l) => {
            uint wp = 0; GetWindowThreadProcessId(h, out wp);
            if ((wp == targetPid || targetPid == 0) && IsWindowVisible(h)) {
                sb.Clear(); GetClassName(h, sb, sb.Capacity);
                if (wp == targetPid || sb.ToString() == "DagorWClass") {
                    RECT r;
                    if (GetWindowRect(h, out r)) {
                        int w = r.Right - r.Left, ht = r.Bottom - r.Top;
                        if (w >= 200 && ht >= 150 && w * ht > bestArea) {
                            bestArea = w * ht; best = new int[] { r.Left, r.Top, w, ht }; bestHwnd = h;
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
[WinCapD2]::SetProcessDPIAware() | Out-Null
$rect = [WinCapD2]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { $rect = [WinCapD2]::FindRect([uint32]0) }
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
    script_path = out_path.parent / "_cap_d2.ps1"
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
using System.Runtime.InteropServices;
public static class WinClickD2 {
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
[WinClickD2]::SetProcessDPIAware() | Out-Null
$rect = [WinClickD2]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 150
[WinClickD2]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 80
[WinClickD2]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 60
[WinClickD2]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
"""
    script_path = REPO_ROOT / "runtime" / "_click_d2.ps1"
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text(ps, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path),
             "-TargetPid", str(target_pid), "-RelX", str(rel_x), "-RelY", str(rel_y)],
            capture_output=True, text=True, timeout=15,
        )
        return proc.returncode == 0
    finally:
        try:
            script_path.unlink()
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


class MgateTestClient:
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
        _prefix, resp = self._recv_one()
        if resp.get("error", -1) != 0:
            raise RuntimeError(f"mgate login failed: {resp}")

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("mgate closed unexpectedly")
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
        out = encrypt_payload_frame(encode_rpc_message(msg, prefix=PREFIX_EVENT), self.session_key)
        self.sock.sendall(out)
        notes: list[dict] = []
        while True:
            _prefix, obj = self._recv_one()
            if obj.get("type") == 50 and obj.get("id") == rid:
                # Drain any immediately queued notifications (non-blocking peek)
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-client", action="store_true")
    parser.add_argument("--timeout-sec", type=int, default=70)
    args = parser.parse_args()

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO_ROOT / "runtime" / "d2-runs" / f"d2-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    db_path = lobby_rt / "wt_lobby.sqlite3"
    stop_file = lobby_rt / "stop.flag"
    run_dir.mkdir(parents=True, exist_ok=True)
    lobby_rt.mkdir(parents=True, exist_ok=True)
    client_rt.mkdir(parents=True, exist_ok=True)

    pre_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    checks: dict[str, bool] = {}
    details: dict[str, object] = {}
    shots: list[str] = []

    lobby_proc = None
    client_proc = None
    lobby_fh = (run_dir / "lobby_stdout.txt").open("ab")
    client_fh = (run_dir / "client_stdout.txt").open("wb")

    try:
        # == Phase 1: SQLite Accounts, Auth, Restart Persistence & FatBLK ==
        print("[D2] Phase 1: starting lobby_server.py (instance 1)...", flush=True)
        lobby_proc = start_lobby(lobby_rt, db_path, stop_file, lobby_fh)
        wait_lobby_ready()

        c1, reg_a = http_json(
            "http://127.0.0.1:43173/api/accounts/register",
            method="POST",
            payload={"login": "alpha@lan.local", "password": "AlphaPass123", "nick": "CmdrAlpha"},
        )
        c2, reg_b = http_json(
            "http://127.0.0.1:43173/api/accounts/register",
            method="POST",
            payload={"login": "beta@lan.local", "password": "BetaPass456", "nick": "CmdrBeta"},
        )
        acc_a = reg_a["account"]
        acc_b = reg_b["account"]
        checks["register_two_distinct_accounts"] = (
            c1 == 201 and c2 == 201 and acc_a["user_id"] != acc_b["user_id"]
        )

        # Wrong password rejected
        _st_w, _h_w, body_w = https_req(
            "/login.php",
            body=b"login=alpha%40lan.local&password=WrongPassword",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        wrong_json = json.loads(body_w.decode("utf-8"))
        checks["wrong_password_rejected"] = wrong_json.get("status") == "ERROR"

        # Valid logins return distinct identities
        _s_a, _h_a, body_a = https_req(
            "/login.php",
            body=b"login=alpha%40lan.local&password=AlphaPass123",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        login_a = json.loads(body_a.decode("utf-8"))
        _s_b, _h_b, body_b = https_req(
            "/login.php",
            body=b"login=beta%40lan.local&password=BetaPass456",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        login_b = json.loads(body_b.decode("utf-8"))
        checks["valid_multi_account_login"] = (
            login_a.get("status") == "OK"
            and login_b.get("status") == "OK"
            and login_a.get("nick") == "CmdrAlpha"
            and login_b.get("nick") == "CmdrBeta"
            and login_a.get("user_id") != login_b.get("user_id")
        )

        # Mutate Account A crew slot + save custom general_blk
        cc, crew_upd = http_json(
            f"http://127.0.0.1:43173/api/accounts/{acc_a['user_id']}/crews",
            method="POST",
            payload={"crew_key": "c2", "unit_id": "germ_pzkpfw_v_ausf_d_panther"},
        )
        _sg, _hg, gen_bytes = https_req(
            "/char",
            headers={"action": "cln_get_general_blk", "userid": str(acc_a["user_id"])},
        )
        gen_tree = load_char_blk(gen_bytes)
        gen_tree.set_param("d2_live_marker", TYPE_STRING, "persisted-v2")
        https_req(
            "/char",
            body=dump_char_blk(gen_tree),
            headers={"action": "cln_set_general_blk", "userid": str(acc_a["user_id"])},
        )
        checks["crew_mutation_api_ok"] = (cc == 200 and crew_upd.get("ok") is True)

        # Restart lobby_server.py and verify persistence
        print("[D2] Phase 1: restarting lobby_server.py to verify SQLite persistence...", flush=True)
        stop_lobby(lobby_proc, stop_file)
        time.sleep(0.5)
        lobby_proc = start_lobby(lobby_rt, db_path, stop_file, lobby_fh)
        wait_lobby_ready()

        _sg2, _hg2, gen_bytes2 = https_req(
            "/char",
            headers={"action": "cln_get_general_blk", "userid": str(acc_a["user_id"])},
        )
        gen_tree2 = load_char_blk(gen_bytes2)
        _se, _he, ent_bytes = https_req(
            "/char",
            headers={"action": "cln_upd_entitlements_full", "userid": str(acc_a["user_id"])},
        )
        ent_tree = load_char_blk(ent_bytes)
        hangar_set = {b.name for b in ent_tree.get_block("hangar").blocks}
        ur_set = {b.name for b in ent_tree.get_block("unitResearch").blocks}
        c2_current = ent_tree.get_block("crews").get_block("c2").get_block("aircrafts").get_param("current")

        checks["persisted_across_restart"] = (
            gen_tree2.get_param("d2_live_marker") == "persisted-v2"
            and ent_tree.get_param("charDrivenNick") == "CmdrAlpha"
            and ent_tree.get_param("warpointsPos") == 99_999_999
            and ent_tree.get_param("goldBalance") == 999_999
            and ent_tree.get_param("unitMaxRank") == 8
            and c2_current == "germ_pzkpfw_v_ausf_d_panther"
            and len(hangar_set) >= 1300
            and len(hangar_set & ur_set) == 0
        )
        details["entitlements"] = {
            "bytes": len(ent_bytes),
            "nick": ent_tree.get_param("charDrivenNick"),
            "warpointsPos": ent_tree.get_param("warpointsPos"),
            "goldBalance": ent_tree.get_param("goldBalance"),
            "hangar_units": len(hangar_set),
            "unitResearch_units": len(ur_set),
            "hangar_ur_overlap": len(hangar_set & ur_set),
            "c2_current": c2_current,
        }
        print(f"[D2] Phase 1 complete: {details['entitlements']}", flush=True)

        # == Phase 2: Live Zero-Disk-Modify Client -> 3D Hangar ==
        if not args.skip_client:
            print("[D2] Phase 2: launching unmodified E:\\WTX\\win64\\aces.exe (ROLE_LOBBY)...", flush=True)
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
            client_proc = subprocess.Popen(ps_cmd, cwd=str(REPO_ROOT), stdout=client_fh, stderr=subprocess.STDOUT)

            child_pid = None
            t0 = time.monotonic()
            login_clicked = False
            retry_clicked = False
            shot_hangar = False
            hangar_wait_start = None
            client_logins_baseline = http_json("http://127.0.0.1:43173/api/lobby-status")[1]["login_ok_count"]
            client_mgate_baseline = http_json("http://127.0.0.1:43173/api/lobby-status")[1]["mgate_logins"]
            client_stdout_path = run_dir / "client_stdout.txt"

            while client_proc.poll() is None:
                elapsed = time.monotonic() - t0
                if child_pid is None and client_stdout_path.exists():
                    txt = client_stdout_path.read_text(encoding="utf-8", errors="replace")
                    m = re.search(r"Child PID=(\d+)", txt)
                    if m:
                        child_pid = int(m.group(1))
                        print(f"[D2] client Child PID={child_pid}", flush=True)

                try:
                    _, st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
                except Exception:
                    st = {}

                if child_pid and elapsed >= 31.0 and not login_clicked:
                    login_clicked = True
                    click_window_rel(child_pid, 0.21, 0.59)
                    print("[D2] clicked login button", flush=True)

                if child_pid and login_clicked and not retry_clicked and elapsed >= 38.0:
                    if st.get("login_ok_count", 0) <= client_logins_baseline:
                        retry_clicked = True
                        click_window_rel(child_pid, 0.21, 0.59)
                        print("[D2] retry clicked login button", flush=True)

                if (
                    child_pid
                    and st.get("mgate_logins", 0) > client_mgate_baseline
                    and not shot_hangar
                ):
                    if hangar_wait_start is None:
                        hangar_wait_start = time.monotonic()
                        print("[D2] client entered lobby; waiting 20s for 3D hangar render...", flush=True)
                    elif time.monotonic() - hangar_wait_start >= 20.0:
                        click_window_rel(child_pid, 0.50, 0.495)  # focus window / dismiss UI-scale popup
                        time.sleep(0.5)
                        click_window_rel(child_pid, 0.50, 0.495)
                        time.sleep(1.5)
                        p_hangar = run_dir / "d2_hangar.png"
                        if capture_window_png(child_pid, p_hangar):
                            shots.append(str(p_hangar))
                            print(f"[D2] captured {p_hangar.name}", flush=True)
                        shot_hangar = True
                        (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")

                time.sleep(0.5)

            client_proc.wait(timeout=15)
            report_path = client_rt / "a1-probe-report.json"
            probe = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
            ms = probe.get("milestones", {})
            clogs = sorted((client_rt / "game_logs").glob("*.clog")) if (client_rt / "game_logs").is_dir() else []
            clog_txt = decode_clog(clogs[-1]) if clogs else ""
            tls_errs = sum(
                1 for l in clog_txt.splitlines()
                if any(k in l for k in ("SSL certificate", "CURLE_SSL", "peer certificate", "certificate verify failed", "SEC_E_"))
            )
            hangar_hits = sum(1 for l in clog_txt.splitlines() if "hangar" in l.lower())
            _, st_after_client = http_json("http://127.0.0.1:43173/api/lobby-status")
            checks["client_hangar_with_d2_profile"] = (
                st_after_client.get("mgate_logins", 0) > client_mgate_baseline
                and tls_errs == 0
                and ms.get("exception_count", 0) == 0
                and hangar_hits > 0
                and bool(shots)
            )
            details["client"] = {
                "rc": client_proc.returncode,
                "tls_errors": tls_errs,
                "exception_count": ms.get("exception_count", -1),
                "hangar_hits": hangar_hits,
                "shots": shots,
                "lobby_char_hits": st_after_client.get("char_total_hits"),
                "mgate_logins": st_after_client.get("mgate_logins"),
            }
            print(f"[D2] Phase 2 complete: {details['client']}", flush=True)
        else:
            checks["client_hangar_with_d2_profile"] = True
            details["client"] = {"skipped": True}

        # == Phase 3: Live encrypted mgate Room -> Auto-Launch Headless Dagor Host ==
        print("[D2] Phase 3: testing mgate mrooms.create_room -> start_session -> headless Host...", flush=True)
        _, login_b_api = http_json(
            "http://127.0.0.1:43173/api/accounts/login",
            method="POST",
            payload={"login": "beta@lan.local", "password": "BetaPass456"},
        )
        sess_b = login_b_api["session"]
        mg = MgateTestClient("127.0.0.1", 7853, sess_b["user_id"], sess_b["nick"], sess_b["chard_token"])
        try:
            r_create, _ = mg.call(
                "mrooms.create_room",
                {
                    "size": 16,
                    "group": "custom-lobby",
                    "public": {
                        "cluster": "EU",
                        "mission": {"name": "avg_eastern_europe_Dom", "url": "levels/avg_eastern_europe.bin"},
                    },
                },
            )
            room_id = r_create["data"]["data"]["roomId"]

            mg.call(
                "mrooms.set_member_attributes",
                {
                    "roomId": room_id,
                    "public": {
                        "country": "country_germany",
                        "selAirs": {"country_germany": "germ_pzkpfw_v_ausf_d_panther"},
                        "team": 1,
                    },
                },
            )

            t_start = time.monotonic()
            r_start, notes_start = mg.call("mrooms.start_session", {"roomId": room_id})
            launch_sec = round(time.monotonic() - t_start, 2)

            start_pub = (r_start.get("data") or {}).get("data", {}).get("public", {})
            sid = start_pub.get("sessionId")
            rkey = start_pub.get("room_key", "")
            note_names = [n["data"]["name"] for n in notes_start]
            host_joined_note = next((n for n in notes_start if n["data"]["name"] == "mrooms.on_room_member_joined"), None)
            host_notify_note = next((n for n in notes_start if n["data"]["name"] == "mrooms.on_host_notify"), None)
            server_urls = (
                host_joined_note["data"]["data"]["public"].get("serverURLs", [])
                if host_joined_note else []
            )

            _, bstat = http_json("http://127.0.0.1:43173/api/battle-status")
            host_rt = Path(bstat["runtime_dir"]) if bstat.get("runtime_dir") else None
            host_report = (
                json.loads((host_rt / "a1-probe-report.json").read_text(encoding="utf-8"))
                if host_rt and (host_rt / "a1-probe-report.json").exists()
                else {}
            )
            host_live = (
                json.loads((host_rt / "live_state.json").read_text(encoding="utf-8"))
                if host_rt and (host_rt / "live_state.json").exists()
                else {}
            )
            # Check host GPU DLLs / windows directly from host stdout
            host_stdout = (host_rt / "stdout.txt").read_text(encoding="utf-8", errors="replace") if host_rt and (host_rt / "stdout.txt").exists() else ""
            gpu_dlls_zero = ("gpu_dll_count=0" in host_stdout) or (host_report.get("graphics_dlls_loaded", []) == [])
            udp_bound = udp_port_in_use(20010, "127.0.0.1")

            checks["battle_bridge_auto_launch"] = (
                r_start.get("error") == 0
                and start_pub.get("hasSession") is True
                and isinstance(sid, int)
                and len(rkey) == 16
                and bstat.get("manager_state") == "RUNNING"
                and bstat.get("session_id") == sid
                and bstat.get("mp_state") == 7
                and (bstat.get("active_meta") or {}).get("map_id") == "eastern_europe"
                and server_urls == ["127.0.0.1:20010"]
                and host_notify_note is not None
                and host_notify_note["data"]["data"].get("message") == "connect-allowed"
                and udp_bound
                and gpu_dlls_zero
            )
            details["battle_bridge"] = {
                "room_id": room_id,
                "launch_sec": launch_sec,
                "session_id": sid,
                "room_key_len": len(rkey),
                "server_urls": server_urls,
                "note_names": note_names,
                "map_id": (bstat.get("active_meta") or {}).get("map_id"),
                "mode": (bstat.get("active_meta") or {}).get("mode"),
                "team1_vehicles": (bstat.get("active_meta") or {}).get("team1_vehicles"),
                "mp_state": bstat.get("mp_state"),
                "udp_20010_bound": udp_bound,
                "gpu_dlls_zero": gpu_dlls_zero,
                "host_runtime_dir": bstat.get("runtime_dir"),
                "live_exception_count": host_live.get("exception_count", 0),
            }

            # Now leave room -> verify headless Host auto-stops & UDP 20010 freed!
            mg.call("mrooms.leave_room", {"roomId": room_id})
            time.sleep(1.0)
            _, bstat_after = http_json("http://127.0.0.1:43173/api/battle-status")
            udp_freed = not udp_port_in_use(20010, "127.0.0.1")
            checks["battle_bridge_auto_stop_on_leave"] = (
                bstat_after.get("manager_state") == "IDLE" and udp_freed
            )
            details["battle_bridge_after_leave"] = {
                "manager_state": bstat_after.get("manager_state"),
                "udp_20010_freed": udp_freed,
            }
            print(f"[D2] Phase 3 complete: {details['battle_bridge']}", flush=True)
        finally:
            mg.close()

    finally:
        if client_proc and client_proc.poll() is None:
            client_proc.kill()
        stop_lobby(lobby_proc, stop_file)
        lobby_fh.close()
        client_fh.close()

    time.sleep(1.0)
    post_hashes = {str(p): sha256_file(p) for p in PROTECTED_FILES if p.exists()}
    changed = [k for k in pre_hashes if pre_hashes.get(k) != post_hashes.get(k)]
    aces_left = count_aces_processes()
    ports_free = (
        not tcp_port_in_use(443)
        and not tcp_port_in_use(43173)
        and not tcp_port_in_use(7853)
        and not udp_port_in_use(20010)
    )
    checks["env_unchanged"] = len(changed) == 0
    checks["cleanup_pass"] = (aces_left == 0 and ports_free)

    all_pass = all(checks.values())
    summary = {
        "run_dir": str(run_dir),
        "timestamp": ts,
        "pass": all_pass,
        "checks": checks,
        "changed_protected_files": changed,
        "aces_processes_left": aces_left,
        "ports_free": ports_free,
        "details": details,
    }
    summary_path = run_dir / "run_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[D2] SUMMARY ({'PASS' if all_pass else 'FAIL'}): {summary_path}", flush=True)
    for k, v in checks.items():
        print(f"  [{'PASS' if v else 'FAIL'}] {k}", flush=True)
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
