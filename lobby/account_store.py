"""SQLite account store, auth/JWT issuance, and dynamic 2.61 FatBLK profile engine."""
from __future__ import annotations

import base64
import bz2
import json
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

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
    parse_fatblk,
    unpack_char_blk,
)
from lobby.server.security import hash_password, token_expiry, verify_password

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VEHICLES_PATH = REPO_ROOT / "config" / "vehicles.json"
DEFAULT_ALL_SHOP_VEHICLES_PATH = Path(__file__).resolve().parent / "data" / "all_shop_vehicles.json"
DEFAULT_CHAR_DIR = Path(__file__).resolve().parent / "data" / "char-261"
DEFAULT_MOD_CHILDREN_PATH = Path(__file__).resolve().parent / "data" / "mod_children.json"
DEFAULT_CREW_SKILLS_PATH = Path(__file__).resolve().parent / "data" / "crew_skills.json"
DEFAULT_RSA_PRIV = Path(__file__).resolve().parent / "data" / "certs" / "test-rsa-private.pem"

_MOD_CHILDREN_CACHE: dict[tuple[str, int, int], tuple[dict[str, list[dict[str, Any]]], dict[str, int]]] = {}
_UNIT_PRICE_MODS_CACHE: dict[tuple[str, int, int], dict[str, dict[str, dict[str, int]]]] = {}
_UNIT_SPEC_PRICES_CACHE: dict[tuple[str, int, int], dict[str, dict[str, int]]] = {}
_CREW_SKILLS_CACHE: dict[tuple[str, int, int], tuple[dict[str, tuple[int, int]], dict[str, dict[str, dict[str, Any]]]]] = {}
_FALLBACK_SKILL_PACKS: dict[str, tuple[int, int]] = {
    "1gold": (1, 10),
    "10gold": (10, 130),
    "100gold": (100, 1500),
    "1000gold": (1000, 17500),
}
_SKIP_BUY_ALL_MODS = frozenset({"premExpMul", "allowPremDecals"})

BASE_USER_ID = 150226579
DEFAULT_SL = 99_999_999
DEFAULT_GE = 999_999
_FILETIME_EPOCH_DIFF = 11644473600  # seconds between 1601-01-01 and 1970-01-01
_SAFE_NICK_RE = re.compile(r"[^A-Za-z0-9_-]+")

# Starter iconic vehicles added to each nation's trained crew pool (only if present in catalog).
_BONUS_CREW_VEHICLES: dict[str, list[str]] = {
    "country_usa": ["us_m4a3e8_76w_sherman", "us_m1a1_abrams"],
    "country_germany": ["germ_pzkpfw_V_ausf_d_panther", "germ_pzkpfw_VI_ausf_h1_tiger", "germ_leopard_2a6"],
    "country_ussr": ["ussr_t_34_85_zis_53", "ussr_is_2_1944", "ussr_t_80bvm"],
    "country_britain": ["uk_sherman_vc_firefly", "uk_centurion_mk_10"],
    "country_japan": ["jp_type_3_chi_nu", "jp_type_74"],
    "country_italy": ["it_m26_pershing_ariete", "it_of_40_mk_2"],
    "country_france": ["fr_amx_13_75", "fr_leclerc_s1"],
    "country_china": ["cn_t_34_85_zis_53", "cn_ztz_99a"],
    "country_sweden": ["sw_strv_74", "sw_strv_122b_plss"],
    "country_israel": ["il_merkava_mk_2b", "il_merkava_mk_4m"],
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS accounts (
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
    battles_played INTEGER NOT NULL DEFAULT 0,
    battles_won INTEGER NOT NULL DEFAULT 0,
    battles_lost INTEGER NOT NULL DEFAULT 0,
    total_spawns INTEGER NOT NULL DEFAULT 0,
    total_deaths INTEGER NOT NULL DEFAULT 0,
    total_shots INTEGER NOT NULL DEFAULT 0,
    research_points INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    chard_token INTEGER NOT NULL,
    jwt TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_general_blk (
    user_id INTEGER PRIMARY KEY,
    blk_blob BLOB NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_crews (
    user_id INTEGER NOT NULL,
    crew_key TEXT NOT NULL,
    country TEXT NOT NULL,
    current_unit TEXT NOT NULL DEFAULT '',
    trained_units_json TEXT NOT NULL DEFAULT '[]',
    skill_points_raw INTEGER NOT NULL DEFAULT 0,
    skills_json TEXT NOT NULL DEFAULT '{}',
    unit_specs_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (user_id, crew_key),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_owned_units (
    user_id INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    PRIMARY KEY (user_id, unit_id),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_unit_mods (
    user_id INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    mod_id TEXT NOT NULL,
    owned INTEGER NOT NULL DEFAULT 1,
    count INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    persist INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, unit_id, mod_id),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_unit_loadout (
    user_id INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    last_weapon TEXT NOT NULL DEFAULT '',
    last_bullets_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (user_id, unit_id),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_unit_research (
    user_id INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    invest_mod TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, unit_id),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_unit_weapons (
    user_id INTEGER NOT NULL,
    unit_id TEXT NOT NULL,
    weapon_id TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, unit_id, weapon_id),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS account_binary_blobs (
    user_id INTEGER NOT NULL,
    blob_key TEXT NOT NULL,
    blob_data BLOB NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, blob_key),
    FOREIGN KEY(user_id) REFERENCES accounts(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS match_results (
    match_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER UNIQUE NOT NULL,
    room_id INTEGER NOT NULL DEFAULT 0,
    map_id TEXT NOT NULL DEFAULT '',
    mission TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT '',
    winner_team INTEGER NOT NULL DEFAULT 0,
    settled_status INTEGER NOT NULL DEFAULT 0,
    team1_tickets INTEGER NOT NULL DEFAULT -1,
    team2_tickets INTEGER NOT NULL DEFAULT -1,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    end_reason TEXT NOT NULL DEFAULT '',
    runtime_dir TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS match_player_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    nick TEXT NOT NULL DEFAULT '',
    team INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL DEFAULT 'draw',
    units_used_json TEXT NOT NULL DEFAULT '[]',
    spawns INTEGER NOT NULL DEFAULT 0,
    deaths INTEGER NOT NULL DEFAULT 0,
    shots_fired INTEGER NOT NULL DEFAULT 0,
    sl_earned INTEGER NOT NULL DEFAULT 0,
    rp_earned INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(match_id) REFERENCES match_results(match_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_chard ON sessions(chard_token);
CREATE INDEX IF NOT EXISTS idx_match_player_user ON match_player_results(user_id);
"""


class AuthError(Exception):
    """Structured authentication or account validation error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _windows_filetime_now() -> int:
    return int((time.time() + _FILETIME_EPOCH_DIFF) * 10_000_000)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _load_ground_vehicles(vehicles_path: Path) -> list[str]:
    if not vehicles_path.exists():
        return []
    data = json.loads(vehicles_path.read_text(encoding="utf-8"))
    out: list[str] = []
    seen: set[str] = set()
    for item in data.get("vehicles", []):
        nation = str(item.get("nation") or "").lower()
        vid = str(item.get("id") or "").strip()
        if not vid or nation == "other" or vid in seen:
            continue
        seen.add(vid)
        out.append(vid)
    return out


def _load_all_shop_vehicles(shop_vehicles_path: Path, fallback_vehicles_path: Path) -> list[str]:
    if shop_vehicles_path.exists():
        data = json.loads(shop_vehicles_path.read_text(encoding="utf-8"))
        out: list[str] = []
        seen: set[str] = set()
        for item in data.get("vehicles", []):
            vid = str(item or "").strip()
            if not vid or vid in seen:
                continue
            seen.add(vid)
            out.append(vid)
        if out:
            return sorted(out)
    return _load_ground_vehicles(fallback_vehicles_path)


def _load_mod_children(path: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    if not path.exists():
        return {}, {}
    st = path.stat()
    ck = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _MOD_CHILDREN_CACHE.get(ck)
    if cached is not None:
        return cached
    raw = json.loads(path.read_text(encoding="utf-8"))
    mod_children: dict[str, list[dict[str, Any]]] = {}
    child_max: dict[str, int] = {}
    if isinstance(raw, dict):
        for parent, entries in raw.items():
            if not isinstance(entries, list):
                continue
            clean_entries: list[dict[str, Any]] = []
            for item in entries:
                if not isinstance(item, dict):
                    continue
                mod_name = str(item.get("mod") or "").strip()
                if not mod_name:
                    continue
                mc = max(1, int(item.get("max_count") or 30))
                clean_entries.append(
                    {
                        "mod": mod_name,
                        "max_count": mc,
                        "is_bullet": bool(item.get("is_bullet", False)),
                    }
                )
                child_max[mod_name] = max(child_max.get(mod_name, 0), mc)
            if clean_entries:
                mod_children[str(parent)] = clean_entries
    result = (mod_children, child_max)
    _MOD_CHILDREN_CACHE[ck] = result
    return result


def _load_unit_price_mods(price_path: Path) -> dict[str, dict[str, dict[str, int]]]:
    if not price_path.exists():
        return {}
    st = price_path.stat()
    ck = (str(price_path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _UNIT_PRICE_MODS_CACHE.get(ck)
    if cached is not None:
        return cached
    raw = price_path.read_bytes()
    out: dict[str, dict[str, dict[str, int]]] = {}
    if len(raw) > 5 and raw[0:1] == b"b":
        tree = parse_fatblk(bz2.decompress(raw[5:]))
        common = tree.get_block("Common")
        ac_blk = common.get_block("aircrafts") if common is not None else None
        if ac_blk is not None:
            for ublk in ac_blk.blocks:
                mods_blk = ublk.get_block("mods")
                if mods_blk is None:
                    continue
                umods: dict[str, dict[str, int]] = {}
                for mblk in mods_blk.blocks:
                    meta: dict[str, int] = {}
                    for p in mblk.params:
                        if p.name in ("cost", "openCostGold", "costGold"):
                            try:
                                meta[p.name] = int(p.value)
                            except (TypeError, ValueError):
                                pass
                    umods[mblk.name] = meta
                out[ublk.name] = umods
    _UNIT_PRICE_MODS_CACHE[ck] = out
    return out


def _load_unit_spec_prices(price_path: Path) -> dict[str, dict[str, int]]:
    if not price_path.exists():
        return {}
    st = price_path.stat()
    ck = (str(price_path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _UNIT_SPEC_PRICES_CACHE.get(ck)
    if cached is not None:
        return cached
    raw = price_path.read_bytes()
    out: dict[str, dict[str, int]] = {}
    if len(raw) > 5 and raw[0:1] == b"b":
        tree = parse_fatblk(bz2.decompress(raw[5:]))
        common = tree.get_block("Common")
        ac_blk = common.get_block("aircrafts") if common is not None else None
        if ac_blk is not None:
            for ublk in ac_blk.blocks:
                sp_blk = ublk.get_block("specialization")
                if sp_blk is None:
                    continue
                prices: dict[str, int] = {}
                exp_blk = sp_blk.get_block("spec_expert")
                if exp_blk is not None:
                    c = exp_blk.get_param("cost")
                    if c is not None:
                        prices["expert_sl"] = max(0, int(c))
                ace_blk = sp_blk.get_block("spec_ace")
                if ace_blk is not None:
                    cg = ace_blk.get_param("costGold")
                    if cg is not None:
                        prices["ace_ge"] = max(0, int(cg))
                if prices:
                    out[ublk.name] = prices
    _UNIT_SPEC_PRICES_CACHE[ck] = out
    return out


def _load_crew_skills_catalog(
    path: Path,
) -> tuple[dict[str, tuple[int, int]], dict[str, dict[str, dict[str, Any]]]]:
    if not path.exists():
        return dict(_FALLBACK_SKILL_PACKS), {}
    st = path.stat()
    ck = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _CREW_SKILLS_CACHE.get(ck)
    if cached is not None:
        return cached
    raw = json.loads(path.read_text(encoding="utf-8"))
    packs: dict[str, tuple[int, int]] = dict(_FALLBACK_SKILL_PACKS)
    skills: dict[str, dict[str, dict[str, Any]]] = {}
    if isinstance(raw, dict):
        raw_packs = raw.get("packs")
        if isinstance(raw_packs, dict):
            for pname, pmeta in raw_packs.items():
                if isinstance(pmeta, dict):
                    packs[str(pname)] = (
                        max(0, int(pmeta.get("cost_gold") or 0)),
                        max(0, int(pmeta.get("crew_exp") or 0)),
                    )
        raw_skills = raw.get("skills")
        if isinstance(raw_skills, dict):
            for cat, cdict in raw_skills.items():
                if not isinstance(cdict, dict):
                    continue
                cat_out: dict[str, dict[str, Any]] = {}
                for sname, smeta in cdict.items():
                    if not isinstance(smeta, dict):
                        continue
                    cat_out[str(sname)] = {
                        "min": max(0, int(smeta.get("min") or 0)),
                        "max": max(0, int(smeta.get("max") or 0)),
                        "level_exp": [max(0, int(x)) for x in (smeta.get("level_exp") or [])],
                    }
                if cat_out:
                    skills[str(cat)] = cat_out
    result = (packs, skills)
    _CREW_SKILLS_CACHE[ck] = result
    return result


def _make_hangar_unit_block(unit_id: str, filetime_now: int) -> BlkNode:
    return BlkNode(
        name=unit_id,
        params=[
            BlkParam("hp", TYPE_REAL, 1.0),
            BlkParam("time", TYPE_INT64, filetime_now),
            BlkParam("lastBullets0", TYPE_STRING, ""),
            BlkParam("lastBullets1", TYPE_STRING, ""),
            BlkParam("lastBullets2", TYPE_STRING, ""),
            BlkParam("lastBullets3", TYPE_STRING, ""),
            BlkParam("lastBullets4", TYPE_STRING, ""),
            BlkParam("lastBullets5", TYPE_STRING, ""),
            BlkParam("lastGameMode", TYPE_INT, 1),
            BlkParam("tierNumber", TYPE_INT, 5),
            BlkParam("tiersAwardedFlags", TYPE_INT, 16),
            BlkParam("eliteStatus", TYPE_INT, 1),
            BlkParam("mrankDelta", TYPE_INT, 0),
            BlkParam("modificationComplete", TYPE_INT, 30),
        ],
    )


class AccountStore:
    """Thread-safe SQLite account store and dynamic 2.61 FatBLK profile builder."""

    def __init__(
        self,
        db_path: Path,
        *,
        char_dir: Path = DEFAULT_CHAR_DIR,
        vehicles_path: Path = DEFAULT_VEHICLES_PATH,
        all_shop_vehicles_path: Path = DEFAULT_ALL_SHOP_VEHICLES_PATH,
        rsa_private_path: Path = DEFAULT_RSA_PRIV,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.char_dir = Path(char_dir)
        self.vehicles_path = Path(vehicles_path)
        self.all_shop_vehicles_path = Path(all_shop_vehicles_path)
        self._lock = threading.RLock()

        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA_SQL)
            self._migrate_schema_locked()

        self._rsa_key = None
        if rsa_private_path.exists():
            self._rsa_key = serialization.load_pem_private_key(
                rsa_private_path.read_bytes(), password=None
            )

        self._catalog_units = _load_all_shop_vehicles(self.all_shop_vehicles_path, self.vehicles_path)
        self._catalog_unit_set = set(self._catalog_units)

        # Load FatBLK templates once at startup
        self._ent_tpl_bytes = (self.char_dir / "cln_upd_entitlements_full.bin").read_bytes()
        self._ent_tpl_tree = load_char_blk(self._ent_tpl_bytes)

        self._userstat_tpl_bytes = (self.char_dir / "ano_get_public_userstat.bin").read_bytes()
        self._userstat_tpl_tree = load_char_blk(self._userstat_tpl_bytes)

        self._general_tpl_bytes = (self.char_dir / "cln_get_general_blk.bin").read_bytes()

        # Extract default crew definitions from template so all 21 slots match 2.61 cleanly
        self._default_crews: list[tuple[str, str, str, list[str]]] = []
        self._crew_slot_template: BlkNode | None = None
        crews_blk = self._ent_tpl_tree.get_block("crews")
        if crews_blk is not None:
            tpl_crew = crews_blk.get_block("c20") or crews_blk.get_block("c0") or (
                crews_blk.blocks[0] if crews_blk.blocks else None
            )
            if tpl_crew is not None:
                self._crew_slot_template = tpl_crew.clone()
                self._crew_slot_template.ensure_block("aircrafts").params = []
            for cnode in crews_blk.blocks:
                country = str(cnode.get_param("country", "country_usa"))
                air_blk = cnode.get_block("aircrafts")
                trained: list[str] = []
                current = ""
                if air_blk is not None:
                    for p in air_blk.params:
                        if p.name == "trained" and str(p.value):
                            u = str(p.value)
                            if u not in trained:
                                trained.append(u)
                        elif p.name == "current" and str(p.value):
                            current = str(p.value)
                for bonus in _BONUS_CREW_VEHICLES.get(country, []):
                    if bonus in self._catalog_unit_set and bonus not in trained:
                        trained.append(bonus)
                if not current and trained:
                    current = trained[0]
                self._default_crews.append((cnode.name, country, current, trained))

        self._default_hangar_units: list[str] = []
        h_blk = self._ent_tpl_tree.get_block("hangar")
        if h_blk is not None:
            self._default_hangar_units = [u.name for u in h_blk.blocks]

        # Track template-owned modifications & load static mod/price catalogs
        self._template_owned_mods: set[str] = set()
        self._template_persist_mods: set[str] = set()
        tpl_mods_blk = self._ent_tpl_tree.get_block("modifications")
        if tpl_mods_blk is not None:
            for mb in tpl_mods_blk.blocks:
                self._template_owned_mods.add(mb.name)
                if bool(mb.get_param("persist", False)):
                    self._template_persist_mods.add(mb.name)

        self._mod_children, self._child_mod_max = _load_mod_children(DEFAULT_MOD_CHILDREN_PATH)
        self._unit_price_mods = _load_unit_price_mods(self.char_dir / "cln_get_price_ex.bin")
        self._unit_spec_prices = _load_unit_spec_prices(self.char_dir / "cln_get_price_ex.bin")
        self._crew_skill_packs, self._crew_skills_meta = _load_crew_skills_catalog(DEFAULT_CREW_SKILLS_PATH)

        # Clean up bogus unowned rows from earlier Test Drive bug, backfill companion shells,
        # and ensure existing accounts own all canonical shop vehicles across all 5 branches.
        with self._conn:
            self._cleanup_and_backfill_mods_locked()
            self._backfill_all_shop_units_locked()

        # In-memory caches
        self._ent_cache: dict[tuple[int, int, int], bytes] = {}
        self._userstat_cache: dict[tuple[int, int], bytes] = {}
        self._last_user_by_ip: dict[str, int] = {}
        self._short_tokens: dict[str, tuple[int, float]] = {}

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- JWT ----------------------------------------------------------------
    def _issue_jwt(self, user_id: int, nick: str, country: str = "CN", lang: str = "en") -> str:
        now = int(time.time())
        header = {"alg": "RS256", "kid": "dae90f", "typ": "JWT"}
        payload = {
            "app_perm": 50278,
            "auth": "login",
            "cntry": country,
            "exp": now + 30 * 24 * 3600,
            "iat": now,
            "iss": "1",
            "kid": "dae90f",
            "lng": lang,
            "nick": nick,
            "perm": ["private_data.token_env.production"],
            "prj": "warthunder",
            "slt": "local",
            "tgs": "lang_en,pay_cny,player_wt,sso",
            "uid": str(user_id),
        }
        signing_input = (
            _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
            + "."
            + _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        ).encode("ascii")
        if self._rsa_key is not None:
            sig = self._rsa_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
        else:
            sig = b"local-unsigned"
        return signing_input.decode("ascii") + "." + _b64url(sig)

    # -- Account management -------------------------------------------------
    def _derive_unique_nick_locked(self, login: str, requested_nick: str | None) -> str:
        raw = (requested_nick or "").strip()
        if not raw:
            raw = login.split("@", 1)[0]
        base = _SAFE_NICK_RE.sub("_", raw).strip("_")[:18] or "Player"
        candidate = base
        suffix = 1
        while self._conn.execute("SELECT 1 FROM accounts WHERE LOWER(nick)=LOWER(?)", (candidate,)).fetchone():
            suffix += 1
            candidate = f"{base[:15]}_{suffix}"
        return candidate

    def _next_user_id_locked(self) -> int:
        row = self._conn.execute("SELECT MAX(user_id) AS m FROM accounts").fetchone()
        if row is None or row["m"] is None:
            return BASE_USER_ID
        return max(BASE_USER_ID, int(row["m"]) + 1)

    def _build_default_general_blk(self, user_id: int) -> bytes:
        from lobby.fatblk import TYPE_BOOL, TYPE_INT

        tree = load_char_blk(self._general_tpl_bytes)
        content = tree.get_block("content")
        settings = content.get_block("settings") if content else None
        custom = settings.get_block("customSettings") if settings else None
        accounts_blk = custom.ensure_block("accounts") if custom else None
        if accounts_blk is not None:
            target_key = f"{int(user_id)}.production"
            tpl_acc = accounts_blk.get_block("245664541.production")
            acc_blk = tpl_acc.clone() if tpl_acc is not None else BlkNode(name=target_key)
            acc_blk.name = target_key
            acc_blk.set_param("firstRunTutorial_tutorial_tank_basics_arcade_v2", TYPE_BOOL, True)
            acc_blk.set_param("statistic:new_player_tutorial_choice", TYPE_BOOL, True)
            acc_blk.set_param("skip_tutorial_bitmask", TYPE_INT, 0x7FFF)
            tutor = acc_blk.ensure_block("tutor")
            tutor.set_param("tutorialVersion", TYPE_INT, 1)
            tutor.set_param("toBattle", TYPE_BOOL, True)
            tutor.set_param("slotBar", TYPE_BOOL, True)
            tutor.set_param("research", TYPE_BOOL, True)
            accounts_blk.remove_block(target_key)
            accounts_blk.blocks.append(acc_blk)
        return dump_char_blk(tree)

    def _seed_account_defaults_locked(self, user_id: int) -> None:
        # Unlock all canonical WT 2.61 shop vehicles (ground, air, heli, bluewater, coastal,
        # including hidden, gift/pack, marketplace, squadron, and event vehicles) + template units
        all_units = sorted(set(self._catalog_units) | set(self._default_hangar_units))
        self._conn.executemany(
            "INSERT OR IGNORE INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
            [(user_id, uid) for uid in all_units],
        )
        # Seed default 21 crews with starter + iconic multi-nation tanks
        self._conn.executemany(
            """
            INSERT OR IGNORE INTO account_crews(user_id, crew_key, country, current_unit, trained_units_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (user_id, ckey, country, current, json.dumps(trained, ensure_ascii=False))
                for ckey, country, current, trained in self._default_crews
            ],
        )
        # Seed personalized general_blk with tutorial hints completed for this user_id
        self._conn.execute(
            "INSERT OR IGNORE INTO account_general_blk(user_id, blk_blob, updated_at) VALUES (?, ?, ?)",
            (user_id, self._build_default_general_blk(user_id), _utc_now_iso()),
        )

    def register_account(
        self,
        login: str,
        password: str,
        *,
        nick: str | None = None,
        country: str = "CN",
        lang: str = "en",
    ) -> dict[str, Any]:
        clean_login = str(login or "").strip().lower()
        clean_pw = str(password or "")
        if not clean_login:
            raise AuthError("INVALID_LOGIN", "Login/email must not be empty")
        if len(clean_pw) < 4:
            raise AuthError("WEAK_PASSWORD", "Password must be at least 4 characters")

        pw_hash, pw_salt = hash_password(clean_pw)
        now_iso = _utc_now_iso()
        with self._lock:
            existing = self._conn.execute("SELECT user_id FROM accounts WHERE login=?", (clean_login,)).fetchone()
            if existing is not None:
                raise AuthError("ACCOUNT_EXISTS", f"Account already exists: {clean_login}")
            user_id = self._next_user_id_locked()
            final_nick = self._derive_unique_nick_locked(clean_login, nick)
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO accounts(
                        user_id, login, nick, password_hash, password_salt,
                        country, lang, silver_lions, golden_eagles,
                        selected_country, selected_unit, profile_revision, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'country_usa', 'us_m2a4', 1, ?)
                    """,
                    (user_id, clean_login, final_nick, pw_hash, pw_salt, country, lang, DEFAULT_SL, DEFAULT_GE, now_iso),
                )
                self._seed_account_defaults_locked(user_id)
            return self.get_account_public(user_id) or {}

    def authenticate(
        self,
        login: str,
        password: str,
        *,
        auto_register: bool = True,
        client_ip: str | None = None,
    ) -> dict[str, Any]:
        clean_login = str(login or "").strip().lower()
        clean_pw = str(password or "")
        if not clean_login:
            raise AuthError("INVALID_LOGIN", "Login/email must not be empty")

        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM accounts WHERE login=?", (clean_login,)
            ).fetchone()
            if row is None:
                if not auto_register:
                    raise AuthError("ACCOUNT_NOT_FOUND", "Account does not exist")
                if len(clean_pw) < 4:
                    raise AuthError("WEAK_PASSWORD", "Password must be at least 4 characters")
                self.register_account(clean_login, clean_pw)
                row = self._conn.execute(
                    "SELECT * FROM accounts WHERE login=?", (clean_login,)
                ).fetchone()
            else:
                if not verify_password(clean_pw, row["password_hash"], row["password_salt"]):
                    raise AuthError("WRONG_PASSWORD", "Wrong login or password")

            user_id = int(row["user_id"])
            nick = str(row["nick"])
            country = str(row["country"])
            lang = str(row["lang"])
            token = secrets.token_hex(32)
            # Positive signed 63-bit integer fits FatBLK TYPE_INT64 and WT chardToken.
            chard_token = secrets.randbelow((1 << 62) - 1) + 1
            jwt = self._issue_jwt(user_id, nick, country=country, lang=lang)
            now_iso = _utc_now_iso()
            expires_at = token_expiry()
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO sessions(token, user_id, chard_token, jwt, created_at, expires_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (token, user_id, chard_token, jwt, now_iso, expires_at),
                )
                self._conn.execute(
                    "UPDATE accounts SET last_login_at=? WHERE user_id=?",
                    (now_iso, user_id),
                )
            if client_ip:
                self._last_user_by_ip[client_ip] = user_id

            return {
                "user_id": user_id,
                "login": clean_login,
                "nick": nick,
                "country": country,
                "lang": lang,
                "token": token,
                "token_exp": 3600,
                "chard_token": chard_token,
                "jwt": jwt,
            }

    def get_account_public(self, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT user_id, login, nick, country, lang, silver_lions, golden_eagles,
                       selected_country, selected_unit, profile_revision,
                       battles_played, battles_won, battles_lost,
                       total_spawns, total_deaths, total_shots, research_points,
                       created_at, last_login_at
                FROM accounts WHERE user_id=?
                """,
                (int(user_id),),
            ).fetchone()
            if row is None:
                return None
            owned_cnt = self._conn.execute(
                "SELECT COUNT(*) AS c FROM account_owned_units WHERE user_id=?",
                (int(user_id),),
            ).fetchone()["c"]
            d = dict(row)
            d["owned_units_count"] = int(owned_cnt)
            return d

    def list_accounts(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT a.user_id, a.login, a.nick, a.country, a.lang, a.silver_lions,
                       a.golden_eagles, a.selected_country, a.selected_unit, a.profile_revision,
                       a.battles_played, a.battles_won, a.battles_lost,
                       a.total_spawns, a.total_deaths, a.total_shots, a.research_points,
                       a.created_at, a.last_login_at,
                       (SELECT COUNT(*) FROM account_owned_units u WHERE u.user_id = a.user_id) AS owned_units_count
                FROM accounts a ORDER BY a.user_id ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def accounts_count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM accounts").fetchone()
            return int(row["c"]) if row else 0

    def resolve_account_by_id(self, user_id: int | str | None) -> dict[str, Any] | None:
        if user_id is None:
            return None
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return None
        return self.get_account_public(uid)

    def resolve_account_by_chard_token(self, chard_token: int | str | None) -> dict[str, Any] | None:
        if chard_token is None or chard_token == "":
            return None
        try:
            ct = int(chard_token)
        except (TypeError, ValueError):
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id FROM sessions WHERE chard_token=? ORDER BY created_at DESC LIMIT 1",
                (ct,),
            ).fetchone()
            if row is None:
                return None
            return self.get_account_public(int(row["user_id"]))

    def resolve_account_from_headers(
        self, headers: Any, client_ip: str | None = None
    ) -> dict[str, Any] | None:
        """Resolve calling account from /char HTTP headers with safe IP/first-account fallback."""
        # 1. Explicit userid / uid header
        for hname in ("userid", "uid", "x-user-id"):
            val = headers.get(hname)
            if val:
                acc = self.resolve_account_by_id(val)
                if acc is not None:
                    if client_ip:
                        self._last_user_by_ip[client_ip] = int(acc["user_id"])
                    return acc
        # 2. Explicit token / Authorization header
        tok = headers.get("token") or headers.get("x-auth-token")
        auth_hdr = headers.get("Authorization") or ""
        if not tok and auth_hdr.lower().startswith("bearer "):
            tok = auth_hdr[7:].strip()
        if tok:
            with self._lock:
                srow = self._conn.execute(
                    "SELECT user_id FROM sessions WHERE token=? LIMIT 1", (tok,)
                ).fetchone()
                if srow is not None:
                    acc = self.get_account_public(int(srow["user_id"]))
                    if acc is not None:
                        if client_ip:
                            self._last_user_by_ip[client_ip] = int(acc["user_id"])
                        return acc
        # 3. chardtoken header
        ct = headers.get("chardtoken") or headers.get("chard_token")
        if ct:
            acc = self.resolve_account_by_chard_token(ct)
            if acc is not None:
                return acc
        # 4. Last authenticated user from this IP
        if client_ip:
            with self._lock:
                uid = self._last_user_by_ip.get(client_ip)
            if uid is not None:
                acc = self.get_account_public(uid)
                if acc is not None:
                    return acc
        # 5. Most recently logged-in account
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id FROM accounts ORDER BY COALESCE(last_login_at, created_at) DESC, user_id ASC LIMIT 1"
            ).fetchone()
            if row is not None:
                return self.get_account_public(int(row["user_id"]))
        return None

    def _get_latest_chard_token_locked(self, user_id: int) -> int:
        row = self._conn.execute(
            "SELECT chard_token FROM sessions WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
            (int(user_id),),
        ).fetchone()
        if row is not None:
            return int(row["chard_token"])
        return 7259081924222257163

    # -- Dynamic FatBLK Profile Builders ------------------------------------
    def build_entitlements_blk(self, user_id: int) -> bytes:
        with self._lock:
            row = self._conn.execute("SELECT * FROM accounts WHERE user_id=?", (int(user_id),)).fetchone()
            if row is None:
                return self._ent_tpl_bytes
            rev = int(row["profile_revision"])
            chard_token = self._get_latest_chard_token_locked(int(user_id))
            cache_key = (int(user_id), rev, chard_token)
            cached = self._ent_cache.get(cache_key)
            if cached is not None:
                return cached

            owned_rows = self._conn.execute(
                "SELECT unit_id FROM account_owned_units WHERE user_id=? ORDER BY unit_id ASC",
                (int(user_id),),
            ).fetchall()
            owned_units = [str(r["unit_id"]) for r in owned_rows]
            owned_set = set(owned_units)

            crew_rows = self._conn.execute(
                """
                SELECT crew_key, country, current_unit, trained_units_json,
                       skill_points_raw, skills_json, unit_specs_json
                FROM account_crews WHERE user_id=? ORDER BY crew_key ASC
                """,
                (int(user_id),),
            ).fetchall()
            crew_map = {str(r["crew_key"]): r for r in crew_rows}

            research_rows = self._conn.execute(
                "SELECT unit_id, invest_mod FROM account_unit_research WHERE user_id=?",
                (int(user_id),),
            ).fetchall()
            mod_rows = self._conn.execute(
                "SELECT unit_id, mod_id, owned, count, enabled, persist FROM account_unit_mods WHERE user_id=?",
                (int(user_id),),
            ).fetchall()
            loadout_rows = self._conn.execute(
                "SELECT unit_id, last_weapon, last_bullets_json FROM account_unit_loadout WHERE user_id=?",
                (int(user_id),),
            ).fetchall()
            weapon_rows = self._conn.execute(
                "SELECT unit_id, weapon_id, count FROM account_unit_weapons WHERE user_id=?",
                (int(user_id),),
            ).fetchall()

            nick = str(row["nick"])
            silver = int(row["silver_lions"])
            gold = int(row["golden_eagles"])

        tree = self._ent_tpl_tree.clone()
        now_ft = _windows_filetime_now()

        # Clear stale binaryDataMetainfo so the client skips bogus diff downloads
        bm = tree.get_block("binaryDataMetainfo")
        if bm is not None:
            bm.params = []
            bm.blocks = []

        # Identity, currency, and max rank
        tree.set_param("charDrivenNick", TYPE_STRING, nick)
        tree.set_param("warpointsPos", TYPE_INT64, silver)
        tree.set_param("warpointsNeg", TYPE_INT64, 0)
        tree.set_param("goldBalance", TYPE_INT, gold)
        tree.set_param("unitMaxRank", TYPE_INT, 8)
        tree.set_param("chardToken", TYPE_INT64, chard_token)
        tree.set_param("serverTime", TYPE_INT64, now_ft)

        # Unlock all nation eras to rank 8
        eras_blk = tree.get_block("eras")
        if eras_blk is not None:
            for p in eras_blk.params:
                p.ptype = TYPE_INT
                p.value = 8

        # Populate hangar with all owned units (keep existing template blocks intact)
        hangar_blk = tree.ensure_block("hangar")
        existing_hangar = {b.name for b in hangar_blk.blocks}
        for uid in owned_units:
            if uid not in existing_hangar:
                hangar_blk.blocks.append(_make_hangar_unit_block(uid, now_ft))
                existing_hangar.add(uid)

        hangar_map = {b.name: b for b in hangar_blk.blocks} if (research_rows or loadout_rows) else {}

        # Apply persisted investMode (current researchable modification per unit)
        if research_rows:
            for rrow in research_rows:
                hnode = hangar_map.get(str(rrow["unit_id"]))
                if hnode is None:
                    continue
                invest_mod = str(rrow["invest_mod"] or "")
                if invest_mod:
                    hnode.set_param("investMode", TYPE_STRING, invest_mod)
                else:
                    hnode.remove_param("investMode")

        # Apply persisted lastWeapon / lastBullets0..5 from cln_update
        if loadout_rows:
            for lrow in loadout_rows:
                hnode = hangar_map.get(str(lrow["unit_id"]))
                if hnode is None:
                    continue
                last_weapon = str(lrow["last_weapon"] or "")
                if last_weapon:
                    hnode.set_param("lastWeapon", TYPE_STRING, last_weapon)
                try:
                    bullets = json.loads(lrow["last_bullets_json"] or "{}")
                except Exception:
                    bullets = {}
                if isinstance(bullets, dict):
                    for k, v in sorted(bullets.items()):
                        if k in ("lastBullets0", "lastBullets1", "lastBullets2", "lastBullets3", "lastBullets4", "lastBullets5"):
                            hnode.set_param(k, TYPE_STRING, str(v))

        # Maintain zero overlap between hangar and unitResearch (verified 2.61 contract)
        ur_blk = tree.get_block("unitResearch")
        if ur_blk is not None:
            ur_blk.blocks = [b for b in ur_blk.blocks if b.name not in owned_set]

        # Apply persisted unit modifications in strict aces.exe sequential order:
        #   persist -> enabled (only when False; default True) -> count
        if mod_rows:
            mods_blk = tree.ensure_block("modifications")
            mods_map = {b.name: b for b in mods_blk.blocks}
            purchased_mod_keys: set[str] = set()
            for mrow in mod_rows:
                if not int(mrow["owned"]):
                    continue
                key = f"{mrow['unit_id']}_{mrow['mod_id']}"
                mnode = mods_map.get(key)
                if mnode is None:
                    mnode = BlkNode(name=key)
                    mods_blk.blocks.append(mnode)
                    mods_map[key] = mnode
                is_persist = bool(int(mrow["persist"] or 0)) or bool(mnode.get_param("persist", False))
                is_enabled = bool(int(mrow["enabled"]))
                existing_cnt = int(mnode.get_param("count") or 0)
                cnt = int(mrow["count"] or 0)
                final_cnt = cnt if cnt > 0 else (existing_cnt if existing_cnt > 0 else 1)
                ordered_params: list[BlkParam] = []
                if is_persist:
                    ordered_params.append(BlkParam("persist", TYPE_BOOL, True))
                if not is_enabled:
                    ordered_params.append(BlkParam("enabled", TYPE_BOOL, False))
                ordered_params.append(BlkParam("count", TYPE_INT64, final_cnt))
                mnode.params = ordered_params
                purchased_mod_keys.add(key)
            if purchased_mod_keys:
                mr_blk = tree.get_block("modsResearch")
                if mr_blk is not None:
                    mr_blk.blocks = [b for b in mr_blk.blocks if b.name not in purchased_mod_keys]

        # Apply persisted weapon presets/packs
        if weapon_rows:
            weapons_blk = tree.ensure_block("weapons")
            weapons_map = {b.name: b for b in weapons_blk.blocks}
            for wrow in weapon_rows:
                wkey = f"{wrow['unit_id']}_{wrow['weapon_id']}"
                wnode = weapons_map.get(wkey)
                if wnode is None:
                    wnode = BlkNode(name=wkey)
                    weapons_blk.blocks.append(wnode)
                    weapons_map[wkey] = wnode
                wnode.set_param("count", TYPE_INT64, max(1, int(wrow["count"] or 1)))

        # Rewrite crew slots from persisted SQLite account_crews (including newly bought c21+ slots)
        crews_blk = tree.ensure_block("crews")
        seen_crews: set[str] = set()
        for cnode in crews_blk.blocks:
            seen_crews.add(cnode.name)
            crow = crew_map.get(cnode.name)
            if crow is None:
                continue
            self._apply_crew_row_to_node(cnode, crow)

        for ckey, crow in crew_map.items():
            if ckey in seen_crews:
                continue
            if self._crew_slot_template is not None:
                cnode = self._crew_slot_template.clone()
                cnode.name = ckey
            else:
                cnode = BlkNode(name=ckey)
            self._apply_crew_row_to_node(cnode, crow)
            crews_blk.blocks.append(cnode)

        def _crew_sort_key(node: BlkNode) -> tuple[int, str]:
            digits = node.name[1:] if node.name.startswith("c") else node.name
            return (int(digits), node.name) if digits.isdigit() else (999999, node.name)

        crews_blk.blocks.sort(key=_crew_sort_key)

        packed = dump_char_blk(tree)
        with self._lock:
            self._ent_cache[cache_key] = packed
            # Keep cache bounded
            if len(self._ent_cache) > 64:
                self._ent_cache.pop(next(iter(self._ent_cache)))
        return packed

    def build_public_userstat_blk(self, user_id: int) -> bytes:
        with self._lock:
            row = self._conn.execute(
                "SELECT nick, profile_revision, research_points FROM accounts WHERE user_id=?",
                (int(user_id),),
            ).fetchone()
            if row is None:
                return self._userstat_tpl_bytes
            cache_key = (int(user_id), int(row["profile_revision"]))
            cached = self._userstat_cache.get(cache_key)
            if cached is not None:
                return cached
            nick = str(row["nick"])
            rp_total = int(row["research_points"] or 0)

        tree = self._userstat_tpl_tree.clone()
        tree.set_param("nick", TYPE_STRING, nick)
        tree.set_param("userid", TYPE_STRING, str(int(user_id)))
        tree.set_param("exp", TYPE_INT, 100000 + rp_total)
        packed = dump_char_blk(tree)
        with self._lock:
            self._userstat_cache[cache_key] = packed
            if len(self._userstat_cache) > 64:
                self._userstat_cache.pop(next(iter(self._userstat_cache)))
        return packed

    def get_general_blk(self, user_id: int) -> bytes:
        with self._lock:
            row = self._conn.execute(
                "SELECT blk_blob FROM account_general_blk WHERE user_id=?", (int(user_id),)
            ).fetchone()
            if row is not None and row["blk_blob"]:
                return bytes(row["blk_blob"])
        return self._general_tpl_bytes

    @staticmethod
    def _apply_crew_row_to_node(cnode: BlkNode, crow: sqlite3.Row) -> None:
        cnode.set_param("country", TYPE_STRING, str(crow["country"]))
        row_keys = set(crow.keys())
        skill_points_raw = int(crow["skill_points_raw"] or 0) if "skill_points_raw" in row_keys else 0
        cnode.set_param("skillPointsManualChanges", TYPE_INT64, skill_points_raw)

        try:
            trained = json.loads(crow["trained_units_json"])
        except Exception:
            trained = []
        try:
            unit_specs = json.loads(crow["unit_specs_json"] or "{}") if "unit_specs_json" in row_keys else {}
            if not isinstance(unit_specs, dict):
                unit_specs = {}
        except Exception:
            unit_specs = {}
        try:
            skills = json.loads(crow["skills_json"] or "{}") if "skills_json" in row_keys else {}
            if not isinstance(skills, dict):
                skills = {}
        except Exception:
            skills = {}

        current_unit = str(crow["current_unit"] or "")
        if current_unit and current_unit not in trained:
            trained.append(current_unit)
        air_blk = cnode.ensure_block("aircrafts")
        new_params: list[BlkParam] = []
        for u in trained:
            if not u:
                continue
            uspec = max(0, min(2, int(unit_specs.get(str(u), 0) or 0)))
            new_params.append(BlkParam("trained", TYPE_STRING, str(u)))
            new_params.append(BlkParam("spec", TYPE_INT, uspec))
        if current_unit:
            new_params.append(BlkParam("current", TYPE_STRING, current_unit))
        air_blk.params = new_params

        for cat_name, sk_dict in skills.items():
            if not cat_name or not isinstance(sk_dict, dict):
                continue
            cat_blk = cnode.ensure_block(str(cat_name))
            mem_blk = cat_blk.ensure_block("crewMember_0")
            for sname, sval in sk_dict.items():
                if not sname:
                    continue
                iv = int(sval or 0)
                if iv > 0:
                    mem_blk.set_param(str(sname), TYPE_INT64, iv)

    def _invalidate_user_caches_locked(self, user_id: int) -> None:
        uid = int(user_id)
        for ck in [k for k in list(self._ent_cache) if k[0] == uid]:
            self._ent_cache.pop(ck, None)
        for ck in [k for k in list(self._userstat_cache) if k[0] == uid]:
            self._userstat_cache.pop(ck, None)

    def _deduct_currency_locked(
        self, user_id: int, cost_sl: int = 0, cost_ge: int = 0
    ) -> None:
        sl = max(0, int(cost_sl or 0))
        ge = max(0, int(cost_ge or 0))
        if sl == 0 and ge == 0:
            return
        row = self._conn.execute(
            "SELECT silver_lions, golden_eagles FROM accounts WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        if row is None:
            return
        new_sl = int(row["silver_lions"]) - sl if int(row["silver_lions"]) >= sl else int(row["silver_lions"])
        new_ge = int(row["golden_eagles"]) - ge if int(row["golden_eagles"]) >= ge else int(row["golden_eagles"])
        if new_sl != int(row["silver_lions"]) or new_ge != int(row["golden_eagles"]):
            self._conn.execute(
                "UPDATE accounts SET silver_lions=?, golden_eagles=? WHERE user_id=?",
                (new_sl, new_ge, int(user_id)),
            )

    @staticmethod
    def _safe_int(value: Any, default: int = 0) -> int:
        if value is None or value == "":
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            try:
                return int(float(value))
            except (TypeError, ValueError):
                return default

    def save_general_blk(self, user_id: int, raw_body: bytes, *, compr: str = "") -> bool:
        if not raw_body:
            return False
        # Normalize raw FatBLK (0x01) or 0x4C / client-framed LZ4 payload into packed 0x4C bytes.
        blob_to_store = raw_body
        try:
            raw_fat = unpack_char_blk(raw_body, compr=compr)
            # Validate it parses cleanly as FatBLK v1 before overwriting persisted settings
            _ = load_char_blk(raw_body, compr=compr)
            if raw_body[0] != 0x4C:
                # Re-wrap raw FatBLK in 0x4C LZ4 framing
                from lobby.fatblk import pack_char_blk

                blob_to_store = pack_char_blk(raw_fat)
        except Exception:
            # Store raw opaque bytes only if caller uploaded valid-looking non-empty blob
            return False

        now_iso = _utc_now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO account_general_blk(user_id, blk_blob, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET blk_blob=excluded.blk_blob, updated_at=excluded.updated_at
                    """,
                    (int(user_id), blob_to_store, now_iso),
                )
        return True

    # -- Crew & Unit persistence --------------------------------------------
    def list_crews(self, user_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT crew_key, country, current_unit, trained_units_json,
                       skill_points_raw, skills_json, unit_specs_json
                FROM account_crews WHERE user_id=? ORDER BY crew_key ASC
                """,
                (int(user_id),),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                try:
                    trained = json.loads(r["trained_units_json"])
                except Exception:
                    trained = []
                try:
                    skills = json.loads(r["skills_json"] or "{}")
                    if not isinstance(skills, dict):
                        skills = {}
                except Exception:
                    skills = {}
                try:
                    unit_specs = json.loads(r["unit_specs_json"] or "{}")
                    if not isinstance(unit_specs, dict):
                        unit_specs = {}
                except Exception:
                    unit_specs = {}
                sp_raw = int(r["skill_points_raw"] or 0)
                out.append(
                    {
                        "crew_key": str(r["crew_key"]),
                        "country": str(r["country"]),
                        "current_unit": str(r["current_unit"]),
                        "trained_units": trained,
                        "skill_points": sp_raw // 100,
                        "skill_points_raw": sp_raw,
                        "skills": skills,
                        "unit_specs": unit_specs,
                    }
                )
            return out

    def get_account_crews(
        self, user_id: int, country: str | None = None
    ) -> tuple[str, list[tuple[int, str]]]:
        """Return ``(country, [(crew_idx, current_unit), ...])`` for the account."""
        with self._lock:
            acc = self._conn.execute(
                "SELECT selected_country FROM accounts WHERE user_id=?",
                (int(user_id),),
            ).fetchone()
            target_country = str(country or "").strip()
            if not target_country and acc is not None:
                target_country = str(acc["selected_country"] or "").strip()
            if not target_country:
                target_country = "country_usa"
            rows = self._conn.execute(
                """
                SELECT crew_key, current_unit
                FROM account_crews
                WHERE user_id=? AND country=?
                ORDER BY crew_key ASC
                """,
                (int(user_id), target_country),
            ).fetchall()
        crews: list[tuple[int, str]] = []
        for r in rows:
            ck = str(r["crew_key"] or "").strip()
            unit = str(r["current_unit"] or "").strip()
            if not unit:
                continue
            digits = ck[1:] if ck.startswith("c") else ck
            if digits.isdigit():
                crews.append((int(digits), unit))
        crews.sort(key=lambda pair: pair[0])
        return target_country, crews

    def buy_crew_slot(
        self, user_id: int, country: str, *, cost_sl: int = 0, cost_ge: int = 0
    ) -> dict[str, Any]:
        clean_country = str(country or "").strip()
        if not clean_country:
            raise ValueError("country is required")
        uid = int(user_id)
        with self._lock:
            rows = self._conn.execute(
                "SELECT crew_key FROM account_crews WHERE user_id=?", (uid,)
            ).fetchall()
            max_idx = 20
            for r in rows:
                ck = str(r["crew_key"] or "")
                digits = ck[1:] if ck.startswith("c") else ck
                if digits.isdigit():
                    max_idx = max(max_idx, int(digits))
            new_key = f"c{max_idx + 1}"
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO account_crews(user_id, crew_key, country, current_unit, trained_units_json)
                    VALUES (?, ?, ?, '', '[]')
                    """,
                    (uid, new_key, clean_country),
                )
                self._deduct_currency_locked(uid, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (uid,),
                )
            self._invalidate_user_caches_locked(uid)
            return {
                "user_id": uid,
                "crew_key": new_key,
                "country": clean_country,
                "current_unit": "",
                "trained_units": [],
            }

    def assign_crew_unit(
        self,
        user_id: int,
        crew_key: str,
        unit_id: str,
        *,
        keep_curr: bool = False,
        cost_sl: int = 0,
        cost_ge: int = 0,
    ) -> dict[str, Any]:
        ck = str(crew_key or "").strip()
        uid = str(unit_id or "").strip()
        if not ck:
            raise ValueError("crew_key is required")
        acc_id = int(user_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT country, current_unit, trained_units_json FROM account_crews WHERE user_id=? AND crew_key=?",
                (acc_id, ck),
            ).fetchone()
            if row is None:
                raise KeyError(f"crew slot {ck!r} not found for user {user_id}")
            country = str(row["country"])
            existing_curr = str(row["current_unit"] or "")
            try:
                trained = json.loads(row["trained_units_json"])
            except Exception:
                trained = []

            if not uid:
                # Send crew to holiday
                with self._conn:
                    self._conn.execute(
                        "UPDATE account_crews SET current_unit='' WHERE user_id=? AND crew_key=?",
                        (acc_id, ck),
                    )
                    self._conn.execute(
                        "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                        (acc_id,),
                    )
                self._invalidate_user_caches_locked(acc_id)
                return {
                    "user_id": acc_id,
                    "crew_key": ck,
                    "country": country,
                    "current_unit": "",
                    "trained_units": trained,
                }

            if uid not in trained:
                trained.append(uid)
            new_curr = existing_curr if (keep_curr and existing_curr and existing_curr != uid) else uid
            with self._conn:
                self._conn.execute(
                    "INSERT OR IGNORE INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
                    (acc_id, uid),
                )
                if new_curr == uid:
                    self._conn.execute(
                        "UPDATE account_crews SET current_unit='' WHERE user_id=? AND current_unit=? AND crew_key<>?",
                        (acc_id, uid, ck),
                    )
                self._conn.execute(
                    "UPDATE account_crews SET current_unit=?, trained_units_json=? WHERE user_id=? AND crew_key=?",
                    (new_curr, json.dumps(trained, ensure_ascii=False), acc_id, ck),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET selected_country=?, selected_unit=?, profile_revision=profile_revision+1 WHERE user_id=?",
                    (country, new_curr, acc_id),
                )
            self._invalidate_user_caches_locked(acc_id)
            return {
                "user_id": acc_id,
                "crew_key": ck,
                "country": country,
                "current_unit": new_curr,
                "trained_units": trained,
            }

    def purchase_crew_skill_points(
        self, user_id: int, crew_key: str, pack_name: str
    ) -> dict[str, Any]:
        ck = str(crew_key or "").strip()
        pname = str(pack_name or "").strip()
        if not ck or not pname:
            raise ValueError("crew_key and pack_name are required")
        pack = self._crew_skill_packs.get(pname)
        if pack is None:
            raise KeyError(f"unknown skill point pack {pname!r}")
        cost_gold, crew_exp = pack
        delta_raw = max(0, int(crew_exp)) * 100
        acc_id = int(user_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT skill_points_raw FROM account_crews WHERE user_id=? AND crew_key=?",
                (acc_id, ck),
            ).fetchone()
            if row is None:
                raise KeyError(f"crew slot {ck!r} not found for user {user_id}")
            new_raw = int(row["skill_points_raw"] or 0) + delta_raw
            with self._conn:
                self._conn.execute(
                    "UPDATE account_crews SET skill_points_raw=? WHERE user_id=? AND crew_key=?",
                    (new_raw, acc_id, ck),
                )
                self._deduct_currency_locked(acc_id, cost_ge=cost_gold)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
        return {
            "user_id": acc_id,
            "crew_key": ck,
            "pack": pname,
            "added_points": crew_exp,
            "skill_points_raw": new_raw,
            "skill_points": new_raw // 100,
        }

    def upgrade_crew_skills(
        self,
        user_id: int,
        crew_key: str,
        skill_deltas: dict[str, dict[str, int]],
    ) -> dict[str, Any]:
        ck = str(crew_key or "").strip()
        if not ck:
            raise ValueError("crew_key is required")
        acc_id = int(user_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT skill_points_raw, skills_json FROM account_crews WHERE user_id=? AND crew_key=?",
                (acc_id, ck),
            ).fetchone()
            if row is None:
                raise KeyError(f"crew slot {ck!r} not found for user {user_id}")
            cur_raw = int(row["skill_points_raw"] or 0)
            try:
                skills = json.loads(row["skills_json"] or "{}")
                if not isinstance(skills, dict):
                    skills = {}
            except Exception:
                skills = {}

            total_cost_pts = 0
            applied = 0
            for cat_name, sdict in skill_deltas.items():
                cat = str(cat_name or "").strip()
                if not cat or not isinstance(sdict, dict):
                    continue
                cat_meta = self._crew_skills_meta.get(cat, {})
                cat_state = skills.get(cat)
                if not isinstance(cat_state, dict):
                    cat_state = {}
                for sk_name, raw_delta in sdict.items():
                    sname = str(sk_name or "").strip()
                    delta = self._safe_int(raw_delta, 0)
                    if not sname or delta <= 0:
                        continue
                    smeta = cat_meta.get(sname)
                    if smeta is not None:
                        min_lvl = int(smeta.get("min") or 0)
                        max_lvl = int(smeta.get("max") or 0)
                        level_exp = smeta.get("level_exp") or []
                    else:
                        min_lvl = 1 if (cat == "groundService" and sname == "repairRank") or (cat == "gunner" and sname == "members") else 0
                        max_lvl = 0
                        level_exp = []
                    cur_val = int(cat_state.get(sname, min_lvl))
                    if cur_val < min_lvl:
                        cur_val = min_lvl
                    new_val = cur_val + delta
                    if max_lvl > 0 and new_val > max_lvl:
                        new_val = max_lvl
                    if new_val <= cur_val:
                        continue
                    if level_exp:
                        total_cost_pts += sum(int(x) for x in level_exp[cur_val:new_val])
                    cat_state[sname] = new_val
                    applied += 1
                if cat_state:
                    skills[cat] = cat_state

            if applied == 0:
                return {
                    "user_id": acc_id,
                    "crew_key": ck,
                    "changed": False,
                    "applied": 0,
                    "spent_points": 0,
                    "skill_points_raw": cur_raw,
                }

            new_raw = max(0, cur_raw - total_cost_pts * 100)
            with self._conn:
                self._conn.execute(
                    "UPDATE account_crews SET skill_points_raw=?, skills_json=? WHERE user_id=? AND crew_key=?",
                    (new_raw, json.dumps(skills, ensure_ascii=False), acc_id, ck),
                )
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
            return {
                "user_id": acc_id,
                "crew_key": ck,
                "changed": True,
                "applied": applied,
                "spent_points": total_cost_pts,
                "skill_points_raw": new_raw,
                "skill_points": new_raw // 100,
                "skills": skills,
            }

    def specialize_crew_unit(
        self, user_id: int, crew_key: str, unit_id: str
    ) -> dict[str, Any]:
        ck = str(crew_key or "").strip()
        uid = str(unit_id or "").strip()
        if not ck or not uid:
            raise ValueError("crew_key and unit_id are required")
        acc_id = int(user_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT trained_units_json, unit_specs_json FROM account_crews WHERE user_id=? AND crew_key=?",
                (acc_id, ck),
            ).fetchone()
            if row is None:
                raise KeyError(f"crew slot {ck!r} not found for user {user_id}")
            try:
                trained = json.loads(row["trained_units_json"])
                if not isinstance(trained, list):
                    trained = []
            except Exception:
                trained = []
            try:
                unit_specs = json.loads(row["unit_specs_json"] or "{}")
                if not isinstance(unit_specs, dict):
                    unit_specs = {}
            except Exception:
                unit_specs = {}

            cur_spec = max(0, int(unit_specs.get(uid, 0) or 0))
            if cur_spec >= 2:
                return {
                    "user_id": acc_id,
                    "crew_key": ck,
                    "unit_id": uid,
                    "spec": 2,
                    "changed": False,
                }
            new_spec = cur_spec + 1
            if uid not in trained:
                trained.append(uid)
            unit_specs[uid] = new_spec

            prices = self._unit_spec_prices.get(uid, {})
            cost_sl = int(prices.get("expert_sl", 0)) if new_spec == 1 else 0
            cost_ge = int(prices.get("ace_ge", 0)) if new_spec == 2 else 0

            with self._conn:
                self._conn.execute(
                    "UPDATE account_crews SET trained_units_json=?, unit_specs_json=? WHERE user_id=? AND crew_key=?",
                    (
                        json.dumps(trained, ensure_ascii=False),
                        json.dumps(unit_specs, ensure_ascii=False),
                        acc_id,
                        ck,
                    ),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
            return {
                "user_id": acc_id,
                "crew_key": ck,
                "unit_id": uid,
                "spec": new_spec,
                "changed": True,
                "cost_sl": cost_sl,
                "cost_ge": cost_ge,
            }

    def add_owned_unit(self, user_id: int, unit_id: str) -> bool:
        return self.buy_unit(user_id, unit_id)

    def buy_unit(
        self, user_id: int, unit_id: str, *, cost_sl: int = 0, cost_ge: int = 0
    ) -> bool:
        uid = str(unit_id or "").strip()
        if not uid:
            return False
        acc_id = int(user_id)
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
                    (acc_id, uid),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
            return cur.rowcount > 0

    def set_researchable_mod(self, user_id: int, unit_id: str, mod_id: str) -> dict[str, Any]:
        unit = str(unit_id or "").strip()
        mod = str(mod_id or "").strip()
        if not unit:
            raise ValueError("unit_id is required")
        acc_id = int(user_id)
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO account_unit_research(user_id, unit_id, invest_mod)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, unit_id) DO UPDATE SET invest_mod=excluded.invest_mod
                    """,
                    (acc_id, unit, mod),
                )
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
        return {"user_id": acc_id, "unit_id": unit, "invest_mod": mod}

    def _resolve_child_mods(self, unit_id: str, parent_mod_id: str) -> list[tuple[str, int]]:
        unit_mods = self._unit_price_mods.get(unit_id)
        entries = self._mod_children.get(parent_mod_id, [])
        if unit_mods is not None:
            matched = [
                (str(e["mod"]), int(e["max_count"]))
                for e in entries
                if str(e["mod"]) in unit_mods
            ]
            if matched:
                return matched
            if parent_mod_id.endswith("_ammo_pack"):
                base = parent_mod_id[: -len("_ammo_pack")]
                if base in unit_mods:
                    return [(base, 30)]
            return []
        if entries:
            return [(str(e["mod"]), int(e["max_count"])) for e in entries]
        if parent_mod_id.endswith("_ammo_pack"):
            return [(parent_mod_id[: -len("_ammo_pack")], 30)]
        return []

    def _is_expendable_mod(self, unit_id: str, mod_id: str) -> tuple[bool, int]:
        if mod_id in self._child_mod_max:
            return True, self._child_mod_max[mod_id]
        if mod_id.endswith("_expendable"):
            return True, 30
        umods = self._unit_price_mods.get(unit_id)
        if umods is not None and mod_id in umods:
            meta = umods[mod_id]
            if "cost" in meta and "openCostGold" not in meta and "costGold" not in meta:
                return True, 30
        return False, 1

    def _grant_child_mods_locked(self, acc_id: int, unit_id: str, parent_mod_id: str) -> int:
        children = self._resolve_child_mods(unit_id, parent_mod_id)
        for child_mod, child_max in children:
            qty = max(child_max, 30)
            self._conn.execute(
                """
                INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                VALUES (?, ?, ?, 1, ?, 1, 1)
                ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                    owned=1,
                    persist=1,
                    enabled=1,
                    count=MAX(account_unit_mods.count, excluded.count)
                """,
                (acc_id, unit_id, child_mod, qty),
            )
        return len(children)

    def buy_modification(
        self,
        user_id: int,
        unit_id: str,
        mod_id: str,
        *,
        count: int = 1,
        cost_sl: int = 0,
        cost_ge: int = 0,
    ) -> dict[str, Any]:
        unit = str(unit_id or "").strip()
        mod = str(mod_id or "").strip()
        if not unit or not mod:
            raise ValueError("unit_id and mod_id are required")
        qty = max(1, int(count or 1))
        acc_id = int(user_id)
        is_exp, max_count = self._is_expendable_mod(unit, mod)
        cap = max(max_count, qty)
        with self._lock:
            with self._conn:
                if is_exp:
                    self._conn.execute(
                        """
                        INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                        VALUES (?, ?, ?, 1, ?, 1, 1)
                        ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                            owned=1,
                            persist=1,
                            enabled=1,
                            count=MIN(?, account_unit_mods.count + excluded.count)
                        """,
                        (acc_id, unit, mod, qty, cap),
                    )
                else:
                    self._conn.execute(
                        """
                        INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                        VALUES (?, ?, ?, 1, ?, 1, 0)
                        ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                            owned=1,
                            count=MAX(account_unit_mods.count, excluded.count),
                            enabled=1
                        """,
                        (acc_id, unit, mod, qty),
                    )
                children_granted = self._grant_child_mods_locked(acc_id, unit, mod)
                self._conn.execute(
                    "UPDATE account_unit_research SET invest_mod='' WHERE user_id=? AND unit_id=? AND invest_mod=?",
                    (acc_id, unit, mod),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
        return {
            "user_id": acc_id,
            "unit_id": unit,
            "mod_id": mod,
            "count": qty,
            "enabled": True,
            "persist": is_exp,
            "children_granted": children_granted,
        }

    def buy_all_modifications(
        self,
        user_id: int,
        unit_id: str,
        *,
        force_open: bool = True,
        cost_sl: int = 0,
        cost_ge: int = 0,
    ) -> dict[str, Any]:
        del force_open
        unit = str(unit_id or "").strip()
        if not unit:
            raise ValueError("unit_id is required")
        acc_id = int(user_id)
        unit_mods = self._unit_price_mods.get(unit, {})
        granted = 0
        with self._lock:
            with self._conn:
                for mod_id in unit_mods:
                    if mod_id in _SKIP_BUY_ALL_MODS:
                        continue
                    is_exp, max_count = self._is_expendable_mod(unit, mod_id)
                    if is_exp:
                        qty = max(max_count, 30)
                        self._conn.execute(
                            """
                            INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                            VALUES (?, ?, ?, 1, ?, 1, 1)
                            ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                                owned=1,
                                persist=1,
                                enabled=1,
                                count=MAX(account_unit_mods.count, excluded.count)
                            """,
                            (acc_id, unit, mod_id, qty),
                        )
                    else:
                        self._conn.execute(
                            """
                            INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                            VALUES (?, ?, ?, 1, 1, 1, 0)
                            ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                                owned=1,
                                count=MAX(account_unit_mods.count, 1),
                                enabled=1
                            """,
                            (acc_id, unit, mod_id),
                        )
                        self._grant_child_mods_locked(acc_id, unit, mod_id)
                    granted += 1
                self._conn.execute(
                    "UPDATE account_unit_research SET invest_mod='' WHERE user_id=? AND unit_id=?",
                    (acc_id, unit),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
        return {"user_id": acc_id, "unit_id": unit, "granted": granted}

    def set_modifications_enabled(
        self, user_id: int, updates: dict[str, dict[str, bool]]
    ) -> dict[str, Any]:
        acc_id = int(user_id)
        applied = 0
        with self._lock:
            existing_rows = self._conn.execute(
                "SELECT unit_id, mod_id FROM account_unit_mods WHERE user_id=? AND owned=1",
                (acc_id,),
            ).fetchall()
            owned_pairs = {(str(r["unit_id"]), str(r["mod_id"])) for r in existing_rows}
            tpl_mods_blk = self._ent_tpl_tree.get_block("modifications")
            tpl_counts = (
                {b.name: int(b.get_param("count") or 0) for b in tpl_mods_blk.blocks}
                if tpl_mods_blk is not None
                else {}
            )
            with self._conn:
                for unit_id, mods_dict in updates.items():
                    u = str(unit_id or "").strip()
                    if not u or not isinstance(mods_dict, dict):
                        continue
                    unit_price_mods = self._unit_price_mods.get(u, {})
                    for mod_id, is_enabled in mods_dict.items():
                        m = str(mod_id or "").strip()
                        if not m:
                            continue
                        key = f"{u}_{m}"
                        in_db = (u, m) in owned_pairs
                        in_tpl = key in self._template_owned_mods
                        is_free_default = m in unit_price_mods and len(unit_price_mods[m]) == 0
                        if not (in_db or in_tpl or is_free_default):
                            continue
                        persist_flag = 1 if key in self._template_persist_mods else 0
                        init_count = max(1, tpl_counts.get(key, 0))
                        self._conn.execute(
                            """
                            INSERT INTO account_unit_mods(user_id, unit_id, mod_id, owned, count, enabled, persist)
                            VALUES (?, ?, ?, 1, ?, ?, ?)
                            ON CONFLICT(user_id, unit_id, mod_id) DO UPDATE SET
                                enabled=excluded.enabled
                            """,
                            (acc_id, u, m, init_count, 1 if is_enabled else 0, persist_flag),
                        )
                        owned_pairs.add((u, m))
                        applied += 1
                if applied > 0:
                    self._conn.execute(
                        "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                        (acc_id,),
                    )
            if applied > 0:
                self._invalidate_user_caches_locked(acc_id)
        return {"user_id": acc_id, "applied": applied}

    def apply_cln_update(self, user_id: int, headers: Any, body: bytes) -> dict[str, Any]:
        blk = self._parse_char_blk(headers, body)
        if blk is None:
            return {"changed": False, "updated_units": 0}
        hangar_blk = blk.get_block("hangar")
        if hangar_blk is None or not hangar_blk.blocks:
            return {"changed": False, "updated_units": 0}

        acc_id = int(user_id)
        updated_units = 0
        bullet_keys = ("lastBullets0", "lastBullets1", "lastBullets2", "lastBullets3", "lastBullets4", "lastBullets5")
        with self._lock:
            with self._conn:
                for ublk in hangar_blk.blocks:
                    unit_id = str(ublk.name or "").strip()
                    if not unit_id:
                        continue
                    has_wep = ublk.has_param("lastWeapon")
                    new_wep = str(ublk.get_param("lastWeapon", "")) if has_wep else None
                    new_bullets: dict[str, str] = {}
                    for bk in bullet_keys:
                        if ublk.has_param(bk):
                            new_bullets[bk] = str(ublk.get_param(bk, ""))
                    if new_wep is None and not new_bullets:
                        continue

                    row = self._conn.execute(
                        "SELECT last_weapon, last_bullets_json FROM account_unit_loadout WHERE user_id=? AND unit_id=?",
                        (acc_id, unit_id),
                    ).fetchone()
                    cur_wep = str(row["last_weapon"] or "") if row is not None else ""
                    try:
                        cur_bullets = json.loads(row["last_bullets_json"] or "{}") if row is not None else {}
                    except Exception:
                        cur_bullets = {}
                    if not isinstance(cur_bullets, dict):
                        cur_bullets = {}

                    merged_wep = new_wep if new_wep is not None else cur_wep
                    merged_bullets = dict(cur_bullets)
                    merged_bullets.update(new_bullets)

                    self._conn.execute(
                        """
                        INSERT INTO account_unit_loadout(user_id, unit_id, last_weapon, last_bullets_json)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id, unit_id) DO UPDATE SET
                            last_weapon=excluded.last_weapon,
                            last_bullets_json=excluded.last_bullets_json
                        """,
                        (acc_id, unit_id, merged_wep, json.dumps(merged_bullets, ensure_ascii=False)),
                    )
                    updated_units += 1

                if updated_units > 0:
                    self._conn.execute(
                        "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                        (acc_id,),
                    )
            if updated_units > 0:
                self._invalidate_user_caches_locked(acc_id)
        return {"changed": updated_units > 0, "updated_units": updated_units}

    def get_account_unit_mods_and_loadouts(
        self, user_id: int, unit_ids: list[str] | None = None
    ) -> tuple[list[tuple[str, str, int, bool, bool]], dict[str, tuple[str, dict[str, str]]]]:
        """Return ``(unit_mods, unit_loadouts)`` for ``econ_packet.build_player_econ_packet``."""
        acc_id = int(user_id)
        filter_set = {str(u).strip() for u in (unit_ids or []) if str(u).strip()}
        with self._lock:
            mod_rows = self._conn.execute(
                """
                SELECT unit_id, mod_id, count, enabled, persist
                FROM account_unit_mods
                WHERE user_id=? AND owned=1
                ORDER BY unit_id ASC, mod_id ASC
                """,
                (acc_id,),
            ).fetchall()
            loadout_rows = self._conn.execute(
                "SELECT unit_id, last_weapon, last_bullets_json FROM account_unit_loadout WHERE user_id=?",
                (acc_id,),
            ).fetchall()

        unit_mods: list[tuple[str, str, int, bool, bool]] = []
        for r in mod_rows:
            u = str(r["unit_id"])
            if filter_set and u not in filter_set:
                continue
            cnt = int(r["count"] or 0)
            unit_mods.append((u, str(r["mod_id"]), cnt if cnt > 0 else 1, bool(int(r["enabled"])), bool(int(r["persist"] or 0))))

        unit_loadouts: dict[str, tuple[str, dict[str, str]]] = {}
        for r in loadout_rows:
            u = str(r["unit_id"])
            if filter_set and u not in filter_set:
                continue
            try:
                bullets = json.loads(r["last_bullets_json"] or "{}")
            except Exception:
                bullets = {}
            if not isinstance(bullets, dict):
                bullets = {}
            unit_loadouts[u] = (str(r["last_weapon"] or ""), {str(k): str(v) for k, v in bullets.items()})

        return unit_mods, unit_loadouts

    def get_unit_enabled_modifications(self, user_id: int, unit_id: str) -> list[str]:
        """Return sorted list of enabled modification IDs for ``(user_id, unit_id)``."""
        unit = str(unit_id or "").strip()
        if not unit:
            return []
        acc_id = int(user_id)
        prefix = f"{unit}_"
        skip_mods = {"premExpMul", "allowPremDecals"}
        enabled_set: set[str] = set()

        with self._lock:
            # Layer 1: template defaults from entitlements template
            mods_blk = self._ent_tpl_tree.get_block("modifications")
            if mods_blk is not None:
                for blk in mods_blk.blocks:
                    if not blk.name.startswith(prefix):
                        continue
                    mod_id = blk.name[len(prefix) :]
                    if not mod_id or mod_id in skip_mods:
                        continue
                    if bool(blk.get_param("enabled", True)):
                        enabled_set.add(mod_id)

            # Layer 2: persisted SQLite account_unit_mods (owned=1)
            rows = self._conn.execute(
                """
                SELECT mod_id, enabled
                FROM account_unit_mods
                WHERE user_id=? AND unit_id=? AND owned=1
                """,
                (acc_id, unit),
            ).fetchall()
            for r in rows:
                mod_id = str(r["mod_id"] or "").strip()
                if not mod_id or mod_id in skip_mods:
                    continue
                if int(r["enabled"] or 0) != 0:
                    enabled_set.add(mod_id)
                else:
                    enabled_set.discard(mod_id)

        return sorted(enabled_set)

    def buy_weapon(
        self,
        user_id: int,
        unit_id: str,
        weapon_id: str,
        *,
        count: int = 1,
        cost_sl: int = 0,
        cost_ge: int = 0,
    ) -> dict[str, Any]:
        unit = str(unit_id or "").strip()
        weapon = str(weapon_id or "").strip()
        if not unit or not weapon:
            raise ValueError("unit_id and weapon_id are required")
        qty = max(1, int(count or 1))
        acc_id = int(user_id)
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO account_unit_weapons(user_id, unit_id, weapon_id, count)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id, unit_id, weapon_id) DO UPDATE SET
                        count=MIN(999, account_unit_weapons.count + excluded.count)
                    """,
                    (acc_id, unit, weapon, qty),
                )
                self._deduct_currency_locked(acc_id, cost_sl=cost_sl, cost_ge=cost_ge)
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (acc_id,),
                )
            self._invalidate_user_caches_locked(acc_id)
        return {"user_id": acc_id, "unit_id": unit, "weapon_id": weapon, "count": qty}

    def _parse_char_blk(self, headers: Any, body: bytes) -> BlkNode | None:
        if not body:
            return None
        compr = headers.get("compr") if headers is not None else ""
        try:
            return load_char_blk(body, compr=str(compr or ""))
        except Exception:
            return None

    def _parse_mutation_params(self, headers: Any, body: bytes) -> tuple[dict[str, str], BlkNode | None]:
        params: dict[str, str] = {}
        # Header hints used by WT char client
        for k in ("crew", "crewid", "slot", "idx", "aircraft", "unit", "country", "name", "mod", "modification", "weapon"):
            v = headers.get(k) if headers is not None else None
            if v:
                params[k] = str(v).strip()
        if not body:
            return params, None
        # Try FatBLK body first (supports 0x4C, raw 0x01, and WT client 4-byte BE raw_len + LZ4/bz2/gzip)
        blk = self._parse_char_blk(headers, body)
        if blk is not None:
            for p in blk.params:
                params[p.name.lower()] = str(p.value)
            return params, blk
        # Try JSON
        text = body.decode("utf-8", "replace").strip()
        if text.startswith("{"):
            try:
                obj = json.loads(text)
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, (str, int, float, bool)):
                            params[str(k).lower()] = str(v)
                    return params, None
            except Exception:
                pass
        # Try form-urlencoded
        if "=" in text and not body[:1] in (b"\x01", b"\x4c"):
            try:
                qs = parse_qs(text, keep_blank_values=True)
                for k, vals in qs.items():
                    if vals:
                        params[str(k).lower()] = vals[0].strip()
                if params:
                    return params, None
            except Exception:
                pass
        return params, None

    @staticmethod
    def _to_bool(val: Any, default: bool = False) -> bool:
        if val is None or val == "":
            return default
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in ("1", "true", "yes", "on")

    def handle_crew_or_unit_mutation(
        self, user_id: int, action: str, headers: Any, body: bytes
    ) -> dict[str, Any]:
        params, blk = self._parse_mutation_params(headers, body)
        cost_sl = self._safe_int(params.get("cost"), 0)
        cost_ge = self._safe_int(params.get("costgold"), 0)
        changed = False

        if action == "cln_buy_slot":
            country = params.get("country") or ""
            if country:
                self.buy_crew_slot(user_id, country, cost_sl=cost_sl, cost_ge=cost_ge)
                changed = True

        elif action == "cln_train_aircraft":
            raw_crew = (
                params.get("idx")
                if "idx" in params
                else params.get("crew") or params.get("crewid") or params.get("slot") or ""
            )
            has_unit = any(k in params for k in ("aircraft", "unit", "name"))
            unit = params.get("aircraft") if "aircraft" in params else (
                params.get("unit") if "unit" in params else params.get("name", "")
            )
            keep_curr = self._to_bool(params.get("keep_curr"), False)
            crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
            if crew_key and has_unit:
                try:
                    self.assign_crew_unit(
                        user_id,
                        crew_key,
                        unit,
                        keep_curr=keep_curr,
                        cost_sl=cost_sl,
                        cost_ge=cost_ge,
                    )
                    changed = True
                except KeyError:
                    pass

        elif action == "cln_bulk_train_aircraft":
            items_applied = 0
            if blk is not None and blk.blocks:
                for node in blk.blocks:
                    p_map = {p.name.lower(): p.value for p in node.params}
                    raw_crew = p_map.get("idx", p_map.get("crew", p_map.get("crewid", p_map.get("slot", ""))))
                    if raw_crew == "":
                        continue
                    has_unit = any(k in p_map for k in ("aircraft", "unit", "name"))
                    if not has_unit:
                        continue
                    unit = str(p_map.get("aircraft", p_map.get("unit", p_map.get("name", ""))))
                    keep_curr = self._to_bool(p_map.get("keep_curr"), False)
                    crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
                    try:
                        self.assign_crew_unit(user_id, crew_key, unit, keep_curr=keep_curr)
                        items_applied += 1
                    except KeyError:
                        pass
            if items_applied == 0:
                raw_crew = (
                    params.get("idx")
                    if "idx" in params
                    else params.get("crew") or params.get("crewid") or params.get("slot") or ""
                )
                has_unit = any(k in params for k in ("aircraft", "unit", "name"))
                unit = params.get("aircraft") if "aircraft" in params else (
                    params.get("unit") if "unit" in params else params.get("name", "")
                )
                crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
                if crew_key and has_unit:
                    try:
                        self.assign_crew_unit(user_id, crew_key, unit)
                        items_applied += 1
                    except KeyError:
                        pass
            changed = items_applied > 0

        elif action == "cln_buy_aircraft":
            unit = params.get("name") or params.get("aircraft") or params.get("unit") or ""
            if unit:
                self.buy_unit(user_id, unit, cost_sl=cost_sl, cost_ge=cost_ge)
                changed = True

        elif action == "cln_set_researchable":
            unit = params.get("unit") or params.get("aircraft") or ""
            mod = params.get("mod") or params.get("modification") or ""
            if unit:
                self.set_researchable_mod(user_id, unit, mod)
                changed = True

        elif action == "cln_reset_researchable":
            unit = params.get("unit") or params.get("aircraft") or ""
            if unit:
                self.set_researchable_mod(user_id, unit, "")
                changed = True

        elif action == "cln_buy_modification":
            unit = params.get("aircraft") or params.get("unit") or ""
            mod = params.get("modification") or params.get("mod") or ""
            count = self._safe_int(params.get("count"), 1)
            if unit and mod:
                self.buy_modification(
                    user_id, unit, mod, count=count, cost_sl=cost_sl, cost_ge=cost_ge
                )
                changed = True

        elif action == "cln_buy_all_modification":
            unit = params.get("unit") or params.get("aircraft") or params.get("name") or ""
            force_open = self._to_bool(params.get("forceopen"), True)
            if unit:
                self.buy_all_modifications(
                    user_id, unit, force_open=force_open, cost_sl=cost_sl, cost_ge=cost_ge
                )
                changed = True

        elif action == "cln_enable_modifications":
            updates: dict[str, dict[str, bool]] = {}
            if blk is not None:
                for ublk in blk.blocks:
                    if not ublk.name:
                        continue
                    udict = updates.setdefault(ublk.name, {})
                    for p in ublk.params:
                        udict[p.name] = bool(p.value)
            if updates:
                res = self.set_modifications_enabled(user_id, updates)
                changed = res["applied"] > 0

        elif action == "cln_buy_weapon":
            unit = params.get("aircraft") or params.get("unit") or ""
            weapon = params.get("weapon") or params.get("name") or ""
            count = self._safe_int(params.get("count"), 1)
            if unit and weapon:
                self.buy_weapon(
                    user_id, unit, weapon, count=count, cost_sl=cost_sl, cost_ge=cost_ge
                )
                changed = True

        elif action == "cln_change_country":
            country = params.get("country") or ""
            if country:
                with self._lock:
                    with self._conn:
                        self._conn.execute(
                            "UPDATE accounts SET selected_country=?, profile_revision=profile_revision+1 WHERE user_id=?",
                            (country, int(user_id)),
                        )
                    self._invalidate_user_caches_locked(int(user_id))
                changed = True

        elif action == "cln_purchase_skill_points":
            raw_crew = (
                params.get("id")
                if "id" in params
                else params.get("crew") or params.get("crewid") or params.get("slot") or ""
            )
            pack_name = params.get("pack") or ""
            crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
            if crew_key and pack_name:
                try:
                    self.purchase_crew_skill_points(user_id, crew_key, pack_name)
                    changed = True
                except KeyError:
                    pass

        elif action == "cln_upgrade_crew":
            raw_crew = (
                params.get("id")
                if "id" in params
                else params.get("crew") or params.get("crewid") or params.get("slot") or ""
            )
            crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
            skill_deltas: dict[str, dict[str, int]] = {}
            if blk is not None:
                for cat_blk in blk.blocks:
                    if not cat_blk.name:
                        continue
                    cdict = skill_deltas.setdefault(cat_blk.name, {})
                    for p in cat_blk.params:
                        delta = self._safe_int(p.value, 0)
                        if delta > 0:
                            cdict[p.name] = delta
            if crew_key and skill_deltas:
                try:
                    res = self.upgrade_crew_skills(user_id, crew_key, skill_deltas)
                    changed = bool(res.get("changed"))
                except KeyError:
                    pass

        elif action == "cln_specialize_crew":
            raw_crew = (
                params.get("id")
                if "id" in params
                else params.get("crew") or params.get("crewid") or params.get("slot") or ""
            )
            unit = params.get("aircraft") or params.get("unit") or params.get("name") or ""
            crew_key = f"c{raw_crew}" if str(raw_crew).isdigit() else str(raw_crew)
            if crew_key and unit:
                try:
                    res = self.specialize_crew_unit(user_id, crew_key, unit)
                    changed = bool(res.get("changed"))
                except KeyError:
                    pass

        return {"action": action, "changed": changed, "params": params}

    # -- Short-token SSO & Nickname Rename ----------------------------------
    def _prune_short_tokens_locked(self, now: float) -> None:
        expired = [k for k, (_uid, exp) in self._short_tokens.items() if exp <= now]
        for k in expired:
            self._short_tokens.pop(k, None)

    def issue_short_token(
        self,
        session_token: str = "",
        *,
        user_id: int | None = None,
        ttl_sec: int = 900,
    ) -> str | None:
        now = time.time()
        clean_tok = str(session_token or "").strip()
        target_uid: int | None = int(user_id) if user_id is not None else None
        with self._lock:
            self._prune_short_tokens_locked(now)
            if clean_tok:
                row = self._conn.execute(
                    "SELECT user_id FROM sessions WHERE token=? LIMIT 1",
                    (clean_tok,),
                ).fetchone()
                if row is not None:
                    target_uid = int(row["user_id"])
            if target_uid is None:
                return None
            exists = self._conn.execute(
                "SELECT 1 FROM accounts WHERE user_id=? LIMIT 1", (target_uid,)
            ).fetchone()
            if exists is None:
                return None
            stoken = secrets.token_hex(24)
            self._short_tokens[stoken] = (target_uid, now + max(60, int(ttl_sec)))
            return stoken

    def resolve_short_token(self, stoken: str) -> int | None:
        key = str(stoken or "").strip()
        if not key:
            return None
        now = time.time()
        with self._lock:
            self._prune_short_tokens_locked(now)
            entry = self._short_tokens.get(key)
            if entry is None:
                return None
            uid, exp = entry
            return int(uid) if exp > now else None

    def rename_account(self, user_id: int, new_nick: str) -> dict[str, Any]:
        clean = str(new_nick or "").strip()
        if len(clean) < 2 or len(clean) > 24:
            raise AuthError("INVALID_NICK", "昵称长度需在 2 到 24 个字符之间")
        forbidden = set('<>"\'\\/\r\n')
        if any(ord(c) < 32 or c in forbidden for c in clean):
            raise AuthError("INVALID_NICK", "昵称包含非法字符")
        acc_id = int(user_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id FROM accounts WHERE user_id=?", (acc_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"account {acc_id} not found")
            dup = self._conn.execute(
                "SELECT user_id FROM accounts WHERE LOWER(nick)=LOWER(?) AND user_id<>?",
                (clean, acc_id),
            ).fetchone()
            if dup is not None:
                raise AuthError("NICK_TAKEN", f"昵称已被占用：{clean}")
            with self._conn:
                self._conn.execute(
                    "UPDATE accounts SET nick=?, profile_revision=profile_revision+1 WHERE user_id=?",
                    (clean, acc_id),
                )
            self._invalidate_user_caches_locked(acc_id)
            return self.get_account_public(acc_id) or {}

    # -- D4 Schema Migration & Post-Match Settlement Write-Back -------------
    def _migrate_schema_locked(self) -> None:
        cols = {
            str(r["name"])
            for r in self._conn.execute("PRAGMA table_info(accounts)").fetchall()
        }
        additions = [
            ("battles_played", "INTEGER NOT NULL DEFAULT 0"),
            ("battles_won", "INTEGER NOT NULL DEFAULT 0"),
            ("battles_lost", "INTEGER NOT NULL DEFAULT 0"),
            ("total_spawns", "INTEGER NOT NULL DEFAULT 0"),
            ("total_deaths", "INTEGER NOT NULL DEFAULT 0"),
            ("total_shots", "INTEGER NOT NULL DEFAULT 0"),
            ("research_points", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for col, ddl in additions:
            if col not in cols:
                self._conn.execute(f"ALTER TABLE accounts ADD COLUMN {col} {ddl}")

        mod_cols = {
            str(r["name"])
            for r in self._conn.execute("PRAGMA table_info(account_unit_mods)").fetchall()
        }
        if "persist" not in mod_cols:
            self._conn.execute("ALTER TABLE account_unit_mods ADD COLUMN persist INTEGER NOT NULL DEFAULT 0")

        crew_cols = {
            str(r["name"])
            for r in self._conn.execute("PRAGMA table_info(account_crews)").fetchall()
        }
        crew_additions = [
            ("skill_points_raw", "INTEGER NOT NULL DEFAULT 0"),
            ("skills_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("unit_specs_json", "TEXT NOT NULL DEFAULT '{}'"),
        ]
        for col, ddl in crew_additions:
            if col not in crew_cols:
                self._conn.execute(f"ALTER TABLE account_crews ADD COLUMN {col} {ddl}")

    def _backfill_all_shop_units_locked(self) -> None:
        all_units = sorted(set(self._catalog_units) | set(self._default_hangar_units))
        if not all_units:
            return
        canon_set = set(all_units)
        canon_by_lower = {u.lower(): u for u in all_units}
        acc_rows = self._conn.execute("SELECT user_id FROM accounts").fetchall()
        for arow in acc_rows:
            uid = int(arow["user_id"])
            changed = False
            cur_rows = self._conn.execute(
                "SELECT unit_id FROM account_owned_units WHERE user_id=?",
                (uid,),
            ).fetchall()
            cur_units = {str(r["unit_id"]) for r in cur_rows}
            stale_lower = [
                u for u in cur_units if u not in canon_set and u.lower() in canon_by_lower
            ]
            if stale_lower:
                self._conn.executemany(
                    "DELETE FROM account_owned_units WHERE user_id=? AND unit_id=?",
                    [(uid, u) for u in stale_lower],
                )
                changed = True
            missing = [u for u in all_units if u not in cur_units]
            if missing:
                self._conn.executemany(
                    "INSERT OR IGNORE INTO account_owned_units(user_id, unit_id) VALUES (?, ?)",
                    [(uid, u) for u in missing],
                )
                changed = True
            if changed:
                self._conn.execute(
                    "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                    (uid,),
                )

    def _cleanup_and_backfill_mods_locked(self) -> None:
        rows = self._conn.execute(
            "SELECT user_id, unit_id, mod_id, owned, count, enabled, persist FROM account_unit_mods"
        ).fetchall()
        changed_users: set[int] = set()
        for r in rows:
            uid = int(r["user_id"])
            unit_id = str(r["unit_id"])
            mod_id = str(r["mod_id"])
            key = f"{unit_id}_{mod_id}"
            # Remove bogus unowned rows minted by earlier Test Drive cln_enable_modifications bug
            if int(r["count"] or 0) == 0 and int(r["enabled"] or 0) == 0 and key not in self._template_owned_mods:
                self._conn.execute(
                    "DELETE FROM account_unit_mods WHERE user_id=? AND unit_id=? AND mod_id=?",
                    (uid, unit_id, mod_id),
                )
                changed_users.add(uid)
                continue
            if int(r["owned"] or 0):
                # Ensure template persist flag is preserved
                if key in self._template_persist_mods and not int(r["persist"] or 0):
                    self._conn.execute(
                        "UPDATE account_unit_mods SET persist=1 WHERE user_id=? AND unit_id=? AND mod_id=?",
                        (uid, unit_id, mod_id),
                    )
                    changed_users.add(uid)
                if self._grant_child_mods_locked(uid, unit_id, mod_id) > 0:
                    changed_users.add(uid)
        for uid in changed_users:
            self._conn.execute(
                "UPDATE accounts SET profile_revision=profile_revision+1 WHERE user_id=?",
                (uid,),
            )

    def matches_count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM match_results").fetchone()
            return int(row["c"]) if row else 0

    def _hydrate_match_row_locked(self, row: sqlite3.Row) -> dict[str, Any]:
        md = dict(row)
        prows = self._conn.execute(
            """
            SELECT user_id, nick, team, result, units_used_json, spawns, deaths,
                   shots_fired, sl_earned, rp_earned
            FROM match_player_results
            WHERE match_id=?
            ORDER BY id ASC
            """,
            (int(md["match_id"]),),
        ).fetchall()
        players: list[dict[str, Any]] = []
        for pr in prows:
            pd = dict(pr)
            try:
                pd["units_used"] = json.loads(pd.pop("units_used_json") or "[]")
            except Exception:
                pd["units_used"] = []
            players.append(pd)
        md["players"] = players
        return md

    def record_match_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Idempotently persist a settled battle result & update participating accounts."""
        session_id = int(payload.get("session_id") or 0)
        if session_id <= 0:
            raise ValueError("session_id must be a positive integer")

        room_id = int(payload.get("room_id") or 0)
        map_id = str(payload.get("map_id") or "")
        mission = str(payload.get("mission") or "")
        mode = str(payload.get("mode") or "")
        settled_status = int(payload.get("settled_status") or 0)
        winner_team = int(payload.get("winner_team") or 0)
        if winner_team == 0 and settled_status in (2, 3):
            winner_team = 1 if settled_status == 2 else 2
        team1_tickets = int(payload.get("team1_tickets") if payload.get("team1_tickets") is not None else -1)
        team2_tickets = int(payload.get("team2_tickets") if payload.get("team2_tickets") is not None else -1)
        duration_sec = float(payload.get("duration_sec") or 0.0)
        end_reason = str(payload.get("end_reason") or "natural_settle")
        runtime_dir = str(payload.get("runtime_dir") or "")
        now_iso = _utc_now_iso()
        started_at = str(payload.get("started_at") or now_iso)
        ended_at = str(payload.get("ended_at") or now_iso)
        raw_players = payload.get("players") if isinstance(payload.get("players"), list) else []

        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM match_results WHERE session_id=?",
                (session_id,),
            ).fetchone()
            if existing is not None:
                return {
                    "recorded": False,
                    "duplicate": True,
                    "match": self._hydrate_match_row_locked(existing),
                }

            with self._conn:
                cur = self._conn.execute(
                    """
                    INSERT INTO match_results(
                        session_id, room_id, map_id, mission, mode, winner_team,
                        settled_status, team1_tickets, team2_tickets, duration_sec,
                        end_reason, runtime_dir, started_at, ended_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        room_id,
                        map_id,
                        mission,
                        mode,
                        winner_team,
                        settled_status,
                        team1_tickets,
                        team2_tickets,
                        round(duration_sec, 3),
                        end_reason,
                        runtime_dir,
                        started_at,
                        ended_at,
                    ),
                )
                match_id = int(cur.lastrowid)

                seen_uids: set[int] = set()
                for p in raw_players:
                    if not isinstance(p, dict):
                        continue
                    try:
                        uid = int(p.get("uid") or p.get("user_id") or 0)
                    except (TypeError, ValueError):
                        continue
                    if uid <= 0 or uid in seen_uids:
                        continue
                    seen_uids.add(uid)

                    nick = str(p.get("nick") or "")
                    team = int(p.get("team") or p.get("army") or 0)
                    spawns = max(0, int(p.get("spawns") or 0))
                    deaths = max(0, int(p.get("deaths") or 0))
                    shots = max(0, int(p.get("shots_fired") or 0))
                    units_used = p.get("units_used") if isinstance(p.get("units_used"), list) else []
                    clean_units = [str(u).strip() for u in units_used if str(u).strip()]
                    if not clean_units and str(p.get("unit") or "").strip():
                        clean_units = [str(p.get("unit")).strip()]
                    if spawns == 0 and clean_units:
                        spawns = 1

                    if winner_team in (1, 2) and team in (1, 2):
                        if team == winner_team:
                            p_result = "victory"
                            base_sl, base_rp = 5000, 1500
                        else:
                            p_result = "defeat"
                            base_sl, base_rp = 2000, 600
                    else:
                        p_result = "draw"
                        base_sl, base_rp = 2500, 750

                    sl_earned = base_sl + spawns * 500 + shots * 100
                    rp_earned = base_rp + spawns * 150 + shots * 30

                    self._conn.execute(
                        """
                        INSERT INTO match_player_results(
                            match_id, user_id, nick, team, result, units_used_json,
                            spawns, deaths, shots_fired, sl_earned, rp_earned
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            match_id,
                            uid,
                            nick,
                            team,
                            p_result,
                            json.dumps(clean_units),
                            spawns,
                            deaths,
                            shots,
                            sl_earned,
                            rp_earned,
                        ),
                    )

                    win_inc = 1 if p_result == "victory" else 0
                    loss_inc = 1 if p_result == "defeat" else 0
                    self._conn.execute(
                        """
                        UPDATE accounts
                        SET silver_lions = silver_lions + ?,
                            research_points = research_points + ?,
                            battles_played = battles_played + 1,
                            battles_won = battles_won + ?,
                            battles_lost = battles_lost + ?,
                            total_spawns = total_spawns + ?,
                            total_deaths = total_deaths + ?,
                            total_shots = total_shots + ?,
                            profile_revision = profile_revision + 1
                        WHERE user_id = ?
                        """,
                        (
                            sl_earned,
                            rp_earned,
                            win_inc,
                            loss_inc,
                            spawns,
                            deaths,
                            shots,
                            uid,
                        ),
                    )
                    # Invalidate FatBLK caches for this account
                    for ck in [k for k in list(self._ent_cache) if k[0] == uid]:
                        self._ent_cache.pop(ck, None)
                    for ck in [k for k in list(self._userstat_cache) if k[0] == uid]:
                        self._userstat_cache.pop(ck, None)

            row = self._conn.execute(
                "SELECT * FROM match_results WHERE match_id=?", (match_id,)
            ).fetchone()
            return {
                "recorded": True,
                "duplicate": False,
                "match": self._hydrate_match_row_locked(row),
            }

    def list_match_results(self, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM match_results ORDER BY match_id DESC LIMIT ?",
                (lim,),
            ).fetchall()
            return [self._hydrate_match_row_locked(r) for r in rows]

    def get_account_matches(self, user_id: int, limit: int = 50) -> dict[str, Any]:
        uid = int(user_id)
        lim = max(1, min(200, int(limit)))
        with self._lock:
            acc = self.get_account_public(uid)
            rows = self._conn.execute(
                """
                SELECT m.match_id, m.session_id, m.room_id, m.map_id, m.mission, m.mode,
                       m.winner_team, m.settled_status, m.team1_tickets, m.team2_tickets,
                       m.duration_sec, m.end_reason, m.started_at, m.ended_at,
                       p.team, p.result, p.units_used_json, p.spawns, p.deaths,
                       p.shots_fired, p.sl_earned, p.rp_earned
                FROM match_player_results p
                JOIN match_results m ON m.match_id = p.match_id
                WHERE p.user_id = ?
                ORDER BY m.match_id DESC
                LIMIT ?
                """,
                (uid, lim),
            ).fetchall()
            items: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                try:
                    d["units_used"] = json.loads(d.pop("units_used_json") or "[]")
                except Exception:
                    d["units_used"] = []
                items.append(d)
            return {"account": acc, "matches": items}
