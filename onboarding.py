"""Onboarding flow matching the original Flash game:
1. Opening cutscene with scrolling prologue subtitles and skip button.
2. Weapon selection (SetProfession / WQ_Interface) for left and right hand weapons.
"""

import json
from pathlib import Path
from typing import Callable, Sequence
import pygame
from hidpi import get_scaled_cjk_font, scale_point, scale_rect, scale_surface_cached
from ui_hitbox import ContentHitbox

STAGE_SIZE = (940, 580)
ROOT = Path(__file__).resolve().parent
ONBOARDING_DIR = ROOT / "python_assets" / "onboarding"

SYSTEM_CJK_FONTS = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)
FONT_FALLBACK = ROOT / "python_assets" / "start_screen" / "assets" / "fonts" / "2639_黑体.ttf"


def get_cjk_font(size: int) -> pygame.font.Font:
    for path in SYSTEM_CJK_FONTS:
        if path.is_file():
            try:
                return pygame.font.Font(str(path), size)
            except Exception:
                pass
    if FONT_FALLBACK.is_file():
        try:
            return pygame.font.Font(str(FONT_FALLBACK), size)
        except Exception:
            pass
    return pygame.font.SysFont(("Microsoft YaHei", "SimHei", "Arial"), size)


def _crisp_text(
    target: pygame.Surface,
    value: str,
    font: pygame.font.Font,
    position: tuple[int, int],
    color: tuple[int, int, int] = (242, 238, 229),
    *,
    centered: bool = False,
    shadow: tuple[int, int, int] | None = None,
) -> pygame.Rect:
    if shadow is not None:
        shadow_surf = font.render(value, True, shadow)
        shadow_rect = shadow_surf.get_rect()
        if centered:
            shadow_rect.center = (position[0] + 1, position[1] + 1)
        else:
            shadow_rect.topleft = (position[0] + 1, position[1] + 1)
        target.blit(shadow_surf, shadow_rect)

    surf = font.render(value, True, color)
    rect = surf.get_rect()
    if centered:
        rect.center = position
    else:
        rect.topleft = position
    target.blit(surf, rect)
    return rect


WEAPON_NAMES = {
    0: "巨剑",
    1: "法杖",
    2: "拳套",
    3: "忍刀",
}

WEAPON_INFO = {
    0: ("巨剑", "范围斩击 · 强力压制 · 威猛重击", "sword.png"),
    1: ("法杖", "魔法突刺 · 灵动连段 · 元素连击", "staff.png"),
    2: ("拳套", "迅捷出拳 · 极速打击 · 贴身快攻", "fist.png"),
    3: ("忍刀", "疾风突袭 · 瞬身破敌 · 飞镖压制", "dao.png"),
}

PROLOGUE_LINES = [
    "在被遗忘的古老大陆上……",
    "暗黑的混沌之影从沉睡中苏醒，",
    "怪物侵扰着王国的边陲，",
    "生灵在烈焰与迷雾中呼唤救赎。",
    "",
    "命运的齿轮再度转动，",
    "新的勇士响应古老盟约，",
    "踏入试炼之地，握紧手中的兵刃。",
    "",
    "唯有通过残酷的考验与磨砺，",
    "才能直面深渊尽头的暴君……",
    "",
    "勇者之刃，就此出鞘！",
]


class OpeningCutscene:
    """Prologue cutscene matching KCplay in Strat.as."""

    def __init__(self, on_finish: Callable[[], None] | None = None, *, render_scale: float = 1.0) -> None:
        self.render_scale = 0.0
        self.canvas = pygame.Surface(STAGE_SIZE)
        self.fonts: dict[int, pygame.font.Font] = {}
        self.set_render_scale(render_scale)
        self.on_finish = on_finish
        self.bg: pygame.Surface | None = None
        bg_path = ONBOARDING_DIR / "intro_bg.png"
        if bg_path.is_file():
            try:
                self.bg = pygame.image.load(str(bg_path))
                if pygame.display.get_surface() is not None:
                    self.bg = self.bg.convert()
            except Exception:
                self.bg = None

        self.scroll_y = float(STAGE_SIZE[1] - 80)
        self.scroll_speed = 42.0  # pixels per second
        self.total_time = 0.0
        self.finished = False
        self.mouse_position: tuple[int, int] | None = None
        self.hitboxes: dict[str, pygame.Rect] = {}

    def set_render_scale(self, scale: float) -> None:
        scale = max(0.5, round(float(scale), 3))
        if abs(scale - self.render_scale) < 0.005 and self.fonts:
            return
        self.render_scale = scale
        phys_size = (max(1, round(STAGE_SIZE[0] * scale)), max(1, round(STAGE_SIZE[1] * scale)))
        self.canvas = pygame.Surface(phys_size)
        self.fonts = {sz: get_scaled_cjk_font(sz, scale) for sz in (16, 20, 24, 28)}

    def update(self, dt: float = 1.0 / 60.0) -> None:
        if self.finished:
            return
        self.total_time += dt
        self.scroll_y -= self.scroll_speed * dt
        # When all text scrolls past top
        if self.scroll_y < -len(PROLOGUE_LINES) * 36 - 100 or self.total_time > 20.0:
            self.skip()

    def skip(self) -> None:
        if not self.finished:
            self.finished = True
            if self.on_finish:
                self.on_finish()

    def draw(self, mouse_position: tuple[int, int] | None = None) -> pygame.Surface:
        s = self.render_scale
        self.mouse_position = mouse_position
        self.hitboxes.clear()

        if self.bg:
            self.canvas.blit(scale_surface_cached(self.bg, self.canvas.get_size()), (0, 0))
        else:
            self.canvas.fill((18, 12, 16))

        # Dark overlay for better subtitle readability
        overlay = pygame.Surface(self.canvas.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 140))
        self.canvas.blit(overlay, (0, 0))

        # Title
        _crisp_text(
            self.canvas,
            "勇 者 传 说 · 序 章",
            self.fonts[28],
            scale_point((STAGE_SIZE[0] // 2, 45), s),
            (255, 224, 150),
            centered=True,
            shadow=(20, 10, 5),
        )

        # Scrolling text
        line_height = 36
        for i, line in enumerate(PROLOGUE_LINES):
            y = int(self.scroll_y + i * line_height)
            if 90 <= y <= STAGE_SIZE[1] - 60:
                color = (255, 235, 195) if line else (0, 0, 0)
                if line:
                    _crisp_text(
                        self.canvas,
                        line,
                        self.fonts[20],
                        scale_point((STAGE_SIZE[0] // 2, y), s),
                        color,
                        centered=True,
                        shadow=(15, 8, 4),
                    )

        # Skip button (top right)
        skip_rect = pygame.Rect(STAGE_SIZE[0] - 146, 26, 116, 38)
        self.hitboxes["skip"] = ContentHitbox(skip_rect, border_radius=6, tag="skip")
        hovered = mouse_position is not None and self.hitboxes["skip"].collidepoint(mouse_position)
        btn_bg = (86, 48, 28) if hovered else (52, 28, 22)
        btn_border = (255, 215, 120) if hovered else (180, 130, 70)
        phys_skip = scale_rect(skip_rect, s)
        pygame.draw.rect(self.canvas, btn_bg, phys_skip, border_radius=round(6 * s))
        pygame.draw.rect(self.canvas, btn_border, phys_skip, max(2, round(2 * s)), border_radius=round(6 * s))
        _crisp_text(
            self.canvas,
            "跳过  [Esc]",
            self.fonts[16],
            phys_skip.center,
            (255, 230, 175),
            centered=True,
        )

        return self.canvas

    def handle_click(self, point: tuple[int, int]) -> str | None:
        if self.hitboxes.get("skip", pygame.Rect(0, 0, 0, 0)).collidepoint(point):
            self.skip()
            return "skip"
        return None

    def handle_key(self, key: int) -> str | None:
        if key in (pygame.K_ESCAPE, pygame.K_SPACE, pygame.K_RETURN, pygame.K_j):
            self.skip()
            return "skip"
        return None


class WeaponSelectionScreen:
    """Weapon selection screen matching SetProfession / WQ_Interface.
    
    In the Flash original (DefineSprite_6800), the giant sword plays a complete
    stone crumbling & awakening animation (frames 3-75) upon selection, lighting up
    the red magic circle and breaking the stone casing to reveal the golden sword.
    The other weapons remain completely uncovered as in the original artwork, but
    cannot be selected since only the Swordsman class is configured in this build.
    """

    AVAILABLE_WEAPON_IDS = frozenset({0})
    LOCKED_WEAPONS = {1: "法杖", 2: "拳套", 3: "忍刀"}
    SELECTED_SWORD_OFFSET = (-76.525, -74.45)

    def __init__(
        self,
        on_confirm: Callable[[tuple[int, int]], None] | None = None,
        on_back: Callable[[], None] | None = None,
        *,
        render_scale: float = 1.0,
    ) -> None:
        self.render_scale = 0.0
        self.canvas = pygame.Surface(STAGE_SIZE)
        self.fonts: dict[int, pygame.font.Font] = {}
        self.set_render_scale(render_scale)
        self.on_confirm = on_confirm
        self.on_back = on_back
        self.hitboxes: dict[str, pygame.Rect] = {}
        self.mouse_position: tuple[int, int] | None = None
        self._pointer_capture: tuple[str, tuple[int | None, int | None]] | None = None

        # Selection state: only Giant Sword (0) is playable in this build.
        self.selected_left: int | None = None
        self.selected_right: int | None = None

        # Animation & Toast state
        self.anim_playing: bool = False
        self.anim_time: float = 0.0
        self.anim_frame_idx: int = 0
        self.anim_fps: float = 27.0

        self.reset_anim_playing: bool = False
        self.reset_anim_time: float = 0.0
        self.reset_frame_idx: int = 0

        self.toast_msg: str | None = None
        self.toast_timer: float = 0.0
        # Selected sword art is separate from the idle/hover source clips.
        self.sword_active_img: pygame.Surface | None = None
        active_path = ONBOARDING_DIR / "sword_active.png"
        if active_path.is_file():
            try:
                self.sword_active_img = pygame.image.load(str(active_path)).convert_alpha()
            except Exception:
                self.sword_active_img = None

        # Load complete animation frame sequence (all 73 frames)
        self.anim_frames: list[pygame.Surface] = []
        anim_dir = ONBOARDING_DIR / "sword_anim"
        if anim_dir.is_dir():
            frame_files = sorted(anim_dir.glob("*.png"))
            for f in frame_files:
                try:
                    self.anim_frames.append(pygame.image.load(str(f)).convert_alpha())
                except Exception:
                    pass

        # Load reset animation frame sequence (50 frames)
        self.reset_anim_frames: list[pygame.Surface] = []
        reset_dir = ONBOARDING_DIR / "sword_reset_anim"
        if reset_dir.is_dir():
            reset_files = sorted(reset_dir.glob("*.png"))
            for f in reset_files:
                try:
                    self.reset_anim_frames.append(pygame.image.load(str(f)).convert_alpha())
                except Exception:
                    pass

        # Fallback to sword_active_img if anim_frames empty
        if not self.anim_frames and self.sword_active_img is not None:
            self.anim_frames = [self.sword_active_img]

        interaction_dir = ONBOARDING_DIR / "interactions"
        self.interaction_manifest = json.loads((interaction_dir / "manifest.json").read_text(encoding="utf-8"))
        self.control_images = {}
        for name, control in self.interaction_manifest["controls"].items():
            for state, frame in control["states"].items():
                self.control_images[name, state] = pygame.image.load(str(interaction_dir / frame["image"])).convert_alpha()
        self.panel_img = pygame.image.load(str(interaction_dir / "background.png")).convert_alpha()
        # Content-aware hitboxes with exact masks and tight visual bounds
        self._init_hitboxes()

    def _control_position(self, name: str, state: str) -> tuple[float, float]:
        control = self.interaction_manifest["controls"][name]
        x, y = control["position"]
        ox, oy = control["states"][state]["offset"]
        return x + ox, y + oy

    def _init_hitboxes(self) -> None:
        # SetProfession disables mouseChildren and uses each source clip's
        # silhouette. SimpleButtons supply their independent hit-test state.
        for name, key in (("sword", "weapon_0"), ("staff", "weapon_1"),
                          ("fist", "weapon_2"), ("dao", "weapon_3"),
                          ("reset", "reset"), ("confirm", "confirm")):
            state = "hit" if name in ("reset", "confirm") else "up"
            position = tuple(round(value) for value in self._control_position(name, state))
            self.hitboxes[key] = ContentHitbox.from_surface(self.control_images[name, state], position, tag=key)

    def set_render_scale(self, scale: float) -> None:
        scale = max(0.5, round(float(scale), 3))
        if abs(scale - self.render_scale) < 0.005 and self.fonts:
            return
        self.render_scale = scale
        phys_size = (max(1, round(STAGE_SIZE[0] * scale)), max(1, round(STAGE_SIZE[1] * scale)))
        self.canvas = pygame.Surface(phys_size)
        self.fonts = {sz: get_scaled_cjk_font(sz, scale) for sz in (12, 14, 15, 16, 20)}

    def show_toast(self, msg: str, duration: float = 2.5) -> None:
        self.toast_msg = msg
        self.toast_timer = duration

    def select_weapon(self, weapon_id: int) -> str | None:
        self._pointer_capture = None
        if weapon_id not in self.AVAILABLE_WEAPON_IDS:
            name = WEAPON_NAMES.get(weapon_id, "该武器")
            self.show_toast(f"【{name}】暂未开放，当前版本仅支持【剑士】职业")
            return f"weapon_{weapon_id}_locked"

        self.selected_left = 0
        self.selected_right = 0
        self.reset_anim_playing = False
        self.anim_playing = True
        self.anim_time = 0.0
        self.anim_frame_idx = 0
        self.toast_msg, self.toast_timer = None, 0
        return "weapon_0"

    def reset_selection(self) -> None:
        self._pointer_capture = None
        self.selected_left = None
        self.selected_right = None
        self.anim_playing = False
        self.anim_time = 0.0
        self.anim_frame_idx = 0
        if self.reset_anim_frames:
            self.reset_anim_playing = True
            self.reset_anim_time = 0.0
            self.reset_frame_idx = 0
        else:
            self.reset_anim_playing = False
        self.toast_msg, self.toast_timer = None, 0

    def confirm(self) -> bool:
        self._pointer_capture = None
        if self.selected_left is None:
            self.selected_left = 0
            self.selected_right = 0
        elif self.selected_right is None:
            self.selected_right = self.selected_left

        if self.on_confirm:
            self.on_confirm((self.selected_left, self.selected_right))
        return True

    def update(self, dt: float = 1.0 / 60.0) -> None:
        if self.toast_timer > 0:
            self.toast_timer -= dt
            if self.toast_timer <= 0:
                self.toast_msg = None

        # Play forward selection animation (complete 73 frames)
        if self.anim_playing and self.anim_frames:
            self.anim_time += dt
            frame_idx = int(self.anim_time * self.anim_fps)
            if frame_idx >= len(self.anim_frames) - 1:
                self.anim_frame_idx = len(self.anim_frames) - 1
                self.anim_playing = False
            else:
                self.anim_frame_idx = frame_idx

        # Play reset animation if active
        if self.reset_anim_playing and self.reset_anim_frames:
            self.reset_anim_time += dt
            r_idx = int(self.reset_anim_time * self.anim_fps)
            if r_idx >= len(self.reset_anim_frames) - 1:
                self.reset_frame_idx = len(self.reset_anim_frames) - 1
                self.reset_anim_playing = False
            else:
                self.reset_frame_idx = r_idx

    def draw(self, mouse_position: tuple[int, int] | None = None) -> pygame.Surface:
        s = self.render_scale
        self.mouse_position = mouse_position

        # 1. Base panel (all weapons displayed naturally without any covers)
        if self.panel_img:
            self.canvas.blit(scale_surface_cached(self.panel_img, self.canvas.get_size()), (0, 0))
        else:
            self.canvas.fill((28, 18, 16))

        # 2. Sword visuals (unselected hover vs playing full animation vs active)
        is_sword_selected = 0 in (self.selected_left, self.selected_right)
        hovered_sword = (
            mouse_position is not None
            and self.hitboxes["weapon_0"].collidepoint(mouse_position)
        )

        def _blit_sword(surf: pygame.Surface, *, fast_anim: bool = False) -> None:
            target_sz = (max(1, round(surf.get_width() * s)), max(1, round(surf.get_height() * s)))
            scaled = scale_surface_cached(surf, target_sz, sharpen=0.0 if fast_anim else 0.52)
            self.canvas.blit(scaled, scale_point(self.SELECTED_SWORD_OFFSET, s))

        if self.anim_playing and self.anim_frames:
            _blit_sword(self.anim_frames[self.anim_frame_idx], fast_anim=True)
        elif self.reset_anim_playing and self.reset_anim_frames:
            _blit_sword(self.reset_anim_frames[self.reset_frame_idx], fast_anim=True)
        elif is_sword_selected:
            if self.sword_active_img:
                _blit_sword(self.sword_active_img)
            elif self.anim_frames:
                _blit_sword(self.anim_frames[-1])

        # The source switches unselected weapon clips between frames 1 / 2.
        # Render the base weapon even when unhovered because the clean panel
        # deliberately omits all interactive children.
        if not (self.anim_playing or self.reset_anim_playing or is_sword_selected):
            self._draw_control("sword", "over" if hovered_sword else "up")
        for name, key in (("staff", "weapon_1"), ("fist", "weapon_2"), ("dao", "weapon_3")):
            hovered = mouse_position is not None and self.hitboxes[key].collidepoint(mouse_position)
            self._draw_control(name, "over" if hovered else "up")
        for name in ("reset", "confirm"):
            hovered = mouse_position is not None and self.hitboxes[name].collidepoint(mouse_position)
            pressed = hovered and self._pointer_capture == (name, self._pointer_context())
            state = "down" if pressed else "over" if hovered else "up"
            self._draw_control(name, state)

        # Original WQ_Interface.txt_1, without a custom status panel.
        _crisp_text(self.canvas, "玩家1已选择：剑" if is_sword_selected else "玩家1正在选择武器…",
                    self.fonts[12], scale_point((8, 9), s), (255, 255, 0))
        if self.toast_msg and self.toast_timer > 0:
            _crisp_text(self.canvas, self.toast_msg, self.fonts[14],
                        scale_point((480, 400), s), (255, 235, 180), centered=True,
                        shadow=(24, 16, 18))

        return self.canvas

    def _draw_control(self, name: str, state: str) -> None:
        image = self.control_images[name, state]
        size = tuple(max(1, round(value * self.render_scale)) for value in image.get_size())
        self.canvas.blit(scale_surface_cached(image, size),
                         scale_point(self._control_position(name, state), self.render_scale))

    def _pointer_context(self) -> tuple[int | None, int | None]:
        return self.selected_left, self.selected_right

    def _pointer_target(self, position: tuple[int, int] | None) -> str | None:
        if position is None or not pygame.Rect((0, 0), STAGE_SIZE).collidepoint(position):
            return None
        return next((name for name in ("confirm", "reset", "weapon_0", "weapon_1", "weapon_2", "weapon_3")
                     if self.hitboxes[name].collidepoint(position)), None)

    def pointer_down(self, position: tuple[int, int] | None) -> bool:
        self.mouse_position = position
        target = self._pointer_target(position)
        self._pointer_capture = (target, self._pointer_context()) if target else None
        return target is not None

    def pointer_up(self, position: tuple[int, int] | None) -> str | None:
        capture, self._pointer_capture = self._pointer_capture, None
        self.mouse_position = position
        if capture is not None and capture[1] == self._pointer_context() and self._pointer_target(position) == capture[0]:
            return self.handle_click(position)
        return None

    def cancel_pointer(self) -> None:
        self._pointer_capture = None
        self.mouse_position = None

    def handle_click(self, point: tuple[int, int]) -> str | None:
        self._pointer_capture = None
        # Confirm sign takes precedence
        if self.hitboxes["confirm"].collidepoint(point):
            if self.confirm():
                return "confirm"

        # Reset sign
        if self.hitboxes["reset"].collidepoint(point):
            self.reset_selection()
            return "reset"

        # Giant Sword
        if self.hitboxes["weapon_0"].collidepoint(point):
            return self.select_weapon(0)

        # v19200 binds all four clips; unsupported professions retain a
        # concise unavailable response without selecting unimplemented play.
        for locked_id in (1, 2, 3):
            if self.hitboxes[f"weapon_{locked_id}"].collidepoint(point):
                return self.select_weapon(locked_id)

        return None

    def handle_key(self, key: int) -> str | None:
        self.cancel_pointer()
        if key == pygame.K_1:
            return self.select_weapon(0)
        elif key in (pygame.K_2, pygame.K_3, pygame.K_4):
            key_map = {pygame.K_2: 1, pygame.K_3: 2, pygame.K_4: 3}
            return self.select_weapon(key_map[key])
        elif key == pygame.K_r:
            self.reset_selection()
            return "reset"
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_j):
            if self.confirm():
                return "confirm"
        elif key == pygame.K_ESCAPE:
            if self.on_back:
                self.on_back()
            return "back"
        return None
