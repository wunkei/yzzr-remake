"""Drop probabilities and source item factories, without a display or Pygame."""

import json
import random
import unittest

import loot_rules
from tools.build_original_loot_data import extract_loot_data


class SequenceRandom:
    def __init__(self, *values):
        self.values = iter(values)
        self.calls = 0

    def random(self):
        self.calls += 1
        return next(self.values)


def roll_value(value):
    return (value - 0.5) / 10000


class OriginalLootRulesTests(unittest.TestCase):
    def test_generated_data_exactly_matches_checked_in_original_xml(self):
        actual = json.loads(loot_rules.DATA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(actual, extract_loot_data())
        self.assertEqual(len(actual["items"]), 344)
        self.assertEqual(set(actual["difficulties"]), {"1", "2", "3", "5"})
        self.assertEqual({row["category"] for row in actual["unresolved_drop_ids"]}, {"pet_equipment"})

    def test_drop_roll_keeps_zero_intervals_and_unallocated_probability(self):
        entries = loot_rules.get_enemy_loot_profile(1)["entries"]
        boundaries = {1: 11110, 350: 11110, 351: 11210, 500: 11210,
                      501: 92110, 550: 92110, 551: 0, 610: 0,
                      611: 11310, 615: 11310, 616: 0, 10000: 0}
        for roll, expected in boundaries.items():
            with self.subTest(roll=roll):
                rng = SequenceRandom(roll_value(roll))
                self.assertEqual(loot_rules.roll_drop_id(entries, rng), expected)
                self.assertEqual(rng.calls, 1)

    def test_rewards_and_drop_tables_follow_selected_difficulty(self):
        self.assertEqual((loot_rules.get_enemy_loot_profile(1)["money"],
                          loot_rules.get_enemy_loot_profile(1)["experience"]), (3, 18))
        self.assertEqual(loot_rules.get_enemy_loot_profile(1, "困难")["experience"], 22)
        self.assertEqual(loot_rules.get_enemy_loot_profile(1, "炼狱")["experience"], 24)
        self.assertIs(loot_rules.get_enemy_loot_profile(1, 4), loot_rules.get_enemy_loot_profile(1, 5))
        self.assertIsNone(loot_rules.get_enemy_loot_profile(-99))
        self.assertIsNone(loot_rules.get_enemy_loot_profile(1, "unsupported"))

    def test_equipment_pool_contains_actual_distinct_source_items(self):
        # 11110 is a pool containing swords, axes, guns, and another source item.
        first = loot_rules.create_loot_item(11110, SequenceRandom(0.0, 0.0))
        second = loot_rules.create_loot_item(11110, SequenceRandom(0.25, 0.0))
        self.assertEqual(first["source_id"], 11110)
        self.assertEqual(second["source_id"], 11210)
        self.assertEqual(first["drop_id"], second["drop_id"])
        self.assertNotEqual(first["name"], second["name"])

    def test_fixed_equipment_attributes_keep_original_truncated_ten_percent_float(self):
        best = loot_rules.create_loot_item(11110, SequenceRandom(0.0, 0.0))
        low = loot_rules.create_loot_item(11110, SequenceRandom(0.0, 0.999))
        self.assertEqual(best["rolled_stats"], {"attack": 26})
        self.assertEqual(low["rolled_stats"], {"attack": 24})
        self.assertEqual(low["base_fixed_stats"], {"attack": 26})
        self.assertEqual(low["random_affixes"], [])
        # Instances cannot mutate the cached XML base or each other's results.
        low["fixed_stats"]["attack"] = -1
        self.assertEqual(best["fixed_stats"]["attack"], 26)
        self.assertEqual(loot_rules.get_loot_data()["items"]["equipment:11110"]["base_fixed_stats"]["attack"], 26)

    def test_blue_equipment_weighted_affix_and_total_include_both_attribute_groups(self):
        # Select blue starter sword, attack affix (44..66), no floating reduction.
        item = loot_rules.create_loot_item(11210, SequenceRandom(0.0, 0.5, 0.0, 0.0))
        self.assertEqual(item["source_id"], 12110)
        self.assertEqual(item["fixed_stats"], {"attack": 32})
        self.assertEqual(item["rolled_stats"], {"attack": 37})
        self.assertEqual(item["random_affixes"], [
            {"stat": "attack", "value": 5, "color_type": 2, "attribute_type": 3}])

    def test_affix_probability_boundaries_match_source(self):
        for value, expected in ((0, "hp"), (.2199, "hp"), (.22, "mp"),
                                (.44, "attack"), (.66, "crit"), (.83, "dodge"), (.999, "dodge")):
            with self.subTest(value=value):
                item = loot_rules.create_loot_item(11210, SequenceRandom(0, value, 0, 0))
                self.assertEqual(item["random_affixes"][0]["stat"], expected)

    def test_pink_equipment_rerolls_duplicate_affix(self):
        # Pool selection; HP, duplicate HP, MP; four fixed and two random floats.
        rng = SequenceRandom(0.0, 0.0, 0.1, 0.3, 0, 0, 0, 0, 0, 0)
        item = loot_rules.create_loot_item(11310, rng)
        self.assertEqual(item["source_id"], 13510)
        self.assertEqual([a["stat"] for a in item["random_affixes"]], ["hp", "mp"])
        self.assertEqual(item["rolled_stats"]["hp"], 166)
        self.assertEqual(item["rolled_stats"]["mp"], 158)
        self.assertEqual(rng.calls, 10)

    def test_gem_pool_is_not_misinterpreted_as_gem_item_id(self):
        item = loot_rules.create_loot_item(92110, SequenceRandom(0))
        self.assertEqual((item["source_id"], item["frame"], item["name"]), (31110, 157, "宝石碎片"))
        self.assertTrue(item["stackable"])
        self.assertEqual(item["stack_limit"], 999)
        self.assertEqual(item["rolled_stats"], {})

    def test_attribute_gems_allow_repeated_affixes_without_equipment_float(self):
        item = loot_rules.create_loot_item(12210, SequenceRandom(0, .1, .1))
        self.assertEqual(item["source_id"], 32310)
        self.assertEqual(item["rolled_stats"], {"hp": 86})
        self.assertEqual([a["value"] for a in item["attributes"]], [43, 43])
        self.assertFalse(item["stackable"])

    def test_stackable_attribute_gems_use_first_attribute_without_random_selection(self):
        rng = SequenceRandom(0)
        item = loot_rules.create_loot_item(32111, rng)
        self.assertEqual(item["source_id"], 31317)
        self.assertEqual(item["rolled_stats"], {"hp": 84})
        self.assertTrue(item["stackable"])
        self.assertEqual(rng.calls, 1)

    def test_other_factory_uses_direct_id_and_does_not_consume_a_pool_roll(self):
        rng = SequenceRandom()
        item = loot_rules.create_loot_item(63102, rng)
        self.assertEqual((item["source_id"], item["name"]), (63102, "小礼袋"))
        self.assertEqual(item["drop_level"], 953102)
        self.assertEqual(rng.calls, 0)

    def test_drop_count_defaults_to_one_and_truncates_multiplier_before_title_bonus(self):
        # Each successful white sword uses one probability, pool and float roll.
        normal_rng = SequenceRandom(0, 0, 0)
        self.assertEqual(len(loot_rules.roll_enemy_loot(1, rng=normal_rng)), 1)
        boosted_rng = SequenceRandom(*([0, 0, 0] * 3))
        self.assertEqual(len(loot_rules.roll_enemy_loot(1, rng=boosted_rng,
                                                      drop_multiplier=2.9, title_bonus=1)), 3)
        self.assertEqual(loot_rules.roll_enemy_loot(-99, rng=SequenceRandom()), [])
        self.assertEqual(loot_rules.roll_enemy_loot(1, rng=SequenceRandom(.99)), [])

    def test_missing_and_pet_only_factories_do_not_substitute_another_item(self):
        for drop_id in (0, -1, 999999, 17001):
            self.assertIsNone(loot_rules.create_loot_item(drop_id, SequenceRandom()))

    def test_special_quests_use_shared_non_cumulative_roll_and_explicit_state_gate(self):
        self.assertIsNone(loot_rules.roll_quest_loot(1, rng=SequenceRandom()))
        self.assertIsNone(loot_rules.roll_quest_loot(1, rng=SequenceRandom(),
                                                  eligible=lambda _: True, blocked=True))
        # 3000 exceeds first two individual weights, but passes third's 5000.
        item = loot_rules.roll_quest_loot(1, rng=SequenceRandom(roll_value(3000)), eligible=lambda _: True)
        self.assertEqual(item["drop_id"], 941113)
        # Reject unaccepted first quest; same low roll can select second.
        item = loot_rules.roll_quest_loot(1, rng=SequenceRandom(roll_value(400)),
                                          eligible=lambda item: item["source_id"] == 110005)
        self.assertEqual(item["drop_id"], 941101)
        self.assertIsNone(loot_rules.roll_quest_loot(1, rng=SequenceRandom(roll_value(6000)),
                                                  eligible=lambda _: True))

    def test_all_migrated_pools_can_create_complete_independent_item_payloads(self):
        rng = random.Random(1201)
        for drop_id in loot_rules.get_loot_data()["pools"]:
            with self.subTest(pool=drop_id):
                for _ in range(8):
                    item = loot_rules.create_loot_item(int(drop_id), rng)
                    self.assertGreater(item["frame"], 0)
                    self.assertTrue(item["name"])
                    self.assertGreater(item["amount"], 0)
                    if item["category"] == "equipment":
                        summed = {}
                        for attribute in item["attributes"]:
                            stat = attribute["stat"]
                            summed[stat] = summed.get(stat, 0) + attribute["value"]
                        self.assertEqual(item["rolled_stats"], summed)


if __name__ == "__main__":
    unittest.main()
