"""Zero-AI portable .blk mission generator backed by config/maps.json and config/vehicles.json."""
from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime
from typing import Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WTX_ROOT = r"E:\WTX"
CONFIG_DIR = os.path.join(REPO_ROOT, "config")
DEFAULT_MAPS_PATH = os.path.join(CONFIG_DIR, "maps.json")
DEFAULT_VEHICLES_PATH = os.path.join(CONFIG_DIR, "vehicles.json")
DEFAULT_GENERATED_DIR = os.path.join(REPO_ROOT, "missions", "generated")

VALID_MODES = ("domination", "battle", "skirmish")
VALID_ENVIRONMENTS = ("Day", "Morning", "Evening", "Noon")
VALID_WEATHERS = ("clear", "good", "hazy", "cloudy", "overcast")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")


class MissionSpecError(ValueError):
    """Raised when a mission generation spec fails validation."""


class AssetCatalog:
    def __init__(
        self,
        *,
        maps_path: str = DEFAULT_MAPS_PATH,
        vehicles_path: str = DEFAULT_VEHICLES_PATH,
        wtx_root: str = WTX_ROOT,
    ):
        self.maps_path = maps_path
        self.vehicles_path = vehicles_path
        self.wtx_root = wtx_root
        self._maps_data: dict[str, Any] = {}
        self._maps_by_id: dict[str, dict[str, Any]] = {}
        self._vehicles_data: dict[str, Any] = {}
        self._vehicles_lower: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        if os.path.isfile(self.maps_path):
            with open(self.maps_path, "r", encoding="utf-8") as f:
                self._maps_data = json.load(f)
            self._maps_by_id = {m["id"].lower(): m for m in self._maps_data.get("maps", [])}
        else:
            self._maps_data = {"version": "", "count": 0, "maps": []}
            self._maps_by_id = {}

        if os.path.isfile(self.vehicles_path):
            with open(self.vehicles_path, "r", encoding="utf-8") as f:
                self._vehicles_data = json.load(f)
            self._vehicles_lower = {
                v["id"].lower(): v["id"] for v in self._vehicles_data.get("vehicles", [])
            }
        else:
            self._vehicles_data = {"version": "", "count": 0, "presets": {}, "vehicles": []}
            self._vehicles_lower = {}

    def list_maps(self) -> list[dict[str, Any]]:
        return list(self._maps_data.get("maps", []))

    def get_map(self, map_id: str) -> dict[str, Any]:
        key = str(map_id or "").strip().lower()
        hit = self._maps_by_id.get(key)
        if hit is None:
            raise MissionSpecError(f"unknown map_id: {map_id!r}")
        level_disk = os.path.join(self.wtx_root, hit["level"].replace("/", os.sep))
        if not os.path.isfile(level_disk):
            raise MissionSpecError(f"map level missing on disk: {level_disk}")
        return hit

    def list_presets(self) -> dict[str, dict[str, Any]]:
        return dict(self._vehicles_data.get("presets", {}))

    def list_vehicles(
        self,
        *,
        nation: str = "",
        query: str = "",
        limit: int = 100,
    ) -> dict[str, Any]:
        nat = nation.strip().lower()
        q = query.strip().lower()
        limit = max(1, min(int(limit), 2000))
        all_v = self._vehicles_data.get("vehicles", [])
        filtered = []
        for v in all_v:
            if nat and v.get("nation", "").lower() != nat:
                continue
            if q and q not in v.get("id", "").lower():
                continue
            filtered.append(v)
        return {
            "total": len(all_v),
            "matched": len(filtered),
            "count": min(len(filtered), limit),
            "presets": self.list_presets(),
            "vehicles": filtered[:limit],
        }

    def resolve_vehicle(self, unit_class: str) -> str:
        raw = str(unit_class or "").strip()
        if not raw:
            raise MissionSpecError("vehicle unit_class must not be empty")
        canon = self._vehicles_lower.get(raw.lower())
        if canon is None:
            raise MissionSpecError(f"unknown vehicle unit_class: {raw!r}")
        return canon

    def _normalize_vehicle_list(self, val: Any, fallback: str, field_name: str) -> list[str]:
        if val is None or val == "":
            return [self.resolve_vehicle(fallback)]
        if isinstance(val, str):
            return [self.resolve_vehicle(val)]
        if isinstance(val, list) and val:
            return [self.resolve_vehicle(str(item)) for item in val]
        raise MissionSpecError(f"{field_name} must be a vehicle id string or non-empty list")

    def _sanitize_filename(self, raw_name: str | None, map_id: str, tag: str, slots_per_team: int) -> str:
        if raw_name and str(raw_name).strip():
            base = str(raw_name).strip()
            if base.lower().endswith(".blk"):
                base = base[:-4]
            base = _SAFE_NAME_RE.sub("_", base).strip("_")
            if not base:
                raise MissionSpecError(f"invalid mission name: {raw_name!r}")
            return base + ".blk"
        safe_tag = _SAFE_NAME_RE.sub("_", tag).strip("_") or "custom"
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        return f"gen_{map_id}_{safe_tag}_{slots_per_team}v{slots_per_team}_{ts}.blk"

    def generate_mission_blk(
        self,
        spec: dict[str, Any],
        out_dir: str = DEFAULT_GENERATED_DIR,
    ) -> dict[str, Any]:
        if not isinstance(spec, dict):
            raise MissionSpecError("mission spec must be a JSON object")

        map_id = str(spec.get("map_id") or spec.get("map") or "").strip()
        if not map_id:
            raise MissionSpecError("map_id is required")
        map_meta = self.get_map(map_id)

        mode = str(spec.get("mode") or map_meta.get("default_mode") or "domination").strip().lower()
        if mode not in VALID_MODES:
            raise MissionSpecError(f"mode must be one of {VALID_MODES}, got {mode!r}")

        slots_per_team = int(spec.get("slots_per_team", 4))
        if not 1 <= slots_per_team <= 16:
            raise MissionSpecError("slots_per_team must be 1..16")

        preset_id = str(spec.get("preset") or "").strip()
        presets = self.list_presets()
        preset_meta: dict[str, Any] | None = None
        if preset_id:
            preset_meta = presets.get(preset_id)
            if preset_meta is None:
                raise MissionSpecError(f"unknown preset: {preset_id!r} (valid: {sorted(presets)})")
        elif spec.get("team1_vehicle") is None and spec.get("team2_vehicle") is None:
            preset_id = "poland_duel"
            preset_meta = presets.get(preset_id)

        def_t1 = preset_meta["team1_vehicle"] if preset_meta else "germ_pzkpfw_v_ausf_d_panther"
        def_t2 = preset_meta["team2_vehicle"] if preset_meta else "germ_pzkpfw_iv_ausf_h"
        t1_vehicles = self._normalize_vehicle_list(spec.get("team1_vehicle"), def_t1, "team1_vehicle")
        t2_vehicles = self._normalize_vehicle_list(spec.get("team2_vehicle"), def_t2, "team2_vehicle")

        bullets_count = int(spec.get("bullets_count", 30))
        if not 0 <= bullets_count <= 60:
            raise MissionSpecError("bullets_count must be 0..60")
        bullets0 = str(spec.get("bullets0") or "").strip()

        environment = str(spec.get("environment") or "Day").strip()
        if environment not in VALID_ENVIRONMENTS:
            raise MissionSpecError(f"environment must be one of {VALID_ENVIRONMENTS}, got {environment!r}")

        weather = str(spec.get("weather") or "clear").strip().lower()
        if weather not in VALID_WEATHERS:
            raise MissionSpecError(f"weather must be one of {VALID_WEATHERS}, got {weather!r}")

        time_limit_min = int(spec.get("time_limit_min", 15))
        if not 0 <= time_limit_min <= 180:
            raise MissionSpecError("time_limit_min must be 0..180")

        raw_texp = spec.get("time_expires_sec")
        time_expires_sec: float | None = None
        if raw_texp is not None and raw_texp != "":
            time_expires_sec = float(raw_texp)
            if not 10.0 <= time_expires_sec <= 7200.0:
                raise MissionSpecError("time_expires_sec must be 10..7200")

        t1_tickets = int(spec.get("team1_tickets", 1000))
        t2_tickets = int(spec.get("team2_tickets", 1000))
        if not 100 <= t1_tickets <= 50000 or not 100 <= t2_tickets <= 50000:
            raise MissionSpecError("team1_tickets and team2_tickets must be 100..50000")

        spacing = float(spec.get("spawn_spacing_m", 14.0))
        if not 6.0 <= spacing <= 40.0:
            raise MissionSpecError("spawn_spacing_m must be 6.0..40.0")

        t1_origin = map_meta["t1_spawn"]
        t2_origin = map_meta["t2_spawn"]
        t1_units = _build_team_units(
            prefix="t1_player",
            army=1,
            count=slots_per_team + 1,  # slot 1 = deactivated Host placeholder
            origin=t1_origin,
            look_at=t2_origin,
            vehicles=t1_vehicles,
            bullets0=bullets0,
            bullets_count=bullets_count,
            spacing=spacing,
        )
        t2_units = _build_team_units(
            prefix="t2_player",
            army=2,
            count=slots_per_team,
            origin=t2_origin,
            look_at=t1_origin,
            vehicles=t2_vehicles,
            bullets0=bullets0,
            bullets_count=bullets_count,
            spacing=spacing,
        )

        t1_wings = "\n".join(f'    wing:t="{u["name"]}"' for u in t1_units)
        t2_wings = "\n".join(f'    wing:t="{u["name"]}"' for u in t2_units)
        unit_blocks = "\n\n".join(u["blk"] for u in (t1_units + t2_units))

        triggers_blk = _build_triggers_blk(
            t1_tickets=t1_tickets,
            t2_tickets=t2_tickets,
            time_expires_sec=time_expires_sec,
        )
        time_limit_line = f"\n    timeLimit:i={time_limit_min}" if time_limit_min > 0 else ""

        blk_text = (
            'selected_tag:t=""\n'
            'bin_dump_file:t=""\n'
            "\n"
            "mission_settings{\n"
            "  player{\n"
            "    army:i=1\n"
            f"{t1_wings}\n"
            "  }\n"
            "\n"
            "  player_teamB{\n"
            "    army:i=2\n"
            f"{t2_wings}\n"
            "  }\n"
            "\n"
            "  mission{\n"
            f'    type:t="{mode}"\n'
            f'    level:t="{map_meta["level"]}"\n'
            f'    environment:t="{environment}"\n'
            f'    weather:t="{weather}"\n'
            '    restoreType:t="attempts"\n'
            "    optionalTakeOff:b=no\n"
            f"    isBotsAllowed:b=no{time_limit_line}\n"
            "  }\n"
            "\n"
            "  spectator_points{}\n"
            "}\n"
            "\n"
            "imports{}\n"
            "\n"
            f"{triggers_blk}\n"
            "\n"
            "mission_objectives{}\n"
            "\n"
            "variables{\n"
            "  mpTi0:i=0\n"
            f"  mpTi1:i={t1_tickets}\n"
            f"  mpTi2:i={t2_tickets}\n"
            "}\n"
            "\n"
            "dialogs{}\n"
            "airfields{}\n"
            "effects{}\n"
            "\n"
            "units{\n"
            f"{unit_blocks}\n"
            "}\n"
            "\n"
            "areas{}\n"
            "\n"
            "objLayers{\n"
            "  layer{\n    enabled:b=yes\n  }\n\n"
            "  layer{\n    enabled:b=yes\n  }\n\n"
            "  layer{\n    enabled:b=yes\n  }\n\n"
            "  layer{\n    enabled:b=no\n  }\n"
            "}\n"
            "\n"
            "wayPoints{}\n"
        )

        os.makedirs(out_dir, exist_ok=True)
        fname = self._sanitize_filename(spec.get("name"), map_meta["id"], preset_id or "custom", slots_per_team)
        full_path = os.path.abspath(os.path.join(out_dir, fname))
        with open(full_path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(blk_text)

        rel_ref = fname
        if os.path.normcase(os.path.abspath(out_dir)) == os.path.normcase(os.path.abspath(DEFAULT_GENERATED_DIR)):
            rel_ref = f"generated/{fname}"

        return {
            "filename": fname,
            "mission_ref": rel_ref,
            "path": full_path,
            "map_id": map_meta["id"],
            "level": map_meta["level"],
            "mode": mode,
            "preset": preset_id or None,
            "slots_per_team": slots_per_team,
            "team1_vehicles": t1_vehicles,
            "team2_vehicles": t2_vehicles,
            "bullets0": bullets0,
            "bullets_count": bullets_count,
            "environment": environment,
            "weather": weather,
            "time_limit_min": time_limit_min,
            "time_expires_sec": time_expires_sec,
            "team1_tickets": t1_tickets,
            "team2_tickets": t2_tickets,
            "is_bots_allowed": False,
        }


def _build_team_units(
    *,
    prefix: str,
    army: int,
    count: int,
    origin: list[float],
    look_at: list[float],
    vehicles: list[str],
    bullets0: str,
    bullets_count: int,
    spacing: float,
) -> list[dict[str, Any]]:
    dx = float(look_at[0]) - float(origin[0])
    dz = float(look_at[2]) - float(origin[2])
    length = math.hypot(dx, dz)
    if length < 1e-3:
        fx, fz = (1.0, 0.0) if army == 1 else (-1.0, 0.0)
    else:
        fx, fz = dx / length, dz / length
    rx, rz = -fz, fx

    per_row = 4
    ox, oy, oz = float(origin[0]), float(origin[1]) + 0.5, float(origin[2])
    out = []
    for i in range(count):
        row = i // per_row
        col = i % per_row
        row_size = min(per_row, count - row * per_row)
        lat = (col - (row_size - 1) * 0.5) * spacing
        fwd = -row * spacing
        px = ox + rx * lat + fx * fwd
        pz = oz + rz * lat + fz * fwd
        py = oy
        name = f"{prefix}{i + 1:02d}"
        unit_class = vehicles[i % len(vehicles)]
        tm = (
            f"[[{fx:.4f}, 0, {fz:.4f}] [0, 1, 0] [{rx:.4f}, 0, {rz:.4f}] "
            f"[{px:.2f}, {py:.2f}, {pz:.2f}]]"
        )
        blk = (
            "  tankModels{\n"
            f'    name:t="{name}"\n'
            f"    tm:m={tm}\n"
            f'    unit_class:t="{unit_class}"\n'
            "    objLayer:i=1\n"
            "    closed_waypoints:b=no\n"
            "    isShipSpline:b=no\n"
            "    shipTurnRadius:r=100\n"
            '    weapons:t=""\n'
            f'    bullets0:t="{bullets0}"\n'
            '    bullets1:t=""\n'
            '    bullets2:t=""\n'
            '    bullets3:t=""\n'
            f"    bulletsCount0:i={bullets_count}\n"
            "    bulletsCount1:i=0\n"
            "    bulletsCount2:i=0\n"
            "    bulletsCount3:i=0\n"
            "    crewSkillK:r=0\n"
            "    applyAllMods:b=no\n"
            "\n"
            "    props{\n"
            f"      army:i={army}\n"
            "      count:i=1\n"
            '      formation_type:t="rows"\n'
            "      formation_div:i=3\n"
            "      formation_step:p2=2.5, 2\n"
            "      formation_noise:p2=0.1, 0.1\n"
            '      uniqueName:t=""\n'
            '      attack_type:t="dont_aim"\n'
            "    }\n"
            "\n"
            "    way{}\n"
            "  }"
        )
        out.append({"name": name, "unit_class": unit_class, "pos": [px, py, pz], "blk": blk})
    return out


def _build_triggers_blk(
    *,
    t1_tickets: int,
    t2_tickets: int,
    time_expires_sec: float | None,
) -> str:
    parts = [
        "  init_tickets{\n"
        "    is_enabled:b=yes\n"
        '    comments:t=""\n\n'
        "    props{\n"
        '      actionsType:t="PERFORM_ONE_BY_ONE"\n'
        '      conditionsType:t="ALL"\n'
        "      enableAfterComplete:b=no\n"
        "    }\n\n"
        "    events{\n"
        "      initMission{}\n"
        "    }\n\n"
        "    conditions{}\n\n"
        "    actions{\n"
        "      gameMPChangeScore{\n"
        '        team:t="Both"\n'
        '        valueSystem:t="amount"\n'
        "        value:i=0\n"
        "      }\n"
        "    }\n\n"
        "    else_actions{}\n"
        "  }"
    ]
    if time_expires_sec is not None and time_expires_sec > 0:
        if t1_tickets > t2_tickets:
            drain_team = "B"
            drain_val = -t2_tickets
            end_action = "missionCompleted"
        else:
            drain_team = "A"
            drain_val = -t1_tickets
            end_action = "missionFailed"
        parts.append(
            "  settle_on_time_expires{\n"
            "    is_enabled:b=yes\n"
            '    comments:t=""\n\n'
            "    props{\n"
            '      actionsType:t="PERFORM_ONE_BY_ONE"\n'
            '      conditionsType:t="ALL"\n'
            "      enableAfterComplete:b=no\n"
            "    }\n\n"
            "    events{\n"
            "      timeExpires{\n"
            f"        time:r={time_expires_sec:.1f}\n"
            "      }\n"
            "    }\n\n"
            "    conditions{}\n\n"
            "    actions{\n"
            "      gameMPChangeScore{\n"
            f'        team:t="{drain_team}"\n'
            '        valueSystem:t="amount"\n'
            f"        value:i={drain_val}\n"
            "      }\n\n"
            f"      {end_action}{{\n"
            "        timer:b=no\n"
            "        debriefingTimer:i=8\n"
            "      }\n"
            "    }\n\n"
            "    else_actions{}\n"
            "  }"
        )
    return "triggers{\n  isCategory:b=yes\n  is_enabled:b=yes\n\n" + "\n\n".join(parts) + "\n}"
