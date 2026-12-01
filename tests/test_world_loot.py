"""Source-grounded item motion, pickup and full-bag behavior."""

import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from hud_and_bag import InventoryState, ITEM_CATALOG
from loot_rules import create_loot_item
from monster_system import Platform
from world_loot import ASSET_DIR, WorldLoot, load_loot_bag_icon, load_loot_icon, loot_manifest


class Player:
    hp = 100

    def __init__(self, x=500, feet=493):
        self.rect = pygame.Rect(x - 21, feet - 89, 42, 89)

    def hitbox(self):
        return self.rect


class LimitedBag:
    def __init__(self, capacity):
        self.capacity = capacity
        self.accepted = 0

    def add_item(self, item_id, amount):
        accepted = min(self.capacity, amount)
        self.capacity -= accepted
        self.accepted += accepted
        return accepted


class WorldLootTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.loot = WorldLoot()
        self.player = Player()
        self.ground = [Platform(pygame.Rect(0, 493, 1600, 107), is_one_way=False)]
        self.item = {"item_id": "test_item", "name": "测试原图物品", "frame": 10}
        self.bag = LimitedBag(10)

    def spawn(self, x=500, y=400):
        return self.loot.spawn(self.item, x, y, 1600)

    def test_falls_ten_pixels_per_source_tick_without_acceleration(self):
        item = self.spawn()
        self.loot.update(1 / 54, self.player, self.bag, self.ground)
        self.assertEqual(item.y, 400)
        self.loot.update(1 / 54, self.player, self.bag, self.ground)
        self.assertEqual(item.y, 410)
        self.loot.update(2 / 27, self.player, self.bag, self.ground)
        self.assertEqual(item.y, 430)
        self.loot.update(1, self.player, self.bag, self.ground)
        self.assertEqual(item.y, 500)
        self.assertEqual(len(self.loot.items), 1)

    def test_fall_rate_and_registration_contact_match_at_multiple_fps(self):
        heights = []
        for fps in (27, 60, 144):
            loot = WorldLoot()
            item = loot.spawn(self.item, 500, 400, 1600)
            for _ in range(fps):
                loot.update(1 / fps, self.player, self.bag, self.ground)
            heights.append(item.y)
        self.assertEqual(heights, [500, 500, 500])

    def test_overlap_requires_held_down_and_has_no_pickup_delay(self):
        self.spawn(y=490)
        self.assertEqual(self.loot.update(1 / 27, self.player, self.bag, self.ground), [])
        self.assertEqual(len(self.loot.items), 1)
        events = self.loot.update(1 / 27, self.player, self.bag, self.ground, pickup_pressed=True)
        self.assertEqual([event.kind for event in events], ["picked_up"])
        self.assertEqual(self.bag.accepted, 1)
        self.assertEqual(self.loot.items, [])

    def test_down_does_not_pick_up_distant_or_dead_player_items(self):
        self.spawn(x=700, y=490)
        self.assertEqual(self.loot.update(1 / 27, self.player, self.bag, self.ground, True), [])
        self.player.rect.centerx = 700
        self.player.hp = 0
        self.assertEqual(self.loot.update(1 / 27, self.player, self.bag, self.ground, True), [])
        self.assertEqual(len(self.loot.items), 1)

    def test_full_bag_retains_item_and_can_pick_up_when_space_is_freed(self):
        self.spawn(y=490)
        bag = LimitedBag(0)
        events = self.loot.update(1 / 27, self.player, bag, self.ground, True)
        self.assertEqual([event.kind for event in events], ["bag_full"])
        self.assertEqual(len(self.loot.items), 1)
        self.assertEqual(self.loot.update(1 / 27, self.player, bag, self.ground, True), [])
        bag.capacity = 1
        events = self.loot.update(1 / 27, self.player, bag, self.ground, True)
        self.assertEqual([event.kind for event in events], ["picked_up"])
        self.assertEqual(self.loot.items, [])

    def test_partial_acceptance_preserves_remaining_quantity(self):
        self.item["amount"] = 3
        self.spawn(y=490)
        bag = LimitedBag(1)
        events = self.loot.update(1 / 27, self.player, bag, self.ground, True)
        self.assertEqual([(event.kind, event.amount) for event in events], [("picked_up", 1), ("bag_full", 2)])
        self.assertEqual(self.loot.items[0].amount, 2)

    def test_no_expiration_and_clear_removes_room_drops(self):
        item = self.spawn(y=500)
        self.loot.update(180, self.player, self.bag, self.ground)
        self.assertEqual(self.loot.items, [item])
        self.loot.clear()
        self.assertEqual(self.loot.items, [])
        self.assertEqual(self.loot.clock, 0)

    def test_offscreen_kill_drops_are_kept_inside_collision_width(self):
        for x, expected in ((-200, 1), (1800, 1599)):
            item = self.spawn(x=x)
            self.assertEqual(item.x, expected)
        self.loot.update(1, self.player, self.bag, self.ground)
        self.assertTrue(all(item.y == 500 for item in self.loot.items))

    def test_source_icon_and_pickup_box_keep_registration_at_scale(self):
        item = self.spawn(y=490)
        icon = load_loot_icon(item.frame)
        metadata = loot_manifest()["frames"][str(item.frame)]
        self.assertIs(icon, load_loot_icon(item.frame))
        for scale in (1, 1.5, 2):
            canvas = pygame.Surface((round(940 * scale), round(580 * scale)), pygame.SRCALPHA)
            self.loot.draw(canvas, 100, scale)
            bounds = canvas.get_bounding_rect()
            expected_x = round((item.x - metadata["origin"][0] - 100) * scale)
            expected_y = round((item.y - metadata["origin"][1]) * scale)
            self.assertAlmostEqual(bounds.x, expected_x, delta=2)
            self.assertAlmostEqual(bounds.y, expected_y, delta=2)
            self.assertLess(abs(bounds.width - icon.get_width() * scale), 4)
        self.assertTrue(item.pickup_rect().colliderect(self.player.hitbox()))

    def test_pickup_registers_original_item_only_after_inventory_accepts(self):
        inventory = InventoryState()
        self.item = create_loot_item(11110, random.Random(0))
        self.item["item_id"] = "world_test_original_equipment"
        original_slots = list(inventory.equipment.bag_slots)
        inventory.equipment.bag_slots[:] = ["weapon_iron"] * len(original_slots)
        self.spawn(y=490)
        self.assertNotIn(self.item["item_id"], ITEM_CATALOG)
        events = self.loot.update(1 / 27, self.player, inventory, self.ground, True)
        self.assertEqual(events[0].kind, "bag_full")
        self.assertNotIn(self.item["item_id"], ITEM_CATALOG)
        inventory.equipment.bag_slots[:] = original_slots
        events = self.loot.update(1 / 27, self.player, inventory, self.ground, True)
        self.assertEqual(events[0].kind, "picked_up")
        self.assertIn(self.item["item_id"], inventory.equipment.bag_slots)
        self.assertEqual(inventory.loot_records[self.item["item_id"]]["rolled_stats"], self.item["rolled_stats"])

    def test_bag_icons_keep_source_slot_canvas_and_existing_equipment_alignment(self):
        self.assertEqual(loot_manifest()["bag_slot_size"], [62, 60])
        for frame in (2, 3, 10, 141, 145, 529):
            icon = load_loot_bag_icon(frame)
            self.assertEqual(icon.get_size(), (62, 60))
            self.assertIs(icon, load_loot_bag_icon(frame))
        existing = pygame.image.load(str(ASSET_DIR.parent / "bag" / "items" / "armor_default.png"))
        self.assertEqual(pygame.image.tobytes(load_loot_bag_icon(3), "RGBA"),
                         pygame.image.tobytes(existing, "RGBA"))

    def test_empty_world_does_not_accumulate_idle_ticks(self):
        self.assertEqual(self.loot.update(600, self.player, self.bag, self.ground), [])
        self.assertEqual(self.loot.clock, 0)
        item = self.spawn()
        self.loot.update(1 / 54, self.player, self.bag, self.ground)
        self.assertEqual(item.y, 400)


if __name__ == "__main__":
    unittest.main()
