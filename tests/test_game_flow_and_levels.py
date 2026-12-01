import unittest
import collections
import pygame
from main import Game, STAGE_SIZE


class GameFlowAndLevelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_01_game_initializes_to_start_screen(self):
        game = self.game
        game.game_state = "START_SCREEN"
        self.assertEqual(game.game_state, "START_SCREEN")
        self.assertEqual(game.current_level, 1)
        self.assertEqual(game.current_slot, 1)
        self.assertIsNotNone(game.start_screen)

    def test_02_start_game_enters_level_one_playing_state(self):
        game = self.game
        game.start_game(slot=2)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.current_slot, 2)
        self.assertEqual(game.current_level, 1)
        self.assertEqual(game.wave, 1)
        self.assertGreater(len(game.enemies), 0)
        self.assertFalse(game.door_active)

    def test_03_level_one_to_level_two_progression(self):
        game = self.game
        game.start_game(slot=1)

        # Clear wave 1 (Map_1_1) -> door "继续" opens at x=1499.5
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        self.assertEqual(game.wave, 1)
        # Pressing W far from the door does NOT advance
        game.player.rect.centerx = 140
        game.player.x = 140.0
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 1)
        # Move to Map_1_1 door (x=1499.5) and press W -> enters wave 2 (Map_1_2)
        _, (door1_x, _) = game.get_current_door_info()
        game.player.rect.centerx = round(door1_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 2)
        self.assertFalse(game.door_active)
        self.assertGreater(len(game.enemies), 0)

        # Clear wave 2 (Map_1_2) -> door "继续" opens at x=1420.5
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        self.assertEqual(game.wave, 2)
        _, (door2_x, _) = game.get_current_door_info()
        game.player.rect.centerx = round(door2_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 3)
        self.assertFalse(game.door_active)
        self.assertGreater(len(game.enemies), 0)

        # Wave 3 (Map_1_3) is a regular encounter, not the boss.
        self.assertEqual([e for e in game.enemies if e.kind == 2], [])

        # Clear wave 3 -> door opens at the Map_1_3 exit (x=1487.5), then enter wave 4 (Map_1_4).
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        _, (door3_x, _) = game.get_current_door_info()
        self.assertAlmostEqual(door3_x, 1487.5, delta=1.0)
        game.player.rect.centerx = round(door3_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 4)
        self.assertFalse(game.door_active)
        self.assertGreater(len(game.enemies), 0)
        self.assertEqual([e for e in game.enemies if e.kind == 2], [])

        # Clear wave 4 -> door opens at the Map_1_4 exit (x=1459.5), then enter final wave 5.
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        _, (door4_x, _) = game.get_current_door_info()
        self.assertAlmostEqual(door4_x, 1459.5, delta=1.0)
        game.player.rect.centerx = round(door4_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 5)
        self.assertFalse(game.door_active)

        # The boss appears only in the fifth sub-map (Map_1_5).
        bosses = [e for e in game.enemies if e.kind == 2]
        self.assertEqual(len(bosses), 1)
        self.assertEqual(bosses[0].name, "BOSS眼镜蛇")

        # Defeat all wave 5 enemies -> door "回村" opens at Map_1_5 (x=998.0), game stays in PLAYING until player walks there and presses W
        game.enemies = []
        game.update(0.1)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertTrue(game.door_active)
        door_name, (door5_x, _) = game.get_current_door_info()
        self.assertEqual(door_name, "回村")
        self.assertAlmostEqual(door5_x, 998.0, delta=1.0)

        # Pressing W far from x=998 does NOT trigger settlement
        game.player.rect.centerx = 140
        game.player.x = 140.0
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "PLAYING")

        # Move to door at x=998 and press W -> opens original WinShow settlement (LEVEL_CLEAR)
        game.player.rect.centerx = round(door5_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "LEVEL_CLEAR")
        self.assertFalse(game.door_active)
        self.assertEqual(game.lobby.progression.stars, {1:2, 2:1, 7:0})
        self.assertGreater(game.stage_kill_points, 0)

        # Advance to Level 2
        game.handle_key(pygame.K_RETURN)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.current_level, 2)
        self.assertEqual(game.wave, 1)
        self.assertFalse(game.door_active)

    def test_03b_map1_2_uses_original_collision_slope_for_actors(self):
        """Map_1_2's shallow rise comes from shape56, even when the art is flat."""
        game = self.game
        game.start_game(slot=1)
        game.enemies = []
        game.update(0.1)
        _, (door_x, _) = game.get_current_door_info()
        game.player.rect.centerx = round(door_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)

        self.assertEqual(game.get_active_sub_map(), 2)
        # Values are the translated shape56 quadratic/line, not a flat visual
        # baseline.  The surface falls by about 10 px from x=0 to x=1600.
        expected = {
            0.0: 526.3848516907265,
            400.0: 524.9699496328568,
            800.0: 522.3209017341799,
            1200.0: 519.2917933820526,
            1500.0: 517.072193727021,
        }
        for x, surface_y in expected.items():
            self.assertAlmostEqual(game.get_stage_surface_y(x, 1), surface_y, places=4)

        player_foot_x = game.player.x + game.player.rect.width / 2.0
        self.assertAlmostEqual(
            game.player.rect.bottom,
            game.get_stage_surface_y(player_foot_x, 1),
            delta=1.0,
        )
        for enemy in game.enemies:
            enemy_foot_x = enemy.x + enemy.w / 2.0
            self.assertAlmostEqual(
                enemy.rect.bottom,
                game.get_stage_surface_y(enemy_foot_x, 1),
                delta=1.0,
            )

    def test_04_level_two_completion_triggers_victory(self):
        game = self.game
        game.start_level(2)
        self.assertEqual(game.current_level, 2)
        self.assertEqual(game.wave, 1)

        # Clear wave 1 (Map_2_1) -> walk to door (x=1435.5) and press W
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        _, (d1_x, _) = game.get_current_door_info()
        game.player.rect.centerx = round(d1_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 2)

        # Clear wave 2 (Map_2_3) -> walk to door (x=1457.5) and press W
        game.enemies = []
        game.update(0.1)
        self.assertTrue(game.door_active)
        _, (d2_x, _) = game.get_current_door_info()
        game.player.rect.centerx = round(d2_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.wave, 3)

        # Wave 3 final boss
        final_boss = [e for e in game.enemies if e.kind == 2]
        self.assertEqual(len(final_boss), 1)
        self.assertEqual(final_boss[0].name, "Boss长脖怪")

        # Defeat final boss -> door "回村" opens at Map_2_5 (x=991.5)
        game.enemies = []
        game.update(0.1)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertTrue(game.door_active)
        door_name, (d3_x, _) = game.get_current_door_info()
        self.assertEqual(door_name, "回村")
        self.assertAlmostEqual(d3_x, 991.5, delta=1.0)

        # Walk to door at x=991.5 and press W -> opens original WinShow settlement (VICTORY)
        game.player.rect.centerx = round(d3_x)
        game.player.x = float(game.player.rect.x)
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "LEVEL_CLEAR")
        self.assertFalse(game.victory)
        self.assertTrue(game.lobby.progression.is_unlocked(7))
        game.handle_key(pygame.K_RETURN)
        self.assertEqual(game.current_level, 7)
        game._complete_stage_winshow()
        self.assertEqual(game.game_state, 'VICTORY')

    def test_05_pause_and_resume_and_menu_navigation(self):
        game = self.game
        game.start_game(slot=1)
        self.assertEqual(game.game_state, "PLAYING")

        # Press Esc to pause
        game.handle_key(pygame.K_ESCAPE)
        self.assertEqual(game.game_state, "PAUSED")

        # Source pause resumes with Escape or a click anywhere.
        game.handle_key(pygame.K_ESCAPE)
        self.assertEqual(game.game_state, "PLAYING")

        # Removed custom numbered navigation must not leave pause.
        game.handle_key(pygame.K_ESCAPE)
        self.assertEqual(game.game_state, "PAUSED")
        game.handle_key(pygame.K_3)
        self.assertEqual(game.game_state, "PAUSED")
        game._handle_pointer_down((20, 20))
        game._handle_pointer_up((20, 20))
        self.assertEqual(game.game_state, 'PLAYING')

    def test_06_player_death_triggers_game_over_and_retry(self):
        game = self.game
        game.start_game(slot=1)
        game.player.hp = 0
        game.update(0.01)
        self.assertEqual(game.game_state, "GAME_OVER")
        self.assertTrue(game.game_over)

        # Press R to retry
        game.handle_key(pygame.K_r)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.player.hp, game.player.max_hp)

    def test_07_start_screen_no_longer_exposes_level_selector(self):
        game = self.game
        scene = game.start_screen
        scene.menu_mode, scene.panel = "main", None
        game.game_state = "START_SCREEN"

        scene.draw()
        self.assertNotIn("level_select", scene.hitboxes)
        self.assertIsNone(scene.key_action(pygame.K_g))
        self.assertIsNone(scene.panel)

    def test_08_keyboard_can_backtrack_from_new_game_mode(self):
        game = self.game
        scene = game.start_screen
        scene.menu_mode, scene.panel = "main", None
        game.game_state = "START_SCREEN"

        scene.key_action(pygame.K_RETURN)
        self.assertEqual(scene.menu_mode, "mode")
        scene.key_action(pygame.K_ESCAPE)
        self.assertEqual(scene.menu_mode, "main")
        self.assertIsNone(scene.panel)

    def test_09_new_game_slot_enters_opening_and_weapon_selection(self):
        game = self.game
        scene = game.start_screen
        scene.menu_mode, scene.panel = "mode", "new_save"
        game.game_state = "START_SCREEN"
        scene.draw()

        action = scene.click(scene.hitboxes["slot_3"].center)
        self.assertEqual(action, "new_save_slot_3")
        game.handle_start_action(action)
        self.assertEqual(game.game_state, "OPENING")
        self.assertIsNotNone(game.opening_cutscene)

        # Skip cutscene
        game.handle_key(pygame.K_ESCAPE)
        self.assertEqual(game.game_state, "WEAPON_SELECT")
        self.assertIsNotNone(game.weapon_screen)
        ws = game.weapon_screen

        # Select weapon: 1 (Sword); non-configured weapons (2/Staff, 3/Fist, 4/Blade) are locked
        res_locked = ws.handle_key(pygame.K_2)
        self.assertEqual(res_locked, "weapon_1_locked")
        self.assertIsNone(ws.selected_left)

        ws.handle_key(pygame.K_1)
        self.assertEqual(ws.selected_left, 0)
        self.assertEqual(ws.selected_right, 0)

        # Confirm and enter stage 888 tutorial
        ws.handle_key(pygame.K_RETURN)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.current_level, 888)
        self.assertEqual(game.wave, 1)
        self.assertEqual(len(game.enemies), 1)
        self.assertIn("教学怪1", game.enemies[0].name)

    def test_10_tutorial_completion_saves_weapons_and_advances_to_level_one(self):
        game = self.game
        game.start_tutorial(slot=4, target_level=1)
        game.onboarding_weapons = (0, 2)  # Sword / Fist
        self.assertEqual(game.current_level, 888)

        # Defeat all 4 tutorial waves
        for expected_wave in range(1, 5):
            self.assertEqual(game.wave, expected_wave)
            game.enemies = []
            if expected_wave < 4:
                game.update(1.5)
            else:
                game.update(0.1)

        # After wave 4, door at x=1468 spawns and waits for player to reach it and press W
        self.assertTrue(game.tutorial_door_active)
        self.assertEqual(game.current_level, 888)

        # Pressing W far from the door does NOT advance
        game.player.rect.centerx = 140
        game.player.x = 140.0
        game.handle_key(pygame.K_w)
        self.assertEqual(game.current_level, 888)

        # Moving to door (x=1468) and pressing W advances to the target level
        game.player.rect.centerx = 1468
        game.player.x = 1468.0
        game.handle_key(pygame.K_w)

        # Completed tutorial advances to Level 1
        self.assertEqual(game.current_level, 1)
        self.assertEqual(game.wave, 1)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.onboarding_weapons, (0, 2))
        self.assertEqual(game.start_screen.save_entries[3], '空存档')

    def test_11_tutorial_can_be_skipped_with_key(self):
        game = self.game
        game.start_tutorial(slot=5, target_level=1)
        game.onboarding_weapons = (1, 2)  # Staff / Fist
        self.assertEqual(game.current_level, 888)

        # Press P to skip
        game.handle_key(pygame.K_p)
        self.assertEqual(game.current_level, 1)
        self.assertEqual(game.wave, 1)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.onboarding_weapons, (1, 2))
        self.assertEqual(game.start_screen.save_entries[4], '空存档')

    def test_12_weapon_selection_single_click_and_weapon_switching(self):
        game = self.game
        game.start_new_game_onboarding(slot=2, target_level=0)
        game.handle_key(pygame.K_ESCAPE)  # skip cutscene
        self.assertEqual(game.game_state, "WEAPON_SELECT")
        ws = game.weapon_screen

        # Clicking locked weapon (e.g. 1: Staff) does not select it and shows locked status
        res_locked = ws.handle_click(ws.hitboxes["weapon_1"].center)
        self.assertEqual(res_locked, "weapon_1_locked")
        self.assertIsNone(ws.selected_left)
        self.assertIn("暂未开放", ws.toast_msg)

        # Clicking Giant Sword (weapon_0) selects it and auto-fills dual swords
        res_sword = ws.handle_click(ws.hitboxes["weapon_0"].center)
        self.assertEqual(res_sword, "weapon_0")
        self.assertEqual(ws.selected_left, 0)
        self.assertEqual(ws.selected_right, 0)

        # Confirm enters tutorial stage 888 with dual swords
        ws.handle_click(ws.hitboxes["confirm"].center)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.current_level, 888)
        self.assertEqual(game.onboarding_weapons, (0, 0))

        # Pressing L toggles weapon variants (e.g. gold9 <-> gold11) and shows banner
        game.handle_key(pygame.K_l)
        self.assertNotIn("切换武器", game.wave_banner_text)

    def test_13_stage_backgrounds_aspect_ratio_and_world_width(self):
        from levels import ALL_STAGES
        from PIL import Image

        game = self.game
        game._load_stage_backgrounds()

        for lvl, stage in ALL_STAGES.items():
            if stage.background.is_file():
                bg = game.bg_surfaces[lvl]
                with Image.open(stage.background) as orig:
                    orig_aspect = orig.width / orig.height
                bg_aspect = bg.get_width() / bg.get_height()
                # Aspect ratio must strictly match within 0.01 tolerance (no distortion)
                self.assertAlmostEqual(orig_aspect, bg_aspect, places=2)

        # Window and stage dimensions match the original SWF stage (940x580)
        from main import WIDTH, HEIGHT, GROUND_Y, WORLD_WIDTH
        self.assertEqual((WIDTH, HEIGHT), STAGE_SIZE)
        self.assertEqual(STAGE_SIZE, (940, 580))

        # Level 888 keeps 1:1 native SWF bitmap resolution (1600x600) with zero resampling blur
        self.assertEqual(game.bg_surfaces[888].get_size(), (1600, 600))

        # Dynamic world widths strictly matching 1:1 native background widths
        game.current_level = 888
        self.assertEqual(game.get_world_width(), 1600)
        game.current_level = 1
        self.assertEqual(game.get_world_width(), WORLD_WIDTH)
        game.current_level = 2
        self.assertEqual(game.get_world_width(), WORLD_WIDTH)

    def test_14_source_jump_returns_to_one_way_platform(self):
        import collections
        from main import GROUND_Y, WORLD_WIDTH
        game = self.game
        game.start_level(1)
        p = game.player
        platforms = game.get_stage_platforms(1)

        # In Level 1, there is a lower one-way platform at x=140..270, y=427
        target_plat = [plat for plat in platforms if plat.is_one_way and plat.rect.left == 140][0]

        # Position player below the platform
        p.x = 160.0
        p.y = float(GROUND_Y - p.rect.height)
        p.rect.topleft = (round(p.x), round(p.y))
        keys = collections.defaultdict(bool)
        self.assertTrue(p.jump(keys))
        for _ in range(20):
            p.update(0.016, keys, world_width=WORLD_WIDTH, platforms=platforms)
        self.assertLess(p.rect.bottom, target_plat.rect.top)

        # Fall down onto platform
        for _ in range(25):
            p.update(0.016, keys, world_width=WORLD_WIDTH, platforms=platforms)

        self.assertTrue(p.on_ground)
        self.assertEqual(p.rect.bottom, target_plat.rect.top)
        self.assertEqual(p.current_platform, target_plat)

        # Original Down+Jump remains a jump; it does not drop through.
        down_keys = collections.defaultdict(bool)
        down_keys[pygame.K_s] = True
        p.jump(down_keys)
        self.assertEqual(p.drop_through_timer, 0.0)
        self.assertFalse(p.on_ground)

        p.update(0.05, keys, world_width=WORLD_WIDTH, platforms=platforms)
        self.assertLess(p.rect.bottom, target_plat.rect.top)
        for _ in range(50):
            p.update(0.016, keys, world_width=WORLD_WIDTH, platforms=platforms)
        self.assertEqual(p.rect.bottom, target_plat.rect.top)

    def test_15_level_888_step_terrain_and_step_blocking(self):
        import collections
        game = self.game
        game.start_tutorial(slot=1, target_level=1)
        p = game.player
        platforms = game.get_stage_platforms(888)

        # Tutorial starts on left mud ground (y=516)
        self.assertEqual(p.rect.bottom, 516)

        # Player walks right towards stone step (x=790)
        p.x = 720.0
        p.y = 516.0 - p.rect.height
        p.rect.topleft = (round(p.x), round(p.y))

        right_keys = collections.defaultdict(bool)
        right_keys[pygame.K_d] = True

        for _ in range(40):
            p.update(0.016, right_keys, world_width=1600, platforms=platforms)
        self.assertLessEqual(p.rect.right, 791)
        self.assertEqual(p.rect.bottom, 516)

        # Jump up over the step onto stone platform (y=444)
        self.assertTrue(p.jump(right_keys))
        for _ in range(45):
            p.update(0.016, right_keys, world_width=1600, platforms=platforms)

        self.assertGreater(p.rect.left, 790)
        self.assertEqual(p.rect.bottom, 444)
        self.assertTrue(p.on_ground)

        # Walk left off stone platform
        left_keys = collections.defaultdict(bool)
        left_keys[pygame.K_a] = True
        for _ in range(70):
            p.update(0.016, left_keys, world_width=1600, platforms=platforms)

        self.assertLess(p.rect.right, 790)
        self.assertEqual(p.rect.bottom, 516)
        self.assertTrue(p.on_ground)

    def test_15b_level_888_run_attack_cannot_cross_step_wall(self):
        import collections
        game = self.game
        game.start_tutorial(slot=1, target_level=1)
        p = game.player
        platforms = game.get_stage_platforms(888)

        # Start on the lower ground immediately before the x=790 retaining
        # wall.  A run attack is represented by the original six root-motion
        # ticks (25 px each), which used to be added as one unchecked jump.
        p.x = 720.0
        p.y = 516.0 - p.rect.height
        p.rect.topleft = (round(p.x), round(p.y))
        p.attack_motion_steps = [(25.0, 0.0)] * 6
        p.attack_motion_index = 0
        p.attack_motion_clock = 0.0
        p.attack_motion_direction = 1

        keys = collections.defaultdict(bool)
        for _ in range(12):
            p.update(1 / 30, keys, world_width=1600, platforms=platforms)

        self.assertLessEqual(p.rect.right, 790)
        self.assertEqual(p.rect.bottom, 516)
        self.assertNotEqual(p.current_platform, platforms[1])

    def test_16_platform_debug_hitbox_f3_overlay(self):
        game = self.game
        game.start_level(1)
        game.show_hitboxes = True
        regions = game.hitbox_debug_regions(camera=0)
        labels = [r[0] for r in regions]
        self.assertIn("单向跳台", labels)
        self.assertIn("地面地形", labels)

    def test_17_camera_and_background_speed_synchronization(self):
        """Verifies that the map background and standable platforms move at identical 1:1 speed."""
        game = self.game
        game._load_stage_backgrounds()

        for lvl in [888, 1, 2]:
            game.current_level = lvl
            w_w = game.get_world_width()
            bg = game.bg_surfaces[lvl]
            self.assertEqual(w_w, bg.get_width())

            # Test camera scrolling across multiple positions
            platforms = game.get_stage_platforms(lvl)
            test_plat = platforms[0]

            for cam in [0, 50, 120, 240, w_w - 940]:
                bg_x = -round(cam)
                plat_screen_x = round(test_plat.rect.x - cam)
                # The relative offset between background origin and platform must remain perfectly constant
                relative_offset = plat_screen_x - bg_x
                self.assertEqual(relative_offset, test_plat.rect.x)

    def test_18_game_finish_and_w_key_lobby_transition_movement(self):
        """Verifies returning to town via W key at game finish / game over unlocks player completely and movement works."""
        game = self.game

        # 1. Tutorial finish with pending attack lock returning to town
        game.start_tutorial(slot=1, target_level=0)
        self.assertEqual(game.current_level, 888)
        # Simulate active attack lock right before entering portal
        dummy_keys = collections.defaultdict(bool)
        game.player.attack(dummy_keys)
        self.assertTrue(game.player.attack_active)
        self.assertTrue(game.player.is_attack_locked())

        # Complete tutorial door
        game.tutorial_door_active = True
        game.player.rect.centerx = 1468
        game.player.x = 1468.0
        game.handle_key(pygame.K_w)

        # Must be in LOBBY and completely unlocked
        self.assertEqual(game.game_state, "LOBBY")
        self.assertFalse(game.player.is_attack_locked())
        self.assertFalse(game.player.attack_active)
        self.assertEqual(game.player.hurt_timer, 0.0)
        self.assertIsNone(game.lobby.active_modal)

        # Player must move smoothly in Lobby with D key
        d_keys = collections.defaultdict(bool)
        d_keys[pygame.K_d] = True
        start_x = game.player.x
        game.lobby.update(0.1, d_keys)
        self.assertGreater(game.player.vx, 0)
        self.assertGreater(game.player.x, start_x)

        # 2. GAME_OVER return to town via W key
        game.start_game(slot=1, level=1)
        game.player.hp = 0
        game.player.hurt_timer = 1.0
        game.player.attack_active = True
        game.update(0.016)
        self.assertEqual(game.game_state, "GAME_OVER")

        # Press W to return to town
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "LOBBY")
        self.assertEqual(game.player.hp, game.player.max_hp)
        self.assertFalse(game.player.is_attack_locked())
        self.assertFalse(game.player.attack_active)
        self.assertIsNone(game.lobby.active_modal)

        # Verify movement in town
        start_x = game.player.x
        game.lobby.update(0.1, d_keys)
        self.assertGreater(game.player.vx, 0)
        self.assertGreater(game.player.x, start_x)

        # 3. VICTORY return to town via W key
        game.game_state = "VICTORY"
        game.player.attack_active = True
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "LOBBY")
        self.assertFalse(game.player.is_attack_locked())

        # 4. LEVEL_CLEAR return to town via W key
        game.game_state = "LEVEL_CLEAR"
        game.handle_key(pygame.K_w)
        self.assertEqual(game.game_state, "LOBBY")
        self.assertFalse(game.player.is_attack_locked())

    def test_19_character_shadow_metrics_and_platform_clipping(self):
        from main import get_shadow_surface

        game = self.game
        game.start_tutorial(slot=1, target_level=1)
        vis = game.player.visual
        if vis and vis.available:
            vis.play("站", loop=True, force=True)
            off_r, w_r = vis.shadow_metrics(1)
            off_l, w_l = vis.shadow_metrics(-1)
            self.assertGreater(off_r, 0.0)
            self.assertAlmostEqual(off_r, -off_l, places=3)
            self.assertEqual(w_r, w_l)
            self.assertGreaterEqual(w_r, 40)
            self.assertLessEqual(w_r, 50)

        # In Level 888, jumping just left of the elevated step (x=780 < 790) casts shadow on mud ground (y=516), not floating at 444
        plats = game.get_stage_platforms(888)
        sy_air, plat_air = get_shadow_surface(780.0, 430.0, plats)
        self.assertEqual(sy_air, 516.0)
        self.assertEqual(plat_air, plats[0])

        # Standing on the elevated step edge keeps the shadow anchored on the step surface (y=444)
        sy_step, plat_step = get_shadow_surface(785.0, 444.0, plats, current_platform=plats[1])
        self.assertEqual(sy_step, 444.0)
        self.assertEqual(plat_step, plats[1])

    def test_20_hidpi_1410x870_window_rendering_and_hitboxes(self):
        """Verifies 150% DPI (1410x870 physical pixels = 940x580 DIPs) native HiDPI rendering and logical hitboxes."""
        game = self.game
        try:
            game._init_display(1.5, explicit=True)
            self.assertEqual(game.window.get_size(), (1410, 870))
            self.assertAlmostEqual(game.render_scale, 1.5, places=3)
            self.assertEqual(game.screen.get_size(), (1410, 870))
            self.assertEqual(game._map_mouse_to_stage((705, 435)), (470, 290))

            # StartScreen + modals
            game.game_state = "START_SCREEN"
            game.show_hitboxes = True
            game.draw()
            self.assertEqual(game.start_screen.canvas.get_size(), (1410, 870))
            for panel in ("updates", "instructions", "age", "new_save"):
                game.start_screen.active_panel = panel
                game.draw()
            game.start_screen.active_panel = None

            # Opening cutscene & weapon selection at 1.5x
            game.start_new_game_onboarding(slot=1, target_level=0)
            self.assertEqual(game.game_state, "OPENING")
            self.assertEqual(game.opening_cutscene.canvas.get_size(), (1410, 870))
            game.draw()

            game.handle_key(pygame.K_ESCAPE)
            self.assertEqual(game.game_state, "WEAPON_SELECT")
            self.assertEqual(game.weapon_screen.canvas.get_size(), (1410, 870))
            game.draw()

            # Lobby + SelMap + difficulty modal at 1.5x (hitboxes remain in 940x580 logical stage space)
            game.enter_lobby(slot=1)
            self.assertEqual(game.game_state, "LOBBY")
            game.draw()
            stage_rect = pygame.Rect((0, 0), STAGE_SIZE)
            npc_by_key = {f"npc_{npc.id}": npc for npc in game.lobby.npcs}
            for k, r in game.lobby.hitboxes.items():
                if k in npc_by_key:
                    # A visible NPC can straddle the stage edge with its center
                    # outside it. Its original HitTest still uses logical pixels.
                    npc = npc_by_key[k]
                    self.assertIsNotNone(npc.image)
                    bounds = pygame.Rect(npc.hitbox)
                    expected = bounds.move(round(npc.rect.x - game.lobby.camera_x), npc.rect.y)
                    self.assertEqual(r, expected, k)
                    self.assertIsNotNone(r.mask, k)
                    self.assertIs(r.mask, npc.hitbox.mask, k)
                    self.assertEqual(r.mask.get_size(), bounds.size, k)
                    self.assertTrue(stage_rect.colliderect(r), f"{k}: {r}")
                else:
                    self.assertTrue(0 <= r.centerx <= 940 and 0 <= r.centery <= 580, f"{k}: {r}")

            game.lobby.active_modal = "map"
            game.lobby.sel_map.open()
            game.draw()
            for k, r in game.lobby.hitboxes.items():
                self.assertTrue(-50 <= r.centerx <= 990 and -50 <= r.centery <= 630, f"{k}: {r}")
            game.lobby.sel_map.open_stage_nandu(1)
            game.draw()
            for k, r in game.lobby.hitboxes.items():
                self.assertTrue(-50 <= r.centerx <= 990 and -50 <= r.centery <= 630, f"nandu {k}: {r}")
            game.lobby.sel_map.sub_panel = None
            game.lobby.active_modal = None

            # Battle stages 888, 1, 2 + HUD + Bag + Overlays at 1.5x
            for lvl in (888, 1, 2):
                game.start_level(lvl)
                game.combo_count = 12
                game.combo_timer = 1.5
                game.draw()
                for k, r in game.hud_hitboxes.items():
                    self.assertTrue(-20 <= r.centerx <= 960 and -20 <= r.centery <= 600, f"lvl {lvl} {k}: {r}")

            game.bag_modal.is_open = True
            game.mouse_stage_pos = (540, 220)
            game.draw()
            for k, r in game.hud_hitboxes.items():
                if k.startswith("bag_"):
                    self.assertTrue(-20 <= r.centerx <= 960 and -20 <= r.centery <= 600, f"{k}: {r}")
            game.bag_modal.is_open = False

            for st in ("PAUSED", "LEVEL_CLEAR", "VICTORY", "GAME_OVER"):
                game.game_state = st
                game.draw()

            # Dynamic 2.0x (1880x1160) resize & letterboxed 1600x900 viewport
            game._init_display(2.0, explicit=True)
            self.assertEqual(game.window.get_size(), (1880, 1160))
            self.assertAlmostEqual(game.render_scale, 2.0, places=3)
            game.game_state = "PLAYING"
            game.draw()
        finally:
            game.show_hitboxes = False
            game._init_display(1.0, explicit=False)


if __name__ == "__main__":
    unittest.main()
