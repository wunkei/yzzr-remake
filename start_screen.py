"""Standalone recreation of the original v19.20 game start screen.

Run python start_screen.py to open it. StartScreen.update(), draw(), and click()
are exposed for later integration into the game loop. Artwork and animation
frames come from the repository's extracted original SWF resources.
"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import Sequence

import pygame
from hidpi import (
    enable_windows_dpi_awareness,
    get_scaled_cjk_font,
    scale_point,
    scale_rect,
    scale_surface_cached,
)
from ui_hitbox import ContentHitbox

STAGE_SIZE = (940, 580)
FPS = 60
ROOT = Path(__file__).resolve().parent
ASSET_DIR = ROOT / "python_assets" / "start_screen" / "assets"
IMAGE_DIR = ASSET_DIR / "images"
BUTTON_DIR = ASSET_DIR / "buttons"
SPRITE_DIR = ASSET_DIR / "sprites"
REFERENCE_TITLE_PATCH = ROOT / "python_assets" / "start_screen" / "title_patch.png"
FONT_PATH = ASSET_DIR / "fonts" / "2639_黑体.ttf"
ORIGINAL_FRAME_RATE = 27
BACKGROUND_ANIMATIONS = (7156, 7123)  # smoke first, then glowing embers
SYSTEM_CJK_FONTS = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)
HISTORY_UPDATES_URL = "http://my.4399.com/forums/thread-33880763"
NEW_SAVE_TITLE = SPRITE_DIR / (
    "DefineSprite_7389__main_cs5_233333_fla.新建存档标题_37"
) / "1.png"


def _enable_windows_dpi_awareness() -> float:
    """Ensure Windows desktop compositor does not blur-stretch the window on high-DPI displays."""
    return enable_windows_dpi_awareness()


def _font(size: int) -> pygame.font.Font:
    for path in SYSTEM_CJK_FONTS:
        if path.is_file():
            return pygame.font.Font(str(path), size)
    if FONT_PATH.is_file():
        return pygame.font.Font(str(FONT_PATH), size)
    return pygame.font.SysFont(("Microsoft YaHei", "SimHei", "Arial"), size)


_TEXT_SURFACE_CACHE: dict[tuple, pygame.Surface] = {}


def _render_cached(font: pygame.font.Font, value: str, color: tuple[int, int, int]) -> pygame.Surface:
    key = (id(font), value, color)
    surf = _TEXT_SURFACE_CACHE.get(key)
    if surf is None:
        if len(_TEXT_SURFACE_CACHE) >= 1024:
            _TEXT_SURFACE_CACHE.clear()
        surf = font.render(value, True, color)
        _TEXT_SURFACE_CACHE[key] = surf
    return surf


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
    """Render anti-aliased text with optional subtle drop-shadow, keeping glyph apertures clear."""
    if shadow is not None:
        shadow_surf = _render_cached(font, value, shadow)
        shadow_rect = (
            shadow_surf.get_rect(center=(position[0] + 1, position[1] + 1))
            if centered
            else shadow_surf.get_rect(topleft=(position[0] + 1, position[1] + 1))
        )
        target.blit(shadow_surf, shadow_rect)
    text = _render_cached(font, value, color)
    rect = text.get_rect(center=position) if centered else text.get_rect(topleft=position)
    target.blit(text, rect)
    return rect


def _outlined_text(
    target: pygame.Surface,
    value: str,
    font: pygame.font.Font,
    position: tuple[int, int],
    color: tuple[int, int, int] = (242, 238, 229),
    *,
    centered: bool = False,
    outline: tuple[int, int, int] = (22, 14, 10),
) -> pygame.Rect:
    text = _render_cached(font, value, color)
    rect = text.get_rect(center=position) if centered else text.get_rect(topleft=position)
    stroke = _render_cached(font, value, outline)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        target.blit(stroke, rect.move(dx, dy))
    target.blit(text, rect)
    return rect


class StartScreen:
    """Fixed 940×580 original-style scene, independent of main.py."""

    # Native Flash timeline placement with Shape Bounds offsets accounted for (forum removed & 4 buttons balanced):
    MENU_BUTTONS = (
        ("new_game", 7195, (748, 48)),
        ("load_game", 7227, (749, 146)),
        ("instructions", 7257, (749, 244)),
        ("updates", 7261, (749, 342)),
    )
    MODE_BUTTONS = (
        ("single", 7351, (752, 119)),
        ("double", 7356, (747, 207)),
        ("mode_back", 7359, (752, 302)),
    )
    PANEL_RECTS = {
        7361: pygame.Rect(76, 0, 702, 520),
        7267: pygame.Rect(126, 24, 688, 514),
        7380: pygame.Rect(123, 22, 694, 526),
    }

    def __init__(
        self,
        image_dir: Path | None = None,
        *,
        save_entries: Sequence[str] | None = None,
        render_scale: float = 1.0,
    ) -> None:
        pygame.font.init()
        self.image_dir = image_dir or IMAGE_DIR
        self.render_scale = 0.0
        self.canvas = pygame.Surface(STAGE_SIZE)
        self.fonts: dict[int, pygame.font.Font] = {}
        self._base_frame_cache: dict[int, pygame.Surface] = {}
        self._logical_stage_work: pygame.Surface = pygame.Surface(STAGE_SIZE)
        self.set_render_scale(render_scale)
        self.images: dict[int | str, pygame.Surface] = {}
        self._button_states: dict[
            int,
            tuple[pygame.Surface, pygame.Surface, pygame.Surface, pygame.Rect, pygame.mask.Mask],
        ] = {}
        self._sprite_frames: dict[tuple[int, int], tuple[tuple[int, int], pygame.Surface]] = {}
        self._current_sprite_frames: dict[int, tuple[int, pygame.Surface]] = {}
        self.menu_mode = "main"
        self.panel: str | None = "updates"
        self.player_mode: str | None = None
        self.selected_save_slot: int | None = None
        self.save_entries = self._normalize_save_entries(save_entries)
        self.hitboxes: dict[str, pygame.Rect] = {}
        self.mouse_position: tuple[int, int] | None = None
        self._pointer_capture: tuple[str, tuple[str, str | None]] | None = None
        self.animation_time = 0.0
        self._button_down: dict[int, pygame.Surface] = {}
        self._background_frame_counts = {
            sprite_id: len(tuple((SPRITE_DIR / f"DefineSprite_{sprite_id}").glob("*.png")))
            for sprite_id in BACKGROUND_ANIMATIONS
        }
        self._new_save_title: pygame.Surface | None = None
        self._save_interactions = json.loads((ASSET_DIR.parent / "save_interactions.json").read_text(encoding="utf-8"))

    def set_render_scale(self, scale: float) -> None:
        """Resize the backing canvas & FreeType fonts to render natively at physical HiDPI resolution."""
        scale = max(0.5, round(float(scale), 3))
        if abs(scale - self.render_scale) < 0.005 and self.fonts:
            return
        self.render_scale = scale
        phys_size = (max(1, round(STAGE_SIZE[0] * scale)), max(1, round(STAGE_SIZE[1] * scale)))
        self.canvas = pygame.Surface(phys_size)
        self.fonts = {size: get_scaled_cjk_font(size, scale) for size in (11, 12, 13, 14)}
        self._base_frame_cache.clear()

    def release_animation_cache(self) -> None:
        """Release title-only animation pixels when gameplay takes over.

        Buttons, save labels and timeline position remain ready for a return
        to the menu. The next draw lazily decodes its current background frame.
        """
        self._base_frame_cache.clear()
        self._sprite_frames.clear()
        self._current_sprite_frames.clear()

    @staticmethod
    def _normalize_save_entries(entries: Sequence[str] | None) -> tuple[str, ...]:
        values = list(entries or ())[:8]
        values.extend(["空存档"] * (8 - len(values)))
        return tuple(str(value).strip() or "空存档" for value in values)

    def set_save_entries(self, entries: Sequence[str]) -> None:
        """Set the eight server-provided slot labels (title and optional time)."""
        self.save_entries = self._normalize_save_entries(entries)

    def _new_save_header(self) -> pygame.Surface:
        if self._new_save_title is None:
            if not NEW_SAVE_TITLE.is_file():
                raise FileNotFoundError(f"Original new-save title asset is missing: {NEW_SAVE_TITLE}")
            self._new_save_title = pygame.image.load(str(NEW_SAVE_TITLE))
            if pygame.display.get_surface() is not None:
                self._new_save_title = self._new_save_title.convert_alpha()
        return self._new_save_title

    def _image(self, asset_id: int | str) -> pygame.Surface:
        if asset_id not in self.images:
            path = REFERENCE_TITLE_PATCH if asset_id == "reference_title_patch" else self.image_dir / f"{asset_id}.png"
            if not path.is_file():
                raise FileNotFoundError(f"Original start-screen asset is missing: {path}")
            image = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                image = image.convert_alpha()
            self.images[asset_id] = image
        return self.images[asset_id]

    def _button_state_set(
        self, button_id: int,
    ) -> tuple[pygame.Surface, pygame.Surface, pygame.Surface, pygame.Rect, pygame.mask.Mask]:
        if button_id not in self._button_states:
            def load(state: str) -> pygame.Surface:
                path = BUTTON_DIR / f"DefineButton2_{button_id}" / f"{state}.png"
                if not path.is_file():
                    raise FileNotFoundError(f"Original start-screen button state is missing: {path}")
                image = pygame.image.load(str(path))
                return image.convert_alpha() if pygame.display.get_surface() is not None else image

            up, over, hittest = load("1_up"), load("2_over"), load("4_hittest")
            # In this source SWF most buttons have the same over/down art.
            down_path = BUTTON_DIR / f"DefineButton2_{button_id}" / "3_down.png"
            self._button_down[button_id] = load("3_down") if down_path.is_file() else over
            if up.get_size() != over.get_size() or up.get_size() != hittest.get_size():
                raise ValueError(f"Mismatched original frames for button {button_id}")
            full_bounds = up.get_rect()
            local_hitbox = hittest.get_bounding_rect(min_alpha=15).clip(full_bounds)
            if local_hitbox.width <= 0 or local_hitbox.height <= 0:
                raise ValueError(f"Original button {button_id} has no exported hit geometry")
            sub_hittest = hittest.subsurface(local_hitbox)
            local_mask = pygame.mask.from_surface(sub_hittest, 15)
            self._button_states[button_id] = (
                up, over, hittest, local_hitbox, local_mask,
            )
        return self._button_states[button_id]

    def _sprite_frame(self, sprite_id: int, frame: int) -> pygame.Surface:
        key = (sprite_id, frame)
        image = self._sprite_frames.get(key)
        if image is None:
            path = SPRITE_DIR / f"DefineSprite_{sprite_id}" / f"{frame}.png"
            if not path.is_file():
                raise FileNotFoundError(f"Original start-screen animation frame is missing: {path}")
            image = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                image = image.convert_alpha()
            self._sprite_frames[key] = image
        self._current_sprite_frames[sprite_id] = (frame, image)
        return image

    def _draw_image(
        self,
        asset_id: int | str,
        rect: pygame.Rect | tuple[int, int, int, int],
        *,
        hitbox: str | None = None,
    ) -> pygame.Rect:
        rect = pygame.Rect(rect)
        s = self.render_scale
        phys_rect = scale_rect(rect, s)
        image = scale_surface_cached(self._image(asset_id), phys_rect.size)
        self.canvas.blit(image, phys_rect)
        if hitbox:
            self.hitboxes[hitbox] = rect
        return rect

    def _draw_button(
        self,
        name: str,
        button_id: int,
        rect: pygame.Rect | tuple[int, int] | tuple[int, int, int, int],
    ) -> pygame.Rect:
        s = self.render_scale
        up, over, hittest, local_hitbox, local_mask = self._button_state_set(button_id)
        if len(rect) == 2:
            x, y = rect
            target_rect = pygame.Rect(x, y, up.get_width(), up.get_height())
            hitbox_rect = pygame.Rect(
                x + local_hitbox.left,
                y + local_hitbox.top,
                local_hitbox.width,
                local_hitbox.height,
            )
            hitbox = ContentHitbox(hitbox_rect, mask=local_mask, tag=name)
        else:
            target_rect = pygame.Rect(rect)
            sx, sy = target_rect.width / up.get_width(), target_rect.height / up.get_height()
            hitbox_rect = pygame.Rect(
                round(target_rect.left + local_hitbox.left * sx),
                round(target_rect.top + local_hitbox.top * sy),
                round(local_hitbox.width * sx),
                round(local_hitbox.height * sy),
            )
            scaled_sub = pygame.transform.smoothscale(
                hittest.subsurface(local_hitbox), (hitbox_rect.width, hitbox_rect.height)
            )
            scaled_mask = pygame.mask.from_surface(scaled_sub, 15)
            hitbox = ContentHitbox(hitbox_rect, mask=scaled_mask, tag=name)
        self.hitboxes[name] = hitbox
        hovered = self.mouse_position is not None and hitbox.collidepoint(self.mouse_position)
        # Flash SimpleButton switches state on the pointer event, without an
        # extra crossfade or a drawn outline around the hit-test shape.
        if name in {entry[0] for entry in (*self.MENU_BUTTONS, *self.MODE_BUTTONS)} | {"age"}:
            panel = self._active_panel_rect()
            if self.panel in ("load", "new_save") or (panel is not None and self.mouse_position is not None
                                                       and panel.collidepoint(self.mouse_position)):
                hovered = False
        pressed = hovered and self._pointer_capture == (name, self._pointer_context())
        phys_target = scale_rect(target_rect, s)
        state = self._button_down[button_id] if pressed else over if hovered else up
        self.canvas.blit(scale_surface_cached(state, phys_target.size), phys_target)
        return hitbox

    def _active_panel_rect(self) -> pygame.Rect | None:
        if self.panel in ("load", "new_save"):
            return pygame.Rect(106, 47, 728, 486)
        panel_id = {"updates": 7361, "instructions": 7267, "age": 7380}.get(self.panel)
        return self.PANEL_RECTS.get(panel_id)

    def set_mouse_position(self, position: tuple[int, int] | None) -> None:
        """Set the pointer in 940×580 scene coordinates (or None outside the stage)."""
        self.mouse_position = position

    def _pointer_context(self) -> tuple[str, str | None]:
        return self.menu_mode, self.panel

    def _pointer_target(self, position: tuple[int, int] | None) -> str | None:
        if position is None or not pygame.Rect((0, 0), STAGE_SIZE).collidepoint(position):
            return None
        if self.panel in ("load", "new_save"):
            names = ("save_close", *(f"slot_{slot}" for slot in range(1, 9)))
        else:
            names = []
            if self.panel in ("updates", "instructions", "age"):
                names.append("panel_back")
                if self.panel == "updates":
                    names.append("history_updates")
                for name in names:
                    if name in self.hitboxes and self.hitboxes[name].collidepoint(position):
                        return name
                if self._active_panel_rect().collidepoint(position):
                    return None
            buttons = self.MODE_BUTTONS if self.menu_mode == "mode" else self.MENU_BUTTONS
            names = [*(entry[0] for entry in buttons), "age"]
        return next((name for name in names if name in self.hitboxes
                     and self.hitboxes[name].collidepoint(position)), None)

    def pointer_down(self, position: tuple[int, int] | None) -> bool:
        """Capture a foreground button; dragging in from elsewhere never clicks."""
        self.mouse_position = position
        self.draw()
        target = self._pointer_target(position)
        self._pointer_capture = (target, self._pointer_context()) if target else None
        return target is not None

    def pointer_up(self, position: tuple[int, int] | None) -> str | None:
        capture, self._pointer_capture = self._pointer_capture, None
        self.mouse_position = position
        if capture is None or capture[1] != self._pointer_context():
            return None
        self.draw()
        if self._pointer_target(position) == capture[0]:
            return self.click(position)
        return None

    def cancel_pointer(self) -> None:
        self._pointer_capture = None
        self.mouse_position = None

    def update(self, delta_seconds: float) -> None:
        """Advance the original 27 FPS background loops."""
        delta_seconds = max(0.0, min(float(delta_seconds), 0.1))
        self.animation_time += delta_seconds

    def _draw_base(self) -> None:
        s = self.render_scale
        self.hitboxes.pop("history_updates", None)
        max_frames = max(self._background_frame_counts.values(), default=1) or 1
        anim_step = int(self.animation_time * ORIGINAL_FRAME_RATE) % max_frames
        base_surf = self._base_frame_cache.get(anim_step)
        if base_surf is None:
            # Composite 940x580 background + smoke + embers once on an opaque 940x580 surface,
            # scale to physical size in a single C SIMD pass, then overlay crisp HiDPI title/version/footer.
            work = self._logical_stage_work
            work.blit(self._image(7089), (0, 0))
            for sprite_id in BACKGROUND_ANIMATIONS:
                frame_count = self._background_frame_counts[sprite_id]
                if frame_count:
                    frame = anim_step % frame_count + 1
                    work.blit(self._sprite_frame(sprite_id, frame), (0, 0))
            if abs(s - 1.0) < 0.005:
                base_surf = work.copy()
            else:
                base_surf = pygame.transform.smoothscale(work, self.canvas.get_size())
            if pygame.display.get_surface() is not None:
                base_surf = base_surf.convert()

            title_rect = scale_rect((0, 0, 207, 125), s)
            title_img = scale_surface_cached(self._image("reference_title_patch"), title_rect.size)
            base_surf.blit(title_img, title_rect)

            pygame.draw.rect(base_surf, (0, 0, 0), scale_rect((0, 506, 940, 74), s))
            footer = (
                "健康游戏忠告：[抵制不良游戏，拒绝盗版游戏。 注意自我保护，谨防受骗上当。 适度游戏益脑，沉迷游戏伤身。 合理安排时间，享受健康生活。]",
                "版权声明：【勇者之刃】系列作品已获得版权登记，受法律保护，不得转载，破解，篡改我们的游戏。如果违者一经发现，我司必将对其采取法律措施。",
                "批准文号:新广出审[2017]4634号 ISBN:978-7-7979-7986-3 文网游备字[2017]M-RPG 0062号",
                "著作权人:厦门热网科技有限公司 出版单位:四三九九网络股份有限公司",
            )
            for index, line in enumerate(footer):
                _crisp_text(
                    base_surf, line, self.fonts[13 if index < 2 else 11], scale_point((44, 513 + index * 15), s),
                    (230, 227, 218), shadow=(0, 0, 0),
                )
            self._base_frame_cache[anim_step] = base_surf

        self.canvas.blit(base_surf, (0, 0))
        self._draw_button("age", 7379, (14, 433))
        ver_phys = _outlined_text(
            self.canvas, "正式版v19.20", self.fonts[13], scale_point((850, 2), s),
            (231, 113, 34), outline=(29, 17, 9),
        )
        ver_logical = pygame.Rect(
            round(ver_phys.x / s),
            round(ver_phys.y / s),
            max(1, round(ver_phys.w / s)),
            max(1, round(ver_phys.h / s)),
        )
        self.hitboxes["version"] = ContentHitbox(ver_logical, border_radius=4, tag="version")

    def _draw_menu(self) -> None:
        self.hitboxes = {
            name: rect for name, rect in self.hitboxes.items()
            if name in ("age", "version", "history_updates")
        }
        if self.panel in ("load", "new_save"):
            return
        buttons = self.MODE_BUTTONS if self.menu_mode == "mode" else self.MENU_BUTTONS
        for name, asset_id, pos in buttons:
            self._draw_button(name, asset_id, pos)

    def _draw_panel_frame(self, asset_id: int) -> None:
        self._draw_image(asset_id, self.PANEL_RECTS[asset_id])

    def _draw_updates(self) -> None:
        s = self.render_scale
        self._draw_panel_frame(7361)
        self._draw_button("history_updates", 7374, (130, 378))
        white, yellow = (242, 239, 233), (255, 193, 0)
        _crisp_text(self.canvas, "勇者之刃【v19.20】版本更新内容：", self.fonts[13], scale_point((171, 120), s), yellow, shadow=(35, 20, 10))
        lines = (
            ("1.新增【魔神系统】：宠物觉醒，与主人合体变身魔神，当前开放【冥王龙觉醒】", 144),
            ("  觉醒道具可在三个炼狱中击败boss有小几率获得", 160),
            (" 勇者之刃信仰篇近期版本 更新内容:", 198),
            ("  1.新增【狂牛战士】新宠特惠活动", 216),
            ("  2.提升了宠物狂牛战士的技能释放频率", 232),
        )
        for line, y in lines:
            _crisp_text(self.canvas, line, self.fonts[13], scale_point((171, y), s), white, shadow=(35, 20, 10))
        _crisp_text(self.canvas, "勇者之刃团队 2025.1.24", self.fonts[12], scale_point((557, 432), s), yellow, shadow=(35, 20, 10))
        self._draw_button("panel_back", 7299, (334, 393))

    def _draw_instructions(self) -> None:
        s = self.render_scale
        self._draw_panel_frame(7267)
        lines = (
            ("1P 操作说明", (
                "A = 向左移动", "D = 向右移动", "S = 拾取物品",
                "J = 普通攻击", "AA + J / DD + J = 跑攻", "K = 跳跃",
                "W + J = 特殊攻击1", "S + J = 特殊攻击2",
                "空格键 = 转职技能1", "W + 空格键 = 转职技能2",
                "S + 空格键 = 转职技能3", "WW + 空格键 = 转职技能4",
                "L = 切换武器",
            )),
            ("2P 操作说明", (
                "← = 向左移动", "→ = 向右移动", "↓ = 拾取物品",
                "Num 2 = 跳跃", "←← + 1 / →→ + 1 = 跑攻",
                "Num 1 = 普通攻击", "↑ + 1 = 特殊攻击1",
                "↓ + 1 = 特殊攻击2", "Num 0 = 转职技能1",
                "↓ + Num 0 = 转职技能3", "↑ + Num 0 = 转职技能2",
                "↑↑ + Num 0 = 转职技能4", "Num 3 = 切换武器",
            )),
        )
        for x, (heading, controls) in zip((172, 477), lines):
            _crisp_text(self.canvas, heading, self.fonts[13], scale_point((x, 142), s), (255, 193, 0), shadow=(35, 20, 10))
            for row, line in enumerate(controls):
                _crisp_text(self.canvas, line, self.fonts[12], scale_point((x, 166 + row * 19), s), (240, 237, 230), shadow=(35, 20, 10))
        self._draw_button("panel_back", 7359, (378, 335))

    def _draw_age_notice(self) -> None:
        s = self.render_scale
        self._draw_panel_frame(7380)
        lines = (
            "适龄提示", "本游戏适合12岁（含）以上玩家娱乐。",
            "请合理安排游戏时间，注意保护个人信息。", "未成年人请在监护人指导下进行游戏。",
        )
        for line, y in zip(lines, (115, 170, 198, 226)):
            _crisp_text(self.canvas, line, self.fonts[14], scale_point((171, y), s), (242, 239, 233), shadow=(35, 20, 10))
        self._draw_button("panel_back", 7299, (388, 380))

    def _draw_saves(self) -> None:
        s = self.render_scale
        panel_rect = pygame.Rect(106, 47, 728, 486)
        phys_panel = scale_rect(panel_rect, s)
        panel_draw = scale_surface_cached(self._image(7385), phys_panel.size)
        self.canvas.blit(panel_draw, phys_panel)
        if self.panel == "new_save":
            pygame.draw.rect(
                self.canvas,
                (35, 19, 17, 255),
                scale_rect((106 + 218, 47 + 4, 292, 86), s),
                border_radius=round(12 * s),
            )
            title = scale_surface_cached(
                self._new_save_header(),
                (max(1, round(282 * s)), max(1, round(30 * s))),
            )
            self.canvas.blit(title, title.get_rect(center=scale_point((106 + 364, 47 + 45), s)))
        self.hitboxes["save_panel"] = ContentHitbox(panel_rect, border_radius=12, tag="save_panel")
        self._draw_button("save_close", 7395, (767, 84))
        for row in range(4):
            for column in range(2):
                slot = row * 2 + column + 1
                matrix = self._save_interactions["slots"][f"save{slot - 1}"]["matrix"]
                origin_x, origin_y = self._save_interactions["origin"]
                source_x, source_y = self._save_interactions["source_panel_position"]
                image = self._button_state_set(4251)[0]
                slot_rect = pygame.Rect(
                    round(matrix[4] - origin_x * matrix[0] + panel_rect.x - source_x),
                    round(matrix[5] - origin_y * matrix[1] + panel_rect.y - source_y),
                    round(image.get_width() * matrix[0]), round(image.get_height() * matrix[1]),
                )
                hitbox = self._draw_button(f"slot_{slot}", 4251, slot_rect)
                hovered = self.mouse_position is not None and hitbox.collidepoint(self.mouse_position)
                text = self.save_entries[slot - 1]
                lines = tuple(part.strip() for part in text.splitlines() if part.strip()) or ("空存档",)
                text_info = self._save_interactions["texts"][f"txt_{slot - 1}"]
                text_matrix = text_info["matrix"]
                x0, x1, y0, y1 = text_info["bounds"]
                cx = text_matrix[4] + (x0 + x1) * text_matrix[0] / 2 + panel_rect.x - source_x
                cy = text_matrix[5] + (y0 + y1) * text_matrix[1] / 2 + panel_rect.y - source_y
                if len(lines) == 1:
                    _crisp_text(self.canvas, lines[0], self.fonts[13], scale_point((cx, cy), s), (255, 235, 190) if hovered else (228, 222, 211), centered=True, shadow=(20, 15, 10))
                else:
                    _crisp_text(self.canvas, lines[0], self.fonts[13], scale_point((cx, cy - 9), s), (255, 240, 200) if hovered else (242, 236, 224), centered=True, shadow=(20, 15, 10))
                    _crisp_text(self.canvas, lines[1], self.fonts[11], scale_point((cx, cy + 10), s), (240, 220, 170) if hovered else (218, 206, 188), centered=True, shadow=(20, 15, 10))

    def draw(self) -> pygame.Surface:
        self.hitboxes.clear()
        self._draw_base()
        self._draw_menu()
        if self.panel == "updates":
            self._draw_updates()
        elif self.panel == "instructions":
            self._draw_instructions()
        elif self.panel == "age":
            self._draw_age_notice()
        elif self.panel in ("load", "new_save"):
            self._draw_saves()
        return self.canvas

    def click(self, position: tuple[int, int]) -> str | None:
        """Handle a click in 940×580 scene coordinates and return its action."""
        self._pointer_capture = None
        # Resolve foreground controls before menu buttons; save panels are
        # modal and a panel's painted background cannot click through.
        if self.panel in ("load", "new_save"):
            if self.hitboxes.get("save_close", pygame.Rect(0, 0, 0, 0)).collidepoint(position):
                self.panel, self.menu_mode = None, "main"
                return "close_saves"
            for name, rect in self.hitboxes.items():
                if name.startswith("slot_") and rect.collidepoint(position):
                    return self._slot_action(int(name.removeprefix("slot_")))
            return None
        if self.panel in ("updates", "instructions", "age"):
            if self.hitboxes.get("panel_back", pygame.Rect(0, 0, 0, 0)).collidepoint(position):
                self.panel = "updates" if self.panel == "age" else None
                return "close_panel"
            if self.panel == "updates" and self.hitboxes.get("history_updates", pygame.Rect(0, 0, 0, 0)).collidepoint(position):
                webbrowser.open(HISTORY_UPDATES_URL)
                return "history_updates"
            if self._active_panel_rect().collidepoint(position):
                return None
        for name in ("new_game", "load_game", "instructions", "updates", "single", "double", "mode_back"):
            rect = self.hitboxes.get(name)
            if rect and rect.collidepoint(position):
                if name == "new_game":
                    self.menu_mode = "mode"
                    self.panel = None
                elif name == "load_game":
                    self.menu_mode = "main"
                    self.panel = "load"
                elif name == "instructions":
                    self.menu_mode = "main"
                    self.panel = None if self.panel == "instructions" else "instructions"
                elif name == "updates":
                    self.menu_mode = "main"
                    self.panel = None if self.panel == "updates" else "updates"
                elif name == "mode_back":
                    self.menu_mode = "main"
                    self.panel = None
                elif name in ("single", "double"):
                    self.player_mode = name
                    self.panel = "new_save"
                return name

        if self.hitboxes.get("age", pygame.Rect(0, 0, 0, 0)).collidepoint(position):
            self.panel = "age" if self.panel != "age" else "updates"
            return "age_notice"
        return None

    def _slot_action(self, slot: int) -> str | None:
        self.selected_save_slot = slot - 1
        if self.panel == "load" and self.save_entries[slot - 1] == "空存档":
            return None
        return f"{self.panel}_slot_{slot}"

    def key_action(self, key: int) -> str | None:
        self.cancel_pointer()
        if key == pygame.K_ESCAPE:
            if self.panel is not None:
                self.panel = None
            elif self.menu_mode != "main":
                self.menu_mode = "main"
            else:
                return "quit"
        elif key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_j):
            if self.panel in ("new_save", "load"):
                return self._slot_action(1)
            if self.menu_mode == "mode":
                self.player_mode = "single"
                self.panel = "new_save"
            else:
                self.menu_mode = "mode"
        return None


def _stage_position(point: tuple[int, int], window_size: tuple[int, int]) -> tuple[int, int] | None:
    scale = min(window_size[0] / STAGE_SIZE[0], window_size[1] / STAGE_SIZE[1])
    drawn_size = (STAGE_SIZE[0] * scale, STAGE_SIZE[1] * scale)
    offset = ((window_size[0] - drawn_size[0]) / 2, (window_size[1] - drawn_size[1]) / 2)
    x, y = (point[0] - offset[0]) / scale, (point[1] - offset[1]) / scale
    if 0 <= x < STAGE_SIZE[0] and 0 <= y < STAGE_SIZE[1]:
        return round(x), round(y)
    return None


def run_preview(path: Path) -> None:
    pygame.init()
    pygame.display.set_mode((1, 1), pygame.HIDDEN)
    scene = StartScreen()
    pygame.image.save(scene.draw(), str(path))
    pygame.quit()


def run_window() -> None:
    dpi_scale = _enable_windows_dpi_awareness()
    default_size = (round(STAGE_SIZE[0] * dpi_scale), round(STAGE_SIZE[1] * dpi_scale))
    pygame.init()
    window = pygame.display.set_mode(default_size, pygame.RESIZABLE)
    pygame.display.set_caption("勇者之刃 - 原版开始界面 (1: 原版窗口尺寸 | 2: 2倍超清1880×1160 | F: 全屏)")
    clock, scene, running = pygame.time.Clock(), StartScreen(render_scale=dpi_scale), True
    is_fullscreen = False
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                window = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            elif event.type == pygame.MOUSEMOTION:
                scene.set_mouse_position(_stage_position(event.pos, window.get_size()))
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                scene.pointer_down(_stage_position(event.pos, window.get_size()))
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                scene.pointer_up(_stage_position(event.pos, window.get_size()))
            elif event.type == pygame.WINDOWFOCUSLOST:
                scene.cancel_pointer()
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if is_fullscreen:
                        is_fullscreen = False
                        window = pygame.display.set_mode(default_size, pygame.RESIZABLE)
                    elif scene.key_action(event.key) == "quit":
                        running = False
                elif event.key == pygame.K_1:
                    is_fullscreen = False
                    window = pygame.display.set_mode(default_size, pygame.RESIZABLE)
                elif event.key == pygame.K_2:
                    is_fullscreen = False
                    window = pygame.display.set_mode((STAGE_SIZE[0] * 2, STAGE_SIZE[1] * 2), pygame.RESIZABLE)
                elif event.key in (pygame.K_f, pygame.K_F11):
                    is_fullscreen = not is_fullscreen
                    if is_fullscreen:
                        window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                    else:
                        window = pygame.display.set_mode(default_size, pygame.RESIZABLE)
        delta_seconds = clock.tick(FPS) / 1000.0
        width, height = window.get_size()
        scale = min(width / STAGE_SIZE[0], height / STAGE_SIZE[1])
        scene.set_render_scale(scale)
        pointer = _stage_position(pygame.mouse.get_pos(), (width, height))
        scene.set_mouse_position(pointer)
        scene.update(delta_seconds)
        rendered = scene.draw()
        size = rendered.get_size()
        window.fill((0, 0, 0))
        window.blit(rendered, ((width - size[0]) // 2, (height - size[1]) // 2))
        pygame.display.flip()
    pygame.quit()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", type=Path, help="render the initial scene to a PNG and exit")
    args = parser.parse_args()
    if args.preview:
        run_preview(args.preview)
    else:
        run_window()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
