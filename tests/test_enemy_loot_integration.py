"""Kill -> source roll -> ground object -> real bag -> equipment/room changes."""

import copy
import os
import random
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from hud_and_bag import InventoryState, ITEM_CATALOG
from inventory_equipment import ALL_EQUIPMENT_DEFS as EQUIPMENT_DEFS
from loot_rules import create_loot_item, get_enemy_loot_profile
from main import Game
from monster_system import MigratedEnemy


class HeldKeys(dict):
    def __getitem__(self, key):
        return bool(self.get(key, False))


class EnemyLootIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        game = self.game
        game.inventory.reset()
        game.inventory.sync_to_lobby(game.lobby)
        game.start_game(level=1)
        game.current_difficulty = "普通"
        game.player.invincible = 1000
        self.gear = create_loot_item(11110, random.Random(1))

    def tick(self, count=1, keys=None):
        with patch("pygame.key.get_pressed", return_value=HeldKeys(keys or {})):
            for _ in range(count):
                self.game.update(1 / 60)

    def spawn_at_player(self, payload=None):
        game = self.game
        payload = {**(payload or self.gear), "item_id": "test_drop_" + str(random.random())}
        return game.world_loot.spawn(payload, game.player.rect.centerx,
                                     game.player.rect.bottom, game.get_world_width())

    def test_damage_death_awards_source_money_once_and_spawns_real_roll(self):
        game = self.game
        enemy = game.enemies[0]
        game.enemies = [enemy]
        profile = get_enemy_loot_profile(enemy.monster_id, "普通")
        money = game.inventory.gold
        xp = game.player.xp
        enemy.take_hit(enemy.hp + 1000, game.player.rect.centerx)
        with patch("main.roll_enemy_loot", return_value=[self.gear]) as roll:
            self.tick(5)
        self.assertEqual(roll.call_count, 1)
        self.assertEqual(game.inventory.gold, money + profile["money"])
        self.assertEqual(game.lobby.gold, game.inventory.gold)
        game._ensure_ui_systems()
        self.assertEqual(game.inventory.gold, money + profile["money"])
        self.assertEqual(game.player.xp, xp + profile["experience"])
        self.assertEqual(game.total_kills, 1)
        self.assertEqual(len(game.world_loot.items), 1)
        self.assertEqual(game.world_loot.items[0].payload["rolled_stats"], self.gear["rolled_stats"])
        self.assertEqual(game.inventory.loot_records, {})

    def test_level_up_refills_health_and_mana_including_equipment_bonuses(self):
        game = self.game
        player, enemy = game.player, game.enemies[0]
        xp_gain = get_enemy_loot_profile(enemy.monster_id, "普通")["experience"]
        player.xp = player.level * 100 - xp_gain
        player.hp, player.mp = 1, 0
        max_hp, max_mp = player.max_hp, player.max_mp
        self.assertGreater(player.equipment_bonuses["hp"], 0)
        self.assertGreater(player.equipment_bonuses["mp"], 0)
        with patch("main.roll_enemy_loot", return_value=[]):
            game._award_enemy_defeat(enemy)
        self.assertEqual((player.level, player.xp), (2, 0))
        self.assertEqual((player.max_hp, player.max_mp), (max_hp + 12, max_mp))
        self.assertEqual((player.hp, player.mp), (player.max_hp, player.max_mp))
        # A defeated enemy cannot refill the player again on later frames.
        player.hp, player.mp = 1, 0
        game._award_enemy_defeat(enemy)
        self.assertEqual((player.hp, player.mp), (1, 0))

    def test_multiple_level_ups_refill_to_the_final_stat_caps(self):
        game = self.game
        player = game.player
        player.hp, player.mp = 1, 0
        max_hp = player.max_hp
        with patch("main.get_enemy_loot_profile", return_value={"experience": 650, "money": 0}), \
                patch("main.roll_enemy_loot", return_value=[]):
            game._award_enemy_defeat(game.enemies[0])
        self.assertEqual((player.level, player.xp), (4, 50))
        self.assertEqual(player.max_hp, max_hp + 36)
        self.assertEqual((player.hp, player.mp), (player.max_hp, player.max_mp))

    def test_kill_without_level_up_does_not_refill_health_or_mana(self):
        game = self.game
        player = game.player
        player.hp, player.mp = 1, 0
        with patch("main.roll_enemy_loot", return_value=[]):
            game._award_enemy_defeat(game.enemies[0])
        self.assertEqual(player.level, 1)
        self.assertEqual(player.hp, 1)
        self.assertEqual(player.mp, 5)  # Existing per-kill mana recovery only.

    def test_held_down_picks_up_and_equips_independent_source_rolls(self):
        game = self.game
        game.enemies = []
        first = self.spawn_at_player()
        self.tick(4)
        self.assertIn(first, game.world_loot.items)
        self.tick(4, {pygame.K_s: True})
        self.assertEqual(game.world_loot.items, [])
        first_id = first.item_id
        self.assertEqual(game.inventory.get_count(first_id), 1)
        # Different stats on another instance of the same source item must
        # neither overwrite nor stack the first weapon.
        second_payload = copy.deepcopy(self.gear)
        second_payload["rolled_stats"]["attack"] += 13
        second = self.spawn_at_player(second_payload)
        self.tick(4, {pygame.K_DOWN: True})
        self.assertNotEqual(first_id, second.item_id)
        self.assertEqual(EQUIPMENT_DEFS[second.item_id].attack, EQUIPMENT_DEFS[first_id].attack + 13)
        equipment = game.inventory.equipment
        other_attack = equipment.stat_bonuses()["attack"] - EQUIPMENT_DEFS[equipment.active_weapon_id].attack
        index = game.inventory.equipment.bag_slots.index(second.item_id)
        result = game.inventory.equipment_action("equip", index, game.player)
        self.assertTrue(result.ok)
        self.assertEqual(game.inventory.equipment.active_weapon_id, second.item_id)
        self.assertEqual(game.player.attack_power, 17 + other_attack + second_payload["rolled_stats"]["attack"])
        game.inventory.switch_weapon(game.player)
        self.assertEqual(game.inventory.get_count(second.item_id), 1)
        self.assertNotEqual(game.inventory.equipment.active_weapon_id, second.item_id)

    def test_full_equipment_bag_leaves_roll_on_ground_until_cell_is_free(self):
        game = self.game
        game.enemies = []
        game.inventory.equipment.bag_slots[:] = ["weapon_blue1"] * 24
        drop = self.spawn_at_player()
        self.tick(6, {pygame.K_s: True})
        self.assertEqual(game.world_loot.items, [drop])
        self.assertNotIn(drop.item_id, ITEM_CATALOG)
        self.assertEqual(game._hud_toast_msg, "背包已满")
        game.inventory.equipment.bag_slots[7] = None
        self.tick(4, {pygame.K_s: True})
        self.assertEqual(game.world_loot.items, [])
        self.assertEqual(game.inventory.equipment.bag_slots[7], drop.item_id)

    def test_source_material_pile_limits_and_category_capacity(self):
        inventory = InventoryState()
        material = create_loot_item(63102, random.Random(1))
        self.assertTrue(material["stackable"])
        self.assertEqual(inventory.add_loot(material), 1)
        first_id = next(iter(inventory.loot_records))
        self.assertEqual(inventory.add_loot(material), 1)
        self.assertEqual(inventory.get_count(first_id), 2)
        inventory.extra_counts[first_id] = material["stack_limit"]
        self.assertEqual(inventory.add_loot(material), 1)
        self.assertEqual(len(inventory.loot_records), 2)
        second_id = next(iid for iid in inventory.loot_records if iid != first_id)
        # Fill independent source piles, leaving the second one non-full:
        # obj.as still requires a free category cell before it permits pickup.
        while len(inventory.items_for_tab(3)) < 24:
            new_id = inventory.register_loot(material)
            inventory.extra_counts[new_id] = material["stack_limit"]
        self.assertEqual(inventory.add_loot(material), 0)
        self.assertEqual(inventory.get_count(second_id), 1)

    def test_pause_and_bag_freeze_drops_and_room_change_keeps_collected_gear(self):
        game = self.game
        game.enemies = []
        collected = self.spawn_at_player()
        self.tick(4, {pygame.K_s: True})
        falling = game.world_loot.spawn({**self.gear, "item_id": "uncollected"}, 800, 100, 1600)
        for state, bag_open in (("PAUSED", False), ("PLAYING", True)):
            game.game_state = state
            game.bag_modal.is_open = bag_open
            self.tick(60, {pygame.K_s: True})
            self.assertEqual(falling.y, 100)
        game.game_state = "PLAYING"
        game.bag_modal.is_open = False
        game.spawn_wave()
        self.assertEqual(game.world_loot.items, [])
        self.assertEqual(game.inventory.get_count(collected.item_id), 1)
        game.enter_lobby()
        self.assertEqual(game.inventory.get_count(collected.item_id), 1)
        game.start_level(7)
        self.assertEqual(game.inventory.get_count(collected.item_id), 1)

    def test_scripted_expiration_and_tutorial_never_roll_normal_drops(self):
        game = self.game
        bird = MigratedEnemy(500, monster_id=22)
        bird.hp = 0
        bird.reward_eligible = False
        money, kills, xp = game.inventory.gold, game.total_kills, game.player.xp
        with patch("main.roll_enemy_loot") as roll:
            game._award_enemy_defeat(bird)
            self.assertFalse(roll.called)
        self.assertEqual((game.inventory.gold, game.total_kills, game.player.xp), (money, kills, xp))
        game.current_level = 888
        with patch("main.roll_enemy_loot") as roll:
            game._award_enemy_defeat(game.enemies[0])
            self.assertFalse(roll.called)
        self.assertEqual(game.inventory.gold, money)


if __name__ == "__main__":
    unittest.main()
