"""Volcano difficulty stats, original sprite timing and independent Fly clips."""

import json
import random
from pathlib import Path
import unittest
from unittest.mock import patch

import pygame

from monster_system import MigratedEnemy, Platform, source_enemy_damage
from volcano_projectiles import VolcanoProjectile, VolcanoProjectiles
from volcano_hazards import VolcanoHazards


ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "python_assets/volcano/encounters.json").read_text(encoding="utf-8"))


class Target:
    def __init__(self, x=500, y=520):
        self.rect = pygame.Rect(x - 20, y - 76, 40, 76)
        self.hp = 1000.0

    def hitbox(self):
        return self.rect

    def take_hit(self, amount, source_x):
        self.hp -= amount


def enemy(monster_id, difficulty=1, **kwargs):
    profile = DATA["difficulties"][str(difficulty)]["monsters"][str(monster_id)]
    return MigratedEnemy(200, kind=2 if monster_id == 23 else 0, name=profile["name"],
                         monster_id=monster_id, source_profile=profile, **kwargs)


class VolcanoMonsterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    def test_profiles_keep_difficulty_hp_and_original_27hz_intervals(self):
        ordinary = enemy(20)
        hard = enemy(20, 2)
        self.assertEqual(ordinary.hp, 2000)
        self.assertNotEqual(ordinary.hp, hard.hp)
        self.assertEqual(ordinary.speed, 6 * 27)
        self.assertEqual(ordinary.attack_intervals, [162 / 27])
        self.assertAlmostEqual(ordinary.attack_damage, int(77) * 0.9)
        boss = enemy(23)
        self.assertEqual(boss.hp, 15000)
        self.assertEqual(boss.attack_intervals, [4, 12, 16])
        self.assertEqual(boss.visual.anim_fps, 27)

    def test_original_body_timelines_and_direct_attack_boxes(self):
        dinosaur = enemy(20)
        self.assertEqual(len(dinosaur.visual.sprites), 102)
        dinosaur.attack_frame = 34
        self.assertIsNone(dinosaur.attack_hitbox())
        dinosaur.attack_frame = 50
        self.assertEqual(dinosaur.attack_hitbox().size, (148, 158))
        self.assertEqual(enemy(23).hitbox().size, (188, 158))
        self.assertEqual(len(enemy(23).visual.sprites), 182)

    def test_firebird_keeps_source_flight_instead_of_snapping_to_floor(self):
        bird = enemy(22, ground_y=380)
        self.assertEqual(bird.source_profile["hp"], 0.7)
        self.assertEqual(bird.hp, 1)
        ground = Platform(pygame.Rect(0, 520, 1600, 120), is_one_way=False)
        target = Target(1000)
        for _ in range(10):
            bird.update(1 / 27, target, [ground])
        self.assertLess(bird.rect.bottom, 380)
        self.assertFalse(bird.airborne)
        self.assertIsNone(bird.current_platform)

    def test_attack_serial_starts_once_and_original_cooldown_is_per_attack(self):
        boss = enemy(23, ground_y=520)
        boss.attack_cooldowns = [0, 10, 10]
        target = Target(boss.rect.centerx + 100)
        with patch("monster_system.random.randrange", return_value=0):
            boss.update(1 / 27, target)
        self.assertEqual(boss.attack_serial, 1)
        self.assertEqual(boss.state, "攻击1")
        boss.update(1 / 27, target)
        self.assertEqual(boss.attack_serial, 1)
        boss.attack_frame = None
        boss.attack_cd = 0
        boss.attack_cooldowns = [10, 10, 10]
        boss.update(1 / 27, target)
        self.assertEqual(boss.attack_serial, 1)

    def test_initial_attack_cooldown_uses_original_random_elapsed_frames(self):
        with patch("monster_system.random.random", return_value=0.5):
            dinosaur = enemy(20)
            boss = enemy(23)
        self.assertEqual(dinosaur.attack_cooldowns, [3])
        self.assertEqual(boss.attack_cooldowns, [2, 6, 8])

    def test_source_damage_divides_defense_only_and_preserves_int_rounding(self):
        target = Target()
        target.defense = 40
        target.magic_resist = 20
        self.assertEqual(source_enemy_damage(100, target, 4, 20, random_value=0.5), 93)
        target.defense = 2000
        self.assertEqual(source_enemy_damage(100, target, 4, 20, random_value=0.5), 3)

    def test_dinosaur_spray_has_four_independent_hit_instances(self):
        dinosaur = enemy(20)
        for first, second in ((50, 52), (54, 56), (58, 60), (62, 65)):
            dinosaur.attack_frame = first
            self.assertIsNotNone(dinosaur.attack_hitbox())
            self.assertFalse(dinosaur.attack_did_hit)
            dinosaur.attack_did_hit = True
            dinosaur.attack_frame = second
            dinosaur.attack_hitbox()
            self.assertTrue(dinosaur.attack_did_hit)

    def test_fireball_spawn_is_not_duplicated_and_reused_attack_can_spawn_again(self):
        dinosaur = enemy(21)
        manager = VolcanoProjectiles()
        target = Target()
        dinosaur.state = "攻击1"
        dinosaur.attack_serial = 1
        dinosaur.attack_frame = 62
        manager.update(0, target, [dinosaur])
        self.assertEqual(manager.items, [])
        dinosaur.attack_frame = 63
        manager.update(0, target, [dinosaur])
        self.assertEqual(len(manager.items), 1)
        manager.update(0, target, [dinosaur])
        self.assertEqual(len(manager.items), 1)
        dinosaur.attack_serial = 2
        manager.update(0, target, [dinosaur])
        self.assertEqual(len(manager.items), 2)

    def test_boss_attack_two_spawns_three_targeted_columns_without_attack_one(self):
        boss = enemy(23, ground_y=520)
        boss.state = "攻击2"
        boss.current_attack_index = 1
        boss.attack_serial = 1
        boss.attack_frame = 88
        manager = VolcanoProjectiles()
        target = Target()
        manager.update(0, target, [boss])
        self.assertEqual(len(manager.items), 1)
        self.assertEqual(manager.items[0].x, target.rect.centerx)
        target.rect.x += 100
        boss.attack_frame = 98
        manager.update(0, target, [boss])
        self.assertEqual(len(manager.items), 3)
        self.assertEqual(manager.items[-1].x, target.rect.centerx)
        self.assertEqual(manager.items[0].hit_count, 3)
        self.assertAlmostEqual(manager.items[0].damage, boss.attack_damage)

    def test_fireball_moves_at_source_speed_and_hits_once(self):
        dinosaur = enemy(21, ground_y=520)
        dinosaur.facing = 1
        spec = {"key": "volcano_fireball", "offset": [-77.8, -55.7]}
        target = Target(390)
        projectile = VolcanoProjectile(dinosaur, spec, target)
        initial_x = projectile.x
        events = projectile.update(1 / 27, target, [])
        self.assertEqual(projectile.x, initial_x + 8)
        with patch("monster_system.random.random", return_value=0):
            for _ in range(30):
                events.extend(projectile.update(1 / 27, target, []))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0], source_enemy_damage(int(347) * 0.8, target, random_value=0))
        self.assertTrue(projectile.removed)

    def test_ground_collision_skips_player_hit_on_the_same_tick(self):
        dinosaur = enemy(21, ground_y=520)
        dinosaur.facing = 1
        target = Target(230)
        projectile = VolcanoProjectile(dinosaur, {"key": "volcano_fireball", "offset": [0, 0]}, target)
        ground = Platform(pygame.Rect(0, 500, 1600, 120), is_one_way=False)
        self.assertEqual(projectile.update(1 / 27, target, [ground]), [])
        self.assertEqual(projectile.life, 0)
        self.assertEqual(target.hp, 1000)

    def test_invincible_target_consumes_fly_contact_without_retry(self):
        class InvincibleTarget(Target):
            invincible = True

            def take_hit(self, amount, source_x):
                if not self.invincible:
                    super().take_hit(amount, source_x)

        dinosaur = enemy(21, ground_y=520)
        dinosaur.facing = 1
        target = InvincibleTarget(240)
        projectile = VolcanoProjectile(dinosaur, {"key": "volcano_fireball", "offset": [0, -40]}, target)
        self.assertEqual(projectile.update(1 / 27, target, []), [])
        self.assertTrue(projectile.did_hit)
        self.assertEqual(projectile.life, 0)
        target.invincible = False
        self.assertEqual(projectile.update(10 / 27, target, []), [])
        self.assertEqual(target.hp, 1000)

    def test_firebird_source_charge_only_moves_down_even_if_target_is_above(self):
        bird = enemy(22, ground_y=380)
        target = Target(500, 200)
        projectile = VolcanoProjectile(bird, {"key": "volcano_fire_charge", "offset": [0, 0]}, target)
        self.assertEqual(projectile.speed_y, 10)
        projectile.update(1 / 27, target, [])
        self.assertEqual(projectile.y, 390)

    def test_boss_naturally_casts_ten_fire_totems_during_combat(self):
        rng = random.Random(7007)
        target = Target(500)
        target.hp = 1_000_000
        ground = Platform(pygame.Rect(0, 520, 1600, 120), is_one_way=False)
        with (patch("monster_system.random.random", side_effect=rng.random),
              patch("monster_system.random.randrange", side_effect=rng.randrange)):
            boss = enemy(23, ground_y=520)
            hazards = VolcanoHazards(rng=random.Random(7))
            serial = 0
            attacks = []
            maximum_fire_count = 0
            for _ in range(40 * 60):
                boss.update(1 / 60, target, [ground])
                hazards.update(1 / 60, target, [boss])
                maximum_fire_count = max(maximum_fire_count, len(hazards.effects))
                if boss.attack_serial != serial:
                    attacks.append(boss.state)
                    serial = boss.attack_serial
        self.assertIn("攻击1", attacks)
        self.assertIn("攻击2", attacks)
        self.assertGreaterEqual(attacks.count("攻击3"), 2)
        self.assertEqual(maximum_fire_count, 10)

    def test_projectile_clock_does_not_depend_on_render_fps(self):
        positions = []
        for fps in (27, 60, 144):
            dinosaur = enemy(21, ground_y=520)
            target = Target(1500)
            projectile = VolcanoProjectile(dinosaur, {"key": "volcano_fireball", "offset": [0, 0]}, target)
            for _ in range(fps):
                projectile.update(1 / fps, target, [])
            positions.append((projectile.x, projectile.frame, projectile.remaining_ticks))
        self.assertEqual(positions[0], positions[1])
        self.assertEqual(positions[0], positions[2])


if __name__ == "__main__":
    unittest.main()
