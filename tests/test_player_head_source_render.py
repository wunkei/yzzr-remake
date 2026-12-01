"""Head freezing must preserve source vectors, placement and player registration."""

import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tools.build_player_fixed_frames import (
    DEFAULT_OUTPUT,
    DEFAULT_SWF,
    ROOT,
    _tag_start,
    freeze_head,
    render_player_frames,
)
from tools.extract_swf_timeline import decode_movie, tag_records


def records(data):
    return [(code, data[start:end]) for code, start, end in tag_records(data, _tag_start(data), len(data))]


def sprite_payload(data, sprite_id):
    return next(payload for code, payload in records(data)
                if code == 39 and struct.unpack_from("<H", payload)[0] == sprite_id)


class PlayerHeadSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, _, _ = decode_movie(DEFAULT_SWF)

    def test_freezing_only_changes_head_timeline(self):
        frozen = freeze_head(self.source)
        original_tags, frozen_tags = records(self.source), records(frozen)
        self.assertEqual(len(original_tags), len(frozen_tags))
        changed = []
        for (old_code, old_payload), (new_code, new_payload) in zip(original_tags, frozen_tags):
            self.assertEqual(old_code, new_code)
            if old_payload != new_payload:
                changed.append((old_code, struct.unpack_from("<H", old_payload)[0]))
        self.assertEqual(changed, [(39, 82)])
        self.assertEqual(struct.unpack_from("<I", frozen, 4)[0], len(frozen))
        self.assertEqual(struct.unpack_from("<HH", sprite_payload(frozen, 82)), (82, 1))
        self.assertEqual(sprite_payload(frozen, 248), sprite_payload(self.source, 248))

    def test_default_head_keeps_exact_first_frame_vector_placement(self):
        source_head = sprite_payload(self.source, 82)
        expected = []
        for code, start, end in tag_records(source_head, 4, len(source_head)):
            if code == 1:
                break
            expected.append((code, source_head[start:end]))
        frozen_head = sprite_payload(freeze_head(self.source), 82)
        actual = [(code, frozen_head[start:end]) for code, start, end
                  in tag_records(frozen_head, 4, len(frozen_head)) if code not in (0, 1)]
        self.assertEqual(actual, expected)
        shape7 = next(payload for code, payload in records(self.source)
                      if code == 22 and struct.unpack_from("<H", payload)[0] == 7)
        self.assertGreater(len(shape7), 100)

    def test_headless_hides_child_without_altering_body_or_shapes(self):
        hidden = freeze_head(self.source, hidden=True)
        head = sprite_payload(hidden, 82)
        self.assertEqual([code for code, _, _ in tag_records(head, 4, len(head))], [1, 0])
        for (old_code, old_payload), (new_code, new_payload) in zip(records(self.source), records(hidden)):
            if not (old_code == 39 and struct.unpack_from("<H", old_payload)[0] == 82):
                self.assertEqual((old_code, old_payload), (new_code, new_payload))

    def test_all_baked_frames_keep_native_canvas_and_registration(self):
        for folder in (DEFAULT_OUTPUT, ROOT / "python_assets/player0_headless_frames"):
            manifest = json.loads((folder / "render_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source_rect_twips"], [-8177, 3629, -4373, 712])
            self.assertEqual(manifest["origin"], [408.85, 218.65])
            self.assertEqual(manifest["rendered_frames"], list(range(1, 414)))
            for frame in range(1, 414):
                with self.subTest(folder=folder.name, frame=frame), Image.open(folder / f"{frame}.png") as image:
                    self.assertEqual(image.size, (591, 255))

    def test_native_renderer_matches_source_and_does_not_modify_source_swf(self):
        before = hashlib.sha256(DEFAULT_SWF.read_bytes()).digest()
        with tempfile.TemporaryDirectory(prefix="head-render-test-") as temporary:
            output = Path(temporary)
            self.assertEqual(render_player_frames(output, frames=[1, 25, 50]), 3)
            source_frame = ROOT / "playermc_x0_v940/sprites/DefineSprite_248_src.Skin.Skin_player0/1.png"
            with Image.open(source_frame) as original, Image.open(output / "1.png") as rendered:
                self.assertEqual(rendered.convert("RGBA").tobytes(), original.convert("RGBA").tobytes())
            for frame in (25, 50):
                with Image.open(output / f"{frame}.png") as expected, Image.open(DEFAULT_OUTPUT / f"{frame}.png") as actual:
                    self.assertEqual(actual.convert("RGBA").tobytes(), expected.convert("RGBA").tobytes())
            self.assertEqual(render_player_frames(output, frames=[1, 25, 50]), 0)
        self.assertEqual(hashlib.sha256(DEFAULT_SWF.read_bytes()).digest(), before)


if __name__ == "__main__":
    unittest.main()
