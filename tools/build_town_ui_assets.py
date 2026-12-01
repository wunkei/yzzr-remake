"""Extract the original town map entrance and bottom menu at SWF coordinates.

The button artwork and hit states come from the original SimpleButtons. The
registration points come from Play_Interface's display list; its single-player
constructor moves goGame_btn to (836, 470).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import struct
import subprocess

from PIL import Image

try:
    from .build_hud_and_bag_assets import decompress_swf, iter_swf_tags, swf_tag_stream
    from .build_sel_map_assets import BitReader, find_exported_dir, find_ffdec, parse_place, parse_svg_origin
except ImportError:
    from build_hud_and_bag_assets import decompress_swf, iter_swf_tags, swf_tag_stream
    from build_sel_map_assets import BitReader, find_exported_dir, find_ffdec, parse_place, parse_svg_origin


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "(SWF Data)"
SWF = SOURCE / "scripts" / "_assets" / "assets.swf"
OUTPUT = ROOT / "python_assets" / "town_ui"
STATE_NAMES = {"up": "1_up", "hover": "2_over", "down": "3_down", "hit": "4_hittest"}


def source_placements() -> tuple[dict, dict]:
    display_lists = {}
    for code, data in swf_tag_stream(decompress_swf(SWF)):
        if code == 39 and struct.unpack_from("<H", data)[0] in (1617, 355):
            display_lists[struct.unpack_from("<H", data)[0]] = [
                parse_place(tag, payload)
                for tag, payload in iter_swf_tags(data[4:])
                if tag in (26, 70)
            ]
    return (
        {item["name"]: item for item in display_lists[1617] if item["name"]},
        {item["name"] or str(item["cid"]): item for item in display_lists[355]},
    )


def source_ticker(source_code: str) -> dict:
    """Read the town hints, EditText format and placement from their source."""
    messages = json.loads(re.search(r"private var infoArr0:Array = (\[.*?\]);", source_code).group(1))
    initial_counter = int(re.search(r"滚动提示time:int = (\d+);", source_code).group(1))
    interval = int(re.search(r"滚动提示time % (\d+) == 0", source_code).group(1))
    tags = list(swf_tag_stream(decompress_swf(SWF)))
    text_data = next(data for tag, data in tags if tag == 37 and struct.unpack_from("<H", data)[0] == 1342)
    info_data = next(data for tag, data in tags if tag == 39 and struct.unpack_from("<H", data)[0] == 1343)
    placement = next(parse_place(tag, data) for tag, data in iter_swf_tags(info_data[4:]) if tag in (26, 70))
    reader = BitReader(text_data, 2)
    nbits = reader.read_ub(5)
    xmin, xmax, ymin, ymax = [reader.read_sb(nbits) / 20 for _ in range(4)]
    reader.align()
    offset = reader.byte_pos
    flags0, flags1 = text_data[offset:offset + 2]
    offset += 2
    assert flags0 & 1 and flags0 & 4 and flags1 & 32
    font_id, font_height = struct.unpack_from("<HH", text_data, offset)
    offset += 4
    color = list(text_data[offset:offset + 4])
    offset += 4
    if flags0 & 2:
        offset += 2
    align, left_margin, right_margin, indent, leading = struct.unpack_from("<BHHHh", text_data, offset)
    offset += 9
    offset = text_data.index(0, offset) + 1  # variable name
    default_text = text_data[offset:text_data.index(0, offset)].decode("utf-8")
    font_data = next(data for tag, data in tags if tag in (48, 75) and struct.unpack_from("<H", data)[0] == font_id)
    font_name = font_data[5:5 + font_data[4]].rstrip(b"\0").decode("utf-8")
    x, y = placement["mat"][4:]
    return {
        "messages": messages,
        "interval_ticks": interval,
        "source_fps": 27,
        "initial_counter": initial_counter,
        "selection": "random",
        "field": {
            "source_id": 1342,
            "instance": "info_mc._txt",
            "position": [x, y],
            "rect": [x + xmin, y + ymin, xmax - xmin, ymax - ymin],
            "font_name": font_name,
            "font_size": font_height / 20,
            "color": color,
            "align": {0: "left", 1: "right", 2: "center", 3: "justify"}[align],
            "leading": leading / 20,
            "default_text": default_text,
            # PlaceObject3's GlowFilter on _txt: color 003366ff, blur 3x3,
            # fixed8 strength 0x0580, one pass, composite source enabled.
            "glow": {"color": [0, 51, 102, 255], "blur_x": 3, "blur_y": 3, "strength": 5.5},
        },
    }


def build(svg_directory: Path | None = None) -> dict:
    root, dock = source_placements()
    button_instances = {
        "map_select": (root["goGame_btn"], None),
        "pet": (dock["CW_mc"], root["_Move_mc2"]),
        "bag": (dock["Xbag_mc"], root["_Move_mc2"]),
        "system": (dock["Xfile_mc"], root["_Move_mc2"]),
        "shop": (dock["Xshop_mc"], root["_Move_mc2"]),
    }
    if svg_directory is None:
        svg_directory = ROOT / ".build" / "town_ui_review" / "export_svg"
        svg_directory.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            str(find_ffdec()), "-format", "button:svg", "-selectid",
            ",".join(str(item["cid"]) for item, _ in button_instances.values()),
            "-export", "button", str(svg_directory), str(SWF),
        ], check=True, capture_output=True)

    source_code = (SOURCE / "scripts" / "src" / "Play_Interface.as").read_text("utf-8")
    single_player_position = [
        float(re.search(rf"this\.goGame_btn\.{axis} = ([0-9.]+);", source_code).group(1))
        for axis in ("x", "y")
    ]
    (OUTPUT / "buttons").mkdir(parents=True, exist_ok=True)
    manifest = {
        "stage_size": [940, 580],
        "source": {
            "swf": "(SWF Data)/scripts/_assets/assets.swf",
            "interface_symbol": 1617,
            "dock_symbol": 355,
            "code": "(SWF Data)/scripts/src/Play_Interface.as",
        },
        "dock_origin": list(root["_Move_mc2"]["mat"][4:]),
        "buttons": {},
        "backgrounds": [],
    }
    for name, (item, parent) in button_instances.items():
        cid = item["cid"]
        matrix = item["mat"]
        assert matrix[:4] == (1.0, 1.0, 0.0, 0.0), (name, matrix)
        position = list(matrix[4:])
        if parent:
            position = [position[i] + parent["mat"][4 + i] for i in range(2)]
        authoring_position = position[:]
        if name == "map_select":
            position = single_player_position
        png_dir = find_exported_dir(SOURCE / "buttons", f"DefineButton2_{cid}")
        svg_parent = svg_directory / "buttons" if (svg_directory / "buttons").is_dir() else svg_directory
        svg_dir = find_exported_dir(svg_parent, f"DefineButton2_{cid}")
        states = {}
        boxes = []
        for state, stem in STATE_NAMES.items():
            image = Image.open(png_dir / f"{stem}.png").convert("RGBA")
            origin = parse_svg_origin(svg_dir / f"{stem}.svg", image.size)
            bounds = image.getchannel("A").getbbox()
            if bounds:
                boxes.append(tuple(bounds[i] - origin[i % 2] for i in range(4)))
            states[state] = image, origin
        left, top = math.floor(min(box[0] for box in boxes)), math.floor(min(box[1] for box in boxes))
        right, bottom = math.ceil(max(box[2] for box in boxes)), math.ceil(max(box[3] for box in boxes))
        size = right - left, bottom - top
        filenames = {}
        for state, (image, origin) in states.items():
            canvas = Image.new("RGBA", size)
            canvas.alpha_composite(image, (round(-origin[0] - left), round(-origin[1] - top)))
            filename = f"buttons/{name}_{state}.png"
            canvas.save(OUTPUT / filename)
            filenames[state] = filename
        manifest["buttons"][name] = {
            "source_id": cid,
            "instance": item["name"],
            "position": position,
            "authoring_position": authoring_position,
            "local_top_left": [left, top],
            "size": list(size),
            "rect": [round(position[0] + left, 3), round(position[1] + top, 3), *size],
            "states": filenames,
        }

    # _Move_mc2 has a transparent mouse area (shape 318) and a gold border
    # (sprite 321 -> shape 320 -> bitmap 319). Shape 320 starts at x=-28.
    sx, sy, r0, r1, tx, ty = dock["321"]["mat"]
    assert r0 == r1 == 0
    border = Image.open(SOURCE / "images" / "319.png").convert("RGBA")
    border = border.resize((round(border.width * sx), round(border.height * sy)), Image.Resampling.LANCZOS)
    border.save(OUTPUT / "dock_background.png")
    dock_x, dock_y = manifest["dock_origin"]
    manifest["backgrounds"].append({
        "image": "dock_background.png",
        "source_id": 321,
        "rect": [round(dock_x + tx - 28 * sx, 3), round(dock_y + ty, 3), *border.size],
    })
    manifest["map_action"] = {
        "event": "mouse_down",
        "visible_when": "gameNum == 0",
        "default": "SelMap.Open()",
        "underworld": "gameNum2 == 4: SelMap.Open(0, 0, 3, 3)",
    }
    manifest["ticker"] = source_ticker(source_code)
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg-directory", type=Path, help="Reuse an existing FFDec SVG export")
    args = parser.parse_args()
    result = build(args.svg_directory)
    for key, button in result["buttons"].items():
        print(f"{key}: {button['rect']}")
