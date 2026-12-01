"""Original Flash button states, transparent hit geometry and mouse capture."""
import os
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import unittest
from unittest.mock import patch

import pygame

from onboarding import WeaponSelectionScreen
from start_screen import StartScreen, BUTTON_DIR, ROOT


class OriginalStartInteractionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((940, 580), pygame.HIDDEN)

    def test_start_press_and_release_must_belong_to_same_control(self):
        screen = StartScreen()
        screen.panel = None
        screen.draw()
        new = screen.hitboxes["new_game"].center
        load = screen.hitboxes["load_game"].center
        self.assertFalse(screen.pointer_down(None))
        self.assertIsNone(screen.pointer_up(new))
        self.assertTrue(screen.pointer_down(new))
        self.assertIsNone(screen.pointer_up(load))
        self.assertEqual(screen.menu_mode, "main")
        screen.pointer_down(new)
        screen.cancel_pointer()
        self.assertIsNone(screen.pointer_up(new))
        screen.pointer_down(new)
        self.assertEqual(screen.pointer_up(new), "new_game")
        self.assertEqual(screen.menu_mode, "mode")

    def test_start_capture_is_invalidated_by_panel_change(self):
        screen = StartScreen()
        screen.panel = None
        screen.draw()
        point = screen.hitboxes["load_game"].center
        screen.pointer_down(point)
        screen.panel = "new_save"
        self.assertIsNone(screen.pointer_up(point))
        self.assertEqual(screen.panel, "new_save")
        screen.draw()
        self.assertNotIn("load_game", screen.hitboxes)

    def test_original_hover_and_down_are_rendered_immediately(self):
        screen = StartScreen()
        screen.panel = None
        screen.draw()
        point = screen.hitboxes["new_game"].center
        for pressed, state in ((False, "2_over"), (True, "3_down")):
            screen.set_mouse_position(point)
            if pressed:
                screen.pointer_down(point)
            # Isolate one native button from the background and compare pixels.
            screen.canvas.fill((17, 23, 31))
            screen._draw_button("new_game", 7195, (748, 48))
            expected = pygame.Surface(screen.canvas.get_size())
            expected.fill((17, 23, 31))
            expected.blit(pygame.image.load(str(BUTTON_DIR / f"DefineButton2_7195/{state}.png")), (748, 48))
            self.assertEqual(pygame.image.tobytes(screen.canvas, "RGBA"), pygame.image.tobytes(expected, "RGBA"))

    def test_save_slot_uses_transparent_source_geometry_at_all_scales(self):
        reference = None
        for scale in (1.0, 1.5, 2.0):
            screen = StartScreen(render_scale=scale)
            screen.panel = "new_save"
            screen.draw()
            slots = [tuple(screen.hitboxes[f"slot_{i}"]) for i in range(1, 9)]
            if reference is None:
                reference = slots
            self.assertEqual(reference, slots)
            self.assertEqual(screen.canvas.get_size(), (round(940 * scale), round(580 * scale)))
            self.assertEqual(tuple(screen._button_state_set(4251)[3]), (14, 4, 269, 64))
            slot = screen.hitboxes["slot_1"]
            self.assertTrue(slot.collidepoint(slot.center))
            self.assertFalse(slot.collidepoint((139, 188)))  # number ornament
            screen.pointer_down(slot.center)
            self.assertEqual(screen.pointer_up(slot.center), "new_save_slot_1")

    def test_empty_load_slot_cannot_be_opened_with_mouse_or_keyboard(self):
        screen = StartScreen()
        screen.panel = "load"
        screen.draw()
        point = screen.hitboxes["slot_1"].center
        screen.pointer_down(point)
        self.assertIsNone(screen.pointer_up(point))
        self.assertIsNone(screen.key_action(pygame.K_RETURN))

    def test_selection_press_release_and_context_capture(self):
        screen = WeaponSelectionScreen()
        confirm, sword = screen.hitboxes["confirm"].center, screen.hitboxes["weapon_0"].center
        screen.pointer_down(None)
        self.assertIsNone(screen.pointer_up(confirm))
        screen.pointer_down(sword)
        self.assertIsNone(screen.pointer_up(confirm))
        self.assertIsNone(screen.selected_left)
        screen.pointer_down(confirm)
        screen.select_weapon(0)
        self.assertIsNone(screen.pointer_up(confirm))
        screen.pointer_down(confirm)
        screen.cancel_pointer()
        self.assertIsNone(screen.pointer_up(confirm))
        screen.pointer_down(confirm)
        self.assertEqual(screen.pointer_up(confirm), "confirm")

    def test_all_original_weapon_hover_states_and_sign_down_states(self):
        screen = WeaponSelectionScreen()
        for name, key in (("sword", "weapon_0"), ("staff", "weapon_1"),
                          ("fist", "weapon_2"), ("dao", "weapon_3")):
            point = screen.hitboxes[key].center
            with patch.object(screen, "_draw_control", wraps=screen._draw_control) as draw:
                screen.draw(point)
                draw.assert_any_call(name, "over")
            self.assertNotEqual(pygame.image.tobytes(screen.control_images[name, "up"], "RGBA"),
                                pygame.image.tobytes(screen.control_images[name, "over"], "RGBA"))
        for name in ("reset", "confirm"):
            point = screen.hitboxes[name].center
            screen.pointer_down(point)
            with patch.object(screen, "_draw_control", wraps=screen._draw_control) as draw:
                screen.draw(point)
                draw.assert_any_call(name, "down")
            screen.cancel_pointer()

    def test_weapon_masks_do_not_make_transparent_corners_clickable(self):
        screen = WeaponSelectionScreen()
        for key in ("weapon_0", "weapon_1", "weapon_2", "weapon_3", "reset", "confirm"):
            hitbox = screen.hitboxes[key]
            transparent = next(((hitbox.x + x, hitbox.y + y) for y in range(hitbox.height)
                                for x in range(hitbox.width) if not hitbox.mask.get_at((x, y))), None)
            self.assertIsNotNone(transparent)
            self.assertFalse(hitbox.collidepoint(transparent))

    def test_drawing_does_not_advance_the_original_27fps_animation(self):
        screen = WeaponSelectionScreen()
        screen.select_weapon(0)
        screen.update(1 / 27)
        self.assertEqual(screen.anim_frame_idx, 1)
        screen.draw()
        screen.draw()
        self.assertEqual(screen.anim_frame_idx, 1)

    def test_settlement_four_state_canvases_match_source(self):
        for name, cid in (("winshow_back", 2645), ("winshow_re", 2650),
                          ("gameover_re", 4259), ("gameover_back", 4264)):
            sizes = set()
            for state, filename in (("up", "1_up"), ("over", "2_over"), ("down", "3_down"), ("hit", "4_hittest")):
                exported = ROOT / f"python_assets/settlement/{name}_{state}.png"
                original = ROOT / f"(SWF Data)/buttons/DefineButton2_{cid}/{filename}.png"
                self.assertEqual(exported.read_bytes(), original.read_bytes())
                sizes.add(pygame.image.load(str(exported)).get_size())
            self.assertEqual(len(sizes), 1)
            hit = pygame.image.load(str(ROOT / f"python_assets/settlement/{name}_hit.png"))
            mask = pygame.mask.from_surface(hit, 15)
            self.assertGreater(mask.count(), 0)
            self.assertLess(mask.count(), hit.get_width() * hit.get_height())


if __name__ == "__main__":
    unittest.main()
