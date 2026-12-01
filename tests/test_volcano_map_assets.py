"""The volcano uses original layers and source geometry, not placeholder scenery."""
import json
from pathlib import Path
import unittest

from PIL import Image

from tools.build_volcano_assets import OUTPUT, ROOT, path_segments, surface_y


class VolcanoMapAssetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((OUTPUT / "maps.json").read_text(encoding="utf-8"))

    def test_all_five_submaps_keep_original_layer_canvas(self):
        self.assertEqual(set(self.data["submaps"]), {str(i) for i in range(1, 6)})
        self.assertEqual(self.data["parallax_factor"], 0.5)
        for sub, item in self.data["submaps"].items():
            self.assertEqual(item["symbol"], f"Map_7_{sub}")
            self.assertEqual(item["size"], [1600, 600])
            for name in ("background", "parallax", "scenery", "foreground"):
                with self.subTest(sub=sub, layer=name), Image.open(ROOT / "python_assets" / item[name]) as image:
                    self.assertEqual(image.size, (1600, 600))
                    self.assertIsNotNone(image.getbbox())

    def test_source_curve_samples_preserve_world_registration(self):
        for sub, item in self.data["submaps"].items():
            self.assertEqual(item["source_ground_translation"], [-400.0, -200.0])
            self.assertEqual(len(item["platforms"]), 1)
            platform = item["platforms"][0]
            self.assertFalse(platform["is_one_way"])
            self.assertEqual(len(platform["slope_points"]), 1601)
            segments = list(path_segments(item["source_ground_path"]))
            for x in (0, 100, 400, 801, 1200, 1599, 1600):
                with self.subTest(sub=sub, x=x):
                    self.assertAlmostEqual(platform["slope_points"][x][1],
                                           surface_y(segments, x + 400) - 200, places=4)
            self.assertTrue(all(490 < p[1] < 499 for p in platform["slope_points"]))

    def test_quadratic_ray_intersection_is_not_control_polygon(self):
        segments = list(path_segments("M0 10 Q10 0 20 10 L20 20 0 20 0 10"))
        self.assertAlmostEqual(surface_y(segments, 10), 5.0)
        self.assertAlmostEqual(surface_y(segments, 5), 6.25)

    def test_doors_keep_original_coordinates_and_final_return(self):
        expected = ((1467.9, 491.25), (1458.9, 493.75), (1452.9, 493.75),
                    (1466.9, 493.75), (1094.9, 493.75))
        for sub, position in enumerate(expected, 1):
            item = self.data["submaps"][str(sub)]
            self.assertEqual(item["door_pos"], list(position))
            self.assertEqual(item["door_name"], "回村" if sub == 5 else "继续")


if __name__ == "__main__":
    unittest.main()
