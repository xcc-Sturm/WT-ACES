"""Phase D3 Full Automated Acceptance Harness (ZERO DLL control injection).

Validates the complete War Thunder official respawn + human tank control loop:
  1. respawn_screen:
     - Lobby server + real ROLE_LOBBY client -> Custom Battles -> Join room
     - Auto-launched headless ROLE_HOST --respawn-mode (0 windows, 0 GPU DLLs, 0 exceptions)
     - Captures d3_respawn_screen.png
  2. spawn_tank:
     - Click blue spawn (0.692, 0.365) + '加入战斗！' (0.790, 0.945)
     - Host TANK_STATE confirms us_m2a4 on Poland ground (delayed=0, role=5, crew>0, |x|<10000)
     - Captures d3_inflight_hud.png
  3. human_control (100% pure Win32 SendInput hardware scan codes & mouse deltas):
     - W (3.5s) + D (1.0s) -> Host RX_0xB08B > 0 & horizontal displacement >= 5.0m
     - Relative MOUSEEVENTF_MOVE -> Host awish changes
     - LMB click -> Host RX_FIRE_MPI > 0
     - Hold O (1.5s) -> captures d3_xray_hud.png
  4. bailout_and_switch_tank:
     - Hold J (4.0s) -> bailout back to Respawn UI
     - Click 2nd crew slot (0.248, 0.188, LVT(A)-1) + spawn + '加入战斗！'
     - Host TANK_STATE confirms us_lvt_a_1 on Poland ground (delayed=0, role=5, crew>0, |x|<10000)
     - Captures d3_second_tank_hud.png
     - Pure SendInput W (3.0s) -> horizontal displacement >= 3.0m
  5. clean_teardown:
     - Graceful stop Client, Host, Lobby server
     - 0 aces.exe processes, TCP 443/43173/7853 & UDP 20010 free
     - E:\\WTX\\win64\\aces.exe & hosts SHA-256 unchanged
     - Writes run_summary.json
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import datetime as dt
import hashlib
import json
import math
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
HOSTS_PATH = Path(r"C:\Windows\System32\drivers\etc\hosts")
EXPECTED_ACES_SHA256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"
RSA_PUB_PEM = REPO_ROOT / "lobby" / "data" / "certs" / "test-rsa-public.pem"

GPU_FORBIDDEN_DLLS = {"d3d11.dll", "d3d12.dll", "dxgi.dll", "vulkan-1.dll", "opengl32.dll"}

# ---------------------------------------------------------------------------
# Pure Win32 SendInput (64-bit ABI accurate)
# ---------------------------------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

SCAN_W = 0x11
SCAN_D = 0x20
SCAN_O = 0x18
SCAN_J = 0x24

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("_u", _INPUT_UNION),
    ]


user32 = ctypes.windll.user32
user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT


def send_scancode(scan: int, *, down: bool) -> None:
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def send_mouse_rel(dx: int, dy: int) -> None:
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=MOUSEEVENTF_MOVE, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def send_mouse_lmb(*, down: bool) -> None:
    flags = MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def http_json(url: str, *, method: str = "GET", payload: dict | None = None, timeout: float = 5.0) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def wait_lobby_ready(timeout_sec: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            code, d = http_json("http://127.0.0.1:43173/health", timeout=1.0)
            if code == 200 and d.get("ok"):
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("lobby_server not ready")


def focus_window(target_pid: int) -> tuple[int, int, int, int] | None:
    """Bring the largest visible window of target_pid to foreground and return (left, top, w, h)."""
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

    best_area = 0
    best_rect = None
    best_hwnd = None

    def _cb(hwnd, _lparam):
        nonlocal best_area, best_rect, best_hwnd
        wp = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wp))
        if wp.value == target_pid and user32.IsWindowVisible(hwnd):
            r = RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                w = r.right - r.left
                h = r.bottom - r.top
                if w >= 400 and h >= 300 and (w * h) > best_area:
                    best_area = w * h
                    best_rect = (r.left, r.top, w, h)
                    best_hwnd = hwnd
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if best_hwnd is not None:
        user32.SetForegroundWindow(best_hwnd)
        time.sleep(0.08)
    return best_rect


def count_visible_windows(target_pid: int) -> int:
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    cnt = 0

    def _cb(hwnd, _lparam):
        nonlocal cnt
        wp = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wp))
        if wp.value == target_pid and user32.IsWindowVisible(hwnd):
            cnt += 1
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return cnt


def list_loaded_gpu_dlls(target_pid: int) -> list[str]:
    ps = (
        f"$p = Get-Process -Id {target_pid} -ErrorAction SilentlyContinue; "
        f"if ($p) {{ $p.Modules | ForEach-Object {{ $_.ModuleName }} }}"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True, text=True, timeout=15,
    )
    if proc.returncode != 0:
        return []
    found = []
    for ln in proc.stdout.splitlines():
        name = ln.strip().lower()
        if name in GPU_FORBIDDEN_DLLS:
            found.append(name)
    return sorted(set(found))


def capture_window_png(target_pid: int, out_path: Path) -> bool:
    ps = r"""
param([int]$TargetPid, [string]$OutPath)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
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
Start-Sleep -Milliseconds 120
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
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


def click_rel(target_pid: int, rel_x: float, rel_y: float, *, double: bool = False) -> bool:
    rect = focus_window(target_pid)
    if rect is None:
        return False
    cx = int(rect[0] + rect[2] * rel_x)
    cy = int(rect[1] + rect[3] * rel_y)
    user32.SetCursorPos(cx, cy)
    time.sleep(0.06)
    send_mouse_lmb(down=True)
    time.sleep(0.05)
    send_mouse_lmb(down=False)
    if double:
        time.sleep(0.08)
        send_mouse_lmb(down=True)
        time.sleep(0.05)
        send_mouse_lmb(down=False)
    return True


TANK_STATE_RE = re.compile(
    r"TANK_STATE\s+mt=(?P<mt>[-\d.]+)\s+pid=(?P<pid>\d+)\s+uid=(?P<uid>-?\d+)\s+army=(?P<army>\d+)\s+"
    r"nick='(?P<nick>[^']*)'\s+unit='(?P<unit>[^']*)'\s+u_uid=(?P<u_uid>\d+)\s+"
    r"flags=0x(?P<flags>[0-9A-Fa-f]+)\s+role=(?P<role>\d+)\s+ctrlId=(?P<ctrlId>\d+)\s+"
    r"pos=\((?P<px>[-\d.]+),(?P<py>[-\d.]+),(?P<pz>[-\d.]+)\)\s+"
    r"fwd=\((?P<fx>[-\d.]+),(?P<fy>[-\d.]+),(?P<fz>[-\d.]+)\)\s+"
    r"awish=\((?P<aw0>[-\d.]+),(?P<aw1>[-\d.]+),(?P<aw2>[-\d.]+)\)\s+"
    r"atrig=\(0x(?P<at0>[0-9A-Fa-f]+),0x(?P<at8>[0-9A-Fa-f]+)\)\s+"
    r"crew=(?P<crew>-?\d+)(?:\s+f90=(?P<f90>-?\d+))?"
)


def parse_host_log(log_path: Path) -> dict:
    if not log_path.exists():
        return {"states": [], "rx_b08b": 0, "rx_fire": 0, "exceptions": 0}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    states = []
    rx_b08b = 0
    rx_fire = 0
    exceptions = 0
    for ln in txt.splitlines():
        if "TANK_STATE " in ln:
            m = TANK_STATE_RE.search(ln)
            if m:
                states.append({
                    "mt": float(m.group("mt")),
                    "pid": int(m.group("pid")),
                    "unit": m.group("unit"),
                    "flags": int(m.group("flags"), 16),
                    "role": int(m.group("role")),
                    "ctrlId": int(m.group("ctrlId")),
                    "pos": (float(m.group("px")), float(m.group("py")), float(m.group("pz"))),
                    "awish": (float(m.group("aw0")), float(m.group("aw1")), float(m.group("aw2"))),
                    "atrig": (int(m.group("at0"), 16), int(m.group("at8"), 16)),
                    "crew": int(m.group("crew")),
                    "f90": int(m.group("f90")) if m.group("f90") is not None else 0,
                })
        elif "RX_0xB08B #" in ln:
            m2 = re.search(r"RX_0xB08B #(\d+)", ln)
            if m2:
                rx_b08b = max(rx_b08b, int(m2.group(1)))
        elif "RX_FIRE_MPI #" in ln:
            m3 = re.search(r"RX_FIRE_MPI #(\d+)", ln)
            if m3:
                rx_fire = max(rx_fire, int(m3.group(1)))
        elif "UNHANDLED_EXCEPTION" in ln or "VEH exception" in ln:
            exceptions += 1
    return {"states": states, "rx_b08b": rx_b08b, "rx_fire": rx_fire, "exceptions": exceptions}


def poll_spawned_unit(
    host_log: Path, unit_substr: str, *, min_mt: float = -1.0, timeout_sec: float = 25.0
) -> dict | None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        parsed = parse_host_log(host_log)
        for st in reversed(parsed["states"]):
            if st["mt"] <= min_mt:
                continue
            if unit_substr in st["unit"] and (st["flags"] & 0x04) == 0 and (st["flags"] & 0x10) == 0 and (st["flags"] & 0x8000000) == 0 and st.get("f90", 0) == 0:
                px, _py, pz = st["pos"]
                if st["role"] == 5 and st["crew"] > 0 and abs(px) < 10000.0 and abs(pz) < 10000.0:
                    return st
        time.sleep(0.4)
    return None


def poll_latest_state(host_log: Path, unit_substr: str | None = None) -> dict | None:
    parsed = parse_host_log(host_log)
    for st in reversed(parsed["states"]):
        if unit_substr is None or unit_substr in st["unit"]:
            return st
    return None


def horiz_dist(p1: tuple[float, float, float], p2: tuple[float, float, float]) -> float:
    return math.hypot(p2[0] - p1[0], p2[2] - p1[2])


def count_aces_processes() -> int:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
         "@(Get-Process -Name aces -ErrorAction SilentlyContinue).Count"],
        capture_output=True, text=True, timeout=10,
    )
    try:
        return int(proc.stdout.strip() or "0")
    except ValueError:
        return -1


def check_ports_free(tcp_ports: list[int], udp_ports: list[int]) -> dict:
    busy_tcp = []
    for p in tcp_ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", p))
        except OSError:
            busy_tcp.append(p)
        finally:
            s.close()
    busy_udp = []
    for p in udp_ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("127.0.0.1", p))
        except OSError:
            busy_udp.append(p)
        finally:
            s.close()
    return {"busy_tcp": busy_tcp, "busy_udp": busy_udp, "all_free": not busy_tcp and not busy_udp}


class MgateClient:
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
        self._recv_one()

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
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
    run_dir = REPO_ROOT / "runtime" / "d3-runs" / f"d3-accept-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    stop_file = lobby_rt / "stop.flag"
    for p in (run_dir, lobby_rt, client_rt):
        p.mkdir(parents=True, exist_ok=True)

    aces_sha_before = sha256_file(WTX_EXE)
    hosts_sha_before = sha256_file(HOSTS_PATH)

    summary: dict = {
        "run_dir": str(run_dir),
        "timestamp": ts,
        "checks": {
            "respawn_screen": {"pass": False},
            "spawn_tank": {"pass": False},
            "human_control": {"pass": False},
            "bailout_and_switch_tank": {"pass": False},
            "clean_teardown": {"pass": False},
        },
        "overall_pass": False,
    }

    lobby_fh = (run_dir / "lobby_stdout.txt").open("wb")
    client_fh = (run_dir / "client_stdout.txt").open("wb")
    lobby_proc = None
    client_proc = None
    mg = None
    room_id = None
    host_rt: Path | None = None
    host_pid: int | None = None

    try:
        lobby_proc = subprocess.Popen(
            [
                sys.executable, "-u", str(REPO_ROOT / "lobby" / "lobby_server.py"),
                "--runtime-dir", str(lobby_rt),
                "--db", str(lobby_rt / "wt_lobby.sqlite3"),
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

        # Pre-create Custom Battle room in mgate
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
        mg = MgateClient("127.0.0.1", 7853, sess["user_id"], sess["nick"], sess["chard_token"])
        r_cr, _ = mg.call(
            "mrooms.create_room",
            {
                "size": 16,
                "group": "custom-lobby",
                "public": {
                    "title": "D3 Poland Tank Test",
                    "roomName": "D3 Poland Tank Test",
                    "creator": "RoomHostOp",
                    "cluster": "EU",
                    "players": 16,
                    "hasPassword": False,
                    "allowJIP": True,
                    "isBotsAllowed": False,
                    "mission": {
                        "name": "poland_Dom",
                        "locName": "missions/_Dom;poland/name",
                        "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                        "level": "levels/avg_poland.bin",
                        "type": "domination",
                        "difficulty": "realistic",
                        "environment": "Day",
                        "weather": "clear",
                        "timeLimit": 25,
                        "scoreLimit": 16000,
                        "maxPlayers": 16,
                        "_gameMode": 12,
                        "allowJIP": True,
                        "isBotsAllowed": False,
                    },
                },
            },
        )
        room_id = r_cr["data"]["data"]["roomId"]
        print(f"[D3Accept] Created room_id={room_id}", flush=True)

        _, base_st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
        base_mg = int(base_st.get("mgate_logins", 0))
        base_login = int(base_st.get("login_ok_count", 0))

        # Seed clean global.blk
        tpl_g = (REPO_ROOT / "lobby" / "data" / "default_global.blk").read_text(encoding="utf-8")
        for uid_s in ("150226579", "150226580"):
            udir = client_rt / "user" / "Saves" / uid_s / "production"
            udir.mkdir(parents=True, exist_ok=True)
            (udir / "global.blk").write_text(tpl_g.replace("150226579.production", f"{uid_s}.production"), encoding="utf-8")
        last_dir = client_rt / "user" / "Saves" / "last" / "production"
        last_dir.mkdir(parents=True, exist_ok=True)
        (last_dir / "global.blk").write_text(tpl_g.replace("150226579.production", "150226580.production"), encoding="utf-8")

        client_proc = subprocess.Popen(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(REPO_ROOT / "tools" / "Start-LobbyClient.ps1"),
                "-ServerIp", "127.0.0.1",
                "-PubCfgPort", "43173",
                "-Resolution", "1280x720",
                "-Quality", "low",
                "-NoSound",
                "-TimeoutSec", "300",
                "-RuntimeDir", str(client_rt),
            ],
            cwd=str(REPO_ROOT),
            stdout=client_fh,
            stderr=subprocess.STDOUT,
        )

        # ------------------------------------------------------------------
        # Stage 1: Login -> Hangar -> Custom Battles -> Join -> Respawn UI
        # ------------------------------------------------------------------
        child_pid: int | None = None
        t0 = time.monotonic()
        login_clicked = False
        hangar_t: float | None = None
        opened_cb = False
        joined_attempted = False
        session_started = False
        battle_start_t: float | None = None
        conn_t: float | None = None

        while client_proc.poll() is None:
            el = time.monotonic() - t0
            if child_pid is None and (run_dir / "client_stdout.txt").exists():
                m = re.search(r"Child PID=(\d+)", (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace"))
                if m:
                    child_pid = int(m.group(1))
            try:
                _, st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=5.0)
            except Exception:
                time.sleep(0.5)
                continue
            rpcs = st.get("mgate_rpc_counts", {})
            if child_pid and el >= 31.0 and not login_clicked:
                login_clicked = True
                click_rel(child_pid, 0.21, 0.59)
            if child_pid and login_clicked and el >= 38.0 and st.get("login_ok_count", 0) <= base_login:
                click_rel(child_pid, 0.21, 0.59)
            if child_pid and st.get("mgate_logins", 0) > base_mg and hangar_t is None:
                hangar_t = time.monotonic()
                print("[D3Accept] ROLE_LOBBY logged in; waiting 20s for Hangar...", flush=True)

            if hangar_t is not None and not opened_cb and (time.monotonic() - hangar_t) >= 20.0:
                opened_cb = True
                click_rel(child_pid, 0.71, 0.19)    # close decals modal
                time.sleep(1.0)
                click_rel(child_pid, 0.068, 0.088)  # 战斗
                time.sleep(0.9)
                click_rel(child_pid, 0.118, 0.132)  # 自定义战斗
                time.sleep(3.0)

            if opened_cb and not joined_attempted and rpcs.get("mrooms.fetch_rooms_digest2", 0) >= 1:
                joined_attempted = True
                time.sleep(1.2)
                click_rel(child_pid, 0.94, 0.895)
                time.sleep(2.0)
                _, st2 = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=5.0)
                if st2.get("mgate_rpc_counts", {}).get("mrooms.join_room", 0) == 0:
                    click_rel(child_pid, 0.40, 0.225, double=True)
                    time.sleep(2.0)

            if rpcs.get("mrooms.join_room", 0) >= 1 and not session_started:
                session_started = True
                print("[D3Accept] Joined room; starting headless ROLE_HOST --respawn-mode...", flush=True)
                mg.call("mrooms.start_session", {"roomId": room_id})
                battle_start_t = time.monotonic()

            if session_started and battle_start_t is not None:
                try:
                    _, bstat_live = http_json("http://127.0.0.1:43173/api/battle-status", timeout=5.0)
                except Exception:
                    time.sleep(0.5)
                    continue
                connected = int(bstat_live.get("active_connected_clients") or 0)
                if bstat_live.get("runtime_dir"):
                    host_rt = Path(bstat_live["runtime_dir"])
                if bstat_live.get("host_pid") or bstat_live.get("child_pid"):
                    host_pid = int(bstat_live.get("host_pid") or bstat_live.get("child_pid"))
                elapsed_b = time.monotonic() - battle_start_t
                if connected >= 1 and conn_t is None:
                    conn_t = time.monotonic()
                    print(f"[D3Accept] Connected to headless Host (pid={host_pid}, elapsed={elapsed_b:.1f}s); waiting 10s...", flush=True)
                if (conn_t is not None and (time.monotonic() - conn_t) >= 10.0) or elapsed_b >= 75.0:
                    break

            if el >= 140.0:
                raise RuntimeError("Timeout reaching Respawn screen")
            time.sleep(0.5)

        if child_pid is None or host_rt is None:
            raise RuntimeError(f"Missing child_pid={child_pid} or host_rt={host_rt}")

        host_log = host_rt / "headless.log"
        # Check 1: respawn_screen + Host headless invariants
        respawn_png = run_dir / "d3_respawn_screen.png"
        shot1_ok = capture_window_png(child_pid, respawn_png)
        host_windows = count_visible_windows(host_pid) if host_pid else -1
        host_gpu_dlls = list_loaded_gpu_dlls(host_pid) if host_pid else ["unknown"]
        host_parsed_pre = parse_host_log(host_log)
        c1_pass = bool(shot1_ok and host_windows == 0 and len(host_gpu_dlls) == 0 and host_parsed_pre["exceptions"] == 0)
        summary["checks"]["respawn_screen"] = {
            "pass": c1_pass,
            "host_pid": host_pid,
            "host_visible_windows": host_windows,
            "host_gpu_dlls": host_gpu_dlls,
            "host_exceptions": host_parsed_pre["exceptions"],
            "screenshot": str(respawn_png),
        }
        print(f"[D3Accept] Check 1 respawn_screen: pass={c1_pass} windows={host_windows} gpu_dlls={host_gpu_dlls}", flush=True)

        # ------------------------------------------------------------------
        # Check 2: spawn_tank (us_m2a4 on Poland blue tank base 6)
        # ------------------------------------------------------------------
        click_rel(child_pid, 0.692, 0.365)  # blue spawn point c6
        time.sleep(0.7)
        click_rel(child_pid, 0.790, 0.945)  # 加入战斗！
        print("[D3Accept] Clicked blue spawn (0.692,0.365) + '加入战斗！' (0.790,0.945)", flush=True)

        m2a4_spawn = poll_spawned_unit(host_log, "us_m2a4", timeout_sec=25.0)
        time.sleep(1.5)
        inflight_png = run_dir / "d3_inflight_hud.png"
        shot2_ok = capture_window_png(child_pid, inflight_png)
        c2_pass = bool(m2a4_spawn is not None and shot2_ok)
        summary["checks"]["spawn_tank"] = {
            "pass": c2_pass,
            "spawn_state": m2a4_spawn,
            "screenshot": str(inflight_png),
        }
        print(f"[D3Accept] Check 2 spawn_tank: pass={c2_pass} state={m2a4_spawn}", flush=True)
        if not c2_pass:
            raise RuntimeError("Check 2 spawn_tank failed; aborting remaining combat checks")

        # ------------------------------------------------------------------
        # Check 3: human_control (100% pure Win32 SendInput, ZERO DLL injection)
        # ------------------------------------------------------------------
        focus_window(child_pid)
        time.sleep(0.3)
        st_before_drive = poll_latest_state(host_log, "us_m2a4") or m2a4_spawn
        pos_start = st_before_drive["pos"]

        # Hold W for 3.5s, plus D for final 1.0s
        send_scancode(SCAN_W, down=True)
        time.sleep(2.5)
        send_scancode(SCAN_D, down=True)
        time.sleep(1.0)
        send_scancode(SCAN_D, down=False)
        send_scancode(SCAN_W, down=False)
        time.sleep(1.3)

        st_after_drive = poll_latest_state(host_log, "us_m2a4")
        pos_after = st_after_drive["pos"] if st_after_drive else pos_start
        disp_m2a4 = horiz_dist(pos_start, pos_after)

        # Turret mouse aim (relative MOUSEEVENTF_MOVE)
        awish_before = st_after_drive["awish"] if st_after_drive else (0.0, 0.0, 0.0)
        focus_window(child_pid)
        for _ in range(25):
            send_mouse_rel(20, 0)
            time.sleep(0.04)
        time.sleep(1.3)
        st_after_aim = poll_latest_state(host_log, "us_m2a4")
        awish_after = st_after_aim["awish"] if st_after_aim else awish_before
        awish_delta = math.sqrt(sum((a - b) ** 2 for a, b in zip(awish_before, awish_after)))

        # Fire main gun via LMB SendInput
        parsed_before_fire = parse_host_log(host_log)
        fire_before = parsed_before_fire["rx_fire"]
        focus_window(child_pid)
        for _ in range(2):
            send_mouse_lmb(down=True)
            time.sleep(0.18)
            send_mouse_lmb(down=False)
            time.sleep(0.6)
        time.sleep(1.0)
        parsed_after_fire = parse_host_log(host_log)
        rx_b08b_cnt = parsed_after_fire["rx_b08b"]
        rx_fire_cnt = parsed_after_fire["rx_fire"]

        # Hold O for 1.5s and capture X-Ray HUD while held
        xray_png = run_dir / "d3_xray_hud.png"
        focus_window(child_pid)
        send_scancode(SCAN_O, down=True)
        time.sleep(1.5)
        shot3_ok = capture_window_png(child_pid, xray_png)
        send_scancode(SCAN_O, down=False)
        time.sleep(0.4)

        c3_pass = bool(
            rx_b08b_cnt > 0
            and disp_m2a4 >= 5.0
            and awish_delta > 0.5
            and rx_fire_cnt > fire_before
            and shot3_ok
        )
        summary["checks"]["human_control"] = {
            "pass": c3_pass,
            "pos_start": pos_start,
            "pos_after": pos_after,
            "displacement_m": round(disp_m2a4, 3),
            "rx_0xb08b_count": rx_b08b_cnt,
            "awish_before": awish_before,
            "awish_after": awish_after,
            "awish_delta": round(awish_delta, 3),
            "rx_fire_mpi_count": rx_fire_cnt,
            "xray_screenshot": str(xray_png),
        }
        print(
            f"[D3Accept] Check 3 human_control: pass={c3_pass} disp={disp_m2a4:.2f}m "
            f"rx_b08b={rx_b08b_cnt} awish_delta={awish_delta:.2f} rx_fire={rx_fire_cnt}",
            flush=True,
        )

        # ------------------------------------------------------------------
        # Check 4: bailout_and_switch_tank (Hold J -> 2nd slot LVT(A)-1 -> drive)
        # ------------------------------------------------------------------
        focus_window(child_pid)
        st_pre_bail = poll_latest_state(host_log, "us_m2a4")
        pre_bail_mt = st_pre_bail["mt"] if st_pre_bail else 0.0
        send_scancode(SCAN_J, down=True)
        time.sleep(4.2)
        send_scancode(SCAN_J, down=False)
        print("[D3Accept] Released J after 4.2s; waiting for bailout & Respawn UI...", flush=True)

        # Wait up to 12s for tank destroyed (flags & 0x8000000 / f90==2 / flags & 0x10 / flags & 0x04) + UI return
        bailout_detected = False
        bail_deadline = time.monotonic() + 12.0
        while time.monotonic() < bail_deadline:
            st_now = poll_latest_state(host_log)
            if st_now and st_now["mt"] > pre_bail_mt and (
                (st_now["flags"] & 0x8000000) != 0
                or st_now.get("f90", 0) == 2
                or (st_now["flags"] & 0x10) != 0
                or (st_now["flags"] & 0x04) != 0
            ):
                bailout_detected = True
                break
            time.sleep(0.4)
        time.sleep(4.5)  # allow death cam / transition back to Respawn UI
        capture_window_png(child_pid, run_dir / "d3_after_bailout.png")

        # Click 2nd crew slot (LVT(A)-1) -> click blue spawn -> click '加入战斗！'
        click_rel(child_pid, 0.248, 0.188)
        time.sleep(1.5)
        click_rel(child_pid, 0.692, 0.365)
        time.sleep(0.7)
        click_rel(child_pid, 0.790, 0.945)
        print("[D3Accept] Clicked 2nd crew slot (0.248,0.188) + spawn + '加入战斗！'", flush=True)

        lvt_spawn = poll_spawned_unit(host_log, "us_lvt_a_1", min_mt=pre_bail_mt, timeout_sec=25.0)
        time.sleep(1.5)
        second_png = run_dir / "d3_second_tank_hud.png"
        shot4_ok = capture_window_png(child_pid, second_png)

        disp_lvt = 0.0
        lvt_pos_start = None
        lvt_pos_after = None
        if lvt_spawn is not None:
            focus_window(child_pid)
            time.sleep(0.3)
            st_lvt_0 = poll_latest_state(host_log, "us_lvt_a_1") or lvt_spawn
            lvt_pos_start = st_lvt_0["pos"]
            send_scancode(SCAN_W, down=True)
            time.sleep(3.0)
            send_scancode(SCAN_W, down=False)
            time.sleep(1.3)
            st_lvt_1 = poll_latest_state(host_log, "us_lvt_a_1")
            lvt_pos_after = st_lvt_1["pos"] if st_lvt_1 else lvt_pos_start
            disp_lvt = horiz_dist(lvt_pos_start, lvt_pos_after)

        c4_pass = bool(bailout_detected and lvt_spawn is not None and shot4_ok and disp_lvt >= 3.0)
        summary["checks"]["bailout_and_switch_tank"] = {
            "pass": c4_pass,
            "bailout_detected": bailout_detected,
            "lvt_spawn_state": lvt_spawn,
            "lvt_pos_start": lvt_pos_start,
            "lvt_pos_after": lvt_pos_after,
            "lvt_displacement_m": round(disp_lvt, 3),
            "screenshot": str(second_png),
        }
        print(
            f"[D3Accept] Check 4 bailout_and_switch_tank: pass={c4_pass} "
            f"bailout={bailout_detected} lvt_spawn={lvt_spawn is not None} lvt_disp={disp_lvt:.2f}m",
            flush=True,
        )

    finally:
        # ------------------------------------------------------------------
        # Check 5: clean_teardown
        # ------------------------------------------------------------------
        try:
            (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")
        except OSError:
            pass
        if client_proc is not None:
            try:
                client_proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                client_proc.kill()
                client_proc.wait(timeout=5)
        if mg is not None:
            if room_id is not None:
                try:
                    mg.call("mrooms.leave_room", {"roomId": room_id})
                except Exception:
                    pass
            mg.close()
        if lobby_proc is not None and lobby_proc.poll() is None:
            stop_file.write_text("stop\n", encoding="utf-8")
            try:
                lobby_proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                lobby_proc.kill()
                lobby_proc.wait(timeout=5)
        lobby_fh.close()
        client_fh.close()

    # Wait briefly for OS socket/process cleanup
    time.sleep(2.0)
    remaining_aces = count_aces_processes()
    ports_info = check_ports_free([443, 43173, 7853], [20010])
    aces_sha_after = sha256_file(WTX_EXE)
    hosts_sha_after = sha256_file(HOSTS_PATH)
    host_final_exc = parse_host_log(host_rt / "headless.log")["exceptions"] if host_rt else -1

    c5_pass = bool(
        remaining_aces == 0
        and ports_info["all_free"]
        and aces_sha_after == EXPECTED_ACES_SHA256
        and aces_sha_after == aces_sha_before
        and hosts_sha_after == hosts_sha_before
        and host_final_exc == 0
    )
    summary["checks"]["clean_teardown"] = {
        "pass": c5_pass,
        "remaining_aces_processes": remaining_aces,
        "ports": ports_info,
        "aces_sha256_unchanged": (aces_sha_after == EXPECTED_ACES_SHA256 and aces_sha_after == aces_sha_before),
        "aces_sha256": aces_sha_after,
        "hosts_sha256_unchanged": (hosts_sha_after == hosts_sha_before),
        "host_final_exceptions": host_final_exc,
    }
    summary["overall_pass"] = all(c.get("pass") for c in summary["checks"].values())
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[D3Accept] Check 5 clean_teardown: pass={c5_pass} remaining_aces={remaining_aces} ports={ports_info}", flush=True)
    print(f"[D3Accept] OVERALL_PASS={summary['overall_pass']} summary={run_dir / 'run_summary.json'}", flush=True)
    return 0 if summary["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
