"""Equipment slots and bag transfers migrated from the original ItemsPanel.

Source: (SWF Data)/scripts/com/hotpoint/braveManIII/views/itemsPanel/
MenuTooltip.as (wear/takeOff/getPart), AllBagHandle.as (slotHandle), and
models/container/EquipSlot.as. This module has no rendering dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import ChainMap
import json
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Sequence


# z1_0..z1_7 are the eight visible slots in the original NewBagShow.
EQUIPMENT_SLOT_NAMES = (
    "helm", "armor", "weapon", "amulet", "ring", "weapon_secondary", "fashion", "wing",
)
EQUIPMENT_SLOT_LABELS = MappingProxyType({
    "helm": "头部", "armor": "战甲", "weapon": "主手武器",
    "amulet": "项链", "ring": "戒指", "weapon_secondary": "副手武器",
    "fashion": "时装", "wing": "翅膀",
})
WEAPON_SLOT_INDICES = (2, 5)
BAG_CAPACITY = 24
EQUIPMENT_METADATA_PATH = Path(__file__).resolve().parent / "python_assets" / "bag" / "equipment.json"
STAT_NAMES = ("hp", "mp", "attack", "defense", "magic_resist", "magic_attack")
SOURCE_POSITION_SLOTS = MappingProxyType({
    0: "weapon", 1: "helm", 2: "armor", 3: "amulet", 4: "ring",
    5: "weapon", 6: "weapon", 7: "weapon", 8: "fashion", 9: "wing",
})


@dataclass(frozen=True)
class EquipmentDef:
    item_id: str
    slot: str
    source_id: int | None
    required_level: int
    source_position: int
    source_frame: int | None = None
    hp: int = 0
    mp: int = 0
    attack: int = 0
    defense: int = 0
    magic_resist: int = 0
    magic_attack: int = 0
    cosmetic: bool = False
    name: str = ""
    quality: int = 1
    class_name: str = ""
    description: str = ""
    base_class_name: str = ""
    cosmetic_label: str = ""
    migration_note: str = ""

    def can_wear(self, level: int) -> bool:
        # The source explicitly treats dressLevel == 100 as unrestricted.
        return self.required_level == 100 or level >= self.required_level


def load_equipment_definitions(path: str | Path = EQUIPMENT_METADATA_PATH) -> Mapping[str, EquipmentDef]:
    """Read the extracted SWF records shared by the bag UI and gameplay."""
    metadata = json.loads(Path(path).read_text(encoding="utf-8"))
    definitions = {}
    for item_id, record in metadata["items"].items():
        if record.get("reference_only", False):
            continue
        position = int(record["source_position"])
        slot = SOURCE_POSITION_SLOTS[position]
        if record.get("slot", slot) != slot:
            raise ValueError(f"{item_id}: equipment slot disagrees with source position {position}")
        definitions[item_id] = EquipmentDef(
            item_id=item_id,
            slot=slot,
            source_id=record["source_id"],
            required_level=record["required_level"],
            source_position=position,
            source_frame=record.get("source_frame"),
            **{name: record["fixed_stats"].get(name, 0) for name in STAT_NAMES},
            cosmetic=record.get("cosmetic", False),
            name=record["name"],
            quality=record["quality"],
            class_name=record["class_name"],
            description=record.get("description", ""),
            base_class_name=record.get("base_class_name", record["class_name"]),
            cosmetic_label=record.get("cosmetic_label", ""),
            migration_note=record.get("migration_note", ""),
        )
    return MappingProxyType(definitions)


# Random affixes, equipment skills and set bonuses are not fabricated here.
# The metadata records explicitly document the prototype migration choice:
# gold9/rose retain their appearances over starter sword 11110's attributes.
EQUIPMENT_DEFS = load_equipment_definitions()
_runtime_equipment_definitions: dict[str, EquipmentDef] = {}
ALL_EQUIPMENT_DEFS = MappingProxyType(ChainMap(_runtime_equipment_definitions, EQUIPMENT_DEFS))


def register_equipment_definition(item_id: str, record: Mapping) -> EquipmentDef:
    """Register one source drop instance without sharing its rolled attributes."""
    position = int(record["source_position"])
    stats = record.get("rolled_stats", record.get("fixed_stats", {}))
    definition = EquipmentDef(
        item_id=item_id, slot=SOURCE_POSITION_SLOTS[position],
        source_id=int(record["source_id"]),
        required_level=int(record["required_level"]), source_position=position,
        source_frame=int(record["frame"]),
        **{name: int(stats.get(name, 0)) for name in STAT_NAMES},
        name=record["name"], quality=int(record["quality"]),
        class_name=record.get("class_name", ""),
        description=record.get("description", ""),
    )
    _runtime_equipment_definitions[item_id] = definition
    return definition


def forget_equipment_definition(item_id: str) -> None:
    """Release a session instance when its inventory is reset."""
    _runtime_equipment_definitions.pop(item_id, None)


@dataclass(frozen=True)
class EquipmentResult:
    ok: bool
    code: str
    item_id: str | None = None
    slot: str | None = None
    displaced_id: str | None = None
    bag_index: int | None = None


class EquipmentInventory:
    """Keep carried and equipped items distinct, using original swap rules."""

    def __init__(
        self,
        bag_slots: Sequence[str | None] | None = None,
        equipped_slots: Mapping[str, str | None] | None = None,
        *,
        active_weapon_slot: int = 2,
        definitions: Mapping[str, EquipmentDef] = ALL_EQUIPMENT_DEFS,
    ) -> None:
        self.definitions = definitions
        if bag_slots is None and equipped_slots is None:
            # Preserve the prototype's existing starter possessions while
            # removing equipped copies from its bag grid.
            equipped_slots = {"weapon": "weapon_gold9", "weapon_secondary": "weapon_gold11",
                              "armor": "armor_default", "helm": "helm_starter"}
            bag_slots = ("weapon_blue1", "weapon_blue4", "weapon_rose", "armor_s4")
        bag_slots = list(bag_slots or ())
        if len(bag_slots) > BAG_CAPACITY:
            raise ValueError("Equipment bag exceeds 24 slots")
        self.bag_slots = bag_slots + [None] * (BAG_CAPACITY - len(bag_slots))
        self.equipped_slots = {name: None for name in EQUIPMENT_SLOT_NAMES}
        for name, item_id in (equipped_slots or {}).items():
            if name not in self.equipped_slots:
                raise ValueError(f"Unknown equipment slot: {name}")
            if item_id is not None and not self._fits(item_id, name):
                raise ValueError(f"{item_id} cannot occupy {name}")
            self.equipped_slots[name] = item_id
        if any(item is not None and item not in definitions for item in self.bag_slots):
            raise ValueError("Equipment bag contains an unknown item")
        if active_weapon_slot not in WEAPON_SLOT_INDICES:
            raise ValueError("Active weapon slot must be 2 or 5")
        self.active_weapon_slot = active_weapon_slot

    @staticmethod
    def slot_name(slot: str | int) -> str | None:
        if isinstance(slot, int):
            return EQUIPMENT_SLOT_NAMES[slot] if 0 <= slot < len(EQUIPMENT_SLOT_NAMES) else None
        return slot if slot in EQUIPMENT_SLOT_NAMES else None

    def _fits(self, item_id: str, slot: str) -> bool:
        definition = self.definitions.get(item_id)
        if definition is None:
            return False
        return definition.slot == slot or (definition.slot == "weapon" and slot == "weapon_secondary")

    @property
    def active_weapon_id(self) -> str | None:
        return self.equipped_slots[EQUIPMENT_SLOT_NAMES[self.active_weapon_slot]]

    def count(self, item_id: str, *, include_equipped: bool = True) -> int:
        count = self.bag_slots.count(item_id)
        if include_equipped:
            count += sum(value == item_id for value in self.equipped_slots.values())
        return count

    def add_item(self, item_id: str) -> EquipmentResult:
        """Add one equipment instance to the first free carried slot."""
        if item_id not in self.definitions:
            return EquipmentResult(False, "unknown_item", item_id)
        try:
            index = self.bag_slots.index(None)
        except ValueError:
            return EquipmentResult(False, "bag_full", item_id)
        self.bag_slots[index] = item_id
        return EquipmentResult(True, "added", item_id, bag_index=index)

    def equip(self, bag_index: int, player_level: int, target_slot: str | int | None = None) -> EquipmentResult:
        if not 0 <= bag_index < len(self.bag_slots):
            return EquipmentResult(False, "invalid_bag_slot")
        item_id = self.bag_slots[bag_index]
        if item_id is None:
            return EquipmentResult(False, "empty_slot", bag_index=bag_index)
        definition = self.definitions.get(item_id)
        if definition is None:
            return EquipmentResult(False, "unknown_item", item_id)
        # MenuTooltip.getPart routes a normal weapon equip to z1_2. A
        # specific target also supports the original drag-to-z1_5 behavior.
        slot = definition.slot if target_slot is None else self.slot_name(target_slot)
        if slot is None or not self._fits(item_id, slot):
            return EquipmentResult(False, "wrong_slot", item_id, slot, bag_index=bag_index)
        if not definition.can_wear(player_level):
            return EquipmentResult(False, "level_required", item_id, slot, bag_index=bag_index)
        displaced = self.equipped_slots[slot]
        self.equipped_slots[slot] = item_id
        self.bag_slots[bag_index] = displaced
        return EquipmentResult(True, "equipped", item_id, slot, displaced, bag_index)

    def unequip(self, slot: str | int) -> EquipmentResult:
        name = self.slot_name(slot)
        if name is None:
            return EquipmentResult(False, "invalid_equipment_slot")
        item_id = self.equipped_slots[name]
        if item_id is None:
            return EquipmentResult(False, "empty_slot", slot=name)
        if name in ("weapon", "weapon_secondary"):
            return EquipmentResult(False, "weapon_required", item_id, name)
        try:
            bag_index = self.bag_slots.index(None)
        except ValueError:
            return EquipmentResult(False, "bag_full", item_id, name)
        self.bag_slots[bag_index] = item_id
        self.equipped_slots[name] = None
        return EquipmentResult(True, "unequipped", item_id, name, bag_index=bag_index)

    def switch_weapon(self) -> str | None:
        """Select the other equipped weapon, mirroring PlayerData.skinNum."""
        other = 5 if self.active_weapon_slot == 2 else 2
        if self.equipped_slots[EQUIPMENT_SLOT_NAMES[other]] is not None:
            self.active_weapon_slot = other
        return self.active_weapon_id

    def slot_to_slot(self) -> None:
        """Exchange z1_2/z1_5 as EquipSlot.slotToSlot does."""
        self.equipped_slots["weapon"], self.equipped_slots["weapon_secondary"] = (
            self.equipped_slots["weapon_secondary"], self.equipped_slots["weapon"],
        )

    def compact_bag(self) -> None:
        """BagItemsShow.equipShow calls Bag.zhengliBag before displaying."""
        items = [item for item in self.bag_slots if item is not None]
        self.bag_slots[:] = items + [None] * (BAG_CAPACITY - len(items))

    def stat_bonuses(self) -> dict[str, int]:
        """Only the active weapon contributes, matching EquipSlot getters."""
        totals = dict.fromkeys(STAT_NAMES, 0)
        inactive = "weapon_secondary" if self.active_weapon_slot == 2 else "weapon"
        for slot, item_id in self.equipped_slots.items():
            if item_id is None or slot == inactive:
                continue
            definition = self.definitions[item_id]
            for key in totals:
                totals[key] += getattr(definition, key)
        return totals
