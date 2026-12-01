"""Original Player/BasicKey motion, input edges and action completion."""

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from main import GROUND_Y, MOVEMENT_FPS, Platform, Player


class Keys(dict):
    def __getitem__(self, key):
        return self.get(key, False)


class ActionVisual:
    FPS = 30
    available = True

    def __init__(self):
        self.actions = {"技能2": (360, 399), "跳": (30, 33)}
        self.action = "站"
        self.one_shot = False
        self.frame = 25

    def play(self, action, loop=False, force=False):
        self.action = action
        self.frame = self.actions.get(action, (1, 1))[0]
        self.one_shot = not loop

    def request(self, action):
        self.desired_action = action

    def update(self, _dt):
        pass


class OriginalMovementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def advance(self, player, seconds, fps=60, keys=None, platforms=None):
        remaining = seconds
        while remaining > 1e-10:
            dt = min(remaining, 1.0 / fps)
            player.update(dt, keys if keys is not None else Keys(), platforms=platforms)
            remaining -= dt

    def dash(self, player, key=pygame.K_d):
        player.key_down(key, 1.0)
        player.key_up(key)
        player.key_down(key, 1.2)

    def test_walk_and_run_are_independent_of_render_dt(self):
        for fps in (15, 27, 60, 144):
            for dash, distance in ((False, 162), (True, 243)):
                with self.subTest(fps=fps, dash=dash):
                    player = Player()
                    if dash:
                        self.dash(player)
                    start = player.x
                    self.advance(player, 1, fps, Keys({pygame.K_d: True}))
                    self.assertAlmostEqual(player.x - start, distance)

    def test_shift_does_not_create_a_second_running_mode(self):
        player = Player()
        start = player.x
        self.advance(player, 1, keys=Keys({pygame.K_d: True, pygame.K_LSHIFT: True}))
        self.assertEqual(player.x - start, 162)
        self.assertFalse(player.is_dashing)

    def test_render_position_moves_each_display_frame_without_changing_logic_speed(self):
        for running, speed in ((False, 162), (True, 243)):
            with self.subTest(running=running):
                player = Player()
                if running:
                    self.dash(player)
                start = player.x
                positions = []
                for _ in range(60):
                    player.update(1 / 60, Keys({pygame.K_d: True}))
                    rect = player.rect.copy()
                    positions.append(player.render_position()[0])
                    self.assertEqual(player.rect, rect)
                    self.assertLessEqual(positions[-1], player.x)
                self.assertAlmostEqual(player.x - start, speed)
                for index in range(3, len(positions)):
                    self.assertAlmostEqual(positions[index] - positions[index - 1], speed / 60)

    def test_render_jump_landing_and_wall_never_extrapolate_collision_positions(self):
        player = Player()
        floor = Platform(pygame.Rect(0, GROUND_Y, 1600, 100), is_one_way=False)
        wall = Platform(pygame.Rect(220, 200, 80, 400), is_one_way=False)
        self.dash(player)
        player.jump(Keys())
        for _ in range(90):
            player.update(1 / 60, Keys({pygame.K_d: True}), platforms=[floor, wall])
            before, after = player._render_previous_position, (player.x, player.y)
            rendered = player.render_position()
            for axis in (0, 1):
                self.assertGreaterEqual(rendered[axis], min(before[axis], after[axis]))
                self.assertLessEqual(rendered[axis], max(before[axis], after[axis]))
            self.assertLessEqual(rendered[0] + player.rect.width, wall.rect.left)
            self.assertLessEqual(rendered[1] + player.rect.height, GROUND_Y)
        self.assertTrue(player.on_ground)
        self.assertEqual(player.render_position(), (player.x, player.y))

    def test_render_position_resets_for_teleports_focus_and_reset(self):
        player = Player()
        player.update(0.05, Keys({pygame.K_d: True}))
        self.assertNotEqual(player.render_position()[0], player.x)
        player.x, player.y = 600.0, 300.0
        self.assertEqual(player.render_position(), (600.0, 300.0))
        player.reset_state(x=400)
        self.assertEqual(player.render_position(), (player.x, player.y))
        player.update(0.05, Keys({pygame.K_d: True}))
        player.clear_input()
        self.assertEqual(player.render_position(), (player.x, player.y))
        player.x, player.y = 750.0, float(GROUND_Y - player.rect.height)
        player.update(1 / 60, Keys({pygame.K_d: True}))
        self.assertGreaterEqual(player.render_position()[0], 750.0)

    def test_jump_matches_original_integer_run_power_and_fall(self):
        player = Player()
        start = player.y
        self.assertTrue(player.jump(Keys()))
        y = player.y
        for expected in (27, 25, 22, 19, 16, 13, 11, 8):
            player.update(1 / MOVEMENT_FPS, Keys())
            self.assertEqual(y - player.y, expected)
            y = player.y
        self.assertEqual(start - player.y, 141)
        for expected in (2, 4, 6):
            player.update(1 / MOVEMENT_FPS, Keys())
            self.assertEqual(player.y - y, expected)
            y = player.y

    def test_jump_arc_is_independent_of_render_dt(self):
        for fps in (15, 27, 60, 144):
            with self.subTest(fps=fps):
                player = Player()
                start = player.y
                player.jump(Keys())
                self.advance(player, 8 / MOVEMENT_FPS, fps)
                self.assertEqual(start - player.y, 141)
                self.advance(player, 3 / MOVEMENT_FPS, fps)
                self.assertEqual(start - player.y, 129)

    def test_second_jump_requires_skill_and_replaces_first_jump(self):
        player = Player()
        player.max_jumps = 1
        player.jump(Keys())
        player.update(3 / MOVEMENT_FPS, Keys())
        self.assertFalse(player.jump(Keys()))
        self.assertEqual(player.jump_count, 1)
        player.max_jumps = 2
        self.assertTrue(player.jump(Keys()))
        self.assertEqual(player.jump_count, 2)
        y = player.y
        player.update(1 / MOVEMENT_FPS, Keys())
        self.assertEqual(y - player.y, 27)
        self.assertFalse(player.jump(Keys()))

    def test_landing_and_reset_restore_jump_count_preserve_learned_skill(self):
        player = Player()
        player.max_jumps = 2
        player.jump(Keys())
        player.update(2 / MOVEMENT_FPS, Keys())
        player.jump(Keys())
        self.advance(player, 2)
        self.assertTrue(player.on_ground)
        self.assertEqual(player.rect.bottom, GROUND_Y)
        self.assertEqual(player.jump_count, 0)
        self.assertTrue(player.jump(Keys()))
        player.reset_state()
        self.assertEqual(player.jump_count, 0)
        self.assertEqual(player.max_jumps, 2)

    def test_jump_requests_wait_for_attack_and_do_not_break_skill_gravity(self):
        visual = ActionVisual()
        player = Player(visual)
        player.attack(Keys(), requested_kind="skill2")
        visual.frame = 365
        player.update(0, Keys())
        self.assertEqual(player.action_gravity, 0)
        self.assertFalse(player.jump(Keys()))
        self.assertEqual(visual.action, "技能2")
        self.assertEqual(player.jump_count, 0)
        player.update(0.2, Keys())
        self.assertEqual(visual.action, "技能2")
        visual.one_shot = False
        player.attack_lock = 0
        player.update(0, Keys())
        self.assertFalse(player.attack_active)
        self.assertEqual(player.action_gravity, 2)
        self.assertEqual(visual.action, "跳")
        self.assertEqual(player.jump_count, 1)

    def test_fallback_attack_finishes_without_a_combat_resolver(self):
        player = Player()
        self.assertTrue(player.attack(Keys()))
        player.jump(Keys())
        self.advance(player, 0.4)
        self.assertFalse(player.attack_active)
        self.assertFalse(player.is_attack_locked())
        self.assertEqual(player.jump_count, 1)

    def test_unavailable_visual_does_not_leave_an_attack_permanently_locked(self):
        visual = ActionVisual()
        visual.actions["攻击1"] = (44, 51)
        visual.available = False
        player = Player(visual)
        self.assertTrue(player.attack(Keys()))
        self.advance(player, 0.4)
        self.assertTrue(visual.one_shot)
        self.assertFalse(player.attack_active)
        self.assertFalse(player.is_attack_locked())
        self.assertTrue(player.jump(Keys()))

    def test_delayed_skill_motion_consumes_one_slice_per_logic_tick(self):
        player = Player()
        self.advance(player, 12 / MOVEMENT_FPS)
        player.active_action = "跑攻"
        player._process_action_frames(1, 1)
        self.assertEqual(len(player.attack_motion_steps), 6)
        self.assertEqual(player.attack_motion_index, 0)
        start = player.x
        player.update(0.25 / MOVEMENT_FPS, Keys())
        self.assertEqual(player.x, start)
        self.assertEqual(player.attack_motion_index, 0)
        player.update(0.75 / MOVEMENT_FPS, Keys())
        self.assertEqual(player.attack_motion_index, 1)
        self.assertAlmostEqual(player.x - start, player.attack_motion_steps[0][0])
        self.advance(player, 5 / MOVEMENT_FPS)
        self.assertEqual(player.attack_motion_index, 6)
        self.assertAlmostEqual(player.x - start, sum(x for x, _ in player.attack_motion_steps))

    def test_jump_then_down_attack_preserves_unconsumed_upward_motion(self):
        player = Player()
        self.assertTrue(player.jump(Keys()))
        self.assertTrue(player.attack(Keys({pygame.K_s: True})))
        start = player.y
        player.update(1 / 60, Keys())
        self.assertFalse(player.on_ground)
        self.assertEqual(player.jump_count, 1)
        self.assertEqual(player._jump_step_index, 0)
        player.update(1 / MOVEMENT_FPS - 1 / 60, Keys())
        self.assertEqual(start - player.y, 27)
        self.assertFalse(player.on_ground)

    def test_double_tap_needs_release_and_strict_time_window(self):
        player = Player()
        self.assertTrue(player.key_down(pygame.K_d, 0))
        self.assertFalse(player.key_down(pygame.K_d, 0.1))
        self.assertFalse(player.is_dashing)
        player.key_up(pygame.K_d)
        player.key_down(pygame.K_d, 0.3)
        self.assertFalse(player.is_dashing)
        player.key_up(pygame.K_d)
        player.key_down(pygame.K_d, 0.5)
        self.assertTrue(player.is_dashing)
        player.key_up(pygame.K_d)
        self.assertFalse(player.is_dashing)

    def test_double_tap_uses_exact_original_millisecond_boundary(self):
        for start in (0, 0.9, 2.0, 12345.678):
            for milliseconds, expected in ((299, True), (300, False), (301, False)):
                with self.subTest(start=start, milliseconds=milliseconds):
                    player = Player()
                    player.key_down(pygame.K_d, start)
                    player.key_up(pygame.K_d)
                    player.key_down(pygame.K_d, start + milliseconds / 1000)
                    self.assertEqual(player.is_dashing, expected)

    def test_repeated_double_taps_have_no_recovery_timer(self):
        player = Player()
        for index in range(8):
            player.key_down(pygame.K_d, index * 0.05)
            # BasicKey clears a successful pair: after release, a fresh pair
            # may start immediately and its second press starts running.
            self.assertEqual(player.is_dashing, index % 2 == 1)
            player.key_up(pygame.K_d)
            self.assertFalse(player.is_dashing)

    def test_any_intervening_gameplay_key_breaks_the_double_tap_pair(self):
        for intervening in (pygame.K_a, pygame.K_k, pygame.K_j):
            with self.subTest(intervening=intervening):
                player = Player()
                player.key_down(pygame.K_d, 1)
                player.key_up(pygame.K_d)
                player.key_down(intervening, 1.1)
                player.key_up(intervening)
                player.key_down(pygame.K_d, 1.2)
                self.assertFalse(player.is_dashing)

    def test_direction_priority_is_left_run_right_run_left_walk_right_walk(self):
        player = Player()
        both = Keys({pygame.K_a: True, pygame.K_d: True})
        self.assertEqual(player._movement_input(both), (-1, False))
        self.dash(player)
        self.assertEqual(player._movement_input(both), (1, True))
        self.dash(player, pygame.K_a)
        self.assertEqual(player._movement_input(both), (-1, True))

    def test_held_dash_survives_attack_and_resumes_then_release_stops_it(self):
        player = Player()
        self.dash(player)
        held = Keys({pygame.K_d: True})
        player.attack(held)
        self.assertEqual(player.last_attack_kind, "run")
        self.advance(player, 0.5, keys=held)
        self.assertFalse(player.is_attack_locked())
        self.assertTrue(player.is_dashing)
        start = player.x
        self.advance(player, 1, keys=held)
        self.assertEqual(player.x - start, 243)
        player.key_up(pygame.K_d)
        player.update(1 / MOVEMENT_FPS, Keys())
        self.assertFalse(player.is_dashing)
        self.assertEqual(player.vx, 0)

    def test_run_attack_has_original_cooldown_without_blocking_running(self):
        player = Player()
        self.dash(player)
        held = Keys({pygame.K_d: True})
        self.assertTrue(player.attack(held))
        self.assertEqual(player.skill_cooldowns["a5"], 1)
        self.advance(player, 0.5, keys=held)
        self.assertFalse(player.is_attack_locked())
        self.assertFalse(player.attack(held))
        start = player.x
        self.advance(player, 0.499, keys=held)
        self.assertGreater(player.x, start)
        self.assertTrue(player.is_dashing)
        self.assertFalse(player.attack(held))
        self.advance(player, 0.001, keys=held)
        self.assertTrue(player.attack(held))
        self.assertEqual(player.last_attack_kind, "run")

    def test_attack_uses_current_direction_input_instead_of_previous_frame_running(self):
        player = Player()
        self.dash(player)
        # An earlier empty key snapshot must not keep the next real held
        # direction from choosing a run attack.
        player.update(0, Keys())
        self.assertFalse(player.is_dashing)
        self.assertTrue(player.attack(Keys({pygame.K_d: True})))
        self.assertEqual(player.last_attack_kind, "run")

    def test_held_running_resumes_after_hit_and_continues_in_air(self):
        player = Player()
        self.dash(player)
        held = Keys({pygame.K_d: True})
        player.take_hit(1, player.rect.centerx + 100)
        self.advance(player, 0.25, keys=held)
        self.assertTrue(player.is_dashing)
        self.assertEqual(player.vx, 243)
        self.advance(player, 0.5, keys=held)
        self.assertTrue(player.jump(Keys()))
        start = player.x
        player.update(1 / MOVEMENT_FPS, held)
        self.assertEqual(player.x - start, 9)
        self.assertTrue(player.is_dashing)

    def test_air_attack_preserves_dash_speed_and_attack_facing(self):
        player = Player()
        self.dash(player)
        player.jump(Keys())
        player.facing = -1
        player.attack(Keys())
        start = player.x
        player.update(1 / MOVEMENT_FPS, Keys({pygame.K_d: True}))
        self.assertEqual(player.x - start, 9)
        self.assertEqual(player.facing, -1)
        self.assertTrue(player.is_dashing)

    def test_clear_input_clears_dash_history_and_pending_jump(self):
        player = Player()
        self.dash(player)
        player.attack(Keys())
        player.jump(Keys())
        player.clear_input()
        self.assertFalse(player.is_dashing)
        self.assertFalse(player._pending_jump)
        self.assertFalse(player._held_input_keys)
        player.key_down(pygame.K_d, 1.3)
        self.assertFalse(player.is_dashing)

    def test_run_does_not_pass_through_solid_walls_at_large_dt(self):
        player = Player()
        self.dash(player)
        floor = Platform(pygame.Rect(0, GROUND_Y, 1600, 100), is_one_way=False)
        wall = Platform(pygame.Rect(220, 200, 80, 400), is_one_way=False)
        player.update(1, Keys({pygame.K_d: True}), platforms=[floor, wall])
        self.assertEqual(player.rect.right, 220)


if __name__ == "__main__":
    unittest.main()
