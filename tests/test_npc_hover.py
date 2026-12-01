"""Original Map0 over-state registration, hit masks and modal precedence."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from lobby import LobbyScene

ROOT = Path(__file__).resolve().parents[1]


class OriginalNPCHoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((940, 580))

    def setUp(self):
        self.lobby = LobbyScene()

    @staticmethod
    def hit_point(hitbox):
        for y in range(hitbox.height):
            for x in range(hitbox.width):
                point = hitbox.left + x, hitbox.top + y
                if hitbox.collidepoint(point):
                    return point
        raise AssertionError("empty NPC HitTest")

    def test_states_preserve_original_canvas_and_mirroring(self):
        manifest = json.loads((ROOT / "python_assets/lobby/npc_buttons.json").read_text("utf-8"))["npcs"]
        for npc in self.lobby.npcs:
            stem = "npc_explorer" if npc.id == "storage" else f"npc_{npc.id}"
            info = manifest[stem]
            for name, filename in (("up", "1_up.png"), ("hover", "2_over.png"),
                                   ("down", "3_down.png"), ("hit", "4_hittest.png")):
                source = pygame.image.load(str(ROOT / "Map0_v1910/buttons" / info["source_button"] / filename)).convert_alpha()
                if info["mirror_x"]:
                    source = pygame.transform.flip(source, True, False)
                self.assertEqual(pygame.image.tobytes(npc.states[name], "RGBA"), pygame.image.tobytes(source, "RGBA"), (npc.id, name))
            source_bounds = npc.states["up"].get_bounding_rect(min_alpha=1)
            self.assertEqual(npc.state_offset, (-source_bounds.x, -source_bounds.y))
            self.assertEqual(pygame.image.tobytes(npc.image, "RGBA"), pygame.image.tobytes(npc.states["up"].subsurface(source_bounds), "RGBA"))

    def test_hover_and_source_hit_regions_follow_camera_at_every_display_scale(self):
        lobby = self.lobby
        for npc in lobby.npcs:
            lobby.camera_x = max(0, min(1660, npc.rect.centerx - 470))
            for scale in (1.0, 1.5, 2.0):
                with self.subTest(npc=npc.id, scale=scale):
                    surface = pygame.Surface((round(940 * scale), round(580 * scale)), pygame.SRCALPHA)
                    lobby.mouse_pos = (-999, -999)
                    lobby.hitboxes.clear()
                    lobby._draw_npcs(surface, scale)
                    normal = pygame.image.tobytes(surface, "RGBA")
                    hitbox = lobby.hitboxes[f"npc_{npc.id}"]
                    expected = pygame.Rect(npc.hitbox).move(round(npc.rect.x - lobby.camera_x), npc.rect.y)
                    self.assertEqual(hitbox, expected)
                    self.assertIs(hitbox.mask, npc.hitbox.mask)
                    lobby.mouse_pos = self.hit_point(hitbox)
                    surface.fill((0, 0, 0, 0))
                    lobby._draw_npcs(surface, scale)
                    self.assertNotEqual(normal, pygame.image.tobytes(surface, "RGBA"))
                    self.assertIs(lobby.hitboxes[f"npc_{npc.id}"].mask, npc.hitbox.mask)
                    # Full source hit alpha, including transparent padding, is
                    # authoritative rather than the character's up-art outline.
                    hit = npc.states["hit"]
                    origin = (round(npc.rect.x - lobby.camera_x) + npc.state_offset[0], npc.rect.y + npc.state_offset[1])
                    for y in range(0, hit.get_height(), 7):
                        for x in range(0, hit.get_width(), 7):
                            self.assertEqual(hitbox.collidepoint(origin[0] + x, origin[1] + y), hit.get_at((x, y)).a > 1)

    def test_modal_and_bag_block_npc_interaction_and_remove_stale_hits(self):
        lobby = self.lobby
        surface = pygame.Surface((940, 580))
        lobby.draw(surface)
        self.assertIn("npc_skill", lobby.hitboxes)
        lobby.open_modal("skill")
        self.assertFalse(lobby.hitboxes)
        lobby.draw(surface)
        self.assertFalse(any(key.startswith("npc_") for key in lobby.hitboxes))
        self.assertNotIn("door_hitbox", lobby.hitboxes)
        self.assertNotIn("learn_double_jump", lobby.hitboxes)
        lobby.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        lobby.game = SimpleNamespace(bag_modal=SimpleNamespace(is_open=True))
        lobby.draw(surface)
        self.assertFalse(any(key.startswith("npc_") for key in lobby.hitboxes))
        self.assertNotIn("door_hitbox", lobby.hitboxes)

    def test_npc_click_requires_release_on_the_same_source_hit_region(self):
        from main import Game

        game = Game()
        game.enter_lobby(slot=1)
        lobby = game.lobby
        lobby.draw(pygame.Surface((940, 580)))
        point = self.hit_point(lobby.hitboxes["npc_skill"])
        game._handle_pointer_down(point)
        self.assertIsNone(lobby.active_modal)
        self.assertEqual(game._pointer_press, ("LOBBY", ("town", None, None), "npc_skill"))
        game._handle_pointer_up((900, 400))
        self.assertIsNone(lobby.active_modal)
        game._handle_pointer_down(point)
        game._handle_pointer_up(point)
        self.assertEqual(lobby.active_modal, "skill")
        self.assertFalse(lobby.hitboxes)
        # A held world click must not activate an overlay that opened later.
        game._handle_pointer_up(point)
        self.assertEqual(lobby.active_modal, "skill")


if __name__ == "__main__":
    unittest.main()
