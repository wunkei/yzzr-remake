"""Source-timeline checks for falling fire and its damaging floor phase."""

from pathlib import Path
import json
import random
import unittest

import pygame

from volcano_hazards import FireTotem, VolcanoHazards


class FakeVisual:
    def __init__(self):
        path = Path(__file__).resolve().parents[1] / "python_assets/volcano/enemies.json"
        self.meta = json.loads(path.read_text(encoding="utf-8"))["enemies"]["volcano_fire_totem"]


class FakePlayer:
    def __init__(self, x=500, feet=493):
        self.rect = pygame.Rect(x - 21, feet - 89, 42, 89)
        self.hp = 10000
        self.invincible = 0
        self.hit_count = 0

    def hitbox(self):
        return self.rect

    def take_hit(self, damage, source_x):
        if self.invincible > 0:
            return
        self.hp = max(0, self.hp - damage)
        self.hit_count += 1


class FakeBoss:
    monster_id = 23
    is_dead = False
    state = "攻击3"
    attack_serial = 1
    attack_damage = 748
    rect = pygame.Rect(1000, 400, 80, 100)


class VolcanoHazardTests(unittest.TestCase):
    def setUp(self):
        self.hazards = VolcanoHazards(rng=random.Random(7), visual=FakeVisual())
        self.player = FakePlayer()

    def test_source_fire_has_warning_fall_and_lingering_ground_window(self):
        effect = FireTotem(500, 748, 1040)
        self.assertIsNone(self.hazards.hitbox(effect, 19))
        self.assertLess(self.hazards.hitbox(effect, 20).bottom, 200)
        self.assertTrue(self.hazards.hitbox(effect, 34).colliderect(self.player.hitbox()))
        self.assertTrue(self.hazards.hitbox(effect, 39).colliderect(self.player.hitbox()))
        self.assertIsNone(self.hazards.hitbox(effect, 40))

    def test_plain_volcano_ground_has_no_invented_periodic_damage(self):
        for _ in range(20):
            self.assertEqual(self.hazards.update(1, self.player, []), [])
        self.assertEqual(self.player.hp, 10000)

    def test_attack_spawns_ten_source_positions_once_per_serial(self):
        boss = FakeBoss()
        self.hazards.update(0, self.player, [boss])
        self.assertEqual(len(self.hazards.effects), 10)
        self.assertTrue(all(50 <= e.x < 1550 and e.y == 520 for e in self.hazards.effects))
        self.hazards.update(0, self.player, [boss])
        self.assertEqual(len(self.hazards.effects), 10)
        boss.attack_serial += 1
        self.hazards.update(0, self.player, [boss])
        self.assertEqual(len(self.hazards.effects), 20)

    def test_ground_flame_hits_once_even_if_player_stays_inside(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, elapsed=33 / 27)]
        hits = self.hazards.update(0, self.player, [])
        self.assertEqual(len(hits), 1)
        self.assertGreaterEqual(hits[0].damage, 762)
        self.assertLessEqual(hits[0].damage, 785)
        for _ in range(5):
            self.hazards.update(1 / 27, self.player, [])
        self.assertEqual(self.player.hit_count, 1)

    def test_jumping_above_ground_flame_avoids_it(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, elapsed=33 / 27)]
        airborne = FakePlayer(feet=350)
        self.assertEqual(self.hazards.update(3 / 27, airborne, []), [])
        self.assertEqual(airborne.hp, 10000)

    def test_falling_fire_can_hit_airborne_player(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, elapsed=19 / 27)]
        airborne = FakePlayer(feet=150)
        self.assertEqual(len(self.hazards.update(0, airborne, [])), 1)

    def test_invulnerability_consumes_hit_for_that_fire(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, elapsed=33 / 27)]
        self.player.invincible = 1
        self.assertEqual(self.hazards.update(0, self.player, []), [])
        self.player.invincible = 0
        self.assertEqual(self.hazards.update(1 / 27, self.player, []), [])
        self.assertEqual(self.player.hp, 10000)

    def test_slow_frame_does_not_skip_impact_and_expired_fire_is_removed(self):
        self.hazards.effects = [FireTotem(500, 748, 1040)]
        self.assertEqual(len(self.hazards.update(2, self.player, [])), 1)
        self.assertEqual(self.hazards.effects, [])

    def test_dead_player_is_not_hit_and_clear_removes_old_room_fires(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, elapsed=33 / 27)]
        self.player.hp = 0
        self.assertEqual(self.hazards.update(0, self.player, []), [])
        self.hazards.clear()
        self.assertEqual(self.hazards.effects, [])

    def test_exported_fire_draws_at_native_and_scaled_world_position(self):
        hazards = VolcanoHazards()
        hazards.effects = [FireTotem(500, 748, 1040, elapsed=33 / 27)]
        for scale in (1, 1.5, 2):
            surface = pygame.Surface((round(800 * scale), round(600 * scale)), pygame.SRCALPHA)
            hazards.draw(surface, 100, scale)
            bounds = surface.get_bounding_rect()
            self.assertGreater(bounds.width, 0)
            self.assertLess(bounds.left, round(400 * scale))
            self.assertGreater(bounds.right, round(400 * scale))
            self.assertGreater(bounds.bottom, round(490 * scale))

    def test_fire_damage_uses_player_defense_and_magic_resistance(self):
        self.hazards.effects = [FireTotem(500, 748, 1040, magic_attack=20, elapsed=33 / 27)]
        self.player.defense = 100
        self.player.magic_resist = 50
        roll = random.Random(7).random()
        expected = int(int(648 + 748 * (roll * 3 + 2) / 100) * 1.2 / 1.5)
        hits = self.hazards.update(0, self.player, [])
        self.assertEqual(hits[0].damage, expected)


if __name__ == "__main__":
    unittest.main()
