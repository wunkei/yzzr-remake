"""Export the original NewMC double-jump burst without re-drawing its art."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.build_sel_map_assets import find_ffdec, parse_svg_origin
from tools.build_stage1_stage2_assets import parse_swf_dictionary

SOURCE = ROOT / "yzzr_all_swf" / "newMc_v1840.swf"
OUTPUT = ROOT / "python_assets" / "double_jump"
BUILD = ROOT / ".build" / "double_jump"


def build_assets():
    sprites, _bounds, symbols, _labels = parse_swf_dictionary(SOURCE)
    symbol = symbols["二段跳效果"]
    ffdec = find_ffdec()
    for extension in ("png", "svg"):
        target = BUILD / extension
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ffdec), "-format", f"sprite:{extension}", "-selectid", str(symbol),
                        "-export", "sprite", str(target), str(SOURCE)], check=True, capture_output=True)
    png_dir = next((BUILD / "png").glob(f"DefineSprite_{symbol}_*"))
    svg_dir = next((BUILD / "svg").glob(f"DefineSprite_{symbol}_*"))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    frames = {}
    for path in sorted(png_dir.glob("*.png"), key=lambda p: int(p.stem)):
        with Image.open(path) as raw:
            image = raw.convert("RGBA")
            crop = image.getbbox() or (0, 0, 1, 1)
            origin = parse_svg_origin(svg_dir / f"{path.stem}.svg", image.size)
            image.crop(crop).save(OUTPUT / path.name)
        frames[path.stem] = {"image": path.name, "origin": [round(origin[0] - crop[0], 4), round(origin[1] - crop[1], 4)],
                             "source_crop": list(crop)}
    manifest = {"source": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
                "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                "symbol_id": symbol, "source_class": "二段跳效果", "logic_fps": 27,
                "frame_count": sprites[symbol][0], "blend_mode": "screen",
                "remove_at_final_frame": True, "frames": frames}
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(frames)} native double-jump frames")


if __name__ == "__main__":
    build_assets()
