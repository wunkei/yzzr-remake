"""Town keeps the original live player status and source skill placements."""

import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from hud_and_bag import InventoryState, OriginalHUD
from ui_hitbox import ContentHitbox


class LobbyStatusHUDTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.hud = OriginalHUD()
        self.inventory = InventoryState()
        self.fonts = {12: pygame.font.SysFont("Microsoft YaHei", 12)}
        self.player = SimpleNamespace(
            hp=75, max_hp=100, mp=25, max_mp=100, level=12,
            xp=50, next_xp=100, shengmingState=1,
            skill_cooldowns={}, SKILL_COOLDOWN_TIMES={},
        )

    def draw(self, scale=1.0, boxes=None, **kwargs):
        canvas = pygame.Surface((round(940 * scale), round(580 * scale)), pygame.SRCALPHA)
        boxes = {} if boxes is None else boxes
        self.hud.draw_lobby_status(
            canvas, self.player, self.inventory, boxes, self.fonts,
            ui_scale=scale, **kwargs,
        )
        return canvas, boxes

    def test_original_status_and_skill_geometry_survives_display_scaling(self):
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale):
                foreign = ContentHitbox((836, 470, 90, 60), tag="map")
                _, boxes = self.draw(scale, {"btn_map_select": foreign})
                self.assertIs(boxes["btn_map_select"], foreign)
                self.assertEqual(set(k for k in boxes if k.startswith("hud_item_")),
                                 {"hud_item_0", "hud_item_1", "hud_item_2"})
                # Play1_mc's p_8 is (0.6,536.65) under root (10.2,7).
                first_skill = boxes["hud_skill_0"]
                self.assertLessEqual(abs(first_skill.x - 11), 1)
                self.assertLessEqual(abs(first_skill.y - 544), 1)
                self.assertEqual(first_skill.size, (31, 31))
                self.assertTrue(first_skill.collidepoint((26, 559)))
                self.assertLessEqual(abs(self.hud._player_frame_rect.x + 2), 1)
                self.assertEqual(self.hud._player_frame_rect.y, 4)
                self.assertIn("shengming", self.hud._status_badge_rects)
                self.assertLess(self.hud._status_badge_rects["shengming"].right, 350)

    def test_town_status_uses_live_health_mana_experience_and_buffs(self):
        self.draw()
        old_hp_width = self.hud._last_hp_clip_w
        self.assertEqual(self.hud._last_exp_frame_idx, 49)
        self.assertGreater(self.hud._last_mp_clip_w, 0)
        self.player.hp = 25
        self.player.mp = 0
        self.player.xp = 80
        self.player.shengmingState = 0
        self.draw()
        self.assertLess(self.hud._last_hp_clip_w, old_hp_width)
        self.assertEqual(self.hud._last_mp_clip_w, 0)
        self.assertEqual(self.hud._last_exp_frame_idx, 79)
        self.assertEqual(self.hud._status_badge_rects, {})

    def test_dead_player_removes_status_controls_without_touching_town_controls(self):
        _, boxes = self.draw()
        foreign = pygame.Rect(100, 200, 50, 60)
        boxes["npc_skill"] = foreign
        self.player.hp = 0
        canvas, boxes = self.draw(2.0, boxes)
        self.assertEqual(list(boxes), ["npc_skill"])
        self.assertIs(boxes["npc_skill"], foreign)
        self.assertIsNone(self.hud._player_frame_rect)
        self.assertEqual(canvas.get_bounding_rect().size, (0, 0))

    def test_modal_suppresses_status_tooltip_at_scaled_quick_slot(self):
        _, boxes = self.draw(2.0)
        pos = boxes["hud_item_0"].center
        with patch("hud_and_bag.draw_tooltip") as tooltip:
            self.draw(2.0, mouse_pos=pos)
            tooltip.assert_called_once()
            tooltip.reset_mock()
            self.draw(2.0, mouse_pos=pos, bag_open=True)
            tooltip.assert_not_called()


if __name__ == "__main__":
    unittest.main()
