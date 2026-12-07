# Stitching a mosaic

A stage never puts a tile exactly where it says, so at the recorded positions structures at a seam appear twice.
*Stitch* measures where neighbouring tiles really overlap and places them there: the seams disappear, and
distances across tiles become right. For ImSpector `.msr` mosaics.

:::{figure} /mosaic_stitch_compare.gif
:alt: A vessel at a tile overlap shown at the stage positions with a doubled wall, then stitched with one sharp wall
:width: 80%

A vessel cut by the overlap of two tiles (the yellow lines are tile outlines). At the stage positions recorded in
the file its wall appears twice, offset by about 13 px. Stitched, the tiles sit where their overlaps correlate
best, and the wall is one sharp ring.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

The *Mosaic* tab, next to *Display*, appears while a fused mosaic is shown. Under the header (tile count, size,
pixel size, overlap) come the groups *Layout and fusion* and *Registration*, the tables and the output buttons.
From top to bottom:

| Control | What it does | Default |
|---|---|---|
| *Stitch: align the overlapping tiles* | Off: tiles at the stage positions. On: overlaps registered, tiles placed accordingly. | off |
| *Blending* | How overlapping tiles are combined ([below](#blending)). | *Linear blend (feather across the overlap)* |
| *Sub-pixel placement* | Tiles at fractional positions (bilinear interpolation). | off |
| *Tile outlines* | The outline and name of every tile on the image. | off |
| *Use* | What is correlated: *3D: all planes*, *2D: maximum projection*, *2D: current plane*. | *3D: all planes* for z-stacks, else *2D: maximum projection* |
| *Search range* | How far a tile may be from its stage position (µm). | *auto (overlap width)* |
| *Z shift* | 3D only: how many planes tiles may be shifted in z against each other. | *none* |
| *Min. correlation* | Overlaps with a lower correlation r are not used. | 0.30 |
| *Orientation*, *Detect* | How the stage axes map onto the image; *Detect* finds it. | *stage X →, stage Y ↑  (default)* |
| *Register now*, *Cancel* | Register again with these settings; stop after the current overlap. | |
| *Overlaps*, *Tiles* | Tables of every overlap and every tile. | |
| *Save TIFF…*, *Video…*, *PNG…* | Write the fused mosaic as shown ([below](#saving-the-fused-mosaic)). | |
| *Copy report* | Tile positions and all overlap measurements as text. | |
| *Apply to all channels* | This layout, registration and blending for the other channels. Shown only when other mosaics of the file have the same tiles. | |

:::{figure} /mosaic_stitch_table.png
:alt: The Mosaic tab after stitching a 4 × 4 three-channel heart mosaic: options, summary, overlap table and the fused composite with tile outlines
:width: 100%

The *Mosaic* tab after stitching a 4 × 4 mosaic of three channels: *Stitch* (1), *Blending* (2), *Tile outlines*
on the image (3), *Use* *3D: all planes* (4), the summary and the *Overlaps* table (5) and *Apply to all channels*
(6). All 24 overlaps were used here.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## How to stitch

1. Open the `.msr` file. The first fused mosaic is shown, the *Mosaic* tab in front.
2. Check *Use*: *3D: all planes* for a z-stack (the default, most robust) or *2D: maximum projection* (fast).
3. Tick *Stitch: align the overlapping tiles*. The registration runs in the background: a progress bar
   (`5 / 24  x1 y0 ↔ x2 y0`, then `solving`) and *Cancel* appear. The summary reminds you that the other
   channels keep their layout until *Apply to all channels*.
4. Read the summary, e.g. "**Stitched.** 24 of 24 overlaps used (r 0.31–0.63), tiles moved by up to 19.1 µm
   relative to their stage positions, max residual 2.28 px; source: 3D volume".
5. Check the *Overlaps* table: grey rows were not used, and *Status* says why.
6. Click *Apply to all channels*: the other channels get the same layout.
7. Press {kbd}`C`: Composite merges the stitched channels.
8. Click *Save TIFF (3 channels)…* to write all channels into one file.

:::{tip}
Tick *Tile outlines* before you stitch: you see where each tile sits, and how the tiles move when you tick and
untick *Stitch*.
:::

## Stitch on and off

- Ticking *Stitch* with no registration yet starts one with the current settings, as *Register now* does.
- Unticking puts the tiles back at the stage positions. The registration is kept ("Registered (not shown).");
  ticking again shows it at once.
- *Register now* registers again, e.g. after you changed *Use* or *Min. correlation*.
- Only the **channel shown** is registered. The others keep their layout until
  [*Apply to all channels*](#apply-to-all-channels).
- Stitching changes the image size: the list reads *58 × 3853 × 3799* stitched instead of *58 × 3789 × 3789*
  (planes × height × width). A crop rectangle starts over on the whole image.
- A failed registration says so in red, "Registration failed: …", and the layout stays as it was.
- While a registration runs, *Register now*, *Detect*, *Stitch*, *Orientation*, *Use* and *Apply to all
  channels* are greyed out, and a busy bar in the status bar reads `registering…`. *Cancel* stops it after the
  current overlap: "Cancelled.".
- Exports still work meanwhile: they write the layout of the moment you click.
- Showing another mosaic, e.g. the other channel, cancels the run. Showing a stack that is not a mosaic lets it
  finish. Closing the file cancels it too.

## Registration options

### Use

- *3D: all planes*: all planes of each overlap are correlated together. Most robust for z-stacks; offered only for
  them.
- *2D: maximum projection*: the maximum projection of each overlap. Fast, one shift per tile.
- *2D: current plane*: only the plane at the current slider positions (Z, T …), not a projection shown.

### Search range

- How far a tile may be from its stage position, in µm.
- 0 shows *auto (overlap width)*: the width of the overlap, at least 16 px.
- A correlation peak at the edge of the search range is not used: the true shift may lie beyond it.

### Z shift

- Only with *3D: all planes*. Tiles may be shifted in z against each other by up to this many planes.
- *none* (0) keeps all tiles at the same z. With a z shift, the fused stack gets deeper by the largest z offset,
  and the Z slider range follows.

### Min. correlation

- r is the normalised cross-correlation of the two parts that overlap (1 = identical).
- With *3D: all planes*, r is computed on the maximum projections of the overlap, so one threshold fits 2D
  and 3D.
- Overlaps below it are not used. Their tiles follow the median shift of the other overlaps of the same grid step
  (the same move, e.g. `x2 → x3`, in every row; see [Outlier rules](#outlier-rules)).

### Orientation and Detect

- Eight ways the stage axes can map onto the image. The default, *stage X →, stage Y ↑  (default)*, fits
  TriMScope / ImSpector setups.
- The list, in its order: *stage X →, stage Y ↑  (default)*, *stage X →, stage Y ↓*, *stage X ←, stage Y ↑*,
  *stage X ←, stage Y ↓*, *stage Y →, stage X ↑*, *stage Y →, stage X ↓*, *stage Y ←, stage X ↑*,
  *stage Y ←, stage X ↓*. Each arrow is the way that stage coordinate grows in the image; in the last four, stage Y
  runs along the image width.
- *Detect* tries all eight on maximum projections and lists the mean overlap correlation of each, best first
  ("Mean overlap correlation per orientation (maximum projections):", then one line per orientation: its mean
  r and its name). It sets the best one, unless the current one is within 0.02 of it
  ("The current orientation is as good; kept.").
- *Detect* does not stitch. Tick *Stitch* afterwards.
- Choosing another orientation places the tiles anew at the stage positions, drops the registration and unticks
  *Stitch*.

## How the overlaps are measured

1. **Pairs**: every two tiles whose rectangles overlap at the stage positions by at least 3 % of a tile (corner
   neighbours only when their corner overlap is that large).
2. **Filter**: each overlap is high-pass filtered (difference of Gaussians, σ 1 and 8 px), so the small
   structures count, not the background.
3. **Shift**: cross-correlation over the search range. The best of several peaks is chosen by normalised
   cross-correlation (r) and refined to sub-pixel precision.
4. **Solve**: all used shifts are solved together (weighted least squares, weight r). A tile without a usable
   overlap follows the median error of its grid step; a tile without any overlap stays at its stage position.

### Outlier rules

Each rule leaves a note in brackets in the *Status* column of the *Overlaps* table, e.g.
`not used, residual 1.70 px (correlation 0.10 < 0.30)`:

| Rule | Overlap | Note |
|---|---|---|
| r below *Min. correlation* | not used | `correlation 0.27 < 0.30` |
| No correlation peak | not used | `no correlation peak` |
| Peak at the edge of the search range | not used | `at the edge of the search range` |
| Far off the other overlaps of its grid step (only steps with 3 or more used overlaps) | not used | `dropped: 69.5 px off the other links of this grid step` |
| Far off its grid step, but a loop of other overlaps confirms it (within 6 px) | used | `… px off the other links of its grid step, but confirmed by the other overlaps (… px)` |
| Disagrees by more than 3 px with the solved positions (the worst first, then solved again) | not used | `dropped: disagrees by … px with the other links` |

"Far off" means farther from the median of its step than half the search range (at least 9 px) or four robust
standard deviations of that step, whichever is larger. The summary counts the links of both *dropped* rules,
e.g. "8 of 12 overlaps used (…), 1 inconsistent dropped, …" (the 3 × 3 sample with *2D: maximum projection*).

:::{note}
**Why grid steps?** A stage tends to repeat its error for the same move (column c → c + 1 in every row). A false
peak in an overlap without structure lands anywhere in the search range, so it stands out among the others.
:::

## The tables

**Overlaps**, one row per overlap:

| Column | Shows |
|---|---|
| *Overlap* | The two tiles, `x0 y0 → x1 y0`. |
| *Shift vs. stage* | Measured minus recorded displacement, e.g. `+5.18, +8.30 µm` (px without a pixel size; `, z +1.00` with a z shift; `–` without a peak). Tooltip: the displacements in px. |
| *r* | Normalised cross-correlation. |
| *Status* | `used` or `not used`, the residual, and the note. Unused rows are grey. |

**Tiles**, one row per tile:

| Column | Shows |
|---|---|
| *Tile* | `x0 y0`. Tooltip: the origin in the mosaic in px (and z in planes). |
| *Stack* | The tile's stack, `S2`. Tooltip: its name in the file. |
| *Stage position* | Recorded position, e.g. `491.23, 543.09 µm` (`–` if none). |
| *Moved by* | Distance from the stage position, relative to the median move of all tiles (0 when not stitched). |

- {kbd}`Ctrl+C` in a table copies the selected rows.
- *Copy report* puts all tiles and overlaps on the clipboard, as the command line's `--info` prints them.

## Blending

How the pixels of overlapping tiles are combined. A change applies at once, also to the 3D view.

| *Blending* | In the overlap |
|---|---|
| *Linear blend (feather across the overlap)* (default) | Each tile's weight falls linearly from 1 to almost 0 towards its edge, over the width of the overlap, so one tile fades into the next. Hides intensity steps at the seams. |
| *Average of the overlapping tiles* | The mean of the tiles, all weighted alike. |
| *Maximum of the overlapping tiles* | The largest value of the tiles, pixel by pixel. |
| *None (later tiles on top, hard seams)* | No mixing: tiles drawn row by row, left to right, so the lower or right tile is on top. Shows the seams. |

- Pixels that no tile covers are 0, e.g. the corners of a stitched mosaic.
- Integer data stay integer: the fused value is rounded and clipped to the data type.
- Blending does not move the tiles: channels with different blending still merge in Composite. *Export all
  stacks* puts only channels with the same blending into one file.

## Sub-pixel placement and tile outlines

- *Sub-pixel placement* off (default): tiles sit on whole pixels, so every pixel outside the overlaps keeps its
  raw value.
- On: tiles sit at fractional positions, interpolated (bilinear). Composing a plane takes longer: about 3.5 times
  in a test on the 3 × 3 sample.
- *Tile outlines*: a yellow rectangle around each tile and its name, `x1 y1  S25`, in the 2D view. The outlines
  stay in place when the image is binned.
- With or without outlines, the status bar names the tile(s) under the cursor: `tile x1 y0 + x2 y0`.

## Apply to all channels

Stitching registers the channel shown. Stitch the channel with the most structure, then give its layout to the
others: *Apply to all channels* copies orientation, registration, layout, blending and sub-pixel placement. The
summary adds "Applied to 450/50 and 510/20."

:::{figure} /mosaic_stitch_notice.png
:alt: One channel of the 4 × 4 mosaic stitched: the orange notice in the Mosaic tab with its link, the highlighted Apply to all channels button, and the greyed-out Composite button with the reason in the status bar
:width: 100%

One channel stitched, two not: the *Mosaic* tab says so in orange, with a link that gives them this layout (1).
*Apply to all channels* is highlighted (2). *Composite* is greyed out; its tooltip and the status bar say why (3).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

- Composite merges only channels **placed alike**: same orientation, same layout (stage or stitched), same
  sub-pixel setting and the same tile positions. Otherwise their fused images differ in size or would not line up.
  Blending may differ.
- The orange notice offers the fix as a link:
  - the others not stitched: "… are still at the stage positions: … *Apply to all channels* gives them the layout
    of 450/50."
  - shown on a channel that is not stitched: "P_1 is stitched, P_6 not: … Place P_6 like *P_1*." The link (the
    channel name) takes over the other channel's stitching instead of undoing it; the summary adds
    "Placed like P_1.".
  - both stitched separately: "P_6 is placed otherwise (stitched apart): … *Give it the layout of P_1*, or place
    P_1 like *P_6*."
- The status bar says which channels Composite leaves out, e.g. "Composite leaves out 630/40, 510/20: placed
  otherwise than 450/50 (one stitched, the other not). Mosaic tab ▸ Apply to all channels places them alike."
- The button reads *Apply to all mosaics* when the other mosaics are repeats of the same detector, not channels.
- The notice and its links wait while a registration runs: its result comes first.

:::{warning}
Do not stitch each channel on its own. Two channels registered separately can land about 1 px apart, and
Composite then leaves one out as "stitched apart". Stitch one, then *Apply to all channels*.
:::

## Saving the fused mosaic

Every output writes the mosaic **as shown**: its layout and blending at the moment you click.

| Output | Where | What is written |
|---|---|---|
| TIFF of one channel | *Save TIFF…*, **File ▸ Save current stack as…**, {kbd}`Ctrl+S` | OME-TIFF or ImageJ TIFF, e.g. `<file>_mosaic_P_1_stitched.ome.tif` (`…_stage` when not stitched). |
| All channels in one file | Composite on ({kbd}`C`), then *Save TIFF (N channels)…* or **File ▸ Save composite (N channels) as…** | One multi-channel TIFF of the ticked channels, e.g. `<file>_mosaic_P_1_P_6_stitched.ome.tif`. |
| Video | *Video…*, **File ▸ Export video (MP4)…**, {kbd}`Ctrl+Shift+V` | A z sweep or timelapse as MP4. *Size* offers ½× and ¼× (mean of 2 × 2 or 4 × 4 pixels) for frames larger than 1024 px; ½× is preselected when the larger side exceeds 2048 px. |
| PNG | *PNG…* | The current 2D plane as shown, also while the 3D view is shown (**File ▸ Save view as PNG…** writes the 3D view then), e.g. `<file>_mosaic_P_1_stitched_Z12.png`. |
| Everything | **File ▸ Export all stacks as OME-TIFF…** ({kbd}`Ctrl+E`) or *…as ImageJ TIFF…* | Into the folder `<file>_tiff`: the tiles, plus every fused mosaic as shown; the channels of one scan placed and blended alike in one file, e.g. `M01_mosaic_P_1_P_6_stitched_linear.ome.tif`. A mosaic that cannot be written is listed as `ERROR`; the rest goes on. |

- The TIFF keeps the mosaic's description: tiles, layout, blending, overlap, orientation, tile origins and the
  registration summary.
- Files above about 4 GB are written as BigTIFF automatically.
- ImageJ TIFF holds 8-bit, 16-bit or 32-bit float data only.
- Channels of different size cannot share a file: place them alike first.
- The `metadata.json` that *Export all stacks* writes lists the tile files only, not the mosaics.

More in [Save a composite as one file](../export/saving.md#save-a-composite-as-one-file) and
[Export all stacks](../export/saving.md#export-all-stacks).

## Performance

- A fused plane is composed from the memory-mapped tiles when shown or saved: about 25 ms per 1440 × 1470 plane.
  The planes last used are cached, up to 256 MB per view or export (the 90 MB 3 × 3 sample is cached whole).
- 3 × 3 sample (9 tiles of 512 × 512 px × 22 planes, 0.7886 µm/px, 10 % overlap): the tiles are up to about
  30 px (23 µm) off their stage positions (the scan field is rotated by about 1.4° against the stage).
  - *3D: all planes*: about 3 s; all 12 overlaps used, agreeing within 0.6 px.
  - *2D: maximum projection*: 0.25 s; 8 of 12 used (three too weak, one false peak in the empty corner tile
    dropped); every tile within 1.3 px of the 3D result.
- Larger z-stacks, *3D: all planes*, on the test PC: a 4 × 4 mosaic of 1024 × 1024 px × 58 planes in 83–98 s;
  the 10 × 3 mosaic of 833 × 833 px × 124 planes in 148–166 s ([see it](3d-mosaic.md)).

## Limits

- Stitching corrects translations only: no rotation, no intensity or flat-field correction besides blending.
- The minimum and mean projections of a 3D mosaic whose tiles were shifted in z count the empty planes above or
  below a tile as 0. The maximum is not affected.
- Timelapse and FLIM / TCSPC mosaics are not tested yet.

## Command line

Stitch and save mosaics without the window, from a Python environment with the viewer's source:

```console
python msr_mosaic.py file.msr --align        # each mosaic stitched (3D for z-stacks, linear blend) as OME-TIFF
python msr_mosaic.py file.msr --info         # only list the mosaics and their tiles (with --align: overlaps)
```

| Option | Default | Meaning |
|---|---|---|
| `--align` | off | Register the overlaps (stitch) instead of using the stage positions. |
| `--blend` | `linear` | `linear`, `average`, `max` or `overwrite` (= *None*). |
| `--source` | `auto` | `volume` (3D, all planes) or `max` (maximum projection); `auto`: 3D for z-stacks. |
| `--z-shift N` | 0 | Allowed z shift between tiles in planes (3D only). |
| `--min-r R` | 0.3 | Minimum correlation of a used overlap. |
| `--subpixel` | off | Sub-pixel placement. |
| `--imagej` | off | ImageJ hyperstack TIFF instead of OME-TIFF. |
| `-o DIR`, `--outdir DIR` | next to each file | Output folder (created if missing). |
| `--info` | off | Only print the mosaics (and the registration); writes nothing. |

- One file per mosaic (channel), named after the detector, layout and blending:
  `<file>_M01_mosaic_<detector>_stitched_linear.ome.tif` (`_stage_` without `--align`).
- The search range is always auto and the orientation the default. Each channel is registered on its own.
- `--info` prints the same text as *Copy report*.
- Several files at once: `python msr_mosaic.py a.msr b.msr --align`. A file without a mosaic prints
  `no mosaic found`; the exit code is 1 when a file failed.
- ImSpector `.msr` files only.

More examples in [Command line and Python](../export/cli.md); the Python API (`find_mosaics`, `register`,
`set_blend` …) in [Python: mosaics](../export/cli.md#python-mosaics).

**See also:** [Mosaics](index.md) · [A large 3D mosaic](3d-mosaic.md) · [Composite](../viewing/composite.md) ·
[Saving and export](../export/saving.md) · [Command line and Python](../export/cli.md)
