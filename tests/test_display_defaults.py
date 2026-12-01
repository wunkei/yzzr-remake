"""Default to the original physical stage while preserving explicit scaling."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from main import Game


class DisplayDefaultTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_system_dpi_does_not_enlarge_default_stage(self):
        for dpi_scale in (1.0, 1.5, 2.0):
            with self.subTest(dpi_scale=dpi_scale):
                with patch("main._enable_windows_dpi_awareness", return_value=dpi_scale) as awareness:
                    game = Game()
                awareness.assert_called_once_with()
                self.assertEqual(game.default_scale, 1.0)
                self.assertEqual(game.window.get_size(), (940, 580))
                self.assertEqual(game.screen.get_size(), (940, 580))
                self.assertEqual(game.render_scale, 1.0)
                self.assertIs(game.screen, game.window)
                self.assertEqual(game.stage_offset, (0, 0))

    def test_explicit_window_scale_remains_available(self):
        for scale, size in ((1.5, (1410, 870)), (2.0, (1880, 1160))):
            with self.subTest(scale=scale):
                with patch("main._enable_windows_dpi_awareness", return_value=1.25) as awareness:
                    game = Game(window_scale=scale)
                awareness.assert_called_once_with()
                self.assertEqual(game.default_scale, scale)
                self.assertEqual(game.window.get_size(), size)
                self.assertEqual(game.screen.get_size(), size)
                self.assertEqual(game.render_scale, scale)
                self.assertIs(game.screen, game.window)

    def test_dpi_awareness_is_initialized_before_creating_window(self):
        calls = []
        create_display = pygame.display.set_mode

        def enable_awareness():
            calls.append("dpi_awareness")
            return 1.5

        def set_mode(*args, **kwargs):
            self.assertIn("dpi_awareness", calls)
            calls.append("create_display")
            return create_display(*args, **kwargs)

        with (
            patch("main._enable_windows_dpi_awareness", side_effect=enable_awareness),
            patch("pygame.display.set_mode", side_effect=set_mode),
        ):
            Game()
        self.assertEqual(calls[0], "dpi_awareness")
        self.assertIn("create_display", calls)


if __name__ == "__main__":
    unittest.main()
