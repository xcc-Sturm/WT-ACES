"""Unit tests for Phase D4: SQLite post-match settlement write-back, idempotency, FatBLK reward refresh, RoomRegistry end_session, and LobbyBattleBridge multi-match lifecycle."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from control.mission_gen import AssetCatalog
from lobby.account_store import AccountStore, DEFAULT_SL
from lobby.battle_bridge import LobbyBattleBridge
from lobby.fatblk import load_char_blk
from lobby.gateway.rooms import RoomRegistry


class TestD4AccountSettlementWriteBack(unittest.TestCase):
    def test_idempotent_settlement_rewards_fatblk_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "lobby.sqlite3"
            store = AccountStore(db_path)
            a1 = store.register_account("win@lan.local", "WinPass123", nick="WinnerTank")
            a2 = store.register_account("lose@lan.local", "LosePass123", nick="LoserTank")
            uid1, uid2 = int(a1["user_id"]), int(a2["user_id"])

            payload = {
                "session_id": 1048577,
                "room_id": 1,
                "map_id": "poland",
                "mission": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                "mode": "domination",
                "winner_team": 1,
                "settled_status": 2,
                "team1_tickets": 1000,
                "team2_tickets": 0,
                "duration_sec": 74.5,
                "end_reason": "natural_settle",
                "players": [
                    {
                        "uid": uid1,
                        "nick": "WinnerTank",
                        "army": 1,
                        "spawns": 2,
                        "deaths": 1,
                        "shots_fired": 4,
                        "units_used": ["tankModels/us_m2a4", "tankModels/us_lvt_a_1"],
                    },
                    {
                        "uid": uid2,
                        "nick": "LoserTank",
                        "army": 2,
                        "spawns": 1,
                        "deaths": 1,
                        "shots_fired": 2,
                        "units_used": ["tankModels/germ_pzkpfw_IV_ausf_H"],
                    },
                ],
            }
            res1 = store.record_match_result(payload)
            self.assertTrue(res1["recorded"])
            self.assertFalse(res1["duplicate"])
            self.assertEqual(len(res1["match"]["players"]), 2)

            # Idempotent retry with same session_id must NOT double-count
            res_dup = store.record_match_result(payload)
            self.assertFalse(res_dup["recorded"])
            self.assertTrue(res_dup["duplicate"])
            self.assertEqual(store.matches_count(), 1)

            # Verify reward formulas:
            # Winner: 5000 + 2*500 + 4*100 = 6400 SL; 1500 + 2*150 + 4*30 = 1920 RP
            # Loser:  2000 + 1*500 + 2*100 = 2700 SL;  600 + 1*150 + 2*30 =  810 RP
            p1 = store.get_account_public(uid1)
            p2 = store.get_account_public(uid2)
            self.assertEqual(p1["silver_lions"], DEFAULT_SL + 6400)
            self.assertEqual(p1["research_points"], 1920)
            self.assertEqual(p1["battles_played"], 1)
            self.assertEqual(p1["battles_won"], 1)
            self.assertEqual(p1["battles_lost"], 0)
            self.assertEqual(p1["total_spawns"], 2)
            self.assertEqual(p1["total_deaths"], 1)
            self.assertEqual(p1["total_shots"], 4)

            self.assertEqual(p2["silver_lions"], DEFAULT_SL + 2700)
            self.assertEqual(p2["research_points"], 810)
            self.assertEqual(p2["battles_played"], 1)
            self.assertEqual(p2["battles_won"], 0)
            self.assertEqual(p2["battles_lost"], 1)

            # FatBLK endpoints must immediately reflect updated SL & exp
            ent1 = load_char_blk(store.build_entitlements_blk(uid1))
            self.assertEqual(ent1.get_param("warpointsPos"), DEFAULT_SL + 6400)
            ustat1 = load_char_blk(store.build_public_userstat_blk(uid1))
            self.assertEqual(ustat1.get_param("exp"), 100000 + 1920)

            # Second match persists cumulatively across DB reopen
            store.close()
            store2 = AccountStore(db_path)
            try:
                res2 = store2.record_match_result(
                    {
                        "session_id": 2097153,
                        "room_id": 2,
                        "map_id": "eastern_europe",
                        "mission": "gamedata/missions/cta/tanks/eastern_europe/eastern_europe_dom.blk",
                        "mode": "domination",
                        "winner_team": 1,
                        "settled_status": 2,
                        "duration_sec": 55.0,
                        "players": [
                            {
                                "uid": uid1,
                                "nick": "WinnerTank",
                                "army": 1,
                                "spawns": 1,
                                "deaths": 0,
                                "shots_fired": 3,
                                "units_used": ["tankModels/us_m2a4"],
                            }
                        ],
                    }
                )
                self.assertTrue(res2["recorded"])
                self.assertEqual(store2.matches_count(), 2)
                hist = store2.get_account_matches(uid1)
                self.assertEqual(len(hist["matches"]), 2)
                self.assertEqual(hist["account"]["battles_played"], 2)
                self.assertEqual(hist["account"]["battles_won"], 2)
                # +5000 + 500 + 300 = +5800 SL
                self.assertEqual(hist["account"]["silver_lions"], DEFAULT_SL + 6400 + 5800)
            finally:
                store2.close()

    def test_schema_migration_on_legacy_d2_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "legacy.sqlite3"
            conn = sqlite3.connect(str(db_path))
            conn.executescript(
                """
                CREATE TABLE accounts (
                    user_id INTEGER PRIMARY KEY,
                    login TEXT UNIQUE NOT NULL,
                    nick TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    password_salt TEXT NOT NULL,
                    country TEXT NOT NULL DEFAULT 'CN',
                    lang TEXT NOT NULL DEFAULT 'en',
                    silver_lions INTEGER NOT NULL DEFAULT 99999999,
                    golden_eagles INTEGER NOT NULL DEFAULT 999999,
                    selected_country TEXT NOT NULL DEFAULT 'country_usa',
                    selected_unit TEXT NOT NULL DEFAULT 'us_m2a4',
                    profile_revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                );
                """
            )
            conn.close()
            store = AccountStore(db_path)
            try:
                acc = store.register_account("mig@lan.local", "MigPass123", nick="MigratedOne")
                pub = store.get_account_public(int(acc["user_id"]))
                self.assertEqual(pub["battles_played"], 0)
                self.assertEqual(pub["research_points"], 0)
            finally:
                store.close()


class TestD4RoomSessionResetAndBridge(unittest.TestCase):
    def test_room_end_session_and_restart_second_match(self) -> None:
        reg = RoomRegistry(battle_host_urls=["127.0.0.1:20010"])
        room = reg.create_room(150226580, "HostOp", size=16)
        rid = room["roomId"]
        reg.join_room(rid, 150226581, "PlayerTwo")

        s1 = reg.start_session(rid, session_id_override=1001, room_key_override="0123456789abcdef")
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s1.host_joined)
        self.assertEqual(len(s1.recipients), 2)

        ended = reg.end_session(rid)
        self.assertIsNotNone(ended)
        self.assertEqual(ended.room_update, {"roomId": rid, "public": {"hasSession": False}})
        self.assertIsNotNone(ended.host_left)
        self.assertEqual(ended.host_left["userId"], 900_000_000 + rid)
        self.assertEqual(len(ended.recipients), 2)

        snap = reg.get_room_snapshot(rid)
        self.assertFalse(snap["public"]["hasSession"])
        self.assertNotIn("room_key", snap["public"])

        # Restart a fresh session #2 on the same room
        s2 = reg.start_session(rid, session_id_override=2002, room_key_override="fedcba9876543210")
        self.assertIsNotNone(s2)
        self.assertIsNotNone(s2.host_joined)
        self.assertEqual(s2.room_update["public"]["sessionId"], 2002)

    def test_battle_bridge_settlement_and_session_ended_callbacks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AccountStore(Path(td) / "lobby.sqlite3")
            acc = store.register_account("p1@lan.local", "Pass12345", nick="PilotOne")
            uid = int(acc["user_id"])

            mock_mgr = MagicMock()
            mock_mgr.catalog = AssetCatalog()
            mock_mgr.get_status.return_value = {"state": "IDLE"}
            mock_mgr.start_match.return_value = {
                "state": "RUNNING",
                "active_match": {"runtime_dir": td, "mission": "poland_dom.blk"},
            }
            settled_events: list[dict] = []
            ended_events: list[tuple[int, dict]] = []

            bridge = LobbyBattleBridge(
                battle_bind_ip="127.0.0.1",
                battle_advertise_ip="127.0.0.1",
                battle_port=20010,
                respawn_mode=True,
                runs_root=Path(td) / "runs",
                manager=mock_mgr,
                account_store=store,
                on_settlement_recorded=lambda m: settled_events.append(m),
                on_session_ended=lambda rid, rec: ended_events.append((rid, rec)),
            )
            meta = bridge.launch_for_room(
                7,
                {
                    "size": 16,
                    "public": {
                        "mission": {
                            "name": "poland_Dom",
                            "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                        }
                    },
                    "members": [],
                },
            )
            sid = int(meta["session_id"])

            # Simulate immediate settlement notification from MatchManager
            bridge._handle_match_settled(
                {
                    "session_id": sid,
                    "mission": "poland_dom.blk",
                    "runtime_dir": td,
                    "duration_sec": 42.0,
                    "settled_mission_status": 2,
                    "team1_tickets": 1000,
                    "team2_tickets": 0,
                    "mp_result_team1_win": 1,
                    "mp_result_team2_win": 0,
                    "players": [
                        {
                            "uid": uid,
                            "nick": "PilotOne",
                            "army": 1,
                            "spawns": 1,
                            "deaths": 0,
                            "shots_fired": 2,
                            "units_used": ["tankModels/us_m2a4"],
                        }
                    ],
                }
            )
            self.assertEqual(len(settled_events), 1)
            self.assertEqual(store.matches_count(), 1)

            # Simulate Host process exit finalization (must NOT double-record, MUST fire on_session_ended)
            bridge._handle_match_finalized(
                {
                    "session_id": sid,
                    "mission": "poland_dom.blk",
                    "runtime_dir": td,
                    "duration_sec": 57.0,
                    "settled_mission_status": 2,
                    "team1_tickets": 1000,
                    "team2_tickets": 0,
                    "mp_result_team1_win": 1,
                    "mp_result_team2_win": 0,
                    "players": [],
                }
            )
            self.assertEqual(len(settled_events), 1)
            self.assertEqual(store.matches_count(), 1)
            self.assertEqual(len(ended_events), 1)
            self.assertEqual(ended_events[0][0], 7)
            self.assertIsNone(bridge._active_room_id)
            store.close()


if __name__ == "__main__":
    unittest.main()
