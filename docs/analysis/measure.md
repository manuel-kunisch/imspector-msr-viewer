# Measure: statistics and intensity over T / Z

Put a rectangle on a cell, a vessel or a patch of background and read, per channel, what ImageJ's *Measure*
gives (area, mean, SD, min, max, sum) plus the saturated pixels. Then plot its mean over every T frame or Z plane,
as ΔF/F0 if you like. Works on every stack the viewer opens: .msr, TIFF, CZI, LIF, ND2 … files.

:::{figure} /measure_2d.png
:alt: The Measure tab with a tilted measure rectangle on a two-channel z-stack, the statistics of both channels and a plot of the mean over z
:width: 100%

The *Measure* tab with a tilted measure rectangle (1) on a two-channel z-stack shown as Composite: the statistics
of both channels in the stack's own pixels (2), and *Plot over Z…* (3), the mean of the rectangle in every plane,
one curve per channel; the dashed line marks the plane shown (z = 36 µm).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **View ▸ Measure rectangle**, {kbd}`M` | switches the measure rectangle on and off (also the *Measure rectangle* checkbox in the *Measure* tab) |
| *Edit in view* (cyan while on) | shows the rectangle's handles in the view: resize, tilt, move |
| *Centre x*, *y*, *Width*, *Height*, *Tilt* | type the rectangle in image pixels and degrees |
| *Undo* | back to the rectangle before the last change |
| *No tilt* | removes the tilt; centre and size stay |
| *Like the crop* | puts the measure rectangle where the [crop rectangle](../viewing/crop.md) is |
| *Statistics* table | *Pixels*, *Area*, *Mean*, *SD*, *Min*, *Max*, *Sum*, *Saturated*; one column per channel |
| *Copy* | the table as tab-separated text to the clipboard |
| *Plot over T…* / *Plot over Z…* | the mean of the rectangle in every T frame / Z plane, in a window of its own |
| **Tools ▸ Intensity over T / Z…**, {kbd}`Ctrl+Shift+I` | the same plot: over T when the stack has T frames, else over Z |

## How to measure a region

1. Show the stack. To measure several channels at once, switch on [Composite](../viewing/composite.md) and tick
   the channels you want.
2. Press {kbd}`M` (or **View ▸ Measure rectangle**). A rectangle of half the image's width and height appears in
   the middle, with its handles.
3. Drag it onto the region: a square handle resizes, the round handle tilts, a drag inside moves it.
4. Open the *Measure* tab and read the *Statistics* table.
5. Click *Copy* and paste the numbers into a spreadsheet.

:::{tip}
No rectangle, no problem: with the measure rectangle off, the table gives the statistics of the whole frame.
:::

## The measure rectangle

It is an outline only (cyan, over a dark line). It does not dim the image and changes no export: that is the job of
the [crop rectangle](../viewing/crop.md).

| Mouse or key (with *Edit in view* on) | Action |
|---|---|
| drag a square corner handle | resize both sides |
| drag a square edge handle | move that edge |
| drag the round handle on the stem | tilt; hold {kbd}`Shift` for steps of 15° |
| drag inside | move the rectangle |
| drag outside | move the image, as usual |
| {kbd}`Ctrl+Z` | undo the last change (in the view, while editing) |
| {kbd}`Esc` | leave editing |

- A line at the top of the view says what a drag does where the mouse is; while dragging it shows the size, the
  centre or the angle.
- The fields hold the centre, width and height in image pixels (x to the right, y down) and the tilt in degrees
  (−180 to 180, clockwise on the screen), one decimal; type a value and press {kbd}`Enter`.
- *Undo* works also when *Edit in view* is off; {kbd}`Ctrl+Z` in the view only while editing.
- *Like the crop* is enabled while the crop rectangle is on.
- Only one rectangle has handles at a time: editing the measure rectangle hides the crop's handles, and back.
- With one channel measured, a label above the rectangle shows its mean, SD and pixel count, e.g.
  `mean 8385.4 ± 6068 · 20,400 px`. With two or more channels the table has the numbers.
- Switching it on brings back the last rectangle for an image of this size. Frames and stacks of the same size
  keep it; another image size starts over in the middle. It is not kept between sessions.

## Statistics

| Row | Definition | Shown as |
|---|---|---|
| *Pixels* | pixels whose centres lie inside the rectangle (edges included) | `20,400`; `(N with data)` when some pixels have no data, e.g. the empty parts of a stitched mosaic |
| *Area* | Pixels × pixel area | 4 significant digits, `772.6 µm²`; `—` without a pixel size |
| *Mean* | mean of the pixel values, pixels without data left out | 5 significant digits |
| *SD* | sample standard deviation (n − 1), as ImageJ | 5 significant digits; 0 for one pixel |
| *Min* | smallest pixel value | whole numbers for integer data, else 5 significant digits |
| *Max* | largest pixel value, and how many pixels have it when more than one | as *Min*, plus the count: `16383 (162 px)` |
| *Sum* | sum of the pixel values, ImageJ's RawIntDen | `171,062,267`; exact for integer data, 6 significant digits for float data |
| *Saturated* | pixels at or above the full scale of the data type: 255 for 8 bits, 65535 for 16 bits | `none at 65535`, or `0.02 % (12 px at 65535)` of the pixels with data |

Under the table a grey line says what was measured, e.g. `Rectangle 225 × 164 px, tilted 12.0°` or
`Whole frame`, then the projection (`max Z`, `mean T 4–6`) and `unbinned pixels` while the view bins.

### What is measured

- The frame as shown: Z and T [projections](../viewing/projections.md) and running means included.
- In the stack's own pixels: the [binning](../viewing/projections.md#binning) of the view is not applied.
- The raw values: Min / Max, LUT and gamma of the display change nothing.
- The crop rectangle is ignored; the measure rectangle is the region.
- Composite on: one column per ticked channel, headed e.g. `S1 PMT`. Otherwise the stack shown, one column.
- *Saturated* is `—` for float data and for mean, sum and SD projections, running means included (their values
  are not pixels of the stack); planes and maximum / minimum projections are counted.
- The table follows the rectangle, the sliders and playback live, at most every 60 ms (about 16 times a second),
  while the *Measure* tab is shown or the rectangle is on.
- In the 3D view the table is empty: "Statistics of the 2D view."

:::{important}
*Saturated* counts the full scale of the data type, not of the detector. A 12-bit or 14-bit detector stored in
16 bits saturates below 65535: look at *Max* and its pixel count, e.g. `4095 (3 px)`.
:::

### Copy the table

*Copy* (or {kbd}`Ctrl+C` with the table focused, or right-click ▸ *Copy*) puts a header line and one
tab-separated line per channel on the clipboard (the button confirms in the status bar: "Copied the statistics
to the clipboard"). Columns:

`Channel` · `Pixels` · `Area (µm²)` · `Mean` · `SD` · `Min` · `Max` · `Sum` · `Saturated (px)` · `Saturated (%)` ·
`Saturation level` · `Pixels at max` · `Pixels with data`

Whole numbers without decimals, others with 10 significant digits; an empty cell where a value does not apply.

## Intensity over T or Z

:::{figure} /trace_t_dff.png
:alt: The Measure tab with a rectangle on a liver-slice timelapse and the intensity-over-time window showing ΔF/F0 that rises and falls periodically
:width: 100%

ΔF/F0 of the mean in a measure rectangle over the 100 frames of a resonant-scan timelapse of a liver slice moved in
z at 0.4 Hz: the signal rises and falls as the focus moves through the tissue. F0 is the mean of frames 1–10, the
default; the dashed line marks the frame shown (t = 1.688 s).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

*Plot over T…* gives the time course of a region (calcium imaging, bleaching, a moving focus); *Plot over Z…* shows,
for example, how the signal falls with depth.

### How to plot a trace

1. Put the measure rectangle on the region, or switch it off to take the whole frame.
2. In the *Measure* tab click *Plot over T…* (a timelapse) or *Plot over Z…* (a z-stack). {kbd}`Ctrl+Shift+I`
   does the same: over T when the stack has T frames, else over Z.
3. A plot window of its own opens: the mean of the region in every frame or plane, one curve per channel.
4. Click in the plot: the slider of that axis jumps to the nearest frame, and the image follows.
5. Move or resize the rectangle (the plot follows when you let go), tick other channels or move the other
   sliders: the plot follows.
6. Tick *ΔF/F0* for the relative change, then *Copy* or *Save CSV…*.

### The trace window

| Part | What it shows |
|---|---|
| title | `<file> · <stack> · rectangle 170 × 120 px at (576.0, 448.0)` (`, tilt 12.0°` when tilted), or `· whole frame` |
| x axis | `t (s)`: time since the first frame, from the recorded frame times or the frame interval; `frame` (1, 2, …) without timing; `z (µm)` from the first plane; `plane` without a z step |
| y axis | `mean`, or `ΔF/F0` |
| curves | one per measured channel in its composite colour; one channel in light grey; dots on the curve up to 60 points |
| dashed yellow line | the frame or plane shown in the main window |
| status line | the region, e.g. `centre 576, 448 px · 170 × 120 px` (`whole frame, 1024 × 1024 px` without the rectangle); under the mouse the x value, the plane number and each channel's value, e.g. `t 1.688 (plane 27)   S4 ResonantPMT 8385.4` |

- The mean of each frame uses the view's projections over the *other* axes, never over the plotted one: over T,
  a Z maximum projection gives the maximum over Z at every time point; without one, the trace is of the Z plane of
  the slider.
- Binning is never applied: the stack's own pixels, as in the table.
- A click in the plot moves the slider only while that slider is on: not while the view projects over all its
  planes.
- It follows the stack, the ticked channels, the rectangle, the other sliders and the projections; the newest
  request wins.
- It is computed in the background and reads only the rectangle's rows and columns of each plane, so a small
  region of a large file is quick. After 200 ms a *Computing…* row with a progress bar and *Cancel* appears;
  *Cancel* keeps the traces shown before.
- The plot keeps your zoom along x when only the region changes. Window size and place are remembered.

### ΔF/F0

```{math}
\frac{\Delta F}{F_0} = \frac{F - F_0}{F_0 - \text{background}}
```

| Control | Default | Meaning |
|---|---|---|
| *ΔF/F0* | off | plot ΔF/F0 instead of the mean |
| *F0 frames* `from` – `to` | 1 to n / 10 (frames 1–10 of 100; at least frame 1) | F0 is the mean of F over these frames, counted from 1 |
| *Background* | 0.00 | a value subtracted from F and F0, e.g. the mean of a region without cells |

- F is the mean of the region in one frame (or plane: on a Z trace the "frames" are planes).
- A *from* above *to* moves the other value along.
- F0 frames and *Background* can be set only while *ΔF/F0* is ticked. A trace with another number of frames
  starts F0 over at 1 to n / 10.
- When F0 is not above the background, the curves are empty and the status line says
  "ΔF/F0: F0 is not above the background".
- The ΔF/F0 settings are not kept between sessions.

:::{tip}
To get the background value: put the measure rectangle on a region without cells, read *Mean* in the table, move
the rectangle back onto the cell and type that value into *Background*.
:::

### Copy and save the traces

*Copy* puts the traces on the clipboard as CSV text ("Traces copied"); *Save CSV…* writes the same text (dialog
*Save traces*, default name `trace.csv`, UTF-8). The `#` lines say where the numbers come from:

```text
# reso_scan_ao25_um_oscillation_.4hz.msr · S4 ResonantPMT · rectangle 170 × 120 px at (576.0, 448.0)
# file: <full path of the file>
# stack: S4 ResonantPMT
# region: rectangle 170 × 120 px at (576.0, 448.0)
# ΔF/F0 = (F − F0) / (F0 − background), F0 = mean of frames 1–10, background 0
index,t (s),S4 ResonantPMT,ΔF/F0 S4 ResonantPMT
1,0,…,…
2,…,…,…
```

- Further `#` lines when they apply: `# at Z 12` (the plane of an axis that is not projected over all its planes)
  and `# frames: max Z` (the projection of the view).
- `index` counts from 1; the second column is the x axis of the plot; then one column per channel, and with
  *ΔF/F0* on one more column per channel.

## Notes and limits

- 2D only: in the 3D view the rectangle, the statistics and *Plot over T…* / *Plot over Z…* are off.
- *Plot over T…* needs a T axis, *Plot over Z…* a Z axis, each with more than one plane; for a single image
  both buttons and **Tools ▸ Intensity over T / Z…** are disabled.
- The plot window needs pyqtgraph: the ready-to-run apps include it; from Python see
  [Install](../getting-started/install.md).
- Nothing of the Measure tab is kept between sessions.

**See also:** [Crop rectangle](../viewing/crop.md) · [Projections and binning](../viewing/projections.md) ·
[Composite](../viewing/composite.md) · [FFT](fft.md) · [Line scan](linescan.md) · [PSF analysis](psf.md) ·
[Keyboard shortcuts](../reference/shortcuts.md)
