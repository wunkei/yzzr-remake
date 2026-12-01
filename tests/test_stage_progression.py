"""Source guanKa progression and its three-map selection boundaries."""

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from lobby import LobbyScene
from stage_progression import StageProgression


class StageProgressionTests(unittest.TestCase):
    def test_new_game_and_reset_only_unlock_the_first_ordinary_stage(self):
        progress = StageProgression()
        stars = progress.stars
        self.assertEqual(stars, {1: 1, 2: 0, 7: 0})
        progress.record_clear(1)
        progress.record_clear(2)
        progress.reset()
        self.assertIs(progress.stars, stars)
        self.assertEqual(stars, {1: 1, 2: 0, 7: 0})

    def test_clears_follow_implemented_order_and_stop_after_volcano(self):
        progress = StageProgression()
        self.assertEqual(progress.record_clear(1), 2)
        self.assertEqual(progress.stars, {1: 2, 2: 1, 7: 0})
        self.assertEqual(progress.record_clear(2), 7)
        self.assertEqual(progress.stars, {1: 2, 2: 2, 7: 1})
        self.assertIsNone(progress.record_clear(7))
        self.assertEqual(progress.stars, {1: 2, 2: 2, 7: 2})
        self.assertFalse(progress.is_unlocked(3))
        self.assertFalse(progress.is_unlocked(8))

    def test_source_star_promotions_require_the_corresponding_clear(self):
        progress = StageProgression()
        progress.record_clear(1, "普通")
        progress.record_clear(1, "普通")
        self.assertEqual(progress.max_stars(1), 2)
        progress.record_clear(1, "英雄")
        self.assertEqual(progress.max_stars(1), 2)
        progress.record_clear(1, "困难")
        self.assertEqual(progress.max_stars(1), 3)
        for difficulty in ("普通", "困难", "英雄", "炼狱", "挑战"):
            progress.record_clear(1, difficulty)
        self.assertEqual(progress.max_stars(1), 3)

    def test_locked_or_unimplemented_stage_cannot_unlock_another_stage(self):
        progress = StageProgression()
        for stage in (2, 3, 7, 8, 17, 888):
            self.assertIsNone(progress.record_clear(stage))
        self.assertEqual(progress.stars, {1: 1, 2: 0, 7: 0})


class StageSelectionBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((940, 580))

    def setUp(self):
        self.lobby = LobbyScene()
        self.lobby.open_modal("sel_map")
        self.surface = pygame.Surface((940, 580))

    def test_locked_stages_are_absent_and_keyboard_cannot_bypass_progress(self):
        lobby = self.lobby
        lobby.draw(self.surface)
        self.assertEqual({key for key in lobby.hitboxes if key.startswith("stage_node_")}, {"stage_node_1"})
        for key in (pygame.K_2, pygame.K_7):
            self.assertIsNone(lobby.sel_map.handle_key(key))
            self.assertIsNone(lobby.sel_map.sub_panel)
        lobby.sel_map.open_stage_nandu(7)
        self.assertIsNone(lobby.sel_map.sub_panel)
        lobby.progression.record_clear(1)
        lobby.progression.record_clear(2)
        lobby.sel_map.handle_key(pygame.K_7)
        self.assertEqual(lobby.sel_map.selected_stage, 7)
        self.assertEqual(lobby.sel_map.handle_key(pygame.K_RETURN), ("start_stage", 7, "普通"))

    def test_locked_difficulty_cannot_launch_from_stale_card_hitbox(self):
        lobby = self.lobby
        lobby.sel_map.open_stage_nandu(1)
        lobby.progression.record_clear(1)
        lobby.progression.record_clear(1, "困难")
        lobby.draw(self.surface)
        stale = dict(lobby.hitboxes)
        hero_center = stale["nandu_card_3"].center
        lobby.progression.reset()
        self.assertIsNone(lobby.sel_map.handle_click(hero_center, stale))
        self.assertEqual(lobby.sel_map.sub_panel, "nandu")
        lobby.sel_map.hovered_star = 3
        self.assertEqual(lobby.sel_map.handle_key(pygame.K_RETURN), ("start_stage", 1, "普通"))

    def test_world_and_difficulty_hitboxes_share_logical_coordinates_at_hidpi(self):
        lobby = self.lobby
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale):
                lobby.open_map()
                surface = pygame.Surface((round(940 * scale), round(580 * scale)))
                lobby.draw(surface, render_scale=scale)
                node = lobby.hitboxes["stage_node_1"]
                self.assertTrue(node.collidepoint(node.center))
                lobby.sel_map.handle_click(node.center, lobby.hitboxes)
                self.assertEqual(lobby.sel_map.sub_panel, "nandu")
                lobby.draw(surface, render_scale=scale)
                self.assertNotIn("stage_node_1", lobby.hitboxes)
                self.assertNotIn("npc_skill", lobby.hitboxes)
                card = lobby.hitboxes["nandu_card_1"]
                result = lobby.sel_map.handle_click(card.center, lobby.hitboxes)
                self.assertEqual(result, ("start_stage", 1, "普通"))


if __name__ == "__main__":
    unittest.main()
