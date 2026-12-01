"""Exercise the original volcano maps through the actual battle scene."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from levels import VOLCANO_MAPS
from main import Game
from monster_system import Platform
from volcano_hazards import FireTotem


class HeldKeys(dict):
    def __getitem__(self, key):
        return bool(self.get(key, False))


class VolcanoStageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game.start_level(7, difficulty="普通")
        self.game.player.invincible = 1000

    def tick(self, count=1, fps=60):
        with patch("pygame.key.get_pressed", return_value=HeldKeys()):
            for _ in range(count):
                self.game.update(1 / fps)

    def test_initial_empty_spawn_delay_does_not_open_portal(self):
        self.tick(239)
        self.assertFalse(self.game.door_active)
        self.assertEqual(self.game.enemies, [])
        self.tick()
        self.assertEqual(len(self.game.enemies), 5)
        self.assertTrue(all(enemy.monster_id in (20, 21, 22) for enemy in self.game.enemies))
        self.assertFalse(self.game.door_active)

    def test_all_submaps_keep_native_width_and_source_collision(self):
        game = self.game
        for wave in range(1, 6):
            game.wave = wave
            platforms = game.get_stage_platforms()
            self.assertIs(platforms, game.get_stage_platforms())
            self.assertEqual(game.get_world_width(), 1600)
            self.assertEqual(len(platforms), 1)
            self.assertFalse(platforms[0].is_one_way)
            points = VOLCANO_MAPS[str(wave)]["platforms"][0]["slope_points"]
            reference = Platform(platforms[0].rect, slope_points=points)
            for x in (-20, 0, 140.3, 399.7, 810.1, 1499.8, 1600, 1620):
                self.assertAlmostEqual(platforms[0].surface_y(x), reference.surface_y(x))

    def test_door_advances_each_submap_and_repositions_on_its_ground(self):
        game = self.game
        old_projectiles = game.volcano_projectiles
        old_hazards = game.volcano_hazards
        for submap in range(2, 6):
            _, (door_x, _) = game.get_current_door_info()
            game.player.rect.centerx = round(door_x)
            game.door_active = True
            self.assertTrue(game._enter_active_door())
            self.assertEqual(game.wave, submap)
            self.assertEqual(game.get_active_sub_map(), submap)
            self.assertFalse(game.door_active)
            self.assertEqual(game.player.x, 140)
            self.assertAlmostEqual(game.player.rect.bottom,
                                   game.get_stage_surface_y(game.player.rect.centerx), delta=1)
            self.assertIsNot(game.volcano_projectiles, old_projectiles)
            self.assertIsNot(game.volcano_hazards, old_hazards)
            self.assertEqual(game.volcano_hazards.effects, [])
            old_projectiles = game.volcano_projectiles
            old_hazards = game.volcano_hazards
        self.assertEqual(game.get_current_door_info()[0], "回村")

    def test_final_boss_death_opens_portal_while_adds_remain(self):
        game = self.game
        game.wave = 4
        game.spawn_wave()
        self.tick(240)
        boss = next(enemy for enemy in game.enemies if enemy.monster_id == 23)
        self.assertEqual(boss.name, "熔岩魔")
        self.assertFalse(game.door_active)
        self.assertTrue(any(enemy.monster_id != 23 and enemy.hp > 0 for enemy in game.enemies))
        boss.hp = 0
        self.tick()
        self.assertTrue(game.door_active)
        self.assertTrue(game.volcano_encounter.won)

    def test_pause_and_inventory_stop_encounter_clock(self):
        game = self.game
        self.tick(30)
        ticks = game.volcano_encounter.ticks
        game.game_state = "PAUSED"
        self.tick(90)
        self.assertEqual(game.volcano_encounter.ticks, ticks)
        game.game_state = "PLAYING"
        game.bag_modal.is_open = True
        self.tick(90)
        self.assertEqual(game.volcano_encounter.ticks, ticks)
        game.bag_modal.is_open = False
        self.tick(30)
        self.assertGreater(game.volcano_encounter.ticks, ticks)

    def test_town_and_other_stages_clear_volcano_state(self):
        game = self.game
        game.enter_lobby()
        self.assertIsNone(game.volcano_encounter)
        self.assertIsNone(game.volcano_projectiles)
        self.assertIsNone(game.volcano_hazards)
        game.start_level(1)
        self.assertIsNone(game.volcano_encounter)
        self.assertIsNone(game.volcano_projectiles)
        self.assertGreater(len(game.enemies), 0)
        self.assertEqual(game.get_stage_wave_count(), 5)
        game.start_level(2)
        self.assertEqual(game.get_stage_wave_count(), 3)

    def put_ground_fire_at_player(self, damage=10):
        player = self.game.player
        player.defense = 0
        player.magic_resist = 0
        self.game.volcano_hazards.effects = [FireTotem(player.rect.centerx, damage, 1000,
                                                     elapsed=33 / 27)]

    def test_ground_fire_applies_damage_feedback_and_releases_controls(self):
        game = self.game
        game.player.invincible = 0
        before_hp = game.player.hp
        game.combo_count = 5
        self.put_ground_fire_at_player()
        self.tick()
        self.assertEqual(game.player.hp, before_hp - 10)
        self.assertEqual(game.stage_hits_taken, 1)
        self.assertEqual(game.combo_count, 0)
        self.assertEqual(len(game.damage_popups), 1)
        self.tick(120)
        self.assertTrue(game.player.on_ground)
        self.assertFalse(game.player.is_attack_locked())
        before_x = game.player.x
        with patch("pygame.key.get_pressed", return_value=HeldKeys({pygame.K_d: True})):
            for _ in range(12):
                game.update(1 / 60)
        self.assertGreater(game.player.x, before_x)

    def test_ground_fire_is_paused_with_game_and_bag(self):
        game = self.game
        game.player.invincible = 0
        before_hp = game.player.hp
        self.put_ground_fire_at_player()
        effect = game.volcano_hazards.effects[0]
        elapsed = effect.elapsed
        game.game_state = "PAUSED"
        self.tick(60)
        game.game_state = "PLAYING"
        game.bag_modal.is_open = True
        self.tick(60)
        self.assertEqual(effect.elapsed, elapsed)
        self.assertEqual(game.player.hp, before_hp)
        game.bag_modal.is_open = False
        self.tick()
        self.assertEqual(game.player.hp, before_hp - 10)

    def test_lethal_fire_enters_game_over_before_portal_can_open(self):
        game = self.game
        game.player.invincible = 0
        game.volcano_encounter.remaining = 0
        self.put_ground_fire_at_player(damage=game.player.hp + 1)
        self.tick()
        self.assertEqual(game.player.hp, 0)
        self.assertEqual(game.game_state, "GAME_OVER")
        self.assertFalse(game.door_active)

    def test_jumped_player_does_not_touch_ground_flame(self):
        game = self.game
        game.player.invincible = 0
        before_hp = game.player.hp
        self.put_ground_fire_at_player()
        game.player.y = 300 - game.player.rect.height
        game.player.rect.y = round(game.player.y)
        game.player.on_ground = False
        game.player.current_platform = None
        game.player.vy = 0
        self.tick(5)
        self.assertEqual(game.player.hp, before_hp)


if __name__ == "__main__":
    unittest.main()
