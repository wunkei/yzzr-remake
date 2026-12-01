"""Extract Map 7's five encounters from the original v19200 XML assets.

The source tables are separate for each GameData.gameLV. Keep them separate:
merging all Enemy XML tables by ID silently replaces ordinary HP with the
last difficulty's HP. Spawn positions are selected by GameData.Where(), not
stored in the encounter XML, so preserve that rule explicitly as metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "(SWF Data)" / "binaryData"
OUTPUT = ROOT / "python_assets" / "volcano" / "encounters.json"
MONSTER_IDS = (20, 21, 22, 23)


def source_file(folder: Path, table: str, game_lv: int) -> Path:
    matches = sorted(folder.glob(f"*_src.Data2_{table}{game_lv}.bin"))
    if len(matches) != 1:
        raise ValueError(f"Expected one {table}{game_lv} source, found {len(matches)}")
    return matches[0]


def number(text: str | None) -> int | float:
    value = float(text or "0")
    return int(value) if value.is_integer() else value


def extract_encounters(source_dir: Path = SOURCE) -> dict:
    difficulties = {}
    sources = {}
    for game_lv in (1, 2, 3, 5):
        stages_path = source_file(source_dir, "gkData", game_lv)
        monsters_path = source_file(source_dir, "gwData", game_lv)
        attacks_path = source_file(source_dir, "gwgjData", game_lv)
        for path in (stages_path, monsters_path, attacks_path):
            sources[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        stages = {}
        for row in ET.parse(stages_path).getroot():
            if row.findtext("大关") != "7":
                continue
            sub = int(row.findtext("小关"))
            stages[str(sub)] = {
                "submap": sub,
                "map_symbol": f"Map_{int(row.findtext('预留2'))}_{int(row.findtext('预留3'))}",
                "win_condition": int(row.findtext("预留1")),
                "simultaneous_limit": int(row.findtext("同屏数量")),
                "spawn_interval_seconds": int(row.findtext("刷怪频率")),
                "spawn_total": int(row.findtext("刷怪总数")),
                "boss_id": int(row.findtext("BOSSid")),
                "monster_sequence": [int(row.findtext(f"怪物id{i}", "-1"))
                                     for i in range(1, 31)
                                     if int(row.findtext(f"怪物id{i}", "-1")) >= 0],
                "random_pool": [int(row.findtext(f"随机id{i}", "-1"))
                                for i in range(1, 6)
                                if int(row.findtext(f"随机id{i}", "-1")) > 0],
            }
        if set(stages) != {"1", "2", "3", "4", "5"}:
            raise ValueError(f"gameLV {game_lv} does not contain all five volcano maps")
        monsters = {}
        for row in ET.parse(monsters_path).getroot():
            monster_id = int(row.findtext("ID", "0"))
            if monster_id not in MONSTER_IDS:
                continue
            monsters[str(monster_id)] = {
                "id": monster_id,
                "name": row.findtext("名称"),
                "hp": number(row.findtext("HP")),
                "speed_per_tick": number(row.findtext("移动速度")),
                "gravity_per_tick": number(row.findtext("重力")),
                "poise": number(row.findtext("硬直")),
                "attack_factor": number(row.findtext("攻击力")),
                "defense": number(row.findtext("防御力")),
                "magic_attack": number(row.findtext("魔攻力")),
                "knockback_resist": number(row.findtext("震退值")),
                "experience": number(row.findtext("经验")),
                "guard_x": number(row.findtext("警戒距离x")),
                "guard_y": number(row.findtext("警戒距离y")),
                "attack_ranges": [
                    {"index": i, "x": number(row.findtext(f"攻击距离{i}x")),
                     "y": number(row.findtext(f"攻击距离{i}y"))}
                    for i in range(1, 7) if number(row.findtext(f"攻击距离{i}x", "-1")) >= 0
                ],
                "source_fields": {child.tag: child.text for child in row},
            }
        if set(monsters) != {str(value) for value in MONSTER_IDS}:
            raise ValueError(f"gameLV {game_lv} is missing a volcano monster")
        attack_rows = ET.parse(attacks_path).getroot()
        for monster in monsters.values():
            monster["attacks"] = [
                {
                    "name": row.findtext("名称"),
                    "action": row.findtext("帧标签"),
                    "frame": number(row.findtext("当前帧")),
                    "hp": number(row.findtext("伤害/hp")),
                    "interval": number(row.findtext("间隔", "135")),
                    "action_poise": number(row.findtext("被攻击硬直", "100")),
                    "hit_count": number(row.findtext("特效/攻击次数", "1")),
                }
                for row in attack_rows if row.findtext("名称") == monster["name"]
            ]
        difficulties[str(game_lv)] = {
            "stage_source": stages_path.name,
            "monster_source": monsters_path.name,
            "attack_source": attacks_path.name,
            "submaps": stages,
            "monsters": monsters,
        }
    return {
        "source": "v19200.swf / src.Data2; src.GameData.GetData, Function, Where, Win",
        "stage_id": 7,
        "logic_fps": 27,
        "source_sha256": sources,
        "spawn_rule": {
            "source": "src.GameData.Where and WhoAreYou",
            "spawn_y": 380,
            "boss_x_from_world_right": 200,
            "camera_left_offset": -200,
            "camera_right_offset": 1140,
            "viewport_width": 940,
            "random_branches": 7,
            "left_branch": 0,
            "right_branch": 1,
            "in_view_branches": [2, 3, 4, 5, 6],
            "forced_in_view_game_levels": [5, 7],
        },
        "difficulties": difficulties,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = extract_encounters(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Extracted volcano encounters for {len(result['difficulties'])} source difficulties")


if __name__ == "__main__":
    main()
