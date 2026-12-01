import os
import json
import math
import unittest
from pathlib import Path
import pygame

os.environ["SDL_VIDEODRIVER"] = "dummy"
pygame.init()
pygame.display.set_mode((1, 1), pygame.HIDDEN)

from main import Game, Player, OriginalCharacterVisual


class WeaponHitboxCalibrationTests(unittest.TestCase):
    def setUp(self):
        if not pygame.display.get_init():
            pygame.display.init()
            pygame.display.set_mode((1, 1), pygame.HIDDEN)
        self.visual = OriginalCharacterVisual(load_cache=True)
        assets = Path(__file__).resolve().parents[1] / "python_assets"
        self.source_hitboxes = json.loads((assets / "weapon_hitboxes.json").read_text(encoding="utf-8"))["sprites"]
        self.body_origin = json.loads((assets / "default_armor_timeline.json").read_text(encoding="utf-8"))["body_registration_point"]

    def test_all_weapons_have_zero_blind_spot_and_no_phantom_hits(self):
        """Verify that forward attacks start at player center and do not hit behind."""
        world_x = 200
        world_bottom = 500
        actions_to_test = ("攻击1", "攻击2", "攻击3", "攻击4", "跑攻", "上挑", "下斩", "技能1", "技能2", "技能3", "技能4")

        for weapon_idx, (weapon_id, sprite_name) in enumerate(self.visual.WEAPONS):
            self.visual.weapon_index = weapon_idx
            self.visual._set_active_combo(0, weapon_idx)

            for action in actions_to_test:
                start, end = self.visual.actions[action]
                for frame in range(start, end + 1):
                    self.visual.frame = frame
                    self.visual.action = action

                    # Test facing right (1)
                    boxes_r = self.visual.hitboxes_at(world_x, world_bottom, facing=1)
                    for box in boxes_r:
                        # The original 跑攻 HitXX shape starts in front of the
                        # player (its extracted left edge is not clamped to the
                        # root x).  Keep that source geometry instead of
                        # applying the generic point-blank compatibility rule.
                        if action == "跑攻":
                            self.assertGreaterEqual(box.left, world_x)
                            continue
                        if box.right > world_x:
                            self.assertEqual(
                                box.left, world_x,
                                f"Weapon {weapon_id} action {action} f{frame} facing 1: "
                                f"box.left ({box.left}) must start at world_x ({world_x})"
                            )

                    # Test facing left (-1)
                    boxes_l = self.visual.hitboxes_at(world_x, world_bottom, facing=-1)
                    for box in boxes_l:
                        if action == "跑攻":
                            self.assertLessEqual(box.right, world_x)
                            continue
                        if box.left < world_x:
                            self.assertEqual(
                                box.right, world_x,
                                f"Weapon {weapon_id} action {action} f{frame} facing -1: "
                                f"box.right ({box.right}) must end at world_x ({world_x})"
                            )

    def test_gold11_hitbox_uses_source_root_and_hitxx_geometry(self):
        """The exported Gold11 root, not an old composite crop, defines its reach."""
        self.visual.weapon_index = 1
        self.visual._set_active_combo(0, 1)
        self.visual.frame = 50
        self.visual.action = "攻击1"

        source = self.source_hitboxes["1904"]
        # JPEXS exports sprite1904 on a 1333x1514 canvas with this root.
        # The old 218px expectation came from a misregistered composite.
        self.assertEqual(source["root_origin"], [725.55, 1139.775])
        self.assertEqual(self.body_origin, [408.85, 218.65])
        self.assertEqual(self.visual.weapon_offset, (0, 0))
        raw_boxes = source["active_frames"]["50"]
        root_x, root_y = source["root_origin"]
        expected_top_offset = self.body_origin[1] - self.visual.anchor_y
        for facing in (-1, 1):
            boxes = self.visual.hitboxes_at(0, 0, facing=facing)
            self.assertEqual(len(boxes), len(raw_boxes))
            for box, (left, top, right, bottom) in zip(boxes, raw_boxes):
                # Convert HitXX from the export canvas to the shared Player
                # root, then mirror it. Forward melee keeps its existing
                # point-blank extension to the player's center.
                source_far_x = left - root_x + self.body_origin[0] - self.visual.anchor_x
                if facing == 1:
                    self.assertEqual(box.left, 0)
                    self.assertEqual(box.right, math.ceil(-source_far_x))
                else:
                    self.assertEqual(box.left, math.floor(source_far_x))
                    self.assertEqual(box.right, 0)
                self.assertEqual(box.top, math.floor(top - root_y + expected_top_offset))
                self.assertEqual(box.bottom, math.ceil(bottom - root_y + expected_top_offset))

    def test_skill1_covers_ground_level(self):
        """Skill 1 (魔光闪) energy wave must reach down to ground level."""
        world_bottom = 500
        for weapon_idx in range(len(self.visual.WEAPONS)):
            self.visual.weapon_index = weapon_idx
            self.visual._set_active_combo(0, weapon_idx)
            start, end = self.visual.actions["技能1"]
            for frame in range(start, end + 1):
                self.visual.frame = frame
                self.visual.action = "技能1"
                boxes = self.visual.hitboxes_at(100, world_bottom, facing=1)
                for box in boxes:
                    self.assertGreaterEqual(
                        box.bottom, world_bottom,
                        f"Skill 1 f{frame} weapon {weapon_idx} must touch or exceed ground level"
                    )

    def test_skill2_uses_the_original_swf_root_without_action_y_correction(self):
        """U keeps Skin_WuQi's root registration; Player.as adds no skill Y offset."""
        self.visual.weapon_index = 0
        self.visual._set_active_combo(0, 0)
        self.visual.action = "技能2"
        self.visual.frame = 365
        world_x, world_bottom = 100, 500

        boxes = self.visual.hitboxes_at(world_x, world_bottom, facing=1)
        self.assertTrue(boxes)

        source = self.source_hitboxes["1681"]
        self.assertEqual(source["root_origin"], [531.625, 1139.775])
        raw_top = source["active_frames"]["365"][0][1]
        expected_top = math.floor(
            world_bottom
            - self.visual.anchor_y
            + self.body_origin[1]
            - source["root_origin"][1]
            + raw_top
        )
        self.assertEqual(self.visual.weapon_offset, (0, 0))
        self.assertEqual(boxes[0].top, expected_top)


if __name__ == "__main__":
    unittest.main()
