# Keyboard shortcuts and mouse

Every key and mouse gesture of the MSR Viewer, one table per window or tool. Use it as a lookup: the same
gestures work for every file the viewer opens (.msr, TIFF, CZI, LIF, ND2 …).

::::{grid} 1 1 2 2
:gutter: 3

:::{grid-item}
```{figure} /3d_rotate.gif
:alt: Animation of the 3D view: dragging turns the heart volume, Shift-dragging moves it, the wheel zooms, F fits it and R returns to the start view.
:width: 100%

3D view: drag to rotate, {kbd}`Shift`+drag to move, the wheel zooms about the pointer. {kbd}`F` fits,
{kbd}`R` returns to the oblique 3D view.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
```
:::

:::{grid-item}
```{figure} /crop_2d_drag.gif
:alt: Animation of the 2D crop rectangle on a two-channel heart image being resized at a corner, tilted with the round handle and moved by dragging inside.
:width: 100%

2D rectangles (crop and measure): a corner handle resizes, the round handle tilts, a drag inside moves. The
hint line at the top of the view says what the mouse does.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
```
:::
::::

:::{tip}
**macOS:** *Ctrl* on this page is the Command key {kbd}`⌘`, also in mouse gestures such as {kbd}`Ctrl`+drag;
*Alt* is the Option key. Qt maps them so.
:::

## At a glance

The keys you need most:

| Key or gesture | Action |
|---|---|
| Wheel, drag, double-click | zoom, pan, fit (2D); in 3D: zoom, rotate |
| {kbd}`←` {kbd}`→` | previous / next frame (2D view) |
| {kbd}`↑` {kbd}`↓` | next / previous Z plane of a timelapse z-stack (2D view) |
| {kbd}`Space` or {kbd}`P` | play / pause |
| {kbd}`F` / {kbd}`1` | fit / 100 % |
| {kbd}`B` | scale bar on / off |
| {kbd}`C` | Composite: the channels merged |
| {kbd}`3` | 3D view on / off |
| {kbd}`Ctrl+C` | copy the view (or the selected rows of a table) |
| {kbd}`Ctrl+Z` / {kbd}`Esc` | undo a rectangle or crop-box change / stop editing it |

## Main window

These keys work anywhere in the main window, except while you type in a text or number field. Menu entries
without a key are listed in [Menus and toolbar](menus.md).

| Key | Action | Menu entry |
|---|---|---|
| {kbd}`Ctrl+O` | open files | **File ▸ Open…** |
| {kbd}`Ctrl+E` | export every stack of an ImSpector .msr file as OME-TIFF | **File ▸ Export all stacks as OME-TIFF…** |
| {kbd}`Ctrl+S` | save the stack shown (or the composite) as TIFF | **File ▸ Save current stack as…** |
| {kbd}`Ctrl+Shift+S` | save the view as PNG (2D frame or 3D view) | **File ▸ Save view as PNG…** |
| {kbd}`Ctrl+C` | copy the view to the clipboard | **File ▸ Copy view** |
| {kbd}`Ctrl+Shift+V` | export a timelapse or z sweep as MP4 | **File ▸ Export video (MP4)…** |
| {kbd}`Ctrl+T` | write the frame times as text | **File ▸ Export frame times as text…** |
| {kbd}`Ctrl+W` | close the file of the selected row | **File ▸ Close file** |
| {kbd}`Cmd+Q` (macOS) | quit the viewer (Windows: no key; close the window) | **File ▸ Quit** |
| {kbd}`F` | fit to the window (in 3D: fit the volume) | **View ▸ Fit to window** |
| {kbd}`1` | actual pixels: one image pixel per screen pixel (2D only) | **View ▸ Actual pixels** |
| {kbd}`B` | scale bar on / off, in 2D or in 3D | **View ▸ Scale bar** |
| {kbd}`M` | measure rectangle on / off | **View ▸ Measure rectangle** |
| {kbd}`O` | orthogonal views on / off | **View ▸ Orthogonal views** |
| {kbd}`Ctrl+B` | coarser binning (one more pixel per bin side) | **View ▸ Binning ▸ Coarser binning** |
| {kbd}`Ctrl+Shift+B` | finer binning | **View ▸ Binning ▸ Finer binning** |
| {kbd}`C` | Composite on / off | **View ▸ Composite** |
| {kbd}`3` | 3D view on / off | **View ▸ 3D view** |
| {kbd}`P` | play / pause | **View ▸ Play / pause** |
| {kbd}`,` | previous frame (wraps round) | **View ▸ Previous frame** |
| {kbd}`.` | next frame (wraps round) | **View ▸ Next frame** |
| {kbd}`Ctrl+Shift+P` | PSF analysis tab on / off | **Tools ▸ PSF analysis** |
| {kbd}`Ctrl+Shift+L` | line scan / correlation window | **Tools ▸ Line scan / correlation…** |
| {kbd}`Ctrl+Shift+I` | intensity over T (or Z) in a plot window | **Tools ▸ Intensity over T / Z…** |
| {kbd}`Ctrl+Shift+F` | FFT window on / off | **Tools ▸ FFT (power spectrum)** |
| {kbd}`Ctrl+Shift+K` | record a key frame, while the animation window is open | animation window: **Record ▸ Key frame** |

:::{note}
{kbd}`P`, {kbd}`,` and {kbd}`.` step or play the frames from anywhere, also in the 3D view. The arrow keys and
{kbd}`Space` below need the image to have the keyboard focus.
:::

## 2D image view

### Keys

Click into the image first: it then has the keyboard focus (it gets it by itself after opening a file).

| Key | Action |
|---|---|
| {kbd}`←` {kbd}`→` | previous / next frame of the play row: T if the stack has one, else the first slider; wraps round |
| {kbd}`↑` {kbd}`↓` | one step up / down on the other slider (Z of a timelapse z-stack); stops at the ends |
| {kbd}`Home` {kbd}`End` | first / last frame of the play row |
| {kbd}`Space` | play / pause |
| {kbd}`Ctrl+Z` | while a rectangle is edited (*Edit in view*): undo, up to 100 steps |
| {kbd}`Esc` | while a rectangle is edited: stop editing (the handles disappear) |

### Mouse

| Gesture | Action |
|---|---|
| Wheel | zoom about the pointer, 1.25 × per notch |
| Drag | pan |
| Double-click | fit to the window |
| Click (without moving) | place the crosshair of the orthogonal views, or the bead of the PSF analysis |
| Hover | position, µm and value under the pointer in the status bar (binned: the bin; a mosaic: also the tile) |

See [Navigate](../viewing/navigate.md) for the sliders, playback and the scale bar.

## File list and overview

| Where | Key or gesture | Action |
|---|---|---|
| Window | drop files or folders | open them (a folder: its image files, not its subfolders) |
| File list | click a stack | show it |
| File list | click a file or the *Tiles* row | overview page: thumbnails of its stacks |
| File list | {kbd}`↑` {kbd}`↓` | move the selection (the image then has no keyboard focus) |
| File list | right-click | menu: save, PNG, video, frame times, line scan, calibration, export all, *Show in folder*, *Close file* |
| File list | {kbd}`Ctrl+C` | copies the view, not the list |
| Overview page | click a thumbnail, or {kbd}`Enter` | open that stack |

## Display tab

| Where | Gesture | Action |
|---|---|---|
| Histogram | press anywhere | the nearer yellow line (Min or Max) jumps there and follows the drag |
| Composite table | click a row | that channel's Min / Max, gamma and histogram are edited |
| Composite table | tick box | the channel in or out of the composite |
| Composite table | colour button | *Red*, *Green*, *Blue*, *Cyan*, *Magenta*, *Yellow*, *Gray*, *Other…* |
| Composite ▾ menu | tick boxes | choose the channels; the menu stays open while you tick |

See [Contrast](../viewing/contrast.md) and [Composite](../viewing/composite.md).

## Lists and tables

| Where | Key or gesture | Action |
|---|---|---|
| Info tab, Settings tab | {kbd}`Ctrl+C` | copy the selected rows, tab-separated |
| Statistics (Measure tab) | {kbd}`Ctrl+C`, or right-click ▸ *Copy* | copy the statistics, tab-separated |
| PSF results table | {kbd}`Ctrl+C` | copy the current cell (*Copy results* copies them all) |
| Mosaic tab, *Overlaps* and *Tiles* | {kbd}`Ctrl+C` | copy the current cell (*Copy report* copies every tile and overlap) |
| Info and Settings tabs | {kbd}`Ctrl`+click, {kbd}`Shift`+click | select several rows |
| Info tab | click the arrow of a section | fold / unfold it |
| Settings tab | click a column header | sort by that column; again: the other way round |
| Settings tab | type in the filter field | keep the rows whose setting, value or description contain the text |

In a list or table, {kbd}`Ctrl+C` copies its own cells; everywhere else it copies the view.

## Crop and measure rectangles

With *Edit in view* on (it switches on with the rectangle). Only one rectangle has handles at a time.

| Gesture | Action |
|---|---|
| Drag a square corner handle | resize |
| Drag a square edge handle | move that edge |
| Drag the round handle above the top edge | tilt; with {kbd}`Shift` in steps of 15° |
| Drag inside | move the rectangle |
| Drag outside | pan the image |
| {kbd}`Ctrl+Z` | undo, up to 100 steps |
| {kbd}`Esc` | stop editing |

The *Undo* button of the *Crop* or *Measure rectangle* group works also when *Edit in view* is off. See
[Crop rectangle](../viewing/crop.md) and [Measure](../analysis/measure.md).

## Orthogonal views

:::{figure} /ortho_click.gif
:alt: Animation of the orthogonal views of a two-channel heart z-stack: clicks in the image move the crosshair and the XZ and YZ slices, a click in the XZ slice moves the Z slider to plane 8.
:width: 80%

A click in the image moves the crosshair and the XZ / YZ slices; a click in a slice also moves the Z slider to
that plane.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Where | Gesture | Action |
|---|---|---|
| Image | click | move the crosshair |
| XZ / YZ slice (XT / YT) | click or drag | crosshair there, and the Z (or T) slider to that plane |
| XZ / YZ slice | wheel | zoom the main image |
| XZ / YZ slice | double-click | fit the main image |
| XZ / YZ slice | hover | position and plane in the status bar, e.g. *x 120   Z 15* |
| Splitters | drag | pane sizes (kept for the next session) |

The slices take no keyboard focus: the keys stay with the image. See [Orthogonal views](../viewing/ortho.md).

## 3D view

The 3D view takes the keyboard focus when 3D is switched on; after a click in the file list, click into the view
again. Keys with {kbd}`Ctrl` or {kbd}`Alt` go to the main window.

| Key or gesture | Action |
|---|---|
| Drag | rotate, 0.7° per pixel; the front follows the mouse |
| {kbd}`Alt`+drag or {kbd}`Ctrl`+drag | rotate about one axis only |
| {kbd}`Shift`+drag, or drag with the middle button | move (pan) |
| Wheel | zoom about the pointer, 1.2 × per notch |
| Double-click | nothing (use {kbd}`F` to fit) |
| {kbd}`+` or {kbd}`=` / {kbd}`-` | zoom in / out about the centre of the view |
| {kbd}`←` {kbd}`→` {kbd}`↑` {kbd}`↓` | rotate by 5° (with {kbd}`Shift` 1°), like a drag in that direction |
| {kbd}`R` or {kbd}`Home` | the oblique 3D view, fitted |
| {kbd}`F` | fit, rotation kept |
| {kbd}`B` | scale bar on / off |
| {kbd}`P`, {kbd}`,`, {kbd}`.` | play, previous / next time point (the Z slider is off in 3D) |
| {kbd}`Space` | nothing in 3D: use {kbd}`P` |

See [3D view](../3d/index.md).

## Crop box in 3D

:::{figure} /3d_crop_drag.gif
:alt: Animation of the crop box in the 3D view: the +x face handle is dragged inwards, the box is tilted by dragging inside it and moved with Shift-drag.
:width: 80%

With *Edit in view* on: drag a round handle to move that face, drag inside the box to tilt it, {kbd}`Shift`+drag
inside to move it.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Gesture | Action |
|---|---|
| Drag a round face handle | move that face; the opposite face stays |
| Drag inside the box | tilt it about its centre ({kbd}`Alt` or {kbd}`Ctrl`: about one axis only) |
| {kbd}`Shift`+drag inside the box | move the box |
| Drag outside the box | turn the view ({kbd}`Shift`: move the view) |
| Hold {kbd}`Shift` over the box | the hint changes to *Shift-drag: move the box* |
| {kbd}`Ctrl+Z` | undo, up to 100 steps (not during a drag) |
| {kbd}`Esc` | stop editing |

See [Crop box](../3d/crop-box.md).

## 3D tab

| Where | Key or gesture | Action |
|---|---|---|
| Channel row | click | edit this channel under *Contrast* |
| Channel row | tick box | show or hide the channel in 3D, without reloading |
| Channel row | colour box | a colour, a lookup table (*Fire*, *Viridis*, *HiLo*, *Inverted*) or *Other…* |
| Contrast plot | drag a yellow line | Min or Max |
| Contrast plot | drag between the lines | move the window |
| Contrast plot | press outside the window | the nearer line jumps there and follows |
| *Auto*, *Full*, *2D* | {kbd}`Shift`+click | the same for every channel |
| Light ball | click or drag the dot | where the light comes from: centre = front, rim = side, hollow dot = from behind |
| Any control | wheel | scrolls the tab, unless the control has the focus |

Buttons and lists of the tab take no keyboard focus by a click, so the keys stay with the 3D view. See
[Several channels](../3d/channels.md) and [Lighting](../3d/lighting.md).

## Animation window

### Menu keys

| Key | Action |
|---|---|
| {kbd}`Ctrl+N` / {kbd}`Ctrl+O` | new script / open a script |
| {kbd}`Ctrl+S` / {kbd}`Ctrl+Shift+S` | save the script / save it as |
| {kbd}`Ctrl+R` | preview; again: pause |
| {kbd}`Ctrl+Shift+R` | render video (MP4, PNG images or TIFF) |
| {kbd}`Ctrl+Shift+K` | key frame: record the 3D view (works in the main window too, while this window is open) |
| {kbd}`Ctrl+K` or {kbd}`Ctrl+Space` | completion list |
| {kbd}`Ctrl+/` | comment / uncomment the selected lines |
| {kbd}`Ctrl+W` | close the window |
| {kbd}`F1` (macOS {kbd}`Cmd+?`) | language reference |
| {kbd}`Ctrl+Z` / {kbd}`Ctrl+Y` (macOS {kbd}`Cmd+Shift+Z`) | undo / redo |
| {kbd}`Ctrl+X` {kbd}`Ctrl+C` {kbd}`Ctrl+V` {kbd}`Ctrl+A` | cut, copy, paste, select all in the editor |

### Editor

| Key | Action |
|---|---|
| {kbd}`Enter` after a line ending in `:` or starting with `- ` | new line starting with `- ` |
| {kbd}`Enter` on an empty `- ` line | clears it |
| {kbd}`Enter` on a line that uses an undefined macro | adds a `script` block with that function at the end |
| {kbd}`Enter` inside a `script` block | keeps the indentation (one step more after `{`) |
| {kbd}`Shift+Enter` | a plain line break |
| {kbd}`Tab` / {kbd}`Shift+Tab` | select the next / previous `<…>` field of the line |
| Click the message line under the editor | selects the text of the error in the editor |

### Completion list

| Key | Action |
|---|---|
| {kbd}`↑` {kbd}`↓` {kbd}`Page Up` {kbd}`Page Down` | choose an offer |
| {kbd}`Enter`, {kbd}`Tab` or a click | insert it |
| {kbd}`Esc` | close the list |
| {kbd}`←` {kbd}`→` {kbd}`Home` {kbd}`End` | close the list (with *Auto-insert* off) |

The list opens by itself 150 ms after you type a letter. With *Auto-insert* on, a single offer is inserted at
once, as in 3Dscript. See [The editor](../animation/editor.md) and [Key frames](../animation/keyframes.md).

### Frame slider and rendering

| Where | Key or gesture | Action |
|---|---|---|
| *Frame* slider | drag | show that frame in the 3D view |
| Frame number box | type, then {kbd}`Enter` | go to that frame |
| Rendering window | {kbd}`Esc` or *Cancel* | stop rendering |

## Line scan window

| Where | Gesture | Action |
|---|---|---|
| Image | wheel, drag, double-click | zoom, pan, fit, as in the main view |
| Line | drag a round end handle | move that end (the start is distance 0) |
| Line | drag the square centre handle | move the whole line |
| Stack table | tick box | show or hide that stack's profile |
| Stack table | double-click a name | rename the stack (legend, list and exports follow) |
| Stack table | colour button | change the colour |

The window has no frame keys: use its *Frames* slider. See [Line scan](../analysis/linescan.md).

## FFT window

| Gesture or key | Action |
|---|---|
| Wheel, drag, double-click | zoom, pan, fit the spectrum |
| Hover | spatial frequency, period, angle and log₁₀ power in the status bar |
| {kbd}`←` {kbd}`→` (spectrum focused) | previous / next frame of the main window |

See [FFT](../analysis/fft.md).

## PSF analysis

| Where | Gesture | Action |
|---|---|---|
| Main image | click a bead | measure there; with *Snap to bead* the cross jumps onto the bead's centre |
| Main image | drag the white circle | move the measurement point (no snapping) |
| Main image | drag inside the dashed box | move the background box (*Baseline*: *background box*) |
| Main image | drag the box's corner square | resize the background box |

See [PSF analysis](../analysis/psf.md).

## Intensity over T / Z window

| Gesture | Action |
|---|---|
| Click in the plot | move the main window's slider to the nearest frame |
| Hover over the plot | the values under the pointer in the status line |

The plots of the PSF tab, the line scan and this window are pyqtgraph plots with its own gestures: the wheel
zooms the plot, a drag pans it, right-click opens its menu. See [Measure](../analysis/measure.md).

## Dialogs

| Dialog | Key | Action |
|---|---|---|
| 360° video, during *Preview* | {kbd}`Enter` in a box | applies the value (does not start *Render*) |
| 360° video | {kbd}`Esc` | cancel: the preview stops and the view returns to where it was |
| Progress windows (360° video, animation) | {kbd}`Esc` or *Cancel* | stop rendering |
| Number boxes of the Display and 3D tabs (Min, Max, Gamma, crop values …) | {kbd}`Enter` | apply the typed value (also when you leave the box) |

**See also:** [Menus and toolbar](menus.md) · [First steps](../getting-started/first-steps.md) ·
[3D view](../3d/index.md) · [Animation editor](../animation/editor.md) · [Troubleshooting](troubleshooting.md)
