"""Export original start/selection button states without procedural highlights."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_player_fixed_frames import _pack_tag, _tag_start
from tools.build_sel_map_assets import (BitReader, decompress_swf, find_ffdec, get_sprite_frames,
                                        iter_tags, parse_place, parse_svg_origin)
from tools.build_stage1_stage2_assets import parse_swf_dictionary

SOURCE = ROOT / "(SWF Data)/scripts/_assets/assets.swf"
BUILD = ROOT / ".build/start_interactions"
START = ROOT / "python_assets/start_screen/assets/buttons"
OUTPUT = ROOT / "python_assets/onboarding/interactions"
START_BUTTONS = (7195, 7227, 7257, 7261, 7351, 7356, 7359, 7379, 7299, 7395, 7374, 4251)
STATES = {"up": "1_up", "over": "2_over", "down": "3_down", "hit": "4_hittest"}


def export(ids, extension, kinds, source=SOURCE, prefix=""):
    target = BUILD / (prefix + extension)
    target.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(find_ffdec()), "-selectid", ",".join(map(str, ids)), "-select", "1-2",
                    "-format", ",".join(f"{kind}:{extension}" for kind in kinds.split(",")),
                    "-export", kinds, str(target), str(source)], check=True, capture_output=True)
    return target


def folder(root, cid, kind):
    return next(root.rglob(f"{'DefineButton2' if kind == 'button' else 'DefineSprite'}_{cid}*"))


def build():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sprites, shape_bounds, _, _ = parse_swf_dictionary(SOURCE)
    placements = {v["name"]: v for v in get_sprite_frames(sprites[7019][1])[1].values() if v["name"]}
    controls = {"reset": "re_btn", "confirm": "ok_btn", "sword": "jian", "staff": "zhang", "fist": "quan", "dao": "dao"}
    ids = [placements[name]["cid"] for name in controls.values()]
    png = export((*START_BUTTONS, *ids), "png", "button,sprite")
    svg = export((*ids, 4251), "svg", "button,sprite")
    for cid in START_BUTTONS:
        destination = START / f"DefineButton2_{cid}"
        destination.mkdir(parents=True, exist_ok=True)
        source = folder(png, cid, "button")
        for name in STATES.values():
            # Existing up/over/hit exports are already the same source pixels.
            shutil.copyfile(source / f"{name}.png", destination / f"{name}.png")

    # SimpleButton4251 hitTestState contains Shape4250 with alpha zero.
    # Flash tests its geometry, independent of fill opacity. Preserve the
    # exact source rectangle on the same export canvas as its visual states.
    hit_path = START / "DefineButton2_4251/4_hittest.png"
    with Image.open(hit_path) as raw_hit:
        slot_hit = Image.new("RGBA", raw_hit.size)
    slot_origin = parse_svg_origin(folder(svg, 4251, "button") / "4_hittest.svg", slot_hit.size)
    x0, x1, y0, y1 = shape_bounds[4250]
    hit_bounds = [round(x0 + slot_origin[0]), round(y0 + slot_origin[1]),
                  round(x1 + slot_origin[0]), round(y1 + slot_origin[1])]
    ImageDraw.Draw(slot_hit).rectangle((hit_bounds[0], hit_bounds[1], hit_bounds[2] - 1, hit_bounds[3] - 1),
                                      fill=(255, 255, 255, 255))
    slot_hit.save(hit_path)
    saves = get_sprite_frames(sprites[7406][1])[1]
    raw = decompress_swf(SOURCE)
    text_bounds = {}
    for code, data in iter_tags(raw[_tag_start(raw):]):
        if code == 37 and 7396 <= struct.unpack_from("<H", data)[0] <= 7403:
            bits = BitReader(data, 2)
            nbits = bits.read_ub(5)
            text_bounds[struct.unpack_from("<H", data)[0]] = [bits.read_sb(nbits) / 20 for _ in range(4)]
    slot_manifest = {"symbol_id": 4251, "origin": slot_origin, "source_panel_position": [131, 39],
                     "hit_shape_id": 4250, "hit_shape_bounds": shape_bounds[4250],
                     "slots": {p["name"]: {"matrix": list(p["mat"])} for p in saves.values()
                               if p["name"] and p["name"].startswith("save") and p["cid"] == 4251},
                     "texts": {p["name"]: {"matrix": list(p["mat"]), "bounds": text_bounds[p["cid"]]}
                               for p in saves.values() if p["cid"] in text_bounds}}
    (START.parent.parent / "save_interactions.json").write_text(json.dumps(slot_manifest, indent=2) + "\n", encoding="utf-8")

    # Remove named controls from a temporary copy of WQ_Interface so shifted
    # SimpleButton over states do not leave the old wooden sign underneath.
    tags = []
    for code, data in iter_tags(raw[_tag_start(raw):]):
        if code == 39 and struct.unpack_from("<H", data)[0] == 7019:
            children = []
            for child_code, child_data in iter_tags(data[4:]):
                if child_code in (26, 70) and parse_place(child_code, child_data)["name"]:
                    continue
                children.append(_pack_tag(child_code, child_data))
            data = data[:4] + b"".join(children)
        tags.append(_pack_tag(code, data))
    clean = raw[:_tag_start(raw)] + b"".join(tags)
    clean = b"FWS" + clean[3:4] + struct.pack("<I", len(clean)) + clean[8:]
    temporary = BUILD / "selection-background.swf"
    temporary.write_bytes(clean)
    base_png = export((7019,), "png", "sprite", temporary, "background_")
    base_svg = export((7019,), "svg", "sprite", temporary, "background_")
    path = folder(base_png, 7019, "sprite") / "1.png"
    with Image.open(path) as source_image:
        image = source_image.convert("RGBA")
        origin = parse_svg_origin(folder(base_svg, 7019, "sprite") / "1.svg", image.size)
        image.crop((round(origin[0]), round(origin[1]), round(origin[0]) + 940,
                    round(origin[1]) + 580)).save(OUTPUT / "background.png")

    manifest = {"source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(), "fps": 27, "controls": {}}
    for name, instance in controls.items():
        placement = placements[instance]
        cid = placement["cid"]
        kind = "button" if name in ("reset", "confirm") else "sprite"
        pdir, sdir = folder(png, cid, kind), folder(svg, cid, kind)
        result = {"symbol_id": cid, "position": list(placement["mat"][4:]), "states": {}}
        states = STATES if kind == "button" else {"up": "1", "over": "2"}
        for state, frame in states.items():
            with Image.open(pdir / f"{frame}.png") as raw_image:
                image = raw_image.convert("RGBA")
                origin = parse_svg_origin(sdir / f"{frame}.svg", image.size)
                crop = image.getbbox() or (0, 0, 1, 1)
                filename = f"{name}_{state}.png"
                image.crop(crop).save(OUTPUT / filename)
            result["states"][state] = {"image": filename, "offset": [crop[0] - origin[0], crop[1] - origin[1]]}
        manifest["controls"][name] = result
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Exported original start and profession-selection interactions")


if __name__ == "__main__":
    build()
