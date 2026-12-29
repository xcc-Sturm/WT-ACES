#!/usr/bin/env python3
"""A5.2a single-host real LAN-path verification runner for wt-aces-server."""

import argparse
from datetime import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")


def load_a51_module():
    spec = importlib.util.spec_from_file_location("a51_reg", A51_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_a51_module()


def validate_lan_ip(ip_str):
    if ip_str.startswith("127.") or ip_str.startswith("169.254.") or ip_str == "0.0.0.0":
        return False, {"reason": f"disallowed_non_lan_ip({ip_str})"}
    ps_cmd = (
        f"Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.IPAddress -eq '{ip_str}' -and $_.AddressState -eq 'Preferred' }} | "
        f"Select-Object InterfaceAlias,IPAddress,PrefixLength,AddressState | ConvertTo-Json -Depth 3"
    )
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    txt = proc.stdout.strip()
    if proc.returncode != 0 or not txt:
        return False, {"reason": f"ip_not_found_on_local_interfaces({ip_str})", "stderr": proc.stderr.strip()}
    info = json.loads(txt)
    if isinstance(info, list):
        info = info[0]
    return True, info


def capture_live_udp_endpoint(port, out_path, lan_ip):
    ps_cmd = (
        f"$eps = @(Get-NetUDPEndpoint -LocalPort {port} -ErrorAction SilentlyContinue | "
        f"Select-Object LocalAddress,LocalPort,OwningProcess,@{{N='CreationUtc';E={{$_.CreationTime.ToUniversalTime().ToString('o')}}}}); "
        f"$eps | ConvertTo-Json -Depth 3"
    )
    proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    raw = proc.stdout.strip()
    endpoints = []
    if raw:
        parsed = json.loads(raw)
        endpoints = parsed if isinstance(parsed, list) else [parsed]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"port": port, "expected_lan_ip": lan_ip, "endpoints": endpoints}, f, indent=2)
    non_loopback = [ep for ep in endpoints if not str(ep.get("LocalAddress", "")).startswith("127.")]
    exact_match = [ep for ep in endpoints if str(ep.get("LocalAddress", "")) == lan_ip]
    ok = len(endpoints) > 0 and len(non_loopback) > 0
    return ok, {"endpoints": endpoints, "non_loopback_count": len(non_loopback), "exact_lan_ip_match": len(exact_match) > 0}


def verify_host_lan_bind(log_path, expected_ip, port):
    if not os.path.exists(log_path):
        return False, None
    pat = re.compile(r"Patched HostParams for UDP listen host:.*?\bip=([^\s]+)\s+port=(\d+)")
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = pat.search(line)
            if m:
                ip, p = m.group(1), int(m.group(2))
                return (ip == expected_ip and p == port), f"{ip}:{p}"
    return False, None


def verify_peer_lan_dial(log_path, expected_ip, port):
    if not os.path.exists(log_path):
        return False, None
    pat = re.compile(r"Peer connectToHost\(([^:]+):(\d+),")
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = pat.search(line)
            if m:
                ip, p = m.group(1), int(m.group(2))
                return (ip == expected_ip and p == port), f"{ip}:{p}"
    return False, None


def run_phase1_lan_main(run_dir, lan_ip, port, sid):
    pdir = os.path.join(run_dir, "phase1-lan-main")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")

    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "185", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase1-lan-main", "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"],
                "live_udp_endpoint": ep_info, "cleanup": cleanup_data}

    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase1-lan-main", "pass": False, "abort": True,
                "failure_reasons": [f"peer1_join_timeout(replies={j_cnt})"],
                "live_udp_endpoint": ep_info, "cleanup": cleanup_data}

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "68", "--exit-mode", "kill", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "24", "--drive-duration-sec", "6",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "graceful")
    n_p1 = a51.inspect_node(rt_p1, "peer", "graceful")
    n_p2 = a51.inspect_node(rt_p2, "peer", "kill")

    abort = False
    reasons = []
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    h_bind_ok, h_bind = verify_host_lan_bind(os.path.join(rt_h, "headless.log"), lan_ip, port)
    p1_dial_ok, p1_dial = verify_peer_lan_dial(os.path.join(rt_p1, "headless.log"), lan_ip, port)
    p2_dial_ok, p2_dial = verify_peer_lan_dial(os.path.join(rt_p2, "headless.log"), lan_ip, port)
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")
    if not h_bind_ok:
        reasons.append(f"host_bind_ip_mismatch({h_bind})")
    if not (p1_dial_ok and p2_dial_ok):
        reasons.append(f"peer_dial_ip_mismatch(p1={p1_dial},p2={p2_dial})")

    logs = {
        "host": a51.parse_tank_log(os.path.join(rt_h, "headless.log")),
        "peer1": a51.parse_tank_log(os.path.join(rt_p1, "headless.log")),
        "peer2": a51.parse_tank_log(os.path.join(rt_p2, "headless.log")),
    }

    mrows = n_h["metrics_rows"]
    max_active = max((r.get("active_connected_clients", 0) for r in mrows), default=0)
    max_res = max((r.get("residual_world_units", 0) for r in mrows), default=0)
    if max_active != 2 or max_res != 2:
        reasons.append(f"expected_2_clients_and_2_units(active={max_active},res={max_res})")

    p1_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1001) or 1
    p2_pid = a51.resolve_pid_by_uid(n_h["tracked_units"], 1002) or 2
    devs = n_h["disconnect_events"]
    d1 = [d for d in devs if d.get("pid") == p1_pid and d.get("reason_code") == 1]
    d2 = [d for d in devs if d.get("pid") == p2_pid and d.get("reason_code") == 0]
    if not d1:
        reasons.append(f"missing_peer1_DC_CONNECTION_CLOSED(pid={p1_pid})")
    if not d2:
        reasons.append(f"missing_peer2_DC_CONNECTION_LOST(pid={p2_pid})")

    mt_final = n_h["milestones"].get("mission_time_last", 0.0)
    mt_at_zero = max((d.get("mission_time", 0.0) for d in devs), default=None) if len(devs) >= 2 else None
    zero_delta = round(mt_final - mt_at_zero, 3) if mt_at_zero is not None else 0.0
    post_zero_rows = [r for r in mrows if mt_at_zero is not None and r["mission_time"] > mt_at_zero + 1.0]
    post_zero_active_ok = len(post_zero_rows) >= 4 and all(r["active_connected_clients"] == 0 for r in post_zero_rows)
    post_zero_mono = all(post_zero_rows[i]["mission_time"] > post_zero_rows[i - 1]["mission_time"] for i in range(1, len(post_zero_rows)))
    if zero_delta < 30.0 or not post_zero_active_ok or not post_zero_mono:
        reasons.append(f"zero_player_progression_failed(delta={zero_delta},active0={post_zero_active_ok},mono={post_zero_mono})")

    p2_ds = logs["peer2"]["drive_start_mt"]
    w1_max_mt = (p2_ds - 1.0) if p2_ds is not None else None
    w1 = a51.compute_steady_window_sync(logs, "peer1", [p1_pid, p2_pid], max_mt=w1_max_mt)
    if not w1.get("ok"):
        reasons.append(f"w1_sync_error({w1.get('reason')})")
    else:
        if w1["max_err_3d_m"] > 0.05:
            reasons.append(f"w1_err_gt_0.05m({w1['max_err_3d_m']})")
        if w1["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
            reasons.append(f"w1_p1_disp_too_small({w1['per_pid'][str(p1_pid)]['disp_m']})")
        if w1["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"w1_cross_control_p2_moved({w1['per_pid'][str(p2_pid)]['disp_m']})")

    w2 = a51.compute_steady_window_sync({"host": logs["host"], "peer2": logs["peer2"]}, "peer2", [p2_pid])
    if not w2.get("ok"):
        reasons.append(f"w2_sync_error({w2.get('reason')})")
    else:
        if w2["max_err_3d_m"] > 0.05:
            reasons.append(f"w2_err_gt_0.05m({w2['max_err_3d_m']})")
        if w2["per_pid"][str(p2_pid)]["disp_m"] <= 10.0:
            reasons.append(f"w2_p2_disp_too_small({w2['per_pid'][str(p2_pid)]['disp_m']})")

    return {
        "phase": "phase1-lan-main",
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
            "uid_to_pid": {"1001": p1_pid, "1002": p2_pid},
            "max_active_connected_clients": max_active,
            "max_residual_world_units": max_res,
            "disconnect_events": devs,
            "zero_player_progression": {
                "mt_at_zero": mt_at_zero,
                "mt_final": mt_final,
                "delta_s": zero_delta,
                "post_zero_rows": len(post_zero_rows),
                "post_zero_active_all_0": post_zero_active_ok,
                "post_zero_monotonic": post_zero_mono,
            },
            "window1_sync": w1,
            "window2_sync": w2,
        },
    }


def run_phase2_or_3(run_dir, phase_name, lan_ip, port, sid, windowed=False):
    pdir = os.path.join(run_dir, phase_name)
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    p1_name = "peer1w" if windowed else "peer1b"
    p2_name = "peer2w" if windowed else "peer2b"
    uid1, uid2 = (3001, 3002) if windowed else (2001, 2002)
    nick1, nick2 = ("Peer1W", "Peer2W") if windowed else ("Peer1B", "Peer2B")
    rt_p1 = os.path.join(pdir, p1_name)
    rt_p2 = os.path.join(pdir, p2_name)

    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "125", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    ep_ok, ep_info = capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": phase_name, "pass": False, "abort": True,
                "failure_reasons": [f"host_not_ready({why},state={st})"],
                "live_udp_endpoint": ep_info, "cleanup": cleanup_data}

    extra_win = ["--windowed", "--resolution", "800 x 600"] if windowed else []
    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", *extra_win, "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", str(uid1), "--nick", nick1,
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": phase_name, "pass": False, "abort": True,
                "failure_reasons": [f"{p1_name}_join_timeout(replies={j_cnt})"],
                "live_udp_endpoint": ep_info, "cleanup": cleanup_data}

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", *extra_win, "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", str(uid2), "--nick", nick2,
        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = a51.inspect_node(rt_h, "host", "graceful")
    n_p1 = a51.inspect_node(rt_p1, "peer", "graceful")
    n_p2 = a51.inspect_node(rt_p2, "peer", "graceful")

    abort = False
    reasons = []
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    dx11_render_resumed = {}
    if windowed:
        for pn, nd, rtp in ((p1_name, n_p1, rt_p1), (p2_name, n_p2, rt_p2)):
            max_w = nd["launcher_finished"].get("max_os_windows") or 0
            d3d11 = bool(nd["loaded_graphics_dlls"].get("d3d11.dll", False))
            if max_w < 1 or not d3d11:
                reasons.append(f"{pn}_not_real_dx11_window(win={max_w},d3d11={d3d11})")
            log_fp = os.path.join(rtp, "headless.log")
            resumed = False
            if os.path.exists(log_fp):
                with open(log_fp, "r", encoding="utf-8", errors="replace") as lf:
                    resumed = "resuming native DX11 WorldRenderer::render!" in lf.read()
            # Record render-resume status without failing on DXGI_STATUS_OCCLUDED when overlapped windows exist
            dx11_render_resumed[pn] = resumed

    h_bind_ok, h_bind = verify_host_lan_bind(os.path.join(rt_h, "headless.log"), lan_ip, port)
    p1_dial_ok, p1_dial = verify_peer_lan_dial(os.path.join(rt_p1, "headless.log"), lan_ip, port)
    p2_dial_ok, p2_dial = verify_peer_lan_dial(os.path.join(rt_p2, "headless.log"), lan_ip, port)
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
            **({"dx11_render_resumed": dx11_render_resumed} if windowed else {}),
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lan-ip", default="10.149.172.5")
    ap.add_argument("--port", type=int, default=20010)
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "a52a-runs"))
    ap.add_argument("--skip-windowed", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "a52a-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting A5.2a LAN-path run: {run_id} (lan_ip={args.lan_ip}, port={args.port}) ===", flush=True)

    ip_ok, ip_info = validate_lan_ip(args.lan_ip)
    rc_pre, cl_pre, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
    env_before = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_before.json"), "w", encoding="utf-8") as f:
        json.dump(env_before, f, indent=2)

    aces_path = os.path.join(a51.WTX_ROOT, "win64", "aces.exe")
    aces_sha = env_before["core_files"][aces_path]["sha256"] if env_before["core_files"].get(aces_path) else None
    if not ip_ok or rc_pre != 0 or not cl_pre.get("cleanup_pass") or aces_sha != a51.EXPECTED_ACES_SHA256:
        summary = {
            "run_id": run_id,
            "verdict": "ABORTED",
            "lan_ip": args.lan_ip,
            "lan_interface": ip_info,
            "aces_sha256": aces_sha,
            "reason": f"precheck_failed(ip_ok={ip_ok},cleanup={cl_pre.get('cleanup_pass')},sha={aces_sha})",
        }
        with open(os.path.join(run_dir, "run_summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"ABORTED precheck in {run_id}: {summary['reason']}", flush=True)
        return 1

    started_utc = a51.utc_now_iso()
    phases = []
    aborted = False

    ph1 = run_phase1_lan_main(run_dir, args.lan_ip, args.port, 520101)
    phases.append(ph1)
    print(f"  phase1-lan-main: pass={ph1['pass']} reasons={ph1.get('failure_reasons')}", flush=True)
    if ph1.get("abort") or not ph1["pass"]:
        aborted = True

    if not aborted:
        ph2 = run_phase2_or_3(run_dir, "phase2-lan-rebuild", args.lan_ip, args.port, 520201, windowed=False)
        phases.append(ph2)
        print(f"  phase2-lan-rebuild: pass={ph2['pass']} reasons={ph2.get('failure_reasons')}", flush=True)
        if ph2.get("abort") or not ph2["pass"]:
            aborted = True

    if not aborted and not args.skip_windowed:
        ph3 = run_phase2_or_3(run_dir, "phase3-lan-windowed", args.lan_ip, args.port, 520301, windowed=True)
        phases.append(ph3)
        print(f"  phase3-lan-windowed: pass={ph3['pass']} reasons={ph3.get('failure_reasons')}", flush=True)
        if ph3.get("abort") or not ph3["pass"]:
            aborted = True

    env_after = a51.capture_env_snapshot()
    with open(os.path.join(run_dir, "env_after.json"), "w", encoding="utf-8") as f:
        json.dump(env_after, f, indent=2)
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    with open(os.path.join(run_dir, "env_diff.json"), "w", encoding="utf-8") as f:
        json.dump(env_diff, f, indent=2)

    expected_phases = 2 if args.skip_windowed else 3
    all_ok = len(phases) == expected_phases and all(p["pass"] for p in phases) and env_diff["env_check_pass"] and not aborted
    verdict = "PASS" if all_ok else ("ABORTED" if aborted else "FAIL")
    scope_statement = (
        "单机多进程及本机 LAN 路径验证通过；跨物理机局域网联机待执行"
        if verdict == "PASS"
        else "本机 LAN 路径验证未通过；已保留现场待排查"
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
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"A5.2a summary: {sum_path} verdict={verdict} env_pass={env_diff['env_check_pass']}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
