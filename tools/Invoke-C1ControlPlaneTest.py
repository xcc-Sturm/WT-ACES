#!/usr/bin/env python3
"""C1 end-to-end verification: HTTP/CLI control plane, native kick, mission switch, and auto-rotation."""

import argparse
from datetime import datetime
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
A52A_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A52aLanPath.py")
CTL_PS1 = os.path.join(REPO_ROOT, "tools", "Invoke-ServerCtl.ps1")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_c1", A51_PATH)
a52a = load_module("a52a_lan_for_c1", A52A_PATH)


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


def run_ctl_cli(args):
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", CTL_PS1] + args
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    data = None
    try:
        data = json.loads(proc.stdout)
    except Exception:
        pass
    return proc.returncode, data, proc.stdout, proc.stderr


def wait_players(base_url, token, expected_uids, timeout_sec=60.0, require_spawned=True):
    deadline = time.monotonic() + timeout_sec
    last = None
    while time.monotonic() < deadline:
        code, data = api_call(base_url, "GET", "/api/players", token=token)
        if code == 200:
            last = data
            ready_uids = set()
            for p in data.get("players", []):
                if not p.get("active"):
                    continue
                if require_spawned and (not p.get("unit") or p.get("dm_total_parts", 0) <= 0):
                    continue
                ready_uids.add(p.get("uid"))
            if set(expected_uids).issubset(ready_uids):
                return True, data
        time.sleep(0.5)
    return False, last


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


def run_c1_suite(run_dir, lan_ip, udp_port, api_port, api_token):
    base_url = f"http://127.0.0.1:{api_port}"
    runs_root = os.path.join(run_dir, "control-runs")
    os.makedirs(runs_root, exist_ok=True)
    d_out_path = os.path.join(run_dir, "daemon.stdout.txt")
    d_err_path = os.path.join(run_dir, "daemon.stderr.txt")
    d_out = open(d_out_path, "wb")
    d_err = open(d_err_path, "wb")

    daemon_cmd = [
        sys.executable, "-m", "control.cli", "serve",
        "--api-host", "127.0.0.1",
        "--api-port", str(api_port),
        "--api-token", api_token,
        "--bind-ip", lan_ip,
        "--port", str(udp_port),
        "--runs-root", runs_root,
        "--disconnect-cleanup-sec", "5",
        "--metrics-interval-sec", "2",
    ]
    print(f"  [daemon] Starting control plane on {base_url} (game {lan_ip}:{udp_port})...", flush=True)
    daemon_proc = subprocess.Popen(daemon_cmd, cwd=REPO_ROOT, stdout=d_out, stderr=d_err)

    scenarios = []
    aborted = False
    try:
        ok_h, health = wait_api_health(base_url, api_token, 15.0)
        if not ok_h:
            return [{"scenario": "daemon-boot", "pass": False, "abort": True, "failure_reasons": ["health_timeout"]}], True

        # --- Scenario 1: c1-1-lifecycle-and-kick ---
        s1_dir = os.path.join(run_dir, "c1-1-lifecycle-and-kick")
        os.makedirs(s1_dir, exist_ok=True)
        r1 = []
        a1 = False
        print("  [c1-1] Testing auth, catalog, config, CLI start, live players, native kick, switch, stop...", flush=True)

        # 1. Auth enforcement
        unauth_code, _ = api_call(base_url, "GET", "/api/status", token="")
        if unauth_code != 401:
            r1.append(f"unauth_status_expected_401_got({unauth_code})")
        bad_code, _ = api_call(base_url, "GET", "/api/status", token="wrong-token")
        if bad_code != 401:
            r1.append(f"bad_token_expected_401_got({bad_code})")

        # 2. Missions & config update
        mc, mdata = api_call(base_url, "GET", "/api/missions", token=api_token)
        mission_names = [m["filename"] for m in (mdata or {}).get("missions", [])]
        if mc != 200 or len(mission_names) < 5:
            r1.append(f"missions_list_invalid(code={mc},cnt={len(mission_names)})")

        cc, cdata = api_call(base_url, "PATCH", "/api/config", token=api_token, body={
            "room_key": "c1roomkey",
            "disconnect_cleanup_sec": 5,
            "tick_hz": 60,
        })
        if cc != 200 or (cdata or {}).get("room_key") != "c1roomkey":
            r1.append(f"config_patch_failed(code={cc},data={cdata})")

        # 3. Start match via PS1 CLI wrapper
        cli_rc, cli_start, cli_out, cli_err = run_ctl_cli([
            "--api-url", base_url, "--token", api_token,
            "start", "--mission", "a2_poland_tanks.blk", "--wait-ready",
        ])
        if cli_rc != 0 or not cli_start or cli_start.get("state") != "RUNNING":
            r1.append(f"cli_start_failed(rc={cli_rc},state={(cli_start or {}).get('state')},err={cli_err.strip()})")
            a1 = True
        else:
            am1 = cli_start["active_match"]
            sid1 = am1["session_id"]
            rt_h1 = am1["runtime_dir"]
            ep_ok, ep_info = a52a.capture_live_udp_endpoint(udp_port, os.path.join(s1_dir, "live-udp-endpoint.json"), lan_ip)
            if not ep_ok:
                r1.append(f"live_udp_endpoint_invalid({ep_info})")

            # 4. Launch 2 headless Peers using matching room_key
            rt_p1 = os.path.join(s1_dir, "peer1")
            rt_p2 = os.path.join(s1_dir, "peer2")
            p1, o1, e1 = a51.start_launcher_bg([
                "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
                "--port", str(udp_port), "--session-id", str(sid1),
                "--key", "c1roomkey", "--user-id", "1001", "--nick", "C1Peer1",
                "--timeout-sec", "90", "--exit-mode", "graceful", "--metrics-interval-sec", "2",
            ], rt_p1)
            p2, o2, e2 = a51.start_launcher_bg([
                "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
                "--port", str(udp_port), "--session-id", str(sid1),
                "--key", "c1roomkey", "--user-id", "1002", "--nick", "C1Peer2",
                "--timeout-sec", "90", "--exit-mode", "graceful", "--metrics-interval-sec", "2",
            ], rt_p2)

            p_ok, p_data = wait_players(base_url, api_token, [1001, 1002], timeout_sec=65.0)
            if not p_ok:
                r1.append(f"players_not_both_active({p_data})")
            else:
                time.sleep(3.0)
            met_c, met_data = api_call(base_url, "GET", "/api/metrics?limit=10", token=api_token)
            if met_c != 200 or (met_data or {}).get("count", 0) < 1:
                r1.append(f"metrics_empty(code={met_c},data={met_data})")

            # 5. Native kick of Peer1 (uid=1001)
            kick_c, kick_res = api_call(base_url, "POST", "/api/players/kick", token=api_token, body={"uid": 1001})
            print(f"  [c1-1] Kick response: code={kick_c} body={kick_res}", flush=True)
            if kick_c != 200 or not (kick_res or {}).get("ok"):
                r1.append(f"kick_api_failed(code={kick_c},res={kick_res})")

            # Wait for Peer1 exit and Host disconnect cleanup
            try:
                p1.wait(timeout=20)
            except subprocess.TimeoutExpired:
                r1.append("peer1_did_not_exit_after_kick")
                p1.terminate()
                p1.wait(timeout=5)
            o1.close(); e1.close()

            post_kick_ok = False
            post_kick_st = None
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                sc, sd = api_call(base_url, "GET", "/api/status", token=api_token)
                if sc == 200:
                    post_kick_st = sd.get("active_match") or {}
                    if (post_kick_st.get("kicks_issued", 0) >= 1 and
                            post_kick_st.get("active_connected_clients") == 1 and
                            post_kick_st.get("disconnect_cleanups", 0) >= 1 and
                            post_kick_st.get("residual_world_units") == 1):
                        post_kick_ok = True
                        break
                time.sleep(0.5)
            if not post_kick_ok:
                r1.append(f"post_kick_state_unexpected({post_kick_st})")

            # Confirm Peer2 still alive before switching
            if p2.poll() is not None:
                r1.append(f"peer2_exited_early_on_peer1_kick(rc={p2.returncode})")

            # 6. Switch mission (should cleanly stop Host1 -> Peer2 exits cleanly -> start b3_poland_4v4.blk)
            # Also test invalid mission leaves Host1 alive!
            bad_sw_c, _ = api_call(base_url, "POST", "/api/match/switch", token=api_token, body={"mission": "does_not_exist.blk"})
            if bad_sw_c != 404:
                r1.append(f"invalid_switch_expected_404_got({bad_sw_c})")

            sw_c, sw_res = api_call(base_url, "POST", "/api/match/switch", token=api_token, body={
                "mission": "b3_poland_4v4.blk",
                "wait_ready": True,
            })
            print(f"  [c1-1] Switch response: code={sw_c} state={(sw_res or {}).get('state')} sid={((sw_res or {}).get('active_match') or {}).get('session_id')}", flush=True)
            if sw_c != 200 or (sw_res or {}).get("state") != "RUNNING":
                r1.append(f"switch_failed(code={sw_c},res={sw_res})")
                a1 = True
            else:
                am2 = sw_res["active_match"]
                if am2["session_id"] <= sid1 or am2["mission"] != "b3_poland_4v4.blk":
                    r1.append(f"switch_match_meta_unexpected({am2})")

            try:
                p2.wait(timeout=15)
            except subprocess.TimeoutExpired:
                r1.append("peer2_did_not_exit_on_switch")
                p2.terminate()
                p2.wait(timeout=5)
            o2.close(); e2.close()

            # Check history for Match #1
            hc, hdata = api_call(base_url, "GET", "/api/history?limit=10", token=api_token)
            hist = (hdata or {}).get("history", [])
            m1_rec = next((x for x in hist if x.get("session_id") == sid1), None)
            if not m1_rec or m1_rec.get("exit_code") != 0 or m1_rec.get("exception_count") != 0:
                r1.append(f"history_m1_unexpected({m1_rec})")

            # 7. Stop Match #2 cleanly
            stp_c, stp_res = api_call(base_url, "POST", "/api/match/stop", token=api_token, body={})
            if stp_c != 200 or not (stp_res or {}).get("ok") or (stp_res or {}).get("state") != "IDLE":
                r1.append(f"stop_failed(code={stp_c},res={stp_res})")
                a1 = True

            # Inspect Peer1, Peer2, and Host1 nodes
            n_h1 = inspect_host_node(rt_h1)
            n_p1 = a51.inspect_node(rt_p1, "peer", "none")
            n_p2 = a51.inspect_node(rt_p2, "peer", "none")
            for lbl, nd in (("host1", n_h1), ("peer1", n_p1), ("peer2", n_p2)):
                if not nd["node_pass"] or nd["launcher_finished"].get("exit_code") != 0:
                    r1.append(f"{lbl}_check_failed({nd['failure_reasons']},exit={nd['launcher_finished'].get('exit_code')})")

            cl_rc, cl_data, _, _ = a51.run_cleanup_check(udp_port, os.path.join(s1_dir, "cleanup-report.json"))
            if not cl_data.get("cleanup_pass") or cl_rc != 0:
                r1.append("c1_1_cleanup_failed")
                a1 = True

            scenarios.append({
                "scenario": "c1-1-lifecycle-and-kick",
                "pass": len(r1) == 0,
                "abort": a1,
                "failure_reasons": r1,
                "checks": {
                    "unauth_code": unauth_code,
                    "bad_token_code": bad_code,
                    "missions_count": len(mission_names),
                    "live_udp_endpoint": ep_info,
                    "kick_response": kick_res,
                    "post_kick_status": post_kick_st,
                    "invalid_switch_code": bad_sw_c,
                    "history_m1": m1_rec,
                    "cleanup": cl_data,
                },
                "nodes": {"host1": slim_node(n_h1), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)},
            })
            if a1:
                aborted = True

        # --- Scenario 2: c1-2-auto-rotate-on-settle ---
        if not aborted:
            s2_dir = os.path.join(run_dir, "c1-2-auto-rotate-on-settle")
            os.makedirs(s2_dir, exist_ok=True)
            r2 = []
            a2 = False
            print("  [c1-2] Testing natural settlement auto-rotation to next mission...", flush=True)

            st2_c, st2_res = api_call(base_url, "POST", "/api/match/start", token=api_token, body={
                "mission": "b3_poland_settle_timelimit.blk",
                "exit_on_settle_sec": 4,
                "auto_rotate": True,
                "rotation": ["b3_poland_settle_timelimit.blk", "a2_poland_tanks.blk"],
                "wait_ready": True,
            })
            if st2_c != 200 or (st2_res or {}).get("state") != "RUNNING":
                r2.append(f"start_timelimit_failed(code={st2_c},res={st2_res})")
                a2 = True
            else:
                sid_a = st2_res["active_match"]["session_id"]
                rt_ha = st2_res["active_match"]["runtime_dir"]
                rt_p1 = os.path.join(s2_dir, "peer1")
                rt_p2 = os.path.join(s2_dir, "peer2")
                p1, o1, e1 = a51.start_launcher_bg([
                    "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
                    "--port", str(udp_port), "--session-id", str(sid_a),
                    "--key", "c1roomkey", "--user-id", "1001", "--nick", "RotP1",
                    "--exit-on-settle-sec", "2", "--timeout-sec", "105",
                    "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                ], rt_p1)
                p2, o2, e2 = a51.start_launcher_bg([
                    "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
                    "--port", str(udp_port), "--session-id", str(sid_a),
                    "--key", "c1roomkey", "--user-id", "1002", "--nick", "RotP2",
                    "--exit-on-settle-sec", "2", "--timeout-sec", "105",
                    "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                ], rt_p2)

                # Wait for natural settlement (~62s) + auto-rotation -> Match B RUNNING
                rotated_am = None
                deadline = time.monotonic() + 135.0
                while time.monotonic() < deadline:
                    sc, sd = api_call(base_url, "GET", "/api/status", token=api_token)
                    if sc == 200:
                        am = sd.get("active_match")
                        if (sd.get("state") == "RUNNING" and am and
                                am.get("session_id", 0) > sid_a and
                                am.get("mission") == "a2_poland_tanks.blk"):
                            rotated_am = am
                            break
                    time.sleep(1.0)

                p1.wait(timeout=20); p2.wait(timeout=20)
                o1.close(); e1.close(); o2.close(); e2.close()

                if rotated_am is None:
                    r2.append("auto_rotation_did_not_reach_running")
                    a2 = True
                else:
                    print(f"  [c1-2] Auto-rotated to sid={rotated_am['session_id']} mission={rotated_am['mission']}", flush=True)
                    # Connect a fresh Peer to auto-rotated Match B
                    sid_b = rotated_am["session_id"]
                    rt_hb = rotated_am["runtime_dir"]
                    rt_pb = os.path.join(s2_dir, "peer_b")
                    pb, ob, eb = a51.start_launcher_bg([
                        "--role", "peer", "--runtime", rt_pb, "--connect-ip", lan_ip,
                        "--port", str(udp_port), "--session-id", str(sid_b),
                        "--key", "c1roomkey", "--user-id", "2001", "--nick", "RotPeerB",
                        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                    ], rt_pb)
                    pb_ok, pb_data = wait_players(base_url, api_token, [2001], timeout_sec=55.0)
                    if not pb_ok:
                        r2.append(f"rotated_match_peer_join_failed({pb_data})")
                    else:
                        time.sleep(3.0)
                    stp_c, stp_res = api_call(base_url, "POST", "/api/match/stop", token=api_token, body={})
                    if stp_c != 200 or not (stp_res or {}).get("ok"):
                        r2.append(f"stop_rotated_match_failed(code={stp_c},res={stp_res})")
                    pb.wait(timeout=15)
                    ob.close(); eb.close()

                hc, hdata = api_call(base_url, "GET", "/api/history?limit=10", token=api_token)
                hist = (hdata or {}).get("history", [])
                ma_rec = next((x for x in hist if x.get("session_id") == sid_a), None)
                if (not ma_rec or ma_rec.get("settled_auto_exit") != 1 or
                        ma_rec.get("settled_mission_status") != 3 or
                        ma_rec.get("team1_tickets") != 0 or
                        ma_rec.get("team2_tickets") != 1000 or
                        ma_rec.get("exception_count") != 0):
                    r2.append(f"history_ma_unexpected({ma_rec})")

                n_ha = inspect_host_node(rt_ha)
                n_p1 = a51.inspect_node(rt_p1, "peer", "none")
                n_p2 = a51.inspect_node(rt_p2, "peer", "none")
                nodes_s2 = {"hostA": slim_node(n_ha), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)}
                for lbl, nd in (("hostA", n_ha), ("peer1", n_p1), ("peer2", n_p2)):
                    if not nd["node_pass"] or nd["milestones"].get("settled_auto_exit") != 1:
                        r2.append(f"{lbl}_settle_failed(reasons={nd['failure_reasons']},auto={nd['milestones'].get('settled_auto_exit')})")
                if rotated_am is not None:
                    n_hb = inspect_host_node(rt_hb)
                    n_pb = a51.inspect_node(rt_pb, "peer", "none")
                    nodes_s2["hostB"] = slim_node(n_hb)
                    nodes_s2["peerB"] = slim_node(n_pb)
                    for lbl, nd in (("hostB", n_hb), ("peerB", n_pb)):
                        if not nd["node_pass"] or nd["launcher_finished"].get("exit_code") != 0:
                            r2.append(f"{lbl}_check_failed({nd['failure_reasons']},exit={nd['launcher_finished'].get('exit_code')})")

                cl_rc, cl_data, _, _ = a51.run_cleanup_check(udp_port, os.path.join(s2_dir, "cleanup-report.json"))
                if not cl_data.get("cleanup_pass") or cl_rc != 0:
                    r2.append("c1_2_cleanup_failed")
                    a2 = True

                scenarios.append({
                    "scenario": "c1-2-auto-rotate-on-settle",
                    "pass": len(r2) == 0,
                    "abort": a2,
                    "failure_reasons": r2,
                    "checks": {
                        "history_match_a": ma_rec,
                        "rotated_match_b": rotated_am,
                        "cleanup": cl_data,
                    },
                    "nodes": nodes_s2,
                })
                if a2:
                    aborted = True
    finally:
        daemon_proc.terminate()
        try:
            daemon_proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            daemon_proc.kill()
            daemon_proc.wait(timeout=5)
        d_out.close()
        d_err.close()

    return scenarios, aborted


def write_md(summary, out_path):
    lines = [
        f"# C1 服务端控制面与运维 API 验证报告 ({summary['run_id']})",
        "",
        f"- **结论**: `{summary['verdict']}`",
        f"- **控制面地址**: `http://127.0.0.1:{summary['api_port']}`",
        f"- **游戏地址**: `{summary['lan_ip']}:{summary['port']}`",
        f"- **基准指纹**: `aces.exe` SHA-256 `{summary['aces_sha256']}`",
        f"- **环境比对**: `env_check_pass = {summary['env_diff']['env_check_pass']}`",
        "",
    ]
    for sc in summary["scenarios"]:
        lines.append(f"## `{sc['scenario']}` — `{'PASS' if sc['pass'] else 'FAIL'}`")
        if sc.get("failure_reasons"):
            lines.append(f"- 失败原因: `{sc['failure_reasons']}`")
        lines.append(f"- 关键指标: `{json.dumps(sc.get('checks', {}), ensure_ascii=False)}`")
        lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lan-ip", default="10.149.172.5")
    ap.add_argument("--port", type=int, default=20010)
    ap.add_argument("--api-port", type=int, default=18180)
    ap.add_argument("--api-token", default="c1-secret")
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "c1-runs"))
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "c1-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting C1 Control Plane Suite: {run_id} ===", flush=True)

    ip_ok, ip_info = a52a.validate_lan_ip(args.lan_ip)
    rc_pre, cl_pre, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
    env_before = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_before.json"), "w", encoding="utf-8") as f:
        json.dump(env_before, f, indent=2)
    aces_path = os.path.join(a51.WTX_ROOT, "win64", "aces.exe")
    aces_sha = env_before["core_files"][aces_path]["sha256"] if env_before["core_files"].get(aces_path) else None
    if not ip_ok or rc_pre != 0 or not cl_pre.get("cleanup_pass") or aces_sha != a51.EXPECTED_ACES_SHA256:
        print(f"ABORTED precheck: ip_ok={ip_ok}, cleanup={cl_pre.get('cleanup_pass')}, sha={aces_sha}", flush=True)
        return 1

    scenarios, aborted = run_c1_suite(run_dir, args.lan_ip, args.port, args.api_port, args.api_token)
    for sc in scenarios:
        print(f"  {sc['scenario']}: pass={sc['pass']} reasons={sc.get('failure_reasons')}", flush=True)

    env_after = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_after.json"), "w", encoding="utf-8") as f:
        json.dump(env_after, f, indent=2)
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    with open(os.path.join(run_dir, "env_diff.json"), "w", encoding="utf-8") as f:
        json.dump(env_diff, f, indent=2)

    all_ok = (not aborted) and len(scenarios) == 2 and all(s["pass"] for s in scenarios) and env_diff["env_check_pass"]
    verdict = "PASS" if all_ok else ("ABORTED" if aborted else "FAIL")
    summary = {
        "run_id": run_id,
        "verdict": verdict,
        "lan_ip": args.lan_ip,
        "lan_interface": ip_info,
        "port": args.port,
        "api_port": args.api_port,
        "aces_sha256": aces_sha,
        "env_diff": env_diff,
        "scenarios": scenarios,
    }
    sum_json = os.path.join(run_dir, "run_summary.json")
    sum_md = os.path.join(run_dir, "run_summary.md")
    with open(sum_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    write_md(summary, sum_md)
    print(f"C1 summary: {sum_json} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
