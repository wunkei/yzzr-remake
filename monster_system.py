"""Original monster logic and implementation migrated from Flash ActionScript 3.

This module faithfully ports the monster AI, poise/super-armor mechanics,
attack cooldown schedules, physics, and frame-by-frame animation timelines
from Enemy.as, EnemySkin.as, Data2_data.as (EnemyXML / EnemySkinXML),
and HitXX.as.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import random
from pathlib import Path
from typing import Any, Callable
from weakref import WeakKeyDictionary

import pygame

from loading_progress import loading_checkpoint

@dataclass
class Platform:
    rect: pygame.Rect
    is_one_way: bool = True  # True: one-way jump/drop platform; False: solid obstacle/ground
    # Optional piecewise-linear top surface.  Points use world coordinates and
    # are ordered by x: (x0, y0), (x1, y1), ...  A missing profile preserves
    # the legacy flat-rectangle behaviour.
    slope_points: tuple[tuple[float, float], ...] | list[tuple[float, float]] | None = None
    # Optional exact surface evaluator.  This is used for collision paths
    # extracted from the original SWF when a coarse polyline would change the
    # landing height by a pixel or more.  The rectangle still supplies the
    # supported x-range and solid thickness.
    surface_fn: Callable[[float], float] | None = None

    def covers_x(self, x: float) -> bool:
        """Whether *x* lies on the platform's supporting top surface."""
        if self.surface_fn is not None:
            return self.rect.left <= x <= self.rect.right
        if self.slope_points:
            points = self.slope_points
            return float(points[0][0]) <= float(x) <= float(points[-1][0])
        return self.rect.left <= x <= self.rect.right

    def surface_y(self, x: float) -> float:
        """Return the top-surface y at world x, linearly interpolating slopes."""
        if self.surface_fn is not None:
            return float(self.surface_fn(float(x)))
        points = self.slope_points
        if not points:
            return float(self.rect.top)
        if len(points) == 1:
            return float(points[0][1])
        x = float(x)
        if x <= points[0][0]:
            return float(points[0][1])
        if x >= points[-1][0]:
            return float(points[-1][1])
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x <= x1:
                span = float(x1) - float(x0)
                if abs(span) < 1e-6:
                    return float(y1)
                t = (x - float(x0)) / span
                return float(y0) + (float(y1) - float(y0)) * t
        return float(points[-1][1])

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "python_assets"
MONSTERS_JSON = ASSETS_DIR / "original_monsters.json"
ATTACKS_JSON = ASSETS_DIR / "original_monster_attacks.json"
STAGE12_MANIFEST_JSON = ASSETS_DIR / "stage1_stage2_manifest.json"
VOLCANO_MANIFEST_JSON = ASSETS_DIR / "volcano" / "enemies.json"

# Main.as is authored at 27 ENTER_FRAME ticks per second.  The desktop game
# may render at 60 Hz, but monster timelines and combat decisions use this
# source clock.
ANIMATION_FPS = 27
GROUND_Y = 523
GRAVITY = 1850

# Original hitbox standards matching Hit.as & SWF DefineSprite
ENEMY_HITBOX_SIZE = (60, 100)
ENEMY_ATTACK_HITBOX = (-12, -97, 32, 33)
ENEMY_ATTACK_FRAMES = (34, 51)
DEFAULT_ENEMY_HURTSTUN_FRAMES = 100

# Cache for original monster profiles and attacks
_MONSTER_DATA_CACHE: dict[str, dict[str, Any]] | None = None
_MONSTER_ATTACKS_CACHE: dict[str, list[dict[str, Any]]] | None = None
_STAGE12_ENEMY_MANIFEST_CACHE: dict[str, dict[str, Any]] | None = None


def load_stage12_enemy_manifest() -> dict[str, dict[str, Any]]:
    global _STAGE12_ENEMY_MANIFEST_CACHE
    if _STAGE12_ENEMY_MANIFEST_CACHE is None:
        if STAGE12_MANIFEST_JSON.is_file():
            try:
                raw = json.loads(STAGE12_MANIFEST_JSON.read_text(encoding="utf-8"))
                _STAGE12_ENEMY_MANIFEST_CACHE = raw.get("enemies", {})
            except Exception:
                _STAGE12_ENEMY_MANIFEST_CACHE = {}
        else:
            _STAGE12_ENEMY_MANIFEST_CACHE = {}
        if VOLCANO_MANIFEST_JSON.is_file():
            raw = json.loads(VOLCANO_MANIFEST_JSON.read_text(encoding="utf-8"))
            _STAGE12_ENEMY_MANIFEST_CACHE.update(raw.get("enemies", {}))
    return _STAGE12_ENEMY_MANIFEST_CACHE


def load_monster_databases() -> tuple[dict[str, dict], dict[str, list[dict]]]:
    global _MONSTER_DATA_CACHE, _MONSTER_ATTACKS_CACHE
    if _MONSTER_DATA_CACHE is None:
        if MONSTERS_JSON.is_file():
            _MONSTER_DATA_CACHE = json.loads(MONSTERS_JSON.read_text(encoding="utf-8"))
        else:
            _MONSTER_DATA_CACHE = {}
    if _MONSTER_ATTACKS_CACHE is None:
        if ATTACKS_JSON.is_file():
            _MONSTER_ATTACKS_CACHE = json.loads(ATTACKS_JSON.read_text(encoding="utf-8"))
        else:
            _MONSTER_ATTACKS_CACHE = {}
    return _MONSTER_DATA_CACHE, _MONSTER_ATTACKS_CACHE


def find_monster_id_by_name(name: str) -> int | None:
    monsters, _ = load_monster_databases()
    # Check dummy name mapping first
    if "教学怪" in name:
        for did in (1, 2, 3, 4):
            if str(did) in name:
                return 9000 + did
    # Specific aliases
    if "长脖怪图腾" in name or "图腾" in name:
        return 100
    if "眼镜蛇" in name or "金光蛇王" in name:
        return 3
    if "长脖" in name or "长脖怪" in name or "长脖子女妖" in name:
        return 6
    # Sort items by length of monster name descending so "独眼怪2" matches before "独眼怪"
    sorted_monsters = sorted(
        monsters.items(),
        key=lambda item: len(item[1].get("name", "")),
        reverse=True,
    )
    for mid_str, data in sorted_monsters:
        m_name = data.get("name", "")
        if m_name and (m_name in name or name.startswith(m_name)):
            return int(mid_str)
    return None


def source_enemy_damage(
    base_damage: float,
    player: Any,
    hit_count: int = 1,
    magic_attack: float = 0,
    *,
    random_value: float | None = None,
) -> int:
    """v19200 Player.HpXX enemy damage, preserving its int assignments.

    Attack count divides defense, not the attack damage. Skill-specific
    buffs are handled by the existing player hit path after this amount.
    """
    defense = float(getattr(player, "defense", 0))
    damage = max(0, int(base_damage - defense / max(1, hit_count)))
    roll = random.random() if random_value is None else random_value
    damage = int(damage + base_damage * (roll * 3 + 2) / 100)
    resistance = float(getattr(player, "magic_resist", 0))
    return int(damage * (1 + magic_attack / 100) / (1 + resistance / 100))


def original_run_power_steps(
    move_x: float,
    move_y: float,
    duration: int,
    parabola: float = 0.3,
) -> list[tuple[float, float]]:
    """Translate runPower's per-frame parabola into SWF-tick steps."""
    duration = int(duration or 0)
    move_x = float(move_x or 0)
    move_y = float(move_y or 0)
    if duration <= 3:
        return [(move_x, -move_y)]
    denominator = duration * duration - duration * (duration - 1) / 2
    x_start = move_x * parabola / duration
    y_start = move_y * parabola / duration
    x_curve = move_x * (1 - parabola) / denominator
    y_curve = move_y * (1 - parabola) / denominator
    return [
        (x_start + x_curve * remaining, -(y_start + y_curve * remaining))
        for remaining in range(duration, 0, -1)
    ]


# ---------------------------------------------------------------------------
# Sprite Animation Cache for Dummies (DefineSprite_72, 64, 70, 78 from Enemy888)
# ---------------------------------------------------------------------------
_SPRITES_CACHE: dict[Any, dict[int, pygame.Surface]] = {}
# Source identity keeps replaced/reloaded sprite sets separate. Weak keys let
# discarded source frames go without retaining another copy of their artwork.
_FLIPPED_SPRITES_CACHE: WeakKeyDictionary[pygame.Surface, pygame.Surface] = WeakKeyDictionary()

DUMMY_TIMELINE = {
    "站立": (1, 18, True),    # start_frame, end_frame, loop
    "移动": (19, 33, True),
    "攻击1": (34, 51, False),
    "被打": (52, 52, False),
    "死亡": (53, 71, False),
}


def load_enemy_sprites(key: Any) -> dict[int, pygame.Surface]:
    """Loads and scales all frames for a monster sprite set."""
    global _SPRITES_CACHE
    if key in _SPRITES_CACHE:
        return _SPRITES_CACHE[key]

    key_str = str(key)
    if isinstance(key, int) or key_str.isdigit():
        folder = ASSETS_DIR / "onboarding" / "enemies" / f"dummy{key}"
        scale = 0.72
    elif key in ("snake", "小蛇"):
        folder = ASSETS_DIR / "enemies" / "snake"
        scale = 1.0
    elif key in ("cyclops", "独眼怪"):
        folder = ASSETS_DIR / "enemies" / "cyclops"
        scale = 1.0
    elif key in ("boss_snake", "BOSS眼镜蛇", "金光蛇王"):
        folder = ASSETS_DIR / "enemies" / "boss_snake"
        scale = 1.0
    elif key in ("umbrella", "雨伞怪"):
        folder = ASSETS_DIR / "enemies" / "umbrella"
        scale = 1.0
    elif key in ("cyclops2", "独眼怪2"):
        folder = ASSETS_DIR / "enemies" / "cyclops2"
        scale = 1.0
    elif key in ("boss_longneck", "Boss长脖怪", "长脖子女妖"):
        folder = ASSETS_DIR / "enemies" / "boss_longneck"
        scale = 1.0
    elif key in ("longneck_totem", "长脖怪图腾"):
        folder = ASSETS_DIR / "enemies" / "longneck_totem"
        scale = 1.0
    elif key_str.startswith("dummy"):
        folder = ASSETS_DIR / "onboarding" / "enemies" / key_str
        scale = 0.72
    else:
        folder = ASSETS_DIR / "enemies" / key_str
        scale = 1.0

    manifest_meta = load_stage12_enemy_manifest().get(folder.name, {})
    max_frame = int(manifest_meta.get("frame_count", 71))

    frames: dict[int, pygame.Surface] = {}
    if folder.is_dir():
        for frame_idx in range(1, max_frame + 1):
            loading_checkpoint()
            img_path = folder / f"{frame_idx}.png"
            if img_path.is_file():
                try:
                    surf = pygame.image.load(str(img_path))
                    if abs(scale - 1.0) > 0.01:
                        dw = round(surf.get_width() * scale)
                        dh = round(surf.get_height() * scale)
                        surf = pygame.transform.smoothscale(surf, (dw, dh))
                    # Match the display once instead of converting PNG pixel
                    # channels on every blit. Asset-only callers need no window.
                    if pygame.display.get_surface() is not None:
                        surf = surf.convert_alpha()
                    frames[frame_idx] = surf
                except Exception:
                    pass
    _SPRITES_CACHE[key] = frames
    return frames


def load_dummy_sprites(dummy_id: int) -> dict[int, pygame.Surface]:
    """Backward-compatible loader for tutorial dummies."""
    return load_enemy_sprites(dummy_id)


class MonsterVisual:
    """Manages monster animation states and frame advancing matching EnemySkin.as."""

    def __init__(
        self,
        dummy_id: int | None = None,
        sprite_key: str | None = None,
        name: str = "",
    ):
        self.dummy_id = dummy_id
        self.sprite_key = sprite_key
        self.name = name
        self.sprites: dict[int, pygame.Surface] = {}
        self.flipped_sprites: dict[int, pygame.Surface] = {}
        self.meta: dict[str, Any] = {}
        self.timeline: dict[str, tuple[int, int, bool]] = dict(DUMMY_TIMELINE)

        if self.sprite_key:
            self.sprites = load_enemy_sprites(self.sprite_key)
            self.meta = load_stage12_enemy_manifest().get(self.sprite_key, {})
            if self.meta.get("timeline"):
                self.timeline = {
                    k: (int(v[0]), int(v[1]), bool(v[2]))
                    for k, v in self.meta["timeline"].items()
                }
        elif self.dummy_id:
            self.sprites = load_dummy_sprites(self.dummy_id)

        self.current_action = "站立"
        self.current_frame = 1
        self.elapsed_time = 0.0
        self.is_finished = False
        self.anim_fps = float(ANIMATION_FPS)

    def play(self, action: str, force: bool = False):
        if action not in self.timeline and action.startswith("攻击") and "攻击1" in self.timeline:
            action = "攻击1"
        if action == self.current_action and not force and not self.is_finished:
            return
        self.current_action = action
        self.elapsed_time = 0.0
        self.is_finished = False
        if action in self.timeline:
            start_f, _, _ = self.timeline[action]
            self.current_frame = start_f
        else:
            self.current_frame = 1

    def update(self, dt: float):
        self.elapsed_time += dt
        if self.current_action in self.timeline:
            start_f, end_f, loop = self.timeline[self.current_action]
            frame_offset = int(self.elapsed_time * self.anim_fps)
            if loop:
                span = max(1, end_f - start_f + 1)
                self.current_frame = start_f + (frame_offset % span)
            else:
                target = start_f + frame_offset
                if target >= end_f:
                    self.current_frame = end_f
                    self.is_finished = True
                else:
                    self.current_frame = target
        else:
            self.current_frame = 1

    def get_draw_offset(self, facing: int, surf_size: tuple[int, int]) -> tuple[int, int]:
        """Return (dx, dy) relative to monster (centerx, bottom) matching SWF registration origin."""
        dw, dh = surf_size
        orig = self.meta.get("origin")
        if orig and len(orig) == 2:
            ox, oy = float(orig[0]), float(orig[1])
            if facing > 0:
                dx = -round(dw - ox)
            else:
                dx = -round(ox)
            dy = -round(oy)
            return dx, dy
        return -dw // 2, -dh

    def get_surface(self, facing: int) -> pygame.Surface | None:
        source = self.sprites.get(self.current_frame)
        if source is None:
            return None
        if facing > 0:
            flipped = _FLIPPED_SPRITES_CACHE.get(source)
            if flipped is None:
                flipped = pygame.transform.flip(source, True, False)
                _FLIPPED_SPRITES_CACHE[source] = flipped
            self.flipped_sprites[self.current_frame] = flipped
            return flipped
        return source


# ---------------------------------------------------------------------------
# Core Migrated Monster Entity
# ---------------------------------------------------------------------------
class MigratedEnemy:
    """Full-featured Monster entity implementing original Enemy.as logic."""

    def __init__(
        self,
        x: float,
        kind: int = 0,
        *,
        name: str | None = None,
        max_hp: int | None = None,
        speed: float | None = None,
        attack_damage: int | None = None,
        monster_id: int | None = None,
        ground_y: float | None = None,
        source_profile: dict[str, Any] | None = None,
    ):
        self.kind = kind
        self.name = name or ("关卡领主" if kind == 2 else ("重装护卫" if kind == 1 else "前哨小怪"))

        # Resolve monster ID from data
        if monster_id is None:
            monster_id = find_monster_id_by_name(self.name)
        self.monster_id = monster_id

        # Load raw data from original_monsters.json & original_monster_attacks.json
        monsters_db, attacks_db = load_monster_databases()
        data = monsters_db.get(str(monster_id), {}) if monster_id else {}
        self.attacks_data = attacks_db.get(str(monster_id), []) if monster_id else []
        self.source_profile = source_profile
        self.logic_fps = ANIMATION_FPS
        gravity_per_tick = float((source_profile or data).get("gravity_per_tick", data.get("gravity", 2)))
        self.is_flying = gravity_per_tick == 0
        self.gravity = gravity_per_tick * self.logic_fps ** 2
        self.visible = True
        self.flight_clock = 0.0
        self.flight_range = 0.0
        self.flight_downward = True
        self.flight_reroll = False
        self.firebird_attack_time: float | None = None
        self.source_ai_clock = 0.0
        if source_profile is not None:
            # Map 7 profiles must remain difficulty-specific. The historical
            # merged database overwrites ordinary values with later tables.
            data = dict(source_profile)
            data["speed"] = source_profile.get("speed_per_tick", 0)
            self.attacks_data = source_profile.get("attacks", [])

        # Dimensions & Base Stats
        if kind == 2:
            self.w, self.h = (76, 96) if max_hp is None or max_hp < 400 else (88, 110)
            base_hp = data.get("hp", 280)
            self.base_poise = data.get("poise", 107)
            self.stun_resistance_frames = 45
            self.default_speed = data.get("speed", 4) * 22.0 if data else 65.0
            self.attack_damage = attack_damage if attack_damage is not None else 18
            self.knockback_resist = data.get("knockback_resist", 0.6)
        elif kind == 1:
            self.w, self.h = (58, 78)
            base_hp = data.get("hp", 95)
            self.base_poise = data.get("poise", 103)
            self.stun_resistance_frames = DEFAULT_ENEMY_HURTSTUN_FRAMES
            self.default_speed = data.get("speed", 4) * 20.0 if data else 54.0
            self.attack_damage = attack_damage if attack_damage is not None else 13
            self.knockback_resist = data.get("knockback_resist", 0.85)
        else:
            self.w, self.h = (44, 58)
            base_hp = data.get("hp", 42)
            self.base_poise = data.get("poise", 102)
            self.stun_resistance_frames = DEFAULT_ENEMY_HURTSTUN_FRAMES
            self.default_speed = data.get("speed", 3) * 26.0 if data else 78.0
            self.attack_damage = attack_damage if attack_damage is not None else 8
            self.knockback_resist = data.get("knockback_resist", 1.0)

        # Enemy.as keeps these combat attributes on every enemy instance and
        # Player.HpXX reads them when an enemy hit lands.  Preserve explicit
        # constructor values for tutorial/custom dummies, but real stage
        # monsters use the values extracted from EnemyXML.
        self.attack_power = float(data.get("attack_power", 1.0) or 1.0)
        self.defense = float(data.get("defense", 0) or 0)
        self.magic_attack = float(data.get("magic_attack", 0) or 0)
        self.magic_defense = float(data.get("magic_defense", 0) or 0)
        if self.attacks_data:
            first_attack = self.attacks_data[0] if isinstance(self.attacks_data[0], dict) else {}
            damage_row = first_attack.get("damage", {}) if isinstance(first_attack.get("damage", {}), dict) else {}
            coeff = damage_row.get("hp_coeff", first_attack.get("hp", 0))
            try:
                coeff = float(coeff or 0)
            except (TypeError, ValueError):
                coeff = 0.0
            if source_profile is None:
                self.attack_damage = int(int(coeff) * self.attack_power)

        # Allow explicit constructor overrides for tests/custom waves
        if source_profile is not None:
            self.default_speed = float(data.get("speed", 0)) * self.logic_fps
            # v19200 firebird HP is 0.7 in all four tables. Enemy.as casts HP
            # to int, and EnemyHuoNiao has no replacement value. Keep the
            # raw value in source_profile, but allow a live, one-hit bird.
            base_hp = max(1, int(base_hp))
            self.defense = float(data.get("defense", 0))
            self.magic_attack = float(data.get("magic_attack", 0) or 0)
            if attack_damage is None and self.attacks_data:
                self.attack_damage = int(int(float(self.attacks_data[0].get("hp", 0) or 0)) * float(data.get("attack_factor", 1)))
        elif data:
            self.default_speed = float(data.get("speed", 0)) * self.logic_fps
        self.hp = self.max_hp = max_hp if max_hp is not None else base_hp
        self.speed = speed if speed is not None else self.default_speed
        source_fields = data.get("source_fields", {})
        self.jump_power = int(data.get("jump_power", source_fields.get("跳跃力", 0)))
        self.jump_time = int(data.get("jump_time", source_fields.get("跳跃时间", 0)))
        self._source_jump_runs: list[list[tuple[float, float]]] = []

        self.ground_y = float(ground_y) if ground_y is not None else float(GROUND_Y)
        self.current_platform = None
        self.rect = pygame.Rect(round(x), round(self.ground_y - self.h), self.w, self.h)
        self.x = float(x)
        self.y = float(self.rect.y)
        self.vy = 0.0
        self.airborne = False
        self.facing = -1

        # Original Poise & Stagger System (Enemy.as: 浮动硬直, 被攻击硬直)
        self.floating_poise = 0.0  # Cumulative stagger meter
        self.action_poise = 100    # Active poise from current attack
        self.hurt_timer = 0.0
        self.flash = 0.0

        # Original Movement & Easing System (Enemy.as: runPower)
        self.knockback_steps: list[tuple[float, float]] = []
        self.knockback_index = 0
        self.knockback_clock = 0.0
        self.knockback_direction = 1
        # Original Enemy.MoveRun keeps a launch-free hit on its current
        # vertical track while consuming horizontal runPower.  This flag
        # prevents the slope helper from turning that horizontal hit into an
        # artificial upward snap.
        self.horizontal_knockback_grounded = False

        # AI Behavior & Multi-Attack System (Enemy.as: attack_Time, attack_TimeNum)
        # Enemy.SkinData randomises the horizontal guard distance once when
        # the monster is created: max(0, guardX - Math.random() * 51).
        # This controls approach/stand spacing after an attack candidate is
        # rejected; it is separate from attack_XY.
        guard_x_base = float(data.get("guard_x", 30)) if data else 30.0
        self.guard_x = max(0, int(guard_x_base - random.random() * 51.0))
        self.guard_y = float(data.get("guard_y", 500)) if data else 500.0
        # These are the two Enemy.as gates checked in MoveData. Most ordinary
        # enemies leave them at zero, while special skills may set them from
        # outside the generic AI. Keep both spellings for migrated callers.
        self.gjcd_time = 0.0
        self.gjcd_Time = 0.0
        self.continuous_time = 0.0
        self.continuousTime = 0.0
        self.no_gongji_time = 0.0
        self.noGongJiTime = 0.0
        self.attack_ranges = data.get("attack_ranges", []) if data else []
        if not self.attack_ranges:
            self.attack_ranges = [{"index": 1, "x": 48, "y": 50}]

        # Per-attack cooldown timers
        self.attack_cooldowns: list[float] = []
        self.attack_intervals: list[float] = []
        for i, rng in enumerate(self.attack_ranges):
            interval_frames = 135
            if i < len(self.attacks_data):
                interval_frames = self.attacks_data[i].get("interval", 135)
            interval_sec = interval_frames / self.logic_fps
            self.attack_intervals.append(interval_sec)
            # Enemy.set_attack_Time starts attack_TimeNum at
            # int(interval * Math.random()), then counts upward.  Store the
            # equivalent remaining duration for both source and ordinary
            # monsters so the first attack has the same random delay.
            remaining_frames = interval_frames - int(interval_frames * random.random())
            self.attack_cooldowns.append(remaining_frames / self.logic_fps)

        # Backward-compatible attack cooldown timer
        self.attack_cd = self.attack_cooldowns[0] if self.attack_cooldowns else 0.5
        self.attack_frame: int | None = None
        self.attack_elapsed_frames = 0.0
        self.attack_did_hit = False
        self.current_attack_index = 0
        self.attack_serial = 0
        self._attack_hit_instance: tuple[int, int] | None = None
        # Every crossed source frame is retained until the caller resolves
        # this update, including attacks that finish within a long render frame.
        self.attack_samples: list[dict[str, Any]] = []
        self.attack_events: list[dict[str, Any]] = []
        self._consumed_attack_hits: set[tuple[int, int, int]] = set()

        # State Machine: "站立", "移动", "攻击1", "被打", "死亡"
        self.state = "站立"
        self.is_dead = False
        self.reward_eligible = True
        self.is_removed = False
        self.death_timer = 0.0

        # Visual Sprite Animation
        dummy_num = None
        sprite_key = None
        if "教学怪" in self.name:
            for did in (1, 2, 3, 4):
                if str(did) in self.name:
                    dummy_num = did
                    break
        elif "小蛇" in self.name or self.monster_id == 1:
            sprite_key = "snake"
        elif "独眼怪2" in self.name or self.monster_id == 5:
            sprite_key = "cyclops2"
        elif "独眼怪" in self.name or self.monster_id == 2:
            sprite_key = "cyclops"
        elif "眼镜蛇" in self.name or "金光蛇王" in self.name or self.monster_id == 3:
            sprite_key = "boss_snake"
        elif "雨伞" in self.name or self.monster_id == 4:
            sprite_key = "umbrella"
        elif "图腾" in self.name or self.monster_id == 100:
            sprite_key = "longneck_totem"
        elif "长脖" in self.name or self.monster_id == 6:
            sprite_key = "boss_longneck"
        elif self.monster_id in (20, 21, 22, 23):
            sprite_key = {
                20: "volcano_dinosaur3", 21: "volcano_dinosaur4",
                22: "volcano_firebird", 23: "volcano_boss",
            }[self.monster_id]
        self.visual = MonsterVisual(dummy_id=dummy_num, sprite_key=sprite_key, name=self.name)

    # Source spellings remain usable by migrated skills. These counters are
    # measured in source frames, unlike the public attack_cooldowns seconds.
    @property
    def gjcd_Time(self):
        return self.gjcd_time

    @gjcd_Time.setter
    def gjcd_Time(self, value):
        self.gjcd_time = value

    @property
    def continuousTime(self):
        return self.continuous_time

    @continuousTime.setter
    def continuousTime(self, value):
        self.continuous_time = value

    @property
    def noGongJiTime(self):
        return self.no_gongji_time

    @noGongJiTime.setter
    def noGongJiTime(self, value):
        self.no_gongji_time = value

    def consume_attack_hit(self, instance_key: tuple[int, int], target: Any) -> bool:
        """Consume one HitXX contact for one player, including invincible hits."""
        key = (int(instance_key[0]), int(instance_key[1]), id(target))
        if key in self._consumed_attack_hits:
            return False
        self._consumed_attack_hits.add(key)
        if tuple(instance_key) == self._attack_hit_instance:
            self.attack_did_hit = True
        return True

    def _record_attack_frame(self, *, time_offset: float, remaining_dt: float):
        if self.attack_frame is None:
            return
        event = {
            "frame": self.attack_frame,
            "serial": self.attack_serial,
            "attack_index": self.current_attack_index,
            "state": self.state,
            "start": self.attack_elapsed_frames == 0,
            "source_x": self.rect.centerx,
            "x": self.rect.centerx,
            "root_y": self.rect.bottom,
            "facing": self.facing,
            "damage": self.attack_damage,
            "effect": dict(self.current_attack_effect()) if self.attacks_data else None,
            # Consumers can advance a newly emitted projectile only through
            # the part of this render update after its source spawn tick.
            "time_offset": time_offset,
            "remaining_dt": remaining_dt,
        }
        self.attack_events.append(event)
        hitbox = self.attack_hitbox()
        if hitbox is not None:
            self.attack_samples.append({
                **event,
                "instance_key": self._attack_hit_instance,
                "hitbox": hitbox.copy(),
            })

    def hitbox(self) -> pygame.Rect:
        """Returns entity hurtbox matching original Hit.as bounds."""
        if self.source_profile is not None and self.visual.meta.get("hurtbox"):
            x, y, width, height = self.visual.meta["hurtbox"]
            left = -x - width if self.facing > 0 else x
            return pygame.Rect(round(self.rect.centerx + left), round(self.rect.bottom + y),
                               max(1, round(width)), max(1, round(height)))
        if self.kind == 2:
            width, height = round(self.w * 0.9), round(self.h * 0.95)
        else:
            width, height = ENEMY_HITBOX_SIZE
        return pygame.Rect(
            self.rect.centerx - width // 2,
            self.rect.bottom - height + 10,
            width,
            height,
        )

    def attack_hitbox(self) -> pygame.Rect | None:
        """Returns attack hitbox on active hit frame."""
        if self.attack_frame is None:
            return None
        # Ordinary stage enemies also have frame-accurate HitXX rectangles in
        # stage1_stage2_manifest.json. The old fallback ran first whenever
        # source_profile was absent, making ordinary enemies hit at dummy frame 34.
        atk_boxes = self.visual.meta.get("attack_hitboxes") if self.visual and hasattr(self.visual, "meta") else None
        if atk_boxes is None and self.attack_frame == ENEMY_ATTACK_FRAMES[0]:
            instance_key = (self.attack_serial, 0)
            if instance_key != self._attack_hit_instance:
                self.attack_did_hit = False
                self._attack_hit_instance = instance_key
            if self.kind == 2:
                left, top, width, height = (-20, -round(self.h * 0.9), round(self.w * 0.6), round(self.h * 0.5))
            else:
                left, top, width, height = ENEMY_ATTACK_HITBOX
            if self.facing < 0:
                left = -left - width
            return pygame.Rect(
                self.rect.centerx + left,
                self.rect.bottom + top,
                width,
                height,
            )
        if atk_boxes:
            box = atk_boxes.get(str(self.attack_frame))
            if box and len(box) == 4:
                instances = self.visual.meta.get("attack_instances", {})
                if str(self.attack_frame) in instances:
                    instance = instances[str(self.attack_frame)]
                else:
                    frames = sorted(int(k) for k in atk_boxes.keys())
                    instance = 0
                    previous = None
                    for frame in frames:
                        if previous is not None and frame != previous + 1:
                            instance += 1
                        if frame == int(self.attack_frame):
                            break
                        previous = frame
                instance_key = (self.attack_serial, instance)
                if instance_key != self._attack_hit_instance:
                    self.attack_did_hit = False
                    self._attack_hit_instance = instance_key
                bx, by, bw, bh = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                if self.facing > 0:
                    left = round(-bx - bw)
                else:
                    left = round(bx)
                return pygame.Rect(
                    self.rect.centerx + left,
                    self.rect.bottom + round(by),
                    max(1, round(bw)),
                    max(1, round(bh)),
                )
        return None

    def current_attack_data(self) -> dict[str, Any]:
        """Return the raw EnemySkin attack row for the active attack."""
        if 0 <= self.current_attack_index < len(self.attacks_data):
            return self.attacks_data[self.current_attack_index]
        return {}

    def current_attack_effect(self) -> dict[str, Any]:
        """Return normalized damage/effect fields for the active hit."""
        row = self.current_attack_data()
        damage = row.get("damage") if isinstance(row.get("damage"), dict) else row
        effect = row.get("effect") if isinstance(row.get("effect"), dict) else row
        return {
            "hp": float(row.get("hp", damage.get("hp_coeff", damage.get("hp", self.attack_damage))) or 0),
            "hp_coeff": float(damage.get("hp_coeff", row.get("hp", self.attack_damage)) or 0),
            "hit_count": max(1, int(effect.get("hit_count", row.get("hit_count", 1)) or 1)),
            "knockback": float(damage.get("knockback", row.get("knockback", 0)) or 0),
            "launch": float(damage.get("launch", row.get("launch", 0)) or 0),
            "duration": int(damage.get("duration", row.get("duration", 0)) or 0),
            "stun": int(effect.get("stun", row.get("stun", 0)) or 0),
            "type": int(effect.get("type", row.get("type", 0)) or 0),
            "space": int(effect.get("space", row.get("space", 0)) or 0),
            "total_time": int(effect.get("total_time", row.get("total_time", 0)) or 0),
            "value": int(effect.get("value", row.get("value", 0)) or 0),
        }

    def current_action_poise(self) -> float:
        """Returns poise/super-armor value for current state."""
        if self.state.startswith("攻击") and self.current_attack_index < len(self.attacks_data):
            return float(self.attacks_data[self.current_attack_index].get("action_poise", 100))
        return float(self.base_poise)

    def update(self, dt: float, player: Any, platforms: list[Platform] | None = None,
               *, world_width: float | None = None):
        """Run complete 27 Hz source ticks and retain every crossed hit window."""
        self.attack_samples.clear()
        self.attack_events.clear()
        self._consumed_attack_hits = {
            key for key in self._consumed_attack_hits if key[0] >= self.attack_serial
        }
        # A spawned actor may start outside the world before its first tick.
        if world_width is not None:
            half_width = self.w / 2.0
            self.x = max(-200.0 - half_width,
                         min(float(world_width) + 200.0 - half_width, self.x))
            self.rect.x = round(self.x)
        if self.is_removed:
            return
        dt = max(0.0, float(dt))
        carried_ticks = self.source_ai_clock
        self.source_ai_clock += dt * self.logic_fps
        ticks = int(self.source_ai_clock + 1e-9)
        self.source_ai_clock = max(0.0, self.source_ai_clock - ticks)
        for tick_index in range(ticks):
            self._update_source_tick(1 / self.logic_fps, player, platforms, world_width=world_width)
            time_offset = min(dt, max(0.0, (tick_index + 1 - carried_ticks) / self.logic_fps))
            self._record_attack_frame(time_offset=time_offset, remaining_dt=max(0.0, dt - time_offset))
            if self.is_removed:
                break

    def _update_source_tick(self, dt: float, player: Any, platforms: list[Platform] | None,
                            *, world_width: float | None):
        """Advance one original ENTER_FRAME, independent of render cadence."""
        if self.is_removed:
            return
        previous_action = self.visual.current_action

        if platforms is None:
            default_ground = getattr(self, "ground_y", GROUND_Y)
            platforms = [Platform(pygame.Rect(0, round(default_ground), 3000, 120), is_one_way=False)]

        def _bounded_x(candidate_x: float) -> float:
            if world_width is None:
                return candidate_x
            # Enemy.MoveRun clamps the source registration point (the feet's
            # center), not the body rectangle. Keep the 200px spawn margin.
            half_width = self.w / 2.0
            return max(-200.0 - half_width,
                       min(float(world_width) + 200.0 - half_width, candidate_x))

        self.x = _bounded_x(self.x)
        self.rect.x = round(self.x)

        def _get_landing_platform(foot_x, prev_bot, curr_bot, vy):
            if vy < 0:
                return None
            best_plat = None
            highest_top = 9999.0
            for plat in platforms:
                if plat.covers_x(foot_x):
                    surface_y = plat.surface_y(foot_x)
                    if plat.is_one_way:
                        if prev_bot <= surface_y + 14 and curr_bot >= surface_y - 2:
                            if surface_y < highest_top:
                                highest_top = surface_y
                                best_plat = plat
                    else:
                        if curr_bot >= surface_y and prev_bot <= surface_y + max(1, plat.rect.height):
                            if surface_y < highest_top:
                                highest_top = surface_y
                                best_plat = plat
            return best_plat

        def _get_ground_beneath(foot_x, y_bottom):
            best_y = 580.0
            for plat in platforms:
                if plat.covers_x(foot_x):
                    surface_y = plat.surface_y(foot_x)
                    if surface_y >= y_bottom - 4 and surface_y < best_y:
                        best_y = float(surface_y)
            return best_y

        def _move_horizontal_with_walls(move_x: float):
            """Move one runPower slice without crossing a solid platform wall."""
            if abs(move_x) <= 1e-9:
                return
            old_x = self.x
            candidate_x = _bounded_x(old_x + move_x)
            old_left = old_x
            old_right = old_x + self.w
            candidate_left = candidate_x
            candidate_right = candidate_x + self.w
            body_top = self.y
            body_bottom = self.y + self.h
            for plat in platforms:
                if plat.is_one_way:
                    continue
                # A standing enemy may move along its current top surface. A
                # different solid platform whose side crosses the body is a
                # retaining wall, matching Enemy.MoveRun's map hit test.
                wall_overlap = body_bottom > plat.rect.top + 6 and body_top < plat.rect.bottom
                if not wall_overlap:
                    continue
                if move_x > 0 and old_right <= plat.rect.left and candidate_right > plat.rect.left:
                    candidate_x = float(plat.rect.left - self.w)
                    break
                if move_x < 0 and old_left >= plat.rect.right and candidate_left < plat.rect.right:
                    candidate_x = float(plat.rect.right)
                    break
            self.x = candidate_x

        # ----------------------------------------------------
        # 1. Death Sequence (frames 53-71 dissolve & crumble)
        # ----------------------------------------------------
        if self.is_dead:
            self.visual.update(dt)
            self.death_timer += dt
            if self.visual.is_finished or self.death_timer >= 1.2:
                self.is_removed = True
            return

        # Check death trigger
        if self.hp <= 0:
            self.is_dead = True
            self.state = "死亡"
            self.visual.play("死亡", force=True)
            self.attack_frame = None
            return

        # ----------------------------------------------------
        # 2. Timers & Cooldowns
        # ----------------------------------------------------
        self.hurt_timer = max(0.0, self.hurt_timer - dt)
        self.flash = max(0.0, self.flash - dt)
        self.continuous_time = max(0, self.continuous_time - 1)
        # Enemy.Attack_TimeXX pauses elapsed attack counters while
        # noGongJiTime is active, including its last countdown frame. It does
        # not prevent an already-ready attack, nor does it stop movement.
        if self.no_gongji_time > 0:
            self.no_gongji_time = max(0, self.no_gongji_time - 1)
        else:
            for i in range(len(self.attack_cooldowns)):
                remaining = self.attack_cooldowns[i] - dt
                self.attack_cooldowns[i] = 0.0 if remaining < 1e-9 else remaining
        self.attack_cd = self.attack_cooldowns[0] if self.attack_cooldowns else 0.0
        if self.firebird_attack_time is not None:
            previous_bird_time = self.firebird_attack_time
            self.firebird_attack_time += dt
            if previous_bird_time < 0.460 <= self.firebird_attack_time:
                self.visible = self.state == "被打"
            if self.firebird_attack_time >= 1.500:
                # EnemyHuoNiao's timeout sets life=0 directly. Unlike a
                # player's fatal hit, this path never invokes drop/reward
                # functions in Enemy.HpXX/HpXX2.
                self.reward_eligible = False
                self.hp = 0
                self.is_dead = True
                self.state = "死亡"
                self.visual.play("死亡", force=True)
                self.attack_frame = None
                return

        # ----------------------------------------------------
        # 3. Active Attack Progression
        # ----------------------------------------------------
        if self.attack_frame is not None:
            act_name = self.state if self.state in self.visual.timeline else "攻击1"
            start_f, end_f, _ = self.visual.timeline.get(act_name, (ENEMY_ATTACK_FRAMES[0], ENEMY_ATTACK_FRAMES[1], False))
            self.attack_elapsed_frames += 1
            total_attack_frames = max(1, end_f - start_f + 1)
            if self.attack_elapsed_frames >= total_attack_frames:
                self.attack_frame = None
                self.state = "站立"
                self.visual.play("站立")
            else:
                self.attack_frame = start_f + int(self.attack_elapsed_frames)

        # ----------------------------------------------------
        # 4. Knockback & Launch Physics (runPower)
        # ----------------------------------------------------
        upward_run_applied = False
        self.knockback_clock += dt * self.logic_fps
        while self.knockback_clock >= 1 and self.knockback_index < len(self.knockback_steps):
            move_x, move_y = self.knockback_steps[self.knockback_index]
            _move_horizontal_with_walls(move_x * self.knockback_direction)
            self.y += move_y
            if move_y < 0:
                # Enemy.MoveData resets gravityNum while the combined
                # runPower is upward. Gravity starts only after that run
                # ends; adding it here shortens the authored launch arc.
                upward_run_applied = True
                self.vy = 0.0
            self.knockback_index += 1
            self.knockback_clock -= 1
            foot_x = self.x + self.w / 2.0
            if self.is_flying:
                self.airborne = False
                continue

            # The original Enemy.MoveRun handles horizontal runPower with a
            # separate pixel loop.  A launch-free hit has runY == 0, so that
            # loop changes x only; it never repositions the enemy to the new
            # slope height.  Snapping to surface_y here makes a dash hit
            # visibly jump uphill and diverges from the original behaviour.
            horizontal_ground_lock = (
                self.horizontal_knockback_grounded
                and self.current_platform is not None
                and self.current_platform.covers_x(foot_x)
            )
            if horizontal_ground_lock:
                self.airborne = False
                if not self.airborne:
                    self.vy = 0.0
                continue

            under_y = _get_ground_beneath(foot_x, self.y + self.h)
            if self.y + self.h < under_y - 2:
                self.airborne = True
            elif not self.airborne:
                self.y = float(under_y - self.h)

        if self.knockback_index >= len(self.knockback_steps):
            self.horizontal_knockback_grounded = False

        if self.is_flying:
            self.airborne = False
            self.vy = 0.0
            self.current_platform = None
            self.rect.y = round(self.y)
        elif (self.airborne and not upward_run_applied
              and not any(run and run[0][1] < 0 for run in self._source_jump_runs)):
            prev_bot = self.y + self.h
            self.vy += self.gravity * dt
            self.y += self.vy * dt
            curr_bot = self.y + self.h
            foot_x = self.x + self.w / 2.0
            landed = _get_landing_platform(foot_x, prev_bot, curr_bot, self.vy)
            if landed is not None:
                self.y = float(landed.surface_y(foot_x) - self.h)
                self.vy = 0.0
                self.airborne = False
                self.current_platform = landed
            elif curr_bot >= 580:
                self.y = float(580 - self.h)
                self.vy = 0.0
                self.airborne = False
            self.rect.y = round(self.y)
        elif self.airborne:
            self.rect.y = round(self.y)

        # ----------------------------------------------------
        # 5. AI Decision Loop (Enemy.as MoveData & WhereAreYou)
        # ----------------------------------------------------
        # WhereAreYou() uses the enemy root and selects the nearest player.
        # The runtime currently supplies one player, but accepting an iterable
        # here keeps the same selection rule for future co-op callers.
        targets = player if isinstance(player, (list, tuple)) else (player,)
        targets = tuple(t for t in targets if t is not None and getattr(t, "rect", None) is not None)
        self.rect.x = round(self.x)
        target = min(
            targets,
            key=lambda t: abs(t.rect.centerx - self.rect.centerx),
            default=None,
        )
        dx = target.rect.centerx - self.rect.centerx if target is not None else 0
        dy = target.rect.bottom - self.rect.bottom if target is not None else 0
        if self.state == "被打" and self.hurt_timer <= 0 and self.continuous_time <= 0:
            self.state = "站立"
            self.visual.play("站立")

        idle_for_source_ai = (
            target is not None
            and self.attack_frame is None
            and self.state in ("站立", "移动", "跳")
            and self.hurt_timer <= 0
        )
        can_act = (
            idle_for_source_ai
            and self.gjcd_time <= 0
            and self.continuous_time <= 0
        )
        # MoveData samples the slot before checking the two action gates.
        attack_candidates = ([random.randrange(len(self.attack_ranges))]
                             if idle_for_source_ai and self.attack_ranges else [])

        if can_act:
            abs_dx = abs(dx)
            abs_dy = abs(dy)

            # Check attack triggers
            triggered_attack = False
            # One random attack slot is sampled per ENTER_FRAME. An unready
            # slot does not fall through to another ready attack.
            for i in attack_candidates:
                rng = self.attack_ranges[i]
                is_ready = i < len(self.attack_cooldowns) and self.attack_cooldowns[i] <= 0
                # Enemy.as uses strict comparisons for both attack distances.
                if is_ready and abs_dx < rng["x"] and abs_dy < rng["y"]:
                    # Launch attack
                    self.current_attack_index = i
                    self.attack_serial += 1
                    self.facing = 1 if dx > 0 else -1
                    if i < len(self.attacks_data):
                        row = self.attacks_data[i]
                        damage = row.get("damage") if isinstance(row.get("damage"), dict) else row
                        coefficient = float(damage.get("hp_coeff", row.get("hp", 0)) or 0)
                        factor = float(self.source_profile.get("attack_factor", 1)) if self.source_profile is not None else self.attack_power
                        self.attack_damage = int(int(coefficient) * factor)
                    if self.monster_id == 22:
                        self.firebird_attack_time = 0.0
                    interval = self.attack_intervals[i] if i < len(self.attack_intervals) else 1.25
                    if i < len(self.attack_cooldowns):
                        self.attack_cooldowns[i] = interval
                    self.attack_cd = interval
                    act_label = f"攻击{i + 1}"
                    if act_label not in self.visual.timeline:
                        act_label = "攻击1"
                    start_f, _, _ = self.visual.timeline.get(act_label, (ENEMY_ATTACK_FRAMES[0], ENEMY_ATTACK_FRAMES[1], False))
                    self.attack_frame = start_f
                    self.attack_elapsed_frames = 0.0
                    self.attack_did_hit = False
                    self.floating_poise = 0.0  # Reset stagger meter on attack
                    self.state = act_label
                    self.visual.play(act_label, force=True)
                    triggered_attack = True
                    break

            if not triggered_attack:
                # The broad stand window is hard-coded in Enemy.MoveData;
                # guard_y belongs to the data and is not used for this test.
                if self.name == "火鸟王" or self.monster_id in (5005, 5006, 5014, 95):
                    if self.state != "移动":
                        self.state = "移动"
                        self.visual.play("移动")
                elif abs_dx < 50 and abs_dy < 500:
                    if self.state != "站立":
                        self.state = "站立"
                        self.visual.play("站立")
                elif dx > self.guard_x or dx < -self.guard_x:
                    # Move toward player
                    self.facing = 1 if dx > 0 else -1
                    self.x = _bounded_x(self.x + self.facing * self.speed * dt)
                    for plat in ([] if self.is_flying else platforms):
                        foot_x = self.x + self.w / 2.0
                        plat_top = plat.surface_y(foot_x) if plat.covers_x(foot_x) else float(plat.rect.top)
                        if not plat.is_one_way and self.y + self.h > plat_top + 6:
                            if self.facing > 0 and self.x + self.w > plat.rect.left and self.x < plat.rect.left:
                                self.x = float(plat.rect.left - self.w)
                            elif self.facing < 0 and self.x < plat.rect.right and self.x + self.w > plat.rect.right:
                                self.x = float(plat.rect.right)
                    # Keep a grounded monster attached to a continuous slope
                    # immediately after horizontal movement. This is separate
                    # from the fallback proximity check below so a larger
                    # frame step or a fast monster cannot be marked airborne
                    # just because the surface changed height several pixels.
                    if not self.airborne and self.current_platform is not None:
                        foot_x = self.x + self.w / 2.0
                        if self.current_platform.covers_x(foot_x):
                            self.y = float(self.current_platform.surface_y(foot_x) - self.h)
                            self.rect.y = round(self.y)
                    if self.state != "移动":
                        self.state = "移动"
                        self.visual.play("移动")
                else:
                    if self.state != "站立":
                        self.state = "站立"
                        self.visual.play("站立")
            if not self.airborne and not self.is_flying:
                # A monster walking across a slope can change height by more
                # than the old flat-ground tolerance in a single frame. Solid
                # terrain is continuous, so snap directly to its surface;
                # only one-way platforms need the small proximity check.
                foot_x = self.x + self.w / 2.0
                foot_bot = self.y + self.h
                support = None
                support_y = None
                for plat in platforms:
                    if not plat.covers_x(foot_x):
                        continue
                    surface_y = plat.surface_y(foot_x)
                    if plat.is_one_way and abs(foot_bot - surface_y) > 6.0:
                        continue
                    if support_y is None or surface_y < support_y:
                        support = plat
                        support_y = surface_y
                if support is not None and support_y is not None:
                    self.y = float(support_y - self.h)
                    self.rect.y = round(self.y)
                    self.current_platform = support
                else:
                    self.airborne = True
        elif self.hurt_timer > 0:
            if self.state != "被打":
                self.state = "被打"
                self.visual.play("被打")

        # Enemy.MoveData samples this branch for each idle/move/jump tick,
        # even when the attack gates are closed. A zero jump height still
        # contributes a short horizontal runPower, as in the shipped tables.
        if idle_for_source_ai and int(random.random() * 60) == 0 and not self.airborne:
            self._source_jump_runs.append(original_run_power_steps(
                self.facing * self.speed / self.logic_fps * 0.8,
                self.jump_power,
                self.jump_time,
                parabola=0.2,
            ))
        if self._source_jump_runs:
            jump_dx = jump_dy = 0.0
            for run in self._source_jump_runs:
                if run:
                    move_x, move_y = run.pop(0)
                    jump_dx += move_x
                    jump_dy += move_y
            self._source_jump_runs = [run for run in self._source_jump_runs if run]
            # MoveRun copies its combined runX/runY into int locals before
            # traversing collision pixels.
            _move_horizontal_with_walls(math.trunc(jump_dx))
            previous_bottom = self.y + self.h
            self.y += math.trunc(jump_dy)
            if jump_dy < 0 and not self.is_flying:
                self.airborne = True
                self.vy = 0.0
            elif jump_dy > 0 and not self.is_flying:
                landed = _get_landing_platform(self.x + self.w / 2, previous_bottom, self.y + self.h, jump_dy)
                if landed is not None:
                    self.y = float(landed.surface_y(self.x + self.w / 2) - self.h)
                    self.airborne = False
                    self.vy = 0.0
                    self.current_platform = landed
            self.rect.y = round(self.y)

        if self.monster_id == 22 and can_act and self.state == "移动":
            # EnemyHuoNiao.otherGoTo moves five source pixels each tick and
            # changes amplitude at the bounds around root y=200.
            self.flight_clock += dt * self.logic_fps
            while self.flight_clock >= 1:
                self.flight_clock -= 1
                if self.flight_reroll:
                    self.flight_range = random.uniform(50, 150)
                    self.flight_reroll = False
                if self.y + self.h < 200 + self.flight_range and self.flight_downward:
                    self.y += 5
                else:
                    self.flight_downward = False
                    self.flight_reroll = True
                if self.y + self.h > 200 - self.flight_range and not self.flight_downward:
                    self.y -= 5
                else:
                    self.flight_downward = True
                    self.flight_reroll = True
            self.rect.y = round(self.y)

        # Keep AI distance checks and attack hitboxes in sync with movement in
        # the same frame; previously rect.x lagged by one update tick.
        self.rect.x = round(self.x)
        if self.attack_frame is not None:
            # A newly entered attack displays its start frame for one source
            # tick. Combat and rendering must observe the same frame number.
            self.visual.current_frame = self.attack_frame
            self.visual.elapsed_time = self.attack_elapsed_frames / self.logic_fps
        else:
            self.visual.update(dt if self.visual.current_action == previous_action else 0)

    def take_hit(
        self,
        damage: int,
        source_x: float,
        launch_speed: float = 0,
        stun_duration: float = 0.12,
        knockback: float = 15,
        motion_duration: int = 0,
        attacker_facing: int | None = None,
    ):
        """Processes player attack impact, super armor, stagger, and knockback."""
        if self.is_dead:
            return

        self.hp -= damage
        self.flash = 0.12

        # Original Floating Poise & Stagger Calculation (Enemy.as lines 1034-1045)
        self.floating_poise += random.uniform(0.0, 0.3)
        effective_poise = self.current_action_poise() + self.floating_poise
        attacker_hitstun = stun_duration * self.logic_fps

        # Super-armor check: if attacker stun exceeds poise, interrupt action
        is_interrupted = (attacker_hitstun >= effective_poise - self.base_poise) or (launch_speed != 0)

        if is_interrupted:
            self.attack_frame = None
            self.attack_elapsed_frames = 0.0
            self.hurt_timer = max(self.hurt_timer, stun_duration)
            self.state = "被打"
            self.visual.play("被打", force=True)

        # Directional impulse
        if attacker_facing is None:
            self.knockback_direction = 1 if self.rect.centerx > source_x else -1
        else:
            self.knockback_direction = attacker_facing

        self.vy = 0.0
        if self.knockback_resist != 0:
            self._source_jump_runs.clear()
        self.horizontal_knockback_grounded = False
        if launch_speed < 0:
            # Slammed directly to ground (e.g. Skill 2 final slam)
            self.knockback_steps = []
            support = getattr(self, "current_platform", None)
            if support is not None:
                slam_ground = support.surface_y(self.x + self.w / 2.0)
            else:
                slam_ground = getattr(self, "ground_y", GROUND_Y)
            self.y = float(slam_ground - self.h)
            self.rect.y = round(self.y)
            self.airborne = False
        else:
            effective_knockback = knockback * self.knockback_resist
            effective_launch = launch_speed * self.knockback_resist
            self.knockback_steps = original_run_power_steps(
                effective_knockback,
                effective_launch,
                motion_duration,
                parabola=0.2,
            )
            self.horizontal_knockback_grounded = (
                not self.airborne
                and bool(self.knockback_steps)
                and all(abs(step_y) <= 1e-6 for _step_x, step_y in self.knockback_steps)
            )
            if self.horizontal_knockback_grounded:
                self.airborne = False
                self.vy = 0.0
            # A raised/slope platform can sit well above the global ground
            # constant.  Use the active support surface when deciding whether
            # a hit launches the enemy; otherwise every hit on Map1_1's
            # upper shelf would incorrectly switch to airborne physics.
            support = getattr(self, "current_platform", None)
            support_y = None
            if support is not None and support.covers_x(self.x + self.w / 2.0):
                support_y = support.surface_y(self.x + self.w / 2.0)
            if support_y is None:
                support_y = getattr(self, "ground_y", GROUND_Y)
            if launch_speed > 0 or self.y + self.h < support_y - 2:
                self.airborne = True

        self.knockback_index = 0
        self.knockback_clock = 0.0

        if self.hp <= 0:
            self.is_dead = True
            self.state = "死亡"
            self.visual.play("死亡", force=True)
            self.attack_frame = None


# Alias for drop-in replacement
Enemy = MigratedEnemy
