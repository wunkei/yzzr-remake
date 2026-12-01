"""Rebuild town NPC images from the original Map0 button artwork.

Map_0_0.moveChild places these buttons at native scale (1.0), with the
explorer mirrored on X. Normalizing every exported canvas to 96 pixels high
also shrinks its transparent padding, leaving most characters only about
half their original height. Keep native pixels and crop alpha bounds instead.
"""

from pathlib import Path
import json

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Map0_v1910" / "buttons"
OUTPUT = ROOT / "python_assets" / "lobby"

# Native cropped sizes: 101x102, 219x235, 104x100, 80x99, 96x112, 78x100.
NPC_ASSETS = (
    ("DefineButton2_549_src.npc.技能", "npc_skill.png", False),
    ("DefineButton2_536_src.npc.悬赏", "npc_board.png", False),
    ("DefineButton2_532_src.npc.药品", "npc_potion.png", False),
    ("DefineButton2_543_src.npc.探险家", "npc_explorer.png", True),
    ("DefineButton2_525_src.npc.村长", "npc_chief.png", False),
    ("DefineButton2_518_src.npc.装备", "npc_equip.png", False),
)


def build_lobby_npc_assets() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = {"source": "Map0_v1910/buttons", "npcs": {}}
    for directory, filename, mirror_x in NPC_ASSETS:
        source = SOURCE / directory / "1_up.png"
        with Image.open(source) as original:
            image = original.convert("RGBA")
        bounds = image.getchannel("A").getbbox()
        if bounds is None:
            raise ValueError(f"NPC artwork is fully transparent: {source}")
        image = image.crop(bounds)
        if mirror_x:
            image = ImageOps.mirror(image)
        image.save(OUTPUT / filename)
        # All four SimpleButton states share the same source canvas. Retain
        # the over state's speech/glow and the deliberately separate hit art.
        states = {}
        for name, source_name in (("up", "1_up.png"), ("hover", "2_over.png"),
                                  ("down", "3_down.png"), ("hit", "4_hittest.png")):
            with Image.open(SOURCE / directory / source_name) as original:
                state = original.convert("RGBA")
            if mirror_x:
                state = ImageOps.mirror(state)
            state_name = f"{Path(filename).stem}_{name}.png"
            state.save(OUTPUT / state_name)
            states[name] = state_name
            if name == "up":
                registered_bounds = state.getchannel("A").getbbox()
        manifest["npcs"][Path(filename).stem] = {
            "source_button": directory, "states": states,
            "up_bounds": list(registered_bounds), "mirror_x": mirror_x,
        }
        print(f"{filename}: {image.width}x{image.height}")
    (OUTPUT / "npc_buttons.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build_lobby_npc_assets()
