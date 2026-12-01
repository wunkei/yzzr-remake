"""Town input and combat completion using the original animation timeline."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from main import Game, OriginalCharacterVisual
from lobby import LOBBY_GROUND_Y, LOBBY_STAGE_PORTAL_X


class HeldKeys(dict):
    def __getitem__(self, key):
        return bool(self.get(key, False))


class TownCombatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.game = Game()
        cls.visual = OriginalCharacterVisual(load_cache=False)
        if not cls.visual.available:
            raise AssertionError("Original animation source assets are required")
        cls.game.player.visual = cls.visual
        cls.game.player_visual = cls.visual

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.reset_player()

    def reset_player(self, x=1700.0):
        game = self.game
        game.player.visual = self.visual
        game.player_visual = self.visual
        game.enter_lobby(slot=1)
        game.lobby.double_jump_unlocked = False
        game.lobby.gold = 500
        game.lobby.apply_player_skills(game.player)
        game.player.reset_state(x=x, ground_y=LOBBY_GROUND_Y)
        game.player.mp = game.player.max_mp
        game.player.skill_cooldowns.clear()
        game.lobby.active_modal = None
        game.bag_modal.is_open = False
        game.show_hitboxes = False

    def press(self, key, held=None):
        with patch("pygame.key.get_pressed", return_value=held or HeldKeys()):
            self.game.handle_key(key)

    def tick(self, count, held=None):
        with patch("pygame.key.get_pressed", return_value=held or HeldKeys()):
            for _ in range(count):
                self.game.update(1.0 / 60)

    def learn_double_jump(self):
        lobby = self.game.lobby
        lobby.open_modal("skill")
        lobby.draw(pygame.Surface((940, 580)))
        button = lobby.hitboxes["learn_double_jump"]
        lobby.handle_event(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=button.center,
        ))
        self.assertTrue(lobby.double_jump_unlocked)
        self.assertEqual(lobby.gold, 300)
        self.assertEqual(self.game.player.max_jumps, 2)
        self.press(pygame.K_ESCAPE)
        self.assertIsNone(lobby.active_modal)

    def assert_combat_recovers(self):
        player = self.game.player
        # Skills include airborne displacement; allow both animation and
        # landing to finish on the town ground before checking new input.
        self.tick(360)
        self.assertFalse(self.visual.one_shot)
        self.assertFalse(player.attack_active)
        self.assertFalse(player.is_attack_locked())
        self.assertIsNone(player.active_action)
        self.assertTrue(player.on_ground)
        before_x = player.x
        self.tick(12, HeldKeys({pygame.K_d: True}))
        self.assertGreater(player.x, before_x + 20)
        self.assertEqual(self.game.game_state, "LOBBY")
        self.press(pygame.K_z)
        self.assertTrue(player.attack_active)
        self.assertEqual(player.last_attack_kind, "normal")
        self.assertTrue(self.visual.one_shot)

    def test_j_and_z_start_normal_attacks_even_beside_npcs_and_stage_gate(self):
        npc_x = self.game.lobby.npcs[0].x - self.game.player.rect.width / 2
        gate_x = LOBBY_STAGE_PORTAL_X - self.game.player.rect.width / 2
        for key in (pygame.K_j, pygame.K_z):
            for x in (1700.0, npc_x, gate_x):
                with self.subTest(key=key, x=x):
                    self.reset_player(x)
                    self.press(key)
                    self.assertIsNone(self.game.lobby.active_modal)
                    self.assertTrue(self.game.player.attack_active)
                    self.assertEqual(self.game.player.last_attack_kind, "normal")
                    self.assertEqual(self.visual.action, "攻击1")
                    self.assertTrue(self.visual.one_shot)

    def test_normal_attack_completion_releases_movement_and_next_attack(self):
        self.press(pygame.K_j)
        self.assertTrue(self.game.player.attack_active)
        self.assert_combat_recovers()

    def test_attack_without_visual_finishes_and_releases_town_controls(self):
        player = self.game.player
        player.visual = None
        try:
            self.press(pygame.K_j)
            self.assertTrue(player.attack_active)
            self.tick(60)
            self.assertFalse(player.attack_active)
            self.assertFalse(player.is_attack_locked())
            self.assertIsNone(player.active_action)
            before_x = player.x
            self.tick(12, HeldKeys({pygame.K_d: True}))
            self.assertGreater(player.x, before_x + 20)
            self.press(pygame.K_z)
            self.assertTrue(player.attack_active)
            self.assertEqual(self.game.game_state, "LOBBY")
        finally:
            player.visual = self.visual

    def test_learning_double_jump_enables_second_airborne_jump(self):
        player = self.game.player
        self.assertEqual(player.max_jumps, 1)
        self.learn_double_jump()
        self.press(pygame.K_k)
        self.tick(24)
        self.assertFalse(player.on_ground)
        self.assertEqual(player.jump_count, 1)
        self.assertGreater(player.vy, 0)

        # A fresh airborne press must restart the rise after the first apex.
        player.key_up(pygame.K_k)
        first_apex_y = player.y
        self.press(pygame.K_k)
        self.assertEqual(player.jump_count, 2)
        self.assertLess(player.vy, 0)
        self.tick(4)
        self.assertLess(player.y, first_apex_y)
        player.key_up(pygame.K_k)
        self.press(pygame.K_k)
        self.assertEqual(player.jump_count, 2)
        self.tick(180)
        self.assertTrue(player.on_ground)
        self.assertEqual(player.rect.bottom, LOBBY_GROUND_Y)
        self.assertEqual(player.jump_count, 0)

    def test_learned_double_jump_survives_town_stage_and_full_player_reset(self):
        game = self.game
        self.learn_double_jump()
        original_player = game.player
        game.enter_lobby()
        self.assertEqual(game.player.max_jumps, 2)
        game.start_level(1)
        self.assertEqual(game.player.max_jumps, 2)
        game.reset(level=1, full=True)
        self.assertIsNot(game.player, original_player)
        self.assertEqual(game.player.max_jumps, 2)
        self.assertTrue(game.lobby.double_jump_unlocked)
        game.enter_lobby()
        self.assertEqual(game.player.max_jumps, 2)
        self.press(pygame.K_k)
        self.tick(5)
        game.player.key_up(pygame.K_k)
        self.press(pygame.K_k)
        self.assertEqual(game.player.jump_count, 2)

    def test_npcs_still_open_by_enter_and_opaque_image_click(self):
        lobby = self.game.lobby
        mentor = next(npc for npc in lobby.npcs if npc.id == "skill")
        self.reset_player(mentor.x - self.game.player.rect.width / 2)
        self.press(pygame.K_RETURN)
        self.assertEqual(lobby.active_modal, "skill")
        self.press(pygame.K_ESCAPE)
        self.assertIsNone(lobby.active_modal)
        lobby.draw(pygame.Surface((940, 580)))
        hitbox = lobby.hitboxes["npc_skill"]
        point = next((x, y)
                     for y in range(hitbox.top, hitbox.bottom)
                     for x in range(hitbox.left, hitbox.right)
                     if hitbox.collidepoint(x, y))
        lobby.handle_event(pygame.event.Event(
            pygame.MOUSEBUTTONDOWN, button=1, pos=point,
        ))
        self.assertEqual(lobby.active_modal, "skill")

    def test_up_beside_npc_remains_available_for_rising_attack(self):
        mentor = next(npc for npc in self.game.lobby.npcs if npc.id == "skill")
        for up in (pygame.K_w, pygame.K_UP):
            with self.subTest(key=up):
                self.reset_player(mentor.x - self.game.player.rect.width / 2)
                held = HeldKeys({up: True})
                self.press(up, held)
                self.assertIsNone(self.game.lobby.active_modal)
                self.press(pygame.K_j, held)
                self.assertIsNone(self.game.lobby.active_modal)
                self.assertTrue(self.game.player.attack_active)
                self.assertEqual(self.game.player.last_attack_kind, "up")
                self.assertEqual(self.visual.action, "上挑")

    def test_each_keyboard_skill_finishes_and_releases_movement_and_attacks(self):
        for index, key in enumerate((pygame.K_h, pygame.K_u, pygame.K_i, pygame.K_o), 1):
            with self.subTest(skill=index):
                self.reset_player()
                before_mp = self.game.player.mp
                self.press(key)
                self.assertTrue(self.game.player.attack_active)
                self.assertEqual(self.game.player.last_attack_kind, f"skill{index}")
                self.assertEqual(self.visual.action, f"技能{index}")
                self.assertLess(self.game.player.mp, before_mp)
                self.assert_combat_recovers()

    def test_each_mouse_skill_obeys_the_same_completion_path(self):
        for index in range(4):
            with self.subTest(skill=index + 1):
                self.reset_player()
                self.game.lobby.draw(pygame.Surface((940, 580)))
                slot = self.game.lobby.hitboxes[f"hud_skill_{index}"]
                with patch("pygame.key.get_pressed", return_value=HeldKeys()):
                    self.game.lobby.handle_event(pygame.event.Event(
                        pygame.MOUSEBUTTONDOWN, button=1, pos=slot.center,
                    ))
                self.assertTrue(self.game.player.attack_active)
                self.assertEqual(self.game.player.last_attack_kind, f"skill{index + 1}")
                self.assertEqual(self.visual.action, f"技能{index + 1}")
                self.assert_combat_recovers()

    def test_bag_and_town_modals_block_attack_jump_and_direction_input(self):
        keys = (pygame.K_j, pygame.K_z, pygame.K_h, pygame.K_u,
                pygame.K_i, pygame.K_o, pygame.K_k, pygame.K_a,
                pygame.K_d, pygame.K_LEFT, pygame.K_RIGHT)
        for modal in ("bag", "potion", "sel_map"):
            with self.subTest(modal=modal):
                npc_x = self.game.lobby.npcs[0].x - self.game.player.rect.width / 2
                self.reset_player(npc_x)
                if modal == "bag":
                    self.game._set_bag_open(True)
                else:
                    self.game.lobby.active_modal = modal
                player = self.game.player
                snapshot = (player.rect.copy(), player.mp, player.on_ground,
                            self.visual.action, self.visual.frame)
                with (
                    patch.object(player, "attack", wraps=player.attack) as attack,
                    patch.object(player, "jump", wraps=player.jump) as jump,
                    patch.object(player, "key_down", wraps=player.key_down) as key_down,
                ):
                    for key in keys:
                        self.press(key)
                    attack.assert_not_called()
                    jump.assert_not_called()
                    key_down.assert_not_called()
                self.tick(5, HeldKeys({pygame.K_d: True}))
                self.assertEqual((player.rect, player.mp, player.on_ground,
                                  self.visual.action, self.visual.frame), snapshot)
                self.assertFalse(player.attack_active)
                self.assertFalse(player._held_input_keys)
                self.assertFalse(player.is_dashing)
                self.assertEqual(self.game.lobby.active_modal, None if modal == "bag" else modal)


if __name__ == "__main__":
    unittest.main()
