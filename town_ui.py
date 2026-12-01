"""Play_Interface's town controls, using original artwork and hit states."""

from __future__ import annotations

import json
from pathlib import Path
import random

import pygame

from hidpi import get_scaled_cjk_font, scale_rect, scale_surface_cached
from ui_hitbox import ContentHitbox


ASSET_DIR = Path(__file__).resolve().parent / "python_assets" / "town_ui"
BUTTON_KEYS = {
    "map_select": "btn_map_select",
    "pet": "dock_pet",
    "bag": "btn_bag",
    "system": "dock_sys",
    "shop": "dock_shop",
}


class OriginalTownInterface:
    def __init__(self):
        self.manifest = json.loads((ASSET_DIR / "manifest.json").read_text("utf-8"))
        self.images: dict[str, pygame.Surface] = {}
        self.buttons: dict[str, ContentHitbox] = {}
        self.pressed_button: str | None = None
        self.tip_elapsed = 0.0
        self.tip_index: int | None = None
        self._ticker_cache_key: tuple | None = None
        self._ticker_text: pygame.Surface | None = None
        self._ticker_stroke: pygame.Surface | None = None
        for name, info in self.manifest["buttons"].items():
            for path in info["states"].values():
                self._image(path)
            hit = self._image(info["states"]["hit"])
            x, y, _w, _h = info["rect"]
            key = BUTTON_KEYS[name]
            self.buttons[key] = ContentHitbox.from_surface(hit, (round(x), round(y)), min_alpha=1, tag=key)
        for info in self.manifest["backgrounds"]:
            self._image(info["image"])

    def _image(self, path: str) -> pygame.Surface:
        if path not in self.images:
            image = pygame.image.load(str(ASSET_DIR / path))
            if pygame.display.get_surface() is not None:
                image = image.convert_alpha()
            self.images[path] = image
        return self.images[path]

    def update(self, dt: float):
        tips = self.manifest.get("ticker", {})
        messages = tips.get("messages", [])
        if not messages:
            return
        self.tip_elapsed += max(0.0, dt)
        interval = tips.get("interval_ticks", 135) / tips.get("source_fps", 27)
        while self.tip_elapsed >= interval:
            self.tip_elapsed -= interval
            self.tip_index = random.randrange(len(messages))

    def draw(self, surface, hitboxes, mouse_pos, *, ui_scale=1.0, interactive=True):
        for info in self.manifest["backgrounds"]:
            rect = scale_rect(info["rect"], ui_scale)
            surface.blit(scale_surface_cached(self._image(info["image"]), rect.size), rect)
        for name, info in self.manifest["buttons"].items():
            key = BUTTON_KEYS[name]
            hitbox = self.buttons[key]
            hovered = interactive and hitbox.collidepoint(mouse_pos)
            state = "down" if hovered and self.pressed_button == key else "hover" if hovered else "up"
            rect = scale_rect(info["rect"], ui_scale)
            surface.blit(scale_surface_cached(self._image(info["states"][state]), rect.size), rect)
            if interactive:
                hitboxes[key] = hitbox

        tips = self.manifest.get("ticker", {})
        messages = tips.get("messages", [])
        if messages:
            field = tips.get("field", {})
            rect = scale_rect(field.get("rect", (165, 4, 610, 20)), ui_scale)
            font = get_scaled_cjk_font(field.get("font_size", 12), ui_scale)
            message = (messages[self.tip_index] if self.tip_index is not None
                       else field.get("default_text", messages[0]))
            color = field.get("color", (255, 255, 255))
            glow = field.get("glow", {}).get("color", (0, 51, 102))
            cache_key = (message, font, ui_scale, tuple(pygame.Color(color)),
                         tuple(pygame.Color(glow)), font.get_bold(), font.get_italic(),
                         font.get_underline(), font.get_strikethrough())
            if cache_key != self._ticker_cache_key:
                # Retain only the current message. Keep the separate surfaces
                # so the original outline blits and alpha blending stay exact.
                self._ticker_text = font.render(message, True, color)
                self._ticker_stroke = font.render(message, True, glow)
                self._ticker_cache_key = cache_key
            text = self._ticker_text
            stroke = self._ticker_stroke
            old_clip = surface.get_clip()
            surface.set_clip(old_clip.clip(rect))
            position = text.get_rect(midtop=(rect.centerx, rect.top + round(2 * ui_scale)))
            step = max(1, round(ui_scale))
            for dx, dy in ((-step, 0), (step, 0), (0, -step), (0, step)):
                surface.blit(stroke, position.move(dx, dy))
            surface.blit(text, position)
            surface.set_clip(old_clip)

    def pointer_down(self, pos):
        self.pressed_button = next((key for key, hitbox in self.buttons.items() if hitbox.collidepoint(pos)), None)
        return self.pressed_button

    def pointer_up(self):
        self.pressed_button = None
