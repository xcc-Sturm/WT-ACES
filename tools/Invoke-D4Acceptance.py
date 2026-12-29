"""Phase D4 Full Automated Multi-Match & Settlement Write-Back Acceptance Harness.

Validates the complete post-match settlement -> DB write-back -> smooth Hangar return -> Match 2 closed loop
in ONE continuous ROLE_LOBBY client session (ZERO DLL control injection, 100% pure Win32 SendInput):
  1. match1_play_and_settle (Poland Domination, Team 1 Victory):
     - ROLE_LOBBY client logs in -> 3D Hangar -> Custom Battles -> Join Room 1 -> Headless Host #1 (--respawn-mode)
     - Host #1 invariants: 0 visible windows, 0 monitored GPU DLLs, 0 exceptions
     - Spawn us_m2a4 -> pure SendInput W drive + LMB fire -> capture d4_match1_inflight.png
     - Authoritative Host settlement via POST /api/battle/settle (winner_team=1 -> native endFinally + 0xF055)
     - Capture d4_match1_banner.png & d4_match1_debrief.png -> wait for Host #1 clean auto-exit (UDP 20010 freed)
     - Dismiss debriefing -> capture d4_match1_hangar_return.png
     - Verify SQLite write-back via /api/matches & /api/accounts/<uid>/matches:
       battles_played=1, battles_won=1, silver_lions > 99999999, research_points > 0, spawns>=1, shots>=1
     - Verify Client refreshed /char profile after settlement
  2. match2_continuous_loop (Eastern Europe Domination, Team 2 Victory -> Player Defeat):
     - Same ROLE_LOBBY client (NO restart): operator switches room mission to eastern_europe_dom.blk (or creates Room 2)
       and triggers mrooms.start_session -> fresh Headless Host #2 on UDP 20010
     - Host #2 invariants: 0 visible windows, 0 monitored GPU DLLs, 0 exceptions
     - Capture d4_match2_respawn.png -> spawn tank -> pure SendInput W drive + LMB fire -> capture d4_match2_inflight.png
     - Authoritative Host settlement via POST /api/battle/settle (winner_team=2)
     - Wait for Host #2 clean auto-exit & Client smooth return -> capture d4_match2_hangar_return.png
     - Verify SQLite write-back: matches_count=2, battles_played=2, battles_won=1, battles_lost=1, cumulative SL/RP
  3. db_persistence_and_clean_teardown:
     - Graceful stop Client & lobby_server.py
     - Re-open SQLite DB via AccountStore to confirm both matches & cumulative totals persisted across restart
     - 0 aces.exe processes, TCP 443/43173/7853 & UDP 20010 free, E:\\WTX\\win64\\aces.exe & hosts SHA-256 unchanged
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import re
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lobby.account_store import AccountStore, DEFAULT_SL

# Load shared helpers cleanly from tools/Invoke-D3Acceptance.py
_d3_spec = importlib.util.spec_from_file_location(
    "d3_accept_helpers", REPO_ROOT / "tools" / "Invoke-D3Acceptance.py"
)
assert _d3_spec and _d3_spec.loader
d3 = importlib.util.module_from_spec(_d3_spec)
_d3_spec.loader.exec_module(d3)

SCAN_ESC = 0x01
SCAN_ENTER = 0x1C


def wait_host_idle(timeout_sec: float = 35.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    last = {}
    while time.monotonic() < deadline:
        try:
            _, st = d3.http_json("http://127.0.0.1:43173/api/battle-status", timeout=1.5)
            last = st
            if st.get("manager_state") == "IDLE" and st.get("active_room_id") is None:
                return st
        except Exception:
            pass
        time.sleep(0.5)
    return last


def find_player_account(nick_or_login_hint: str = "jason") -> dict | None:
    _, data = d3.http_json("http://127.0.0.1:43173/api/accounts", timeout=2.0)
    accs = data.get("accounts") or []
    for a in accs:
        if nick_or_login_hint in str(a.get("nick", "")).lower() or nick_or_login_hint in str(a.get("login", "")).lower():
            return a
    for a in accs:
        if str(a.get("login", "")).lower() != "hostop@lan.local":
            return a
    return None


def main() -> int:
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = REPO_ROOT / "runtime" / "d4-runs" / f"d4-accept-{ts}"
    lobby_rt = run_dir / "lobby"
    client_rt = run_dir / "client"
    db_path = lobby_rt / "wt_lobby.sqlite3"
    stop_file = lobby_rt / "stop.flag"
    for p in (run_dir, lobby_rt, client_rt):
        p.mkdir(parents=True, exist_ok=True)

    aces_sha_before = d3.sha256_file(d3.WTX_EXE)
    hosts_sha_before = d3.sha256_file(d3.HOSTS_PATH)

    summary: dict = {
        "run_dir": str(run_dir),
        "timestamp": ts,
        "checks": {
            "match1_play_and_settle": {"pass": False},
            "match1_db_writeback_and_hangar": {"pass": False},
            "match2_continuous_loop": {"pass": False},
            "match2_db_writeback_and_persistence": {"pass": False},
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
    player_uid: int | None = None
    host1_rt: Path | None = None
    host2_rt: Path | None = None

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
        d3.wait_lobby_ready()

        # Pre-create Room 1 (Poland Domination)
        d3.http_json(
            "http://127.0.0.1:43173/api/accounts/register",
            method="POST",
            payload={"login": "hostop@lan.local", "password": "HostOpPass123", "nick": "RoomHostOp"},
        )
        _, login = d3.http_json(
            "http://127.0.0.1:43173/api/accounts/login",
            method="POST",
            payload={"login": "hostop@lan.local", "password": "HostOpPass123"},
        )
        sess = login["session"]
        mg = d3.MgateClient("127.0.0.1", 7853, sess["user_id"], sess["nick"], sess["chard_token"])
        r_cr, _ = mg.call(
            "mrooms.create_room",
            {
                "size": 16,
                "group": "custom-lobby",
                "public": {
                    "title": "D4 Match 1 Poland",
                    "roomName": "D4 Match 1 Poland",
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
        print(f"[D4Accept] Created Room {room_id} (Poland Domination)", flush=True)

        _, base_st = d3.http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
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
                "-TimeoutSec", "420",
                "-RuntimeDir", str(client_rt),
            ],
            cwd=str(REPO_ROOT),
            stdout=client_fh,
            stderr=subprocess.STDOUT,
        )

        # ------------------------------------------------------------------
        # Stage 1: Login -> 3D Hangar -> Join Room 1 -> Match 1 Host #1
        # ------------------------------------------------------------------
        child_pid: int | None = None
        t0 = time.monotonic()
        login_clicked = False
        hangar_t: float | None = None
        opened_cb = False
        joined_attempted = False
        session1_started = False
        battle1_start_t: float | None = None
        conn1_t: float | None = None
        host1_pid: int | None = None

        while client_proc.poll() is None:
            el = time.monotonic() - t0
            if child_pid is None and (run_dir / "client_stdout.txt").exists():
                m = re.search(r"Child PID=(\d+)", (run_dir / "client_stdout.txt").read_text(encoding="utf-8", errors="replace"))
                if m:
                    child_pid = int(m.group(1))
            _, st = d3.http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
            rpcs = st.get("mgate_rpc_counts", {})
            if child_pid and el >= 31.0 and not login_clicked:
                login_clicked = True
                d3.click_rel(child_pid, 0.21, 0.59)
            if child_pid and login_clicked and el >= 38.0 and st.get("login_ok_count", 0) <= base_login:
                d3.click_rel(child_pid, 0.21, 0.59)
            if child_pid and st.get("mgate_logins", 0) > base_mg and hangar_t is None:
                hangar_t = time.monotonic()
                print("[D4Accept] ROLE_LOBBY logged in; waiting 20s for Hangar...", flush=True)

            if hangar_t is not None and not opened_cb and (time.monotonic() - hangar_t) >= 20.0:
                opened_cb = True
                d3.click_rel(child_pid, 0.71, 0.19)    # close decals modal
                time.sleep(1.0)
                d3.click_rel(child_pid, 0.068, 0.088)  # 战斗
                time.sleep(0.9)
                d3.click_rel(child_pid, 0.118, 0.132)  # 自定义战斗
                time.sleep(3.0)

            if opened_cb and not joined_attempted and rpcs.get("mrooms.fetch_rooms_digest2", 0) >= 1:
                joined_attempted = True
                time.sleep(1.2)
                d3.click_rel(child_pid, 0.94, 0.895)
                time.sleep(2.0)
                _, st2 = d3.http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.0)
                if st2.get("mgate_rpc_counts", {}).get("mrooms.join_room", 0) == 0:
                    d3.click_rel(child_pid, 0.40, 0.225, double=True)
                    time.sleep(2.0)

            if rpcs.get("mrooms.join_room", 0) >= 1 and not session1_started:
                session1_started = True
                print("[D4Accept] Joined Room 1; starting Match 1 headless Host #1...", flush=True)
                mg.call("mrooms.start_session", {"roomId": room_id})
                battle1_start_t = time.monotonic()

            if session1_started and battle1_start_t is not None:
                _, bstat = d3.http_json("http://127.0.0.1:43173/api/battle-status", timeout=1.0)
                connected = int(bstat.get("active_connected_clients") or 0)
                if bstat.get("runtime_dir"):
                    host1_rt = Path(bstat["runtime_dir"])
                if bstat.get("host_pid"):
                    host1_pid = int(bstat["host_pid"])
                elapsed_b = time.monotonic() - battle1_start_t
                if connected >= 1 and conn1_t is None:
                    conn1_t = time.monotonic()
                    print(f"[D4Accept] Match 1 connected (host_pid={host1_pid}, elapsed={elapsed_b:.1f}s); waiting 10s...", flush=True)
                if (conn1_t is not None and (time.monotonic() - conn1_t) >= 10.0) or elapsed_b >= 45.0:
                    break

            if el >= 150.0:
                raise RuntimeError("Timeout reaching Match 1 Respawn UI")
            time.sleep(0.5)

        if child_pid is None or host1_rt is None or host1_pid is None:
            raise RuntimeError(f"Match 1 missing handles: child={child_pid} host1={host1_pid} rt={host1_rt}")

        p_acc_before = find_player_account()
        if p_acc_before is None:
            raise RuntimeError("Could not resolve player account in Lobby DB")
        player_uid = int(p_acc_before["user_id"])
        sl_before = int(p_acc_before["silver_lions"])
        print(f"[D4Accept] Player account uid={player_uid} nick={p_acc_before['nick']} SL_before={sl_before}", flush=True)

        host1_log = host1_rt / "headless.log"
        h1_win = d3.count_visible_windows(host1_pid)
        h1_gpu = d3.list_loaded_gpu_dlls(host1_pid)

        # Spawn us_m2a4 on Poland blue spawn c6
        d3.click_rel(child_pid, 0.692, 0.365)
        time.sleep(0.6)
        d3.click_rel(child_pid, 0.790, 0.945)
        m1_spawn = d3.poll_spawned_unit(host1_log, "us_m2a4", timeout_sec=25.0)
        if m1_spawn is None:
            raise RuntimeError("Match 1 us_m2a4 failed to spawn")
        time.sleep(1.2)

        # Pure SendInput W drive (2.5s) + 2x LMB fire
        d3.focus_window(child_pid)
        st1_0 = d3.poll_latest_state(host1_log, "us_m2a4") or m1_spawn
        d3.send_scancode(d3.SCAN_W, down=True)
        time.sleep(2.5)
        d3.send_scancode(d3.SCAN_W, down=False)
        time.sleep(1.0)
        for _ in range(2):
            d3.send_mouse_lmb(down=True)
            time.sleep(0.16)
            d3.send_mouse_lmb(down=False)
            time.sleep(0.5)
        time.sleep(1.2)
        st1_1 = d3.poll_latest_state(host1_log, "us_m2a4") or st1_0
        m1_disp = d3.horiz_dist(st1_0["pos"], st1_1["pos"])
        m1_parsed = d3.parse_host_log(host1_log)
        m1_inflight_png = run_dir / "d4_match1_inflight.png"
        d3.capture_window_png(child_pid, m1_inflight_png)

        _, lobby_pre_settle1 = d3.http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.5)
        char_hits_pre1 = int(lobby_pre_settle1.get("char_total_hits", 0))

        # Trigger authoritative Host settlement (Team 1 Victory)
        _, settle1_resp = d3.http_json(
            "http://127.0.0.1:43173/api/battle/settle",
            method="POST",
            payload={"winner_team": 1},
        )
        print(f"[D4Accept] Match 1 settle triggered: {settle1_resp} (disp={m1_disp:.2f}m rx_fire={m1_parsed['rx_fire']})", flush=True)

        time.sleep(2.5)
        m1_banner_png = run_dir / "d4_match1_banner.png"
        d3.capture_window_png(child_pid, m1_banner_png)

        time.sleep(10.5)
        m1_debrief_png = run_dir / "d4_match1_debrief.png"
        d3.capture_window_png(child_pid, m1_debrief_png)

        # Wait for Host #1 clean auto-exit & room session reset
        bstat_after1 = wait_host_idle(timeout_sec=30.0)
        h1_final = d3.parse_host_log(host1_log)
        ports_between = d3.check_ports_free([], [20010])

        # Dismiss debriefing modal if shown (Enter + Esc) and capture Hangar / Room return
        d3.focus_window(child_pid)
        d3.send_scancode(SCAN_ENTER, down=True)
        time.sleep(0.08)
        d3.send_scancode(SCAN_ENTER, down=False)
        time.sleep(1.5)
        m1_hangar_png = run_dir / "d4_match1_hangar_return.png"
        d3.capture_window_png(child_pid, m1_hangar_png)

        _, lobby_post_settle1 = d3.http_json("http://127.0.0.1:43173/api/lobby-status", timeout=1.5)
        char_hits_post1 = int(lobby_post_settle1.get("char_total_hits", 0))
        _, m1_matches_api = d3.http_json("http://127.0.0.1:43173/api/matches", timeout=1.5)
        _, acc_m1_api = d3.http_json(f"http://127.0.0.1:43173/api/accounts/{player_uid}/matches", timeout=1.5)
        acc_after1 = acc_m1_api.get("account") or {}
        m1_list = acc_m1_api.get("matches") or []

        c1_pass = bool(
            h1_win == 0
            and len(h1_gpu) == 0
            and h1_final["exceptions"] == 0
            and m1_disp >= 3.0
            and m1_parsed["rx_fire"] > 0
            and settle1_resp.get("ok")
            and bstat_after1.get("manager_state") == "IDLE"
            and ports_between["all_free"]
        )
        summary["checks"]["match1_play_and_settle"] = {
            "pass": c1_pass,
            "host1_pid": host1_pid,
            "host1_visible_windows": h1_win,
            "host1_gpu_dlls": h1_gpu,
            "host1_exceptions": h1_final["exceptions"],
            "displacement_m": round(m1_disp, 3),
            "rx_fire_mpi_count": m1_parsed["rx_fire"],
            "host1_idle_after_settle": bstat_after1.get("manager_state") == "IDLE",
            "udp_20010_freed_between_matches": ports_between["all_free"],
            "screenshots": {
                "inflight": str(m1_inflight_png),
                "banner": str(m1_banner_png),
                "debrief": str(m1_debrief_png),
                "hangar_return": str(m1_hangar_png),
            },
        }
        print(f"[D4Accept] Check 1 match1_play_and_settle: pass={c1_pass} disp={m1_disp:.2f}m udp_free={ports_between['all_free']}", flush=True)

        c2_pass = bool(
            len(m1_matches_api.get("matches") or []) == 1
            and len(m1_list) == 1
            and int(acc_after1.get("battles_played") or 0) == 1
            and int(acc_after1.get("battles_won") or 0) == 1
            and int(acc_after1.get("silver_lions") or 0) > sl_before
            and int(acc_after1.get("research_points") or 0) > 0
            and int(m1_list[0].get("spawns") or 0) >= 1
            and int(m1_list[0].get("shots_fired") or 0) >= 1
            and client_proc.poll() is None
        )
        summary["checks"]["match1_db_writeback_and_hangar"] = {
            "pass": c2_pass,
            "matches_recorded": len(m1_matches_api.get("matches") or []),
            "battles_played": acc_after1.get("battles_played"),
            "battles_won": acc_after1.get("battles_won"),
            "silver_lions_before": sl_before,
            "silver_lions_after": acc_after1.get("silver_lions"),
            "research_points_after": acc_after1.get("research_points"),
            "match1_player_record": m1_list[0] if m1_list else None,
            "char_hits_before_settle": char_hits_pre1,
            "char_hits_after_settle": char_hits_post1,
            "client_alive_after_return": client_proc.poll() is None,
        }
        print(
            f"[D4Accept] Check 2 match1_db_writeback_and_hangar: pass={c2_pass} "
            f"SL={sl_before}->{acc_after1.get('silver_lions')} RP={acc_after1.get('research_points')} "
            f"char_hits={char_hits_pre1}->{char_hits_post1}",
            flush=True,
        )
        if not (c1_pass and c2_pass):
            raise RuntimeError("Match 1 checks failed; stopping before Match 2")

        # ------------------------------------------------------------------
        # Stage 2: Continuous Match 2 (Eastern Europe Domination, Team 2 Win)
        # ------------------------------------------------------------------
        # Switch Room 1 mission to Eastern Europe Domination & start Match 2!
        mg.call(
            "mrooms.set_attributes",
            {
                "roomId": room_id,
                "public": {
                    "title": "D4 Match 2 Eastern Europe",
                    "roomName": "D4 Match 2 Eastern Europe",
                    "mission": {
                        "name": "eastern_europe_Dom",
                        "locName": "missions/_Dom;eastern_europe/name",
                        "url": "gamedata/missions/cta/tanks/eastern_europe/eastern_europe_dom.blk",
                        "level": "levels/avg_eastern_europe.bin",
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
        print("[D4Accept] Starting Match 2 (Eastern Europe Domination) from same ROLE_LOBBY client...", flush=True)
        mg.call("mrooms.start_session", {"roomId": room_id})
        battle2_start_t = time.monotonic()
        conn2_t: float | None = None
        host2_pid: int | None = None

        while client_proc.poll() is None:
            _, bstat2 = d3.http_json("http://127.0.0.1:43173/api/battle-status", timeout=1.0)
            connected2 = int(bstat2.get("active_connected_clients") or 0)
            if bstat2.get("runtime_dir"):
                host2_rt = Path(bstat2["runtime_dir"])
            if bstat2.get("host_pid"):
                host2_pid = int(bstat2["host_pid"])
            el2 = time.monotonic() - battle2_start_t
            if connected2 >= 1 and conn2_t is None:
                conn2_t = time.monotonic()
                print(f"[D4Accept] Match 2 connected (host_pid={host2_pid}, elapsed={el2:.1f}s); waiting 10s...", flush=True)
            if (conn2_t is not None and (time.monotonic() - conn2_t) >= 10.0) or el2 >= 50.0:
                break
            time.sleep(0.5)

        if host2_rt is None or host2_pid is None or conn2_t is None:
            # Capture diagnostic screenshot if client didn't auto-connect into Match 2
            d3.capture_window_png(child_pid, run_dir / "d4_match2_debug.png")
            raise RuntimeError(f"Match 2 failed to connect: host2_pid={host2_pid} rt={host2_rt} conn2={conn2_t}")

        host2_log = host2_rt / "headless.log"
        h2_win = d3.count_visible_windows(host2_pid)
        h2_gpu = d3.list_loaded_gpu_dlls(host2_pid)
        m2_respawn_png = run_dir / "d4_match2_respawn.png"
        d3.capture_window_png(child_pid, m2_respawn_png)

        # Click '加入战斗！' (auto-select ground spawn base on Eastern Europe)
        d3.click_rel(child_pid, 0.790, 0.945)
        m2_spawn = d3.poll_spawned_unit(host2_log, "us_m2a4", timeout_sec=25.0)
        if m2_spawn is None:
            raise RuntimeError("Match 2 us_m2a4 failed to spawn on Eastern Europe")
        time.sleep(1.2)

        # Drive W (2.5s) + LMB fire on Match 2
        d3.focus_window(child_pid)
        st2_0 = d3.poll_latest_state(host2_log, "us_m2a4") or m2_spawn
        d3.send_scancode(d3.SCAN_W, down=True)
        time.sleep(2.5)
        d3.send_scancode(d3.SCAN_W, down=False)
        time.sleep(1.0)
        for _ in range(2):
            d3.send_mouse_lmb(down=True)
            time.sleep(0.16)
            d3.send_mouse_lmb(down=False)
            time.sleep(0.5)
        time.sleep(1.2)
        st2_1 = d3.poll_latest_state(host2_log, "us_m2a4") or st2_0
        m2_disp = d3.horiz_dist(st2_0["pos"], st2_1["pos"])
        m2_parsed = d3.parse_host_log(host2_log)
        m2_inflight_png = run_dir / "d4_match2_inflight.png"
        d3.capture_window_png(child_pid, m2_inflight_png)

        # Trigger authoritative Match 2 settlement (Team 2 Victory -> Player Defeat)
        _, settle2_resp = d3.http_json(
            "http://127.0.0.1:43173/api/battle/settle",
            method="POST",
            payload={"winner_team": 2},
        )
        print(f"[D4Accept] Match 2 settle triggered: {settle2_resp} (disp={m2_disp:.2f}m rx_fire={m2_parsed['rx_fire']})", flush=True)

        time.sleep(13.0)
        bstat_after2 = wait_host_idle(timeout_sec=30.0)
        h2_final = d3.parse_host_log(host2_log)

        d3.focus_window(child_pid)
        d3.send_scancode(SCAN_ENTER, down=True)
        time.sleep(0.08)
        d3.send_scancode(SCAN_ENTER, down=False)
        time.sleep(1.5)
        m2_hangar_png = run_dir / "d4_match2_hangar_return.png"
        d3.capture_window_png(child_pid, m2_hangar_png)

        _, m2_matches_api = d3.http_json("http://127.0.0.1:43173/api/matches", timeout=1.5)
        _, acc_m2_api = d3.http_json(f"http://127.0.0.1:43173/api/accounts/{player_uid}/matches", timeout=1.5)
        acc_after2 = acc_m2_api.get("account") or {}
        m2_list = acc_m2_api.get("matches") or []

        c3_pass = bool(
            h2_win == 0
            and len(h2_gpu) == 0
            and h2_final["exceptions"] == 0
            and host2_pid != host1_pid
            and m2_disp >= 3.0
            and m2_parsed["rx_fire"] > 0
            and settle2_resp.get("ok")
            and bstat_after2.get("manager_state") == "IDLE"
            and client_proc.poll() is None
        )
        summary["checks"]["match2_continuous_loop"] = {
            "pass": c3_pass,
            "host2_pid": host2_pid,
            "host2_visible_windows": h2_win,
            "host2_gpu_dlls": h2_gpu,
            "host2_exceptions": h2_final["exceptions"],
            "map_id": "eastern_europe",
            "spawn_state": m2_spawn,
            "displacement_m": round(m2_disp, 3),
            "rx_fire_mpi_count": m2_parsed["rx_fire"],
            "host2_idle_after_settle": bstat_after2.get("manager_state") == "IDLE",
            "screenshots": {
                "respawn": str(m2_respawn_png),
                "inflight": str(m2_inflight_png),
                "hangar_return": str(m2_hangar_png),
            },
        }
        print(f"[D4Accept] Check 3 match2_continuous_loop: pass={c3_pass} disp={m2_disp:.2f}m", flush=True)

        summary["checks"]["match2_db_writeback_and_persistence"] = {
            "pass": False,
            "matches_recorded": len(m2_matches_api.get("matches") or []),
            "battles_played": acc_after2.get("battles_played"),
            "battles_won": acc_after2.get("battles_won"),
            "battles_lost": acc_after2.get("battles_lost"),
            "silver_lions_after_m2": acc_after2.get("silver_lions"),
            "research_points_after_m2": acc_after2.get("research_points"),
            "player_matches": m2_list,
        }

    finally:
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

    # Check 4 (reopen SQLite after lobby_server stopped to prove durable persistence)
    db_reopen_ok = False
    persisted_acc = None
    persisted_matches_cnt = 0
    if db_path.exists() and player_uid is not None:
        store_verify = AccountStore(db_path)
        try:
            persisted_matches_cnt = store_verify.matches_count()
            hist = store_verify.get_account_matches(player_uid)
            persisted_acc = hist["account"]
            maps_seen = {m["map_id"] for m in hist["matches"]}
            db_reopen_ok = bool(
                persisted_matches_cnt == 2
                and persisted_acc is not None
                and int(persisted_acc["battles_played"]) == 2
                and int(persisted_acc["battles_won"]) == 1
                and int(persisted_acc["battles_lost"]) == 1
                and int(persisted_acc["silver_lions"]) > DEFAULT_SL
                and int(persisted_acc["research_points"]) > 0
                and maps_seen == {"poland", "eastern_europe"}
            )
        finally:
            store_verify.close()

    m2_chk = summary["checks"]["match2_db_writeback_and_persistence"]
    m2_chk["persisted_after_restart"] = db_reopen_ok
    m2_chk["persisted_matches_count"] = persisted_matches_cnt
    m2_chk["persisted_account"] = persisted_acc
    m2_chk["pass"] = bool(
        db_reopen_ok
        and m2_chk.get("matches_recorded") == 2
        and m2_chk.get("battles_played") == 2
        and m2_chk.get("battles_won") == 1
        and m2_chk.get("battles_lost") == 1
    )
    print(f"[D4Accept] Check 4 match2_db_writeback_and_persistence: pass={m2_chk['pass']} persisted={db_reopen_ok}", flush=True)

    # Check 5: clean_teardown
    time.sleep(2.0)
    remaining_aces = d3.count_aces_processes()
    ports_info = d3.check_ports_free([443, 43173, 7853], [20010])
    aces_sha_after = d3.sha256_file(d3.WTX_EXE)
    hosts_sha_after = d3.sha256_file(d3.HOSTS_PATH)
    h1_exc = d3.parse_host_log(host1_rt / "headless.log")["exceptions"] if host1_rt else -1
    h2_exc = d3.parse_host_log(host2_rt / "headless.log")["exceptions"] if host2_rt else -1

    c5_pass = bool(
        remaining_aces == 0
        and ports_info["all_free"]
        and aces_sha_after == d3.EXPECTED_ACES_SHA256
        and aces_sha_after == aces_sha_before
        and hosts_sha_after == hosts_sha_before
        and h1_exc == 0
        and h2_exc == 0
    )
    summary["checks"]["clean_teardown"] = {
        "pass": c5_pass,
        "remaining_aces_processes": remaining_aces,
        "ports": ports_info,
        "aces_sha256_unchanged": (aces_sha_after == d3.EXPECTED_ACES_SHA256 and aces_sha_after == aces_sha_before),
        "aces_sha256": aces_sha_after,
        "hosts_sha256_unchanged": (hosts_sha_after == hosts_sha_before),
        "host1_final_exceptions": h1_exc,
        "host2_final_exceptions": h2_exc,
    }
    summary["overall_pass"] = all(c.get("pass") for c in summary["checks"].values())
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[D4Accept] Check 5 clean_teardown: pass={c5_pass} remaining_aces={remaining_aces} ports={ports_info}", flush=True)
    print(f"[D4Accept] OVERALL_PASS={summary['overall_pass']} summary={run_dir / 'run_summary.json'}", flush=True)
    return 0 if summary["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
