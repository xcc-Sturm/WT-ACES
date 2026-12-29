#!/usr/bin/env python3
"""B2 resilience suite: disconnect cleanup, same-UID reconnect (JIP), concurrent join, Host kill recovery."""

import argparse
from datetime import datetime
import importlib.util
import json
import os
import sys
import time


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
A52A_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A52aLanPath.py")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_b2", A51_PATH)
a52a = load_module("a52a_lan_for_b2", A52A_PATH)


def compute_window_sync_between(logs_by_name, ref_name, target_pids, min_mt=None, max_mt=None):
    """Compute max 3D error across nodes aligned by mission_time over last 3 samples in [common_start, common_end]."""
    ref_pid = target_pids[0]
    ref_samples = logs_by_name[ref_name]["by_pid"].get(ref_pid, [])
    if min_mt is not None:
        ref_samples = [r for r in ref_samples if r[0] >= min_mt]
    if max_mt is not None:
        ref_samples = [r for r in ref_samples if r[0] <= max_mt]
    if not ref_samples:
        return {"ok": False, "reason": f"no_ref_samples({ref_name},pid={ref_pid})"}

    node_names = sorted(logs_by_name.keys())
    common_start = ref_samples[0][0]
    common_end = ref_samples[-1][0]
    for nn in node_names:
        for pid in target_pids:
            cands = logs_by_name[nn]["by_pid"].get(pid, [])
            if not cands:
                return {"ok": False, "reason": f"missing_pid_{pid}_in_{nn}"}
            common_start = max(common_start, cands[0][0])
            common_end = min(common_end, cands[-1][0])
    if common_end < common_start:
        return {"ok": False, "reason": f"overlap_empty({common_start:.2f}..{common_end:.2f})"}

    anchors = [r for r in ref_samples if common_start <= r[0] <= common_end][-3:]
    if not anchors:
        return {"ok": False, "reason": f"no_anchors_in_overlap({common_start:.2f}..{common_end:.2f})"}

    per_pid = {}
    overall_max_3d = 0.0
    for pid in target_pids:
        max_p3 = 0.0
        pairs = {}
        for mt_ref, _ in anchors:
            aligned = {}
            for nn in node_names:
                cands = logs_by_name[nn]["by_pid"][pid]
                best_mt, best_pos = min(cands, key=lambda r: abs(r[0] - mt_ref))
                if abs(best_mt - mt_ref) > 0.8:
                    return {"ok": False, "reason": f"mt_align_gap_{nn}_pid{pid}={abs(best_mt - mt_ref):.3f}s"}
                aligned[nn] = best_pos
            for i in range(len(node_names)):
                for j in range(i + 1, len(node_names)):
                    na, nb = node_names[i], node_names[j]
                    d3 = a51.dist3d(aligned[na], aligned[nb])
                    pk = f"{na}<->{nb}"
                    pairs[pk] = max(pairs.get(pk, 0.0), round(d3, 4))
                    max_p3 = max(max_p3, d3)
        c_ref = logs_by_name[ref_name]["by_pid"][pid]
        end_pos = min(c_ref, key=lambda r: abs(r[0] - anchors[-1][0]))[1]
        disp = a51.dist3d(c_ref[0][1], end_pos)
        per_pid[str(pid)] = {
            "disp_m": round(disp, 4),
            "max_err_3d_m": round(max_p3, 4),
            "pairwise_max_3d_m": pairs,
        }
        overall_max_3d = max(overall_max_3d, max_p3)

    return {
        "ok": True,
        "window_mt": [round(anchors[0][0], 3), round(anchors[-1][0], 3)],
        "max_err_3d_m": round(overall_max_3d, 4),
        "per_pid": per_pid,
    }


def slim_node(n):
    return {k: v for k, v in n.items() if k not in ("report", "metrics_rows")}


def run_b2_1_cleanup_and_reconnect(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b2-1-cleanup-and-reconnect")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1a = os.path.join(pdir, "peer1a")
    rt_p1b = os.path.join(pdir, "peer1b")
    rt_p2 = os.path.join(pdir, "peer2")
    sid = 620101

    print("  [b2-1] Launching Host (timeout=235s, dc_cleanup=5s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "235", "--disconnect-cleanup-sec", "5",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b2-1-cleanup-and-reconnect", "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"], "cleanup": cl}

    print("  [b2-1] Launching Peer1A (uid=1001, timeout=55s)...", flush=True)
    p_1a, o_1a, e_1a = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1a, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "55", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1a)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1a.terminate(); p_h.terminate()
        o_1a.close(); e_1a.close(); o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b2-1-cleanup-and-reconnect", "pass": False, "abort": True,
                "failure_reasons": [f"peer1a_join_timeout(replies={j_cnt})"], "cleanup": cl}

    print("  [b2-1] Launching Peer2 (uid=1002, timeout=170s, idle)...", flush=True)
    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "170", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_p2)

    p_1a.wait()
    o_1a.close(); e_1a.close()
    print("  [b2-1] Peer1A exited; waiting 12s for Host disconnect cleanup...", flush=True)
    time.sleep(12.0)

    print("  [b2-1] Launching Peer1B reconnect (same uid=1001, timeout=65s)...", flush=True)
    p_1b, o_1b, e_1b = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1b, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "65", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1b)

    p_1b.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1b, e_1b, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "graceful")
    n_1a = a51.inspect_node(rt_p1a, "peer", "graceful")
    n_1b = a51.inspect_node(rt_p1b, "peer", "graceful")
    n_2 = a51.inspect_node(rt_p2, "peer", "graceful")

    reasons = []
    abort = False
    if not (n_h["node_pass"] and n_1a["node_pass"] and n_1b["node_pass"] and n_2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_1a["failure_reasons"] + n_1b["failure_reasons"] + n_2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")

    hm = n_h["milestones"]
    dc_cleanups = hm.get("disconnect_cleanups", 0)
    reconn_reuses = hm.get("reconnect_reuses", 0)
    mrows = n_h["metrics_rows"]
    mid_clean_rows = [r for r in mrows if r.get("active_connected_clients") == 1 and r.get("residual_world_units") == 1]
    peak_active = max((r.get("active_connected_clients", 0) for r in mrows), default=0)
    peak_res = max((r.get("residual_world_units", 0) for r in mrows), default=0)
    final_res = mrows[-1].get("residual_world_units", -1) if mrows else -1
    if dc_cleanups < 3:
        reasons.append(f"disconnect_cleanups_lt_3({dc_cleanups})")
    if reconn_reuses < 1:
        reasons.append(f"reconnect_reuses_lt_1({reconn_reuses})")
    if not mid_clean_rows:
        reasons.append("missing_active1_residual1_cleanup_window")
    if peak_active != 2 or peak_res != 2:
        reasons.append(f"unexpected_peaks(active={peak_active},res={peak_res})")
    if final_res != 0:
        reasons.append(f"final_residual_nonzero({final_res})")

    # Verify Peer1A and Peer1B sync against Host and Peer2
    l_h = a51.parse_tank_log(os.path.join(rt_h, "headless.log"))
    l_1a = a51.parse_tank_log(os.path.join(rt_p1a, "headless.log"))
    l_1b = a51.parse_tank_log(os.path.join(rt_p1b, "headless.log"))
    l_2 = a51.parse_tank_log(os.path.join(rt_p2, "headless.log"))
    p1_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1001) or 1
    p2_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1002) or 2

    s1a_max = l_1a["by_pid"].get(p1_pid, [])[-1][0] if l_1a["by_pid"].get(p1_pid) else None
    sync_1a = a51.compute_steady_window_sync({"host": l_h, "peer1a": l_1a, "peer2": l_2}, "peer1a", [p1_pid, p2_pid], max_mt=s1a_max)
    if not sync_1a.get("ok") or sync_1a["max_err_3d_m"] > 0.05:
        reasons.append(f"sync_1a_failed({sync_1a})")
    elif sync_1a["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
        reasons.append(f"p1a_disp_small({sync_1a['per_pid'][str(p1_pid)]['disp_m']})")

    s1b_min = l_1b["by_pid"].get(p1_pid, [])[0][0] if l_1b["by_pid"].get(p1_pid) else None
    s1b_max = l_1b["by_pid"].get(p1_pid, [])[-1][0] if l_1b["by_pid"].get(p1_pid) else None
    sync_1b = compute_window_sync_between({"host": l_h, "peer1b": l_1b, "peer2": l_2}, "peer1b", [p1_pid, p2_pid], min_mt=s1b_min, max_mt=s1b_max)
    if not sync_1b.get("ok") or sync_1b["max_err_3d_m"] > 0.05:
        reasons.append(f"sync_1b_failed({sync_1b})")
    else:
        if l_1b["drive_start_mt"] is None or l_1b["drive_end_mt"] is None:
            reasons.append("p1b_missing_drive_markers")
        if sync_1b["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"p2_moved_during_reconnect({sync_1b['per_pid'][str(p2_pid)]['disp_m']})")

    # Check Peer1B actually moved after reconnect (compare Peer1B start vs end)
    p1b_samples = l_1b["by_pid"].get(p1_pid, [])
    p1b_disp = a51.dist3d(p1b_samples[0][1], p1b_samples[-1][1]) if len(p1b_samples) >= 2 else 0.0
    if p1b_disp <= 10.0:
        reasons.append(f"p1b_disp_small({p1b_disp:.4f})")

    return {
        "scenario": "b2-1-cleanup-and-reconnect",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {"host": slim_node(n_h), "peer1a": slim_node(n_1a), "peer1b": slim_node(n_1b), "peer2": slim_node(n_2)},
        "checks": {
            "uid_to_pid": {"1001": p1_pid, "1002": p2_pid},
            "disconnect_cleanups": dc_cleanups,
            "reconnect_reuses": reconn_reuses,
            "mid_clean_rows_count": len(mid_clean_rows),
            "peak_active": peak_active,
            "peak_residual": peak_res,
            "final_residual": final_res,
            "p1b_disp_m": round(p1b_disp, 4),
            "sync_1a": sync_1a,
            "sync_1b": sync_1b,
        },
    }


def run_b2_2_concurrent_join(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b2-2-concurrent-join")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")
    rt_p3 = os.path.join(pdir, "peer3")
    sid = 620201

    print("  [b2-2] Launching Host (timeout=150s, dc_cleanup=5s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "150", "--disconnect-cleanup-sec", "5",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"scenario": "b2-2-concurrent-join", "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"], "cleanup": cl}

    print("  [b2-2] Launching Peer1, Peer2, Peer3 simultaneously (0ms gap)...", flush=True)
    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "75", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "6", "--drive-duration-sec", "6",
    ], rt_p1)
    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "80", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "18", "--drive-duration-sec", "6",
    ], rt_p2)
    p_3, o_3, e_3 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p3, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1003", "--nick", "Peer3",
        "--timeout-sec", "85", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_p3)

    p_1.wait(); p_2.wait(); p_3.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_3, e_3, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "graceful")
    n_1 = a51.inspect_node(rt_p1, "peer", "graceful")
    n_2 = a51.inspect_node(rt_p2, "peer", "graceful")
    n_3 = a51.inspect_node(rt_p3, "peer", "graceful")

    reasons = []
    abort = False
    if not (n_h["node_pass"] and n_1["node_pass"] and n_2["node_pass"] and n_3["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_1["failure_reasons"] + n_2["failure_reasons"] + n_3["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")

    mrows = n_h["metrics_rows"]
    peak_active = max((r.get("active_connected_clients", 0) for r in mrows), default=0)
    peak_res = max((r.get("residual_world_units", 0) for r in mrows), default=0)
    final_res = mrows[-1].get("residual_world_units", -1) if mrows else -1
    dc_cleanups = n_h["milestones"].get("disconnect_cleanups", 0)
    if peak_active != 3 or peak_res != 3:
        reasons.append(f"expected_3_clients_and_units(active={peak_active},res={peak_res})")
    if dc_cleanups < 3 or final_res != 0:
        reasons.append(f"cleanup_incomplete(dc={dc_cleanups},final_res={final_res})")

    p1_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1001)
    p2_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1002)
    p3_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1003)
    pids = [p1_pid, p2_pid, p3_pid]
    if any(p is None for p in pids) or len(set(pids)) != 3:
        reasons.append(f"pid_collision_or_missing({pids})")

    sync_4way = {"ok": False}
    if all(p is not None for p in pids):
        logs = {
            "host": a51.parse_tank_log(os.path.join(rt_h, "headless.log")),
            "peer1": a51.parse_tank_log(os.path.join(rt_p1, "headless.log")),
            "peer2": a51.parse_tank_log(os.path.join(rt_p2, "headless.log")),
            "peer3": a51.parse_tank_log(os.path.join(rt_p3, "headless.log")),
        }
        p2_de = logs["peer2"]["drive_end_mt"]
        min_mt = (p2_de + 2.0) if p2_de is not None else None
        sync_4way = compute_window_sync_between(logs, "peer1", pids, min_mt=min_mt)
        if not sync_4way.get("ok") or sync_4way["max_err_3d_m"] > 0.05:
            reasons.append(f"sync_4way_failed({sync_4way})")
        else:
            # t2_player02 on avg_poland meets a static obstacle ~6.3m ahead, so require >5.0m for drivers (vs <=0.05m idle)
            if sync_4way["per_pid"][str(p1_pid)]["disp_m"] <= 5.0:
                reasons.append(f"p1_disp_small({sync_4way['per_pid'][str(p1_pid)]['disp_m']})")
            if sync_4way["per_pid"][str(p2_pid)]["disp_m"] <= 5.0:
                reasons.append(f"p2_disp_small({sync_4way['per_pid'][str(p2_pid)]['disp_m']})")
            if sync_4way["per_pid"][str(p3_pid)]["disp_m"] > 0.05:
                reasons.append(f"p3_moved({sync_4way['per_pid'][str(p3_pid)]['disp_m']})")

    return {
        "scenario": "b2-2-concurrent-join",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {"host": slim_node(n_h), "peer1": slim_node(n_1), "peer2": slim_node(n_2), "peer3": slim_node(n_3)},
        "checks": {
            "uid_to_pid": {"1001": p1_pid, "1002": p2_pid, "1003": p3_pid},
            "peak_active": peak_active,
            "peak_residual": peak_res,
            "final_residual": final_res,
            "disconnect_cleanups": dc_cleanups,
            "sync_4way": sync_4way,
        },
    }


def run_b2_3_host_kill_recovery(run_dir, lan_ip, port):
    pdir = os.path.join(run_dir, "b2-3-host-kill-recovery")
    os.makedirs(pdir, exist_ok=True)

    # 3a: kill HostA while Peer1 & Peer2 are connected
    rt_ha = os.path.join(pdir, "hostA")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")
    print("  [b2-3a] Launching HostA (timeout=65s, exit_mode=kill)...", flush=True)
    p_ha, o_ha, e_ha = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_ha, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", "620301",
        "--timeout-sec", "65", "--exit-mode", "kill", "--metrics-interval-sec", "5",
    ], rt_ha)
    ready, st, why = a51.wait_host_ready(p_ha, rt_ha, 45.0)
    if not ready:
        if p_ha.poll() is None:
            p_ha.terminate()
        o_ha.close(); e_ha.close()
        _, cl, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-3a.json"))
        return {"scenario": "b2-3-host-kill-recovery", "pass": False, "abort": True,
                "failure_reasons": [f"hostA_not_ready({why},state={st})"], "cleanup_3a": cl}

    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", "620301", "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "120", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_p1)
    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", "620301", "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "120", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_p2)

    p_ha.wait(); p_1.wait(); p_2.wait()
    for fh in (o_ha, e_ha, o_1, e_1, o_2, e_2):
        fh.close()

    cl3a_rc, cl3a, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-3a.json"))
    n_ha = a51.inspect_node(rt_ha, "host", "kill")
    # Peers exit on their own via peer_host_lost_stop BEFORE 120s timeout (exit_code=0, timed_out=False)
    n_p1 = a51.inspect_node(rt_p1, "peer", "graceful")
    n_p2 = a51.inspect_node(rt_p2, "peer", "graceful")

    reasons = []
    abort = False
    for nm, nd in (("peer1", n_p1), ("peer2", n_p2)):
        fin = nd["launcher_finished"]
        hl_stop = nd["milestones"].get("peer_host_lost_stops", 0)
        exc = nd["exception_count"]
        dmps = len(nd["dmp_files"])
        dc_lost = any(d.get("reason_code") == 0 for d in nd["disconnect_events"])
        if exc != 0 or dmps != 0 or fin.get("exit_code") != 0 or fin.get("timed_out") is not False or hl_stop != 1 or not dc_lost:
            abort = True
            reasons.append(f"{nm}_host_lost_exit_failed(exc={exc},dmp={dmps},exit={fin.get('exit_code_hex')},timed_out={fin.get('timed_out')},hl_stop={hl_stop},dc_lost={dc_lost})")
    if not n_ha["node_pass"] or not cl3a.get("cleanup_pass") or cl3a_rc != 0:
        abort = True
        reasons.extend(["hostA_or_cleanup3a_failed"] + n_ha["failure_reasons"])

    if abort:
        return {"scenario": "b2-3-host-kill-recovery", "pass": False, "abort": True,
                "failure_reasons": reasons, "cleanup_3a": cl3a,
                "nodes_3a": {"hostA": slim_node(n_ha), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)}}

    # 3b: fast rebuild on exact same port 20010
    print("  [b2-3b] HostA kill & clean peer exits passed; rebuilding HostB on same port...", flush=True)
    rt_hb = os.path.join(pdir, "hostB")
    rt_1b = os.path.join(pdir, "peer1b")
    rt_2b = os.path.join(pdir, "peer2b")
    p_hb, o_hb, e_hb = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_hb, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", "620302",
        "--timeout-sec", "125", "--disconnect-cleanup-sec", "5",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_hb)
    ready_b, st_b, why_b = a51.wait_host_ready(p_hb, rt_hb, 45.0)
    if not ready_b:
        if p_hb.poll() is None:
            p_hb.terminate()
        o_hb.close(); e_hb.close()
        _, cl3b, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-3b.json"))
        return {"scenario": "b2-3-host-kill-recovery", "pass": False, "abort": True,
                "failure_reasons": [f"hostB_not_ready({why_b},state={st_b})"], "cleanup_3a": cl3a, "cleanup_3b": cl3b}

    p_1b, o_1b, e_1b = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_1b, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", "620302", "--user-id", "2001", "--nick", "Peer1B",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_1b)
    j_ok, j_cnt = a51.wait_host_join_replies(p_hb, rt_hb, 1, 35.0)
    if not j_ok:
        p_1b.terminate(); p_hb.terminate()
        o_1b.close(); e_1b.close(); o_hb.close(); e_hb.close()
        _, cl3b, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-3b.json"))
        return {"scenario": "b2-3-host-kill-recovery", "pass": False, "abort": True,
                "failure_reasons": [f"peer1b_join_timeout({j_cnt})"], "cleanup_3a": cl3a, "cleanup_3b": cl3b}

    p_2b, o_2b, e_2b = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_2b, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", "620302", "--user-id", "2002", "--nick", "Peer2B",
        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_2b)

    p_1b.wait(); p_2b.wait(); p_hb.wait()
    for fh in (o_1b, e_1b, o_2b, e_2b, o_hb, e_hb):
        fh.close()

    cl3b_rc, cl3b, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-3b.json"))
    n_hb = a51.inspect_node(rt_hb, "host", "graceful")
    n_1b = a51.inspect_node(rt_1b, "peer", "graceful")
    n_2b = a51.inspect_node(rt_2b, "peer", "graceful")
    if not (n_hb["node_pass"] and n_1b["node_pass"] and n_2b["node_pass"]) or not cl3b.get("cleanup_pass") or cl3b_rc != 0:
        abort = True
        reasons.extend(["rebuild3b_failed"] + n_hb["failure_reasons"] + n_1b["failure_reasons"] + n_2b["failure_reasons"])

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
        reasons.append(f"rebuild3b_sync_failed({sync_b})")

    return {
        "scenario": "b2-3-host-kill-recovery",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup_3a": cl3a,
        "cleanup_3b": cl3b,
        "nodes_3a": {"hostA": slim_node(n_ha), "peer1": slim_node(n_p1), "peer2": slim_node(n_p2)},
        "nodes_3b": {"hostB": slim_node(n_hb), "peer1b": slim_node(n_1b), "peer2b": slim_node(n_2b)},
        "checks": {
            "peer1_host_lost_stops": n_p1["milestones"].get("peer_host_lost_stops"),
            "peer2_host_lost_stops": n_p2["milestones"].get("peer_host_lost_stops"),
            "rebuild_sync": sync_b,
        },
    }


def write_md(summary, out_path):
    lines = [
        f"# B2 韧性验证报告 ({summary['run_id']})",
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
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "b2-runs"))
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "b2-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting B2 Resilience Suite: {run_id} (lan_ip={args.lan_ip}, port={args.port}) ===", flush=True)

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

    scenarios = []
    aborted = False
    for fn in (run_b2_1_cleanup_and_reconnect, run_b2_2_concurrent_join, run_b2_3_host_kill_recovery):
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

    all_ok = (not aborted) and len(scenarios) == 3 and all(s["pass"] for s in scenarios) and env_diff["env_check_pass"]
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
    print(f"B2 summary: {sum_json} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
