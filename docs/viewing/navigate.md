# Navigate: zoom, frames, playback

Zoom into a detail, step through the planes of a z-stack or the frames of a timelapse, and play a timelapse in its
recorded timing. This works the same for `.msr`, TIFF, CZI, LIF, ND2 and every other file the viewer opens.

:::{figure} /playback_timelapse.gif
:alt: A resonant-scanner timelapse of a liver slice playing in the viewer in real time, with the T slider and the time label advancing
:width: 720px

*Play* in *real time*: each frame stays on screen for its recorded interval, here at speed `1.00 ×`: 65 ms frames
of a resonant scan while the sample moves in z at 0.4 Hz; one cycle (2.5 s) of the 6.4 s timelapse is shown.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Mouse / key | What it does |
|---|---|
| Mouse wheel | Zoom in / out, centred under the mouse pointer |
| Drag | Move (pan) the image |
| Double-click | Fit the image to the window |
| {kbd}`F` | **View ▸ Fit to window** |
| {kbd}`1` | **View ▸ Actual pixels**: one pixel of the stack per screen pixel (100 %) |
| {kbd}`←` {kbd}`→` | Previous / next frame of the play axis (T, else the first slider; wraps around at the ends) |
| {kbd}`↑` {kbd}`↓` | Next / previous plane of the other slider, e.g. Z while {kbd}`←` {kbd}`→` step a timelapse |
| {kbd}`Home` {kbd}`End` | First / last frame of the play axis |
| {kbd}`Space` | Play / pause |
| {kbd}`P` | **View ▸ Play / pause** |
| {kbd}`,` {kbd}`.` | **View ▸ Previous frame** / **Next frame** |
| {kbd}`B` | **View ▸ Scale bar** on / off |

:::{note}
{kbd}`←` {kbd}`→` {kbd}`↑` {kbd}`↓`, {kbd}`Home`, {kbd}`End` and {kbd}`Space` act on the image only while it has the
keyboard focus. Click into the image first. After opening a file, or picking a stack in the overview or in the
composite table, the image has the focus already. {kbd}`F`, {kbd}`1`, {kbd}`B`, {kbd}`P`, {kbd}`,` and {kbd}`.` are
shortcuts of the View menu.
:::

## How to zoom and pan

1. Turn the mouse wheel over the detail you want: each notch zooms by 1.25 ×, centred under the pointer.
2. Drag with the left mouse button to move the image.
3. Press {kbd}`1` to see every pixel of the stack on one screen pixel (*Actual pixels*).
4. Double-click, or press {kbd}`F`, to see the whole image again (*Fit to window*).

:::{figure} /main_window_tour.png
:alt: The main window with a CZI, a LIF and two .msr files open, a Convallaria z-stack in the Fire lookup table, and six numbered callouts on its parts
:width: 100%

The image view (3), the frame sliders with *Play* (4) and the status bar (6), which shows the position and value under
the cursor and, at the right end, the zoom.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

### Zoom details

- **Range**: about 1 % to 6400 %. The zoom is shown at the right end of the status bar, e.g. `79 %`.
- **Fit**: the image keeps fitting the window when you resize it, until you zoom with the wheel or press {kbd}`1`.
- **Actual pixels** (100 %) counts physical screen pixels, also on high-resolution (HiDPI) screens. It is off in the
  3D view.
- **Sharp pixels**: once a pixel covers a screen pixel or more, it is drawn as a sharp square (no smoothing); zoomed
  out, the image is smoothed.
- **Another channel**: switching to a stack with the same axes and size keeps the frame, the zoom and the position.
  A stack of another size is fitted anew.
- In the [3D view](../3d/index.md), {kbd}`F` fits the volume; the wheel zooms the 3D view.

## Frame sliders: Z, T and other axes

Below the image there is one row per axis besides X and Y, the slowest first (e.g. T above Z). A single 2D image has
no rows.

| Part of a row | What it does |
|---|---|
| Letter | The axis: **T**, **Z**, … (see the table below) |
| Slider | Drag it, or click into it, to change the plane |
| `k / n` box | The plane, counted from 1; type a number and press {kbd}`Enter` |
| Info text | `t = 1.234 s` on T (time since the first frame), `z = 3.2 µm` on Z (distance from the first plane) |
| List, and the window box while a projection is chosen (Z and T rows) | One plane, or a projection over all or k planes: see [Projections](projections.md) |

Axis letters you may meet:

| Letter | Axis | Typical source |
|---|---|---|
| T | Time | Timelapses of any format |
| Z | Focal planes | z-stacks of any format |
| H | Lifetime / TCSPC bins (time-correlated single photon counting) | Becker & Hickl `.sdt` (the TCSPC histogram) |
| E | Wavelength (lambda scan) | Spectral scans |
| R | Tile / position | Tile scans a format stores as an axis (not stitched) |
| A, P | Angle, phase | E.g. raw structured-illumination files (DeltaVision OMX) |
| Q | An axis the file does not name | E.g. a z scan driven by a script in ImSpector (`.msr`) |

Channels and RGB samples are no sliders: every channel is a stack of its own in the file list. Merge them with
[Composite](composite.md).

### Details

- **t** has 3 decimals and comes from the recorded time of each frame, or from the frame interval when the file
  stores only that. **z** has 3 significant digits: plane index × z step, in the unit of the Z axis.
- No time or z step in the file: the info text stays empty (with a projection window it shows only the planes,
  e.g. `21–30`, always in full). Set the values in [Tools ▸ Calibration…](../formats/calibration.md).
- With a projection window the info text adds the planes used, e.g. `z = 26.9 µm  (21–30)`, when it fits; in a
  narrow window they are in the tooltip of the info text. The status bar always shows them, e.g. `max Z 21–30`.
- A row is greyed out while the [3D view](../3d/index.md) shows all its planes, or while a projection over all planes
  uses them. Its tooltip says why.

### The Q axis of an `.msr` file

ImSpector sometimes records an axis without saying what it is, e.g. *Python Ax* of a z scan driven by a script. The
viewer shows it as **Q**:

- The info text of the Q row is an orange link: *set Z or T…*, *set Z…* or *set T…*.
- Click it to open **Tools ▸ Calibration…** and declare the axis Z slices or time points. Q then becomes Z (or T):
  3D view, projections and z exports work as for any z-stack.
- The first time you select such a stack, the status bar explains it for 10 s; the row's tooltip says the same.

:::{figure} /calibration_dialog.png
:alt: The Calibration dialog with the unnamed ImSpector axis 'Python Ax' declared as Z slices and a z step of 1 µm, applied to both channels of the scan
:width: 380px

The link opens **Tools ▸ Calibration…**: here the axis *'Python Ax' (36)* is declared *Z slices*; the z step follows
from the recorded length. It lasts until the file is closed; the `.msr` file is not changed.
:::

See [Calibration](../formats/calibration.md) and [ImSpector .msr files](../formats/msr.md).

## Playback

The **play axis** is T when the stack has one; otherwise the first row. So a plain z-stack plays a z sweep, and an
SDT stack its TCSPC bins.

| Control | What it does |
|---|---|
| *▶ Play* / *❚❚ Pause* | Start / stop ({kbd}`Space` in the image, or {kbd}`P`: **View ▸ Play / pause**) |
| *real time* | Each frame is held for its recorded interval, divided by the speed (stacks with frame times) |
| speed box (`1.00 ×`) | 1 = as recorded, 0.25 = four times slower, 2 = twice as fast |
| *fixed fps* | One frame per tick, at the rate of the fps box |
| fps box (`10 fps`) | Frames per second in *fixed fps* mode |

### How to play a timelapse in real time

1. Select the timelapse in the file list.
2. Choose *real time* in the list next to *Play*.
3. Set the speed, e.g. `0.25 ×` to watch a fast process four times slower, or `50.00 ×` for a slow one.
4. Click *▶ Play* or press {kbd}`Space` in the image.

:::{figure} /formats_lif_live.gif
:alt: A Leica live-cell timelapse playing in the 2D view: red mitochondria move and fade among green and blue signal while the T slider and time stamp advance
:width: 640px

A slow process sped up: a Leica `.lif` live-cell timelapse (3 channels in [Composite](composite.md), 61 frames every
5 s, binned 2 × 2) in *real time* at `50.00 ×`, so each frame stays 0.1 s.
<span class="credit">Data: Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley, Zenodo 4648097 (https://doi.org/10.5281/zenodo.4648097), CC BY 4.0</span>
:::

### Details

- **Real time** is offered only on a T axis whose times are usable: one recorded time per frame, or a frame interval.
  Otherwise the *real time* / *fixed fps* list is not shown, and *Play* runs at the rate of the fps box.
- Real time follows the clock: when drawing cannot keep up, frames are skipped, so the movie keeps its timing
  (recorded time ÷ speed) instead of slowing down.
- **Speed**: 0.01 to 100; the arrows step 0.25. **fps**: 1 to 240. For each stack the fps box starts at the recorded
  frame rate (rounded, at most 60), or at 10 fps for a stack without times.
- Playback **loops**. Drag the slider while playing to continue from there.
- While playing, the histogram of the *Display* tab is redrawn every 6th frame only, so drawing keeps up. Paused,
  every frame step redraws it again.
- Your choice of *real time* / *fixed fps* and the speed stay from stack to stack during the session. Nothing of
  playback is kept after you quit.
- Playback stops when you select another stack or a file, close a file, or start *Export video*.

:::::{grid} 1 1 2 2
:gutter: 3

::::{grid-item}
:::{figure} /video_dialog.png
:alt: The Export video dialog with frames 1 to 100 of the T axis in real acquisition time at speed 1.00, written at 60 fps, with scale bar and time stamp
:width: 100%

**File ▸ Export video (MP4)…** starts with the play mode, speed, fps, scale bar, lookup table, levels and gamma of
the view.
:::
::::

::::{grid-item}
:::{tip}
To share a timelapse in its recorded timing, play it in *real time*, then use **File ▸ Export video (MP4)…**
({kbd}`Ctrl+Shift+V`). The video has a constant frame rate (60 fps by default), so it plays everywhere, and the
timing is exact to one video frame. See [Save and export](../export/saving.md).
:::
::::
:::::

## Scale bar

**View ▸ Scale bar**, {kbd}`B`, or *Scale bar* in the toolbar switches it on and off. It is on at every start.

- **Length**: a round value (1, 2 or 5 × a power of ten) close to 18 % of the view's width. It changes as you zoom.
- **Units**: nm below 1 µm, mm from 1000 µm, else µm, e.g. `500 nm`, `50 µm`, `2 mm`. A file with another length
  unit shows that unit.
- **Place and look**: lower left, a white bar with a bold label on a dark, semi-transparent box. In 2D there are no
  further options.
- **No bar**: when the stack has no pixel size (set one in [Tools ▸ Calibration…](../formats/calibration.md)), or
  when the bar would be shorter than 4 screen pixels.
- **Exports**: *Save view as PNG* and *Copy view* draw the bar relative to the saved image (18 % of its width),
  only while the bar is on; a binned frame gets the bar of the larger pixels. *Export video* has a *Scale bar* check
  box of its own. See [Save and export](../export/saving.md).
- **3D view**: {kbd}`B` switches the 3D view's own scale bar, whose position and length are set in the 3D tab. See
  [Scale bar in 3D](../3d/rendering.md#scale-bar).

## Status bar

While the mouse is over the image, the left part of the status bar shows what lies under it:

| What is shown | Example |
|---|---|
| One stack | `x 553   y 525   (218.24, 207.20 µm)   value 21688` |
| Composite | `x 456   y 276   (179.99, 109.02 µm)   PMT 4918  ·  PMT 4913` (one value per ticked channel) |
| Binned frame | `x 120–121   y 64–65   (… µm)   value V  (2 × 2 mean; pixel P)` |
| Fused mosaic | the tile under the cursor is added, e.g. `tile x1 y1`, or `(no tile)` |

- `x` and `y` are pixel columns and rows, counted from 0. The µm position is the pixel centre × pixel size; it is
  left out when the stack has no pixel size.
- `value` is the value of the frame as shown: a projected or binned frame gives the projected or binned value.
- The right end shows what the frame is, then the zoom, e.g. `max Z 21–30 · bin 4 × 4  ·  150 %`. A plain plane
  shows only the zoom.
- In the 3D view the left part reads `3D view · drag: rotate · Shift+drag: move · wheel: zoom`.

**See also:** [Contrast and LUTs](contrast.md) · [Composite](composite.md) · [Projections and binning](projections.md)
· [Orthogonal views](ortho.md) · [Keyboard shortcuts](../reference/shortcuts.md)
