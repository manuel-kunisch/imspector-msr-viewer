# Line scan and correlation

Draw a line across two beads, a membrane or a filament and compare the intensity profiles of several stacks along
it: the channels of one acquisition, repeated scans, or stacks of the same size from different files and formats
(.msr, TIFF, CZI, LIF, ND2 …). Get Pearson r for every pair, and align the stacks to the first one with sub-pixel
accuracy.

:::{figure} /linescan.png
:alt: The line-scan window with a line across two beads, its averaging band, the profile in µm and the controls
:width: 100%

A line scan through two 170 nm beads 3.9 µm apart, in the mean projection of a z-stack of 101 planes with 17 nm
pixels. Drag the round ends or the square in the middle (1); *Line width* ± 6 px averages across the yellow band
(2); *Frames* takes one frame or the mean / maximum projection (3); one row and one curve per stack (4), here one.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **Tools ▸ Line scan / correlation…**, {kbd}`Ctrl+Shift+L` | choose stacks, then open a line-scan window (also in the toolbar and the file list's right-click menu) |
| round handles | move an end of the line; the start is distance 0 |
| square handle | moves the whole line |
| *Frames* | *single frame* (with the slider), *mean projection* or *max projection* |
| *Show* | *Composite* (the ticked stacks merged) or one stack |
| *Line width* | averages the profile over ± k px across the line (a yellow band); 0 to 50 |
| *Align to first stack* | shifts every stack onto the first one, sub-pixel |
| *Normalize profiles* | divides each profile by its maximum |
| table | tick a stack in or out, change its colour, rename it, read its shift |
| Pearson r | for every pair of ticked stacks: along the line and over the whole image |
| *Save plot…* / *Export CSV…* / *Save image…* | the plot as PNG, PDF or SVG; the profiles as CSV; the image with the line as PNG |

## How to compare two channels

1. Open the file or files and show one of the stacks.
2. Press {kbd}`Ctrl+Shift+L` (**Tools ▸ Line scan / correlation…**). The chooser lists every open file with its
   stacks.
3. Tick the stacks to compare (the stack shown and the stacks of its file with the same size are ticked
   already). They need the same image size (X × Y). Click *Open line scan*.
4. Drag the round ends of the yellow line across the structure; drag the square in the middle to move the line.
5. Set *Line width* to average across the line.
6. For a z-stack or timelapse, pick a frame with the slider, or choose *mean projection* or *max projection*.
7. Read Pearson r under the table. Tick *Align to first stack* to correct an offset between the stacks.
8. Click *Save plot…*, *Export CSV…* or *Save image…*.

## Choosing stacks

The dialog *Line scan / correlation: choose stacks* shows one row per open file and its stacks below.

| Column | Example |
|---|---|
| *Stack* | `S3  PMT`: list number and detector or source |
| *Size* | `51 × 1024 × 1024` |
| *Pixel* | `0.0171 µm`, or `—` without a pixel size |
| *Time* | acquisition time |

- Ticked at first: the stack shown in the viewer and every stack of the same file with the same X × Y.
- Stacks of different files and formats can be combined; fused mosaics and their tiles are listed too.
- Messages in orange: "Tick at least one stack."; "The ticked stacks have different image sizes: …" (*Open line
  scan* is refused); "Note: the pixel sizes differ; distances use the first stack's pixel size." (allowed).
- One stack alone is fine: no alignment and no r then.
- Names in the window: the stack label; with several files open, the first 24 characters of the file name
  (without extension), `…` and the label. Rename them in the window's table.

## The line-scan window

- The title lists the stacks: `Line scan · <name 1> / <name 2>`.
- Each stack is shown in its own colour: red, green, blue, orange, violet, cyan, pink, light grey, then again.
- Contrast is automatic: the 0.1 to 99.9 percentile of each stack, set once per *Frames* choice; the window has no
  Min / Max.
- Mouse wheel zooms, a drag pans, a double-click fits; the scale bar uses the first stack's pixel size.
- The line starts horizontal across the middle, from 20 % to 80 % of the width.
- The *Frames* row appears when a stack has more than one frame.
- Several line-scan windows can be open at once.
- Status bar after a change of the line: `line (182.8, 422.3) → (412.5, 190.5) px, length 5.59 µm`; under the
  mouse: `x 120  y 64  (2.06, 1.10 µm)` and the value of each stack.

### Profiles

- From the start of the line, 2 samples per pixel, by cubic splines (bilinear without scipy).
- *Line width* ± k: the mean of 2k + 1 parallel lines, 1 px apart.
- Distance in µm (the first stack's pixel size), or px without one.
- y axis `intensity`, or `normalized intensity` with *Normalize profiles* (each profile divided by its maximum).
- An aligned stack has no data where its shifted image does not reach: the profile has a gap there.

### Frames: one frame or a projection

| *Frames* | What each stack shows |
|---|---|
| *single frame* | the frame of the slider; a stack with fewer frames shows its last one. Label: `frame 3 / 101   t = 0.500 s` (the time when the first stack has one per frame) |
| *mean projection* | the mean of all its frames |
| *max projection* | the maximum of all its frames |

- "Frames" are all planes of a stack in a row: for a timelapse z-stack, every plane of every time point. The
  slider runs through them; the projections take them all.
- With a projection the label reads e.g. `mean projection of each stack`.

### Pearson r

```{math}
r = \frac{\sum (a - \bar a)(b - \bar b)}{\sqrt{\sum (a - \bar a)^2 \, \sum (b - \bar b)^2}}
```

- For every pair of ticked stacks, e.g. `S1 PMT – S2 PMT: 0.912 along the line, 0.873 whole image`, the names in
  their colours.
- *Along the line*: the two profiles, sample by sample (bold).
- *Whole image*: every second pixel in x and y, where both stacks have data.
- 1: the same shape; 0: no linear relation; −1: opposite.

### Align to first stack

- Each stack is registered to the first one, per image (frame or projection): both lightly smoothed (Gaussian,
  σ = 1 px), the mean subtracted, a Hann window applied, then cross-correlated with sub-pixel refinement.
- Within 0.02 px on synthetic shifts; plain phase correlation without a window can be off by pixels because of
  the image edges.
- The shift is applied by linear interpolation; pixels it uncovers have no data. (From Python without scipy:
  no smoothing, and the shift is rounded to whole pixels.)
- It is computed again for every frame and every change of *Frames*.
- The *shift* column: `reference` for the first stack, e.g. `+1.23, -0.40 px  (+0.021, -0.007 µm)` (dx, dy)
  for the others.

:::{tip}
The shift column is a measurement too: on beads or a fine structure it gives the offset between two detectors or
two colours in px and µm.
:::

### The stack table

| Column | Action |
|---|---|
| ✓ | include or exclude the stack: image, profiles, r and exports |
| *colour* | click to choose another colour |
| *name* | double-click to rename; legend, *Show* list and exports follow |
| *shift* | the alignment shift (read only) |

## Save and export

The dialogs start in the folder of the first stack's file, with the name `<file>_linescan`.

| Button | Writes |
|---|---|
| *Save plot…* | PNG, PDF or SVG: a white figure 6.4 × 4.0 in at 150 dpi, one line per ticked stack in its colour (a near-white colour drawn black), axes `distance (µm)` and `intensity (counts)` or `normalized intensity`, grid and legend |
| *Export CSV…* | `distance_µm` (or `distance_px`) and one column per ticked stack, 6 significant digits; after a blank row `#` lines: the stacks, the line (px), line width, frames, aligned, normalized, the shifts and Pearson r along the line (4 decimals) |
| *Save image…* | the image as shown (*Show*, colours, alignment) as PNG, enlarged by a whole factor until the longer side has at least 512 px (nearest neighbour), with a scale bar (when the stack has a pixel size) and the line in yellow (without the band) |

- The CSV holds r along the line, not over the whole image.
- *Save plot…* uses matplotlib. Without it (only possible from Python) a PNG picture of the plot on the screen is
  written, and no PDF or SVG.

## Notes

- [Tools ▸ Calibration](../formats/calibration.md) of one of its stacks updates an open window: distances, plot
  axis, scale bar and the shift in µm.
- Closing a file of the formats read by the format packages (CZI, LIF, ND2 …) closes the line-scan windows that use
  its stacks; .msr and TIFF stacks stay usable.
- Nothing of the line scan is kept between sessions.
- From Python the line scan needs pyqtgraph; scipy (spline sampling, smoothing, sub-pixel shifts), scikit-image
  (upsampled registration; without it a parabola fit, still sub-pixel) and matplotlib (plot export) are optional.
  The ready-to-run apps include them all ([Install](../getting-started/install.md)).

:::{tip}
Two beads on one line give the distance between their peaks; a narrow *Line width* keeps the profile sharp, a
wider one lowers the noise. For the widths of a single bead use the [PSF analysis](psf.md).
:::

**See also:** [PSF analysis](psf.md) · [Measure](measure.md) · [Composite](../viewing/composite.md) ·
[Calibration](../formats/calibration.md) · [Saving and export](../export/saving.md) ·
[Keyboard shortcuts](../reference/shortcuts.md)
