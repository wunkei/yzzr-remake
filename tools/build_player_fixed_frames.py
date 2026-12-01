"""Render the original player SWF with its Head MovieClip held on one frame.

Player.as:143/2247 defaults ``headFrame`` to 1. In PlayerMc_X0_v940.swf,
Head is sprite 82 and its first frame places DefineShape2 #7: vector paths,
not a bitmap. Render those paths inside the original sprite 248 matrices;
resampling an exported head PNG and erasing/replacing its silhouette loses
detail, changes occlusion, and requires an incorrect artificial neck offset.

Only a temporary copy of Head's timeline is changed. The native renderer uses
the ORIGINAL sprite bounds, [-8177,3629,-4373,712] twips, giving 591x255 PNGs
and registration (408.85,218.65). Freezing Head changes the inferred bounds,
so a normal CLI sprite export without this explicit rectangle would shift
the character. No post-render resize, mask, alpha compositing or offset is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

try:
    from .build_sel_map_assets import find_ffdec
    from .extract_swf_timeline import decode_movie, tag_records
except ImportError:
    from build_sel_map_assets import find_ffdec
    from extract_swf_timeline import decode_movie, tag_records


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SWF = ROOT / "yzzr_all_swf" / "PlayerMc_X0_v940.swf"
DEFAULT_OUTPUT = ROOT / "python_assets" / "player0_fixed_frames"
JAVA_RENDERER = Path(__file__).with_name("RenderPlayerFrames.java")
HEAD_ID = 82
PLAYER_ID = 248
RENDER_VERSION = 2


def _tag_start(data: bytes) -> int:
    return 8 + (5 + 4 * (data[8] >> 3) + 7) // 8 + 4


def _pack_tag(code: int, payload: bytes) -> bytes:
    if len(payload) < 63:
        return struct.pack("<H", (code << 6) | len(payload)) + payload
    return struct.pack("<HI", (code << 6) | 63, len(payload)) + payload


def freeze_head(data: bytes, target_head: int = 1, *, hidden: bool = False) -> bytes:
    """Hold the selected source display list; preserve every other SWF tag.

    Replaying preceding placement/removal tags without their ShowFrame tags
    produces the selected frame's exact display list. Headless is an empty
    clip, equivalent to Head.visible=false, so covered body pixels survive.
    The input must already be decompressed by decode_movie.
    """
    if not 1 <= target_head <= 59:
        raise ValueError("Head frame must be between 1 and 59")
    chunks = []
    found = False
    for code, start, end in tag_records(data, _tag_start(data), len(data)):
        payload = data[start:end]
        if code == 39 and struct.unpack_from("<H", payload)[0] == HEAD_ID:
            found = True
            controls = []
            frame = 1
            for child_code, child_start, child_end in tag_records(data, start + 4, end):
                if child_code == 1:
                    if frame == target_head:
                        break
                    frame += 1
                elif child_code != 0 and not hidden:
                    controls.append(_pack_tag(child_code, data[child_start:child_end]))
            if frame != target_head:
                raise ValueError(f"Head frame {target_head} is absent from source")
            payload = (struct.pack("<HH", HEAD_ID, 1) + b"".join(controls)
                       + _pack_tag(1, b"") + _pack_tag(0, b""))
        chunks.append(_pack_tag(code, payload))
    if not found:
        raise ValueError("Source SWF does not contain Head sprite 82")
    result = b"FWS" + data[3:_tag_start(data)] + b"".join(chunks)
    return result[:4] + struct.pack("<I", len(result)) + result[8:]


def _frame_count(data: bytes) -> int:
    for code, start, end in tag_records(data, _tag_start(data), len(data)):
        if code == 39 and struct.unpack_from("<H", data, start)[0] == PLAYER_ID:
            return struct.unpack_from("<H", data, start + 2)[0]
    raise ValueError("Source SWF does not contain player sprite 248")


def render_player_frames(
    output_dir: Path,
    *,
    target_head: int = 1,
    hidden: bool = False,
    force: bool = False,
    frames: list[int] | None = None,
    source: Path = DEFAULT_SWF,
    ffdec: Path | None = None,
) -> int:
    """Rasterize source vectors once at native resolution using FFDec Java."""
    output_dir = Path(output_dir)
    source = Path(source).resolve()
    data, _, _ = decode_movie(source)
    frame_count = _frame_count(data)
    selected = sorted(set(frames if frames is not None else range(1, frame_count + 1)))
    if any(frame < 1 or frame > frame_count for frame in selected):
        raise ValueError(f"Player frame must be between 1 and {frame_count}")
    frozen = freeze_head(data, target_head, hidden=hidden)
    provenance = {
        "render_version": RENDER_VERSION,
        "source": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "head_sprite": HEAD_ID,
        "head_frame": target_head,
        "head_hidden": hidden,
        "player_sprite": PLAYER_ID,
        "frame_count": frame_count,
        "renderer": "FFDec SWF.frameToImageGet, original source RECT, zoom=1",
    }
    manifest_path = output_dir / "render_manifest.json"
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    current = all(previous.get(key) == value for key, value in provenance.items())
    verified_frames = set(previous.get("rendered_frames", [])) if current else set()
    needed = [frame for frame in selected
              if force or frame not in verified_frames or not (output_dir / f"{frame}.png").exists()]
    if not needed:
        return 0

    ffdec = Path(ffdec) if ffdec is not None else find_ffdec()
    libraries = ffdec.parent / "lib"
    if not (libraries / "ffdec_lib.jar").is_file():
        raise FileNotFoundError(f"FFDec library not found in {libraries}")
    java, javac = shutil.which("java"), shutil.which("javac")
    if not java or not javac:
        raise FileNotFoundError("A Java JDK with java and javac is required for source rendering")

    with tempfile.TemporaryDirectory(prefix="player-head-source-") as temp_name:
        temporary = Path(temp_name)
        altered_swf = temporary / "player_frozen_head.swf"
        altered_swf.write_bytes(frozen)
        classpath = str(libraries / "*")
        subprocess.run([javac, "-encoding", "UTF-8", "-cp", classpath,
                        "-d", str(temporary), str(JAVA_RENDERER)], check=True, capture_output=True, text=True)
        rendered = temporary / "frames"
        result = subprocess.run([
            java, "-Djava.awt.headless=true", "-cp", str(temporary) + os.pathsep + classpath,
            "RenderPlayerFrames", str(source), str(altered_swf), str(rendered),
            ",".join(map(str, needed)),
        ], check=True, capture_output=True, text=True)
        geometry = json.loads(result.stdout.strip().splitlines()[-1])
        output_dir.mkdir(parents=True, exist_ok=True)
        for frame in needed:
            shutil.copyfile(rendered / f"{frame}.png", output_dir / f"{frame}.png")
        completed = sorted(set((previous.get("rendered_frames", []) if current else []) + needed))
        manifest_path.write_text(json.dumps({**provenance, **geometry, "rendered_frames": completed},
                                            ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(needed)


def build_player_fixed_frames(target_head: int = 1, output_dir: Path | None = None, force: bool = False) -> int:
    return render_player_frames(output_dir or DEFAULT_OUTPUT, target_head=target_head, force=force)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", type=int, default=1, help="Original Head frame (1-59)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--frames", help="Optional comma-separated frame numbers for source review")
    parser.add_argument("--ffdec", type=Path, help="FFDec executable beside its lib directory")
    args = parser.parse_args()
    frames = [int(value) for value in args.frames.split(",")] if args.frames else None
    count = render_player_frames(args.output, target_head=args.head, force=args.force, frames=frames, ffdec=args.ffdec)
    print(f"Rendered {count} original vector frames to {args.output}")


if __name__ == "__main__":
    main()
