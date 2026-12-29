#!/usr/bin/env python3
"""B3 suite: 4v4 scaling (8 peers + Host) and natural native match settlement (combat & timeLimit)."""

import argparse
from datetime import datetime
import glob
import importlib.util
import json
import os
import struct
import sys
import time


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
A52A_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A52aLanPath.py")
B2_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-B2Resilience.py")

MISSION_4V4 = os.path.join(REPO_ROOT, "missions", "b3_poland_4v4.blk")
MISSION_SETTLE_COMBAT = os.path.join(REPO_ROOT, "missions", "b3_poland_settle_combat.blk")
MISSION_SETTLE_TIMELIMIT = os.path.join(REPO_ROOT, "missions", "b3_poland_settle_timelimit.blk")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_b3", A51_PATH)
a52a = load_module("a52a_lan_for_b3", A52A_PATH)
b2 = load_module("b2_res_for_b3", B2_PATH)


def slim_node(n):
    return {k: v for k, v in n.items() if k not in ("report", "metrics_rows")}


_CLOG_KEY = None


def get_clog_key():
    global _CLOG_KEY
    if _CLOG_KEY is not None:
        return _CLOG_KEY
    aces_path = os.path.join(a51.WTX_ROOT, "win64", "aces.exe")
    with open(aces_path, "rb") as f:
        pe = f.read(4096)
        pe_off = struct.unpack_from("<I", pe, 0x3C)[0]
        num_sec = struct.unpack_from("<H", pe, pe_off + 6)[0]
        opt_sz = struct.unpack_from("<H", pe, pe_off + 20)[0]
        sec_off = pe_off + 24 + opt_sz
        key_rva = 0x72B5700
        for i in range(num_sec):
            o = sec_off + i * 40
            va = struct.unpack_from("<I", pe, o + 12)[0]
            rs = struct.unpack_from("<I", pe, o + 16)[0]
            rp = struct.unpack_from("<I", pe, o + 20)[0]
            if va <= key_rva < va + rs:
                f.seek(rp + (key_rva - va))
                _CLOG_KEY = f.read(128)
                break
    if _CLOG_KEY is None:
        raise RuntimeError("Failed to locate .clog XOR key in aces.exe")
    return _CLOG_KEY


def search_clog_patterns(rt_dir, patterns):
    key = get_clog_key()
    clogs = sorted(glob.glob(os.path.join(rt_dir, "**", "*.clog"), recursive=True))
    found = {p: False for p in patterns}
    matched_lines = []
    for cp in clogs:
        with open(cp, "rb") as f:
            raw = f.read()
        dec = bytes(b ^ key[i & 127] for i, b in enumerate(raw))
        txt = dec.decode("utf-8", errors="replace")
        for line in txt.splitlines():
            for p in patterns:
                if p in line:
                    found[p] = True
                    if len(matched_lines) < 20:
                        matched_lines.append(line.strip())
    return found, matched_lines


def run_b3_1_4v4_scale(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b3-1-4v4-scale")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    sid = 630101

    print("  [b3-1] Launching Host (b3_poland_4v4, max-players=32, timeout=165s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_4V4,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--max-players", "32", "--timeout-sec", "165", "--disconnect-cleanup-sec", "5",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b3-1-4v4-scale", "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"], "cleanup": cl}

    peer_procs = []
    peer_fhs = []
    peer_rts = {}
    print("  [b3-1] Launching 8 headless Peers (uid=1001..1008, 0.5s stagger)...", flush=True)
    for idx in range(1, 9):
        uid = 1000 + idx
        nick = f"P{idx}"
        rt_p = os.path.join(pdir, f"peer{idx}")
        peer_rts[f"peer{idx}"] = rt_p
        args = [
            "--role", "peer", "--runtime", rt_p, "--connect-ip", lan_ip,
            "--port", str(port), "--session-id", str(sid),
            "--user-id", str(uid), "--nick", nick,
            "--timeout-sec", "110", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        ]
        if idx == 1:
            args += ["--drive-throttle", "0.6", "--drive-delay-sec", "40", "--drive-duration-sec", "6"]
        elif idx == 2:
            args += ["--drive-throttle", "0.6", "--drive-delay-sec", "55", "--drive-duration-sec", "6"]
        else:
            args += ["--drive-throttle", "0.0"]
        pp, op, ep = a51.start_launcher_bg(args, rt_p)
        peer_procs.append(pp)
        peer_fhs.extend([op, ep])
        if idx < 8:
            time.sleep(0.5)

    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 8, 60.0)
    print(f"  [b3-1] Host join replies: ok={j_ok} count={j_cnt}/8", flush=True)

    for pp in peer_procs:
        pp.wait()
    p_h.wait()
    for fh in peer_fhs + [o_h, e_h]:
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "graceful")
    peer_nodes = {k: a51.inspect_node(rt, "peer", "graceful") for k, rt in peer_rts.items()}

    reasons = []
    abort = False
    all_nodes_ok = n_h["node_pass"] and all(pn["node_pass"] for pn in peer_nodes.values())
    if not all_nodes_ok:
        abort = True
        reasons.append("node_check_failed")
        reasons.extend(n_h["failure_reasons"])
        for k, pn in peer_nodes.items():
            reasons.extend([f"{k}:{r}" for r in pn["failure_reasons"]])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")
    if not j_ok or j_cnt < 8:
        reasons.append(f"join_replies_lt_8({j_cnt})")

    # Team balance and unique PID assignment
    uid_to_pid = {}
    uid_to_army = {}
    army_counts = {1: 0, 2: 0}
    for u in n_h["tracked_units"]:
        uid = u.get("uid")
        if 1001 <= uid <= 1008:
            uid_to_pid[str(uid)] = u["pid"]
            uid_to_army[str(uid)] = u.get("army", 0)
            if u.get("army") in army_counts:
                army_counts[u["army"]] += 1
    distinct_pids = sorted(set(uid_to_pid.values()))
    if len(uid_to_pid) != 8 or distinct_pids != list(range(1, 9)):
        reasons.append(f"unexpected_pid_map({uid_to_pid})")
    if army_counts != {1: 4, 2: 4}:
        reasons.append(f"unbalanced_teams({army_counts})")

    mrows = n_h["metrics_rows"]
    peak_active = max((r.get("active_connected_clients", 0) for r in mrows), default=0)
    peak_res = max((r.get("residual_world_units", 0) for r in mrows), default=0)
    final_res = mrows[-1].get("residual_world_units", -1) if mrows else -1
    dc_cleanups = n_h["milestones"].get("disconnect_cleanups", 0)
    if peak_active != 8 or peak_res != 8:
        reasons.append(f"unexpected_peaks(active={peak_active},res={peak_res})")
    if dc_cleanups < 8:
        reasons.append(f"disconnect_cleanups_lt_8({dc_cleanups})")
    if final_res != 0:
        reasons.append(f"final_residual_nonzero({final_res})")

    # Host CPU/RAM telemetry while 8 clients are active
    active8_rows = [r for r in mrows if r.get("active_connected_clients") == 8]
    cpu_vals = [r.get("cpu_core_pct", 0.0) for r in active8_rows]
    mem_vals = [r.get("private_bytes_mb", 0.0) for r in active8_rows]
    hz_vals = [r.get("act_scene_hz", 0.0) for r in active8_rows]
    host_perf = {
        "active8_samples": len(active8_rows),
        "cpu_core_pct_mean": round(sum(cpu_vals) / len(cpu_vals), 2) if cpu_vals else None,
        "cpu_core_pct_max": round(max(cpu_vals), 2) if cpu_vals else None,
        "private_mb_mean": round(sum(mem_vals) / len(mem_vals), 2) if mem_vals else None,
        "private_mb_max": round(max(mem_vals), 2) if mem_vals else None,
        "act_scene_hz_mean": round(sum(hz_vals) / len(hz_vals), 2) if hz_vals else None,
    }

    # 9-way steady sync across all 8 PIDs after Peer2 finishes driving
    logs = {"host": a51.parse_tank_log(os.path.join(rt_h, "headless.log"))}
    for k, rt in peer_rts.items():
        lp = os.path.join(rt, "headless.log")
        logs[k] = a51.parse_tank_log(lp) if os.path.exists(lp) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None}

    p1_pid = uid_to_pid.get("1001")
    p2_pid = uid_to_pid.get("1002")
    p1_ds = logs["peer1"]["drive_start_mt"]
    p2_de = logs["peer2"]["drive_end_mt"]
    min_mt = (p2_de + 2.0) if p2_de is not None else None
    sync_9way = {"ok": False, "reason": "missing_drive_end_peer2"}
    if min_mt is not None and len(distinct_pids) == 8:
        sync_9way = b2.compute_window_sync_between(logs, "peer2", distinct_pids, min_mt=min_mt)
        if not sync_9way.get("ok"):
            reasons.append(f"sync_9way_failed({sync_9way.get('reason')})")
        else:
            if sync_9way["max_err_3d_m"] > 0.05:
                reasons.append(f"sync_9way_err_gt_0.05m({sync_9way['max_err_3d_m']})")
            win_end_mt = sync_9way["window_mt"][1]
            for pid in distinct_pids:
                disp = sync_9way["per_pid"][str(pid)]["disp_m"]
                if pid in (p1_pid, p2_pid):
                    if disp <= 10.0:
                        reasons.append(f"driver_pid{pid}_disp_small({disp})")
                else:
                    h_samples = logs["host"]["by_pid"].get(pid, [])
                    if p1_ds is not None:
                        base_cands = [r for r in h_samples if r[0] >= (p1_ds - 1.0)]
                    else:
                        base_cands = h_samples
                    end_cands = [r for r in h_samples if r[0] <= win_end_mt + 0.8]
                    if base_cands and end_cands:
                        end_sample = min(end_cands, key=lambda r: abs(r[0] - win_end_mt))
                        post_settle_disp = a51.dist3d(base_cands[0][1], end_sample[1])
                    else:
                        post_settle_disp = disp
                    sync_9way["per_pid"][str(pid)]["post_settle_disp_m"] = round(post_settle_disp, 4)
                    if post_settle_disp > 0.05:
                        reasons.append(f"idle_pid{pid}_moved_post_settle({post_settle_disp:.4f})")
    else:
        reasons.append(f"cannot_run_9way_sync(p2_de={p2_de},pids={distinct_pids})")

    return {
        "scenario": "b3-1-4v4-scale",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {"host": slim_node(n_h), **{k: slim_node(v) for k, v in peer_nodes.items()}},
        "checks": {
            "join_replies_sent": j_cnt,
            "uid_to_pid": uid_to_pid,
            "uid_to_army": uid_to_army,
            "army_counts": army_counts,
            "peak_active": peak_active,
            "peak_residual": peak_res,
            "final_residual": final_res,
            "disconnect_cleanups": dc_cleanups,
            "host_perf_at_8_clients": host_perf,
            "sync_9way": sync_9way,
        },
    }


def run_b3_2_combat_settle(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b3-2-combat-settle")
    os.makedirs(pdir, exist_ok=True)
    pa_dir = os.path.join(pdir, "partA-combat-match")
    pb_dir = os.path.join(pdir, "partB-next-match-rebuild")
    os.makedirs(pa_dir, exist_ok=True)
    os.makedirs(pb_dir, exist_ok=True)

    rt_h = os.path.join(pa_dir, "host")
    rt_p1 = os.path.join(pa_dir, "peer1")
    rt_p2 = os.path.join(pa_dir, "peer2")
    sid_a = 630201

    print("  [b3-2A] Launching Host (b3_poland_settle_combat, exit-on-settle=4s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_SETTLE_COMBAT,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid_a),
        "--exit-on-settle-sec", "4", "--timeout-sec", "110",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
    ], rt_h)
    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pa_dir, "cleanup-report.json"))
        return {"scenario": "b3-2-combat-settle", "pass": False, "abort": True,
                "failure_reasons": [f"hostA_not_ready({why},state={st})"], "cleanup_a": cl}

    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid_a), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "100", "--exit-on-settle-sec", "2",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
        "--aim-target", "2033.0,5.35,2146.6", "--fire-delay-sec", "28.0", "--fire-duration-sec", "2.0",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pa_dir, "cleanup-report.json"))
        return {"scenario": "b3-2-combat-settle", "pass": False, "abort": True,
                "failure_reasons": [f"peer1_join_timeout(replies={j_cnt})"], "cleanup_a": cl}

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid_a), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "100", "--exit-on-settle-sec", "2",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cl_a_rc, cl_a, _, _ = a51.run_cleanup_check(port, os.path.join(pa_dir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "none")
    n_p1 = a51.inspect_node(rt_p1, "peer", "none")
    n_p2 = a51.inspect_node(rt_p2, "peer", "none")

    reasons = []
    abort = False
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["partA_node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    for label, node in (("host", n_h), ("peer1", n_p1), ("peer2", n_p2)):
        ec = node["launcher_finished"].get("exit_code")
        if ec != 0:
            abort = True
            reasons.append(f"partA_{label}_exit_code({ec})")
    if not cl_a.get("cleanup_pass", False) or cl_a_rc != 0:
        abort = True
        reasons.append("partA_cleanup_failed")

    hm, m1, m2 = n_h["milestones"], n_p1["milestones"], n_p2["milestones"]
    if hm.get("gm_on_hit_events", 0) <= 0:
        reasons.append(f"gm_on_hit_events={hm.get('gm_on_hit_events')}")

    # Check initial tickets (1000/1000) -> final (1000/0)
    h_init_t = next(((r.get("team1_tickets"), r.get("team2_tickets")) for r in n_h["metrics_rows"] if r.get("team1_tickets", -1) > 0), (-1, -1))
    if h_init_t != (1000, 1000):
        reasons.append(f"host_init_tickets={h_init_t}")
    if (hm.get("team1_tickets"), hm.get("team2_tickets")) != (1000, 0):
        reasons.append(f"host_final_tickets=({hm.get('team1_tickets')},{hm.get('team2_tickets')})")
    if (m1.get("team1_tickets"), m1.get("team2_tickets")) != (1000, 0):
        reasons.append(f"peer1_final_tickets=({m1.get('team1_tickets')},{m1.get('team2_tickets')})")
    if (m2.get("team1_tickets"), m2.get("team2_tickets")) != (1000, 0):
        reasons.append(f"peer2_final_tickets=({m2.get('team1_tickets')},{m2.get('team2_tickets')})")

    if hm.get("settled_mission_status") != 2:
        reasons.append(f"host_settled_status={hm.get('settled_mission_status')}")
    if hm.get("mission_end_finally_calls", 0) < 1:
        reasons.append(f"host_end_finally_calls={hm.get('mission_end_finally_calls')}")
    if (hm.get("mp_result_broadcasts", 0) < 1 or
            hm.get("mp_result_team1_win") != 1 or
            hm.get("mp_result_team2_win") != 0):
        reasons.append(
            f"host_0xf055_unexpected(cnt={hm.get('mp_result_broadcasts')},"
            f"t1={hm.get('mp_result_team1_win')},t2={hm.get('mp_result_team2_win')})"
        )
    if hm.get("settled_auto_exit") != 1:
        reasons.append(f"host_settled_auto_exit={hm.get('settled_auto_exit')}")

    uid_to_army = {u.get("uid"): u.get("army", 0) for u in n_h["tracked_units"]}
    p1_army = uid_to_army.get(1001, 0)
    p2_army = uid_to_army.get(1002, 0)
    if {p1_army, p2_army} != {1, 2}:
        reasons.append(f"unexpected_armies(p1={p1_army},p2={p2_army})")

    clog_h_found, clog_h_lines = search_clog_patterns(rt_h, [
        "AcesMission::endFinally 2",
        "MISSION_STATUS_RUNNING -> MISSION_STATUS_SUCCESS",
    ])
    for pat, ok in clog_h_found.items():
        if not ok:
            reasons.append(f"host_clog_missing({pat})")
    clog_found = {"host": clog_h_found}
    clog_lines = {"host": clog_h_lines}
    for label, army, m, rt in (("peer1", p1_army, m1, rt_p1), ("peer2", p2_army, m2, rt_p2)):
        exp_st = 2 if army == 1 else 3
        exp_clog = ("MISSION_STATUS_RUNNING -> MISSION_STATUS_SUCCESS"
                    if army == 1 else "MISSION_STATUS_RUNNING -> MISSION_STATUS_FAIL")
        if m.get("settled_mission_status") != exp_st or m.get("settled_auto_exit") != 1:
            reasons.append(f"{label}_settle_unexpected(army={army},exp={exp_st},status={m.get('settled_mission_status')},auto={m.get('settled_auto_exit')})")
        cf, cl = search_clog_patterns(rt, [exp_clog])
        clog_found[label] = cf
        clog_lines[label] = cl
        if not cf.get(exp_clog):
            reasons.append(f"{label}_clog_missing({exp_clog})")

    # Part B: Immediate next-match rebuild on same port
    if abort:
        return {
            "scenario": "b3-2-combat-settle",
            "pass": False,
            "abort": True,
            "failure_reasons": reasons,
            "cleanup_a": cl_a,
            "nodes_a": {"host": slim_node(n_h), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)},
            "checks": {"partA_clog_lines": clog_lines},
        }

    print("  [b3-2B] Rebuilding next match on same port...", flush=True)
    rt_hb = os.path.join(pb_dir, "host")
    rt_1b = os.path.join(pb_dir, "peer1b")
    rt_2b = os.path.join(pb_dir, "peer2b")
    sid_b = 630202
    p_hb, o_hb, e_hb = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_hb, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid_b),
        "--timeout-sec", "110", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_hb)
    ready_b, st_b, why_b = a51.wait_host_ready(p_hb, rt_hb, 45.0)
    if not ready_b:
        if p_hb.poll() is None:
            p_hb.terminate()
        o_hb.close(); e_hb.close()
        _, cl_b, _, _ = a51.run_cleanup_check(port, os.path.join(pb_dir, "cleanup-report.json"))
        return {"scenario": "b3-2-combat-settle", "pass": False, "abort": True,
                "failure_reasons": reasons + [f"hostB_not_ready({why_b},state={st_b})"], "cleanup_a": cl_a, "cleanup_b": cl_b}

    p_1b, o_1b, e_1b = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_1b, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid_b), "--user-id", "2001", "--nick", "Peer1B",
        "--timeout-sec", "60", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_1b)
    j_ok_b, j_cnt_b = a51.wait_host_join_replies(p_hb, rt_hb, 1, 35.0)
    if not j_ok_b:
        p_1b.terminate(); p_hb.terminate()
        o_1b.close(); e_1b.close(); o_hb.close(); e_hb.close()
        _, cl_b, _, _ = a51.run_cleanup_check(port, os.path.join(pb_dir, "cleanup-report.json"))
        return {"scenario": "b3-2-combat-settle", "pass": False, "abort": True,
                "failure_reasons": reasons + [f"peer1b_join_timeout(replies={j_cnt_b})"], "cleanup_a": cl_a, "cleanup_b": cl_b}

    p_2b, o_2b, e_2b = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_2b, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid_b), "--user-id", "2002", "--nick", "Peer2B",
        "--timeout-sec", "60", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_2b)
    p_1b.wait(); p_2b.wait(); p_hb.wait()
    for fh in (o_1b, e_1b, o_2b, e_2b, o_hb, e_hb):
        fh.close()

    cl_b_rc, cl_b, _, _ = a51.run_cleanup_check(port, os.path.join(pb_dir, "cleanup-report.json"))
    n_hb = a51.inspect_node(rt_hb, "host", "graceful")
    n_1b = a51.inspect_node(rt_1b, "peer", "graceful")
    n_2b = a51.inspect_node(rt_2b, "peer", "graceful")
    if not (n_hb["node_pass"] and n_1b["node_pass"] and n_2b["node_pass"]):
        abort = True
        reasons.extend(["partB_node_check_failed"] + n_hb["failure_reasons"] + n_1b["failure_reasons"] + n_2b["failure_reasons"])
    if not cl_b.get("cleanup_pass", False) or cl_b_rc != 0:
        abort = True
        reasons.append("partB_cleanup_failed")

    logs_b = {
        "hostB": a51.parse_tank_log(os.path.join(rt_hb, "headless.log")),
        "peer1b": a51.parse_tank_log(os.path.join(rt_1b, "headless.log")),
        "peer2b": a51.parse_tank_log(os.path.join(rt_2b, "headless.log")),
    }
    p1b_pid = a51.resolve_pid_by_uid(n_hb["tracked_units"], 2001) or 1
    p2b_pid = a51.resolve_pid_by_uid(n_hb["tracked_units"], 2002) or 2
    s1 = logs_b["peer1b"]["by_pid"].get(p1b_pid, [])
    s2 = logs_b["peer2b"]["by_pid"].get(p2b_pid, [])
    max_mt = min(s1[-1][0], s2[-1][0]) if (s1 and s2) else None
    sync_b = a51.compute_steady_window_sync(logs_b, "peer1b", [p1b_pid, p2b_pid], max_mt=max_mt)
    if not sync_b.get("ok") or sync_b["max_err_3d_m"] > 0.05:
        reasons.append(f"partB_sync_failed({sync_b})")
    elif sync_b["per_pid"][str(p1b_pid)]["disp_m"] <= 10.0:
        reasons.append(f"partB_p1b_disp_small({sync_b['per_pid'][str(p1b_pid)]['disp_m']})")

    return {
        "scenario": "b3-2-combat-settle",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup_a": cl_a,
        "cleanup_b": cl_b,
        "nodes_a": {"host": slim_node(n_h), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)},
        "nodes_b": {"hostB": slim_node(n_hb), "peer1b": slim_node(n_1b), "peer2b": slim_node(n_2b)},
        "checks": {
            "gm_on_hit_events": hm.get("gm_on_hit_events"),
            "host_init_tickets": list(h_init_t),
            "host_final_tickets": [hm.get("team1_tickets"), hm.get("team2_tickets")],
            "peer1_final_tickets": [m1.get("team1_tickets"), m1.get("team2_tickets")],
            "peer2_final_tickets": [m2.get("team1_tickets"), m2.get("team2_tickets")],
            "host_settle": {
                "settled_mission_status": hm.get("settled_mission_status"),
                "mp_result_broadcasts": hm.get("mp_result_broadcasts"),
                "mp_result_team1_win": hm.get("mp_result_team1_win"),
                "mp_result_team2_win": hm.get("mp_result_team2_win"),
                "mp_win_or_fail_calls": hm.get("mp_win_or_fail_calls"),
                "mp_win_or_fail_is_fail": hm.get("mp_win_or_fail_is_fail"),
                "mission_end_finally_calls": hm.get("mission_end_finally_calls"),
                "settle_mt": hm.get("settle_mt"),
                "settled_auto_exit": hm.get("settled_auto_exit"),
            },
            "peer1_army": p1_army,
            "peer2_army": p2_army,
            "peer1_settle": {"army": p1_army, "status": m1.get("settled_mission_status"), "auto_exit": m1.get("settled_auto_exit")},
            "peer2_settle": {"army": p2_army, "status": m2.get("settled_mission_status"), "auto_exit": m2.get("settled_auto_exit")},
            "clog_matched": clog_found,
            "clog_lines": clog_lines,
            "rebuild_sync": sync_b,
        },
    }


def run_b3_3_timelimit_settle(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b3-3-timelimit-settle")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")
    sid = 630301

    print("  [b3-3] Launching Host (b3_poland_settle_timelimit, timeLimit=1m, exit-on-settle=4s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_SETTLE_TIMELIMIT,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--exit-on-settle-sec", "4", "--timeout-sec", "115",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
    ], rt_h)
    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b3-3-timelimit-settle", "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"], "cleanup": cl}

    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "105", "--exit-on-settle-sec", "2",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b3-3-timelimit-settle", "pass": False, "abort": True,
                "failure_reasons": [f"peer1_join_timeout(replies={j_cnt})"], "cleanup": cl}

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "105", "--exit-on-settle-sec", "2",
        "--exit-mode", "graceful", "--metrics-interval-sec", "2",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cl_rc, cl_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "none")
    n_p1 = a51.inspect_node(rt_p1, "peer", "none")
    n_p2 = a51.inspect_node(rt_p2, "peer", "none")

    reasons = []
    abort = False
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    for label, node in (("host", n_h), ("peer1", n_p1), ("peer2", n_p2)):
        ec = node["launcher_finished"].get("exit_code")
        if ec != 0:
            abort = True
            reasons.append(f"{label}_exit_code({ec})")
    if not cl_data.get("cleanup_pass", False) or cl_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    hm, m1, m2 = n_h["milestones"], n_p1["milestones"], n_p2["milestones"]
    if hm.get("settle_mt", 0.0) < 58.0:
        reasons.append(f"settle_mt_lt_58({hm.get('settle_mt')})")
    h_init_t = next(((r.get("team1_tickets"), r.get("team2_tickets")) for r in n_h["metrics_rows"] if r.get("team1_tickets", -1) > 0), (-1, -1))
    if h_init_t != (500, 1000):
        reasons.append(f"host_init_tickets={h_init_t}")
    if (hm.get("team1_tickets"), hm.get("team2_tickets")) != (0, 1000):
        reasons.append(f"host_final_tickets=({hm.get('team1_tickets')},{hm.get('team2_tickets')})")
    if (m1.get("team1_tickets"), m1.get("team2_tickets")) != (0, 1000):
        reasons.append(f"peer1_final_tickets=({m1.get('team1_tickets')},{m1.get('team2_tickets')})")
    if (m2.get("team1_tickets"), m2.get("team2_tickets")) != (0, 1000):
        reasons.append(f"peer2_final_tickets=({m2.get('team1_tickets')},{m2.get('team2_tickets')})")

    if hm.get("settled_mission_status") != 3:
        reasons.append(f"host_settled_status={hm.get('settled_mission_status')}")
    if hm.get("mission_end_finally_calls", 0) < 1:
        reasons.append(f"host_end_finally_calls={hm.get('mission_end_finally_calls')}")
    if (hm.get("mp_result_broadcasts", 0) < 1 or
            hm.get("mp_result_team1_win") != 0 or
            hm.get("mp_result_team2_win") != 1):
        reasons.append(
            f"host_0xf055_unexpected(cnt={hm.get('mp_result_broadcasts')},"
            f"t1={hm.get('mp_result_team1_win')},t2={hm.get('mp_result_team2_win')})"
        )
    if hm.get("settled_auto_exit") != 1:
        reasons.append(f"host_settled_auto_exit={hm.get('settled_auto_exit')}")

    uid_to_army = {u.get("uid"): u.get("army", 0) for u in n_h["tracked_units"]}
    p1_army = uid_to_army.get(1001, 0)
    p2_army = uid_to_army.get(1002, 0)
    if {p1_army, p2_army} != {1, 2}:
        reasons.append(f"unexpected_armies(p1={p1_army},p2={p2_army})")

    clog_h_found, clog_h_lines = search_clog_patterns(rt_h, [
        "AcesMission::endFinally 1",
        "MISSION_STATUS_RUNNING -> MISSION_STATUS_FAIL",
    ])
    for pat, ok in clog_h_found.items():
        if not ok:
            reasons.append(f"host_clog_missing({pat})")
    clog_found = {"host": clog_h_found}
    clog_lines = {"host": clog_h_lines}
    for label, army, m, rt in (("peer1", p1_army, m1, rt_p1), ("peer2", p2_army, m2, rt_p2)):
        exp_st = 3 if army == 1 else 2
        exp_clog = ("MISSION_STATUS_RUNNING -> MISSION_STATUS_FAIL"
                    if army == 1 else "MISSION_STATUS_RUNNING -> MISSION_STATUS_SUCCESS")
        if m.get("settled_mission_status") != exp_st or m.get("settled_auto_exit") != 1:
            reasons.append(f"{label}_settle_unexpected(army={army},exp={exp_st},status={m.get('settled_mission_status')},auto={m.get('settled_auto_exit')})")
        cf, cl = search_clog_patterns(rt, [exp_clog])
        clog_found[label] = cf
        clog_lines[label] = cl
        if not cf.get(exp_clog):
            reasons.append(f"{label}_clog_missing({exp_clog})")

    return {
        "scenario": "b3-3-timelimit-settle",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cl_data,
        "nodes": {"host": slim_node(n_h), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)},
        "checks": {
            "host_init_tickets": list(h_init_t),
            "host_final_tickets": [hm.get("team1_tickets"), hm.get("team2_tickets")],
            "peer1_final_tickets": [m1.get("team1_tickets"), m1.get("team2_tickets")],
            "peer2_final_tickets": [m2.get("team1_tickets"), m2.get("team2_tickets")],
            "time_limit_sec": hm.get("time_limit_sec"),
            "host_settle": {
                "settled_mission_status": hm.get("settled_mission_status"),
                "mp_result_broadcasts": hm.get("mp_result_broadcasts"),
                "mp_result_team1_win": hm.get("mp_result_team1_win"),
                "mp_result_team2_win": hm.get("mp_result_team2_win"),
                "mp_win_or_fail_calls": hm.get("mp_win_or_fail_calls"),
                "mp_win_or_fail_is_fail": hm.get("mp_win_or_fail_is_fail"),
                "mission_end_finally_calls": hm.get("mission_end_finally_calls"),
                "settle_mt": hm.get("settle_mt"),
                "settled_auto_exit": hm.get("settled_auto_exit"),
            },
            "peer1_army": p1_army,
            "peer2_army": p2_army,
            "peer1_settle": {"army": p1_army, "status": m1.get("settled_mission_status"), "auto_exit": m1.get("settled_auto_exit")},
            "peer2_settle": {"army": p2_army, "status": m2.get("settled_mission_status"), "auto_exit": m2.get("settled_auto_exit")},
            "clog_matched": clog_found,
            "clog_lines": clog_lines,
        },
    }


def write_md(summary, out_path):
    lines = [
        f"# B3 多人扩展与战局自然结算验证报告 ({summary['run_id']})",
        "",
        f"- **结论**: `{summary['verdict']}`",
        f"- **测试地址**: `{summary['lan_ip']}:{summary['port']}`",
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
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "b3-runs"))
    ap.add_argument("--only", default="", help="Optional comma-separated scenario subset: b3-1,b3-2,b3-3")
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "b3-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting B3 Scale & Settlement Suite: {run_id} (lan_ip={args.lan_ip}, port={args.port}) ===", flush=True)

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

    all_fns = [
        ("b3-1", run_b3_1_4v4_scale),
        ("b3-2", run_b3_2_combat_settle),
        ("b3-3", run_b3_3_timelimit_settle),
    ]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        selected = [item for item in all_fns if item[0] in wanted]
    else:
        selected = all_fns

    scenarios = []
    aborted = False
    for _, fn in selected:
        res = fn(run_dir, args.lan_ip, args.port)
        scenarios.append(res)
        print(f"  {res['scenario']}: pass={res['pass']} reasons={res.get('failure_reasons')}", flush=True)
        if res.get("abort") or not res["pass"]:
            aborted = True
            break

    env_after = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_after.json"), "w", encoding="utf-8") as f:
        json.dump(env_after, f, indent=2)
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    with open(os.path.join(run_dir, "env_diff.json"), "w", encoding="utf-8") as f:
        json.dump(env_diff, f, indent=2)

    all_ok = (not aborted) and len(scenarios) == len(selected) and all(s["pass"] for s in scenarios) and env_diff["env_check_pass"]
    verdict = "PASS" if all_ok else ("ABORTED" if aborted else "FAIL")
    summary = {
        "run_id": run_id,
        "verdict": verdict,
        "lan_ip": args.lan_ip,
        "lan_interface": ip_info,
        "port": args.port,
        "aces_sha256": aces_sha,
        "env_diff": env_diff,
        "scenarios": scenarios,
    }
    sum_json = os.path.join(run_dir, "run_summary.json")
    sum_md = os.path.join(run_dir, "run_summary.md")
    with open(sum_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    write_md(summary, sum_md)
    print(f"B3 summary: {sum_json} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
