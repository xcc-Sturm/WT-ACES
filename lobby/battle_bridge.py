"""Bridge connecting WT 2.61 mrooms custom rooms to native headless Dagor Host."""
from __future__ import annotations

import copy
import logging
import re
import secrets
import threading
from pathlib import Path
from typing import Any

from control.manager import ApiError, MatchManager
from control.mission_gen import AssetCatalog, MissionSpecError

LOG = logging.getLogger("lobby.battle_bridge")
REPO_ROOT = Path(__file__).resolve().parent.parent

_MODE_SUFFIXES: tuple[tuple[str, str], ...] = (
    ("_bttl", "battle"),
    ("_battle", "battle"),
    ("_conq1", "skirmish"),
    ("_conq2", "skirmish"),
    ("_conq3", "skirmish"),
    ("_conq", "skirmish"),
    ("_skirmish", "skirmish"),
    ("_ndom", "domination"),
    ("_dom", "domination"),
    ("_bto", "domination"),
    ("_ctf", "domination"),
)

_NORM_PREFIX_RE = re.compile(r"^(?:levels/|missions/|avg_|air_)")
_NORM_EXT_RE = re.compile(r"\.(?:bin|blk)$")


def _extract_mission_candidates(mission_dict: dict[str, Any] | None) -> list[str]:
    if not isinstance(mission_dict, dict):
        return []
    raw_vals: list[str] = []
    for key in ("name", "url", "level", "missionName", "locName", "map"):
        v = mission_dict.get(key)
        if isinstance(v, str) and v.strip():
            raw_vals.append(v.strip())
    return raw_vals


def _normalize_map_token(raw: str) -> tuple[str, str | None]:
    s = raw.strip().lower().replace("\\", "/")
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s = _NORM_EXT_RE.sub("", s)
    s = _NORM_PREFIX_RE.sub("", s)
    detected_mode: str | None = None
    for suf, mode in _MODE_SUFFIXES:
        if s.endswith(suf):
            s = s[: -len(suf)]
            detected_mode = mode
            break
    s = re.sub(r"[^a-z0-9_]+", "_", s).strip("_")
    return s, detected_mode


def resolve_room_map(
    mission_dict: dict[str, Any] | None,
    catalog: AssetCatalog,
    *,
    default_map_id: str = "poland",
) -> dict[str, Any]:
    """Resolve a WT custom-room ``public.mission`` dict to a verified ``maps.json`` entry."""
    maps = catalog.list_maps()
    by_id: dict[str, dict[str, Any]] = {m["id"].lower(): m for m in maps}
    by_level_stem: dict[str, dict[str, Any]] = {}
    for m in maps:
        norm_lvl, _ = _normalize_map_token(m.get("level", ""))
        if norm_lvl:
            by_level_stem[norm_lvl] = m

    candidates = _extract_mission_candidates(mission_dict)
    explicit_mode: str | None = None
    if isinstance(mission_dict, dict):
        rmode = str(mission_dict.get("mode") or mission_dict.get("gameMode") or "").strip().lower()
        if rmode in ("domination", "battle", "skirmish"):
            explicit_mode = rmode

    detected_mode: str | None = explicit_mode

    # 1. Exact ID or level-stem match
    for raw in candidates:
        low = raw.lower()
        if low in by_id:
            m = by_id[low]
            return {
                "map_id": m["id"],
                "mode": detected_mode or m.get("default_mode") or "domination",
                "level": m.get("level", ""),
                "source_mission": m.get("source_mission", ""),
                "matched_from": raw,
                "fallback": False,
            }
        norm, smode = _normalize_map_token(raw)
        if smode and detected_mode is None:
            detected_mode = smode
        if norm in by_id:
            m = by_id[norm]
            return {
                "map_id": m["id"],
                "mode": detected_mode or m.get("default_mode") or "domination",
                "level": m.get("level", ""),
                "source_mission": m.get("source_mission", ""),
                "matched_from": raw,
                "fallback": False,
            }
        if norm in by_level_stem:
            m = by_level_stem[norm]
            return {
                "map_id": m["id"],
                "mode": detected_mode or m.get("default_mode") or "domination",
                "level": m.get("level", ""),
                "source_mission": m.get("source_mission", ""),
                "matched_from": raw,
                "fallback": False,
            }

    # 2. Longest substring match against map id or level basename
    best_match: dict[str, Any] | None = None
    best_len = 0
    best_raw = ""
    for raw in candidates:
        norm, smode = _normalize_map_token(raw)
        if smode and detected_mode is None:
            detected_mode = smode
        for key, m in list(by_id.items()) + list(by_level_stem.items()):
            if len(key) >= 4 and (key in norm or (len(norm) >= 4 and norm in key)):
                if len(key) > best_len:
                    best_match = m
                    best_len = len(key)
                    best_raw = raw
    if best_match is not None:
        return {
            "map_id": best_match["id"],
            "mode": detected_mode or best_match.get("default_mode") or "domination",
            "level": best_match.get("level", ""),
            "source_mission": best_match.get("source_mission", ""),
            "matched_from": best_raw,
            "fallback": False,
        }

    # 3. Safe fallback
    fb = by_id.get(default_map_id.lower()) or (maps[0] if maps else {"id": default_map_id})
    return {
        "map_id": fb["id"],
        "mode": detected_mode or fb.get("default_mode") or "domination",
        "level": fb.get("level", ""),
        "source_mission": fb.get("source_mission", ""),
        "matched_from": candidates[0] if candidates else "",
        "fallback": True,
    }


def resolve_room_vehicles(
    room_snapshot: dict[str, Any],
    catalog: AssetCatalog,
) -> tuple[list[str], list[str]]:
    """Extract team 1 / team 2 ground vehicle lists from room member ``selAirs``."""
    t1: list[str] = []
    t2: list[str] = []
    for member in room_snapshot.get("humans") or []:
        country = str(member.get("country") or "").strip()
        sel_airs = member.get("selAirs")
        raw_unit = ""
        if isinstance(sel_airs, dict) and country:
            raw_unit = str(sel_airs.get(country) or "").strip()
        if not raw_unit and isinstance(sel_airs, dict):
            for v in sel_airs.values():
                if isinstance(v, str) and v.strip():
                    raw_unit = v.strip()
                    break
        if not raw_unit:
            continue
        try:
            canon = catalog.resolve_vehicle(raw_unit)
        except MissionSpecError:
            continue
        team = int(member.get("team") or 1)
        if team == 2:
            if canon not in t2:
                t2.append(canon)
        else:
            if canon not in t1:
                t1.append(canon)

    presets = catalog.list_presets()
    duel = presets.get("poland_duel") or {}
    if not t1:
        t1 = [duel.get("team1_vehicle", "germ_pzkpfw_v_ausf_d_panther")]
    if not t2:
        t2 = [duel.get("team2_vehicle", "germ_pzkpfw_iv_ausf_h")]
    return t1, t2


class LobbyBattleBridge:
    """Manages launching/stopping a native headless Dagor Host for active custom rooms."""

    def __init__(
        self,
        *,
        battle_bind_ip: str = "127.0.0.1",
        battle_advertise_ip: str = "127.0.0.1",
        battle_port: int = 20010,
        respawn_mode: bool = True,
        econ_url: str = "",
        aces_path: str = "",
        runs_root: Path | None = None,
        manager: MatchManager | None = None,
        account_store: Any = None,
        on_settlement_recorded: Any = None,
        on_session_ended: Any = None,
    ) -> None:
        self.battle_bind_ip = battle_bind_ip
        self.battle_advertise_ip = battle_advertise_ip
        self.battle_port = int(battle_port)
        self.respawn_mode = bool(respawn_mode)
        self.econ_url = str(econ_url or "").strip()
        self.runs_root = Path(runs_root) if runs_root else (REPO_ROOT / "runtime" / "lobby" / "battle-runs")
        self.runs_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._account_store = account_store
        self._on_settlement_recorded = on_settlement_recorded
        self._on_session_ended = on_session_ended
        mgr_kwargs: dict[str, Any] = {
            "runs_root": str(self.runs_root),
            "bind_ip": self.battle_bind_ip,
            "port": self.battle_port,
            "on_match_settled": self._handle_match_settled,
            "on_match_finalized": self._handle_match_finalized,
        }
        if str(aces_path or "").strip():
            mgr_kwargs["aces_path"] = str(aces_path).strip()
        self._manager = manager or MatchManager(**mgr_kwargs)
        self._active_room_id: int | None = None
        self._active_meta: dict[str, Any] | None = None
        self._launching_room_id: int | None = None
        self._launching_meta: dict[str, Any] | None = None
        self._meta_by_session: dict[int, dict[str, Any]] = {}

    @property
    def manager(self) -> MatchManager:
        return self._manager

    def launch_for_room_async(
        self,
        room_id: int,
        room_snapshot: dict[str, Any],
        *,
        on_ready: Any = None,
        on_failed: Any = None,
    ) -> dict[str, Any]:
        """Queue asynchronous Dagor Host launch and return session metadata immediately."""
        rid = int(room_id)
        with self._lock:
            if self._launching_room_id == rid and self._launching_meta is not None:
                return dict(self._launching_meta)
            room_key = secrets.token_hex(8)
            session_id = (rid << 20) | (secrets.randbelow((1 << 20) - 1) + 1)
            pending_meta: dict[str, Any] = {
                "room_id": rid,
                "session_id": session_id,
                "room_key": room_key,
                "server_urls": [],
                "defer_host_ready": True,
            }
            self._launching_room_id = rid
            self._launching_meta = dict(pending_meta)

        snapshot_copy = copy.deepcopy(room_snapshot)

        def _worker() -> None:
            try:
                meta = self.launch_for_room(
                    rid,
                    snapshot_copy,
                    session_id_override=session_id,
                    room_key_override=room_key,
                )
            except Exception as exc:
                with self._lock:
                    if (
                        self._launching_meta is not None
                        and int(self._launching_meta.get("session_id") or 0) == session_id
                    ):
                        self._launching_room_id = None
                        self._launching_meta = None
                if on_failed is not None:
                    try:
                        on_failed(rid, session_id, exc)
                    except Exception:
                        LOG.exception("on_failed callback error for room=%s sid=%s", rid, session_id)
                return
            with self._lock:
                if (
                    self._launching_meta is not None
                    and int(self._launching_meta.get("session_id") or 0) == session_id
                ):
                    self._launching_room_id = None
                    self._launching_meta = None
            if on_ready is not None:
                try:
                    on_ready(rid, meta)
                except Exception:
                    LOG.exception("on_ready callback error for room=%s sid=%s", rid, session_id)

        threading.Thread(
            target=_worker,
            name=f"battle-launch-{rid}",
            daemon=True,
        ).start()
        return pending_meta

    def launch_for_room(
        self,
        room_id: int,
        room_snapshot: dict[str, Any],
        *,
        session_id_override: int | None = None,
        room_key_override: str | None = None,
    ) -> dict[str, Any]:
        """Generate a zero-AI mission .blk and start headless Dagor Host for ``room_id``."""
        with self._lock:
            # Stop any previously running battle host so UDP port is clean.
            cur_status = self._manager.get_status()
            if cur_status.get("state") in ("STARTING", "RUNNING", "SETTLING"):
                LOG.info("Stopping previous battle host (room=%s) before launching room=%s", self._active_room_id, room_id)
                self._manager.stop_match(wait_sec=12.0)
                self._active_room_id = None
                self._active_meta = None

            pub = room_snapshot.get("public") or {}
            mission_dict = pub.get("mission") if isinstance(pub.get("mission"), dict) else None
            map_info = resolve_room_map(mission_dict, self._manager.catalog)
            t1_vehicles, t2_vehicles = resolve_room_vehicles(room_snapshot, self._manager.catalog)

            room_size = int(room_snapshot.get("size") or 16)
            max_players = max(2, min(32, room_size))
            slots_per_team = max(4, min(16, max_players // 2))
            time_limit_min = int(pub.get("timeLimit") or 15)
            time_limit_min = max(1, min(180, time_limit_min))

            # 16 ASCII hex chars matches uint8_t g_room_key[16] in wt_aces_headless.cpp.
            room_key = str(room_key_override) if room_key_override else secrets.token_hex(8)
            session_id = (
                int(session_id_override)
                if session_id_override is not None
                else ((int(room_id) << 20) | (secrets.randbelow((1 << 20) - 1) + 1))
            )

            env_val = str(pub.get("environment") or "Day") if str(pub.get("environment") or "") in ("Day", "Morning", "Evening", "Noon") else "Day"
            use_respawn = self.respawn_mode and bool(map_info.get("source_mission"))

            try:
                if use_respawn:
                    raw_url = str((mission_dict or {}).get("url") or "").strip().replace("\\", "/")
                    mis_file = raw_url if raw_url.lower().startswith("gamedata/missions/") and raw_url.lower().endswith(".blk") else str(map_info["source_mission"])
                    mode_suf = {"domination": "_Dom", "battle": "_Bttl", "skirmish": "_Conq"}.get(map_info["mode"], "_Dom")
                    official_mis = {
                        "name": f"{map_info['map_id']}{mode_suf}",
                        "loc_name": f"missions/{mode_suf};{map_info['map_id']}/name",
                        "mis_file": mis_file,
                        "level": str(map_info.get("level") or "levels/avg_poland.bin"),
                        "type": map_info["mode"],
                        "difficulty": str((mission_dict or {}).get("difficulty") or "realistic"),
                        "environment": env_val,
                        "weather": "clear",
                        "time_limit": time_limit_min,
                        "score_limit": int((mission_dict or {}).get("scoreLimit") or 16000),
                        "econ_url": self.econ_url,
                    }
                    status = self._manager.start_match(
                        respawn_mode=True,
                        official_mission=official_mis,
                        session_id=session_id,
                        wait_ready=True,
                        wait_ready_timeout_sec=45.0,
                        overrides={
                            "bind_ip": self.battle_bind_ip,
                            "port": self.battle_port,
                            "room_key": room_key,
                            "max_players": max_players,
                            "auto_rotate": False,
                            "exit_on_settle_sec": 15,
                            "disconnect_cleanup_sec": 15,
                        },
                    )
                else:
                    mission_spec = {
                        "map_id": map_info["map_id"],
                        "mode": map_info["mode"],
                        "slots_per_team": slots_per_team,
                        "team1_vehicle": t1_vehicles,
                        "team2_vehicle": t2_vehicles,
                        "environment": env_val,
                        "weather": "clear",
                        "time_limit_min": time_limit_min,
                    }
                    status = self._manager.start_match(
                        mission_spec=mission_spec,
                        session_id=session_id,
                        wait_ready=True,
                        wait_ready_timeout_sec=45.0,
                        overrides={
                            "bind_ip": self.battle_bind_ip,
                            "port": self.battle_port,
                            "room_key": room_key,
                            "max_players": max_players,
                            "auto_rotate": False,
                            "exit_on_settle_sec": 15,
                            "disconnect_cleanup_sec": 15,
                        },
                    )
            except (ApiError, MissionSpecError) as exc:
                raise RuntimeError(f"Failed to start Dagor Host for room {room_id}: {exc}") from exc

            active_match = status.get("active_match") or {}
            server_url = f"{self.battle_advertise_ip}:{self.battle_port}"
            meta = {
                "room_id": int(room_id),
                "session_id": session_id,
                "room_key": room_key,
                "room_key_len": len(room_key),
                "server_urls": [server_url],
                "map_id": map_info["map_id"],
                "mode": map_info["mode"],
                "respawn_mode": use_respawn,
                "map_fallback": bool(map_info["fallback"]),
                "matched_from": map_info["matched_from"],
                "team1_vehicles": t1_vehicles,
                "team2_vehicles": t2_vehicles,
                "runtime_dir": active_match.get("runtime_dir", ""),
                "mission": active_match.get("mission", ""),
            }
            self._active_room_id = int(room_id)
            self._active_meta = meta
            self._meta_by_session[int(session_id)] = dict(meta)
            if len(self._meta_by_session) > 64:
                self._meta_by_session.pop(next(iter(self._meta_by_session)))
            return dict(meta)

    def set_session_ended_callback(self, callback: Any) -> None:
        with self._lock:
            self._on_session_ended = callback

    def settle_active_match(self, *, winner_team: int = 1) -> dict[str, Any]:
        with self._lock:
            return self._manager.settle_match(winner_team=winner_team)

    def _build_settlement_payload(
        self,
        meta: dict[str, Any] | None,
        snap: dict[str, Any],
        *,
        end_reason: str,
    ) -> dict[str, Any]:
        sid = int(snap.get("session_id") or (meta or {}).get("session_id") or 0)
        settled_status = int(snap.get("settled_mission_status") or 0)
        t1_win = int(snap.get("mp_result_team1_win", -1))
        t2_win = int(snap.get("mp_result_team2_win", -1))
        winner_team = 0
        if t1_win == 1 and t2_win == 0:
            winner_team = 1
        elif t2_win == 1 and t1_win == 0:
            winner_team = 2
        elif settled_status == 2:
            winner_team = 1
        elif settled_status == 3:
            winner_team = 2

        players = list(snap.get("players") or [])
        if not players and snap.get("tracked_units"):
            players = list(snap.get("tracked_units") or [])

        return {
            "session_id": sid,
            "room_id": int((meta or {}).get("room_id") or 0),
            "map_id": str((meta or {}).get("map_id") or ""),
            "mission": str(snap.get("mission") or (meta or {}).get("mission") or ""),
            "mode": str((meta or {}).get("mode") or ""),
            "winner_team": winner_team,
            "settled_status": settled_status,
            "team1_tickets": int(snap.get("team1_tickets") if snap.get("team1_tickets") is not None else -1),
            "team2_tickets": int(snap.get("team2_tickets") if snap.get("team2_tickets") is not None else -1),
            "duration_sec": float(snap.get("duration_sec") or 0.0),
            "end_reason": end_reason,
            "runtime_dir": str(snap.get("runtime_dir") or (meta or {}).get("runtime_dir") or ""),
            "started_at": str(snap.get("started_at_utc") or ""),
            "ended_at": str(snap.get("ended_at_utc") or ""),
            "players": players,
        }

    def _record_settlement_if_ready(self, snap: dict[str, Any], *, end_reason: str) -> dict[str, Any] | None:
        if self._account_store is None:
            return None
        sid = int(snap.get("session_id") or 0)
        if sid <= 0:
            return None
        with self._lock:
            meta = self._meta_by_session.get(sid) or self._active_meta
        payload = self._build_settlement_payload(meta, snap, end_reason=end_reason)
        if payload["settled_status"] not in (2, 3) and not payload["players"]:
            return None
        res = self._account_store.record_match_result(payload)
        if res.get("recorded"):
            LOG.info(
                "Recorded settlement session_id=%d room=%d map=%s winner_team=%d players=%d",
                sid,
                payload["room_id"],
                payload["map_id"],
                payload["winner_team"],
                len(res["match"].get("players") or []),
            )
            cb = self._on_settlement_recorded
            if cb is not None:
                try:
                    cb(res["match"])
                except Exception as exc:
                    LOG.warning("on_settlement_recorded callback error: %s", exc)
        return res

    def _handle_match_settled(self, snap: dict[str, Any]) -> None:
        try:
            self._record_settlement_if_ready(snap, end_reason="natural_settle")
        except Exception as exc:
            LOG.warning("Failed immediate settlement write-back: %s", exc)

    def _handle_match_finalized(self, record: dict[str, Any]) -> None:
        sid = int(record.get("session_id") or 0)
        settled_st = int(record.get("settled_mission_status") or 0)
        if settled_st in (2, 3):
            try:
                self._record_settlement_if_ready(record, end_reason="natural_settle")
            except Exception as exc:
                LOG.warning("Failed finalized settlement write-back: %s", exc)

        ended_room_id: int | None = None
        cb = None
        with self._lock:
            meta = self._meta_by_session.get(sid)
            if meta is not None:
                ended_room_id = int(meta.get("room_id") or 0) or None
            if self._active_meta is not None and int(self._active_meta.get("session_id") or 0) == sid:
                ended_room_id = self._active_room_id
                self._active_room_id = None
                self._active_meta = None
            cb = self._on_session_ended

        if ended_room_id is not None and cb is not None:
            try:
                cb(ended_room_id, record)
            except Exception as exc:
                LOG.warning("on_session_ended callback error: %s", exc)

    def stop_for_room(self, room_id: int | None = None) -> dict[str, Any]:
        with self._lock:
            if room_id is not None and self._active_room_id is not None and int(room_id) != self._active_room_id:
                return {"ok": True, "skipped": True, "reason": "different_room_active"}
            res = self._manager.stop_match(wait_sec=12.0)
            self._active_room_id = None
            self._active_meta = None
            return res

    def kick_player(self, *, pid: int | None = None, uid: int | None = None) -> dict[str, Any]:
        with self._lock:
            return self._manager.kick_player(pid=pid, uid=uid)

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            mgr_st = self._manager.get_status()
            active = mgr_st.get("active_match") or {}
            players: list[dict[str, Any]] = []
            try:
                pdata = self._manager.get_players()
                if isinstance(pdata, dict) and isinstance(pdata.get("players"), list):
                    players = pdata["players"]
                elif isinstance(pdata, list):
                    players = pdata
            except Exception:
                players = []
            meta = dict(self._active_meta) if self._active_meta else None
            if meta is not None:
                # Never leak full room_key casually on public status unless requested by room API
                safe_meta = {k: v for k, v in meta.items() if k != "room_key"}
            else:
                safe_meta = None
            return {
                "enabled": True,
                "battle_bind_ip": self.battle_bind_ip,
                "battle_advertise_ip": self.battle_advertise_ip,
                "battle_port": self.battle_port,
                "active_room_id": self._active_room_id,
                "active_meta": safe_meta,
                "manager_state": mgr_st.get("state"),
                "session_id": active.get("session_id"),
                "mission": active.get("mission"),
                "mission_time": active.get("mission_time", 0.0),
                "team1_tickets": active.get("team1_tickets"),
                "team2_tickets": active.get("team2_tickets"),
                "mp_state": active.get("mp_state", -1),
                "active_connected_clients": active.get("active_connected_clients", 0),
                "residual_world_units": active.get("residual_world_units", 0),
                "host_pid": active.get("host_aces_pid"),
                "launcher_pid": active.get("launcher_pid"),
                "exception_count": active.get("exception_count", 0),
                "runtime_dir": active.get("runtime_dir", ""),
                "players": players,
            }

    def shutdown(self) -> None:
        with self._lock:
            try:
                self._manager.shutdown()
            except Exception:
                pass
            self._active_room_id = None
            self._active_meta = None
