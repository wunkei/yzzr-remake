"""Only the lava demon uses the portrait cropped from its source frame."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame
from PIL import Image
import hud_and_bag

ROOT = Path(__file__).resolve().parents[1]


class VolcanoBossPortraitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))
        hud_and_bag.ASSETS.ensure_loaded()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_portrait_pixels_are_source_head_crop(self):
        data = json.loads((ROOT / "python_assets/volcano/boss_portrait.json").read_text(encoding="utf-8"))
        with Image.open(ROOT / "python_assets" / data["native_frame"]) as source, Image.open(ROOT / "python_assets" / data["output"]) as portrait:
            expected = source.crop(data["crop"]).convert("RGBA")
            self.assertEqual(portrait.convert("RGBA").tobytes(), expected.tobytes())
            self.assertEqual(portrait.size, (175, 175))

    def test_runtime_selects_portrait_by_monster_id(self):
        assets = hud_and_bag.ASSETS
        fonts = {"small": pygame.font.Font(None, 14), "mid": pygame.font.Font(None, 18)}
        canvas = pygame.Surface((940, 120), pygame.SRCALPHA)
        for monster_id, name, expected in ((23, "熔岩魔", "hud/boss_portrait_23"),
                                            (3, "BOSS眼镜蛇", "hud/boss_portrait_1"),
                                            (6, "Boss长脖怪", "hud/boss_portrait_2")):
            with self.subTest(monster_id=monster_id):
                boss = SimpleNamespace(monster_id=monster_id, name=name, hp=100, max_hp=100, level=5)
                with patch("hud_and_bag.scale_surface_cached", wraps=hud_and_bag.scale_surface_cached) as scale:
                    hud_and_bag.OriginalHUD().draw_boss_hud(canvas, boss, fonts, 0.0)
                sources = [call.args[0] for call in scale.call_args_list]
                self.assertTrue(any(source is assets.surfaces[expected] for source in sources))
                for other in ("hud/boss_portrait_1", "hud/boss_portrait_2", "hud/boss_portrait_23"):
                    if other != expected:
                        self.assertFalse(any(source is assets.surfaces[other] for source in sources))


if __name__ == "__main__":
    unittest.main()
