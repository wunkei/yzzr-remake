"""Original src.Load artwork and timeline, driven by local loading work."""
from collections import OrderedDict
import json
from pathlib import Path
import random

import pygame

from hidpi import get_scaled_cjk_font, scale_rect


ASSET_DIR = Path(__file__).resolve().parent / "python_assets" / "loading"


class OriginalLoadingScreen:
    def __init__(self):
        self.manifest = json.loads((ASSET_DIR / "manifest.json").read_text("utf-8"))
        self._images = OrderedDict()
        self._scaled = OrderedDict()
        self.last_percent = 0
        self.last_frame = 1
        self.last_status_text = ""
        self.fill_clip = pygame.Rect(0, 0, 0, 0)
        self._tip_rng = random.Random()
        self._tip_interval = 0
        self.last_tip = self.manifest["texts"]["gun_txt"]["initial_text"]

    def image(self, filename, size):
        if filename not in self._images:
            self._images[filename] = pygame.image.load(str(ASSET_DIR / filename)).convert_alpha()
        self._images.move_to_end(filename)
        original = self._images[filename]
        # Only retain recent animation frames, never all 612 decoded frames.
        if len(self._images) > 16:
            self._images.popitem(last=False)
        if original.get_size() == size:
            return original
        key = filename, size
        if key not in self._scaled:
            self._scaled[key] = pygame.transform.smoothscale(original, size)
        self._scaled.move_to_end(key)
        if len(self._scaled) > 16:
            self._scaled.popitem(last=False)
        return self._scaled[key]

    def blit(self, surface, info, scale):
        if "layers" in info:
            for layer in info["layers"]:
                self.blit(surface, layer, scale)
            return
        rect = scale_rect(info["rect"], scale)
        blend = pygame.BLEND_RGB_ADD if info.get("blend") == "add" else 0
        surface.blit(self.image(info["image"], rect.size), rect, special_flags=blend)

    def text(self, surface, name, value, scale):
        info = self.manifest["texts"][name]
        x, y = info["position"]
        left, top, width, height = info["bounds"]
        rect = scale_rect((x + left, y + top, width, height), scale)
        if not rect.colliderect(surface.get_rect()):
            return
        font = get_scaled_cjk_font(round(info["font_size"]), scale,
                                   prefer_simsun=info["font_family"] == "SimSun")
        rendered = font.render(value, True, info["color"][:3])
        position = rendered.get_rect(midtop=(rect.centerx, round((y + top + info["inset"]) * scale)))
        previous_clip = surface.get_clip()
        surface.set_clip(rect.clip(previous_clip))
        surface.blit(rendered, position)
        surface.set_clip(previous_clip)

    def draw(self, surface, status, elapsed, scale=1.0):
        self.last_percent = status.percent
        surface.fill(self.manifest.get("stage_background_color", (51, 51, 51)))
        self.blit(surface, self.manifest["background"], scale)
        animation = self.manifest["animation"]
        frame_index = int(max(0, elapsed) * self.manifest["fps"]) % len(animation["frames"])
        self.last_frame = frame_index + 1
        self.blit(surface, animation["frames"][frame_index], scale)
        bar = self.manifest["bar"]
        self.blit(surface, bar["track"], scale)
        mask = bar["progress_mask"]
        x, y = mask["position"]
        width, height = mask["size"]
        self.fill_clip = scale_rect((x, y, width * status.percent / 100, height), scale)
        previous_clip = surface.get_clip()
        surface.set_clip(self.fill_clip.clip(previous_clip))
        self.blit(surface, bar["fill"], scale)
        surface.set_clip(previous_clip)
        self.blit(surface, bar["frame"], scale)
        self.last_status_text = ("加载完成" if status.completed == status.total
                                 else f"{status.completed + 1}/{status.total}")
        self.text(surface, "load_name_txt", self.last_status_text, scale)
        self.text(surface, "load_txt", f"{status.percent}%", scale)
        # Load.as changes the original in-scene tip every 135 source ticks.
        # A separate RNG keeps loading duration from affecting combat/drop RNG.
        tips = self.manifest["tips"]
        interval = int(max(0, elapsed) * self.manifest["fps"]) // tips["interval_ticks"]
        if interval < self._tip_interval or elapsed == 0:
            self.last_tip = self.manifest["texts"]["gun_txt"]["initial_text"]
        elif interval > self._tip_interval:
            self.last_tip = self._tip_rng.choice(tips["messages"])
        self._tip_interval = interval
        self.text(surface, "gun_txt", self.last_tip, scale)
