# Original system menu

`tools/build_system_menu_assets.py` exports the original artwork and placement
matrices from the two SWFs whose SHA256 hashes are in `manifest.json`.

- `src/Play_Interface.as`, `File_OPEN`, `系统菜单关闭`, `画质`, `键位`, `保存`, `回城`:
  file_mc toggles from the system dock, hides on rollout, selects high/low
  quality, opens SetKeyPanel, saves with an 800-frame cooldown, or revives the
  player in town. `gameStop_btn` uses MOUSE_DOWN; the other actions use CLICK.
- `Play_Interface` symbol 1617 places file_mc symbol 388 at (439.25,333.55).
  Its named dynamic children are exported separately; a temporary SWF copy
  supplies the background. The original SWF is never modified.
- `src/GameStop.as`, symbol 4233: full-stage pause image and click-anywhere resume.
- `com/hotpoint/braveManIII/views/setKeyPanel/SetKeyPanel.as` and
  `Panel_key_v1.swf`, root symbol 150: 16 source key slots, native keycap labels,
  reset, confirmation, close, and the incomplete-binding warning. Reusing a
  key unassigns its previous action; close discards the draft. Only 1P is shown.

The Python port maps the quality toggle to filtered/unfiltered raster scaling;
pre-exported Flash art cannot be rerasterized as live vectors. The default
window remains 940×580. Key remapping applies to migrated player actions and
their HUD labels. Transfer/monster skills shown by the source panel are not
implemented by this port.

Explicit menu saves write eight local slots to ignored `python_save_slots.json`
using atomic replacement and validation. They preserve progression, inventory,
rolled equipment, player state, keys and quality, and never modify the original
Flash/4399 save format. Slot labels represent persisted data only.

Pointer input uses logical 940×580 coordinates at every display scale. Buttons
require a press and release on the same active control; modals and letterboxing
cannot activate controls underneath them. Source pause intentionally accepts
the next click anywhere in the stage.
