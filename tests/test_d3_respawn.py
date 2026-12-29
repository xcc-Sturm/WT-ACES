"""Unit tests for Phase D3: EconomicState MPI packet builder, AccountStore crews, RoomRegistry players/maxPlayers, map resolution, and LobbyBattleBridge respawn_mode propagation."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from control.mission_gen import AssetCatalog
from lobby.account_store import AccountStore
from lobby.battle_bridge import LobbyBattleBridge, resolve_room_map
from lobby.econ_packet import (
    DEFAULT_USA_CREWS,
    WT_MPI_ECONOMIC_STATE_261,
    WT_MSG_MPI,
    WT_OID_MULTIPLAYER,
    build_economic_state_mpi_packet,
    build_minimal_economic_state_blk,
    build_player_econ_packet,
    encode_lz4_raw_literals,
    encode_pbbd,
)
from lobby.fatblk import load_char_blk, lz4_block_decompress
from lobby.gateway.rooms import RoomRegistry


class TestEconPacketBuilder(unittest.TestCase):
    def test_lz4_raw_literals_and_pbbd_roundtrip(self) -> None:
        raw_blk = build_minimal_economic_state_blk("country_usa", DEFAULT_USA_CREWS, crews_count=21)
        lz4_blob = encode_lz4_raw_literals(raw_blk)
        self.assertEqual(lz4_block_decompress(lz4_blob, len(raw_blk)), raw_blk)

        pbbd = encode_pbbd(raw_blk)
        self.assertEqual(pbbd[:4], b"PBBD")
        ver, sub, rest_len = struct.unpack_from("<HHI", pbbd, 4)
        self.assertEqual((ver, sub), (1, 1))
        self.assertEqual(rest_len, len(pbbd) - 12)
        self.assertEqual(pbbd[12], 0x4C)
        uncomp_len = struct.unpack_from(">I", pbbd, 13)[0]
        self.assertEqual(uncomp_len, len(raw_blk))
        self.assertEqual(lz4_block_decompress(pbbd[17:], uncomp_len), raw_blk)

    def test_economic_state_mpi_packet_header_and_blocks(self) -> None:
        raw_blk = build_minimal_economic_state_blk("country_usa", DEFAULT_USA_CREWS, crews_count=21)
        pkt = build_economic_state_mpi_packet(raw_blk, crews_count=21, es_id=138)
        msg_id, oid, mid = struct.unpack_from("<BHH", pkt, 0)
        self.assertEqual(msg_id, WT_MSG_MPI)
        self.assertEqual(oid, WT_OID_MULTIPLAYER)
        self.assertEqual(mid, WT_MPI_ECONOMIC_STATE_261)

        es_id, crews_cnt, z0, z1, f0, z2, f1, bit_len_hdr = struct.unpack_from("<IIIIIIII", pkt, 5)
        self.assertEqual(es_id, 138)
        self.assertEqual(crews_cnt, 21)
        self.assertEqual((z0, z1, f0, z2, f1), (0, 0, 0x8003, 0, 0x8003))
        self.assertTrue(bit_len_hdr & 0x80000000)

        pbbd = pkt[37:-1]
        self.assertEqual(pbbd[:4], b"PBBD")
        self.assertEqual(pkt[-1], 0)
        uncomp_len = struct.unpack_from(">I", pbbd, 13)[0]
        decoded_raw = lz4_block_decompress(pbbd[17:], uncomp_len)
        root = load_char_blk(decoded_raw)
        self.assertEqual(root.get_param("crewsCount"), 21)
        hangar = root.get_block("hangar")
        crews = root.get_block("crews")
        self.assertIsNotNone(hangar)
        self.assertIsNotNone(crews)
        hangar_names = [b.name for b in hangar.blocks]
        self.assertIn("us_m2a4", hangar_names)
        self.assertIn("us_lvt_a_1", hangar_names)
        self.assertIn("us_m2a4_1st_armor_div", hangar_names)
        crew_names = [b.name for b in crews.blocks]
        self.assertEqual(crew_names, ["c0", "c1", "c20"])
        self.assertEqual(crews.blocks[0].get_param("country"), "country_usa")
        self.assertEqual(crews.blocks[0].get_block("aircrafts").get_param("current"), "us_m2a4")
        self.assertEqual(crews.blocks[1].get_block("aircrafts").get_param("current"), "us_lvt_a_1")


class TestAccountCrewsAndEconBuild(unittest.TestCase):
    def test_default_usa_crews_and_packet_from_store(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = AccountStore(Path(td) / "lobby.sqlite3")
            try:
                acc = store.register_account("tanker@lan.local", "TankPass123", nick="TankerOne")
                uid = int(acc["user_id"])
                country, crews = store.get_account_crews(uid)
                self.assertEqual(country, "country_usa")
                units = [u for _, u in crews]
                self.assertIn("us_m2a4", units)
                self.assertIn("us_lvt_a_1", units)

                pkt = build_player_econ_packet(store, uid)
                msg_id, oid, mid = struct.unpack_from("<BHH", pkt, 0)
                self.assertEqual((msg_id, oid, mid), (0x66, 0x5801, 0xB0B7))
                self.assertEqual(pkt[37:41], b"PBBD")
            finally:
                store.close()


class TestRoomRegistryAndMapResolution(unittest.TestCase):
    def test_room_registry_populates_players_and_max_players(self) -> None:
        reg = RoomRegistry()
        room = reg.create_room(
            150226580,
            "HostOp",
            size=16,
            public={
                "title": "D3 Poland Test",
                "mission": {
                    "name": "poland_Dom",
                    "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                },
            },
        )
        self.assertEqual(room["size"], 16)
        self.assertEqual(room["public"]["players"], 16)
        self.assertEqual(room["public"]["mission"]["maxPlayers"], 16)

        rid = room["roomId"]
        reg.set_attributes(rid, public={"mission": {"name": "poland_Dom"}})
        digest = reg.fetch_digest()[0]
        self.assertEqual(digest["public"]["mission"]["maxPlayers"], 16)

    def test_resolve_room_map_poland_dom(self) -> None:
        catalog = AssetCatalog()
        info = resolve_room_map(
            {
                "name": "poland_Dom",
                "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                "level": "levels/avg_poland.bin",
            },
            catalog,
        )
        self.assertEqual(info["map_id"], "poland")
        self.assertEqual(info["mode"], "domination")
        self.assertFalse(info["fallback"])
        self.assertTrue(str(info["source_mission"]).endswith("poland_dom.blk"))


class TestBattleBridgeRespawnPropagation(unittest.TestCase):
    def test_launch_for_room_passes_respawn_mode_and_econ_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mock_mgr = MagicMock()
            mock_mgr.catalog = AssetCatalog()
            mock_mgr.get_status.return_value = {"state": "IDLE"}
            mock_mgr.start_match.return_value = {
                "state": "RUNNING",
                "active_match": {
                    "runtime_dir": td,
                    "mission": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                },
            }
            bridge = LobbyBattleBridge(
                battle_bind_ip="127.0.0.1",
                battle_advertise_ip="127.0.0.1",
                battle_port=20010,
                respawn_mode=True,
                econ_url="http://127.0.0.1:43173/api/econ-packet",
                runs_root=Path(td) / "runs",
                manager=mock_mgr,
            )
            meta = bridge.launch_for_room(
                1,
                {
                    "size": 16,
                    "public": {
                        "timeLimit": 25,
                        "environment": "Day",
                        "mission": {
                            "name": "poland_Dom",
                            "url": "gamedata/missions/cta/tanks/poland/poland_dom.blk",
                            "level": "levels/avg_poland.bin",
                            "difficulty": "realistic",
                            "scoreLimit": 16000,
                        },
                    },
                    "members": [],
                },
            )
            self.assertTrue(meta["respawn_mode"])
            self.assertEqual(meta["map_id"], "poland")
            mock_mgr.start_match.assert_called_once()
            kwargs = mock_mgr.start_match.call_args.kwargs
            self.assertTrue(kwargs["respawn_mode"])
            off = kwargs["official_mission"]
            self.assertEqual(off["mis_file"], "gamedata/missions/cta/tanks/poland/poland_dom.blk")
            self.assertEqual(off["econ_url"], "http://127.0.0.1:43173/api/econ-packet")
            self.assertEqual(off["level"], "levels/avg_poland.bin")
            self.assertEqual(off["type"], "domination")


if __name__ == "__main__":
    unittest.main()
