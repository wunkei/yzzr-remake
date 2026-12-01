# Map0 NPC interaction states

`tools/build_lobby_npc_assets.py` exports the six original `Map0_v1910/buttons/DefineButton2_*` NPC buttons. The up, over, down and HitTest states retain a shared canvas. The explorer is mirrored in every state, matching `Map_0_0.moveChild`.

`npc_buttons.json` records each button and its up-state alpha bounds. Runtime positioning keeps the existing visible character's feet anchored, then offsets every full state by those same bounds. This preserves the original over-state glow and speech bubble without making the character jump when hovered. Interaction uses the separate original HitTest alpha mask, calculated once and translated by the town camera in logical pixels.

The extra proximity instructions previously drawn by Python are removed. NPC service panels are still the existing partial Python implementations; exporting these buttons does not claim those panels have been migrated.

# Three-stage progression

`stage_progression.py` follows `(SWF Data)/scripts/src/Strat.as:236-238` and `GameData.as:GuanKaXX`. A new game opens ordinary difficulty in the first stage. Clearing a stage opens the next playable stage's ordinary difficulty; clearing ordinary promotes that stage to two stars, and clearing hard promotes it to three stars. Repeated or hero clears do not add a fourth star.

The current playable sequence is **1 → 2 → 7**. This intentionally replaces the source's numerical `gameNum + 1` progression because only these three levels are implemented. Other map artwork remains visible but cannot launch an unimplemented stage. `Sel_NanDu.as` supplies the one/two/three-star difficulty gating.

Source challenge mode uses difficulty table 5 (`TiaoZhan_Interface.as`), server-provided stage fees, daily attempts and other entry requirements. It is not the fourth difficulty card. The original challenge toggle is retained, but entry remains unavailable until those systems are migrated. The existing Python runtime table-5 alias is preserved for compatibility and direct tests.
