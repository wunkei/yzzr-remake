"""Original volcano refill limits, order and boss-only victory."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from volcano_stage import VolcanoEncounter


class VolcanoEncounterTests(unittest.TestCase):
    def test_first_group_waits_four_seconds_and_preserves_original_order(self):
        encounter = VolcanoEncounter(1)
        self.assertEqual(encounter.advance(4 - 1 / 27, [], 0, 1600), [])
        group = encounter.advance(1 / 27, [], 0, 1600)
        self.assertEqual([spawn.monster_id for spawn in group], [20, 21, 20, 21, 21])
        self.assertEqual(encounter.remaining, 10)
        self.assertTrue(all(spawn.y == 380 for spawn in group))
        self.assertFalse(encounter.is_cleared([]))

    def test_refills_only_free_slots_and_stops_at_original_total(self):
        encounter = VolcanoEncounter(1)
        encounter.advance(4, [], 0, 1600)
        alive = [SimpleNamespace(hp=10, monster_id=20)] * 5
        self.assertEqual(encounter.advance(4, alive, 0, 1600), [])
        self.assertEqual(encounter.remaining, 10)
        self.assertEqual(len(encounter.advance(4, alive[:3], 0, 1600)), 2)
        self.assertEqual(encounter.remaining, 8)
        self.assertEqual(len(encounter.advance(4, [], 0, 1600)), 5)
        self.assertEqual(len(encounter.advance(4, [], 0, 1600)), 3)
        self.assertEqual(encounter.remaining, 0)
        self.assertFalse(encounter.is_cleared(alive[:1]))
        self.assertTrue(encounter.is_cleared([]))
        self.assertEqual(encounter.advance(10, [], 0, 1600), [])

    def test_boss_spawns_on_first_logic_tick_and_its_death_opens_exit(self):
        encounter = VolcanoEncounter(5)
        self.assertFalse(encounter.is_cleared([]))
        self.assertEqual(encounter.advance(0, [], 0, 1600), [])
        spawns = encounter.advance(1 / 27, [], 0, 1600)
        self.assertEqual([(s.monster_id, s.x, s.y, s.boss) for s in spawns],
                         [(23, 1400, 380, True)])
        boss = SimpleNamespace(monster_id=23, hp=15000)
        self.assertFalse(encounter.is_cleared([boss]))
        boss.hp = 0
        self.assertTrue(encounter.is_cleared([boss, SimpleNamespace(monster_id=20, hp=2000)]))
        self.assertGreater(encounter.remaining, 0)
        self.assertEqual(encounter.advance(30, [], 0, 1600), [])

    def test_original_random_spawn_branches_follow_camera(self):
        encounter = VolcanoEncounter(1)
        with patch("volcano_stage.random.randrange", return_value=0):
            self.assertEqual(encounter._where(500), 300)
        with patch("volcano_stage.random.randrange", return_value=1):
            self.assertEqual(encounter._where(300), 1440)
        with (patch("volcano_stage.random.randrange", return_value=4),
              patch("volcano_stage.random.random", return_value=0.5)):
            self.assertEqual(encounter._where(400), 870)

    def test_fourth_ui_difficulty_uses_original_level_five_and_forces_on_screen(self):
        encounter = VolcanoEncounter(1, "炼狱")
        self.assertEqual(encounter.game_level, 5)
        with (patch("volcano_stage.random.randrange", return_value=0),
              patch("volcano_stage.random.random", return_value=0.5)):
            self.assertEqual(encounter._where(300), 770)

    def test_spawn_schedule_does_not_depend_on_render_framerate(self):
        for fps in (27, 60, 144):
            with self.subTest(fps=fps):
                encounter = VolcanoEncounter(1)
                spawned = []
                for _ in range(fps * 4):
                    spawned.extend(encounter.advance(1 / fps, [], 0, 1600))
                self.assertEqual(len(spawned), 5)
                self.assertEqual(encounter.remaining, 10)


if __name__ == "__main__":
    unittest.main()
