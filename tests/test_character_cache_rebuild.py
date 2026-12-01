"""Cache rebuild validation must not upgrade or overwrite an incomplete base."""

import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from tools import build_character_cache as builder


class CacheRebuildValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest_path = self.root / "manifest.json"
        self.manifest = {
            "cache_version": builder.CACHE_VERSION,
            "frame_count": 3,
            "shadow_metrics": {str(frame): [-5.5, 43] for frame in range(1, 4)},
            "combinations": {},
        }
        combos = [("default", 0, "gold9", 0), ("s4", 1, "gold9", 0)]
        for costume, _, weapon, _ in combos:
            key = f"{costume}_{weapon}"
            (self.root / key).mkdir()
            self.manifest["combinations"][key] = {}
            for frame in range(1, 4):
                (self.root / key / f"{frame}.png").write_bytes(b"existing cached frame")
                self.manifest["combinations"][key][str(frame)] = {
                    "size": [8, 10], "offset": [-4, -10],
                }
        for patcher in (
            patch.object(builder, "CACHE_DIR", self.root),
            patch.object(builder, "MANIFEST_FILE", self.manifest_path),
            patch.object(builder, "COMBOS", combos),
            patch.object(builder.OriginalCharacterVisual, "FRAME_COUNT", 3),
            patch.object(builder, "original_skill_effect_frames", return_value=(2,)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def snapshot(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def test_partial_rebuild_rejects_old_or_incomplete_base_without_writes(self):
        for defect in ("old_version", "missing_shadow", "missing_combo",
                       "missing_frame", "missing_png", "missing_manifest", "bad_json"):
            for request in ({"frame_numbers": {2}}, {"combination_names": {"default_gold9"}}):
                with self.subTest(defect=defect, request=request):
                    manifest = copy.deepcopy(self.manifest)
                    missing_png = self.root / "s4_gold9" / "3.png"
                    missing_png.write_bytes(b"existing cached frame")
                    if defect == "old_version":
                        manifest["cache_version"] = builder.CACHE_VERSION - 1
                    elif defect == "missing_shadow":
                        manifest["shadow_metrics"].pop("2")
                    elif defect == "missing_combo":
                        manifest["combinations"].pop("s4_gold9")
                    elif defect == "missing_frame":
                        manifest["combinations"]["s4_gold9"].pop("2")
                    elif defect == "missing_png":
                        missing_png.unlink()
                    self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    if defect == "missing_manifest":
                        self.manifest_path.unlink()
                    elif defect == "bad_json":
                        self.manifest_path.write_text("not JSON", encoding="utf-8")
                    before = self.snapshot()
                    with patch.object(builder.pygame, "init") as initialize:
                        with self.assertRaisesRegex(RuntimeError, "full cache first"):
                            builder.build_cache(force=True, **request)
                        initialize.assert_not_called()
                    self.assertEqual(self.snapshot(), before)

    def test_complete_current_cache_skips_loading_source(self):
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")
        before = self.snapshot()
        with patch.object(builder.pygame, "init") as initialize:
            builder.build_cache()
            initialize.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_missing_shadow_data_requires_full_rebuild_instead_of_early_return(self):
        self.manifest["shadow_metrics"].pop("2")
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")
        before = self.snapshot()
        with patch.object(builder.pygame, "init", side_effect=RuntimeError("rebuild started")):
            with self.assertRaisesRegex(RuntimeError, "rebuild started"):
                builder.build_cache()
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
