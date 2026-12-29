#!/usr/bin/env python3
"""C2 end-to-end verification: asset catalogs, dynamic zero-AI .blk generation, multi-map & multi-vehicle live play."""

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


a51 = load_module("a51_reg_for_c2", A51_PATH)
a52a = load_module("a52a_lan_for_c2", A52A_PATH)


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


def wait_players_spawned(base_url, token, expected_uids, timeout_sec=65.0):
    deadline = time.monotonic() + timeout_sec
    last = None
    while time.monotonic() < deadline:
        code, data = api_call(base_url, "GET", "/api/players", token=token)
        if code == 200:
            last = data
            ready = {
                p.get("uid")
                for p in data.get("players", [])
                if p.get("active") and p.get("unit") and p.get("dm_total_parts", 0) > 0
            }
            if set(expected_uids).issubset(ready):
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


def read_mission_desc_level(rt_dir):
    p = os.path.join(rt_dir, "mission_desc.blk")
    if not os.path.exists(p):
        return None
    for line in open(p, encoding="utf-8", errors="replace"):
        if line.startswith("level:t="):
            return line.split('"', 2)[1]
    return None


def run_c2_suite(run_dir, lan_ip, udp_port, api_port, api_token):
    base_url = f"http://127.0.0.1:{api_port}"
    runs_root = os.path.join(run_dir, "control-runs")
    os.makedirs(runs_root, exist_ok=True)
    d_out = open(os.path.join(run_dir, "daemon.stdout.txt"), "wb")
    d_err = open(os.path.join(run_dir, "daemon.stderr.txt"), "wb")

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
        ok_h, _ = wait_api_health(base_url, api_token, 15.0)
        if not ok_h:
            return [{"scenario": "daemon-boot", "pass": False, "abort": True, "failure_reasons": ["health_timeout"]}], True

        # --- Scenario 1: c2-1-eastern-europe-ww2-mid ---
        s1_dir = os.path.join(run_dir, "c2-1-eastern-europe-ww2-mid")
        os.makedirs(s1_dir, exist_ok=True)
        r1 = []
        a1 = False
        print("  [c2-1] Testing catalogs, CLI generate, Eastern Europe (Panther D vs T-34-85)...", flush=True)

        mc, mdata = api_call(base_url, "GET", "/api/maps", token=api_token)
        map_ids = {m["id"] for m in (mdata or {}).get("maps", [])}
        if mc != 200 or len(map_ids) < 25 or not {"poland", "eastern_europe", "berlin"}.issubset(map_ids):
            r1.append(f"maps_catalog_invalid(code={mc},cnt={len(map_ids)})")

        vc, vdata = api_call(base_url, "GET", "/api/vehicles?limit=50", token=api_token)
        presets = (vdata or {}).get("presets", {})
        if vc != 200 or (vdata or {}).get("total", 0) < 1000 or len(presets) < 6:
            r1.append(f"vehicles_catalog_invalid(code={vc},total={(vdata or {}).get('total')},presets={len(presets)})")

        bad_map_c, _ = api_call(base_url, "POST", "/api/missions/generate", token=api_token, body={"map_id": "nonexistent_map"})
        if bad_map_c != 400:
            r1.append(f"bad_map_expected_400_got({bad_map_c})")
        bad_veh_c, _ = api_call(base_url, "POST", "/api/missions/generate", token=api_token, body={
            "map_id": "eastern_europe", "team1_vehicle": "fake_tank_9999",
        })
        if bad_veh_c != 400:
            r1.append(f"bad_veh_expected_400_got({bad_veh_c})")

        # Generate via PS1 CLI
        g_rc, g_data, _, g_err = run_ctl_cli([
            "--api-url", base_url, "--token", api_token,
            "generate", "--map", "eastern_europe", "--preset", "ww2_mid",
            "--slots-per-team", "1", "--bullets-count", "25", "--name", "c2_test_ee_ww2",
        ])
        if g_rc != 0 or not g_data or g_data.get("level") != "levels/avg_eastern_europe.bin":
            r1.append(f"cli_generate_failed(rc={g_rc},data={g_data},err={g_err.strip()})")
            a1 = True
        else:
            st1_c, st1 = api_call(base_url, "POST", "/api/match/start", token=api_token, body={
                "mission": g_data["mission_ref"],
                "wait_ready": True,
                "wait_ready_timeout_sec": 55.0,
            })
            if st1_c != 200 or (st1 or {}).get("state") != "RUNNING":
                r1.append(f"start_ee_failed(code={st1_c},res={st1})")
                a1 = True
            else:
                am1 = st1["active_match"]
                sid1 = am1["session_id"]
                rt_h1 = am1["runtime_dir"]
                desc_lvl1 = read_mission_desc_level(rt_h1)
                if desc_lvl1 != "levels/avg_eastern_europe.bin":
                    r1.append(f"ee_mission_desc_level_unexpected({desc_lvl1})")

                rt_p1 = os.path.join(s1_dir, "peer1")
                rt_p2 = os.path.join(s1_dir, "peer2")
                p1, o1, e1 = a51.start_launcher_bg([
                    "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
                    "--port", str(udp_port), "--session-id", str(sid1),
                    "--user-id", "1001", "--nick", "EEPeer1",
                    "--timeout-sec", "60", "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                    "--drive-throttle", "0.6", "--drive-delay-sec", "8", "--drive-duration-sec", "6",
                ], rt_p1)
                p2, o2, e2 = a51.start_launcher_bg([
                    "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
                    "--port", str(udp_port), "--session-id", str(sid1),
                    "--user-id", "1002", "--nick", "EEPeer2",
                    "--timeout-sec", "60", "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                ], rt_p2)

                sp_ok, sp_data = wait_players_spawned(base_url, api_token, [1001, 1002], timeout_sec=65.0)
                if not sp_ok:
                    r1.append(f"ee_players_not_spawned({sp_data})")
                else:
                    spawned_units = sorted(p["unit"].split("/")[-1].lower() for p in sp_data["players"] if p.get("active"))
                    exp_units = sorted(["germ_pzkpfw_v_ausf_d_panther", "ussr_t_34_85_zis_53"])
                    if spawned_units != exp_units:
                        r1.append(f"ee_units_mismatch(got={spawned_units},exp={exp_units})")
                    print(f"  [c2-1] Eastern Europe spawned units: {spawned_units}", flush=True)

                p1.wait(timeout=80); p2.wait(timeout=80)
                o1.close(); e1.close(); o2.close(); e2.close()

                # Stop only after switching in c2-2? No, switch directly from live EE to Berlin!
                # First compute EE sync from logs while Host1 is still active (flushed every 1s)
                logs1 = {
                    "host": a51.parse_tank_log(os.path.join(rt_h1, "headless.log")),
                    "peer1": a51.parse_tank_log(os.path.join(rt_p1, "headless.log")),
                    "peer2": a51.parse_tank_log(os.path.join(rt_p2, "headless.log")),
                }
                p1_s = logs1["peer1"]["by_pid"]
                p2_s = logs1["peer2"]["by_pid"]
                # Map uid -> pid via live players snapshot
                uid_pid = {p["uid"]: p["pid"] for p in (sp_data or {}).get("players", []) if p.get("active")}
                pid1 = uid_pid.get(1001, 1)
                pid2 = uid_pid.get(1002, 2)
                s1_list = p1_s.get(pid1, [])
                s2_list = p2_s.get(pid2, [])
                max_mt = min(s1_list[-1][0], s2_list[-1][0]) if (s1_list and s2_list) else None
                sync_p1 = a51.compute_steady_window_sync(
                    {"host": logs1["host"], "peer1": logs1["peer1"]}, "peer1", [pid1], max_mt=max_mt
                )
                # For idle peer2 (different owner), compute direct Host<->Peer2 steady window.
                h2_s = logs1["host"]["by_pid"].get(pid2, [])
                p2_own_s = logs1["peer2"]["by_pid"].get(pid2, [])
                w_end = max_mt if max_mt is not None else 0.0
                w_start = w_end - 2.0
                h2_win = [r for r in h2_s if w_start <= r[0] <= w_end]
                p2_win = [r for r in p2_own_s if w_start <= r[0] <= w_end]
                p2_errs = []
                for mt_val, pos_b in p2_win:
                    if h2_win:
                        nearest = min(h2_win, key=lambda r: abs(r[0] - mt_val))
                        p2_errs.append(a51.dist3d(nearest[1], pos_b))
                sync_p2 = {
                    "ok": len(p2_errs) > 0,
                    "window_mt": [round(w_start, 3), round(w_end, 3)],
                    "samples": len(p2_errs),
                    "max_err_3d_m": round(max(p2_errs), 4) if p2_errs else None,
                    "note": "host_to_owner (remote enemy culled by native 0x80000000 flag at 1165m)",
                }
                if not sync_p1.get("ok") or sync_p1["max_err_3d_m"] > 0.05:
                    r1.append(f"ee_sync_p1_failed({sync_p1})")
                elif sync_p1["per_pid"][str(pid1)]["disp_m"] <= 10.0:
                    r1.append(f"ee_peer1_disp_small({sync_p1['per_pid'][str(pid1)]['disp_m']})")
                if not sync_p2.get("ok") or sync_p2["max_err_3d_m"] > 0.05:
                    r1.append(f"ee_sync_p2_failed({sync_p2})")

                # --- Scenario 2: c2-2-berlin-switch-and-settle ---
                s2_dir = os.path.join(run_dir, "c2-2-berlin-switch-and-settle")
                os.makedirs(s2_dir, exist_ok=True)
                r2 = []
                a2 = False
                print("  [c2-2] Switching inline to Berlin (Pz.IV H vs M4A3E8 Sherman) with timeExpires=60s...", flush=True)

                sw_c, sw_res = api_call(base_url, "POST", "/api/match/switch", token=api_token, body={
                    "mission_spec": {
                        "map_id": "berlin",
                        "preset": "ww2_west",
                        "slots_per_team": 1,
                        "team1_tickets": 500,
                        "team2_tickets": 1000,
                        "time_expires_sec": 60,
                        "name": "c2_test_berlin_settle",
                    },
                    "exit_on_settle_sec": 4,
                    "wait_ready": True,
                    "wait_ready_timeout_sec": 60.0,
                })
                n_h1 = inspect_host_node(rt_h1)
                n_p1_ee = a51.inspect_node(rt_p1, "peer", "graceful")
                n_p2_ee = a51.inspect_node(rt_p2, "peer", "graceful")
                for lbl, nd in (("host1_ee", n_h1), ("peer1_ee", n_p1_ee), ("peer2_ee", n_p2_ee)):
                    if not nd["node_pass"] or nd["launcher_finished"].get("exit_code") != 0:
                        r1.append(f"{lbl}_check_failed({nd['failure_reasons']},exit={nd['launcher_finished'].get('exit_code')})")

                scenarios.append({
                    "scenario": "c2-1-eastern-europe-ww2-mid",
                    "pass": len(r1) == 0,
                    "abort": a1,
                    "failure_reasons": r1,
                    "checks": {
                        "maps_count": len(map_ids),
                        "vehicles_total": (vdata or {}).get("total"),
                        "presets_count": len(presets),
                        "bad_map_code": bad_map_c,
                        "bad_veh_code": bad_veh_c,
                        "generated": g_data,
                        "desc_level": desc_lvl1,
                        "spawned_units": sorted(p["unit"].split("/")[-1].lower() for p in (sp_data or {}).get("players", []) if p.get("active")),
                        "sync_host_peer1": sync_p1,
                        "sync_host_peer2": sync_p2,
                    },
                    "nodes": {"host1": slim_node(n_h1), "peer1": slim_node(n_p1_ee), "peer2": slim_node(n_p2_ee)},
                })

                if sw_c != 200 or (sw_res or {}).get("state") != "RUNNING":
                    r2.append(f"berlin_switch_failed(code={sw_c},res={sw_res})")
                    a2 = True
                else:
                    am2 = sw_res["active_match"]
                    sid2 = am2["session_id"]
                    rt_h2 = am2["runtime_dir"]
                    desc_lvl2 = read_mission_desc_level(rt_h2)
                    if desc_lvl2 != "levels/avg_berlin.bin":
                        r2.append(f"berlin_mission_desc_level_unexpected({desc_lvl2})")

                    rt_b1 = os.path.join(s2_dir, "peer1")
                    rt_b2 = os.path.join(s2_dir, "peer2")
                    b1, bo1, be1 = a51.start_launcher_bg([
                        "--role", "peer", "--runtime", rt_b1, "--connect-ip", lan_ip,
                        "--port", str(udp_port), "--session-id", str(sid2),
                        "--user-id", "2001", "--nick", "BerP1",
                        "--exit-on-settle-sec", "2", "--timeout-sec", "105",
                        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                    ], rt_b1)
                    b2, bo2, be2 = a51.start_launcher_bg([
                        "--role", "peer", "--runtime", rt_b2, "--connect-ip", lan_ip,
                        "--port", str(udp_port), "--session-id", str(sid2),
                        "--user-id", "2002", "--nick", "BerP2",
                        "--exit-on-settle-sec", "2", "--timeout-sec", "105",
                        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
                    ], rt_b2)

                    bsp_ok, bsp_data = wait_players_spawned(base_url, api_token, [2001, 2002], timeout_sec=65.0)
                    berlin_units = []
                    if not bsp_ok:
                        r2.append(f"berlin_players_not_spawned({bsp_data})")
                    else:
                        berlin_units = sorted(p["unit"].split("/")[-1].lower() for p in bsp_data["players"] if p.get("active"))
                        exp_b = sorted(["germ_pzkpfw_iv_ausf_h", "us_m4a3e8_76w_sherman"])
                        if berlin_units != exp_b:
                            r2.append(f"berlin_units_mismatch(got={berlin_units},exp={exp_b})")
                        print(f"  [c2-2] Berlin spawned units: {berlin_units}", flush=True)

                    b1.wait(timeout=120); b2.wait(timeout=120)
                    bo1.close(); be1.close(); bo2.close(); be2.close()

                    # Wait for Host2 natural settled auto-exit
                    deadline = time.monotonic() + 30.0
                    m2_rec = None
                    while time.monotonic() < deadline:
                        hc, hdata = api_call(base_url, "GET", "/api/history?limit=10", token=api_token)
                        if hc == 200:
                            m2_rec = next((x for x in hdata.get("history", []) if x.get("session_id") == sid2), None)
                            if m2_rec is not None:
                                break
                        time.sleep(0.5)
                    if m2_rec is None:
                        api_call(base_url, "POST", "/api/match/stop", token=api_token, body={})

                    n_h2 = inspect_host_node(rt_h2)
                    n_b1 = a51.inspect_node(rt_b1, "peer", "none")
                    n_b2 = a51.inspect_node(rt_b2, "peer", "none")
                    for lbl, nd in (("host2_berlin", n_h2), ("peer1_berlin", n_b1), ("peer2_berlin", n_b2)):
                        if not nd["node_pass"] or nd["launcher_finished"].get("exit_code") != 0:
                            r2.append(f"{lbl}_check_failed({nd['failure_reasons']},exit={nd['launcher_finished'].get('exit_code')})")

                    hm, m1, m2 = n_h2["milestones"], n_b1["milestones"], n_b2["milestones"]
                    if hm.get("settle_mt", 0.0) < 58.0:
                        r2.append(f"berlin_settle_mt_lt_58({hm.get('settle_mt')})")
                    if (hm.get("team1_tickets"), hm.get("team2_tickets")) != (0, 1000):
                        r2.append(f"berlin_host_tickets=({hm.get('team1_tickets')},{hm.get('team2_tickets')})")
                    if (m1.get("team1_tickets"), m1.get("team2_tickets")) != (0, 1000):
                        r2.append(f"berlin_peer1_tickets=({m1.get('team1_tickets')},{m1.get('team2_tickets')})")
                    if (m2.get("team1_tickets"), m2.get("team2_tickets")) != (0, 1000):
                        r2.append(f"berlin_peer2_tickets=({m2.get('team1_tickets')},{m2.get('team2_tickets')})")
                    if hm.get("settled_auto_exit") != 1 or hm.get("mp_result_team2_win") != 1:
                        r2.append(f"berlin_host_settle_bad(auto={hm.get('settled_auto_exit')},t2={hm.get('mp_result_team2_win')})")
                    uid_army = {u.get("uid"): u.get("army", 0) for u in n_h2["tracked_units"]}
                    for lbl, uid, ms in (("peer1", 2001, m1), ("peer2", 2002, m2)):
                        army = uid_army.get(uid, 0)
                        exp_st = 3 if army == 1 else 2
                        if ms.get("settled_mission_status") != exp_st or ms.get("settled_auto_exit") != 1:
                            r2.append(f"berlin_{lbl}_settle_bad(army={army},exp={exp_st},got={ms.get('settled_mission_status')},auto={ms.get('settled_auto_exit')})")

                    cl_rc, cl_data, _, _ = a51.run_cleanup_check(udp_port, os.path.join(s2_dir, "cleanup-report.json"))
                    if not cl_data.get("cleanup_pass") or cl_rc != 0:
                        r2.append("c2_cleanup_failed")
                        a2 = True

                    scenarios.append({
                        "scenario": "c2-2-berlin-switch-and-settle",
                        "pass": len(r2) == 0,
                        "abort": a2,
                        "failure_reasons": r2,
                        "checks": {
                            "desc_level": desc_lvl2,
                            "spawned_units": berlin_units,
                            "settle_mt": hm.get("settle_mt"),
                            "host_tickets": [hm.get("team1_tickets"), hm.get("team2_tickets")],
                            "peer1_tickets": [m1.get("team1_tickets"), m1.get("team2_tickets")],
                            "peer2_tickets": [m2.get("team1_tickets"), m2.get("team2_tickets")],
                            "peer_armies": uid_army,
                            "peer1_status": m1.get("settled_mission_status"),
                            "peer2_status": m2.get("settled_mission_status"),
                            "history_m2": m2_rec,
                            "cleanup": cl_data,
                        },
                        "nodes": {"host2": slim_node(n_h2), "peer1": slim_node(n_b1), "peer2": slim_node(n_b2)},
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
        f"# C2 多地图/多任务与载具配置化自动生成验证报告 ({summary['run_id']})",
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
    ap.add_argument("--api-port", type=int, default=18181)
    ap.add_argument("--api-token", default="c2-secret")
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "c2-runs"))
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "c2-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting C2 Multi-Map & Config Mission Suite: {run_id} ===", flush=True)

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

    scenarios, aborted = run_c2_suite(run_dir, args.lan_ip, args.port, args.api_port, args.api_token)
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
    print(f"C2 summary: {sum_json} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
