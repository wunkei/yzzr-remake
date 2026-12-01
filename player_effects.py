"""Player-owned world effects from the original NewMC timeline."""
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

import pygame

from hidpi import scale_surface_cached

ASSET_DIR = Path(__file__).resolve().parent / "python_assets" / "double_jump"
LOGIC_FPS = 27


@lru_cache(maxsize=1)
def double_jump_manifest():
    return json.loads((ASSET_DIR / "manifest.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=6)
def double_jump_image(frame):
    data = double_jump_manifest()["frames"][str(frame)]
    image = pygame.image.load(str(ASSET_DIR / data["image"]))
    return image.convert_alpha() if pygame.display.get_surface() is not None else image


@lru_cache(maxsize=36)
def _inverse_screen_image(frame, scale):
    image = double_jump_image(frame)
    if abs(scale - 1.0) > 1e-6:
        image = scale_surface_cached(image, (max(1, round(image.get_width() * scale)),
                                             max(1, round(image.get_height() * scale))))
    # Flash's source child uses SCREEN (PlaceObject3 blendMode=4). Flatten
    # source alpha onto black, then cache 255-src for the screen equation.
    rgb = pygame.Surface(image.get_size())
    rgb.fill((0, 0, 0))
    rgb.blit(image, (0, 0))
    inverse = pygame.Surface(image.get_size())
    inverse.fill((255, 255, 255))
    inverse.blit(rgb, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    return inverse


def _screen_blit(surface, inverse, position):
    bounds = inverse.get_rect(topleft=position)
    clipped = bounds.clip(surface.get_clip()).clip(surface.get_rect())
    if not clipped.width or not clipped.height:
        return
    background = pygame.Surface(clipped.size)
    background.fill((255, 255, 255))
    background.blit(surface, (0, 0), clipped, special_flags=pygame.BLEND_RGB_SUB)
    source_rect = pygame.Rect(clipped.x - bounds.x, clipped.y - bounds.y, *clipped.size)
    background.blit(inverse, (0, 0), source_rect, special_flags=pygame.BLEND_RGB_MULT)
    result = pygame.Surface(clipped.size)
    result.fill((255, 255, 255))
    result.blit(background, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    surface.blit(result, clipped.topleft)


@dataclass
class DoubleJumpBurst:
    x: float
    y: float
    age: float = 0.0

    @property
    def frame(self):
        return 1 + int(self.age * LOGIC_FPS + 1e-9)


class PlayerEffects:
    def __init__(self):
        self.items: list[DoubleJumpBurst] = []

    def double_jump(self, x, y):
        # NewMC.Open uses the player's world root once; the burst does not
        # follow the player or mirror when the player turns around.
        self.items.append(DoubleJumpBurst(float(x), float(y)))

    def clear(self):
        self.items.clear()

    def update(self, dt):
        if not self.items:
            return
        for effect in self.items:
            effect.age += max(0.0, dt)
        # NewMC.Over removes the clip when it reaches its final (sixth) frame.
        final_frame = double_jump_manifest()["frame_count"]
        self.items[:] = [effect for effect in self.items if effect.frame < final_frame]

    def draw(self, surface, camera=0.0, scale=1.0):
        for effect in self.items:
            ox, oy = double_jump_manifest()["frames"][str(effect.frame)]["origin"]
            inverse = _inverse_screen_image(effect.frame, round(float(scale), 4))
            _screen_blit(surface, inverse, (round((effect.x - camera - ox) * scale),
                                           round((effect.y - oy) * scale)))
