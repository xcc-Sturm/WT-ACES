#!/usr/bin/env python3
"""B1 A/B benchmark: compare headless tick pacing (0 Hz vs 60 Hz vs 30 Hz)."""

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


a51 = load_module("a51_reg_for_b1", A51_PATH)
a52a = load_module("a52a_lan_for_b1", A52A_PATH)


def stats(vals):
    if not vals:
        return {"count": 0, "min": None, "mean": None, "p95": None, "max": None}
    sv = sorted(vals)
    idx95 = min(len(sv) - 1, max(0, int(0.95 * (len(sv) - 1))))
    return {
        "count": len(sv),
        "min": round(sv[0], 2),
        "mean": round(sum(sv) / len(sv), 2),
        "p95": round(sv[idx95], 2),
        "max": round(sv[-1], 2),
    }


def summarize_steady_metrics(metrics_rows):
    mp7 = [r for r in metrics_rows if r.get("mp_state") == 7 and r.get("act_scene_ticks", 0) > 0]
    hz_vals = []
    cpu_core_vals = []
    cpu_pct_vals = []
    priv_vals = []
    for i in range(1, len(mp7)):
        r0, r1 = mp7[i - 1], mp7[i]
        dt_ms = r1.get("uptime_ms", 0) - r0.get("uptime_ms", 0)
        if dt_ms >= 2000:
            # Prefer DLL-reported act_scene_hz if positive, else compute delta
            hz = r1.get("act_scene_hz")
            if hz is None or hz <= 0.0:
                hz = (r1.get("act_scene_ticks", 0) - r0.get("act_scene_ticks", 0)) / (dt_ms / 1000.0)
            hz_vals.append(float(hz))
            cpu_core_vals.append(float(r1.get("cpu_core_pct", 0.0)))
            cpu_pct_vals.append(float(r1.get("cpu_pct", 0.0)))
            priv_vals.append(float(r1.get("private_bytes_mb", 0.0)))
    return {
        "mp7_rows": len(mp7),
        "act_scene_hz": stats(hz_vals),
        "cpu_core_pct": stats(cpu_core_vals),
        "cpu_pct": stats(cpu_pct_vals),
        "private_bytes_mb": stats(priv_vals),
    }


def run_case(run_dir, tick_hz, lan_ip, port, sid):
    name = f"hz-{tick_hz}"
    pdir = os.path.join(run_dir, name)
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")

    print(f"  [{name}] Launching Host (tick_hz={tick_hz}) on {lan_ip}:{port} sid={sid}...", flush=True)
    t0 = time.monotonic()
    p_h, o_h, e_h = a51.start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", a51.MISSION_TANKS,
        "--bind-ip", lan_ip, "--port", str(port), "--session-id", str(sid),
        "--timeout-sec", "125", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--tick-hz", str(tick_hz),
    ], rt_h)

    ready, st, why = a51.wait_host_ready(p_h, rt_h, 45.0)
    boot_sec = round(time.monotonic() - t0, 2)
    ep_ok, ep_info = a52a.capture_live_udp_endpoint(port, os.path.join(pdir, "live-udp-endpoint.json"), lan_ip)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        _, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "case": name, "tick_hz": tick_hz, "pass": False, "abort": True,
            "boot_to_mp7_sec": boot_sec,
            "failure_reasons": [f"host_not_ready({why},state={st})"],
            "cleanup": cleanup_data,
        }

    print(f"  [{name}] Host ready in {boot_sec:.2f}s (mp_state={st}); launching Peer1 & Peer2...", flush=True)
    p_1, o_1, e_1 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--tick-hz", str(tick_hz),
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = a51.wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        _, cleanup_data, _, _ = a51.run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {
            "case": name, "tick_hz": tick_hz, "pass": False, "abort": True,
            "boot_to_mp7_sec": boot_sec,
            "failure_reasons": [f"peer1_join_timeout(replies={j_cnt})"],
            "cleanup": cleanup_data,
        }

    p_2, o_2, e_2 = a51.start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", lan_ip,
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--tick-hz", str(tick_hz), "--drive-throttle", "0.0",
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
    if not ep_ok:
        reasons.append(f"live_udp_endpoint_invalid({ep_info})")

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
    sync = a51.compute_steady_window_sync(logs, "peer1", [p1_pid, p2_pid], max_mt=max_mt)
    if not sync.get("ok"):
        reasons.append(f"sync_error({sync.get('reason')})")
    else:
        if sync["max_err_3d_m"] > 0.05:
            reasons.append(f"err_gt_0.05m({sync['max_err_3d_m']})")
        if sync["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
            reasons.append(f"p1_disp_small({sync['per_pid'][str(p1_pid)]['disp_m']})")
        if sync["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"p2_moved({sync['per_pid'][str(p2_pid)]['disp_m']})")

    m_h = summarize_steady_metrics(n_h["metrics_rows"])
    m_p1 = summarize_steady_metrics(n_p1["metrics_rows"])
    m_p2 = summarize_steady_metrics(n_p2["metrics_rows"])

    return {
        "case": name,
        "tick_hz": tick_hz,
        "pass": len(reasons) == 0,
        "abort": abort,
        "failure_reasons": reasons,
        "boot_to_mp7_sec": boot_sec,
        "cleanup_pass": cleanup_data.get("cleanup_pass", False),
        "live_udp_endpoint": ep_info,
        "host_clog_mib": [c["mib"] for c in n_h["clog"]["clogs"]],
        "host_strmquota_513": [c["strmQuota_513_count"] for c in n_h["clog"]["clogs"]],
        "host_windows": n_h["window_count_for_pid"],
        "host_gpu_loaded": n_h["monitored_gpu_loaded"],
        "exceptions": {
            "host": n_h["exception_count"],
            "peer1": n_p1["exception_count"],
            "peer2": n_p2["exception_count"],
        },
        "steady_sync": sync,
        "steady_metrics": {
            "host": m_h,
            "peer1": m_p1,
            "peer2": m_p2,
        },
    }


def write_md(summary, out_path):
    lines = [
        f"# B1 无渲染帧率限速 A/B 对比报告 ({summary['run_id']})",
        "",
        f"- **结论**: `{summary['verdict']}`",
        f"- **测试地址**: `{summary['lan_ip']}:{summary['port']}`",
        f"- **基准指纹**: `aces.exe` SHA-256 `{summary['aces_sha256']}`",
        f"- **B1 门禁检查 (`hz-60`)**: `{summary['b1_gates']}`",
        "",
        "| 档位 | Boot(s) | Host Hz (mean/p95/max) | Host 单核CPU% (mean/p95/max) | Peer1 CPU% (mean) | Peer2 CPU% (mean) | Host 内存(MB) | `.clog`(MiB) | 同步误差(m) | 结果 |",
        "| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for c in summary["cases"]:
        mh = c.get("steady_metrics", {}).get("host", {})
        mp1 = c.get("steady_metrics", {}).get("peer1", {})
        mp2 = c.get("steady_metrics", {}).get("peer2", {})
        hz = mh.get("act_scene_hz", {})
        hc = mh.get("cpu_core_pct", {})
        sy = c.get("steady_sync", {})
        cl = c.get("host_clog_mib", [])
        lines.append(
            f"| `{c['case']}` | {c.get('boot_to_mp7_sec')} | "
            f"{hz.get('mean')}/{hz.get('p95')}/{hz.get('max')} | "
            f"{hc.get('mean')}/{hc.get('p95')}/{hc.get('max')} | "
            f"{mp1.get('cpu_core_pct', {}).get('mean')} | {mp2.get('cpu_core_pct', {}).get('mean')} | "
            f"{mh.get('private_bytes_mb', {}).get('mean')} | {cl[0] if cl else '-'} | "
            f"{sy.get('max_err_3d_m')} | `{'PASS' if c['pass'] else 'FAIL'}` |"
        )
    lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lan-ip", default="10.149.172.5")
    ap.add_argument("--port", type=int, default=20010)
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "b1-runs"))
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    run_id = "b1-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(args.out_root, run_id)
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== Starting B1 Tick Pacing Benchmark: {run_id} (lan_ip={args.lan_ip}, port={args.port}) ===", flush=True)

    ip_ok, ip_info = a52a.validate_lan_ip(args.lan_ip)
    rc_pre, cl_pre, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
    aces_path = os.path.join(a51.WTX_ROOT, "win64", "aces.exe")
    aces_sha = a51.sha256_file(aces_path) if os.path.isfile(aces_path) else None
    if not ip_ok or rc_pre != 0 or not cl_pre.get("cleanup_pass") or aces_sha != a51.EXPECTED_ACES_SHA256:
        print(f"ABORTED precheck: ip_ok={ip_ok} ({ip_info}), cleanup={cl_pre.get('cleanup_pass')}, sha={aces_sha}", flush=True)
        return 1

    cases = []
    aborted = False
    for hz, sid in ((0, 610000), (60, 610060), (30, 610030)):
        res = run_case(run_dir, hz, args.lan_ip, args.port, sid)
        cases.append(res)
        mh = res.get("steady_metrics", {}).get("host", {})
        print(
            f"  [{res['case']}] pass={res['pass']} boot={res.get('boot_to_mp7_sec')}s "
            f"host_hz={mh.get('act_scene_hz', {}).get('mean')} "
            f"host_cpu_core={mh.get('cpu_core_pct', {}).get('mean')}% "
            f"sync_err={res.get('steady_sync', {}).get('max_err_3d_m')}m "
            f"reasons={res.get('failure_reasons')}",
            flush=True,
        )
        if res.get("abort"):
            aborted = True
            break

    by_case = {c["case"]: c for c in cases}
    c0 = by_case.get("hz-0")
    c60 = by_case.get("hz-60")
    gates = {"pass": False}
    if c0 and c60 and c0.get("pass") and c60.get("pass"):
        h0_cpu = c0["steady_metrics"]["host"]["cpu_core_pct"]["mean"]
        h60_cpu = c60["steady_metrics"]["host"]["cpu_core_pct"]["mean"]
        h60_hz = c60["steady_metrics"]["host"]["act_scene_hz"]["mean"]
        red_pct = round(((h0_cpu - h60_cpu) / h0_cpu) * 100.0, 2) if (h0_cpu and h0_cpu > 0) else 0.0
        gates = {
            "hz_60_in_55_65": h60_hz is not None and 55.0 <= h60_hz <= 65.0,
            "host_hz_60_mean": h60_hz,
            "host_cpu_0_mean": h0_cpu,
            "host_cpu_60_mean": h60_cpu,
            "cpu_reduction_pct": red_pct,
            "cpu_gate_pass": (h60_cpu is not None and h60_cpu < 60.0) or red_pct >= 75.0,
            "boot_sec_60": c60["boot_to_mp7_sec"],
            "boot_gate_pass": c60["boot_to_mp7_sec"] <= 35.0,
            "sync_err_60": c60["steady_sync"]["max_err_3d_m"],
            "sync_gate_pass": c60["steady_sync"]["max_err_3d_m"] <= 0.05,
        }
        gates["pass"] = all([
            gates["hz_60_in_55_65"],
            gates["cpu_gate_pass"],
            gates["boot_gate_pass"],
            gates["sync_gate_pass"],
        ])

    all_ok = (not aborted) and len(cases) == 3 and all(c["pass"] for c in cases) and gates["pass"]
    verdict = "PASS" if all_ok else ("ABORTED" if aborted else "FAIL")
    summary = {
        "run_id": run_id,
        "verdict": verdict,
        "lan_ip": args.lan_ip,
        "lan_interface": ip_info,
        "port": args.port,
        "aces_sha256": aces_sha,
        "b1_gates": gates,
        "cases": cases,
    }
    sum_json = os.path.join(run_dir, "b1_benchmark_summary.json")
    sum_md = os.path.join(run_dir, "b1_benchmark_summary.md")
    with open(sum_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    write_md(summary, sum_md)
    print(f"B1 benchmark summary: {sum_json} verdict={verdict} gates={gates}", flush=True)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
