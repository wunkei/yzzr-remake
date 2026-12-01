# Original double jump

Rebuild with `python tools/build_double_jump_assets.py` (FFDec required).
The manifest records the source SWF SHA-256 and each exported frame's registration.

- `(SWF Data)/scripts/com/hotpoint/braveManIII/models/player/PlayerData.as:424`
  initializes `d1` at level 1; fresh characters already have double jump.
- `src/Player.as:993` enables `jumpX2` from `d1`. `onKEY_DOWN:3085` stores a
  single `jKey` request; `KeyControl:3093` leaves it pending during action locks.
- `KeyControl:3231` permits a first jump when `jumping == 0` and a second when
  `jumpX2 && jumping < 2`. No Down+Jump drop-through branch exists here.
  Walking off an edge does not itself increment the counter. Landings clear it.
- `runPower:3883` replaces only earlier entries tagged `跳`; skill/knockback
  motion is preserved. `MoveData:3918` sums movement before gravity and the
  integer pixel loop. Power is 145 over 8 ticks with parabola 0.3 at 27 Hz.
- `MoveRun:3979` tests the root minus 100 against solid `MapData1` during ascent.
  One-way `MapData2` surfaces only affect descent.
- `KeyControl:3239` creates `二段跳效果` at the player's world root in
  `moveChild_Other`. It remains at that location, above the player draw layer.
- `newMc_v1840.swf` exports this class as symbol 1476 with six frames. Its
  child uses `PlaceObject3` blend mode 4, SCREEN (also present in FFDec SVG).
  The renderer uses the screen equation `255-(255-dst)*(255-src)/255` rather
  than treating the black-backed JPEG artwork as ordinary alpha imagery.
- `src/NewMC.as:Over` removes it upon reaching the final, blank frame.

Wing-based flight and pet transformation jump behavior are separate source
systems and are not introduced by this migration.
