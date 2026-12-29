#!/usr/bin/env python3
"""Portable release bundle builder & manifest verifier for wt-aces-server (stdlib only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED_ACES_VERSION = "2.63.0.47"
EXPECTED_ACES_SHA256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"
DEFAULT_OUT_DIR = os.path.join(REPO_ROOT, "dist")

FULL_FILES = [
    "build/wt_aces_headless.dll",
    "build/wt_aces_launcher.exe",
    "control/__init__.py",
    "control/manager.py",
    "control/mission_gen.py",
    "control/http_server.py",
    "control/web_ui.py",
    "control/cli.py",
    "control/client_join.py",
    "config/maps.json",
    "config/vehicles.json",
    "tools/Start-ControlPlane.ps1",
    "tools/Invoke-ServerCtl.ps1",
    "tools/Start-ClientLauncher.ps1",
    "tools/Join-Server.ps1",
    "tools/Test-LanReadiness.ps1",
    "tools/Test-Cleanup.ps1",
    "tools/Get-ClientInfo.ps1",
    "tools/Read-Clog.ps1",
    "tools/Invoke-FullAcceptance.ps1",
    "docs/DEPLOYMENT.md",
    "README.md",
]

CLIENT_FILES = [
    "build/wt_aces_headless.dll",
    "build/wt_aces_launcher.exe",
    "control/__init__.py",
    "control/manager.py",
    "control/mission_gen.py",
    "control/client_join.py",
    "tools/Start-ClientLauncher.ps1",
    "tools/Join-Server.ps1",
    "tools/Get-ClientInfo.ps1",
    "tools/Test-LanReadiness.ps1",
    "docs/DEPLOYMENT.md",
]

# Public-only lobby client files (strictly NO private keys: no ca-key.pem, server-key.pem, test-rsa-private.pem).
LOBBY_CLIENT_FILES = [
    "build/wt_aces_gui_launcher.exe",
    "build/wt_aces_headless.dll",
    "build/wt_aces_launcher.exe",
    "tools/Start-LobbyClient.ps1",
    "tools/Launch-LobbyClient.bat",
    "tools/Get-ClientInfo.ps1",
    "lobby/data/certs/ca.pem",
    "lobby/data/certs/test-rsa-public.der",
    "lobby/data/certs/test-rsa-public.pem",
    "lobby/data/default_global.blk",
    "lobby/data/default_machine.blk",
    "docs/DEPLOYMENT.md",
]

_LOBBY_SERVER_TOOLS = [
    "tools/Start-LobbyServer.ps1",
    "tools/Start-LobbyClient.ps1",
    "tools/Launch-LobbyClient.bat",
    "tools/Start-ControlPlane.ps1",
    "tools/Invoke-ServerCtl.ps1",
    "tools/Start-ClientLauncher.ps1",
    "tools/Join-Server.ps1",
    "tools/Test-LanReadiness.ps1",
    "tools/Test-Cleanup.ps1",
    "tools/Get-ClientInfo.ps1",
    "tools/Read-Clog.ps1",
    "tools/Invoke-FullAcceptance.ps1",
]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def _collect_full_files(repo_root: str) -> list[str]:
    files = list(FULL_FILES)
    missions_dir = os.path.join(repo_root, "missions")
    if os.path.isdir(missions_dir):
        for name in sorted(os.listdir(missions_dir)):
            full = os.path.join(missions_dir, name)
            if os.path.isfile(full) and name.lower().endswith(".blk"):
                files.append(f"missions/{name}")
    return files


def _collect_lobby_full_files(repo_root: str, *, include_certs: bool = False) -> list[str]:
    files = [
        "build/wt_aces_gui_launcher.exe",
        "build/wt_aces_headless.dll",
        "build/wt_aces_launcher.exe",
        "control/__init__.py",
        "control/manager.py",
        "control/mission_gen.py",
        "control/http_server.py",
        "control/web_ui.py",
        "control/cli.py",
        "control/client_join.py",
        "config/maps.json",
        "config/vehicles.json",
        "docs/DEPLOYMENT.md",
        "README.md",
    ]
    files.extend(_LOBBY_SERVER_TOOLS)
    cert_exts = (".pem", ".der", ".key", ".crt", ".pfx", ".p12")
    lobby_dir = os.path.join(repo_root, "lobby")
    if os.path.isdir(lobby_dir):
        for root, dirs, names in os.walk(lobby_dir):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(names):
                if name.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, repo_root).replace("\\", "/")
                if (not include_certs) and rel.startswith("lobby/data/certs/") and name.lower().endswith(cert_exts):
                    continue
                files.append(rel)
    missions_dir = os.path.join(repo_root, "missions")
    if os.path.isdir(missions_dir):
        for name in sorted(os.listdir(missions_dir)):
            full = os.path.join(missions_dir, name)
            if os.path.isfile(full) and name.lower().endswith(".blk"):
                files.append(f"missions/{name}")
    return sorted(set(files))


def _build_zip(repo_root: str, rel_files: list[str], out_zip: str, bundle_type: str, version: str) -> dict[str, Any]:
    missing = [rel for rel in rel_files if not os.path.isfile(os.path.join(repo_root, rel))]
    if missing:
        raise FileNotFoundError(f"Missing files for {bundle_type} bundle: {missing}")

    manifest_entries: list[dict[str, Any]] = []
    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(set(rel_files)):
            src = os.path.join(repo_root, rel.replace("/", os.sep))
            size = os.path.getsize(src)
            sha = _sha256_file(src)
            arcname = rel.replace("\\", "/")
            st = os.stat(src)
            import time as _time

            tm = _time.localtime(st.st_mtime)
            date_time = tm[:6] if tm.tm_year >= 1980 else (1980, 1, 1, 0, 0, 0)
            zinfo = zipfile.ZipInfo(arcname, date_time=date_time)
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            with open(src, "rb") as sf:
                zf.writestr(zinfo, sf.read())
            manifest_entries.append({
                "path": arcname,
                "size_bytes": size,
                "sha256": sha,
            })
        manifest = {
            "bundle_type": bundle_type,
            "version": version,
            "created_utc": _utc_now(),
            "required_aces_version": EXPECTED_ACES_VERSION,
            "required_aces_sha256": EXPECTED_ACES_SHA256,
            "file_count": len(manifest_entries),
            "files": manifest_entries,
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))

    return {
        "bundle_type": bundle_type,
        "zip_path": os.path.abspath(out_zip),
        "zip_size_bytes": os.path.getsize(out_zip),
        "zip_sha256": _sha256_file(out_zip),
        "file_count": len(manifest_entries),
    }


def verify_dir(target_dir: str) -> dict[str, Any]:
    manifest_path = os.path.join(target_dir, "manifest.json")
    if not os.path.isfile(manifest_path):
        return {"ok": False, "dir": os.path.abspath(target_dir), "error": "manifest.json not found"}
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    missing: list[str] = []
    mismatched: list[dict[str, str]] = []
    checked = 0
    for item in manifest.get("files", []):
        rel = item["path"]
        full = os.path.join(target_dir, rel.replace("/", os.sep))
        if not os.path.isfile(full):
            missing.append(rel)
            continue
        actual_sha = _sha256_file(full)
        checked += 1
        if actual_sha != item["sha256"].upper():
            mismatched.append({
                "path": rel,
                "expected_sha256": item["sha256"].upper(),
                "actual_sha256": actual_sha,
            })

    ok = (len(missing) == 0 and len(mismatched) == 0)
    return {
        "ok": ok,
        "dir": os.path.abspath(target_dir),
        "bundle_type": manifest.get("bundle_type"),
        "version": manifest.get("version"),
        "required_aces_version": manifest.get("required_aces_version"),
        "required_aces_sha256": manifest.get("required_aces_sha256"),
        "checked_files": checked,
        "missing": missing,
        "mismatched": mismatched,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build or verify portable wt-aces-server release bundles")
    p.add_argument("--repo-root", default=REPO_ROOT)
    p.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    p.add_argument("--version", default="v1.0")
    p.add_argument("--verify-dir", default="", help="Verify an extracted bundle directory against manifest.json")
    p.add_argument(
        "--include-certs",
        action="store_true",
        default=False,
        help="Include local lobby/data/certs/* key/cert files in lobby-full (unsafe for public releases)",
    )
    args = p.parse_args(argv)

    if args.verify_dir:
        res = verify_dir(args.verify_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    os.makedirs(args.out_dir, exist_ok=True)
    full_zip = os.path.join(args.out_dir, f"wt-aces-server-full-{args.version}-{ts}.zip")
    client_zip = os.path.join(args.out_dir, f"wt-aces-client-{args.version}-{ts}.zip")
    lobby_full_zip = os.path.join(args.out_dir, f"wt-aces-lobby-full-{args.version}-{ts}.zip")
    lobby_client_zip = os.path.join(args.out_dir, f"wt-aces-lobby-client-{args.version}-{ts}.zip")

    full_info = _build_zip(args.repo_root, _collect_full_files(args.repo_root), full_zip, "full", args.version)
    client_info = _build_zip(args.repo_root, CLIENT_FILES, client_zip, "client", args.version)
    lobby_full_info = _build_zip(
        args.repo_root,
        _collect_lobby_full_files(args.repo_root, include_certs=args.include_certs),
        lobby_full_zip,
        "lobby-full",
        args.version,
    )
    lobby_client_info = _build_zip(
        args.repo_root, LOBBY_CLIENT_FILES, lobby_client_zip, "lobby-client", args.version
    )

    latest = {
        "created_utc": _utc_now(),
        "version": args.version,
        "required_aces_version": EXPECTED_ACES_VERSION,
        "required_aces_sha256": EXPECTED_ACES_SHA256,
        "full": full_info,
        "client": client_info,
        "lobby_full": lobby_full_info,
        "lobby_client": lobby_client_info,
    }
    latest_path = os.path.join(args.out_dir, "latest_release.json")
    with open(latest_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(latest, f, ensure_ascii=False, indent=2)

    print(json.dumps({"ok": True, "latest_release_json": os.path.abspath(latest_path), **latest}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
