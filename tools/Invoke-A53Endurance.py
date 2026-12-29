#!/usr/bin/env python3
"""A5.3 single-host real LAN-path 30-minute endurance & 3x same-port rebuild runner."""

import argparse
from datetime import datetime
import glob
import importlib.util
import json
import os
import subprocess
import sys
import time


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
A52A_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A52aLanPath.py")
MISSION_ENDURANCE = os.path.join(REPO_ROOT, "missions", "a53_poland_endurance.blk")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_a53", A51_PATH)
a52a = load_module("a52a_lan_for_a53", A52A_PATH)


def inspect_clog_files_custom(rt_dir, max_mib):
    """Verify .clog size is below max_mib (and well below 60 MiB cap) with 0 strmQuota spam."""
    clogs = sorted(glob.glob(os.path.join(rt_dir, "game_logs", "*.clog")))
    results = []
    all_ok = True
    max_bytes = int(max_mib * 1024 * 1024)
    for p in clogs:
        sz = os.path.getsize(p)
        with open(p, "rb") as f:
            raw = f.read()
        dec = bytes(b ^ a51.CLOG_KEY[i & 127] for i, b in enumerate(raw)).decode("utf-8", "replace")
        sq513 = dec.count("strmQuota=-513M+512M")
        ok = (sz < max_bytes) and (sq513 == 0)
        if not ok:
            all_ok = False
        results.append({
            "file": p,
            "bytes": sz,
            "mib": round(sz / 1048576.0, 3),
            "max_mib_limit": max_mib,
            "strmQuota_513_count": sq513,
            "ok": ok,
        })
    if not clogs:
        all_ok = False
    return {"clogs": results, "all_clogs_ok": all_ok}


def inspect_node_custom(rt_dir, role, expected_exit_mode, max_clog_mib):
    """Evaluate a node using a custom .clog size threshold instead of A5.1's fixed 5 MiB."""
    node = a51.inspect_node(rt_dir, role, expected_exit_mode)
    clog_info = inspect_clog_files_custom(rt_dir, max_clog_mib)
    node["clog"] = clog_info
    reasons = [r for r in node["failure_reasons"] if r != "clog_check_failed"]
    if not clog_info["all_clogs_ok"]:
        reasons.append(f"clog_check_failed(limit_mib={max_clog_mib})")
    node["failure_reasons"] = reasons
    node["node_pass"] = len(reasons) == 0
    return node


def write_endurance_host_mission_desc(rt_h):
    """Write Host mission_desc.blk with explicit timeLimit:i=60 and portable mission path."""
    os.makedirs(rt_h, exist_ok=True)
    desc_path = os.path.join(rt_h, "mission_desc.blk")
    content = (
        'name:t="a53_endurance_probe"\r\n'
        'type:t="domination"\r\n'
        'level:t="levels/avg_poland.bin"\r\n'
        'mis_file:t="wt_aces_missions/a53_poland_endurance.blk"\r\n'
        '_gameMode:i=12\r\n'
        'environment:t="Day"\r\n'
        'weather:t="clear"\r\n'
        'difficulty:t="realistic"\r\n'
        'timeLimit:i=60\r\n'
        'localMP:b=yes\r\n'
        'maxPlayers:i=16\r\n'
        'allowJIP:b=yes\r\n'
        'allowEmptyTeams:b=yes\r\n'
        'gt_versus:b=yes\r\n'
        'gt_use_stats:b=yes\r\n'
        'gt_mp_tickets:b=yes\r\n'
        'gt_mp_capture:b=yes\r\n'
    )
    with open(desc_path, "wb") as f:
        f.write(content.encode("utf-8"))
    return desc_path


def summarize_series(vals):
    if not vals:
        return {"count": 0, "min": None, "mean": None, "p95": None, "max": None}
    sv = sorted(vals)
    idx95 = min(len(sv) - 1, max(0, int(0.95 * (len(sv) - 1))))
    return {
        "count": len(vals),
        "min": round(sv[0], 3),
        "mean": round(sum(vals) / len(vals), 3),
        "p95": round(sv[idx95], 3),
        "max": round(sv[-1], 3),
    }


def summarize_node_metrics(metrics_rows):
    return {
        "samples": len(metrics_rows),
        "cpu_pct": summarize_series([r.get("cpu_pct", 0.0) for r in metrics_rows]),
        "cpu_core_pct": summarize_series([r.get("cpu_core_pct", 0.0) for r in metrics_rows]),
        "working_set_mb": summarize_series([r.get("working_set_mb", 0.0) for r in metrics_rows]),
        "private_bytes_mb": summarize_series([r.get("private_bytes_mb", 0.0) for r in metrics_rows]),
    }


def ols_slope(xs, ys):
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom <= 0.0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom


def evaluate_memory_trend(metrics_rows, anchor_uptime_ms, label):
    """Evaluate README A5.3 Host private_bytes_mb rules: warmup 0-10m, steady 10-30m."""
    pts = []
    for r in metrics_rows:
        um = r.get("uptime_ms")
        pb = r.get("private_bytes_mb")
        if um is None or pb is None:
            continue
        rel_min = (um - anchor_uptime_ms) / 60000.0
        pts.append((rel_min, float(pb)))

    warmup = [p for p in pts if 0.0 <= p[0] < 10.0]
    steady = [p for p in pts if 10.0 <= p[0] <= 30.0]
    w1 = [p for p in steady if 10.0 <= p[0] < 20.0]
    w2 = [p for p in steady if 20.0 <= p[0] <= 30.0]

    if not (w1 and w2 and len(steady) >= 10):
        return {
            "anchor_label": label,
            "anchor_uptime_ms": anchor_uptime_ms,
            "ok": False,
            "reason": f"insufficient_samples(warmup={len(warmup)},w1={len(w1)},w2={len(w2)})",
        }

    mean_w1 = sum(p[1] for p in w1) / len(w1)
    mean_w2 = sum(p[1] for p in w2) / len(w2)
    mean_diff = mean_w2 - mean_w1
    diff_limit = min(64.0, 0.10 * mean_w1)
    crit_a_pass = mean_diff <= diff_limit

    slope_mb_per_min = ols_slope([p[0] for p in steady], [p[1] for p in steady])
    crit_b_pass = slope_mb_per_min <= 2.0

    bins = []
    for idx, (lo, hi) in enumerate(((10.0, 15.0), (15.0, 20.0), (20.0, 25.0), (25.0, 30.0))):
        if idx < 3:
            bpts = [p for p in steady if lo <= p[0] < hi]
        else:
            bpts = [p for p in steady if lo <= p[0] <= hi]
        if len(bpts) >= 2:
            net_inc = bpts[-1][1] - bpts[0][1]
        else:
            net_inc = 0.0
        bins.append({
            "window_min": f"[{int(lo)},{int(hi)}]",
            "samples": len(bpts),
            "start_mb": round(bpts[0][1], 3) if bpts else None,
            "end_mb": round(bpts[-1][1], 3) if bpts else None,
            "net_increase_mb": round(net_inc, 3),
            "exceeds_25mb": net_inc > 25.0,
        })

    consec_3_gt_25 = False
    for i in range(len(bins) - 2):
        if bins[i]["exceeds_25mb"] and bins[i + 1]["exceeds_25mb"] and bins[i + 2]["exceeds_25mb"]:
            consec_3_gt_25 = True
            break
    crit_c_pass = not consec_3_gt_25

    return {
        "anchor_label": label,
        "anchor_uptime_ms": anchor_uptime_ms,
        "warmup_0_10m_stats": summarize_series([p[1] for p in warmup]),
        "steady_10_30m_samples": len(steady),
        "w1_10_20m_mean_mb": round(mean_w1, 3),
        "w2_20_30m_mean_mb": round(mean_w2, 3),
        "w2_minus_w1_mb": round(mean_diff, 3),
        "diff_limit_mb": round(diff_limit, 3),
        "crit_a_mean_shift_pass": crit_a_pass,
        "steady_slope_mb_per_min": round(slope_mb_per_min, 5),
        "crit_b_slope_pass": crit_b_pass,
        "five_min_bins": bins,
        "consec_3_bins_gt_25mb": consec_3_gt_25,
        "crit_c_bins_pass": crit_c_pass,
        "ok": crit_a_pass and crit_b_pass and crit_c_pass,
    }


def evaluate_endurance_connectivity_and_clock(mrows, devs):
    """Check >=1800s dual-client steady online, 0 unexpected disconnects, monotonic mission_time."""
    reasons = []
    in_flight = [r for r in mrows if r.get("mp_state") == 7]
    dual_rows = [r for r in mrows if r.get("active_connected_clients") == 2]

    if len(in_flight) < 10:
        reasons.append(f"too_few_mp7_rows({len(in_flight)})")
        return {"ok": False, "reasons": reasons}

    if len(dual_rows) < 10:
        reasons.append(f"too_few_dual_client_rows({len(dual_rows)})")
        return {"ok": False, "reasons": reasons}

    t_dual_start_ms = dual_rows[0]["uptime_ms"]
    t_dual_end_ms = dual_rows[-1]["uptime_ms"]
    dual_online_sec = (t_dual_end_ms - t_dual_start_ms) / 1000.0
    if dual_online_sec < 1800.0:
        reasons.append(f"dual_online_lt_1800s({dual_online_sec:.2f}s)")

    span_rows = [r for r in mrows if t_dual_start_ms <= r["uptime_ms"] <= t_dual_end_ms]
    non_dual_in_span = [
        {"uptime_ms": r["uptime_ms"], "mt": r.get("mission_time"), "active": r.get("active_connected_clients"), "mp_state": r.get("mp_state")}
        for r in span_rows
        if r.get("active_connected_clients") != 2 or r.get("mp_state") != 7
    ]
    if non_dual_in_span:
        reasons.append(f"steady_span_interrupted(count={len(non_dual_in_span)})")

    unexpected_devs = []
    for d in devs:
        um = d.get("uptime_ms", 0)
        rc = d.get("reason_code")
        rel_s = (um - t_dual_start_ms) / 1000.0
        if rc != 1 or rel_s < 1800.0:
            unexpected_devs.append({"event": d, "rel_sec_from_dual_start": round(rel_s, 3)})
    if len(devs) != 2 or unexpected_devs:
        reasons.append(f"disconnect_anomaly(total={len(devs)},unexpected={len(unexpected_devs)})")

    mt_stalls = []
    max_dt_mt = 0.0
    for i in range(1, len(in_flight)):
        prev_mt = in_flight[i - 1].get("mission_time", 0.0)
        cur_mt = in_flight[i].get("mission_time", 0.0)
        dt_mt = cur_mt - prev_mt
        if dt_mt <= 0.0:
            mt_stalls.append({"idx": i, "prev_mt": prev_mt, "cur_mt": cur_mt})
        if dt_mt > max_dt_mt:
            max_dt_mt = dt_mt
    mt_span = in_flight[-1].get("mission_time", 0.0) - in_flight[0].get("mission_time", 0.0)
    if mt_stalls or mt_span < 1840.0:
        reasons.append(f"mission_time_check_failed(stalls={len(mt_stalls)},span={mt_span:.2f}s)")

    return {
        "ok": len(reasons) == 0,
        "reasons": reasons,
        "mp7_start_uptime_ms": in_flight[0]["uptime_ms"],
        "t_dual_start_uptime_ms": t_dual_start_ms,
        "t_dual_end_uptime_ms": t_dual_end_ms,
        "dual_online_sec": round(dual_online_sec, 3),
        "dual_span_sample_count": len(span_rows),
        "non_dual_in_span": non_dual_in_span,
        "disconnect_count": len(devs),
        "unexpected_disconnect_count": len(unexpected_devs),
        "unexpected_disconnects": unexpected_devs,
        "mission_time_span_sec": round(mt_span, 3),
        "mission_time_stall_count": len(mt_stalls),
        "max_sample_mt_step_sec": round(max_dt_mt, 3),
    }


def read_last_jsonl_row(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            sz = f.tell()
            if sz <= 0:
                return None
            f.seek(max(0, sz - 4096))
            lines = f.read().decode("utf-8", "replace").strip().splitlines()
            if lines:
                return json.loads(lines[-1])
    except Exception:
        return None
    return None


def wait_endurance_processes(p_h, p_1, p_2, rt_h):
    """Wait for all 3 processes while logging periodic progress and detecting premature exits."""
    t_start = time.monotonic()
    last_log = 0.0
    premature_exits = []
    seen_done = set()
    metrics_path = os.path.join(rt_h, "metrics.jsonl")
    # Nominal timeouts from Host start: p_2 ~1880s, p_1 ~1895s, p_h ~1930s
    min_expected = {"host": 1850.0, "peer1": 1800.0, "peer2": 1775.0}

    while True:
        elapsed = time.monotonic() - t_start
        for name, proc in (("peer2", p_2), ("peer1", p_1), ("host", p_h)):
            rc = proc.poll()
            if rc is not None and name not in seen_done:
                seen_done.add(name)
                print(f"    [part1] {name} exited at t={elapsed:.1f}s rc={rc}", flush=True)
                if elapsed < min_expected[name] or rc != 0:
                    premature_exits.append({"node": name, "elapsed_s": round(elapsed, 1), "rc": rc})

        if len(seen_done) == 3:
            break

        if premature_exits:
            print(f"    [part1] premature exit detected: {premature_exits}; stopping remaining processes...", flush=True)
            for name, proc in (("peer2", p_2), ("peer1", p_1), ("host", p_h)):
                if proc.poll() is None:
                    proc.terminate()
            for proc in (p_2, p_1, p_h):
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
            break

        if elapsed - last_log >= 120.0:
            last_log = elapsed
            row = read_last_jsonl_row(metrics_path)
            if row:
                print(
                    f"    [part1] t={elapsed:.0f}s mt={row.get('mission_time', 0):.1f}s "
                    f"mp_state={row.get('mp_state')} active={row.get('active_connected_clients')} "
                    f"priv_mb={row.get('private_bytes_mb')} exc={row.get('exception_count')}",
                    flush=True,
                )
        time.sleep(2.0)

    return premature_exits


def run_part1_endurance(run_dir, lan_ip, port, sid):
    """Run 1x 30-minute dual-peer online endurance session over real local LAN IP."""
    pdir = os.path.join(run_dir, "part1-endurance-30m")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")

    desc_path = write_endurance_host_mission_desc(rt_h)
    print(f"  [part1-endurance-30m] Launching Host on {lan_ip}:{port} (timeout=1930s)...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h,
        "--mission-file", MISSION_ENDURANCE, "--mission-desc", desc_path,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "1930", "--exit-mode", "graceful", "--graceful-wait-sec", "15",
        "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "phase": "part1-endurance-30m", "pass": False, "abort": True,
            "failure_reasons": [f"host_not_ready({why},state={st})"],
            "live_udp_endpoint": ep_info, "cleanup": cleanup_data,
        }

    print(f"  [part1-endurance-30m] Host ready (mp_state={st}); launching Peer1...", flush=True)
    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "1870", "--exit-mode", "graceful", "--graceful-wait-sec", "15",
        "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "phase": "part1-endurance-30m", "pass": False, "abort": True,
            "failure_reasons": [f"peer1_join_timeout(replies={j_cnt})"],
            "live_udp_endpoint": ep_info, "cleanup": cleanup_data,
        }

    print(f"  [part1-endurance-30m] Peer1 joined (replies={j_cnt}); launching Peer2 (30-min steady window begins)...", flush=True)
    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "1845", "--exit-mode", "graceful", "--graceful-wait-sec", "15",
        "--metrics-interval-sec", "5", "--drive-throttle", "0.0",
    ], rt_p2)

    premature_exits = wait_endurance_processes(p_h, p_1, p_2, rt_h)
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = inspect_node_custom(rt_h, "host", "graceful", max_clog_mib=30.0)
    n_p1 = inspect_node_custom(rt_p1, "peer", "graceful", max_clog_mib=30.0)
    n_p2 = inspect_node_custom(rt_p2, "peer", "graceful", max_clog_mib=30.0)

    abort = False
    reasons = []
    if premature_exits:
        abort = True
        reasons.append(f"premature_exits({premature_exits})")
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    h_bind_ok, h_bind = a52a.verify_host_lan_bind(os.path.join(rt_h, "headless.log"), lan_ip, port)
    p1_dial_ok, p1_dial = a52a.verify_peer_lan_dial(os.path.join(rt_p1, "headless.log"), lan_ip, port)
    p2_dial_ok, p2_dial = a52a.verify_peer_lan_dial(os.path.join(rt_p2, "headless.log"), lan_ip, port)
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")
    if not h_bind_ok:
        reasons.append(f"host_bind_ip_mismatch({h_bind})")
    if not (p1_dial_ok and p2_dial_ok):
        reasons.append(f"peer_dial_ip_mismatch(p1={p1_dial},p2={p2_dial})")

    mrows = n_h["metrics_rows"]
    devs = n_h["disconnect_events"]
    conn_clock = evaluate_endurance_connectivity_and_clock(mrows, devs)
    if not conn_clock.get("ok"):
        reasons.extend(conn_clock.get("reasons", []))

    mem_dual = {"ok": False, "reason": "no_dual_anchor"}
    mem_mp7 = {"ok": False, "reason": "no_mp7_anchor"}
    if conn_clock.get("t_dual_start_uptime_ms") is not None:
        mem_dual = evaluate_memory_trend(mrows, conn_clock["t_dual_start_uptime_ms"], "dual_client_start")
        if not mem_dual.get("ok"):
            reasons.append(f"memory_trend_failed({mem_dual})")
    if conn_clock.get("mp7_start_uptime_ms") is not None:
        mem_mp7 = evaluate_memory_trend(mrows, conn_clock["mp7_start_uptime_ms"], "mp_state_7_start")

    logs = {
        "host": a51.parse_tank_log(os.path.join(rt_h, "headless.log")),
        "peer1": a51.parse_tank_log(os.path.join(rt_p1, "headless.log")),
        "peer2": a51.parse_tank_log(os.path.join(rt_p2, "headless.log")),
    }
    p1_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1001) or 1
    p2_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1002) or 2
    s1 = logs["peer1"]["by_pid"].get(p1_pid, [])
    s2 = logs["peer2"]["by_pid"].get(p2_pid, [])
    max_mt = min(s1[-1][0], s2[-1][0]) if (s1 and s2) else None
    init_sync = a51.compute_steady_window_sync(logs, "peer1", [p1_pid, p2_pid], max_mt=max_mt)
    if not init_sync.get("ok"):
        reasons.append(f"init_sync_error({init_sync.get('reason')})")
    else:
        if init_sync["max_err_3d_m"] > 0.05:
            reasons.append(f"init_err_gt_0.05m({init_sync['max_err_3d_m']})")
        if init_sync["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
            reasons.append(f"init_p1_disp_small({init_sync['per_pid'][str(p1_pid)]['disp_m']})")
        if init_sync["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"init_p2_moved({init_sync['per_pid'][str(p2_pid)]['disp_m']})")

    return {
        "phase": "part1-endurance-30m",
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {
            "host": {k: v for k, v in n_h.items() if k not in ("report", "metrics_rows")},
            "peer1": {k: v for k, v in n_p1.items() if k not in ("report", "metrics_rows")},
            "peer2": {k: v for k, v in n_p2.items() if k not in ("report", "metrics_rows")},
        },
        "checks": {
            "live_udp_endpoint": ep_info,
            "host_bind": h_bind,
            "peer_dials": {"peer1": p1_dial, "peer2": p2_dial},
            "connectivity_and_clock": conn_clock,
            "host_memory_trend_primary": mem_dual,
            "host_memory_trend_mp7_ref": mem_mp7,
            "node_resource_curves": {
                "host": summarize_node_metrics(n_h["metrics_rows"]),
                "peer1": summarize_node_metrics(n_p1["metrics_rows"]),
                "peer2": summarize_node_metrics(n_p2["metrics_rows"]),
            },
            "initial_steady_sync": init_sync,
        },
    }


def run_part2_rebuild(run_dir, idx, lan_ip, port):
    """Run one same-port LAN rebuild match (~2 minutes) and verify sync + cleanup."""
    phase_name = f"part2-rebuild-{idx}"
    sid = 530200 + idx
    uid1 = 2000 + idx * 100 + 1
    uid2 = 2000 + idx * 100 + 2
    p1_name = "peer1b"
    p2_name = "peer2b"
    pdir = os.path.join(run_dir, phase_name)
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, p1_name)
    rt_p2 = os.path.join(pdir, p2_name)

    print(f"  [{phase_name}] Launching Host on {lan_ip}:{port} sid={sid}...", flush=True)
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "125", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "phase": phase_name, "pass": False, "abort": True,
            "failure_reasons": [f"host_not_ready({why},state={st})"],
            "live_udp_endpoint": ep_info, "cleanup": cleanup_data,
        }

    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", str(uid1), "--nick", "Peer1B",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "phase": phase_name, "pass": False, "abort": True,
            "failure_reasons": [f"{p1_name}_join_timeout(replies={j_cnt})"],
            "live_udp_endpoint": ep_info, "cleanup": cleanup_data,
        }

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", str(uid2), "--nick", "Peer2B",
        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = inspect_node_custom(rt_h, "host", "graceful", max_clog_mib=5.0)
    n_p1 = inspect_node_custom(rt_p1, "peer", "graceful", max_clog_mib=5.0)
    n_p2 = inspect_node_custom(rt_p2, "peer", "graceful", max_clog_mib=5.0)

    abort = False
    reasons = []
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    h_bind_ok, h_bind = a52a.verify_host_lan_bind(os.path.join(rt_h, "headless.log"), lan_ip, port)
    p1_dial_ok, p1_dial = a52a.verify_peer_lan_dial(os.path.join(rt_p1, "headless.log"), lan_ip, port)
    p2_dial_ok, p2_dial = a52a.verify_peer_lan_dial(os.path.join(rt_p2, "headless.log"), lan_ip, port)
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")
    if not h_bind_ok:
        reasons.append(f"host_bind_ip_mismatch({h_bind})")
    if not (p1_dial_ok and p2_dial_ok):
        reasons.append(f"peer_dial_ip_mismatch(p1={p1_dial},p2={p2_dial})")

    logs = {
        "host": a51.parse_tank_log(os.path.join(rt_h, "headless.log")),
        p1_name: a51.parse_tank_log(os.path.join(rt_p1, "headless.log")),
        p2_name: a51.parse_tank_log(os.path.join(rt_p2, "headless.log")),
    }
    p1_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], uid1) or 1
    p2_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], uid2) or 2
    max_active = max((r.get("active_connected_clients", 0) for r in n_h["metrics_rows"]), default=0)
    s1 = logs[p1_name]["by_pid"].get(p1_pid, [])
    s2 = logs[p2_name]["by_pid"].get(p2_pid, [])
    max_mt = min(s1[-1][0], s2[-1][0]) if (s1 and s2) else None
    sync = a51.compute_steady_window_sync(logs, p1_name, [p1_pid, p2_pid], max_mt=max_mt)
    if max_active != 2:
        reasons.append(f"max_active={max_active}")
    if not sync.get("ok"):
        reasons.append(f"sync_error({sync.get('reason')})")
    else:
        if sync["max_err_3d_m"] > 0.05:
            reasons.append(f"err_gt_0.05m({sync['max_err_3d_m']})")
        if sync["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
            reasons.append(f"p1_disp_small({sync['per_pid'][str(p1_pid)]['disp_m']})")
        if sync["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"p2_moved({sync['per_pid'][str(p2_pid)]['disp_m']})")

    return {
        "phase": phase_name,
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {
            "host": {k: v for k, v in n_h.items() if k not in ("report", "metrics_rows")},
            p1_name: {k: v for k, v in n_p1.items() if k not in ("report", "metrics_rows")},
            p2_name: {k: v for k, v in n_p2.items() if k not in ("report", "metrics_rows")},
        },
        "checks": {
            "live_udp_endpoint": ep_info,
            "host_bind": h_bind,
            "peer_dials": {p1_name: p1_dial, p2_name: p2_dial},
            "max_active_connected_clients": max_active,
            "steady_sync": sync,
            "node_resource_curves": {
                "host": summarize_node_metrics(n_h["metrics_rows"]),
                p1_name: summarize_node_metrics(n_p1["metrics_rows"]),
                p2_name: summarize_node_metrics(n_p2["metrics_rows"]),
            },
        },
    }


def write_markdown_summary(summary, out_path):
    lines = [
        f"# A5.3 持续运行与重复开局验证报告 ({summary['run_id']})",
        "",
        f"- **结论**: `{summary['verdict']}`",
        f"- **验收口径**: {summary['scope_statement']}",
        f"- **测试地址**: `{summary['lan_ip']}:{summary['port']}` (`{summary['lan_interface'].get('InterfaceAlias')}`)",
        f"- **基准指纹**: `aces.exe` SHA-256 `{summary['aces_sha256']}`",
        f"- **环境比对**: `env_check_pass = {summary['env_diff']['env_check_pass']}`, `aces_baseline_ok = {summary['env_diff']['aces_baseline_ok']}`",
        f"- **耗时**: `{summary['started_utc']}` → `{summary['finished_utc']}`",
        "",
        "## 各阶段汇总",
        "",
    ]
    for ph in summary["phases"]:
        lines.append(f"### `{ph['phase']}` — `{'PASS' if ph['pass'] else 'FAIL'}`")
        if ph.get("failure_reasons"):
            lines.append(f"- 失败原因: `{ph['failure_reasons']}`")
        chk = ph.get("checks", {})
        if ph["phase"] == "part1-endurance-30m":
            cc = chk.get("connectivity_and_clock", {})
            mt = chk.get("host_memory_trend_primary", {})
            sy = chk.get("initial_steady_sync", {})
            lines.extend([
                f"- 双端持续在线: `{cc.get('dual_online_sec')}s` | 非预期断连: `{cc.get('unexpected_disconnect_count')}` | 任务时钟跨度: `{cc.get('mission_time_span_sec')}s` (卡死={cc.get('mission_time_stall_count')})",
                f"- Host 内存趋势 (`10–30m`): `W1={mt.get('w1_10_20m_mean_mb')} MB`, `W2={mt.get('w2_20_30m_mean_mb')} MB`, 均值差 `{mt.get('w2_minus_w1_mb')} <= {mt.get('diff_limit_mb')} MB` (`{mt.get('crit_a_mean_shift_pass')}`), 斜率 `{mt.get('steady_slope_mb_per_min')} MB/min` (`{mt.get('crit_b_slope_pass')}`), 连续3窗>25MB=`{mt.get('consec_3_bins_gt_25mb')}` (`{mt.get('crit_c_bins_pass')}`)",
                f"- 开局稳态同步误差: `{sy.get('max_err_3d_m')}m`",
                f"- 停服清理: `cleanup_pass={ph.get('cleanup', {}).get('cleanup_pass')}`",
            ])
        else:
            sy = chk.get("steady_sync", {})
            lines.extend([
                f"- 稳态同步最大误差: `{sy.get('max_err_3d_m')}m` | `max_active={chk.get('max_active_connected_clients')}`",
                f"- 停服清理: `cleanup_pass={ph.get('cleanup', {}).get('cleanup_pass')}`",
            ])
        lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lan-ip", default="10.149.172.5")
    ap.add_argument("--port", type=int, default=20010)
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "a53-runs"))
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "a53-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting A5.3 Endurance & 3x Rebuild run: {run_id} (lan_ip={args.lan_ip}, port={args.port}) ===", flush=True)

    ip_ok, ip_info = a52a.validate_lan_ip(args.lan_ip)
    rc_pre, cl_pre, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
    env_before = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_before.json"), "w", encoding="utf-8") as f:
        json.dump(env_before, f, indent=2)

    aces_path = os.path.join(a51.WTX_ROOT, "win64", "aces.exe")
    aces_sha = env_before["core_files"][aces_path]["sha256"] if env_before["core_files"].get(aces_path) else None
    if not ip_ok or rc_pre != 0 or not cl_pre.get("cleanup_pass") or aces_sha != a51.EXPECTED_ACES_SHA256 or not os.path.isfile(MISSION_ENDURANCE):
        summary = {
            "run_id": run_id,
            "verdict": "ABORTED",
            "lan_ip": args.lan_ip,
            "lan_interface": ip_info,
            "aces_sha256": aces_sha,
            "reason": f"precheck_failed(ip_ok={ip_ok},cleanup={cl_pre.get('cleanup_pass')},sha={aces_sha},mission={os.path.isfile(MISSION_ENDURANCE)})",
        }
        with open(os.path.join(run_dir, "run_summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"ABORTED precheck in {run_id}: {summary['reason']}", flush=True)
        return 1

    started_utc = a51.utc_now_iso()
    phases = []
    aborted = False

    ph1 = run_part1_endurance(run_dir, args.lan_ip, args.port, 530101)
    phases.append(ph1)
    print(f"  part1-endurance-30m: pass={ph1['pass']} reasons={ph1.get('failure_reasons')}", flush=True)
    if ph1.get("abort") or not ph1["pass"]:
        aborted = True

    if not aborted:
        for idx in (1, 2, 3):
            ph_r = run_part2_rebuild(run_dir, idx, args.lan_ip, args.port)
            phases.append(ph_r)
            print(f"  {ph_r['phase']}: pass={ph_r['pass']} reasons={ph_r.get('failure_reasons')}", flush=True)
            if ph_r.get("abort") or not ph_r["pass"]:
                aborted = True
                break

    env_after = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_after.json"), "w", encoding="utf-8") as f:
        json.dump(env_after, f, indent=2)
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    with open(os.path.join(run_dir, "env_diff.json"), "w", encoding="utf-8") as f:
        json.dump(env_diff, f, indent=2)

    all_ok = len(phases) == 4 and all(p["pass"] for p in phases) and env_diff["env_check_pass"] and not aborted
    verdict = "PASS" if all_ok else ("ABORTED" if aborted else "FAIL")
    scope_statement = (
        "本机 LAN 路径长稳通过；待 A5.2b 具备第二台电脑后补跨机复核"
        if verdict == "PASS"
        else "A5.3 本机 LAN 路径长稳/重建验证未通过；已停止后续流程并完整保留现场"
    )
    summary = {
        "run_id": run_id,
        "verdict": verdict,
        "scope_statement": scope_statement,
        "started_utc": started_utc,
        "finished_utc": a51.utc_now_iso(),
        "lan_ip": args.lan_ip,
        "lan_interface": ip_info,
        "port": args.port,
        "aces_sha256": aces_sha,
        "env_diff": env_diff,
        "phases": phases,
    }
    sum_path = os.path.join(run_dir, "run_summary.json")
    md_path = os.path.join(run_dir, "run_summary.md")
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    write_markdown_summary(summary, md_path)
    print(f"A5.3 summary: {sum_path} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
