"""Shared enemy HitXX resolution for bodies, Fly clips and summoned hazards."""

from functools import lru_cache
import json
from pathlib import Path
import random

from monster_system import source_enemy_damage


DIFFICULTY_LEVELS = {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 5}


@lru_cache(maxsize=1)
def combat_profiles():
    path = Path(__file__).resolve().parent / "python_assets" / "monster_combat.json"
    return json.loads(path.read_text(encoding="utf-8"))["difficulties"]


def stage_combat_profile(monster_id, difficulty="普通"):
    level = DIFFICULTY_LEVELS.get(difficulty, 1)
    return combat_profiles()[str(level)].get(str(monster_id))


def enemy_received_damage(damage, enemy, hit_count=1, magic_attack=0):
    """Enemy.HpXX defense and magic scaling, after player attack modifiers.

    Defense is divided by HitXX.times; each assignment to hpDown truncates.
    Totem hooks may produce negative defense, which the source preserves.
    """
    amount = max(0, int(damage - float(getattr(enemy, "defense", 0)) / max(1, hit_count)))
    return int(amount * (1 + magic_attack / 100)
               / (1 + float(getattr(enemy, "magic_defense", 0)) / 100))


def source_enemy_dodged(player, *, dodge_roll=None):
    """v19200 HitXX.SanBi for enemy attacks outside the PvP arena.

    ``dodge_rating`` is the raw use_sanbi point value shown by the inventory.
    SanBi truncates both rating / 100 before the exponent and random * 100
    before the comparison. Missing ratings have no chance to evade.
    """
    rating = max(0, float(getattr(player, "dodge_rating", 0) or 0))
    scaled = int(rating * 0.1 * 0.1)
    if scaled <= 0:
        return False
    roll = random.random() if dodge_roll is None else float(dodge_roll)
    return scaled ** 0.8 > int(roll * 100)


def apply_enemy_hit(player, damage, source_x, *, effect=None, facing=None,
                    magic_attack=0, random_value=None, dodge_roll=None):
    """Resolve one consumed HitXX contact and return actual HP lost.

    HitXX skips HpXX and BuffEffect on evasion. Otherwise it creates the
    effect even when HpXX's invulnerability branch returns early. Collision
    owners consume the hit instance before calling this function.
    """
    if source_enemy_dodged(player, dodge_roll=dodge_roll):
        return 0
    hit_count = max(1, int((effect or {}).get("hit_count", 1)))
    amount = source_enemy_damage(damage, player, hit_count, magic_attack,
                                 random_value=random_value)
    previous_hp = player.hp
    if effect is None:
        player.take_hit(amount, source_x)
    else:
        player.take_hit(amount, source_x, stun_frames=effect["stun"],
                        knockback=effect["knockback"], launch=effect["launch"],
                        motion_duration=effect["duration"], attacker_facing=facing)
        if hasattr(player, "apply_enemy_effect"):
            player.apply_enemy_effect(effect)
    return max(0, previous_hp - player.hp)
