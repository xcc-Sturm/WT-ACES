"""Unit tests for Phase D2: FatBLK v1 codec, SQLite AccountStore, BattleBridge map resolver, and mgate room handoff."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from control.mission_gen import AssetCatalog
from lobby.account_store import AccountStore, AuthError
from lobby.battle_bridge import resolve_room_map, resolve_room_vehicles
from lobby.fatblk import (
    TYPE_BOOL,
    TYPE_INT,
    TYPE_INT64,
    TYPE_REAL,
    TYPE_STRING,
    BlkNode,
    BlkParam,
    dump_char_blk,
    load_char_blk,
    lz4_block_compress,
    lz4_block_decompress,
)
from lobby.gateway.rooms import RoomRegistry
from lobby.gateway.rpc import RpcState, dispatch_rpc

CHAR_DIR = REPO_ROOT / "lobby" / "data" / "char-261"


class TestFatBlkCodec(unittest.TestCase):
    def test_lz4_roundtrip_synthetic(self) -> None:
        samples = [
            b"",
            b"A",
            b"hello world",
            b"ABCD" * 200 + b"XYZ123456" * 50 + b"tail",
            bytes(range(256)) * 10,
        ]
        for s in samples:
            comp = lz4_block_compress(s)
            decomp = lz4_block_decompress(comp, len(s))
            self.assertEqual(decomp, s)

    def test_char261_templates_roundtrip(self) -> None:
        for fn in (
            "cln_get_general_blk.bin",
            "cln_upd_entitlements_full.bin",
            "ano_get_public_userstat.bin",
            "cln_get_initial_meta.bin",
        ):
            raw_in = (CHAR_DIR / fn).read_bytes()
            t1 = load_char_blk(raw_in)
            packed = dump_char_blk(t1)
            t2 = load_char_blk(packed)
            self.assertEqual(t1.to_summary_dict(), t2.to_summary_dict(), f"mismatch in {fn}")

    def test_edit_and_serialize_node(self) -> None:
        root = BlkNode(
            params=[
                BlkParam("nick", TYPE_STRING, "CmdrTest"),
                BlkParam("level", TYPE_INT, 42),
                BlkParam("hp", TYPE_REAL, 1.5),
                BlkParam("ok", TYPE_BOOL, True),
                BlkParam("big", TYPE_INT64, 99_999_999_999),
            ],
            blocks=[
                BlkNode(name="childA", params=[BlkParam("k", TYPE_STRING, "v1")]),
                BlkNode(name="childB", params=[BlkParam("k", TYPE_INT, 7)]),
            ],
        )
        root.set_param("nick", TYPE_STRING, "UpdatedNick")
        reloaded = load_char_blk(dump_char_blk(root))
        self.assertEqual(reloaded.get_param("nick"), "UpdatedNick")
        self.assertEqual(reloaded.get_param("level"), 42)
        self.assertAlmostEqual(reloaded.get_param("hp"), 1.5)
        self.assertTrue(reloaded.get_param("ok"))
        self.assertEqual(reloaded.get_param("big"), 99_999_999_999)
        self.assertEqual(reloaded.get_block("childA").get_param("k"), "v1")
        self.assertEqual(reloaded.get_block("childB").get_param("k"), 7)


class TestAccountStore(unittest.TestCase):
    def test_register_auth_wrong_password_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "lobby.sqlite3"
            store = AccountStore(db_path)
            a = store.register_account("alpha@lan.local", "AlphaPass123", nick="CmdrAlpha")
            b = store.register_account("beta@lan.local", "BetaPass456", nick="CmdrBeta")
            self.assertNotEqual(a["user_id"], b["user_id"])
            self.assertGreaterEqual(a["owned_units_count"], 3000)

            with self.assertRaises(AuthError) as ctx:
                store.authenticate("alpha@lan.local", "WrongPass999")
            self.assertEqual(ctx.exception.code, "WRONG_PASSWORD")

            sess = store.authenticate("alpha@lan.local", "AlphaPass123", auto_register=False)
            self.assertEqual(sess["nick"], "CmdrAlpha")
            self.assertEqual(sess["user_id"], a["user_id"])
            self.assertEqual(sess["jwt"].count("."), 2)

            # Edit crew slot & general_blk
            store.assign_crew_unit(a["user_id"], "c2", "germ_pzkpfw_V_ausf_d_panther")
            gen_tree = load_char_blk(store.get_general_blk(a["user_id"]))
            gen_tree.set_param("d2_persist_marker", TYPE_STRING, "saved-across-restart")
            self.assertTrue(store.save_general_blk(a["user_id"], dump_char_blk(gen_tree)))
            store.close()

            # Reopen fresh store instance to verify persistence across restart
            store2 = AccountStore(db_path)
            gen2 = load_char_blk(store2.get_general_blk(a["user_id"]))
            self.assertEqual(gen2.get_param("d2_persist_marker"), "saved-across-restart")

            ent = load_char_blk(store2.build_entitlements_blk(a["user_id"]))
            self.assertEqual(ent.get_param("charDrivenNick"), "CmdrAlpha")
            self.assertEqual(ent.get_param("warpointsPos"), 99_999_999)
            self.assertEqual(ent.get_param("goldBalance"), 999_999)
            self.assertEqual(ent.get_param("unitMaxRank"), 8)

            hangar_names = {n.name for n in ent.get_block("hangar").blocks}
            ur_names = {n.name for n in ent.get_block("unitResearch").blocks}
            self.assertIn("germ_pzkpfw_V_ausf_d_panther", hangar_names)
            self.assertIn("ussr_t_34_85_zis_53", hangar_names)
            self.assertEqual(len(hangar_names & ur_names), 0)

            c2 = ent.get_block("crews").get_block("c2")
            self.assertEqual(c2.get_block("aircrafts").get_param("current"), "germ_pzkpfw_V_ausf_d_panther")

            ustat = load_char_blk(store2.build_public_userstat_blk(b["user_id"]))
            self.assertEqual(ustat.get_param("nick"), "CmdrBeta")
            self.assertEqual(ustat.get_param("userid"), str(b["user_id"]))
            store2.close()

    def test_rename_account_validation_uniqueness_and_fatblk_sync(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "lobby.sqlite3"
            store = AccountStore(db_path)
            try:
                a = store.register_account("r1@lan.local", "Pass1234", nick="OldNickA")
                b = store.register_account("r2@lan.local", "Pass1234", nick="TakenNick")
                sess_a = store.authenticate("r1@lan.local", "Pass1234", auto_register=False)

                # Short-token SSO roundtrip
                st = store.issue_short_token(sess_a["token"])
                self.assertIsNotNone(st)
                self.assertEqual(store.resolve_short_token(st), a["user_id"])
                self.assertIsNone(store.resolve_short_token("nonexistent"))

                # Invalid nick rejected
                for bad in ("a", "x" * 25, "bad<nick>", "bad/nick"):
                    with self.assertRaises(AuthError) as ctx:
                        store.rename_account(a["user_id"], bad)
                    self.assertEqual(ctx.exception.code, "INVALID_NICK")

                # Duplicate nick rejected (case-insensitive)
                with self.assertRaises(AuthError) as ctx:
                    store.rename_account(a["user_id"], "takennick")
                self.assertEqual(ctx.exception.code, "NICK_TAKEN")

                # Valid CJK + ASCII rename persists & updates FatBLK
                updated = store.rename_account(a["user_id"], "坦克指挥官01")
                self.assertEqual(updated["nick"], "坦克指挥官01")
                self.assertEqual(
                    load_char_blk(store.build_entitlements_blk(a["user_id"])).get_param("charDrivenNick"),
                    "坦克指挥官01",
                )
                self.assertEqual(
                    load_char_blk(store.build_public_userstat_blk(a["user_id"])).get_param("nick"),
                    "坦克指挥官01",
                )
                # Ensure b untouched
                self.assertEqual(store.get_account_public(b["user_id"])["nick"], "TakenNick")
            finally:
                store.close()


class TestBattleBridgeHelpers(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = AssetCatalog()

    def test_resolve_room_map(self) -> None:
        cases = [
            ({"name": "avg_poland_Dom"}, "poland", "domination", False),
            ({"name": "avg_eastern_europe_Bttl", "url": "levels/avg_eastern_europe.bin"}, "eastern_europe", "battle", False),
            ({"url": "levels/avg_berlin.bin"}, "berlin", "domination", False),
            ({"name": "avg_rheinland_Conq1"}, "rheinland", "skirmish", False),
            ({"name": "completely_unknown_custom_xyz"}, "poland", "domination", True),
        ]
        for mission, exp_map, exp_mode, exp_fb in cases:
            res = resolve_room_map(mission, self.catalog)
            self.assertEqual(res["map_id"], exp_map, f"map mismatch for {mission}")
            self.assertEqual(res["mode"], exp_mode, f"mode mismatch for {mission}")
            self.assertEqual(res["fallback"], exp_fb, f"fallback mismatch for {mission}")

    def test_resolve_room_vehicles(self) -> None:
        snap = {
            "humans": [
                {
                    "team": 1,
                    "country": "country_germany",
                    "selAirs": {"country_germany": "germ_pzkpfw_v_ausf_d_panther"},
                },
                {
                    "team": 2,
                    "country": "country_ussr",
                    "selAirs": {"country_ussr": "ussr_t_34_85_zis_53"},
                },
            ]
        }
        t1, t2 = resolve_room_vehicles(snap, self.catalog)
        self.assertEqual(t1, ["germ_pzkpfw_v_ausf_d_panther"])
        self.assertEqual(t2, ["ussr_t_34_85_zis_53"])


class TestMroomsSessionHandoff(unittest.TestCase):
    def test_start_session_key_len_and_callback(self) -> None:
        rooms = RoomRegistry(battle_host_urls=["127.0.0.1:20010"])
        captured: dict = {}

        def fake_launch(room_id: int, snapshot: dict) -> dict:
            captured["room_id"] = room_id
            captured["snapshot"] = snapshot
            return {
                "session_id": 777001,
                "room_key": "0123456789abcdef",
                "server_urls": ["192.168.1.50:20010"],
            }

        closed: list[int] = []
        state = RpcState(
            user_id="150226579",
            nick="CmdrAlpha",
            rooms=rooms,
            on_start_session=fake_launch,
            on_room_closed=closed.append,
        )

        resp_create, _ = dispatch_rpc(
            {
                "type": 52,
                "id": 1,
                "data": {
                    "name": "mrooms.create_room",
                    "data": {"size": 16, "public": {"mission": {"name": "avg_eastern_europe_Dom"}}},
                },
            },
            state,
        )
        self.assertEqual(resp_create["error"], 0)
        rid = resp_create["data"]["data"]["roomId"]

        resp_start, notes = dispatch_rpc(
            {"type": 52, "id": 2, "data": {"name": "mrooms.start_session", "data": {"roomId": rid}}},
            state,
        )
        self.assertEqual(resp_start["error"], 0)
        pub = resp_start["data"]["data"]["public"]
        self.assertEqual(pub["sessionId"], 777001)
        self.assertEqual(pub["room_key"], "0123456789abcdef")
        self.assertEqual(len(pub["room_key"]), 16)
        self.assertEqual(captured["room_id"], rid)
        note_names = [n["data"]["name"] for _, n in notes]
        self.assertEqual(
            note_names,
            ["mrooms.on_room_attributes_changed", "mrooms.on_room_member_joined", "mrooms.on_host_notify"],
        )
        self.assertEqual(notes[1][1]["data"]["data"]["public"]["serverURLs"], ["192.168.1.50:20010"])
        self.assertEqual(notes[2][1]["data"]["data"]["message"], "connect-allowed")

        dispatch_rpc({"type": 52, "id": 3, "data": {"name": "mrooms.leave_room", "data": {"roomId": rid}}}, state)
        self.assertEqual(closed, [rid])

    def test_default_room_key_is_16_chars(self) -> None:
        rooms = RoomRegistry()
        r = rooms.create_room(100, "Tester")
        res = rooms.start_session(r["roomId"])
        self.assertIsNotNone(res)
        self.assertEqual(len(res.room_update["public"]["room_key"]), 16)

    def test_async_start_session_no_timeout_and_host_ready_push(self) -> None:
        rooms = RoomRegistry(battle_host_urls=["127.0.0.1:20010"])
        state = RpcState(
            user_id="100",
            nick="Tester",
            rooms=rooms,
            on_start_session=lambda rid, _snap: {
                "room_id": rid,
                "session_id": 888001,
                "room_key": "fedcba9876543210",
                "server_urls": [],
                "defer_host_ready": True,
            },
        )
        resp_create, _ = dispatch_rpc(
            {"type": 52, "id": 1, "data": {"name": "mrooms.create_room", "data": {"size": 16, "public": {}}}},
            state,
        )
        rid = resp_create["data"]["data"]["roomId"]
        resp_start, notes = dispatch_rpc(
            {"type": 52, "id": 2, "data": {"name": "mrooms.start_session", "data": {"roomId": rid}}},
            state,
        )
        pub = resp_start["data"]["data"]["public"]
        self.assertTrue(pub["hasSession"])
        self.assertEqual(pub["sessionId"], 888001)
        self.assertEqual(pub["room_key"], "fedcba9876543210")
        self.assertEqual([n["data"]["name"] for _, n in notes], ["mrooms.on_room_attributes_changed"])

        ready_res = rooms.mark_host_ready(rid, ["127.0.0.1:20010"], session_id=888001)
        self.assertIsNotNone(ready_res)
        self.assertIsNotNone(ready_res.host_joined)
        self.assertEqual(ready_res.host_joined["public"]["serverURLs"], ["127.0.0.1:20010"])
        self.assertIsNotNone(ready_res.host_notify)
        self.assertEqual(ready_res.host_notify["message"], "connect-allowed")

        # Stale session id must be ignored
        self.assertIsNone(rooms.mark_host_ready(rid, ["127.0.0.1:20010"], session_id=999999))

        # Failure rollback clears session state cleanly
        end_res = rooms.end_session(rid)
        self.assertIsNotNone(end_res)
        self.assertFalse(end_res.room_update["public"]["hasSession"])
        self.assertIsNone(rooms.mark_host_ready(rid, ["127.0.0.1:20010"], session_id=888001))


if __name__ == "__main__":
    unittest.main()
