# First steps

Open your files, find your way around the main window, and make a first figure and a 3D view in six steps. It
works the same for .msr, TIFF, CZI, LIF, ND2 and the other formats: every file goes into one list.

:::{figure} /main_window_tour.png
:alt: The main window with a CZI, a LIF and two .msr files open, a Convallaria z-stack in the Fire lookup table, and six numbered callouts on its parts
:width: 100%

The main window: file list, toolbar, image view, frame sliders, tabs and status bar. Files of different formats
(here CZI, LIF and ImSpector .msr) share one list; the status bar shows the position and value under the cursor.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| To … | Do this |
|---|---|
| open files or a folder | drag them onto the window; or **File ▸ Open…** {kbd}`Ctrl+O` (files) |
| show a stack | click it in the file list |
| zoom, pan, fit | mouse wheel, drag, double-click |
| step through planes or frames | {kbd}`←` {kbd}`→` (and {kbd}`↑` {kbd}`↓` for Z of a timelapse z-stack) |
| play a timelapse | {kbd}`Space`, or *Play* under the image |
| better contrast | *Auto* in the *Display* tab |
| merge channels in colour | {kbd}`C` (Composite) |
| see the z-stack in 3D | {kbd}`3` |
| save what you see | **File ▸ Save view as PNG…** {kbd}`Ctrl+Shift+S` |

## Open files

### How to open files

1. Drag files or whole folders from the Explorer or the Finder onto the window. While you drag, a blue overlay
   says *Drop to open*.
2. Or use **File ▸ Open…** ({kbd}`Ctrl+O`, or the *Open…* button) and pick one or several files. The dialog has a
   filter per format and starts in the folder of the last file you opened.
3. The last file opened appears at once: its first stack (*S1*), or, for an ImSpector mosaic, its first fused
   mosaic (all tiles of one channel as one image, see [Mosaics](../mosaics/index.md)).

| Way | Details |
|---|---|
| Drag & drop onto the window | files and folders; the empty window says *Drop .msr, TIFF or microscopy files here* |
| **File ▸ Open…** {kbd}`Ctrl+O` | dialog *Open ImSpector, TIFF or other microscopy files*; several files at once |
| Windows app | drop files onto `MSR_Viewer.exe` or its shortcut, or right-click a file ▸ *Open with* ▸ `MSR_Viewer.exe` |
| macOS app | *Open With* in the Finder, or drop files onto the Dock icon |
| Command line | `python msr_viewer.py FILE … FOLDER …` (or `MSR_Viewer.exe FILE …`): every argument opens as if dropped |
| `MSR_Viewer.bat` (Windows, from Python) | double-click it, or drop files and folders onto it ([Install](install.md#msr-viewer-bat-windows-from-python)) |

- **A folder** opens the image files directly in it, sorted by name. Subfolders are left out. With more than 40
  files the viewer asks *Open all of them?*.
- **A file that is already open** is not opened again: its row is selected.
- **A file that fails** is listed in one message, *Could not open:*, with the reason. A Python install without a
  format's package names the package to install ([Install](install.md#python-packages-what-each-one-is-for),
  [Troubleshooting](../reference/troubleshooting.md#a-file-does-not-open)).

### Which files open

| Format | Extensions |
|---|---|
| ImSpector (Miltenyi Biotec, formerly LaVision BioTec) | `.msr` |
| TIFF, OME-TIFF, ImageJ TIFF, Zeiss LSM, MetaMorph STK, BigTIFF | `.tif` `.tiff` `.lsm` `.stk` `.btf` `.tf8` `.tf2` |
| Zeiss CZI | `.czi` |
| Leica LIF / LOF / XLEF | `.lif` `.lof` `.xlef` `.xlif` |
| Nikon ND2 | `.nd2` |
| Olympus OIB / OIF / OIR | `.oib` `.oif` `.oir` |
| Abberior OBF (also Abberior `.msr`, told apart by its first bytes) | `.obf` |
| Imaris IMS | `.ims` |
| DeltaVision | `.dv` `.r3d` |
| ICS (open the `.ics`, its `.ids` data file is found) | `.ics` |
| Becker & Hickl SDT | `.sdt` |

Details per format: [ImSpector .msr](../formats/msr.md), [TIFF](../formats/tiff.md),
[other formats](../formats/other.md).

:::{figure} /formats_overview.png
:alt: Nine files of different formats open in one list, the three channels of an Imaris time series merged by Composite, and the Info tab
:width: 100%

Nine formats open at once (Imaris, Leica LIF, Zeiss CZI and LSM, Nikon ND2, Olympus OIR, DeltaVision, Abberior
`.msr`, Becker & Hickl SDT). Shown: the three channels of an Imaris time series merged by Composite, and the Info
tab with what the file recorded. The other files in the list: [Data credits](../about.md#public-data-of-others).
<span class="credit">Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>
:::

## The file list

Every open file is a bold row; below it, one row per **stack**: every channel of every image series (or of every
ImSpector measurement) is a stack of its own. Click a stack to show it.

:::{figure} /mosaic_tiles.png
:alt: A 4 × 4 mosaic with 3 channels: the fused mosaics first in the list, the Tiles group, the notice in the status bar and the Composite table
:width: 100%

An ImSpector mosaic of 4 × 4 tiles with 3 channels: one fused mosaic per channel first in the list, the 48 single
tiles in the *Tiles* group, and the status-bar notice that says what the file holds.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Row | Example | What it is |
|---|---|---|
| File | `ao_scan_green_no_ao_pifoc_red.msr` | bold; click it for an overview of all its stacks |
| Stack | `S4  PMT[2]` and `50 × 1024 × 1024  ·  15:24:29` | stack number, detector or channel name; size (slowest axis first) and acquisition time |
| Stack of a file with several series | `S<n>  <series> · <channel>` | series and channel names as stored in the file (CZI scenes, LIF images, ND2 positions) |
| Fused mosaic (.msr) | `Mosaic 4 × 4  630/40` | the tiles of one channel as one image; listed first |
| Tiles group (.msr) | `Tiles  (48 stacks: 4 × 4, 3 channels)` | the single tiles, collapsed, tile by tile with the channels of a tile together |
| Tile (.msr) | `S1  PMT 630/40 · x0 y0` | one channel of one tile; `x0 y0` is the first column and row |

- **Thumbnails** show the first frame, or the middle plane of a z-stack.
- **Hover** a stack for its channel ID, axes, size, data type and pixel size.
- **⚠ on a file** means the reader noted warnings; hover the file to read them (also in the *Info* tab).
- **Click a file row**: an overview of all its stacks as thumbnails; click one (or press {kbd}`Enter`) to open it.
- **Right-click** a stack: save, export, *Line scan / correlation…*, *Calibration…*; any row: *Show in folder*,
  *Close file*.
- **Close a file**: **File ▸ Close file** {kbd}`Ctrl+W`.

:::{note}
Fused mosaics and the *Tiles* group are made for ImSpector `.msr` mosaics, which the viewer can also
[stitch](../mosaics/stitching.md). Zeiss CZI mosaics open as one image per scene, the tiles at their stored
positions (up to 1 GB per plane). Tile scans of the other formats keep their tiles as an axis with a slider. See
[Mosaics](../mosaics/index.md).
:::

## The main window

The numbers refer to the picture at the top of this page.

| # | Part | What it does | More |
|---|---|---|---|
| 1 | File list | open files, their stacks and thumbnails; drop files or folders here | [above](#the-file-list) |
| 2 | Toolbar | *Open…*, *Save TIFF…*, *Export all stacks as OME-TIFF…*, *Export video (MP4)…*, *Fit to window*, *Actual pixels*, *Scale bar*, *Composite* ▾, *3D view*, *PSF analysis*, *Line scan / correlation…* | [Menus](../reference/menus.md) |
| 3 | Image view | the stack as an image: wheel zooms, drag pans, double-click fits | [Navigate](../viewing/navigate.md) |
| 4 | Frame sliders | one row per axis (Z, T, …) with *Play*, *real time* / *fixed fps* (stacks with frame times), and the projection list (*Z plane*, *Maximum projection*, …) | [Navigate](../viewing/navigate.md), [Projections](../viewing/projections.md) |
| 5 | Tabs | *Display* (lookup table, histogram, *Min* / *Max* / *Gamma*, *Auto*, *ImSpector*, *Full*, *Binning*, *Crop*), *Measure*, *Info*, *Settings*; *Mosaic*, *3D* and *PSF* appear when needed | [Contrast](../viewing/contrast.md), [Metadata](../viewing/metadata.md) |
| 6 | Status bar | pixel position, position in µm and value under the cursor; the zoom at the right | [Navigate](../viewing/navigate.md) |

- The *ImSpector* button applies the display range stored in an `.msr` file; for other formats it is greyed out.
- *Export all stacks* is an `.msr` function; *Save TIFF…* saves the stack shown, from any format.

## Mouse and keys

| Input | Action |
|---|---|
| Mouse wheel | zoom about the pointer |
| Drag | pan |
| Double-click, {kbd}`F` | fit to the window |
| {kbd}`1` | actual pixels (100 %) |
| {kbd}`←` {kbd}`→` | previous / next frame (T, or the first slider of a stack without T); wraps around |
| {kbd}`↑` {kbd}`↓` | the other slider one up / down (Z of a timelapse z-stack) |
| {kbd}`Home` {kbd}`End` | first / last frame |
| {kbd}`Space` | play / pause |
| {kbd}`P` | play / pause from anywhere in the window (in 3D: the time points) |
| {kbd}`,` {kbd}`.` | previous / next frame |
| {kbd}`B` | scale bar on / off |
| {kbd}`C` | Composite on / off |
| {kbd}`3` | 3D view on / off |
| {kbd}`O` | orthogonal views |
| {kbd}`M` | measure rectangle |
| {kbd}`Ctrl+C` | copy the view (as Save view as PNG writes it) |
| {kbd}`Ctrl+Shift+S` | save the view as PNG |
| {kbd}`Ctrl+S` | save the stack as OME-TIFF or ImageJ TIFF |
| {kbd}`Ctrl+Shift+V` | export a video (MP4) of the timelapse or z sweep |
| {kbd}`Ctrl+B` / {kbd}`Ctrl+Shift+B` | coarser / finer binning |
| {kbd}`Ctrl+Shift+P` / {kbd}`Ctrl+Shift+L` | PSF analysis / line scan |
| {kbd}`Ctrl+Shift+I` / {kbd}`Ctrl+Shift+F` | intensity over T or Z / FFT (power spectrum) |
| {kbd}`Ctrl+O` / {kbd}`Ctrl+W` | open / close a file |

:::{tip}
The arrow keys, {kbd}`Home`, {kbd}`End` and {kbd}`Space` act on the image while it has the keyboard focus. It
has it after a file opens; after a click in the file list, click into the image once. On a Mac, {kbd}`Ctrl` is
the {kbd}`⌘ Cmd` key.
:::

In the 3D view: drag rotates, {kbd}`Shift`+drag moves, the wheel zooms, the arrow keys turn the volume and
{kbd}`+` / {kbd}`-` zoom, {kbd}`R` or {kbd}`Home` returns to the start view, {kbd}`F` fits. Every key and gesture:
[Shortcuts](../reference/shortcuts.md).

:::{figure} /formats_lif_live.gif
:alt: A Leica live-cell timelapse playing in the 2D view: red mitochondria move and fade among green and blue signal while the T slider and the time label advance
:width: 640px
:align: center

*Play* ({kbd}`Space`) in *real time* holds each frame for its recorded interval, divided by the speed. Here a
Leica `.lif` live-cell timelapse (3 channels in Composite, binned 2 × 2, 61 frames every 5 s) at × 50: 0.1 s
per frame.
<span class="credit">Data: Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley, Zenodo 4648097 (https://doi.org/10.5281/zenodo.4648097), CC BY 4.0</span>
:::

Playback, speed and frame rates: [Navigate](../viewing/navigate.md#playback).

## A first session in 6 steps

Any z-stack with two or more channels will do: an `.msr`, a multi-channel TIFF, a CZI or LIF z-stack.

1. **Open** the file: drag it onto the window. Its first stack appears.
2. **Contrast**: in the *Display* tab click *Auto* (0.1–99.9 % of the current frame). Or drag the yellow *Min* /
   *Max* lines in the histogram, or type the values.
   ([Contrast](../viewing/contrast.md#how-to-set-the-contrast))
3. **Composite**: press {kbd}`C`. The channels of the same size are merged, each in its own colour. Click a channel
   in the *Composite* table to set its *Min* / *Max*; *Auto all* sets every channel.
   ([Composite](../viewing/composite.md#how-to-merge-channels))
4. **Projection**: in the list next to the Z slider, choose *Maximum projection*: all planes in one image. The box
   that then appears next to it (*all planes*) turns it into a slab of a few planes.
   ([Projections](../viewing/projections.md#how-to-make-a-maximum-projection))
5. **3D**: press {kbd}`3`. Drag to turn the volume, {kbd}`Shift`+drag to move it, wheel to zoom. Press {kbd}`3`
   again to go back to 2D. ([3D view](../3d/index.md#how-to-show-a-stack-in-3d))
6. **Save**: **File ▸ Save view as PNG…** ({kbd}`Ctrl+Shift+S`). In 2D it writes the frame as shown (colours,
   levels, projection) at full resolution, with the scale bar and the time / z stamp (both on by default); in 3D it
   writes the 3D view. {kbd}`Ctrl+C` puts the same image on the clipboard.
   ([Save and export](../export/saving.md), [3D: Save PNG](../3d/export.md#how-to-save-a-png))

:::::{grid} 1 2 2 2
:gutter: 3

::::{grid-item}
:::{figure} /composite_2d.png
:alt: The composite of two channels in 2D with the Composite button and the channel table
:width: 100%

Step 3: Composite ({kbd}`C`) merges the two channels; the table sets colour and levels per channel.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

::::{grid-item}
:::{figure} /projection_2d.png
:alt: Maximum projection of the two-channel heart z-stack, with Maximum projection chosen in the list next to the Z slider
:width: 100%

Step 4: *Maximum projection* in the list next to the Z slider shows all 38 planes in one image.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

::::{grid-item}
:::{figure} /3d_rotate.gif
:alt: Animation of the 3D view: dragging turns the heart volume, Shift-dragging moves it, the wheel zooms, F fits it and R returns to the start view
:width: 100%

Step 5: drag to rotate, {kbd}`Shift`+drag to move, wheel to zoom; {kbd}`F` fits, {kbd}`R` returns to the start
view.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

::::{grid-item}
:::{figure} /export_png_example.png
:alt: A two-channel maximum projection of heart tissue with a 100 µm scale bar and the stamp max Z
:width: 100%

Step 6: the PNG that *Save view as PNG…* wrote: the composite maximum projection with scale bar and the stamp
"max Z" (shown here at 900 px).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

:::::

:::{tip}
A new stack starts with the lookup table *Gray*, gamma 1 and *Min* / *Max* at the 0.1 / 99.9 % percentiles of up
to 7 of its frames. Lookup table, levels and gamma stay with each stack while the file is open, not between
sessions.
:::

**See also:** [Recipes: "I want to …"](recipes.md) · [Navigate](../viewing/navigate.md) ·
[Contrast and LUTs](../viewing/contrast.md) · [Composite](../viewing/composite.md) ·
[Projections](../viewing/projections.md) · [3D view](../3d/index.md) · [Save and export](../export/saving.md)
