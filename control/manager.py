"""Match lifecycle, live telemetry, native kick, and auto-rotation manager."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import socket
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .mission_gen import AssetCatalog, MissionSpecError

LOG = logging.getLogger("wt-aces-control")

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ACES_PATH = r"D:\Program Files (x86)\WarThunder\win64\aces.exe"
ACES_VERSION = "2.63.0.47"
EXPECTED_ACES_SHA256 = "DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8"
LAUNCHER_PATH = os.path.join(REPO_ROOT, "build", "wt_aces_launcher.exe")
MISSIONS_DIR = os.path.join(REPO_ROOT, "missions")
GENERATED_MISSIONS_DIR = os.path.join(MISSIONS_DIR, "generated")
RUNS_ROOT = os.path.join(REPO_ROOT, "runtime", "control-runs")

_BLK_TYPE_RE = re.compile(r'type:t="([^"]*)"')
_BLK_LEVEL_RE = re.compile(r'level:t="([^"]*)"')
_BLK_TIMELIMIT_RE = re.compile(r'timeLimit:i=(-?\d+)')
_BLK_ENV_RE = re.compile(r'environment:t="([^"]*)"')
_BLK_WEATHER_RE = re.compile(r'weather:t="([^"]*)"')
_FINISHED_EXIT_RE = re.compile(r"exit_code=0x([0-9A-Fa-f]+)")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _resolve_connect_ip(bind_ip: str, request_host: str = "") -> str:
    bip = (bind_ip or "").strip()
    if bip and bip != "0.0.0.0":
        return bip
    host_raw = (request_host or "").strip()
    if host_raw:
        if host_raw.startswith("["):
            host_only = host_raw.split("]", 1)[0].lstrip("[")
        else:
            host_only = host_raw.rsplit(":", 1)[0] if ":" in host_raw else host_raw
        try:
            socket.inet_aton(host_only)
            return host_only
        except OSError:
            pass
    return "127.0.0.1"


def _derive_user_id(nick: str) -> int:
    digest = hashlib.sha256(nick.strip().lower().encode("utf-8")).hexdigest()
    return 10000 + (int(digest[:8], 16) % 890000)


def _validate_nick(nick: Any) -> str:
    if not isinstance(nick, str):
        raise ApiError(400, "invalid nick (1..32 printable chars)")
    cleaned = nick.strip()
    if not (1 <= len(cleaned) <= 32):
        raise ApiError(400, "invalid nick (1..32 printable chars)")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch in ('"', "\\") for ch in cleaned):
        raise ApiError(400, "invalid nick (1..32 printable chars)")
    return cleaned


def _read_json_file(path: str) -> dict[str, Any] | None:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _read_tail_jsonl(path: str, limit: int) -> list[dict[str, Any]]:
    if limit <= 0 or not os.path.exists(path):
        return []
    rows: deque[dict[str, Any]] = deque(maxlen=limit)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return list(rows)


def _atomic_write_text(path: str, content: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    os.replace(tmp, path)


def is_udp_port_in_use(port: int, bind_ip: str = "0.0.0.0") -> bool:
    """Fast stdlib probe using SO_EXCLUSIVEADDRUSE on Windows UDP sockets."""
    targets = ["0.0.0.0"]
    if bind_ip and bind_ip not in targets:
        targets.append(bind_ip)
    for host in targets:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((host, int(port)))
        except OSError:
            return True
        finally:
            sock.close()
    return False


def _parse_mission_meta(path: str) -> dict[str, Any]:
    filename = os.path.basename(path)
    meta: dict[str, Any] = {
        "id": os.path.splitext(filename)[0],
        "filename": filename,
        "path": path,
        "size_bytes": os.path.getsize(path),
        "type": "",
        "level": "",
        "environment": "Day",
        "weather": "clear",
        "time_limit_min": None,
    }
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read(8192)
        m_type = _BLK_TYPE_RE.search(text)
        if m_type:
            meta["type"] = m_type.group(1)
        m_lvl = _BLK_LEVEL_RE.search(text)
        if m_lvl:
            meta["level"] = m_lvl.group(1)
        m_env = _BLK_ENV_RE.search(text)
        if m_env and m_env.group(1):
            meta["environment"] = m_env.group(1)
        m_w = _BLK_WEATHER_RE.search(text)
        if m_w and m_w.group(1):
            meta["weather"] = m_w.group(1)
        m_tl = _BLK_TIMELIMIT_RE.search(text)
        if m_tl:
            meta["time_limit_min"] = int(m_tl.group(1))
    except OSError:
        pass
    return meta


@dataclass
class ActiveMatch:
    session_id: int
    mission_filename: str
    mission_path: str
    runtime_dir: str
    bind_ip: str
    port: int
    room_key: str
    max_players: int
    tick_hz: int
    disconnect_cleanup_sec: int
    exit_on_settle_sec: int
    metrics_interval_sec: int
    auto_rotate: bool
    rotation: list[str]
    rotation_index: int
    started_at_utc: str
    started_mono: float
    proc: subprocess.Popen[bytes]
    stdout_fh: Any
    stderr_fh: Any
    state: str = "STARTING"
    manual_stop: bool = False
    last_live_state: dict[str, Any] | None = None
    last_metrics: dict[str, Any] | None = None
    last_error: str = ""
    closed: bool = False
    settle_notified: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


class MatchManager:
    def __init__(
        self,
        *,
        aces_path: str = DEFAULT_ACES_PATH,
        expected_sha256: str = EXPECTED_ACES_SHA256,
        launcher_path: str = LAUNCHER_PATH,
        missions_dir: str = MISSIONS_DIR,
        runs_root: str = RUNS_ROOT,
        bind_ip: str = "10.149.172.5",
        port: int = 20010,
        room_key: str = "",
        max_players: int = 32,
        tick_hz: int = 60,
        disconnect_cleanup_sec: int = 5,
        exit_on_settle_sec: int = -1,
        metrics_interval_sec: int = 2,
        auto_rotate: bool = False,
        rotation: list[str] | None = None,
        next_session_id: int = 700001,
        on_match_settled: Any = None,
        on_match_finalized: Any = None,
    ):
        self.aces_path = aces_path
        self.expected_sha256 = expected_sha256.upper()
        self.launcher_path = launcher_path
        self.missions_dir = missions_dir
        self.generated_missions_dir = os.path.join(self.missions_dir, "generated")
        self.runs_root = runs_root
        os.makedirs(self.runs_root, exist_ok=True)
        os.makedirs(self.generated_missions_dir, exist_ok=True)
        self.catalog = AssetCatalog(wtx_root=os.path.dirname(os.path.dirname(self.aces_path)))

        self._lock = threading.RLock()
        self._started_utc = _utc_now()
        self._started_mono = time.monotonic()
        self._stop_event = threading.Event()
        self._shutdown_called = False

        self._aces_cache_key: tuple[int, int] | None = None
        self._aces_cache_sha256: str = ""

        self._config: dict[str, Any] = {
            "bind_ip": bind_ip,
            "port": int(port),
            "room_key": room_key,
            "max_players": int(max_players),
            "tick_hz": int(tick_hz),
            "disconnect_cleanup_sec": int(disconnect_cleanup_sec),
            "exit_on_settle_sec": int(exit_on_settle_sec),
            "metrics_interval_sec": int(metrics_interval_sec),
            "auto_rotate": bool(auto_rotate),
            "rotation": list(rotation or []),
            "next_session_id": int(next_session_id),
        }
        self._state: str = "IDLE"
        self._last_error: str = ""
        self._active: ActiveMatch | None = None
        self._history: deque[dict[str, Any]] = deque(maxlen=100)
        self._rotation_index: int = 0
        self._pending_rotate: dict[str, Any] | None = None
        self._on_match_settled = on_match_settled
        self._on_match_finalized = on_match_finalized

        self._supervisor = threading.Thread(target=self._supervisor_loop, name="wt-aces-supervisor", daemon=True)
        self._supervisor.start()

    # -- baseline & catalog -------------------------------------------------
    def verify_aces_baseline(self) -> dict[str, Any]:
        if not os.path.exists(self.aces_path):
            raise ApiError(500, f"aces.exe not found at {self.aces_path}")
        st = os.stat(self.aces_path)
        key = (st.st_size, st.st_mtime_ns)
        if self._aces_cache_key != key:
            h = hashlib.sha256()
            with open(self.aces_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            self._aces_cache_sha256 = h.hexdigest().upper()
            self._aces_cache_key = key
        ok = self._aces_cache_sha256 == self.expected_sha256
        if not ok:
            raise ApiError(
                500,
                f"aces.exe SHA-256 mismatch: got {self._aces_cache_sha256}, expected {self.expected_sha256}",
            )
        return {
            "path": self.aces_path,
            "size_bytes": st.st_size,
            "sha256": self._aces_cache_sha256,
            "baseline_ok": True,
        }

    def list_maps(self) -> list[dict[str, Any]]:
        return self.catalog.list_maps()

    def list_presets(self) -> dict[str, dict[str, Any]]:
        return self.catalog.list_presets()

    def list_vehicles(self, *, nation: str = "", query: str = "", limit: int = 100) -> dict[str, Any]:
        return self.catalog.list_vehicles(nation=nation, query=query, limit=limit)

    def generate_mission(self, spec: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.catalog.generate_mission_blk(spec, out_dir=self.generated_missions_dir)
        except (MissionSpecError, ValueError) as exc:
            raise ApiError(400, str(exc))

    def list_missions(self) -> list[dict[str, Any]]:
        if not os.path.isdir(self.missions_dir):
            return []
        items = []
        for name in sorted(os.listdir(self.missions_dir)):
            if not name.lower().endswith(".blk"):
                continue
            full = os.path.join(self.missions_dir, name)
            if os.path.isfile(full):
                meta = _parse_mission_meta(full)
                meta["generated"] = False
                meta["ref"] = name
                items.append(meta)
        if os.path.isdir(self.generated_missions_dir):
            for name in sorted(os.listdir(self.generated_missions_dir)):
                if not name.lower().endswith(".blk"):
                    continue
                full = os.path.join(self.generated_missions_dir, name)
                if os.path.isfile(full):
                    meta = _parse_mission_meta(full)
                    meta["generated"] = True
                    meta["ref"] = f"generated/{name}"
                    items.append(meta)
        return items

    def resolve_mission(self, name_or_path: str | None) -> dict[str, Any]:
        if not name_or_path or not str(name_or_path).strip():
            raise ApiError(400, "mission name or path is required")
        raw = str(name_or_path).strip().replace("\\", "/")
        if os.path.isabs(raw) and os.path.isfile(raw) and raw.lower().endswith(".blk"):
            return _parse_mission_meta(os.path.abspath(raw))
        candidates = [raw]
        if not raw.lower().endswith(".blk"):
            candidates.append(raw + ".blk")
        for cand in candidates:
            if cand.lower().startswith("generated/"):
                sub = cand.split("/", 1)[1]
                full = os.path.join(self.generated_missions_dir, sub)
                if os.path.isfile(full):
                    return _parse_mission_meta(os.path.abspath(full))
            full = os.path.join(self.missions_dir, cand)
            if os.path.isfile(full):
                return _parse_mission_meta(os.path.abspath(full))
            full_gen = os.path.join(self.generated_missions_dir, cand)
            if os.path.isfile(full_gen):
                return _parse_mission_meta(os.path.abspath(full_gen))
        raise ApiError(404, f"mission not found: {raw}")

    # -- config -------------------------------------------------------------
    def _validate_config_patch(self, patch: dict[str, Any], allow_next_session_id: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k, v in patch.items():
            if k == "bind_ip":
                s = str(v).strip()
                try:
                    socket.inet_aton(s)
                except OSError:
                    raise ApiError(400, f"invalid bind_ip: {s}")
                out[k] = s
            elif k == "port":
                iv = int(v)
                if not 1024 <= iv <= 65535:
                    raise ApiError(400, "port must be 1024..65535")
                out[k] = iv
            elif k == "room_key":
                s = str(v)
                if len(s.encode("utf-8")) > 16:
                    raise ApiError(400, "room_key must be <= 16 bytes")
                out[k] = s
            elif k == "max_players":
                iv = int(v)
                if not 2 <= iv <= 32:
                    raise ApiError(400, "max_players must be 2..32")
                out[k] = iv
            elif k == "tick_hz":
                iv = int(v)
                if iv != 0 and not 10 <= iv <= 240:
                    raise ApiError(400, "tick_hz must be 0 or 10..240")
                out[k] = iv
            elif k == "disconnect_cleanup_sec":
                iv = int(v)
                if not -1 <= iv <= 3600:
                    raise ApiError(400, "disconnect_cleanup_sec must be -1..3600")
                out[k] = iv
            elif k == "exit_on_settle_sec":
                iv = int(v)
                if not -1 <= iv <= 300:
                    raise ApiError(400, "exit_on_settle_sec must be -1..300")
                out[k] = iv
            elif k == "metrics_interval_sec":
                iv = int(v)
                if not 1 <= iv <= 60:
                    raise ApiError(400, "metrics_interval_sec must be 1..60")
                out[k] = iv
            elif k == "auto_rotate":
                if not isinstance(v, bool):
                    raise ApiError(400, "auto_rotate must be boolean")
                out[k] = v
            elif k == "rotation":
                if not isinstance(v, list):
                    raise ApiError(400, "rotation must be a list of mission names")
                validated = [self.resolve_mission(str(item))["filename"] for item in v]
                out[k] = validated
            elif k == "next_session_id" and allow_next_session_id:
                iv = int(v)
                if iv < 1:
                    raise ApiError(400, "next_session_id must be >= 1")
                out[k] = iv
            else:
                raise ApiError(400, f"unknown config field: {k}")
        return out

    def get_config(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._config)

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ApiError(400, "config patch must be a JSON object")
        validated = self._validate_config_patch(patch)
        with self._lock:
            self._config.update(validated)
            if "rotation" in validated:
                self._rotation_index = 0
            return dict(self._config)

    # -- read APIs ----------------------------------------------------------
    def get_health(self) -> dict[str, Any]:
        baseline = self.verify_aces_baseline()
        with self._lock:
            state = self._state
            port = self._active.port if self._active else self._config["port"]
            bind_ip = self._active.bind_ip if self._active else self._config["bind_ip"]
        return {
            "ok": True,
            "state": state,
            "uptime_sec": round(time.monotonic() - self._started_mono, 2),
            "started_at_utc": self._started_utc,
            "launcher_exists": os.path.isfile(self.launcher_path),
            "missions_count": len(self.list_missions()),
            "bind_ip": bind_ip,
            "port": port,
            "udp_port_in_use": is_udp_port_in_use(port, bind_ip),
            "aces": baseline,
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            payload: dict[str, Any] = {
                "state": self._state,
                "last_error": self._last_error,
                "config": dict(self._config),
                "history_count": len(self._history),
                "active_match": None,
            }
            if active is not None:
                live = active.last_live_state or {}
                lm = active.last_metrics or {}
                payload["active_match"] = {
                    "session_id": active.session_id,
                    "mission": active.mission_filename,
                    "mission_path": active.mission_path,
                    "runtime_dir": active.runtime_dir,
                    "bind_ip": active.bind_ip,
                    "port": active.port,
                    "launcher_pid": active.proc.pid,
                    "host_aces_pid": live.get("pid"),
                    "max_players": active.max_players,
                    "tick_hz": active.tick_hz,
                    "disconnect_cleanup_sec": active.disconnect_cleanup_sec,
                    "exit_on_settle_sec": active.exit_on_settle_sec,
                    "auto_rotate": active.auto_rotate,
                    "rotation": list(active.rotation),
                    "rotation_index": active.rotation_index,
                    "started_at_utc": active.started_at_utc,
                    "uptime_sec": round(time.monotonic() - active.started_mono, 2),
                    "mission_time": live.get("mission_time", lm.get("mission_time", 0.0)),
                    "mp_state": live.get("mp_state", lm.get("mp_state", -1)),
                    "mission_status": live.get("mission_status", lm.get("mission_status", 0)),
                    "settled_mission_status": live.get("settled_mission_status", 0),
                    "team1_tickets": live.get("team1_tickets", lm.get("team1_tickets", -1)),
                    "team2_tickets": live.get("team2_tickets", lm.get("team2_tickets", -1)),
                    "time_limit_sec": live.get("time_limit_sec", -1),
                    "active_connected_clients": live.get("active_connected_clients", lm.get("active_connected_clients", 0)),
                    "enet_connected_peers": live.get("enet_connected_peers", lm.get("enet_connected_peers", 0)),
                    "residual_world_units": live.get("residual_world_units", lm.get("residual_world_units", 0)),
                    "disconnect_cleanups": live.get("disconnect_cleanups", 0),
                    "reconnect_reuses": live.get("reconnect_reuses", 0),
                    "kicks_issued": live.get("kicks_issued", 0),
                    "mp_result_broadcasts": live.get("mp_result_broadcasts", 0),
                    "mp_result_team1_win": live.get("mp_result_team1_win", -1),
                    "mp_result_team2_win": live.get("mp_result_team2_win", -1),
                    "exception_count": live.get("exception_count", lm.get("exception_count", 0)),
                    "cpu_core_pct": lm.get("cpu_core_pct"),
                    "private_bytes_mb": lm.get("private_bytes_mb"),
                    "act_scene_hz": lm.get("act_scene_hz"),
                    "live_state_wall_utc": live.get("wall_utc"),
                }
            return payload

    def get_players(self) -> dict[str, Any]:
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            if active is None:
                return {"state": self._state, "active_connected_clients": 0, "residual_world_units": 0, "players": []}
            live = active.last_live_state or {}
            return {
                "state": self._state,
                "session_id": active.session_id,
                "mission": active.mission_filename,
                "mission_time": live.get("mission_time", 0.0),
                "active_connected_clients": live.get("active_connected_clients", 0),
                "residual_world_units": live.get("residual_world_units", 0),
                "kicks_issued": live.get("kicks_issued", 0),
                "players": list(live.get("players", [])),
            }

    def get_metrics(self, limit: int = 60) -> dict[str, Any]:
        limit = max(1, min(int(limit), 1000))
        with self._lock:
            active = self._active
            if active is not None:
                path = os.path.join(active.runtime_dir, "metrics.jsonl")
                sid = active.session_id
            elif self._history:
                path = os.path.join(self._history[0]["runtime_dir"], "metrics.jsonl")
                sid = self._history[0]["session_id"]
            else:
                return {"session_id": None, "count": 0, "rows": []}
        rows = _read_tail_jsonl(path, limit)
        return {"session_id": sid, "count": len(rows), "rows": rows}

    def get_history(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        with self._lock:
            return list(self._history)[:limit]

    # -- public player join APIs --------------------------------------------
    def get_join_info(self, *, request_host: str = "") -> dict[str, Any]:
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            ready = active is not None and self._state == "RUNNING"
            if active is not None:
                live = active.last_live_state or {}
                meta = _parse_mission_meta(active.mission_path) if active.mission_path and os.path.isfile(active.mission_path) else {}
                return {
                    "ok": True,
                    "ready": ready,
                    "state": self._state,
                    "connect_ip": _resolve_connect_ip(active.bind_ip, request_host),
                    "port": active.port,
                    "session_id": active.session_id,
                    "mission": active.mission_filename,
                    "level": meta.get("level", ""),
                    "mission_time": live.get("mission_time", 0.0),
                    "active_players": int(live.get("active_connected_clients", 0)),
                    "max_players": active.max_players,
                    "requires_key": bool(active.room_key),
                    "aces_version": ACES_VERSION,
                    "aces_sha256": self.expected_sha256,
                }
            return {
                "ok": True,
                "ready": False,
                "state": self._state,
                "connect_ip": _resolve_connect_ip(self._config["bind_ip"], request_host),
                "port": self._config["port"],
                "session_id": None,
                "mission": None,
                "level": "",
                "mission_time": 0.0,
                "active_players": 0,
                "max_players": self._config["max_players"],
                "requires_key": bool(self._config["room_key"]),
                "aces_version": ACES_VERSION,
                "aces_sha256": self.expected_sha256,
            }

    def request_join(
        self,
        *,
        nick: Any,
        room_key: Any = "",
        user_id: Any = None,
        request_host: str = "",
    ) -> dict[str, Any]:
        clean_nick = _validate_nick(nick)
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            if active is None or self._state != "RUNNING":
                raise ApiError(409, f"no running match to join (state={self._state})")
            if active.room_key:
                supplied_key = str(room_key or "")
                if not hmac.compare_digest(supplied_key, active.room_key):
                    raise ApiError(403, "invalid room_key")
            live = active.last_live_state or {}
            active_players = int(live.get("active_connected_clients", 0))
            if active_players >= active.max_players:
                raise ApiError(409, "match is full")
            if user_id is not None:
                uid = int(user_id)
                if not (1 <= uid <= 2147483647):
                    raise ApiError(400, "user_id must be 1..2147483647")
            else:
                uid = _derive_user_id(clean_nick)
            meta = _parse_mission_meta(active.mission_path) if active.mission_path and os.path.isfile(active.mission_path) else {}
            return {
                "ok": True,
                "connect_ip": _resolve_connect_ip(active.bind_ip, request_host),
                "port": active.port,
                "session_id": active.session_id,
                "room_key": active.room_key,
                "user_id": uid,
                "nick": clean_nick,
                "mission": active.mission_filename,
                "level": meta.get("level", ""),
                "max_players": active.max_players,
                "active_players": active_players,
                "aces_version": ACES_VERSION,
                "aces_sha256": self.expected_sha256,
            }

    # -- match lifecycle ----------------------------------------------------
    def _wait_port_free(self, port: int, bind_ip: str, timeout_sec: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if not is_udp_port_in_use(port, bind_ip):
                return True
            time.sleep(0.15)
        return not is_udp_port_in_use(port, bind_ip)

    def start_match(
        self,
        mission: str | None = None,
        *,
        mission_spec: dict[str, Any] | None = None,
        respawn_mode: bool = False,
        official_mission: dict[str, Any] | None = None,
        session_id: int | None = None,
        wait_ready: bool = True,
        wait_ready_timeout_sec: float = 45.0,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not os.path.isfile(self.launcher_path):
            raise ApiError(500, f"launcher not found: {self.launcher_path}")
        self.verify_aces_baseline()

        validated_ov = self._validate_config_patch(overrides or {})
        gen_meta: dict[str, Any] | None = None
        if not respawn_mode and mission_spec is not None:
            gen_meta = self.generate_mission(mission_spec)
            mission = gen_meta["path"]

        with self._lock:
            if self._active is not None:
                raise ApiError(409, f"match already running (session_id={self._active.session_id}, state={self._state})")

            eff = dict(self._config)
            eff.update(validated_ov)

            if respawn_mode and isinstance(official_mission, dict) and official_mission.get("mis_file"):
                mis_file = str(official_mission["mis_file"]).strip()
                mmeta = {
                    "filename": mis_file,
                    "path": "",
                    "type": str(official_mission.get("type") or "domination"),
                    "level": str(official_mission.get("level") or "levels/avg_poland.bin"),
                    "environment": str(official_mission.get("environment") or "Day"),
                    "weather": str(official_mission.get("weather") or "clear"),
                    "name": str(official_mission.get("name") or ""),
                    "loc_name": str(official_mission.get("loc_name") or ""),
                    "difficulty": str(official_mission.get("difficulty") or "realistic"),
                    "time_limit": int(official_mission.get("time_limit") or 25),
                    "score_limit": int(official_mission.get("score_limit") or 16000),
                    "econ_url": str(official_mission.get("econ_url") or "").strip(),
                }
            else:
                target_mission = mission
                if not target_mission:
                    if eff["rotation"]:
                        target_mission = eff["rotation"][self._rotation_index % len(eff["rotation"])]
                    else:
                        raise ApiError(400, "mission is required when rotation is empty")
                mmeta = self.resolve_mission(target_mission)

            if not self._wait_port_free(eff["port"], eff["bind_ip"], timeout_sec=3.0):
                raise ApiError(409, f"UDP port {eff['bind_ip']}:{eff['port']} is already in use")

            if session_id is not None:
                sid = int(session_id)
                if not (1 <= sid <= (1 << 62)):
                    raise ApiError(400, f"session_id out of range: {session_id!r}")
                self._config["next_session_id"] = max(int(self._config["next_session_id"]), sid + 1)
            else:
                sid = int(self._config["next_session_id"])
                self._config["next_session_id"] = sid + 1
            if "rotation" in validated_ov:
                self._rotation_index = 0
            rot = list(eff["rotation"])
            if rot and mmeta["filename"] in rot:
                rot_idx = rot.index(mmeta["filename"])
            else:
                rot_idx = self._rotation_index

            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            rt_dir = os.path.join(self.runs_root, f"match-{ts}-s{sid}", "host")
            os.makedirs(rt_dir, exist_ok=True)

            mission_arg = mmeta["filename"] if (respawn_mode and not mmeta["path"]) else mmeta["path"]
            cmd = [
                self.launcher_path,
                "--aces", self.aces_path,
                "--role", "host",
                "--runtime", rt_dir,
                "--mission-file", mission_arg,
                "--mission-type", mmeta.get("type") or "domination",
                "--environment", mmeta.get("environment") or "Day",
                "--weather", mmeta.get("weather") or "clear",
                "--bind-ip", eff["bind_ip"],
                "--port", str(eff["port"]),
                "--session-id", str(sid),
                "--max-players", str(eff["max_players"]),
                "--tick-hz", str(eff["tick_hz"]),
                "--disconnect-cleanup-sec", str(eff["disconnect_cleanup_sec"]),
                "--exit-on-settle-sec", str(eff["exit_on_settle_sec"]),
                "--metrics-interval-sec", str(eff["metrics_interval_sec"]),
                "--timeout-sec", "0",
                "--exit-mode", "graceful",
            ]
            if respawn_mode:
                cmd += [
                    "--respawn-mode",
                    "--difficulty", mmeta.get("difficulty") or "realistic",
                    "--time-limit", str(mmeta.get("time_limit") or 25),
                    "--score-limit", str(mmeta.get("score_limit") or 16000),
                ]
                if mmeta.get("name"):
                    cmd += ["--mission-name", mmeta["name"]]
                if mmeta.get("loc_name"):
                    cmd += ["--loc-name", mmeta["loc_name"]]
                if mmeta.get("econ_url"):
                    cmd += ["--econ-url", mmeta["econ_url"]]
            if mmeta.get("level"):
                cmd += ["--level", mmeta["level"]]
            if eff["room_key"]:
                cmd += ["--key", eff["room_key"]]

            out_fh = open(os.path.join(rt_dir, "stdout.txt"), "wb")
            err_fh = open(os.path.join(rt_dir, "stderr.txt"), "wb")
            try:
                proc = subprocess.Popen(cmd, stdout=out_fh, stderr=err_fh)
            except OSError as exc:
                out_fh.close()
                err_fh.close()
                raise ApiError(500, f"failed to launch host: {exc}")

            active = ActiveMatch(
                session_id=sid,
                mission_filename=mmeta["filename"],
                mission_path=mmeta["path"],
                runtime_dir=rt_dir,
                bind_ip=eff["bind_ip"],
                port=int(eff["port"]),
                room_key=eff["room_key"],
                max_players=int(eff["max_players"]),
                tick_hz=int(eff["tick_hz"]),
                disconnect_cleanup_sec=int(eff["disconnect_cleanup_sec"]),
                exit_on_settle_sec=int(eff["exit_on_settle_sec"]),
                metrics_interval_sec=int(eff["metrics_interval_sec"]),
                auto_rotate=bool(eff["auto_rotate"]),
                rotation=rot,
                rotation_index=rot_idx,
                started_at_utc=_utc_now(),
                started_mono=time.monotonic(),
                proc=proc,
                stdout_fh=out_fh,
                stderr_fh=err_fh,
                state="STARTING",
            )
            self._active = active
            self._state = "STARTING"
            self._last_error = ""
            LOG.info("Started match session_id=%d mission=%s addr=%s:%d", sid, mmeta["filename"], active.bind_ip, active.port)

        if wait_ready:
            deadline = time.monotonic() + float(wait_ready_timeout_sec)
            while time.monotonic() < deadline:
                with self._lock:
                    cur = self._active
                    if cur is None or cur.session_id != sid:
                        raise ApiError(500, f"match session_id={sid} exited before becoming ready: {self._last_error}")
                    if cur.proc.poll() is not None:
                        self._finalize_active_locked(cur, allow_rotate=False)
                        raise ApiError(500, f"match session_id={sid} exited prematurely during startup")
                    self._refresh_active_locked(cur)
                    if self._state in ("RUNNING", "SETTLING"):
                        break
                time.sleep(0.25)
            else:
                with self._lock:
                    if self._active is not None and self._active.session_id == sid:
                        self._last_error = f"wait_ready timed out after {wait_ready_timeout_sec}s"
                raise ApiError(504, f"match session_id={sid} did not reach mp_state=7 within {wait_ready_timeout_sec}s")

        return self.get_status()

    def stop_match(self, *, force: bool = False, wait_sec: float = 12.0) -> dict[str, Any]:
        with self._lock:
            active = self._active
            if active is None:
                return {"ok": True, "state": self._state, "already_stopped": True, "archived": None}
            active.manual_stop = True
            self._state = "STOPPING"
            rt_dir = active.runtime_dir
            pid = active.proc.pid
            port = active.port
            bind_ip = active.bind_ip

        if not force:
            stop_flag = os.path.join(rt_dir, "graceful_stop.flag")
            try:
                _atomic_write_text(stop_flag, "stop\n")
            except OSError:
                pass
            deadline = time.monotonic() + float(wait_sec)
            while time.monotonic() < deadline:
                if active.proc.poll() is not None:
                    break
                time.sleep(0.2)

        if active.proc.poll() is None:
            LOG.warning("Force terminating launcher PID=%d tree (force=%s)", pid, force)
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
            except (OSError, subprocess.SubprocessError):
                try:
                    active.proc.kill()
                except OSError:
                    pass
            try:
                active.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

        port_released = self._wait_port_free(port, bind_ip, timeout_sec=5.0)
        with self._lock:
            archived = self._finalize_active_locked(active, allow_rotate=False)
            if not port_released:
                self._last_error = f"UDP port {bind_ip}:{port} still reported in use after stop"
        return {"ok": port_released, "state": self._state, "port_released": port_released, "archived": archived}

    def switch_mission(
        self,
        mission: str | None = None,
        *,
        mission_spec: dict[str, Any] | None = None,
        wait_ready: bool = True,
        wait_ready_timeout_sec: float = 45.0,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # Validate mission/spec & overrides BEFORE stopping an active match.
        if overrides:
            self._validate_config_patch(overrides)
        gen_meta: dict[str, Any] | None = None
        if mission_spec is not None:
            gen_meta = self.generate_mission(mission_spec)
            target_path = gen_meta["path"]
        else:
            meta = self.resolve_mission(mission)
            target_path = meta["path"]
        stop_result = self.stop_match()
        status = self.start_match(
            mission=target_path,
            wait_ready=wait_ready,
            wait_ready_timeout_sec=wait_ready_timeout_sec,
            overrides=overrides,
        )
        status["previous_match"] = stop_result.get("archived")
        if gen_meta is not None:
            status["generated_mission"] = gen_meta
        return status

    def kick_player(self, *, pid: int | None = None, uid: int | None = None) -> dict[str, Any]:
        if pid is None and uid is None:
            raise ApiError(400, "pid or uid is required")
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            if active is None or self._state not in ("RUNNING", "SETTLING"):
                raise ApiError(409, f"no running match to kick from (state={self._state})")
            players = (active.last_live_state or {}).get("players", [])
            matched = None
            for p in players:
                if not p.get("active"):
                    continue
                if pid is not None and int(p.get("pid", -1)) == int(pid):
                    matched = p
                    break
                if uid is not None and int(p.get("uid", -1)) == int(uid):
                    matched = p
                    break
            if matched is None:
                raise ApiError(404, f"active player not found (pid={pid}, uid={uid})")
            cmd_line = f"kick_uid {int(matched['uid'])}\n" if uid is not None else f"kick_pid {int(matched['pid'])}\n"
            cmd_path = os.path.join(active.runtime_dir, "control.cmd")
            try:
                _atomic_write_text(cmd_path, cmd_line)
            except OSError as exc:
                raise ApiError(500, f"failed to write control.cmd: {exc}")
            return {
                "ok": True,
                "session_id": active.session_id,
                "target_pid": int(matched["pid"]),
                "target_uid": int(matched["uid"]),
                "command": cmd_line.strip(),
            }

    def settle_match(self, *, winner_team: int = 1) -> dict[str, Any]:
        wt = int(winner_team)
        if wt not in (1, 2):
            raise ApiError(400, "winner_team must be 1 or 2")
        with self._lock:
            active = self._active
            self._refresh_active_locked(active)
            if active is None or self._state not in ("RUNNING", "SETTLING"):
                raise ApiError(409, f"no running match to settle (state={self._state})")
            cmd_line = f"settle {wt}\n"
            cmd_path = os.path.join(active.runtime_dir, "control.cmd")
            try:
                _atomic_write_text(cmd_path, cmd_line)
            except OSError as exc:
                raise ApiError(500, f"failed to write control.cmd: {exc}")
            return {
                "ok": True,
                "session_id": active.session_id,
                "winner_team": wt,
                "command": cmd_line.strip(),
            }

    # -- supervisor & archiving --------------------------------------------
    def _refresh_active_locked(self, active: ActiveMatch | None) -> None:
        if active is None or active.closed:
            return
        live_path = os.path.join(active.runtime_dir, "live_state.json")
        live = _read_json_file(live_path)
        if live is not None:
            active.last_live_state = live
        metrics_path = os.path.join(active.runtime_dir, "metrics.jsonl")
        tail = _read_tail_jsonl(metrics_path, 1)
        if tail:
            active.last_metrics = tail[-1]
        if self._state in ("STARTING", "RUNNING") and active.last_live_state:
            mp_st = active.last_live_state.get("mp_state", -1)
            settle_st = active.last_live_state.get("settled_mission_status", 0)
            if settle_st in (2, 3):
                self._state = "SETTLING"
                active.state = "SETTLING"
            elif mp_st == 7 and self._state == "STARTING":
                self._state = "RUNNING"
                active.state = "RUNNING"

    def _parse_launcher_exit_code(self, rt_dir: str, proc_rc: int | None) -> int | None:
        stdout_path = os.path.join(rt_dir, "stdout.txt")
        try:
            with open(stdout_path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
            m = _FINISHED_EXIT_RE.search(text)
            if m:
                return int(m.group(1), 16)
        except OSError:
            pass
        return proc_rc

    def _finalize_active_locked(self, active: ActiveMatch, *, allow_rotate: bool) -> dict[str, Any]:
        if active.closed:
            return {}
        active.closed = True
        try:
            active.stdout_fh.close()
        except OSError:
            pass
        try:
            active.stderr_fh.close()
        except OSError:
            pass
        proc_rc = active.proc.poll()
        aces_exit_code = self._parse_launcher_exit_code(active.runtime_dir, proc_rc)
        report = _read_json_file(os.path.join(active.runtime_dir, "a1-probe-report.json")) or {}
        ms = report.get("milestones", {})
        live = active.last_live_state or {}

        record: dict[str, Any] = {
            "session_id": active.session_id,
            "mission": active.mission_filename,
            "runtime_dir": active.runtime_dir,
            "bind_ip": active.bind_ip,
            "port": active.port,
            "started_at_utc": active.started_at_utc,
            "ended_at_utc": _utc_now(),
            "duration_sec": round(time.monotonic() - active.started_mono, 2),
            "manual_stop": active.manual_stop,
            "launcher_exit_code": proc_rc,
            "exit_code": aces_exit_code,
            "exception_count": ms.get("exception_count", live.get("exception_count", 0)),
            "settled_mission_status": ms.get("settled_mission_status", live.get("settled_mission_status", 0)),
            "settled_auto_exit": ms.get("settled_auto_exit", live.get("settled_auto_exit", 0)),
            "team1_tickets": ms.get("team1_tickets", live.get("team1_tickets", -1)),
            "team2_tickets": ms.get("team2_tickets", live.get("team2_tickets", -1)),
            "mp_result_broadcasts": ms.get("mp_result_broadcasts", live.get("mp_result_broadcasts", 0)),
            "mp_result_team1_win": ms.get("mp_result_team1_win", live.get("mp_result_team1_win", -1)),
            "mp_result_team2_win": ms.get("mp_result_team2_win", live.get("mp_result_team2_win", -1)),
            "kicks_issued": ms.get("kicks_issued", live.get("kicks_issued", 0)),
            "disconnect_cleanups": ms.get("disconnect_cleanups", live.get("disconnect_cleanups", 0)),
            "players": list(live.get("players") or []),
            "tracked_units": list(report.get("tracked_units") or []),
        }
        self._history.appendleft(record)
        if self._active is active:
            self._active = None
            self._state = "IDLE"

        should_rotate = (
            allow_rotate
            and not self._shutdown_called
            and active.auto_rotate
            and not active.manual_stop
            and len(active.rotation) > 0
            and record["settled_auto_exit"] == 1
            and record["exit_code"] == 0
            and record["exception_count"] == 0
        )
        if should_rotate:
            next_idx = (active.rotation_index + 1) % len(active.rotation)
            next_mission = active.rotation[next_idx]
            self._rotation_index = next_idx
            self._pending_rotate = {
                "mission": next_mission,
                "port": active.port,
                "bind_ip": active.bind_ip,
                "overrides": {
                    "bind_ip": active.bind_ip,
                    "port": active.port,
                    "room_key": active.room_key,
                    "max_players": active.max_players,
                    "tick_hz": active.tick_hz,
                    "disconnect_cleanup_sec": active.disconnect_cleanup_sec,
                    "exit_on_settle_sec": active.exit_on_settle_sec,
                    "metrics_interval_sec": active.metrics_interval_sec,
                    "auto_rotate": True,
                    "rotation": list(active.rotation),
                },
            }
            LOG.info("Scheduled auto-rotation to %s (idx=%d)", next_mission, next_idx)
        return record

    def _supervisor_loop(self) -> None:
        while not self._stop_event.wait(0.5):
            pending: dict[str, Any] | None = None
            settled_snap: dict[str, Any] | None = None
            finalized_rec: dict[str, Any] | None = None
            with self._lock:
                cur = self._active
                if cur is not None:
                    self._refresh_active_locked(cur)
                    live = cur.last_live_state or {}
                    settle_st = int(live.get("settled_mission_status") or 0)
                    if settle_st in (2, 3) and not cur.settle_notified:
                        cur.settle_notified = True
                        settled_snap = {
                            "session_id": cur.session_id,
                            "mission": cur.mission_filename,
                            "runtime_dir": cur.runtime_dir,
                            "started_at_utc": cur.started_at_utc,
                            "duration_sec": round(time.monotonic() - cur.started_mono, 2),
                            "settled_mission_status": settle_st,
                            "team1_tickets": live.get("team1_tickets", -1),
                            "team2_tickets": live.get("team2_tickets", -1),
                            "mp_result_team1_win": live.get("mp_result_team1_win", -1),
                            "mp_result_team2_win": live.get("mp_result_team2_win", -1),
                            "players": list(live.get("players") or []),
                        }
                    if cur.proc.poll() is not None:
                        rec = self._finalize_active_locked(cur, allow_rotate=True)
                        finalized_rec = rec
                        LOG.info(
                            "Match session_id=%d ended (exit=%s, settled_auto_exit=%s, exc=%s)",
                            rec["session_id"], rec["exit_code"], rec["settled_auto_exit"], rec["exception_count"],
                        )
                if self._pending_rotate is not None and self._active is None and not self._shutdown_called:
                    pending = self._pending_rotate
                    self._pending_rotate = None
            if settled_snap is not None and self._on_match_settled is not None:
                try:
                    self._on_match_settled(settled_snap)
                except Exception as exc:
                    LOG.warning("on_match_settled callback error: %s", exc)
            if finalized_rec is not None and self._on_match_finalized is not None:
                try:
                    self._on_match_finalized(finalized_rec)
                except Exception as exc:
                    LOG.warning("on_match_finalized callback error: %s", exc)
            if pending is not None:
                self._wait_port_free(pending["port"], pending["bind_ip"], timeout_sec=5.0)
                try:
                    self.start_match(
                        mission=pending["mission"],
                        wait_ready=False,
                        overrides=pending["overrides"],
                    )
                except ApiError as exc:
                    with self._lock:
                        self._last_error = f"auto_rotate failed: {exc.message}"
                    LOG.error("Auto-rotate failed: %s", exc.message)

    def shutdown(self) -> None:
        self._shutdown_called = True
        self._stop_event.set()
        try:
            self.stop_match(wait_sec=10.0)
        except Exception as exc:
            LOG.warning("Error stopping match during shutdown: %s", exc)
        if self._supervisor.is_alive():
            self._supervisor.join(timeout=3.0)
