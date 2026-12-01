"""Scaled font cache survives pygame font subsystem restarts."""

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from hidpi import get_scaled_cjk_font


class HiDPIFontTests(unittest.TestCase):
    def test_cached_fonts_are_recreated_after_font_quit_and_init(self):
        for prefer_simsun in (False, True):
            with self.subTest(prefer_simsun=prefer_simsun):
                first = get_scaled_cjk_font(13, 1.5, prefer_simsun=prefer_simsun)
                self.assertIs(first, get_scaled_cjk_font(13, 1.5, prefer_simsun=prefer_simsun))
                pygame.font.quit()
                pygame.font.init()
                restored = get_scaled_cjk_font(13, 1.5, prefer_simsun=prefer_simsun)
                self.assertIsNot(restored, first)
                self.assertIs(restored, get_scaled_cjk_font(13, 1.5, prefer_simsun=prefer_simsun))
                rendered = restored.render("城镇 HP:100", True, (255, 255, 255))
                self.assertGreater(rendered.get_width(), 0)
                self.assertGreater(rendered.get_height(), 0)


if __name__ == "__main__":
    unittest.main()
