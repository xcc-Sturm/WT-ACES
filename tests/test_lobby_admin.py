"""Unit & HTTP tests for Lobby Web Admin UI, Admin Token auth, kick/rooms APIs, and release bundles."""
from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lobby.account_store import AccountStore
from lobby.gateway.rooms import RoomRegistry
from lobby.lobby_server import LobbyMetrics, ensure_rsa_keypair, make_pubcfg_handler

CHAR_DIR = REPO_ROOT / "lobby" / "data" / "char-261"
NET_BLK = REPO_ROOT / "lobby" / "data" / "official-production-network.blk"


def _load_bundler() -> Any:
    spec = importlib.util.spec_from_file_location(
        "build_release_bundle", str(REPO_ROOT / "tools" / "Build-ReleaseBundle.py")
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeBattleBridge:
    def __init__(self) -> None:
        self.kicked: list[dict[str, Any]] = []
        self.settled: list[int] = []
        self.stopped = 0

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "enabled": True,
            "battle_bind_ip": "10.0.0.2",
            "battle_advertise_ip": "203.0.113.10",
            "battle_port": 20010,
            "active_room_id": 1,
            "manager_state": "RUNNING",
            "session_id": 777001,
            "mission": "poland_dom",
            "mission_time": 12.5,
            "team1_tickets": 1000,
            "team2_tickets": 900,
            "mp_state": 7,
            "active_connected_clients": 1,
            "residual_world_units": 0,
            "host_pid": 12345,
            "exception_count": 0,
            "players": [{"pid": 1, "uid": 150226579, "nick": "Tester", "army": 1, "unit": "us_m2a4"}],
        }

    def kick_player(self, *, pid: int | None = None, uid: int | None = None) -> dict[str, Any]:
        rec = {"pid": pid, "uid": uid}
        self.kicked.append(rec)
        return {"ok": True, "kicked": rec}

    def settle_active_match(self, *, winner_team: int = 1) -> dict[str, Any]:
        self.settled.append(winner_team)
        return {"ok": True, "winner_team": winner_team}

    def stop_for_room(self) -> dict[str, Any]:
        self.stopped += 1
        return {"ok": True, "stopped": True}


class TestLobbyAdminAndAuth(unittest.TestCase):
    def _start_server(
        self, td: str, *, admin_token: str = ""
    ) -> tuple[ThreadingHTTPServer, threading.Thread, int, AccountStore, RoomRegistry, _FakeBattleBridge]:
        rt = Path(td)
        store = AccountStore(rt / "lobby.sqlite3", char_dir=CHAR_DIR)
        rooms = RoomRegistry(battle_host_urls=["203.0.113.10:20010"])
        bridge = _FakeBattleBridge()
        metrics = LobbyMetrics(rt, rooms, store, bridge)  # type: ignore[arg-type]
        handler_cls = make_pubcfg_handler(
            metrics,
            store,
            bridge,  # type: ignore[arg-type]
            rooms,
            NET_BLK,
            443,
            43173,
            7853,
            admin_token=admin_token,
        )
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        return srv, t, port, store, rooms, bridge

    def _req(
        self,
        port: int,
        method: str,
        path: str,
        *,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            ctype = resp.getheader("Content-Type", "")
            return resp.status, ctype, raw
        finally:
            conn.close()

    def test_admin_ui_auth_rooms_kick_and_rename_guard(self) -> None:
        secret = "Sup3rS3cretLobbyToken!"
        with tempfile.TemporaryDirectory() as td:
            srv, t, port, store, rooms, bridge = self._start_server(td, admin_token=secret)
            try:
                acc = store.register_account("alice@lan.local", "Pass1234", nick="Alice")
                uid = int(acc["user_id"])
                room = rooms.create_room(
                    uid,
                    "Alice",
                    size=16,
                    cluster="local",
                    group="custom",
                    password="RoomSecretPassword",
                    public={"title": "Poland Night", "mission": {"name": "poland_dom"}},
                )

                # 1. Public endpoints (no token required) & no secret leak in HTML
                for ui_path in ("/", "/ui", "/admin"):
                    code, ctype, raw = self._req(port, "GET", ui_path)
                    self.assertEqual(code, 200)
                    self.assertIn("text/html", ctype)
                    html_text = raw.decode("utf-8")
                    self.assertIn("大厅管理台", html_text)
                    self.assertNotIn(secret, html_text)

                code, _, raw = self._req(port, "GET", "/health")
                self.assertEqual(code, 200)
                code, _, raw = self._req(port, "GET", "/api/admin/auth-info")
                self.assertEqual(code, 200)
                self.assertTrue(json.loads(raw)["auth_required"])
                code, _, raw = self._req(port, "GET", "/public-configs/production/network.blk")
                self.assertEqual(code, 200)

                # 2. Protected management APIs reject missing or wrong tokens with 401
                protected = [
                    ("GET", "/api/lobby-status", b""),
                    ("GET", "/api/rooms", b""),
                    ("GET", "/api/accounts", b""),
                    ("POST", "/api/accounts/register", b'{"login":"x@lan","password":"pw"}'),
                    ("GET", "/api/matches", b""),
                    ("GET", "/api/battle-status", b""),
                    ("POST", "/api/battle/settle", b'{"winner_team":1}'),
                    ("POST", "/api/battle/stop", b"{}"),
                    ("POST", "/api/battle/kick", b'{"uid":150226579,"pid":1}'),
                ]
                for method, path, body in protected:
                    c1, _, _ = self._req(port, method, path, body=body)
                    self.assertEqual(c1, 401, f"{method} {path} should require token")
                    c2, _, _ = self._req(
                        port, method, path, body=body, headers={"Authorization": "Bearer wrong"}
                    )
                    self.assertEqual(c2, 401, f"{method} {path} should reject wrong token")

                # 3. Bearer and X-API-Token succeed
                bearer = {"Authorization": f"Bearer {secret}"}
                xtok = {"X-API-Token": secret}

                code, _, raw = self._req(port, "GET", "/api/rooms", headers=bearer)
                self.assertEqual(code, 200)
                rdata = json.loads(raw)["rooms"]
                self.assertEqual(len(rdata), 1)
                self.assertEqual(rdata[0]["room_id"], room["roomId"])
                self.assertNotIn("auth_key", raw.decode("utf-8"))
                self.assertNotIn("RoomSecretPassword", raw.decode("utf-8"))

                code, _, raw = self._req(
                    port,
                    "POST",
                    "/api/battle/kick",
                    body=json.dumps({"pid": 1, "uid": uid}).encode("utf-8"),
                    headers=xtok,
                )
                self.assertEqual(code, 200)
                self.assertEqual(bridge.kicked, [{"pid": 1, "uid": uid}])

                code, _, _ = self._req(
                    port,
                    "POST",
                    "/api/battle/settle",
                    body=b'{"winner_team":2}',
                    headers=bearer,
                )
                self.assertEqual(code, 200)
                self.assertEqual(bridge.settled, [2])

                code, _, _ = self._req(port, "POST", "/api/battle/stop", body=b"{}", headers=bearer)
                self.assertEqual(code, 200)
                self.assertEqual(bridge.stopped, 1)

                code, _, raw = self._req(
                    port,
                    "POST",
                    "/api/accounts/register",
                    body=b'{"login":"bob@lan.local","password":"BobPass1","nick":"Bob"}',
                    headers=bearer,
                )
                self.assertEqual(code, 201)

                # 4. /account/rename requires short_token or admin token when auth is enabled
                c_no, _, _ = self._req(port, "GET", "/account/rename")
                self.assertEqual(c_no, 401)
                stoken = store.issue_short_token(user_id=uid)
                self.assertIsNotNone(stoken)
                c_ok, _, _ = self._req(port, "GET", f"/account/rename?short_token={stoken}")
                self.assertEqual(c_ok, 200)

                # 5. Loopback /api/internal/* works without admin token for headless Host
                c_ep, _, ep_raw = self._req(port, "GET", f"/api/internal/econ-packet?uid={uid}")
                self.assertEqual(c_ep, 200)
                self.assertGreater(len(ep_raw), 0)
                c_um, _, _ = self._req(port, "GET", f"/api/internal/unit-mods?uid={uid}&unit=us_m2a4")
                self.assertEqual(c_um, 200)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)
                store.close()

    def test_no_admin_token_keeps_backward_compatibility(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            srv, t, port, store, _rooms, _bridge = self._start_server(td, admin_token="")
            try:
                code, _, raw = self._req(port, "GET", "/api/admin/auth-info")
                self.assertEqual(code, 200)
                self.assertFalse(json.loads(raw)["auth_required"])
                for path in ("/api/lobby-status", "/api/rooms", "/api/accounts", "/api/matches", "/api/battle-status"):
                    c, _, _ = self._req(port, "GET", path)
                    self.assertEqual(c, 200, f"{path} should stay open without admin_token")
                c_ren, _, _ = self._req(port, "GET", "/account/rename")
                self.assertEqual(c_ren, 200)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)
                store.close()

    def test_release_bundle_lobby_full_and_client_no_private_keys(self) -> None:
        bundler = _load_bundler()
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "dist"
            rc = bundler.main(["--repo-root", str(REPO_ROOT), "--out-dir", str(out_dir), "--version", "test"])
            self.assertEqual(rc, 0)
            latest = json.loads((out_dir / "latest_release.json").read_text(encoding="utf-8"))
            self.assertIn("lobby_full", latest)
            self.assertIn("lobby_client", latest)

            lc_zip = Path(latest["lobby_client"]["zip_path"])
            lf_zip = Path(latest["lobby_full"]["zip_path"])
            self.assertLess(lc_zip.stat().st_size, 1024 * 1024, "lobby-client zip should be < 1 MB")

            with zipfile.ZipFile(lc_zip, "r") as zf:
                names = zf.namelist()
            for name in names:
                low = name.lower()
                self.assertNotIn("private", low, f"Private file leaked into lobby-client: {name}")
                self.assertFalse(low.endswith("-key.pem"), f"Key file leaked into lobby-client: {name}")
            self.assertIn("lobby/data/certs/ca.pem", names)
            self.assertIn("lobby/data/certs/test-rsa-public.der", names)
            self.assertIn("tools/Launch-LobbyClient.bat", names)

            with zipfile.ZipFile(lf_zip, "r") as zf:
                lf_names = zf.namelist()
            for name in lf_names:
                low = name.lower()
                self.assertNotIn("private", low, f"Private file leaked into lobby-full: {name}")
                self.assertFalse(low.endswith("-key.pem"), f"Key file leaked into lobby-full: {name}")
                if low.startswith("lobby/data/certs/"):
                    self.assertFalse(
                        low.endswith((".pem", ".der", ".key", ".crt", ".pfx", ".p12")),
                        f"Cert/key file leaked into default lobby-full: {name}",
                    )
            self.assertIn("lobby/data/certs/.gitkeep", lf_names)

            for zpath, key in ((lc_zip, "lobby_client"), (lf_zip, "lobby_full")):
                extract_dir = Path(td) / f"extract_{key}"
                with zipfile.ZipFile(zpath, "r") as zf:
                    zf.extractall(extract_dir)
                ver = bundler.verify_dir(str(extract_dir))
                self.assertTrue(ver["ok"], f"verify_dir failed for {key}: {ver}")

    def test_ensure_rsa_keypair_autogenerates_valid_294b_der(self) -> None:
        from cryptography.hazmat.primitives import serialization

        with tempfile.TemporaryDirectory() as td:
            priv_path = Path(td) / "certs" / "test-rsa-private.pem"
            got_priv, got_pub_pem, got_pub_der = ensure_rsa_keypair(priv_path)
            self.assertEqual(got_priv, priv_path)
            self.assertEqual(got_pub_pem, priv_path.parent / "test-rsa-public.pem")
            self.assertEqual(got_pub_der, priv_path.parent / "test-rsa-public.der")
            self.assertTrue(got_priv.exists())
            self.assertTrue(got_pub_pem.exists())
            self.assertTrue(got_pub_der.exists())

            der_bytes = got_pub_der.read_bytes()
            self.assertEqual(len(der_bytes), 294)
            priv_bytes_first = got_priv.read_bytes()
            rsa_key = serialization.load_pem_private_key(priv_bytes_first, password=None)
            expected_der = rsa_key.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            self.assertEqual(der_bytes, expected_der)

            # Idempotent repeat call keeps existing private key intact
            ensure_rsa_keypair(priv_path)
            self.assertEqual(got_priv.read_bytes(), priv_bytes_first)

            # Removing .der regenerates it from existing private key
            got_pub_der.unlink()
            ensure_rsa_keypair(priv_path)
            self.assertTrue(got_pub_der.exists())
            self.assertEqual(got_priv.read_bytes(), priv_bytes_first)
            self.assertEqual(got_pub_der.read_bytes(), expected_der)

            # Removing private key while leaving stale .der regenerates and overwrites stale .der
            got_priv.unlink()
            got_pub_der.write_bytes(b"stale-der")
            got_pub_pem.write_bytes(b"stale-pem")
            ensure_rsa_keypair(priv_path)
            new_priv_bytes = got_priv.read_bytes()
            new_rsa_key = serialization.load_pem_private_key(new_priv_bytes, password=None)
            new_expected_der = new_rsa_key.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            self.assertEqual(got_pub_der.read_bytes(), new_expected_der)
            self.assertEqual(len(got_pub_der.read_bytes()), 294)
            self.assertNotEqual(got_pub_der.read_bytes(), b"stale-der")
            self.assertNotEqual(got_pub_pem.read_bytes(), b"stale-pem")


if __name__ == "__main__":
    unittest.main()
