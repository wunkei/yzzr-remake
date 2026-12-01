"""Real loading work, original progress artwork, and responsive scene changes."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import sel_map

from loading_progress import LoadingProgress, LoadingStatus, loading_checkpoint
from loading_screen import OriginalLoadingScreen
from main import Game


class LoadingProgressTests(unittest.TestCase):
    def test_progress_tracks_work_and_waiting_never_advances_it(self):
        elapsed = [0.0]
        displayed, pumps = [], []
        progress = LoadingProgress(2, lambda state, time: displayed.append(state.percent),
                                   lambda: pumps.append(True), now=lambda: elapsed[0])
        def first():
            loading_checkpoint(1, 2)
            elapsed[0] = 5.0
            loading_checkpoint()
            self.assertEqual(progress.status.percent, 25)
            loading_checkpoint(1, 4)
            self.assertEqual(progress.status.percent, 25)
        progress.run(first)
        self.assertEqual(progress.status.percent, 50)
        self.assertNotIn(100, displayed)
        progress.run(lambda: None)
        self.assertEqual(displayed[-1], 100)
        self.assertEqual(displayed, sorted(displayed))
        self.assertGreaterEqual(len(pumps), 6)

    def test_failed_task_never_reports_completion_or_leaks_callback(self):
        displayed = []
        progress = LoadingProgress(1, lambda state, time: displayed.append(state.percent), lambda: None)
        def fail():
            loading_checkpoint(1, 1)
            raise OSError("unreadable asset")
        with self.assertRaisesRegex(OSError, "unreadable asset"):
            progress.run(fail)
        self.assertEqual(progress.completed, 0)
        self.assertNotIn(100, displayed)
        loading_checkpoint(1, 1)
        self.assertEqual(progress.completed, 0)


class OriginalLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_original_mask_and_animation_are_scaled_and_lazy(self):
        view = OriginalLoadingScreen()
        mask = view.manifest["bar"]["progress_mask"]
        for scale in (1.0, 1.5, 2.0):
            canvas = pygame.Surface((round(940 * scale), round(580 * scale)))
            for done in (0, 1, 2):
                view.draw(canvas, LoadingStatus(done, 2), 0, scale)
                self.assertLessEqual(abs(view.fill_clip.width - mask["size"][0] * done / 2 * scale), 1)
                self.assertEqual(view.last_frame, 1)
                self.assertEqual(view.last_percent, done * 50)
        self.assertEqual(view.last_status_text, "加载完成")
        canvas = pygame.Surface((940, 580))
        canvas.fill((255, 0, 0))
        view.draw(canvas, LoadingStatus(1, 2), 2 / 27)
        self.assertEqual(canvas.get_at((0, 0))[:3], (51, 51, 51))
        self.assertEqual(view.last_frame, 3)
        self.assertLess(len(view._images), 10)
        self.assertEqual(view.manifest["source"]["symbol"], "src.Load")

    def test_first_map_open_loads_before_presenting_and_cached_open_is_immediate(self):
        game = self.game
        game.enter_lobby()
        bank = sel_map._SelMapAssetBank()
        states = []
        original = game._draw_loading
        def capture(state, elapsed):
            states.append(state.percent)
            original(state, elapsed)
        with patch("lobby.SEL_MAP_ASSETS", bank), patch("sel_map.ASSETS", bank):
            with patch.object(game, "_draw_loading", capture):
                game.lobby.open_map()
            self.assertTrue(bank.loaded)
            self.assertEqual(states[0], 0)
            self.assertEqual(states[-1], 100)
            self.assertEqual(game.lobby.active_modal, "sel_map")
            self.assertTrue(game.lobby.hitboxes)
            with patch.object(game, "_load_scene") as load_scene:
                game.lobby.open_map()
            load_scene.assert_not_called()
        game.lobby.active_modal = None

    def test_source_tips_rotate_every_135_ticks(self):
        view = OriginalLoadingScreen()
        canvas = pygame.Surface((940, 580))
        message = view.manifest["tips"]["messages"][0]
        with patch.object(view._tip_rng, "choice", return_value=message) as choose:
            view.draw(canvas, LoadingStatus(0, 2), 4.99)
            choose.assert_not_called()
            view.draw(canvas, LoadingStatus(0, 2), 5.0)
            self.assertEqual(view.last_tip, message)
            choose.assert_called_once()
            view.draw(canvas, LoadingStatus(0, 2), 5.01)
            choose.assert_called_once()

    def test_startup_reaches_ready_title_with_intermediate_progress(self):
        states = []
        original = OriginalLoadingScreen.draw
        def capture(view, surface, state, elapsed, scale):
            states.append(state.percent)
            original(view, surface, state, elapsed, scale)
        with patch.object(OriginalLoadingScreen, "draw", capture):
            game = Game()
        self.assertEqual(states[0], 0)
        self.assertEqual(states[-1], 100)
        self.assertTrue(any(0 < value < 100 for value in states))
        self.assertEqual(states, sorted(states))
        self.assertEqual(game.game_state, "START_SCREEN")
        self.assertFalse(game._active_loading)
        self.assertIn("new_game", game.start_screen.hitboxes)

    def test_scene_loads_consume_input_and_prepare_first_frame_without_simulating(self):
        game = self.game
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_b))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(440, 550)))
        game.enter_lobby()
        self.assertEqual(game.game_state, "LOBBY")
        self.assertFalse(game.bag_modal.is_open)
        self.assertFalse(pygame.event.get((pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN)))
        self.assertIsNone(game._pointer_press)
        with patch.object(game, "update", side_effect=AssertionError("Loading advanced combat")):
            game.start_level(7)
        self.assertEqual(game.current_level, 7)
        self.assertEqual(game.game_state, "PLAYING")
        self.assertEqual(game.volcano_encounter.ticks, 0)
        self.assertEqual(game.stage_elapsed_time, 0)
        self.assertEqual(game.loading_screen.last_percent, 100)
        self.assertFalse(game._active_loading)
        import monster_system
        self.assertIn("volcano_dinosaur3", monster_system._SPRITES_CACHE)
        self.assertIn("volcano_dinosaur4", monster_system._SPRITES_CACHE)

    def test_loading_accepts_resize_and_close(self):
        game = self.game
        self.addCleanup(game._init_display, 1.0, explicit=True)
        pygame.event.post(pygame.event.Event(pygame.VIDEORESIZE, size=(1200, 700)))
        game._pump_loading_events()
        self.assertEqual(game.window.get_size(), (1200, 700))
        self.assertGreater(game.stage_offset[0], 0)
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        with patch("pygame.quit") as quit_game, self.assertRaises(SystemExit):
            game._pump_loading_events()
        quit_game.assert_called_once()

    def test_scene_draw_preparation_does_not_present_gameplay(self):
        game = self.game
        game.start_game()
        with patch.object(game, "_present") as present:
            game._prepare_scene_frame("PLAYING")
        present.assert_not_called()


if __name__ == "__main__":
    unittest.main()
