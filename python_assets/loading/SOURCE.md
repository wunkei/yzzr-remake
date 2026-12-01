# Original loading screen

Generated with `python tools/build_loading_assets.py` from
`(SWF Data)/scripts/_assets/assets.swf`; its SHA256 is stored in manifest.json.
The builder only modifies a temporary copy under `.build/loading/`.

## Screen and progress

- `src/Load.as` embeds **symbol3948**. `Main.Loading()` calls `Load.Open()`;
  `Main.onLoading()` enters the game and closes the loader after all resources
  finish. Ordinary levels have three source loading phases. Town initialization
  uses 27 phases for a new player and 23 for subsequent entry.
- `ClassLoader.progressFun()` computes `Math.round(bytesLoaded / bytesTotal *
  100)` for the current SWF. `Load.onLoading()` sets
  `load_mc.load100_mc.scaleX = percentLoaded / 100` and updates the percentage
  text and phase count. Local Python loading should report its real completed
  jobs/total jobs; no artificial waits or downloaded-byte claims are needed.
- `LoadInGame` uses **LoadMovic4236**, a spinner for lazy panels. `NewLoad` and
  `NewLoad2` manage equipment/skill/music queues. They are not the full-screen
  loading progress UI and are intentionally not exported here.

## Composition and geometry

All manifest rectangles are in the native **940×580 stage coordinates**.
Draw in this order:

1. `background` combines Shape3557 and Shape3947, cropped to the stage. This
   excludes the original off-stage editing artwork and text.
2. `bar.track` (Shape3558), followed by `bar.fill` (Shape3561 and sprite3562).
3. Clip the fill to the progress mask: origin `[260.05, 274.4]`, width
   `475.8 * progress / 100`, height `38.00579833984375`. Draw no fill at zero.
   The left edge stays fixed; do not compress the gradient image horizontally.
4. `bar.frame` (sprite3564) covers the fill perimeter.
5. Source texts and the current `animation` frame at their listed coordinates.

Clear the stage to `stage_background_color` (`[51, 51, 51]`, the source SWF
SetBackgroundColor) first. The source background bitmap begins at x=2, leaving
the first two stage columns transparent; the crop deliberately preserves it.

The root `load_mc` is symbol3565 at `[211.55, 42.4]`. Its `load100_mc`
(sprite3560/Shape3559) is an authoring-colored **clipDepth=7 mask**, not visible
red art. Its authored scaleX is 0.9028778076171875, but Load.onLoading replaces
that scale with the progress fraction; the exported gradient is therefore
unclipped so the runtime can apply the live mask correctly.

`texts.load_name_txt` is the visible white 16px SimHei phase label at
`[404.95, 305.4]`. `texts.gun_txt` is the white 12px SimSun centered source tip
at `[2, 561.2]`; source tips change every 135 ticks (5 seconds at 27 FPS).
The duplicate source `load_txt` percentage fields are below the stage at
y=620.25 and y=651.4; their original positions are preserved. The manifest
also retains their source metadata and original authoring text.

## Animation and loading cost

The `_mc` animation is **symbol3944**, placed at `[479.65, 284.5]`, with all
**612 original frames at 27 FPS**. The loop lasts 22⅔ seconds. The default
builder uses the repository's existing original FFDec frame export for ordinary
frames and crops only transparent bounds; no frames are skipped or resized.
Each frame or layer records its own stage rectangle, so cropping does not shift
the figures.

Frames 53–90 use `layers` instead of a single `image`/`rect`. Sprite3790 places
sprite3696 at depth77 with Flash blend mode8 (add). Flattening that effect into
a transparent PNG produces an opaque black rectangle. The builder therefore
exports three depth groups from the original timeline: behind, add, and front.
Draw these `layers` in array order with normal alpha blending except where
`blend` is `add`, which requires `pygame.BLEND_RGB_ADD`. Additive RGB values
already include the source alpha (`additive_rgb_premultiplied: true`); do not
multiply the alpha a second time. Normal character outlines retain their
original RGBA values. The source matrices, color transforms and frame clocks
are preserved. A composite of frame60 was visually checked against FFDec's
original source animation rendered directly over the source background.

`--reexport-animation` regenerates all frames directly with FFDec. The original
frame-sequence hash is included in the manifest for provenance. Load images
on demand, starting with the background, bar layers and the first needed
animation frame; do not preload all 612 frames just to display a loader.

The complete PNG set is **18,656,435 bytes (17.79 MiB)** across **692 PNG files**:
four static layers, 574 ordinary animation frames, and 114 layers for the 38
additive frames. The four static layers plus the first animation frame total
**667,127 bytes (0.64 MiB)**.
