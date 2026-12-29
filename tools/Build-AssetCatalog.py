"""Standalone read-only extractor for WTX ground maps and tankmodels catalogs.

Must be run with WTX's bundled Python 3.12 (read-only access to E:\\WTX):
    E:\\WTX\\.wtx\\python\\python.exe tools\\Build-AssetCatalog.py
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WTX_ROOT = Path(r"D:\Program Files (x86)\WarThunder")
WTX_APP_DIR = Path(r"E:\WTX\.wtx\app")
DEFAULT_OUT_DIR = Path(r"E:\GPT Work\wt-aces-server\config")

_MODE_RE = re.compile(r"(?:^|_)(conq|dom|bttl|dbttl|bfd|break|ctf)(\d*)(?:$|_)", re.IGNORECASE)
_INDEX_RE = re.compile(r"_0*(\d+)(?:_|$)")
_NATION_PREFIXES = ("germ", "ussr", "us", "uk", "jp", "cn", "fr", "it", "sw", "il")
_SKIP_VEHICLE_SUFFIXES = ("_default", "_tutorial", "_race", "_event", "_zombie", "_football", "_killstreak", "_arena")

_ENVIRONMENTS = ["Day", "Morning", "Evening", "Noon"]
_WEATHERS = ["clear", "good", "hazy", "cloudy", "overcast"]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _import_wtx_tools() -> tuple[Any, Any]:
    app_str = str(WTX_APP_DIR)
    if app_str not in sys.path:
        sys.path.insert(0, app_str)
    import extract_mission as em  # type: ignore

    return em.VromfsArchive, em.decode


def _str_field(section: Any, key: str) -> str:
    if section is None:
        return ""
    val = section.get_first(key)
    return str(val).strip() if val is not None else ""


def _entry_name(entry: Any) -> str:
    return str(getattr(entry, "path", None) or getattr(entry, "name", ""))


def _collect_areas_recursive(
    decode_fn: Any,
    arc: Any,
    entry_map: dict[str, Any],
    entry_name: str,
    visited: set[str],
    out_areas: list[tuple[str, tuple[float, float, float]]],
) -> None:
    key = entry_name.replace("\\", "/").lower()
    if key in visited or key not in entry_map:
        return
    visited.add(key)
    try:
        doc = decode_fn(arc, entry_map[key])
    except Exception:
        return

    areas = doc.get_first("areas")
    if areas is not None:
        for area_name, area_sec in areas.pairs():
            tm = area_sec.get_first("tm") if hasattr(area_sec, "get_first") else None
            if tm is not None and len(tm) >= 12:
                pos = (
                    round(float(tm[9]), 2),
                    round(float(tm[10]), 2),
                    round(float(tm[11]), 2),
                )
                out_areas.append((str(area_name), pos))

    imports = doc.get_first("imports")
    if imports is not None:
        for _, imp_sec in imports.pairs():
            imp_file = _str_field(imp_sec, "file")
            if not imp_file or "air_spawns" in imp_file.lower():
                continue
            _collect_areas_recursive(decode_fn, arc, entry_map, imp_file, visited, out_areas)


def _score_spawn_area(
    area_name: str,
    pos: tuple[float, float, float],
    team_tag: str,
    mode_tag: str,
    mode_num: str,
) -> tuple[int, str] | None:
    lower = area_name.lower()
    if team_tag not in lower or "spawn" not in lower:
        return None
    if any(bad in lower for bad in ("air_spawn", "heli", "bomber", "fighter", "assault", "ship", "boat")):
        return None

    score = 0
    if "tank_spawn" in lower:
        score += 100
    elif "ground" in lower:
        score += 40
    if "briefing_" in lower:
        score -= 200
    if "arcade" in lower:
        score += 5
    if mode_tag and mode_tag in lower:
        score += 60
        if mode_num:
            zone_pad = f"_{int(mode_num):02d}_"
            zone_raw = f"_{int(mode_num)}_"
            if zone_pad in lower or f"{mode_tag}{zone_raw}" in lower or f"{mode_tag}_{int(mode_num):02d}" in lower:
                score += 50
            elif re.search(rf"{re.escape(mode_tag)}.*_0\d+_\d+$", lower):
                score -= 30
    if abs(pos[1]) > 0.01:
        score += 20
    idx_m = _INDEX_RE.search(lower)
    idx_val = int(idx_m.group(1)) if idx_m else 999
    if idx_val == 1:
        score += 3
    return score, f"{area_name}"


def _pick_spawn(
    areas: list[tuple[str, tuple[float, float, float]]],
    team_tag: str,
    mode_tag: str,
    mode_num: str,
) -> tuple[float, float, float] | None:
    best: tuple[int, str, tuple[float, float, float]] | None = None
    for area_name, pos in areas:
        scored = _score_spawn_area(area_name, pos, team_tag, mode_tag, mode_num)
        if scored is None:
            continue
        score, label = scored
        cand = (score, label, pos)
        if best is None or cand[0] > best[0] or (cand[0] == best[0] and cand[1] < best[1]):
            best = cand
    return best[2] if best is not None else None


def _dist_xz(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return round(math.hypot(a[0] - b[0], a[2] - b[2]), 2)


def _derive_map_id(folder_name: str, level_stem: str) -> str:
    clean = folder_name.strip().lower()
    if clean:
        return clean
    if level_stem.startswith("avg_"):
        return level_stem[4:]
    return level_stem


def _infer_nation(unit_id: str) -> str:
    low = unit_id.lower()
    for pfx in _NATION_PREFIXES:
        if low.startswith(pfx + "_"):
            return pfx
    return "other"


def _mission_pref_rank(stem: str) -> tuple[int, int, str]:
    low = stem.lower()
    if low.endswith("_dom") and not low.startswith("aaa_") and "_02_" not in low:
        return (0, len(low), low)
    if "_dom" in low and not low.startswith("aaa_"):
        return (1, len(low), low)
    if low.endswith("_bttl"):
        return (2, len(low), low)
    if low.endswith("_conq1"):
        return (3, len(low), low)
    return (9, len(low), low)


def build_maps_catalog(VromfsArchive: Any, decode: Any) -> dict[str, Any]:
    levels_dir = WTX_ROOT / "levels"
    existing_levels = {p.name.lower() for p in levels_dir.glob("avg_*.bin")}
    print(f"Found {len(existing_levels)} avg_*.bin levels in {levels_dir}", flush=True)

    arc = VromfsArchive(WTX_ROOT / "mis.vromfs.bin")
    entry_map: dict[str, str] = {}
    tank_missions: list[str] = []
    for entry in arc.entries:
        name = _entry_name(entry).replace("\\", "/")
        low = name.lower()
        entry_map[low] = name
        if not low.startswith("gamedata/missions/cta/tanks/") or not low.endswith(".blk"):
            continue
        if any(bad in low for bad in ("_template", "night_", "/night", "tutorial", "test_")):
            continue
        tank_missions.append(name)

    print(f"Scanning {len(tank_missions)} ground mission entries in mis.vromfs.bin...", flush=True)
    # Group candidate missions by map folder so we decode the highest-priority mission per map first.
    by_folder: dict[str, list[tuple[tuple[int, int, str], str]]] = {}
    for name in tank_missions:
        parts = name.split("/")
        if len(parts) < 6:
            continue
        folder = parts[4]
        stem = Path(name).stem
        by_folder.setdefault(folder, []).append((_mission_pref_rank(stem), name))

    maps_by_id: dict[str, dict[str, Any]] = {}
    for folder in sorted(by_folder):
        candidates = sorted(by_folder[folder], key=lambda x: x[0])
        for _, mname in candidates[:8]:
            try:
                doc = decode(arc, mname)
            except Exception:
                continue
            ms = doc.get_first("mission_settings")
            m_sec = ms.get_first("mission") if ms is not None else None
            level = _str_field(m_sec, "level").replace("\\", "/")
            if not level:
                continue
            level_fname = Path(level).name.lower()
            if level_fname not in existing_levels:
                continue
            mtype = _str_field(m_sec, "type") or "domination"
            stem = Path(mname).stem
            mode_m = _MODE_RE.search(stem)
            mode_tag = mode_m.group(1).lower() if mode_m else ""
            mode_num = mode_m.group(2) if mode_m else ""

            areas: list[tuple[str, tuple[float, float, float]]] = []
            _collect_areas_recursive(decode, arc, entry_map, mname, set(), areas)
            t1 = _pick_spawn(areas, "t1", mode_tag, mode_num)
            t2 = _pick_spawn(areas, "t2", mode_tag, mode_num)
            if t1 is None or t2 is None:
                continue
            dist = _dist_xz(t1, t2)
            if dist < 100.0:
                continue

            map_id = _derive_map_id(folder, Path(level).stem.lower())
            if map_id in maps_by_id:
                continue
            maps_by_id[map_id] = {
                "id": map_id,
                "name": map_id.replace("_", " ").title(),
                "level": level,
                "source_mission": mname,
                "default_mode": mtype,
                "t1_spawn": list(t1),
                "t2_spawn": list(t2),
                "distance_m": dist,
                "environments": list(_ENVIRONMENTS),
                "weathers": list(_WEATHERS),
            }
            break

    maps_list = [maps_by_id[k] for k in sorted(maps_by_id)]
    return {
        "version": "2.63.0.47",
        "generated_utc": _utc_now(),
        "count": len(maps_list),
        "maps": maps_list,
    }


def _resolve_vehicle(lower_map: dict[str, str], candidates: list[str], label: str) -> str:
    for cand in candidates:
        hit = lower_map.get(cand.lower())
        if hit:
            return hit
    raise RuntimeError(f"Could not resolve preset vehicle {label} from candidates: {candidates}")


def build_vehicles_catalog(VromfsArchive: Any) -> dict[str, Any]:
    arc = VromfsArchive(WTX_ROOT / "aces.vromfs.bin")
    seen_lower: dict[str, str] = {}
    vehicles: list[dict[str, str]] = []
    for entry in arc.entries:
        name = _entry_name(entry).replace("\\", "/")
        low = name.lower()
        if not low.startswith("gamedata/units/tankmodels/") or not low.endswith(".blk"):
            continue
        stem = Path(name).stem
        stem_low = stem.lower()
        if any(stem_low.endswith(sfx) for sfx in _SKIP_VEHICLE_SUFFIXES):
            continue
        if stem_low in seen_lower:
            continue
        seen_lower[stem_low] = stem
        vehicles.append({"id": stem, "nation": _infer_nation(stem)})

    vehicles.sort(key=lambda v: v["id"].lower())

    preset_defs = {
        "poland_duel": {
            "label": "Poland Duel (Panther D vs Pz.IV H)",
            "team1": ["germ_pzkpfw_V_ausf_d_panther", "germ_pzkpfw_v_ausf_d_panther"],
            "team2": ["germ_pzkpfw_IV_ausf_H", "germ_pzkpfw_iv_ausf_h"],
        },
        "ww2_mid": {
            "label": "WW2 Mid (Panther D vs T-34-85)",
            "team1": ["germ_pzkpfw_V_ausf_d_panther", "germ_pzkpfw_v_ausf_d_panther"],
            "team2": ["ussr_t_34_85_zis_53", "ussr_t_34_85_d_5t"],
        },
        "ww2_heavy": {
            "label": "WW2 Heavy (Tiger H1 vs IS-2)",
            "team1": ["germ_pzkpfw_VI_ausf_h1_tiger", "germ_pzkpfw_vi_ausf_h1_tiger", "germ_pzkpfw_vi_ausf_e_tiger"],
            "team2": ["ussr_is_2_1943", "ussr_is_2_1944"],
        },
        "ww2_west": {
            "label": "WW2 West (Pz.IV H vs M4A3E8 Sherman)",
            "team1": ["germ_pzkpfw_IV_ausf_H", "germ_pzkpfw_iv_ausf_h"],
            "team2": ["us_m4a3e8_76w_sherman"],
        },
        "coldwar": {
            "label": "Cold War (Leopard 1 vs T-54 1947)",
            "team1": ["germ_leopard_I", "germ_leopard_1a5", "germ_leopard_i"],
            "team2": ["ussr_t_54_1947", "ussr_t_54_1949"],
        },
        "modern": {
            "label": "Modern (M1 Abrams vs T-72A)",
            "team1": ["us_m1_abrams"],
            "team2": ["ussr_t_72a"],
        },
    }

    presets: dict[str, dict[str, Any]] = {}
    for pid, pdef in preset_defs.items():
        t1 = _resolve_vehicle(seen_lower, pdef["team1"], f"{pid}.team1")
        t2 = _resolve_vehicle(seen_lower, pdef["team2"], f"{pid}.team2")
        presets[pid] = {
            "id": pid,
            "label": pdef["label"],
            "team1_vehicle": t1,
            "team2_vehicle": t2,
        }

    return {
        "version": "2.63.0.47",
        "generated_utc": _utc_now(),
        "count": len(vehicles),
        "presets": presets,
        "vehicles": vehicles,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    VromfsArchive, decode = _import_wtx_tools()
    maps_cat = build_maps_catalog(VromfsArchive, decode)
    vehicles_cat = build_vehicles_catalog(VromfsArchive)

    maps_path = out_dir / "maps.json"
    veh_path = out_dir / "vehicles.json"
    maps_path.write_text(json.dumps(maps_cat, indent=2, ensure_ascii=False), encoding="utf-8")
    veh_path.write_text(json.dumps(vehicles_cat, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Wrote {maps_path} ({maps_cat['count']} maps)", flush=True)
    print(f"Wrote {veh_path} ({vehicles_cat['count']} vehicles, {len(vehicles_cat['presets'])} presets)", flush=True)
    for pid, p in vehicles_cat["presets"].items():
        print(f"  preset {pid}: {p['team1_vehicle']} vs {p['team2_vehicle']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
