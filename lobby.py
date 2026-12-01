"""Lobby / Town scene module for the game (Map 0 / 勇者村).

Provides the town hub with the original player movement and combat controls,
NPC services, skill upgrades, and stage selection.
"""

from __future__ import annotations

import math
import json
import os
from pathlib import Path
from typing import Any, Callable

import pygame

from hidpi import get_scaled_cjk_font, scale_point, scale_rect, scale_surface_cached
from levels import ALL_STAGES, STAGES, Stage
from monster_system import Platform
from sel_map import ASSETS as SEL_MAP_ASSETS, OriginalSelMap
from town_ui import OriginalTownInterface
from ui_hitbox import ContentHitbox
from stage_progression import StageProgression
from loading_progress import loading_checkpoint

WIDTH, HEIGHT = 940, 580
GROUND_Y = 510
LOBBY_GROUND_Y = 510
LOBBY_WORLD_WIDTH = 2600

# Map0's town is a long 2600 px scene.  The original SWF places four
# animated W entrances in the scene; the rightmost one is the normal stage
# entrance while the other three are the town's fixed travel/shortcut doors.
# Keeping the positions in world coordinates makes the camera and hitboxes
# agree with the source map instead of treating the right edge as one giant
# portal.
LOBBY_PORTALS: tuple[tuple[str, int, int], ...] = (
    ("left_ground", 145, 0),
    ("left_upper", 245, -132),
    ("town_center", 1150, 0),
    ("stage_gate", 2560, 0),
)
LOBBY_STAGE_PORTAL_X = 2560

_ROOT = Path(__file__).resolve().parent
_LOBBY_ASSET_DIR = _ROOT / "python_assets" / "lobby"
_DOOR_DIR = _LOBBY_ASSET_DIR / "door"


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
        sx, sy = (position[0] + 1, position[1] + 1)
        if centered:
            s_rect = shadow_surf.get_rect(center=(sx, sy))
        else:
            s_rect = shadow_surf.get_rect(topleft=(sx, sy))
        target.blit(shadow_surf, s_rect)

    surf = font.render(value, True, color)
    if centered:
        rect = surf.get_rect(center=position)
    else:
        rect = surf.get_rect(topleft=position)
    target.blit(surf, rect)
    return rect


class NPC:
    def __init__(
        self,
        npc_id: str,
        name: str,
        title: str,
        x: float,
        image_name: str,
        dialogue: str,
        subtext: str = "",
        ground_y: float = GROUND_Y,
    ):
        self.id = npc_id
        self.name = name
        self.title = title
        self.x = x
        self.dialogue = dialogue
        self.subtext = subtext
        self.ground_y = float(ground_y)
        self.image: pygame.Surface | None = None
        self.rect: pygame.Rect = pygame.Rect(0, 0, 80, 96)

        img_path = _LOBBY_ASSET_DIR / image_name
        if img_path.is_file():
            try:
                self.image = pygame.image.load(str(img_path)).convert_alpha()
                # Map0 places NPCs at their native size. Anchor the visible
                # artwork, not the transparent padding of an exported button.
                bounds = self.image.get_bounding_rect(min_alpha=1)
                if bounds.width and bounds.height:
                    self.image = self.image.subsurface(bounds).copy()
                w, h = self.image.get_size()
                self.rect = pygame.Rect(round(self.x - w / 2), round(self.ground_y - h), w, h)
            except Exception:
                self.image = None
        if self.image is None:
            self.rect = pygame.Rect(round(self.x - 40), round(self.ground_y - 96), 80, 96)
        self.states = {}
        self.state_offset = (0, 0)
        manifest_path = _LOBBY_ASSET_DIR / "npc_buttons.json"
        if manifest_path.is_file():
            data = json.loads(manifest_path.read_text("utf-8"))["npcs"].get(Path(image_name).stem)
            if data:
                for state, filename in data["states"].items():
                    self.states[state] = pygame.image.load(str(_LOBBY_ASSET_DIR / filename)).convert_alpha()
                self.state_offset = tuple(-value for value in data["up_bounds"][:2])
        hit = self.states.get("hit", self.image)
        self.hitbox = (ContentHitbox.from_surface(hit, self.state_offset if self.states else (0, 0),
                                                min_alpha=1, tag=f"npc_{self.id}") if hit else None)


class LobbyScene:
    """Town lobby (勇者村) scene manager."""

    def __init__(self, game: Any = None):
        self.game = game
        self.camera_x: float = 0.0
        self.toast_message: str = ""
        self.toast_timer: float = 0.0

        # Persistent town state
        self.gold: int = 500
        self.potions: dict[str, int] = {"hp": 3, "mp": 2}
        self.skills: dict[str, int] = {"whirlwind": 1, "thrust": 1}
        self.double_jump_unlocked: bool = True
        self.chief_gift_claimed: bool = False
        self.storage_items: list[str] = ["精良强化石 x2", "低级属性石 x1", "回城卷轴 x3"]

        # Selection & Modal state
        self.active_modal: str | None = None
        self.selected_stage: int = 1
        self.selected_difficulty: str = "普通"
        self.difficulties: list[str] = ["普通", "困难", "英雄", "炼狱"]
        # Track the current page while open; goGameXX opens page 1 each time.
        self.map_page: int = 1
        self.progression = StageProgression()
        self.sel_map = OriginalSelMap(self)
        self.town_interface = OriginalTownInterface()

        # Hitboxes for UI click handling
        self.hitboxes: dict[str, pygame.Rect] = {}
        self.mouse_pos: tuple[int, int] = (0, 0)
        # Keep only the current viewport and NPC panel, including its logical
        # hitboxes: draw() clears the public hitbox map on every frame.
        self._modal_dim_surface: pygame.Surface | None = None
        self._modal_source_surface: pygame.Surface | None = None
        self._modal_cache_surface: pygame.Surface | None = None
        self._modal_cache_key: tuple | None = None
        self._modal_cache_hitboxes: dict[str, pygame.Rect] = {}

        # Fonts
        self.fonts: dict[int, pygame.font.Font] = {}
        self._init_fonts()

        # Visual assets
        self.ground_y: int = GROUND_Y
        self.world_width: int = LOBBY_WORLD_WIDTH
        self.background: pygame.Surface | None = None
        self.door_frames: list[pygame.Surface] = []
        self.door_frame_index: int = 0
        self.door_timer: float = 0.0
        self._level_previews: dict[int, pygame.Surface] = {}
        self._load_assets()

        # Map0 NPC layout.  These world x positions are taken from the
        # extracted Map0 background/labels (the original art is 2600 px wide):
        # 奥古斯汀, 悬赏告示板, 妮蒂亚, 艾路斯(仓库), 村长·霍根 and
        # 道格拉斯.  艾路斯使用原版的仓库交互面板。
        # village_bg crops 45 px from the top of Map0's 555.jpg (no resize).
        # Feet use each original button's visible bottom minus that crop.
        self.npcs: list[NPC] = [
            NPC(
                "skill",
                "奥古斯汀",
                "技能导师",
                335,
                "npc_skill.png",
                "找技能导师可以学习各系武器的主动、被动技能。",
                ground_y=297,
            ),
            NPC(
                "board",
                "悬赏任务",
                "悬赏告示板",
                690,
                "npc_board.png",
                "查看当前可接取的悬赏任务。",
                ground_y=495,
            ),
            NPC(
                "potion",
                "妮蒂亚",
                "药水商人",
                960,
                "npc_potion.png",
                "冒险前记得准备足够的生命和魔力药水。",
                ground_y=460,
            ),
            NPC(
                "storage",
                "艾路斯",
                "仓库管理员",
                1335,
                "npc_explorer.png",
                "仓库支持 1P 与 2P 之间的物品交换。",
                ground_y=379,
            ),
            NPC(
                "chief",
                "霍根",
                "村长",
                1495,
                "npc_chief.png",
                "欢迎回到勇者村。",
                ground_y=451,
            ),
            NPC(
                "equip",
                "道格拉斯",
                "装备商人",
                2415,
                "npc_equip.png",
                "可以进行装备强化、合成和宝石镶嵌。",
                ground_y=294,
            ),
        ]

    def _init_fonts(self) -> None:
        font_names = ["SimHei", "Microsoft YaHei", "WenQuanYi Micro Hei", "PingFang SC", None]
        for size in (11, 12, 13, 14, 15, 16, 18, 20, 22, 24, 26, 28):
            font = None
            for fname in font_names:
                try:
                    font = pygame.font.SysFont(fname, size)
                    if font:
                        break
                except Exception:
                    continue
            if not font:
                font = pygame.font.Font(None, size)
            self.fonts[size] = font

    def _load_assets(self) -> None:
        bg_path = _LOBBY_ASSET_DIR / "village_bg.png"
        if bg_path.is_file():
            try:
                self.background = pygame.image.load(str(bg_path)).convert()
            except Exception:
                self.background = None
        loading_checkpoint()

        if _DOOR_DIR.is_dir():
            for i in range(1, 17):
                loading_checkpoint()
                fpath = _DOOR_DIR / f"{i}.png"
                if fpath.is_file():
                    try:
                        self.door_frames.append(pygame.image.load(str(fpath)).convert_alpha())
                    except Exception:
                        pass

    def show_toast(self, message: str, duration: float = 2.0) -> None:
        self.toast_message = message
        self.toast_timer = duration

    def apply_player_skills(self, player) -> None:
        # Player.as enables jumpX2 when the learned general skill d1 is set.
        # Reapply it when a scene creates a new Player as well as after learning.
        player.max_jumps = 2 if self.double_jump_unlocked else 1

    def open_map(self) -> None:
        """goGameXX -> SelMap.Open(): close other panels and open page one."""
        if not SEL_MAP_ASSETS.loaded and hasattr(self.game, "_load_scene"):
            self.game._load_scene(self._open_map, "LOBBY")
        else:
            self._open_map()

    def _open_map(self) -> None:
        if self.game and getattr(self.game, "bag_modal", None):
            self.game._set_bag_open(False)
        self.map_page = 1
        self.sel_map.open(1)
        self.open_modal("sel_map")
        self.hitboxes.clear()

    def open_modal(self, name: str) -> None:
        self.active_modal = name
        self.hitboxes.clear()
        player = getattr(self.game, "player", None)
        if player:
            player.clear_input()

    def get_nearest_npc(self, player_x: float) -> tuple[NPC | None, float]:
        nearest = None
        min_dist = float("inf")
        for npc in self.npcs:
            dist = abs(player_x - npc.x)
            if dist < min_dist:
                min_dist = dist
                nearest = npc
        return nearest, min_dist

    def update(self, dt: float, keys: Any = None) -> str | tuple[str, int, str] | None:
        if self.active_modal != "sel_map":
            self.town_interface.update(dt)
        if self.toast_timer > 0:
            self.toast_timer = max(0.0, self.toast_timer - dt)

        # Update animated portal
        if self.door_frames:
            self.door_timer += dt
            if self.door_timer >= 0.08:
                self.door_timer = 0.0
                self.door_frame_index = (self.door_frame_index + 1) % len(self.door_frames)

        # Player owns action completion as well as movement in every scene.
        if self.game and hasattr(self.game, "player") and self.game.player:
            player = self.game.player
            bag_open = bool(self.game and getattr(self.game, "bag_modal", None) and self.game.bag_modal.is_open)
            if self.active_modal is None and not bag_open:
                player.update(
                    dt,
                    keys if keys is not None else pygame.key.get_pressed(),
                    world_width=LOBBY_WORLD_WIDTH,
                    platforms=[Platform(pygame.Rect(0, GROUND_Y, LOBBY_WORLD_WIDTH, 120), is_one_way=False)],
                )
                # Constrain player inside lobby bounds
                if player.rect.left < 50:
                    player.rect.left = 50
                    player.x = 50.0
                    player.vx = 0.0
                elif player.rect.right > LOBBY_WORLD_WIDTH - 60:
                    player.rect.right = LOBBY_WORLD_WIDTH - 60
                    player.x = float(player.rect.x)
                    player.vx = 0.0

            # Follow camera
            render_x, _render_y = player.render_position()
            target_cam = render_x + player.rect.width / 2 - WIDTH // 2
            max_cam = LOBBY_WORLD_WIDTH - WIDTH
            self.camera_x = max(0.0, min(float(max_cam), float(target_cam)))

        return None

    def handle_event(self, event: pygame.event.Event) -> tuple[str, Any, Any] | str | None:
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            return None

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.game and hasattr(self.game, "bag_modal") and self.game.bag_modal.is_open:
                    self.game.bag_modal.is_open = False
                    return None
                if self.active_modal == "sel_map":
                    if self.sel_map.handle_key(event.key) == "close_modal":
                        self.active_modal = None
                    return None
                if self.active_modal is not None:
                    self.active_modal = None
                    return None
                return "pause_menu"

            if self.active_modal == "sel_map" and event.key != pygame.K_m:
                res = self.sel_map.handle_key(event.key)
                if isinstance(res, tuple) and res[0] == "start_stage":
                    return res
                if res == "handled":
                    return None

            # Shortcut B: Toggle Bag Modal
            if event.key == pygame.K_b:
                return "toggle_bag"

            # Shortcut M: Open Map Selection Modal
            if event.key == pygame.K_m:
                if self.game and hasattr(self.game, "bag_modal"):
                    self.game.bag_modal.is_open = False
                if self.active_modal == "sel_map":
                    self.active_modal = None
                    self.sel_map.sub_panel = None
                else:
                    self.open_map()
                return None

            if self.game and getattr(getattr(self.game, "bag_modal", None), "is_open", False):
                return None

            # Map0 NPCs use mouse clicks. Keep Enter/Space as convenience
            # interactions; J belongs to the original player attack input.
            if self.active_modal is None and event.key in (pygame.K_RETURN, pygame.K_SPACE):
                if self.game and hasattr(self.game, "player") and self.game.player:
                    px = self.game.player.rect.centerx
                    # The rightmost Map0 door is the normal stage entrance.
                    # Keep the generous original interaction radius so a
                    # player standing at the edge of the platform can use it.
                    if abs(px - LOBBY_STAGE_PORTAL_X) < 120:
                        self.open_map()
                        return None
                    # Check nearest NPC
                    npc, dist = self.get_nearest_npc(px)
                    if npc and dist < 90:
                        self.open_modal(npc.id)
                        return None

            # Door.as uses Up near a portal. NPCs do not consume Up, which
            # must remain available for the player's rising attack.
            if self.active_modal is None and event.key in (pygame.K_w, pygame.K_UP):
                if self.game and hasattr(self.game, "player") and self.game.player:
                    px = self.game.player.rect.centerx
                    if abs(px - LOBBY_STAGE_PORTAL_X) < 120:
                        self.open_map()
                        return None

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mpos = event.pos
            if bool(getattr(getattr(self.game, "bag_modal", None), "is_open", False)):
                return None

            # If modal is open, handle modal hitboxes
            if self.active_modal is not None:
                return self._handle_modal_click(mpos)

            # Persistent bottom-right map selection button
            btn_rect = self.hitboxes.get("btn_map_select")
            if btn_rect and btn_rect.collidepoint(mpos):
                self.open_map()
                return None

            # Top HUD Bag button
            bag_rect = self.hitboxes.get("btn_bag")
            if bag_rect and bag_rect.collidepoint(mpos):
                return "toggle_bag"

            if self.hitboxes.get("dock_sys") and self.hitboxes["dock_sys"].collidepoint(mpos):
                return "pause_menu"
            if self.hitboxes.get("dock_pet") and self.hitboxes["dock_pet"].collidepoint(mpos):
                self.show_toast("宠物功能暂未开放")
                return None
            if self.hitboxes.get("dock_shop") and self.hitboxes["dock_shop"].collidepoint(mpos):
                self.show_toast("商城暂未开放，药水和装备可向城镇商人购买")
                return None
            if self.game:
                for index in range(3):
                    rect = self.hitboxes.get(f"hud_item_{index}")
                    if rect and rect.collidepoint(mpos):
                        self.game._use_quick_item(index)
                        return None
                for index in range(4):
                    rect = self.hitboxes.get(f"hud_skill_{index}")
                    if rect and rect.collidepoint(mpos):
                        self.game._trigger_skill_slot(index)
                        return None

            # Click on Door
            door_rect = self.hitboxes.get("door_hitbox")
            if door_rect and door_rect.collidepoint(mpos):
                self.open_map()
                return None

            # Click on NPCs
            for npc in self.npcs:
                n_rect = self.hitboxes.get(f"npc_{npc.id}")
                if n_rect and n_rect.collidepoint(mpos):
                    self.open_modal(npc.id)
                    return None

        return None

    def _handle_modal_click(self, pos: tuple[int, int]) -> tuple[str, Any, Any] | str | None:
        if self.active_modal == "sel_map":
            return self.sel_map.handle_click(pos, self.hitboxes)

        # Close button
        if self.hitboxes.get("modal_close") and self.hitboxes["modal_close"].collidepoint(pos):
            self.active_modal = None
            return None

        if self.active_modal == "potion":
            if self.hitboxes.get("buy_hp_small") and self.hitboxes["buy_hp_small"].collidepoint(pos):
                if self.gold >= 50:
                    self.gold -= 50
                    self.potions["hp"] += 1
                    self.show_toast("购买成功！小型生命药水 +1")
                else:
                    self.show_toast("金币不足！需要 50 金币")
            elif self.hitboxes.get("buy_mp_small") and self.hitboxes["buy_mp_small"].collidepoint(pos):
                if self.gold >= 50:
                    self.gold -= 50
                    self.potions["mp"] += 1
                    self.show_toast("购买成功！小型魔力药水 +1")
                else:
                    self.show_toast("金币不足！需要 50 金币")
            elif self.hitboxes.get("buy_hp_large") and self.hitboxes["buy_hp_large"].collidepoint(pos):
                if self.gold >= 120:
                    self.gold -= 120
                    self.potions["hp"] += 3
                    self.show_toast("购买成功！强效生命药水 (x3) +3")
                else:
                    self.show_toast("金币不足！需要 120 金币")

        elif self.active_modal == "skill":
            if self.hitboxes.get("upgrade_whirlwind") and self.hitboxes["upgrade_whirlwind"].collidepoint(pos):
                if self.gold >= 100:
                    self.gold -= 100
                    self.skills["whirlwind"] += 1
                    self.show_toast(f"升级成功！旋风斩提升至 Lv.{self.skills['whirlwind']}")
                else:
                    self.show_toast("金币不足！升级需 100 金币")
            elif self.hitboxes.get("upgrade_thrust") and self.hitboxes["upgrade_thrust"].collidepoint(pos):
                if self.gold >= 100:
                    self.gold -= 100
                    self.skills["thrust"] += 1
                    self.show_toast(f"升级成功！突刺提升至 Lv.{self.skills['thrust']}")
                else:
                    self.show_toast("金币不足！升级需 100 金币")

        elif self.active_modal == "chief":
            if self.hitboxes.get("claim_chief_gift") and self.hitboxes["claim_chief_gift"].collidepoint(pos):
                if not self.chief_gift_claimed:
                    self.chief_gift_claimed = True
                    self.gold += 300
                    self.potions["hp"] += 2
                    self.potions["mp"] += 2
                    self.show_toast("领取成功！金币 +300，生命/魔力药水各 +2！")
                else:
                    self.show_toast("村长的新手支援已领取过了噢！")

        elif self.active_modal == "storage":
            if self.hitboxes.get("storage_take") and self.hitboxes["storage_take"].collidepoint(pos):
                if self.storage_items:
                    item = self.storage_items.pop(0)
                    self.show_toast(f"已取出: {item}")
                else:
                    self.show_toast("仓库当前暂无其他物品")

        return None

    def _f(self, size: int, s: float) -> pygame.font.Font:
        if abs(s - 1.0) < 0.02 and size in self.fonts:
            return self.fonts[size]
        return get_scaled_cjk_font(size, s)

    def draw(
        self,
        surface: pygame.Surface,
        draw_player_fn: Callable[[float], None] | None = None,
        *,
        render_scale: float = 1.0,
    ) -> None:
        s = max(0.5, float(render_scale))
        self.hitboxes.clear()
        surface.fill((44, 28, 24))

        # 1. Background (Lanczos-cached at physical HiDPI scale; 1:1 untouched when s == 1.0)
        if self.background:
            bg_w, bg_h = self.background.get_size()
            if abs(s - 1.0) < 0.005:
                cam_ix = round(self.camera_x)
                surface.blit(self.background, (-cam_ix, 0))
                if bg_h < HEIGHT:
                    strip_h = HEIGHT - bg_h
                    vis_w = min(WIDTH, max(0, bg_w - cam_ix))
                    if vis_w > 0 and bg_h >= strip_h:
                        strip = self.background.subsurface((cam_ix, bg_h - strip_h, vis_w, strip_h))
                        surface.blit(strip, (0, bg_h))
            else:
                phys_bg_w, phys_bg_h = round(bg_w * s), round(bg_h * s)
                scaled_bg = scale_surface_cached(self.background, (phys_bg_w, phys_bg_h), sharpen=0.40)
                cam_px = round(self.camera_x * s)
                surface.blit(scaled_bg, (-cam_px, 0))
                sh_phys = surface.get_height()
                sw_phys = surface.get_width()
                if phys_bg_h < sh_phys:
                    strip_h = sh_phys - phys_bg_h
                    vis_w = min(sw_phys, max(0, phys_bg_w - cam_px))
                    if vis_w > 0 and phys_bg_h >= strip_h:
                        strip = scaled_bg.subsurface((cam_px, phys_bg_h - strip_h, vis_w, strip_h))
                        surface.blit(strip, (0, phys_bg_h))
        else:
            surface.fill((30, 24, 28))
            pygame.draw.rect(surface, (46, 38, 33), scale_rect((0, GROUND_Y, WIDTH, HEIGHT - GROUND_Y), s))
            pygame.draw.rect(surface, (110, 85, 60), scale_rect((0, GROUND_Y, WIDTH, 6), s))
            for gx in range(0, WIDTH + 40, 48):
                offset_x = gx - int(self.camera_x) % 48
                pygame.draw.line(
                    surface,
                    (60, 50, 44),
                    scale_point((offset_x, GROUND_Y + 8), s),
                    scale_point((offset_x - 18, HEIGHT), s),
                    max(2, round(2 * s)),
                )

        # 3. Map0's fixed W entrances
        self._draw_door(surface, s)

        # 4. NPCs
        self._draw_npcs(surface, s)

        # 5. Player
        if draw_player_fn is not None:
            draw_player_fn(self.camera_x)

        # Original NPC over states include their own dialogue/hover artwork.

        # 7. Persistent HUD (Top bar and Bottom-Right Map Selection Button)
        self._draw_hud(surface, s)

        # 8. Modal Dialog (if open)
        if self.active_modal is not None:
            self._draw_modal(surface, s)

        # 9. Explicit action feedback also remains visible over service panels.
        if self.toast_timer > 0 and self.toast_message:
            toast_surf = self._f(16, s).render(self.toast_message, True, (255, 230, 150))
            surface.blit(toast_surf, toast_surf.get_rect(center=(round(480*s),round(400*s))))

    def _draw_door(self, surface: pygame.Surface, s: float = 1.0) -> None:
        """Draw the four animated W entrances present in the original Map0.

        The upper-left door sits on the raised skill platform, hence its
        small negative y offset.  Only the rightmost door receives the stage
        hitbox; the other doors are visual town shortcuts and are handled by
        their respective unlock systems in the original SWF.
        """
        blocked = self.active_modal is not None or bool(getattr(getattr(self.game, "bag_modal", None), "is_open", False))
        for portal_id, world_x, y_offset in LOBBY_PORTALS:
            door_x = world_x - self.camera_x
            if self.door_frames:
                frame = self.door_frames[self.door_frame_index]
                dw, dh = frame.get_size()
                bottom_y = GROUND_Y + y_offset
                screen_rect = pygame.Rect(round(door_x - dw / 2), bottom_y - dh, dw, dh)
                if -150 < screen_rect.right and screen_rect.left < WIDTH + 150:
                    phys_rect = scale_rect(screen_rect, s)
                    glow_val = int(120 + 80 * math.sin(pygame.time.get_ticks() / 250.0))
                    pad_g = round(15 * s)
                    glow_surf = pygame.Surface((phys_rect.w + pad_g * 2, phys_rect.h + pad_g * 2), pygame.SRCALPHA)
                    pygame.draw.ellipse(
                        glow_surf,
                        (255, 190, 80, max(0, min(255, glow_val // 3))),
                        glow_surf.get_rect(),
                    )
                    surface.blit(glow_surf, (phys_rect.x - pad_g, phys_rect.y - pad_g))
                    surface.blit(scale_surface_cached(frame, phys_rect.size), phys_rect)
                    if portal_id == "stage_gate" and not blocked:
                        self.hitboxes["door_hitbox"] = ContentHitbox(
                            screen_rect, border_radius=12, tag="door_hitbox"
                        )
            else:
                d_rect = pygame.Rect(round(door_x - 45), GROUND_Y - 140 + y_offset, 90, 140)
                phys_d = scale_rect(d_rect, s)
                pygame.draw.rect(surface, (70, 45, 100), phys_d, border_radius=round(8 * s))
                pygame.draw.rect(surface, (200, 160, 255), phys_d, max(2, round(3 * s)), border_radius=round(8 * s))
                if portal_id == "stage_gate" and not blocked:
                    self.hitboxes["door_hitbox"] = ContentHitbox(d_rect, border_radius=8, tag="door_hitbox")

    def _draw_npcs(self, surface: pygame.Surface, s: float = 1.0) -> None:
        blocked = self.active_modal is not None or bool(getattr(getattr(self.game, "bag_modal", None), "is_open", False))
        for npc in self.npcs:
            screen_x = npc.rect.x - self.camera_x
            screen_rect = pygame.Rect(round(screen_x), npc.rect.y, npc.rect.width, npc.rect.height)
            if -100 < screen_rect.right and screen_rect.left < WIDTH + 100:
                phys_rect = scale_rect(screen_rect, s)
                sh_w, sh_h = round(50 * s), max(4, round(11 * s))
                sh_surf = pygame.Surface((sh_w, sh_h), pygame.SRCALPHA)
                pygame.draw.ellipse(sh_surf, (8, 10, 18, 72), (0, 0, sh_w, sh_h))
                surface.blit(sh_surf, (phys_rect.centerx - sh_w // 2, round((npc.ground_y - 6) * s)))
                # Keep the original over-state speech bubble above the service
                # labels, just as the button art overlays the map's text.
                label_y = max(4, round((npc.rect.top - 27) * s))
                center_x = round(screen_rect.centerx * s)
                _crisp_text(surface, npc.name, self._f(13, s), (center_x, label_y), (250, 250, 245), centered=True)
                _crisp_text(surface, f"[{npc.title}]", self._f(11, s), (center_x, label_y + round(14 * s)), (255, 220, 0), centered=True)
                if npc.image:
                    relative = npc.hitbox
                    hitbox = ContentHitbox(pygame.Rect(relative).move(screen_rect.topleft),
                                          mask=relative.mask, tag=f"npc_{npc.id}")
                    hovered = not blocked and hitbox.collidepoint(self.mouse_pos)
                    pressed = getattr(self.game, "_pointer_press", None) == ("LOBBY", ("town", None, None), f"npc_{npc.id}")
                    state = "down" if hovered and pressed else "hover" if hovered else "up"
                    art = npc.states.get(state, npc.image)
                    position = (screen_rect.x + npc.state_offset[0], screen_rect.y + npc.state_offset[1]) if npc.states else screen_rect.topleft
                    rect = scale_rect((*position, *art.get_size()), s)
                    surface.blit(scale_surface_cached(art, rect.size), rect)
                    if not blocked:
                        self.hitboxes[f"npc_{npc.id}"] = hitbox
                else:
                    pygame.draw.rect(surface, (80, 60, 50), phys_rect, border_radius=round(6 * s))
                    _crisp_text(surface, npc.name[:2], self._f(14, s), phys_rect.center, (240, 220, 180), centered=True)
                    if not blocked:
                        self.hitboxes[f"npc_{npc.id}"] = ContentHitbox(screen_rect, border_radius=6, tag=f"npc_{npc.id}")

    def _draw_hud(self, surface: pygame.Surface, s: float = 1.0) -> None:
        # SelMap.Open closes Play_Interface until the world map is dismissed.
        if self.active_modal == "sel_map":
            return
        bag_open = bool(self.game and getattr(self.game, "bag_modal", None)
                        and self.game.bag_modal.is_open)
        blocked = self.active_modal is not None or bag_open
        if self.game and hasattr(self.game, "hud"):
            self.game.hud.draw_lobby_status(
                surface, self.game.player, self.game.inventory, self.hitboxes,
                self.fonts, dt=getattr(self.game, "_last_dt", 0.0),
                mouse_pos=self.mouse_pos, bag_open=blocked, ui_scale=s,
            )
        self.town_interface.draw(surface, self.hitboxes, self.mouse_pos,
                                 ui_scale=s, interactive=not blocked)
        if blocked:
            for key in tuple(self.hitboxes):
                if key.startswith(("hud_item_", "hud_skill_")):
                    self.hitboxes.pop(key, None)

    def _draw_modal(self, surface: pygame.Surface, s: float = 1.0) -> None:
        self.hitboxes.pop("door_hitbox", None)
        self.hitboxes.pop("btn_map_select", None)
        for k in tuple(self.hitboxes):
            if k.startswith("npc_"):
                self.hitboxes.pop(k, None)

        size = surface.get_size()
        if self._modal_dim_surface is None or self._modal_dim_surface.get_size() != size:
            self._modal_dim_surface = pygame.Surface(size, pygame.SRCALPHA)
            self._modal_dim_surface.fill((0, 0, 0, 180))
        surface.blit(self._modal_dim_surface, (0, 0))

        if self.active_modal == "sel_map":
            self._draw_sel_map_modal(surface, s)
            return

        native = abs(s - 1.0) < 0.005
        state = (size, native, self._npc_modal_state())
        cache_key = (state, self._npc_modal_hover_state())
        if cache_key != self._modal_cache_key:
            source_size = size if native else (WIDTH, HEIGHT)
            if self._modal_source_surface is None or self._modal_source_surface.get_size() != source_size:
                self._modal_source_surface = pygame.Surface(source_size, pygame.SRCALPHA)
            target = self._modal_source_surface
            target.fill((0, 0, 0, 0))
            # Panel drawing produces its own hitboxes even on a frame whose
            # world hitboxes have already been populated. Do not cache those.
            frame_hitboxes = self.hitboxes
            self.hitboxes = {}
            try:
                self._draw_npc_modal(target)
                panel_hitboxes = self.hitboxes
            finally:
                self.hitboxes = frame_hitboxes
            # Native panels retain opaque backgrounds and original text
            # blending; larger viewports use the original scaling operation.
            self._modal_cache_surface = target if native else pygame.transform.smoothscale(target, size)
            self._modal_cache_hitboxes = panel_hitboxes
            self._modal_cache_key = (state, self._npc_modal_hover_state())
        surface.blit(self._modal_cache_surface, (0, 0))
        self.hitboxes.update(self._modal_cache_hitboxes)

    def _npc_modal_state(self) -> tuple:
        """Values rendered by the current panel, excluding pointer position."""
        if self.active_modal == "potion":
            values = (self.gold, self.potions["hp"], self.potions["mp"])
        elif self.active_modal == "skill":
            values = (self.gold, self.skills["whirlwind"], self.skills["thrust"],
                      self.double_jump_unlocked)
        elif self.active_modal == "storage":
            values = tuple(self.storage_items[:6])
        elif self.active_modal == "chief":
            values = (self.chief_gift_claimed,)
        else:
            values = ()
        fonts = tuple((size, font, font.get_bold(), font.get_italic(),
                       font.get_underline(), font.get_strikethrough())
                      for size, font in self.fonts.items())
        return self.active_modal, values, fonts

    def _npc_modal_hover_state(self) -> tuple[str, ...]:
        # The existing panel visuals use rectangular hover tests, even where
        # click hitboxes have rounded corners. Keep those two rules intact.
        return tuple(name for name, hitbox in self._modal_cache_hitboxes.items()
                     if pygame.Rect(hitbox).collidepoint(self.mouse_pos))

    def _draw_npc_modal(self, target: pygame.Surface) -> None:
        if self.active_modal == "potion":
            self._draw_potion_modal(target)
        elif self.active_modal == "skill":
            self._draw_skill_modal(target)
        elif self.active_modal == "storage":
            self._draw_storage_modal(target)
        elif self.active_modal == "chief":
            self._draw_chief_modal(target)
        elif self.active_modal == "board":
            self._draw_board_modal(target)
        elif self.active_modal == "equip":
            self._draw_equip_modal(target)
        elif self.active_modal == "explorer":
            self._draw_explorer_modal(target)

    def _draw_sel_map_modal(self, surface: pygame.Surface, s: float = 1.0) -> None:
        if abs(s - 1.0) < 0.005:
            self.sel_map.draw(surface, self.hitboxes, self.fonts, self.mouse_pos)
            return
        raw_hbs: dict[str, pygame.Rect] = {}
        self.sel_map.draw(surface, raw_hbs, self.fonts, scale_point(self.mouse_pos, s))
        for k, hb in raw_hbs.items():
            log_r = pygame.Rect(
                round(hb.x / s),
                round(hb.y / s),
                max(1, round(hb.w / s)),
                max(1, round(hb.h / s)),
            )
            self.hitboxes[k] = ContentHitbox(
                log_r,
                mask=getattr(hb, "mask", None),
                border_radius=max(0, round(getattr(hb, "border_radius", 0) / s)),
                tag=getattr(hb, "tag", k),
            )

    def _draw_potion_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 400)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "药水商人 · 妮蒂亚 (Supplies Shop)", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "“冒险前备足药水，才能保住性命噢！”", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))
        _crisp_text(surface, f"当前背包: 生命药水 x{self.potions['hp']}  魔力药水 x{self.potions['mp']}  |  持有金币: {self.gold}", self.fonts[13], (frame.x + 32, frame.y + 82), (255, 215, 110))

        # Close [X]
        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = close_btn

        # Items
        items = [
            ("buy_hp_small", "小型生命药水", "立即恢复 100 点生命值", "50 金币", self.gold >= 50),
            ("buy_mp_small", "小型魔力药水", "立即恢复 50 点魔力值", "50 金币", self.gold >= 50),
            ("buy_hp_large", "特制生命秘药 (x3)", "补充 3 瓶高浓度生命药水", "120 金币", self.gold >= 120),
        ]
        for idx, (btn_name, name, desc, cost, can_afford) in enumerate(items):
            row_y = frame.y + 120 + idx * 80
            item_box = pygame.Rect(frame.x + 30, row_y, 540, 68)
            pygame.draw.rect(surface, (54, 35, 30), item_box, border_radius=8)
            pygame.draw.rect(surface, (140, 95, 55), item_box, 1, border_radius=8)

            _crisp_text(surface, name, self.fonts[16], (item_box.x + 18, item_box.y + 12), (255, 230, 160))
            _crisp_text(surface, desc, self.fonts[12], (item_box.x + 18, item_box.y + 38), (200, 190, 180))

            buy_btn = pygame.Rect(item_box.right - 120, item_box.y + 16, 100, 36)
            b_hov = buy_btn.collidepoint(self.mouse_pos)
            pygame.draw.rect(surface, (110, 55, 22) if (can_afford and b_hov) else (70, 38, 24), buy_btn, border_radius=6)
            pygame.draw.rect(surface, (255, 205, 95) if can_afford else (110, 80, 55), buy_btn, 2 if (can_afford and b_hov) else 1, border_radius=6)
            _crisp_text(surface, f"购买 ({cost})", self.fonts[12], buy_btn.center, (255, 235, 180) if can_afford else (160, 140, 120), centered=True)
            self.hitboxes[btn_name] = ContentHitbox(buy_btn, border_radius=6, tag=btn_name)

    def _draw_skill_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 400)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "技能导师 · 奥古斯汀 (Skill Mentor)", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "“打磨你的剑意！熟练掌握每个招式才能克敌制胜。”", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))
        _crisp_text(surface, f"当前持有金币: {self.gold}  |  转职状态: 见习剑士 (Lv.25 可转职)", self.fonts[13], (frame.x + 32, frame.y + 82), (255, 215, 110))

        # Close [X]
        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        skills_list = [
            ("upgrade_whirlwind", f"主动技能 · 旋风斩 (Lv.{self.skills['whirlwind']})", "周身回旋剑气攻击，伤害与范围随等级提升", "100 金币", self.gold >= 100),
            ("upgrade_thrust", f"主动技能 · 疾风突刺 (Lv.{self.skills['thrust']})", "破甲突刺强击，有效击穿霸体怪物防御", "100 金币", self.gold >= 100),
            ("learn_double_jump", "通用技能 · 二段跳 (空中跳跃)", "已掌握", "已掌握", False),
        ]
        for idx, (btn_name, name, desc, cost, active) in enumerate(skills_list):
            row_y = frame.y + 120 + idx * 80
            item_box = pygame.Rect(frame.x + 30, row_y, 540, 68)
            pygame.draw.rect(surface, (54, 35, 30), item_box, border_radius=8)
            pygame.draw.rect(surface, (140, 95, 55), item_box, 1, border_radius=8)

            _crisp_text(surface, name, self.fonts[16], (item_box.x + 18, item_box.y + 12), (255, 230, 160))
            _crisp_text(surface, desc, self.fonts[12], (item_box.x + 18, item_box.y + 38), (200, 190, 180))

            btn = pygame.Rect(item_box.right - 120, item_box.y + 16, 100, 36)
            b_hov = btn.collidepoint(self.mouse_pos)
            pygame.draw.rect(surface, (110, 55, 22) if (active and b_hov) else (70, 38, 24), btn, border_radius=6)
            pygame.draw.rect(surface, (255, 205, 95) if active else (110, 80, 55), btn, 2 if (active and b_hov) else 1, border_radius=6)
            label = "已掌握" if (btn_name == "learn_double_jump" and self.double_jump_unlocked) else f"升级 ({cost})"
            _crisp_text(surface, label, self.fonts[12], btn.center, (255, 235, 180) if active else (160, 140, 120), centered=True)
            if active:
                self.hitboxes[btn_name] = ContentHitbox(btn, border_radius=6, tag=btn_name)

    def _draw_storage_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 380)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "城镇公共仓库 (Storage)", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "安全存放贵重装备与宝石，支持 1P / 2P 跨角色物品互通。", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))

        # Close [X]
        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        # Content Box
        list_box = pygame.Rect(frame.x + 30, frame.y + 90, 540, 200)
        pygame.draw.rect(surface, (25, 18, 16), list_box, border_radius=8)
        pygame.draw.rect(surface, (120, 80, 45), list_box, 1, border_radius=8)

        if self.storage_items:
            for idx, item in enumerate(self.storage_items[:6]):
                _crisp_text(surface, f"[{idx + 1}] {item}", self.fonts[14], (list_box.x + 16, list_box.y + 16 + idx * 30), (240, 225, 190))
        else:
            _crisp_text(surface, "(仓库目前是空的)", self.fonts[14], list_box.center, (160, 140, 120), centered=True)

        take_btn = pygame.Rect(frame.x + 30, frame.y + 310, 130, 36)
        b_hov = take_btn.collidepoint(self.mouse_pos)
        pygame.draw.rect(surface, (100, 50, 22) if b_hov else (65, 35, 22), take_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 160, 80), take_btn, 1, border_radius=6)
        _crisp_text(surface, "取出首件物品", self.fonts[13], take_btn.center, (255, 230, 170), centered=True)
        self.hitboxes["storage_take"] = ContentHitbox(take_btn, border_radius=6, tag="storage_take")

    def _draw_chief_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 360)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "村长 · 德拉普", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))

        # Close [X]
        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        dialogue_lines = [
            "“年轻的勇者啊，看到你通过试炼并回到村庄，我感到无比欣慰。”",
            "“如今魔王苏醒，周遭的森林与熔岩古殿到处是狂暴的恶魔爪牙。”",
            "“在村里找妮蒂亚备好药水，向奥古斯汀大师强化技能。”",
            "“随时通过村庄最右侧传送大门，或屏幕右下角的【地图选择】出征！”",
        ]
        for idx, line in enumerate(dialogue_lines):
            _crisp_text(surface, line, self.fonts[13], (frame.x + 30, frame.y + 70 + idx * 28), (240, 220, 190))

        gift_btn = pygame.Rect(frame.x + 30, frame.y + 280, 180, 40)
        g_hov = gift_btn.collidepoint(self.mouse_pos)
        can_claim = not self.chief_gift_claimed
        pygame.draw.rect(surface, (120, 60, 20) if (can_claim and g_hov) else (70, 40, 24), gift_btn, border_radius=6)
        pygame.draw.rect(surface, (255, 215, 100) if can_claim else (120, 90, 60), gift_btn, 2 if can_claim else 1, border_radius=6)
        label = "已领取村长赠礼" if self.chief_gift_claimed else "领取新手补给礼包"
        _crisp_text(surface, label, self.fonts[14], gift_btn.center, (255, 235, 180) if can_claim else (160, 140, 120), centered=True)
        self.hitboxes["claim_chief_gift"] = ContentHitbox(gift_btn, border_radius=6, tag="claim_chief_gift")

    def _draw_board_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 360)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "勇者村 · 悬赏告示板 (Wanted Board)", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "每日悬赏目标 (击破关卡对应首领即可自动结算丰厚赏金)", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))

        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        bounties = [
            ("【悬赏目标 1】 幽林双头巨蜥", "出没区域: 第 1 关 · 幽林试炼", "赏金: 500 金币  |  击杀点数 +100"),
            ("【悬赏目标 2】 烈焰暴君 · 龙魔使", "出没区域: 第 2 关 · 烈焰殿堂", "赏金: 1000 金币  |  击杀点数 +250"),
        ]
        for idx, (b_title, b_loc, b_rew) in enumerate(bounties):
            row_y = frame.y + 100 + idx * 90
            box = pygame.Rect(frame.x + 30, row_y, 540, 72)
            pygame.draw.rect(surface, (50, 32, 26), box, border_radius=8)
            pygame.draw.rect(surface, (140, 95, 55), box, 1, border_radius=8)
            _crisp_text(surface, b_title, self.fonts[16], (box.x + 16, box.y + 12), (255, 220, 140))
            _crisp_text(surface, b_loc, self.fonts[12], (box.x + 16, box.y + 36), (210, 195, 180))
            _crisp_text(surface, b_rew, self.fonts[12], (box.right - 220, box.y + 36), (255, 210, 100))

    def _draw_equip_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 360)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "装备商人 · 道格拉斯 (Blacksmith)", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "“打造利刃、精炼强化、宝石镶嵌，样样精通！”", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))

        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        features = [
            ("装备强化", "消耗强化石提升武器/防具基础攻击与防御属性"),
            ("宝石镶嵌", "在装备插槽中注入属性宝石（火焰攻击、暴击伤害）"),
            ("装备制作", "使用关卡BOSS掉落的稀有图纸与金属铸造神兵"),
        ]
        for idx, (title, desc) in enumerate(features):
            row_y = frame.y + 95 + idx * 75
            box = pygame.Rect(frame.x + 30, row_y, 540, 62)
            pygame.draw.rect(surface, (50, 32, 26), box, border_radius=8)
            pygame.draw.rect(surface, (140, 95, 55), box, 1, border_radius=8)
            _crisp_text(surface, title, self.fonts[15], (box.x + 16, box.y + 10), (255, 220, 140))
            _crisp_text(surface, desc, self.fonts[12], (box.x + 16, box.y + 34), (200, 185, 175))

    def _draw_explorer_modal(self, surface: pygame.Surface) -> None:
        frame = pygame.Rect(180, 70, 600, 320)
        pygame.draw.rect(surface, (40, 26, 22), frame, border_radius=12)
        pygame.draw.rect(surface, (200, 145, 75), frame, 3, border_radius=12)

        _crisp_text(surface, "探险家 · 贝尔", self.fonts[22], (frame.x + 30, frame.y + 24), (255, 225, 150))
        _crisp_text(surface, "“那存在于深海的皇族遗迹，令我永生难忘……”", self.fonts[13], (frame.x + 32, frame.y + 56), (220, 200, 180))

        close_btn = pygame.Rect(frame.right - 44, frame.y + 16, 28, 28)
        pygame.draw.rect(surface, (70, 30, 25), close_btn, border_radius=6)
        pygame.draw.rect(surface, (220, 140, 80), close_btn, 1, border_radius=6)
        _crisp_text(surface, "×", self.fonts[18], close_btn.center, (255, 230, 180), centered=True)
        self.hitboxes["modal_close"] = ContentHitbox(close_btn, border_radius=6, tag="modal_close")

        _crisp_text(surface, "远古遗迹考察中：当收集到全部女神像碎片后，将在此开启远古秘境。", self.fonts[13], (frame.x + 32, frame.y + 110), (240, 220, 180))
        _crisp_text(surface, "当前可以先在右侧传送门出征挑战【幽林试炼】与【烈焰殿堂】！", self.fonts[13], (frame.x + 32, frame.y + 145), (255, 210, 100))
