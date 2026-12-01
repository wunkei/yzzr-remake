"""Source menu interactions exercise the real game dispatcher and save boundary."""
import collections
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
import pygame

from main import Game
from system_menu import OriginalSystemMenu, DEFAULT_KEYS, source_key_code
from save_state import slot_labels
from hidpi import set_render_quality


def hit_point(box):
    if box.collidepoint(box.center):
        return box.center
    return next((x, y) for y in range(box.top, box.bottom)
                for x in range(box.left, box.right) if box.collidepoint((x, y)))


class OriginalSystemMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.g = self.game
        self.g.save_path = Path(self.temp.name) / 'slots.json'
        self.g.system_menu.close()
        self.g.system_menu.bindings = list(DEFAULT_KEYS)
        self.g.system_menu.save_cooldown = 0
        self.g.system_menu.quality = 'high'
        set_render_quality('high')
        self.g._cancel_pointer()
        self.g.start_game()
        self.g.lobby.progression.reset()
        self.g.lobby.active_modal = None
        self.g._init_display(1, explicit=True)
        self.addCleanup(set_render_quality, 'high')

    def click(self, box):
        pos = hit_point(box)
        self.g._handle_pointer_down(pos)
        self.g._handle_pointer_up(pos)

    def menu_click(self, name):
        self.click(self.g.system_menu.controls()[name])

    def open_keys(self):
        self.g._toggle_system_menu()
        self.menu_click('key_mc')

    def test_system_menu_does_not_pause_and_pause_waits_for_next_click(self):
        self.g._toggle_system_menu()
        self.g.update(1/27)
        self.assertGreater(self.g.stage_elapsed_time, 0)
        self.menu_click('gameStop_btn')
        self.assertEqual(self.g.game_state, 'PAUSED')
        before = self.g.stage_elapsed_time
        self.g.update(1)
        self.assertEqual(self.g.stage_elapsed_time, before)
        self.g._handle_pointer_down((12, 18))
        self.g._handle_pointer_up((800, 500))
        self.assertEqual(self.g.game_state, 'PLAYING')

    def test_key_panel_freezes_and_rebound_jump_does_not_open_bag(self):
        self.open_keys()
        self.g.update(1)
        self.assertEqual(self.g.stage_elapsed_time, 0)
        self.menu_click('p1_5')
        self.g.handle_key(pygame.K_b)
        self.menu_click('confirm')
        self.assertFalse(self.g.system_menu.key_panel_open)
        self.g.handle_key(pygame.K_b)
        self.assertFalse(self.g.bag_modal.is_open)
        self.assertFalse(self.g.player.on_ground)
        self.assertEqual(self.g.player.jump_count, 1)

    def test_duplicate_binding_uses_source_warning_and_cancel_discards(self):
        self.open_keys()
        self.menu_click('p1_5')
        self.g.handle_key(pygame.K_j)
        self.assertIsNone(self.g.system_menu.draft[4])
        self.menu_click('confirm')
        self.assertTrue(self.g.system_menu.warning_open)
        self.assertTrue(self.g.system_menu.key_panel_open)
        self.menu_click('warning_close')
        self.assertFalse(self.g.system_menu.warning_open)
        self.menu_click('close')
        self.assertEqual(self.g.system_menu.bindings, list(DEFAULT_KEYS))

    def test_reset_restores_defaults_and_notice_expires_while_frozen(self):
        self.open_keys()
        self.menu_click('p1_0')
        self.g.handle_key(pygame.K_PAGEUP)
        self.assertIsNone(self.g.system_menu.draft[0])
        self.assertEqual(source_key_code(pygame.K_PAGEUP), -1)
        self.g.update(3)
        self.assertEqual(self.g.system_menu.notice_timer, 0)
        self.menu_click('reset')
        self.menu_click('confirm')
        self.assertEqual(self.g.system_menu.bindings, list(DEFAULT_KEYS))

    def test_rebound_direction_controls_held_keys_and_releases(self):
        self.g.system_menu.bindings[3] = pygame.K_RIGHT
        raw = collections.defaultdict(bool, {pygame.K_RIGHT: True})
        keys = self.g.system_menu.held_keys(raw)
        self.assertTrue(keys[pygame.K_d])
        self.assertFalse(keys[pygame.K_RIGHT])
        self.assertFalse(keys[pygame.K_a])
        self.g.handle_key(pygame.K_RIGHT)
        self.g.player.key_up(self.g.system_menu.map_event_key(pygame.K_RIGHT))
        with patch('pygame.key.get_pressed', return_value=raw):
            before = self.g.player.x
            self.g.update(0.1)
        self.assertGreater(self.g.player.x, before)

    def test_save_is_explicit_cooldown_and_real_slot_load(self):
        self.g.enter_lobby(slot=3)
        self.g.lobby.progression.record_clear(1, '普通')
        self.g.player.hp = 73
        self.assertFalse(self.g.save_path.exists())
        self.g._toggle_system_menu()
        self.menu_click('save_mc')
        self.assertTrue(self.g.save_path.exists())
        self.assertAlmostEqual(self.g.system_menu.save_cooldown, 800/27)
        self.assertEqual(list(self.g.start_screen.save_entries), slot_labels(self.g.save_path))
        original = self.g.save_path.read_bytes()
        self.g._toggle_system_menu()
        self.menu_click('save_mc')
        self.assertEqual(self.g.save_path.read_bytes(), original)
        self.g.system_menu.close()
        self.g.lobby.progression.reset()
        self.g.game_state = 'START_SCREEN'
        self.g.handle_start_action('load_slot_3')
        self.assertEqual(self.g.game_state, 'LOBBY')
        self.assertEqual(self.g.player.hp, 73)
        self.assertTrue(self.g.lobby.progression.is_unlocked(2))

    def test_new_slot_resets_previous_inventory_progression_and_storage(self):
        self.g.lobby.storage_items = ['prior-slot-only']
        self.g.lobby.progression.stars.update({1:3,2:3,7:3})
        self.g.start_new_game_onboarding(slot=2)
        self.assertEqual(self.g.lobby.storage_items, [])
        self.assertEqual(self.g.inventory.storage_items, [])
        self.assertEqual(self.g.lobby.progression.stars, {1:1,2:0,7:0})
        self.assertFalse(self.g.save_path.exists())

    def test_empty_slot_stays_in_load_panel(self):
        self.g.game_state = 'START_SCREEN'
        self.g.handle_start_action('load_slot_8')
        self.assertEqual(self.g.game_state, 'START_SCREEN')
        self.assertEqual(self.g.start_screen.panel, 'load')

    def test_menu_rollout_and_drag_in_do_not_activate(self):
        menu = self.g.system_menu
        menu.toggle()
        save = hit_point(menu.controls()['save_mc'])
        menu.pointer_down(None)
        self.assertIsNone(menu.pointer_up(save))
        self.assertFalse(self.g.save_path.exists())
        menu.motion(save)
        menu.motion(None)
        self.assertFalse(menu.is_open)

    def test_modal_prevents_background_click_and_letterbox_input(self):
        self.g.enter_lobby()
        self.g.draw()
        dock = self.g.lobby.town_interface.buttons['btn_bag']
        self.open_keys()
        self.click(dock)
        self.assertFalse(self.g.bag_modal.is_open)
        self.g._handle_pointer_down(None)
        self.g._handle_pointer_up(hit_point(self.g.system_menu.controls()['close']))
        self.assertTrue(self.g.system_menu.key_panel_open)
        self.g.window = pygame.Surface((1200,580))
        self.assertIsNone(self.g._map_mouse_to_stage((0,300)))
        self.assertEqual(self.g._map_mouse_to_stage((600,290)), (470,290))

    def test_scaled_panels_preserve_logical_hit_regions(self):
        menu = self.g.system_menu
        for scale in (1,1.5,2):
            menu.close()
            menu.toggle()
            canvas=pygame.Surface((round(940*scale),round(580*scale)))
            menu.draw(canvas,None,scale)
            original={k:tuple(v) for k,v in menu.hitboxes.items()}
            self.menu_click('C')
            self.assertEqual(menu.quality, 'low')
            menu.draw(canvas,None,scale)
            self.assertEqual({k:tuple(v) for k,v in menu.hitboxes.items()}, original)
            self.menu_click('key_mc')
            menu.draw(canvas,None,scale)
            self.assertEqual(len([k for k in menu.hitboxes if k.startswith('p1_')]),16)

    def test_opening_skip_requires_press_on_skip(self):
        self.g.start_new_game_onboarding()
        self.g.draw()
        skip = hit_point(self.g.opening_cutscene.hitboxes['skip'])
        self.g._handle_pointer_down((400,400))
        self.g._handle_pointer_up(skip)
        self.assertEqual(self.g.game_state, 'OPENING')
        self.g._handle_pointer_down(skip)
        self.g._handle_pointer_up(skip)
        self.assertEqual(self.g.game_state, 'WEAPON_SELECT')

    def test_overlapping_bag_tab_edge_uses_visible_top_tab(self):
        self.g.toggle_bag()
        self.g.draw()
        pos=(565,68)
        self.assertEqual(self.g._pointer_target(pos)[2], 'bag_tab_1')
        self.g._handle_pointer_down(pos)
        self.g._handle_pointer_up(pos)
        self.assertEqual(self.g.bag_modal.active_tab, 1)

    def test_battle_dock_preserves_source_hit_masks_at_every_scale(self):
        for scale in (1,1.5,2):
            self.g._init_display(scale, explicit=True)
            self.g.draw()
            for name, source in (('dock_bag','btn_bag'),('dock_sys','dock_sys'),('dock_shop','dock_shop')):
                actual=self.g.hud_hitboxes[name]
                expected=self.g.lobby.town_interface.buttons[source]
                self.assertIsNotNone(actual.mask)
                self.assertLessEqual(abs(actual.left-expected.left),1)
                self.assertLessEqual(abs(actual.top-expected.top),1)
                self.assertTrue(actual.collidepoint(hit_point(expected)))


if __name__ == '__main__':
    unittest.main()
