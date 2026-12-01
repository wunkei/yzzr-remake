"""Extract all five original Map7 scenes and their collision surfaces.

The source SWF is read-only. FFDec renders each named source layer directly
at the 1600x600 world rectangle; no screenshot scaling or color-based ground
detection is used. Ground curves come from _Data.Data1's actual vector paths.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.build_sel_map_assets import find_ffdec, get_sprite_frames
from tools.build_stage1_stage2_assets import parse_swf_dictionary

SOURCE = ROOT / "yzzr_all_swf" / "Map7.swf"
OUTPUT = ROOT / "python_assets" / "volcano"


def path_segments(path: str):
    """Read FFDec's absolute M/L/Q path; retain the exact quadratic geometry."""
    tokens = re.findall(r"[MLQZ]|[-+]?(?:\d*\.\d+|\d+)", path)
    index = 0
    current = (0.0, 0.0)
    command = None
    while index < len(tokens):
        if tokens[index] in ("M", "L", "Q", "Z"):
            command = tokens[index]
            index += 1
        if command == "Z":
            continue
        count = 4 if command == "Q" else 2
        values = list(map(float, tokens[index:index + count]))
        index += count
        end = tuple(values[-2:])
        if command == "L":
            yield (current, end)
        elif command == "Q":
            yield (current, tuple(values[:2]), end)
        current = end
        if command == "M":
            command = "L"


def surface_y(segments, x: float) -> float:
    """First intersection of an exact source fill with a vertical world ray."""
    candidates = []
    for segment in segments:
        a, b = segment[0], segment[-1]
        if len(segment) == 2:
            if a[0] == b[0]:
                if abs(x - a[0]) < 1e-7:
                    candidates.append(min(a[1], b[1]))
            elif min(a[0], b[0]) <= x <= max(a[0], b[0]):
                t = (x - a[0]) / (b[0] - a[0])
                candidates.append(a[1] + t * (b[1] - a[1]))
        else:
            c = segment[1]
            qa, qb, qc = a[0] - 2 * c[0] + b[0], 2 * (c[0] - a[0]), a[0] - x
            if abs(qa) < 1e-10:
                roots = [-qc / qb] if abs(qb) > 1e-10 else []
            else:
                disc = qb * qb - 4 * qa * qc
                roots = [(-qb + sign * math.sqrt(disc)) / (2 * qa) for sign in (-1, 1)] if disc >= 0 else []
            for t in roots:
                if 0 <= t <= 1:
                    candidates.append((1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1])
    if not candidates:
        raise ValueError(f"No source ground at x={x}")
    return min(candidates)


def ground_platform(path: str, translation) -> dict:
    """Preserve hidden ground outside the 1600-pixel visible map.

    GameData.Where spawns at camera - 200 and camera + 1140. Map7's
    original ground extends beyond both ends to support those enemies;
    clipping this collision shape to the rendered canvas makes them fall.
    Samples start at an integer world x so the runtime's O(1) sampler can
    index them directly, with the solid rect ending at the last sample.
    """
    segments = list(path_segments(path))
    tx, ty = translation
    x_values = [point[0] + tx for segment in segments for point in segment]
    left, right = math.ceil(min(x_values)), math.floor(max(x_values))
    points = [[x, round(surface_y(segments, x - tx) + ty, 5)]
              for x in range(left, right + 1)]
    top = math.floor(min(point[1] for point in points))
    bottom = math.ceil(max(point[1] + ty for segment in segments for point in segment))
    return {"rect": [left, top, right - left, bottom - top], "is_one_way": False,
            "slope_points": points}


def build_assets(source: Path = SOURCE, output: Path = OUTPUT):
    sprites, _, symbols, _ = parse_swf_dictionary(source)
    if not all(f"Map_7_{sub}" in symbols for sub in range(1, 6)):
        raise ValueError("Map7.swf is not the original volcano map (check source download/referrer)")
    ffdec = find_ffdec()
    java, javac = shutil.which("java"), shutil.which("javac")
    if not java or not javac:
        raise FileNotFoundError("Java JDK is required for native map rendering")
    output.mkdir(parents=True, exist_ok=True)
    submaps = {}
    renders = []
    shape_ids = []
    for sub in range(1, 6):
        symbol = f"Map_7_{sub}"
        root = get_sprite_frames(sprites[symbols[symbol]][1])[1]
        named = {item["name"]: item for item in root.values() if item["name"]}
        data = named["_Data"]
        data_children = get_sprite_frames(sprites[data["cid"]][1])[1]
        ground = next(item for item in data_children.values() if item["name"] == "Data1")
        ground_child = next(iter(get_sprite_frames(sprites[ground["cid"]][1])[1].values()))
        shape_ids.append(ground_child["cid"])
        door = named["回村" if sub == 5 else "继续"]
        info = {
            "symbol": symbol,
            "size": [1600, 600],
            "background": f"volcano/map_7_{sub}.png",
            "door_name": "回村" if sub == 5 else "继续",
            "door_pos": list(door["mat"][4:]),
            "source_ground_shape": ground_child["cid"],
            "source_ground_translation": list(data["mat"][4:]),
            "source_layer_ids": {},
        }
        for name, key in (("_move", "parallax"), ("map_", "scenery"), ("moveChild", "foreground")):
            item = named[name]
            filename = f"map_7_{sub}_{key}.png"
            info[key] = f"volcano/{filename}"
            info["source_layer_ids"][key] = item["cid"]
            renders.append(f"{item['cid']}:{filename}")
        submaps[str(sub)] = info

    with tempfile.TemporaryDirectory(prefix="volcano-map-") as temporary:
        temp = Path(temporary)
        classpath = str(ffdec.parent / "lib" / "*")
        subprocess.run([javac, "-encoding", "UTF-8", "-cp", classpath, "-d", str(temp),
                        str(Path(__file__).with_name("RenderVolcanoMaps.java"))], check=True, capture_output=True)
        subprocess.run([java, "-Djava.awt.headless=true", "-cp", str(temp) + os.pathsep + classpath,
                        "RenderVolcanoMaps", str(source), str(output), *renders], check=True, capture_output=True)
        subprocess.run([str(ffdec), "-selectid", ",".join(map(str, shape_ids)), "-format", "shape:svg",
                        "-export", "shape", str(temp / "shapes"), str(source)], check=True, capture_output=True)
        for sub, info in submaps.items():
            svg = ET.parse(temp / "shapes" / f"{info['source_ground_shape']}.svg")
            paths = [p.attrib["d"] for p in svg.iter("{http://www.w3.org/2000/svg}path")]
            # The first path is the outside map boundary; the second is the walkable ground.
            if len(paths) != 2:
                raise ValueError(f"Unexpected source collision paths in {info['symbol']}")
            path = paths[1]
            platform = ground_platform(path, info["source_ground_translation"])
            points = platform["slope_points"]
            info["platforms"] = [platform]
            info["source_ground_path"] = path
            # Keep a complete background for consumers without parallax support.
            with Image.open(output / f"map_7_{sub}_parallax.png") as back, Image.open(output / f"map_7_{sub}_scenery.png") as scene:
                image = back.convert("RGBA")
                image.alpha_composite(scene.convert("RGBA"))
                image.save(output / f"map_7_{sub}.png")
            print(f"{info['symbol']}: ground {min(p[1] for p in points):.2f}..{max(p[1] for p in points):.2f}, door {info['door_pos']}")

    manifest = {"source": "yzzr_all_swf/Map7.swf", "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "stage": 7, "parallax_factor": 0.5, "submaps": submaps}
    (output / "maps.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    build_assets()
