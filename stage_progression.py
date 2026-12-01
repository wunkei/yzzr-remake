"""Strat.guanKa and GameData.GuanKaXX, adapted to the three playable maps."""

PLAYABLE_STAGES = (1, 2, 7)
SOURCE_DIFFICULTIES = {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 5, "挑战": 5}


class StageProgression:
    def __init__(self):
        self.stars = {}
        self.reset()

    def reset(self):
        # Strat.as initializes every guanKa to zero, then guanKa[1] = 1.
        self.stars.clear()
        self.stars.update({1: 1, 2: 0, 7: 0})

    def max_stars(self, stage):
        return max(0, min(3, int(self.stars.get(stage, 0)))) if stage in PLAYABLE_STAGES else 0

    def is_unlocked(self, stage):
        return self.max_stars(stage) > 0

    def record_clear(self, stage, difficulty="普通"):
        if not self.is_unlocked(stage):
            return None
        game_lv = SOURCE_DIFFICULTIES.get(str(difficulty), difficulty)
        current = self.max_stars(stage)
        if (game_lv == 1 and current == 1) or (game_lv == 2 and current == 2):
            self.stars[stage] = current + 1
        index = PLAYABLE_STAGES.index(stage)
        next_stage = PLAYABLE_STAGES[index + 1] if index + 1 < len(PLAYABLE_STAGES) else None
        if next_stage is not None and not self.is_unlocked(next_stage):
            self.stars[next_stage] = 1
        return next_stage
