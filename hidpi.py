"""High-DPI display detection, Lanczos premultiplied-alpha sprite scaling, and native font bank.

Keeps Windows from silently scaling the original 940x580 physical-pixel stage.
Explicit larger windows use native FreeType glyph rasterization and cached
artwork scaling; system DPI no longer enlarges the default window.
"""

from __future__ import annotations

import os
import sys
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, MutableMapping
from pathlib import Path
from typing import Generic, Sequence, TypeVar

import numpy as np
import pygame
from PIL import Image, ImageFilter

LOGICAL_STAGE_SIZE: tuple[int, int] = (940, 580)

_DPI_INITIALIZED = False
_DETECTED_DPI_SCALE = 1.0
_RENDER_QUALITY = 'high'


def set_render_quality(quality: str) -> None:
    """Map source StageQuality.LOW to inexpensive, unfiltered bitmap scaling."""
    global _RENDER_QUALITY
    _RENDER_QUALITY = 'low' if quality == 'low' else 'high'


def enable_windows_dpi_awareness() -> float:
    """Enable Windows Per-Monitor DPI awareness and return the monitor DPI scale (e.g. 1.5)."""
    global _DPI_INITIALIZED, _DETECTED_DPI_SCALE
    if os.environ.get("SDL_VIDEODRIVER") == "dummy":
        return 1.0
    if _DPI_INITIALIZED:
        return _DETECTED_DPI_SCALE

    scale = 1.0
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            try:
                # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
                user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                try:
                    ctypes.windll.shcore.SetProcessDpiAwareness(2)
                except Exception:
                    try:
                        user32.SetProcessDPIAware()
                    except Exception:
                        pass

            dpi = 96
            try:
                dpi = int(user32.GetDpiForSystem())
            except Exception:
                dc = user32.GetDC(0)
                if dc:
                    try:
                        dpi = int(ctypes.windll.gdi32.GetDeviceCaps(dc, 88))
                    finally:
                        user32.ReleaseDC(0, dc)
            if dpi > 0:
                scale = max(1.0, min(3.0, round(dpi / 96.0, 2)))
        except Exception:
            scale = 1.0

    _DETECTED_DPI_SCALE = scale
    _DPI_INITIALIZED = True
    return scale


def upscale_surface_crisp(
    surf: pygame.Surface,
    size: tuple[int, int],
    *,
    sharpen: float = 0.52,
) -> pygame.Surface:
    """Resize a Pygame surface using premultiplied-alpha Lanczos + subtle edge sharpening."""
    tw, th = max(1, int(size[0])), max(1, int(size[1]))
    sw, sh = surf.get_size()
    if (sw, sh) == (tw, th):
        return surf

    if sharpen <= 0.01:
        return pygame.transform.smoothscale(surf, (tw, th))

    has_alpha = bool(surf.get_flags() & pygame.SRCALPHA) or surf.get_alpha() is not None or surf.get_masks()[3] != 0
    has_display = pygame.display.get_surface() is not None
    is_upscale = tw > sw or th > sh

    if has_alpha:
        raw = pygame.image.tobytes(surf, "RGBA")
        # Pillow native C premultiplied-alpha ("RGBa") Lanczos resize avoids dark alpha fringes at 3.5x speed
        im = (
            Image.frombytes("RGBA", (sw, sh), raw)
            .convert("RGBa")
            .resize((tw, th), Image.Resampling.LANCZOS)
            .convert("RGBA")
        )
        if is_upscale and sharpen > 0.01:
            r, g, b, a = im.split()
            rgb = Image.merge("RGB", (r, g, b)).filter(
                ImageFilter.UnsharpMask(radius=0.75, percent=int(round(sharpen * 100)), threshold=2)
            )
            im = Image.merge("RGBA", (*rgb.split(), a))
        result = pygame.image.frombytes(im.tobytes(), (tw, th), "RGBA")
        return result.convert_alpha() if has_display else result

    raw_rgb = pygame.image.tobytes(surf, "RGB")
    im_rgb = Image.frombytes("RGB", (sw, sh), raw_rgb).resize((tw, th), Image.Resampling.LANCZOS)
    if is_upscale and sharpen > 0.01:
        im_rgb = im_rgb.filter(
            ImageFilter.UnsharpMask(radius=0.75, percent=int(round(sharpen * 100)), threshold=2)
        )
    result_rgb = pygame.image.frombytes(im_rgb.tobytes(), (tw, th), "RGB")
    return result_rgb.convert() if has_display else result_rgb


CacheKey = TypeVar("CacheKey")
CacheValue = TypeVar("CacheValue")


class ByteLRUCache(MutableMapping[CacheKey, CacheValue], Generic[CacheKey, CacheValue]):
    """Keep recently used values within both a byte budget and an entry limit.

    Oversized values can still be used by the caller but are never retained.
    They do not evict unrelated hot entries. Iterating items/values does not
    count as a use, allowing accounting and disposal without changing order.
    """

    def __init__(self, max_bytes: int, max_entries: int,
                 size_of: Callable[[CacheValue], int], *,
                 on_discard: Callable[[CacheKey, CacheValue], None] | None = None):
        self.max_bytes = max(0, int(max_bytes))
        self.max_entries = max(0, int(max_entries))
        self.size_of = size_of
        self.on_discard = on_discard
        self._entries: OrderedDict[CacheKey, tuple[CacheValue, int]] = OrderedDict()
        self.current_bytes = 0

    def __getitem__(self, key: CacheKey) -> CacheValue:
        value, _ = self._entries[key]
        self._entries.move_to_end(key)
        return value

    def __setitem__(self, key: CacheKey, value: CacheValue) -> None:
        size = max(0, int(self.size_of(value)))
        if key in self._entries:
            del self[key]
        if self.max_entries == 0 or size > self.max_bytes:
            return
        while self._entries and (len(self._entries) >= self.max_entries
                                 or self.current_bytes + size > self.max_bytes):
            del self[next(iter(self._entries))]
        self._entries[key] = value, size
        self.current_bytes += size

    def __delitem__(self, key: CacheKey) -> None:
        value, size = self._entries.pop(key)
        self.current_bytes -= size
        if self.on_discard is not None:
            self.on_discard(key, value)

    def __iter__(self) -> Iterator[CacheKey]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def items(self):
        return ((key, value) for key, (value, _) in self._entries.items())

    def values(self):
        return (value for value, _ in self._entries.values())

    def clear(self) -> None:
        old_entries = self._entries
        self._entries = OrderedDict()
        self.current_bytes = 0
        if self.on_discard is not None:
            for key, (value, _) in old_entries.items():
                self.on_discard(key, value)


def surface_storage_bytes(surface: pygame.Surface) -> int:
    """Bytes of pixel storage retained by a surface, including a parent sheet."""
    parent = surface.get_abs_parent()
    return parent.get_pitch() * parent.get_height()


def _scaled_entry_bytes(entry: tuple[pygame.Surface, pygame.Surface]) -> int:
    # Count both references, conservatively charging a source again if several
    # sizes share it. Subsurfaces retain their entire parent allocation.
    source, scaled = (surface.get_abs_parent() for surface in entry)
    return surface_storage_bytes(source) + (surface_storage_bytes(scaled) if scaled is not source else 0)


# High/low quality share one budget, so quality or window changes cannot
# accumulate independent full-size banks. Native-size unflipped draws bypass it.
_SCALED_SURFACE_CACHE = ByteLRUCache(256 * 1024 * 1024, 2400, _scaled_entry_bytes)


def discard_scaled_surfaces(surfaces: Iterable[pygame.Surface]) -> int:
    """Drop derived images that retain any of the discarded source surfaces.

    Passing an entire parent sheet also discards derivatives of its children.
    Passing one child does not invalidate the other children of that sheet.
    """
    identities = {id(surface) for surface in surfaces}
    doomed = [key for key, (source, _) in _SCALED_SURFACE_CACHE.items()
              if id(source) in identities or id(source.get_abs_parent()) in identities]
    for key in doomed:
        del _SCALED_SURFACE_CACHE[key]
    return len(doomed)


def scale_surface_nearest_cached(
    surf: pygame.Surface,
    size: tuple[int, int],
    *,
    flip_x: bool = False,
) -> pygame.Surface:
    """Scale a pre-rasterized pixel-art sprite without introducing blur."""
    tw, th = max(1, int(size[0])), max(1, int(size[1]))
    if surf.get_size() == (tw, th) and not flip_x:
        return surf
    key = ("nearest", id(surf), (tw, th), bool(flip_x))
    entry = _SCALED_SURFACE_CACHE.get(key)
    if entry is not None and entry[0] is surf:
        return entry[1]
    src = pygame.transform.flip(surf, True, False) if flip_x else surf
    scaled = src if src.get_size() == (tw, th) else pygame.transform.scale(src, (tw, th))
    _SCALED_SURFACE_CACHE[key] = (surf, scaled)
    return scaled


def scale_surface_cached(
    surf: pygame.Surface,
    size: tuple[int, int],
    *,
    sharpen: float = 0.52,
    flip_x: bool = False,
) -> pygame.Surface:
    """Return a cached Lanczos-sharpened copy of `surf` at `size` (O(1) after first call)."""
    if _RENDER_QUALITY == 'low':
        return scale_surface_nearest_cached(surf, size, flip_x=flip_x)
    tw, th = max(1, int(size[0])), max(1, int(size[1]))
    if surf.get_size() == (tw, th) and not flip_x:
        return surf
    key = ("crisp", id(surf), (tw, th), int(round(sharpen * 100)), bool(flip_x))
    entry = _SCALED_SURFACE_CACHE.get(key)
    if entry is not None and entry[0] is surf:
        return entry[1]
    src = pygame.transform.flip(surf, True, False) if flip_x else surf
    scaled = src if src.get_size() == (tw, th) else upscale_surface_crisp(src, (tw, th), sharpen=sharpen)
    _SCALED_SURFACE_CACHE[key] = (surf, scaled)
    return scaled


def scale_rect(rect: pygame.Rect | Sequence[float], scale: float) -> pygame.Rect:
    """Scale a logical (x, y, w, h) rect to physical pixel coordinates."""
    if scale == 1.0 and isinstance(rect, pygame.Rect):
        return rect
    x, y, w, h = rect[0], rect[1], rect[2], rect[3]
    x0 = round(x * scale)
    y0 = round(y * scale)
    x1 = round((x + w) * scale)
    y1 = round((y + h) * scale)
    return pygame.Rect(x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def scale_point(pt: tuple[float, float], scale: float) -> tuple[int, int]:
    return (round(pt[0] * scale), round(pt[1] * scale))


_CJK_FONT_CANDIDATES: tuple[Path, ...] = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path(__file__).resolve().parent / "python_assets" / "start_screen" / "assets" / "fonts" / "2639_黑体.ttf",
)
_SCALED_FONT_CACHE: dict[tuple[str, int], pygame.font.Font] = {}


def get_scaled_cjk_font(logical_size: int, scale: float = 1.0, *, prefer_simsun: bool = False) -> pygame.font.Font:
    """Return a FreeType font rasterized natively at `round(logical_size * scale)` physical pixels."""
    pygame.font.init()
    px_size = max(8, round(logical_size * scale))
    tag = "simsun" if prefer_simsun else "cjk"
    ck = (tag, px_size)
    cached = _SCALED_FONT_CACHE.get(ck)
    if cached is not None:
        try:
            # A Font retains its old SDL_ttf generation after font.quit(),
            # even when the module has since been initialized again.
            cached.size("")
            return cached
        except pygame.error:
            _SCALED_FONT_CACHE.pop(ck, None)

    font: pygame.font.Font | None = None
    if prefer_simsun:
        for p in (Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/nsimsun.ttf")):
            if p.is_file():
                try:
                    font = pygame.font.Font(str(p), px_size)
                    break
                except Exception:
                    pass

    if font is None:
        for p in _CJK_FONT_CANDIDATES:
            if p.is_file():
                try:
                    font = pygame.font.Font(str(p), px_size)
                    break
                except Exception:
                    pass

    if font is None:
        font = pygame.font.SysFont(("Microsoft YaHei", "SimHei", "Arial"), px_size)

    _SCALED_FONT_CACHE[ck] = font
    return font
