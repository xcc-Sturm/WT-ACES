"""One-click direct-connect DX11 client launcher (CLI + stdlib tkinter GUI)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from .manager import DEFAULT_ACES_PATH, EXPECTED_ACES_SHA256, LAUNCHER_PATH, REPO_ROOT

CLIENT_SESSIONS_ROOT = os.path.join(REPO_ROOT, "runtime", "client-sessions")
PREFS_PATH = os.path.join(REPO_ROOT, "runtime", "client_prefs.json")
VALID_QUALITIES = ("ultralow", "low", "medium", "high")
VALID_RESOLUTIONS = ("800 x 600", "1280 x 720", "1600 x 900", "1920 x 1080")

_RES_RE = re.compile(r"^\s*(\d{3,5})\s*[xX]\s*(\d{3,5})\s*$")
_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")


class JoinError(RuntimeError):
    pass


def normalize_resolution(res: str) -> str:
    m = _RES_RE.match(res or "")
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        if w >= 320 and h >= 240:
            return f"{w} x {h}"
    return (res or "1280 x 720").strip()


def sanitize_slug(text: str) -> str:
    s = _SLUG_RE.sub("_", (text or "player").strip()).strip("_")
    return (s[:24] or "player")


def compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def verify_local_aces(aces_path: str, expected_sha256: str) -> dict[str, Any]:
    if not aces_path or not os.path.isfile(aces_path):
        raise JoinError(f"未找到客户端文件 aces.exe: {aces_path}")
    actual = compute_sha256(aces_path)
    expected = (expected_sha256 or EXPECTED_ACES_SHA256).upper()
    if actual != expected:
        raise JoinError(
            f"客户端版本指纹不匹配！本地 aces.exe SHA-256={actual}，服务端要求={expected}"
        )
    return {
        "aces_path": aces_path,
        "size_bytes": os.path.getsize(aces_path),
        "sha256": actual,
        "verified": True,
    }


def _http_json(
    method: str,
    url: str,
    *,
    body: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, Any]]:
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"error": raw}
        return exc.code, payload
    except OSError as exc:
        raise JoinError(f"无法连接控制面 {url}: {exc}") from exc


def fetch_join_info(server_url: str, timeout: float = 8.0) -> dict[str, Any]:
    base = server_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    code, payload = _http_json("GET", f"{base}/api/join-info", timeout=timeout)
    if code != 200 or not payload.get("ok"):
        raise JoinError(f"查询房间信息失败 (HTTP {code}): {payload.get('error', payload)}")
    return payload


def request_join_ticket(
    server_url: str,
    nick: str,
    room_key: str = "",
    user_id: int | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    base = server_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    body: dict[str, Any] = {"nick": nick, "room_key": room_key or ""}
    if user_id is not None:
        body["user_id"] = int(user_id)
    code, payload = _http_json("POST", f"{base}/api/join", body=body, timeout=timeout)
    if code != 200 or not payload.get("ok"):
        raise JoinError(f"加入战局被拒绝 (HTTP {code}): {payload.get('error', payload)}")
    return payload


def derive_local_user_id(nick: str) -> int:
    digest = hashlib.sha256((nick or "player").strip().lower().encode("utf-8")).hexdigest()
    return 10000 + (int(digest[:8], 16) % 890000)


def resolve_runtime_dir(nick: str, session_id: int, override: str = "") -> str:
    if override and override.strip():
        return os.path.abspath(override.strip())
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = sanitize_slug(nick)
    return os.path.abspath(os.path.join(CLIENT_SESSIONS_ROOT, f"{slug}-s{session_id}-{ts}"))


def build_peer_command(
    *,
    launcher_path: str,
    aces_path: str,
    runtime_dir: str,
    connect_ip: str,
    port: int,
    session_id: int,
    user_id: int,
    nick: str,
    room_key: str = "",
    headless: bool = False,
    resolution: str = "1280 x 720",
    quality: str = "low",
    sound: bool = False,
    timeout_sec: int = 0,
    exit_on_settle_sec: int = -1,
) -> list[str]:
    qual = quality if quality in VALID_QUALITIES else "low"
    res = normalize_resolution(resolution)
    cmd = [
        launcher_path,
        "--aces", aces_path,
        "--role", "peer",
        "--runtime", runtime_dir,
        "--connect-ip", connect_ip,
        "--port", str(int(port)),
        "--session-id", str(int(session_id)),
        "--user-id", str(int(user_id)),
        "--nick", nick,
        "--timeout-sec", str(max(0, int(timeout_sec))),
        "--exit-mode", "graceful",
    ]
    if room_key:
        cmd += ["--key", room_key]
    if not headless:
        cmd += ["--windowed", "--resolution", res, "--quality", qual]
        if sound:
            cmd += ["--sound"]
    if exit_on_settle_sec >= 0:
        cmd += ["--exit-on-settle-sec", str(int(exit_on_settle_sec))]
    return cmd


def load_prefs(path: str = PREFS_PATH) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "server_url": "http://127.0.0.1:18080",
        "nick": "Player",
        "resolution": "1280 x 720",
        "quality": "low",
        "sound": False,
        "aces_path": DEFAULT_ACES_PATH,
        "direct_mode": False,
        "connect_ip": "10.149.172.5",
        "port": "20010",
        "session_id": "",
    }
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in defaults:
                if k in raw:
                    defaults[k] = raw[k]
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return defaults


def save_prefs(prefs: dict[str, Any], path: str = PREFS_PATH) -> None:
    safe = {
        "server_url": str(prefs.get("server_url", "")),
        "nick": str(prefs.get("nick", "")),
        "resolution": str(prefs.get("resolution", "1280 x 720")),
        "quality": str(prefs.get("quality", "low")),
        "sound": bool(prefs.get("sound", False)),
        "aces_path": str(prefs.get("aces_path", DEFAULT_ACES_PATH)),
        "direct_mode": bool(prefs.get("direct_mode", False)),
        "connect_ip": str(prefs.get("connect_ip", "")),
        "port": str(prefs.get("port", "20010")),
        "session_id": str(prefs.get("session_id", "")),
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(safe, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def prepare_join_plan(
    *,
    server_url: str = "",
    connect_ip: str = "",
    port: int = 20010,
    session_id: int | None = None,
    nick: str = "Player",
    room_key: str = "",
    user_id: int | None = None,
    aces_path: str = DEFAULT_ACES_PATH,
    launcher_path: str = LAUNCHER_PATH,
    runtime_dir: str = "",
    headless: bool = False,
    resolution: str = "1280 x 720",
    quality: str = "low",
    sound: bool = False,
    timeout_sec: int = 0,
    exit_on_settle_sec: int = -1,
    skip_hash_check: bool = False,
) -> dict[str, Any]:
    if not os.path.isfile(launcher_path):
        raise JoinError(f"未找到启动器 wt_aces_launcher.exe: {launcher_path}")

    ticket: dict[str, Any]
    if server_url and server_url.strip():
        ticket = request_join_ticket(server_url, nick=nick, room_key=room_key, user_id=user_id)
        eff_ip = str(ticket["connect_ip"])
        eff_port = int(ticket["port"])
        eff_sid = int(ticket["session_id"])
        eff_uid = int(ticket["user_id"])
        eff_nick = str(ticket["nick"])
        eff_key = str(ticket.get("room_key", ""))
        expected_sha = str(ticket.get("aces_sha256", EXPECTED_ACES_SHA256))
    else:
        if not connect_ip or session_id is None:
            raise JoinError("直连模式必须提供 --connect-ip 和 --session-id（或使用 --server）")
        eff_ip = connect_ip.strip()
        eff_port = int(port)
        eff_sid = int(session_id)
        eff_nick = (nick or "Player").strip()
        eff_uid = int(user_id) if user_id is not None else derive_local_user_id(eff_nick)
        eff_key = room_key or ""
        expected_sha = EXPECTED_ACES_SHA256
        ticket = {
            "ok": True,
            "mode": "direct",
            "connect_ip": eff_ip,
            "port": eff_port,
            "session_id": eff_sid,
            "user_id": eff_uid,
            "nick": eff_nick,
            "aces_sha256": expected_sha,
        }

    aces_info = {"aces_path": aces_path, "verified": False, "skipped": skip_hash_check}
    if not skip_hash_check:
        aces_info = verify_local_aces(aces_path, expected_sha)

    rt_dir = resolve_runtime_dir(eff_nick, eff_sid, override=runtime_dir)
    cmd = build_peer_command(
        launcher_path=launcher_path,
        aces_path=aces_path,
        runtime_dir=rt_dir,
        connect_ip=eff_ip,
        port=eff_port,
        session_id=eff_sid,
        user_id=eff_uid,
        nick=eff_nick,
        room_key=eff_key,
        headless=headless,
        resolution=resolution,
        quality=quality,
        sound=sound,
        timeout_sec=timeout_sec,
        exit_on_settle_sec=exit_on_settle_sec,
    )
    return {
        "ticket": {k: v for k, v in ticket.items() if k != "room_key"},
        "requires_key": bool(eff_key),
        "aces": aces_info,
        "runtime_dir": rt_dir,
        "headless": headless,
        "cmd": cmd,
    }


def run_gui(*, smoke_test: bool = False) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    prefs = load_prefs()
    root = tk.Tk()
    root.title("WT ACES Server — 一键直连客户端")
    root.geometry("560x500")
    root.resizable(False, False)

    state: dict[str, Any] = {"proc": None, "runtime_dir": ""}

    var_direct = tk.BooleanVar(value=bool(prefs["direct_mode"]))
    var_server = tk.StringVar(value=str(prefs["server_url"]))
    var_ip = tk.StringVar(value=str(prefs["connect_ip"]))
    var_port = tk.StringVar(value=str(prefs["port"]))
    var_sid = tk.StringVar(value=str(prefs["session_id"]))
    var_nick = tk.StringVar(value=str(prefs["nick"]))
    var_key = tk.StringVar(value="")
    var_res = tk.StringVar(value=str(prefs["resolution"]))
    var_qual = tk.StringVar(value=str(prefs["quality"]))
    var_sound = tk.BooleanVar(value=bool(prefs["sound"]))
    var_aces = tk.StringVar(value=str(prefs["aces_path"]))
    var_room = tk.StringVar(value="房间信息：点击“刷新房间信息”查看当前战局")
    var_status = tk.StringVar(value="就绪")

    frm = ttk.Frame(root, padding=14)
    frm.pack(fill="both", expand=True)

    ttk.Label(frm, text="WT ACES Server — 局域网原生联机直连器", font=("Microsoft YaHei UI", 12, "bold")).pack(
        anchor="w", pady=(0, 8)
    )

    mode_frame = ttk.Frame(frm)
    mode_frame.pack(fill="x", pady=(0, 6))
    ttk.Radiobutton(mode_frame, text="控制面自动加入 (HTTP)", variable=var_direct, value=False).pack(side="left", padx=(0, 14))
    ttk.Radiobutton(mode_frame, text="直连 UDP (IP + 端口 + 会话ID)", variable=var_direct, value=True).pack(side="left")

    cp_box = ttk.LabelFrame(frm, text="控制面地址", padding=8)
    cp_box.pack(fill="x", pady=4)
    cp_row = ttk.Frame(cp_box)
    cp_row.pack(fill="x")
    ttk.Entry(cp_row, textvariable=var_server).pack(side="left", fill="x", expand=True, padx=(0, 8))
    btn_refresh = ttk.Button(cp_row, text="刷新房间信息")
    btn_refresh.pack(side="right")
    ttk.Label(cp_box, textvariable=var_room, foreground="#333333").pack(anchor="w", pady=(6, 0))

    dp_box = ttk.LabelFrame(frm, text="直连 UDP 参数", padding=8)
    dp_box.pack(fill="x", pady=4)
    for col, (lbl, var, w) in enumerate(
        (("服务端 IP:", var_ip, 16), ("端口:", var_port, 7), ("Session ID:", var_sid, 12))
    ):
        ttk.Label(dp_box, text=lbl).grid(row=0, column=col * 2, sticky="w", padx=(0 if col == 0 else 8, 4))
        ttk.Entry(dp_box, textvariable=var, width=w).grid(row=0, column=col * 2 + 1, sticky="w")

    pl_box = ttk.LabelFrame(frm, text="玩家与显示设置", padding=8)
    pl_box.pack(fill="x", pady=4)
    ttk.Label(pl_box, text="昵称:").grid(row=0, column=0, sticky="w", pady=3)
    ttk.Entry(pl_box, textvariable=var_nick, width=22).grid(row=0, column=1, sticky="w", padx=6, pady=3)
    ttk.Label(pl_box, text="房间密码:").grid(row=0, column=2, sticky="w", padx=(10, 0), pady=3)
    ttk.Entry(pl_box, textvariable=var_key, show="*", width=18).grid(row=0, column=3, sticky="w", padx=6, pady=3)

    ttk.Label(pl_box, text="分辨率:").grid(row=1, column=0, sticky="w", pady=3)
    ttk.Combobox(pl_box, textvariable=var_res, values=VALID_RESOLUTIONS, width=19).grid(
        row=1, column=1, sticky="w", padx=6, pady=3
    )
    ttk.Label(pl_box, text="画质:").grid(row=1, column=2, sticky="w", padx=(10, 0), pady=3)
    ttk.Combobox(pl_box, textvariable=var_qual, values=VALID_QUALITIES, state="readonly", width=15).grid(
        row=1, column=3, sticky="w", padx=6, pady=3
    )

    ttk.Checkbutton(pl_box, text="启用声音 (FMOD)", variable=var_sound).grid(row=2, column=0, columnspan=2, sticky="w", pady=3)

    aces_row = ttk.Frame(frm)
    aces_row.pack(fill="x", pady=6)
    ttk.Label(aces_row, text="aces.exe:").pack(side="left")
    ttk.Entry(aces_row, textvariable=var_aces).pack(side="left", fill="x", expand=True, padx=6)

    def _browse_aces() -> None:
        picked = filedialog.askopenfilename(
            title="选择 aces.exe",
            filetypes=[("War Thunder Client", "aces.exe"), ("All Executables", "*.exe")],
        )
        if picked:
            var_aces.set(picked)

    ttk.Button(aces_row, text="浏览...", command=_browse_aces).pack(side="right")

    btn_row = ttk.Frame(frm)
    btn_row.pack(fill="x", pady=(10, 6))
    btn_join = ttk.Button(btn_row, text="加入战局 (启动 DX11)")
    btn_join.pack(side="left", padx=(0, 8))
    btn_stop = ttk.Button(btn_row, text="优雅停止客户端", state="disabled")
    btn_stop.pack(side="left")

    ttk.Label(frm, textvariable=var_status, foreground="#0055AA", wraplength=520).pack(anchor="w", pady=(6, 0))

    def _save_current_prefs() -> None:
        save_prefs(
            {
                "server_url": var_server.get().strip(),
                "nick": var_nick.get().strip(),
                "resolution": var_res.get().strip(),
                "quality": var_qual.get().strip(),
                "sound": var_sound.get(),
                "aces_path": var_aces.get().strip(),
                "direct_mode": var_direct.get(),
                "connect_ip": var_ip.get().strip(),
                "port": var_port.get().strip(),
                "session_id": var_sid.get().strip(),
            }
        )

    def _refresh_room() -> None:
        url = var_server.get().strip()
        if not url:
            var_room.set("房间信息：请先填写控制面地址")
            return
        btn_refresh.configure(state="disabled")
        var_room.set("正在查询房间信息...")

        def _worker() -> None:
            try:
                info = fetch_join_info(url)
                if info.get("ready"):
                    msg = (
                        f"RUNNING | 地图: {info.get('mission')} | 人数: "
                        f"{info.get('active_players')}/{info.get('max_players')} | "
                        f"密码: {'需要' if info.get('requires_key') else '无'} | "
                        f"{info.get('connect_ip')}:{info.get('port')} (sid={info.get('session_id')})"
                    )
                else:
                    msg = (
                        f"{info.get('state')} (暂无进行中战局) | "
                        f"密码: {'需要' if info.get('requires_key') else '无'} | "
                        f"版本: {info.get('aces_version')}"
                    )
                root.after(0, lambda: var_room.set(msg))
            except Exception as exc:
                root.after(0, lambda e=str(exc): var_room.set(f"查询失败: {e}"))
            finally:
                root.after(0, lambda: btn_refresh.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _launch() -> None:
        if state["proc"] is not None and state["proc"].poll() is None:
            messagebox.showinfo("提示", "客户端已在运行中。")
            return
        _save_current_prefs()
        btn_join.configure(state="disabled")
        var_status.set("正在校验客户端 SHA-256 与加入参数...")

        direct = var_direct.get()
        kwargs: dict[str, Any] = {
            "server_url": "" if direct else var_server.get().strip(),
            "connect_ip": var_ip.get().strip(),
            "port": int(var_port.get().strip() or "20010"),
            "session_id": int(var_sid.get().strip()) if (direct and var_sid.get().strip()) else None,
            "nick": var_nick.get().strip() or "Player",
            "room_key": var_key.get(),
            "aces_path": var_aces.get().strip(),
            "resolution": var_res.get().strip(),
            "quality": var_qual.get().strip(),
            "sound": var_sound.get(),
            "timeout_sec": 0,
        }

        def _worker() -> None:
            try:
                plan = prepare_join_plan(**kwargs)
                rt_dir = plan["runtime_dir"]
                os.makedirs(rt_dir, exist_ok=True)
                state["runtime_dir"] = rt_dir
                out_fh = open(os.path.join(rt_dir, "launcher_stdout.txt"), "wb")
                err_fh = open(os.path.join(rt_dir, "launcher_stderr.txt"), "wb")
                proc = subprocess.Popen(plan["cmd"], stdout=out_fh, stderr=err_fh)
                state["proc"] = proc
                root.after(
                    0,
                    lambda: (
                        btn_stop.configure(state="normal"),
                        var_status.set(
                            f"已启动 DX11 客户端 (PID={proc.pid}) -> "
                            f"{plan['ticket']['connect_ip']}:{plan['ticket']['port']} "
                            f"sid={plan['ticket']['session_id']} uid={plan['ticket']['user_id']}"
                        ),
                    ),
                )
                rc = proc.wait()
                out_fh.close()
                err_fh.close()
                root.after(
                    0,
                    lambda code=rc: (
                        btn_join.configure(state="normal"),
                        btn_stop.configure(state="disabled"),
                        var_status.set(f"客户端已退出 (exit_code={code})"),
                    ),
                )
            except Exception as exc:
                root.after(
                    0,
                    lambda e=str(exc): (
                        btn_join.configure(state="normal"),
                        btn_stop.configure(state="disabled"),
                        var_status.set(f"启动失败: {e}"),
                        messagebox.showerror("启动失败", e),
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def _stop() -> None:
        rt = state.get("runtime_dir", "")
        if rt and os.path.isdir(rt):
            flag = os.path.join(rt, "graceful_stop.flag")
            with open(flag, "w", encoding="utf-8") as f:
                f.write("stop\n")
            var_status.set("已发送优雅退出信号，等待客户端退出...")
            btn_stop.configure(state="disabled")

    btn_refresh.configure(command=_refresh_room)
    btn_join.configure(command=_launch)
    btn_stop.configure(command=_stop)

    if smoke_test:
        root.update_idletasks()
        root.destroy()
        print(json.dumps({"ok": True, "gui_smoke_test": True}, ensure_ascii=False))
        return 0

    root.mainloop()
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wt-aces-join", description="One-click DX11 client launcher for wt-aces-server")
    p.add_argument("--gui", action="store_true", help="Launch the stdlib tkinter GUI")
    p.add_argument("--gui-smoke-test", action="store_true", help="Verify GUI builds cleanly and exit")
    p.add_argument("--server", default="", help="Control plane URL (e.g. http://10.149.172.5:18080)")
    p.add_argument("--connect-ip", default="", help="Direct UDP server IP (fallback when --server omitted)")
    p.add_argument("--port", type=int, default=20010)
    p.add_argument("--session-id", type=int, default=None)
    p.add_argument("--nick", default="Player")
    p.add_argument("--room-key", default="")
    p.add_argument("--user-id", type=int, default=None)
    p.add_argument("--aces", default=DEFAULT_ACES_PATH)
    p.add_argument("--launcher", default=LAUNCHER_PATH)
    p.add_argument("--runtime-dir", default="")
    p.add_argument("--resolution", default="1280 x 720")
    p.add_argument("--quality", default="low", choices=VALID_QUALITIES)
    p.add_argument("--sound", action="store_true")
    p.add_argument("--headless", action="store_true", help="Launch headless peer (automated testing)")
    p.add_argument("--timeout-sec", type=int, default=0)
    p.add_argument("--exit-on-settle-sec", type=int, default=-1)
    p.add_argument("--dry-run", action="store_true", help="Validate & print launch plan without executing")
    p.add_argument("--skip-hash-check", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.gui_smoke_test:
        return run_gui(smoke_test=True)
    if args.gui:
        return run_gui(smoke_test=False)

    try:
        plan = prepare_join_plan(
            server_url=args.server,
            connect_ip=args.connect_ip,
            port=args.port,
            session_id=args.session_id,
            nick=args.nick,
            room_key=args.room_key,
            user_id=args.user_id,
            aces_path=args.aces,
            launcher_path=args.launcher,
            runtime_dir=args.runtime_dir,
            headless=args.headless,
            resolution=args.resolution,
            quality=args.quality,
            sound=args.sound,
            timeout_sec=args.timeout_sec,
            exit_on_settle_sec=args.exit_on_settle_sec,
            skip_hash_check=args.skip_hash_check,
        )
    except JoinError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    if args.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, **plan}, ensure_ascii=False, indent=2))
        return 0

    os.makedirs(plan["runtime_dir"], exist_ok=True)
    print(json.dumps({"ok": True, "launching": True, **plan}, ensure_ascii=False, indent=2), flush=True)
    proc = subprocess.run(plan["cmd"])
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
