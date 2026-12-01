"""Real-asset regressions for responsive weapon switching and frame alignment."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from frame_cache import LazyFrames
from main import OriginalCharacterVisual


class WeaponVisualLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.visual = OriginalCharacterVisual(load_cache=False)
        self.assertTrue(self.visual.available)
        self.canvas = pygame.Surface((900, 700), pygame.SRCALPHA)

    def test_source_selection_decodes_nothing_and_returning_weapon_reuses_frame(self):
        visual = self.visual
        with patch("pygame.image.load", wraps=pygame.image.load) as load_image:
            for weapon_index in range(len(visual.WEAPONS)):
                visual._load_weapon(weapon_index)
                self.assertIsInstance(visual.weapon_frames, LazyFrames)
                self.assertEqual(visual.weapon_frames.loaded_count, 0)
            self.assertEqual(load_image.call_count, 0)

            visual._load_weapon(1)
            first_weapon_frames = visual.weapon_frames
            visual.draw(self.canvas, 300, 350, 1, render_scale=1.5)
            self.assertGreater(load_image.call_count, 0)
            self.assertLessEqual(load_image.call_count, 3)
            first_weapon_frame = visual.weapon_frames[visual.frame - 1]

            visual._load_weapon(0)
            load_image.reset_mock()
            visual.draw(self.canvas, 300, 350, 1, render_scale=1.5)
            self.assertEqual(load_image.call_count, 1)

            load_image.reset_mock()
            visual._load_weapon(1)
            visual.draw(self.canvas, 300, 350, -1, render_scale=1.5)
            self.assertEqual(load_image.call_count, 0)
            self.assertIs(visual.weapon_frames, first_weapon_frames)
            self.assertIs(visual.weapon_frames[visual.frame - 1], first_weapon_frame)

    def test_source_weapon_uses_current_body_frame_for_idle_jump_and_attack(self):
        # Skin.as GoToPlay2 sends currentFrame to skin_W even in 站/跳.
        visual = self.visual
        visual._load_weapon(1)
        for action, frame in (("站", 27), ("跳", 32), ("攻击1", 50)):
            with self.subTest(action=action):
                visual.action = action
                visual.frame = frame
                visual.armor_action = action
                visual.armor_frame = frame
                with patch("pygame.image.load", wraps=pygame.image.load) as load_image:
                    visual.draw(self.canvas, 300, 350, 1, render_scale=1.5)
                weapon_paths = [
                    Path(call.args[0]) for call in load_image.call_args_list
                    if visual.WEAPONS[1][1] in str(call.args[0])
                ]
                self.assertEqual([path.name for path in weapon_paths], [f"{frame}.png"])
                self.assertEqual(visual.frame, frame)

    def test_source_weapon_switch_preserves_body_and_clothing_playback(self):
        visual = self.visual
        visual.action = "攻击2"
        visual.desired_action = "跑"
        visual.frame = 59
        visual.armor_action = "攻击2"
        visual.armor_frame = 58
        visual.loop = False
        visual.one_shot = True
        visual.accumulator = 0.012
        fields = ("action", "desired_action", "frame", "armor_action", "armor_frame",
                  "loop", "one_shot", "accumulator")
        before = {field: getattr(visual, field) for field in fields}
        initial_frames = visual.weapon_frames
        visual._load_weapon(1)
        visual._load_weapon(0)
        self.assertEqual({field: getattr(visual, field) for field in fields}, before)
        self.assertIs(visual.weapon_frames, initial_frames)

    def test_composite_selection_is_lazy_and_keeps_source_registration(self):
        visual = self.visual
        # Exercise native-cache selection directly so this also runs while
        # the offline cache is being rebuilt to a newer manifest version.
        visual._cache_manifest = json.loads(
            visual.CHARACTER_CACHE_MANIFEST.read_text(encoding="utf-8")
        )
        visual.use_cache = True
        visual._load_weapon(1)
        source_registration = visual.weapon_register
        source_frames = visual.weapon_frames
        with patch("pygame.image.load", wraps=pygame.image.load) as load_image:
            visual._set_active_combo(0, 1)
            self.assertEqual(load_image.call_count, 0)
            self.assertEqual(visual.weapon_register, source_registration)
            self.assertIs(visual.weapon_frames, source_frames)
            combo_frames = visual._active_combo_frames
            self.assertIsInstance(combo_frames, LazyFrames)
            self.assertEqual(combo_frames.loaded_count, 0)

            visual.draw(self.canvas, 300, 350, 1)
            self.assertEqual(load_image.call_count, 1)
            self.assertEqual(combo_frames.loaded_count, 1)
            load_image.reset_mock()
            visual.draw(self.canvas, 300, 350, -1)
            self.assertEqual(load_image.call_count, 0)

            visual._set_active_combo(0, 0)
            self.assertEqual(load_image.call_count, 0)
            visual.draw(self.canvas, 300, 350, 1)
            self.assertEqual(load_image.call_count, 1)
            load_image.reset_mock()
            visual._set_active_combo(0, 1)
            visual.draw(self.canvas, 300, 350, 1)
            self.assertEqual(load_image.call_count, 0)
            self.assertIs(visual._active_combo_frames, combo_frames)

    def test_rebuilt_idle_and_jump_composites_match_source_in_both_directions(self):
        cached = OriginalCharacterVisual(load_cache=True)
        self.assertTrue(cached.use_cache, "Rebuild the character cache after changing registration")
        source = self.visual
        for costume_index in (0, 1):
            for weapon_index in (1, 4):
                source.costume_index = costume_index
                source._load_weapon(weapon_index)
                cached.costume_index = costume_index
                cached._set_active_combo(costume_index, weapon_index)
                for action, frame in (("站", 25), ("站", 27), ("站", 29), ("跳", 32)):
                    for facing in (-1, 1):
                        with self.subTest(costume=costume_index, weapon=weapon_index,
                                          frame=frame, facing=facing):
                            for visual in (source, cached):
                                visual.action = visual.armor_action = action
                                visual.frame = visual.armor_frame = frame
                            native = pygame.Surface((420, 320), pygame.SRCALPHA)
                            layers = pygame.Surface((420, 320), pygame.SRCALPHA)
                            cached.draw(native, 210, 220, facing)
                            source.draw(layers, 210, 220, facing)
                            self.assertEqual(pygame.image.tobytes(native, "RGBA"),
                                             pygame.image.tobytes(layers, "RGBA"))

    def test_scaled_composite_decodes_one_png_without_loading_source_layers(self):
        for scale in (1.5, 2.0):
            with self.subTest(scale=scale):
                visual = OriginalCharacterVisual(load_cache=True)
                self.assertTrue(visual.use_cache)
                visual.play("攻击1", loop=False, force=True)
                pose = (visual.action, visual.frame, visual.one_shot)
                with (
                    patch("pygame.image.load", wraps=pygame.image.load) as load_image,
                    patch.object(visual, "_ensure_original_layers",
                                 side_effect=AssertionError("Scaled cache loaded source layers")),
                ):
                    self.assertTrue(visual.draw(self.canvas, 300, 350, 1, render_scale=scale))
                    self.assertEqual(load_image.call_count, 1)
                    self.assertEqual(Path(load_image.call_args.args[0]).parent.parent,
                                     visual.CHARACTER_CACHE_DIR)
                    load_image.reset_mock()
                    self.assertTrue(visual.draw(self.canvas, 300, 350, -1, render_scale=scale))
                    self.assertTrue(visual.draw(self.canvas, 300, 350, 1, render_scale=scale))
                    load_image.assert_not_called()
                self.assertEqual((visual.action, visual.frame, visual.one_shot), pose)
                self.assertFalse(visual._original_layers_loaded)

    def test_native_composite_is_blitted_without_resampling(self):
        visual = OriginalCharacterVisual(load_cache=True)
        self.assertTrue(visual.use_cache)
        with (
            patch("main.scale_surface_cached", side_effect=AssertionError("Native frame was resampled")),
            patch("pygame.transform.smoothscale", side_effect=AssertionError("Native frame was smoothed")),
            patch("pygame.transform.scale", side_effect=AssertionError("Native frame was scaled")),
            patch.object(visual, "_ensure_original_layers",
                         side_effect=AssertionError("Native cache loaded source layers")),
        ):
            self.assertTrue(visual.draw(self.canvas, 300, 350, 1))
        expected = pygame.Surface(self.canvas.get_size(), pygame.SRCALPHA)
        image, offset_x, offset_y = visual._active_combo_frames[visual.frame - 1][1]
        expected.blit(image, (round(300 + offset_x), round(350 + offset_y)))
        self.assertEqual(pygame.image.tobytes(self.canvas, "RGBA"),
                         pygame.image.tobytes(expected, "RGBA"))

    def test_offline_shadow_metrics_match_source_without_loading_pngs(self):
        cached = OriginalCharacterVisual(load_cache=True)
        self.assertTrue(cached.use_cache, "Rebuild the versioned character cache")
        manifest_metrics = cached._cache_manifest.get("shadow_metrics", {})
        self.assertEqual(set(manifest_metrics),
                         {str(frame) for frame in range(1, cached.FRAME_COUNT + 1)})
        source = self.visual
        frames = {25, 27, 32, 50, 59, 413}
        for action in ("技能1", "技能2", "技能3", "技能4"):
            start, end = source.actions[action]
            frames.update((start, (start + end) // 2, end))
        expected = {}
        with patch.object(OriginalCharacterVisual, "_SHADOW_METRICS_CACHE", {}):
            for frame in sorted(frames):
                source.frame = frame
                expected[frame] = source.shadow_metrics(-1)

        # Clear even the in-memory source result: the manifest alone must
        # satisfy every query, including the first pose and opposite facing.
        with (
            patch.object(OriginalCharacterVisual, "_SHADOW_METRICS_CACHE", {}),
            patch("pygame.image.load", side_effect=AssertionError("Shadow decoded a source PNG")),
        ):
            for frame in sorted(frames):
                with self.subTest(frame=frame):
                    cached.frame = frame
                    left_offset, width = cached.shadow_metrics(-1)
                    right_offset, right_width = cached.shadow_metrics(1)
                    self.assertAlmostEqual(left_offset, expected[frame][0])
                    self.assertEqual(width, expected[frame][1])
                    self.assertAlmostEqual(right_offset, -left_offset)
                    self.assertEqual(right_width, width)

    def _enable_composite_cache(self, visual, directory=None):
        visual._cache_manifest = json.loads(
            visual.CHARACTER_CACHE_MANIFEST.read_text(encoding="utf-8")
        )
        if directory is not None:
            visual.CHARACTER_CACHE_DIR = Path(directory)
        visual.use_cache = True
        visual._load_weapon(1)
        visual._set_active_combo(0, 1)

    def test_missing_source_weapon_falls_back_without_drawing_partial_layers(self):
        visual = self.visual
        self._enable_composite_cache(visual)
        pose = (visual.action, visual.frame, visual.armor_action, visual.armor_frame)
        image_load = pygame.image.load

        def missing_weapon(path):
            if visual.WEAPONS[1][1] in str(path):
                raise FileNotFoundError(str(path))
            return image_load(path)

        class RecordingCanvas:
            def __init__(self, surface):
                self.surface = surface
                self.calls = []

            def blit(self, surface, position):
                self.calls.append((surface, position))
                return self.surface.blit(surface, position)

        target = RecordingCanvas(self.canvas)
        with patch("pygame.image.load", side_effect=missing_weapon):
            self.assertTrue(visual.draw(target, 300, 350, 1, render_scale=1.5))
        # A valid composite remains one blit even when source weapon assets
        # are unavailable; no partial body may be drawn underneath it.
        self.assertEqual(len(target.calls), 1)
        self.assertGreater(self.canvas.get_bounding_rect().width, 0)
        self.assertEqual((visual.action, visual.frame, visual.armor_action, visual.armor_frame), pose)

    def test_missing_or_corrupt_composite_falls_back_to_source(self):
        for corrupt, scale in ((corrupt, scale) for corrupt in (False, True)
                               for scale in (1.0, 1.5, 2.0)):
            with self.subTest(corrupt=corrupt, scale=scale), tempfile.TemporaryDirectory() as directory:
                visual = OriginalCharacterVisual(load_cache=False)
                self._enable_composite_cache(visual, directory)
                if corrupt:
                    bad_frame = Path(directory, "default_gold11", "25.png")
                    bad_frame.parent.mkdir()
                    bad_frame.write_bytes(b"not a PNG")
                size = (round(420 * scale), round(320 * scale))
                canvas = pygame.Surface(size, pygame.SRCALPHA)
                self.assertTrue(visual.draw(canvas, 210, 220, 1, render_scale=scale))
                # A failed cache must produce exactly the valid source
                # composite rather than an invisible pose or an exception.
                expected = pygame.Surface(size, pygame.SRCALPHA)
                visual.use_cache = False
                self.assertTrue(visual.draw(expected, 210, 220, 1, render_scale=scale))
                self.assertEqual(pygame.image.tobytes(canvas, "RGBA"),
                                 pygame.image.tobytes(expected, "RGBA"))
                self.assertGreater(canvas.get_bounding_rect().width, 0)

    def test_unavailable_source_and_composite_leave_canvas_untouched(self):
        visual = self.visual
        self._enable_composite_cache(visual)
        self.canvas.fill((19, 31, 47, 89))
        before = pygame.image.tobytes(self.canvas, "RGBA")
        pose = (visual.action, visual.frame, visual.armor_action, visual.armor_frame)
        with patch("pygame.image.load", side_effect=pygame.error("damaged frame")) as load_image:
            self.assertFalse(visual.draw(self.canvas, 300, 350, 1))
            self.assertEqual(load_image.call_count, 2)
        self.assertEqual(pygame.image.tobytes(self.canvas, "RGBA"), before)
        self.assertEqual((visual.action, visual.frame, visual.armor_action, visual.armor_frame), pose)


if __name__ == "__main__":
    unittest.main()
