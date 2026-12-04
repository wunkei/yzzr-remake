"""Enemy7 Fly timelines: fireballs, aimed lava columns and firebird charges."""

from __future__ import annotations

from typing import Any

import pygame

from enemy_combat import apply_enemy_hit
from monster_system import MonsterVisual


class VolcanoProjectile:
    def __init__(self, owner: Any, spec: dict, player: Any, *, attack_snapshot: dict | None = None):
        self.owner = owner
        self.key = spec["key"]
        self.visual = MonsterVisual(sprite_key=self.key)
        self.meta = self.visual.meta
        self.fly = self.meta["fly"]
        snapshot = attack_snapshot or {}
        self.facing = snapshot.get("facing", owner.facing)
        dx, dy = spec["offset"]
        self.x = float(snapshot.get("x", owner.rect.centerx) + (-dx if self.facing > 0 else dx))
        self.y = float(snapshot.get("root_y", owner.rect.bottom) + dy)
        self.speed_x = int(self.fly["speed_x"])
        self.speed_y = int(self.fly["speed_y"])
        self.life = int(self.fly["life"])
        self.remaining_ticks = int(self.fly["time"])
        self.frame = 1
        self.clock = 0.0
        self.ending = False
        self.removed = False
        self.did_hit = False
        self._hit_instance: int | None = None
        effect = snapshot.get("effect")
        if "effect" not in snapshot and hasattr(owner, "current_attack_effect"):
            effect = owner.current_attack_effect()
        # Fly owns the damage/effect selected by EnemySkin at creation. Later
        # attacks must not change an already flying clip's HitXX payload.
        self.effect = dict(effect) if effect is not None else None
        self.hit_count = max(1, int((self.effect or {}).get("hit_count", 1)))
        self.damage = float(snapshot.get("damage", owner.attack_damage))
        self.magic_attack = float(snapshot.get("magic_attack",
            (getattr(owner, "source_profile", None) or {}).get("magic_attack", 0)))
        if self.key == "volcano_lava_column":
            # 熔柱术 places each new column at the target's current root x.
            self.x = float(player.rect.centerx)
        elif self.key == "volcano_target":
            self.x = float(player.rect.centerx)
            self.y = float(player.rect.bottom)
        elif self.key == "volcano_fire_charge":
            self.speed_x = int(abs(player.rect.centerx - self.x) / 18)
            self.speed_y = int(abs(player.rect.bottom - self.y) / 18)
        self._draw_cache: dict[tuple[int, int, float], pygame.Surface] = {}

    def hitbox(self) -> pygame.Rect | None:
        box = self.meta.get("attack_hitboxes", {}).get(str(self.frame))
        if box is None:
            return None
        x, y, width, height = box
        left = -x - width if self.facing > 0 else x
        return pygame.Rect(round(self.x + left), round(self.y + y),
                           max(1, round(width)), max(1, round(height)))

    def _finish(self) -> None:
        self.removed = True
        if self.key == "volcano_fire_charge":
            # 火鸟攻击.Dead restores the bird at the charge endpoint.
            self.owner.x = self.x - self.owner.w / 2
            self.owner.y = self.y - self.owner.h
            self.owner.rect.x = round(self.owner.x)
            self.owner.rect.y = round(self.owner.y)
            self.owner.visible = True

    def update(self, dt: float, player: Any, platforms: list) -> list[float]:
        damage_events = []
        self.clock += max(0.0, dt) * 27
        running_end = int(self.meta["timeline"]["运行"][1])
        ending_start = int(self.meta["timeline"]["结束"][0])
        end_frame = int(self.meta["frame_count"])
        while self.clock + 1e-9 >= 1 and not self.removed:
            self.clock -= 1
            if self.ending:
                self.frame += 1
                if self.frame > end_frame:
                    self._finish()
                    break
            else:
                self.remaining_ticks -= 1
                if self.life == 0 or self.remaining_ticks < 0:
                    self.ending = True
                    self.frame = ending_start
                else:
                    self.x += self.speed_x * self.facing
                    self.y += self.speed_y
                    self.frame += 1
                    if self.frame > running_end:
                        if self.fly["loop"]:
                            self.frame = 1
                        else:
                            self.ending = True
                            self.frame = ending_start
                    if self.x > 2000 or self.x < -400:
                        self.life = 0
            box = self.hitbox()
            if box is None:
                continue
            instance = self.meta.get("attack_instances", {}).get(str(self.frame), 0)
            if instance != self._hit_instance:
                self.did_hit = False
                self._hit_instance = instance
            if not self.fly["cross"] and not self.ending:
                # Fly/HitXX checks solid MapData; raised one-way surfaces
                # are not the filled ground shape.
                hit_ground = False
                for platform in platforms:
                    if platform.is_one_way or not platform.covers_x(box.centerx):
                        continue
                    if box.bottom > platform.surface_y(box.centerx) and box.top < platform.rect.bottom:
                        self.life = 0
                        hit_ground = True
                        break
                if hit_ground:
                    # HitXX.HitEnemy continues to the next HitXX immediately
                    # after a map collision; this contact cannot also hit a player.
                    continue
            if player.hp > 0 and not self.did_hit and box.colliderect(player.hitbox()):
                self.did_hit = True
                damage = apply_enemy_hit(player, self.damage, self.x, effect=self.effect,
                                         facing=self.facing, magic_attack=self.magic_attack)
                if damage > 0:
                    damage_events.append(damage)
                if self.life > 0:
                    self.life -= 1
        return damage_events

    def draw(self, surface: pygame.Surface, camera: float, scale: float = 1.0) -> None:
        self.visual.current_frame = self.frame
        source = self.visual.get_surface(self.facing)
        if source is None:
            return
        offset_x, offset_y = self.visual.get_draw_offset(self.facing, source.get_size())
        sprite = source
        if abs(scale - 1.0) > 0.005:
            key = (self.frame, self.facing, scale)
            sprite = self._draw_cache.get(key)
            if sprite is None:
                sprite = pygame.transform.smoothscale(source, (
                    max(1, round(source.get_width() * scale)),
                    max(1, round(source.get_height() * scale)),
                ))
                self._draw_cache[key] = sprite
        surface.blit(sprite, (round((self.x + offset_x - camera) * scale),
                              round((self.y + offset_y) * scale)))


class VolcanoProjectiles:
    """Observe enemy attack serials and emit Fly clips at source frames."""

    def __init__(self):
        self.items: list[VolcanoProjectile] = []
        self._seen: dict[Any, tuple[int, int]] = {}

    def update(self, dt: float, player: Any, enemies: list, platforms: list | None = None) -> list[float]:
        damage_events = []
        for projectile in self.items:
            damage_events.extend(projectile.update(dt, player, platforms or []))
        self.items = [projectile for projectile in self.items if not projectile.removed]
        for enemy in enemies:
            if getattr(enemy, "monster_id", None) not in (20, 21, 22, 23):
                continue
            spawns = enemy.visual.meta.get("projectile_spawns", {})
            events = getattr(enemy, "attack_events", ())
            if events:
                # Each event retains the source frame and attack-slot payload,
                # even when update() crossed the whole attack and returned idle.
                previous = self._seen.get(enemy, (0, 0))
                for event in events:
                    marker = (int(event["serial"]), int(event["frame"]))
                    if marker <= previous:
                        continue
                    for spec in spawns.get(str(marker[1]), ()):
                        projectile = VolcanoProjectile(enemy, spec, player, attack_snapshot=event)
                        # The clip is born on this source tick. Only later
                        # ticks in the same render update advance its timeline.
                        damage_events.extend(projectile.update(
                            event.get("remaining_dt", 0.0), player, platforms or []))
                        if not projectile.removed:
                            self.items.append(projectile)
                    previous = marker
                self._seen[enemy] = previous
                continue
            # Support callers that set a source frame directly without running
            # the enemy clock, including previews and timeline inspection.
            serial = getattr(enemy, "attack_serial", 0)
            current = getattr(enemy, "attack_frame", None)
            if not serial or current is None:
                continue
            previous_serial, previous_frame = self._seen.get(enemy, (0, 0))
            if previous_serial != serial:
                action_start = enemy.visual.timeline.get(enemy.state, (current, current, False))[0]
                previous_frame = action_start - 1
            for frame, specs in spawns.items():
                if previous_frame < int(frame) <= current:
                    for spec in specs:
                        self.items.append(VolcanoProjectile(enemy, spec, player))
            self._seen[enemy] = (serial, current)
        self._seen = {enemy: value for enemy, value in self._seen.items() if enemy in enemies}
        return damage_events

    def draw(self, surface: pygame.Surface, camera: float, scale: float = 1.0) -> None:
        for projectile in self.items:
            projectile.draw(surface, camera, scale)
