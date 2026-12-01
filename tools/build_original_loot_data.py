"""Extract the running stages' original v19200 enemy drops and item pools.

Run from the repository root with ``python tools/build_original_loot_data.py``.
Only XML already checked into the repository is read; this is reproducible offline.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "(SWF Data)" / "binaryData"
OUTPUT = ROOT / "python_assets" / "original_loot.json"
MONSTER_IDS = (1, 2, 3, 4, 5, 6, 20, 21, 22, 23, 100)
MONSTER_TABLES = {
    "1": "7439_src.Data2_gwData1.bin",
    "2": "7438_src.Data2_gwData2.bin",
    "3": "7444_src.Data2_gwData3.bin",
    "5": "7442_src.Data2_gwData5.bin",
}
ITEM_TABLES = {
    "equipment": "7491_src.InData_zbData.bin",
    "gem": "7490_src.InData_baoShiData.bin",
    "other": "7488_src.InData_OtherData.bin",
    "quest": "7494_src.InData_QuestData.bin",
}
FIXED_STATS = {
    "hp": "生命", "mp": "魔法", "attack": "攻击", "defense": "防御",
    "magic_resist": "魔抗", "magic_attack": "破魔",
}
RANDOM_STATS = {
    "hp": "附加生命", "mp": "附加魔法", "attack": "附加攻击",
    "crit": "附加暴击", "dodge": "附加闪避",
}
GEM_STATS = {
    "hp": "生命", "mp": "魔法", "attack": "攻击", "defense": "防御",
    "crit": "暴击", "dodge": "闪避", "move_speed": "移动速度", "stagger": "硬直",
}


def number(element: ET.Element, name: str, default: int = 0) -> int:
    value = element.findtext(name)
    return default if value in (None, "", "null") else int(float(value))


def boolean(element: ET.Element, name: str) -> bool:
    return element.findtext(name) == "true"


def text(element: ET.Element, name: str) -> str:
    return (element.findtext(name) or "").replace("\\n", "\n")


def stats(element: ET.Element, fields: dict, *, include_null: bool = False) -> dict:
    return {
        key: number(element, field)
        for key, field in fields.items()
        if include_null or element.findtext(field) not in (None, "", "null")
    }


def drop_category(drop_id: int) -> str | None:
    """Enemy.装备掉落 routes equipment/gems by the second decimal digit."""
    digits = str(drop_id)
    if drop_id and digits.startswith("6"):
        return "other"
    if len(digits) > 1:
        return {"1": "equipment", "2": "gem", "7": "pet_equipment"}.get(digits[1])
    return None


def extract_item(element: ET.Element, category: str) -> dict:
    equipment = category == "equipment"
    gem = category == "gem"
    result = {
        "source_id": number(element, "编号"), "category": category,
        "frame": number(element, "帧数"),
        "name": text(element, "名称" if equipment or gem else "名字"),
        "description": text(element, "描述" if equipment or gem else "介绍"),
        "drop_level": number(element, "掉落等级"),
        "price": number(element, "价钱" if equipment or gem else "金币"),
        "quality": number(element, "品质" if equipment else "颜色" if gem else "数值3", 1),
        "amount": 1 if equipment else number(element, "堆叠次数", 1),
        "stackable": False if equipment else boolean(element, "是否堆叠" if gem else "叠加"),
        "stack_limit": 1 if equipment else number(element, "堆叠上限", 1),
    }
    if equipment:
        result.update({
            "source_position": number(element, "部位"),
            "required_level": number(element, "穿戴等级"),
            "class_name": text(element, "类名"),
            "secondary_class_name": text(element, "类名二"),
            "load_file": text(element, "加载文件"), "load_index": number(element, "加载序号"),
            "rebirth_required": number(element, "重生要求"),
            "strengthenable": boolean(element, "是否强化"),
            "grid": number(element, "格子数"), "set_id": number(element, "套装编号"),
            "skill_id": number(element, "装备特性"), "star": number(element, "装备星级"),
            "remaining_time": number(element, "剩余时间"),
            "default_time": number(element, "默认时间"),
            "evolution": number(element, "进化"), "strengthen_limit": number(element, "强化封顶"),
            "base_fixed_stats": stats(element.find("固定属性"), FIXED_STATS),
            "random_affix_bounds": stats(element.find("随机属性"), RANDOM_STATS, include_null=True),
        })
    elif gem:
        result.update({
            "type": number(element, "类型"), "class_name": text(element, "文件名"),
            "required_level": number(element, "使用等级"),
            "strengthen_level": number(element, "强化等级"),
            "strengthenable": boolean(element, "是否强化"),
            "composable": boolean(element, "是否合成"),
            "probability": number(element, "概率"), "skill_id": number(element, "宝石技能"),
            "attribute_candidates": stats(element.find("宝石属性"), GEM_STATS),
        })
    else:
        result["type"] = number(element, "类型")
        if category == "other":
            result.update({
                "remaining_time": number(element, "剩余时间"),
                "multiplier": number(element, "倍数"),
                "values": [number(element, f"数值{i}") for i in range(1, 5)],
            })
        else:
            result["max_drop_count"] = number(element, "最大掉落数")
    return result


def extract_loot_data() -> dict:
    source_files = list(MONSTER_TABLES.values()) + list(ITEM_TABLES.values())
    xml = {name: ET.fromstring((SOURCE / name).read_bytes()) for name in source_files}
    difficulties = {}
    drop_ids = set()
    special_ids = set()
    for difficulty, filename in MONSTER_TABLES.items():
        monsters = {}
        for element in xml[filename]:
            monster_id = number(element, "ID")
            if monster_id not in MONSTER_IDS:
                continue
            entries = [{"drop_id": number(element, f"掉落物品{i}"),
                        "weight": number(element, f"掉落概率{i}")} for i in range(1, 21)]
            special_entries = [{"drop_id": number(element, f"特殊掉落ID{i}"),
                                "weight": number(element, f"特殊概率ID{i}")} for i in range(1, 4)]
            monsters[str(monster_id)] = {
                "monster_id": monster_id, "name": text(element, "名称"),
                "money": number(element, "金钱"), "experience": number(element, "经验"),
                "drop_count": number(element, "掉落数量"),
                "entries": entries, "special_entries": special_entries,
            }
            drop_ids.update(entry["drop_id"] for entry in entries if entry["drop_id"])
            special_ids.update(entry["drop_id"] for entry in special_entries if entry["drop_id"])
        difficulties[difficulty] = {"monsters": monsters}

    items, pools, quests, missing = {}, {}, {}, []
    for drop_id in sorted(drop_ids):
        category = drop_category(drop_id)
        if category not in ITEM_TABLES:
            missing.append({"drop_id": drop_id, "category": category})
            continue
        matches = [element for element in xml[ITEM_TABLES[category]]
                   if number(element, "编号" if category == "other" else "掉落等级") == drop_id]
        if category == "other":
            matches = matches[-1:]
        if not matches:
            missing.append({"drop_id": drop_id, "category": category})
            continue
        keys = []
        for element in matches:
            item = extract_item(element, category)
            key = f"{category}:{item['source_id']}"
            items[key] = item
            keys.append(key)
        pools[str(drop_id)] = keys

    for element in xml[ITEM_TABLES["quest"]]:
        if number(element, "掉落等级") in special_ids:
            item = extract_item(element, "quest")
            quests[str(item["drop_level"])] = item
    return {
        "format_version": 1,
        "sources": [{"path": (SOURCE / name).relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256((SOURCE / name).read_bytes()).hexdigest()}
                    for name in source_files],
        "rules": {
            "roll_range": [1, 10000], "default_drop_multiplier": 1,
            "ordinary_entries_are_cumulative": True,
            "special_entries_share_one_non_cumulative_roll": True,
            "equipment_and_gem_ids_are_pool_ids": True, "other_ids_are_item_ids": True,
            "source_difficulty_by_name": {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 5},
        },
        "difficulties": difficulties, "items": items, "pools": pools,
        "quests": quests, "unresolved_drop_ids": missing,
    }


if __name__ == "__main__":
    data = extract_loot_data()
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Extracted {len(data['items'])} item bases, {len(data['pools'])} pools, "
          f"{len(data['quests'])} quest bases; unresolved={data['unresolved_drop_ids']}")
