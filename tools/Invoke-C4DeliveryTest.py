#!/usr/bin/env python3
"""C4 end-to-end delivery verification: LAN readiness, release bundles, manifest verification, relocated Web UI & live E2E."""
from __future__ import annotations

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
import zipfile


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A51_PATH = os.path.join(REPO_ROOT, "tools", "Invoke-A51Regression.py")
READINESS_PS1 = os.path.join(REPO_ROOT, "tools", "Test-LanReadiness.ps1")
BUNDLE_PS1 = os.path.join(REPO_ROOT, "tools", "Build-ReleaseBundle.ps1")
BUNDLE_PY = os.path.join(REPO_ROOT, "tools", "Build-ReleaseBundle.py")


def load_module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


a51 = load_module("a51_reg_for_c4", A51_PATH)


def http_get_raw(url: str, timeout: float = 10.0) -> tuple[int, str, str]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, ctype, body
    except urllib.error.HTTPError as exc:
        ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, ctype, body


def api_call(base_url: str, method: str, path: str, token: str = "", body: dict | None = None, timeout: float = 65.0):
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


def wait_api_health(base_url: str, token: str, timeout_sec: float = 15.0):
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


def wait_players_spawned(base_url: str, token: str, expected_nicks: list[str], timeout_sec: float = 70.0):
    deadline = time.monotonic() + timeout_sec
    want = set(expected_nicks)
    last = None
    while time.monotonic() < deadline:
        code, data = api_call(base_url, "GET", "/api/players", token=token)
        if code == 200:
            last = data
            ready = {
                p.get("nick")
                for p in data.get("players", [])
                if p.get("active") and p.get("unit") and p.get("dm_total_parts", 0) > 0
            }
            if want.issubset(ready):
                return True, data
        time.sleep(0.5)
    return False, last


def write_stop_flag(rt_dir: str) -> None:
    if os.path.isdir(rt_dir):
        with open(os.path.join(rt_dir, "graceful_stop.flag"), "w", encoding="utf-8") as f:
            f.write("stop\n")


def wait_proc_finish(proc: subprocess.Popen, out_fh, err_fh, timeout_sec: float = 25.0) -> int:
    try:
        rc = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            rc = proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait(timeout=5.0)
    try:
        out_fh.close()
        err_fh.close()
    except Exception:
        pass
    return rc


def slim_node(n: dict) -> dict:
    return {k: v for k, v in n.items() if k not in ("report", "metrics_rows")}


def inspect_host_node(rt_dir: str) -> dict:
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


def compute_host_owner_sync(host_rt: str, peer_rt: str, pid: int) -> dict:
    log_h = a51.parse_tank_log(os.path.join(host_rt, "headless.log"))
    log_p = a51.parse_tank_log(os.path.join(peer_rt, "headless.log"))
    h_s = log_h["by_pid"].get(pid, [])
    p_s = log_p["by_pid"].get(pid, [])
    if not h_s or not p_s:
        return {"ok": False, "samples": 0, "max_err_3d_m": None, "reason": f"missing_samples(h={len(h_s)},p={len(p_s)})"}
    w_end = min(h_s[-1][0], p_s[-1][0])
    w_start = w_end - 2.0
    h_win = [r for r in h_s if w_start <= r[0] <= w_end]
    p_win = [r for r in p_s if w_start <= r[0] <= w_end]
    errs = [a51.dist3d(min(h_win, key=lambda r: abs(r[0] - mt_v))[1], pos_b) for mt_v, pos_b in p_win if h_win]
    if not errs:
        return {"ok": False, "samples": 0, "max_err_3d_m": None, "reason": "no_overlapping_samples"}
    max_err = max(errs)
    return {"ok": max_err <= 0.05, "samples": len(errs), "max_err_3d_m": round(max_err, 4)}


def run_c4_suite(run_dir: str, lan_ip: str, udp_port: int, api_port: int, api_token: str, room_key: str):
    scenarios: list[dict] = []
    aborted = False

    # --- Case 1: c4-1-lan-readiness ---
    print("  [c4-1] Running Test-LanReadiness.ps1...", flush=True)
    r1: list[str] = []
    rd_proc = subprocess.run(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", READINESS_PS1, "-GamePort", str(udp_port), "-ApiPort", str(api_port),
        ],
        capture_output=True, text=True, timeout=40,
    )
    rd_data = None
    try:
        rd_data = json.loads(rd_proc.stdout)
    except Exception as exc:
        r1.append(f"readiness_json_parse_error({exc})")
    if rd_proc.returncode != 0:
        r1.append(f"readiness_rc={rd_proc.returncode}")
    if rd_data:
        for k in ("ready", "aces_baseline_ok", "binaries_ok", "python_ok", "tkinter_ok", "udp_port_free", "api_port_free"):
            if not rd_data.get(k):
                r1.append(f"readiness_{k}_false")
        if not rd_data.get("lan_ips"):
            r1.append("readiness_no_lan_ips")
    scenarios.append({
        "scenario": "c4-1-lan-readiness",
        "pass": len(r1) == 0,
        "abort": False,
        "failure_reasons": r1,
        "details": rd_data,
    })
    print(f"  [c4-1] Result: {'PASS' if not r1 else 'FAIL'} {r1}", flush=True)

    # --- Case 2: c4-2-bundle-and-relocated-verify ---
    print("  [c4-2] Building release bundles and verifying relocated extracts...", flush=True)
    r2: list[str] = []
    d2: dict = {}
    dist_dir = os.path.join(run_dir, "dist")
    reloc_full = os.path.join(run_dir, "relocated-full")
    reloc_client = os.path.join(run_dir, "relocated-client")

    b_proc = subprocess.run(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", BUNDLE_PS1, "-OutDir", dist_dir,
        ],
        capture_output=True, text=True, timeout=60,
    )
    b_info = None
    if b_proc.returncode != 0:
        r2.append(f"bundle_build_rc={b_proc.returncode}")
    else:
        try:
            b_info = json.loads(b_proc.stdout)
            d2["bundle"] = b_info
        except Exception as exc:
            r2.append(f"bundle_json_parse_error({exc})")

    if b_info:
        with zipfile.ZipFile(b_info["full"]["zip_path"], "r") as zf:
            zf.extractall(reloc_full)
        with zipfile.ZipFile(b_info["client"]["zip_path"], "r") as zf:
            zf.extractall(reloc_client)

        for label, path in (("full", reloc_full), ("client", reloc_client)):
            vp = subprocess.run(
                [sys.executable, BUNDLE_PY, "--verify-dir", path],
                capture_output=True, text=True, timeout=30,
            )
            vdata = json.loads(vp.stdout) if vp.stdout.strip() else {}
            d2[f"verify_{label}"] = vdata
            if vp.returncode != 0 or not vdata.get("ok"):
                r2.append(f"verify_{label}_failed")

        # Relocated client GUI smoke test
        gui_ps1 = os.path.join(reloc_client, "tools", "Start-ClientLauncher.ps1")
        gp = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", gui_ps1, "--gui-smoke-test"],
            capture_output=True, text=True, timeout=25,
        )
        d2["relocated_gui_smoke_rc"] = gp.returncode
        d2["relocated_gui_smoke_stdout"] = gp.stdout.strip()
        if gp.returncode != 0 or '"gui_smoke_test": true' not in gp.stdout.lower():
            r2.append(f"relocated_gui_smoke_failed(rc={gp.returncode})")

        # Relocated client dry-run must reference relocated launcher binary
        join_ps1 = os.path.join(reloc_client, "tools", "Join-Server.ps1")
        dp = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", join_ps1,
                "--connect-ip", lan_ip,
                "--port", str(udp_port),
                "--session-id", "999001",
                "--nick", "DryRun",
                "--dry-run",
            ],
            capture_output=True, text=True, timeout=40,
        )
        if dp.returncode != 0:
            r2.append(f"relocated_dry_run_failed(rc={dp.returncode},err={dp.stderr.strip()[:200]})")
        else:
            dry = json.loads(dp.stdout)
            cmd0 = os.path.normcase(os.path.abspath(dry["cmd"][0]))
            exp0 = os.path.normcase(os.path.abspath(os.path.join(reloc_client, "build", "wt_aces_launcher.exe")))
            d2["relocated_dry_run_launcher"] = dry["cmd"][0]
            if cmd0 != exp0:
                r2.append(f"relocated_launcher_mismatch(got={cmd0},exp={exp0})")

    scenarios.append({
        "scenario": "c4-2-bundle-and-relocated-verify",
        "pass": len(r2) == 0,
        "abort": len(r2) > 0,
        "failure_reasons": r2,
        "details": d2,
    })
    print(f"  [c4-2] Result: {'PASS' if not r2 else 'FAIL'} {r2}", flush=True)
    if r2:
        return scenarios, True

    # --- Case 3: c4-3-relocated-live-e2e-and-webui ---
    print("  [c4-3] Starting relocated control plane & verifying Web UI + live E2E...", flush=True)
    r3: list[str] = []
    d3: dict = {}
    base_url = f"http://127.0.0.1:{api_port}"
    reloc_runs = os.path.join(run_dir, "relocated-runs")
    os.makedirs(reloc_runs, exist_ok=True)
    d_out = open(os.path.join(run_dir, "reloc-daemon.stdout.txt"), "wb")
    d_err = open(os.path.join(run_dir, "reloc-daemon.stderr.txt"), "wb")

    start_cp_ps1 = os.path.join(reloc_full, "tools", "Start-ControlPlane.ps1")
    daemon_cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", start_cp_ps1,
        "--api-host", "127.0.0.1",
        "--api-port", str(api_port),
        "--api-token", api_token,
        "--bind-ip", lan_ip,
        "--port", str(udp_port),
        "--room-key", room_key,
        "--runs-root", reloc_runs,
        "--disconnect-cleanup-sec", "5",
        "--metrics-interval-sec", "2",
    ]
    daemon_proc = subprocess.Popen(daemon_cmd, stdout=d_out, stderr=d_err)
    try:
        ok_h, _ = wait_api_health(base_url, api_token, 15.0)
        if not ok_h:
            r3.append("relocated_daemon_health_timeout")
            scenarios.append({"scenario": "c4-3-relocated-live-e2e-and-webui", "pass": False, "abort": True, "failure_reasons": r3, "details": d3})
            return scenarios, True

        # Web UI HTML checks (unauthenticated public UI, zero secrets embedded)
        for route in ("/", "/ui"):
            code, ctype, html = http_get_raw(base_url + route)
            d3[f"webui_{route}"] = {"status": code, "content_type": ctype, "bytes": len(html.encode("utf-8"))}
            if code != 200 or "text/html" not in ctype.lower():
                r3.append(f"webui_{route}_bad_response(code={code},ctype={ctype})")
            for needle in ("WT ACES Server", "/api/join-info", "/api/match/start"):
                if needle not in html:
                    r3.append(f"webui_{route}_missing_{needle}")
            for secret in (api_token, room_key):
                if secret in html:
                    r3.append(f"webui_{route}_leaked_secret")

        # Auth isolation checks
        code_unauth, _ = api_call(base_url, "GET", "/api/status", token="")
        if code_unauth != 401:
            r3.append(f"status_unauth_expected_401_got_{code_unauth}")
        code_ji, ji_data = api_call(base_url, "GET", "/api/join-info", token="")
        if code_ji != 200 or "room_key" in ji_data or room_key in json.dumps(ji_data):
            r3.append(f"join_info_bad(code={code_ji})")

        # Start generated match via relocated control plane
        code_st, st_res = api_call(
            base_url, "POST", "/api/match/start", token=api_token,
            body={
                "mission_spec": {
                    "map_id": "poland",
                    "preset": "ww2_mid",
                    "slots_per_team": 1,
                    "time_limit_min": 15,
                },
                "wait_ready": True,
                "wait_ready_timeout_sec": 55.0,
            },
            timeout=70.0,
        )
        if code_st != 200 or st_res.get("state") != "RUNNING" or not st_res.get("active_match"):
            r3.append(f"match_start_failed(code={code_st})")
            scenarios.append({"scenario": "c4-3-relocated-live-e2e-and-webui", "pass": False, "abort": True, "failure_reasons": r3, "details": d3})
            return scenarios, True

        host_rt = st_res["active_match"]["runtime_dir"]
        d3["session_id"] = st_res["active_match"]["session_id"]
        d3["host_runtime_dir"] = host_rt

        # Relocated CLI check
        ctl_ps1 = os.path.join(reloc_full, "tools", "Invoke-ServerCtl.ps1")
        cp = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", ctl_ps1,
                "--api-url", base_url,
                "--token", api_token,
                "status",
            ],
            capture_output=True, text=True, timeout=20,
        )
        if cp.returncode != 0:
            r3.append(f"relocated_cli_rc={cp.returncode}")
        else:
            cdata = json.loads(cp.stdout)
            d3["relocated_cli_state"] = cdata.get("state")
            if cdata.get("state") != "RUNNING":
                r3.append(f"relocated_cli_state={cdata.get('state')}")

        # Launch 2 headless peers from relocated client bundle
        s3_dir = os.path.join(run_dir, "c4-3")
        os.makedirs(s3_dir, exist_ok=True)
        p1_rt = os.path.join(s3_dir, "peer1")
        p2_rt = os.path.join(s3_dir, "peer2")
        reloc_join_ps1 = os.path.join(reloc_client, "tools", "Join-Server.ps1")

        def _spawn_peer(nick: str, rt: str):
            o = open(rt + ".stdout.txt", "wb")
            e = open(rt + ".stderr.txt", "wb")
            proc = subprocess.Popen(
                [
                    "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", reloc_join_ps1,
                    "--server", base_url,
                    "--nick", nick,
                    "--room-key", room_key,
                    "--headless",
                    "--runtime-dir", rt,
                    "--timeout-sec", "65",
                ],
                stdout=o, stderr=e,
            )
            return proc, o, e

        p1_proc, p1_out, p1_err = _spawn_peer("RelocP1", p1_rt)
        p2_proc, p2_out, p2_err = _spawn_peer("RelocP2", p2_rt)

        ok_sp, pl_snap = wait_players_spawned(base_url, api_token, ["RelocP1", "RelocP2"], timeout_sec=70.0)
        d3["players_ready"] = ok_sp
        if not ok_sp:
            r3.append("relocated_players_spawn_timeout")
        else:
            time.sleep(3.5)

        write_stop_flag(p1_rt)
        write_stop_flag(p2_rt)
        wait_proc_finish(p1_proc, p1_out, p1_err, timeout_sec=30.0)
        wait_proc_finish(p2_proc, p2_out, p2_err, timeout_sec=30.0)
        time.sleep(1.5)

        api_call(base_url, "POST", "/api/match/stop", token=api_token, body={"wait_sec": 10.0}, timeout=20.0)
        time.sleep(1.0)

        h_info = inspect_host_node(host_rt)
        p1_info = a51.inspect_node(p1_rt, "peer", "none")
        p2_info = a51.inspect_node(p2_rt, "peer", "none")
        d3["host"] = slim_node(h_info)
        d3["peer1"] = slim_node(p1_info)
        d3["peer2"] = slim_node(p2_info)
        for lbl, info in (("host", h_info), ("peer1", p1_info), ("peer2", p2_info)):
            if not info["node_pass"]:
                r3.extend([f"{lbl}:{x}" for x in info["failure_reasons"]])

        if ok_sp:
            by_nick = {p["nick"]: p for p in (pl_snap or {}).get("players", [])}
            for nick, prt in (("RelocP1", p1_rt), ("RelocP2", p2_rt)):
                pl = by_nick.get(nick)
                if not pl:
                    r3.append(f"missing_player_{nick}")
                    continue
                sync = compute_host_owner_sync(host_rt, prt, int(pl["pid"]))
                d3[f"sync_{nick}"] = sync
                if not sync.get("ok"):
                    r3.append(f"sync_{nick}_failed({sync})")

    finally:
        try:
            api_call(base_url, "POST", "/api/match/stop", token=api_token, body={"wait_sec": 8.0}, timeout=15.0)
        except Exception:
            pass
        daemon_proc.terminate()
        try:
            daemon_proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            daemon_proc.kill()
            daemon_proc.wait(timeout=5.0)
        try:
            d_out.close()
            d_err.close()
        except Exception:
            pass

    scenarios.append({
        "scenario": "c4-3-relocated-live-e2e-and-webui",
        "pass": len(r3) == 0,
        "abort": False,
        "failure_reasons": r3,
        "details": d3,
    })
    print(f"  [c4-3] Result: {'PASS' if not r3 else 'FAIL'} {r3}", flush=True)
    return scenarios, aborted


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lan-ip", default="10.149.172.5")
    parser.add_argument("--port", type=int, default=20010)
    parser.add_argument("--api-port", type=int, default=18183)
    parser.add_argument("--api-token", default="c4-admin")
    parser.add_argument("--room-key", default="c4key")
    args = parser.parse_args()

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = os.path.join(REPO_ROOT, "runtime", "c4-runs", f"c4-{ts}")
    os.makedirs(run_dir, exist_ok=True)
    print(f"=== C4 Delivery & Relocated E2E Suite: {run_dir} ===", flush=True)

    env_before = a51.capture_env_snapshot()
    cl_pre_rc, cl_pre, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
    if cl_pre_rc != 0 or not (cl_pre or {}).get("cleanup_pass"):
        print("ABORT: pre-check cleanup failed", flush=True)
        return 2

    scenarios, aborted = run_c4_suite(run_dir, args.lan_ip, args.port, args.api_port, args.api_token, args.room_key)

    cl_post_rc, cl_post, _, _ = a51.run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-post.json"))
    cleanup_ok = (cl_post_rc == 0 and bool((cl_post or {}).get("cleanup_pass", False)))
    env_after = a51.capture_env_snapshot()
    env_diff = a51.diff_env_snapshots(env_before, env_after)
    env_pass = bool(env_diff.get("env_check_pass", False))

    all_pass = (not aborted and cleanup_ok and env_pass and all(s.get("pass") for s in scenarios))
    summary = {
        "suite": "C4",
        "run_dir": run_dir,
        "verdict": "PASS" if all_pass else "FAIL",
        "cleanup_pass": cleanup_ok,
        "cleanup": cl_post,
        "env_check_pass": env_pass,
        "env_diff": env_diff,
        "scenarios": scenarios,
    }
    sum_path = os.path.join(run_dir, "run_summary.json")
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"=== C4 Verdict: {summary['verdict']} -> {sum_path} ===", flush=True)
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
