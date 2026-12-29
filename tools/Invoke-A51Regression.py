#!/usr/bin/env python3
"""A5.1 local repeatable regression runner for wt-aces-server."""

import argparse
from datetime import datetime, timezone
import glob
import hashlib
import json
import math
import os
import pefile
import re
import shutil
import subprocess
import sys
import time


REPO_ROOT = r"E:\GPT Work\wt-aces-server"
WTX_ROOT = r"D:\Program Files (x86)\WarThunder"
EXPECTED_ACES_SHA256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"
EXPECTED_ACES_SIZE = 138400848
LAUNCHER_PATH = os.path.join(REPO_ROOT, "build", "wt_aces_launcher.exe")
CLEANUP_PS1 = os.path.join(REPO_ROOT, "tools", "Test-Cleanup.ps1")
MISSION_TANKS = os.path.join(REPO_ROOT, "missions", "a2_poland_tanks.blk")
MISSION_DAMAGE = os.path.join(REPO_ROOT, "missions", "a2_poland_damage.blk")
ALLOWED_DIR_MTIME_ONLY = {"binary.2.63.0", "vpacks"}
GRAPHICS_DLLS = ("d3d11.dll", "d3d12.dll", "dxgi.dll", "vulkan-1.dll", "opengl32.dll")


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def load_clog_key():
    aces_path = os.path.join(WTX_ROOT, "win64", "aces.exe")
    pe = pefile.PE(aces_path, fast_load=True)
    off_key = None
    for s in pe.sections:
        if s.VirtualAddress <= 0x7244140 < s.VirtualAddress + max(s.Misc_VirtualSize, s.SizeOfRawData):
            off_key = s.PointerToRawData + (0x7244140 - s.VirtualAddress)
            break
    if off_key is None:
        raise RuntimeError("Could not locate clog XOR key RVA 0x7244140")
    with open(aces_path, "rb") as f:
        f.seek(off_key)
        return f.read(128)


CLOG_KEY = load_clog_key()


def run_cleanup_check(port, out_path):
    cmd = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", CLEANUP_PS1, "-Port", str(port), "-OutPath", out_path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    data = {}
    if os.path.exists(out_path):
        with open(out_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    return proc.returncode, data, proc.stdout, proc.stderr


def capture_env_snapshot():
    core_paths = [
        os.path.join(WTX_ROOT, "win64", "aces.exe"),
        os.path.join(WTX_ROOT, "config.blk"),
        os.path.join(WTX_ROOT, "cache", "das_ast_x64_rel.bin"),
        os.path.join(WTX_ROOT, "cache", "nv_dx_cache_tracker.blk"),
    ]
    bin_dir = os.path.join(WTX_ROOT, "cache", "binary.2.63.0")
    if os.path.isdir(bin_dir):
        for root, _, files in os.walk(bin_dir):
            for fn in sorted(files):
                core_paths.append(os.path.join(root, fn))

    core_hashes = {}
    for p in core_paths:
        if os.path.isfile(p):
            st = os.stat(p)
            core_hashes[p] = {
                "size": st.st_size,
                "mtime_ns": st.st_mtime_ns,
                "sha256": sha256_file(p),
            }
        else:
            core_hashes[p] = None

    cache_root = os.path.join(WTX_ROOT, "cache")
    cache_files = {}
    cache_top_dirs = {}
    if os.path.isdir(cache_root):
        for name in sorted(os.listdir(cache_root)):
            full = os.path.join(cache_root, name)
            if os.path.isdir(full):
                cache_top_dirs[name] = os.stat(full).st_mtime_ns
        for root, _, files in os.walk(cache_root):
            for fn in files:
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, cache_root).replace("\\", "/")
                st = os.stat(fp)
                cache_files[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}

    return {
        "captured_utc": utc_now_iso(),
        "core_files": core_hashes,
        "cache_top_dirs": cache_top_dirs,
        "cache_files": cache_files,
        "missions": {
            "a2_poland_tanks.blk": sha256_file(MISSION_TANKS),
            "a2_poland_damage.blk": sha256_file(MISSION_DAMAGE),
        },
    }


def diff_env_snapshots(before, after):
    core_diffs = []
    for p, b_info in before["core_files"].items():
        a_info = after["core_files"].get(p)
        if b_info is None and a_info is None:
            continue
        if (b_info is None) != (a_info is None) or b_info["sha256"] != a_info["sha256"]:
            core_diffs.append({"path": p, "before": b_info, "after": a_info})
    for p, a_info in after["core_files"].items():
        if p not in before["core_files"]:
            core_diffs.append({"path": p, "before": None, "after": a_info})

    b_files = before["cache_files"]
    a_files = after["cache_files"]
    added = sorted(set(a_files.keys()) - set(b_files.keys()))
    deleted = sorted(set(b_files.keys()) - set(a_files.keys()))
    meta_changed = []
    content_changed = []
    cache_root = os.path.join(WTX_ROOT, "cache")
    for rel in sorted(set(b_files.keys()) & set(a_files.keys())):
        bm, am = b_files[rel], a_files[rel]
        if bm["size"] != am["size"] or bm["mtime_ns"] != am["mtime_ns"]:
            fp = os.path.join(cache_root, rel.replace("/", "\\"))
            cur_sha = sha256_file(fp) if os.path.isfile(fp) else None
            entry = {"rel": rel, "before": bm, "after": am, "after_sha256": cur_sha}
            meta_changed.append(entry)
            if bm["size"] != am["size"]:
                content_changed.append(entry)

    allowed_dir_touches = []
    unexpected_dir_touches = []
    for d, b_mt in before["cache_top_dirs"].items():
        a_mt = after["cache_top_dirs"].get(d)
        if a_mt != b_mt:
            rec = {"dir": d, "before_mtime_ns": b_mt, "after_mtime_ns": a_mt}
            if d in ALLOWED_DIR_MTIME_ONLY:
                allowed_dir_touches.append(rec)
            else:
                unexpected_dir_touches.append(rec)

    aces_path = os.path.join(WTX_ROOT, "win64", "aces.exe")
    aces_after = after["core_files"].get(aces_path)
    aces_ok = (
        aces_after is not None
        and aces_after["sha256"] == EXPECTED_ACES_SHA256
        and aces_after["size"] == EXPECTED_ACES_SIZE
    )
    env_pass = (
        aces_ok
        and len(core_diffs) == 0
        and len(added) == 0
        and len(deleted) == 0
        and len(content_changed) == 0
        and len(meta_changed) == 0
        and len(unexpected_dir_touches) == 0
    )
    return {
        "aces_baseline_ok": aces_ok,
        "core_hash_diffs": core_diffs,
        "cache_added": added,
        "cache_deleted": deleted,
        "cache_content_changed": content_changed,
        "cache_meta_changed": meta_changed,
        "allowed_dir_mtime_touches": allowed_dir_touches,
        "unexpected_dir_mtime_touches": unexpected_dir_touches,
        "env_check_pass": env_pass,
    }


def parse_launcher_finished(stdout_path):
    info = {
        "timed_out": None,
        "exit_mode": None,
        "graceful_clean_exit": None,
        "graceful_fallback_kill": None,
        "exit_code_hex": None,
        "exit_code": None,
        "max_os_windows": None,
    }
    if not os.path.exists(stdout_path):
        return info
    with open(stdout_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("Finished:"):
                m = re.search(
                    r"timed_out=(\w+)\s+exit_mode=(\w+)\s+graceful_clean_exit=(\w+)\s+"
                    r"graceful_fallback_kill=(\w+)\s+exit_code=(0x[0-9A-Fa-f]+)\s+max_os_windows=(\d+)",
                    line,
                )
                if m:
                    info["timed_out"] = m.group(1) == "true"
                    info["exit_mode"] = m.group(2)
                    info["graceful_clean_exit"] = m.group(3) == "true"
                    info["graceful_fallback_kill"] = m.group(4) == "true"
                    info["exit_code_hex"] = m.group(5)
                    info["exit_code"] = int(m.group(5), 16)
                    info["max_os_windows"] = int(m.group(6))
    return info


def inspect_clog_files(rt_dir):
    clogs = sorted(glob.glob(os.path.join(rt_dir, "game_logs", "*.clog")))
    results = []
    all_ok = True
    for p in clogs:
        sz = os.path.getsize(p)
        with open(p, "rb") as f:
            raw = f.read()
        dec = bytes(b ^ CLOG_KEY[i & 127] for i, b in enumerate(raw)).decode("utf-8", "replace")
        sq513 = dec.count("strmQuota=-513M+512M")
        ok = (sz < 5 * 1024 * 1024) and (sq513 == 0)
        if not ok:
            all_ok = False
        results.append({
            "file": p,
            "bytes": sz,
            "mib": round(sz / 1048576.0, 3),
            "strmQuota_513_count": sq513,
            "ok": ok,
        })
    if not clogs:
        all_ok = False
    return {"clogs": results, "all_clogs_ok": all_ok}


def inspect_node(rt_dir, role, expected_exit_mode):
    rep_path = os.path.join(rt_dir, "a1-probe-report.json")
    stdout_path = rt_dir + ".stdout.txt"
    metrics_path = os.path.join(rt_dir, "metrics.jsonl")
    log_path = os.path.join(rt_dir, "headless.log")

    fin = parse_launcher_finished(stdout_path)
    rep = {}
    if os.path.exists(rep_path):
        with open(rep_path, "r", encoding="utf-8") as f:
            rep = json.load(f)
    m = rep.get("milestones", {})
    dlls = rep.get("loaded_graphics_dlls", {})
    monitored_gpu_loaded = any(bool(dlls.get(d, False)) for d in GRAPHICS_DLLS)
    dmps = glob.glob(os.path.join(rt_dir, "**", "*.dmp"), recursive=True)
    clog_info = inspect_clog_files(rt_dir)

    metrics_rows = []
    if os.path.exists(metrics_path):
        with open(metrics_path, "r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s:
                    metrics_rows.append(json.loads(s))

    reasons = []
    if not rep:
        reasons.append("missing_report_json")
    if not os.path.exists(log_path):
        reasons.append("missing_headless_log")
    if role == "host":
        if rep.get("window_count_for_pid", -1) != 0 or fin.get("max_os_windows", -1) != 0:
            reasons.append(f"host_nonzero_windows(rep={rep.get('window_count_for_pid')},max={fin.get('max_os_windows')})")
        if monitored_gpu_loaded:
            reasons.append(f"host_gpu_dll_loaded({dlls})")
    if m.get("exception_count", -1) != 0:
        reasons.append(f"exception_count={m.get('exception_count')}")
    if len(dmps) != 0:
        reasons.append(f"dmp_files_found={len(dmps)}")
    if not clog_info["all_clogs_ok"]:
        reasons.append("clog_check_failed")

    if expected_exit_mode == "graceful":
        if not fin.get("graceful_clean_exit") or fin.get("exit_code") != 0:
            reasons.append(f"unexpected_graceful_exit(clean={fin.get('graceful_clean_exit')},code={fin.get('exit_code_hex')})")
    elif expected_exit_mode == "kill":
        if fin.get("exit_mode") != "kill" or fin.get("exit_code") != 9:
            reasons.append(f"unexpected_kill_exit(mode={fin.get('exit_mode')},code={fin.get('exit_code_hex')})")

    return {
        "role": role,
        "runtime_dir": rt_dir,
        "launcher_finished": fin,
        "window_count_for_pid": rep.get("window_count_for_pid"),
        "loaded_graphics_dlls": dlls,
        "monitored_gpu_loaded": monitored_gpu_loaded,
        "exception_count": m.get("exception_count"),
        "dmp_files": dmps,
        "clog": clog_info,
        "metrics_count": len(metrics_rows),
        "milestones": m,
        "disconnect_events": rep.get("disconnect_events", []),
        "tracked_units": rep.get("tracked_units", []),
        "report": rep,
        "metrics_rows": metrics_rows,
        "node_pass": len(reasons) == 0,
        "failure_reasons": reasons,
    }


def parse_tank_log(log_path):
    pat = re.compile(r"TANK_STATE mt=([0-9.]+) pid=(\d+) .*?pos=\(([-0-9.]+),([-0-9.]+),([-0-9.]+)\)")
    de_pat = re.compile(r"DRIVE_END unit=")
    ds_pat = re.compile(r"DRIVE_START unit=")
    by_pid = {}
    drive_start_mt = None
    drive_end_mt = None
    saw_ds = False
    saw_de = False
    last_mt = None
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if ds_pat.search(line):
                saw_ds = True
            if de_pat.search(line):
                saw_de = True
                if last_mt is not None and drive_end_mt is None:
                    drive_end_mt = last_mt
            m = pat.search(line)
            if m:
                mt = float(m.group(1))
                pid = int(m.group(2))
                pos = (float(m.group(3)), float(m.group(4)), float(m.group(5)))
                by_pid.setdefault(pid, []).append((mt, pos))
                last_mt = mt
                if saw_ds and drive_start_mt is None:
                    drive_start_mt = mt
    if saw_de and drive_end_mt is None and last_mt is not None:
        drive_end_mt = last_mt
    return {
        "by_pid": by_pid,
        "drive_start_mt": drive_start_mt,
        "drive_end_mt": drive_end_mt,
    }


def parse_dm_state_log(log_path, target_pid):
    if not os.path.exists(log_path):
        return []
    pat = re.compile(
        r"DM_STATE mt=([0-9.]+) pid=(\d+) .*?flags=(0x[0-9A-Fa-f]+) "
        r"total=(\d+) damaged=(\d+) destroyed=(\d+) parts=\[(.*)\]"
    )
    rows = []
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = pat.search(line)
            if m and int(m.group(2)) == target_pid:
                rows.append({
                    "mt": float(m.group(1)),
                    "flags": m.group(3),
                    "total": int(m.group(4)),
                    "damaged": int(m.group(5)),
                    "destroyed": int(m.group(6)),
                    "parts": m.group(7),
                })
    return rows


def dist3d(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def dist2d(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2)


def compute_steady_window_sync(logs_by_name, driver_name, target_pids, max_mt=None):
    """Per README口径: >= 2.0s after DRIVE_END, aligned by mission_time, Max 3D error."""
    d_info = logs_by_name[driver_name]
    de_mt = d_info["drive_end_mt"]
    if de_mt is None:
        return {"ok": False, "reason": f"missing_drive_end({driver_name})"}

    driver_pid_ref = target_pids[0]
    drv_samples = d_info["by_pid"].get(driver_pid_ref, [])
    if max_mt is not None:
        drv_samples = [r for r in drv_samples if r[0] <= max_mt]
    if not drv_samples:
        return {"ok": False, "reason": f"no_driver_samples({driver_name})"}

    node_names = sorted(logs_by_name.keys())
    common_start = de_mt + 2.0
    common_end = drv_samples[-1][0]
    for nn in node_names:
        for pid in target_pids:
            cands = logs_by_name[nn]["by_pid"].get(pid, [])
            if not cands:
                return {"ok": False, "reason": f"missing_pid_{pid}_in_{nn}"}
            common_start = max(common_start, cands[0][0])
            common_end = min(common_end, cands[-1][0])

    if common_end < common_start:
        return {"ok": False, "reason": f"steady_overlap_empty(start={common_start:.3f},end={common_end:.3f},de={de_mt:.3f})"}

    anchor_samples = [r for r in drv_samples if common_start <= r[0] <= common_end][-3:]
    if not anchor_samples:
        return {"ok": False, "reason": f"no_anchor_samples_in_overlap({common_start:.3f}..{common_end:.3f})"}

    per_pid = {}
    overall_max_3d = 0.0
    overall_max_2d = 0.0

    for pid in target_pids:
        max_p3 = 0.0
        max_p2 = 0.0
        pairs = {}
        for mt_ref, _ in anchor_samples:
            aligned_pos = {}
            aligned_dt = {}
            for nn in node_names:
                cands = logs_by_name[nn]["by_pid"].get(pid, [])
                if not cands:
                    return {"ok": False, "reason": f"missing_pid_{pid}_in_{nn}"}
                best_mt, best_pos = min(cands, key=lambda r: abs(r[0] - mt_ref))
                if abs(best_mt - mt_ref) > 0.6:
                    return {"ok": False, "reason": f"mt_align_gap_{nn}_pid{pid}={abs(best_mt-mt_ref):.3f}s"}
                aligned_pos[nn] = best_pos
                aligned_dt[nn] = round(abs(best_mt - mt_ref), 3)
            for i in range(len(node_names)):
                for j in range(i + 1, len(node_names)):
                    na, nb = node_names[i], node_names[j]
                    d3 = dist3d(aligned_pos[na], aligned_pos[nb])
                    d2 = dist2d(aligned_pos[na], aligned_pos[nb])
                    pk = f"{na}<->{nb}"
                    pairs[pk] = max(pairs.get(pk, 0.0), round(d3, 4))
                    if d3 > max_p3:
                        max_p3 = d3
                    if d2 > max_p2:
                        max_p2 = d2

        first_pos = d_info["by_pid"][pid][0][1]
        end_pos = min(d_info["by_pid"][pid], key=lambda r: abs(r[0] - anchor_samples[-1][0]))[1]
        disp = dist3d(first_pos, end_pos)
        per_pid[str(pid)] = {
            "disp_m": round(disp, 4),
            "max_err_3d_m": round(max_p3, 4),
            "max_err_2d_m": round(max_p2, 4),
            "pairwise_max_3d_m": pairs,
        }
        overall_max_3d = max(overall_max_3d, max_p3)
        overall_max_2d = max(overall_max_2d, max_p2)

    return {
        "ok": True,
        "window_mt": [round(anchor_samples[0][0], 3), round(anchor_samples[-1][0], 3)],
        "drive_end_mt": round(de_mt, 3),
        "max_err_3d_m": round(overall_max_3d, 4),
        "max_err_2d_m": round(overall_max_2d, 4),
        "per_pid": per_pid,
    }


def start_launcher_bg(args_list, rt_dir):
    out_f = open(rt_dir + ".stdout.txt", "wb")
    err_f = open(rt_dir + ".stderr.txt", "wb")
    p = subprocess.Popen(
        [LAUNCHER_PATH] + args_list,
        stdout=out_f,
        stderr=err_f,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return p, out_f, err_f


def resolve_pid_by_uid(tracked_units, uid):
    for u in tracked_units:
        if u.get("uid") == uid:
            return u.get("pid")
    return None


def wait_host_ready(host_proc, host_rt, timeout_s=45.0):
    rep_path = os.path.join(host_rt, "a1-probe-report.json")
    t0 = time.time()
    last_state = None
    while time.time() - t0 < timeout_s:
        if host_proc.poll() is not None:
            return False, last_state, "host_exited_early"
        if os.path.exists(rep_path):
            try:
                with open(rep_path, "r", encoding="utf-8") as f:
                    r = json.load(f)
                last_state = r.get("milestones", {}).get("mp_state")
                if last_state == 7:
                    return True, last_state, "ready"
            except Exception:
                pass
        time.sleep(0.5)
    return False, last_state, "timeout_waiting_mp_state_7"


def wait_host_join_replies(host_proc, host_rt, min_replies, timeout_s=35.0):
    rep_path = os.path.join(host_rt, "a1-probe-report.json")
    t0 = time.time()
    last_replies = 0
    while time.time() - t0 < timeout_s:
        if host_proc.poll() is not None:
            return False, last_replies
        if os.path.exists(rep_path):
            try:
                with open(rep_path, "r", encoding="utf-8") as f:
                    r = json.load(f)
                last_replies = int(r.get("milestones", {}).get("host_join_replies_sent", 0))
                if last_replies >= min_replies:
                    return True, last_replies
            except Exception:
                pass
        time.sleep(0.3)
    return False, last_replies


def run_phase1_main(run_dir, port, sid):
    pdir = os.path.join(run_dir, "phase1-main")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")

    p_h, o_h, e_h = start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_TANKS,
        "--port", str(port), "--session-id", str(sid), "--timeout-sec", "185",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = wait_host_ready(p_h, rt_h, 45.0)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase1-main", "pass": False, "abort": True,
                "reason": f"host_not_ready({why},state={st})", "cleanup": cleanup_data}

    p_1, o_1, e_1 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase1-main", "pass": False, "abort": True,
                "reason": f"peer1_join_timeout(replies={j_cnt})", "cleanup": cleanup_data}

    p_2, o_2, e_2 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "68", "--exit-mode", "kill", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "24", "--drive-duration-sec", "6",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))

    n_h = inspect_node(rt_h, "host", "graceful")
    n_p1 = inspect_node(rt_p1, "peer", "graceful")
    n_p2 = inspect_node(rt_p2, "peer", "kill")

    logs = {
        "host": parse_tank_log(os.path.join(rt_h, "headless.log")) if os.path.exists(os.path.join(rt_h, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
        "peer1": parse_tank_log(os.path.join(rt_p1, "headless.log")) if os.path.exists(os.path.join(rt_p1, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
        "peer2": parse_tank_log(os.path.join(rt_p2, "headless.log")) if os.path.exists(os.path.join(rt_p2, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
    }

    checks = {}
    abort = False
    reasons = []

    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    # Counts split check
    mrows = n_h["metrics_rows"]
    max_active = max((r.get("active_connected_clients", 0) for r in mrows), default=0)
    max_res = max((r.get("residual_world_units", 0) for r in mrows), default=0)
    checks["max_active_connected_clients"] = max_active
    checks["max_residual_world_units"] = max_res
    if max_active != 2 or max_res != 2:
        reasons.append(f"expected_2_clients_and_2_units(active={max_active},res={max_res})")

    # Resolve dynamic pid by uid (deterministic join expects p1=1, p2=2)
    p1_pid = resolve_pid_by_uid(n_h["tracked_units"], 1001) or 1
    p2_pid = resolve_pid_by_uid(n_h["tracked_units"], 1002) or 2
    checks["uid_to_pid"] = {"1001": p1_pid, "1002": p2_pid}

    # Disconnect events
    devs = n_h["disconnect_events"]
    checks["disconnect_events"] = devs
    d1 = [d for d in devs if d.get("pid") == p1_pid and d.get("reason_code") == 1]
    d2 = [d for d in devs if d.get("pid") == p2_pid and d.get("reason_code") == 0]
    if not d1:
        reasons.append(f"missing_peer1_DC_CONNECTION_CLOSED(pid={p1_pid})")
    if not d2:
        reasons.append(f"missing_peer2_DC_CONNECTION_LOST(pid={p2_pid})")

    # Zero-client progression >= 30s & active==0 post-disconnect
    mt_final = n_h["milestones"].get("mission_time_last", 0.0)
    mt_at_zero = max((d.get("mission_time", 0.0) for d in devs), default=None) if len(devs) >= 2 else None
    zero_delta = round(mt_final - mt_at_zero, 3) if mt_at_zero is not None else 0.0
    post_zero_rows = [r for r in mrows if mt_at_zero is not None and r["mission_time"] > mt_at_zero + 1.0]
    post_zero_active_ok = len(post_zero_rows) >= 4 and all(r["active_connected_clients"] == 0 for r in post_zero_rows)
    post_zero_mono = all(post_zero_rows[i]["mission_time"] > post_zero_rows[i - 1]["mission_time"] for i in range(1, len(post_zero_rows)))
    checks["zero_player_progression"] = {
        "mt_at_zero": mt_at_zero,
        "mt_final": mt_final,
        "delta_s": zero_delta,
        "post_zero_rows": len(post_zero_rows),
        "post_zero_active_all_0": post_zero_active_ok,
        "post_zero_monotonic": post_zero_mono,
    }
    if zero_delta < 30.0 or not post_zero_active_ok or not post_zero_mono:
        reasons.append(f"zero_player_progression_failed(delta={zero_delta},active0={post_zero_active_ok},mono={post_zero_mono})")

    # Window 1: 3-way sync while Peer2 is idle (before Peer2 drive starts)
    p2_ds = logs["peer2"]["drive_start_mt"]
    w1_max_mt = (p2_ds - 1.0) if p2_ds is not None else None
    w1 = compute_steady_window_sync(logs, "peer1", [p1_pid, p2_pid], max_mt=w1_max_mt)
    checks["window1_sync"] = w1
    if not w1.get("ok"):
        reasons.append(f"w1_sync_error({w1.get('reason')})")
    else:
        if w1["max_err_3d_m"] > 0.05:
            reasons.append(f"w1_err_gt_0.05m({w1['max_err_3d_m']})")
        if w1["per_pid"][str(p1_pid)]["disp_m"] <= 10.0:
            reasons.append(f"w1_p1_disp_too_small({w1['per_pid'][str(p1_pid)]['disp_m']})")
        if w1["per_pid"][str(p2_pid)]["disp_m"] > 0.05:
            reasons.append(f"w1_cross_control_p2_moved({w1['per_pid'][str(p2_pid)]['disp_m']})")

    # Window 2: Peer2 drives independently AFTER Peer1 exited
    w2 = compute_steady_window_sync({"host": logs["host"], "peer2": logs["peer2"]}, "peer2", [p2_pid])
    checks["window2_sync"] = w2
    if not w2.get("ok"):
        reasons.append(f"w2_sync_error({w2.get('reason')})")
    else:
        if w2["max_err_3d_m"] > 0.05:
            reasons.append(f"w2_err_gt_0.05m({w2['max_err_3d_m']})")
        if w2["per_pid"][str(p2_pid)]["disp_m"] <= 10.0:
            reasons.append(f"w2_p2_disp_too_small({w2['per_pid'][str(p2_pid)]['disp_m']})")

    return {
        "phase": "phase1-main",
        "pass": (len(reasons) == 0),
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {
            "host": {k: v for k, v in n_h.items() if k not in ("report", "metrics_rows")},
            "peer1": {k: v for k, v in n_p1.items() if k not in ("report", "metrics_rows")},
            "peer2": {k: v for k, v in n_p2.items() if k not in ("report", "metrics_rows")},
        },
        "checks": checks,
    }


def run_phase2_rebuild(run_dir, port, sid):
    pdir = os.path.join(run_dir, "phase2-rebuild")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1b")
    rt_p2 = os.path.join(pdir, "peer2b")

    p_h, o_h, e_h = start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_TANKS,
        "--port", str(port), "--session-id", str(sid), "--timeout-sec", "135",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = wait_host_ready(p_h, rt_h, 45.0)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase2-rebuild", "pass": False, "abort": True,
                "reason": f"host_not_ready({why},state={st})", "cleanup": cleanup_data}

    p_1, o_1, e_1 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "2001", "--nick", "Peer1B",
        "--timeout-sec", "66", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.6", "--drive-delay-sec", "4", "--drive-duration-sec", "6",
    ], rt_p1)
    j_ok, j_cnt = wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase2-rebuild", "pass": False, "abort": True,
                "reason": f"peer1b_join_timeout(replies={j_cnt})", "cleanup": cleanup_data}

    p_2, o_2, e_2 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "2002", "--nick", "Peer2B",
        "--timeout-sec", "45", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--drive-throttle", "0.0",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = inspect_node(rt_h, "host", "graceful")
    n_p1 = inspect_node(rt_p1, "peer", "graceful")
    n_p2 = inspect_node(rt_p2, "peer", "graceful")

    logs = {
        "host": parse_tank_log(os.path.join(rt_h, "headless.log")) if os.path.exists(os.path.join(rt_h, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
        "peer1b": parse_tank_log(os.path.join(rt_p1, "headless.log")) if os.path.exists(os.path.join(rt_p1, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
        "peer2b": parse_tank_log(os.path.join(rt_p2, "headless.log")) if os.path.exists(os.path.join(rt_p2, "headless.log")) else {"by_pid": {}, "drive_start_mt": None, "drive_end_mt": None},
    }

    abort = False
    reasons = []
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    p1b_pid = resolve_pid_by_uid(n_h["tracked_units"], 2001) or 1
    p2b_pid = resolve_pid_by_uid(n_h["tracked_units"], 2002) or 2
    max_active = max((r.get("active_connected_clients", 0) for r in n_h["metrics_rows"]), default=0)
    s1 = logs["peer1b"]["by_pid"].get(p1b_pid, [])
    s2 = logs["peer2b"]["by_pid"].get(p2b_pid, [])
    p2_max_mt = min(s1[-1][0], s2[-1][0]) if (s1 and s2) else None
    sync = compute_steady_window_sync(logs, "peer1b", [p1b_pid, p2b_pid], max_mt=p2_max_mt)
    if max_active != 2:
        reasons.append(f"rebuild_max_active={max_active}")
    if not sync.get("ok"):
        reasons.append(f"rebuild_sync_error({sync.get('reason')})")
    else:
        if sync["max_err_3d_m"] > 0.05:
            reasons.append(f"rebuild_err_gt_0.05m({sync['max_err_3d_m']})")
        if sync["per_pid"][str(p1b_pid)]["disp_m"] <= 10.0:
            reasons.append(f"rebuild_p1_disp_small({sync['per_pid'][str(p1b_pid)]['disp_m']})")
        if sync["per_pid"][str(p2b_pid)]["disp_m"] > 0.05:
            reasons.append(f"rebuild_p2_moved({sync['per_pid'][str(p2b_pid)]['disp_m']})")

    return {
        "phase": "phase2-rebuild",
        "pass": (len(reasons) == 0),
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {
            "host": {k: v for k, v in n_h.items() if k not in ("report", "metrics_rows")},
            "peer1b": {k: v for k, v in n_p1.items() if k not in ("report", "metrics_rows")},
            "peer2b": {k: v for k, v in n_p2.items() if k not in ("report", "metrics_rows")},
        },
        "checks": {
            "max_active_connected_clients": max_active,
            "steady_sync": sync,
        },
    }


def run_phase3_damage(run_dir, port, sid):
    pdir = os.path.join(run_dir, "phase3-damage")
    os.makedirs(pdir, exist_ok=True)
    rt_h = os.path.join(pdir, "host")
    rt_p1 = os.path.join(pdir, "peer1")
    rt_p2 = os.path.join(pdir, "peer2")

    p_h, o_h, e_h = start_launcher_bg([
        "--role", "host", "--runtime", rt_h, "--mission-file", MISSION_DAMAGE,
        "--port", str(port), "--session-id", str(sid), "--timeout-sec", "135",
        "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_h)

    ready, st, why = wait_host_ready(p_h, rt_h, 45.0)
    if not ready:
        if p_h.poll() is None:
            p_h.terminate()
        o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase3-damage", "pass": False, "abort": True,
                "reason": f"host_not_ready({why},state={st})", "cleanup": cleanup_data}

    p_1, o_1, e_1 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p1, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "1001", "--nick", "Peer1",
        "--timeout-sec", "82", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
        "--aim-target", "2033.0,5.35,2146.6", "--fire-delay-sec", "40.0", "--fire-duration-sec", "2.0",
    ], rt_p1)
    j_ok, j_cnt = wait_host_join_replies(p_h, rt_h, 1, 35.0)
    if not j_ok:
        p_1.terminate(); p_h.terminate()
        o_1.close(); e_1.close(); o_h.close(); e_h.close()
        cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
        return {"phase": "phase3-damage", "pass": False, "abort": True,
                "reason": f"peer1_join_timeout(replies={j_cnt})", "cleanup": cleanup_data}

    p_2, o_2, e_2 = start_launcher_bg([
        "--role", "peer", "--runtime", rt_p2, "--connect-ip", "127.0.0.1",
        "--port", str(port), "--session-id", str(sid), "--user-id", "1002", "--nick", "Peer2",
        "--timeout-sec", "60", "--exit-mode", "graceful", "--metrics-interval-sec", "5",
    ], rt_p2)

    p_1.wait(); p_2.wait(); p_h.wait()
    for fh in (o_1, e_1, o_2, e_2, o_h, e_h):
        fh.close()

    cleanup_rc, cleanup_data, _, _ = run_cleanup_check(port, os.path.join(pdir, "cleanup-report.json"))
    n_h = inspect_node(rt_h, "host", "graceful")
    n_p1 = inspect_node(rt_p1, "peer", "graceful")
    n_p2 = inspect_node(rt_p2, "peer", "graceful")

    abort = False
    reasons = []
    if not (n_h["node_pass"] and n_p1["node_pass"] and n_p2["node_pass"]):
        abort = True
        reasons.extend(["node_check_failed"] + n_h["failure_reasons"] + n_p1["failure_reasons"] + n_p2["failure_reasons"])
    if not cleanup_data.get("cleanup_pass", False) or cleanup_rc != 0:
        abort = True
        reasons.append("cleanup_failed")

    gm_hits = n_h["milestones"].get("gm_on_hit_events", 0)
    if gm_hits <= 0:
        reasons.append(f"gm_on_hit_events={gm_hits}")

    p2_pid = resolve_pid_by_uid(n_h["tracked_units"], 1002) or 2

    def find_target(node):
        for u in node["tracked_units"]:
            if u.get("uid") == 1002 or u.get("pid") == p2_pid:
                return u
        return None

    uh, up1, up2 = find_target(n_h), find_target(n_p1), find_target(n_p2)
    dmg_check = {"gm_on_hit_events": gm_hits}
    if not (uh and up1 and up2):
        reasons.append("missing_pid2_tracked_unit")
    else:
        disp2 = dist3d(uh["first_pos"], uh["last_pos"])
        flags_h = int(uh["last_flags"], 16)
        flags_p1 = int(up1["last_flags"], 16)
        flags_p2 = int(up2["last_flags"], 16)
        flags_killed_ok = all(((fl & 0x080000C0) == 0x080000C0 and (fl & 0x400) == 0) for fl in (flags_h, flags_p1, flags_p2))
        final_exact_match = (
            uh["dm_total_parts"] == 196
            and uh["dm_total_parts"] == up2["dm_total_parts"]
            and uh["dm_damaged_parts"] > 0
            and uh["dm_destroyed_parts"] > 0
            and uh["dm_damaged_parts"] == up2["dm_damaged_parts"]
            and uh["dm_destroyed_parts"] == up2["dm_destroyed_parts"]
            and uh["dm_damaged_summary"] == up2["dm_damaged_summary"]
        )
        dm_h = parse_dm_state_log(os.path.join(rt_h, "headless.log"), p2_pid)
        dm_p2 = parse_dm_state_log(os.path.join(rt_p2, "headless.log"), p2_pid)
        host_parts_final = [uh["dm_total_parts"], uh["dm_damaged_parts"], uh["dm_destroyed_parts"]]
        peer2_parts_final = [up2["dm_total_parts"], up2["dm_damaged_parts"], up2["dm_destroyed_parts"]]
        dm_log_aligned = False
        aligned_mt_host = None
        aligned_mt_peer2 = None
        aligned_dt_s = None
        host_parts_aligned = host_parts_final
        peer2_parts_aligned = peer2_parts_final
        if dm_h and dm_p2:
            dm_log_aligned = True
            p2_s = dm_p2[-1]
            cands = [r for r in dm_h if r["mt"] <= p2_s["mt"] + 0.5]
            if not cands:
                cands = dm_h
            h_s = min(cands, key=lambda r: abs(r["mt"] - p2_s["mt"]))
            aligned_mt_host = h_s["mt"]
            aligned_mt_peer2 = p2_s["mt"]
            aligned_dt_s = round(abs(h_s["mt"] - p2_s["mt"]), 3)
            host_parts_aligned = [h_s["total"], h_s["damaged"], h_s["destroyed"]]
            peer2_parts_aligned = [p2_s["total"], p2_s["damaged"], p2_s["destroyed"]]
            aligned_exact_match = (
                aligned_dt_s <= 1.2
                and h_s["total"] == 196
                and h_s["total"] == p2_s["total"]
                and h_s["damaged"] > 0
                and h_s["destroyed"] > 0
                and h_s["damaged"] == p2_s["damaged"]
                and h_s["destroyed"] == p2_s["destroyed"]
                and h_s["parts"] == p2_s["parts"]
            )
            dm_exact_match = aligned_exact_match
        else:
            dm_exact_match = final_exact_match
        dmg_check.update({
            "target_disp_m": round(disp2, 4),
            "dm_log_aligned": dm_log_aligned,
            "aligned_mt_host": aligned_mt_host,
            "aligned_mt_peer2": aligned_mt_peer2,
            "aligned_dt_s": aligned_dt_s,
            "host_parts": host_parts_aligned,
            "peer2_parts": peer2_parts_aligned,
            "host_peer2_196_exact_match": dm_exact_match,
            "final_exact_match": final_exact_match,
            "host_parts_final": host_parts_final,
            "peer2_parts_final": peer2_parts_final,
            "flags": {"host": uh["last_flags"], "peer1": up1["last_flags"], "peer2": up2["last_flags"]},
            "killed_flags_3way_ok": flags_killed_ok,
        })
        if disp2 >= 0.5:
            reasons.append(f"static_target_moved({disp2:.4f}m)")
        if not dm_exact_match:
            reasons.append("host_peer2_dm_196_mismatch")
        if not flags_killed_ok:
            reasons.append("killed_flags_3way_mismatch")

    return {
        "phase": "phase3-damage",
        "pass": (len(reasons) == 0),
        "abort": abort,
        "failure_reasons": reasons,
        "cleanup": cleanup_data,
        "nodes": {
            "host": {k: v for k, v in n_h.items() if k not in ("report", "metrics_rows")},
            "peer1": {k: v for k, v in n_p1.items() if k not in ("report", "metrics_rows")},
            "peer2": {k: v for k, v in n_p2.items() if k not in ("report", "metrics_rows")},
        },
        "checks": dmg_check,
    }


def write_summary_md(path, summary):
    lines = [
        f"# A5.1 Regression Summary: `{summary['run_id']}`",
        "",
        f"- **Verdict**: `{summary['verdict']}`",
        f"- **Started (UTC)**: `{summary['started_utc']}`",
        f"- **Finished (UTC)**: `{summary['finished_utc']}`",
        f"- **aces.exe SHA-256**: `{summary['aces_sha256']}` (baseline match: `{summary['env_diff']['aces_baseline_ok']}`)",
        f"- **Env Check Pass**: `{summary['env_diff']['env_check_pass']}` (allowed dir mtime touches: `{len(summary['env_diff']['allowed_dir_mtime_touches'])}`)",
        "",
        "## Phases",
        "",
    ]
    for ph in summary["phases"]:
        lines.append(f"- **{ph['phase']}**: `{'PASS' if ph['pass'] else 'FAIL'}` (reasons: `{ph.get('failure_reasons', [])}`)")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--port", type=int, default=20010)
    ap.add_argument("--run-prefix", default="a51")
    ap.add_argument("--out-root", default=os.path.join(REPO_ROOT, "runtime", "a51-runs"))
    ap.add_argument("--skip-damage", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.out_root, exist_ok=True)
    batch_ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    overall = {"started_utc": utc_now_iso(), "rounds": [], "overall_pass": False}

    for r_idx in range(1, args.rounds + 1):
        run_id = f"{args.run_prefix}-{batch_ts}-r{r_idx}"
        run_dir = os.path.join(args.out_root, run_id)
        os.makedirs(run_dir, exist_ok=True)
        print(f"=== Starting round {r_idx}/{args.rounds}: {run_id} ===", flush=True)

        rc_pre, cl_pre, _, _ = run_cleanup_check(args.port, os.path.join(run_dir, "cleanup-pre.json"))
        env_before = capture_env_snapshot()
        with open(os.path.join(run_dir, "env_before.json"), "w", encoding="utf-8") as f:
            json.dump(env_before, f, indent=2)

        aces_path = os.path.join(WTX_ROOT, "win64", "aces.exe")
        aces_sha = env_before["core_files"][aces_path]["sha256"] if env_before["core_files"].get(aces_path) else None
        if rc_pre != 0 or not cl_pre.get("cleanup_pass") or aces_sha != EXPECTED_ACES_SHA256:
            summary = {
                "run_id": run_id,
                "verdict": "ABORTED",
                "started_utc": utc_now_iso(),
                "finished_utc": utc_now_iso(),
                "aces_sha256": aces_sha,
                "reason": f"precheck_failed(cleanup={cl_pre.get('cleanup_pass')},sha={aces_sha})",
                "phases": [],
            }
            with open(os.path.join(run_dir, "run_summary.json"), "w", encoding="utf-8") as f:
                json.dump(summary, f, indent=2)
            overall["rounds"].append(summary)
            print(f"ABORTED precheck in {run_id}", flush=True)
            break

        run_started = utc_now_iso()
        phases = []
        aborted = False

        ph1 = run_phase1_main(run_dir, args.port, 123456 + r_idx)
        phases.append(ph1)
        print(f"  phase1-main: pass={ph1['pass']} reasons={ph1.get('failure_reasons')}", flush=True)
        if ph1.get("abort") or not ph1["pass"]:
            aborted = True

        if not aborted:
            ph2 = run_phase2_rebuild(run_dir, args.port, 654321 + r_idx)
            phases.append(ph2)
            print(f"  phase2-rebuild: pass={ph2['pass']} reasons={ph2.get('failure_reasons')}", flush=True)
            if ph2.get("abort") or not ph2["pass"]:
                aborted = True

        if not aborted and not args.skip_damage:
            ph3 = run_phase3_damage(run_dir, args.port, 777700 + r_idx)
            phases.append(ph3)
            print(f"  phase3-damage: pass={ph3['pass']} reasons={ph3.get('failure_reasons')}", flush=True)
            if ph3.get("abort") or not ph3["pass"]:
                aborted = True

        env_after = capture_env_snapshot()
        with open(os.path.join(run_dir, "env_after.json"), "w", encoding="utf-8") as f:
            json.dump(env_after, f, indent=2)
        env_diff = diff_env_snapshots(env_before, env_after)
        with open(os.path.join(run_dir, "env_diff.json"), "w", encoding="utf-8") as f:
            json.dump(env_diff, f, indent=2)

        all_phases_ok = (len(phases) == (2 if args.skip_damage else 3)) and all(p["pass"] for p in phases)
        verdict = "PASS" if (all_phases_ok and env_diff["env_check_pass"] and not aborted) else ("ABORTED" if aborted else "FAIL")
        summary = {
            "run_id": run_id,
            "round": r_idx,
            "verdict": verdict,
            "started_utc": run_started,
            "finished_utc": utc_now_iso(),
            "aces_sha256": aces_sha,
            "skip_damage": args.skip_damage,
            "env_diff": env_diff,
            "phases": phases,
        }
        with open(os.path.join(run_dir, "run_summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        write_summary_md(os.path.join(run_dir, "run_summary.md"), summary)
        overall["rounds"].append(summary)
        print(f"=== Round {r_idx} verdict={verdict} env_pass={env_diff['env_check_pass']} ===", flush=True)

        if verdict != "PASS":
            print(f"STOP RULE TRIGGERED in round {r_idx}: keeping evidence at {run_dir}, halting.", flush=True)
            break

    overall["finished_utc"] = utc_now_iso()
    overall["overall_pass"] = (len(overall["rounds"]) == args.rounds) and all(r["verdict"] == "PASS" for r in overall["rounds"])
    batch_path = os.path.join(args.out_root, f"{args.run_prefix}-{batch_ts}-batch-summary.json")
    with open(batch_path, "w", encoding="utf-8") as f:
        json.dump(overall, f, indent=2)
    print(f"Batch summary: {batch_path} overall_pass={overall['overall_pass']}", flush=True)
    return 0 if overall["overall_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
