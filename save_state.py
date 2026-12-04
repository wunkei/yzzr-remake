"""Local save slots for the file_mc menu and automatic stage-completion saves.

The Flash/4399 save files are separate formats and are never read or changed.
Loading restores possessions and progression; the caller owns scene changes.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from hud_and_bag import ITEM_CATALOG
from inventory_equipment import (
    EQUIPMENT_DEFS, EQUIPMENT_SLOT_NAMES, SOURCE_POSITION_SLOTS, STAT_NAMES,
    EquipmentDef, EquipmentInventory,
)
from stage_progression import PLAYABLE_STAGES, SOURCE_DIFFICULTIES
from system_menu import DEFAULT_KEYS, source_key_code

DEFAULT_SAVE_PATH = Path(__file__).resolve().parent / "python_save_slots.json"
SAVE_VERSION = 1
SLOT_COUNT = 8
BASE_ITEM_IDS = frozenset(ITEM_CATALOG)


class SaveStateError(ValueError):
    """A save could not be read, validated, or safely written."""


def _slot(slot):
    if type(slot) is not int or not 1 <= slot <= SLOT_COUNT:
        raise SaveStateError("存档槽位必须在 1 到 8 之间")
    return str(slot)


def _integer(value, name, minimum=0, maximum=None):
    if (type(value) is not int or value < minimum
            or (maximum is not None and value > maximum)):
        raise SaveStateError(f"存档中的 {name} 无效")
    return value


def _mapping(value, name):
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise SaveStateError(f"存档中的 {name} 无效")
    return value


def _counts(value, name):
    return {k: _integer(v, name) for k, v in _mapping(value, name).items()}


def _read(path):
    path = Path(path or DEFAULT_SAVE_PATH)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": SAVE_VERSION, "slots": {}}
    except (OSError, ValueError) as exc:
        raise SaveStateError("无法读取存档文件") from exc
    if (not isinstance(data, dict) or type(data.get("version")) is not int
            or data["version"] != SAVE_VERSION):
        raise SaveStateError("不支持的存档格式")
    slots = _mapping(data.get("slots"), "slots")
    if any(key not in {str(i) for i in range(1, SLOT_COUNT + 1)} for key in slots):
        raise SaveStateError("存档槽位无效")
    # Validate every occupied slot before a save can replace the file. A corrupt
    # unrelated slot must not be silently discarded during an explicit save.
    for value in slots.values():
        _validate(value)
    return data


def _validate(value):
    """Validate completely before changing the inventory or runtime catalog."""
    data = _mapping(value, "slot")
    if not isinstance(data.get("saved_at"), str):
        raise SaveStateError("存档时间无效")
    player = _mapping(data.get("player"), "player")
    for key in ("level", "base_max_hp", "base_max_mp"):
        _integer(player.get(key), key, minimum=1)
    for key in ("xp", "score", "hp", "mp"):
        _integer(player.get(key), key)

    inv = _mapping(data.get("inventory"), "inventory")
    for key in ("gold", "vouchers", "kill_count"):
        _integer(inv.get(key), key)
    _counts(inv.get("potions"), "potions")
    _counts(inv.get("extra_counts"), "extra_counts")
    if not isinstance(inv.get("storage_items"), list) or any(
            not isinstance(item, str) for item in inv["storage_items"]):
        raise SaveStateError("仓库内容无效")
    records = _mapping(inv.get("loot_records"), "loot_records")
    definitions = dict(EQUIPMENT_DEFS)
    # Runtime instances from a different slot must not make missing saved
    # records appear valid. Only immutable catalog entries and this slot count.
    known_items = set(BASE_ITEM_IDS)
    for item_id, record in records.items():
        _mapping(record, "loot_record")
        if (not item_id or record.get("item_id") != item_id or item_id in BASE_ITEM_IDS
                or record.get("category") not in ("equipment", "equip", "consumable", "gem", "other", "quest")
                or not isinstance(record.get("name"), str)):
            raise SaveStateError("掉落物品信息无效")
        _integer(record.get("frame"), "item.frame", minimum=1)
        _integer(record.get("quality", 1), "item.quality", minimum=1)
        _integer(record.get("source_id"), "item.source_id")
        _integer(record.get("stack_limit", 1), "item.stack_limit", minimum=1)
        for key in ("rolled_stats", "fixed_stats"):
            stats = _mapping(record.get(key, {}), key)
            for number in stats.values():
                _integer(number, key, minimum=-10**12)
        if record["category"] in ("equipment", "equip"):
            position = _integer(record.get("source_position"), "item.source_position")
            if position not in SOURCE_POSITION_SLOTS:
                raise SaveStateError("装备位置无效")
            required = _integer(record.get("required_level"), "item.required_level")
            stats = record.get("rolled_stats", record.get("fixed_stats", {}))
            definitions[item_id] = EquipmentDef(
                item_id=item_id, slot=SOURCE_POSITION_SLOTS[position],
                source_id=record["source_id"], required_level=required,
                source_position=position,
                **{key: stats.get(key, 0) for key in STAT_NAMES},
            )
        known_items.add(item_id)
    if any(item not in known_items for item in inv["extra_counts"]):
        raise SaveStateError("背包物品缺少定义")
    quick = inv.get("quick_slots")
    if (not isinstance(quick, list) or len(quick) != 3
            or any(item is not None and (not isinstance(item, str) or item not in known_items) for item in quick)):
        raise SaveStateError("快捷物品栏无效")
    eq = _mapping(inv.get("equipment"), "equipment")
    bag = eq.get("bag_slots")
    equipped = _mapping(eq.get("equipped_slots"), "equipped_slots")
    if (not isinstance(bag, list) or len(bag) != 24
            or set(equipped) != set(EQUIPMENT_SLOT_NAMES)
            or any(item is not None and not isinstance(item, str) for item in bag + list(equipped.values()))):
        raise SaveStateError("装备栏无效")
    try:
        equipment = EquipmentInventory(bag, equipped,
            active_weapon_slot=eq.get("active_weapon_slot"), definitions=definitions)
    except (TypeError, ValueError, KeyError) as exc:
        raise SaveStateError("装备栏内容无效") from exc
    for key in ("hp", "mp"):
        if player[key] > max(1, player[f"base_max_{key}"] + equipment.stat_bonuses()[key]):
            raise SaveStateError("人物生命或魔力超过上限")

    lobby = _mapping(data.get("lobby"), "lobby")
    _counts(lobby.get("skills"), "skills")
    for key in ("double_jump_unlocked", "chief_gift_claimed"):
        if type(lobby.get(key)) is not bool:
            raise SaveStateError(f"{key} 无效")
    stars = _mapping(lobby.get("stars"), "stars")
    if set(stars) != {str(stage) for stage in PLAYABLE_STAGES}:
        raise SaveStateError("关卡解锁信息无效")
    for stage in PLAYABLE_STAGES:
        _integer(stars[str(stage)], "stars", maximum=3)
    if not stars["1"] or any(stars[str(stage)] and not stars[str(previous)]
            for previous, stage in zip(PLAYABLE_STAGES, PLAYABLE_STAGES[1:])):
        raise SaveStateError("关卡解锁顺序无效")
    if (type(lobby.get("selected_stage")) is not int
            or lobby["selected_stage"] not in PLAYABLE_STAGES
            or not isinstance(lobby.get("selected_difficulty"), str)
            or lobby["selected_difficulty"] not in SOURCE_DIFFICULTIES):
        raise SaveStateError("关卡选择无效")
    menu = _mapping(data.get("system_menu"), "system_menu")
    bindings = menu.get("bindings")
    if (menu.get("quality") not in ("high", "low") or not isinstance(bindings, list)
            or len(bindings) != len(DEFAULT_KEYS)
            or any(type(key) is not int or source_key_code(key) < 0 for key in bindings)
            or len(set(bindings)) != len(bindings)):
        raise SaveStateError("系统设置无效")
    _integer(data.get("total_kills"), "total_kills")
    weapons = data.get("onboarding_weapons")
    if not isinstance(weapons, list) or len(weapons) != 2:
        raise SaveStateError("初始职业无效")
    for weapon in weapons:
        _integer(weapon, "onboarding_weapons", maximum=3)
    return data


def _snapshot(game):
    inv, player, lobby = game.inventory, game.player, game.lobby
    menu = getattr(game, "system_menu", None)
    bonuses = getattr(player, "equipment_bonuses", {})
    return {
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "player": {
            **{key: getattr(player, key) for key in ("level", "xp", "score", "hp", "mp")},
            "base_max_hp": player.max_hp - bonuses.get("hp", 0),
            "base_max_mp": player.max_mp - bonuses.get("mp", 0),
        },
        "inventory": {
            **{key: copy.deepcopy(getattr(inv, key)) for key in (
                "gold", "vouchers", "potions", "extra_counts", "quick_slots",
                "storage_items", "kill_count", "loot_records")},
            "equipment": {
                "bag_slots": list(inv.equipment.bag_slots),
                "equipped_slots": dict(inv.equipment.equipped_slots),
                "active_weapon_slot": inv.equipment.active_weapon_slot,
            },
        },
        "lobby": {
            **{key: copy.deepcopy(getattr(lobby, key)) for key in (
                "skills", "double_jump_unlocked", "chief_gift_claimed",
                "selected_stage", "selected_difficulty")},
            "stars": {str(stage): lobby.progression.max_stars(stage) for stage in PLAYABLE_STAGES},
        },
        "system_menu": {
            "quality": getattr(menu, "quality", "high"),
            "bindings": list(getattr(menu, "bindings", DEFAULT_KEYS)),
        },
        "total_kills": getattr(game, "total_kills", inv.kill_count),
        "onboarding_weapons": list(getattr(game, "onboarding_weapons", (0, 1))),
    }


def save_game(game, path=None, slot=None):
    """Save one slot atomically, retaining all other slots. This is the only writer."""
    slot_key = _slot(game.current_slot if slot is None else slot)
    path = Path(path or DEFAULT_SAVE_PATH)
    document = _read(path)
    snapshot = _snapshot(game)
    _validate(snapshot)
    document["slots"][slot_key] = snapshot
    temporary = None
    try:
        # Same-directory replacement is atomic; failed writes leave the old
        # complete file intact. Saving may create its target folder.
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(document, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except (OSError, TypeError, ValueError) as exc:
        raise SaveStateError("无法保存进度，原存档保持不变") from exc
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def load_game(game, path=None, slot=None):
    """Restore an occupied slot, returning False for an empty slot without writes.

    The caller owns scene transitions and must retain restored HP/MP if its
    transition resets them. Equipment bonuses are reconstructed exactly once;
    input, combat effects and cooldowns from the previous session are discarded.
    """
    slot_key = _slot(game.current_slot if slot is None else slot)
    data = _read(path)["slots"].get(slot_key)
    if data is None:
        return False
    inv, player, lobby = game.inventory, game.player, game.lobby
    inv.reset()
    inventory = data["inventory"]
    for record in inventory["loot_records"].values():
        inv.register_loot(record)
    for key in ("gold", "vouchers", "potions", "extra_counts", "quick_slots", "storage_items", "kill_count"):
        setattr(inv, key, copy.deepcopy(inventory[key]))
    inv.equipment = EquipmentInventory(**inventory["equipment"])
    lobby.gold, lobby.potions, lobby.storage_items = inv.gold, inv.potions, inv.storage_items
    for key in ("skills", "double_jump_unlocked", "chief_gift_claimed", "selected_stage", "selected_difficulty"):
        setattr(lobby, key, copy.deepcopy(data["lobby"][key]))
    # OriginalSelMap.stage_stars shares this dictionary. Keep its identity so
    # a load and later new-game reset cannot leave the map showing an old slot.
    lobby.progression.stars.clear()
    lobby.progression.stars.update({int(k): v for k, v in data["lobby"]["stars"].items()})
    if getattr(lobby, "sel_map", None) is not None:
        lobby.sel_map.challenge_mode = False
        lobby.sel_map.sub_panel = None
        lobby.sel_map.selected_stage = lobby.selected_stage
    # The original runtime Player creates fresh AllSkillCD and input state.
    # The port reuses its Player on load, so clear that previous session first.
    if hasattr(player, "reset_state"):
        player.reset_state(x=player.x, y=player.y)
    if hasattr(player, "skill_cooldowns"):
        player.skill_cooldowns.clear()
    for key in ("level", "xp", "score"):
        setattr(player, key, data["player"][key])
    player.max_hp, player.max_mp = data["player"]["base_max_hp"], data["player"]["base_max_mp"]
    player.hp, player.mp = player.max_hp, player.max_mp
    player.equipment_bonuses = {}
    inv.apply_equipment(player)
    player.hp, player.mp = data["player"]["hp"], data["player"]["mp"]
    lobby.apply_player_skills(player)
    menu = getattr(game, "system_menu", None)
    if menu is not None:
        menu.quality = data["system_menu"]["quality"]
        menu.bindings = list(data["system_menu"]["bindings"])
        menu.draft = list(menu.bindings)
        menu.save_cooldown = 0.0
        menu.notice = ""
        menu.notice_timer = 0.0
        menu.close()
    game._weapon_switch_cooldown = 0.0
    game._pointer_press = None
    game._town_hud_press = None
    game.total_kills = data["total_kills"]
    game.onboarding_weapons = tuple(data["onboarding_weapons"])
    game.current_weapon_hand = int(inv.equipment.active_weapon_slot == 5)
    game.current_difficulty = lobby.selected_difficulty
    game.current_slot = int(slot_key)
    return True


def slot_labels(path=None):
    """Return the original start screen's eight labels without creating a file."""
    slots = _read(path)["slots"]
    labels = []
    for index in range(1, SLOT_COUNT + 1):
        data = slots.get(str(index))
        if data is None:
            labels.append("空存档")
            continue
        player = data["player"]
        unlocked = sum(value > 0 for value in data["lobby"]["stars"].values())
        labels.append(f"槽位 {index}: Lv.{player['level']} 剑士\n已解锁 {unlocked}/3 关 · 得分 {player['score']}")
    return labels
