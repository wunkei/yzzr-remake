"""Interrupted asset loading remains retryable and successful caches stay idle."""

from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

import hud_and_bag
import lobby
from loading_progress import LoadingProgress, loading_checkpoint
import monster_system
import sel_map


class LoadingCancelled(RuntimeError):
    pass


class LoadingCheckpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1), pygame.HIDDEN)

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.context = ExitStack()
        self.addCleanup(self.context.close)
        root = Path(self.context.enter_context(tempfile.TemporaryDirectory()))
        self.root = root
        for relative in (
            "hud/a.png", "hud/b.png", "bag/a.png", "bag/items/a.png",
            "map/pages/page_1.png", "map/pages/page_2.png",
            "enemies/snake/1.png", "enemies/snake/2.png",
            "lobby/village_bg.png", "door/1.png",
        ):
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(pygame.Surface((2, 2), pygame.SRCALPHA), str(path))
        for relative in ("hud/manifest.json", "bag/manifest.json", "map/manifest.json"):
            (root / relative).write_text("{}", encoding="utf-8")
        self.context.enter_context(patch.multiple(
            hud_and_bag, HUD_DIR=root / "hud", BAG_DIR=root / "bag",
            BAG_ITEMS_DIR=root / "bag/items",
        ))
        self.context.enter_context(patch.object(sel_map, "SEL_MAP_DIR", root / "map"))
        self.context.enter_context(patch.multiple(
            monster_system, ASSETS_DIR=root, _SPRITES_CACHE={},
        ))
        self.context.enter_context(patch.object(
            monster_system, "load_stage12_enemy_manifest",
            return_value={"snake": {"frame_count": 2}},
        ))
        self.context.enter_context(patch.multiple(
            lobby, _LOBBY_ASSET_DIR=root / "lobby", _DOOR_DIR=root / "door", _ROOT=root,
        ))

    def _cached_loaders(self):
        hud = hud_and_bag.HudAndBagAssets()
        world_map = sel_map._SelMapAssetBank()
        return (
            ("hud_and_bag", hud.ensure_loaded, lambda: hud._loaded),
            ("sel_map", world_map.ensure_loaded, lambda: world_map.loaded),
            ("monster_system", lambda: monster_system.load_enemy_sprites("snake"),
             lambda: "snake" in monster_system._SPRITES_CACHE),
        )

    def _progress(self, cancel_at=None):
        pumps = []

        def pump():
            pumps.append(None)
            if len(pumps) == cancel_at:
                raise LoadingCancelled("loading cancelled")

        return LoadingProgress(1, lambda *_: None, pump, now=lambda: 0), pumps

    def test_cancellation_keeps_partial_load_retryable_and_restores_context(self):
        for module, load, is_loaded in self._cached_loaders():
            with self.subTest(loader=module):
                # Constructor/run pump twice; cancel on the second asset.
                progress, pumps = self._progress(cancel_at=4)
                with self.assertRaises(LoadingCancelled):
                    progress.run(load)
                self.assertFalse(is_loaded())
                self.assertEqual(progress.completed, 0)
                self.assertLess(progress.status.percent, 100)
                count = len(pumps)
                loading_checkpoint()
                self.assertEqual(len(pumps), count)

                progress.run(load)
                self.assertTrue(is_loaded())
                self.assertEqual(progress.status.percent, 100)
                # A warm cache must neither decode nor enter a checkpoint.
                with patch("pygame.image.load", side_effect=AssertionError("decoded again")), \
                     patch(module + ".loading_checkpoint", side_effect=AssertionError("pumped again")):
                    load()

    def test_ui_decode_failure_does_not_mark_cache_complete_and_can_retry(self):
        for module, load, is_loaded in self._cached_loaders()[:2]:
            with self.subTest(loader=module):
                progress, _ = self._progress()
                with patch("pygame.image.load", side_effect=pygame.error("broken PNG")):
                    with self.assertRaisesRegex(pygame.error, "broken PNG"):
                        progress.run(load)
                self.assertFalse(is_loaded())
                self.assertEqual(progress.completed, 0)
                progress.run(load)
                self.assertTrue(is_loaded())
                self.assertEqual(progress.status.percent, 100)

    def test_town_checkpoint_cancellation_escapes_image_fallback_handlers(self):
        town = lobby.LobbyScene.__new__(lobby.LobbyScene)
        town.background = None
        town.door_frames = []
        town._sel_map_assets = {}
        progress, _ = self._progress(cancel_at=3)
        with self.assertRaises(LoadingCancelled):
            progress.run(town._load_assets)
        self.assertEqual(progress.completed, 0)
        progress.run(town._load_assets)
        self.assertEqual(len(town.door_frames), 1)
        self.assertEqual(progress.status.percent, 100)

    def test_game_batch_caches_publish_only_after_success_and_retry_completely(self):
        import main

        frame = pygame.Surface((2, 2), pygame.SRCALPHA)
        for relative in (
            "python_assets/door/1.png", "python_assets/door/2.png",
            "python_assets/settlement/winshow_bg.jpg",
            "python_assets/settlement/gameover_bg.jpg",
        ):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(frame, str(path))
        backgrounds = {
            1: SimpleNamespace(background=self.root / "hud/a.png"),
            2: SimpleNamespace(background=self.root / "hud/b.png"),
        }
        submaps = {1: {1: self.root / "hud/a.png", 2: self.root / "hud/b.png"}}
        for method, cache_name, instance_name, expected_count in (
            ("_load_stage_backgrounds", "_STAGE_BACKGROUND_CACHE", "bg_surfaces", 2),
            ("_load_stage_backgrounds", "_STAGE_SUBMAP_CACHE", "submap_surfaces", 2),
            ("_load_door_frames", "_DOOR_FRAMES_CACHE", "door_frames", 2),
            ("_load_dummy_frames", "_DUMMY_FRAMES_CACHE", "dummy_frames", 4),
            ("_load_settlement_assets", "_SETTLEMENT_ASSETS_CACHE", "settlement_assets", 2),
        ):
            with self.subTest(cache=cache_name), patch.multiple(
                main, ROOT=self.root, ALL_STAGES=backgrounds, STAGE_SUBMAPS=submaps,
                _STAGE_BACKGROUND_CACHE={1: frame} if cache_name == "_STAGE_SUBMAP_CACHE" else {},
                _STAGE_SUBMAP_CACHE={}, _DOOR_FRAMES_CACHE=[],
                _DUMMY_FRAMES_CACHE={}, _SETTLEMENT_ASSETS_CACHE={},
            ), patch.object(main, "load_dummy_sprites", return_value={1: frame}):
                game = main.Game.__new__(main.Game)
                load = getattr(game, method)
                cache = getattr(main, cache_name)
                with patch.object(main, "loading_checkpoint", side_effect=LoadingCancelled):
                    with self.assertRaises(LoadingCancelled):
                        load()
                self.assertFalse(cache, "A partial batch escaped into the shared cache")
                self.assertIs(cache, getattr(main, cache_name))
                load()
                self.assertEqual(len(cache), expected_count)
                self.assertIs(getattr(game, instance_name), cache)
                with patch("pygame.image.load", side_effect=AssertionError("decoded again")), \
                     patch.object(main, "load_dummy_sprites", side_effect=AssertionError("loaded again")), \
                     patch.object(main, "loading_checkpoint", side_effect=AssertionError("pumped again")):
                    load()


if __name__ == "__main__":
    unittest.main()
