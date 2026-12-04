"""A small playable Python prototype of the original Flash action RPG."""

import json
import math
import os
import random
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pygame

from hidpi import (
    discard_scaled_surfaces,
    ByteLRUCache,
    get_scaled_cjk_font,
    scale_point,
    scale_rect,
    scale_surface_cached,
    set_render_quality,
    surface_storage_bytes,
)
from system_menu import OriginalSystemMenu, DEFAULT_KEYS
from save_state import save_game, load_game, slot_labels, SaveStateError
from levels import (ALL_STAGES, STAGE_SUBMAP_DOORS, STAGE_SUBMAPS, STAGE_WAVE_COUNTS,
                    STAGES, TUTORIAL_STAGE, VOLCANO_MAPS)
from volcano_stage import VolcanoEncounter, sampled_ground_surface
from volcano_projectiles import VolcanoProjectiles
from volcano_hazards import VolcanoHazards
from enemy_combat import apply_enemy_hit, enemy_received_damage, stage_combat_profile
from stage_enemy_actions import StageEnemyActions
from loot_rules import get_enemy_loot_profile, roll_enemy_loot
from world_loot import WorldLoot
from lobby import LobbyScene, LOBBY_GROUND_Y, LOBBY_WORLD_WIDTH
from hud_and_bag import InventoryBagModal, InventoryState, OriginalHUD, _safe_crisp_text
from onboarding import (
    WEAPON_NAMES,
    OpeningCutscene,
    WeaponSelectionScreen,
)
from monster_system import (
    MigratedEnemy as Enemy,
    MonsterVisual,
    Platform,
    load_dummy_sprites,
    load_enemy_sprites,
    load_stage12_enemy_manifest,
    find_monster_id_by_name,
)
from start_screen import STAGE_SIZE, StartScreen, _enable_windows_dpi_awareness
from ui_hitbox import ContentHitbox
from frame_cache import LazyFrames
from loading_progress import LoadingProgress, loading_checkpoint
from loading_screen import OriginalLoadingScreen


WIDTH, HEIGHT = STAGE_SIZE
FPS = 60
ANIMATION_FPS = 30
WORLD_WIDTH = 1600
GROUND_Y = 523
GRAVITY = 1850
DOUBLE_TAP_WINDOW = 0.30
# Player.as moves once per original 27 fps logic frame, independently of the
# desktop render rate and the currently migrated character animation rate.
MOVEMENT_FPS = 27
PLAYER_WALK_PIXELS = 6
PLAYER_RUN_MULTIPLIER = 1.5
PLAYER_JUMP_POWER = 145
PLAYER_JUMP_TICKS = 8
# The tutorial character/enemy SWFs define these Hit shapes in twips.
PLAYER_HITBOX_SIZE = (42, 89)
ENEMY_HITBOX_SIZE = (60, 100)
ENEMY_ATTACK_HITBOX = (-12, -97, 32, 33)
ENEMY_ATTACK_FRAMES = (34, 51)
# Placeholder enemies use the common 100-tick EnemySkin resistance as a base;
# actual monsters can differ and need their own EnemySkin data.
DEFAULT_ENEMY_HURTSTUN_FRAMES = 100
FALLBACK_ATTACK_HITSTUN_FRAMES = {
    "normal": 10,
    "run": 14,
    "up": 24,
    "down": 18,
    "air": 12,
    "skill1": 22,
    "skill2": 24,
    "skill3": 24,
    "skill4": 35,
}
SWORDSMAN_SKILL_FILE = Path(__file__).resolve().parent / "python_assets" / "original_swordsman_skills.json"
try:
    with SWORDSMAN_SKILL_FILE.open("r", encoding="utf-8") as skill_file:
        _skill_rows = json.load(skill_file).get("records", [])
    SWORDSMAN_SKILLS = {
        row["skill_type"]: row for row in _skill_rows if str(row.get("level")) == "1"
    }
except (OSError, ValueError, KeyError, TypeError):
    SWORDSMAN_SKILLS = {}

SWORDSMAN_FRAME_FILE = Path(__file__).resolve().parent / "python_assets" / "original_swordsman_player_frames.json"
try:
    with SWORDSMAN_FRAME_FILE.open("r", encoding="utf-8") as frame_file:
        _frame_rows = json.load(frame_file).get("records", [])
    SWORDSMAN_FRAME_DATA = {}
    for _row in _frame_rows:
        SWORDSMAN_FRAME_DATA.setdefault(_row["action"], {})[_row["frame"]] = _row
except (OSError, ValueError, KeyError, TypeError):
    SWORDSMAN_FRAME_DATA = {}

ATTACK_SKILL_TYPES = {
    "normal1": "a1",
    "normal2": "a2",
    "normal3": "a3",
    "normal4": "a4",
    "run": "a5",
    "up": "a6",
    "down": "a7",
    "air": "a1",
    "skill1": "a8",
    "skill2": "a9",
    "skill3": "a10",
    "skill4": "a11",
}
ATTACK_LOCK_FRAMES = {
    "normal": 8,
    "air": 8,
    "run": 11,
    "up": 12,
    "down": 23,
    "skill1": 19,
    "skill2": 40,
    "skill3": 36,
    "skill4": 46,
}
SKILL_ACTIONS = {
    "skill1": "技能1",
    "skill2": "技能2",
    "skill3": "技能3",
    "skill4": "技能4",
}
# The original Enemy.HpXX() applies a tutorial-only damage gate after the
# HitXX collision check.  The hit is consumed even when it is rejected, but
# HP, hit stun and combo effects are not applied.  Keep the rules keyed by the
# original monster IDs so the tutorial names remain presentation-only.
TUTORIAL_DAMAGE_ATTACKS = {
    # Enemy.as also exempts a hit whose parent is the original
    # ``法师魔法弹`` projectile when fighting dummy 9001.
    9001: frozenset(("normal", "air", "mage_projectile")),
    9002: frozenset(("up",)),
    9003: frozenset(("down",)),
    9004: frozenset(("skill1",)),
}
TUTORIAL_DAMAGE_HINTS = {
    9001: "请按J普通攻击",
    9002: "请按W+J特殊攻击",
    9003: "请按S+J特殊攻击",
    9004: "请按H施放技能",
}
COMBO_INPUT_WINDOW_FRAMES = 15
SKY = (20, 30, 57)
WHITE = (241, 245, 255)
HITBOX_DEBUG_COLORS = {
    "玩家受击": (55, 220, 255),
    "敌人受击": (255, 85, 90),
    "玩家攻击": (255, 225, 65),
    "敌人攻击": (255, 155, 55),
    "单向跳台": (0, 255, 200),
    "地面地形": (255, 175, 45),
}

STAGE_PLATFORMS = {
    888: [
        # 试炼密林 (原生 1600×600)：左侧泥地 (y=516)，右侧抬高石阶 (y=444)，台阶立壁在 x=790
        Platform(pygame.Rect(0, 516, 791, 120), is_one_way=False),
        Platform(pygame.Rect(790, 444, 1600 - 790, 160), is_one_way=False),
        # 教学跳台 (单向跳跃/下穿战术跳台)
        Platform(pygame.Rect(289, 412, 222, 14), is_one_way=True),
        Platform(pygame.Rect(1089, 334, 244, 14), is_one_way=True),
    ],
    1: [
        # 落月之原第一张子地图的地面包含缓坡、陡坡和右侧长缓坡。
        # rect 只提供实体厚度，slope_points 是从 SWF 碰撞形状读取的站立面。
        Platform(
            pygame.Rect(0, 462, WORLD_WIDTH, 161),
            is_one_way=False,
            # Map1_1 shape 66: shallow curve to x≈632, steep rise to x≈824,
            # then a shallow rise to the far edge. Source shape transform is
            # (-400,-200); these are world-space collision coordinates.
            slope_points=(
                # Keep the game world's established y=523 entrance baseline;
                # the original shape's first few pixels are a shallow 3px
                # rounding curve that is visually absorbed by the grass edge.
                (0, 523), (600, 523),
                (631.7, 517.1), (680, 504.3), (720, 493.7),
                (760, 483.1), (800, 472.6), (824.2, 466.2),
                (1000, 464.8), (1200, 463.3), (1400, 461.7), (1600, 460.2),
            ),
        ),
        Platform(pygame.Rect(140, 427, 130, 14), is_one_way=True),
        Platform(pygame.Rect(380, 382, 260, 14), is_one_way=True),
        Platform(pygame.Rect(720, 427, 140, 14), is_one_way=True),
        Platform(pygame.Rect(820, 342, 280, 14), is_one_way=True),
        Platform(pygame.Rect(920, 262, 180, 14), is_one_way=True),
        Platform(pygame.Rect(1180, 342, 240, 14), is_one_way=True),
    ],
    2: [
        # 落月之森 (原生 1600×600)：基础地面 (y=523) 与多层战术浮空跳台
        Platform(pygame.Rect(0, GROUND_Y, WORLD_WIDTH, 120), is_one_way=False),
        Platform(pygame.Rect(300, 402, 240, 14), is_one_way=True),
        Platform(pygame.Rect(620, 327, 260, 14), is_one_way=True),
        Platform(pygame.Rect(960, 252, 320, 14), is_one_way=True),
        Platform(pygame.Rect(1280, 342, 220, 14), is_one_way=True),
    ],
}

# Ground profiles are keyed by the extracted sub-map shown for each wave.
# Values are world-space (x, y) points along the visible grass/stone edge.
STAGE_GROUND_PROFILES = {
    (1, 1): (
        (0, 523), (600, 523),
        (631.7, 517.1), (680, 504.3), (720, 493.7),
        (760, 483.1), (800, 472.6), (824.2, 466.2),
        (1000, 464.8), (1200, 463.3), (1400, 461.7), (1600, 460.2),
    ),
    (1, 2): ((0, 526.4), (400, 525.0), (800, 522.3), (1200, 519.3), (1600, 516.3)),
    (1, 3): ((0, 524.9), (400, 523.5), (800, 520.8), (1200, 517.8), (1600, 514.8)),
    # Map1_4 shape 36: the first ~435 px are a very shallow rise, then the
    # original path drops about 38 px between world x=435 and x=537.  The
    # final quadratic continues the shallow rise to y≈521.7 at x=1600.
    (1, 4): ((0, 491.4), (200, 490.0), (400, 487.7), (435, 487.3), (537, 525.3), (864, 524.3), (1200, 523.4), (1600, 521.7)),
    (1, 5): ((0, 519.9), (400, 518.5), (800, 515.8), (1200, 512.8), (1600, 509.8)),
}


def _map1_2_shape56_surface_y(world_x: float) -> float:
    """Exact Map1_2 collision top from original shape 56.

    The SWF path is::

        M2369.3 772.25 L36.15 772.25 L36.15 726.6
        Q646.15 727.1 1267.75 721.75 L2369.3 713.6

    Map_1_2 is registered at (-400, -200), so the quadratic segment is
    evaluated in world coordinates after that translation.  The final segment
    is linear.  Keeping the evaluator in SVG geometry avoids visual guesses
    and preserves the shallow rise that is easy to miss in screenshots.
    """
    x = float(world_x)
    # SVG x values translated by the Map_1_2 root transform (-400, -200).
    q0_x, q0_y = -363.85, 526.60
    qc_x, qc_y = 246.15, 527.10
    q1_x, q1_y = 867.75, 521.75
    line1_x, line1_y = q1_x, q1_y
    line2_x, line2_y = 1969.30, 513.60

    if x <= q0_x:
        return q0_y
    if x <= q1_x:
        t = (x - q0_x) / (q1_x - q0_x)
        omt = 1.0 - t
        return omt * omt * q0_y + 2.0 * omt * t * qc_y + t * t * q1_y
    if x >= line2_x:
        return line2_y
    t = (x - line1_x) / (line2_x - line1_x)
    return line1_y + (line2_y - line1_y) * t


def _quadratic_y_for_x(
    world_x: float,
    p0: tuple[float, float],
    control: tuple[float, float],
    p1: tuple[float, float],
) -> float:
    """Evaluate a monotonic SVG quadratic by its x coordinate.

    SWF collision paths are stored as SVG-style quadratic commands.  The game
    queries the top edge at a world x, so the parameter has to be recovered
    from x(t) before evaluating y(t).  All extracted map curves are monotonic
    in x; the small fallback clamp also keeps this helper safe at endpoints.
    """
    x = float(world_x)
    x0, y0 = p0
    xc, yc = control
    x1, y1 = p1
    if x <= x0:
        return float(y0)
    if x >= x1:
        return float(y1)
    # x(t) = a*t^2 + b*t + c, with c = x0 - x for the requested coordinate.
    a = x0 - 2.0 * xc + x1
    b = 2.0 * (xc - x0)
    c = x0 - x
    if abs(a) < 1e-9:
        t = -c / b if abs(b) > 1e-9 else 0.0
    else:
        disc = max(0.0, b * b - 4.0 * a * c)
        root = math.sqrt(disc)
        candidates = ((-b + root) / (2.0 * a), (-b - root) / (2.0 * a))
        t = next((candidate for candidate in candidates if 0.0 <= candidate <= 1.0), 0.0)
    t = max(0.0, min(1.0, t))
    omt = 1.0 - t
    return omt * omt * y0 + 2.0 * omt * t * yc + t * t * y1


def _map1_4_shape36_surface_y(world_x: float) -> float:
    """Exact Map1_4 collision top from original shape 36.

    The extracted shape is translated by the Map1_4 root transform (-400,
    -200).  In source coordinates its upper boundary is::

        M2366.3 774.75 L33.15 774.75 L33.15 729.1
        Q19.9 709.8 29.05 685.9 L397 691.45
        Q615.3 690.3 835.1 687.25 L937.15 725.25
        Q1049.2 726.1 1264.75 724.25
        Q2345.25 722.15 2366.3 716.1

    World x is source x minus 400 and world y is source y minus 200.  The
    first tiny curve (source x≈20..30) is outside the playable world; the
    evaluator therefore starts at the first visible portion of the
    (397,691.45) quadratic and preserves the sharp drop at x≈537.
    """
    sx = float(world_x) + 400.0
    if sx <= 397.0:
        return 691.45 - 200.0
    if sx <= 835.1:
        return _quadratic_y_for_x(sx, (397.0, 691.45), (615.3, 690.3), (835.1, 687.25)) - 200.0
    if sx <= 937.15:
        t = (sx - 835.1) / (937.15 - 835.1)
        return (687.25 + (725.25 - 687.25) * t) - 200.0
    if sx <= 1264.75:
        return _quadratic_y_for_x(sx, (937.15, 725.25), (1049.2, 726.1), (1264.75, 724.25)) - 200.0
    if sx <= 2366.3:
        return _quadratic_y_for_x(sx, (1264.75, 724.25), (2345.25, 722.15), (2366.3, 716.1)) - 200.0
    return 716.1 - 200.0


def get_shadow_surface(
    x: float,
    bottom_y: float,
    platforms: list[Platform],
    current_platform: Platform | None = None,
) -> tuple[float, Platform | None]:
    """Find the nearest supporting platform/ground surface beneath a shadow center."""
    if current_platform is not None:
        # Keep the legacy support hint behaviour at platform edges while using
        # the profile height whenever the queried x lies on a slope.
        surface_y = current_platform.surface_y(x) if current_platform.covers_x(x) else float(current_platform.rect.top)
        if abs(bottom_y - surface_y) <= 4:
            return float(surface_y), current_platform

    best_y = float(HEIGHT)
    best_plat: Platform | None = None
    for plat in platforms:
        if plat.covers_x(x):
            surface_y = plat.surface_y(x)
            if surface_y >= bottom_y - 4 and surface_y < best_y:
                best_y = float(surface_y)
                best_plat = plat

    if best_plat is None:
        # Edge standing fallback before physics updates current_platform
        for plat in platforms:
            if plat.rect.left - 15 <= x <= plat.rect.right + 15:
                surface_y = plat.surface_y(x)
                if abs(surface_y - bottom_y) <= 4 and surface_y < best_y:
                    best_y = float(surface_y)
                    best_plat = plat

    return best_y, best_plat


def get_surface_y_beneath(x: float, bottom_y: float, platforms: list[Platform]) -> float:
    """Finds the nearest platform/ground surface directly below (x, bottom_y)."""
    return get_shadow_surface(x, bottom_y, platforms)[0]


def draw_ground_shadow(
    screen: pygame.Surface,
    world_cx: float,
    bottom_y: float,
    platforms: list[Platform],
    base_w: int,
    base_h: int,
    camera: float,
    current_platform: Platform | None = None,
    *,
    render_scale: float = 1.0,
) -> None:
    """Render a soft, altitude-scaled translucent ground shadow clipped to its surface."""
    s = max(0.5, float(render_scale))
    surface_y, support_plat = get_shadow_surface(
        world_cx, bottom_y, platforms, current_platform=current_platform
    )
    height_above = max(0.0, surface_y - bottom_y)
    shrink = max(0.38, 1.0 - height_above / 280.0)
    alpha_fade = max(0.35, 1.0 - height_above / 320.0)
    sw = max(round(12 * s), round(base_w * shrink * s))
    sh = max(round(4 * s), round(base_h * shrink * s))
    sx = round((world_cx - camera) * s - sw / 2)
    sy = round((surface_y - 1) * s - sh / 2)

    sh_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
    pygame.draw.ellipse(sh_surf, (8, 10, 18, round(72 * alpha_fade)), (0, 0, sw, sh))
    inset_x = max(2, round(sw * 0.16))
    inset_y = max(1, round(sh * 0.18))
    if sw - 2 * inset_x > 2 and sh - 2 * inset_y > 1:
        pygame.draw.ellipse(
            sh_surf,
            (6, 8, 15, round(105 * alpha_fade)),
            (inset_x, inset_y, sw - 2 * inset_x, sh - 2 * inset_y),
        )

    if support_plat is not None:
        clip_l = round((support_plat.rect.left - camera) * s)
        clip_r = round((support_plat.rect.right - camera) * s)
        vis_l = max(sx, clip_l)
        vis_r = min(sx + sw, clip_r)
        if vis_r <= vis_l:
            return
        screen.blit(sh_surf, (vis_l, sy), area=pygame.Rect(vis_l - sx, 0, vis_r - vis_l, sh))
    else:
        screen.blit(sh_surf, (sx, sy))

ROOT = Path(__file__).resolve().parent


# The original SWF does not render combat values with a system font.  It
# places six 70x70 digit MovieClips over one another, with a small vertical
# stair step between slots.  Keep these assets lazy so importing main.py and
# running headless tests does not require an initialized display.
_DAMAGE_DIGIT_FRAMES: dict[int, pygame.Surface] | None = None
_DAMAGE_STYLE_FRAMES: dict[str, tuple[pygame.Surface, ...]] = {}
_DAMAGE_STAR_FRAMES: dict[str, pygame.Surface] = {}


def _load_damage_digit_frames() -> dict[int, pygame.Surface]:
    global _DAMAGE_DIGIT_FRAMES
    if _DAMAGE_DIGIT_FRAMES is not None:
        return _DAMAGE_DIGIT_FRAMES
    frames: dict[int, pygame.Surface] = {}
    source_dir = ROOT / "python_assets" / "original_damage" / "digits"
    for digit in range(10):
        # SWF frame 10 is the glyph for zero; frames 1..9 are their glyphs.
        frame = 10 if digit == 0 else digit
        path = source_dir / f"{frame}.png"
        if not path.is_file():
            continue
        try:
            frames[digit] = pygame.image.load(str(path)).convert_alpha()
        except pygame.error:
            try:
                frames[digit] = pygame.image.load(str(path))
            except pygame.error:
                pass
    _DAMAGE_DIGIT_FRAMES = frames
    return frames


def _damage_style_color(style: str, luma: float) -> tuple[int, int, int]:
    """Map the orange/red source glyph to the SWF's colored variants."""
    stops = {
        "hit": ((8, 42, 112), (0, 145, 215), (247, 255, 255)),
        "critical": ((105, 0, 42), (255, 72, 165), (255, 244, 252)),
        "special": ((0, 58, 0), (0, 170, 68), (235, 255, 235)),
    }.get(style)
    if stops is None:
        return (round(luma), round(luma), round(luma))
    dark, mid, light = stops
    t = max(0.0, min(1.0, luma / 255.0))
    if t < 0.58:
        u = t / 0.58
        return tuple(round(dark[i] + (mid[i] - dark[i]) * u) for i in range(3))
    u = (t - 0.58) / 0.42
    return tuple(round(mid[i] + (light[i] - mid[i]) * u) for i in range(3))


def _tint_damage_frame(source: pygame.Surface, style: str) -> pygame.Surface:
    if style == "attack":
        return source.copy()
    result = pygame.Surface(source.get_size(), pygame.SRCALPHA, 32)
    for py in range(source.get_height()):
        for px in range(source.get_width()):
            r, g, b, a = source.get_at((px, py))
            if a == 0:
                continue
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            nr, ng, nb = _damage_style_color(style, luma)
            result.set_at((px, py), (nr, ng, nb, a))
    return result


def _get_damage_style_frames(style: str) -> tuple[pygame.Surface, ...] | None:
    cached = _DAMAGE_STYLE_FRAMES.get(style)
    if cached is not None:
        return cached
    base = _load_damage_digit_frames()
    if len(base) < 10:
        return None
    frames = tuple(_tint_damage_frame(base[digit], style) for digit in range(10))
    _DAMAGE_STYLE_FRAMES[style] = frames
    return frames


def _get_damage_star(style: str) -> pygame.Surface | None:
    if style not in ("critical", "special"):
        return None
    cached = _DAMAGE_STAR_FRAMES.get(style)
    if cached is not None:
        return cached
    filename = "critical_star.png" if style == "critical" else "special_star.png"
    path = ROOT / "python_assets" / "original_damage" / filename
    if not path.is_file():
        return None
    try:
        star = pygame.image.load(str(path)).convert_alpha()
    except pygame.error:
        try:
            star = pygame.image.load(str(path))
        except pygame.error:
            return None
    _DAMAGE_STAR_FRAMES[style] = star
    return star


def _draw_damage_star(surface: pygame.Surface, style: str) -> None:
    """Draw the yellow burst behind critical/special SWF numbers."""
    star = _get_damage_star(style)
    if star is not None:
        surface.blit(star, (0, 0))
        return
    if style not in ("critical", "special"):
        return
    cx, cy = 27, 32
    outer = []
    inner = []
    for index in range(8):
        angle = -math.pi / 2 + index * math.pi / 4
        radius = 30 if index % 2 == 0 else 10
        outer.append((round(cx + math.cos(angle) * radius), round(cy + math.sin(angle) * radius)))
    for index in range(8):
        angle = -math.pi / 2 + index * math.pi / 4
        radius = 22 if index % 2 == 0 else 7
        inner.append((round(cx + math.cos(angle) * radius), round(cy + math.sin(angle) * radius)))
    pygame.draw.polygon(surface, (255, 196, 25, 220), outer)
    pygame.draw.polygon(surface, (255, 235, 102, 235), inner)


def has_complete_frame_set(directory, frame_count):
    return directory.is_dir() and all(
        (directory / f"{frame}.png").is_file()
        for frame in range(1, frame_count + 1)
    )


def group_active_hit_frames(relative_frames, hit_count):
    """Group contiguous SWF HitXX frames into the skill XML's configured hits."""
    frames = sorted(set(relative_frames))
    hit_count = min(max(0, int(hit_count)), len(frames))
    if not frames or not hit_count:
        return {}

    runs = []
    for frame in frames:
        if not runs or frame != runs[-1][-1] + 1:
            runs.append([frame])
        else:
            runs[-1].append(frame)

    if hit_count < len(runs):
        runs = sorted(runs, key=len, reverse=True)[:hit_count]

    group_counts = [1] * len(runs)
    remaining = hit_count - len(group_counts)
    total_frames = sum(map(len, runs))
    ideal = [hit_count * len(run) / total_frames for run in runs]
    while remaining:
        candidates = [i for i, run in enumerate(runs) if group_counts[i] < len(run)]
        if not candidates:
            break
        chosen = max(candidates, key=lambda i: (ideal[i] - group_counts[i], len(runs[i])))
        group_counts[chosen] += 1
        remaining -= 1

    grouped_frames = {}
    group_id = 0
    for run, count in zip(runs, group_counts):
        for index in range(count):
            start = index * len(run) // count
            end = (index + 1) * len(run) // count
            for frame in run[start:end]:
                grouped_frames[frame] = group_id
            group_id += 1
    return grouped_frames


class OriginalCharacterVisual:
    """Play the original base-character SWF frames using their registered pivot."""

    FPS = ANIMATION_FPS  # Current animation playback rate; source movement uses MOVEMENT_FPS.
    FRAME_COUNT = 413
    # Stable foot anchor for the native frame canvas. Hair/helmet silhouettes
    # must not move the body, clothing, weapon or gameplay collision origin.
    NATIVE_FRAME_ANCHOR = (416, 219)
    FIXED_SPRITE_DIR = ROOT / "python_assets" / "player0_fixed_frames"
    HEADLESS_SPRITE_DIR = ROOT / "python_assets" / "player0_headless_frames"
    SPRITE_DIR = FIXED_SPRITE_DIR
    TIMELINE_FILE = ROOT / "python_assets" / "player0_timeline.json"
    DEFAULT_ARMOR_DIR = ROOT / "python_assets" / "player_default_armor_frames"
    DEFAULT_ARMOR_TIMELINE = ROOT / "python_assets" / "default_armor_timeline.json"
    S4_COSTUME_DIR = ROOT / "python_assets" / "player_s4_costume_frames"
    S4_COSTUME_TIMELINE = ROOT / "python_assets" / "s4_costume_timeline.json"
    WEAPON_MANIFEST = ROOT / "python_assets" / "weapon_timelines.json"
    WEAPON_HITBOX_MANIFEST = ROOT / "python_assets" / "weapon_hitboxes.json"
    WEAPON_SWF_SPRITE_IDS = {
        1235: 1681,
        1108: 1904,
        1168: 1235,
        1044: 1044,
        492: 492,
    }
    SWORD_LAYER_DIRS = {
        1235: ROOT / "python_assets" / "weapon_layers" / "gold9_sword",
    }
    WEAPONS = (
        (1235, "DefineSprite_1681_剑金9"),
        (1108, "DefineSprite_1904_剑金11"),
        (1168, "DefineSprite_1235_剑蓝1"),
        (1044, "DefineSprite_1044_剑蓝4"),
        (492, "DefineSprite_492_剑金10"),
    )
    # Player.AddSkin_W adds the weapon at the same root as the body. PNG
    # export canvas origins, not a blade's alpha bounds, determine placement.
    WEAPON_TUNING = {
        1108: {"scale": 1.00, "offset": (0, 0)},
        1235: {"scale": 1.00, "offset": (0, 0)},
        1168: {"scale": 1.00, "offset": (0, 0)},
        1044: {"scale": 1.00, "offset": (0, 0)},
        492: {"scale": 1.00, "offset": (0, 0)},
    }
    CHARACTER_CACHE_DIR = ROOT / "python_assets" / "character_cache"
    CHARACTER_CACHE_MANIFEST = CHARACTER_CACHE_DIR / "manifest.json"
    # Version 4 uses native vector heads and precomputed per-frame shadows.
    CHARACTER_CACHE_VERSION = 4
    # Equipped main/offhand combinations stay hot. Only decoded composites
    # for other equipment share this budget; active equipment is additional.
    INACTIVE_COMBO_CACHE_BYTES = 32 * 1024 * 1024
    COSTUME_KEYS = ("default", "s4")
    WEAPON_KEYS = ("gold9", "gold11", "blue1", "blue4", "rose")
    # Player.as calls SkinPlay("技能2") on the same skin_W child that is
    # attached to the Player root.  The SWF registration point therefore
    # applies unchanged to 技能2; do not add an action-specific Y correction.
    _SHADOW_METRICS_CACHE: dict[tuple[str, int], tuple[float, int] | None] = {}

    def __init__(self, load_cache=True):
        self.frames = []
        self.actions = {}
        self.anchor_x = 0
        self.anchor_y = 0
        self.canvas_width = 0
        self.action = None
        self.desired_action = "站"
        self.frame = 1
        self.accumulator = 0.0
        self.loop = True
        self.one_shot = False
        self.available = False
        self.armor_frames = []
        self.armor_actions = {}
        self.armor_action = None
        self.armor_frame = 1
        self.armor_frame_count = 0
        self.armor_visible = True
        self.armor_origin_x = 389.7
        self.armor_origin_y = 97.9
        self.body_origin_x = 408.85
        self.body_origin_y = 218.65
        self.s4_costume_frames = []
        self.s4_body_frames = []
        self.s4_origin_x = 421.75
        self.s4_origin_y = 182.05
        self.costume_index = 0
        self.weapon_frames = []
        self.weapon_sword_frames = []
        self.weapon_index = 0
        self.weapon_swf_sprite_id = None
        self.weapon_register = None
        self.weapon_offset = (0, 0)
        self.weapon_hitbox_data = {}
        self.use_cache = False
        self._cached_combos = {}
        self._combo_cache_bytes = {}
        self._protected_combo_keys = set()
        self._active_combo_key = None
        self._weapon_layer_cache = {}
        self._weapon_timeline = None
        self._active_combo_frames = None
        self._cache_manifest = None
        # Source layers support equipment combinations missing from the cache.
        # Both those PNGs and the composites have native stage resolution;
        # decoding separate layers during a scaled draw adds no vector detail.
        self._original_layers_loaded = False
        self._hit_group_cache = {}
        if self.WEAPON_HITBOX_MANIFEST.is_file():
            with self.WEAPON_HITBOX_MANIFEST.open("r", encoding="utf-8") as hitbox_file:
                self.weapon_hitbox_data = json.load(hitbox_file).get("sprites", {})
        if load_cache and self._try_load_cache():
            return
        self._load_original_frames()

    def _try_load_cache(self):
        if not self.CHARACTER_CACHE_MANIFEST.is_file() or not self.TIMELINE_FILE.is_file():
            return False
        try:
            with self.CHARACTER_CACHE_MANIFEST.open("r", encoding="utf-8") as manifest_file:
                self._cache_manifest = json.load(manifest_file)
            if self._cache_manifest.get("cache_version") != self.CHARACTER_CACHE_VERSION:
                return False
            with self.TIMELINE_FILE.open("r", encoding="utf-8") as timeline_file:
                sprite = json.load(timeline_file)["sprites"]["248"]
            self.actions = {
                label["name"]: (label["frame"], label["end_frame"])
                for label in sprite["labels"]
            }
            self.canvas_width = 800
            self.anchor_x, self.anchor_y = self.NATIVE_FRAME_ANCHOR
            self.use_cache = True
            self.costume_index = 0
            self.weapon_index = 0
            self._set_active_combo(0, 0)
            self.available = bool(self._active_combo_frames and self.actions)
            if self.available:
                self.play("站", loop=True, force=True)
            return self.available
        except Exception:
            self.use_cache = False
            return False

    def _set_weapon_registration(self, weapon_index):
        weapon_id, _sprite_name = self.WEAPONS[weapon_index]
        self.weapon_swf_sprite_id = self.WEAPON_SWF_SPRITE_IDS.get(weapon_id)
        origin = self.weapon_hitbox_data[str(self.weapon_swf_sprite_id)]["root_origin"]
        self.weapon_register = (self.body_origin_x - origin[0], self.body_origin_y - origin[1])
        self.weapon_offset = (0, 0)
        self.weapon_index = weapon_index

    def _set_active_combo(self, costume_index, weapon_index):
        self._set_weapon_registration(weapon_index)

        combo_key = f"{self.COSTUME_KEYS[costume_index]}_{self.WEAPON_KEYS[weapon_index]}"
        if combo_key not in self._cached_combos:
            combo_dir = self.CHARACTER_CACHE_DIR / combo_key
            info_dict = self._cache_manifest.get("combinations", {}).get(combo_key, {})
            combo_sizes = self._combo_cache_bytes
            def load_frame(index):
                f_num = index + 1
                meta = info_dict.get(str(f_num), {})
                w, h = meta.get("size", (0, 0))
                if w > 0 and h > 0:
                    img_path = combo_dir / f"{f_num}.png"
                    # A missing nonempty frame is a failed cache, not a valid
                    # transparent pose. Let draw fall back to source layers.
                    surf_left = pygame.image.load(str(img_path)).convert_alpha()
                    surf_right = pygame.transform.flip(surf_left, True, False)
                    ox, oy = meta["offset"]
                    ox_right = -ox - w
                    combo_sizes[combo_key] += (
                        surface_storage_bytes(surf_left) + surface_storage_bytes(surf_right)
                    )
                    return ((surf_left, ox, oy), (surf_right, ox_right, oy))
                return None
            self._cached_combos[combo_key] = LazyFrames(self.FRAME_COUNT, load_frame)
            self._combo_cache_bytes[combo_key] = 0
        # Dict insertion order records selection recency without touching any
        # unvisited animation frames or changing either weapon's playback.
        frames = self._cached_combos.pop(combo_key)
        self._cached_combos[combo_key] = frames
        self._active_combo_key = combo_key
        self._active_combo_frames = self._cached_combos[combo_key]
        self._trim_combo_cache()

    def protect_equipped_combos(self, costume_index, weapon_indices):
        """Keep the two equipped weapons resident, without loading their art."""
        self._protected_combo_keys = {
            f"{self.COSTUME_KEYS[costume_index]}_{self.WEAPON_KEYS[index]}"
            for index in weapon_indices if index is not None
        }
        self._trim_combo_cache()

    def _trim_combo_cache(self):
        protected = self._protected_combo_keys | {self._active_combo_key}
        inactive_bytes = sum(size for key, size in self._combo_cache_bytes.items()
                             if key not in protected)
        for key, frames in self._cached_combos.items():
            if inactive_bytes <= self.INACTIVE_COMBO_CACHE_BYTES:
                break
            if key in protected or not self._combo_cache_bytes.get(key):
                continue
            surfaces = [variant[0] for entry in frames.loaded_values() if entry is not None
                        for variant in entry]
            discard_scaled_surfaces(surfaces)
            frames.clear()
            inactive_bytes -= self._combo_cache_bytes[key]
            self._combo_cache_bytes[key] = 0

    def _load_original_frames(self):
        if not self.TIMELINE_FILE.exists() or not self.SPRITE_DIR.is_dir():
            return
        with self.TIMELINE_FILE.open("r", encoding="utf-8") as timeline_file:
            sprite = json.load(timeline_file)["sprites"]["248"]
        self.actions = {
            label["name"]: (label["frame"], label["end_frame"])
            for label in sprite["labels"]
        }
        stand_frame = pygame.image.load(str(self.SPRITE_DIR / "25.png")).convert_alpha()
        anchor_box = stand_frame.get_bounding_rect(min_alpha=1)
        if anchor_box.width == 0 or anchor_box.height == 0:
            return
        self.canvas_width = stand_frame.get_width()
        self.anchor_x, self.anchor_y = self.NATIVE_FRAME_ANCHOR
        self.frames = self._load_cropped_frames(self.SPRITE_DIR, sprite["frame_count"])
        self._load_default_armor()
        self._load_s4_costume()
        self.available = bool(self.frames and self.actions)
        if self.available:
            self._load_weapon(self.weapon_index)
            self.play("站", loop=True, force=True)
            self._original_layers_loaded = True

    def _ensure_original_layers(self) -> bool:
        """Load native source layers when a composite is unavailable."""
        if self._original_layers_loaded:
            return bool(self.frames and self.actions and self.weapon_frames)

        saved = {name: getattr(self, name) for name in (
            "action", "desired_action", "frame", "armor_action", "armor_frame",
            "costume_index", "weapon_index", "loop", "one_shot", "accumulator",
        )}
        try:
            self._load_original_frames()
            return bool(self.frames and self.actions and self.weapon_frames)
        except Exception:
            return False
        finally:
            for name, value in saved.items():
                setattr(self, name, value)
            if self.armor_action not in self.armor_actions and self.action in self.armor_actions:
                self.armor_action = self.action
                start, end = self.armor_actions[self.action]
                relative_frame = self.frame - self.actions[self.action][0]
                self.armor_frame = min(end, start + relative_frame)

    def _load_default_armor(self):
        if not self.DEFAULT_ARMOR_TIMELINE.exists():
            return
        with self.DEFAULT_ARMOR_TIMELINE.open("r", encoding="utf-8") as timeline_file:
            timeline = json.load(timeline_file)
        if not has_complete_frame_set(self.DEFAULT_ARMOR_DIR, timeline["frame_count"]):
            return
        self.armor_actions = {
            label["name"]: (label["frame"], label["end_frame"])
            for label in timeline["labels"]
            if label["name"] in self.actions
        }
        self.armor_origin_x, self.armor_origin_y = timeline["registration_point"]
        self.body_origin_x, self.body_origin_y = timeline["body_registration_point"]
        self.armor_frames = self._load_cropped_frames(
            self.DEFAULT_ARMOR_DIR, timeline["frame_count"]
        )
        self.armor_frame_count = len(self.armor_frames)

    def _load_s4_costume(self):
        if not self.S4_COSTUME_TIMELINE.exists():
            return
        with self.S4_COSTUME_TIMELINE.open("r", encoding="utf-8") as timeline_file:
            timeline = json.load(timeline_file)
        if timeline["frame_count"] != len(self.frames):
            return
        if not has_complete_frame_set(self.S4_COSTUME_DIR, timeline["frame_count"]):
            return
        if not has_complete_frame_set(self.HEADLESS_SPRITE_DIR, len(self.frames)):
            return
        actions = {
            label["name"]: (label["frame"], label["end_frame"])
            for label in timeline["labels"]
        }
        if actions != self.actions:
            return
        self.s4_origin_x, self.s4_origin_y = timeline["registration_point"]
        self.s4_costume_frames = self._load_cropped_frames(
            self.S4_COSTUME_DIR, timeline["frame_count"]
        )
        self.s4_body_frames = self._load_cropped_frames(
            self.HEADLESS_SPRITE_DIR, len(self.frames)
        )

    @staticmethod
    def _load_cropped_frames(directory, frame_count):
        def load_frame(index):
            image = pygame.image.load(str(directory / f"{index + 1}.png")).convert_alpha()
            rect = image.get_bounding_rect(min_alpha=1)
            if rect.width and rect.height:
                return image.subsurface(rect).copy(), (rect.left, rect.top, rect.right, rect.bottom)
            return None, (0, 0, 0, 0)
        return LazyFrames(frame_count, load_frame)

    def _load_weapon(self, index):
        """Select resident weapon layers; decode only frames actually drawn."""
        if index not in self._weapon_layer_cache:
            if self._weapon_timeline is None:
                if not self.WEAPON_MANIFEST.is_file():
                    return
                self._weapon_timeline = json.loads(self.WEAPON_MANIFEST.read_text("utf-8"))["sprites"]
            weapon_id, sprite_name = self.WEAPONS[index]
            sprite = self._weapon_timeline.get(str(weapon_id))
            if not sprite:
                return
            weapon_actions = {label["name"]: (label["frame"], label["end_frame"])
                              for label in sprite["labels"]}
            if weapon_actions != self.actions or sprite["frame_count"] != len(self.frames):
                return
            weapon_dir = ROOT / "python_assets" / "weapon_frames" / sprite_name
            if not weapon_dir.is_dir():
                return

            def load_frame(frame_index):
                frame_number = frame_index + 1
                path = weapon_dir / f"{frame_number}.png"
                image = pygame.image.load(str(path)).convert_alpha()
                rect = image.get_bounding_rect(min_alpha=1)
                if rect.width and rect.height:
                    return image.subsurface(rect).copy(), (rect.left, rect.top, rect.right, rect.bottom)
                return None, (0, 0, 0, 0)

            sword_layer_dir = self.SWORD_LAYER_DIRS.get(weapon_id)

            def load_sword_frame(frame_index):
                frame_number = frame_index + 1
                if not sword_layer_dir or not 47 <= frame_number < 79:
                    return None
                path = sword_layer_dir / f"{frame_number}.png"
                if not path.is_file():
                    return None
                image = pygame.image.load(str(path)).convert_alpha()
                rect = image.get_bounding_rect(min_alpha=1)
                if rect.width and rect.height:
                    return image.subsurface(rect).copy(), (rect.left, rect.top, rect.right, rect.bottom)
                return None

            # Asset rebuilding belongs to the offline tools, never the input
            # handler. Like the original loaded SWF classes, these sequences
            # are retained when another equipped weapon becomes active.
            self._weapon_layer_cache[index] = (
                LazyFrames(sprite["frame_count"], load_frame),
                LazyFrames(sprite["frame_count"], load_sword_frame) if sword_layer_dir else (),
            )
        self.weapon_frames, self.weapon_sword_frames = self._weapon_layer_cache[index]
        self._set_weapon_registration(index)

    def cycle_weapon(self):
        if self.use_cache:
            next_index = (self.weapon_index + 1) % len(self.WEAPONS)
            if self._original_layers_loaded:
                self._load_weapon(next_index)
            self._set_active_combo(self.costume_index, next_index)
        elif self.available:
            self._load_weapon((self.weapon_index + 1) % len(self.WEAPONS))

    def hitboxes_at(self, world_x, world_bottom, facing):
        """Return the SWF weapon's active HitXX rectangles in world coordinates."""
        if not self.weapon_swf_sprite_id or not self.weapon_register:
            return []
        sprite_data = self.weapon_hitbox_data.get(str(self.weapon_swf_sprite_id), {})
        frame_boxes = sprite_data.get("active_frames", {}).get(str(self.frame), ())
        if not frame_boxes:
            return []

        # The original HitXX objects stay active for every exported frame that
        # contains a hit shape.  In particular, 跑攻 has active HitXX shapes on
        # frames 79-87; do not replace that source window with a hand-picked
        # 82-85 subset.
        current_action = getattr(self, "action", None)

        weapon_id, _sprite_name = self.WEAPONS[self.weapon_index]
        tuning = self.WEAPON_TUNING[weapon_id]
        scale = float(tuning["scale"])
        canvas_width = sprite_data["canvas_size"][0] * scale
        register_x, register_y = self.weapon_register
        offset_x, offset_y = self.weapon_offset
        boxes = []
        for left, top, right, bottom in frame_boxes:
            left *= scale
            top *= scale
            right *= scale
            bottom *= scale
            if facing > 0:
                world_left = world_x + self.anchor_x - register_x - right
                world_right = world_x + self.anchor_x - register_x - left
            else:
                world_left = world_x - self.anchor_x + register_x + left
                world_right = world_x - self.anchor_x + register_x + right
            world_left += offset_x * facing
            world_right += offset_x * facing
            world_top = world_bottom - self.anchor_y + register_y + top + offset_y
            world_bottom_box = world_bottom - self.anchor_y + register_y + bottom + offset_y

            # Adjust hitbox boundaries to match visual effects and prevent phantom hits / blind spots
            if current_action == "技能1" or 259 <= self.frame <= 277:
                # Expand vertical reach to cover the full visible energy wave down to ground
                world_top = min(world_top, world_bottom - 135)
                world_bottom_box = max(world_bottom_box, world_bottom)

            # Keep 跑攻's box exactly on the extracted HitXX bounds.  The
            # point-blank adjustment below is a compatibility tweak for older
            # non-SWF fallback shapes and would make the dash hit behind the
            # source box's leading edge.
            if current_action != "跑攻":
                if facing > 0:
                    if world_right > world_x:
                        world_left = world_x
                else:
                    if world_left < world_x:
                        world_right = world_x

            boxes.append(
                pygame.Rect(
                    math.floor(world_left),
                    math.floor(world_top),
                    max(1, math.ceil(world_right) - math.floor(world_left)),
                    max(1, math.ceil(world_bottom_box) - math.floor(world_top)),
                )
            )
        return boxes

    def first_hit_frame(self, action):
        """Return the first extracted weapon-hit frame inside an action clip."""
        if not self.weapon_swf_sprite_id or action not in self.actions:
            return None
        start, end = self.actions[action]
        sprite_data = self.weapon_hitbox_data.get(str(self.weapon_swf_sprite_id), {})
        active_frames = sprite_data.get("active_frames", {})
        hits = [
            int(frame)
            for frame, boxes in active_frames.items()
            if boxes and start <= int(frame) <= end
        ]
        return min(hits) if hits else None

    def hit_group_at(self, action, relative_frame, hit_count):
        """Map active SWF HitXX frames onto the skill XML's configured hits."""
        if not self.weapon_swf_sprite_id or action not in self.actions or hit_count <= 0:
            return None
        cache_key = (self.weapon_swf_sprite_id, action, hit_count)
        if cache_key not in self._hit_group_cache:
            action_start, action_end = self.actions[action]
            sprite_data = self.weapon_hitbox_data.get(str(self.weapon_swf_sprite_id), {})
            active_frames = sprite_data.get("active_frames", {})
            relative_frames = sorted(
                int(frame) - action_start + 1
                for frame, boxes in active_frames.items()
                if boxes and action_start <= int(frame) <= action_end
            )
            self._hit_group_cache[cache_key] = group_active_hit_frames(
                relative_frames, hit_count
            )
        return self._hit_group_cache[cache_key].get(relative_frame)

    def cycle_costume(self):
        if self.use_cache:
            self.costume_index = (self.costume_index + 1) % len(self.COSTUME_KEYS)
            self._set_active_combo(self.costume_index, self.weapon_index)
        elif self.s4_costume_frames:
            self.costume_index = (self.costume_index + 1) % 2

    def request(self, action):
        if action in self.actions:
            self.desired_action = action
            if not self.one_shot and action != self.action:
                self.play(action, loop=True, force=True)

    def play(self, action, loop=False, force=False):
        if not self.available and not self.actions:
            return
        if not force and self.one_shot:
            self.desired_action = action
            return
        if action not in self.actions:
            return
        if self.action == action and self.loop == loop:
            return
        self.action = action
        self.loop = loop
        self.one_shot = not loop
        self.frame = self.actions[action][0]
        self.accumulator = 0.0
        if action in self.armor_actions:
            self.armor_action = action
            self.armor_frame = self.armor_actions[action][0]

    def update(self, dt):
        if not self.available or self.action not in self.actions:
            return
        self.accumulator += dt
        frame_step = 1.0 / self.FPS
        while self.accumulator >= frame_step:
            self.accumulator -= frame_step
            previous_action = self.action
            previous_frame = self.frame
            end_frame = self.actions[self.action][1]
            if self.frame < end_frame:
                self.frame += 1
            elif self.loop:
                self.frame = self.actions[self.action][0]
            elif self.one_shot:
                self.one_shot = False
                self.action = None
                self.play(self.desired_action, loop=True, force=True)
                break
            else:
                self.frame = self.actions[self.action][0]
            if (self.armor_frames or self.s4_costume_frames) and self.armor_action in self.armor_actions:
                body_looped = self.action == previous_action and self.loop and previous_frame == end_frame
                if self.action != previous_action or body_looped:
                    self.armor_action = self.action
                    self.armor_frame = self.armor_actions[self.action][0]
                else:
                    self.armor_frame = self.armor_frame % self.armor_frame_count + 1

    def shadow_metrics(self, facing: int) -> tuple[float, int]:
        """Return (world_x_offset, shadow_base_width) matching the current frame's body/feet stance."""
        if not self.available or not self.anchor_x or not self.anchor_y:
            return (0.0, 44)
        if self.use_cache and self._cache_manifest:
            metrics = self._cache_manifest.get("shadow_metrics", {}).get(str(self.frame))
            if metrics is not None:
                left_off, base_w = metrics
                return (-left_off if facing > 0 else left_off, base_w)
        key = (str(self.SPRITE_DIR), int(self.frame))
        if key not in self._SHADOW_METRICS_CACHE:
            metrics: tuple[float, int] | None = None
            img_path = self.SPRITE_DIR / f"{self.frame}.png"
            if img_path.is_file():
                try:
                    img = pygame.image.load(str(img_path)).convert_alpha()
                    w, h = img.get_size()
                    x0 = max(0, self.anchor_x - 65)
                    x1 = min(w, self.anchor_x + 65)
                    y1 = min(h, self.anchor_y + 2)
                    if x1 > x0 and y1 > 0:
                        sub = img.subsurface((x0, 0, x1 - x0, y1))
                        mask = pygame.mask.from_surface(sub, 20)
                        if mask.count() > 0:
                            com_x = x0 + mask.centroid()[0] - self.anchor_x
                            yf0 = max(0, y1 - 16)
                            feet_sub = img.subsurface((x0, yf0, x1 - x0, y1 - yf0))
                            feet_bb = feet_sub.get_bounding_rect(min_alpha=21)
                            if feet_bb.width > 0:
                                feet_mid = x0 + feet_bb.left + (feet_bb.width - 1) / 2.0 - self.anchor_x
                                com_clamped = max(feet_mid - 14.0, min(feet_mid + 14.0, com_x))
                                left_off = 0.72 * feet_mid + 0.28 * com_clamped
                                base_w = max(40, min(50, round(37 + feet_bb.width * 0.25)))
                                metrics = (left_off, base_w)
                            else:
                                metrics = (max(-20.0, min(20.0, com_x)), 43)
                except pygame.error:
                    metrics = None
            self._SHADOW_METRICS_CACHE[key] = metrics

        cached = self._SHADOW_METRICS_CACHE[key]
        if cached is None:
            left_off, base_w = (-5.5, 43)
        else:
            left_off, base_w = cached
        return (-left_off if facing > 0 else left_off, base_w)

    def _weapon_frame_number(self) -> int:
        # Skin.GoToPlay2 synchronizes skin_W to the body's currentFrame on
        # every tick, including stand and jump. Only fashion/wing clips stop
        # at those labels; freezing the sword leaves it behind the moving hand.
        return int(self.frame)

    def draw(self, screen, world_x, world_bottom, facing, *, render_scale: float = 1.0):
        if not self.available:
            return False
        s = max(0.5, float(render_scale))
        # Compose at the source 940x580 resolution, then scale once when an
        # explicitly enlarged window needs it. The separate layers are also
        # 1x bitmaps; decoding all of them cannot recover vector detail.
        # All existing default composites contain the starter armor. An
        # unequipped character must be composed from its separate source layers.
        cache_matches_equipment = bool(self.costume_index or getattr(self, "armor_visible", True))
        cache_attempted = False

        def _draw_cached_frame():
            nonlocal cache_attempted
            if (cache_attempted or not self.use_cache or not cache_matches_equipment
                    or self._active_combo_frames is None):
                return False
            cache_attempted = True
            try:
                entry = self._active_combo_frames[self.frame - 1]
            except (OSError, pygame.error):
                return False
            if entry is not None:
                surf, ox, oy = entry[0 if facing <= 0 else 1]
                if abs(s - 1.0) < 0.005:
                    screen.blit(surf, (round(world_x + ox), round(world_bottom + oy)))
                else:
                    scaled = scale_surface_cached(
                        surf,
                        (max(1, round(surf.get_width() * s)), max(1, round(surf.get_height() * s))),
                        sharpen=0.0,
                    )
                    screen.blit(scaled, (round((world_x + ox) * s), round((world_bottom + oy) * s)))
            return True

        if self.use_cache and _draw_cached_frame():
            return True

        if self.use_cache and not self._ensure_original_layers():
            # Fall back to the cache if a stripped install does not contain
            # the source layers needed for the high-resolution path.
            return _draw_cached_frame()

        body_frames = self.s4_body_frames if self.costume_index else self.frames
        costume_frames = self.s4_costume_frames if self.costume_index else (
            self.armor_frames if getattr(self, "armor_visible", True) else ()
        )
        # Lazy decoders can now fail here rather than during initialization.
        # Resolve every layer before blitting any of them, so a fallback never
        # leaves a partial body underneath a second composite of the character.
        try:
            surface, box = body_frames[self.frame - 1]
            armor_entry = (costume_frames[self.armor_frame - 1]
                           if costume_frames and self.armor_action in self.armor_actions else None)
            weapon_frame = self._weapon_frame_number()
            weapon_entry = self.weapon_frames[weapon_frame - 1] if self.weapon_frames else None
            sword_entry = (self.weapon_sword_frames[weapon_frame - 1]
                           if weapon_frame in range(47, 79) and self.weapon_sword_frames else None)
        except (OSError, pygame.error):
            return _draw_cached_frame()

        def _blit_scaled(src: pygame.Surface, dx: float, dy: float, *, flip_x: bool = False) -> None:
            if abs(s - 1.0) < 0.005 and not flip_x:
                screen.blit(src, (round(dx), round(dy)))
            else:
                sc = scale_surface_cached(
                    src,
                    (max(1, round(src.get_width() * s)), max(1, round(src.get_height() * s))),
                    flip_x=flip_x,
                    sharpen=0.0,
                )
                screen.blit(sc, (round(dx * s), round(dy * s)))

        if surface is not None:
            left, top, right, _bottom = box
            if facing > 0:
                draw_x = world_x + self.anchor_x - right
            else:
                draw_x = world_x - self.anchor_x + left
            draw_y = world_bottom - self.anchor_y + top
            _blit_scaled(surface, draw_x, draw_y, flip_x=(facing > 0))
        costume_origin_x = self.s4_origin_x if self.costume_index else self.armor_origin_x
        costume_origin_y = self.s4_origin_y if self.costume_index else self.armor_origin_y
        if armor_entry is not None:
            armor, armor_box = armor_entry
            if armor is not None:
                armor_left, armor_top, armor_right, _armor_bottom = armor_box
                if facing > 0:
                    armor_x = world_x + self.anchor_x - (self.body_origin_x - costume_origin_x + armor_right)
                else:
                    armor_x = world_x - self.anchor_x + self.body_origin_x - costume_origin_x + armor_left
                armor_y = world_bottom - self.anchor_y + self.body_origin_y - costume_origin_y + armor_top
                _blit_scaled(armor, armor_x, armor_y, flip_x=(facing > 0))
        if weapon_entry is not None:
            weapon, weapon_box = weapon_entry
            register_x, register_y = self.weapon_register
            if weapon is not None:
                weapon_left, weapon_top, weapon_right, _weapon_bottom = weapon_box
                if facing > 0:
                    weapon_x = world_x + self.anchor_x - weapon_right - register_x
                else:
                    weapon_x = world_x - self.anchor_x + weapon_left + register_x
                weapon_x += self.weapon_offset[0] * facing
                weapon_y = world_bottom - self.anchor_y + weapon_top + register_y + self.weapon_offset[1]
                _blit_scaled(weapon, weapon_x, weapon_y, flip_x=(facing > 0))
            if sword_entry is not None:
                sword_layer, sword_box = sword_entry
                sword_left, sword_top, sword_right, _sword_bottom = sword_box
                if facing > 0:
                    sword_x = world_x + self.anchor_x - sword_right - register_x
                else:
                    sword_x = world_x - self.anchor_x + sword_left + register_x
                sword_x += self.weapon_offset[0] * facing
                sword_y = world_bottom - self.anchor_y + sword_top + register_y + self.weapon_offset[1]
                _blit_scaled(sword_layer, sword_x, sword_y, flip_x=(facing > 0))
        return True


def clamp(value, low, high):
    return max(low, min(high, value))


def numeric_value(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def original_run_power_steps(move_x, move_y, duration, parabola=0.3):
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


class Player:
    LEFT_KEYS = (pygame.K_a, pygame.K_LEFT)
    RIGHT_KEYS = (pygame.K_d, pygame.K_RIGHT)

    def __init__(self, visual=None):
        from player_effects import PlayerEffects
        self.effects = PlayerEffects()
        self.rect = pygame.Rect(120, GROUND_Y - 76, 42, 76)
        self.x = float(self.rect.x)
        self.y = float(self.rect.y)
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.hp = self.max_hp = 100
        self.mp = self.max_mp = 100000
        # Original Player.as state fields.  Play_Interface.as reads these
        # values every frame to toggle the status badges next to the HP/MP
        # panel (zhongqiu1, jianren1 and yuhuo1).  Keep the original names so
        # migrated skills can write to the same interface without adapters.
        self.debuff = 0
        self.zhongqiuState = 0
        self.jianrenState = 0
        self.shengmingState = 0
        self.buffNine = [0] * 10
        self.reBorn = 0
        self.on_ground = True
        self.attack_lock = 0.0
        self.combo_window = 0.0
        self.attack_motion_steps = []
        self.attack_motion_index = 0
        self.attack_motion_clock = 0.0
        self.attack_motion_direction = 1
        self.active_action = None
        self.last_action_frame = 0
        self.action_gravity = 2
        self.air_down_charge_timer = 0.0
        self.attack_timer = 0.0
        self.skill_cooldowns = {}
        self.hurt_timer = 0.0
        self.invincible = 0.0
        # Player.HpXX protection flags.  Most are written by migrated
        # skills/items; keeping the original names makes enemy hits obey the
        # same early-return rules even when a status is active.
        self.noHit = False
        self.noHit82 = False
        self.rexuewudi = False
        self.noYingZhi = False
        self.noYingZhiTime = 0.0
        self.continuousTime = 0
        self._hit_motion_steps = []
        self._hit_motion_index = 0
        self.enemy_effects = []
        self.pending_enemy_effect_damage = []
        self.score = 0
        self.level = 1
        self.xp = 0
        self.combo = 0
        self.visual = visual
        self.last_direction_tap = {}
        self._held_input_keys = set()
        self._last_key_press = None
        self._dash_keys = set()
        self.dash_key = None
        self.is_dashing = False
        self.walk_power = PLAYER_WALK_PIXELS
        self.walk_power2 = 1.0
        # PlayerData initializes general skill d1 at level 1 in v19200.
        self.max_jumps = 2
        self.jump_count = 0
        self._jump_steps = []
        self._jump_step_index = 0
        self._movement_clock = 0.0
        self._render_previous_position = (self.x, self.y)
        self._render_current_position = (self.x, self.y)
        self.gravity_num = 0
        self._pending_jump = False
        self._pending_jump_down = False
        self._knockback_vertical = False
        self.run_attack_timer = 0.0
        self.drop_through_timer = 0.0
        self.current_platform = None
        self.attack_active = False
        self.attack_targets = set()
        self.skill_hit_targets = {}
        self.current_attack_run = False
        self.last_attack_kind = "normal"
        self.attack_facing = 1

    def reset_state(self, x=140.0, y=None, ground_y=GROUND_Y):
        self.effects.clear()
        self.hp = self.max_hp
        self.mp = self.max_mp
        self.debuff = 0
        self.zhongqiuState = 0
        self.jianrenState = 0
        self.shengmingState = 0
        self.buffNine = [0] * 10
        self.reBorn = 0
        self.vx = 0.0
        self.vy = 0.0
        self.on_ground = True
        self.facing = 1
        self.attack_active = False
        self.attack_timer = 0.0
        self.attack_lock = 0.0
        self.hurt_timer = 0.0
        self.invincible = 0.0
        self.noHit = False
        self.noHit82 = False
        self.rexuewudi = False
        self.noYingZhi = False
        self.noYingZhiTime = 0.0
        self.continuousTime = 0
        self._hit_motion_steps.clear()
        self._hit_motion_index = 0
        self.enemy_effects.clear()
        self.pending_enemy_effect_damage.clear()
        self.active_action = None
        self.action_gravity = 2
        self.last_action_frame = 0
        self.attack_motion_steps.clear()
        self.attack_motion_index = 0
        self.attack_motion_clock = 0.0
        self.attack_motion_direction = 1
        self.air_down_charge_timer = 0.0
        self.air_down_released = False
        self.combo_window = 0.0
        self.combo = 0
        self.is_dashing = False
        self.dash_key = None
        self.clear_input()
        self.jump_count = 0
        self._jump_steps.clear()
        self._jump_step_index = 0
        self._movement_clock = 0.0
        self.gravity_num = 0
        self._knockback_vertical = False
        self.drop_through_timer = 0.0
        self.current_platform = None
        self.run_attack_timer = 0.0
        self.attack_targets.clear()
        self.skill_hit_targets.clear()
        self.current_attack_run = False
        self.last_attack_kind = "normal"
        self.attack_facing = 1
        # Source collision curves have fractional coordinates. Keep them in
        # simulation state when clearing combat/loading, and round only pixels.
        self.x = float(x)
        self.y = float(y) if y is not None else float(ground_y) - self.rect.height
        self.rect.topleft = (round(self.x), round(self.y))
        self._reset_render_position()
        if hasattr(self, "visual") and self.visual:
            self.visual.one_shot = False
            self.visual.desired_action = "站"
            self.visual.action = None
            self.visual.play("站", loop=True, force=True)

    def is_attack_locked(self):
        return self.hurt_timer > 0 or self.attack_active or self.attack_lock > 0 or bool(
            self.visual and getattr(self.visual, "available", True) and self.visual.one_shot
        )

    def activate_status(self, status: str, state: int = 1) -> bool:
        """Apply one of the original mutually exclusive player statuses.

        Player.as uses affect modes 6/7/8 to set zhongqiuState, jianrenState
        or shengmingState and clears the other two.  Keeping that rule here
        gives migrated items and tests a small, engine-neutral entry point.
        """
        field_by_name = {
            "zhongqiu": "zhongqiuState",
            "jianren": "jianrenState",
            "shengming": "shengmingState",
        }
        field = field_by_name.get(str(status).lower())
        if field is None:
            return False
        for other in field_by_name.values():
            setattr(self, other, 0)
        setattr(self, field, max(0, int(state)))
        return True

    def set_buff_nine(self, layer: int, duration: float) -> bool:
        """Set an original 狱焰 layer timer (layer is 1..10)."""
        try:
            layer = int(layer)
        except (TypeError, ValueError):
            return False
        if not 1 <= layer <= 10:
            return False
        self.buffNine[layer - 1] = max(0.0, float(duration))
        return True

    def key_down(self, key, now):
        """BasicKey's adjacent, fresh key presses form a double tap."""
        if key in self._held_input_keys:
            return False
        self._held_input_keys.add(key)
        # Flash getTimer() and pygame's event clock both count integer
        # milliseconds. Comparing seconds can turn exactly 300 ms into
        # 0.299999999 and incorrectly count the boundary as a double tap.
        now_ms = round(float(now) * 1000)
        previous = self._last_key_press
        doubled = (previous is not None and previous[0] == key
                   and 0 <= now_ms - previous[1] < round(DOUBLE_TAP_WINDOW * 1000))
        self._last_key_press = None if doubled else (key, now_ms)
        if key in self.LEFT_KEYS + self.RIGHT_KEYS:
            self.last_direction_tap[key] = now
            if doubled:
                self._dash_keys.add(key)
                self.dash_key = key
                self.is_dashing = True
        if key in self.LEFT_KEYS + self.RIGHT_KEYS and not self.is_attack_locked():
            if key in self.LEFT_KEYS:
                self.facing = -1
            elif key in self.RIGHT_KEYS:
                self.facing = 1
        return True

    def key_up(self, key):
        self._held_input_keys.discard(key)
        self._dash_keys.discard(key)
        if key == self.dash_key:
            self.dash_key = next(iter(self._dash_keys), None)
        self.is_dashing = bool(self._dash_keys)

    def direction_key_down(self, key, now):
        if key in self.LEFT_KEYS + self.RIGHT_KEYS:
            return self.key_down(key, now)
        return False

    def direction_key_up(self, key):
        self.key_up(key)

    def clear_input(self):
        """Release gameplay input when focus or an input-owning panel changes."""
        self._held_input_keys.clear()
        self._dash_keys.clear()
        self._last_key_press = None
        self.last_direction_tap.clear()
        self.dash_key = None
        self.is_dashing = False
        self._pending_jump = False
        self._pending_jump_down = False
        self._reset_render_position()

    def _reset_render_position(self):
        self._render_previous_position = (self.x, self.y)
        self._render_current_position = (self.x, self.y)

    def render_position(self):
        """Interpolate completed logic ticks without moving collision bounds."""
        position = (self.x, self.y)
        if position != self._render_current_position:
            # Stage transitions and town bounds may reposition the player
            # directly. Such a move must not interpolate across the world.
            self._reset_render_position()
            return position
        alpha = clamp(self._movement_clock * MOVEMENT_FPS, 0.0, 1.0)
        previous = self._render_previous_position
        return tuple(previous[axis] + (position[axis] - previous[axis]) * alpha
                     for axis in (0, 1))

    def _movement_input(self, keys):
        # Original KeyControl checks left-run, right-run, left-walk, right-walk.
        # Keep the compatibility dash_key field for callers predating key_down.
        dash_keys = self._dash_keys | ({self.dash_key} if self.dash_key is not None else set())
        for direction, group in ((-1, self.LEFT_KEYS), (1, self.RIGHT_KEYS)):
            if any(key in dash_keys and keys[key] for key in group):
                return direction, True
        for direction, group in ((-1, self.LEFT_KEYS), (1, self.RIGHT_KEYS)):
            if any(keys[key] for key in group):
                return direction, False
        return 0, False

    def _process_action_frames(self, first_frame, last_frame):
        rows = SWORDSMAN_FRAME_DATA.get(self.active_action, {})
        for frame in range(first_frame, last_frame + 1):
            row = rows.get(frame)
            if row is None:
                continue
            self.action_gravity = numeric_value(row.get("gravity", 2), 2)
            if self.action_gravity == 0:
                self.vy = 0.0
            motion = row.get("motion", {})
            steps = original_run_power_steps(
                motion.get("x", 0), motion.get("y", 0), motion.get("duration", 0)
            )
            if steps and (
                numeric_value(motion.get("x", 0)) != 0
                or numeric_value(motion.get("y", 0)) != 0
            ):
                self.attack_motion_steps.extend(steps)
        self.last_action_frame = max(self.last_action_frame, last_frame)

    def _move_attack_horizontally(self, distance, platforms):
        """Apply one original runPower horizontal slice at a time.

        Player.as/MoveRun consumes ``runX`` one pixel at a time and tests the
        map collision shape before each pixel.  Attack root motion used to be
        added to ``self.x`` in one jump, which let a run attack cross a solid
        step wall and then land on the higher surface.  Keep the Python
        platform rectangles as the collision source, but preserve the
        original per-pixel stop behaviour here.
        """
        distance = float(distance or 0)
        if abs(distance) < 1e-9:
            return
        direction = 1.0 if distance > 0 else -1.0
        remaining = abs(distance)
        while remaining > 1e-9:
            step = min(1.0, remaining)
            candidate_x = self.x + direction * step
            blocked = False
            for plat in platforms:
                if plat.is_one_way:
                    continue
                body_top = self.y
                body_bottom = self.y + self.rect.height
                # A solid platform blocks its vertical retaining wall only
                # while the player's body overlaps that wall's height.  The
                # small top margin keeps a player standing on the surface
                # free to walk off its edge, matching the original map test.
                overlaps_wall_height = (
                    body_bottom > plat.rect.top + 6
                    and body_top < plat.rect.bottom
                )
                if not overlaps_wall_height:
                    continue
                if direction > 0:
                    crossed_left = (
                        self.x + self.rect.width <= plat.rect.left
                        and candidate_x + self.rect.width > plat.rect.left
                    )
                    if crossed_left:
                        self.x = float(plat.rect.left - self.rect.width)
                        blocked = True
                        break
                else:
                    crossed_right = (
                        self.x >= plat.rect.right
                        and candidate_x < plat.rect.right
                    )
                    if crossed_right:
                        self.x = float(plat.rect.right)
                        blocked = True
                        break
            if blocked:
                break
            self.x = candidate_x
            remaining -= step

    def update(self, dt, keys, world_width=WORLD_WIDTH, platforms=None):
        """Advance the original movement clock without tying it to rendering."""
        if (self.x, self.y) != self._render_current_position:
            self._reset_render_position()
        remaining = max(0.0, float(dt))
        if remaining == 0:
            self._update_slice(0.0, keys, world_width, platforms, movement_tick=False)
            return
        tick_duration = 1.0 / MOVEMENT_FPS
        while remaining > 1e-10:
            step = min(remaining, tick_duration - self._movement_clock)
            self._movement_clock += step
            movement_tick = self._movement_clock >= tick_duration - 1e-10
            if movement_tick:
                self._movement_clock = 0.0
                self._render_previous_position = (self.x, self.y)
            self._update_slice(step, keys, world_width, platforms, movement_tick=movement_tick)
            if movement_tick:
                self._render_current_position = (self.x, self.y)
            elif (self.x, self.y) != self._render_current_position:
                self._reset_render_position()
            remaining -= step

    def _update_slice(self, dt, keys, world_width, platforms, *, movement_tick):
        # nineBuffTime() in the original decrements one timer every 27 SWF
        # frames and advances from layer 10 down to layer 1.  Python keeps the
        # same ten slots, expressed in seconds, while preserving the active
        # layer semantics used by Play_Interface.showYHCS1/2.
        dt = max(0.0, float(dt))
        if movement_tick:
            # These fields keep their AS3 frame units; update them only on
            # the original 27 Hz clock, independently of render slices.
            self.noYingZhiTime = max(0, int(self.noYingZhiTime) - 1)
            self.continuousTime = max(0, int(self.continuousTime) - 1)
            self._tick_enemy_effects()
        self.effects.update(dt)
        for idx, remaining in enumerate(self.buffNine):
            self.buffNine[idx] = max(0.0, float(remaining) - dt)
        self.reBorn = max(0.0, float(self.reBorn) - dt)
        if getattr(self, "drop_through_timer", 0.0) > 0:
            self.drop_through_timer = max(0.0, self.drop_through_timer - dt)

        prev_x = self.x
        prev_y = self.y
        prev_bottom = prev_y + self.rect.height

        if platforms is None:
            platforms = [Platform(pygame.Rect(0, GROUND_Y, world_width, 120), is_one_way=False)]

        if self._pending_jump and not self.is_attack_locked():
            self._consume_jump()
        direction, sprinting = self._movement_input(keys)
        self.is_dashing = sprinting
        step_pixels = int(max(0.0, self.walk_power) * self.walk_power2
                          * (PLAYER_RUN_MULTIPLIER if sprinting else 1.0))
        speed = step_pixels * MOVEMENT_FPS
        attack_controls_locked = self.is_attack_locked()
        if self.hurt_timer > 0:
            self.hurt_timer = max(0, self.hurt_timer - dt)
            self.vx *= max(0, 1 - 4 * dt)
        elif attack_controls_locked:
            if not self.on_ground and self.last_attack_kind == "air":
                self.vx = direction * speed
            else:
                self.vx = 0
        else:
            self.vx = direction * speed
        if direction and not attack_controls_locked:
            self.facing = direction
        if movement_tick:
            self._move_attack_horizontally(self.vx / MOVEMENT_FPS, platforms)

        # Solid step obstacle blocking (e.g. step retaining wall)
        entity_bottom = self.y + self.rect.height
        for plat in platforms:
            if not plat.is_one_way and entity_bottom > plat.rect.top + 6:
                if prev_x + self.rect.width <= plat.rect.left + 8 and self.x + self.rect.width > plat.rect.left:
                    self.x = float(plat.rect.left - self.rect.width)
                    self.vx = 0.0
                elif prev_x >= plat.rect.right - 8 and self.x < plat.rect.right:
                    self.x = float(plat.rect.right)
                    self.vx = 0.0

        if self.air_down_charge_timer > 0:
            self.air_down_charge_timer = max(0, self.air_down_charge_timer - dt)
            self.vy = 0
        move_x = move_y = 0.0
        if movement_tick and self.attack_motion_index < len(self.attack_motion_steps):
            move_x, move_y = self.attack_motion_steps[self.attack_motion_index]
            self.attack_motion_index += 1
        hit_move_x = 0.0
        if movement_tick and self._hit_motion_index < len(self._hit_motion_steps):
            hit_move_x, hit_move_y = self._hit_motion_steps[self._hit_motion_index]
            move_y += hit_move_y
            self._hit_motion_index += 1
        if movement_tick:
            if self._jump_step_index < len(self._jump_steps):
                move_y += self._jump_steps[self._jump_step_index]
                self._jump_step_index += 1
            # Source MoveData sums all runArr entries before deciding whether
            # to add gravity. A second jump replaces only its jump entry, so
            # pending skill movement remains additive and cannot cancel it.
            if move_y < 0:
                dy = int(move_y)
                self.gravity_num = 0
            elif self.air_down_charge_timer > 0 or self.action_gravity == 0:
                dy = int(move_y)
            elif self._knockback_vertical and self.vy < 0:
                self.vy += self.action_gravity * MOVEMENT_FPS
                dy = int(move_y + self.vy / MOVEMENT_FPS)
                self.gravity_num = 0
                self._knockback_vertical = dy < 0
            else:
                self.gravity_num += 1
                dy = int(move_y + self.action_gravity * self.gravity_num)
            self.vy = dy * MOVEMENT_FPS
            if dy < 0:
                self.on_ground = False
                self.current_platform = None
                # MoveRun tests the source root minus 100 against MapData1
                # for every rising pixel. One-way ledges do not block ascent.
                root_x = self.x + self.rect.width / 2.0
                for _ in range(-dy):
                    head_y = self.y + self.rect.height - 100
                    if any(not plat.is_one_way and plat.covers_x(root_x)
                           and plat.surface_y(root_x) <= head_y < plat.rect.bottom
                           for plat in platforms):
                        break
                    self.y -= 1
            else:
                self.y += dy
        # MoveData consumes one runArr slice per logic frame. Empty frames
        # must not bank time and collapse a later multi-frame motion into one.
        self.attack_motion_clock = 0.0
        if movement_tick and (move_x or hit_move_x):
            # MoveRun resolves vertical motion first, then consumes runX one
            # pixel at a time against solid map geometry.
            self._move_attack_horizontally(
                move_x * self.attack_motion_direction + hit_move_x,
                platforms,
            )
        self.x = clamp(self.x, 12, world_width - self.rect.width - 12)

        # Platform landing detection. While grounded, follow the support
        # surface after horizontal movement so slopes do not turn into an
        # artificial ledge or make the player float above the grass.
        foot_l = self.x + 6
        foot_r = self.x + self.rect.width - 6
        foot_x = self.x + self.rect.width / 2.0
        is_dropping = getattr(self, "drop_through_timer", 0.0) > 0
        grounded_snap = False
        if not is_dropping and self.on_ground and self.current_platform is not None:
            support = self.current_platform
            if support.covers_x(foot_x):
                self.y = float(support.surface_y(foot_x) - self.rect.height)
                self.vy = 0.0
                grounded_snap = True
        curr_bottom = self.y + self.rect.height

        landed_plat = None
        landed_surface_y = None
        highest_top = 9999.0
        jump_rising = (self._jump_step_index < len(self._jump_steps)
                       and self._jump_steps[self._jump_step_index] < 0)
        if self.vy >= 0 and not grounded_snap and not jump_rising:
            for plat in platforms:
                if foot_r >= plat.rect.left and foot_l <= plat.rect.right and plat.covers_x(foot_x):
                    surface_y = plat.surface_y(foot_x)
                    prev_foot_x = prev_x + self.rect.width / 2.0
                    prev_surface_y = plat.surface_y(prev_foot_x) if plat.covers_x(prev_foot_x) else surface_y
                    if plat.is_one_way:
                        if is_dropping:
                            continue
                        if prev_bottom <= prev_surface_y + 14 and curr_bottom >= surface_y - 2:
                            if surface_y < highest_top:
                                highest_top = surface_y
                                landed_plat = plat
                                landed_surface_y = surface_y
                    else:
                        if curr_bottom >= surface_y and prev_bottom <= prev_surface_y + max(1, plat.rect.height):
                            if surface_y < highest_top:
                                highest_top = surface_y
                                landed_plat = plat
                                landed_surface_y = surface_y

        if landed_plat is not None:
            self.y = float((landed_surface_y if landed_surface_y is not None else landed_plat.surface_y(self.x + self.rect.width / 2.0)) - self.rect.height)
            self.vy = 0.0
            self.on_ground = True
            self.current_platform = landed_plat
        else:
            standing = grounded_snap
            if not is_dropping and self.current_platform is not None:
                plat = self.current_platform
                foot_x = self.x + self.rect.width / 2.0
                if foot_r >= plat.rect.left and foot_l <= plat.rect.right and plat.covers_x(foot_x):
                    surface_y = plat.surface_y(foot_x)
                    if abs(curr_bottom - surface_y) <= 5.0 and self.vy >= 0:
                        self.y = float(surface_y - self.rect.height)
                        self.vy = 0.0
                        self.on_ground = True
                        standing = True
            if not standing:
                self.on_ground = False
                self.current_platform = None
                if self.y + self.rect.height >= HEIGHT:
                    self.y = float(HEIGHT - self.rect.height)
                    self.vy = 0.0
                    self.on_ground = True

        if self.on_ground:
            self.jump_count = 0
            self.gravity_num = 0
            self._jump_steps.clear()
            self._jump_step_index = 0
            self._knockback_vertical = False

        self.rect.topleft = round(self.x), round(self.y)
        if self.visual:
            if self.hurt_timer > 0:
                self.visual.request("被打")
            elif not self.on_ground:
                self.visual.request("跳")
            elif direction:
                self.visual.request("跑" if sprinting else "走")
            else:
                self.visual.request("站")
            self.visual.update(dt)
            if self.active_action:
                if self.visual.one_shot and self.visual.action == self.active_action:
                    action_start = self.visual.actions[self.active_action][0]
                    relative_frame = self.visual.frame - action_start + 1
                    if relative_frame > self.last_action_frame:
                        self._process_action_frames(self.last_action_frame + 1, relative_frame)
                elif not self.visual.one_shot:
                    self.active_action = None
                    self.action_gravity = 2
        self.attack_lock = max(0, self.attack_lock - dt)
        self.combo_window = max(0, self.combo_window - dt)
        if self.combo_window <= 0:
            self.combo = 0
        self.attack_timer = max(0, self.attack_timer - dt)
        self.run_attack_timer = max(0, self.run_attack_timer - dt)
        for skill_type in list(self.skill_cooldowns):
            self.skill_cooldowns[skill_type] = max(0, self.skill_cooldowns[skill_type] - dt)
            if self.skill_cooldowns[skill_type] <= 1e-10:
                del self.skill_cooldowns[skill_type]
        self.invincible = max(0, self.invincible - dt)
        # Skin's animation lifecycle ends attacks even in the peaceful town,
        # where no enemy-hit resolver runs. A fallback uses its attack timer.
        if self.attack_active:
            visual_attack = bool(self.visual and getattr(self.visual, "available", True))
            ended = not self.visual.one_shot if visual_attack else self.attack_timer <= 0
            if ended:
                self.attack_active = False
                self.active_action = None
                self.action_gravity = 2
                self.air_down_charge_timer = 0.0
        if self._pending_jump and not self.is_attack_locked():
            self._consume_jump()

    def jump(self, held_keys=None):
        held_keys = pygame.key.get_pressed() if held_keys is None else held_keys
        self._pending_jump = True
        self._pending_jump_down = bool(held_keys[pygame.K_s] or held_keys[pygame.K_DOWN])
        if self.is_attack_locked():
            return False
        return self._consume_jump()

    def _consume_jump(self):
        self._pending_jump = False
        self._pending_jump_down = False
        if self.hp <= 0:
            return False
        if self.on_ground:
            self.jump_count = 0
        if self.jump_count < max(1, min(2, int(self.max_jumps))):
            self.jump_count += 1
            self._jump_steps = [y for _, y in original_run_power_steps(
                0, PLAYER_JUMP_POWER, PLAYER_JUMP_TICKS)]
            self._jump_step_index = 0
            self.gravity_num = 0
            self._knockback_vertical = False
            self.vy = self._jump_steps[0] * MOVEMENT_FPS
            self.on_ground = False
            self.current_platform = None
            if self.jump_count == 2:
                self.effects.double_jump(self.rect.centerx, self.rect.bottom)
            # Match the SWF's KeyControl, which calls SkinPlay("跳") as soon
            # as a jump starts instead of waiting for the next movement tick.
            if self.visual:
                self.visual.play("跳", loop=True, force=True)
            return True
        return False

    def attack(self, held_keys=None, requested_kind=None):
        if self.attack_lock <= 0 and self.hurt_timer <= 0:
            held_keys = pygame.key.get_pressed() if held_keys is None else held_keys
            horiz_dir, sprinting = self._movement_input(held_keys)
            if horiz_dir:
                self.facing = horiz_dir

            run_attack = requested_kind is None and sprinting and self.on_ground
            if requested_kind:
                attack_kind = requested_kind
            elif run_attack:
                attack_kind = "run"
            elif held_keys[pygame.K_w] or held_keys[pygame.K_UP]:
                attack_kind = "up"
            elif held_keys[pygame.K_s] or held_keys[pygame.K_DOWN]:
                attack_kind = "down"
            elif not self.on_ground:
                attack_kind = "air"
            else:
                attack_kind = "normal"

            if attack_kind == "normal":
                self.combo = self.combo % 4 + 1
                self.combo_window = COMBO_INPUT_WINDOW_FRAMES / ANIMATION_FPS
                skill_type = ATTACK_SKILL_TYPES[f"normal{self.combo}"]
            else:
                skill_type = ATTACK_SKILL_TYPES[attack_kind]

            if self.skill_cooldowns.get(skill_type, 0) > 0:
                return False
            skill = SWORDSMAN_SKILLS.get(skill_type, {})
            mana_cost = int(numeric_value(skill.get("mana_cost", 0)))
            if self.mp < mana_cost:
                return False

            action = {
                "run": "跑攻",
                "up": "上挑",
                "down": "下斩",
                "air": "攻击1",
            }.get(attack_kind, SKILL_ACTIONS.get(attack_kind, f"攻击{self.combo}"))

            self.attack_motion_steps = []
            self.attack_motion_index = 0
            self.attack_motion_clock = 0
            self.attack_facing = self.facing
            self.attack_motion_direction = self.facing
            self.active_action = action
            self.last_action_frame = 0
            self.action_gravity = 2
            self.air_down_charge_timer = 0

            self.attack_timer = 0.19
            if run_attack:
                self.attack_timer = 0.24
            self.last_attack_kind = attack_kind
            self.current_attack_run = run_attack
            self.attack_active = True
            self.attack_targets.clear()
            self.skill_hit_targets.clear()
            skill_cd_frames = int(skill.get("cooldown", 0) or 0)
            # Running itself has no cooldown. The separate a5 run attack
            # uses its original 27-frame cooldown, advanced at 27 fps.
            skill_cooldown = (skill_cd_frames / MOVEMENT_FPS if attack_kind == "run"
                              else (0.5 if skill_cd_frames > 0 else 0.0))
            lock_frames = ATTACK_LOCK_FRAMES.get(attack_kind, 8)
            self.attack_lock = lock_frames / ANIMATION_FPS
            if self.visual:
                action_start, action_end = self.visual.actions.get(action, (0, 0))
                action_duration = (action_end - action_start + 1) / self.visual.FPS
                self.attack_lock = max(self.attack_lock, action_duration)
                self.visual.play(action, loop=False, force=True)
                if self.visual.one_shot and self.visual.action == action:
                    self._process_action_frames(1, 1)
            if attack_kind == "down" and not self.on_ground:
                slam_frames = [
                    frame for frame, row in SWORDSMAN_FRAME_DATA.get("下斩", {}).items()
                    if frame > 1 and row.get("gravity", 0) > 0
                ]
                charge_frames = min(slam_frames) - 1 if slam_frames else 12
                fps = self.visual.FPS if self.visual else ANIMATION_FPS
                self.air_down_charge_timer = charge_frames / fps
                self.vy = 0
            if skill_cooldown > 0:
                self.skill_cooldowns[skill_type] = skill_cooldown
            self.mp -= mana_cost
            if attack_kind == "skill1":
                self.invincible = max(self.invincible, 8 / ANIMATION_FPS)
            elif attack_kind == "skill2":
                self.invincible = max(self.invincible, 40 / ANIMATION_FPS)
            if run_attack:
                self.run_attack_timer = self.attack_lock
            return True
        return False

    def attack_box(self, run_attack=False, attack_kind="normal"):
        if attack_kind == "up":
            width, height = 88, 86
            top = self.rect.y - 39
        elif attack_kind == "down":
            width, height = 88, 78
            top = self.rect.y + 28
        elif attack_kind == "run":
            width, height = 96, 56
            top = self.rect.y + 7
        elif attack_kind == "skill1":
            width, height = 280, 100
            top = self.rect.y - 20
        elif attack_kind == "skill2":
            width, height = 140, 110
            top = self.rect.y - 40
        elif attack_kind == "skill3":
            width, height = 180, 130
            top = self.rect.y - 30
        elif attack_kind == "skill4":
            width, height = 360, 220
            top = self.rect.y - 120
        else:
            width = 118 if run_attack else 76
            height = 56 if run_attack else 48
            top = self.rect.y + (7 if run_attack else 12)
        facing = getattr(self, "attack_facing", self.facing) if self.attack_active else self.facing
        if facing > 0:
            return pygame.Rect(self.rect.right - 3, top, width, height)
        return pygame.Rect(self.rect.left - width + 3, top, width, height)

    def hitbox(self):
        width, height = PLAYER_HITBOX_SIZE
        return pygame.Rect(
            self.rect.centerx - width // 2,
            self.rect.bottom - height,
            width,
            height,
        )

    def _received_hit_resistance(self):
        """Skin.FindFrame keeps the current action's received-hit resistance."""
        action = self.active_action or getattr(self.visual, "action", None) or "站"
        frame = max(1, self.last_action_frame)
        if self.visual and action in getattr(self.visual, "actions", {}):
            start, _ = self.visual.actions[action]
            frame = max(1, int(self.visual.frame) - start + 1)
        rows = SWORDSMAN_FRAME_DATA.get(action, {})
        applicable = [index for index in rows if index <= frame]
        row = rows[max(applicable)] if applicable else {}
        return int(numeric_value(row.get("hurtstun"), 100))

    def apply_enemy_effect(self, effect):
        """Create the independent BuffEffect instance attached by HitXX.

        Contact protection is handled by HpXX; the source creates this status
        afterwards even if that call rejected the direct damage.
        """
        effect_type = int(effect.get("type", 0) or 0)
        if effect_type == 15:
            self.debuff = min(3, self.debuff + 1)
            return
        if effect_type not in (1, 5):
            return
        space = int(effect.get("space", 0) or 0)
        self.enemy_effects.append({
            "type": effect_type,
            "space": space,
            "remaining": int(effect.get("total_time", 0) or 0),
            "elapsed": space,
            "value": int(effect.get("value", 0) or 0),
        })

    def _tick_enemy_effects(self):
        """BuffEffect.realEffect decrements lifetime before applying a tick."""
        if self.hp <= 0:
            self.enemy_effects.clear()
            return
        active = []
        for effect in self.enemy_effects:
            effect["remaining"] -= 1
            if effect["remaining"] < 0 or self.hp <= 0:
                continue
            if effect["elapsed"] == effect["space"]:
                amount = max(0, effect["value"])
                previous_hp = self.hp
                # Burning/poison subtract HP directly; defense, skill
                # invulnerability and the jianren buff do not reduce it.
                self.hp = max(0, int(self.hp - amount))
                if self.hp < previous_hp:
                    self.pending_enemy_effect_damage.append(previous_hp - self.hp)
                effect["elapsed"] = 0
            effect["elapsed"] += 1
            active.append(effect)
        self.enemy_effects = active if self.hp > 0 else []

    def take_hit(
        self,
        damage,
        source_x,
        *,
        stun_frames=None,
        knockback=None,
        launch=None,
        motion_duration=0,
        attacker_facing=None,
    ):
        """Apply HpXX damage, conditional interruption and signed runPower.

        Metadata selects the source path.  The two-argument form preserves
        the existing impulse for callers which have no extracted attack row.
        """
        if bool(getattr(self, "noHit", False)):
            # Player.HpXX consumes this one-shot protection flag.
            self.noHit = False
            return False
        if self.invincible > 0 or self.noHit82 or self.rexuewudi:
            return False
        source_impact = stun_frames is not None or knockback is not None or launch is not None
        damage = max(0, int(damage))
        if float(getattr(self, "jianrenState", 0) or 0) == 2:
            # v19200 HpXX stores damage in an int after each modifier.
            damage = int(damage * 0.7)
        self.hp = max(0, self.hp - damage)

        effective_frames = (int(stun_frames or 0) - self._received_hit_resistance()
                            if source_impact else 0.18 * MOVEMENT_FPS)
        protected_stun = self.noYingZhi or self.noYingZhiTime > 0
        current_frames = max(self.hurt_timer * MOVEMENT_FPS, self.continuousTime)
        interrupted = not protected_stun and effective_frames > current_frames
        if interrupted:
            self.hurt_timer = effective_frames / MOVEMENT_FPS
            self.attack_active = False
            self.attack_facing = self.facing
            self.active_action = None
            self.action_gravity = 2
            self.attack_lock = 0
            self.air_down_charge_timer = 0
            if self.visual:
                self.visual.play("被打", loop=True, force=True)

        # HpXX clears runArr even when poise prevents changing the action.
        self.attack_motion_steps = []
        self.attack_motion_index = 0
        self.attack_motion_clock = 0.0
        self._hit_motion_steps = []
        self._hit_motion_index = 0
        self._jump_steps.clear()
        self._jump_step_index = 0
        self._knockback_vertical = False
        self.vx = self.vy = 0.0
        if not self.noYingZhi:
            direction = attacker_facing
            if direction not in (-1, 1):
                direction = -1 if source_x > self.rect.centerx else 1
            if source_impact:
                # A duration of 0 through 3 is one displacement frame, not
                # initial velocity.  Negative launch remains downward.
                self._hit_motion_steps = original_run_power_steps(
                    float(knockback or 0) * direction,
                    float(launch or 0),
                    int(motion_duration or 0),
                )
            else:
                self.vx = direction * 260
                self.vy = -190
                self._knockback_vertical = True
                self.on_ground = False
                self.current_platform = None
        return True


# Migrated monster logic and implementation are provided by monster_system.py (MigratedEnemy as Enemy)


class Bolt:
    def __init__(self, x, y, direction):
        self.x, self.y = float(x), float(y)
        self.direction = direction
        self.rect = pygame.Rect(round(x), round(y), 30, 18)
        self.life = 1.7

    def update(self, dt):
        self.x += self.direction * 620 * dt
        self.rect.x = round(self.x)
        self.life -= dt


class DamagePopup:
    """Original NewMC digit popup, with HPdown-compatible Miss fallback."""

    def __init__(
        self,
        value,
        x,
        y,
        *,
        color=(255, 241, 150),
        critical=False,
        style=None,
        player_hit=False,
    ):
        raw_value = int(round(value))
        self.value = max(0, raw_value)
        self.is_miss = raw_value <= 0
        # Enemy.as HpXX uses this.x/this.y plus a +/-50 random offset.
        # Player.as HpXX uses the smaller +/-25 range for damage received by
        # the player.  Keep those two registration-point rules separate so a
        # hit popup does not drift below the character root.
        jitter = 25.0 if player_hit else 50.0
        self.x = float(x) + random.uniform(-jitter, jitter)
        self.y = float(y) + random.uniform(-jitter, jitter)
        self.age = 0.0
        self.duration = (20.0 if critical else 15.0) / ANIMATION_FPS
        self.rise_speed = 2.0 * ANIMATION_FPS
        self.color = color
        self.critical = bool(critical)
        self.style = style or ("critical" if self.critical else "attack")

    def update(self, dt):
        self.age += max(0.0, float(dt))
        self.y -= self.rise_speed * dt
        return self.age < self.duration

    def _digit_surface(self):
        """Build the same six-slot layout as NewMC.onADDED_TO_STAGE."""
        frames = _get_damage_style_frames(self.style)
        if frames is None:
            return None
        text = str(self.value)
        if len(text) > 6:
            text = "999999"
        # NewMC keeps a fixed six-slot registration box and hides leading
        # slots.  The exported root symbols are 152x78; these offsets match
        # their 70x70 child MovieClips and their slight upward stair step.
        canvas = pygame.Surface((152, 78), pygame.SRCALPHA, 32)
        # Critical/special roots contain a separate child burst at (0, 0),
        # while the six digit children use these SWF registration matrices.
        if self.style in ("critical", "special"):
            _draw_damage_star(canvas, self.style)
        slots = ((1, 5), (17, 4), (34, 3), (51, 2), (67, 1), (84, 0))
        first = 6 - len(text)
        for index, char in enumerate(text):
            slot = first + index
            if slot == 5 and char == "0":
                # NewMC explicitly hides a zero in the highest visible slot.
                continue
            digit = int(char)
            x, y = slots[slot]
            canvas.blit(frames[digit], (x, y))
        return canvas

    def draw(self, surface, camera, render_scale, font, big_font=None):
        if self.age >= self.duration:
            return
        sx = round((self.x - camera) * render_scale)
        sy = round(self.y * render_scale)
        if self.is_miss:
            # HPdown is a TextField and remains the one original case that is
            # not a digit MovieClip.
            text_surf = font.render("Miss", True, self.color)
            rect = text_surf.get_rect(midbottom=(sx, sy))
            surface.blit(text_surf, rect)
            return
        glyphs = self._digit_surface()
        if glyphs is None:
            # Resource fallback keeps old headless or stripped installs usable.
            text_surf = (big_font if self.critical and big_font is not None else font).render(
                str(self.value) if self.value <= 999999 else "999999",
                True,
                self.color,
            )
            rect = text_surf.get_rect(midbottom=(sx, sy))
            surface.blit(text_surf, rect)
            return
        if abs(render_scale - 1.0) > 0.005:
            glyphs = pygame.transform.smoothscale(
                glyphs,
                (max(1, round(glyphs.get_width() * render_scale)), max(1, round(glyphs.get_height() * render_scale))),
            )
        rect = glyphs.get_rect(midbottom=(sx, sy))
        surface.blit(glyphs, rect)


class HitBurst:
    """Short radial impact spark used together with the enemy white flash."""

    def __init__(self, x, y, *, color=(255, 242, 178), heavy=False):
        self.x = float(x)
        self.y = float(y)
        self.age = 0.0
        self.duration = 0.24 if heavy else 0.18
        self.radius = 4.0
        self.heavy = bool(heavy)
        self.phase = random.uniform(0.0, math.tau)

    def update(self, dt):
        self.age += max(0.0, float(dt))
        self.radius += (105.0 if self.heavy else 82.0) * dt
        return self.age < self.duration

    def draw(self, surface, camera, render_scale):
        if self.age >= self.duration:
            return
        t = max(0.0, min(1.0, self.age / self.duration))
        alpha = int(230 * (1.0 - t))
        cx = round((self.x - camera) * render_scale)
        cy = round(self.y * render_scale)
        radius = max(2, round(self.radius * render_scale))
        # Fade the ring and draw four directional slash rays.
        ring = pygame.Surface((radius * 2 + 8, radius * 2 + 8), pygame.SRCALPHA)
        rc = ring.get_rect().center
        pygame.draw.circle(ring, (255, 255, 255, alpha), rc, radius, max(1, round(2 * render_scale)))
        surface.blit(ring, (cx - rc[0], cy - rc[1]))
        ray_len = radius + round(7 * render_scale)
        for i in range(4):
            angle = self.phase + i * math.pi / 2.0
            start = (cx + round(math.cos(angle) * max(2, radius - 4)), cy + round(math.sin(angle) * max(2, radius - 4)))
            end = (cx + round(math.cos(angle) * ray_len), cy + round(math.sin(angle) * ray_len))
            pygame.draw.line(surface, (255, 232, 150), start, end, max(1, round(2 * render_scale)))


class SoundManager:
    def __init__(self):
        self.available = False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            self.available = True
        except Exception:
            self.available = False
        self.sounds = {}
        if self.available:
            sound_map = {
                "hit": ROOT / "python_assets" / "sounds" / "2_战士击中声音.mp3",
                "swing": ROOT / "python_assets" / "sounds" / "3_战士挥刀声音.mp3",
                "skill4": ROOT / "python_assets" / "sounds" / "1_战士转职技能4声音.mp3",
            }
            for k, p in sound_map.items():
                if p.is_file():
                    try:
                        self.sounds[k] = pygame.mixer.Sound(str(p))
                        self.sounds[k].set_volume(0.5)
                    except Exception:
                        pass

    def play(self, name):
        if self.available and name in self.sounds:
            try:
                self.sounds[name].play()
            except Exception:
                pass


_STAGE_BACKGROUND_CACHE = {}
_STAGE_SUBMAP_CACHE = {}
_DOOR_FRAMES_CACHE = []
_DUMMY_FRAMES_CACHE = {}
_SETTLEMENT_ASSETS_CACHE: dict[str, pygame.Surface] = {}
_ENEMY_FLASH_CACHE = ByteLRUCache(
    16 * 1024 * 1024, 128,
    lambda entry: surface_storage_bytes(entry[0]) + surface_storage_bytes(entry[1]),
)


def enemy_flash_surface(surface: pygame.Surface) -> pygame.Surface:
    """Reuse the original white hit silhouette for an unchanged rendered frame."""
    key = id(surface)
    entry = _ENEMY_FLASH_CACHE.get(key)
    if entry is not None and entry[0] is surface:
        return entry[1]
    silhouette = pygame.mask.from_surface(surface).to_surface(
        setcolor=(255, 255, 255, 210), unsetcolor=(0, 0, 0, 0),
    )
    _ENEMY_FLASH_CACHE[key] = (surface, silhouette)
    return silhouette


class Game:
    def __init__(self, *, window_scale: float | None = None):
        dpi_scale = _enable_windows_dpi_awareness()
        pygame.init()
        pygame.display.set_caption(
            "勇者之刃 · 信仰篇 (F9: 原版940×580 | F10: 系统缩放 | F12: 2倍 | F11: 全屏)"
        )
        self.dpi_scale = dpi_scale
        self.default_scale = float(window_scale) if window_scale is not None else 1.0
        self.render_scale = 1.0
        self.is_fullscreen = False
        self.stage_offset = (0, 0)
        self._init_display(self.default_scale, explicit=(window_scale is not None))
        self.clock = pygame.time.Clock()
        self.loading_screen = OriginalLoadingScreen()
        self._active_loading = False
        self._loading_epoch = 0
        with self._loading_session(15) as loading:
            self._load_initial_assets(loading)

    def _load_initial_assets(self, loading):
        loading.run(self._init_fonts)
        self.sound_manager = loading.run(SoundManager)
        self.player_visual = loading.run(OriginalCharacterVisual)
        self.show_hitboxes = False
        self.menu_hitboxes: dict[str, pygame.Rect] = {}
        self.hud_hitboxes: dict[str, pygame.Rect] = {}
        self.inventory = loading.run(InventoryState)
        self.hud = loading.run(OriginalHUD)
        self.bag_modal = loading.run(InventoryBagModal)
        set_render_quality('high')
        self._hud_toast_msg = ""
        self._hud_toast_timer = 0.0
        self._last_dt = 1.0 / FPS

        self.start_screen = loading.run(StartScreen, render_scale=self.render_scale)
        self.save_path = ROOT / 'python_save_slots.json'
        try:
            self.start_screen.set_save_entries(slot_labels(self.save_path))
        except SaveStateError:
            pass
        self.game_state = "START_SCREEN"
        self.current_slot = 1
        self.current_level = 1
        self.starting_level = 1
        self.total_kills = 0
        self.shake_timer = 0.0
        self.shake_intensity = 0
        self.damage_popups = []
        self.hit_bursts = []

        self.opening_cutscene = None
        self.weapon_screen = None
        self.onboarding_weapons = (0, 1)
        self.target_starting_level = 1
        self.mouse_stage_pos = None
        self.dummy_frames = {}
        self.lobby = loading.run(LobbyScene, self)

        loading.run(self._load_stage_backgrounds)
        loading.run(self._load_door_frames)
        loading.run(self._load_dummy_frames)
        loading.run(self._load_settlement_assets)
        loading.run(self._ensure_ui_systems)
        loading.run(self.reset, level=1, full=True)
        # Decode the first title frame before declaring the scene ready.
        loading.run(self.start_screen.draw)

    @contextmanager
    def _loading_session(self, total):
        self._active_loading = True
        self._loading_epoch += 1
        try:
            yield LoadingProgress(total, self._draw_loading, self._pump_loading_events)
        finally:
            self._active_loading = False
            if getattr(self, "player", None):
                self.player.clear_input()
            if hasattr(self, "system_menu") and hasattr(self, "lobby"):
                self._cancel_pointer()
            # Loading time must not become movement or cooldown time.
            self.clock.tick()

    def _draw_loading(self, status, elapsed):
        self.loading_screen.draw(self.screen, status, elapsed, self.render_scale)
        self._present()

    def _pump_loading_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                raise SystemExit
            if event.type == pygame.VIDEORESIZE and not self.is_fullscreen:
                self.window = pygame.display.set_mode(event.size, pygame.RESIZABLE)
                self._sync_viewport_from_window()
        # Gameplay input received during loading is deliberately consumed.

    def _load_scene(self, operation, state, *args, **kwargs):
        if getattr(self, "_active_loading", False) or not hasattr(self, "loading_screen"):
            return operation(*args, **kwargs)
        with self._loading_session(2) as loading:
            result = loading.run(operation, *args, **kwargs)
            loading.run(self._prepare_scene_frame, state)
        return result

    def _prepare_scene_frame(self, state):
        previous_state, previous_dt = self.game_state, self._last_dt
        try:
            self.game_state, self._last_dt = state, 0.0
            self.draw(present=False)
        finally:
            self.game_state, self._last_dt = previous_state, previous_dt

    def _init_display(self, scale: float, *, fullscreen: bool = False, explicit: bool = False):
        is_dummy = os.environ.get("SDL_VIDEODRIVER") == "dummy"
        if is_dummy and not explicit:
            self.is_fullscreen = False
            self.render_scale = 1.0
            self.window = pygame.display.set_mode((WIDTH, HEIGHT))
            self.screen = self.window
            self.stage_offset = (0, 0)
            return

        self.is_fullscreen = bool(fullscreen)
        if fullscreen and not is_dummy:
            self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            win_size = (max(320, round(WIDTH * scale)), max(200, round(HEIGHT * scale)))
            flags = 0 if is_dummy else pygame.RESIZABLE
            self.window = pygame.display.set_mode(win_size, flags)
        self._sync_viewport_from_window()

    def _sync_viewport_from_window(self):
        ww, wh = self.window.get_size()
        fit_scale = min(ww / WIDTH, wh / HEIGHT)
        # Keep the renderers' minimum canvas size, then fit the whole canvas
        # into small windows. Never crop the right/bottom edge of the stage.
        scale = max(0.5, fit_scale)
        self.render_scale = scale
        target_sz = (max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale)))
        self.stage_present_size = (min(ww, max(1, round(WIDTH * fit_scale))),
                                   min(wh, max(1, round(HEIGHT * fit_scale))))
        self.stage_offset = ((ww - self.stage_present_size[0]) // 2,
                             (wh - self.stage_present_size[1]) // 2)
        if target_sz == (ww, wh):
            self.screen = self.window
        else:
            self.screen = pygame.Surface(target_sz)
        if hasattr(self, "start_screen") and self.start_screen is not None:
            self.start_screen.set_render_scale(scale)
        if getattr(self, "opening_cutscene", None) is not None:
            self.opening_cutscene.set_render_scale(scale)
        if getattr(self, "weapon_screen", None) is not None:
            self.weapon_screen.set_render_scale(scale)

    def _present(self):
        win = getattr(self, "window", self.screen)
        if win is not self.screen:
            win.fill((0, 0, 0))
            size = getattr(self, "stage_present_size", self.screen.get_size())
            canvas = self.screen if size == self.screen.get_size() else pygame.transform.smoothscale(self.screen, size)
            win.blit(canvas, getattr(self, "stage_offset", (0, 0)))
        pygame.display.flip()

    def _sfont(self, logical_size: int) -> pygame.font.Font:
        s = getattr(self, "render_scale", 1.0)
        if abs(s - 1.0) < 0.02:
            mapping = {
                12: getattr(self, "small_font", None),
                14: getattr(self, "pill_font", None),
                20: getattr(self, "font", None),
                24: getattr(self, "ui_font", None),
                44: getattr(self, "big_font", None),
                60: getattr(self, "title_font", None),
            }
            if mapping.get(logical_size) is not None:
                return mapping[logical_size]
        return get_scaled_cjk_font(logical_size, s)

    def trigger_screen_shake(self, duration=0.2, intensity=8):
        self.shake_timer = max(getattr(self, "shake_timer", 0.0), duration)
        self.shake_intensity = max(getattr(self, "shake_intensity", 0), intensity)

    def add_damage_popup(self, value, x, y, *, critical=False, player_hit=False):
        """Queue an original-style floating damage number at a world position."""
        if value is None:
            return
        # Player damage is the original blue _被打数字 style.  Skill crits
        # use the pink _暴击数字 style; ordinary attacks use _攻击数字.
        style = "hit" if player_hit else ("critical" if critical else "attack")
        color = (135, 220, 255) if player_hit else ((255, 118, 190) if critical else (255, 241, 150))
        if not hasattr(self, "damage_popups"):
            self.damage_popups = []
        self.damage_popups.append(
            DamagePopup(
                value,
                x,
                y,
                color=color,
                critical=critical,
                style=style,
                player_hit=player_hit,
            )
        )

    def add_hit_burst(self, x, y, *, heavy=False):
        if not hasattr(self, "hit_bursts"):
            self.hit_bursts = []
        self.hit_bursts.append(HitBurst(x, y, heavy=heavy))

    def _update_combat_effects(self, dt):
        popups = getattr(self, "damage_popups", None)
        bursts = getattr(self, "hit_bursts", None)
        if popups is not None:
            self.damage_popups = [popup for popup in popups if popup.update(dt)]
        if bursts is not None:
            self.hit_bursts = [burst for burst in bursts if burst.update(dt)]

    def _draw_combat_effects(self, camera):
        s = getattr(self, "render_scale", 1.0)
        for burst in getattr(self, "hit_bursts", ()):
            burst.draw(self.screen, camera, s)
        for popup in getattr(self, "damage_popups", ()):
            popup.draw(self.screen, camera, s, self._sfont(20), self._sfont(24))

    def _init_fonts(self):
        cjk_paths = [
            Path("C:/Windows/Fonts/msyh.ttc"),
            Path("C:/Windows/Fonts/simhei.ttf"),
            ROOT / "python_assets/start_screen/assets/fonts/2639_黑体.ttf",
        ]
        chosen = None
        for p in cjk_paths:
            if p.is_file():
                chosen = str(p)
                break

        def load_font(size):
            if chosen:
                try:
                    return pygame.font.Font(chosen, size)
                except Exception:
                    pass
            return pygame.font.Font(None, size)

        self.font = load_font(20)
        self.ui_font = load_font(24)
        self.big_font = load_font(44)
        self.title_font = load_font(60)
        self.small_font = load_font(12)
        self.pill_font = load_font(14)

    def get_world_width(self):
        lvl = getattr(self, "current_level", 1)
        if lvl == 0:
            return getattr(self.lobby, "world_width", LOBBY_WORLD_WIDTH) if hasattr(self, "lobby") and self.lobby else LOBBY_WORLD_WIDTH
        if lvl == 7:
            info = VOLCANO_MAPS.get(str(self.get_active_sub_map(lvl)), {})
            if info.get("size"):
                return int(info["size"][0])
        bg = getattr(self, "bg_surfaces", {}).get(lvl)
        if bg is not None:
            return bg.get_width()
        if lvl == 888:
            return 1600
        return WORLD_WIDTH

    def get_active_sub_map(self, level=None) -> int:
        """Return the original SWF sub-map selected by the current wave.

        Stages 1 and 7 have five sequential maps.  Stage 2 keeps the existing three
        encounter groups for now, so its visuals remain mapped to maps 1, 3,
        and 5 until its five-group enemy schedule is ported.
        """
        if level is None:
            level = getattr(self, "current_level", 1)
        wave = max(1, int(getattr(self, "wave", 1)))
        if level in (1, 7):
            return min(5, wave)
        if level == 2:
            return {1: 1, 2: 3, 3: 5}.get(wave, 5)
        return 1

    def get_stage_wave_count(self):
        return STAGE_WAVE_COUNTS.get(getattr(self, "current_level", 1), 3)

    def get_stage_platforms(self, level=None):
        if level is None:
            level = getattr(self, "current_level", 1)
        if level == 0:
            if getattr(self, "lobby", None) is not None:
                return self.lobby.platforms
            return [Platform(pygame.Rect(0, LOBBY_GROUND_Y, LOBBY_WORLD_WIDTH, 120), is_one_way=False)]
        if level == 7:
            submap = self.get_active_sub_map(level)
            cache = getattr(self, "_volcano_platforms", {})
            if submap not in cache:
                info = VOLCANO_MAPS.get(str(submap), {})
                cache[submap] = [Platform(
                    pygame.Rect(row["rect"]), is_one_way=row["is_one_way"],
                    slope_points=row.get("slope_points"),
                    surface_fn=sampled_ground_surface(row["slope_points"]),
                ) for row in info.get("platforms", [])]
                self._volcano_platforms = cache
            return cache[submap]
        w_width = self.get_world_width() if hasattr(self, "get_world_width") else WORLD_WIDTH
        base = STAGE_PLATFORMS.get(level, [Platform(pygame.Rect(0, GROUND_Y, w_width, 120), is_one_way=False)])
        if level not in (1, 2) or not base:
            return base

        # Each extracted sub-map has its own supporting collision surface.
        # Keep the tactical platforms and replace only the supporting ground
        # with the active map's measured surface.
        sub_map = self.get_active_sub_map(level)
        profile = STAGE_GROUND_PROFILES.get((level, sub_map))
        if not profile:
            return base
        ground = base[0]
        min_y = min(y for _x, y in profile)
        prof_ground = Platform(
            pygame.Rect(ground.rect.left, round(min_y), w_width, max(ground.rect.height, HEIGHT - round(min_y) + 40)),
            is_one_way=ground.is_one_way,
            slope_points=profile,
            surface_fn=(
                _map1_2_shape56_surface_y
                if (level, sub_map) == (1, 2)
                else _map1_4_shape36_surface_y
                if (level, sub_map) == (1, 4)
                else None
            ),
        )
        return [prof_ground, *base[1:]]

    def get_stage_surface_y(self, x: float, level=None) -> float:
        """Return the active map's standable surface at world x."""
        for plat in self.get_stage_platforms(level):
            if not plat.is_one_way and plat.covers_x(x):
                return plat.surface_y(x)
        return float(GROUND_Y)

    def _load_stage_backgrounds(self):
        global _STAGE_BACKGROUND_CACHE, _STAGE_SUBMAP_CACHE
        has_display = pygame.display.get_surface() is not None
        by_path: dict[Path, pygame.Surface] = {}

        def _load_bg(p: Path) -> pygame.Surface | None:
            if not p.is_file():
                return None
            if p not in by_path:
                try:
                    im = pygame.image.load(str(p))
                    if has_display:
                        im = im.convert_alpha() if im.get_alpha() is not None else im.convert()
                    if im.get_height() >= HEIGHT:
                        by_path[p] = im
                    else:
                        target_h = HEIGHT
                        target_w = round(im.get_width() * target_h / im.get_height())
                        by_path[p] = pygame.transform.smoothscale(im, (target_w, target_h))
                except pygame.error:
                    return None
            return by_path.get(p)

        if not _STAGE_BACKGROUND_CACHE:
            backgrounds = {}
            for index, (level, stage) in enumerate(ALL_STAGES.items(), 1):
                surf = _load_bg(stage.background)
                if surf is not None:
                    backgrounds[level] = surf
                loading_checkpoint(index, len(ALL_STAGES) + sum(map(len, STAGE_SUBMAPS.values())))
            _STAGE_BACKGROUND_CACHE.update(backgrounds)

        if not _STAGE_SUBMAP_CACHE:
            submaps = {}
            index = len(ALL_STAGES)
            for level, sub_dict in STAGE_SUBMAPS.items():
                for sub_idx, p in sub_dict.items():
                    surf = _load_bg(p)
                    if surf is not None:
                        submaps[(level, sub_idx)] = surf
                    index += 1
                    loading_checkpoint(index, len(ALL_STAGES) + sum(map(len, STAGE_SUBMAPS.values())))
            _STAGE_SUBMAP_CACHE.update(submaps)

        self.bg_surfaces = _STAGE_BACKGROUND_CACHE
        self.submap_surfaces = _STAGE_SUBMAP_CACHE

    def _load_door_frames(self):
        global _DOOR_FRAMES_CACHE
        if not _DOOR_FRAMES_CACHE:
            frames = []
            door_dir = ROOT / "python_assets" / "door"
            if door_dir.is_dir():
                for i in range(1, 17):
                    fpath = door_dir / f"{i}.png"
                    if fpath.is_file():
                        try:
                            frames.append(pygame.image.load(str(fpath)))
                        except Exception:
                            pass
                    loading_checkpoint(i, 16)
            _DOOR_FRAMES_CACHE.extend(frames)
        self.door_frames = _DOOR_FRAMES_CACHE

    def _load_dummy_frames(self):
        global _DUMMY_FRAMES_CACHE
        if not _DUMMY_FRAMES_CACHE:
            first_frames = {}
            for i in range(1, 5):
                sprites = load_dummy_sprites(i)
                if sprites and 1 in sprites:
                    first_frames[i] = sprites[1]
                loading_checkpoint(i, 4)
            _DUMMY_FRAMES_CACHE.update(first_frames)
        self.dummy_frames = _DUMMY_FRAMES_CACHE

    def _load_settlement_assets(self):
        global _SETTLEMENT_ASSETS_CACHE
        if not _SETTLEMENT_ASSETS_CACHE:
            assets = {}
            s_dir = ROOT / "python_assets" / "settlement"
            files = {
                "winshow_bg": "winshow_bg.jpg",
                "winshow_re_up": "winshow_re_up.png",
                "winshow_re_over": "winshow_re_over.png",
                "winshow_back_up": "winshow_back_up.png",
                "winshow_back_over": "winshow_back_over.png",
                "gameover_bg": "gameover_bg.jpg",
                "gameover_re_up": "gameover_re_up.png",
                "gameover_re_over": "gameover_re_over.png",
                "gameover_back_up": "gameover_back_up.png",
                "gameover_back_over": "gameover_back_over.png",
            }
            for prefix in ('winshow_re', 'winshow_back', 'gameover_re', 'gameover_back'):
                for state in ('down', 'hit'):
                    files[f'{prefix}_{state}'] = f'{prefix}_{state}.png'
            has_display = pygame.display.get_surface() is not None
            for index, (key, fname) in enumerate(files.items(), 1):
                fp = s_dir / fname
                if fp.is_file():
                    try:
                        img = pygame.image.load(str(fp))
                        if has_display:
                            img = img.convert_alpha() if fname.endswith(".png") else img.convert()
                        assets[key] = img
                    except Exception:
                        pass
                loading_checkpoint(index, len(files))
            _SETTLEMENT_ASSETS_CACHE.update(assets)
        self.settlement_assets = _SETTLEMENT_ASSETS_CACHE

    def get_current_door_info(self) -> tuple[str, tuple[float, float]]:
        """Return (door_name, (door_x, door_y)) for the active stage and sub-map."""
        lvl = getattr(self, "current_level", 1)
        if lvl == 888:
            return ("回村2", (1468.0, 444.0))
        sub_map = self.get_active_sub_map(lvl)
        info = STAGE_SUBMAP_DOORS.get((lvl, sub_map))
        if info is not None:
            return info
        w_width = self.get_world_width()
        max_wave = self.get_stage_wave_count()
        is_final = getattr(self, "wave", 1) >= max_wave
        return ("回村" if is_final else "继续", (float(min(1480, w_width - 120)), float(GROUND_Y)))

    def is_player_at_door(self) -> bool:
        """Check whether the player is standing at the active portal door position."""
        p = getattr(self, "player", None)
        if p is None:
            return False
        lvl = getattr(self, "current_level", 1)
        if lvl == 888:
            if not (getattr(self, "tutorial_door_active", False) or getattr(self, "door_active", False)):
                return False
        else:
            if not getattr(self, "door_active", False):
                return False
        _door_name, (door_x, door_y) = self.get_current_door_info()
        # Door registration y is the sprite anchor; collision should use the
        # active map's actual ground profile so the first-wave portal sits on
        # the raised right shelf (Map1_1 y≈460), rather than floating at the
        # legacy flat y=523.
        base_y = (
            444.0
            if lvl == 888
            else float(self.get_stage_surface_y(door_x, lvl))
        )
        top_y = round(min(door_y, base_y) - 261)
        bot_y = round(max(door_y, base_y))
        door_rect = pygame.Rect(round(door_x - 46), top_y, 93, max(1, bot_y - top_y))
        if lvl == 888 and p.rect.centerx >= 1420:
            return True
        return abs(p.rect.centerx - door_x) <= 80 or p.rect.colliderect(door_rect)

    def _complete_stage_winshow(self):
        """Replicate WinShow.as + GameData.GuanKaXX() stage completion and settlement."""
        p = getattr(self, "player", None)
        lvl = getattr(self, "current_level", 1)
        diff_name = getattr(self, "current_difficulty", "普通")
        game_lv = {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 4}.get(diff_name, 1)

        # Calculate kill points (WinShow.txt_5) per GameData.AddKillPoint_P1P2
        base_kp = 10
        if game_lv == 2:
            kp = round(base_kp * 1.5)
        elif game_lv >= 3:
            kp = round(base_kp * 2.0)
        else:
            kp = base_kp
        self.stage_kill_points = kp
        self.total_kills = getattr(self, "total_kills", 0) + kp
        self._ensure_ui_systems()
        self.system_menu.close()
        self.inventory.kill_count = int(self.total_kills)

        # Unlock next stage and upgrade star difficulty per GameData.GuanKaXX()
        lobby = getattr(self, "lobby", None)
        self.next_stage = None
        if lobby is not None and hasattr(lobby, 'progression'):
            self.next_stage = lobby.progression.record_clear(lvl, diff_name)

        self.victory = self.next_stage is None
        self.game_state = 'VICTORY' if self.victory else 'LEVEL_CLEAR'
        self._autosave_completed_stage()

    def _autosave_completed_stage(self):
        """Persist the completed stage after its rewards and unlocks are applied."""
        try:
            path = getattr(self, "save_path", None)
            save_game(self, path, self.current_slot)
            self.start_screen.set_save_entries(slot_labels(path))
        except SaveStateError:
            self._show_hud_toast("自动保存失败，请检查存档文件后手动保存", 5.0)
            return False
        self._show_hud_toast("通关进度已自动保存", 3.0)
        return True

    def _enter_active_door(self) -> bool:
        """Execute Door.GoWhere() when the player presses W at the active portal door."""
        if not self.is_player_at_door():
            return False
        lvl = getattr(self, "current_level", 1)
        if lvl == 888:
            self.finish_tutorial()
            return True

        p = getattr(self, "player", None)
        self.door_active = False
        self.wave_pause = 0.0
        if p is not None:
            p.vx = 0.0
            p.vy = 0.0
            p.attack_active = False
            p.attack_lock = 0.0
            p.attack_timer = 0.0
            p.hurt_timer = 0.0
            p.attack_motion_steps = []
            p.attack_motion_index = 0
            p.attack_motion_clock = 0.0

        max_wave = self.get_stage_wave_count()
        if getattr(self, "wave", 1) < max_wave:
            # Door "继续": advance to next sub-stage/wave and place player at left entrance
            # Advance first so the active sub-map and its collision surface
            # already match the destination.  Map_1_2 starts a few pixels
            # below the old Map_1_1 entrance; placing the player before
            # spawn_wave() leaves them suspended or embedded at the seam.
            self.spawn_wave()
            if p is not None:
                p.x = 140.0
                p.y = float(self.get_stage_surface_y(p.x + p.rect.width / 2.0, lvl) - p.rect.height)
                p.rect.topleft = (round(p.x), round(p.y))
                p.on_ground = True
                p.current_platform = next(
                    (plat for plat in self.get_stage_platforms(lvl)
                     if not plat.is_one_way and plat.covers_x(p.x + p.rect.width / 2.0)),
                    None,
                )
                if p.visual and getattr(p.visual, "available", False):
                    p.visual.play("站", loop=True, force=True)
                p._reset_render_position()
            return True

        # Door "回村": open original WinShow settlement interface
        self._complete_stage_winshow()
        return True

    def _render_stage_canvas(self, canvas, *, present=True):
        target_sz = self.screen.get_size()
        if canvas.get_size() == target_sz:
            self.screen.blit(canvas, (0, 0))
        else:
            rendered = pygame.transform.smoothscale(canvas, target_sz)
            self.screen.fill((0, 0, 0))
            self.screen.blit(rendered, (0, 0))
        if present:
            self._present()

    def _map_mouse_to_stage(self, pos):
        win = getattr(self, "window", self.screen)
        ww, wh = win.get_size()
        sw, sh = STAGE_SIZE
        scale = min(ww / sw, wh / sh)
        pw, ph = max(1, round(sw * scale)), max(1, round(sh * scale))
        offset_x, offset_y = (ww - pw) // 2, (wh - ph) // 2
        x = (pos[0] - offset_x) * sw / pw
        y = (pos[1] - offset_y) * sh / ph
        if 0 <= x < sw and 0 <= y < sh:
            return (min(sw - 1, round(x)), min(sh - 1, round(y)))
        return None

    def _clamp_logical_pos(self, pos: tuple[int, int]) -> tuple[int, int]:
        mapped = self._map_mouse_to_stage(pos)
        if mapped is not None:
            return mapped
        win = getattr(self, "window", self.screen)
        ww, wh = win.get_size()
        scale = max(0.01, min(ww / WIDTH, wh / HEIGHT))
        ox = (ww - WIDTH * scale) / 2
        oy = (wh - HEIGHT * scale) / 2
        lx = max(0, min(WIDTH - 1, round((pos[0] - ox) / scale)))
        ly = max(0, min(HEIGHT - 1, round((pos[1] - oy) / scale)))
        return (lx, ly)

    def _logical_mouse_pos(self) -> tuple[int, int]:
        return self._map_mouse_to_stage(pygame.mouse.get_pos()) or (-1, -1)

    def handle_start_action(self, action):
        if action and action.startswith(("new_save_slot_", "load_slot_")):
            slot = int(action.rsplit("_", 1)[1])
            self.start_screen.panel = None
            self.start_screen.menu_mode = "main"
            if action.startswith("new_save_slot_"):
                self.start_new_game_onboarding(slot=slot, target_level=0)
            elif action.startswith("load_slot_"):
                try:
                    if load_game(self, getattr(self, 'save_path', None), slot):
                        hp, mp = self.player.hp, self.player.mp
                        self.enter_lobby(slot=slot)
                        self.player.hp, self.player.mp = hp, mp
                        set_render_quality(self.system_menu.quality)
                    else:
                        self.start_screen.panel = 'load'
                except SaveStateError:
                    self.start_screen.panel = 'load'

    def start_new_game_onboarding(self, slot=1, target_level=1):
        self._release_title_animation()
        self._ensure_ui_systems()
        self.inventory.reset()
        self.inventory.sync_to_lobby(getattr(self, "lobby", None))
        if hasattr(self, 'lobby'):
            self.lobby.progression.reset()
            self.lobby.double_jump_unlocked = True
            self.lobby.skills = {'whirlwind': 1, 'thrust': 1}
            self.lobby.chief_gift_claimed = False
            self.lobby.storage_items = []
            self.inventory.storage_items = self.lobby.storage_items
            self.lobby.selected_stage = 1
            self.lobby.selected_difficulty = '普通'
            self.lobby.sel_map.challenge_mode = False
        self.system_menu.close()
        self.system_menu.bindings = list(DEFAULT_KEYS)
        self.system_menu.draft = list(DEFAULT_KEYS)
        self.system_menu.save_cooldown = 0.0
        self._set_bag_open(False)
        self.current_slot = slot
        self.target_starting_level = target_level
        self.onboarding_weapons = (0, 1)
        self.game_state = "OPENING"
        self.opening_cutscene = OpeningCutscene(
            on_finish=self._on_opening_finished,
            render_scale=getattr(self, "render_scale", 1.0),
        )

    def _on_opening_finished(self):
        self.game_state = "WEAPON_SELECT"
        self.weapon_screen = WeaponSelectionScreen(
            on_confirm=self._on_weapons_confirmed,
            on_back=self._on_weapon_select_back,
            render_scale=getattr(self, "render_scale", 1.0),
        )

    def _on_weapon_select_back(self):
        self._return_to_title()

    def _release_title_animation(self):
        title = getattr(self, "start_screen", None)
        if title is not None:
            title.release_animation_cache()

    def _return_to_title(self):
        def restore_title():
            self.game_state = "START_SCREEN"
        # Rebuild the first menu frame under the existing loading screen;
        # loading time must not advance movement or cooldown timers.
        self._load_scene(restore_title, "START_SCREEN")

    def _apply_onboarding_weapon(self, use_secondary=False):
        # The tutorial's profession selection is retained for its save label.
        # Rendering and attributes use actual EquipSlot contents; a profession
        # must not silently replace a player's equipment with a sword skin.
        self._ensure_ui_systems()
        self.inventory.equipment.active_weapon_slot = 5 if use_secondary else 2
        self.current_weapon_hand = int(use_secondary)
        self.inventory.apply_equipment(getattr(self, "player", None))

    def _on_weapons_confirmed(self, weapons):
        self.onboarding_weapons = weapons
        self.current_weapon_hand = 0
        self.start_tutorial(slot=self.current_slot, target_level=self.target_starting_level)

    def start_tutorial(self, slot=1, target_level=1):
        self.current_slot = slot
        self.target_starting_level = target_level
        self.starting_level = 888
        self.current_level = 888
        self.total_kills = 0
        self.reset(level=888, full=True)
        self.current_weapon_hand = 0
        self._apply_onboarding_weapon(use_secondary=False)
        self.game_state = "PLAYING"

    def finish_tutorial(self):
        target_lvl = getattr(self, "target_starting_level", 0)
        if target_lvl == 0:
            self.enter_lobby(slot=self.current_slot)
        else:
            self.start_game(slot=self.current_slot, level=target_lvl)
            self.wave_banner_text = f"新手试炼完成！开始挑战第 {target_lvl} 关！"
            self.wave_banner_timer = 2.5
        self._autosave_completed_stage()

    def enter_lobby(self, slot=None):
        return self._load_scene(self._enter_lobby, "LOBBY", slot=slot)

    def _enter_lobby(self, slot=None):
        self._release_title_animation()
        self._ensure_ui_systems()
        self.world_loot.clear()
        self.system_menu.close()
        self._set_bag_open(False)
        if slot is not None:
            self.current_slot = slot
        self.current_level = 0
        self.volcano_encounter = None
        self.volcano_hazards = None
        self.volcano_projectiles = None
        self.stage_enemy_actions = StageEnemyActions()
        self.wave = 0
        self.wave_pause = 0.0
        self.enemies = []
        self.bolts = []
        self.game_over = False
        self.victory = False
        self.door_active = False
        self.tutorial_door_active = False
        self.wave_banner_text = ""
        self.wave_banner_timer = 0.0

        if not hasattr(self, "player") or self.player is None:
            if hasattr(self, "player_visual") and self.player_visual:
                self.player_visual.play("站", loop=True, force=True)
            self.player = Player(getattr(self, "player_visual", None))
            self.player.reset_state(x=240.0, ground_y=LOBBY_GROUND_Y)
        else:
            self.player.reset_state(x=240.0, ground_y=LOBBY_GROUND_Y)
        self.inventory.apply_equipment(self.player)

        self.game_state = "LOBBY"
        if hasattr(self, "lobby") and self.lobby:
            self.lobby.apply_player_skills(self.player)
            self.lobby.active_modal = None
            self.lobby.camera_x = 0.0
            foot_x = self.player.x + self.player.rect.width / 2
            support = next(plat for plat in self.lobby.platforms
                           if not plat.is_one_way and plat.covers_x(foot_x))
            self.player.current_platform = support
            self.player.y = support.surface_y(foot_x) - self.player.rect.height
            self.player.rect.y = round(self.player.y)
            self.player._reset_render_position()

    def start_game(self, slot=1, level=1):
        self.current_slot = slot
        self.starting_level = level
        self.total_kills = 0
        self.reset(level=level, full=True)
        self.game_state = "PLAYING"

    def start_level(self, level, difficulty=None):
        self._ensure_ui_systems()
        self._set_bag_open(False)
        if difficulty is not None:
            self.current_difficulty = difficulty
            if hasattr(self, "lobby") and self.lobby:
                self.lobby.selected_difficulty = difficulty
        elif not hasattr(self, "current_difficulty"):
            self.current_difficulty = getattr(getattr(self, "lobby", None), "selected_difficulty", "普通")
        self.reset(level=level, full=False)
        self.game_state = "PLAYING"

    def reset(self, level=1, full=False):
        return self._load_scene(self._reset, "PLAYING", level=level, full=full)

    def _reset(self, level=1, full=False):
        self._release_title_animation()
        self._ensure_ui_systems()
        self.world_loot.clear()
        self._set_bag_open(False)
        self.current_level = level
        self.volcano_encounter = None
        self.volcano_hazards = None
        self.volcano_projectiles = None
        self.stage_enemy_actions = StageEnemyActions()
        self.wave = 0
        self.wave_pause = 0.0
        self.enemies = []
        self.bolts = []
        self.game_over = False
        self.victory = False
        self.door_active = False
        self.tutorial_door_active = False
        self.door_frame_index = 0
        self.door_animation_timer = 0.0
        self.level_banner_timer = 2.5
        self.wave_banner_timer = 2.0
        self.wave_banner_text = ""
        # Original WinShow.as stage statistics (txt_1..txt_5)
        self.stage_elapsed_time = 0.0
        self.stage_max_combo = 0
        self.stage_hits_taken = 0
        self.stage_total_damage = 0
        self.stage_kill_points = 0
        self.combo_count = 0
        self.damage_popups = []
        self.hit_bursts = []

        spawn_ground = 516 if level == 888 else GROUND_Y
        if full or not hasattr(self, "player") or self.player is None:
            if hasattr(self, "player_visual") and self.player_visual:
                self.player_visual.play("站", loop=True, force=True)
            self.player = Player(getattr(self, "player_visual", None))
            self.player.reset_state(x=140.0, ground_y=spawn_ground)
        else:
            p = self.player
            prev_hp = p.hp
            prev_max_hp = p.max_hp
            prev_max_mp = p.max_mp
            p.reset_state(x=140.0, ground_y=spawn_ground)
            if prev_hp <= 0:
                p.hp = prev_max_hp
                p.mp = prev_max_mp
            else:
                p.hp = min(prev_max_hp, prev_hp + prev_max_hp // 2)
                p.mp = min(prev_max_mp, p.mp + prev_max_mp // 2)

        self.inventory.apply_equipment(self.player)
        if getattr(self, "lobby", None):
            self.lobby.apply_player_skills(self.player)
        self.current_weapon_hand = int(self.inventory.equipment.active_weapon_slot == 5)
        self.spawn_wave()
        if level == 7:
            self._place_player_at_stage_entrance()

    def _place_player_at_stage_entrance(self):
        player = self.player
        player.x = 140.0
        foot_x = player.x + player.rect.width / 2.0
        player.y = self.get_stage_surface_y(foot_x) - player.rect.height
        player.rect.topleft = round(player.x), round(player.y)
        player.current_platform = next((platform for platform in self.get_stage_platforms()
                                        if platform.covers_x(foot_x)
                                        and abs(platform.surface_y(foot_x) - player.rect.bottom) <= 1), None)
        player.on_ground = player.current_platform is not None
        player._reset_render_position()

    def _update_volcano_encounter(self, dt):
        encounter = getattr(self, "volcano_encounter", None)
        if encounter is None:
            return
        width = self.get_world_width()
        camera = clamp(self.player.rect.centerx - WIDTH // 2, 0, max(0, width - WIDTH))
        for spawn in encounter.advance(dt, self.enemies, camera, width):
            profile = encounter.profiles[str(spawn.monster_id)]
            enemy = Enemy(spawn.x, kind=2 if spawn.boss else 0,
                          name=profile["name"], monster_id=spawn.monster_id,
                          source_profile=profile, ground_y=spawn.y)
            enemy.x = float(spawn.x - enemy.w / 2)
            enemy.rect.x = round(enemy.x)
            enemy.airborne = profile["gravity_per_tick"] > 0
            self.enemies.append(enemy)

    def spawn_wave(self):
        return self._load_scene(self._spawn_wave, "PLAYING")

    def _create_stage_enemy(self, x, kind=0, *, name, ground_y=None):
        monster_id = find_monster_id_by_name(name)
        profile = stage_combat_profile(monster_id, getattr(self, "current_difficulty", "普通"))
        return Enemy(x, kind=kind, name=name, monster_id=monster_id,
                     ground_y=ground_y, source_profile=profile)

    def _spawn_wave(self):
        self.stage_enemy_actions = StageEnemyActions()
        if hasattr(self, "world_loot") and getattr(self, "current_level", 1) != 888:
            self.world_loot.clear()
        self.wave += 1
        self.wave_banner_timer = 2.2
        if getattr(self, "current_level", 1) == 7:
            self.enemies = []
            self.volcano_encounter = VolcanoEncounter(self.get_active_sub_map(),
                                                       getattr(self, "current_difficulty", "普通"))
            self.volcano_projectiles = VolcanoProjectiles()
            self.volcano_hazards = VolcanoHazards()
            # These enemies arrive after the source's spawn delay; load their
            # art now so that delay does not end with a disk-read hitch.
            config = self.volcano_encounter.config
            roster = set(config["monster_sequence"]) | set(config["random_pool"]) | {config["boss_id"]}
            if config["boss_id"]:
                roster.add(22)  # The volcano boss summons firebirds.
            for key, info in load_stage12_enemy_manifest().items():
                if info.get("monster_id", -1) in roster:
                    load_enemy_sprites(key)
            self.wave_banner_text = f"火山的噩梦 · 第 {self.wave}/5 区域"
            return
        if getattr(self, "current_level", 1) == 888:
            if self.wave == 1:
                self.wave_banner_text = "【教学 1/4 · 基础攻击】按 [A] [D] 移动，按 [K] 跳跃，按 [J] 连续普攻！"
                self.enemies.append(
                    self._create_stage_enemy(650, kind=0, name="教学怪1 (基础木桩)", ground_y=516)
                )
            elif self.wave == 2:
                self.wave_banner_text = "【教学 2/4 · 技能浮空】按 [W + J] 升龙挑起，按 [S + J] 下劈重扣！"
                self.enemies.append(
                    self._create_stage_enemy(650, kind=0, name="教学怪2 (浮空木桩)", ground_y=516)
                )
            elif self.wave == 3:
                self.wave_banner_text = "【教学 3/4 · 冲刺与切武器】双击方向冲斩；按 [L] 切换主副手武器！"
                self.enemies.append(
                    self._create_stage_enemy(650, kind=1, name="教学怪3 (敏捷靶怪)", ground_y=516)
                )
            else:
                self.wave_banner_text = "【教学 4/4 · 毕业考核】综合运用全部连招，击破终极试炼靶怪！"
                self.enemies.append(
                    self._create_stage_enemy(700, kind=2, name="教学怪4 (终极傀儡)", ground_y=516)
                )
        elif getattr(self, "current_level", 1) == 1:
            if self.wave == 1:
                self.wave_banner_text = "第 1 关 · 第 1 小关：潜伏的小蛇群！"
                for i in range(3):
                    x = 600 + i * 260 + random.randint(-30, 30)
                    self.enemies.append(
                        self._create_stage_enemy(min(x, WORLD_WIDTH - 150), kind=0, name="小蛇")
                    )
            elif self.wave == 2:
                self.wave_banner_text = "第 1 关 · 第 2 小关：小蛇与独眼巡逻队！"
                for i in range(2):
                    x = 550 + i * 260 + random.randint(-25, 25)
                    self.enemies.append(
                        self._create_stage_enemy(min(x, WORLD_WIDTH - 200), kind=0, name="小蛇")
                    )
                self.enemies.append(
                    self._create_stage_enemy(1100, kind=1, name="独眼怪")
                )
                self.enemies.append(
                    self._create_stage_enemy(1380, kind=1, name="独眼怪")
                )
            elif self.wave in (3, 4):
                # Data2_data.as: submaps 3 and 4 use ids 1/2 plus randomised
                # entries.  Keep the encounter readable while preserving the
                # original composition and, crucially, the separate maps.
                self.wave_banner_text = (
                    "第 1 关 · 第 3 小关：混编巡逻队！"
                    if self.wave == 3
                    else "第 1 关 · 第 4 小关：精锐混编巡逻队！"
                )
                self.enemies.append(
                    self._create_stage_enemy(560, kind=0, name="小蛇")
                )
                self.enemies.append(
                    self._create_stage_enemy(820, kind=1, name="独眼怪")
                )
                self.enemies.append(
                    self._create_stage_enemy(1080, kind=0, name="小蛇")
                )
                self.enemies.append(
                    self._create_stage_enemy(1340, kind=1, name="独眼怪")
                )
            else:
                # Data2_data.as submap 5: BOSSid=3 (BOSS眼镜蛇).
                self.wave_banner_text = f"警告：关卡首领【{STAGES[1].boss}】出现！"
                self.enemies.append(
                    self._create_stage_enemy(1320, kind=2, name=STAGES[1].boss)
                )
        else:
            if self.wave == 1:
                self.wave_banner_text = "第 2 关 · 第 1 波：烈焰雨伞怪群！"
                for i in range(3):
                    x = 600 + i * 260 + random.randint(-20, 20)
                    self.enemies.append(
                        self._create_stage_enemy(min(x, WORLD_WIDTH - 150), kind=0, name="雨伞怪")
                    )
            elif self.wave == 2:
                self.wave_banner_text = "第 2 波：雨伞怪与独眼精锐！"
                self.enemies.append(
                    self._create_stage_enemy(550, kind=0, name="雨伞怪")
                )
                self.enemies.append(
                    self._create_stage_enemy(850, kind=1, name="独眼怪2")
                )
                self.enemies.append(
                    self._create_stage_enemy(1100, kind=1, name="独眼怪2")
                )
                self.enemies.append(
                    self._create_stage_enemy(1350, kind=0, name="雨伞怪")
                )
            else:
                cur_lvl = getattr(self, "current_level", 1)
                stage_obj = ALL_STAGES.get(cur_lvl, STAGES[2])
                self.wave_banner_text = f"极度危险：关底魔王【{stage_obj.boss}】降临！"
                self.enemies.append(
                    self._create_stage_enemy(650, kind=0, name="雨伞怪")
                )
                self.enemies.append(
                    self._create_stage_enemy(950, kind=1, name="独眼怪2")
                )
                self.enemies.append(
                    self._create_stage_enemy(1250, kind=2, name=stage_obj.boss)
                )

        # Spawn each fighter directly on this wave's extracted ground profile.
        # Some original spawn coordinates are on the Map1_1 hill or on the
        # raised shelf, so relying on the legacy y=523 default leaves them
        # visibly suspended until gravity catches up.
        for enemy in self.enemies:
            foot_x = enemy.x + enemy.w / 2.0
            support = next(
                (
                    plat
                    for plat in self.get_stage_platforms()
                    if not plat.is_one_way and plat.covers_x(foot_x)
                ),
                None,
            )
            if support is not None:
                ground_y = support.surface_y(foot_x)
                enemy.y = float(ground_y - enemy.h)
                enemy.rect.y = round(enemy.y)
                enemy.ground_y = float(ground_y)
                enemy.current_platform = support
                enemy.airborne = False

    def _pause_game(self):
        self._ensure_ui_systems()
        self.system_menu.close()
        if getattr(self, "player", None):
            self.player.clear_input()
        self._pause_return_state = getattr(self, "game_state", "PLAYING")
        self.game_state = "PAUSED"

    def _resume_game(self):
        self.game_state = getattr(self, "_pause_return_state", "PLAYING")

    def _settlement_button(self, prefix, rect, mouse_pos, names):
        assets = self.settlement_assets
        hit_image = assets.get(prefix + '_hit') or assets.get(prefix + '_up')
        if not hasattr(self, '_settlement_hits'):
            self._settlement_hits = {}
        cache_key = (prefix, tuple(rect))
        if cache_key not in self._settlement_hits:
            self._settlement_hits[cache_key] = (
                ContentHitbox.from_surface(pygame.transform.scale(hit_image, rect.size), rect.topleft, min_alpha=1)
                if hit_image is not None else ContentHitbox(rect))
        hit = self._settlement_hits[cache_key]
        for name in names:
            self.menu_hitboxes[name] = hit
        hovered = hit.collidepoint(mouse_pos)
        press = getattr(self, '_pointer_press', None)
        pressed = bool(press and len(press) == 3 and press[2] in names)
        state = 'down' if hovered and pressed else 'over' if hovered else 'up'
        image = assets.get(prefix + '_' + state)
        if image is not None:
            physical = scale_rect(rect, getattr(self, 'render_scale', 1.0))
            self.screen.blit(scale_surface_cached(image, physical.size), physical)

    def _draw_pause_menu(self):
        self._ensure_ui_systems()
        self.menu_hitboxes.clear()
        self.menu_hitboxes['btn_pause_resume'] = ContentHitbox((0, 0, WIDTH, HEIGHT))
        self.system_menu.draw_pause(self.screen, getattr(self, 'render_scale', 1.0))

    def _held_player_keys(self):
        self._ensure_ui_systems()
        return self.system_menu.held_keys(pygame.key.get_pressed())

    def _toggle_system_menu(self):
        self._ensure_ui_systems()
        self.system_menu.toggle()
        if self.system_menu.is_open and getattr(self, 'lobby', None):
            self.lobby.mouse_pos = (-1, -1)

    def _system_menu_action(self, action):
        if action == 'pause':
            self._pause_game()
        elif action == 'keys_opened':
            self.player.clear_input()
        elif action == 'quality':
            set_render_quality(self.system_menu.quality)
        elif action == 'town':
            self.enter_lobby()
        elif action == 'keys_saved':
            self.player.clear_input()
            self._show_hud_toast('键位设置成功,已保存')
        elif action == 'save':
            try:
                save_game(self, getattr(self, 'save_path', None), self.current_slot)
                self.start_screen.set_save_entries(slot_labels(getattr(self, 'save_path', None)))
            except SaveStateError:
                self._show_hud_toast('保存失败，请检查存档文件')
            else:
                self.system_menu.save_cooldown = 800 / 27
                self.system_menu.close()

    def _pointer_target(self, pos):
        if pos is None:
            return None
        state = self.game_state
        if self.bag_modal.is_open:
            boxes = self.hud_hitboxes
            layer = ('bag', self.bag_modal.active_tab, self.bag_modal.context_menu)
        elif state == 'LOBBY':
            boxes = self.lobby.hitboxes
            layer = ('town', self.lobby.active_modal, self.lobby.sel_map.sub_panel)
            if self.lobby.active_modal == 'sel_map':
                layer += (self.lobby.sel_map.page, self.lobby.sel_map.selected_stage)
        elif state == 'PLAYING':
            boxes = self.hud_hitboxes
            layer = 'hud'
        elif state == 'OPENING' and self.opening_cutscene:
            boxes = self.opening_cutscene.hitboxes
            layer = state
        else:
            boxes = self.menu_hitboxes
            layer = state
        hit = next((name for name, box in reversed(list(boxes.items())) if box.collidepoint(pos)), None)
        if hit is None and not (self.bag_modal.is_open and self.bag_modal.context_menu):
            return None
        return (state, layer, hit)

    def _handle_pointer_down(self, pos, button=1):
        self._ensure_ui_systems()
        self._pointer_press = None
        self._pointer_press_button = button
        if button not in (1, 3):
            return
        if self.game_state == 'PAUSED':
            self._pointer_press = ('pause',) if pos is not None and button == 1 else None
            return
        menu = self.system_menu
        if menu.key_panel_open or menu.is_open:
            self._pointer_press = ('system',)
            if button == 1:
                if menu.is_open and (pos is None or not menu._menu_bounds.collidepoint(pos)):
                    menu.close()
                else:
                    self._system_menu_action(menu.pointer_down(pos))
            return
        if button == 1 and self.game_state == 'START_SCREEN':
            self.start_screen.pointer_down(pos)
            return
        if button == 1 and self.game_state == 'WEAPON_SELECT':
            self.weapon_screen.pointer_down(pos)
            return
        if button == 1 and self._handle_town_hud_pointer(pos, down=True):
            self._pointer_press = ('town_hud',)
            return
        self._pointer_press = self._pointer_target(pos)

    def _handle_pointer_up(self, pos, button=1):
        self._ensure_ui_systems()
        captured = getattr(self, '_pointer_press', None)
        self._pointer_press = None
        if button != getattr(self, '_pointer_press_button', button):
            return
        if captured == ('system',):
            if button == 1:
                self._system_menu_action(self.system_menu.pointer_up(pos))
            return
        if self.game_state == 'PAUSED':
            if captured == ('pause',) and pos is not None:
                self._resume_game()
            return
        if self.system_menu.key_panel_open or self.system_menu.is_open:
            return
        if button == 1 and self.game_state == 'START_SCREEN':
            self.handle_start_action(self.start_screen.pointer_up(pos))
            return
        if button == 1 and self.game_state == 'WEAPON_SELECT':
            self.weapon_screen.pointer_up(pos)
            return
        if captured == ('town_hud',):
            self._handle_town_hud_pointer(pos, down=False)
            return
        if pos is None or captured is None or captured != self._pointer_target(pos):
            return
        if self._handle_hud_and_bag_click(pos, button) or button != 1:
            return
        state = self.game_state
        if state == 'OPENING' and self.opening_cutscene:
            self.opening_cutscene.handle_click(pos)
        elif state == 'LOBBY':
            result = self.lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
            if isinstance(result, tuple) and result[0] == 'start_stage':
                self.starting_level = result[1]
                self.start_level(result[1], result[2] if len(result) > 2 else None)
            elif result == 'toggle_bag':
                self.toggle_bag()
            elif result == 'pause_menu':
                self._toggle_system_menu()
        elif state in ('GAME_OVER', 'LEVEL_CLEAR', 'VICTORY'):
            for name, box in self.menu_hitboxes.items():
                if not box.collidepoint(pos):
                    continue
                if name in ('btn_gameover_restart', 'btn_winshow_retry', 'btn_victory_restart'):
                    self.start_level(self.current_level, getattr(self, 'current_difficulty', None))
                elif name in ('btn_gameover_lobby', 'btn_winshow_back', 'btn_victory_lobby', 'btn_levelclear_lobby'):
                    self.enter_lobby()
                break

    def _cancel_pointer(self):
        self._pointer_press = None
        self._town_hud_press = None
        self.system_menu.pressed = None
        self.start_screen.cancel_pointer()
        if self.weapon_screen:
            self.weapon_screen.cancel_pointer()
        self.lobby.town_interface.pointer_up()

    def handle_key(self, key):
        self._ensure_ui_systems()
        if self.system_menu.handle_key(key):
            return
        if key == pygame.K_F3:
            self.show_hitboxes = not self.show_hitboxes
            return

        current_state = getattr(self, "game_state", "PLAYING")
        if current_state in ('LOBBY', 'PLAYING'):
            # UI shortcuts only take priority when they are not rebound to an
            # original action. A key bound to jump must not also open a panel.
            mapped = self.system_menu.map_event_key(key)
            if mapped is None:
                return
            key = mapped
        if current_state == "OPENING" and getattr(self, "opening_cutscene", None):
            self.opening_cutscene.handle_key(key)
            return
        if current_state == "WEAPON_SELECT" and getattr(self, "weapon_screen", None):
            self.weapon_screen.handle_key(key)
            return
        if current_state == "PLAYING":
            if getattr(self, "current_level", 1) == 888 and key in (pygame.K_p, pygame.K_ESCAPE):
                self.finish_tutorial()
                return
            if key in (pygame.K_w, pygame.K_UP) and self.is_player_at_door():
                self._enter_active_door()
                return

        if current_state == "LOBBY" and hasattr(self, "lobby"):
            self._ensure_ui_systems()
            bag_was_open = self.bag_modal.is_open
            res = self.lobby.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))
            if bag_was_open and not self.bag_modal.is_open:
                self._set_bag_open(False)
            if isinstance(res, tuple) and res[0] == "start_stage":
                self.starting_level = res[1]
                self.start_level(res[1], res[2] if len(res) > 2 else None)
            elif res == "toggle_bag":
                self.toggle_bag()
            elif res == "pause_menu":
                self._toggle_system_menu()
            elif self._player_controls_available():
                self._handle_player_key(key)
            return

        if current_state == "PAUSED":
            if key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE):
                self._resume_game()
            return

        if current_state == "LEVEL_CLEAR":
            if key == pygame.K_r:
                self.start_level(self.current_level, getattr(self, "current_difficulty", None))
            elif key in (pygame.K_j, pygame.K_SPACE, pygame.K_RETURN):
                next_stage = getattr(self, 'next_stage', None)
                if next_stage is not None:
                    self.start_level(next_stage, '普通')
            elif key in (pygame.K_w, pygame.K_UP, pygame.K_t, pygame.K_ESCAPE):
                self.enter_lobby()
            return

        if current_state == "VICTORY":
            if key == pygame.K_r:
                self.start_level(self.current_level, getattr(self, "current_difficulty", None))
            elif key in (pygame.K_t, pygame.K_w, pygame.K_UP, pygame.K_SPACE, pygame.K_RETURN):
                self.enter_lobby()
            elif key == pygame.K_ESCAPE:
                self._return_to_title()
            return

        if current_state == "GAME_OVER":
            if key == pygame.K_r:
                self.reset(level=self.current_level)
                self.game_state = "PLAYING"
            elif key in (pygame.K_t, pygame.K_w, pygame.K_UP, pygame.K_SPACE, pygame.K_RETURN):
                self.enter_lobby()
            elif key == pygame.K_ESCAPE:
                self._return_to_title()
            return

        if current_state == "PLAYING":
            self._ensure_ui_systems()
            if key == pygame.K_b:
                self.toggle_bag()
                return
            if key == pygame.K_ESCAPE:
                if self.bag_modal.is_open:
                    self._set_bag_open(False)
                    return
                self._pause_game()
                return
            if self.bag_modal.is_open:
                return

        p = getattr(self, "player", None)
        if not p:
            return

        if self.game_over or self.victory:
            if key == pygame.K_r:
                self.reset()
            return
        self._handle_player_key(key)

    def _player_controls_available(self):
        state = getattr(self, "game_state", "PLAYING")
        if state not in ("PLAYING", "LOBBY"):
            return False
        if getattr(getattr(self, "bag_modal", None), "is_open", False):
            return False
        if getattr(getattr(self, 'system_menu', None), 'key_panel_open', False):
            return False
        return state != "LOBBY" or getattr(getattr(self, "lobby", None), "active_modal", None) is None

    def _start_player_attack(self, kind=None):
        """Town and stages share Player.KeyControl's attack/skill path."""
        p = getattr(self, "player", None)
        if not p or not self._player_controls_available():
            return False
        if not p.attack(self._held_player_keys(), requested_kind=kind):
            return False
        if getattr(self, "game_state", "PLAYING") == "PLAYING" and (not p.visual or not p.visual.available):
            self.resolve_player_attack()
        if hasattr(self, "sound_manager"):
            if kind is None:
                self.sound_manager.play("swing")
            elif kind == "skill4":
                self.sound_manager.play("skill4")
        return True

    def _handle_player_key(self, key):
        p = getattr(self, "player", None)
        if not p or not self._player_controls_available():
            return
        # BasicKey counts consecutive presses across all gameplay keys, so
        # A, J, A must not be interpreted as a direction double tap.
        p.key_down(key, pygame.time.get_ticks() / 1000.0)
        if key == pygame.K_k:
            p.jump(self._held_player_keys())
        elif key in (pygame.K_j, pygame.K_z):
            self._start_player_attack()
        elif key in (pygame.K_1, pygame.K_2, pygame.K_3):
            self._use_quick_item((pygame.K_1, pygame.K_2, pygame.K_3).index(key))
        elif key in (pygame.K_h, pygame.K_u, pygame.K_i, pygame.K_o):
            self._trigger_skill_slot((pygame.K_h, pygame.K_u, pygame.K_i, pygame.K_o).index(key))
        elif key == pygame.K_4:
            self._trigger_skill_slot(3)
        elif key in (pygame.K_l, pygame.K_v):
            self._switch_equipped_weapon()
        elif key == pygame.K_c:
            self._toggle_equipped_fashion()

    def _award_enemy_defeat(self, enemy):
        """Enemy.as awards money/EXP once, then creates tangible source drops."""
        if getattr(enemy, "reward_granted", False):
            return
        enemy.reward_granted = True
        # Firebird's timed Dead path removes it without the HpXX kill rewards.
        if not getattr(enemy, "reward_eligible", True):
            return
        self._ensure_ui_systems()
        p = self.player
        self.total_kills += 1
        self.inventory.kill_count = self.total_kills
        kind = getattr(enemy, "kind", 0)
        p.score += 500 if kind == 2 else (200 if kind == 1 else 100)
        difficulty = getattr(self, "current_difficulty", "普通")
        tutorial = getattr(self, "current_level", 1) == 888
        monster_id = getattr(enemy, "monster_id", 0)
        profile = None if tutorial else get_enemy_loot_profile(monster_id, difficulty)
        xp_gain = int(profile["experience"]) if profile else (50 if kind == 2 else (35 if kind == 1 else 25))
        if profile:
            self.inventory.gold += int(profile["money"])
            self.inventory.sync_to_lobby(getattr(self, "lobby", None))
            for payload in roll_enemy_loot(monster_id, difficulty):
                payload = {**payload, "item_id": f"loot_{uuid.uuid4().hex}"}
                self.world_loot.spawn(payload, enemy.rect.centerx + random.random() * 200 - 100,
                                      enemy.rect.bottom - 100, self.get_world_width())
        p.xp += xp_gain
        p.mp = min(p.max_mp, p.mp + 5)
        # The source rewards can cross several thresholds in a single kill.
        while p.xp >= p.level * 100:
            p.xp -= p.level * 100
            p.level += 1
            p.max_hp += 12
            self.inventory.apply_equipment(p)
            # Player.LevelUP_X refills both resources after reloading stats.
            p.hp = p.max_hp
            p.mp = p.max_mp

    def update(self, dt):
        self._ensure_ui_systems()
        if self.system_menu.key_panel_open:
            self.system_menu.notice_timer = max(0, self.system_menu.notice_timer - dt)
            return
        if getattr(self, 'game_state', 'PLAYING') == 'PAUSED':
            return
        self._tick_hud_ui(dt)
        current_state = getattr(self, "game_state", "PLAYING")
        if current_state == "PLAYING" and getattr(self, "bag_modal", None) and self.bag_modal.is_open:
            return
        if current_state == "OPENING" and getattr(self, "opening_cutscene", None):
            self.opening_cutscene.update(dt)
            return

        if current_state == "LOBBY" and hasattr(self, "lobby"):
            keys = self._held_player_keys()
            res = self.lobby.update(dt, keys)
            if isinstance(res, tuple) and res[0] == "start_stage":
                self.start_level(res[1])
            return

        if current_state in ("START_SCREEN", "WEAPON_SELECT", "PAUSED", "GAME_OVER", "VICTORY", "LEVEL_CLEAR"):
            if current_state == "START_SCREEN" and hasattr(self, "start_screen"):
                self.start_screen.update(dt)
            elif current_state == "WEAPON_SELECT" and getattr(self, "weapon_screen", None):
                self.weapon_screen.update(dt)
            return

        w_width = self.get_world_width()
        if self.game_over or self.victory:
            return

        self.stage_elapsed_time = getattr(self, "stage_elapsed_time", 0.0) + dt
        self._update_combat_effects(dt)

        self.level_banner_timer = max(0.0, self.level_banner_timer - dt)
        self.wave_banner_timer = max(0.0, self.wave_banner_timer - dt)
        if getattr(self, "shake_timer", 0.0) > 0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            if self.shake_timer == 0:
                self.shake_intensity = 0

        p = self.player
        keys = self._held_player_keys()
        platforms = self.get_stage_platforms()
        p.update(dt, keys, world_width=w_width, platforms=platforms)
        self._record_volcano_hits(getattr(p, "pending_enemy_effect_damage", ()))
        if hasattr(p, "pending_enemy_effect_damage"):
            p.pending_enemy_effect_damage.clear()
        if getattr(self, "current_level", 1) == 7:
            self._update_volcano_encounter(dt)
        self.resolve_player_attack()
        for enemy in self.enemies:
            enemy.update(dt, p, platforms=platforms, world_width=w_width)
        if getattr(self, "stage_enemy_actions", None) is None:
            self.stage_enemy_actions = StageEnemyActions()
        self.enemies.extend(self.stage_enemy_actions.update(
            self.enemies, getattr(self, "current_difficulty", "普通"), w_width))
        self.resolve_enemy_attacks()
        if getattr(self, "volcano_projectiles", None) is not None:
            self._record_volcano_hits(self.volcano_projectiles.update(dt, p, self.enemies, platforms))
        if getattr(self, "volcano_hazards", None) is not None:
            self._record_volcano_hits(hit.damage for hit in self.volcano_hazards.update(dt, p, self.enemies))
        for bolt in self.bolts:
            bolt.update(dt)
            for enemy in self.enemies:
                if bolt.life > 0 and bolt.rect.colliderect(enemy.hitbox()):
                    if not self._tutorial_damage_allowed(enemy, "mage_projectile"):
                        self._show_tutorial_damage_hint(enemy)
                        bolt.life = 0
                        continue
                    bolt_damage = 32 + (p.level - 1) * 4 + getattr(p, "magic_attack", 0)
                    bolt_damage = enemy_received_damage(bolt_damage, enemy,
                                                        magic_attack=getattr(p, "magic_attack", 0))
                    enemy.take_hit(bolt_damage, p.rect.centerx)
                    # Enemy.as opens _特殊数字 at this.y + random(-50, 50) - 50.
                    # The migrated enemy root maps to rect.bottom, so retain
                    # the original fixed 50 px lift before DamagePopup adds
                    # the random horizontal/vertical spread.
                    self.add_damage_popup(bolt_damage, enemy.rect.centerx, enemy.rect.bottom - 50)
                    self.add_hit_burst(enemy.rect.centerx, enemy.rect.bottom, heavy=True)
                    bolt.life = 0
        self.bolts = [b for b in self.bolts if b.life > 0]
        defeated = [e for e in self.enemies if e.hp <= 0 and not getattr(e, "reward_granted", False)]
        if defeated:
            for enemy in defeated:
                self._award_enemy_defeat(enemy)
        loot_events = self.world_loot.update(dt, p, self.inventory, platforms,
                                             pickup_pressed=bool(keys[pygame.K_s] or keys[pygame.K_DOWN]))
        for event in loot_events:
            if event.kind == "bag_full":
                self._show_hud_toast("背包已满")
            elif event.kind == "picked_up":
                self._show_hud_toast(f"拾取了 {event.name}")
        encounter = getattr(self, "volcano_encounter", None)
        volcano_cleared = encounter.is_cleared(self.enemies) if encounter is not None else False
        # Retain dying enemies until death crumble animation completes
        self.enemies = [e for e in self.enemies if not getattr(e, "is_removed", False)]
        if p.hp <= 0:
            self.system_menu.close()
            self.game_over = True
            self.game_state = "GAME_OVER"
            return
        active_enemies = [e for e in self.enemies if e.hp > 0]
        area_cleared = volcano_cleared if encounter is not None else not active_enemies
        if area_cleared:
            self.wave_pause += dt
            if getattr(self, "current_level", 1) == 888:
                if self.wave >= 4:
                    if not getattr(self, "tutorial_door_active", False):
                        self.tutorial_door_active = True
                        self.door_active = True
                        self.wave_banner_text = "【试炼通关】前往右侧传送阵，按 [W] 传送回村！"
                        self.wave_banner_timer = 5.0
                elif self.wave_pause > 1.2:
                    self.wave_pause = 0
                    self.spawn_wave()
            else:
                if not getattr(self, "door_active", False):
                    self.door_active = True
                    door_name, (door_x, _door_y) = self.get_current_door_info()
                    max_wave = self.get_stage_wave_count()
                    if self.wave < max_wave:
                        self.wave_banner_text = f"【区域肃清】前往传送阵 (x={round(door_x)}) 按 [W] 进入下一区域！"
                        self.wave_banner_timer = 4.0
                    else:
                        self.wave_banner_text = f"【首领击破】前往传送阵 (x={round(door_x)}) 按 [W] 完成通关结算！"
                        self.wave_banner_timer = 5.0

        if getattr(self, "door_active", False) or getattr(self, "tutorial_door_active", False):
            if getattr(self, "door_frames", None):
                self.door_animation_timer += dt
                if self.door_animation_timer >= 0.08:
                    self.door_animation_timer = 0.0
                    self.door_frame_index = (self.door_frame_index + 1) % len(self.door_frames)
            if self.is_player_at_door() and (keys[pygame.K_w] or keys[pygame.K_UP]):
                self._enter_active_door()
                return

    @staticmethod
    def current_player_attack_boxes(p):
        facing = getattr(p, "attack_facing", p.facing) if p.attack_active else p.facing
        if p.visual and p.visual.available:
            if not p.visual.one_shot:
                return []
            return p.visual.hitboxes_at(p.rect.centerx, p.rect.bottom, facing)
        if p.attack_timer <= 0:
            return []
        if p.current_attack_run and p.attack_timer > 0.14:
            return []
        return [p.attack_box(p.current_attack_run, p.last_attack_kind)]

    def hitbox_debug_regions(self, camera):
        p = self.player
        offset = -round(camera)
        regions = [("玩家受击", p.hitbox())]
        if p.attack_active:
            regions.extend(("玩家攻击", box) for box in self.current_player_attack_boxes(p))
        for enemy in self.enemies:
            regions.append(("敌人受击", enemy.hitbox()))
            attack_box = enemy.attack_hitbox()
            if attack_box is not None:
                regions.append(("敌人攻击", attack_box))
        if getattr(self, "volcano_hazards", None) is not None:
            regions.extend(("地面火焰", box) for box in self.volcano_hazards.hitboxes())
        if getattr(self, "volcano_projectiles", None) is not None:
            regions.extend(("火山投射物", box) for projectile in self.volcano_projectiles.items
                           if (box := projectile.hitbox()) is not None)
        for plat in self.get_stage_platforms():
            label = "单向跳台" if plat.is_one_way else "地面地形"
            regions.append((label, plat.rect))
        return [
            (label, box.move(offset, 0), HITBOX_DEBUG_COLORS[label])
            for label, box in regions
        ]

    def draw_hitbox_debug(self, camera):
        if not self.show_hitboxes:
            return
        s = getattr(self, "render_scale", 1.0)
        for _label, box, color in self.hitbox_debug_regions(camera):
            pygame.draw.rect(self.screen, color, scale_rect(box, s), max(2, round(2 * s)))

        x = round(18 * s)
        y = round(103 * s)
        f20 = self._sfont(20)
        entries = [
            ("F3 HITBOX ON", WHITE),
            ("P-HURT", HITBOX_DEBUG_COLORS["玩家受击"]),
            ("E-HURT", HITBOX_DEBUG_COLORS["敌人受击"]),
            ("P-ATK", HITBOX_DEBUG_COLORS["玩家攻击"]),
            ("E-ATK", HITBOX_DEBUG_COLORS["敌人攻击"]),
            ("PLATFORM", HITBOX_DEBUG_COLORS["单向跳台"]),
        ]
        for label, color in entries:
            self.screen.blit(f20.render(label, True, color), (x, y))
            x += f20.size(label)[0] + round(12 * s)

    def draw_ui_hitboxes_overlay(self, surface: pygame.Surface, hitboxes: dict[str, pygame.Rect], mpos: tuple[int, int] | None):
        if not self.show_hitboxes or not hitboxes:
            return
        s = surface.get_width() / WIDTH
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        tag_font = get_scaled_cjk_font(12, s) if abs(s - 1.0) > 0.02 else getattr(self, "small_font", self.font)

        for name, rect in hitboxes.items():
            if not isinstance(rect, pygame.Rect) or rect.width <= 0 or rect.height <= 0:
                continue
            is_hovered = mpos is not None and rect.collidepoint(mpos)
            fill_col = (255, 190, 40, 50) if is_hovered else (0, 190, 255, 30)
            border_col = (255, 215, 60, 240) if is_hovered else (0, 220, 255, 220)
            draw_r = scale_rect(rect, s)
            lw = max(2, round(2 * s))

            mask = getattr(rect, "mask", None)
            border_radius = getattr(rect, "border_radius", 0)

            if mask is not None:
                mask_surf = mask.to_surface(setcolor=fill_col, unsetcolor=(0, 0, 0, 0))
                if mask_surf.get_size() != draw_r.size:
                    mask_surf = pygame.transform.smoothscale(mask_surf, draw_r.size)
                overlay.blit(mask_surf, draw_r.topleft)
                outline = mask.outline()
                if len(outline) > 2:
                    mw, mh = mask.get_size()
                    sx_m = draw_r.w / max(1, mw)
                    sy_m = draw_r.h / max(1, mh)
                    outline_pts = [(round(draw_r.left + p[0] * sx_m), round(draw_r.top + p[1] * sy_m)) for p in outline]
                    pygame.draw.lines(overlay, border_col, True, outline_pts, lw)
            elif border_radius > 0:
                pygame.draw.rect(overlay, fill_col, draw_r, border_radius=round(border_radius * s))
                pygame.draw.rect(overlay, border_col, draw_r, lw, border_radius=round(border_radius * s))
            else:
                pygame.draw.rect(overlay, fill_col, draw_r)
                pygame.draw.rect(overlay, border_col, draw_r, lw)

            tag = f"[{name}: {rect.width}x{rect.height}]" + (" ★" if is_hovered else "")
            tag_surf = tag_font.render(tag, True, (255, 240, 180) if is_hovered else (200, 240, 255))

            if tag_surf.get_width() > draw_r.width and draw_r.width > round(20 * s):
                scale_f = min(1.0, max(0.55, (draw_r.width + round(6 * s)) / tag_surf.get_width()))
                if scale_f < 0.95:
                    tag_surf = pygame.transform.smoothscale(
                        tag_surf, (round(tag_surf.get_width() * scale_f), round(tag_surf.get_height() * scale_f))
                    )

            th = tag_surf.get_height()
            if draw_r.top >= th + round(4 * s):
                ty = draw_r.top - th - round(2 * s)
            elif draw_r.bottom + th + round(4 * s) <= surface.get_height():
                ty = draw_r.bottom + round(2 * s)
            else:
                ty = draw_r.top + round(2 * s)
            tx = max(2, min(surface.get_width() - tag_surf.get_width() - 4, draw_r.left))

            bg_tag = pygame.Rect(tx, ty, tag_surf.get_width() + round(4 * s), tag_surf.get_height() + round(2 * s))
            pygame.draw.rect(overlay, (12, 16, 24, 230), bg_tag, border_radius=max(2, round(3 * s)))
            pygame.draw.rect(overlay, border_col, bg_tag, 1, border_radius=max(2, round(3 * s)))
            overlay.blit(tag_surf, (tx + round(2 * s), ty + round(1 * s)))

        surface.blit(overlay, (0, 0))

    def resolve_player_attack(self):
        p = self.player
        if not p.attack_active:
            return
        if p.visual and p.visual.available and not p.visual.one_shot:
            p.attack_active = False
            return
        if (not p.visual or not p.visual.available) and p.attack_timer <= 0:
            p.attack_active = False
            return
        boxes = self.current_player_attack_boxes(p)

        if not boxes:
            return
        if p.last_attack_kind == "normal":
            skill_type = ATTACK_SKILL_TYPES[f"normal{p.combo}"]
            action = f"攻击{p.combo}"
        else:
            skill_type = ATTACK_SKILL_TYPES.get(p.last_attack_kind, "a1")
            action = {"run": "跑攻", "up": "上挑", "down": "下斩", "air": "攻击1"}.get(
                p.last_attack_kind, SKILL_ACTIONS.get(p.last_attack_kind, "攻击1")
            )
        skill = SWORDSMAN_SKILLS.get(skill_type, {})
        multiplier = numeric_value(skill.get("values", {}).get("数值1", "0.8"), 0.8)
        action_rows = SWORDSMAN_FRAME_DATA.get(action, {})
        relative_frame = 1
        if p.visual and action in p.visual.actions:
            action_start, _action_end = p.visual.actions[action]
            relative_frame = max(1, p.visual.frame - action_start + 1)
        is_skill = p.last_attack_kind in SKILL_ACTIONS
        hit_count = max(1, int(numeric_value(skill.get("values", {}).get("次数", 1), 1)))
        hit_group = (
            p.visual.hit_group_at(action, relative_frame, hit_count)
            if is_skill and p.visual and p.visual.available
            else None
        )
        active_rows = [frame for frame in action_rows if frame <= relative_frame]
        frame_data = action_rows[max(active_rows)] if active_rows else action_rows.get(1, {})
        frame_damage = frame_data.get("damage", {})
        hit_power = numeric_value(frame_damage.get("hp", 1))
        if hit_power <= 0:
            return
        attack_power = getattr(p, "attack_power", 17 + (p.level - 1) * 3)
        damage = round(attack_power * multiplier * hit_power)
        skill_values = skill.get("values", {})
        bonus_hardstun = int(numeric_value(skill_values.get("硬直", 0)))
        bonus_knockback = int(numeric_value(skill_values.get("震退", 0)))
        bonus_launch = int(numeric_value(skill_values.get("挑高", 0)))
        bonus_duration = int(numeric_value(skill_values.get("持续", 0)))
        raw_hardstun = frame_data.get("hardstun")
        if raw_hardstun is None or int(numeric_value(raw_hardstun, 0)) <= 0:
            fallback_hardstun = FALLBACK_ATTACK_HITSTUN_FRAMES.get(p.last_attack_kind, 10)
            attacker_hardstun = fallback_hardstun + bonus_hardstun
        else:
            attacker_hardstun = int(raw_hardstun) + bonus_hardstun
        if attacker_hardstun <= 0:
            attacker_hardstun = 120
        did_connect = False
        for enemy in self.enemies:
            if is_skill and p.visual and p.visual.available:
                hit_groups = p.skill_hit_targets.setdefault(enemy, set())
                can_hit = hit_group is not None and hit_group not in hit_groups
            else:
                can_hit = enemy not in p.attack_targets
            if can_hit and any(box.colliderect(enemy.hitbox()) for box in boxes):
                # Enemy.as performs the tutorial restriction inside HpXX().
                # HitXX still records the target after that call, so a
                # rejected operation is consumed for the current attack and
                # cannot repeatedly emit the same hint every frame.
                tutorial_allowed = self._tutorial_damage_allowed(enemy, p.last_attack_kind)
                if not tutorial_allowed:
                    self._consume_player_attack_target(
                        p,
                        enemy,
                        is_skill=is_skill,
                        hit_group=hit_group,
                    )
                    self._show_tutorial_damage_hint(enemy)
                    continue
                stun_frames = max(
                    0,
                    attacker_hardstun - enemy.stun_resistance_frames,
                )
                stun_duration = stun_frames / enemy.logic_fps
                launch_val = int(numeric_value(frame_damage.get("launch", 0))) + bonus_launch
                duration_val = int(numeric_value(frame_damage.get("duration", 0))) + bonus_duration
                knockback_val = int(numeric_value(frame_damage.get("knockback", 0))) + bonus_knockback
                if p.last_attack_kind == "skill2":
                    if relative_frame <= 7 and not enemy.airborne:
                        launch_val = 160
                        duration_val = 1
                    elif relative_frame >= 35:
                        launch_val = -300
                        if hasattr(self, "trigger_screen_shake"):
                            self.trigger_screen_shake(0.2, 8)
                        else:
                            self.shake_timer = 0.2
                    else:
                        launch_val = 0
                hit_damage = enemy_received_damage(damage, enemy, hit_count,
                                                   getattr(p, "magic_attack", 0))
                enemy.take_hit(
                    hit_damage,
                    p.rect.centerx,
                    launch_speed=launch_val,
                    stun_duration=stun_duration,
                    knockback=knockback_val,
                    motion_duration=duration_val,
                    attacker_facing=p.facing,
                )
                # Enemy.as calls NewMC.Open at this.y + random(-50, 50) - 50.
                # The migrated monster root maps to rect.bottom, while
                # DamagePopup supplies the same +/-50 random spread.
                root_y = enemy.rect.bottom
                popup_y = root_y - 50
                self.add_damage_popup(
                    hit_damage,
                    enemy.rect.centerx,
                    popup_y,
                    critical=(p.last_attack_kind in ("skill3", "skill4")),
                )
                self.add_hit_burst(
                    enemy.rect.centerx,
                    root_y,
                    heavy=(p.last_attack_kind in ("skill2", "skill4")),
                )
                self.stage_total_damage = getattr(self, "stage_total_damage", 0) + max(0, int(hit_damage))
                self.combo_count = getattr(self, "combo_count", 0) + 1
                self.stage_max_combo = max(
                    getattr(self, "stage_max_combo", 0),
                    self.combo_count,
                    int(getattr(p, "combo", 0)),
                )
                did_connect = True
                if is_skill and p.visual and p.visual.available:
                    hit_groups.add(hit_group)
                else:
                    p.attack_targets.add(enemy)
        if did_connect and hasattr(self, "sound_manager"):
            self.sound_manager.play("hit")

    @staticmethod
    def _tutorial_damage_allowed(enemy, attack_kind):
        """Return whether an attack may damage a tutorial dummy.

        The original checks the enemy's XML ID (9001-9004), then compares the
        player's current skin label.  ``last_attack_kind`` is the equivalent
        label-independent representation in the Python port.
        """
        allowed = TUTORIAL_DAMAGE_ATTACKS.get(getattr(enemy, "monster_id", None))
        return allowed is None or attack_kind in allowed

    @staticmethod
    def _consume_player_attack_target(player, enemy, *, is_skill, hit_group):
        """Mirror HitXX.objArr bookkeeping for a rejected tutorial hit."""
        if is_skill and getattr(player, "visual", None) and player.visual.available:
            if hit_group is not None:
                player.skill_hit_targets.setdefault(enemy, set()).add(hit_group)
        else:
            player.attack_targets.add(enemy)

    def _show_tutorial_damage_hint(self, enemy):
        hint = TUTORIAL_DAMAGE_HINTS.get(getattr(enemy, "monster_id", None))
        if not hint:
            return
        # Preserve the source dummy's required attack hint as plain NewMC text.
        self.wave_banner_text = hint
        self.wave_banner_timer = max(float(getattr(self, "wave_banner_timer", 0.0)), 1.2)
        self._show_hud_toast(hint, 1.2)

    def _record_volcano_hits(self, damage_events):
        for damage in damage_events:
            self.add_damage_popup(damage, self.player.rect.centerx,
                                  self.player.rect.bottom, player_hit=True)
            self.add_hit_burst(self.player.rect.centerx, self.player.rect.bottom)
            self.stage_hits_taken = getattr(self, "stage_hits_taken", 0) + 1
            self.combo_count = 0

    def resolve_enemy_attacks(self):
        if self.player.hp <= 0:
            return
        player_hitbox = self.player.hitbox()
        for enemy in self.enemies:
            samples = list(getattr(enemy, "attack_samples", ()))
            if not samples:
                # Retain direct frame inspection for callers that set an
                # animation frame manually. The same instance ledger prevents
                # render-only updates from repeating a source-frame contact.
                hitbox = enemy.attack_hitbox()
                if hitbox is not None and not enemy.attack_did_hit:
                    samples.append({
                        "hitbox": hitbox,
                        "instance_key": getattr(enemy, "_attack_hit_instance", None),
                        "damage": enemy.attack_damage,
                        "source_x": enemy.rect.centerx,
                        "facing": enemy.facing,
                        "effect": enemy.current_attack_effect() if getattr(enemy, "attacks_data", ()) else None,
                    })
            for sample in samples:
                if self.player.hp <= 0:
                    return
                if not sample["hitbox"].colliderect(player_hitbox):
                    continue
                instance = sample.get("instance_key")
                if instance is not None and hasattr(enemy, "consume_attack_hit"):
                    if not enemy.consume_attack_hit(instance, self.player):
                        continue
                elif enemy.attack_did_hit:
                    continue
                else:
                    enemy.attack_did_hit = True
                magic_attack = float(getattr(enemy, "magic_attack", 0) or 0)
                damage = apply_enemy_hit(
                    self.player, sample["damage"], sample["source_x"],
                    effect=sample["effect"], facing=sample["facing"],
                    magic_attack=magic_attack,
                )
                if damage:
                    self._record_volcano_hits((damage,))

    def draw_background(self, camera):
        s = getattr(self, "render_scale", 1.0)
        lvl = getattr(self, "current_level", 1)
        sub_map = self.get_active_sub_map(lvl)
        if lvl == 7:
            info = VOLCANO_MAPS.get(str(sub_map), {})
            if info.get("parallax") and info.get("scenery"):
                self.screen.fill((0, 0, 0))
                self._draw_volcano_layer(info["parallax"], camera * 0.5)
                self._draw_volcano_layer(info["scenery"], camera)
                return
        bg = getattr(self, "submap_surfaces", {}).get((lvl, sub_map))
        if bg is None:
            bg = getattr(self, "bg_surfaces", {}).get(lvl)
        if bg is not None:
            if s == 1.0:
                x = 0
                w_target = max(WIDTH, self.get_world_width())
                bw = max(1, bg.get_width())
                while x < w_target:
                    self.screen.blit(bg, (round(x - camera), 0))
                    x += bw
            else:
                scaled_bg = scale_surface_cached(
                    bg,
                    (max(1, math.ceil(bg.get_width() * s)), max(1, math.ceil(bg.get_height() * s))),
                    sharpen=0.40,
                )
                x = 0.0
                w_target = max(WIDTH, self.get_world_width()) * s
                bw = max(1, scaled_bg.get_width())
                while x < w_target:
                    self.screen.blit(scaled_bg, (round(x - camera * s), 0))
                    x += bw
        else:
            sky_col = SKY if lvl == 1 else (42, 18, 16)
            self.screen.fill(sky_col)
            for i in range(7):
                x = (i * 190 - int(camera * 0.22)) % (WIDTH + 220) - 110
                hill_col = (29, 43, 72) if lvl == 1 else (65, 28, 25)
                pygame.draw.circle(self.screen, hill_col, scale_point((x, 170 + (i % 3) * 22), s), round(100 * s))
            for i in range(-1, 20):
                x = i * 150 - int(camera * 0.45) % 150
                poly_col = (37, 55, 78) if lvl == 1 else (80, 35, 30)
                pygame.draw.polygon(
                    self.screen,
                    poly_col,
                    [scale_point((x, GROUND_Y), s), scale_point((x + 95, 280), s), scale_point((x + 180, GROUND_Y), s)],
                )
            g_col = (37, 42, 55) if lvl == 1 else (45, 25, 22)
            pygame.draw.rect(self.screen, g_col, scale_rect((0, GROUND_Y, WIDTH, HEIGHT - GROUND_Y), s))
            top_line_col = (75, 113, 79) if lvl == 1 else (180, 70, 40)
            pygame.draw.rect(self.screen, top_line_col, scale_rect((0, GROUND_Y, WIDTH, 9), s))
            for x in range(-int(camera) % 56, WIDTH, 56):
                pygame.draw.line(
                    self.screen,
                    (g_col[0] + 12, g_col[1] + 12, g_col[2] + 12),
                    scale_point((x, GROUND_Y + 20), s),
                    scale_point((x - 24, HEIGHT), s),
                    max(2, round(2 * s)),
                )

    def _draw_volcano_layer(self, asset, camera):
        cache = getattr(self, "_volcano_layers", {})
        if asset not in cache:
            cache[asset] = pygame.image.load(str(ROOT / "python_assets" / asset)).convert_alpha()
            self._volcano_layers = cache
        surface = cache[asset]
        scale = getattr(self, "render_scale", 1.0)
        if scale != 1.0:
            surface = scale_surface_cached(surface, (math.ceil(surface.get_width() * scale),
                                                    math.ceil(surface.get_height() * scale)), sharpen=0.0)
        self.screen.blit(surface, (round(-camera * scale), 0))

    def draw_platforms(self, camera):
        s = getattr(self, "render_scale", 1.0)
        lvl = getattr(self, "current_level", 1)
        if lvl == 7:
            # The source map art already contains the volcanic rock shelves.
            return
        for plat in self.get_stage_platforms():
            if not plat.is_one_way:
                continue
            rx = round(plat.rect.x - camera)
            ry = plat.rect.y
            rw = plat.rect.width
            rh = plat.rect.height
            if -250 < rx < WIDTH + 100:
                sh_r = scale_rect((rx - 10, ry + rh - 4, rw + 20, 16), s)
                sh_surf = pygame.Surface(sh_r.size, pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (10, 12, 18, 90), sh_surf.get_rect())
                self.screen.blit(sh_surf, sh_r.topleft)

                if lvl == 1:
                    slab_col = (42, 50, 58)
                    edge_col = (72, 135, 90)
                    glow_col = (130, 220, 155)
                    brace_col = (30, 36, 44)
                elif lvl == 2:
                    slab_col = (46, 28, 26)
                    edge_col = (185, 75, 30)
                    glow_col = (255, 170, 55)
                    brace_col = (28, 16, 16)
                else:  # 888
                    slab_col = (65, 54, 44)
                    edge_col = (145, 115, 78)
                    glow_col = (205, 180, 135)
                    brace_col = (42, 34, 28)

                p1_x = rx + max(12, rw // 6)
                p2_x = rx + min(rw - 24, rw * 5 // 6 - 12)
                pygame.draw.polygon(
                    self.screen,
                    brace_col,
                    [scale_point((p1_x, ry + rh), s), scale_point((p1_x + 6, ry + rh + 12), s), scale_point((p1_x + 12, ry + rh), s)],
                )
                pygame.draw.polygon(
                    self.screen,
                    brace_col,
                    [scale_point((p2_x, ry + rh), s), scale_point((p2_x + 6, ry + rh + 12), s), scale_point((p2_x + 12, ry + rh), s)],
                )

                plat_rect = scale_rect((rx, ry, rw, rh), s)
                pygame.draw.rect(self.screen, slab_col, plat_rect, border_radius=round(4 * s))
                pygame.draw.line(
                    self.screen,
                    (max(0, slab_col[0] - 10), max(0, slab_col[1] - 10), max(0, slab_col[2] - 10)),
                    scale_point((rx + 2, ry + rh - 1), s),
                    scale_point((rx + rw - 3, ry + rh - 1), s),
                    max(2, round(2 * s)),
                )
                pygame.draw.line(
                    self.screen,
                    edge_col,
                    scale_point((rx + 2, ry + 1), s),
                    scale_point((rx + rw - 3, ry + 1), s),
                    max(2, round(3 * s)),
                )
                pygame.draw.line(
                    self.screen,
                    glow_col,
                    scale_point((rx + 6, ry), s),
                    scale_point((rx + rw - 7, ry), s),
                    max(1, round(s)),
                )

    def draw_player(self, p, camera):
        s = getattr(self, "render_scale", 1.0)
        render_x, render_y = p.render_position()
        center_x = render_x + p.rect.width / 2
        bottom_y = render_y + p.rect.height
        facing = getattr(p, "attack_facing", p.facing) if p.attack_active else p.facing
        platforms = self.get_stage_platforms()
        if p.visual and hasattr(p.visual, "shadow_metrics"):
            off_x, shadow_base_w = p.visual.shadow_metrics(facing)
        else:
            off_x, shadow_base_w = (0.0, 44)
        draw_ground_shadow(
            self.screen,
            center_x + off_x,
            bottom_y,
            platforms,
            shadow_base_w,
            11,
            camera,
            current_platform=getattr(p, "current_platform", None),
            render_scale=s,
        )

        if p.visual and p.visual.draw(self.screen, center_x - camera, bottom_y, facing, render_scale=s):
            p.effects.draw(self.screen, camera, s)
            return
        x = round(render_x - camera)
        y = round(render_y)
        if p.invincible > 0 and int(p.invincible * 18) % 2 == 0:
            p.effects.draw(self.screen, camera, s)
            return
        pygame.draw.rect(self.screen, (48, 75, 151), scale_rect((x + 5, y + 27, 32, 37), s), border_radius=round(8 * s))
        pygame.draw.polygon(
            self.screen,
            (184, 207, 255),
            [scale_point((x + 9, y + 26), s), scale_point((x + 22, y + 6), s), scale_point((x + 35, y + 26), s)],
        )
        pygame.draw.circle(self.screen, (238, 203, 162), scale_point((x + 22, y + 17), s), round(12 * s))
        eye_x = x + (27 if p.facing > 0 else 17)
        pygame.draw.circle(self.screen, (28, 35, 53), scale_point((eye_x, y + 17), s), max(2, round(2 * s)))
        pygame.draw.rect(self.screen, (38, 45, 70), scale_rect((x + 6, y + 61, 12, 15), s), border_radius=round(4 * s))
        pygame.draw.rect(self.screen, (38, 45, 70), scale_rect((x + 24, y + 61, 12, 15), s), border_radius=round(4 * s))
        if p.attack_timer > 0:
            box = p.attack_box(run_attack=p.run_attack_timer > 0)
            sx = box.x - camera
            pygame.draw.arc(
                self.screen,
                (244, 222, 137),
                scale_rect((sx, box.y - 5, box.width, box.height + 10), s),
                0.2,
                2.9,
                max(3, round(5 * s)),
            )
        p.effects.draw(self.screen, camera, s)

    def _ensure_ui_systems(self):
        """Lazily initialize HUD/Bag subsystems so Game.__new__ in tests works safely."""
        if not hasattr(self, 'system_menu'):
            self.system_menu = OriginalSystemMenu()
        if not hasattr(self, "world_loot"):
            self.world_loot = WorldLoot()
        if not hasattr(self, "inventory"):
            self.inventory = InventoryState()
        if not hasattr(self, "hud"):
            self.hud = OriginalHUD()
        if not hasattr(self, "bag_modal"):
            self.bag_modal = InventoryBagModal()
        if not hasattr(self, "hud_hitboxes"):
            self.hud_hitboxes = {}
        if not hasattr(self, "_hud_toast_msg"):
            self._hud_toast_msg = ""
        if not hasattr(self, "_hud_toast_timer"):
            self._hud_toast_timer = 0.0
        if not hasattr(self, "_weapon_switch_cooldown"):
            self._weapon_switch_cooldown = 0.0
        if not hasattr(self, "_last_dt"):
            self._last_dt = 1.0 / FPS
        lobby = getattr(self, "lobby", None)
        if lobby is not None:
            self.inventory.sync_from_lobby(lobby)
        self.inventory.kill_count = int(getattr(self, "total_kills", 0))
        if getattr(self, 'player', None) is not None:
            self.player.key_bindings = self.system_menu.bindings

    def _hud_font_map(self):
        press = getattr(self, '_pointer_press', None)
        self.hud.pressed_dock = press[2] if press and len(press) == 3 and press[1] == 'hud' else None
        small = getattr(self, "font", None)
        mid = getattr(self, "ui_font", small)
        big = getattr(self, "big_font", mid or small)
        return {11: small, 12: small, 13: small, 14: mid, 16: mid, 18: big}

    def _show_hud_toast(self, message: str, duration: float = 2.0):
        self._ensure_ui_systems()
        current_state = getattr(self, "game_state", "PLAYING")
        if current_state == "LOBBY" and hasattr(self, "lobby") and self.lobby:
            self.lobby.show_toast(message, duration)
        else:
            self._hud_toast_msg = message
            self._hud_toast_timer = duration

    def _set_bag_open(self, is_open: bool):
        self._ensure_ui_systems()
        self.bag_modal.is_open = bool(is_open)
        self.bag_modal.context_menu = None
        self.bag_modal.selected_item_id = None
        if is_open:
            self.system_menu.close()
            if getattr(self, "player", None):
                self.player.clear_input()
            self.inventory.equipment.compact_bag()
            self.inventory.apply_equipment(getattr(self, "player", None))

    def toggle_bag(self):
        self._ensure_ui_systems()
        self._set_bag_open(not self.bag_modal.is_open)
        if self.bag_modal.is_open and hasattr(self, "lobby") and self.lobby:
            if getattr(self.lobby, "active_modal", None) is not None:
                self.lobby.active_modal = None

    def _switch_equipped_weapon(self):
        self._ensure_ui_systems()
        # Player.as switches immediately, then rejects another shortcut for
        # six animation ticks. This is an input cooldown, never a blocking wait.
        if self._weapon_switch_cooldown > 1e-9:
            return False
        self._weapon_switch_cooldown = 6.0 / ANIMATION_FPS
        item_id = self.inventory.switch_weapon(getattr(self, "player", None))
        self.current_weapon_hand = int(self.inventory.equipment.active_weapon_slot == 5)
        return True

    def _toggle_equipped_fashion(self):
        self._ensure_ui_systems()
        equipment = self.inventory.equipment
        player = getattr(self, "player", None)
        if equipment.equipped_slots["fashion"] is not None:
            result = self.inventory.equipment_action("unequip", "fashion", player)
        else:
            index = next((i for i, item_id in enumerate(equipment.bag_slots)
                          if item_id is not None and equipment.definitions[item_id].slot == "fashion"), None)
            if index is None:
                self._show_hud_toast("背包中没有可穿戴的时装")
                return
            result = self.inventory.equipment_action("equip", index, player)
        if not result.ok:
            message = "背包已满，无法卸下时装" if result.code == "bag_full" else "等级不足，无法穿戴时装"
            self._show_hud_toast(message)

    def _use_quick_item(self, slot_index: int) -> bool:
        self._ensure_ui_systems()
        player = getattr(self, "player", None)
        if player is None:
            return False
        lobby = getattr(self, "lobby", None)
        return self.inventory.use_quick_slot(
            slot_index, player, lobby=lobby, show_toast=self._show_hud_toast
        )

    def _trigger_skill_slot(self, slot_index: int) -> bool:
        if slot_index < 0 or slot_index >= 4:
            return False
        return self._start_player_attack(f"skill{slot_index + 1}")

    def _tick_hud_ui(self, dt: float):
        self._ensure_ui_systems()
        self.system_menu.update(dt)
        self._last_dt = dt
        self._weapon_switch_cooldown = max(0.0, self._weapon_switch_cooldown - max(0.0, dt))
        self.inventory.update(dt, getattr(self, "player", None))
        if self._hud_toast_timer > 0.0:
            self._hud_toast_timer = max(0.0, self._hud_toast_timer - dt)

    def _draw_bag_player_preview(self, surface: pygame.Surface, bottom_center: tuple[int, int]):
        p = getattr(self, "player", None)
        vis = getattr(p, "visual", None) if p else None
        if vis and getattr(vis, "available", False):
            render_scale = getattr(self, "render_scale", 1.0)
            # Loading source layers initializes clothing timelines. Do it
            # before selecting the temporary pose so the first HiDPI preview
            # cannot restore the gameplay action over the intended idle pose.
            needs_layers = abs(render_scale - 1.0) >= 0.005 or (
                not getattr(vis, "armor_visible", True) and not getattr(vis, "costume_index", 0)
            )
            if getattr(vis, "use_cache", False) and needs_layers:
                vis._ensure_original_layers()
            saved = {name: getattr(vis, name) for name in (
                "action", "desired_action", "frame", "armor_action", "armor_frame",
                "loop", "one_shot", "accumulator",
            ) if hasattr(vis, name)}
            try:
                if "站" in vis.actions:
                    vis.action = "站"
                    vis.frame = vis.actions["站"][0]
                    vis.desired_action = "站"
                    vis.loop = True
                    vis.one_shot = False
                    vis.accumulator = 0.0
                    if "站" in getattr(vis, "armor_actions", {}):
                        vis.armor_action = "站"
                        vis.armor_frame = vis.armor_actions["站"][0]
                vis.draw(surface, bottom_center[0], bottom_center[1], facing=1, render_scale=render_scale)
            finally:
                for name, value in saved.items():
                    setattr(vis, name, value)

    def _draw_hud_toast(self):
        if getattr(self, "_hud_toast_timer", 0.0) <= 0.0 or not getattr(self, "_hud_toast_msg", ""):
            return
        s = getattr(self, "render_scale", 1.0)
        font = self._sfont(24)
        if font is None:
            return
        _safe_crisp_text(self.screen, self._hud_toast_msg, font,
                         (round(480 * s), round(400 * s)), (255, 232, 165), centered=True)

    def _handle_town_hud_pointer(self, pos: tuple[int, int] | None, *, down: bool) -> bool:
        """Honor town SimpleButton down/click events without a second release click."""
        lobby = getattr(self, "lobby", None)
        if lobby is None:
            return False
        interface = lobby.town_interface
        if down:
            self._town_hud_press = None
            if (pos is None or self.game_state != "LOBBY" or lobby.active_modal is not None
                    or self.bag_modal.is_open):
                return False
            pressed = interface.pointer_down(pos)
            self._town_hud_press = pressed
            # Play_Interface: goGame_btn and CW_mc listen for MOUSE_DOWN;
            # the bag, system and shop buttons listen for CLICK.
            if pressed == "btn_map_select":
                lobby.open_map()
            elif pressed == "dock_pet":
                lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
            return pressed is not None

        pressed = getattr(self, "_town_hud_press", None)
        self._town_hud_press = None
        interface.pointer_up()
        if pressed is None:
            return False
        if pressed in ("btn_map_select", "dock_pet"):
            return True
        if (pos is not None and self.game_state == "LOBBY" and lobby.active_modal is None
                and not self.bag_modal.is_open and interface.buttons[pressed].collidepoint(pos)):
            result = lobby.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
            if result == "toggle_bag":
                self.toggle_bag()
            elif result == "pause_menu":
                self._toggle_system_menu()
        return True

    def _handle_hud_and_bag_click(self, pos: tuple[int, int], button: int) -> bool:
        self._ensure_ui_systems()
        current_state = getattr(self, "game_state", "PLAYING")
        if current_state not in ("LOBBY", "PLAYING"):
            return False
        lobby = getattr(self, "lobby", None)

        if self.bag_modal.is_open:
            action = self.bag_modal.handle_click(
                pos,
                button,
                getattr(self, "player", None),
                self.inventory,
                self.hud_hitboxes,
                lobby=lobby,
                show_toast=self._show_hud_toast,
            )
            if not self.bag_modal.is_open:
                self._set_bag_open(False)
            return action is not None or True

        if button != 1 or current_state != "PLAYING":
            return False

        if self.hud_hitboxes.get("dock_bag") and self.hud_hitboxes["dock_bag"].collidepoint(pos):
            self.toggle_bag()
            return True
        if self.hud_hitboxes.get("dock_sys") and self.hud_hitboxes["dock_sys"].collidepoint(pos):
            self._toggle_system_menu()
            return True
        if self.hud_hitboxes.get("dock_pet") and self.hud_hitboxes["dock_pet"].collidepoint(pos):
            self._show_hud_toast("宠物伙伴可在城镇休息区中查看")
            return True
        if self.hud_hitboxes.get("dock_shop") and self.hud_hitboxes["dock_shop"].collidepoint(pos):
            self._show_hud_toast("返回城镇找妮蒂亚 / 装备商人可购买补给与神兵")
            return True
        for i in range(3):
            r = self.hud_hitboxes.get(f"hud_item_{i}")
            if r and r.collidepoint(pos):
                self._use_quick_item(i)
                return True
        for i in range(4):
            r = self.hud_hitboxes.get(f"hud_skill_{i}")
            if r and r.collidepoint(pos):
                self._trigger_skill_slot(i)
                return True
        return False

    def draw(self, *, present=True):
        s = getattr(self, "render_scale", 1.0)
        f20 = self._sfont(20)
        f24 = self._sfont(24)
        f44 = self._sfont(44)
        mpos = self._logical_mouse_pos()
        current_state = getattr(self, "game_state", "PLAYING")
        if current_state == "START_SCREEN" and hasattr(self, "start_screen"):
            self.start_screen.set_render_scale(s)
            canvas = self.start_screen.draw()
            if self.show_hitboxes:
                self.draw_ui_hitboxes_overlay(canvas, self.start_screen.hitboxes, self.mouse_stage_pos)
            self._render_stage_canvas(canvas, present=present)
            return
        if current_state == "OPENING" and getattr(self, "opening_cutscene", None):
            self.opening_cutscene.set_render_scale(s)
            canvas = self.opening_cutscene.draw(self.mouse_stage_pos)
            if self.show_hitboxes:
                self.draw_ui_hitboxes_overlay(canvas, self.opening_cutscene.hitboxes, self.mouse_stage_pos)
            self._render_stage_canvas(canvas, present=present)
            return
        if current_state == "WEAPON_SELECT" and getattr(self, "weapon_screen", None):
            self.weapon_screen.set_render_scale(s)
            canvas = self.weapon_screen.draw(self.mouse_stage_pos)
            if self.show_hitboxes:
                self.draw_ui_hitboxes_overlay(canvas, self.weapon_screen.hitboxes, self.mouse_stage_pos)
            self._render_stage_canvas(canvas, present=present)
            return
        if (current_state == "LOBBY" or (current_state == "PAUSED" and
                getattr(self, "_pause_return_state", "PLAYING") == "LOBBY")) and hasattr(self, "lobby"):
            self._ensure_ui_systems()
            self.lobby.draw(
                self.screen,
                draw_player_fn=lambda cam: self.draw_player(self.player, cam),
                render_scale=s,
            )
            if current_state == "PAUSED":
                self._draw_pause_menu()
                if self.show_hitboxes:
                    self.draw_ui_hitboxes_overlay(self.screen, self.menu_hitboxes, mpos)
                if present:
                    self._present()
                return
            if self.bag_modal.is_open:
                self.bag_modal.draw(
                    self.screen,
                    getattr(self, "player", None),
                    self.inventory,
                    self.hud_hitboxes,
                    self._hud_font_map(),
                    mpos,
                    preview_draw_fn=self._draw_bag_player_preview,
                    ui_scale=s,
                )
            if self.show_hitboxes:
                overlay_boxes = dict(self.lobby.hitboxes)
                if self.bag_modal.is_open:
                    overlay_boxes.update(self.hud_hitboxes)
                self.draw_ui_hitboxes_overlay(self.screen, overlay_boxes, mpos)
            self.system_menu.draw(self.screen, mpos, s)
            if present:
                self._present()
            return

        self.menu_hitboxes.clear()

        p = self.player
        w_width = self.get_world_width()
        render_x, _render_y = p.render_position()
        camera = clamp(render_x + p.rect.width / 2 - WIDTH // 2, 0, w_width - WIDTH)
        self.draw_background(camera)
        self.draw_platforms(camera)
        platforms = self.get_stage_platforms()

        if (
            (getattr(self, "door_active", False) or getattr(self, "tutorial_door_active", False))
            and getattr(self, "door_frames", None)
        ):
            door_img = self.door_frames[self.door_frame_index % len(self.door_frames)]
            lvl_cur = getattr(self, "current_level", 1)
            door_name, (door_x, _door_pos_y) = self.get_current_door_info()
            door_bottom = (
                444
                if lvl_cur == 888
                else self.get_stage_surface_y(door_x, lvl_cur)
            )
            door_y = round(door_bottom - door_img.get_height())
            screen_door_x = round(door_x - camera - door_img.get_width() // 2)
            if -200 < screen_door_x < WIDTH + 200:
                phys_door = scale_rect((screen_door_x, door_y, door_img.get_width(), door_img.get_height()), s)
                glow_val = int(128 + 100 * math.sin(pygame.time.get_ticks() / 250.0))
                pad_g = round(20 * s)
                glow_surf = pygame.Surface((phys_door.w + pad_g * 2, phys_door.h + pad_g * 2), pygame.SRCALPHA)
                glow_col = (100, 255, 180) if door_name != "继续" else (100, 200, 255)
                pygame.draw.ellipse(
                    glow_surf,
                    (*glow_col, max(0, min(255, glow_val // 3))),
                    glow_surf.get_rect(),
                )
                self.screen.blit(glow_surf, (phys_door.x - pad_g, phys_door.y - pad_g))
                self.screen.blit(scale_surface_cached(door_img, phys_door.size), phys_door.topleft)

        for enemy in self.enemies:
            if getattr(enemy, "is_removed", False) or not getattr(enemy, "visible", True):
                continue
            x, y = round(enemy.rect.x - camera), enemy.rect.y
            dummy_id = None
            if enemy.name.startswith("教学怪"):
                for did in (1, 2, 3, 4):
                    if str(did) in enemy.name:
                        dummy_id = did
                        break

            anim_surf = None
            anim_flip_x = False
            if hasattr(enemy, "visual") and enemy.visual:
                anim_surf = enemy.visual.get_surface(enemy.facing)
            elif dummy_id and dummy_id in getattr(self, "dummy_frames", {}):
                anim_surf = self.dummy_frames[dummy_id]
                anim_flip_x = enemy.facing > 0

            is_cyclops2 = "独眼怪2" in enemy.name
            is_cyclops = "独眼怪" in enemy.name
            is_umbrella = "雨伞" in enemy.name
            hover_y = math.sin(pygame.time.get_ticks() * 0.006) * 3 if is_umbrella else 0.0

            if anim_surf is not None:
                shadow_w = max(38, enemy.w + (14 if enemy.kind == 2 else 8))
                shadow_h = 13 if enemy.kind == 2 else 11
                shadow_bottom = enemy.rect.bottom
            elif enemy.kind == 2:
                shadow_w = enemy.w + 16
                shadow_h = 13
                shadow_bottom = enemy.rect.bottom
            elif is_umbrella:
                shadow_w = max(36, enemy.w + 6)
                shadow_h = 10
                shadow_bottom = enemy.rect.bottom - (10 - hover_y)
            else:
                shadow_w = max(36, enemy.w + 8)
                shadow_h = 11
                shadow_bottom = enemy.rect.bottom

            draw_ground_shadow(
                self.screen,
                enemy.rect.centerx,
                shadow_bottom,
                platforms,
                shadow_w,
                shadow_h,
                camera,
                current_platform=getattr(enemy, "current_platform", None),
                render_scale=s,
            )

            if anim_surf is not None:
                dw, dh = anim_surf.get_size()
                if hasattr(enemy, "visual") and enemy.visual and hasattr(enemy.visual, "get_draw_offset"):
                    off_x, off_y = enemy.visual.get_draw_offset(enemy.facing, (dw, dh))
                    dx = round(enemy.rect.centerx - camera + off_x)
                    dy = round(enemy.rect.bottom + off_y)
                else:
                    dx = round(enemy.rect.centerx - camera - dw // 2)
                    dy = round(enemy.rect.bottom - dh)
                phys_en = scale_rect((dx, dy, dw, dh), s)
                draw_en = scale_surface_cached(anim_surf, phys_en.size, flip_x=anim_flip_x)
                self.screen.blit(draw_en, phys_en.topleft)

                if enemy.flash > 0:
                    self.screen.blit(enemy_flash_surface(draw_en), phys_en.topleft,
                                     special_flags=pygame.BLEND_RGBA_ADD)

                if not getattr(enemy, "is_dead", False):
                    self._ensure_ui_systems()
                    hp_top = max(dy, enemy.rect.top - 8)
                    self.hud.draw_enemy_hp(self.screen, enemy, camera, hp_top, f20, render_scale=s)
            elif enemy.kind == 2:
                boss_portrait = getattr(self, "boss2_portrait", None)
                if boss_portrait is None:
                    p_path = ROOT / "python_assets" / "enemies" / "boss2_portrait.png"
                    if p_path.is_file():
                        try:
                            self.boss2_portrait = pygame.image.load(str(p_path))
                            boss_portrait = self.boss2_portrait
                        except Exception:
                            pass

                body_col = (215, 68, 68) if enemy.flash else ((175, 38, 48) if getattr(self, "current_level", 1) == 2 else (145, 48, 95))
                pygame.draw.rect(self.screen, body_col, scale_rect((x + enemy.w // 2 - 12, y + 26, 24, enemy.h - 26), s), border_radius=round(10 * s))
                pygame.draw.rect(self.screen, body_col, scale_rect((x + 4, y + enemy.h - 34, enemy.w - 8, 32), s), border_radius=round(14 * s))
                pygame.draw.ellipse(self.screen, (245, 180, 50), scale_rect((x + 10, y + enemy.h - 22, enemy.w - 20, 16), s))

                if boss_portrait:
                    p_surf = boss_portrait
                    px = round(x + enemy.w // 2 - p_surf.get_width() // 2)
                    py = round(y - 8)
                    phys_bp = scale_rect((px, py, p_surf.get_width(), p_surf.get_height()), s)
                    draw_bp = scale_surface_cached(p_surf, phys_bp.size, flip_x=(enemy.facing > 0))
                    self.screen.blit(draw_bp, phys_bp.topleft)
                    if enemy.flash > 0:
                        p_mask = pygame.mask.from_surface(draw_bp)
                        p_sil = p_mask.to_surface(setcolor=(255, 255, 255, 200), unsetcolor=(0, 0, 0, 0))
                        self.screen.blit(p_sil, phys_bp.topleft, special_flags=pygame.BLEND_RGBA_ADD)
                else:
                    pygame.draw.circle(self.screen, (235, 195, 150), scale_point((x + enemy.w // 2, y + 16), s), round(22 * s))
                    eye = x + enemy.w // 2 + enemy.facing * 8
                    pygame.draw.circle(self.screen, (255, 40, 40), scale_point((eye, y + 16), s), round(4 * s))

                if enemy.flash > 0:
                    pygame.draw.rect(self.screen, (255, 255, 255), scale_rect((x + 2, y + enemy.h - 36, enemy.w - 4, 36), s), max(2, round(2 * s)), border_radius=round(14 * s))

                if not getattr(enemy, "is_dead", False):
                    self._ensure_ui_systems()
                    self.hud.draw_enemy_hp(self.screen, enemy, camera, y - 4, f20, render_scale=s)
            else:
                if is_umbrella:
                    uy = y + hover_y
                    canopy_col = (225, 85, 85) if enemy.flash else (185, 42, 42)
                    pygame.draw.ellipse(self.screen, canopy_col, scale_rect((x - 2, uy + 6, enemy.w + 4, 28), s))
                    pygame.draw.arc(self.screen, (245, 195, 60), scale_rect((x - 2, uy + 6, enemy.w + 4, 28), s), 3.14159, 6.28318, max(2, round(3 * s)))
                    pygame.draw.ellipse(self.screen, (32, 18, 24), scale_rect((x + 3, uy + 20, enemy.w - 6, 22), s))
                    eye_x = x + enemy.w // 2 + enemy.facing * 4
                    eye_y = uy + 28
                    pygame.draw.circle(self.screen, (255, 230, 80), scale_point((eye_x, eye_y), s), max(2, round(4 * s)))
                    pygame.draw.circle(self.screen, (20, 10, 10), scale_point((eye_x + enemy.facing, eye_y), s), max(1, round(2 * s)))
                    for tx in (x + 8, x + enemy.w // 2, x + enemy.w - 8):
                        pygame.draw.line(self.screen, (160, 35, 35), scale_point((tx, uy + 26), s), scale_point((tx, uy + 42), s), max(2, round(2 * s)))
                elif is_cyclops or is_cyclops2:
                    if is_cyclops2:
                        body_col = (195, 78, 78) if enemy.flash else (145, 38, 38)
                        horn_col = (235, 160, 40)
                        iris_col = (255, 175, 0)
                    else:
                        body_col = (145, 88, 175) if enemy.flash else (95, 48, 125)
                        horn_col = (65, 30, 85)
                        iris_col = (220, 30, 30)

                    pygame.draw.rect(self.screen, body_col, scale_rect((x, y + 14, enemy.w, enemy.h - 14), s), border_radius=round(12 * s))
                    pygame.draw.polygon(self.screen, horn_col, [scale_point((x + 8, y + 16), s), scale_point((x + 2, y - 2), s), scale_point((x + 18, y + 14), s)])
                    pygame.draw.polygon(self.screen, horn_col, [scale_point((x + enemy.w - 8, y + 16), s), scale_point((x + enemy.w - 2, y - 2), s), scale_point((x + enemy.w - 18, y + 14), s)])
                    eye_center = (x + enemy.w // 2 + enemy.facing * 4, y + 32)
                    pygame.draw.ellipse(self.screen, (240, 240, 245), scale_rect((eye_center[0] - 12, eye_center[1] - 10, 24, 20), s))
                    pygame.draw.circle(self.screen, iris_col, scale_point(eye_center, s), round(7 * s))
                    pygame.draw.circle(self.screen, (20, 10, 10), scale_point((eye_center[0] + enemy.facing * 2, eye_center[1]), s), max(2, round(3 * s)))
                else:
                    body_col = (215, 105, 105) if enemy.flash else ((165, 65, 65) if enemy.kind == 0 else (105, 55, 125))
                    pygame.draw.rect(self.screen, body_col, scale_rect((x, y + 12, enemy.w, enemy.h - 12), s), border_radius=round(12 * s))
                    pygame.draw.circle(self.screen, (221, 190, 152), scale_point((x + enemy.w // 2, y + 13), s), round((14 if enemy.kind == 0 else 18) * s))
                    eye = x + enemy.w // 2 + enemy.facing * 5
                    pygame.draw.circle(self.screen, (255, 226, 119), scale_point((eye, y + 13), s), max(2, round(3 * s)))

                if enemy.flash > 0:
                    pygame.draw.rect(self.screen, (255, 255, 255), scale_rect((x, y + 12, enemy.w, enemy.h - 12), s), max(2, round(2 * s)), border_radius=round(12 * s))

                if not getattr(enemy, "is_dead", False):
                    self._ensure_ui_systems()
                    self.hud.draw_enemy_hp(self.screen, enemy, camera, y + 2, f20, render_scale=s)

        self.draw_player(p, camera)
        if hasattr(self, "world_loot"):
            self.world_loot.draw(self.screen, camera, s)
        if getattr(self, "volcano_projectiles", None) is not None:
            self.volcano_projectiles.draw(self.screen, camera, s)
        if getattr(self, "volcano_hazards", None) is not None:
            self.volcano_hazards.draw(self.screen, camera, s)
        for bolt in self.bolts:
            rect = bolt.rect.move(-round(camera), 0)
            pygame.draw.ellipse(self.screen, (255, 209, 105), scale_rect(rect.inflate(12, 8), s))
            pygame.draw.ellipse(self.screen, (255, 248, 205), scale_rect(rect, s))
        self.draw_hitbox_debug(camera)
        self._draw_combat_effects(camera)

        if getattr(self, "current_level", 1) == 7:
            foreground = VOLCANO_MAPS.get(str(self.get_active_sub_map()), {}).get("foreground")
            if foreground:
                self._draw_volcano_layer(foreground, camera)

        if getattr(self, "shake_timer", 0.0) > 0 and getattr(self, "shake_intensity", 0) > 0:
            shake_y = -self.shake_intensity if (int(self.shake_timer * 30) % 2 == 0) else self.shake_intensity
            self.screen.scroll(0, round(shake_y * s))

        self._ensure_ui_systems()
        lvl = getattr(self, "current_level", 1)
        self.hud.draw_battle_hud(
            self.screen,
            p,
            self.enemies,
            self.inventory,
            self.hud_hitboxes,
            self._hud_font_map(),
            dt=getattr(self, "_last_dt", 1.0 / FPS),
            mouse_pos=mpos,
            bag_open=self.bag_modal.is_open,
            ui_scale=s,
        )

        sw_phys, sh_phys = self.screen.get_size()
        if self.bag_modal.is_open:
            self.bag_modal.draw(
                self.screen,
                p,
                self.inventory,
                self.hud_hitboxes,
                self._hud_font_map(),
                mpos,
                preview_draw_fn=self._draw_bag_player_preview,
                ui_scale=s,
            )
        if current_state in ("LEVEL_CLEAR", "VICTORY"):
            if not hasattr(self, "settlement_assets") or not self.settlement_assets:
                self._load_settlement_assets()
            sa = getattr(self, "settlement_assets", {})
            win_bg = sa.get("winshow_bg")
            if win_bg is not None:
                self.screen.blit(scale_surface_cached(win_bg, (sw_phys, sh_phys), sharpen=0.25), (0, 0))
            else:
                veil = pygame.Surface((sw_phys, sh_phys), pygame.SRCALPHA)
                veil.fill((10, 15, 30, 220))
                self.screen.blit(veil, (0, 0))

            # Original WinShow.as statistics (txt_1..txt_5 + XX_txt)
            total_sec = max(0, int(round(getattr(self, "stage_elapsed_time", 0.0))))
            hrs = total_sec // 3600
            mins = (total_sec - hrs * 3600) // 60
            secs = total_sec - hrs * 3600 - mins * 60
            time_str = f"{hrs}:{mins}:{secs}"
            combo_str = str(int(getattr(self, "stage_max_combo", 0)))
            hits_str = str(int(getattr(self, "stage_hits_taken", 0)))
            dmg_str = str(int(getattr(self, "stage_total_damage", 0)))
            kp_str = str(int(getattr(self, "stage_kill_points", 0)))

            f_stat = self._sfont(28)
            stat_rows = [
                (time_str, (682, 160)),
                (combo_str, (682, 218)),
                (hits_str, (682, 280)),
                (dmg_str, (682, 342)),
                (kp_str, (721, 401)),
            ]
            for val_str, (lx, ly) in stat_rows:
                px, py = scale_point((lx, ly), s)
                sh_s = f_stat.render(val_str, True, (12, 18, 28))
                fg_s = f_stat.render(val_str, True, (255, 255, 255))
                self.screen.blit(sh_s, (px + max(1, round(2 * s)), py + max(1, round(2 * s))))
                self.screen.blit(fg_s, (px, py))

            diff_name = getattr(self, "current_difficulty", "普通")
            game_lv = {"普通": 1, "困难": 2, "英雄": 3, "炼狱": 4}.get(diff_name, 1)
            stars = "★" * game_lv
            xx_str = f"版本5.92 / 1P等级{p.level} / 关卡:{lvl} / 难度:{stars}"
            f_xx = self._sfont(14)
            xx_px, xx_py = scale_point((92, 528), s)
            xx_sh = f_xx.render(xx_str, True, (8, 16, 26))
            xx_fg = f_xx.render(xx_str, True, (115, 215, 250))
            self.screen.blit(xx_sh, (xx_px + max(1, round(s)), xx_py + max(1, round(s))))
            self.screen.blit(xx_fg, (xx_px, xx_py))

            self._settlement_button('winshow_re', pygame.Rect(505,469,177,55), mpos,
                                    ('btn_winshow_retry','btn_victory_restart'))
            self._settlement_button('winshow_back', pygame.Rect(716,473,176,51), mpos,
                                    ('btn_winshow_back', 'btn_levelclear_lobby' if current_state == 'LEVEL_CLEAR' else 'btn_victory_lobby'))

        elif current_state == "GAME_OVER":
            if not hasattr(self, "settlement_assets") or not self.settlement_assets:
                self._load_settlement_assets()
            sa = getattr(self, "settlement_assets", {})
            go_bg = sa.get("gameover_bg")
            if go_bg is not None:
                self.screen.blit(scale_surface_cached(go_bg, (sw_phys, sh_phys), sharpen=0.25), (0, 0))
            else:
                veil = pygame.Surface((sw_phys, sh_phys), pygame.SRCALPHA)
                veil.fill((20, 6, 8, 220))
                self.screen.blit(veil, (0, 0))

            self._settlement_button('gameover_re', pygame.Rect(484,469,177,60), mpos, ('btn_gameover_restart',))
            self._settlement_button('gameover_back', pygame.Rect(693,469,174,56), mpos, ('btn_gameover_lobby',))

        elif current_state == "PAUSED":
            self._draw_pause_menu()

        # Save status must remain visible above the full-screen settlement.
        self._draw_hud_toast()

        if current_state in ("PAUSED", "GAME_OVER", "VICTORY", "LEVEL_CLEAR") and self.show_hitboxes:
            self.draw_ui_hitboxes_overlay(self.screen, self.menu_hitboxes, mpos)
        elif current_state == "PLAYING" and self.show_hitboxes:
            self._ensure_ui_systems()
            self.draw_ui_hitboxes_overlay(self.screen, self.hud_hitboxes, mpos)

        if current_state == 'PLAYING':
            self.system_menu.draw(self.screen, mpos, s)
        if present:
            self._present()

    def run(self):
        running = True
        while running:
            dt = min(self.clock.tick(FPS) / 1000, 0.04)
            input_epoch = self._loading_epoch
            for event in pygame.event.get():
                if input_epoch != self._loading_epoch and event.type not in (pygame.QUIT, pygame.VIDEORESIZE):
                    continue
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.VIDEORESIZE:
                    if not getattr(self, "is_fullscreen", False):
                        self.window = pygame.display.set_mode(event.size, pygame.RESIZABLE)
                        self._sync_viewport_from_window()
                elif event.type == pygame.MOUSEMOTION:
                    stage_pos = self._map_mouse_to_stage(event.pos)
                    self.mouse_stage_pos = stage_pos
                    self.system_menu.motion(stage_pos)
                    current_state = self.game_state
                    if current_state == "START_SCREEN":
                        self.start_screen.set_mouse_position(stage_pos)
                    elif current_state == "WEAPON_SELECT" and self.weapon_screen:
                        self.weapon_screen.mouse_position = stage_pos
                    elif current_state == "LOBBY" and not (self.system_menu.key_panel_open or self.system_menu.is_open):
                        self.lobby.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=stage_pos or (-1, -1)))
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    self._handle_pointer_down(self._map_mouse_to_stage(event.pos), event.button)
                elif event.type == pygame.MOUSEBUTTONUP:
                    self._handle_pointer_up(self._map_mouse_to_stage(event.pos), event.button)
                elif event.type == pygame.KEYDOWN:
                    if self.system_menu.key_panel_open:
                        self.handle_key(event.key)
                        continue
                    if event.key == pygame.K_F9:
                        self._init_display(1.0, fullscreen=False, explicit=True)
                        continue
                    if event.key == pygame.K_F10:
                        self._init_display(self.dpi_scale, fullscreen=False, explicit=True)
                        continue
                    if event.key == pygame.K_F12:
                        self._init_display(2.0, fullscreen=False, explicit=True)
                        continue
                    if event.key == pygame.K_F11:
                        self._init_display(
                            self.default_scale,
                            fullscreen=not getattr(self, "is_fullscreen", False),
                            explicit=True,
                        )
                        continue
                    if event.key == pygame.K_F3:
                        self.show_hitboxes = not self.show_hitboxes
                        continue
                    if getattr(self, "game_state", "PLAYING") == "START_SCREEN":
                        if not getattr(event, "repeat", False):
                            action = self.start_screen.key_action(event.key)
                            if action == "quit":
                                running = False
                            else:
                                self.handle_start_action(action)
                    else:
                        if not getattr(event, "repeat", False):
                            self.handle_key(event.key)
                elif event.type == pygame.KEYUP:
                    if hasattr(self, "player") and self.player:
                        key = self.system_menu.map_event_key(event.key)
                        if key is not None:
                            self.player.key_up(key)
                elif event.type == pygame.WINDOWFOCUSLOST:
                    self._cancel_pointer()
                    if getattr(self, "player", None):
                        self.player.clear_input()
            self.update(dt)
            self.draw()
        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    Game().run()
