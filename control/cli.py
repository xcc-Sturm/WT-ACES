"""CLI entry point for the wt-aces-server HTTP control plane."""
from __future__ import annotations

import argparse
import json
import logging
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .http_server import run_server
from .manager import (
    DEFAULT_ACES_PATH,
    LAUNCHER_PATH,
    MISSIONS_DIR,
    RUNS_ROOT,
    MatchManager,
)


def _http_call(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str = "",
    body: dict[str, Any] | None = None,
    timeout: float = 65.0,
) -> tuple[int, Any]:
    url = base_url.rstrip("/") + path
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data: bytes | None = None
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


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wt-aces-ctl", description="wt-aces-server control plane daemon & CLI")
    p.add_argument("--api-url", default="http://127.0.0.1:18080")
    p.add_argument("--token", default="")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("serve", help="Run the HTTP control plane daemon")
    sp.add_argument("--api-host", default="127.0.0.1")
    sp.add_argument("--api-port", type=int, default=18080)
    sp.add_argument("--api-token", default="")
    sp.add_argument("--aces", default=DEFAULT_ACES_PATH)
    sp.add_argument("--launcher", default=LAUNCHER_PATH)
    sp.add_argument("--missions-dir", default=MISSIONS_DIR)
    sp.add_argument("--runs-root", default=RUNS_ROOT)
    sp.add_argument("--bind-ip", default="10.149.172.5")
    sp.add_argument("--port", type=int, default=20010)
    sp.add_argument("--room-key", default="")
    sp.add_argument("--max-players", type=int, default=32)
    sp.add_argument("--tick-hz", type=int, default=60)
    sp.add_argument("--disconnect-cleanup-sec", type=int, default=5)
    sp.add_argument("--exit-on-settle-sec", type=int, default=-1)
    sp.add_argument("--metrics-interval-sec", type=int, default=2)
    sp.add_argument("--auto-rotate", action="store_true")
    sp.add_argument("--rotation", default="", help="Comma-separated mission filenames")

    for name in ("health", "status", "players", "missions", "maps"):
        sub.add_parser(name)

    vp = sub.add_parser("vehicles")
    vp.add_argument("--nation", default="")
    vp.add_argument("--query", default="")
    vp.add_argument("--limit", type=int, default=50)

    gp = sub.add_parser("generate", help="Generate a zero-AI portable .blk mission")
    gp.add_argument("--map", dest="map_id", required=True)
    gp.add_argument("--name", default=None)
    gp.add_argument("--mode", default=None)
    gp.add_argument("--preset", default=None)
    gp.add_argument("--team1-vehicle", default=None)
    gp.add_argument("--team2-vehicle", default=None)
    gp.add_argument("--slots-per-team", type=int, default=4)
    gp.add_argument("--bullets-count", type=int, default=30)
    gp.add_argument("--time-limit", type=int, default=15)
    gp.add_argument("--time-expires-sec", type=float, default=None)
    gp.add_argument("--team1-tickets", type=int, default=1000)
    gp.add_argument("--team2-tickets", type=int, default=1000)
    gp.add_argument("--env", dest="environment", default="Day")
    gp.add_argument("--weather", default="clear")

    mp = sub.add_parser("metrics")
    mp.add_argument("--limit", type=int, default=20)

    hp = sub.add_parser("history")
    hp.add_argument("--limit", type=int, default=20)

    cp = sub.add_parser("config")
    cp.add_argument("--bind-ip")
    cp.add_argument("--port", type=int)
    cp.add_argument("--room-key")
    cp.add_argument("--max-players", type=int)
    cp.add_argument("--tick-hz", type=int)
    cp.add_argument("--disconnect-cleanup-sec", type=int)
    cp.add_argument("--exit-on-settle-sec", type=int)
    cp.add_argument("--metrics-interval-sec", type=int)
    cp.add_argument("--auto-rotate", choices=("true", "false"))
    cp.add_argument("--rotation", help="Comma-separated mission filenames")

    st = sub.add_parser("start")
    st.add_argument("--mission", default=None)
    st.add_argument("--map", dest="map_id", default=None)
    st.add_argument("--preset", default=None)
    st.add_argument("--slots-per-team", type=int, default=4)
    st.add_argument("--time-expires-sec", type=float, default=None)
    st.add_argument("--wait-ready", action="store_true")
    st.add_argument("--no-wait-ready", action="store_true")
    st.add_argument("--exit-on-settle-sec", type=int, default=None)
    st.add_argument("--auto-rotate", choices=("true", "false"), default=None)
    st.add_argument("--rotation", default=None)

    stp = sub.add_parser("stop")
    stp.add_argument("--force", action="store_true")

    sw = sub.add_parser("switch")
    sw.add_argument("--mission", default=None)
    sw.add_argument("--map", dest="map_id", default=None)
    sw.add_argument("--preset", default=None)
    sw.add_argument("--slots-per-team", type=int, default=4)
    sw.add_argument("--time-expires-sec", type=float, default=None)
    sw.add_argument("--wait-ready", action="store_true")
    sw.add_argument("--no-wait-ready", action="store_true")

    kp = sub.add_parser("kick")
    kg = kp.add_mutually_exclusive_group(required=True)
    kg.add_argument("--pid", type=int)
    kg.add_argument("--uid", type=int)

    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == "serve":
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            stream=sys.stdout,
        )
        rotation = [x.strip() for x in args.rotation.split(",") if x.strip()]
        mgr = MatchManager(
            aces_path=args.aces,
            launcher_path=args.launcher,
            missions_dir=args.missions_dir,
            runs_root=args.runs_root,
            bind_ip=args.bind_ip,
            port=args.port,
            room_key=args.room_key,
            max_players=args.max_players,
            tick_hz=args.tick_hz,
            disconnect_cleanup_sec=args.disconnect_cleanup_sec,
            exit_on_settle_sec=args.exit_on_settle_sec,
            metrics_interval_sec=args.metrics_interval_sec,
            auto_rotate=args.auto_rotate,
            rotation=rotation,
        )
        run_server(mgr, api_host=args.api_host, api_port=args.api_port, api_token=args.api_token)
        return 0

    if args.cmd in ("health", "status", "players", "missions", "maps"):
        code, data = _http_call(args.api_url, "GET", f"/api/{args.cmd}", token=args.token)
    elif args.cmd == "vehicles":
        q = urllib.parse.urlencode({"nation": args.nation, "q": args.query, "limit": args.limit})
        code, data = _http_call(args.api_url, "GET", f"/api/vehicles?{q}", token=args.token)
    elif args.cmd == "generate":
        spec: dict[str, Any] = {
            "map_id": args.map_id,
            "slots_per_team": args.slots_per_team,
            "bullets_count": args.bullets_count,
            "time_limit_min": args.time_limit,
            "team1_tickets": args.team1_tickets,
            "team2_tickets": args.team2_tickets,
            "environment": args.environment,
            "weather": args.weather,
        }
        if args.name is not None:
            spec["name"] = args.name
        if args.mode is not None:
            spec["mode"] = args.mode
        if args.preset is not None:
            spec["preset"] = args.preset
        if args.team1_vehicle is not None:
            spec["team1_vehicle"] = args.team1_vehicle
        if args.team2_vehicle is not None:
            spec["team2_vehicle"] = args.team2_vehicle
        if args.time_expires_sec is not None:
            spec["time_expires_sec"] = args.time_expires_sec
        code, data = _http_call(args.api_url, "POST", "/api/missions/generate", token=args.token, body=spec)
    elif args.cmd == "metrics":
        code, data = _http_call(args.api_url, "GET", f"/api/metrics?limit={args.limit}", token=args.token)
    elif args.cmd == "history":
        code, data = _http_call(args.api_url, "GET", f"/api/history?limit={args.limit}", token=args.token)
    elif args.cmd == "config":
        patch: dict[str, Any] = {}
        for k in ("bind_ip", "port", "room_key", "max_players", "tick_hz", "disconnect_cleanup_sec", "exit_on_settle_sec", "metrics_interval_sec"):
            v = getattr(args, k)
            if v is not None:
                patch[k] = v
        if args.auto_rotate is not None:
            patch["auto_rotate"] = args.auto_rotate == "true"
        if args.rotation is not None:
            patch["rotation"] = [x.strip() for x in args.rotation.split(",") if x.strip()]
        if patch:
            code, data = _http_call(args.api_url, "PATCH", "/api/config", token=args.token, body=patch)
        else:
            code, data = _http_call(args.api_url, "GET", "/api/config", token=args.token)
    elif args.cmd == "start":
        body: dict[str, Any] = {"wait_ready": not args.no_wait_ready}
        if args.mission is not None:
            body["mission"] = args.mission
        if args.map_id is not None:
            mspec: dict[str, Any] = {"map_id": args.map_id, "slots_per_team": args.slots_per_team}
            if args.preset is not None:
                mspec["preset"] = args.preset
            if args.time_expires_sec is not None:
                mspec["time_expires_sec"] = args.time_expires_sec
            body["mission_spec"] = mspec
        if args.exit_on_settle_sec is not None:
            body["exit_on_settle_sec"] = args.exit_on_settle_sec
        if args.auto_rotate is not None:
            body["auto_rotate"] = args.auto_rotate == "true"
        if args.rotation is not None:
            body["rotation"] = [x.strip() for x in args.rotation.split(",") if x.strip()]
        code, data = _http_call(args.api_url, "POST", "/api/match/start", token=args.token, body=body)
    elif args.cmd == "stop":
        code, data = _http_call(args.api_url, "POST", "/api/match/stop", token=args.token, body={"force": args.force})
    elif args.cmd == "switch":
        body = {"wait_ready": not args.no_wait_ready}
        if args.mission is not None:
            body["mission"] = args.mission
        if args.map_id is not None:
            mspec = {"map_id": args.map_id, "slots_per_team": args.slots_per_team}
            if args.preset is not None:
                mspec["preset"] = args.preset
            if args.time_expires_sec is not None:
                mspec["time_expires_sec"] = args.time_expires_sec
            body["mission_spec"] = mspec
        code, data = _http_call(args.api_url, "POST", "/api/match/switch", token=args.token, body=body)
    elif args.cmd == "kick":
        body = {"pid": args.pid} if args.pid is not None else {"uid": args.uid}
        code, data = _http_call(args.api_url, "POST", "/api/players/kick", token=args.token, body=body)
    else:
        print(f"Unknown command: {args.cmd}", file=sys.stderr)
        return 2

    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0 if 200 <= code < 300 else 1


if __name__ == "__main__":
    raise SystemExit(main())
