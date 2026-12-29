"""In-memory custom room registry matching WT `mrooms.*` RPC semantics."""
from __future__ import annotations

import base64
import copy
import secrets
import threading
from dataclasses import dataclass, field


def _merge_attribs(target: dict, updates: dict | None) -> None:
    if not isinstance(updates, dict):
        return
    for key, value in updates.items():
        if value is None:
            target.pop(key, None)
        else:
            target[key] = copy.deepcopy(value)


@dataclass
class RoomMember:
    member_id: int
    user_id: int
    name: str
    public: dict = field(default_factory=dict)
    private: dict = field(default_factory=dict)

    def to_dict(self, *, include_private: bool = False) -> dict:
        data = {
            "memberId": self.member_id,
            "userId": self.user_id,
            "name": self.name,
            "public": copy.deepcopy(self.public),
        }
        if include_private:
            data["private"] = copy.deepcopy(self.private)
        return data


@dataclass
class Room:
    room_id: int
    size: int
    cluster: str
    group: str
    password: str = ""
    public: dict = field(default_factory=dict)
    private: dict = field(default_factory=dict)
    members: dict[int, RoomMember] = field(default_factory=dict)
    next_member_id: int = 1

    def add_member(self, user_id: int, name: str, *, operator: bool = False) -> RoomMember:
        existing = self.members.get(user_id)
        if existing is not None:
            if operator:
                existing.public["operator"] = True
            return existing
        member = RoomMember(
            member_id=self.next_member_id,
            user_id=user_id,
            name=name,
            public={
                "operator": operator,
                "ready": False,
                "spectator": False,
                "team": 0,
                "state": 1,
            },
            private={"auth_key": base64.b64encode(secrets.token_bytes(16)).decode("ascii")},
        )
        self.next_member_id += 1
        self.members[user_id] = member
        return member

    def to_room_dict(self, *, viewer_user_id: int | None = None) -> dict:
        members_list = [
            m.to_dict(include_private=(viewer_user_id is None or m.user_id == viewer_user_id))
            for m in self.members.values()
        ]
        return {
            "roomId": self.room_id,
            "size": self.size,
            "cluster": self.cluster,
            "group": self.group,
            "public": copy.deepcopy(self.public),
            "members": members_list,
            "membersCnt": len(self.members),
        }

    def to_digest_dict(self) -> dict:
        return {
            "roomId": self.room_id,
            "size": self.size,
            "cluster": self.cluster,
            "group": self.group,
            "public": copy.deepcopy(self.public),
            "membersCnt": len(self.members),
        }


@dataclass
class SessionStartResult:
    """Room state diff and notifications produced by ``start_session``."""

    room_update: dict
    recipients: list[int]
    host_joined: dict | None = None
    host_updated: dict | None = None
    host_notify: dict | None = None


@dataclass
class SessionEndResult:
    """Room state diff and notifications produced when a battle session finishes."""

    room_update: dict
    recipients: list[int]
    host_left: dict | None = None


def _human_recipients(room: Room) -> list[int]:
    return [uid for uid, member in room.members.items() if not member.public.get("host")]


class RoomRegistry:
    """Thread-safe room store shared across active mgate sessions."""

    def __init__(self, *, battle_host_urls: list[str] | None = None) -> None:
        self._lock = threading.Lock()
        self._next_room_id = 1
        self._rooms: dict[int, Room] = {}
        self.battle_host_urls: list[str] = (
            ["127.0.0.1:20010"]
            if battle_host_urls is None
            else [str(u) for u in battle_host_urls if u]
        )

    def room_count(self) -> int:
        with self._lock:
            return len(self._rooms)

    def get_room_snapshot(self, room_id: int) -> dict | None:
        """Return a deep snapshot of room metadata and human members."""
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None
            humans = [m for m in room.members.values() if not m.public.get("host")]
            human_list = []
            for idx, m in enumerate(humans):
                raw_team = m.public.get("team")
                if isinstance(raw_team, int) and not isinstance(raw_team, bool) and raw_team in (1, 2):
                    team = raw_team
                else:
                    team = 1 if (idx % 2 == 0) else 2
                human_list.append(
                    {
                        "member_id": m.member_id,
                        "user_id": m.user_id,
                        "name": m.name,
                        "team": team,
                        "country": str(m.public.get("country") or "").strip(),
                        "selAirs": copy.deepcopy(m.public.get("selAirs") or {}),
                        "public": copy.deepcopy(m.public),
                    }
                )
            return {
                "room_id": room.room_id,
                "size": room.size,
                "cluster": room.cluster,
                "group": room.group,
                "public": copy.deepcopy(room.public),
                "private": copy.deepcopy(room.private),
                "humans": human_list,
            }

    def has_room(self, room_id: int) -> bool:
        with self._lock:
            return room_id in self._rooms

    def fetch_digest(self, *, group: str | None = None, cursor: int = 0, count: int = 100) -> list[dict]:
        with self._lock:
            rooms = list(self._rooms.values())
            if group:
                rooms = [r for r in rooms if r.group == group and not r.public.get("hidden", False)]
            sliced = rooms[max(0, cursor) : max(0, cursor) + max(0, count)]
            return [r.to_digest_dict() for r in sliced]

    def create_room(
        self,
        user_id: int,
        name: str,
        *,
        size: int = 64,
        cluster: str = "EU",
        group: str = "custom-lobby",
        password: str = "",
        public: dict | None = None,
        private: dict | None = None,
    ) -> dict:
        with self._lock:
            room_id = self._next_room_id
            self._next_room_id += 1
            room_size = int(size or 64)
            pub = copy.deepcopy(public) if isinstance(public, dict) else {}
            pub.setdefault("cluster", cluster)
            pub.setdefault("players", room_size)
            if isinstance(pub.get("mission"), dict):
                pub["mission"].setdefault("maxPlayers", room_size)
            pub["hasPassword"] = bool(password)
            room = Room(
                room_id=room_id,
                size=room_size,
                cluster=str(pub.get("cluster") or cluster),
                group=group,
                password=password,
                public=pub,
                private=copy.deepcopy(private) if isinstance(private, dict) else {},
            )
            room.add_member(user_id, name, operator=True)
            self._rooms[room_id] = room
            return room.to_room_dict(viewer_user_id=user_id)

    def join_room(
        self,
        room_id: int,
        user_id: int,
        name: str,
        *,
        password: str = "",
    ) -> tuple[int, dict, list[int], dict | None]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return -1, {}, [], None
            if room.password and password != room.password:
                return -2, {}, [], None
            existing_ids = [uid for uid in room.members if uid != user_id]
            member = room.add_member(user_id, name, operator=(len(room.members) == 0))
            return 0, room.to_room_dict(viewer_user_id=user_id), existing_ids, member.to_dict()

    def leave_room(self, room_id: int, user_id: int) -> tuple[dict | None, list[int]]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None, []
            member = room.members.pop(user_id, None)
            if member is None:
                return None, []
            notify_payload = {
                "roomId": room_id,
                "memberId": member.member_id,
                "userId": member.user_id,
                "name": member.name,
            }
            human_members = [m for m in room.members.values() if not m.public.get("host")]
            if not human_members:
                self._rooms.pop(room_id, None)
                return notify_payload, []
            if member.public.get("operator"):
                human_members[0].public["operator"] = True
            return notify_payload, [m.user_id for m in human_members]

    def destroy_room(self, room_id: int) -> list[int]:
        with self._lock:
            room = self._rooms.pop(room_id, None)
            if room is None:
                return []
            return _human_recipients(room)

    def set_attributes(
        self,
        room_id: int,
        *,
        public: dict | None = None,
        private: dict | None = None,
    ) -> tuple[dict | None, list[int]]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None, []
            _merge_attribs(room.public, public)
            _merge_attribs(room.private, private)
            if isinstance(room.public.get("mission"), dict):
                room.public["mission"].setdefault("maxPlayers", room.size)
            if "cluster" in room.public and room.public["cluster"]:
                room.cluster = str(room.public["cluster"])
            notify = {"roomId": room_id}
            if isinstance(public, dict):
                notify["public"] = copy.deepcopy(public)
            if isinstance(private, dict):
                notify["private"] = copy.deepcopy(private)
            return notify, _human_recipients(room)

    def set_member_attributes(
        self,
        room_id: int,
        user_id: int,
        *,
        public: dict | None = None,
        private: dict | None = None,
    ) -> tuple[dict | None, list[int]]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None, []
            member = room.members.get(user_id)
            if member is None:
                return None, []
            _merge_attribs(member.public, public)
            _merge_attribs(member.private, private)
            notify = {
                "roomId": room_id,
                "memberId": member.member_id,
                "userId": member.user_id,
            }
            if isinstance(public, dict):
                notify["public"] = copy.deepcopy(public)
            if isinstance(private, dict):
                notify["private"] = copy.deepcopy(private)
            return notify, _human_recipients(room)

    def set_ready_state(self, room_id: int, user_id: int, ready: bool) -> tuple[dict | None, list[int]]:
        return self.set_member_attributes(room_id, user_id, public={"ready": bool(ready)})

    def set_password(self, room_id: int, password: str) -> tuple[dict | None, list[int]]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None, []
            room.password = password
            room.public["hasPassword"] = bool(password)
            return {"roomId": room_id, "public": {"hasPassword": bool(password)}}, _human_recipients(room)

    def kick_member(self, room_id: int, target_member_id: int) -> tuple[dict | None, list[int]]:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None, []
            target = next((m for m in room.members.values() if m.member_id == target_member_id), None)
            if target is None:
                return None, []
            recipients = _human_recipients(room)
            room.members.pop(target.user_id, None)
            notify = {
                "roomId": room_id,
                "memberId": target.member_id,
                "userId": target.user_id,
                "name": target.name,
            }
            return notify, recipients

    def start_session(
        self,
        room_id: int,
        *,
        battle_host_urls_override: list[str] | None = None,
        room_key_override: str | None = None,
        session_id_override: int | None = None,
        defer_host_ready: bool = False,
    ) -> SessionStartResult | None:
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None
            # 16 ASCII hex chars matches uint8_t g_room_key[16] in wt_aces_headless.cpp.
            room_key = str(room_key_override) if room_key_override else secrets.token_hex(8)
            session_id = (
                int(session_id_override)
                if session_id_override is not None
                else ((room_id << 20) | (secrets.randbelow((1 << 20) - 1) + 1))
            )
            host_urls = (
                [str(u) for u in battle_host_urls_override if u]
                if battle_host_urls_override is not None
                else list(self.battle_host_urls)
            )
            pub_upd = {
                "hasSession": True,
                "room_key": room_key,
                "sessionId": session_id,
            }
            _merge_attribs(room.public, pub_upd)
            recipients = _human_recipients(room)

            if defer_host_ready:
                return SessionStartResult(
                    room_update={"roomId": room_id, "public": pub_upd},
                    recipients=recipients,
                    host_joined=None,
                    host_updated=None,
                    host_notify=None,
                )

            host_joined, host_updated, host_notify = self._attach_host_member_locked(
                room, host_urls
            )
            return SessionStartResult(
                room_update={"roomId": room_id, "public": pub_upd},
                recipients=recipients,
                host_joined=host_joined,
                host_updated=host_updated,
                host_notify=host_notify,
            )

    @staticmethod
    def _attach_host_member_locked(
        room: Room, host_urls: list[str]
    ) -> tuple[dict | None, dict | None, dict | None]:
        host_joined: dict | None = None
        host_updated: dict | None = None
        host_notify: dict | None = None
        if host_urls:
            room_id = room.room_id
            host_user_id = 900_000_000 + room_id
            host_public = {
                "operator": False,
                "host": True,
                "connect_ready": True,
                "serverURLs": list(host_urls),
                "ready": True,
                "spectator": False,
                "team": 0,
                "state": 1,
            }
            existing_host = room.members.get(host_user_id)
            if existing_host is None:
                host_member = RoomMember(
                    member_id=room.next_member_id,
                    user_id=host_user_id,
                    name="LocalBattleHost",
                    public=host_public,
                    private={},
                )
                room.next_member_id += 1
                room.members[host_user_id] = host_member
                host_joined = host_member.to_dict()
                host_joined["roomId"] = room_id
            else:
                _merge_attribs(existing_host.public, host_public)
                host_member = existing_host
                host_updated = {
                    "roomId": room_id,
                    "memberId": host_member.member_id,
                    "userId": host_member.user_id,
                    "public": copy.deepcopy(host_public),
                }
            host_notify = {
                "roomId": room_id,
                "hostId": host_member.user_id,
                "message": "connect-allowed",
            }
        return host_joined, host_updated, host_notify

    def mark_host_ready(
        self,
        room_id: int,
        host_urls: list[str],
        *,
        session_id: int | None = None,
    ) -> SessionStartResult | None:
        """Attach the battle Host member and emit ``connect-allowed`` once ready."""
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None or not room.public.get("hasSession"):
                return None
            if session_id is not None and int(room.public.get("sessionId") or 0) != int(session_id):
                return None
            clean_urls = [str(u) for u in host_urls if u]
            host_joined, host_updated, host_notify = self._attach_host_member_locked(
                room, clean_urls
            )
            return SessionStartResult(
                room_update={
                    "roomId": room_id,
                    "public": {
                        "hasSession": True,
                        "sessionId": room.public.get("sessionId"),
                        "room_key": room.public.get("room_key"),
                    },
                },
                recipients=_human_recipients(room),
                host_joined=host_joined,
                host_updated=host_updated,
                host_notify=host_notify,
            )

    def end_session(self, room_id: int) -> SessionEndResult | None:
        """Clear active battle session state so the room can start a new match."""
        with self._lock:
            room = self._rooms.get(room_id)
            if room is None:
                return None
            pub_upd = {"hasSession": False}
            room.public["hasSession"] = False
            room.public.pop("room_key", None)
            room.public.pop("sessionId", None)

            host_user_id = 900_000_000 + room_id
            host_member = room.members.pop(host_user_id, None)
            host_left: dict | None = None
            if host_member is not None:
                host_left = {
                    "roomId": room_id,
                    "memberId": host_member.member_id,
                    "userId": host_member.user_id,
                    "name": host_member.name,
                }
            return SessionEndResult(
                room_update={"roomId": room_id, "public": pub_upd},
                recipients=_human_recipients(room),
                host_left=host_left,
            )

    def get_member_selection(self, user_id: int) -> tuple[str, str] | None:
        """Return ``(country, selected_unit)`` from the newest room member entry."""
        with self._lock:
            for room in reversed(list(self._rooms.values())):
                member = room.members.get(user_id)
                if member is None and user_id == 0:
                    member = next(
                        (m for m in room.members.values() if not m.public.get("host")),
                        None,
                    )
                if member is None:
                    continue
                country = str(member.public.get("country") or "").strip()
                if not country:
                    continue
                sel_airs = member.public.get("selAirs")
                selected_unit = (
                    str(sel_airs.get(country) or "").strip()
                    if isinstance(sel_airs, dict)
                    else ""
                )
                return country, selected_unit
        return None

    def get_member_mission(self, user_id: int) -> dict[str, Any] | None:
        """Return a deep copy of ``room.public['mission']`` for the member's newest room."""
        with self._lock:
            for room in reversed(list(self._rooms.values())):
                member = room.members.get(user_id)
                if member is None and user_id == 0:
                    member = next(
                        (m for m in room.members.values() if not m.public.get("host")),
                        None,
                    )
                if member is None:
                    continue
                mission = room.public.get("mission")
                if isinstance(mission, dict) and mission:
                    return copy.deepcopy(mission)
        return None

    def get_member_slot(self, user_id: int) -> dict[str, Any] | None:
        """Return slot metadata (room, team, country, unit) for the member's newest room."""
        with self._lock:
            for room in reversed(list(self._rooms.values())):
                member = room.members.get(user_id)
                if member is None and user_id == 0:
                    member = next(
                        (m for m in room.members.values() if not m.public.get("host")),
                        None,
                    )
                if member is None:
                    continue
                raw_team = member.public.get("team")
                if isinstance(raw_team, int) and not isinstance(raw_team, bool) and raw_team in (1, 2):
                    team = raw_team
                else:
                    humans = [m for m in room.members.values() if not m.public.get("host")]
                    idx = next((i for i, m in enumerate(humans) if m.user_id == member.user_id), 0)
                    team = 1 if (idx % 2 == 0) else 2
                country = str(member.public.get("country") or "").strip()
                sel_airs = member.public.get("selAirs")
                selected_unit = (
                    str(sel_airs.get(country) or "").strip()
                    if isinstance(sel_airs, dict) and country
                    else ""
                )
                return {
                    "room_id": room.room_id,
                    "member_id": member.member_id,
                    "user_id": member.user_id,
                    "name": member.name,
                    "team": team,
                    "country": country,
                    "selected_unit": selected_unit,
                }
        return None

    def list_rooms_snapshot(self) -> list[dict]:
        """Return sanitized snapshots of all active custom rooms (no secrets)."""
        with self._lock:
            out: list[dict] = []
            for room in self._rooms.values():
                pub = room.public if isinstance(room.public, dict) else {}
                mission = pub.get("mission") if isinstance(pub.get("mission"), dict) else {}
                map_name = str(
                    mission.get("name")
                    or mission.get("url")
                    or mission.get("level")
                    or mission.get("locName")
                    or ""
                )
                title = str(pub.get("title") or pub.get("name") or f"Room {room.room_id}")
                members: list[dict] = []
                human_count = 0
                for m in room.members.values():
                    mp = m.public if isinstance(m.public, dict) else {}
                    is_host = bool(mp.get("host", False))
                    if not is_host:
                        human_count += 1
                    members.append(
                        {
                            "user_id": int(m.user_id),
                            "name": str(m.name),
                            "team": int(mp.get("team") or 0),
                            "country": str(mp.get("country") or ""),
                            "ready": bool(mp.get("ready", False)),
                            "operator": bool(mp.get("operator", False)),
                            "is_host": is_host,
                        }
                    )
                out.append(
                    {
                        "room_id": int(room.room_id),
                        "title": title,
                        "map": map_name,
                        "has_session": bool(pub.get("hasSession", False)),
                        "size": int(room.size),
                        "human_count": human_count,
                        "members": members,
                    }
                )
            return out
