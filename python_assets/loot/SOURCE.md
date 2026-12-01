# Original ground items and inventory icons

These assets are exported from the v19200 decompiled source bundle at
`(SWF Data)/scripts/_assets/assets.swf`. The exact SHA-256 is recorded in
`manifest.json`. Rebuild with `python tools/build_loot_assets.py` and FFDec.

`src/obj.as` uses sprite 2632 for dropped objects. `frames/` contains all 521
native frames; `origin` retains the source registration point after alpha
cropping, and `pickup_bounds` comes from the transformed source vector bounds.
World drops must use these bounds and registration, not the inventory artwork.

`Shop_picNEW.as` uses sprite 3409 for inventory cells. `bag_frames/` contains
all 532 native frames on the original 62 by 60 pixel slot canvas. The common
`diKuang` child is symbol 2706 with source bounds `(0, 0, 62, 60)`.
`ItemsPanel.InitIcon()` assigns each Shop_picNEW instance the original slot's
x/y directly. The Python bag therefore draws these images from the slot's top
left without shrinking or centering. Frame 3 is pixel-identical to the existing
`python_assets/bag/items/armor_default.png`.

`world_loot.py` follows `src/obj.as` and `com/JhitTestPoint.as`:

- At 27 logic ticks per second, overlapping the player's hit rectangle and
  holding Down attempts pickup before applying falling movement.
- A full relevant bag leaves the item in the world. No pickup delay, automatic
  pickup, bounce, or expiry is added.
- The registration point is tested against map collision. An unsupported item
  moves down by 10 pixels per tick; it can stop up to nine pixels inside the
  filled terrain because the source tests before movement.
- `Enemy.as` creates ordinary drops around the dead enemy's x position and
  100 pixels above its y position. The ordinary money reward is immediate;
  sprite frames 360/361 belong to the separate monster-4010 reward behavior.

Two compatibility details are explicit: an offscreen death's final drop x is
clamped to `[1, world_width - 1]`, since the original `Enemy.ObjWhere()` can
leave a negative coordinate outside Python map collision; a repeated full-bag
message is suppressed until the player releases Down or moves away, while
pickup still retries on every original logic tick.
