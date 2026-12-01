"""Extract supported equipment definitions and appearance icons from original assets.

Run from the repository root: python tools/build_bag_equipment_data.py
Gold9 and rose are HuanHuaPanel appearances, not separate equipment records.
The prototype's existing instances are explicitly assigned the original starter
sword as their base; this migration decision is recorded in the generated data.
"""

from __future__ import annotations

import json
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "(SWF Data)" / "scripts" / "_assets" / "7491_src.InData_zbData.bin"
OUTPUT = ROOT / "python_assets" / "bag"
SOURCE_IDS = {
    "starter_weapon": 11110,
    "weapon_gold11": 100900,
    "weapon_blue1": 12110,
    "weapon_blue4": 12113,
    "armor_default": 11410,
    "armor_s4": 14455,
    "helm_starter": 11510,
    "wing_s5": 14604,
}
STAT_FIELDS = {
    "hp": "生命", "mp": "魔法", "attack": "攻击", "defense": "防御",
    "magic_resist": "魔抗", "magic_attack": "破魔",
}
SLOT_BY_POSITION = {1: "helm", 2: "armor", 3: "amulet", 4: "ring", 5: "weapon", 8: "fashion", 9: "wing"}
APPEARANCES = {
    "weapon_gold9": {
        "label": "镭射幻化", "class_name": "剑金9", "type": 4,
        "voucher_ids": [63376], "sprite": "DefineSprite_1681_剑金9",
    },
    "weapon_rose": {
        "label": "情人节幻化", "class_name": "剑金10", "type": 5,
        "voucher_ids": [63453, 63455], "sprite": "DefineSprite_492_剑金10",
    },
}


def _number(element: ET.Element, key: str) -> int:
    value = element.findtext(key)
    return 0 if value in (None, "", "null") else int(value)


def extract_equipment() -> dict:
    records = {int(element.findtext("编号")): element for element in ET.fromstring(SOURCE.read_bytes())}
    items = {}
    for item_id, source_id in SOURCE_IDS.items():
        element = records[source_id]
        position = _number(element, "部位")
        fixed = element.find("固定属性")
        random = element.find("随机属性")
        items[item_id] = {
            "source_id": source_id,
            "source_frame": _number(element, "帧数"),
            "source_position": position,
            "slot": SLOT_BY_POSITION[position],
            "name": element.findtext("名称"),
            "class_name": element.findtext("类名"),
            "description": element.findtext("描述"),
            "required_level": _number(element, "穿戴等级"),
            "quality": _number(element, "品质"),
            "fixed_stats": {name: _number(fixed, field) for name, field in STAT_FIELDS.items()},
            # These are original roll bounds, not guaranteed item bonuses.
            "random_affix_bounds": {child.tag: 0 if child.text == "null" else int(child.text) for child in random},
            "cosmetic": False,
            "reference_only": item_id == "starter_weapon",
        }
    for item_id, appearance in APPEARANCES.items():
        items[item_id] = {
            **items["starter_weapon"],
            "class_name": appearance["class_name"],
            "base_class_name": items["starter_weapon"]["class_name"],
            "cosmetic": True,
            "reference_only": False,
            "cosmetic_label": appearance["label"],
            "cosmetic_type": appearance["type"],
            "cosmetic_voucher_ids": appearance["voucher_ids"],
            "migration_note": "The existing prototype appearance is assigned starter sword 11110 as its base; this is a migration choice, not a standalone source equipment record.",
            "icon_source": f"WuQi_X0_v1905/sprites/{appearance['sprite']}/25.png",
        }
    return {
        "source": SOURCE.relative_to(ROOT).as_posix(),
        "references": {
            "starter_equipment": "(SWF Data)/scripts/com/hotpoint/braveManIII/models/player/PlayerData.as:100",
            "level_rules": "(SWF Data)/scripts/com/hotpoint/braveManIII/views/itemsPanel/MenuTooltip.as:1104",
            "appearances": "(SWF Data)/scripts/com/hotpoint/braveManIII/views/itemsPanel/HuanHuaPanel.as:439",
            "base_attributes": "(SWF Data)/scripts/src/Player.as:949",
        },
        "rules": {
            "unrestricted_level_value": 100,
            "inactive_weapon_excluded_from_stats": True,
            "fixed_stats_only": True,
            "random_affixes_set_bonuses_and_appearance_effects_not_applied": True,
        },
        "items": items,
    }


def build_appearance_icons() -> None:
    destination = OUTPUT / "items"
    destination.mkdir(parents=True, exist_ok=True)
    for item_id, appearance in APPEARANCES.items():
        source = ROOT / "WuQi_X0_v1905" / "sprites" / appearance["sprite"] / "25.png"
        with Image.open(source) as image:
            icon = image.convert("RGBA")
        bounds = icon.getchannel("A").getbbox()
        if bounds is None:
            raise ValueError(f"Weapon appearance is fully transparent: {source}")
        icon = icon.crop(bounds)
        # Keep the complete source blade and its aspect ratio inside a bag cell.
        # Shop_picNEW frame448 is a quest rose flower, not the rose sword.
        scale = min(56 / icon.width, 56 / icon.height, 1.0)
        size = (max(1, round(icon.width * scale)), max(1, round(icon.height * scale)))
        icon = icon.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")
        # These appearances have no Shop_picNEW frame. Give them the same
        # 60px cell footprint so the renderer's native top-left anchor leaves
        # the blade centered instead of aligning it to the top of the slot.
        canvas = Image.new("RGBA", (60, 60))
        canvas.paste(icon, ((60 - size[0]) // 2, (60 - size[1]) // 2))
        canvas.save(destination / f"{item_id}.png")


def build_equipment_data() -> dict:
    data = extract_equipment()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "equipment.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    build_appearance_icons()
    return data


if __name__ == "__main__":
    result = build_equipment_data()
    print(f"Extracted {len(result['items'])} equipment definitions and two appearance icons.")
