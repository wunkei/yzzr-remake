"""Export src.obj world icons and Shop_picNEW's native inventory slots."""

from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_sel_map_assets import find_ffdec, get_sprite_frames, parse_svg_origin
from tools.build_stage1_stage2_assets import parse_swf_dictionary, _mul_mat, _transform_rect

SOURCE = ROOT / "(SWF Data)" / "scripts" / "_assets" / "assets.swf"
BUILD = ROOT / ".build" / "loot"
OUTPUT = ROOT / "python_assets" / "loot"
SYMBOL_ID = 2632
BAG_SYMBOL_ID = 3409
IDENTITY = (1.0, 1.0, 0.0, 0.0, 0.0, 0.0)


def build_assets():
    ffdec = find_ffdec()
    for symbol in (SYMBOL_ID, BAG_SYMBOL_ID):
        for extension in ("png", "svg"):
            target = BUILD / extension
            target.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(ffdec), "-format", f"sprite:{extension}", "-selectid", str(symbol),
                            "-export", "sprite", str(target), str(SOURCE)], check=True, capture_output=True)
    png_dir = next((BUILD / "png").glob(f"DefineSprite_{SYMBOL_ID}_*"))
    svg_dir = next((BUILD / "svg").glob(f"DefineSprite_{SYMBOL_ID}_*"))
    sprites, bounds, _, _ = parse_swf_dictionary(SOURCE)

    @lru_cache(maxsize=None)
    def sprite_frame(cid):
        return get_sprite_frames(sprites[cid][1])

    def shape_rects(cid, matrix=IDENTITY, frame=1, depth=0):
        if cid in bounds:
            yield _transform_rect(matrix, bounds[cid])
        elif cid in sprites and depth < 20:
            children = sprite_frame(cid).get(frame, {})
            for child in children.values():
                yield from shape_rects(child["cid"], _mul_mat(matrix, child["mat"]), depth=depth + 1)

    output_frames = OUTPUT / "frames"
    output_frames.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for path in sorted(png_dir.glob("*.png"), key=lambda p: int(p.stem)):
        frame = int(path.stem)
        with Image.open(path) as raw:
            image = raw.convert("RGBA")
            crop = image.getbbox() or (0, 0, 1, 1)
            origin = parse_svg_origin(svg_dir / f"{frame}.svg", image.size)
            image.crop(crop).save(output_frames / path.name)
        rects = list(shape_rects(SYMBOL_ID, frame=frame))
        if rects:
            left = min(r[0] for r in rects)
            top = min(r[1] for r in rects)
            right = max(r[0] + r[2] for r in rects)
            bottom = max(r[1] + r[3] for r in rects)
            pickup_bounds = [left, top, right - left, bottom - top]
        else:
            pickup_bounds = [crop[0] - origin[0], crop[1] - origin[1],
                             crop[2] - crop[0], crop[3] - crop[1]]
        manifest[str(frame)] = {
            "image": f"frames/{frame}.png",
            "origin": [round(origin[0] - crop[0], 4), round(origin[1] - crop[1], 4)],
            "pickup_bounds": [round(value, 4) for value in pickup_bounds],
            "source_crop": list(crop),
        }
    bag_frames = {}
    bag_png_dir = next((BUILD / "png").glob(f"DefineSprite_{BAG_SYMBOL_ID}_*"))
    bag_svg_dir = next((BUILD / "svg").glob(f"DefineSprite_{BAG_SYMBOL_ID}_*"))
    output_bag_frames = OUTPUT / "bag_frames"
    output_bag_frames.mkdir(parents=True, exist_ok=True)
    for path in sorted(bag_png_dir.glob("*.png"), key=lambda p: int(p.stem)):
        frame = int(path.stem)
        with Image.open(path) as raw:
            image = raw.convert("RGBA")
            origin = parse_svg_origin(bag_svg_dir / f"{frame}.svg", image.size)
            # ItemsPanel.InitIcon puts Shop_picNEW directly at the original
            # slot x/y. Its diKuang sprite bounds are (0, 0, 62, 60), which
            # must not be centered from src.obj's unrelated world bounds.
            left, top = math.floor(origin[0]), math.floor(origin[1])
            crop = (left, top, left + 62, top + 60)
            image.crop(crop).save(output_bag_frames / path.name)
        bag_frames[str(frame)] = {
            "image": f"bag_frames/{frame}.png",
            "source_crop": list(crop),
            "source_origin": [round(origin[0], 4), round(origin[1], 4)],
        }
    result = {
        "source": "v19200 exported assets.swf / src.obj (symbol2632)",
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "symbol_id": SYMBOL_ID,
        "bag_symbol_id": BAG_SYMBOL_ID,
        "bag_slot_size": [62, 60],
        "logic_fps": 27,
        "fall_pixels_per_tick": 10,
        "frames": manifest,
        "bag_frames": bag_frames,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(manifest)} world item frames and {len(bag_frames)} inventory frames")


if __name__ == "__main__":
    build_assets()
