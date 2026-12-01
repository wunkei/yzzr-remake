"""Original equipment transfer invariants, independent of rendering."""

import json
import unittest

from inventory_equipment import BAG_CAPACITY, EQUIPMENT_DEFS, EQUIPMENT_METADATA_PATH, EquipmentInventory


class EquipmentInventoryTests(unittest.TestCase):
    def test_equipment_definitions_match_shared_source_metadata(self):
        records = json.loads(EQUIPMENT_METADATA_PATH.read_text(encoding="utf-8"))["items"]
        supported_records = {item_id: record for item_id, record in records.items() if not record.get("reference_only")}
        self.assertEqual(set(EQUIPMENT_DEFS), set(supported_records))
        for item_id, record in records.items():
            with self.subTest(item=item_id):
                if record.get("reference_only"):
                    self.assertNotIn(item_id, EQUIPMENT_DEFS)
                    self.assertEqual(EquipmentInventory().add_item(item_id).code, "unknown_item")
                    continue
                definition = EQUIPMENT_DEFS[item_id]
                for field in ("source_id", "source_frame", "source_position", "slot", "required_level",
                              "name", "quality", "class_name", "cosmetic"):
                    self.assertEqual(getattr(definition, field), record[field])
                for stat, value in record["fixed_stats"].items():
                    self.assertEqual(getattr(definition, stat), value)

    def test_cosmetic_weapons_preserve_original_starter_base_attributes(self):
        starter = json.loads(EQUIPMENT_METADATA_PATH.read_text(encoding="utf-8"))["items"]["starter_weapon"]
        self.assertTrue(starter["reference_only"])
        self.assertNotIn("starter_weapon", EQUIPMENT_DEFS)
        self.assertEqual((starter["source_id"], starter["fixed_stats"]["attack"]), (11110, 26))
        for item_id, appearance in (("weapon_gold9", "剑金9"), ("weapon_rose", "剑金10")):
            definition = EQUIPMENT_DEFS[item_id]
            with self.subTest(item=item_id):
                self.assertEqual((definition.source_id, definition.attack), (starter["source_id"], starter["fixed_stats"]["attack"]))
                self.assertEqual(definition.name, starter["name"])
                self.assertEqual(definition.base_class_name, starter["class_name"])
                self.assertEqual(definition.class_name, appearance)
                self.assertTrue(definition.cosmetic)
                self.assertTrue(definition.cosmetic_label)
                self.assertTrue(definition.migration_note)
        self.assertEqual(EquipmentInventory().stat_bonuses()["attack"], 34)

    def test_equip_swaps_back_into_source_cell_without_duplicating_items(self):
        inventory = EquipmentInventory(["weapon_blue1"], {"weapon": "weapon_gold11"})
        result = inventory.equip(0, 3)
        self.assertTrue(result.ok)
        self.assertEqual(inventory.equipped_slots["weapon"], "weapon_blue1")
        self.assertEqual(inventory.bag_slots[0], "weapon_gold11")
        self.assertEqual(inventory.count("weapon_blue1"), 1)
        self.assertEqual(inventory.count("weapon_gold11"), 1)

    def test_slot_and_level_failures_leave_inventory_unchanged(self):
        inventory = EquipmentInventory(["weapon_blue1"], {"armor": "armor_default"})
        before = (inventory.bag_slots[:], inventory.equipped_slots.copy())
        self.assertEqual(inventory.equip(0, 3, "armor").code, "wrong_slot")
        self.assertEqual(inventory.equip(0, 2).code, "level_required")
        self.assertEqual((inventory.bag_slots, inventory.equipped_slots), before)
        self.assertTrue(inventory.equip(0, 3).ok)

    def test_level_100_has_original_unrestricted_semantics(self):
        inventory = EquipmentInventory(["weapon_gold11", "armor_s4"])
        self.assertTrue(inventory.equip(0, 1).ok)
        self.assertTrue(inventory.equip(1, 1).ok)
        self.assertFalse(EQUIPMENT_DEFS["weapon_blue4"].can_wear(49))
        self.assertTrue(EQUIPMENT_DEFS["weapon_blue4"].can_wear(50))

    def test_fashion_does_not_replace_armor_and_can_be_removed(self):
        inventory = EquipmentInventory(["armor_s4"], {"armor": "armor_default"})
        inventory.equip(0, 1)
        self.assertEqual(inventory.equipped_slots["armor"], "armor_default")
        self.assertEqual(inventory.equipped_slots["fashion"], "armor_s4")
        result = inventory.unequip("fashion")
        self.assertTrue(result.ok)
        self.assertEqual(result.bag_index, 0)
        self.assertEqual(inventory.bag_slots[0], "armor_s4")
        self.assertIsNone(inventory.equipped_slots["fashion"])

    def test_full_bag_rejects_removal_but_allows_equipment_swap(self):
        inventory = EquipmentInventory(
            ["armor_default"] * BAG_CAPACITY, {"armor": "armor_default", "helm": "helm_starter"}
        )
        before = (inventory.bag_slots[:], inventory.equipped_slots.copy())
        self.assertEqual(inventory.unequip("helm").code, "bag_full")
        self.assertEqual((inventory.bag_slots, inventory.equipped_slots), before)
        self.assertTrue(inventory.equip(0, 1).ok)
        self.assertEqual(inventory.count("armor_default"), BAG_CAPACITY + 1)

    def test_two_weapons_remain_equipped_and_only_active_one_adds_stats(self):
        inventory = EquipmentInventory([], {"weapon": "weapon_blue1", "weapon_secondary": "weapon_gold11"})
        self.assertEqual(inventory.stat_bonuses()["attack"], 32)
        self.assertEqual(inventory.unequip(2).code, "weapon_required")
        self.assertEqual(inventory.unequip(5).code, "weapon_required")
        self.assertEqual(inventory.switch_weapon(), "weapon_gold11")
        self.assertEqual(inventory.active_weapon_slot, 5)
        self.assertEqual(inventory.stat_bonuses()["attack"], 1224)
        inventory.slot_to_slot()
        self.assertEqual(inventory.active_weapon_id, "weapon_blue1")
        self.assertEqual(inventory.stat_bonuses()["attack"], 32)

    def test_secondary_target_and_fixed_armor_attributes(self):
        inventory = EquipmentInventory(
            ["weapon_blue4"], {"weapon": "weapon_blue1", "armor": "armor_default", "helm": "helm_starter"}
        )
        self.assertTrue(inventory.equip(0, 50, 5).ok)
        self.assertEqual(inventory.stat_bonuses(), {
            "hp": 183, "mp": 44, "attack": 40, "defense": 24, "magic_resist": 0, "magic_attack": 0,
        })

    def test_normal_weapon_equip_targets_main_hand_when_secondary_is_active(self):
        inventory = EquipmentInventory(
            ["weapon_blue4"], {"weapon": "weapon_blue1", "weapon_secondary": "weapon_gold11"},
            active_weapon_slot=5,
        )
        result = inventory.equip(0, 50)
        self.assertEqual(result.slot, "weapon")
        self.assertEqual(inventory.bag_slots[0], "weapon_blue1")
        self.assertEqual(inventory.active_weapon_id, "weapon_gold11")
        self.assertEqual(inventory.stat_bonuses()["attack"], 1224)

    def test_add_item_uses_first_empty_cell_and_rejects_full_bag_atomically(self):
        inventory = EquipmentInventory(["weapon_blue1", None, "armor_default"])
        self.assertEqual(inventory.add_item("helm_starter").bag_index, 1)
        self.assertEqual(inventory.bag_slots[:3], ["weapon_blue1", "helm_starter", "armor_default"])
        before = inventory.bag_slots[:]
        self.assertEqual(inventory.add_item("missing_item").code, "unknown_item")
        self.assertEqual(inventory.bag_slots, before)
        inventory = EquipmentInventory(["armor_default"] * BAG_CAPACITY)
        self.assertEqual(inventory.add_item("helm_starter").code, "bag_full")
        self.assertEqual(inventory.count("helm_starter"), 0)

    def test_bag_compaction_preserves_item_order(self):
        inventory = EquipmentInventory([None, "armor_s4", None, "weapon_blue1"])
        inventory.compact_bag()
        self.assertEqual(inventory.bag_slots[:3], ["armor_s4", "weapon_blue1", None])
        self.assertEqual(len(inventory.bag_slots), BAG_CAPACITY)


if __name__ == "__main__":
    unittest.main()
