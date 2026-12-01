"""Original enemy drop tables and item factory rolls, independent of rendering.

Enemy.as gives money/experience immediately when damage kills an enemy. Call
``get_enemy_loot_profile`` for those rewards and ``roll_enemy_loot`` once for
ground items. Timeout, scripted removal and tutorial enemies are not kills.
Returned dictionaries are independent item instances, ready for registration in
the inventory catalog; source pool IDs are never used as equipment item IDs.
"""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import random
from typing import Callable


DATA_PATH = Path(__file__).resolve().parent / "python_assets" / "original_loot.json"
DIFFICULTIES = {"普通": "1", "困难": "2", "英雄": "3", "炼狱": "5"}
ATTRIBUTE_TYPES = {
    "hp": 1, "mp": 2, "attack": 3, "defense": 4, "crit": 5, "dodge": 6,
    "move_speed": 7, "stagger": 8, "magic_resist": 9, "magic_attack": 10,
}


@lru_cache(maxsize=1)
def get_loot_data() -> dict:
    """Read the extracted source records once. Treat the returned data as read-only."""
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def get_enemy_loot_profile(monster_id: int, difficulty: str | int = "普通") -> dict | None:
    """Return source money, experience, draw count and all drop intervals.

    Numeric difficulty 4 is the UI's fourth star (source table 5). Unknown IDs
    have no rewards rather than inheriting a different monster's drop table.
    """
    key = DIFFICULTIES.get(str(difficulty), str(difficulty))
    if key == "4":
        key = "5"
    table = get_loot_data()["difficulties"].get(key, {})
    return table.get("monsters", {}).get(str(monster_id))


def roll_drop_id(entries: list[dict], rng=None) -> int:
    """One original integer 1..10000 roll over cumulative table intervals.

    Zero IDs consume their interval. Unallocated probability remains no-drop;
    neither normalization nor independent rolls per entry match Enemy.as.
    """
    rng = random if rng is None else rng
    roll = int(rng.random() * 10000) + 1
    total = 0
    for entry in entries:
        total += entry["weight"]
        if total >= roll:
            return entry["drop_id"]
    return 0


def _weighted_index(rng, boundaries: tuple[int, ...]) -> int:
    value = rng.random() * 100
    return next((index for index, bound in enumerate(boundaries) if value < bound), len(boundaries))


def _attribute(stat: str, value: int, color_type: int) -> dict:
    return {"stat": stat, "value": value, "color_type": color_type,
            "attribute_type": ATTRIBUTE_TYPES[stat]}


def _sum_attributes(attributes: list[dict]) -> dict:
    result = {}
    for attribute in attributes:
        stat = attribute["stat"]
        result[stat] = result.get(stat, 0) + attribute["value"]
    return result


def _roll_equipment(item: dict, rng) -> None:
    attributes, affixes = [], []
    position, quality = item["source_position"], item["quality"]
    if position <= 7 or position >= 10:
        attributes = [_attribute(stat, value, 1) for stat, value in item["base_fixed_stats"].items()]
        color_type = 2 if quality == 2 else 3
        candidates = [_attribute(stat, value, color_type)
                      for stat, value in item["random_affix_bounds"].items()]
        count = 1 if quality == 2 else 2 if quality in (3, 4) else 3 if quality >= 5 else 0
        previous = -1
        while len(affixes) < count:
            index = _weighted_index(rng, (22, 44, 66, 83))
            # Pink/gold equipment rerolls the second affix until distinct.
            if quality in (3, 4) and previous == index:
                continue
            affixes.append(candidates[index])
            previous = index
        attributes.extend(affixes)
        if item["source_id"] not in (14667, 14668, 14669):
            for attribute in attributes:
                # AS3 getFuDongZhi takes an int and truncates, not rounds.
                # Shared candidate references deliberately retain source >=5
                # behavior when the same affix is selected more than once.
                reduction = max(0, int(rng.random() * (int(attribute["value"]) / 10)))
                attribute["value"] -= reduction
    item["fixed_stats"] = _sum_attributes([a for a in attributes if a["color_type"] == 1])
    item["random_affixes"] = deepcopy(affixes)
    item["attributes"] = deepcopy(attributes)
    item["rolled_stats"] = _sum_attributes(attributes)


def _roll_gem(item: dict, rng) -> None:
    attributes = []
    candidates = [_attribute(stat, value, item["quality"])
                  for stat, value in item["attribute_candidates"].items()]
    if item["type"] == 3 and candidates:
        quality = item["quality"]
        if quality == 1 and item["stackable"]:
            attributes = [candidates[0]]
        elif quality in (1, 2, 3):
            attributes = [candidates[_weighted_index(rng, (16, 33, 50, 67, 84))]
                          for _ in range(quality)]
        elif quality == 4:
            nonzero = [attribute for attribute in candidates if attribute["value"] != 0]
            if nonzero:
                attributes = [nonzero[int(rng.random() * len(nonzero))] for _ in range(4)]
    item["attributes"] = deepcopy(attributes)
    item["rolled_stats"] = _sum_attributes(attributes)
    item["fixed_stats"] = {}
    item["random_affixes"] = deepcopy(attributes)


def create_loot_item(drop_id: int, rng=None) -> dict | None:
    """Run EquipFactory/GemFactory's pool selection or OtherFactory's ID lookup."""
    rng = random if rng is None else rng
    data = get_loot_data()
    keys = data["pools"].get(str(drop_id))
    if not keys:
        return None
    # OtherFactory selects the source ID directly and does not consume a roll.
    base = data["items"][keys[0]]
    if base["category"] in ("equipment", "gem"):
        base = data["items"][keys[int(rng.random() * len(keys))]]
    item = deepcopy(base)
    item["drop_id"] = drop_id
    if item["category"] == "equipment":
        _roll_equipment(item, rng)
    elif item["category"] == "gem":
        _roll_gem(item, rng)
    else:
        item.update({"attributes": [], "fixed_stats": {}, "rolled_stats": {}, "random_affixes": []})
    return item


def roll_enemy_loot(monster_id: int, difficulty: str | int = "普通", rng=None, *,
                    drop_multiplier: float = 1.0, title_bonus: int = 0) -> list[dict]:
    """Generate the original number of independent drops for one actual kill.

    InitData.GetDOWNxN defaults to 1 (the 2x multiplier requires its timer).
    Each equipped title 25 adds one draw after truncating the multiplier.
    Quest state and the separate pet-equipment bag are outside this API.
    """
    rng = random if rng is None else rng
    profile = get_enemy_loot_profile(monster_id, difficulty)
    if profile is None:
        return []
    count = max(0, int(profile["drop_count"] * drop_multiplier) + int(title_bonus))
    result = []
    for _ in range(count):
        drop_id = roll_drop_id(profile["entries"], rng)
        if drop_id:
            item = create_loot_item(drop_id, rng)
            if item is not None:
                result.append(item)
    return result


def roll_quest_loot(monster_id: int, difficulty: str | int = "普通", rng=None, *,
                    eligible: Callable[[dict], bool] | None = None,
                    blocked: bool = False) -> dict | None:
    """Source quest drop selection with explicit external quest-state gates.

    The caller supplies Enemy.mainQuest/getbagQuestNum's global block and a
    predicate implementing active-task, completion and quantity eligibility.
    With no quest state there is no quest drop: finished/unaccepted quest items
    must never be created unconditionally. Unlike ordinary drops, all three
    rows compare the SAME roll to their own probability, in source order.
    """
    profile = get_enemy_loot_profile(monster_id, difficulty)
    if profile is None or blocked or eligible is None:
        return None
    rng = random if rng is None else rng
    roll = int(rng.random() * 10000) + 1
    for entry in profile["special_entries"]:
        base = get_loot_data()["quests"].get(str(entry["drop_id"]))
        if base is not None and entry["weight"] >= roll and eligible(base):
            item = deepcopy(base)
            item["drop_id"] = entry["drop_id"]
            return item
    return None
