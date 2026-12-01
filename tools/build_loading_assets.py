"""Export the original src.Load layers, source coordinates and full animation.

Run from the repository root: python tools/build_loading_assets.py
Animation frames reuse the repository's original FFDec symbol3944 export;
--reexport-animation regenerates all 612 frames directly from assets.swf.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_player_fixed_frames import _pack_tag, _tag_start
from tools.build_sel_map_assets import (BitReader, decompress_swf, find_ffdec,
                                       get_sprite_frames, iter_tags, parse_place, parse_svg_origin)
from tools.build_stage1_stage2_assets import parse_swf_dictionary

SOURCE = ROOT / "(SWF Data)/scripts/_assets/assets.swf"
OUTPUT = ROOT / "python_assets/loading"
BUILD = ROOT / ".build/loading"
ANIMATION_SOURCE = ROOT / "(SWF Data)/sprites/DefineSprite_3944"


def export(ids, extension, source=SOURCE, *, frames="1", prefix=""):
    target = BUILD / (prefix + extension)
    target.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(find_ffdec()), "-selectid", ",".join(map(str, ids)), "-select", frames,
                    "-format", f"sprite:{extension}", "-export", "sprite", str(target), str(source)],
                   check=True, capture_output=True)
    return target


def sprite_folder(directory, cid):
    return next(directory.rglob(f"DefineSprite_{cid}*"))


def extract_text(payload, placement):
    reader = BitReader(payload, 2)
    bits = reader.read_ub(5)
    left, right, top, bottom = [reader.read_sb(bits) / 20 for _ in range(4)]
    reader.align()
    offset = reader.byte_pos
    flags1, flags2 = payload[offset:offset + 2]
    offset += 2
    font_id = None
    if flags1 & 1:
        font_id = struct.unpack_from("<H", payload, offset)[0]
        offset += 2
    if flags2 & 128:
        offset = payload.index(0, offset) + 1
    height = 12.0
    if flags1 & 1:
        height = struct.unpack_from("<H", payload, offset)[0] / 20
        offset += 2
    color = [255, 255, 255, 255]
    if flags1 & 4:
        color = list(payload[offset:offset + 4])
        offset += 4
    if flags1 & 2:
        offset += 2
    alignment = payload[offset] if flags2 & 32 else 0
    if flags2 & 32:
        offset += 9
    offset = payload.index(0, offset) + 1  # variable name
    initial = payload[offset:].split(b"\0", 1)[0].decode("utf-8") if flags1 & 128 else ""
    # Keep the original text dump as the authoring-text source when available.
    text_dump = ROOT / f"(SWF Data)/texts/{placement['cid']}.txt"
    if text_dump.is_file():
        initial = text_dump.read_text(encoding="utf-8-sig").strip()
    return {"symbol_id": placement["cid"], "position": list(placement["mat"][4:]),
            "matrix": list(placement["mat"]), "bounds": [left, top, right - left, bottom - top],
            "font_id": font_id, "font_family": "SimHei" if font_id == 2639 else "SimSun",
            "font_size": height, "color": color,
            "align": ("left", "right", "center", "justify")[alignment],
            "initial_text": initial, "inset": 2}


def make_layer(sprites, original, replacement, keep):
    children = []
    for code, data in iter_tags(sprites[original][1]):
        if code in (26, 70) and not keep(parse_place(code, data)):
            continue
        children.append(_pack_tag(code, data))
    return _pack_tag(39, struct.pack("<HH", replacement, 1) + b"".join(children))


def clone_timeline(sprites, original, replacement, *, keep_depth=lambda depth: True, references=None):
    """Split display depths without changing the source animation clock."""
    children = []
    references = references or {}
    for code, payload in iter_tags(sprites[original][1]):
        if code in (26, 70):
            placement = parse_place(code, payload)
            if not keep_depth(placement["depth"]):
                continue
            if placement["cid"] in references:
                offset = 4 if code == 70 else 3
                if code == 70 and ((payload[1] & 8) or ((payload[1] & 16) and (payload[0] & 2))):
                    offset = payload.index(0, offset) + 1
                payload = (payload[:offset] + struct.pack("<H", references[placement["cid"]])
                           + payload[offset + 2:])
        elif code in (5, 28):
            depth = struct.unpack_from("<H", payload, 2 if code == 5 else 0)[0]
            if not keep_depth(depth):
                continue
        children.append(_pack_tag(code, payload))
    return _pack_tag(39, struct.pack("<HH", replacement, sprites[original][0]) + b"".join(children))


def export_additive_layers(sprites, raw, tags, position):
    """Keep Flash add at source depth77 separate from the character outlines."""
    source_timeline = get_sprite_frames(sprites[3790][1])
    active_frames = [index for index, display in source_timeline.items()
                     if display.get(77, {}).get("cid") == 3696]
    if active_frames != list(range(53, 91)):
        raise ValueError("Source additive timeline differs from the verified 53–90 frame range")
    definitions = []
    for child, wrapper, predicate in (
        (7520, 7523, lambda depth: depth < 77),
        (7521, 7524, lambda depth: depth == 77),
        (7522, 7525, lambda depth: depth > 77),
    ):
        definitions.append(clone_timeline(sprites, 3790, child, keep_depth=predicate))
        definitions.append(clone_timeline(sprites, 3944, wrapper, references={3790: child}))
    packed = (b"".join(_pack_tag(code, payload) for code, payload in tags if code != 0)
              + b"".join(definitions) + _pack_tag(0, b""))
    data = raw[:_tag_start(raw)] + packed
    data = b"FWS" + data[3:4] + struct.pack("<I", len(data)) + data[8:]
    temporary = BUILD / "loading-additive-layers.swf"
    digest = hashlib.sha256(data).hexdigest()
    cache = BUILD / "additive-export.sha256"
    png, svg = BUILD / "additive_png", BUILD / "additive_svg"
    if not cache.is_file() or cache.read_text() != digest:
        temporary.write_bytes(data)
        png = export((7523, 7524, 7525), "png", temporary, frames="53-90", prefix="additive_")
        svg = export((7523, 7524, 7525), "svg", temporary, frames="53-90", prefix="additive_")
        cache.write_text(digest)
    (OUTPUT / "animation_layers").mkdir(parents=True, exist_ok=True)
    frames = {}
    for index in range(53, 91):
        layers = []
        for cid, name, blend in ((7523, "behind", "normal"), (7524, "add", "add"),
                                 (7525, "front", "normal")):
            with Image.open(sprite_folder(png, cid) / f"{index}.png") as raw_image:
                image = raw_image.convert("RGBA")
            origin = parse_svg_origin(sprite_folder(svg, cid) / f"{index}.svg", image.size)
            crop = image.getbbox()
            if not crop:
                continue
            image = image.crop(crop)
            if blend == "add":
                # pygame BLEND_RGB_ADD ignores source alpha. Bake only this
                # source additive layer's alpha into RGB; black adds nothing.
                red, green, blue, alpha = image.split()
                image = Image.merge("RGBA", tuple(ImageChops.multiply(channel, alpha)
                                                   for channel in (red, green, blue)) + (alpha,))
            filename = f"animation_layers/{index:04d}_{name}.png"
            image.save(OUTPUT / filename, optimize=True)
            layers.append({"image": filename,
                           "rect": [round(position[0] + crop[0] - origin[0], 3),
                                    round(position[1] + crop[1] - origin[1], 3),
                                    crop[2] - crop[0], crop[3] - crop[1]], "blend": blend})
        frames[index] = {"layers": layers}
    return frames


def crop_export(png_root, svg_root, cid, filename, position=(0, 0), *, stage=False):
    with Image.open(sprite_folder(png_root, cid) / "1.png") as raw_image:
        image = raw_image.convert("RGBA")
    origin = parse_svg_origin(sprite_folder(svg_root, cid) / "1.svg", image.size)
    if stage:
        crop = (round(origin[0]), round(origin[1]), round(origin[0]) + 940, round(origin[1]) + 580)
        rect = [0, 0, 940, 580]
    else:
        crop = image.getbbox()
        rect = [round(position[0] + crop[0] - origin[0], 3),
                round(position[1] + crop[1] - origin[1], 3), crop[2] - crop[0], crop[3] - crop[1]]
    image.crop(crop).save(OUTPUT / filename, optimize=True)
    return {"image": filename, "rect": rect}


def build(reexport_animation=False):
    BUILD.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "animation").mkdir(parents=True, exist_ok=True)
    sprites, bounds, _, _ = parse_swf_dictionary(SOURCE)
    raw = decompress_swf(SOURCE)
    tags = list(iter_tags(raw[_tag_start(raw):]))
    definitions = {struct.unpack_from("<H", data)[0]: data for code, data in tags if code == 37}
    root = get_sprite_frames(sprites[3948][1])[1]
    named = {p["name"]: p for p in root.values() if p["name"]}
    bar = get_sprite_frames(sprites[3565][1])[1]
    bar_position = named["load_mc"]["mat"][4:]
    # Original 3560 at depth2 is a clipDepth=7 mask. Export the gradient
    # unclipped so the runtime can apply the original scaleX=percent/100;
    # its red authoring color must never be visible in the game.
    layers = (
        make_layer(sprites, 3948, 7500, lambda p: p["cid"] in (3557, 3947)),
        make_layer(sprites, 3565, 7501, lambda p: p["depth"] == 1),
        make_layer(sprites, 3565, 7502, lambda p: p["depth"] in (4, 5)),
        make_layer(sprites, 3565, 7503, lambda p: p["depth"] == 9),
    )
    packed = b"".join(_pack_tag(code, data) for code, data in tags if code != 0) + b"".join(layers) + _pack_tag(0, b"")
    data = raw[:_tag_start(raw)] + packed
    data = b"FWS" + data[3:4] + struct.pack("<I", len(data)) + data[8:]
    temporary = BUILD / "loading-layers.swf"
    temporary.write_bytes(data)
    png = export((7500, 7501, 7502, 7503), "png", temporary)
    svg = export((7500, 7501, 7502, 7503, 3944), "svg", temporary)
    manifest = {"source": {"swf": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
                           "sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                           "symbol": "src.Load", "symbol_id": 3948},
                "stage_size": [940, 580], "fps": 27,
                "stage_background_color": list(next(payload for code, payload in tags if code == 9))}
    manifest["background"] = crop_export(png, svg, 7500, "background.png", stage=True)
    manifest["bar"] = {
        "position": list(bar_position), "symbol_id": 3565,
        "track": crop_export(png, svg, 7501, "bar_track.png", bar_position),
        "fill": crop_export(png, svg, 7502, "bar_fill.png", bar_position),
        "frame": crop_export(png, svg, 7503, "bar_frame.png", bar_position),
    }
    mask = bar[2]
    mask_bounds = bounds[3559]
    manifest["bar"]["progress_mask"] = {
        "symbol_id": 3560, "shape_id": 3559, "clip_depth": 7,
        "position": [bar_position[0] + mask["mat"][4], bar_position[1] + mask["mat"][5]],
        "size": [mask_bounds[1] - mask_bounds[0], (mask_bounds[3] - mask_bounds[2]) * mask["mat"][1]],
        "authoring_matrix": list(mask["mat"]), "runtime_scale_x": "progress / 100",
    }
    manifest["texts"] = {name: extract_text(definitions[p["cid"]], p)
                         for name, p in named.items() if p["cid"] in definitions}
    manifest["texts"]["load_txt"]["visible_on_stage"] = False
    manifest["off_stage_duplicates"] = [extract_text(definitions[p["cid"]], p) for p in root.values()
                                         if p["name"] in ("load_txt", "load_name_txt") and p["mat"][5] > 580]
    source_code = (ROOT / "(SWF Data)/scripts/src/Load.as").read_text(encoding="utf-8")
    tip_array = re.search(r"txtArr:Array\s*=\s*(\[.*?\]);", source_code).group(1)
    manifest["tips"] = {"interval_ticks": 135, "messages": json.loads(tip_array)}

    count = sprites[3944][0]
    frames_dir = (sprite_folder(export((3944,), "png", frames=f"1-{count}", prefix="animation_"), 3944)
                  if reexport_animation else ANIMATION_SOURCE)
    first = Image.open(frames_dir / "1.png")
    origin = parse_svg_origin(sprite_folder(svg, 3944) / "1.svg", first.size)
    position = list(named["_mc"]["mat"][4:])
    additive_frames = export_additive_layers(sprites, raw, tags, position)
    animation = {"symbol_id": 3944, "fps": 27, "frame_count": count, "position": position,
                 "export_origin": list(origin), "additive_rgb_premultiplied": True,
                 "additive_layers_source": {"symbol_id": 3790, "depth": 77,
                                            "effect_symbol_id": 3696, "blend_mode": 8,
                                            "first_frame": 53, "last_frame": 90}, "frames": []}
    source_digest = hashlib.sha256()
    for index in range(1, count + 1):
        frame_path = frames_dir / f"{index}.png"
        source_digest.update(frame_path.read_bytes())
        if index in additive_frames:
            animation["frames"].append(additive_frames[index])
            (OUTPUT / f"animation/{index:04d}.png").unlink(missing_ok=True)
            continue
        with Image.open(frame_path) as frame:
            image = frame.convert("RGBA")
            crop = image.getbbox() or (0, 0, 1, 1)
            filename = f"animation/{index:04d}.png"
            image.crop(crop).save(OUTPUT / filename, optimize=True)
        animation["frames"].append({"image": filename,
            "rect": [round(position[0] + crop[0] - origin[0], 3),
                     round(position[1] + crop[1] - origin[1], 3), crop[2] - crop[0], crop[3] - crop[1]]})
    animation["source_frames_sha256"] = source_digest.hexdigest()
    manifest["animation"] = animation
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(path.stat().st_size for path in OUTPUT.rglob("*.png"))
    print(f"Exported src.Load: {count} frames, {total / 1024 / 1024:.2f} MiB PNG assets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reexport-animation", action="store_true")
    args = parser.parse_args()
    build(args.reexport_animation)
