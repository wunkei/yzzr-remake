"""Extract original Stage 1 & Stage 2 maps (Map1_v2.swf, Map2_v2.swf)
and monster sprites/timelines/hitboxes (Enemy1.swf, Enemy2_v2.swf).

Run from repo root:
    python tools/build_stage1_stage2_assets.py
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path
import sys
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_sel_map_assets import (
    BitReader,
    decompress_swf,
    find_ffdec,
    get_sprite_frames,
    iter_tags,
    parse_svg_origin,
)
SWF_DIR = ROOT / "yzzr_all_swf"
SWF_DATA_DIR = ROOT / "(SWF Data)"
ASSETS_DIR = ROOT / "python_assets"
MAPS_OUT_DIR = ASSETS_DIR / "maps"
ENEMIES_OUT_DIR = ASSETS_DIR / "enemies"
SETTLEMENT_OUT_DIR = ASSETS_DIR / "settlement"
BUILD_DIR = ROOT / ".build" / "stage1_2_extract"


def _mul_mat(
    m1: tuple[float, float, float, float, float, float],
    m2: tuple[float, float, float, float, float, float],
) -> tuple[float, float, float, float, float, float]:
    """Multiply two 2D affine matrices (sx, sy, sk0, sk1, tx, ty)."""
    a1, d1, b1, c1, tx1, ty1 = m1
    a2, d2, b2, c2, tx2, ty2 = m2
    a = a1 * a2 + c1 * b2
    b = b1 * a2 + d1 * b2
    c = a1 * c2 + c1 * d2
    d = b1 * c2 + d1 * d2
    tx = a1 * tx2 + c1 * ty2 + tx1
    ty = b1 * tx2 + d1 * ty2 + ty1
    return (a, d, b, c, tx, ty)


def _transform_rect(
    mat: tuple[float, float, float, float, float, float],
    bounds: tuple[float, float, float, float],
) -> list[float]:
    """Transform (xmin, xmax, ymin, ymax) by affine matrix and return [x, y, w, h] relative to (0,0)."""
    a, d, b, c, tx, ty = mat
    x0, x1, y0, y1 = bounds
    pts = [
        (a * x + c * y + tx, b * x + d * y + ty)
        for x in (x0, x1)
        for y in (y0, y1)
    ]
    min_x = min(p[0] for p in pts)
    max_x = max(p[0] for p in pts)
    min_y = min(p[1] for p in pts)
    max_y = max(p[1] for p in pts)
    return [round(min_x, 1), round(min_y, 1), round(max_x - min_x, 1), round(max_y - min_y, 1)]


def parse_swf_dictionary(swf_path: Path) -> tuple[dict[int, tuple[int, bytes]], dict[int, list[float]], dict[str, int], dict[int, list[tuple[int, str]]]]:
    swf_data = decompress_swf(swf_path)
    nb = (swf_data[8] >> 3) & 0x1F
    rect_end = 8 + (5 + nb * 4 + 7) // 8
    sprites: dict[int, tuple[int, bytes]] = {}
    shape_bounds: dict[int, list[float]] = {}
    symbols: dict[str, int] = {}
    labels: dict[int, list[tuple[int, str]]] = {}

    for code, pl in iter_tags(swf_data[rect_end + 4 :]):
        if code in (2, 22, 32, 83):
            cid = struct.unpack_from("<H", pl, 0)[0]
            br = BitReader(pl, 2)
            rnb = br.read_ub(5)
            shape_bounds[cid] = [br.read_sb(rnb) / 20.0 for _ in range(4)]
        elif code == 39:
            cid, fc = struct.unpack_from("<HH", pl, 0)
            body = pl[4:]
            sprites[cid] = (fc, body)
            f = 1
            sp_labels: list[tuple[int, str]] = []
            for scode, spl in iter_tags(body):
                if scode == 43:
                    lbl = spl.split(b"\x00")[0].decode("utf-8", "ignore")
                    sp_labels.append((f, lbl))
                elif scode == 1:
                    f += 1
            if sp_labels:
                labels[cid] = sp_labels
        elif code == 76:
            cnt = struct.unpack_from("<H", pl, 0)[0]
            pos = 2
            for _ in range(cnt):
                cid = struct.unpack_from("<H", pl, pos)[0]
                pos += 2
                nul = pl.index(0, pos)
                name = pl[pos:nul].decode("utf-8", "ignore")
                pos = nul + 1
                symbols[name] = cid

    return sprites, shape_bounds, symbols, labels


def build_maps(ffdec: Path) -> dict[str, Any]:
    MAPS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    map_manifest: dict[str, Any] = {}

    configs = [
        (
            1,
            "Map1_v2.swf",
            {1: 72, 2: 62, 3: 52, 4: 42, 5: 8},
            {1: (76, 0.0), 2: (64, 0.0), 3: (54, 0.0), 4: (44, 14.0), 5: (12, 0.0)},
        ),
        (
            2,
            "Map2_v2.swf",
            {1: 69, 2: 60, 3: 51, 4: 42, 5: 8},
            {1: (70, 0.0), 2: (61, 0.0), 3: (52, 19.0), 4: (43, 0.0), 5: (12, 0.0)},
        ),
    ]

    for lvl, swf_name, main_cids, fg_cids in configs:
        swf_path = SWF_DIR / swf_name
        sprites, _, symbols, _ = parse_swf_dictionary(swf_path)
        tmp_dir = BUILD_DIR / f"map_{lvl}"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        sel_ids = sorted(set(main_cids.values()) | {x[0] for x in fg_cids.values()})
        subprocess.run(
            [
                str(ffdec),
                "-selectid",
                ",".join(map(str, sel_ids)),
                "-export",
                "sprite",
                str(tmp_dir),
                str(swf_path),
            ],
            check=True,
            capture_output=True,
        )

        lvl_info: dict[str, Any] = {}
        for sub in range(1, 6):
            sym_name = f"Map_{lvl}_{sub}"
            sym_cid = symbols[sym_name]
            f1 = get_sprite_frames(sprites[sym_cid][1]).get(1, {})

            door_type = "继续"
            door_pos = [1450.0, 520.0]
            for _, dinfo in sorted(f1.items()):
                if dinfo["name"] in ("继续", "回村"):
                    door_type = dinfo["name"]
                    door_pos = [round(dinfo["mat"][4], 1), round(dinfo["mat"][5], 1)]

            mcid = main_cids[sub]
            mdir = next(tmp_dir.glob(f"DefineSprite_{mcid}*"))
            bg_file = f"map_{lvl}_{sub}.png"
            with Image.open(mdir / "1.png") as im:
                rgba = im.convert("RGBA")
                rgba.save(MAPS_OUT_DIR / bg_file)
                w, h = rgba.size

            lvl_info[str(sub)] = {
                "symbol": sym_name,
                "background": f"maps/{bg_file}",
                "size": [w, h],
                "door_name": door_type,
                "door_pos": door_pos,
            }
            print(f"[Map] Exported {sym_name} -> {bg_file} ({w}x{h}), door={door_type} at {door_pos}")

        map_manifest[str(lvl)] = lvl_info

    return map_manifest


def build_enemies(ffdec: Path) -> dict[str, Any]:
    ENEMIES_OUT_DIR.mkdir(parents=True, exist_ok=True)
    enemy_manifest: dict[str, Any] = {}

    configs = [
        (
            "Enemy1.swf",
            [
                ("snake", "小蛇", 1, 165),
                ("cyclops", "独眼怪", 2, 192),
                ("boss_snake", "BOSS眼镜蛇", 3, 109),
            ],
        ),
        (
            "Enemy2_v2.swf",
            [
                ("umbrella", "雨伞怪", 4, 131),
                ("cyclops2", "独眼怪2", 5, 100),
                ("boss_longneck", "Boss长脖怪", 6, 73),
                ("longneck_totem", "长脖怪图腾", 100, 169),
            ],
        ),
    ]

    hit_shape_bounds = (-40.0, 40.0, -100.0, 0.0)
    hitxx_shape_bounds = (-40.0, 40.0, -40.0, 40.0)

    for swf_name, monster_list in configs:
        swf_path = SWF_DIR / swf_name
        sprites, _, symbols, labels = parse_swf_dictionary(swf_path)
        hit_cid = symbols.get("src.Hit")
        hitxx_cid = symbols.get("src.HitXX")

        tmp_p = BUILD_DIR / f"{swf_name}_png"
        tmp_s = BUILD_DIR / f"{swf_name}_svg"
        shutil.rmtree(tmp_p, ignore_errors=True)
        shutil.rmtree(tmp_s, ignore_errors=True)

        sel_ids = ",".join(str(item[3]) for item in monster_list)
        subprocess.run(
            [str(ffdec), "-selectid", sel_ids, "-export", "sprite", str(tmp_p), str(swf_path)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                str(ffdec),
                "-format",
                "sprite:svg",
                "-selectid",
                sel_ids,
                "-export",
                "sprite",
                str(tmp_s),
                str(swf_path),
            ],
            check=True,
            capture_output=True,
        )

        for key, cn_name, monster_id, cid in monster_list:
            pdir = next(tmp_p.glob(f"DefineSprite_{cid}*"))
            sdir = next(tmp_s.glob(f"DefineSprite_{cid}*"))
            pngs = sorted(pdir.glob("*.png"), key=lambda p: int(p.stem))
            with Image.open(pngs[0]) as im1:
                canvas_w, canvas_h = im1.size
            ox, oy = parse_svg_origin(sdir / "1.svg", (canvas_w, canvas_h))

            # Compute tight union bounding box across all frames
            u_x0, u_y0, u_x1, u_y1 = canvas_w, canvas_h, 0, 0
            for p in pngs:
                with Image.open(p) as im:
                    bb = im.getbbox()
                    if bb:
                        u_x0 = min(u_x0, bb[0])
                        u_y0 = min(u_y0, bb[1])
                        u_x1 = max(u_x1, bb[2])
                        u_y1 = max(u_y1, bb[3])
            if u_x1 <= u_x0 or u_y1 <= u_y0:
                u_x0, u_y0, u_x1, u_y1 = 0, 0, canvas_w, canvas_h

            # Save cropped frames to python_assets/enemies/<key>/
            dest_dir = ENEMIES_OUT_DIR / key
            shutil.rmtree(dest_dir, ignore_errors=True)
            dest_dir.mkdir(parents=True, exist_ok=True)
            for p in pngs:
                with Image.open(p) as im:
                    cropped = im.convert("RGBA").crop((u_x0, u_y0, u_x1, u_y1))
                    cropped.save(dest_dir / p.name)

            crop_ox = round(ox - u_x0, 2)
            crop_oy = round(oy - u_y0, 2)
            crop_w = u_x1 - u_x0
            crop_h = u_y1 - u_y0

            # Parse timeline actions from SWF frame labels
            total_frames = len(pngs)
            sp_labels = labels.get(cid, [])
            timeline: dict[str, list[Any]] = {}
            for idx, (start_f, lbl_name) in enumerate(sp_labels):
                end_f = sp_labels[idx + 1][0] - 1 if idx + 1 < len(sp_labels) else total_frames
                loop = lbl_name in ("站立", "移动", "跳", "跳跃")
                timeline[lbl_name] = [start_f, end_f, loop]

            # Parse hurtbox (src.Hit) and per-frame attack hitboxes (src.HitXX)
            top_frames = get_sprite_frames(sprites[cid][1])
            hurtbox = [-30.0, -90.0, 60.0, 90.0]
            for _, dinfo in top_frames.get(1, {}).items():
                if dinfo["cid"] == hit_cid or dinfo["name"] == "hit":
                    hurtbox = _transform_rect(dinfo["mat"], hit_shape_bounds)
                    break

            attack_hitboxes: dict[str, list[float]] = {}
            for start_f, lbl_name in sp_labels:
                if not lbl_name.startswith("攻击"):
                    continue
                dmap = top_frames.get(start_f, {})
                for _, dinfo in sorted(dmap.items()):
                    scid = dinfo["cid"]
                    if scid == hit_cid or scid not in sprites:
                        continue
                    parent_mat = dinfo["mat"]
                    sub_frames = get_sprite_frames(sprites[scid][1])
                    for sf_idx, sdmap in sorted(sub_frames.items()):
                        main_frame = start_f + sf_idx - 1
                        if main_frame > total_frames:
                            break
                        for _, sinfo in sorted(sdmap.items()):
                            if sinfo["cid"] == hitxx_cid:
                                combined = _mul_mat(parent_mat, sinfo["mat"])
                                attack_hitboxes[str(main_frame)] = _transform_rect(
                                    combined, hitxx_shape_bounds
                                )

            enemy_manifest[key] = {
                "key": key,
                "name": cn_name,
                "monster_id": monster_id,
                "swf": swf_name,
                "symbol_cid": cid,
                "frame_count": total_frames,
                "canvas_size": [crop_w, crop_h],
                "origin": [crop_ox, crop_oy],
                "hurtbox": hurtbox,
                "timeline": timeline,
                "attack_hitboxes": attack_hitboxes,
            }
            print(
                f"[Enemy] Exported {cn_name} ({key}): {total_frames} frames, "
                f"size={crop_w}x{crop_h}, origin=({crop_ox}, {crop_oy}), "
                f"hurtbox={hurtbox}, hit_frames={ sorted(map(int, attack_hitboxes.keys())) }"
            )

    return enemy_manifest


def build_settlement_assets() -> dict[str, Any]:
    """Copy original WinShow (cid=2656) and GameOver (cid=4265) backgrounds and buttons."""
    SETTLEMENT_OUT_DIR.mkdir(parents=True, exist_ok=True)
    copies = {
        "winshow_bg.jpg": SWF_DATA_DIR / "images" / "2637.jpg",
        "winshow_back_up.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2645" / "1_up.png",
        "winshow_back_over.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2645" / "2_over.png",
        "winshow_back_down.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2645" / "3_down.png",
        "winshow_back_hit.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2645" / "4_hittest.png",
        "winshow_re_up.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2650" / "1_up.png",
        "winshow_re_over.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2650" / "2_over.png",
        "winshow_re_down.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2650" / "3_down.png",
        "winshow_re_hit.png": SWF_DATA_DIR / "buttons" / "DefineButton2_2650" / "4_hittest.png",
        "gameover_bg.jpg": SWF_DATA_DIR / "images" / "4253.jpg",
        "gameover_re_up.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4259" / "1_up.png",
        "gameover_re_over.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4259" / "2_over.png",
        "gameover_re_down.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4259" / "3_down.png",
        "gameover_re_hit.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4259" / "4_hittest.png",
        "gameover_back_up.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4264" / "1_up.png",
        "gameover_back_over.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4264" / "2_over.png",
        "gameover_back_down.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4264" / "3_down.png",
        "gameover_back_hit.png": SWF_DATA_DIR / "buttons" / "DefineButton2_4264" / "4_hittest.png",
    }
    for dst_name, src_path in copies.items():
        if src_path.is_file():
            shutil.copy2(src_path, SETTLEMENT_OUT_DIR / dst_name)

    return {
        "winshow": {
            "symbol": "src.WinShow",
            "symbol_cid": 2656,
            "size": [940, 580],
            "background": "settlement/winshow_bg.jpg",
            "re_btn": {
                "pos": [505.0, 468.9],
                "size": [177, 55],
                "up": "settlement/winshow_re_up.png",
                "over": "settlement/winshow_re_over.png",
                "down": "settlement/winshow_re_down.png",
                "hit": "settlement/winshow_re_hit.png",
            },
            "back_btn": {
                "pos": [716.0, 472.9],
                "size": [176, 51],
                "up": "settlement/winshow_back_up.png",
                "over": "settlement/winshow_back_over.png",
                "down": "settlement/winshow_back_down.png",
                "hit": "settlement/winshow_back_hit.png",
            },
            "texts": {
                "time_txt": [682.0, 159.7, 188.0, 33.0],
                "lianji_txt": [682.0, 217.7, 188.0, 33.0],
                "num_txt": [682.0, 279.7, 188.0, 33.0],
                "num2_txt": [682.0, 341.7, 228.25, 33.0],
                "p_txt": [720.95, 400.65, 98.0, 33.0],
                "XX_txt": [92.05, 527.9, 827.9, 17.0],
            },
        },
        "gameover": {
            "symbol": "src.GameOver",
            "symbol_cid": 4265,
            "size": [940, 580],
            "background": "settlement/gameover_bg.jpg",
            "re_btn": {
                "pos": [484.0, 468.9],
                "size": [177, 60],
                "up": "settlement/gameover_re_up.png",
                "over": "settlement/gameover_re_over.png",
                "down": "settlement/gameover_re_down.png",
                "hit": "settlement/gameover_re_hit.png",
            },
            "back_btn": {
                "pos": [693.0, 468.9],
                "size": [174, 56],
                "up": "settlement/gameover_back_up.png",
                "over": "settlement/gameover_back_over.png",
                "down": "settlement/gameover_back_down.png",
                "hit": "settlement/gameover_back_hit.png",
            },
        },
    }


def main() -> None:
    ffdec = find_ffdec()
    maps_meta = build_maps(ffdec)
    enemies_meta = build_enemies(ffdec)
    settlement_meta = build_settlement_assets()

    manifest_path = ASSETS_DIR / "stage1_stage2_manifest.json"
    manifest_data = {
        "maps": maps_meta,
        "enemies": enemies_meta,
        "settlement": settlement_meta,
    }
    manifest_path.write_text(
        json.dumps(manifest_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Saved manifest to {manifest_path}")


if __name__ == "__main__":
    main()
