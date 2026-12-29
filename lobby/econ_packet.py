"""Pure-Python War Thunder 2.63 EconomicState MPI (0x66 / 0x5801 / 0xB0B7) packet builder."""
from __future__ import annotations

import struct
from typing import TYPE_CHECKING

from .fatblk import (
    TYPE_BOOL,
    TYPE_INT,
    TYPE_INT64,
    TYPE_REAL,
    TYPE_STRING,
    BlkNode,
    BlkParam,
    serialize_fatblk,
)

if TYPE_CHECKING:
    from .account_store import AccountStore

WT_MSG_MPI = 0x66
WT_OID_MULTIPLAYER = 0x5801
WT_MPI_ECONOMIC_STATE_261 = 0xB0B7

DEFAULT_USA_CREWS: list[tuple[int, str]] = [
    (0, "us_m2a4"),
    (1, "us_lvt_a_1"),
    (20, "us_m2a4_1st_armor_div"),
]


def encode_lz4_raw_literals(data: bytes) -> bytes:
    """Encode ``data`` as a valid standard uncompressed LZ4 literal-only block."""
    n = len(data)
    if n == 0:
        return b"\x00"
    out = bytearray()
    if n < 15:
        out.append(n << 4)
    else:
        out.append(0xF0)
        rem = n - 15
        while rem >= 255:
            out.append(0xFF)
            rem -= 255
        out.append(rem)
    out.extend(data)
    return bytes(out)


def encode_pbbd(raw_blk: bytes) -> bytes:
    """Wrap a binary FatBLK payload inside a WT ``PBBD`` LZ4 container."""
    lz4_payload = encode_lz4_raw_literals(raw_blk)
    rest_len = len(lz4_payload) + 5
    return (
        b"PBBD"
        + struct.pack("<HHI", 1, 1, rest_len)
        + b"\x4c"
        + struct.pack(">I", len(raw_blk))
        + lz4_payload
    )


def build_minimal_economic_state_blk(
    country: str,
    crews: list[tuple[int, str]],
    crews_count: int = 21,
    unit_mods: list[tuple[str, str, int, bool, bool]] | None = None,
    unit_loadouts: dict[str, tuple[str, dict[str, str]]] | None = None,
) -> bytes:
    """Build a FatBLK v1 EconomicState containing hangar units, weapons, mods, and crew slots."""
    clean_crews = [(int(cid), str(unit).strip()) for cid, unit in crews if str(unit).strip()]
    effective_count = max(int(crews_count), max((cid for cid, _ in clean_crews), default=-1) + 1)

    hangar_blocks: list[BlkNode] = []
    weapon_blocks: list[BlkNode] = []
    mod_blocks: list[BlkNode] = []
    crew_blocks: list[BlkNode] = []
    seen_units: set[str] = set()
    loadout_map = unit_loadouts or {}

    for crew_idx, unit in clean_crews:
        if unit not in seen_units:
            seen_units.add(unit)
            last_wep, last_bullets = loadout_map.get(unit, ("", {}))
            h_params = [
                BlkParam("hp", TYPE_REAL, 1.0),
                BlkParam("lastWeapon", TYPE_STRING, last_wep or "tank_weapon_preset_default"),
                BlkParam("lastGameMode", TYPE_INT, 1),
                BlkParam("tierNumber", TYPE_INT, 5),
                BlkParam("eliteStatus", TYPE_INT, 1),
            ]
            for bk in ("lastBullets0", "lastBullets1", "lastBullets2", "lastBullets3", "lastBullets4", "lastBullets5"):
                if bk in last_bullets:
                    h_params.append(BlkParam(bk, TYPE_STRING, str(last_bullets[bk])))
            hangar_blocks.append(BlkNode(name=unit, params=h_params))
            weapon_blocks.append(
                BlkNode(
                    name=f"{unit}_default",
                    params=[BlkParam("count", TYPE_INT, 1)],
                )
            )
            weapon_blocks.append(
                BlkNode(
                    name=f"{unit}_tank_weapon_preset_default",
                    params=[BlkParam("count", TYPE_INT, 1)],
                )
            )

        crew_blocks.append(
            BlkNode(
                name=f"c{crew_idx}",
                params=[
                    BlkParam("country", TYPE_STRING, country),
                    BlkParam("crewLevelAircraft", TYPE_REAL, 1.5),
                    BlkParam("crewLevelTank", TYPE_REAL, 1.0),
                    BlkParam("crewLevelShip", TYPE_REAL, 1.0),
                    BlkParam("skillPointsManualChanges", TYPE_INT, 0),
                ],
                blocks=[
                    BlkNode(
                        name="aircrafts",
                        params=[
                            BlkParam("trained", TYPE_STRING, unit),
                            BlkParam("spec", TYPE_INT, 0),
                            BlkParam("current", TYPE_STRING, unit),
                        ],
                    )
                ],
            )
        )

    if unit_mods:
        for unit_id, mod_id, count, enabled, persist in unit_mods:
            mparams: list[BlkParam] = []
            if persist:
                mparams.append(BlkParam("persist", TYPE_BOOL, True))
            if not enabled:
                mparams.append(BlkParam("enabled", TYPE_BOOL, False))
            mparams.append(BlkParam("count", TYPE_INT64, max(1, int(count or 1))))
            mod_blocks.append(BlkNode(name=f"{unit_id}_{mod_id}", params=mparams))

    root_blocks = [
        BlkNode(name="hangar", blocks=hangar_blocks),
        BlkNode(name="weapons", blocks=weapon_blocks),
    ]
    if mod_blocks:
        root_blocks.append(BlkNode(name="modifications", blocks=mod_blocks))
    root_blocks.append(BlkNode(name="crews", blocks=crew_blocks))

    root = BlkNode(
        name="",
        params=[BlkParam("crewsCount", TYPE_INT, effective_count)],
        blocks=root_blocks,
    )
    return serialize_fatblk(root)


def build_economic_state_mpi_packet(
    raw_blk: bytes,
    *,
    crews_count: int = 21,
    es_id: int = 138,
    oid: int = WT_OID_MULTIPLAYER,
    mid: int = WT_MPI_ECONOMIC_STATE_261,
) -> bytes:
    """Build a complete S2C DaNet ``0x66`` / ``0x5801`` / ``0xB0B7`` EconomicState packet."""
    blob = encode_pbbd(raw_blk)
    bit_len_hdr = 0x80000000 | (((len(blob) + 4) * 8) & 0x7FFFFFFF)
    hdr = struct.pack(
        "<IIIIIIII",
        int(es_id) & 0xFFFFFFFF,
        int(crews_count) & 0xFFFFFFFF,
        0,
        0,
        0x8003,
        0,
        0x8003,
        bit_len_hdr,
    )
    return struct.pack("<BHH", WT_MSG_MPI, oid & 0xFFFF, mid & 0xFFFF) + hdr + blob + b"\x00"


def build_player_econ_packet(
    store: "AccountStore",
    user_id: int,
    *,
    country: str | None = None,
    es_id: int = 138,
) -> bytes:
    """Build an EconomicState MPI packet directly from the player's SQLite crews."""
    resolved_country, crews = store.get_account_crews(int(user_id), country=country)
    if not crews:
        crews = list(DEFAULT_USA_CREWS)
        if not resolved_country:
            resolved_country = "country_usa"
    crews_count = max(21, max((cid for cid, _ in crews), default=-1) + 1)
    unit_mods, unit_loadouts = store.get_account_unit_mods_and_loadouts(
        int(user_id), [u for _, u in crews]
    )
    raw_blk = build_minimal_economic_state_blk(
        resolved_country,
        crews,
        crews_count=crews_count,
        unit_mods=unit_mods,
        unit_loadouts=unit_loadouts,
    )
    return build_economic_state_mpi_packet(raw_blk, crews_count=crews_count, es_id=es_id)
