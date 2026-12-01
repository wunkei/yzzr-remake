"""Original town HUD geometry, button hit states, and live interaction."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from main import Game
from town_ui import ASSET_DIR, BUTTON_KEYS, OriginalTownInterface


class OriginalTownInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game.enter_lobby(slot=1)
        self.game.inventory.reset()
        self.game.lobby.potions = {"hp": 3, "mp": 2}
        self.game.inventory.sync_from_lobby(self.game.lobby)
        self.game.bag_modal.is_open = False
        self.game.lobby.active_modal = None
        self.game.lobby.mouse_pos = (0, 0)
        self.game.show_hitboxes = False
        self.game._town_hud_press = None
        self.game.lobby.town_interface.pointer_up()

    def test_original_registration_and_hit_state_define_effective_area(self):
        ui = OriginalTownInterface()
        map_info = ui.manifest["buttons"]["map_select"]
        self.assertEqual(map_info["source_id"], 1145)
        # Play_Interface constructor sets (836,470); the SVG canvas begins
        # at local (14,24), and its hit artwork starts another (1,9) inside.
        self.assertEqual(map_info["position"], [836.0, 470.0])
        self.assertEqual(tuple(ui.buttons["btn_map_select"]), (851, 503, 72, 67))
        self.assertEqual(tuple(ui.buttons["btn_bag"]), (413, 529, 52, 53))
        for name, key in BUTTON_KEYS.items():
            with self.subTest(button=name):
                info = ui.manifest["buttons"][name]
                source = pygame.image.load(str(ASSET_DIR / info["states"]["hit"]))
                x0, y0 = (round(value) for value in info["rect"][:2])
                hit = ui.buttons[key]
                self.assertIsNotNone(hit.mask)
                transparent_inside = 0
                for y in range(source.get_height()):
                    for x in range(source.get_width()):
                        opaque = source.get_at((x, y)).a > 1
                        self.assertEqual(hit.collidepoint((x0 + x, y0 + y)), opaque)
                        if pygame.Rect(hit).collidepoint((x0 + x, y0 + y)) and not opaque:
                            transparent_inside += 1
                if name == "map_select":
                    self.assertGreater(transparent_inside, 0)

    def test_display_scaling_preserves_logical_hitboxes_and_visual_position(self):
        ui = OriginalTownInterface()
        base_rects = {key: tuple(rect) for key, rect in ui.buttons.items()}
        map_art = pygame.image.load(str(ASSET_DIR / "buttons/map_select_up.png"))
        art_bounds = map_art.get_bounding_rect(min_alpha=15).move(850, 494)
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale):
                canvas = pygame.Surface((round(940 * scale), round(580 * scale)), pygame.SRCALPHA)
                boxes = {}
                ui.draw(canvas, boxes, (-1, -1), ui_scale=scale)
                self.assertEqual({key: tuple(rect) for key, rect in boxes.items()}, base_rects)
                # Inspect only the original map entrance, away from the dock.
                area = pygame.Rect(round(800 * scale), round(460 * scale), round(140 * scale), round(120 * scale))
                drawn_bounds = canvas.subsurface(area).get_bounding_rect(min_alpha=15).move(area.topleft)
                for actual, expected in zip(drawn_bounds, art_bounds):
                    self.assertLessEqual(abs(actual - expected * scale), 2)
                self.assertFalse(boxes["btn_bag"].colliderect(boxes["btn_map_select"]))

    def test_original_hover_artwork_and_modal_controls(self):
        ui = OriginalTownInterface()
        up = pygame.Surface((940, 580), pygame.SRCALPHA)
        hover = up.copy()
        disabled = up.copy()
        boxes = {}
        pos = ui.buttons["btn_map_select"].center
        self.assertTrue(ui.buttons["btn_map_select"].collidepoint(pos))
        ui.draw(up, {}, (-1, -1))
        ui.draw(hover, boxes, pos)
        self.assertNotEqual(pygame.image.tobytes(up, "RGBA"), pygame.image.tobytes(hover, "RGBA"))
        # The source hover art is rendered at the same registration point.
        expected = pygame.image.load(str(ASSET_DIR / "buttons/map_select_hover.png"))
        self.assertEqual(pygame.image.tobytes(hover.subsurface((850, 494, 78, 79)), "RGBA"),
                         pygame.image.tobytes(expected, "RGBA"))
        disabled_boxes = {}
        ui.draw(disabled, disabled_boxes, pos, interactive=False)
        self.assertEqual(disabled_boxes, {})
        self.assertEqual(pygame.image.tobytes(up, "RGBA"), pygame.image.tobytes(disabled, "RGBA"))

    def test_map_opens_first_page_closes_bag_and_hides_town_interface(self):
        game = self.game
        lobby = game.lobby
        lobby.sel_map.open(3)
        lobby.map_page = 3
        game._set_bag_open(True)
        game.handle_key(pygame.K_m)
        self.assertEqual(lobby.active_modal, "sel_map")
        self.assertEqual(lobby.sel_map.page, 1)
        self.assertFalse(game.bag_modal.is_open)
        canvas = pygame.Surface((940, 580), pygame.SRCALPHA)
        with patch.object(game.hud, "draw_lobby_status") as status, patch.object(lobby.town_interface, "draw") as controls:
            lobby.draw(canvas)
            status.assert_not_called()
            controls.assert_not_called()
        self.assertIn("stage_node_1", lobby.hitboxes)
        self.assertFalse(any(key in lobby.hitboxes for key in ("btn_bag", "btn_map_select", "hud_item_0", "hud_skill_0")))
        game.handle_key(pygame.K_ESCAPE)
        lobby.draw(canvas)
        self.assertIsNone(lobby.active_modal)
        self.assertIn("btn_map_select", lobby.hitboxes)
        self.assertIn("hud_item_0", lobby.hitboxes)

    def test_source_map_button_and_bag_button_reach_their_actions(self):
        lobby = self.game.lobby
        canvas = pygame.Surface((940, 580), pygame.SRCALPHA)
        lobby.draw(canvas)
        bag = lobby.hitboxes["btn_bag"]
        self.assertEqual(lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=bag.center)), "toggle_bag")
        lobby.sel_map.open(4)
        lobby.map_page = 4
        map_button = lobby.hitboxes["btn_map_select"]
        lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=map_button.center))
        self.assertEqual(lobby.active_modal, "sel_map")
        self.assertEqual(lobby.sel_map.page, 1)

    def test_town_quick_item_consumes_inventory_and_updates_health(self):
        game = self.game
        game.player.hp = 1
        game.lobby.draw(pygame.Surface((940, 580)))
        slot = game.lobby.hitboxes["hud_item_0"]
        before = game.inventory.get_count(game.inventory.quick_slots[0])
        game.lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=slot.center))
        self.assertEqual(game.inventory.get_count(game.inventory.quick_slots[0]), before - 1)
        self.assertEqual(game.lobby.potions["hp"], 2)
        self.assertGreater(game.player.hp, 1)
        self.assertIsNone(game.lobby.active_modal)

    def test_map_responds_on_press_and_consumes_release_over_the_world_map(self):
        game = self.game
        lobby = game.lobby
        lobby.draw(pygame.Surface((940, 580)))
        pos = lobby.hitboxes["btn_map_select"].center
        self.assertTrue(game._handle_town_hud_pointer(pos, down=True))
        self.assertEqual(lobby.active_modal, "sel_map")
        lobby.draw(pygame.Surface((940, 580)))
        with patch.object(lobby, "handle_event", wraps=lobby.handle_event) as event:
            self.assertTrue(game._handle_town_hud_pointer(lobby.hitboxes["stage_node_1"].center, down=False))
            event.assert_not_called()
        self.assertIsNone(lobby.sel_map.sub_panel)
        self.assertIsNone(lobby.town_interface.pressed_button)
        self.assertIsNone(game._town_hud_press)

    def test_bag_click_waits_for_release_and_dragging_out_cancels(self):
        game = self.game
        lobby = game.lobby
        lobby.draw(pygame.Surface((940, 580)))
        pos = lobby.hitboxes["btn_bag"].center
        self.assertTrue(game._handle_town_hud_pointer(pos, down=True))
        self.assertFalse(game.bag_modal.is_open)
        self.assertEqual(lobby.town_interface.pressed_button, "btn_bag")
        self.assertTrue(game._handle_town_hud_pointer((650, 400), down=False))
        self.assertFalse(game.bag_modal.is_open)
        self.assertIsNone(lobby.town_interface.pressed_button)
        self.assertTrue(game._handle_town_hud_pointer(pos, down=True))
        self.assertFalse(game.bag_modal.is_open)
        self.assertTrue(game._handle_town_hud_pointer(pos, down=False))
        self.assertTrue(game.bag_modal.is_open)
        self.assertFalse(game._handle_town_hud_pointer(pos, down=False))
        self.assertTrue(game.bag_modal.is_open)

    def test_town_system_menu_resume_returns_to_the_same_town(self):
        game = self.game
        lobby = game.lobby
        lobby.draw(pygame.Surface((940, 580)))
        before = (game.player.rect.copy(), lobby.camera_x, game.current_slot)
        pos = lobby.hitboxes["dock_sys"].center
        self.assertTrue(game._handle_town_hud_pointer(pos, down=True))
        self.assertEqual(game.game_state, "LOBBY")
        self.assertTrue(game._handle_town_hud_pointer(pos, down=False))
        self.assertTrue(game.system_menu.is_open)
        self.assertEqual(game.game_state, "LOBBY")
        pause = game.system_menu.controls()["gameStop_btn"]
        game._handle_pointer_down(pause.center)
        self.assertEqual(game.game_state, "PAUSED")
        self.assertEqual(game._pause_return_state, "LOBBY")
        game._handle_pointer_up(pause.center)
        self.assertEqual(game.game_state, "PAUSED")
        game._handle_pointer_down((400, 300))
        game._handle_pointer_up((400, 300))
        self.assertEqual(game.game_state, "LOBBY")
        self.assertEqual((game.player.rect, lobby.camera_x, game.current_slot), before)

    def test_town_keyboard_quick_item_uses_the_displayed_inventory(self):
        game = self.game
        game.player.hp = 1
        item_id = game.inventory.quick_slots[0]
        before = game.inventory.get_count(item_id)
        game.handle_key(pygame.K_1)
        self.assertEqual(game.inventory.get_count(item_id), before - 1)
        self.assertEqual(game.lobby.potions["hp"], 2)
        self.assertGreater(game.player.hp, 1)
        self.assertEqual(game.game_state, "LOBBY")

    def test_all_service_modals_render_and_close_at_every_display_scale(self):
        game = self.game
        lobby = game.lobby
        self.addCleanup(game._init_display, 1.0, explicit=True)
        for scale in (1.0, 1.5, 2.0):
            game._init_display(scale, explicit=True)
            for modal in ("skill", "board", "potion", "storage", "chief", "equip", "explorer", "sel_map"):
                with self.subTest(modal=modal, scale=scale):
                    if modal == "sel_map":
                        lobby.open_map()
                    else:
                        lobby.open_modal(modal)
                    game.draw()
                    close = lobby.hitboxes["modal_close"]
                    self.assertTrue(close.collidepoint(close.center))
                    game._handle_pointer_down(close.center)
                    game._handle_pointer_up(close.center)
                    self.assertIsNone(lobby.active_modal)
                    game.draw()

    def test_equipment_npc_click_renders_service_modal(self):
        game = self.game
        lobby = game.lobby
        npc = next(npc for npc in lobby.npcs if npc.id == "equip")
        lobby.camera_x = min(lobby.world_width - 940, npc.rect.centerx - 470)
        game.draw()
        hit = lobby.hitboxes["npc_equip"]
        point = next((x, y) for y in range(hit.top, hit.bottom)
                     for x in range(hit.left, hit.right) if hit.collidepoint((x, y)))
        game._handle_pointer_down(point)
        game._handle_pointer_up(point)
        self.assertEqual(lobby.active_modal, "equip")
        game.draw()
        self.assertIn("modal_close", lobby.hitboxes)


if __name__ == "__main__":
    unittest.main()
