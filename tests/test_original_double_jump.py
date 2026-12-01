"""Source d1 default, runPower replacement, collision and NewMC rendering."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from main import GROUND_Y, MOVEMENT_FPS, Platform, Player, original_run_power_steps
from player_effects import PlayerEffects, double_jump_manifest


class Keys(dict):
    def __getitem__(self, key):
        return bool(self.get(key, False))


class OriginalDoubleJumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def advance(self, player, duration, fps=60, platforms=None):
        while duration > 1e-10:
            dt = min(duration, 1 / fps)
            player.update(dt, Keys(), platforms=platforms)
            duration -= dt

    def test_new_player_has_original_level_one_d1_and_one_air_jump(self):
        player = Player()
        self.assertEqual(player.max_jumps, 2)
        self.assertTrue(player.jump(Keys()))
        self.assertEqual(player.effects.items, [])
        self.advance(player, 3 / 27)
        origin = player.rect.midbottom
        self.assertTrue(player.jump(Keys()))
        self.assertEqual(player.jump_count, 2)
        self.assertEqual(len(player.effects.items), 1)
        effect = player.effects.items[0]
        self.assertEqual((effect.x, effect.y), origin)
        self.assertFalse(player.jump(Keys()))
        self.advance(player, 1 / 27)
        self.assertEqual((effect.x, effect.y), origin)
        self.assertLess(player.rect.bottom, effect.y)

    def test_second_jump_cancels_fall_and_restarts_original_arc_at_each_fps(self):
        for fps in (27, 60, 144):
            with self.subTest(fps=fps):
                player = Player()
                player.jump(Keys())
                self.advance(player, 10 / 27, fps)
                self.assertGreater(player.vy, 0)
                y = player.y
                player.jump(Keys())
                self.advance(player, 8 / 27, fps)
                self.assertEqual(y - player.y, 141)
                self.assertEqual(player.jump_count, 2)

    def test_jump_and_skill_motion_are_summed_before_integer_move_and_gravity(self):
        player = Player()
        player.jump(Keys())
        player.attack_motion_steps = [(0, -0.9)]
        y = player.y
        source_jump = original_run_power_steps(0, 145, 8)[0][1]
        player.update(1 / MOVEMENT_FPS, Keys())
        self.assertEqual(player.y - y, int(source_jump - 0.9))
        self.assertEqual(player.gravity_num, 0)
        # A later jump replaces only the earlier jump path, not remaining
        # motion supplied by a skill or enemy knockback.
        player.attack_motion_steps = [(0, 10)]
        player.attack_motion_index = 0
        player.jump(Keys())
        y = player.y
        player.update(1 / MOVEMENT_FPS, Keys())
        self.assertEqual(player.y - y, int(source_jump + 10))
        self.assertEqual(player.gravity_num, 0)

    def test_held_down_on_ledge_does_not_replace_jump_with_prototype_drop(self):
        player = Player()
        ledge = Platform(pygame.Rect(50, 400, 350, 12), is_one_way=True)
        floor = Platform(pygame.Rect(0, GROUND_Y, 1600, 100), is_one_way=False)
        player.y = ledge.rect.top - player.rect.height
        player.rect.y = round(player.y)
        player.current_platform = ledge
        self.assertTrue(player.jump(Keys({pygame.K_s: True})))
        self.assertEqual(player.drop_through_timer, 0)
        player.update(1 / 27, Keys(), platforms=[ledge, floor])
        self.assertEqual(player.rect.bottom, ledge.rect.top - 27)

    def test_solid_ceiling_blocks_source_head_point_but_one_way_does_not(self):
        for one_way in (False, True):
            player = Player()
            ceiling = Platform(pygame.Rect(50, 300, 350, 20), is_one_way=one_way)
            floor = Platform(pygame.Rect(0, GROUND_Y, 1600, 100), is_one_way=False)
            player.jump(Keys())
            self.advance(player, 8 / 27, platforms=[ceiling, floor])
            if one_way:
                self.assertEqual(player.rect.bottom, GROUND_Y - 141)
            else:
                self.assertEqual(player.rect.bottom, ceiling.rect.bottom - 1 + 100)

    def test_walking_off_ledge_preserves_source_jump_counter_until_jump(self):
        player = Player()
        player.x = 360
        player.y = 350 - player.rect.height
        player.rect.topleft = round(player.x), round(player.y)
        ledge = Platform(pygame.Rect(50, 350, 200, 12), is_one_way=True)
        floor = Platform(pygame.Rect(0, GROUND_Y, 1600, 100), is_one_way=False)
        player.current_platform = ledge
        player.update(1 / 27, Keys(), platforms=[ledge, floor])
        self.assertFalse(player.on_ground)
        self.assertEqual(player.jump_count, 0)
        self.assertTrue(player.jump(Keys()))
        self.assertEqual(player.jump_count, 1)
        self.assertEqual(player.effects.items, [])

    def test_attack_buffers_one_jump_without_emitting_effect_before_unlock(self):
        player = Player()
        player.jump(Keys())
        self.advance(player, 3 / 27)
        player.attack(Keys())
        self.assertFalse(player.jump(Keys()))
        self.assertFalse(player.jump(Keys()))
        self.assertEqual(player.effects.items, [])
        self.assertEqual(player.jump_count, 1)
        self.advance(player, 0.28)
        self.assertEqual(player.jump_count, 2)
        self.assertEqual(len(player.effects.items), 1)

    def test_hit_does_not_refill_air_jump_and_reset_clears_effect(self):
        player = Player()
        player.jump(Keys())
        self.advance(player, 2 / 27)
        player.jump(Keys())
        player.take_hit(1, player.rect.centerx + 100)
        self.assertEqual(player.jump_count, 2)
        self.assertFalse(player.jump(Keys()))
        player.reset_state()
        self.assertEqual(player.effects.items, [])
        self.assertEqual(player.jump_count, 0)
        player.hp = 0
        self.assertFalse(player.jump(Keys()))

    def test_burst_is_fixed_world_root_and_finishes_at_source_frame_six(self):
        for fps in (27, 60, 144):
            effect = PlayerEffects()
            effect.double_jump(300, 250)
            remaining = 4 / 27
            while remaining > 1e-10:
                dt = min(remaining, 1 / fps)
                effect.update(dt)
                remaining -= dt
            self.assertEqual(effect.items[0].frame, 5)
            effect.update(1 / 27)
            self.assertEqual(effect.items, [])
        manifest = double_jump_manifest()
        self.assertEqual((manifest["symbol_id"], manifest["frame_count"], manifest["blend_mode"]), (1476, 6, "screen"))

    def test_screen_blend_keeps_background_visible_at_native_and_double_size(self):
        effect = PlayerEffects()
        effect.double_jump(300, 250)
        for scale in (1, 2):
            background = (100, 70, 40)
            canvas = pygame.Surface((int(500 * scale), int(400 * scale)))
            canvas.fill(background)
            effect.draw(canvas, camera=100, scale=scale)
            # SCREEN can brighten the background but cannot introduce the
            # raw export's black rectangle or darken any channel.
            pixels = pygame.surfarray.array3d(canvas)
            self.assertTrue(all(pixels[:, :, i].min() >= background[i] for i in range(3)))
            self.assertGreater(int(pixels[:, :, 2].max()), 240)
            self.assertEqual(tuple(canvas.get_at((0, 0)))[:3], background)


if __name__ == "__main__":
    unittest.main()
