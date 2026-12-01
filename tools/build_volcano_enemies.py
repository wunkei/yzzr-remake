"""Export native Enemy7_v2 sprites, registration points and attack timelines."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import struct
import sys
from xml.etree import ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_sel_map_assets import find_ffdec, get_sprite_frames, parse_svg_origin, decompress_swf, iter_tags, parse_place
from tools.build_stage1_stage2_assets import parse_swf_dictionary, _mul_mat, _transform_rect

SWF = ROOT / "yzzr_all_swf" / "Enemy7_v2.swf"
BUILD = ROOT / ".build" / "volcano_enemies"
OUTPUT = ROOT / "python_assets"
MONSTERS = (
    ("volcano_dinosaur3", "小恐龙3", 20),
    ("volcano_dinosaur4", "小恐龙4", 21),
    ("volcano_firebird", "火鸟", 22),
    ("volcano_boss", "熔岩魔", 23),
)
EFFECTS = (
    ("volcano_fireball", "小恐龙火球", 0),
    ("volcano_fire_charge", "火焰冲击", 0),
    ("volcano_lava_column", "熔岩柱", 0),
    ("volcano_fire_totem", "火图腾", 0),
    ("volcano_target", "提示点", 0),
)


def without_baked_projectiles(effect_ids: set[int]) -> Path:
    """Fly.onADDED_TO_STAGE reparents projectiles; omit them in body renders."""
    raw = decompress_swf(SWF)
    bits = raw[8] >> 3
    first_tag = 8 + (5 + bits * 4 + 7) // 8 + 4

    def tag(code: int, payload: bytes) -> bytes:
        size = len(payload)
        return (struct.pack("<H", code << 6 | min(size, 63))
                + (struct.pack("<I", size) if size >= 63 else b"") + payload)

    def filtered(body: bytes) -> bytes:
        result = []
        for code, payload in iter_tags(body):
            if code == 39:
                payload = payload[:4] + filtered(payload[4:])
            elif code in (26, 70) and parse_place(code, payload)["cid"] in effect_ids:
                continue
            result.append(tag(code, payload))
        return b"".join(result)

    result = bytearray(raw[:first_tag] + filtered(raw[first_tag:]))
    result[:3] = b"FWS"
    struct.pack_into("<I", result, 4, len(result))
    path = BUILD / "Enemy7_body_only.swf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(result)
    return path


def build_enemies(ffdec: Path) -> dict:
    sprites, bounds, symbols, labels = parse_swf_dictionary(SWF)
    body_source = without_baked_projectiles({symbols[name] for _key, name, _mid in EFFECTS})
    for group, source, configs in (("bodies", body_source, MONSTERS), ("effects", SWF, EFFECTS)):
        ids = ",".join(str(symbols[name]) for _key, name, _mid in configs)
        for extension in ("png", "svg"):
            target = BUILD / group / extension
            target.mkdir(parents=True, exist_ok=True)
            subprocess.run([
                str(ffdec), "-format", f"sprite:{extension}", "-selectid", ids,
                "-export", "sprite", str(target), str(source),
            ], check=True, capture_output=True)

    def shape_bounds(symbol: str, default: tuple) -> tuple:
        for child in get_sprite_frames(sprites[symbols[symbol]][1]).get(1, {}).values():
            if child["cid"] in bounds:
                return tuple(bounds[child["cid"]])
        return default

    hit_cid = symbols["src.Hit"]
    hitxx_cid = symbols["src.HitXX"]
    hit_bounds = shape_bounds("src.Hit", (-40, 40, -100, 0))
    hitxx_bounds = shape_bounds("src.HitXX", (-40, 40, -40, 40))
    manifest = {}
    fly_path = next((ROOT / "(SWF Data)" / "binaryData").glob("*_src.Data2_Fly_dataX.bin"))
    fly_data = {row.findtext("名称"): {child.tag: child.text for child in row}
                for row in ET.parse(fly_path).getroot()}
    effect_keys = {symbols[name]: key for key, name, _mid in EFFECTS}
    for key, name, monster_id in MONSTERS + EFFECTS:
        cid = symbols[name]
        group = "bodies" if monster_id else "effects"
        png_dir = next((BUILD / group / "png").glob(f"DefineSprite_{cid}*"))
        svg_dir = next((BUILD / group / "svg").glob(f"DefineSprite_{cid}*"))
        frames = sorted(png_dir.glob("*.png"), key=lambda path: int(path.stem))
        with Image.open(frames[0]) as image:
            width, height = image.size
        ox, oy = parse_svg_origin(svg_dir / "1.svg", (width, height))
        union = [width, height, 0, 0]
        for path in frames:
            with Image.open(path) as image:
                box = image.getbbox()
                if box:
                    union = [min(union[0], box[0]), min(union[1], box[1]),
                             max(union[2], box[2]), max(union[3], box[3])]
        if union[2] <= union[0] or union[3] <= union[1]:
            union = [0, 0, width, height]
        destination = OUTPUT / "enemies" / key
        destination.mkdir(parents=True, exist_ok=True)
        for path in frames:
            with Image.open(path) as image:
                image.convert("RGBA").crop(tuple(union)).save(destination / path.name)
        frame_labels = labels[cid]
        timeline = {}
        for index, (start, action) in enumerate(frame_labels):
            end = frame_labels[index + 1][0] - 1 if index + 1 < len(frame_labels) else len(frames)
            timeline[action] = [start, end, action in ("站立", "移动")]
        top_frames = get_sprite_frames(sprites[cid][1])
        hurtbox = [-30, -90, 60, 90]
        for child in top_frames.get(1, {}).values():
            if child["cid"] == hit_cid or child.get("name") == "hit":
                hurtbox = _transform_rect(child["mat"], hit_bounds)
                break
        attack_hitboxes = {}
        projectile_spawns = {}
        # Enemy7's dinosaur3 places HitXX directly on the top timeline.
        # Fly assets likewise own their active hit shapes directly.
        for frame, children in top_frames.items():
            for child in children.values():
                if child["cid"] == hitxx_cid:
                    attack_hitboxes[str(frame)] = _transform_rect(child["mat"], hitxx_bounds)
        for start, action in frame_labels:
            if not action.startswith("攻击"):
                continue
            for child in top_frames.get(start, {}).values():
                child_id = child["cid"]
                if child_id == hit_cid or child_id not in sprites:
                    continue
                previous_effects = {}
                for local_frame, children in sorted(get_sprite_frames(sprites[child_id][1]).items()):
                    frame = start + local_frame - 1
                    if frame > timeline[action][1]:
                        continue
                    for depth, attack_child in children.items():
                        if attack_child["cid"] == hitxx_cid:
                            matrix = _mul_mat(child["mat"], attack_child["mat"])
                            attack_hitboxes[str(frame)] = _transform_rect(matrix, hitxx_bounds)
                        if attack_child["cid"] in effect_keys and previous_effects.get(depth) != attack_child["cid"]:
                            # Fly reparents itself using its immediate x/y,
                            # without carrying the enclosing art transform.
                            projectile_spawns.setdefault(str(frame), []).append({
                                "key": effect_keys[attack_child["cid"]],
                                "offset": list(attack_child["mat"][4:6]),
                            })
                    previous_effects = {depth: item["cid"] for depth, item in children.items()}
        attack_instances = {}
        previous_hit_frame = -2
        instance_start = 0
        for frame in sorted(map(int, attack_hitboxes)):
            if frame != previous_hit_frame + 1:
                instance_start = frame
            attack_instances[str(frame)] = instance_start
            previous_hit_frame = frame
        manifest[key] = {
            "key": key, "name": name, "monster_id": monster_id,
            "swf": SWF.name, "symbol_cid": cid, "frame_count": len(frames),
            "canvas_size": [union[2] - union[0], union[3] - union[1]],
            "origin": [round(ox - union[0], 2), round(oy - union[1], 2)],
            "hurtbox": hurtbox, "timeline": timeline,
            "attack_hitboxes": attack_hitboxes, "animation_fps": 27,
            "projectile_spawns": projectile_spawns,
            "attack_instances": attack_instances,
        }
        if not monster_id:
            source = fly_data[name]
            manifest[key]["fly"] = {
                "life": int(source["HP"]), "loop": source["循环"] == "true",
                "cross": source["穿越"] == "true", "time": int(source["时间"]),
                "speed_x": int(source["移动x"]), "speed_y": int(source["移动y"]),
            }
        print(f"Exported {key}: {len(frames)} frames; attacks {list(attack_hitboxes)}")
    return {
        "source": SWF.name, "source_sha256": hashlib.sha256(SWF.read_bytes()).hexdigest(),
        "enemies": manifest,
    }


def main() -> None:
    result = build_enemies(find_ffdec())
    output = OUTPUT / "volcano" / "enemies.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
