"""Phase D3 Live Probe: Real ROLE_LOBBY client opens Custom Battles UI, joins room,
receives on_host_notify('connect-allowed'), and enters official IN_RESPAWN (6) on
our headless ROLE_HOST --respawn-mode (gamedata/missions/cta/tanks/poland/poland_dom.blk).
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
            code, d = http_json("http://127.0.0.1:43173/health", timeout=1.0)
            if code == 200 and d.get("ok"):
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
public static class WinCapCB {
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
[WinCapCB]::SetProcessDPIAware() | Out-Null
$rect = [WinCapCB]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
Start-Sleep -Milliseconds 150
$bmp = New-Object System.Drawing.Bitmap($rect[2], $rect[3])
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($rect[0], $rect[1], 0, 0, $bmp.Size)
$g.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
"""
    sp = out_path.parent / "_cap_cb.ps1"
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


def click_rel(target_pid: int, rel_x: float, rel_y: float, *, double: bool = False) -> None:
    ps = r"""
param([int]$TargetPid, [double]$RelX, [double]$RelY, [int]$Dbl)
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class WinClickCB {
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
[WinClickCB]::SetProcessDPIAware() | Out-Null
$rect = [WinClickCB]::FindRect([uint32]$TargetPid)
if ($null -eq $rect) { exit 2 }
$cx = [int]($rect[0] + $rect[2] * $RelX)
$cy = [int]($rect[1] + $rect[3] * $RelY)
Start-Sleep -Milliseconds 120
[WinClickCB]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 60
[WinClickCB]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 50
[WinClickCB]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
if ($Dbl -ne 0) {
    Start-Sleep -Milliseconds 80
    [WinClickCB]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 50
    [WinClickCB]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
}
"""
    sp = REPO_ROOT / "runtime" / "_click_cb.ps1"
    sp.write_text(ps, encoding="utf-8")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sp),
             "-TargetPid", str(target_pid), "-RelX", str(rel_x), "-RelY", str(rel_y), "-Dbl", "1" if double else "0"],
            capture_output=True, text=True, timeout=15,
        )
    finally:
        try:
            sp.unlink()
        except OSError:
            pass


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
    run_dir = REPO_ROOT / "runtime" / "d3-runs" / f"d3-cb-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    stop_file = lobby_rt / "stop.flag"
    for p in (run_dir, lobby_rt, client_rt):
        p.mkdir(parents=True, exist_ok=True)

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

        # Pre-create Custom Battle room in mgate (visible in Custom Battles list!)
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
                    "title": "D3 Poland Respawn",
                    "roomName": "D3 Poland Respawn",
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
        print(f"[CBProbe] Created room_id={room_id} (waiting for ROLE_LOBBY to join)", flush=True)

        _, base_st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
        base_mg = int(base_st.get("mgate_logins", 0))
        base_login = int(base_st.get("login_ok_count", 0))

        # Seed clean global.blk for jason352060589 (which gets uid=150226580 after RoomHostOp takes 150226579)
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
                "-TimeoutSec", "200",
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
        opened_cb = False
        joined_attempted = False
        session_started = False
        respawn_shot = False
        battle_start_t = None

        conn_t = None
        while client_proc.poll() is None:
            el = time.monotonic() - t0
            if child_pid is None and (run_dir / "client_stdout.txt").exists():
                m = re.search(r"Child PID=(\d+)", (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace"))
                if m:
                    child_pid = int(m.group(1))
            _, st = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
            rpcs = st.get("mgate_rpc_counts", {})
            if child_pid and el >= 31.0 and not login_clicked:
                login_clicked = True
                click_rel(child_pid, 0.21, 0.59)
            if child_pid and login_clicked and el >= 38.0 and st.get("login_ok_count", 0) <= base_login:
                click_rel(child_pid, 0.21, 0.59)
            if child_pid and st.get("mgate_logins", 0) > base_mg and hangar_t is None:
                hangar_t = time.monotonic()
                print("[CBProbe] ROLE_LOBBY logged in; waiting 20s for Hangar...", flush=True)

            if hangar_t is not None and not opened_cb and (time.monotonic() - hangar_t) >= 20.0:
                opened_cb = True
                # Exact proven sequence from d3-menu-20261221-154435: close decals modal -> 战斗 -> 自定义战斗
                click_rel(child_pid, 0.71, 0.19)    # decals modal "X"
                time.sleep(1.0)
                capture_window_png(child_pid, run_dir / "d3_hangar_clear.png")
                click_rel(child_pid, 0.068, 0.088)  # 战斗
                time.sleep(0.9)
                click_rel(child_pid, 0.118, 0.132)  # 自定义战斗
                time.sleep(3.0)
                capture_window_png(child_pid, run_dir / "d3_custom_battles_list.png")
                _, st_cb = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
                print(f"[CBProbe] captured d3_custom_battles_list.png rpcs={st_cb.get('mgate_rpc_counts', {})}", flush=True)

            if opened_cb and not joined_attempted and rpcs.get("mrooms.fetch_rooms_digest2", 0) >= 1:
                joined_attempted = True
                # First room row is auto-selected in SessionsList ('选择' is already active).
                time.sleep(1.2)
                click_rel(child_pid, 0.94, 0.895)
                time.sleep(2.0)
                _, st2 = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
                if st2.get("mgate_rpc_counts", {}).get("mrooms.join_room", 0) == 0:
                    click_rel(child_pid, 0.40, 0.225, double=True)
                    time.sleep(2.0)
                    _, st2 = http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
                capture_window_png(child_pid, run_dir / "d3_after_room_click.png")
                print(f"[CBProbe] after room click rpcs={st2.get('mgate_rpc_counts', {})}", flush=True)

            if rpcs.get("mrooms.join_room", 0) >= 1 and not session_started:
                session_started = True
                print("[CBProbe] ROLE_LOBBY JOINED ROOM! Starting session (auto-launching ROLE_HOST --respawn-mode)...", flush=True)
                capture_window_png(child_pid, run_dir / "d3_room_lobby.png")
                r_st, notes = mg.call("mrooms.start_session", {"roomId": room_id})
                battle_start_t = time.monotonic()
                print(f"[CBProbe] start_session err={r_st.get('error')} notes={[n['data']['name'] for n in notes]}", flush=True)

            if session_started and not respawn_shot and battle_start_t is not None:
                _, bstat_live = http_json("http://127.0.0.1:43173/api/battle-status", timeout=1.0)
                connected = int(bstat_live.get("active_connected_clients") or 0)
                elapsed_b = time.monotonic() - battle_start_t
                if connected >= 1 and conn_t is None:
                    conn_t = time.monotonic()
                    print(f"[CBProbe] ROLE_LOBBY connected to headless Host (elapsed={elapsed_b:.1f}s); waiting 10s for map load...", flush=True)
                if (conn_t is not None and (time.monotonic() - conn_t) >= 10.0) or elapsed_b >= 45.0:
                    respawn_shot = True
                    capture_window_png(child_pid, run_dir / "d3_respawn_screen.png")
                    print(f"[CBProbe] captured d3_respawn_screen.png (connected={connected}, elapsed={elapsed_b:.1f}s)", flush=True)
                    # Click blue spawn point (c6) then click bottom-right '加入战斗！'
                    click_rel(child_pid, 0.692, 0.365)
                    time.sleep(0.7)
                    click_rel(child_pid, 0.790, 0.945)
                    print("[CBProbe] clicked spawn point (0.692,0.365) and '加入战斗！' (0.790,0.945)", flush=True)
                    time.sleep(10.0)
                    capture_window_png(child_pid, run_dir / "d3_inflight_hud.png")
                    print("[CBProbe] captured d3_inflight_hud.png", flush=True)
                    (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")

            if opened_cb and not session_started and (time.monotonic() - hangar_t) >= 42.0:
                print(f"[CBProbe] stopping probe (room not joined yet); rpcs={rpcs}", flush=True)
                (client_rt / "graceful_stop.flag").write_text("stop\n", encoding="utf-8")
                break

            time.sleep(0.5)

        client_proc.wait(timeout=15)
        _, bstat = http_json("http://127.0.0.1:43173/api/battle-status")
        host_rt = Path(bstat.get("runtime_dir") or "")
        if host_rt and (host_rt / "headless.log").exists():
            hl = (host_rt / "headless.log").read_text(encoding="utf-8", errors="replace").splitlines()
            print("[CBProbe] Host respawn/pstate lines:", flush=True)
            for l in [x for x in hl if any(k in x for k in ("Host 0x60", "HOST_PSTATE_CHG", "HOST_ECON_SENT", "HOST_VEH_REQ_RX", "HOST_VEH_CHANGE", "HOST_RESPAWN_RX", "initRole", "setDamageMode", "TANK_STATE", "activated player unit"))][:65]:
                print(" ", l, flush=True)
        mg.call("mrooms.leave_room", {"roomId": room_id})
        print(f"[CBProbe] DONE: {run_dir}", flush=True)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
