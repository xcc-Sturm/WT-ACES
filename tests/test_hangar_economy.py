"""Unit and HTTP round-trip tests for Hangar /char economy & garage actions."""
from __future__ import annotations

import bz2
import gzip
import http.client
import sqlite3
import struct
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lobby.account_store import AccountStore
from lobby.econ_packet import build_player_econ_packet
from lobby.fatblk import (
    TYPE_BOOL,
    TYPE_INT,
    TYPE_STRING,
    BlkNode,
    BlkParam,
    dump_char_blk,
    load_char_blk,
    lz4_block_compress,
    parse_fatblk,
    serialize_fatblk,
    unpack_char_blk,
)
from lobby.gateway.rooms import RoomRegistry
from lobby.lobby_server import LobbyMetrics, make_auth_handler

CHAR_DIR = REPO_ROOT / "lobby" / "data" / "char-261"
NET_BLK = REPO_ROOT / "lobby" / "data" / "official-production-network.blk"


def pack_client_lz4(node: BlkNode) -> bytes:
    """Encode a FatBLK node using WT 2.61 client /char upload framing (u32_be raw_len + raw LZ4)."""
    raw = serialize_fatblk(node)
    return struct.pack(">I", len(raw)) + lz4_block_compress(raw)


class TestClientCharFraming(unittest.TestCase):
    def test_decode_client_lz4_header_for_all_six_actions(self) -> None:
        samples = [
            BlkNode(params=[BlkParam("country", TYPE_STRING, "country_usa")]),
            BlkNode(
                params=[
                    BlkParam("aircraft", TYPE_STRING, "us_m1a1_hc_usmc_sm"),
                    BlkParam("idx", TYPE_INT, 20),
                ]
            ),
            BlkNode(
                params=[
                    BlkParam("name", TYPE_STRING, "germ_nbfz_VI"),
                    BlkParam("cost", TYPE_INT, 0),
                    BlkParam("costGold", TYPE_INT, 1750),
                ]
            ),
            BlkNode(
                params=[
                    BlkParam("aircraft", TYPE_STRING, "us_m2a4_1st_armor_div"),
                    BlkParam("modification", TYPE_STRING, "37mm_usa_m3_APC_ammo_pack"),
                    BlkParam("open", TYPE_BOOL, True),
                    BlkParam("count", TYPE_INT, 1),
                    BlkParam("cost", TYPE_INT, 500),
                    BlkParam("costGold", TYPE_INT, 40),
                ]
            ),
            BlkNode(
                params=[
                    BlkParam("unit", TYPE_STRING, "us_m2a4_1st_armor_div"),
                    BlkParam("mod", TYPE_STRING, "37mm_usa_m3_APC_ammo_pack"),
                ]
            ),
            BlkNode(
                blocks=[
                    BlkNode(
                        name="germ_pzkpfw_III_ausf_E",
                        params=[BlkParam("new_tank_filter", TYPE_BOOL, False)],
                    )
                ]
            ),
        ]
        for node in samples:
            payload = pack_client_lz4(node)
            decoded = load_char_blk(payload, compr="lz4hc")
            self.assertEqual(decoded.to_summary_dict(), node.to_summary_dict())

    def test_decode_client_bzip2_gzip_and_raw_variants(self) -> None:
        node = BlkNode(params=[BlkParam("marker", TYPE_STRING, "gen-ok")])
        raw = serialize_fatblk(node)

        bz_blob = struct.pack(">I", len(raw)) + bz2.compress(raw)
        self.assertEqual(load_char_blk(bz_blob, compr="bzip2").get_param("marker"), "gen-ok")

        gz_blob = struct.pack(">I", len(raw)) + gzip.compress(raw)
        self.assertEqual(load_char_blk(gz_blob, compr="gzip").get_param("marker"), "gen-ok")

        prefixed_raw = struct.pack(">I", len(raw)) + raw
        self.assertEqual(load_char_blk(prefixed_raw).get_param("marker"), "gen-ok")

        self.assertEqual(load_char_blk(dump_char_blk(node)).get_param("marker"), "gen-ok")
        self.assertEqual(parse_fatblk(unpack_char_blk(raw)).get_param("marker"), "gen-ok")


class TestHangarEconomyPersistence(unittest.TestCase):
    def _new_store(self, td: str) -> tuple[Path, AccountStore, int]:
        db_path = Path(td) / "lobby.sqlite3"
        store = AccountStore(db_path)
        acc = store.register_account("hangar@lan.local", "Pass1234", nick="HangarTester")
        return db_path, store, int(acc["user_id"])

    def test_buy_slot_train_holiday_and_econ_packet(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            try:
                # 1. Buy a new USA crew slot -> c21
                r1 = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_buy_slot",
                    {"compr": "lz4hc"},
                    pack_client_lz4(BlkNode(params=[BlkParam("country", TYPE_STRING, "country_usa")])),
                )
                self.assertTrue(r1["changed"])

                # 2. Assign tank to c21 via idx=21
                r2 = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_train_aircraft",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("aircraft", TYPE_STRING, "us_m1a1_hc_usmc_sm"),
                                BlkParam("idx", TYPE_INT, 21),
                            ]
                        )
                    ),
                )
                self.assertTrue(r2["changed"])

                # Verify econ packet reflects newly bought active slot c21 (crewsCount >= 22)
                pkt = build_player_econ_packet(store, uid, country="country_usa")
                crews_count = struct.unpack_from("<I", pkt, 9)[0]
                self.assertGreaterEqual(crews_count, 22)

                # 3. Assign us_halftrack_m15 to c1 via idx=1, and move us_m1a1_hc_usmc_sm to c20 (dedup from c21)
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_train_aircraft",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("aircraft", TYPE_STRING, "us_halftrack_m15"),
                                BlkParam("idx", TYPE_INT, 1),
                            ]
                        )
                    ),
                )
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_train_aircraft",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("aircraft", TYPE_STRING, "us_m1a1_hc_usmc_sm"),
                                BlkParam("idx", TYPE_INT, 20),
                            ]
                        )
                    ),
                )

                # 4. Send c1 to holiday (aircraft="")
                r_hol = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_train_aircraft",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("aircraft", TYPE_STRING, ""),
                                BlkParam("idx", TYPE_INT, 1),
                            ]
                        )
                    ),
                )
                self.assertTrue(r_hol["changed"])
            finally:
                store.close()

            # Reopen and verify FatBLK entitlements
            store2 = AccountStore(db_path)
            try:
                ent = load_char_blk(store2.build_entitlements_blk(uid))
                crews_blk = ent.get_block("crews")
                names = [b.name for b in crews_blk.blocks]
                self.assertIn("c21", names)
                self.assertEqual(names[-1], "c21")
                c21 = crews_blk.get_block("c21")
                self.assertEqual(c21.get_param("country"), "country_usa")
                self.assertIsNotNone(c21.get_block("commander"))
                self.assertIsNone(c21.get_block("aircrafts").get_param("current"))
                c20 = crews_blk.get_block("c20")
                self.assertEqual(c20.get_block("aircrafts").get_param("current"), "us_m1a1_hc_usmc_sm")
                c1 = crews_blk.get_block("c1")
                self.assertIsNone(c1.get_block("aircrafts").get_param("current"))
            finally:
                store2.close()

    def test_buy_vehicle_and_currency_deduction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            # Simulate an unowned vehicle so the cln_buy_aircraft flow remains tested
            with store._conn:
                store._conn.execute(
                    "DELETE FROM account_owned_units WHERE user_id=? AND unit_id=?",
                    (uid, "germ_nbfz_VI"),
                )
            before = store.get_account_public(uid)
            r = store.handle_crew_or_unit_mutation(
                uid,
                "cln_buy_aircraft",
                {"compr": "lz4hc"},
                pack_client_lz4(
                    BlkNode(
                        params=[
                            BlkParam("name", TYPE_STRING, "germ_nbfz_VI"),
                            BlkParam("cost", TYPE_INT, 12000),
                            BlkParam("costGold", TYPE_INT, 1750),
                        ]
                    )
                ),
            )
            self.assertTrue(r["changed"])
            store.close()

            store2 = AccountStore(db_path)
            after = store2.get_account_public(uid)
            self.assertEqual(after["silver_lions"], before["silver_lions"] - 12000)
            self.assertEqual(after["golden_eagles"], before["golden_eagles"] - 1750)
            ent = load_char_blk(store2.build_entitlements_blk(uid))
            hangar_names = {b.name for b in ent.get_block("hangar").blocks}
            ur_names = {b.name for b in ent.get_block("unitResearch").blocks}
            self.assertIn("germ_nbfz_VI", hangar_names)
            self.assertNotIn("germ_nbfz_VI", ur_names)
            store2.close()

    def test_research_buy_disable_reenable_modifications_and_expendable_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            unit = "us_m2a4_1st_armor_div"
            mod = "37mm_usa_m3_APC_ammo_pack"

            # Set researchable mod
            r_res = store.handle_crew_or_unit_mutation(
                uid,
                "cln_set_researchable",
                {"compr": "lz4hc"},
                pack_client_lz4(
                    BlkNode(params=[BlkParam("unit", TYPE_STRING, unit), BlkParam("mod", TYPE_STRING, mod)])
                ),
            )
            self.assertTrue(r_res["changed"])
            ent1 = load_char_blk(store.build_entitlements_blk(uid))
            self.assertEqual(ent1.get_block("hangar").get_block(unit).get_param("investMode"), mod)

            # Buy modification -> moves from modsResearch to modifications, clears investMode
            r_buy = store.handle_crew_or_unit_mutation(
                uid,
                "cln_buy_modification",
                {"compr": "lz4hc"},
                pack_client_lz4(
                    BlkNode(
                        params=[
                            BlkParam("aircraft", TYPE_STRING, unit),
                            BlkParam("modification", TYPE_STRING, mod),
                            BlkParam("open", TYPE_BOOL, True),
                            BlkParam("count", TYPE_INT, 1),
                            BlkParam("cost", TYPE_INT, 500),
                            BlkParam("costGold", TYPE_INT, 40),
                        ]
                    )
                ),
            )
            self.assertTrue(r_buy["changed"])

            # Disable pre-owned normal mod & pre-owned expendable mod (template count=30)
            r_dis = store.handle_crew_or_unit_mutation(
                uid,
                "cln_enable_modifications",
                {"compr": "lz4hc"},
                pack_client_lz4(
                    BlkNode(
                        blocks=[
                            BlkNode(
                                name="germ_pzkpfw_III_ausf_E",
                                params=[
                                    BlkParam("new_tank_filter", TYPE_BOOL, False),
                                    BlkParam("tank_medical_kit_expendable", TYPE_BOOL, False),
                                ],
                            )
                        ]
                    )
                ),
            )
            self.assertTrue(r_dis["changed"])
            store.close()

            # Reopen and assert strict aces.exe param order, companion shell unlock,
            # cleared binaryDataMetainfo, and preserved expendable count
            store2 = AccountStore(db_path)
            try:
                ent2 = load_char_blk(store2.build_entitlements_blk(uid))
                bm = ent2.get_block("binaryDataMetainfo")
                self.assertIsNotNone(bm)
                self.assertEqual(len(bm.params), 0)
                self.assertEqual(len(bm.blocks), 0)

                self.assertIsNone(ent2.get_block("hangar").get_block(unit).get_param("investMode"))
                mods_blk = ent2.get_block("modifications")
                mr_names = {b.name for b in ent2.get_block("modsResearch").blocks}

                # Parent ammo pack: enabled=True must be omitted -> [("count", 12, 1)]
                bought = mods_blk.get_block(f"{unit}_{mod}")
                self.assertIsNotNone(bought)
                self.assertEqual([(p.name, p.ptype, p.value) for p in bought.params], [("count", 12, 1)])
                self.assertNotIn(f"{unit}_{mod}", mr_names)

                # Companion shell mod automatically unlocked with persist=True, count=30!
                shell = mods_blk.get_block(f"{unit}_37mm_usa_m3_APC")
                self.assertIsNotNone(shell)
                self.assertEqual(
                    [(p.name, p.ptype, p.value) for p in shell.params],
                    [("persist", 9, True), ("count", 12, 30)],
                )

                # Disabled normal mod: enabled MUST precede count!
                filt = mods_blk.get_block("germ_pzkpfw_III_ausf_E_new_tank_filter")
                self.assertIsNotNone(filt)
                self.assertEqual(
                    [(p.name, p.ptype, p.value) for p in filt.params],
                    [("enabled", 9, False), ("count", 12, 1)],
                )

                # Disabled expendable mod: persist -> enabled -> count, count=30 preserved!
                med = mods_blk.get_block("germ_pzkpfw_III_ausf_E_tank_medical_kit_expendable")
                self.assertIsNotNone(med)
                self.assertEqual(
                    [(p.name, p.ptype, p.value) for p in med.params],
                    [("persist", 9, True), ("enabled", 9, False), ("count", 12, 30)],
                )

                # Re-enable new_tank_filter -> enabled omitted again
                store2.handle_crew_or_unit_mutation(
                    uid,
                    "cln_enable_modifications",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            blocks=[
                                BlkNode(
                                    name="germ_pzkpfw_III_ausf_E",
                                    params=[BlkParam("new_tank_filter", TYPE_BOOL, True)],
                                )
                            ]
                        )
                    ),
                )
                ent3 = load_char_blk(store2.build_entitlements_blk(uid))
                filt3 = ent3.get_block("modifications").get_block("germ_pzkpfw_III_ausf_E_new_tank_filter")
                self.assertEqual([(p.name, p.ptype, p.value) for p in filt3.params], [("count", 12, 1)])
            finally:
                store2.close()

    def test_ammo_pack_companion_unlock_buy_all_and_unowned_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            try:
                # 1. Buying 120mm_M829A_APDS_FS_ammo_pack unlocks 120mm_M829A_APDS_FS
                store.buy_modification(uid, "us_m1a2_sep3_abrams", "120mm_M829A_APDS_FS_ammo_pack", count=1)
                # 2. Buying 45mm_AP_1942_ammo_pack on cn_bt_5 unlocks 45mm_ussr_AP_1942
                store.buy_modification(uid, "cn_bt_5", "45mm_AP_1942_ammo_pack", count=1)
                # 3. Buying expendable increments count (capped at max_count=30)
                store.buy_modification(uid, "us_m2a4_1st_armor_div", "tank_medical_kit_expendable", count=3)
                store.buy_modification(uid, "us_m2a4_1st_armor_div", "tank_medical_kit_expendable", count=5)

                # 4. Test Drive cln_enable_modifications with False on unowned us_m8_scott_snowball mods must NOT mint ownership
                res = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_enable_modifications",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            blocks=[
                                BlkNode(
                                    name="us_m8_scott_snowball",
                                    params=[
                                        BlkParam("tank_tool_kit", TYPE_BOOL, False),
                                        BlkParam("new_tank_tracks", TYPE_BOOL, False),
                                        BlkParam("premExpMul", TYPE_BOOL, False),
                                        # 75mm_usa_HE is a free default mod on us_m8_scott_snowball -> allowed
                                        BlkParam("75mm_usa_HE", TYPE_BOOL, False),
                                    ],
                                )
                            ]
                        )
                    ),
                )
                self.assertTrue(res["changed"])

                # 5. cln_buy_all_modification on us_m1a2_sep3_abrams unlocks all mods + shells + medkit, skips premExpMul
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_buy_all_modification",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("unit", TYPE_STRING, "us_m1a2_sep3_abrams"),
                                BlkParam("forceOpen", TYPE_BOOL, True),
                                BlkParam("cost", TYPE_INT, 0),
                                BlkParam("costGold", TYPE_INT, 5000),
                            ]
                        )
                    ),
                )

                ent = load_char_blk(store.build_entitlements_blk(uid))
                mods = ent.get_block("modifications")
                # Check Abrams shells & medkit
                for sh in ("120mm_M829A_APDS_FS", "120mm_M908_HE_OR", "120mm_DM_HEAT_FS", "120mm_xm1147_HE", "tank_medical_kit_expendable"):
                    blk = mods.get_block(f"us_m1a2_sep3_abrams_{sh}")
                    self.assertIsNotNone(blk, f"missing {sh}")
                    self.assertEqual([(p.name, p.ptype, p.value) for p in blk.params], [("persist", 9, True), ("count", 12, 30)])
                self.assertIsNone(mods.get_block("us_m1a2_sep3_abrams_premExpMul"))

                # Check cn_bt_5 companion shell
                bt5_sh = mods.get_block("cn_bt_5_45mm_ussr_AP_1942")
                self.assertIsNotNone(bt5_sh)
                self.assertEqual(bt5_sh.get_param("count"), 30)

                # Check expendable increment 3 + 5 = 8
                m2a4_med = mods.get_block("us_m2a4_1st_armor_div_tank_medical_kit_expendable")
                self.assertIsNotNone(m2a4_med)
                self.assertEqual(m2a4_med.get_param("count"), 8)

                # Check unowned Test Drive mods were NOT minted
                self.assertIsNone(mods.get_block("us_m8_scott_snowball_tank_tool_kit"))
                self.assertIsNone(mods.get_block("us_m8_scott_snowball_new_tank_tracks"))
                self.assertIsNone(mods.get_block("us_m8_scott_snowball_premExpMul"))
                self.assertIsNotNone(mods.get_block("us_m8_scott_snowball_75mm_usa_HE"))
                self.assertFalse(mods.get_block("us_m8_scott_snowball_75mm_usa_HE").get_param("enabled"))
            finally:
                store.close()

    def test_cln_update_loadout_and_legacy_db_cleanup_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            try:
                upd_node = BlkNode(
                    blocks=[
                        BlkNode(
                            name="hangar",
                            blocks=[
                                BlkNode(
                                    name="us_m1a2_sep3_abrams",
                                    params=[
                                        BlkParam("lastWeapon", TYPE_STRING, "tank_weapon_preset_default"),
                                        BlkParam("lastBullets0", TYPE_STRING, "NATO_APDS_FS"),
                                        BlkParam("lastBullets1", TYPE_STRING, "120mm_M829A_APDS_FS"),
                                    ],
                                )
                            ],
                        )
                    ]
                )
                r = store.apply_cln_update(uid, {"compr": "lz4hc"}, pack_client_lz4(upd_node))
                self.assertTrue(r["changed"])
                # Put Abrams in c1 so econ_packet includes it
                store.assign_crew_unit(uid, "c1", "us_m1a2_sep3_abrams")
            finally:
                store.close()

            # Simulate legacy DB state: insert bogus count=0/enabled=0 row + owned ammo pack without child shell
            conn = sqlite3.connect(str(db_path))
            with conn:
                conn.execute(
                    "INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist) VALUES (?, ?, ?, 1, 0, 0, 0)",
                    (uid, "us_m8_scott_snowball", "new_tank_brakes"),
                )
                conn.execute(
                    "INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist) VALUES (?, ?, ?, 1, 1, 1, 0)",
                    (uid, "us_m1a2_sep3_abrams", "120mm_M829A_APDS_FS_ammo_pack"),
                )
            conn.close()

            store2 = AccountStore(db_path)
            try:
                ent = load_char_blk(store2.build_entitlements_blk(uid))
                hnode = ent.get_block("hangar").get_block("us_m1a2_sep3_abrams")
                self.assertEqual(hnode.get_param("lastBullets1"), "120mm_M829A_APDS_FS")
                mods = ent.get_block("modifications")
                self.assertIsNone(mods.get_block("us_m8_scott_snowball_new_tank_brakes"))
                self.assertIsNotNone(mods.get_block("us_m1a2_sep3_abrams_120mm_M829A_APDS_FS"))
                self.assertEqual(mods.get_block("us_m1a2_sep3_abrams_120mm_M829A_APDS_FS").get_param("count"), 30)

                # Verify econ_packet includes mods and lastBullets1!
                pkt = build_player_econ_packet(store2, uid, country="country_usa")
                pbbd_off = pkt.find(b"PBBD")
                self.assertGreater(pbbd_off, 0)
                blk_off = pbbd_off + 12
                blk_payload = pkt[blk_off:-1]  # strip trailing 0x00
                ep_tree = load_char_blk(blk_payload)
                self.assertEqual(
                    ep_tree.get_block("hangar").get_block("us_m1a2_sep3_abrams").get_param("lastBullets1"),
                    "120mm_M829A_APDS_FS",
                )
                self.assertIsNotNone(
                    ep_tree.get_block("modifications").get_block("us_m1a2_sep3_abrams_120mm_M829A_APDS_FS")
                )
            finally:
                store2.close()

    def test_unit_enabled_modifications_and_disable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            _db_path, store, uid = self._new_store(td)
            try:
                unit = "us_m1a2_sep3_abrams"
                store.buy_modification(uid, unit, "modern_tank_laser_rangefinder", count=1)
                store.buy_modification(uid, unit, "new_tank_tracks", count=1)
                store.buy_modification(uid, unit, "new_tank_brakes", count=1)
                store.buy_modification(uid, unit, "premExpMul", count=1)
                store.set_modifications_enabled(uid, {unit: {"new_tank_brakes": False}})
                mods = store.get_unit_enabled_modifications(uid, unit)
                self.assertIn("modern_tank_laser_rangefinder", mods)
                self.assertIn("new_tank_tracks", mods)
                self.assertNotIn("new_tank_brakes", mods)
                self.assertNotIn("premExpMul", mods)
                self.assertNotIn("allowPremDecals", mods)
            finally:
                store.close()

    def test_all_shop_vehicles_unlocked_and_legacy_backfill(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            try:
                ent = load_char_blk(store.build_entitlements_blk(uid))
                hangar_names = {b.name for b in ent.get_block("hangar").blocks}
                ur_names = {b.name for b in ent.get_block("unitResearch").blocks}
                self.assertGreaterEqual(len(hangar_names), 3342)
                self.assertEqual(len(hangar_names & ur_names), 0)
                for expected in (
                    "germ_pzkpfw_Maus",
                    "germ_panther_II",
                    "ussr_object_279",
                    "ussr_is_7",
                    "ka_50",
                    "f_14a_iriaf",
                    "f-4s",
                    "jp_battleship_yamato",
                    "us_battlecruiser_alaska_class",
                ):
                    self.assertIn(expected, hangar_names)

                # Simulate legacy account with stale lowercased duplicate and sparse owned list
                with store._conn:
                    store._conn.execute("DELETE FROM account_owned_units WHERE user_id=?", (uid,))
                    store._conn.execute(
                        "INSERT INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
                        (uid, "germ_panther_ii"),
                    )
                    store._conn.execute(
                        "INSERT INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
                        (uid, "us_m2a4"),
                    )
                store.close()

                store2 = AccountStore(db_path)
                try:
                    rows = {
                        r[0]
                        for r in store2._conn.execute(
                            "SELECT unit_id FROM account_owned_units WHERE user_id=?", (uid,)
                        ).fetchall()
                    }
                    self.assertNotIn("germ_panther_ii", rows)
                    self.assertIn("germ_panther_II", rows)
                    self.assertGreaterEqual(len(rows), 3342)
                finally:
                    store2.close()
                return
            except Exception:
                store.close()
                raise

    def test_263_price_catalog_new_vehicles_and_new_ammo_weapons(self) -> None:
        import bz2

        from lobby.fatblk import parse_fatblk

        price_path = CHAR_DIR / "cln_get_price_ex.bin"
        raw = price_path.read_bytes()
        self.assertEqual(raw[0:1], b"b")
        tree = parse_fatblk(bz2.decompress(raw[5:]))

        for root_name in ("Common", "Chinese"):
            ac_blk = tree.get_block(root_name).get_block("aircrafts")
            self.assertIsNotNone(ac_blk)
            ac_map = {b.name: b for b in ac_blk.blocks}
            self.assertGreaterEqual(len(ac_map), 3520)
            for new_unit in (
                "f_35a_germany",
                "cn_vn_20",
                "it_c1_ariete_hitfact_mk2",
                "fr_vbci_philoctetes",
                "germ_leopard_1a3",
            ):
                self.assertIn(new_unit, ac_map, f"{root_name} missing {new_unit}")
                ub = ac_map[new_unit]
                for sub in ("repair", "weapons", "mods", "spare", "specialization"):
                    self.assertIsNotNone(ub.get_block(sub), f"{root_name}.{new_unit} missing {sub}")
            ef_node = ac_map["ef_2000a_aesa"]
            self.assertIn("de_aim2000", {m.name for m in ef_node.get_block("mods").blocks})
            self.assertIn("bombguns_uk_600lb_bl755", {w.name for w in ef_node.get_block("weapons").blocks})
            f15_node = ac_map["f_15ex"]
            self.assertIn("us_aim_9x_block_2", {m.name for m in f15_node.get_block("mods").blocks})

        with tempfile.TemporaryDirectory() as td:
            db_path, store, uid = self._new_store(td)
            try:
                # 1. Research / buy / buy_all / disable / re-enable on new 2.63 jet f_35a_germany
                res = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_set_researchable",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            params=[
                                BlkParam("unit", TYPE_STRING, "f_35a_germany"),
                                BlkParam("mod", TYPE_STRING, "new_compressor_jet"),
                            ],
                        )
                    ),
                )
                self.assertTrue(res["changed"])
                ent = load_char_blk(store.build_entitlements_blk(uid))
                hmap = {b.name: b for b in ent.get_block("hangar").blocks}
                self.assertEqual(hmap["f_35a_germany"].get_param("investMode"), "new_compressor_jet")

                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_buy_modification",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            params=[
                                BlkParam("aircraft", TYPE_STRING, "f_35a_germany"),
                                BlkParam("modification", TYPE_STRING, "new_compressor_jet"),
                                BlkParam("count", TYPE_INT, 1),
                            ],
                        )
                    ),
                )
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_buy_all_modification",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            params=[
                                BlkParam("unit", TYPE_STRING, "f_35a_germany"),
                                BlkParam("forceOpen", TYPE_BOOL, True),
                            ],
                        )
                    ),
                )
                self.assertIn("new_compressor_jet", store.get_unit_enabled_modifications(uid, "f_35a_germany"))
                self.assertIn("hp_105_jet", store.get_unit_enabled_modifications(uid, "f_35a_germany"))

                # Disable & re-enable on f_35a_germany
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_enable_modifications",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            blocks=[
                                BlkNode(
                                    name="f_35a_germany",
                                    params=[BlkParam("new_compressor_jet", TYPE_BOOL, False)],
                                )
                            ],
                        )
                    ),
                )
                self.assertNotIn("new_compressor_jet", store.get_unit_enabled_modifications(uid, "f_35a_germany"))
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_enable_modifications",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            blocks=[
                                BlkNode(
                                    name="f_35a_germany",
                                    params=[BlkParam("new_compressor_jet", TYPE_BOOL, True)],
                                )
                            ],
                        )
                    ),
                )
                self.assertIn("new_compressor_jet", store.get_unit_enabled_modifications(uid, "f_35a_germany"))

                # 2. Free default modification toggle on 2.63 fr_vbci_philoctetes persists across restart
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_enable_modifications",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            name="",
                            blocks=[
                                BlkNode(
                                    name="fr_vbci_philoctetes",
                                    params=[BlkParam("tank_tool_kit", TYPE_BOOL, False)],
                                )
                            ],
                        )
                    ),
                )
                self.assertNotIn("tank_tool_kit", store.get_unit_enabled_modifications(uid, "fr_vbci_philoctetes"))

                # 3. Tank ammo pack auto-unlocks child expendable ammo on new 2.63 tank cn_vn_20
                store.buy_modification(uid, "cn_vn_20", "30mm_2a42_APDS_FS_ammo_pack", count=1)
                ent_vn = load_char_blk(store.build_entitlements_blk(uid))
                mmap_vn = {b.name: b for b in ent_vn.get_block("modifications").blocks}
                child_key = "cn_vn_20_30mm_2a42_APDS_FS"
                self.assertIn(child_key, mmap_vn)
                self.assertTrue(bool(mmap_vn[child_key].get_param("persist", False)))
                self.assertGreaterEqual(int(mmap_vn[child_key].get_param("count", 0)), 30)

                # Buy additional expendable ammo on cn_vn_20
                store.buy_modification(uid, "cn_vn_20", "30mm_2a42_APDS_FS", count=5)
                ent_vn2 = load_char_blk(store.build_entitlements_blk(uid))
                mmap_vn2 = {b.name: b for b in ent_vn2.get_block("modifications").blocks}
                self.assertGreaterEqual(int(mmap_vn2[child_key].get_param("count", 0)), 30)

                # 4. Existing vehicle ef_2000a_aesa: new 2.63 mod de_aim2000 & accumulating weapon purchases
                store.buy_modification(uid, "ef_2000a_aesa", "de_aim2000", count=1)
                self.assertIn("de_aim2000", store.get_unit_enabled_modifications(uid, "ef_2000a_aesa"))
                for qty in (3, 4):
                    store.handle_crew_or_unit_mutation(
                        uid,
                        "cln_buy_weapon",
                        {"compr": "lz4hc"},
                        pack_client_lz4(
                            BlkNode(
                                name="",
                                params=[
                                    BlkParam("aircraft", TYPE_STRING, "ef_2000a_aesa"),
                                    BlkParam("weapon", TYPE_STRING, "bombguns_uk_600lb_bl755"),
                                    BlkParam("count", TYPE_INT, qty),
                                ],
                            )
                        ),
                    )
                ent_ef = load_char_blk(store.build_entitlements_blk(uid))
                wmap_ef = {b.name: b for b in ent_ef.get_block("weapons").blocks}
                wkey = "ef_2000a_aesa_bombguns_uk_600lb_bl755"
                self.assertIn(wkey, wmap_ef)
                self.assertEqual(int(wmap_ef[wkey].get_param("count", 0)), 7)
                store.close()

                # Verify fr_vbci_philoctetes disabled free mod survived restart cleanup
                store2 = AccountStore(db_path)
                try:
                    row = store2._conn.execute(
                        "SELECT count, enabled FROM account_unit_mods WHERE user_id=? AND unit_id=? AND mod_id=?",
                        (uid, "fr_vbci_philoctetes", "tank_tool_kit"),
                    ).fetchone()
                    self.assertIsNotNone(row)
                    self.assertEqual(int(row["count"]), 1)
                    self.assertEqual(int(row["enabled"]), 0)
                    self.assertNotIn(
                        "tank_tool_kit",
                        store2.get_unit_enabled_modifications(uid, "fr_vbci_philoctetes"),
                    )
                finally:
                    store2.close()
                return
            except Exception:
                store.close()
                raise


class TestCharHttpRoundTrip(unittest.TestCase):
    def test_all_six_actions_return_updated_entitlements_blk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rt = Path(td)
            store = AccountStore(rt / "lobby.sqlite3")
            acc = store.register_account("http@lan.local", "HttpPass1", nick="HttpTester")
            uid = str(acc["user_id"])
            rooms = RoomRegistry()
            metrics = LobbyMetrics(rt, rooms, store, None)
            handler_cls = make_auth_handler(metrics, store, CHAR_DIR, NET_BLK)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                def post_char(action: str, node: BlkNode, compr: str = "lz4hc") -> BlkNode:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                    body = pack_client_lz4(node)
                    conn.request(
                        "POST",
                        "/char",
                        body=body,
                        headers={
                            "action": action,
                            "compr": compr,
                            "userid": uid,
                            "transactid": "12345",
                            "Content-Type": "application/octet-stream",
                        },
                    )
                    resp = conn.getresponse()
                    raw = resp.read()
                    self.assertEqual(resp.status, 200, f"{action} status={resp.status}")
                    self.assertEqual(resp.getheader("result"), "0")
                    self.assertEqual(resp.getheader("transactid"), "12345")
                    self.assertIsNone(resp.getheader("userid"))
                    self.assertEqual(raw[:1], b"\x4c", f"{action} must return 0x4C FatBLK")
                    conn.close()
                    return load_char_blk(raw)

                # 1. cln_buy_slot
                ent = post_char("cln_buy_slot", BlkNode(params=[BlkParam("country", TYPE_STRING, "country_usa")]))
                self.assertIsNotNone(ent.get_block("crews").get_block("c21"))

                # 2. cln_train_aircraft
                ent = post_char(
                    "cln_train_aircraft",
                    BlkNode(
                        params=[
                            BlkParam("aircraft", TYPE_STRING, "us_halftrack_m15"),
                            BlkParam("idx", TYPE_INT, 21),
                        ]
                    ),
                )
                self.assertEqual(
                    ent.get_block("crews").get_block("c21").get_block("aircrafts").get_param("current"),
                    "us_halftrack_m15",
                )

                # 3. cln_buy_aircraft
                ent = post_char(
                    "cln_buy_aircraft",
                    BlkNode(
                        params=[
                            BlkParam("name", TYPE_STRING, "germ_nbfz_VI"),
                            BlkParam("cost", TYPE_INT, 0),
                            BlkParam("costGold", TYPE_INT, 1750),
                        ]
                    ),
                )
                self.assertIsNotNone(ent.get_block("hangar").get_block("germ_nbfz_VI"))

                # 4. cln_set_researchable
                ent = post_char(
                    "cln_set_researchable",
                    BlkNode(
                        params=[
                            BlkParam("unit", TYPE_STRING, "us_m2a4_1st_armor_div"),
                            BlkParam("mod", TYPE_STRING, "new_tank_brakes"),
                        ]
                    ),
                )
                self.assertEqual(
                    ent.get_block("hangar").get_block("us_m2a4_1st_armor_div").get_param("investMode"),
                    "new_tank_brakes",
                )

                # 5. cln_buy_modification
                ent = post_char(
                    "cln_buy_modification",
                    BlkNode(
                        params=[
                            BlkParam("aircraft", TYPE_STRING, "us_m2a4_1st_armor_div"),
                            BlkParam("modification", TYPE_STRING, "new_tank_brakes"),
                            BlkParam("open", TYPE_BOOL, True),
                            BlkParam("count", TYPE_INT, 1),
                            BlkParam("cost", TYPE_INT, 300),
                            BlkParam("costGold", TYPE_INT, 25),
                        ]
                    ),
                )
                self.assertIsNotNone(
                    ent.get_block("modifications").get_block("us_m2a4_1st_armor_div_new_tank_brakes")
                )

                # 6. cln_enable_modifications
                ent = post_char(
                    "cln_enable_modifications",
                    BlkNode(
                        blocks=[
                            BlkNode(
                                name="germ_pzkpfw_III_ausf_E",
                                params=[BlkParam("new_tank_filter", TYPE_BOOL, False)],
                            )
                        ]
                    ),
                )
                self.assertFalse(
                    ent.get_block("modifications")
                    .get_block("germ_pzkpfw_III_ausf_E_new_tank_filter")
                    .get_param("enabled")
                )

                # 7. cln_buy_all_modification over HTTP returns 0x4C FatBLK with all Abrams mods & shells
                ent = post_char(
                    "cln_buy_all_modification",
                    BlkNode(
                        params=[
                            BlkParam("unit", TYPE_STRING, "us_m1a2_sep3_abrams"),
                            BlkParam("forceOpen", TYPE_BOOL, True),
                            BlkParam("cost", TYPE_INT, 0),
                            BlkParam("costGold", TYPE_INT, 5000),
                        ]
                    ),
                )
                self.assertIsNotNone(
                    ent.get_block("modifications").get_block("us_m1a2_sep3_abrams_120mm_M829A_APDS_FS")
                )
                self.assertEqual(len(ent.get_block("binaryDataMetainfo").blocks), 0)

                # 8. cln_update over HTTP returns !OK and persists lastBullets1
                upd_node = BlkNode(
                    blocks=[
                        BlkNode(
                            name="hangar",
                            blocks=[
                                BlkNode(
                                    name="us_m1a2_sep3_abrams",
                                    params=[BlkParam("lastBullets1", TYPE_STRING, "120mm_M829A_APDS_FS")],
                                )
                            ],
                        )
                    ]
                )
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request(
                    "POST",
                    "/char",
                    body=pack_client_lz4(upd_node),
                    headers={
                        "action": "cln_update",
                        "compr": "lz4hc",
                        "userid": uid,
                        "Content-Type": "application/octet-stream",
                    },
                )
                resp = conn.getresponse()
                upd_raw = resp.read()
                self.assertEqual(resp.status, 200)
                self.assertEqual(upd_raw, b"!OK")
                conn.close()
                self.assertEqual(
                    load_char_blk(store.build_entitlements_blk(int(uid)))
                    .get_block("hangar")
                    .get_block("us_m1a2_sep3_abrams")
                    .get_param("lastBullets1"),
                    "120mm_M829A_APDS_FS",
                )

                # 9. cln_set_general_blk with client lz4hc framing
                gen_node = load_char_blk(store.get_general_blk(int(uid)))
                gen_node.set_param("http_lz4_marker", TYPE_STRING, "persisted")
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                conn.request(
                    "POST",
                    "/char",
                    body=pack_client_lz4(gen_node),
                    headers={
                        "action": "cln_set_general_blk",
                        "compr": "lz4hc",
                        "userid": uid,
                        "Content-Type": "application/octet-stream",
                    },
                )
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 200)
                conn.close()
                self.assertEqual(
                    load_char_blk(store.get_general_blk(int(uid))).get_param("http_lz4_marker"),
                    "persisted",
                )

                # 10. cln_purchase_skill_points -> cln_upgrade_crew -> cln_specialize_crew over HTTP
                ent_sp = post_char(
                    "cln_purchase_skill_points",
                    BlkNode(
                        params=[
                            BlkParam("id", TYPE_INT, 10),
                            BlkParam("pack", TYPE_STRING, "1000gold"),
                        ]
                    ),
                )
                c10_sp = ent_sp.get_block("crews").get_block("c10")
                self.assertEqual(int(c10_sp.get_param("skillPointsManualChanges", 0)), 1_750_000)

                ent_up = post_char(
                    "cln_upgrade_crew",
                    BlkNode(
                        params=[BlkParam("id", TYPE_INT, 10)],
                        blocks=[
                            BlkNode(
                                name="driver",
                                params=[
                                    BlkParam("driving", TYPE_INT, 10),
                                    BlkParam("vitality", TYPE_INT, 10),
                                ],
                            ),
                            BlkNode(
                                name="groundService",
                                params=[BlkParam("repairRank", TYPE_INT, 2)],
                            ),
                        ],
                    ),
                )
                c10_up = ent_up.get_block("crews").get_block("c10")
                self.assertEqual(
                    c10_up.get_block("driver").get_block("crewMember_0").get_param("driving"),
                    10,
                )
                self.assertEqual(
                    c10_up.get_block("groundService").get_block("crewMember_0").get_param("repairRank"),
                    3,
                )
                self.assertLess(int(c10_up.get_param("skillPointsManualChanges", 0)), 1_750_000)

                ent_spec = post_char(
                    "cln_specialize_crew",
                    BlkNode(
                        params=[
                            BlkParam("id", TYPE_INT, 10),
                            BlkParam("aircraft", TYPE_STRING, "it_ab_41"),
                        ]
                    ),
                )
                air_params = ent_spec.get_block("crews").get_block("c10").get_block("aircrafts").params
                spec_map = {}
                last_trained = None
                for p in air_params:
                    if p.name == "trained":
                        last_trained = str(p.value)
                    elif p.name == "spec" and last_trained:
                        spec_map[last_trained] = int(p.value)
                self.assertEqual(spec_map.get("it_ab_41"), 1)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=5)
                store.close()


class TestCrewUpgradePersistence(unittest.TestCase):
    def test_crew_points_skills_specialization_restart_and_legacy_migration(self) -> None:
        import json

        crew_skills_path = REPO_ROOT / "lobby" / "data" / "crew_skills.json"
        meta = json.loads(crew_skills_path.read_text(encoding="utf-8"))
        drv_cost = sum(meta["skills"]["driver"]["driving"]["level_exp"][0:10])
        vit_cost = sum(meta["skills"]["driver"]["vitality"]["level_exp"][0:10])
        ldr_cost = sum(meta["skills"]["loader"]["loading_time_mult"]["level_exp"][0:10])
        rep_cost = sum(meta["skills"]["groundService"]["repairRank"]["level_exp"][1:3])
        expected_spent = drv_cost + vit_cost + ldr_cost + rep_cost

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "legacy.sqlite3"
            # Build a legacy account_crews table without skill_points_raw/skills_json/unit_specs_json
            raw_conn = sqlite3.connect(str(db_path))
            raw_conn.executescript(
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
                CREATE TABLE account_crews (
                    user_id INTEGER NOT NULL,
                    crew_key TEXT NOT NULL,
                    country TEXT NOT NULL,
                    current_unit TEXT NOT NULL DEFAULT '',
                    trained_units_json TEXT NOT NULL DEFAULT '[]',
                    PRIMARY KEY (user_id, crew_key)
                );
                INSERT INTO accounts(user_id, login, nick, password_hash, password_salt, created_at)
                VALUES (150226579, 'legacy@lan.local', 'LegacyCrew', 'h', 's', '2026-01-01T00:00:00Z');
                INSERT INTO account_crews(user_id, crew_key, country, current_unit, trained_units_json)
                VALUES (150226579, 'c10', 'country_italy', 'it_ab_41', '["it_ab_41"]');
                """
            )
            raw_conn.commit()
            raw_conn.close()

            store = AccountStore(db_path)
            uid = 150226579
            try:
                cols = {
                    str(r["name"])
                    for r in store._conn.execute("PRAGMA table_info(account_crews)").fetchall()
                }
                self.assertTrue({"skill_points_raw", "skills_json", "unit_specs_json"} <= cols)

                acc_before = store.get_account_public(uid)
                ge_before = int(acc_before["golden_eagles"])
                sl_before = int(acc_before["silver_lions"])

                # 1. Buy 1000gold pack on c10 -> +1,750,000 raw points, -1000 GE
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_purchase_skill_points",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("id", TYPE_INT, 10),
                                BlkParam("pack", TYPE_STRING, "1000gold"),
                            ]
                        )
                    ),
                )
                acc_after_buy = store.get_account_public(uid)
                self.assertEqual(int(acc_after_buy["golden_eagles"]), ge_before - 1000)

                ent1 = load_char_blk(store.build_entitlements_blk(uid))
                c10_1 = ent1.get_block("crews").get_block("c10")
                sp_param = next(p for p in c10_1.params if p.name == "skillPointsManualChanges")
                self.assertEqual(sp_param.ptype, 12)
                self.assertEqual(sp_param.value, 1_750_000)

                # 2. Upgrade driver, loader, and groundService.repairRank (+2 from default min=1 -> 3)
                store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_upgrade_crew",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[BlkParam("id", TYPE_INT, 10)],
                            blocks=[
                                BlkNode(
                                    name="driver",
                                    params=[
                                        BlkParam("driving", TYPE_INT, 10),
                                        BlkParam("vitality", TYPE_INT, 10),
                                    ],
                                ),
                                BlkNode(
                                    name="loader",
                                    params=[BlkParam("loading_time_mult", TYPE_INT, 10)],
                                ),
                                BlkNode(
                                    name="groundService",
                                    params=[BlkParam("repairRank", TYPE_INT, 2)],
                                ),
                            ],
                        )
                    ),
                )
                ent2 = load_char_blk(store.build_entitlements_blk(uid))
                c10_2 = ent2.get_block("crews").get_block("c10")
                expected_raw = max(0, 1_750_000 - expected_spent * 100)
                self.assertEqual(int(c10_2.get_param("skillPointsManualChanges", 0)), expected_raw)
                drv_param = next(
                    p for p in c10_2.get_block("driver").get_block("crewMember_0").params if p.name == "driving"
                )
                self.assertEqual((drv_param.ptype, drv_param.value), (12, 10))
                rep_param = next(
                    p for p in c10_2.get_block("groundService").get_block("crewMember_0").params if p.name == "repairRank"
                )
                self.assertEqual((rep_param.ptype, rep_param.value), (12, 3))

                # 3. Specialize it_ab_41: 0 -> 1 (expert, SL) -> 2 (ace, GE) -> stays 2
                def _get_spec(ent_node: BlkNode, unit_name: str) -> int:
                    last_u = None
                    for p in ent_node.get_block("crews").get_block("c10").get_block("aircrafts").params:
                        if p.name == "trained":
                            last_u = str(p.value)
                        elif p.name == "spec" and last_u == unit_name:
                            return int(p.value)
                    return -1

                r1 = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_specialize_crew",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("id", TYPE_INT, 10),
                                BlkParam("aircraft", TYPE_STRING, "it_ab_41"),
                            ]
                        )
                    ),
                )
                self.assertTrue(r1["changed"])
                ent_s1 = load_char_blk(store.build_entitlements_blk(uid))
                self.assertEqual(_get_spec(ent_s1, "it_ab_41"), 1)
                self.assertLessEqual(int(store.get_account_public(uid)["silver_lions"]), sl_before)

                r2 = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_specialize_crew",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("id", TYPE_INT, 10),
                                BlkParam("aircraft", TYPE_STRING, "it_ab_41"),
                            ]
                        )
                    ),
                )
                self.assertTrue(r2["changed"])
                ent_s2 = load_char_blk(store.build_entitlements_blk(uid))
                self.assertEqual(_get_spec(ent_s2, "it_ab_41"), 2)

                r3 = store.handle_crew_or_unit_mutation(
                    uid,
                    "cln_specialize_crew",
                    {"compr": "lz4hc"},
                    pack_client_lz4(
                        BlkNode(
                            params=[
                                BlkParam("id", TYPE_INT, 10),
                                BlkParam("aircraft", TYPE_STRING, "it_ab_41"),
                            ]
                        )
                    ),
                )
                self.assertFalse(r3["changed"])
                store.close()

                # 4. Persistence across restart
                store2 = AccountStore(db_path)
                try:
                    ent_re = load_char_blk(store2.build_entitlements_blk(uid))
                    c10_re = ent_re.get_block("crews").get_block("c10")
                    self.assertEqual(int(c10_re.get_param("skillPointsManualChanges", 0)), expected_raw)
                    self.assertEqual(
                        int(c10_re.get_block("driver").get_block("crewMember_0").get_param("driving", 0)),
                        10,
                    )
                    self.assertEqual(
                        int(c10_re.get_block("loader").get_block("crewMember_0").get_param("loading_time_mult", 0)),
                        10,
                    )
                    self.assertEqual(
                        int(c10_re.get_block("groundService").get_block("crewMember_0").get_param("repairRank", 0)),
                        3,
                    )
                    self.assertEqual(_get_spec(ent_re, "it_ab_41"), 2)
                finally:
                    store2.close()
                return
            except Exception:
                store.close()
                raise


if __name__ == "__main__":
    unittest.main()
