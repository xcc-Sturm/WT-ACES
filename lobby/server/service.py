"""HTTP control plane for a small WT private server.

This is intentionally dependency-free (stdlib only).  It owns accounts,
profiles, rooms and battle-session allocation.  It is NOT the game gateway and
does not speak the WT mgate/UDP protocol yet; those are separate services.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from .db import Database
from .security import (
    new_token,
    token_digest,
    token_expiry,
    hash_password,
    verify_password,
)

LOG = logging.getLogger("wt-server")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
MAX_BODY = 64 * 1024


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def now() -> int:
    return int(time.time())


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class App:
    def __init__(self, db: Database, battle_host: str = "127.0.0.1", battle_port: int = 14042):
        self.db = db
        self.battle_host = battle_host
        self.battle_port = battle_port
        self._lock = threading.RLock()

    # -- accounts ---------------------------------------------------------
    def register(self, body: dict[str, Any]) -> dict[str, Any]:
        username = str(body.get("username", "")).strip()
        password = str(body.get("password", ""))
        if not USERNAME_RE.fullmatch(username):
            raise ApiError(400, "username must be 3-32 chars: letters, digits, _ or -")
        if not 6 <= len(password) <= 128:
            raise ApiError(400, "password must be 6-128 chars")
        password_hash, salt = hash_password(password)
        created = now()
        with self._lock:
            try:
                cur = self.db.execute(
                    "INSERT INTO accounts(username, password_hash, salt, created_at) VALUES(?,?,?,?)",
                    (username, password_hash, salt, created),
                )
                account_id = int(cur.lastrowid)
                self.db.execute(
                    "INSERT INTO profiles(account_id, data, revision, updated_at) VALUES(?,?,?,?)",
                    (account_id, "{}", 0, created),
                )
            except Exception as exc:
                if "UNIQUE" in str(exc):
                    raise ApiError(409, "username already exists")
                raise
        return self._issue(account_id, username, "player")

    def login(self, body: dict[str, Any]) -> dict[str, Any]:
        username = str(body.get("username", "")).strip()
        password = str(body.get("password", ""))
        row = self.db.query_one("SELECT * FROM accounts WHERE username = ? COLLATE NOCASE", (username,))
        if row is None or not verify_password(password, row["password_hash"], row["salt"]):
            raise ApiError(401, "invalid username or password")
        return self._issue(int(row["id"]), row["username"], row["role"])

    def _issue(self, account_id: int, username: str, role: str) -> dict[str, Any]:
        token = new_token()
        expires = token_expiry(now())
        self.db.execute(
            "INSERT INTO tokens(token_hash, account_id, expires_at, created_at) VALUES(?,?,?,?)",
            (token_digest(token), account_id, expires, now()),
        )
        return {
            "token": token,
            "expiresAt": expires,
            "account": {"id": account_id, "username": username, "role": role},
        }

    def logout(self, token: str) -> dict[str, Any]:
        self.db.execute("DELETE FROM tokens WHERE token_hash = ?", (token_digest(token),))
        return {"ok": True}

    def account_for(self, token: str) -> dict[str, Any]:
        row = self.db.query_one(
            "SELECT a.*, t.expires_at FROM tokens t JOIN accounts a ON a.id=t.account_id "
            "WHERE t.token_hash = ?",
            (token_digest(token),),
        )
        if row is None or int(row["expires_at"]) < now():
            raise ApiError(401, "invalid or expired token")
        return {"id": int(row["id"]), "username": row["username"], "role": row["role"]}

    def me(self, account: dict[str, Any]) -> dict[str, Any]:
        profile = self.db.query_one("SELECT revision, updated_at FROM profiles WHERE account_id = ?", (account["id"],))
        return {
            "account": account,
            "profile": {"revision": int(profile["revision"]), "updatedAt": int(profile["updated_at"])}
            if profile
            else None,
        }

    # -- rooms ------------------------------------------------------------
    def list_rooms(self) -> dict[str, Any]:
        rows = self.db.query(
            "SELECT r.*, (SELECT COUNT(*) FROM room_members m WHERE m.room_id=r.id) AS members "
            "FROM rooms r WHERE r.state IN ('open','starting') ORDER BY r.created_at DESC"
        )
        return {"rooms": [self._room_row(r) for r in rows]}

    def create_room(self, account: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        name = str(body.get("name", "")).strip() or f"{account['username']}'s room"
        if len(name) > 64:
            raise ApiError(400, "room name too long")
        map_name = str(body.get("map", "")).strip()
        mode = str(body.get("mode", "tank")).strip() or "tank"
        try:
            max_players = int(body.get("maxPlayers", 10))
        except (TypeError, ValueError):
            raise ApiError(400, "maxPlayers must be an integer")
        if not 2 <= max_players <= 10:
            raise ApiError(400, "maxPlayers must be 2-10")
        room_id = uuid.uuid4().hex[:12]
        created = now()
        with self._lock:
            self.db.execute(
                "INSERT INTO rooms(id,name,owner_id,map_name,mode,max_players,state,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (room_id, name, account["id"], map_name, mode, max_players, "open", created),
            )
            self.db.execute(
                "INSERT INTO room_members(room_id,account_id,team,ready,joined_at) VALUES(?,?,?,?,?)",
                (room_id, account["id"], 0, 1, created),
            )
        return self.get_room(account, room_id)

    def get_room(self, account: dict[str, Any], room_id: str) -> dict[str, Any]:
        room = self.db.query_one("SELECT * FROM rooms WHERE id = ?", (room_id,))
        if room is None:
            raise ApiError(404, "room not found")
        members = self.db.query(
            "SELECT m.account_id, m.team, m.ready, m.joined_at, a.username "
            "FROM room_members m JOIN accounts a ON a.id=m.account_id "
            "WHERE m.room_id = ? ORDER BY m.joined_at",
            (room_id,),
        )
        data = self._room_row(room)
        data["members"] = [
            {
                "accountId": int(m["account_id"]),
                "username": m["username"],
                "team": int(m["team"]),
                "ready": bool(m["ready"]),
                "joinedAt": int(m["joined_at"]),
                "owner": int(m["account_id"]) == int(room["owner_id"]),
            }
            for m in members
        ]
        data["session"] = self._room_session(room_id)
        return data

    def _room_row(self, room: Any) -> dict[str, Any]:
        return {
            "id": room["id"],
            "name": room["name"],
            "ownerId": int(room["owner_id"]),
            "map": room["map_name"],
            "mode": room["mode"],
            "maxPlayers": int(room["max_players"]),
            "state": room["state"],
            "createdAt": int(room["created_at"]),
            "memberCount": int(room["members"]) if "members" in room.keys() else None,
        }

    def _room_session(self, room_id: str) -> dict[str, Any] | None:
        row = self.db.query_one(
            "SELECT * FROM battle_sessions WHERE room_id = ? ORDER BY created_at DESC LIMIT 1",
            (room_id,),
        )
        if row is None:
            return None
        return {
            "id": row["id"],
            "host": row["host"],
            "port": int(row["port"]),
            "roomKey": row["room_key"],
            "state": row["state"],
        }

    def _require_member(self, account: dict[str, Any], room_id: str) -> Any:
        row = self.db.query_one(
            "SELECT * FROM room_members WHERE room_id = ? AND account_id = ?",
            (room_id, account["id"]),
        )
        if row is None:
            raise ApiError(403, "not a room member")
        return row

    def join_room(self, account: dict[str, Any], room_id: str) -> dict[str, Any]:
        with self._lock:
            room = self.db.query_one("SELECT * FROM rooms WHERE id = ?", (room_id,))
            if room is None:
                raise ApiError(404, "room not found")
            if room["state"] != "open":
                raise ApiError(409, "room is not open")
            existing = self.db.query_one(
                "SELECT 1 FROM room_members WHERE room_id=? AND account_id=?",
                (room_id, account["id"]),
            )
            if existing:
                return self.get_room(account, room_id)
            count = int(
                self.db.query_one(
                    "SELECT COUNT(*) AS c FROM room_members WHERE room_id=?", (room_id,)
                )["c"]
            )
            if count >= int(room["max_players"]):
                raise ApiError(409, "room is full")
            self.db.execute(
                "INSERT INTO room_members(room_id,account_id,team,ready,joined_at) VALUES(?,?,?,?,?)",
                (room_id, account["id"], 0, 0, now()),
            )
        return self.get_room(account, room_id)

    def leave_room(self, account: dict[str, Any], room_id: str) -> dict[str, Any]:
        with self._lock:
            room = self.db.query_one("SELECT * FROM rooms WHERE id = ?", (room_id,))
            if room is None:
                raise ApiError(404, "room not found")
            self._require_member(account, room_id)
            self.db.execute(
                "DELETE FROM room_members WHERE room_id=? AND account_id=?",
                (room_id, account["id"]),
            )
            remaining = self.db.query(
                "SELECT account_id FROM room_members WHERE room_id=? ORDER BY joined_at", (room_id,)
            )
            if not remaining:
                self.db.execute("DELETE FROM rooms WHERE id=?", (room_id,))
                return {"ok": True, "roomDeleted": True}
            if int(room["owner_id"]) == account["id"]:
                self.db.execute(
                    "UPDATE rooms SET owner_id=? WHERE id=?",
                    (int(remaining[0]["account_id"]), room_id),
                )
        return {"ok": True, "room": self.get_room(account, room_id)}

    def set_ready(self, account: dict[str, Any], room_id: str, body: dict[str, Any]) -> dict[str, Any]:
        self._require_member(account, room_id)
        ready = 1 if body.get("ready", True) else 0
        try:
            team = int(body.get("team", 0))
        except (TypeError, ValueError):
            raise ApiError(400, "team must be 0 or 1")
        if team not in (0, 1):
            raise ApiError(400, "team must be 0 or 1")
        self.db.execute(
            "UPDATE room_members SET ready=?, team=? WHERE room_id=? AND account_id=?",
            (ready, team, room_id, account["id"]),
        )
        return self.get_room(account, room_id)

    def start_room(self, account: dict[str, Any], room_id: str) -> dict[str, Any]:
        with self._lock:
            room = self.db.query_one("SELECT * FROM rooms WHERE id=?", (room_id,))
            if room is None:
                raise ApiError(404, "room not found")
            if int(room["owner_id"]) != account["id"]:
                raise ApiError(403, "only the room owner can start")
            if room["state"] != "open":
                raise ApiError(409, "room is not open")
            members = self.db.query(
                "SELECT account_id, ready FROM room_members WHERE room_id=?", (room_id,)
            )
            if not members:
                raise ApiError(409, "room is empty")
            session_id = uuid.uuid4().hex
            room_key = secrets.token_hex(16)
            created = now()
            self.db.execute(
                "UPDATE rooms SET state='starting' WHERE id=?", (room_id,)
            )
            self.db.execute(
                "INSERT INTO battle_sessions(id,room_id,host,port,room_key,state,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (session_id, room_id, self.battle_host, self.battle_port, room_key, "starting", created),
            )
            self.db.execute(
                "INSERT INTO battles(id,room_id,state,started_at) VALUES(?,?,?,?)",
                (uuid.uuid4().hex, room_id, "running", created),
            )
        return self.get_room(account, room_id)

    def get_session(self, account: dict[str, Any], session_id: str) -> dict[str, Any]:
        row = self.db.query_one("SELECT * FROM battle_sessions WHERE id=?", (session_id,))
        if row is None:
            raise ApiError(404, "session not found")
        self._require_member(account, row["room_id"])
        return {
            "id": row["id"],
            "roomId": row["room_id"],
            "host": row["host"],
            "port": int(row["port"]),
            "roomKey": row["room_key"],
            "state": row["state"],
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "WTServer/0.1"
    app: App

    def log_message(self, fmt: str, *args: Any) -> None:
        LOG.info("%s - %s", self.address_string(), fmt % args)

    def _send(self, status: int, payload: Any) -> None:
        data = _json(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ApiError(413, "request body too large")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            raise ApiError(400, "invalid JSON")
        if not isinstance(value, dict):
            raise ApiError(400, "JSON body must be an object")
        return value

    def _token(self) -> str | None:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None
        return header[7:].strip() or None

    def _account(self) -> dict[str, Any]:
        token = self._token()
        if not token:
            raise ApiError(401, "missing bearer token")
        return self.app.account_for(token)

    def _route(self, method: str) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        parts = [unquote(p) for p in path.split("/") if p]
        try:
            if method == "GET" and path == "/health":
                self._send(200, {"app": "wt-server", "version": "0.1", "time": now()})
                return
            if method == "POST" and path == "/v1/register":
                self._send(201, self.app.register(self._read_json()))
                return
            if method == "POST" and path == "/v1/login":
                self._send(200, self.app.login(self._read_json()))
                return
            if method == "POST" and path == "/v1/logout":
                token = self._token()
                if not token:
                    raise ApiError(401, "missing bearer token")
                self._send(200, self.app.logout(token))
                return
            if method == "GET" and path == "/v1/me":
                self._send(200, self.app.me(self._account()))
                return
            if method == "GET" and path == "/v1/rooms":
                self._account()
                self._send(200, self.app.list_rooms())
                return
            if method == "POST" and path == "/v1/rooms":
                self._send(201, self.app.create_room(self._account(), self._read_json()))
                return
            if len(parts) >= 3 and parts[0] == "v1" and parts[1] == "rooms":
                room_id = parts[2]
                account = self._account()
                if method == "GET" and len(parts) == 3:
                    self._send(200, self.app.get_room(account, room_id))
                    return
                if len(parts) == 4 and parts[3] == "join" and method == "POST":
                    self._send(200, self.app.join_room(account, room_id))
                    return
                if len(parts) == 4 and parts[3] == "leave" and method == "POST":
                    self._send(200, self.app.leave_room(account, room_id))
                    return
                if len(parts) == 4 and parts[3] == "ready" and method == "POST":
                    self._send(200, self.app.set_ready(account, room_id, self._read_json()))
                    return
                if len(parts) == 4 and parts[3] == "start" and method == "POST":
                    self._send(200, self.app.start_room(account, room_id))
                    return
            if len(parts) == 3 and parts[0] == "v1" and parts[1] == "sessions" and method == "GET":
                self._send(200, self.app.get_session(self._account(), parts[2]))
                return
            raise ApiError(404, "unknown endpoint")
        except ApiError as exc:
            self._send(exc.status, {"error": exc.message})
        except Exception:
            LOG.exception("unhandled request error")
            self._send(500, {"error": "internal server error"})

    def do_GET(self) -> None:
        self._route("GET")

    def do_POST(self) -> None:
        self._route("POST")


class Server(ThreadingHTTPServer):
    db: Database

    def server_close(self) -> None:
        super().server_close()
        self.db.close()


def build_server(
    db_path: str | Path,
    host: str = "0.0.0.0",
    port: int = 8080,
    battle_host: str = "127.0.0.1",
    battle_port: int = 14042,
) -> Server:
    db = Database(db_path)
    db.init()
    app = App(db, battle_host=battle_host, battle_port=battle_port)
    Handler.app = app  # type: ignore[attr-defined]
    server = Server((host, port), Handler)
    server.app = app  # type: ignore[attr-defined]
    server.db = db
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WT private-server control plane")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="data/wt-server.sqlite3")
    parser.add_argument("--battle-host", default="127.0.0.1")
    parser.add_argument("--battle-port", type=int, default=14042)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    server = build_server(args.db, args.host, args.port, args.battle_host, args.battle_port)
    LOG.info("control plane listening on http://%s:%d", args.host, server.server_port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
