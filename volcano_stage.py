"""Original stage 7 encounter scheduling from GameData.MonsterGo/Where."""

from functools import lru_cache
import json
import math
from pathlib import Path
import random
from typing import NamedTuple


LOGIC_FPS = 27
DIFFICULTY_LEVELS = {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 5}
DATA_PATH = Path(__file__).resolve().parent / "python_assets" / "volcano" / "encounters.json"


def sampled_ground_surface(points):
    """Interpolate the map's one-pixel samples without scanning 1600 edges."""
    first_x = float(points[0][0])
    heights = tuple(float(point[1]) for point in points)

    def surface_y(x):
        position = max(0.0, min(float(x) - first_x, len(heights) - 1))
        index = math.floor(position)
        if index == len(heights) - 1:
            return heights[index]
        return heights[index] + (heights[index + 1] - heights[index]) * (position - index)

    return surface_y


@lru_cache(maxsize=1)
def encounter_data():
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


class VolcanoSpawn(NamedTuple):
    monster_id: int
    x: int
    y: int
    boss: bool = False


class VolcanoEncounter:
    """Keep the source's initial delay, refill limit and boss victory rule."""

    def __init__(self, submap: int, difficulty: str = "普通"):
        self.game_level = DIFFICULTY_LEVELS.get(difficulty, 1)
        data = encounter_data()
        difficulty_data = data["difficulties"][str(self.game_level)]
        self.config = difficulty_data["submaps"][str(submap)]
        self.profiles = difficulty_data["monsters"]
        self.spawn_rule = data["spawn_rule"]
        self.remaining = self.config["spawn_total"]
        self.sequence_index = 0
        self.ticks = 0
        self.remainder = 0.0
        self.boss_spawned = False
        self.boss_defeated = False
        self.won = False

    def _where(self, camera: float) -> int:
        rule = self.spawn_rule
        branch = random.randrange(rule["random_branches"])
        if self.game_level in rule["forced_in_view_game_levels"]:
            branch = 2
        if branch == rule["left_branch"]:
            return int(camera + rule["camera_left_offset"])
        if branch == rule["right_branch"]:
            return int(camera + rule["camera_right_offset"])
        return int(camera + random.random() * rule["viewport_width"])

    def advance(self, dt: float, enemies, camera: float, world_width: int) -> list[VolcanoSpawn]:
        if self.won:
            return []
        self.remainder += max(0.0, dt) * LOGIC_FPS
        elapsed = int(self.remainder + 1e-9)
        self.remainder = max(0.0, self.remainder - elapsed)
        result = []
        alive = sum(enemy.hp > 0 for enemy in enemies)
        for _ in range(elapsed):
            self.ticks += 1
            boss_id = self.config["boss_id"]
            if boss_id and not self.boss_spawned:
                result.append(VolcanoSpawn(boss_id, world_width - self.spawn_rule["boss_x_from_world_right"],
                                           self.spawn_rule["spawn_y"], True))
                self.boss_spawned = True
                alive += 1
            interval = self.config["spawn_interval_seconds"] * LOGIC_FPS
            if self.ticks >= interval:
                self.ticks = 0
                count = min(self.remaining, max(0, self.config["simultaneous_limit"] - alive))
                sequence = self.config["monster_sequence"]
                for _ in range(count):
                    monster_id = sequence[self.sequence_index % len(sequence)]
                    self.sequence_index += 1
                    if monster_id == 0:
                        monster_id = random.choice(self.config["random_pool"])
                    result.append(VolcanoSpawn(monster_id, self._where(camera), self.spawn_rule["spawn_y"]))
                self.remaining -= count
                alive += count
        return result

    def is_cleared(self, enemies) -> bool:
        boss_id = self.config["boss_id"]
        if boss_id:
            self.boss_defeated |= any(enemy.monster_id == boss_id and enemy.hp <= 0 for enemy in enemies)
        if self.config["win_condition"] == 2:
            cleared = self.boss_spawned and self.boss_defeated
        else:
            cleared = self.remaining == 0 and not any(enemy.hp > 0 for enemy in enemies)
        self.won |= cleared
        return self.won
