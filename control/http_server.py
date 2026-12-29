"""Stdlib HTTP control plane server for wt-aces-server."""
from __future__ import annotations

import hmac
import json
import logging
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .manager import ApiError, MatchManager
from .web_ui import WEB_UI_HTML

LOG = logging.getLogger("wt-aces-control.http")
MAX_BODY = 64 * 1024


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


def make_handler(manager: MatchManager, api_token: str = ""):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            LOG.info("%s - %s", self.address_string(), fmt % args)

        def _send_json(self, status: int, payload: Any) -> None:
            body = _json_bytes(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _check_auth(self) -> None:
            if not api_token:
                return
            supplied = self.headers.get("X-API-Token", "")
            if not supplied:
                auth = self.headers.get("Authorization", "")
                if auth.lower().startswith("bearer "):
                    supplied = auth[7:].strip()
            if not supplied or not hmac.compare_digest(supplied, api_token):
                raise ApiError(401, "unauthorized")

        def _read_json_body(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                raise ApiError(400, "invalid Content-Length")
            if length < 0 or length > MAX_BODY:
                raise ApiError(413, "request body too large")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                val = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ApiError(400, f"invalid JSON: {exc}")
            if not isinstance(val, dict):
                raise ApiError(400, "JSON body must be an object")
            return val

        def _dispatch(self, method: str) -> None:
            parsed = urlsplit(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)
            try:
                if method == "GET" and path in ("/", "/ui"):
                    self._send_html(200, WEB_UI_HTML)
                    return

                if not path.startswith("/api/"):
                    raise ApiError(404, f"unknown path: {path}")

                # Public player-facing join endpoints (never require admin API token)
                if method == "GET" and path == "/api/join-info":
                    self._send_json(200, manager.get_join_info(request_host=self.headers.get("Host", "")))
                    return
                if method == "POST" and path == "/api/join":
                    body = self._read_json_body()
                    self._send_json(
                        200,
                        manager.request_join(
                            nick=body.get("nick"),
                            room_key=body.get("room_key", ""),
                            user_id=body.get("user_id"),
                            request_host=self.headers.get("Host", ""),
                        ),
                    )
                    return

                self._check_auth()

                if method == "GET":
                    if path == "/api/health":
                        self._send_json(200, manager.get_health())
                    elif path == "/api/status":
                        self._send_json(200, manager.get_status())
                    elif path == "/api/players":
                        self._send_json(200, manager.get_players())
                    elif path == "/api/metrics":
                        limit = int(qs.get("limit", ["60"])[0])
                        self._send_json(200, manager.get_metrics(limit=limit))
                    elif path == "/api/missions":
                        self._send_json(200, {"missions": manager.list_missions()})
                    elif path == "/api/maps":
                        maps = manager.list_maps()
                        self._send_json(200, {"count": len(maps), "maps": maps})
                    elif path == "/api/vehicles":
                        nation = qs.get("nation", [""])[0]
                        query = qs.get("q", [""])[0]
                        limit = int(qs.get("limit", ["100"])[0])
                        self._send_json(200, manager.list_vehicles(nation=nation, query=query, limit=limit))
                    elif path == "/api/config":
                        self._send_json(200, manager.get_config())
                    elif path == "/api/history":
                        limit = int(qs.get("limit", ["20"])[0])
                        self._send_json(200, {"history": manager.get_history(limit=limit)})
                    else:
                        raise ApiError(404, f"unknown endpoint: GET {path}")
                    return

                if method in ("POST", "PATCH"):
                    body = self._read_json_body()
                    if path == "/api/config":
                        self._send_json(200, manager.update_config(body))
                        return
                    if method == "POST" and path == "/api/missions/generate":
                        self._send_json(200, manager.generate_mission(body))
                        return
                    if method == "POST" and path == "/api/match/start":
                        mission = body.pop("mission", None)
                        mission_spec = body.pop("mission_spec", None)
                        wait_ready = bool(body.pop("wait_ready", True))
                        wait_timeout = float(body.pop("wait_ready_timeout_sec", 45.0))
                        res = manager.start_match(
                            mission=mission,
                            mission_spec=mission_spec,
                            wait_ready=wait_ready,
                            wait_ready_timeout_sec=wait_timeout,
                            overrides=body if body else None,
                        )
                        self._send_json(200, res)
                        return
                    if method == "POST" and path == "/api/match/stop":
                        force = bool(body.get("force", False))
                        wait_sec = float(body.get("wait_sec", 12.0))
                        self._send_json(200, manager.stop_match(force=force, wait_sec=wait_sec))
                        return
                    if method == "POST" and path == "/api/match/switch":
                        mission = body.pop("mission", None)
                        mission_spec = body.pop("mission_spec", None)
                        if not mission and mission_spec is None:
                            raise ApiError(400, "mission or mission_spec is required")
                        wait_ready = bool(body.pop("wait_ready", True))
                        wait_timeout = float(body.pop("wait_ready_timeout_sec", 45.0))
                        res = manager.switch_mission(
                            mission=mission,
                            mission_spec=mission_spec,
                            wait_ready=wait_ready,
                            wait_ready_timeout_sec=wait_timeout,
                            overrides=body if body else None,
                        )
                        self._send_json(200, res)
                        return
                    if method == "POST" and path == "/api/players/kick":
                        pid = body.get("pid")
                        uid = body.get("uid")
                        if pid is not None:
                            pid = int(pid)
                        if uid is not None:
                            uid = int(uid)
                        self._send_json(200, manager.kick_player(pid=pid, uid=uid))
                        return
                    raise ApiError(404, f"unknown endpoint: {method} {path}")

                raise ApiError(405, f"method not allowed: {method}")
            except ApiError as exc:
                self._send_json(exc.status, {"ok": False, "error": exc.message})
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
            except Exception as exc:
                LOG.exception("Unhandled error for %s %s", method, path)
                self._send_json(500, {"ok": False, "error": f"internal error: {exc}"})

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PATCH(self) -> None:
            self._dispatch("PATCH")

    return Handler


def run_server(
    manager: MatchManager,
    *,
    api_host: str = "127.0.0.1",
    api_port: int = 18080,
    api_token: str = "",
) -> None:
    httpd = ThreadingHTTPServer((api_host, int(api_port)), make_handler(manager, api_token=api_token))
    httpd.daemon_threads = True
    shutting_down = threading.Event()

    def _on_signal(signum: int, _frame: Any) -> None:
        if shutting_down.is_set():
            return
        shutting_down.set()
        LOG.info("Received signal %d; shutting down control plane...", signum)
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError):
            pass

    LOG.info("wt-aces-server control plane listening on http://%s:%d (auth=%s)", api_host, api_port, "on" if api_token else "off")
    try:
        httpd.serve_forever(poll_interval=0.3)
    finally:
        manager.shutdown()
        httpd.server_close()
        LOG.info("Control plane stopped cleanly.")
