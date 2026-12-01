"""Ground fire from EnemyBoss7.otherGoTo and Enemy7's original HitXX timeline.

Map7 has no terrain damage script or damaging collision layer. The confirmed
ground hazard is the boss's ten falling fire totems, placed by 天火术.as at
world y=520. Their HitXX remains alive across frames 20..39, so each totem
can hit a given player once, including while the flames linger on the floor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import random

import pygame

from hidpi import scale_surface_cached
from monster_system import MonsterVisual, source_enemy_damage


LOGIC_FPS = 27
FIRE_TOTEM_COUNT = 10
FIRE_TOTEM_Y = 520


@dataclass
class HazardHit:
    damage: float
    x: float
    y: float


@dataclass
class FireTotem:
    x: float
    damage: int
    source_x: float
    y: float = FIRE_TOTEM_Y
    magic_attack: float = 0.0
    elapsed: float = 0.0
    hit_targets: set[int] = field(default_factory=set)

    @property
    def frame(self) -> int:
        return 1 + int(math.floor(self.elapsed * LOGIC_FPS + 1e-9))


class VolcanoHazards:
    """Own one submap's boss fires; update after the enemies have advanced."""

    def __init__(self, *, rng=None, visual=None):
        self.rng = rng if rng is not None else random
        self.visual = visual if visual is not None else MonsterVisual(sprite_key="volcano_fire_totem")
        self.effects: list[FireTotem] = []
        self._seen_attacks: dict[object, int] = {}

    def clear(self):
        self.effects.clear()
        self._seen_attacks.clear()

    def spawn(self, boss):
        """EnemyBoss7.otherGoTo('攻击3'): ten random x values in [50,1550)."""
        for _ in range(FIRE_TOTEM_COUNT):
            self.effects.append(FireTotem(
                x=50 + self.rng.random() * 1500,
                damage=int(boss.attack_damage),
                source_x=float(boss.rect.centerx),
                magic_attack=float((getattr(boss, "source_profile", None) or {}).get("magic_attack", 0)),
            ))

    def hitbox(self, effect: FireTotem, frame: int | None = None):
        box = self.visual.meta.get("attack_hitboxes", {}).get(str(effect.frame if frame is None else frame))
        if not box:
            return None
        x, y, width, height = box
        # 天火术 overrides Fly.onADDED_TO_STAGE without flipping scaleX.
        return pygame.Rect(round(effect.x + x), round(effect.y + y),
                           max(1, round(width)), max(1, round(height)))

    def _resolve_hit(self, effect: FireTotem, player, frame: int):
        if player.hp <= 0 or id(player) in effect.hit_targets:
            return None
        hitbox = self.hitbox(effect, frame)
        if hitbox is None or not hitbox.colliderect(player.hitbox()):
            return None
        # HitXX.objArr records the collision even if Player.HpXX rejects it
        # because a skill currently grants invulnerability.
        effect.hit_targets.add(id(player))
        previous_hp = player.hp
        damage = source_enemy_damage(effect.damage, player, magic_attack=effect.magic_attack,
                                     random_value=self.rng.random())
        player.take_hit(damage, effect.source_x)
        if player.hp < previous_hp:
            return HazardHit(previous_hp - player.hp, player.rect.centerx, player.rect.bottom)
        return None

    def update(self, dt: float, player, enemies) -> list[HazardHit]:
        """Return successful damage events for the game's popup/hit counters.

        Iterate crossed source frames so a slow render cannot skip the fire's
        attack window. Merely standing on Map7 collision terrain is harmless.
        """
        hits = []
        frame_count = int(self.visual.meta.get("frame_count", 43))
        remaining = []
        for effect in self.effects:
            previous_frame = effect.frame
            effect.elapsed += max(0.0, dt)
            for frame in range(previous_frame, min(effect.frame, frame_count) + 1):
                hit = self._resolve_hit(effect, player, frame)
                if hit is not None:
                    hits.append(hit)
            if effect.frame <= frame_count:
                remaining.append(effect)
        self.effects = remaining

        # Attack serials survive animation-frame skips and do not rely on
        # observing the exact first frame of the boss's attack.
        bosses = {enemy for enemy in enemies if getattr(enemy, "monster_id", None) == 23}
        self._seen_attacks = {boss: serial for boss, serial in self._seen_attacks.items() if boss in bosses}
        for boss in bosses:
            serial = int(getattr(boss, "attack_serial", 0))
            if getattr(boss, "is_dead", False) or boss.state != "攻击3":
                continue
            if self._seen_attacks.get(boss) == serial:
                continue
            self._seen_attacks[boss] = serial
            self.spawn(boss)
        return hits

    def draw(self, surface, camera: float, scale: float = 1.0):
        for effect in self.effects:
            self.visual.current_frame = effect.frame
            image = self.visual.get_surface(-1)
            if image is None:
                continue
            dx, dy = self.visual.get_draw_offset(-1, image.get_size())
            if abs(scale - 1.0) > 1e-6:
                image = scale_surface_cached(image, (round(image.get_width() * scale),
                                                     round(image.get_height() * scale)))
            surface.blit(image, (round((effect.x + dx - camera) * scale),
                                 round((effect.y + dy) * scale)))

    def hitboxes(self):
        return [box for effect in self.effects if (box := self.hitbox(effect)) is not None]
