"""Render the source player with Head hidden, preserving all body pixels.

Original Player.noHead hides the child clip. An empty temporary Head timeline
has the same rendering result without erasing pixels from an existing PNG.
"""

from __future__ import annotations

import argparse
from pathlib import Path

try:
    from .build_player_fixed_frames import ROOT, render_player_frames
except ImportError:
    from build_player_fixed_frames import ROOT, render_player_frames


OUTPUT = ROOT / "python_assets" / "player0_headless_frames"


def build_headless_frames(force: bool = False, output_dir: Path | None = None) -> int:
    return render_player_frames(output_dir or OUTPUT, hidden=True, force=force)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(f"Rendered {build_headless_frames(args.force, args.output)} headless frames to {args.output}")
