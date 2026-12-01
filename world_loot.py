"""Original src.obj ground items: fall ten pixels per tick; hold Down to pick up."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
import math
from pathlib import Path

import pygame

from hidpi import scale_surface_cached

ASSET_DIR = Path(__file__).resolve().parent / "python_assets" / "loot"
LOGIC_FPS = 27
FALL_PIXELS_PER_TICK = 10


@lru_cache(maxsize=1)
def loot_manifest():
    return json.loads((ASSET_DIR / "manifest.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=600)
def load_loot_icon(frame: int) -> pygame.Surface | None:
    """Return src.obj's native world icon, preserving its source registration."""
    metadata = loot_manifest()["frames"].get(str(frame))
    if metadata is None:
        return None
    image = pygame.image.load(str(ASSET_DIR / metadata["image"]))
    if pygame.display.get_surface() is not None:
        image = image.convert_alpha()
    return image


@lru_cache(maxsize=600)
def load_loot_bag_icon(frame: int) -> pygame.Surface | None:
    """Return Shop_picNEW's native 62 by 60 slot, drawn at the cell's top left."""
    metadata = loot_manifest()["bag_frames"].get(str(frame))
    if metadata is None:
        return None
    image = pygame.image.load(str(ASSET_DIR / metadata["image"]))
    if pygame.display.get_surface() is not None:
        image = image.convert_alpha()
    return image


@dataclass
class LootEvent:
    kind: str
    item_id: str
    name: str
    amount: int
    x: float
    y: float


@dataclass
class GroundItem:
    item_id: str
    name: str
    frame: int
    x: float
    y: float
    amount: int = 1
    blocked_reported: bool = False
    payload: dict = field(default_factory=dict)

    def pickup_rect(self) -> pygame.Rect:
        metadata = loot_manifest()["frames"].get(str(self.frame))
        if metadata is None:
            return pygame.Rect(round(self.x), round(self.y), 0, 0)
        x, y, width, height = metadata["pickup_bounds"]
        left, top = math.floor(self.x + x), math.floor(self.y + y)
        right, bottom = math.ceil(self.x + x + width), math.ceil(self.y + y + height)
        return pygame.Rect(left, top, right - left, bottom - top)


class WorldLoot:
    """One room's dropped items; inventory accepts a drop only when it has room."""

    def __init__(self):
        self.items: list[GroundItem] = []
        self.clock = 0.0

    def clear(self):
        self.items.clear()
        self.clock = 0.0

    def spawn(self, item: dict, x: float, y: float, world_width: float) -> GroundItem:
        # Enemy.ObjWhere tries to bring drops back inside the room. Clamp its
        # final coordinate because a negative offscreen death can otherwise
        # leave a drop beyond all Python map collision surfaces.
        root_x = max(1, min(int(x), max(1, int(world_width) - 1)))
        dropped = GroundItem(str(item["item_id"]), str(item["name"]), int(item["frame"]),
                             float(root_x), float(int(y)), max(1, int(item.get("amount", 1))),
                             payload=dict(item))
        self.items.append(dropped)
        return dropped

    def update(self, dt: float, player, inventory, platforms, pickup_pressed=False) -> list[LootEvent]:
        if not self.items:
            self.clock = 0.0
            return []
        self.clock += max(0.0, float(dt)) * LOGIC_FPS
        ticks = int(self.clock + 1e-9)
        self.clock = max(0.0, self.clock - ticks)
        events = []
        for _ in range(ticks):
            remaining = []
            for item in self.items:
                touching = player.hp > 0 and item.pickup_rect().colliderect(player.hitbox())
                if touching and pickup_pressed:
                    if hasattr(inventory, "add_loot"):
                        accepted = int(inventory.add_loot(item.payload))
                    else:
                        accepted = int(inventory.add_item(item.item_id, item.amount))
                    accepted = max(0, min(item.amount, accepted))
                    if accepted:
                        item.amount -= accepted
                        events.append(LootEvent("picked_up", item.item_id, item.name, accepted, item.x, item.y))
                    if item.amount <= 0:
                        continue
                    if not item.blocked_reported:
                        events.append(LootEvent("bag_full", item.item_id, item.name, item.amount, item.x, item.y))
                        item.blocked_reported = True
                else:
                    item.blocked_reported = False
                # JhitTestPoint tests the obj registration point, not its
                # image's lower edge. Like src.obj, test before moving; the
                # source may stop up to nine pixels inside a filled surface.
                supported = any(platform.covers_x(item.x)
                                and platform.surface_y(item.x) <= item.y <= platform.rect.bottom
                                for platform in platforms)
                if not supported:
                    item.y += FALL_PIXELS_PER_TICK
                remaining.append(item)
            self.items = remaining
        return events

    def draw(self, surface: pygame.Surface, camera: float, scale: float = 1.0):
        for item in self.items:
            image = load_loot_icon(item.frame)
            if image is None:
                continue
            metadata = loot_manifest()["frames"][str(item.frame)]
            ox, oy = metadata["origin"]
            left, top = (item.x - ox - camera) * scale, (item.y - oy) * scale
            if left > surface.get_width() or left + image.get_width() * scale < 0:
                continue
            if abs(scale - 1.0) > 1e-6:
                image = scale_surface_cached(image, (max(1, round(image.get_width() * scale)),
                                                     max(1, round(image.get_height() * scale))))
            surface.blit(image, (round(left), round(top)))
