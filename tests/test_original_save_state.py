"""Original menu saves preserve slots, source rolls and progression across launches."""
import copy
import json
import os
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from hud_and_bag import InventoryState, ITEM_CATALOG
from inventory_equipment import ALL_EQUIPMENT_DEFS, forget_equipment_definition
from loot_rules import create_loot_item
from save_state import SaveStateError, load_game, save_game, slot_labels
from stage_progression import StageProgression
from system_menu import DEFAULT_KEYS


def make_game():
    inventory = InventoryState()
    player = SimpleNamespace(level=1, xp=0, score=0, hp=100, max_hp=100,
                             mp=180, max_mp=180, visual=None)
    inventory.apply_equipment(player)
    lobby = SimpleNamespace(
        gold=inventory.gold, potions=inventory.potions, storage_items=inventory.storage_items,
        skills={"whirlwind": 1, "thrust": 1}, double_jump_unlocked=True,
        chief_gift_claimed=False, selected_stage=1, selected_difficulty="普通",
        progression=StageProgression())
    lobby.apply_player_skills = lambda value: setattr(value, "max_jumps", 2 if lobby.double_jump_unlocked else 1)
    return SimpleNamespace(inventory=inventory, player=player, lobby=lobby, current_slot=1,
        system_menu=SimpleNamespace(quality="high", bindings=list(DEFAULT_KEYS), close=Mock()),
        total_kills=0, onboarding_weapons=(0, 1), game_state="START_SCREEN")


class OriginalSaveStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "python_save_slots.json"
        self.game = make_game()
        self.runtime_ids = []

    def tearDown(self):
        for item_id in self.runtime_ids:
            ITEM_CATALOG.pop(item_id, None)
            forget_equipment_definition(item_id)

    def add_drop(self, drop_id, seed):
        record = create_loot_item(drop_id, random.Random(seed))
        self.assertEqual(self.game.inventory.add_loot(record), 1)
        item_id = next(reversed(self.game.inventory.loot_records))
        self.runtime_ids.append(item_id)
        return item_id

    def test_full_roundtrip_restores_source_rolls_slots_stats_and_settings(self):
        game = self.game
        first, second = self.add_drop(11110, 5), self.add_drop(11110, 6)
        gem = self.add_drop(32111, 9)
        material = self.add_drop(63102, 0)
        # Retain two separately rolled copies even when their source ID matches.
        second_record = game.inventory.loot_records[second]
        second_record.update(source_id=game.inventory.loot_records[first]["source_id"])
        second_record["rolled_stats"]["attack"] = 87
        second_record["rolled_stats"]["hp"] = 33
        game.inventory.register_loot(second_record)
        bag = game.inventory.equipment.bag_slots
        game.inventory.equipment.equip(bag.index(first), 10, "weapon")
        game.inventory.equipment.equip(bag.index(second), 10, "weapon_secondary")
        game.inventory.equipment.active_weapon_slot = 5
        game.player.level, game.player.xp, game.player.score = 10, 154, 2890
        game.inventory.apply_equipment(game.player)
        game.player.hp, game.player.mp = 43, 67
        game.inventory.gold, game.inventory.vouchers = 2345, 9
        game.inventory.potions = {"hp": 7, "mp": 8}
        game.inventory.extra_counts[gem] = 13
        game.inventory.extra_counts[material] = 27
        game.inventory.storage_items = ["保留仓库物品"]
        game.inventory.quick_slots = ["mp_small", "hp_large", None]
        game.inventory.kill_count = game.total_kills = 41
        game.lobby.progression.record_clear(1)
        game.lobby.progression.record_clear(1, "困难")
        game.lobby.progression.record_clear(2)
        game.lobby.selected_stage, game.lobby.selected_difficulty = 7, "英雄"
        game.lobby.skills = {"whirlwind": 3, "thrust": 2}
        game.lobby.double_jump_unlocked = False
        game.lobby.chief_gift_claimed = True
        game.system_menu.quality = "low"
        game.system_menu.bindings[0] = pygame.K_UP
        game.onboarding_weapons = (3, 2)
        expected_inventory = copy.deepcopy(game.inventory.loot_records)
        expected_slots = list(bag), dict(game.inventory.equipment.equipped_slots)
        expected_stats = (game.player.max_hp, game.player.max_mp, game.player.attack_power)
        save_game(game, self.path)

        # Remove the old process's definitions to prove disk records are enough.
        game.inventory.reset()
        target = make_game()
        for _ in range(3):
            self.assertTrue(load_game(target, self.path, 1))
            self.assertEqual(target.inventory.loot_records, expected_inventory)
            self.assertEqual((target.inventory.equipment.bag_slots, target.inventory.equipment.equipped_slots), expected_slots)
            self.assertEqual(target.inventory.equipment.active_weapon_slot, 5)
            self.assertEqual((target.player.max_hp, target.player.max_mp, target.player.attack_power), expected_stats)
            self.assertEqual((target.player.hp, target.player.mp), (43, 67))
            self.assertEqual((target.player.level, target.player.xp, target.player.score), (10, 154, 2890))
            self.assertEqual(ALL_EQUIPMENT_DEFS[second].attack, 87)
            self.assertEqual(target.inventory.gold, 2345)
            self.assertEqual(target.lobby.gold, 2345)
            self.assertEqual(target.inventory.vouchers, 9)
            self.assertEqual(target.inventory.potions, {"hp": 7, "mp": 8})
            self.assertIs(target.inventory.potions, target.lobby.potions)
            self.assertIs(target.inventory.storage_items, target.lobby.storage_items)
            self.assertEqual(target.inventory.extra_counts[gem], 13)
            self.assertEqual(target.inventory.extra_counts[material], 27)
            self.assertEqual(target.inventory.quick_slots, ["mp_small", "hp_large", None])
            self.assertEqual(target.lobby.progression.stars, {1: 3, 2: 2, 7: 1})
            self.assertEqual(target.lobby.skills, {"whirlwind": 3, "thrust": 2})
            self.assertTrue(target.lobby.chief_gift_claimed)
            self.assertEqual(target.player.max_jumps, 1)
            self.assertEqual(target.system_menu.quality, "low")
            self.assertEqual(target.system_menu.bindings[0], pygame.K_UP)
            self.assertEqual(target.total_kills, 41)
            self.assertEqual(target.onboarding_weapons, (3, 2))
            self.assertEqual(target.current_difficulty, "英雄")
            self.assertEqual(target.game_state, "START_SCREEN")
        self.assertEqual(len(slot_labels(self.path)), 8)
        self.assertIn("Lv.10", slot_labels(self.path)[0])
        self.assertIn("3/3", slot_labels(self.path)[0])

    def test_empty_slot_reads_are_side_effect_free_and_preserve_scene(self):
        self.assertFalse(load_game(self.game, self.path, 8))
        self.assertEqual(slot_labels(self.path), ["空存档"] * 8)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.game.current_slot, 1)
        self.assertEqual(self.game.game_state, "START_SCREEN")
        self.game.system_menu.close.assert_not_called()

    def test_saving_another_slot_preserves_first_and_legacy_files(self):
        legacy = self.path.with_name("myData_save.json")
        legacy.write_text('{"legacy":true}', encoding="utf-8")
        save_game(self.game, self.path, 1)
        first = json.loads(self.path.read_text(encoding="utf-8"))["slots"]["1"]
        self.game.player.level = 7
        save_game(self.game, self.path, 8)
        document = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(document["slots"]["1"], first)
        self.assertEqual(document["slots"]["8"]["player"]["level"], 7)
        self.assertEqual(legacy.read_text(encoding="utf-8"), '{"legacy":true}')
        self.assertTrue(load_game(self.game, self.path, 1))
        self.assertEqual(self.game.player.level, 1)
        self.assertTrue(load_game(self.game, self.path, 8))
        self.assertEqual(self.game.player.level, 7)

    def test_corrupt_json_is_not_overwritten_or_applied(self):
        corrupt = '{"version":'
        self.path.write_text(corrupt, encoding="utf-8")
        for operation in (save_game, load_game):
            with self.assertRaises(SaveStateError):
                operation(self.game, self.path)
        with self.assertRaises(SaveStateError):
            slot_labels(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), corrupt)
        self.assertEqual(self.game.inventory.gold, 500)

    def test_invalid_progression_equipment_or_keys_does_not_partially_apply(self):
        save_game(self.game, self.path)
        baseline = json.loads(self.path.read_text(encoding="utf-8"))
        corruptions = (
            lambda d: d["lobby"]["stars"].update({"1": 0, "7": 1}),
            lambda d: d["inventory"]["equipment"]["equipped_slots"].update(helm="weapon_gold9"),
            lambda d: d["system_menu"]["bindings"].__setitem__(0, pygame.K_s),
            lambda d: d["inventory"]["extra_counts"].update(unknown_drop=1),
        )
        for corrupt in corruptions:
            document = copy.deepcopy(baseline)
            document["slots"]["1"]["inventory"]["gold"] = 999
            corrupt(document["slots"]["1"])
            self.path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaises(SaveStateError):
                load_game(self.game, self.path)
            self.assertEqual(self.game.inventory.gold, 500)
            self.game.system_menu.close.assert_not_called()

    def test_atomic_replace_failure_keeps_complete_previous_save(self):
        save_game(self.game, self.path)
        old_bytes = self.path.read_bytes()
        self.game.inventory.gold = 1234
        with patch("save_state.os.replace", side_effect=OSError("disk failure")):
            with self.assertRaises(SaveStateError):
                save_game(self.game, self.path)
        self.assertEqual(self.path.read_bytes(), old_bytes)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])
        self.assertTrue(load_game(self.game, self.path))
        self.assertEqual(self.game.inventory.gold, 500)

    def test_real_game_load_clears_previous_combat_and_preserves_map_reference(self):
        from main import Game

        game = Game(window_scale=1)
        game.save_path = self.path
        game.enter_lobby()
        game.lobby.progression.record_clear(1)
        game.player.hp, game.player.mp = 73, 82
        save_game(game, self.path, 3)
        shared_stars = game.lobby.sel_map.stage_stars
        game.lobby.progression.record_clear(2)
        game.lobby.sel_map.challenge_mode = True
        game.lobby.sel_map.sub_panel = "nandu"
        game.player.skill_cooldowns["a8"] = 100
        game.player.attack_active = True
        game.player.attack_lock = 12
        game.player.key_down(pygame.K_d, 1.0)
        game.player.key_up(pygame.K_d)
        game.player.key_down(pygame.K_d, 1.1)
        game.player.effects.double_jump(200, 300)
        game._weapon_switch_cooldown = 4
        game.system_menu.save_cooldown = 20
        game.system_menu.notice_timer = 2
        game.system_menu.key_panel_open = True
        game.inventory.cooldowns["hp"] = 3
        game.inventory.active_hot_effects.append({"duration": 4})
        game.game_state = "START_SCREEN"
        before_position = game.player.x, game.player.y

        self.assertTrue(load_game(game, self.path, 3))
        self.assertEqual(game.game_state, "START_SCREEN")
        self.assertEqual((game.player.x, game.player.y), before_position)
        self.assertEqual((game.player.hp, game.player.mp), (73, 82))
        self.assertIs(game.lobby.progression.stars, shared_stars)
        self.assertIs(game.lobby.sel_map.stage_stars, shared_stars)
        self.assertEqual(shared_stars, {1: 2, 2: 1, 7: 0})
        self.assertFalse(game.lobby.sel_map.challenge_mode)
        self.assertIsNone(game.lobby.sel_map.sub_panel)
        self.assertEqual(game.player.skill_cooldowns, {})
        self.assertFalse(game.player.attack_active)
        self.assertEqual(game.player.attack_lock, 0)
        self.assertFalse(game.player._held_input_keys)
        self.assertFalse(game.player.is_dashing)
        self.assertEqual(game.player.effects.items, [])
        self.assertEqual(game._weapon_switch_cooldown, 0)
        self.assertEqual(game.system_menu.save_cooldown, 0)
        self.assertEqual(game.system_menu.notice_timer, 0)
        self.assertFalse(game.system_menu.key_panel_open)
        self.assertEqual(game.inventory.cooldowns, {})
        self.assertEqual(game.inventory.active_hot_effects, [])

        # Verify the integration's load -> enter_lobby sequence also retains
        # health and subsequent progression/new-game changes in the map view.
        game.handle_start_action("load_slot_3")
        self.assertEqual(game.game_state, "LOBBY")
        self.assertEqual((game.player.hp, game.player.mp), (73, 82))
        game.lobby.progression.record_clear(2)
        self.assertEqual(game.lobby.sel_map.stage_stars[7], 1)
        game.lobby.progression.reset()
        self.assertEqual(shared_stars, {1: 1, 2: 0, 7: 0})


if __name__ == "__main__":
    unittest.main()
