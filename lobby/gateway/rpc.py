"""Minimal RPC dispatcher for the local mgate gateway (B2/B3)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .rooms import RoomRegistry


@dataclass
class RpcState:
    """Per-session state used to answer client RPC calls after mlogin.login."""

    user_id: str = "150226579"
    nick: str = "LocalTester"
    cluster: str = "EU"
    host_ip: str = "127.0.0.1"
    chard_token: str | None = None
    rooms: RoomRegistry = field(default_factory=RoomRegistry)
    on_start_session: Callable[[int, dict], dict] | None = None
    on_room_closed: Callable[[int], None] | None = None
    current_room_id: int | None = None
    seen_methods: list[str] = field(default_factory=list)

    @property
    def user_id_int(self) -> int:
        try:
            return int(self.user_id)
        except (TypeError, ValueError):
            return 0


def make_rpc_response(name: str, req_id: int, data, error: int = 0) -> dict:
    return {
        "type": 50,
        "id": req_id,
        "error": error,
        "data": {"name": name, "data": data},
    }


def make_notification(name: str, data) -> dict:
    return {
        "type": 49,
        "data": {"name": name, "data": data},
    }


def make_online_info_notification(
    *,
    rooms_total: int = 1,
    players_total: int = 1,
    utc_time: int | None = None,
) -> dict:
    """Build the periodic ``mlogin.update_online_info`` keepalive notification."""
    return make_notification(
        "mlogin.update_online_info",
        {
            "online_stats": {
                "rooms_total": rooms_total,
                "players_total": players_total,
            },
            "utc_time": int(time.time()) if utc_time is None else int(utc_time),
        },
    )


def _room_id_from_params(params: dict | None, state: RpcState) -> int | None:
    if isinstance(params, dict) and params.get("roomId") is not None:
        try:
            return int(params["roomId"])
        except (TypeError, ValueError):
            return None
    return state.current_room_id


def _handle_mrooms(
    name: str,
    req_id: int,
    params: dict | None,
    state: RpcState,
) -> tuple[dict, list[tuple[list[int], dict]]]:
    p = params if isinstance(params, dict) else {}
    notifications: list[tuple[list[int], dict]] = []

    if name == "mrooms.fetch_rooms_digest2":
        digest = state.rooms.fetch_digest(
            group=p.get("group"),
            cursor=int(p.get("cursor", 0) or 0),
            count=int(p.get("count", 100) or 100),
        )
        return make_rpc_response(name, req_id, {"digest": digest}), notifications

    if name == "mrooms.create_room":
        room = state.rooms.create_room(
            state.user_id_int,
            state.nick,
            size=int(p.get("size", 64) or 64),
            cluster=state.cluster,
            group=str(p.get("group") or "custom-lobby"),
            password=str(p.get("password") or ""),
            public=p.get("public"),
            private=p.get("private"),
        )
        state.current_room_id = room["roomId"]
        return make_rpc_response(name, req_id, room), notifications

    if name == "mrooms.join_room":
        room_id = _room_id_from_params(p, state)
        if room_id is None:
            return make_rpc_response(name, req_id, None, error=-1), notifications
        err, room, existing_ids, member_dict = state.rooms.join_room(
            room_id,
            state.user_id_int,
            state.nick,
            password=str(p.get("password") or ""),
        )
        if err != 0:
            return make_rpc_response(name, req_id, None, error=err), notifications
        state.current_room_id = room_id
        if existing_ids and member_dict is not None:
            joined_payload = dict(member_dict)
            joined_payload["roomId"] = room_id
            notifications.append((existing_ids, make_notification("mrooms.on_room_member_joined", joined_payload)))
        return make_rpc_response(name, req_id, room), notifications

    if name == "mrooms.leave_room":
        room_id = _room_id_from_params(p, state)
        if room_id is not None:
            note_payload, recipients = state.rooms.leave_room(room_id, state.user_id_int)
            if note_payload is not None and recipients:
                notifications.append((recipients, make_notification("mrooms.on_room_member_leaved", note_payload)))
            if not state.rooms.has_room(room_id) and state.on_room_closed is not None:
                try:
                    state.on_room_closed(room_id)
                except Exception:
                    pass
        if state.current_room_id == room_id:
            state.current_room_id = None
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.destroy_room":
        room_id = _room_id_from_params(p, state)
        if room_id is not None:
            recipients = state.rooms.destroy_room(room_id)
            if recipients:
                notifications.append((recipients, make_notification("mrooms.on_room_destroyed", {"roomId": room_id})))
            if state.on_room_closed is not None:
                try:
                    state.on_room_closed(room_id)
                except Exception:
                    pass
        if state.current_room_id == room_id:
            state.current_room_id = None
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.set_attributes":
        room_id = _room_id_from_params(p, state)
        if room_id is None:
            return make_rpc_response(name, req_id, {}), notifications
        note_payload, recipients = state.rooms.set_attributes(
            room_id,
            public=p.get("public"),
            private=p.get("private"),
        )
        if note_payload is not None and recipients:
            others = [uid for uid in recipients if uid != state.user_id_int]
            if others:
                notifications.append((others, make_notification("mrooms.on_room_attributes_changed", note_payload)))
        return make_rpc_response(name, req_id, {"roomId": room_id}), notifications

    if name == "mrooms.set_member_attributes":
        room_id = _room_id_from_params(p, state)
        if room_id is None:
            return make_rpc_response(name, req_id, {}), notifications
        note_payload, recipients = state.rooms.set_member_attributes(
            room_id,
            state.user_id_int,
            public=p.get("public"),
            private=p.get("private"),
        )
        if note_payload is not None and recipients:
            notifications.append((recipients, make_notification("mrooms.on_room_member_attributes_changed", note_payload)))
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.set_ready_state":
        room_id = _room_id_from_params(p, state)
        if room_id is not None:
            note_payload, recipients = state.rooms.set_ready_state(
                room_id, state.user_id_int, bool(p.get("state", False))
            )
            if note_payload is not None and recipients:
                notifications.append((recipients, make_notification("mrooms.on_room_member_attributes_changed", note_payload)))
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.set_password":
        room_id = _room_id_from_params(p, state)
        if room_id is not None:
            note_payload, recipients = state.rooms.set_password(room_id, str(p.get("password") or ""))
            if note_payload is not None and recipients:
                others = [uid for uid in recipients if uid != state.user_id_int]
                if others:
                    notifications.append((others, make_notification("mrooms.on_room_attributes_changed", note_payload)))
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.kick_from_room":
        room_id = _room_id_from_params(p, state)
        if room_id is not None and p.get("memberId") is not None:
            note_payload, recipients = state.rooms.kick_member(room_id, int(p["memberId"]))
            if note_payload is not None and recipients:
                notifications.append((recipients, make_notification("mrooms.on_room_member_kicked", note_payload)))
        return make_rpc_response(name, req_id, {}), notifications

    if name == "mrooms.start_session":
        room_id = _room_id_from_params(p, state)
        if room_id is None:
            return make_rpc_response(name, req_id, None, error=-1), notifications
        battle_meta: dict | None = None
        if state.on_start_session is not None:
            snapshot = state.rooms.get_room_snapshot(room_id)
            if snapshot is None:
                return make_rpc_response(name, req_id, None, error=-1), notifications
            try:
                battle_meta = state.on_start_session(room_id, snapshot)
            except Exception as exc:
                return (
                    make_rpc_response(name, req_id, {"error": str(exc)}, error=-1),
                    notifications,
                )
        res = state.rooms.start_session(
            room_id,
            battle_host_urls_override=battle_meta.get("server_urls") if battle_meta else None,
            room_key_override=battle_meta.get("room_key") if battle_meta else None,
            session_id_override=battle_meta.get("session_id") if battle_meta else None,
            defer_host_ready=bool(battle_meta.get("defer_host_ready")) if battle_meta else False,
        )
        if res is None:
            return make_rpc_response(name, req_id, None, error=-1), notifications
        if res.recipients:
            notifications.append(
                (res.recipients, make_notification("mrooms.on_room_attributes_changed", res.room_update))
            )
            if res.host_joined is not None:
                notifications.append(
                    (res.recipients, make_notification("mrooms.on_room_member_joined", res.host_joined))
                )
            elif res.host_updated is not None:
                notifications.append(
                    (res.recipients, make_notification("mrooms.on_room_member_attributes_changed", res.host_updated))
                )
            if res.host_notify is not None:
                notifications.append(
                    (res.recipients, make_notification("mrooms.on_host_notify", res.host_notify))
                )
        return make_rpc_response(name, req_id, res.room_update), notifications

    return make_rpc_response(name, req_id, {}), notifications


def dispatch_rpc(msg: dict, state: RpcState) -> tuple[dict | None, list[tuple[list[int], dict]]]:
    """Handle an incoming matching RPC message and return ``(response, notifications)``."""
    msg_type = msg.get("type")
    if msg_type != 52:
        return None, []
    req_id = int(msg.get("id", 0))
    outer = msg.get("data") or {}
    name = str(outer.get("name", ""))
    params = outer.get("data")
    if name:
        state.seen_methods.append(name)

    if name.startswith("mrooms."):
        return _handle_mrooms(name, req_id, params, state)

    if name == "mlogin.login":
        return make_rpc_response(name, req_id, None, error=0), []
    if name == "wtmm_static.fetch_clusters_list":
        return make_rpc_response(name, req_id, {"clusters": [state.cluster]}), []
    if name == "wtmm_static.fetch_game_modes_digest":
        return make_rpc_response(name, req_id, {"modes": []}), []
    if name == "wtmm_static.fetch_game_settings":
        return make_rpc_response(
            name,
            req_id,
            {
                "features": {
                    "hasBattleChatModeSquad": True,
                    "hasBattleChatModeTeam": True,
                    "hasMenuGeneralChats": True,
                }
            },
        ), []
    if name == "hmanager.fetch_hosts_list":
        return make_rpc_response(name, req_id, {state.host_ip: [state.cluster]}), []
    if name == "msquad.get_info":
        return make_rpc_response(name, req_id, {}), []
    if name == "mproxy.nick_server_request":
        ids = params.get("ids", []) if isinstance(params, dict) else []
        result = {
            str(uid): (state.nick if str(uid) == str(state.user_id) else f"Player_{uid}")
            for uid in ids
        }
        return make_rpc_response(name, req_id, {"status": "OK", "result": result}), []
    if name == "match.check_reconnect":
        return make_rpc_response(name, req_id, None), []
    if name == "match.fetch_game_modes_info":
        return make_rpc_response(name, req_id, {"modes_str": "[]"}), []
    if name == "wtmm_static.calc_ranks":
        return make_rpc_response(name, req_id, {}), []

    return make_rpc_response(name, req_id, None, error=0), []


def handle_rpc_request(msg: dict, state: RpcState) -> dict | None:
    """Return a response envelope (type=50) for a client RPC request, or None."""
    resp, _ = dispatch_rpc(msg, state)
    return resp
