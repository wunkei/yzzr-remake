"""Source offscreen spawns must land on Map7's hidden edge collision."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from monster_system import MigratedEnemy, Platform
from volcano_stage import VolcanoEncounter, sampled_ground_surface


ROOT = Path(__file__).resolve().parents[1]


class EnemyWorldEdgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)
        cls.maps = json.loads((ROOT / "python_assets/volcano/maps.json").read_text(encoding="utf-8"))["submaps"]
        cls.profiles = VolcanoEncounter(1).profiles

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def platforms(self, submap):
        return [Platform(pygame.Rect(row["rect"]), is_one_way=False,
                         slope_points=row["slope_points"],
                         surface_fn=sampled_ground_surface(row["slope_points"]))
                for row in self.maps[str(submap)]["platforms"]]

    def spawn(self, root_x, monster_id=20, feet=380):
        profile = self.profiles[str(monster_id)]
        enemy = MigratedEnemy(root_x, monster_id=monster_id, name=profile["name"],
                              source_profile=profile, ground_y=feet)
        enemy.x = root_x - enemy.w / 2
        enemy.rect.x = round(enemy.x)
        enemy.airborne = profile["gravity_per_tick"] > 0
        enemy.attack_cooldowns = [1000] * len(enemy.attack_cooldowns)
        enemy.attack_cd = 1000
        return enemy

    def test_source_spawn_offsets_land_on_all_five_hidden_map_edges(self):
        for submap in range(1, 6):
            platforms = self.platforms(submap)
            for camera in (0, 330, 660):
                target = SimpleNamespace(rect=pygame.Rect(camera + 450, 418, 40, 76))
                for branch in (0, 1):
                    with patch("volcano_stage.random.randrange", return_value=branch):
                        spawn_x = VolcanoEncounter(submap)._where(camera)
                    self.assertEqual(spawn_x, camera + (-200 if branch == 0 else 1140))
                    for fps in (27, 60, 144):
                        with self.subTest(submap=submap, camera=camera, side=branch, fps=fps):
                            enemy = self.spawn(spawn_x)
                            max_bottom = enemy.rect.bottom
                            for _ in range(fps * 4):
                                enemy.update(1 / fps, target, platforms, world_width=1600)
                                max_bottom = max(max_bottom, enemy.rect.bottom)
                            self.assertLess(max_bottom, 510)
                            self.assertFalse(enemy.airborne)
                            self.assertIsNotNone(enemy.current_platform)
                            self.assertAlmostEqual(enemy.rect.bottom,
                                                   platforms[0].surface_y(enemy.rect.centerx), delta=1)
                            self.assertTrue(0 < enemy.rect.centerx < 1600)

    def test_source_root_bounds_stop_knockback_on_hidden_ground(self):
        platforms = self.platforms(1)
        target = SimpleNamespace(rect=pygame.Rect(780, 418, 40, 76))
        for direction, spawn_x, expected in ((-1, 10, -200), (1, 1590, 1800)):
            with self.subTest(direction=direction):
                enemy = self.spawn(spawn_x, feet=platforms[0].surface_y(spawn_x))
                enemy.airborne = False
                enemy.current_platform = platforms[0]
                enemy.take_hit(1, 800, knockback=3000, launch_speed=0,
                               stun_duration=0.3, motion_duration=1, attacker_facing=direction)
                enemy.update(1 / 27, target, platforms, world_width=1600)
                self.assertEqual(enemy.rect.centerx, expected)
                self.assertFalse(enemy.airborne)
                for _ in range(90):
                    enemy.update(1 / 60, target, platforms, world_width=1600)
                    self.assertLess(enemy.rect.bottom, 510)
                self.assertTrue(-200 <= enemy.rect.centerx <= 1800)
                self.assertIsNotNone(enemy.current_platform)

    def test_out_of_bounds_actor_is_clamped_before_landing_checks(self):
        platforms = self.platforms(2)
        target = SimpleNamespace(rect=pygame.Rect(780, 418, 40, 76))
        for spawn_x, expected in ((-900, -200), (2500, 1800)):
            with self.subTest(root_x=spawn_x):
                enemy = self.spawn(spawn_x)
                enemy.update(1 / 60, target, platforms, world_width=1600)
                self.assertEqual(enemy.rect.centerx, expected)
                for _ in range(60):
                    enemy.update(1 / 60, target, platforms, world_width=1600)
                self.assertFalse(enemy.airborne)
                self.assertLess(enemy.rect.bottom, 510)

    def test_flying_enemy_keeps_height_while_obeying_horizontal_root_bounds(self):
        platforms = self.platforms(1)
        enemy = self.spawn(2500, monster_id=22)
        target = SimpleNamespace(rect=pygame.Rect(1780, 304, 40, 76))
        enemy.update(1 / 60, target, platforms, world_width=1600)
        self.assertEqual(enemy.rect.centerx, 1800)
        self.assertEqual(enemy.rect.bottom, 380)
        self.assertFalse(enemy.airborne)
        self.assertIsNone(enemy.current_platform)

    def test_firebird_timeout_is_not_a_rewarded_kill(self):
        platforms = self.platforms(1)
        target = SimpleNamespace(rect=pygame.Rect(780, 418, 40, 76))
        expired = self.spawn(900, monster_id=22)
        expired.firebird_attack_time = 1.49
        expired.update(1 / 27, target, platforms, world_width=1600)
        self.assertEqual(expired.hp, 0)
        self.assertTrue(expired.is_dead)
        self.assertFalse(expired.reward_eligible)
        killed = self.spawn(900, monster_id=22)
        killed.take_hit(killed.hp, target.rect.centerx)
        self.assertTrue(killed.is_dead)
        self.assertTrue(killed.reward_eligible)


if __name__ == "__main__":
    unittest.main()
