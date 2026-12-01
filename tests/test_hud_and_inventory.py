import os
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pygame

import main
from hud_and_bag import ASSETS, ITEM_CATALOG, InventoryBagModal, InventoryState, OriginalHUD
from inventory_equipment import EQUIPMENT_DEFS, EQUIPMENT_SLOT_NAMES


class HudAndInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.game = main.Game()

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def setUp(self) -> None:
        self.game.enter_lobby(slot=1)
        self.game.lobby.potions["hp"] = 3
        self.game.lobby.potions["mp"] = 2
        self.game.inventory.reset()
        self.game.bag_modal.is_open = False
        self.game.bag_modal.active_tab = 0
        self.game.bag_modal.context_menu = None
        self.game.bag_modal.selected_item_id = None
        self.game.inventory.apply_equipment(self.game.player)
        self.game.show_hitboxes = False

    @staticmethod
    def _equipment_counts(inventory: InventoryState) -> Counter:
        equipment = inventory.equipment
        return Counter(item for item in [*equipment.bag_slots, *equipment.equipped_slots.values()] if item)

    def _bag_click(self, key: str, button: int = 1) -> str | None:
        return self.game.bag_modal.handle_click(
            self.game.hud_hitboxes[key].center,
            button,
            self.game.player,
            self.game.inventory,
            self.game.hud_hitboxes,
        )

    def _equip_from_menu(self, item_id: str, menu_key: str = "bag_menu_equip") -> None:
        self.game.draw()
        index = self.game.inventory.items_for_tab(0).index(item_id)
        self._bag_click(f"bag_slot_{index}")
        self.assertIsNotNone(self.game.bag_modal.context_menu)
        self.game.draw()
        self.assertIn(menu_key, self.game.hud_hitboxes)
        self._bag_click(menu_key)

    def test_01_swf_hud_and_bag_assets_loaded(self) -> None:
        ASSETS.ensure_loaded()
        for key in (
            "hud/player_frame",
            "hud/hp_fill",
            "hud/mp_fill",
            "hud/player_head",
            "hud/level_plate_border",
            "hud/buff_zhongqiu",
            "hud/buff_jianren",
            "hud/buff_shengming",
            "hud/boss_frame",
            "hud/boss_bar_base",
            "hud/boss_portrait_1",
            "hud/boss_portrait_2",
            "hud/skill_bar_bg",
            "hud/dock_bg",
            "hud/dock_bag",
            "bag/bag_panel",
            "bag/close_up",
            "bag/tab_0_active",
        ):
            self.assertIn(key, ASSETS.surfaces, f"Missing loaded SWF asset surface: {key}")
            self.assertGreater(ASSETS.surfaces[key].get_width(), 0)
        self.assertEqual(len(ASSETS.sheets.get("enemy_hp", [])), 100)
        self.assertEqual(len(ASSETS.sheets.get("exp_ring", [])), 100)
        self.assertEqual(len(ASSETS.sheets.get("buff_yuhuo", [])), 10)
        self.assertEqual(len(ASSETS.sheets.get("item_cd", [])), 50)
        self.assertEqual(len(ASSETS.sheets.get("skill_cd", [])), 50)
        player_hud = ASSETS.hud_manifest.get("player_hud")
        self.assertIsInstance(player_hud, dict)
        for field in ("frame_size", "stage_origin", "hp_pos", "mp_pos", "exp_pos", "quick_slots", "buff_slots"):
            self.assertIn(field, player_hud, f"Missing player_hud manifest key: {field}")
        for item in ITEM_CATALOG.values():
            self.assertIn(item.icon_name, ASSETS.item_icons, f"Missing item icon {item.icon_name}")

    def test_02_battle_hud_renders_and_no_overlap_with_boss_and_pill(self) -> None:
        self.game.start_level(1)
        # Spawn the fifth sub-map boss cleanly (the first level now has five original sub-maps).
        boss = next((e for e in self.game.enemies if getattr(e, "kind", 0) == 2), None)
        if boss is None:
            self.game.wave = 5
            self.game.spawn_wave()
            boss = next((e for e in self.game.enemies if getattr(e, "kind", 0) == 2), None)
        self.assertIsNotNone(boss)
        boss.hp = round(boss.max_hp * 0.45)

        self.game.player.combo = 12
        self.game.player.combo_timer = 1.5
        # Activate all 4 buffs simultaneously to audit worst-case horizontal footprint
        self.game.player.zhongqiuState = 30.0
        self.game.player.jianrenState = 30.0
        self.game.player.shengmingState = 30.0
        self.game.player.buffNine = [30.0] * 10
        self.game.draw()

        for slot_key in ("hud_item_0", "hud_item_1", "hud_item_2"):
            self.assertIn(slot_key, self.game.hud_hitboxes)
        for skill_key in ("hud_skill_0", "hud_skill_1", "hud_skill_2", "hud_skill_3"):
            self.assertIn(skill_key, self.game.hud_hitboxes)
        self.assertIn("dock_bag", self.game.hud_hitboxes)
        self.assertIn("dock_sys", self.game.hud_hitboxes)

        player_frame_rect = self.game.hud._player_frame_rect
        self.assertIsNotNone(player_frame_rect)
        item_rects = [self.game.hud_hitboxes[f"hud_item_{i}"] for i in range(3)]
        badge_rects = list(self.game.hud._status_badge_rects.values())
        self.assertEqual(len(badge_rects), 4)

        boss_rect = pygame.Rect(356, 8, 397, 47)
        tutorial_rect = pygame.Rect(350, 8, 426, 54)
        level_banner_rect = pygame.Rect(0, 130, 940, 84)
        pill_rect = self.game.hitbox_pill_rect

        for rect in [player_frame_rect, *item_rects, *badge_rects]:
            self.assertFalse(rect.colliderect(boss_rect), f"{rect} overlaps boss_rect")
            self.assertFalse(rect.colliderect(tutorial_rect), f"{rect} overlaps tutorial_rect")
            self.assertFalse(rect.colliderect(level_banner_rect), f"{rect} overlaps level_banner_rect")
            self.assertFalse(rect.colliderect(pill_rect), f"{rect} overlaps hitbox_pill_rect")

        for item_rect in item_rects:
            self.assertLessEqual(item_rect.bottom, 130)
            for badge_rect in badge_rects:
                self.assertFalse(item_rect.colliderect(badge_rect), f"{item_rect} overlaps {badge_rect}")
        self.assertGreater(item_rects[1].x - item_rects[0].right, 0)
        self.assertGreater(item_rects[2].x - item_rects[1].right, 0)

    def test_03_quick_item_potions_hotkey_cooldown_and_sync(self) -> None:
        self.game.start_level(1)
        p = self.game.player
        p.hp = max(1, p.max_hp - 300)
        p.mp = max(0, p.max_mp - 150)

        before_hp = p.hp
        before_mp = p.mp
        self.game.handle_key(pygame.K_1)
        self.assertGreater(p.hp, before_hp)
        self.assertEqual(self.game.lobby.potions["hp"], 2)

        # Pressing K_1 again during 4s cooldown must not consume a potion
        hp_after_first = p.hp
        self.game.handle_key(pygame.K_1)
        self.assertEqual(p.hp, hp_after_first)
        self.assertEqual(self.game.lobby.potions["hp"], 2)

        # K_2 restores MP independently on its own cooldown
        self.game.handle_key(pygame.K_2)
        self.assertGreater(p.mp, before_mp)
        self.assertEqual(self.game.lobby.potions["mp"], 1)

        # Advance past 4s cooldown and confirm HP potion usable again
        self.game.update(4.1)
        p.hp = 50
        self.game.handle_key(pygame.K_1)
        self.assertGreater(p.hp, 50)
        self.assertEqual(self.game.lobby.potions["hp"], 1)

    def test_04_paused_hotkeys_still_work(self) -> None:
        self.game.start_level(1)
        self.game.game_state = "PAUSED"
        self.game.handle_key(pygame.K_1)
        self.assertEqual(self.game.game_state, "PLAYING")

    def test_05_bag_modal_open_close_pause_and_equip_switch(self) -> None:
        self.game.start_level(1)
        p = self.game.player
        start_x = p.x

        # Open bag via B
        self.game.handle_key(pygame.K_b)
        self.assertTrue(self.game.bag_modal.is_open)

        # Battle update pauses while bag is open in PLAYING
        self.game.handle_key(pygame.K_d)
        self.game.update(0.1)
        self.assertEqual(p.x, start_x)

        self.game.draw()
        for key in ("bag_close", "bag_tab_0", "bag_tab_1", "bag_slot_0", "bag_slot_1", "bag_slot_6"):
            self.assertIn(key, self.game.hud_hitboxes)

        # Equipped items live outside the 24 carried slots. A click opens
        # the original operation menu; its equip action performs the swap.
        possessions = self._equipment_counts(self.game.inventory)
        self._equip_from_menu("weapon_rose")
        self.assertEqual(self.game.inventory.equipment.equipped_slots["weapon"], "weapon_rose")
        if p.visual and p.visual.available:
            self.assertEqual(p.visual.weapon_index, ITEM_CATALOG["weapon_rose"].weapon_index)

        self._equip_from_menu("armor_s4")
        self.assertEqual(self.game.inventory.equipment.equipped_slots["fashion"], "armor_s4")
        self.assertEqual(self.game.inventory.equipment.equipped_slots["armor"], "armor_default")
        self.assertEqual(self._equipment_counts(self.game.inventory), possessions)
        if p.visual and p.visual.available:
            self.assertEqual(p.visual.costume_index, 1)

        # Switch to Consumables tab & bind quick slot via right click
        self.game.bag_modal.handle_click(
            self.game.hud_hitboxes["bag_tab_1"].center,
            1,
            p,
            self.game.inventory,
            self.game.hud_hitboxes,
        )
        self.assertEqual(self.game.bag_modal.active_tab, 1)
        self.game.draw()
        potion_slot = self.game.inventory.items_for_tab(1).index("mp_large")
        res_bind = self.game.bag_modal.handle_click(
            self.game.hud_hitboxes[f"bag_slot_{potion_slot}"].center,
            3,
            p,
            self.game.inventory,
            self.game.hud_hitboxes,
        )
        self.assertTrue(res_bind.startswith("bound:mp_large:"))
        self.assertIn("mp_large", self.game.inventory.quick_slots)

        # Escape closes bag WITHOUT pausing the game
        self.game.handle_key(pygame.K_ESCAPE)
        self.assertFalse(self.game.bag_modal.is_open)
        self.assertEqual(self.game.game_state, "PLAYING")

    def test_06_lobby_bag_button_and_modal(self) -> None:
        self.game.enter_lobby(slot=1)
        self.game.draw()
        self.assertIn("btn_bag", self.game.lobby.hitboxes)
        self.assertIn("btn_map_select", self.game.lobby.hitboxes)
        self.assertFalse(self.game.lobby.hitboxes["btn_bag"].colliderect(self.game.lobby.hitboxes["btn_map_select"]))

        # Open bag via B in Lobby
        self.game.handle_key(pygame.K_b)
        self.assertTrue(self.game.bag_modal.is_open)
        self.game.draw()
        self.assertIn("bag_close", self.game.hud_hitboxes)

        # Click close button
        self.game._handle_hud_and_bag_click(self.game.hud_hitboxes["bag_close"].center, 1)
        self.assertFalse(self.game.bag_modal.is_open)

    def test_07_depleted_bound_potion_stays_visible_and_is_dimmed(self) -> None:
        self.game.start_level(1)
        self.game.lobby.potions["hp"] = 0
        inv = InventoryState()
        inv.sync_from_lobby(self.game.lobby)
        self.assertIn("hp_small", inv.items_for_tab(1))
        self.assertEqual(inv.get_count("hp_small"), 0)

        self.game.inventory = inv
        self.game.bag_modal.is_open = True
        self.game.bag_modal.active_tab = 1
        self.game.draw()
        self.assertEqual(self.game.inventory.items_for_tab(1)[0], "hp_small")

    def test_08_original_hud_quantization_death_hide_exp_and_flash_fix(self) -> None:
        self.game.start_level(1)
        fonts = self.game._hud_font_map()
        inv = self.game.inventory
        player = self.game.player

        # 1. HP 1% AS3 int-truncation quantization & hp <= 0 hiding
        hud = OriginalHUD()
        self.assertFalse(hud.enable_damage_trail)
        player.max_hp = 1000
        player.max_mp = 100
        player.mp = 50
        player.level = 1
        player.xp = 0

        canvas = pygame.Surface((360, 120), pygame.SRCALPHA)
        player.hp = 999
        hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.0)
        self.assertEqual(hud._last_hp_clip_w, 130)

        player.hp = 1
        hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.0)
        self.assertEqual(hud._last_hp_clip_w, 1)
        self.assertIsNone(hud._player_trail_hp)
        self.assertEqual(hud._player_flash_timer, 0.0)

        canvas.fill((0, 0, 0, 0))
        player.hp = 0
        hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.0)
        self.assertIsNone(hud._player_frame_rect)
        self.assertEqual(pygame.mask.from_surface(canvas, 1).count(), 0)

        # 2. MP == 1 displays "0/100" while keeping 1% blue bar visible
        player.hp = 1000
        surf_mp0 = pygame.Surface((360, 120), pygame.SRCALPHA)
        player.mp = 0
        hud.draw_player_status(surf_mp0, player, inv, {}, fonts, (0, 0), 0.0, draw_quick_slots=False, draw_exp=False)
        self.assertEqual(hud._last_mp_clip_w, 0)

        surf_mp1 = pygame.Surface((360, 120), pygame.SRCALPHA)
        player.mp = 1
        hud.draw_player_status(surf_mp1, player, inv, {}, fonts, (0, 0), 0.0, draw_quick_slots=False, draw_exp=False)
        self.assertEqual(hud._last_mp_clip_w, 1)
        # Leftmost bottom-curved MP fill pixel at x = 4 + 80 = 84, y = 4 + 56 + 23 = 83 exists for mp=1, not for mp=0
        c_mp0 = surf_mp0.get_at((84, 83))
        c_mp1 = surf_mp1.get_at((84, 83))
        self.assertGreater(c_mp1.b, c_mp0.b + 50)
        # MP text strip (px+124..px+180, py+54..py+68) matches identically ("0/100")
        txt_box = pygame.Rect(128, 58, 56, 14)
        self.assertEqual(
            pygame.image.tobytes(surf_mp0.subsurface(txt_box), "RGBA"),
            pygame.image.tobytes(surf_mp1.subsurface(txt_box), "RGBA"),
        )

        # 3. EXP 100-frame twin-crescent boundaries (f1..f3 empty, f4 first visible, f100 full)
        exp_sheet = ASSETS.sheets.get("exp_ring", [])
        for empty_idx in (0, 1, 2):
            self.assertEqual(pygame.mask.from_surface(exp_sheet[empty_idx], 1).count(), 0)
        self.assertGreater(pygame.mask.from_surface(exp_sheet[3], 1).count(), 0)

        base_no_exp = pygame.Surface((360, 120))
        base_no_exp.fill((0, 0, 0))
        hud.draw_player_status(base_no_exp, player, inv, {}, fonts, (0, 0), 0.0, draw_quick_slots=False, draw_exp=False)
        base_bytes = pygame.image.tobytes(base_no_exp, "RGB")

        def _count_exp_diff_pixels(xp_val: int) -> int:
            player.xp = xp_val
            s = pygame.Surface((360, 120))
            s.fill((0, 0, 0))
            hud.draw_player_status(s, player, inv, {}, fonts, (0, 0), 0.0, draw_quick_slots=False, draw_exp=True)
            b = pygame.image.tobytes(s, "RGB")
            return sum(1 for i in range(0, len(b), 3) if b[i : i + 3] != base_bytes[i : i + 3])

        self.assertEqual(_count_exp_diff_pixels(0), 0)
        self.assertEqual(_count_exp_diff_pixels(3), 0)
        self.assertGreater(_count_exp_diff_pixels(4), 0)
        full_exp_px = _count_exp_diff_pixels(100)
        self.assertGreater(full_exp_px, 1000)
        # Hovering EXP arc exposes EXP tooltip
        self.assertIsNotNone(hud._exp_arc_rect)
        hud._hovered_tooltip = None
        hud.draw_player_status(canvas, player, inv, {}, fonts, hud._exp_arc_rect.center, 0.0)
        self.assertIsNotNone(hud._hovered_tooltip)
        self.assertIn("100 / 100", hud._hovered_tooltip[1][0])

        # 4. Optional damage trail: white flash must NOT re-arm during trail drain
        trail_hud = OriginalHUD(enable_damage_trail=True)
        player.hp = 1000
        trail_hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.0)
        player.hp = 200
        trail_hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.05)
        self.assertIsNotNone(trail_hud._player_trail_hp)
        self.assertGreater(trail_hud._player_trail_hp, player.hp)
        self.assertGreater(trail_hud._player_flash_timer, 0.0)
        for _ in range(4):
            trail_hud.draw_player_status(canvas, player, inv, {}, fonts, (0, 0), 0.05)
        self.assertGreater(trail_hud._player_trail_hp, player.hp)
        self.assertEqual(trail_hud._player_flash_timer, 0.0)

        # 5. Boss HUD flash must NOT re-arm during boss trail drain
        class _DummyBoss:
            name = "金光蛇王"
            hp = 1000
            max_hp = 1000
            hp_bars = 3
            level = 5

        boss = _DummyBoss()
        boss_canvas = pygame.Surface((940, 120), pygame.SRCALPHA)
        hud.draw_boss_hud(boss_canvas, boss, fonts, 0.0)
        boss.hp = 200
        hud.draw_boss_hud(boss_canvas, boss, fonts, 0.02)
        self.assertGreater(hud._boss_flash_timer, 0.0)
        for _ in range(5):
            hud.draw_boss_hud(boss_canvas, boss, fonts, 0.03)
        self.assertGreater(hud._boss_trail_hp, boss.hp)
        self.assertEqual(hud._boss_flash_timer, 0.0)

    def test_09_enemy_hp_bar_direction_matches_original_enemy_life(self) -> None:
        hud = OriginalHUD()

        class _DummyMob:
            name = "小蛇"
            hp = 100
            max_hp = 100
            is_dead = False
            rect = pygame.Rect(100, 200, 44, 58)

        mob = _DummyMob()

        def _render_orange_pixels(hp_val: int, max_hp_val: int = 100) -> int:
            mob.hp = hp_val
            mob.max_hp = max_hp_val
            surf = pygame.Surface((240, 120), pygame.SRCALPHA)
            surf.fill((0, 0, 0, 0))
            hud.draw_enemy_hp(surf, mob, 0.0, 60, self.game.font)
            raw = pygame.image.tobytes(surf, "RGBA")
            # Bar is drawn at y = 60 - 14 = 46..56; count bright orange fill pixels (255, 77, 0)
            w = surf.get_width()
            count = 0
            for y in range(44, 58):
                row_off = y * w * 4
                for x in range(w):
                    i = row_off + x * 4
                    r, g, b, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
                    if a > 200 and r > 200 and b < 40 and g < 130:
                        count += 1
            return count

        px_100 = _render_orange_pixels(100, 100)
        self.assertEqual(hud._last_enemy_hp_idx, 0)
        self.assertGreater(px_100, 150)

        px_995 = _render_orange_pixels(995, 1000)
        self.assertEqual(hud._last_enemy_hp_idx, 0)
        self.assertEqual(px_995, px_100)

        px_75 = _render_orange_pixels(75, 100)
        self.assertEqual(hud._last_enemy_hp_idx, 24)

        px_50 = _render_orange_pixels(50, 100)
        self.assertEqual(hud._last_enemy_hp_idx, 49)

        px_25 = _render_orange_pixels(25, 100)
        self.assertEqual(hud._last_enemy_hp_idx, 74)

        px_sliver = _render_orange_pixels(1, 1000)
        self.assertEqual(hud._last_enemy_hp_idx, 98)
        self.assertGreater(px_sliver, 0)

        px_0 = _render_orange_pixels(0, 100)
        self.assertEqual(hud._last_enemy_hp_idx, 99)
        self.assertEqual(px_0, 0)

        self.assertGreater(px_100, px_75)
        self.assertGreater(px_75, px_50)
        self.assertGreater(px_50, px_25)
        self.assertGreater(px_25, px_sliver)
        self.assertGreater(px_sliver, px_0)

    def test_10_original_bag_registration_and_scaled_clicks(self) -> None:
        ASSETS.ensure_loaded()
        manifest = ASSETS.bag_manifest
        # NewBagShow places ItemsPanel at the stage origin; only bitmap120
        # inside shape121 is translated by (9, -11).
        self.assertEqual(manifest["stage_origin"], [0, 0])
        self.assertEqual(manifest["background_origin"], [9, -11])
        self.assertEqual(manifest["grid_positions"][0], [506.25, 103.95])
        self.assertEqual(manifest["grid_positions"][23], [737.15, 478.4])
        self.assertEqual(manifest["exp_pos"], [176.8, 515.9])
        self.assertEqual(manifest["stat_fields"]["hp"]["origin"], [167.3, 439.8])
        expected_slots = {
            "helm": (54.9, 196.9), "armor": (55.75, 275.5),
            "weapon": (55.6, 352.45), "amulet": (400.4, 198.4),
            "ring": (399.25, 275.0), "weapon_secondary": (400.1, 350.95),
            "fashion": (55.75, 120.4), "wing": (400.2, 121.95),
        }
        self.assertEqual(tuple(expected_slots), EQUIPMENT_SLOT_NAMES)
        self.assertEqual(manifest["equip_slots"], {key: list(pos) for key, pos in expected_slots.items()})

        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale):
                inventory = InventoryState()
                modal = InventoryBagModal()
                modal.is_open = True
                hitboxes = {}
                canvas = pygame.Surface((round(940 * scale), round(580 * scale)))
                preview_positions = []

                def draw_bag():
                    modal.draw(
                        canvas, self.game.player, inventory, hitboxes,
                        self.game._hud_font_map(), (0, 0), ui_scale=scale,
                        preview_draw_fn=lambda _surface, point: preview_positions.append(point),
                    )

                def click(key):
                    # Mouse events are converted from physical screen pixels
                    # back to stage coordinates before handle_click.
                    logical = hitboxes[key].center
                    physical = tuple(round(value * scale) for value in logical)
                    pos = tuple(round(value / scale) for value in physical)
                    return modal.handle_click(pos, 1, self.game.player, inventory, hitboxes)

                draw_bag()
                self.assertEqual(preview_positions[-1], (271, 367))
                for slot, (x, y) in expected_slots.items():
                    self.assertEqual(hitboxes[f"bag_equip_{slot}"].topleft, (round(x), round(y)))
                for index, (x, y) in enumerate(manifest["grid_positions"]):
                    self.assertEqual(hitboxes[f"bag_slot_{index}"].topleft, (round(x), round(y)))

                empty_index = inventory.items_for_tab(0).index(None)
                click(f"bag_slot_{empty_index}")
                self.assertIsNone(modal.context_menu)
                possessions = self._equipment_counts(inventory)
                rose_index = inventory.items_for_tab(0).index("weapon_rose")
                click(f"bag_slot_{rose_index}")
                self.assertIsNotNone(modal.context_menu)
                self.assertEqual(inventory.equipment.equipped_slots["weapon"], "weapon_gold9")
                draw_bag()
                self.assertIn("bag_menu_equip", hitboxes)
                click("bag_menu_equip")
                self.assertEqual(inventory.equipment.equipped_slots["weapon"], "weapon_rose")
                self.assertEqual(self._equipment_counts(inventory), possessions)
                self.assertEqual(click("bag_close"), "closed")

    def test_11_bag_background_and_native_icon_pixels(self) -> None:
        ASSETS.ensure_loaded()
        panel = pygame.Surface((900, 600), pygame.SRCALPHA)
        panel.fill((31, 151, 211, 255))
        pygame.draw.rect(panel, (245, 40, 80, 255), (0, 100, 900, 5))
        modal = InventoryBagModal()
        modal.is_open = True
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale):
                canvas = pygame.Surface((round(940 * scale), round(580 * scale)), pygame.SRCALPHA)
                with patch.dict(ASSETS.surfaces, {"bag/bag_panel": panel}):
                    modal.draw(canvas, self.game.player, self.game.inventory, {},
                               self.game._hud_font_map(), (0, 0), ui_scale=scale)
                # The source's y=100 stripe appears at stage y=89, and the
                # bitmap's left edge is x=9 rather than a centered panel.
                stripe_color = canvas.get_at((round(480 * scale), round(91 * scale)))[:3]
                self.assertLess(max(abs(actual - expected) for actual, expected in zip(stripe_color, (245, 40, 80))), 10)
                background_color = canvas.get_at((round(10 * scale), round(100 * scale)))[:3]
                self.assertLess(max(abs(actual - expected) for actual, expected in zip(background_color, (31, 151, 211))), 5)
                self.assertNotEqual(canvas.get_at((round(7 * scale), round(100 * scale)))[:3], (31, 151, 211))

                icon = pygame.Surface((62, 60), pygame.SRCALPHA)
                icon.fill((230, 140, 60, 255))
                icon_canvas = pygame.Surface((round(100 * scale), round(100 * scale)), pygame.SRCALPHA)
                slot = pygame.Rect(round(10 * scale), round(10 * scale), round(60 * scale), round(60 * scale))
                with patch.dict(ASSETS.item_icons, {ITEM_CATALOG["weapon_rose"].icon_name: icon}):
                    modal._draw_equip_icon(icon_canvas, "weapon_rose", slot, ui_scale=scale)
                self.assertEqual(icon_canvas.get_bounding_rect(),
                                 pygame.Rect(slot.x, slot.y, round(62 * scale), round(60 * scale)))

    def test_12_equipment_menus_conserve_items_and_keep_fashion_separate(self) -> None:
        self.game.start_level(1)
        self.game.bag_modal.is_open = True
        inventory = self.game.inventory
        equipment = inventory.equipment
        possessions = self._equipment_counts(inventory)
        self._equip_from_menu("weapon_rose", "bag_menu_equip_secondary")
        self.assertEqual(equipment.equipped_slots["weapon_secondary"], "weapon_rose")
        self.assertEqual(equipment.equipped_slots["weapon"], "weapon_gold9")
        self.assertIn("weapon_gold11", equipment.bag_slots)

        self.game.draw()
        self._bag_click("bag_equip_weapon_secondary")
        self.game.draw()
        self.assertIn("bag_menu_switch_weapon", self.game.hud_hitboxes)
        self._bag_click("bag_menu_switch_weapon")
        self.assertEqual(equipment.active_weapon_slot, 5)
        self.assertEqual(equipment.active_weapon_id, "weapon_rose")

        self._equip_from_menu("armor_s4")
        self.assertEqual(equipment.equipped_slots["fashion"], "armor_s4")
        self.assertEqual(equipment.equipped_slots["armor"], "armor_default")
        self.game.draw()
        self._bag_click("bag_equip_armor")
        self.game.draw()
        self.assertIn("bag_menu_unequip", self.game.hud_hitboxes)
        self._bag_click("bag_menu_unequip")
        self.assertIsNone(equipment.equipped_slots["armor"])
        self.assertEqual(equipment.equipped_slots["fashion"], "armor_s4")
        self.assertIn("armor_default", equipment.bag_slots)

        self.game.draw()
        self._bag_click("bag_equip_fashion")
        self.game.draw()
        self._bag_click("bag_menu_unequip")
        self.assertIsNone(equipment.equipped_slots["fashion"])
        self.assertIn("armor_s4", equipment.bag_slots)
        self.assertEqual(self._equipment_counts(inventory), possessions)
        self.assertEqual(len(equipment.bag_slots), 24)

    def test_13_equipment_stats_level_gate_and_active_weapon(self) -> None:
        inventory = InventoryState()
        player = SimpleNamespace(level=1, hp=100, max_hp=100, mp=50, max_mp=50, visual=None)
        inventory.apply_equipment(player)
        initial_stats = (player.max_hp, player.max_mp, player.attack_power, player.defense)
        passive_attack = EQUIPMENT_DEFS["armor_default"].attack + EQUIPMENT_DEFS["helm_starter"].attack
        self.assertEqual(player.attack_power, 17 + passive_attack + EQUIPMENT_DEFS["weapon_gold9"].attack)
        self.assertEqual(player.defense, EQUIPMENT_DEFS["armor_default"].defense + EQUIPMENT_DEFS["helm_starter"].defense)
        inventory.apply_equipment(player)
        self.assertEqual((player.max_hp, player.max_mp, player.attack_power, player.defense), initial_stats)

        possessions = self._equipment_counts(inventory)
        index = inventory.items_for_tab(0).index("weapon_blue1")
        blocked = inventory.equipment_action("equip", index, player)
        self.assertFalse(blocked.ok)
        self.assertEqual(blocked.code, "level_required")
        self.assertEqual(self._equipment_counts(inventory), possessions)
        self.assertEqual(inventory.equipment.active_weapon_id, "weapon_gold9")

        inventory.switch_weapon(player)
        self.assertEqual(player.attack_power, 17 + passive_attack + EQUIPMENT_DEFS["weapon_gold11"].attack)
        self.assertEqual(inventory.equipment.active_weapon_slot, 5)
        self.assertEqual(inventory.equipment_action("unequip", "weapon_secondary", player).code, "weapon_required")
        player.level = 3
        result = inventory.equipment_action("equip", index, player)
        self.assertTrue(result.ok)
        self.assertEqual(inventory.equipment.equipped_slots["weapon"], "weapon_blue1")
        self.assertEqual(player.attack_power, 23 + passive_attack + EQUIPMENT_DEFS["weapon_gold11"].attack)
        inventory.switch_weapon(player)
        self.assertEqual(player.attack_power, 23 + passive_attack + EQUIPMENT_DEFS["weapon_blue1"].attack)
        self.assertEqual(self._equipment_counts(inventory), possessions)

    def test_14_equipment_hotkeys_and_stage_resets_share_inventory(self) -> None:
        passive_attack = EQUIPMENT_DEFS["armor_default"].attack + EQUIPMENT_DEFS["helm_starter"].attack
        for state in ("LOBBY", "PLAYING"):
            with self.subTest(state=state):
                self.game.inventory.reset()
                self.game.inventory.apply_equipment(self.game.player)
                self.game.game_state = state
                self.game._tick_hud_ui(6.0 / main.ANIMATION_FPS)
                inventory = self.game.inventory
                possessions = self._equipment_counts(inventory)
                self.game.handle_key(pygame.K_l)
                self.assertEqual(inventory.equipment.active_weapon_slot, 5)
                self.assertEqual(self.game.player.attack_power,
                                 17 + (self.game.player.level - 1) * 3 + passive_attack + EQUIPMENT_DEFS["weapon_gold11"].attack)
                self.game._tick_hud_ui(6.0 / main.ANIMATION_FPS)
                self.game.handle_key(pygame.K_v)
                self.assertEqual(inventory.equipment.active_weapon_slot, 2)
                self.game.handle_key(pygame.K_c)
                self.assertEqual(inventory.equipment.equipped_slots["fashion"], "armor_s4")
                self.game.handle_key(pygame.K_c)
                self.assertIsNone(inventory.equipment.equipped_slots["fashion"])
                self.assertEqual(self._equipment_counts(inventory), possessions)
                # The shortcut cannot manufacture a costume when none is owned.
                inventory.equipment.bag_slots[inventory.equipment.bag_slots.index("armor_s4")] = None
                self.game.handle_key(pygame.K_c)
                self.assertIsNone(inventory.equipment.equipped_slots["fashion"])
                if self.game.player.visual:
                    self.assertEqual(self.game.player.visual.costume_index, 0)

        inventory = self.game.inventory
        result = inventory.equipment_action("equip", inventory.items_for_tab(0).index("weapon_rose"), self.game.player)
        self.assertTrue(result.ok)
        with patch.object(self.game, "onboarding_weapons", (0, 1), create=True):
            self.game.start_level(1)
            self.assertEqual(inventory.equipment.active_weapon_id, "weapon_rose")
            self.game.start_game(slot=1, level=1)
            self.assertEqual(inventory.equipment.active_weapon_id, "weapon_rose")
            if self.game.player.visual:
                self.assertEqual(self.game.player.visual.weapon_index, ITEM_CATALOG["weapon_rose"].weapon_index)
            self.assertEqual(self.game.player.attack_power, 17 + passive_attack + EQUIPMENT_DEFS["weapon_rose"].attack)

    def test_15_preview_restores_body_and_clothing_after_draw_or_error(self) -> None:
        playback = dict(action="攻击", desired_action="跑", frame=137,
                        armor_action="攻击", armor_frame=57, loop=False,
                        one_shot=True, accumulator=0.037)
        visual = SimpleNamespace(
            available=True, use_cache=False, actions={"站": (25, 54), "攻击": (130, 150)},
            armor_actions={"站": (1, 30), "攻击": (50, 70)}, **playback,
        )
        seen = []

        def draw_preview(_surface, x, y, **kwargs):
            seen.append((visual.action, visual.frame, visual.armor_action, visual.armor_frame, x, y))

        visual.draw = draw_preview
        surface = pygame.Surface((940, 580))
        with patch.object(self.game.player, "visual", visual):
            self.game._draw_bag_player_preview(surface, (271, 367))
            self.assertEqual(seen, [("站", 25, "站", 1, 271, 367)])
            self.assertEqual({key: getattr(visual, key) for key in playback}, playback)
            with patch.object(visual, "draw", side_effect=RuntimeError("render failed")):
                with self.assertRaisesRegex(RuntimeError, "render failed"):
                    self.game._draw_bag_player_preview(surface, (271, 367))
            self.assertEqual({key: getattr(visual, key) for key in playback}, playback)

    def test_16_first_hidpi_preview_loads_layers_before_standing_pose(self) -> None:
        # Exercise the real lazy-loader's state restoration without decoding
        # all sprite frames. Loading adds an armor timeline for the first time.
        visual = main.OriginalCharacterVisual.__new__(main.OriginalCharacterVisual)
        visual.__dict__.update(
            available=True, use_cache=True, _original_layers_loaded=False,
            frames=[], weapon_frames=[], actions={"站": (25, 54), "攻击": (130, 150)},
            armor_actions={}, action="攻击", desired_action="跑", frame=137,
            armor_action=None, armor_frame=1, costume_index=0, weapon_index=4,
            loop=False, one_shot=True, accumulator=0.037, armor_visible=True,
        )

        def load_frames():
            visual.frames = [object()]
            visual.armor_actions = {"站": (1, 30), "攻击": (50, 70)}
            visual.action, visual.frame = "站", 25
            visual.armor_action, visual.armor_frame = "站", 1
            visual.weapon_index = 0
            visual._original_layers_loaded = True

        def load_weapon(index):
            visual.weapon_index = index
            visual.weapon_frames = [object()]

        seen = []
        visual._load_original_frames = load_frames
        visual._load_weapon = load_weapon
        visual.draw = lambda *args, **kwargs: seen.append((visual.action, visual.frame, visual.armor_action, visual.armor_frame))
        with patch.object(self.game.player, "visual", visual), patch.object(self.game, "render_scale", 2.0):
            self.game._draw_bag_player_preview(pygame.Surface((1880, 1160)), (271, 367))
        self.assertEqual(seen, [("站", 25, "站", 1)])
        self.assertEqual((visual.action, visual.frame, visual.armor_action, visual.armor_frame), ("攻击", 137, "攻击", 57))
        self.assertEqual((visual.desired_action, visual.weapon_index, visual.loop, visual.one_shot, visual.accumulator),
                         ("跑", 4, False, True, 0.037))

    def test_17_unequipped_armor_does_not_use_armored_composite(self) -> None:
        visual = main.OriginalCharacterVisual.__new__(main.OriginalCharacterVisual)
        body = pygame.Surface((4, 4), pygame.SRCALPHA)
        body.fill((30, 180, 70, 255))
        armored = pygame.Surface((4, 4), pygame.SRCALPHA)
        armored.fill((200, 40, 50, 255))
        cache_entry = ((armored, 0, 0), (armored, 0, 0))
        visual.__dict__.update(
            available=True, use_cache=True, costume_index=0, armor_visible=False,
            frame=1, action="站", _active_combo_frames=[cache_entry],
            frames=[(body, (0, 0, 4, 4))], armor_frames=[(armored, (0, 0, 4, 4))],
            anchor_x=0, anchor_y=0, armor_origin_x=0, armor_origin_y=0,
            armor_actions={"站": (1, 1)}, armor_action="站", armor_frame=1,
            weapon_frames=[],
        )
        canvas = pygame.Surface((20, 20), pygame.SRCALPHA)
        with patch.object(visual, "_ensure_original_layers", return_value=True):
            self.assertTrue(visual.draw(canvas, 5, 5, facing=-1))
        self.assertEqual(canvas.get_at((6, 6))[:3], (30, 180, 70))
        visual.armor_visible = True
        self.assertTrue(visual.draw(canvas, 5, 5, facing=-1))
        self.assertEqual(canvas.get_at((6, 6))[:3], (200, 40, 50))


if __name__ == "__main__":
    unittest.main()
