"""Read-only builder for 2.63.0.47 cln_get_price_ex.bin and mod_children.json.

Must be run with WTX's bundled Python 3.12 (read-only access to War Thunder & E:\\WTX):
    E:\\WTX\\.wtx\\python\\python.exe tools\\Build-PriceCatalog.py
"""
from __future__ import annotations

import argparse
import bz2
import importlib.util
import json
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
WT_ROOT = Path(r"D:\Program Files (x86)\WarThunder")
WTX_APP_DIR = Path(r"E:\WTX\.wtx\app")
DEFAULT_CHAR_VROM = WT_ROOT / "char.vromfs.bin"
DEFAULT_PRICE_BIN = REPO_ROOT / "lobby" / "data" / "char-261" / "cln_get_price_ex.bin"
DEFAULT_MOD_CHILDREN = REPO_ROOT / "lobby" / "data" / "mod_children.json"
DEFAULT_CREW_SKILLS = REPO_ROOT / "lobby" / "data" / "crew_skills.json"

# Ensure repo root takes priority before appending WTX app dir (avoids shadowing `lobby`).
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(WTX_APP_DIR) not in sys.path:
    sys.path.append(str(WTX_APP_DIR))

from lobby.fatblk import TYPE_INT, BlkNode, BlkParam, parse_fatblk, serialize_fatblk


def _load_extract_mission() -> Any:
    script_path = WTX_APP_DIR / "extract_mission.py"
    spec = importlib.util.spec_from_file_location("extract_mission", str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to load {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _as_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        try:
            return int(float(val))
        except (TypeError, ValueError):
            return default


def _as_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _is_section(val: Any) -> bool:
    return val is not None and hasattr(val, "pairs")


def _build_unit_price_node(unit_id: str, wnode: Any) -> BlkNode:
    params: list[BlkParam] = []
    cost = _as_int(wnode.get_first("value"), 0)
    cost_gold = _as_int(wnode.get_first("costGold"), 0)
    if cost > 0:
        params.append(BlkParam("cost", TYPE_INT, cost))
    if cost_gold > 0:
        params.append(BlkParam("costGold", TYPE_INT, cost_gold))

    # Required subblock 1: repair
    repair_blocks: list[BlkNode] = []
    for sub_name, field_name in (
        ("arcade", "repairCostArcade"),
        ("historical", "repairCostHistorical"),
        ("simulation", "repairCostSimulation"),
    ):
        rcost = _as_int(wnode.get_first(field_name), 0)
        rparams = [BlkParam("cost", TYPE_INT, rcost)] if rcost > 0 else []
        repair_blocks.append(BlkNode(name=sub_name, params=rparams))
    repair_node = BlkNode(name="repair", blocks=repair_blocks)

    # Required subblock 2: weapons
    wpn_children: list[BlkNode] = []
    ww = wnode.get_first("weapons")
    if _is_section(ww):
        for k, v in ww.pairs():
            if not _is_section(v):
                continue
            wname = _as_str(k)
            wcost = _as_int(v.get_first("value"), 0)
            wparams = [BlkParam("cost", TYPE_INT, wcost)] if wcost > 0 else []
            wpn_children.append(BlkNode(name=wname, params=wparams))
    weapons_node = BlkNode(name="weapons", blocks=wpn_children)

    # Required subblock 3: mods
    mod_children: list[BlkNode] = []
    wm = wnode.get_first("modifications")
    if _is_section(wm):
        for k, v in wm.pairs():
            if not _is_section(v):
                continue
            mname = _as_str(k)
            mparams: list[BlkParam] = []
            m_cost = _as_int(v.get_first("value"), 0)
            m_cost_gold = _as_int(v.get_first("costGold"), 0)
            m_open_gold = _as_int(v.get_first("openCostGold"), 0)
            if m_cost > 0:
                mparams.append(BlkParam("cost", TYPE_INT, m_cost))
            if m_cost_gold > 0:
                mparams.append(BlkParam("costGold", TYPE_INT, m_cost_gold))
            if m_open_gold > 0:
                mparams.append(BlkParam("openCostGold", TYPE_INT, m_open_gold))
            mod_children.append(BlkNode(name=mname, params=mparams))
    mods_node = BlkNode(name="mods", blocks=mod_children)

    # Required subblock 4: spare
    spare_params: list[BlkParam] = []
    ws = wnode.get_first("spare")
    if _is_section(ws):
        sp_gold = _as_int(ws.get_first("costGold"), 0)
        if sp_gold > 0:
            spare_params.append(BlkParam("costGold", TYPE_INT, sp_gold))
    spare_node = BlkNode(name="spare", params=spare_params)

    # Required subblock 5: specialization
    exp_cost = _as_int(wnode.get_first("train2Cost"), 0)
    ace_gold = _as_int(wnode.get_first("train3Cost_gold"), 0)
    spec_node = BlkNode(
        name="specialization",
        blocks=[
            BlkNode(
                name="spec_expert",
                params=[BlkParam("cost", TYPE_INT, exp_cost)] if exp_cost > 0 else [],
            ),
            BlkNode(
                name="spec_ace",
                params=[BlkParam("costGold", TYPE_INT, ace_gold)] if ace_gold > 0 else [],
            ),
        ],
    )

    return BlkNode(
        name=unit_id,
        params=params,
        blocks=[repair_node, weapons_node, mods_node, spare_node, spec_node],
    )


def rebuild_price_bin(wp_doc: Any, price_path: Path) -> dict[str, Any]:
    raw = price_path.read_bytes()
    if len(raw) <= 5 or raw[0:1] != b"b":
        raise ValueError(f"Unexpected cln_get_price_ex.bin framing in {price_path}")
    tree = parse_fatblk(bz2.decompress(raw[5:]))

    unit_nodes: list[BlkNode] = []
    for k, v in wp_doc.pairs():
        if not _is_section(v):
            continue
        unit_id = _as_str(k)
        if not unit_id:
            continue
        unit_nodes.append(_build_unit_price_node(unit_id, v))

    if not unit_nodes:
        raise RuntimeError("No unit blocks found in config/wpcost.blk")

    for root_name in ("Common", "Chinese"):
        root_blk = tree.get_block(root_name)
        if root_blk is None:
            raise ValueError(f"Missing root block {root_name!r} in {price_path}")
        ac_blk = root_blk.ensure_block("aircrafts")
        ac_blk.blocks = [n if root_name == "Common" else n.clone() for n in unit_nodes]

    fat = serialize_fatblk(tree)

    # In-memory round-trip self-check before writing
    check_tree = parse_fatblk(fat)
    for root_name in ("Common", "Chinese"):
        c_ac = check_tree.get_block(root_name).get_block("aircrafts")
        if c_ac is None or len(c_ac.blocks) != len(unit_nodes):
            raise RuntimeError(f"Round-trip unit count mismatch in {root_name}")
    common_map = {b.name: b for b in check_tree.get_block("Common").get_block("aircrafts").blocks}
    for req_unit in ("f_35a_germany", "cn_vn_20"):
        if req_unit not in common_map:
            raise RuntimeError(f"Self-check failed: missing {req_unit!r}")
    ef_mods = {b.name for b in common_map["ef_2000a_aesa"].get_block("mods").blocks}
    if "de_aim2000" not in ef_mods:
        raise RuntimeError("Self-check failed: missing ef_2000a_aesa.de_aim2000")

    compressed = bz2.compress(fat)
    packed = b"b" + struct.pack(">I", len(fat)) + compressed
    price_path.write_bytes(packed)
    return {
        "units": len(unit_nodes),
        "raw_fat_bytes": len(fat),
        "packed_bytes": len(packed),
        "path": str(price_path),
    }


def refresh_mod_children(wp_doc: Any, mods_doc: Any, mod_children_path: Path) -> dict[str, Any]:
    existing_raw = json.loads(mod_children_path.read_text(encoding="utf-8")) if mod_children_path.exists() else {}
    merged: dict[str, dict[str, dict[str, Any]]] = {}
    if isinstance(existing_raw, dict):
        for parent, entries in existing_raw.items():
            if not isinstance(entries, list):
                continue
            pmap = merged.setdefault(str(parent), {})
            for item in entries:
                if not isinstance(item, dict):
                    continue
                mod_name = _as_str(item.get("mod"))
                if not mod_name:
                    continue
                pmap[mod_name] = {
                    "mod": mod_name,
                    "max_count": max(1, _as_int(item.get("max_count"), 30)),
                    "is_bullet": bool(item.get("is_bullet", False)),
                }

    mods_root = mods_doc.get_first("modifications") if _is_section(mods_doc.get_first("modifications")) else mods_doc
    global_req: dict[str, str] = {}
    if _is_section(mods_root):
        for k, v in mods_root.pairs():
            if not _is_section(v):
                continue
            req = _as_str(v.get_first("reqModification"))
            if req:
                global_req[_as_str(k)] = req

    added_pairs = 0
    for uk, uv in wp_doc.pairs():
        if not _is_section(uv):
            continue
        wm = uv.get_first("modifications")
        if not _is_section(wm):
            continue
        unit_mods: dict[str, Any] = {}
        for mk, mv in wm.pairs():
            if _is_section(mv):
                unit_mods[_as_str(mk)] = mv
        for mname, mnode in unit_mods.items():
            parent = _as_str(mnode.get_first("reqModification")) or global_req.get(mname, "")
            if not parent or parent not in unit_mods:
                continue
            ocg = mnode.get_first("openCostGold")
            tier_val = mnode.get_first("tier")
            tier_is_zero_or_absent = tier_val is None or _as_int(tier_val, 0) == 0
            if ocg is not None or not tier_is_zero_or_absent:
                continue
            pmap = merged.setdefault(parent, {})
            if mname not in pmap:
                is_bullet = ("ammo" in parent.lower()) or ("mm" in mname.lower())
                pmap[mname] = {
                    "mod": mname,
                    "max_count": 30,
                    "is_bullet": is_bullet,
                }
                added_pairs += 1

    out_obj: dict[str, list[dict[str, Any]]] = {}
    for parent in sorted(merged):
        entries = [merged[parent][m] for m in sorted(merged[parent])]
        if entries:
            out_obj[parent] = entries

    mod_children_path.write_text(json.dumps(out_obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "parents": len(out_obj),
        "added_pairs": added_pairs,
        "path": str(mod_children_path),
    }


def build_crew_skills_catalog(warpoints_doc: Any, skills_doc: Any, out_path: Path) -> dict[str, Any]:
    packs: dict[str, dict[str, int]] = {}
    csp = warpoints_doc.get_first("crewSkillPointsCost")
    if _is_section(csp):
        for k, v in csp.pairs():
            if not _is_section(v):
                continue
            pname = _as_str(k)
            if not pname:
                continue
            packs[pname] = {
                "cost_gold": _as_int(v.get_first("costGold"), 0),
                "crew_exp": _as_int(v.get_first("crewExp"), 0),
            }

    skills: dict[str, dict[str, dict[str, Any]]] = {}
    csk = skills_doc.get_first("crew_skills")
    total_skills = 0
    if _is_section(csk):
        for cat_k, cat_v in csk.pairs():
            if not _is_section(cat_v):
                continue
            cat_name = _as_str(cat_k)
            cat_out: dict[str, dict[str, Any]] = {}
            for sk_k, sk_v in cat_v.pairs():
                if not _is_section(sk_v):
                    continue
                sk_name = _as_str(sk_k)
                min_lvl = _as_int(sk_v.get_first("min_skill_level"), 0)
                exp_blk = sk_v.get_first("skill_level_exp")
                level_exp: list[int] = []
                if _is_section(exp_blk):
                    idx = 1
                    while True:
                        ev = exp_blk.get_first(f"level{idx}")
                        if ev is None:
                            break
                        level_exp.append(_as_int(ev, 0))
                        idx += 1
                max_lvl = len(level_exp) if level_exp else _as_int(sk_v.get_first("max_skill_level"), 50)
                cat_out[sk_name] = {
                    "min": min_lvl,
                    "max": max_lvl,
                    "level_exp": level_exp,
                }
                total_skills += 1
            if cat_out:
                skills[cat_name] = cat_out

    payload = {
        "packs": packs,
        "skills": skills,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "packs": len(packs),
        "categories": len(skills),
        "skills": total_skills,
        "path": str(out_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 2.63.0.47 cln_get_price_ex.bin, mod_children.json, and crew_skills.json")
    parser.add_argument("--char-vrom", type=Path, default=DEFAULT_CHAR_VROM)
    parser.add_argument("--price-bin", type=Path, default=DEFAULT_PRICE_BIN)
    parser.add_argument("--mod-children", type=Path, default=DEFAULT_MOD_CHILDREN)
    parser.add_argument("--crew-skills", type=Path, default=DEFAULT_CREW_SKILLS)
    args = parser.parse_args()

    em = _load_extract_mission()
    vrom = em.VromfsArchive(args.char_vrom)
    wp_doc = em.decode(vrom, "config/wpcost.blk")
    mods_doc = em.decode(vrom, "config/modifications.blk")
    warpoints_doc = em.decode(vrom, "config/warpoints.blk")
    skills_doc = em.decode(vrom, "config/crew_skills.blk")

    price_res = rebuild_price_bin(wp_doc, args.price_bin)
    print(f"Rebuilt price bin: {json.dumps(price_res, ensure_ascii=False)}", flush=True)

    mc_res = refresh_mod_children(wp_doc, mods_doc, args.mod_children)
    print(f"Refreshed mod_children: {json.dumps(mc_res, ensure_ascii=False)}", flush=True)

    cs_res = build_crew_skills_catalog(warpoints_doc, skills_doc, args.crew_skills)
    print(f"Built crew_skills: {json.dumps(cs_res, ensure_ascii=False)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
