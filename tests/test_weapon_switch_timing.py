"""Original six-tick weapon shortcut interval without blocking the game loop."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pygame

from main import ANIMATION_FPS, Game


class WeaponSwitchTimingTests(unittest.TestCase):
    def setUp(self):
        self.game = Game.__new__(Game)
        self.game.game_state = "PLAYING"
        self.game.game_over = False
        self.game.victory = False
        self.game.player = SimpleNamespace(
            visual=None, level=1, hp=100, max_hp=100, mp=100, max_mp=100,
        )
        self.game._ensure_ui_systems()
        self.game.inventory.apply_equipment(self.game.player)

    def test_first_shortcut_switches_immediately_without_waiting(self):
        with (
            patch("time.sleep", side_effect=AssertionError("shortcut slept")),
            patch("pygame.time.wait", side_effect=AssertionError("shortcut waited")),
            patch("pygame.time.delay", side_effect=AssertionError("shortcut delayed")),
        ):
            self.game.handle_key(pygame.K_l)
        self.assertEqual(self.game.inventory.equipment.active_weapon_slot, 5)
        self.assertEqual(self.game.current_weapon_hand, 1)
        self.assertEqual(self.game.player.attack_power, 1249)
        self.assertAlmostEqual(self.game._weapon_switch_cooldown, 6.0 / ANIMATION_FPS)

    def test_both_shortcuts_share_the_interval_without_restarting_it(self):
        self.game.handle_key(pygame.K_l)
        self.game._tick_hud_ui(2.0 / ANIMATION_FPS)
        remaining = self.game._weapon_switch_cooldown
        self.game.handle_key(pygame.K_v)
        self.game.handle_key(pygame.K_l)
        self.assertEqual(self.game.inventory.equipment.active_weapon_slot, 5)
        self.assertEqual(self.game._weapon_switch_cooldown, remaining)

    def test_six_animation_ticks_allow_the_next_immediate_switch(self):
        self.game.handle_key(pygame.K_l)
        for _ in range(5):
            self.game._tick_hud_ui(1.0 / ANIMATION_FPS)
        self.game.handle_key(pygame.K_v)
        self.assertEqual(self.game.inventory.equipment.active_weapon_slot, 5)
        self.game._tick_hud_ui(1.0 / ANIMATION_FPS)
        self.game.handle_key(pygame.K_v)
        self.assertEqual(self.game.inventory.equipment.active_weapon_slot, 2)
        self.assertEqual(self.game.player.attack_power, 51)

    def test_menu_operation_is_independent_of_shortcut_cooldown(self):
        self.game.handle_key(pygame.K_l)
        bag = self.game.bag_modal
        bag.is_open = True
        bag.selected_item_id = "weapon_gold9"
        bag.context_menu = ("equipped", "weapon", (0, 0))
        bag._menu_actions = {"bag_menu_switch_weapon": ("switch_weapon", "weapon", None)}
        result = bag.handle_click(
            (10, 10), 1, self.game.player, self.game.inventory,
            {"bag_menu_switch_weapon": pygame.Rect(0, 0, 40, 30)},
        )
        self.assertEqual(result, "switched:weapon_gold9")
        self.assertEqual(self.game.inventory.equipment.active_weapon_slot, 2)
        self.assertAlmostEqual(self.game._weapon_switch_cooldown, 6.0 / ANIMATION_FPS)


if __name__ == "__main__":
    unittest.main()
