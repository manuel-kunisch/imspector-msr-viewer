# Save and export

Write the data as recorded, for analysis in Fiji, Python or MATLAB, or the view as shown, for figures,
slides and talks. Everything here works for every format the viewer opens (TIFF, CZI, LIF, ND2, `.msr` …),
except *Export all stacks*, which is for ImSpector `.msr` files.

:::{figure} /export_png_example.png
:alt: A two-channel maximum projection of heart tissue, collagen fibres in red and autofluorescent tissue in green, with a 100 µm scale bar and the stamp "max Z"
:width: 70%

What **File ▸ Save view as PNG…** writes: the frame as shown (here a composite of two channels, maximum
projection over all 38 planes) at the stack's full resolution, with the scale bar and the stamp "max Z".
Shown here at 900 px.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## Which export for what

| You want | Use | It writes | Files |
|---|---|---|---|
| The data for analysis, every plane, bit-exact | **File ▸ Save current stack as…** {kbd}`Ctrl+S` | one OME-TIFF or ImageJ TIFF | any format |
| All channels of a scan in one file | Composite on, then **File ▸ Save composite (N channels) as…** {kbd}`Ctrl+S` | one multi-channel TIFF | any format |
| Everything in a file at once | **File ▸ Export all stacks as OME-TIFF…** {kbd}`Ctrl+E` or *… as ImageJ TIFF…* | a folder of TIFFs, frame times, `metadata.json` | ImSpector `.msr` only |
| A figure | **File ▸ Save view as PNG…** {kbd}`Ctrl+Shift+S` | the frame as shown, with scale bar and stamp | any format |
| A picture for slides | **File ▸ Copy view** {kbd}`Ctrl+C` | the same image, on the clipboard | any format |
| A movie of a timelapse or z sweep | **File ▸ Export video (MP4)…** {kbd}`Ctrl+Shift+V` | MP4 in real time × speed, or at a fixed frame rate | any format |
| The acquisition time of every frame | **File ▸ Export frame times as text…** {kbd}`Ctrl+T` | one time in s per line | stacks with per-frame times |
| A picture or movie of the 3D view | the 3D tab | PNG, 360° video, animation | see [3D export](../3d/export.md) |
| Batch conversion without the window | `msr_reader.py`, `msr_mosaic.py` | as Export all, mosaics | see [Command line](cli.md) |

The same entries are in the toolbar (*Save TIFF…*, *Export all stacks as OME-TIFF…*, *Export video (MP4)…*), in
the right-click menu of a stack in the file list, and, for a fused mosaic, as *Save TIFF…*, *Video…* and *PNG…*
in the Mosaic tab. Right-click a file (not a stack): the two *Export all stacks* entries, *Show in folder* and
*Close file*.

### As recorded or as shown

| What the view does | TIFF | PNG, Copy view | MP4 |
|---|---|---|---|
| LUT, Min / Max, gamma | not applied: raw values | applied | applied |
| Projection, slab, running mean | not applied: every plane | applied | applied |
| Binning | not applied | applied | applied |
| Crop rectangle | not applied: whole image | only the rectangle | only the rectangle |
| Composite | ticked channels as channel axis C | merged in their colours | merged in their colours |
| Mosaic layout and blending | as shown at the click | as shown | as shown |
| Scale bar, time / z stamp | calibration in the metadata | burned in (optional) | burned in (optional) |

:::{tip}
A tilted crop rectangle is straightened in PNG and MP4 (resampled bilinearly; value 0 where it leaves the
image). See [Crop rectangle](../viewing/crop.md).
:::

## Save current stack as…

**File ▸ Save current stack as…** writes the whole stack as recorded: every plane, all axes, the raw pixel
values. Use it for measurements in other software.

1. Select the stack in the file list.
2. Press {kbd}`Ctrl+S`, or click *Save TIFF…* in the toolbar.
3. Choose the file type below the name: *OME-TIFF (\*.ome.tif)* (default) or *ImageJ TIFF (\*.tif)*.
4. Click *Save*. The box *Saved …* gives the axes and shape; *Open folder* opens the folder.

- **Name**: `<file>_S3_PMT.ome.tif` (list number and detector or source); a mosaic `<file>_mosaic_P_1_stitched.ome.tif`.
- **Folder**: the last export folder (remembered between sessions), at first the file's folder.
- **Pixel values**: bit-exact, no rescaling. Written plane by plane in the background, so large stacks need no memory.
- **Axis order**: T, other axes, Z, C, Y, X, e.g. `TZCYX`.
- **Size**: above about 4 GB the file is written as BigTIFF.
- **Extension**: set to `.ome.tif` or `.tif` to match the type. If that names an existing file, the viewer asks
  *… already exists. Do you want to replace it?*
- **Fails**: a file that could not be written completely is removed.

:::{warning}
ImageJ TIFF holds only 8-bit, 16-bit and 32-bit float data. For other types (e.g. the 32-bit integer sums of a
Becker & Hickl SDT file, or 64-bit floats) the viewer says so and returns to the dialog with OME-TIFF chosen,
which keeps the data as it is.
:::

### What the TIFF contains

| | OME-TIFF | ImageJ TIFF |
|---|---|---|
| Pixel size | `PhysicalSizeX` / `Y` | resolution tags and `unit` (only when calibrated) |
| Z step | `PhysicalSizeZ` | `spacing` (only when calibrated) |
| Frame interval | `TimeIncrement` (s) | `finterval` |
| Per-frame times | `DeltaT` of every plane | not stored (only the interval) |
| Channel names | `Channel Name` | in the *Info* text |
| Metadata and settings | a MapAnnotation: `meta\|…`, `setting\|…`, `channel0\|id`, `stack\|time` … | the same as `key = value` lines in *Info* |
| Display range | – | `Ranges`: the range ImSpector saved for each channel (.msr) |
| Several channels | axis C | axis C, `mode = composite` |

- A calibration set in [Tools ▸ Calibration](../formats/calibration.md) is written. For an `.msr` a note
  `stack|calibration` says it was set by hand, with the recorded values.
- Re-opened in the viewer, a TIFF saved here shows the same Info and Settings as its source: the metadata are
  read back.
- Axes other than T, Z and C cannot go into an ImageJ hyperstack when T, Z and C are all taken: save as OME-TIFF.

:::{note}
ImageJ cannot open BigTIFF hyperstacks (files above 4 GB); Fiji's Bio-Formats importer can, and OME-TIFF has no
such limit.
:::

## Save a composite as one file

While **Composite** is on with more than one channel ticked, the same entry writes the ticked channels into one
multi-channel file: the menu says **File ▸ Save composite (N channels) as…**, the toolbar *Save TIFF (N channels)…*.

1. Switch Composite on: {kbd}`C`, or *Composite* in the toolbar.
2. Tick the channels you want (channel table, or the arrow ▾ next to *Composite*).
3. Press {kbd}`Ctrl+S`, choose OME-TIFF or ImageJ TIFF, *Save*.

:::{figure} /mosaic_tiles.png
:alt: A 4 × 4 mosaic with 3 channels merged by Composite, and Save TIFF (3 channels) in the toolbar
:width: 100%

A 4 × 4 mosaic with three channels merged by Composite: *Save TIFF (3 channels)…* in the toolbar writes the three
fused mosaics as one 3-channel file, as shown.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

- **Order**: the channels in composite order, as axis C. One ticked channel: that one alone.
- **Same size**: all channels need the same axes and shape, else *the channels differ in size: … (a mosaic
  stitched and another not?)*.
- **Data types**: mixed types are written in their common type (uint16 and float32 give float32; values unchanged).
- **Metadata**: of the first channel; of the others only what differs.
- **A stack with its own C axis** (e.g. an RGB or multi-channel TIFF series) is written alone.
- **Mosaics**: stitch one channel, *Apply to all channels*, {kbd}`C`, *Save TIFF*: the stitched mosaic of every
  channel in one file. See [Stitching](../mosaics/stitching.md).

## Export all stacks

**File ▸ Export all stacks as OME-TIFF…** ({kbd}`Ctrl+E`) and **… as ImageJ TIFF…** write every stack of an
ImSpector `.msr` file in one go. Both are greyed out for other formats: save their stacks one by one.

1. Select the file or any of its stacks.
2. Press {kbd}`Ctrl+E` (OME-TIFF), or choose *Export all stacks as ImageJ TIFF…*.
3. Choose a folder. A subfolder `<file>_tiff` is created in it.
4. The box *Exported N image file(s) + metadata.json to …* appears; *Show Details* shows the log, *Open folder*
   the folder.

```text
<file>_tiff/
  S01_<source>_<HHMMSS>_2ch.ome.tif          channels of one scan, in one file
  S02_<detector>_<HHMMSS>.ome.tif            a single stack
  S02_<detector>_<HHMMSS>_timestamps.txt     its frame times
  M01_mosaic_P_1_P_6_stitched_linear.ome.tif a fused mosaic, as shown
  metadata.json                              everything the file holds
```

- **Numbers**: S01, S02 … count the written files, not the S numbers of the file list.
- **Frame times**: every file whose first stack has per-frame times also gets `…_timestamps.txt`.
- **Mosaics**: written after the tiles, as shown at the click (layout and blending: `linear`, `average`, `max`
  or `overwrite` in the name). Channels of one mosaic placed and blended alike go into one file.
- **Existing files** in `<file>_tiff` are replaced without asking.
- **Errors**: a file that cannot be written does not stop the others; the box then says how many failed.

### Which stacks share a file

Stacks go into one multi-channel file only when they were acquired together:

| Condition | Why |
|---|---|
| Same geometry: sizes, lengths, axis labels, data type | channels of one image |
| Same mosaic tile | tiles are separate images |
| Identical settings snapshot | a change of settings means a new acquisition |
| Different detectors | `PMT` and `PMT[1]` are a repeat or a copy, not two channels |
| Time stamps at most 1 s apart, or up to 30 s when ImSpector's channel loop (*PMT Z*) marks them as channels of one scan | the channels of a scan are written one after the other |

Stacks kept apart get a line `note: …` in the log (*Show Details*), e.g. *same detector -> separate file
(repeated acquisition or copy)*. The command line offers other rules (`--group`, see [Command line](cli.md)).

### metadata.json

A UTF-8 JSON file with everything the `.msr` file holds, for your own scripts:

| Key | Holds |
|---|---|
| `file`, `reader`, `format_version`, `compression` | the source file, the reader version, ImSpector's format version, the compression of the file |
| `stacks` | every stack: source, channel id, time, axes, shape, data type, sizes, lengths, labels, units, pixel size, frame interval, per-frame times, ImSpector's display range and zoom, metadata, header, all settings; `calibration` when it was set by hand |
| `global_settings`, `setting_labels` | the instrument settings of the workspace and their names |
| `views`, `property_sets`, `document` | ImSpector's display objects, property sets and workspace fields |
| `warnings` | what the reader noticed |
| `exports` | each TIFF written from the stacks: name, stacks, channels, axes, shape, data type, pixel size, frame interval, frame-times file (the fused mosaic files are not listed) |
| `grouping_notes` | why similar stacks went into separate files |

```python
import json

with open("file_tiff/metadata.json", encoding="utf-8") as f:
    meta = json.load(f)
for s in meta["stacks"]:
    print(s["index"], s["source"], s["axes"], s["shape"], s["pixel_size"])
```

## Save view as PNG and Copy view

**File ▸ Save view as PNG…** ({kbd}`Ctrl+Shift+S`) writes the frame exactly as the 2D view shows it: LUT, Min /
Max, gamma, Composite, projection or running mean, binning, cut to the crop rectangle. One image pixel is one
PNG pixel: no screen resolution, no zoom.

1. Set up the view: contrast, Composite, projection, crop rectangle.
2. Switch on the scale bar if you want it: **View ▸ Scale bar** ({kbd}`B`).
3. Press {kbd}`Ctrl+Shift+S`, keep or change the proposed name, *Save*.

**File ▸ Copy view** ({kbd}`Ctrl+C`) puts the same image on the clipboard, ready to paste into slides. The status
bar says *Copied the view (W × H px) to the clipboard*. In a list or table (statistics, PSF results, Info,
Settings) {kbd}`Ctrl+C` copies the selected cells instead; in the file list it copies the view.

- **Scale bar**: lower left, white on a dark box, 1, 2 or 5 × 10ⁿ in nm, µm or mm, about 18 % of the image
  width. Only when the stack has a pixel size; a binned frame uses the pixel size of the bins.
- **3D view shown**: Save view as PNG and Copy view take the rendered 3D view instead (`…_3d.png`); see
  [3D export](../3d/export.md). *PNG…* in the Mosaic tab always writes the 2D plane.
- **Folder**: starts in the last export folder.

### The time / z stamp

**File ▸ Time / z stamp on PNG and Copy** (on by default, remembered) writes the frame's position at the top left:

| Frame shown | Stamp |
|---|---|
| a T frame | `t = 12.345 s` (since the first frame) |
| a running mean over T | `t = 0.750–1.250 s` |
| a Z plane | `z = 3.2 µm` |
| a slab of Z planes | `z = 2–4 µm` |
| a projection over all planes | `max Z`, `min Z`, `mean T`, `sum Z`, `SD Z` |
| no frame times or z step | `T 5`, `Z 3`, `Z 2–6` |

T and Z are joined, e.g. `t = 0.750–1.250 s   max Z`. Other axes are not stamped; a single image gets no stamp.

### File names

The proposed name says what the image shows: `<file>_<part>[_<processing>][_<frame>].png`

| Part | Example | Meaning |
|---|---|---|
| stack | `S3`, `composite`, `mosaic_P_1_stitched` | list number, Composite, or the fused mosaic |
| processing | `maxZ`, `mean5T`, `sdZ`, `sumZ`, `minZ` | projection (with window size k) |
| | `bin2`, `bin2sum`, `bin2max` | binning 2 × 2 (Mean, Sum, Maximum) |
| | `gamma0.7` | display gamma ≠ 1 (one channel) |
| frame | `T12_Z3` | slider positions of the axes not projected over all planes |

For example `<file>_S1_Z12.png`, `<file>_composite_maxZ.png` (the picture at the top) or `<file>_S2_mean5T_T40.png`.

:::{tip}
Gamma changes the look, not the values. When you publish an image with gamma ≠ 1, say so; the file name keeps it.
:::

## Export video (MP4)

**File ▸ Export video (MP4)…** ({kbd}`Ctrl+Shift+V`) writes a timelapse or a z sweep as an MP4 file, as the 2D
view shows it, in real acquisition time or at a fixed frame rate. It needs a stack with at least one slider (greyed
out for a single image); playback stops when the dialog opens.

:::{figure} /video_dialog.png
:alt: The Export video dialog: frames 1 to 100 of the T axis in real acquisition time at speed 1.00, written at 60 fps, with scale bar and time stamp
:width: 700px

The *Export video* dialog for a 100-frame timelapse: real acquisition time at speed 1.00 ×, written at 60 fps,
with scale bar and time stamp. The line below the file name says what will be written.
:::

1. Show the stack as you want it in the video: LUT, levels, Composite, projection, binning, crop rectangle.
2. Press {kbd}`Ctrl+Shift+V` (toolbar *Export video (MP4)…*, or *Video…* in the Mosaic tab).
3. Choose the axis, frames, timing, size and overlays.
4. Read the summary line, e.g. *6.48 s video, 389 frames at 60 fps*.
5. Click *Export*. A progress window with *Cancel* opens; the viewer stays usable. At the end: *Wrote …* (length,
   frames, fps, size in px) and *Open folder*. *Cancel* deletes the unfinished file (*Video export cancelled*).

| Field | Default | Choices |
|---|---|---|
| *Animate* | the play axis (T if there is one) | any slider axis: T, Z (a z sweep), … The other axes stay at their slider positions. |
| *Frames* | 1 to the last | first and last frame; in real time with the recorded span, e.g. *6.426 s recorded* |
| *Timing*: *Real acquisition time* | as the playback controls | *speed* 0.01–100 × (1 = real time, 0.25 = four times slower, 2 = twice as fast); *written at* 24, 25, 30, 50, 60, 100 or 120 fps (60 at first, then the last used) |
| *Timing*: *Fixed frame rate* | as the playback controls | 1–240 fps |
| *Size* | 1× to 4×, so that the larger side is at least 512 px; ½× when it is above 2048 px | 1×, 2×, 3×, 4× (pixels repeated); for images larger than 1024 px also ½× and ¼× (mean of 2 × 2 or 4 × 4 pixels) |
| *Overlays* | *Scale bar* as View ▸ Scale bar; *Time / z stamp* on | the scale bar needs a pixel size |
| *Display* | – | the LUT and levels the video uses (information) |
| *File* | `<file>_S3_PMT_realtime_1x.mp4`, `<file>_S3_PMT_25fps.mp4`, `<file>_composite_…` in the last export folder | *Browse…* |

### Real time or fixed frame rate

:::{figure} /playback_timelapse.gif
:alt: A resonant-scanner timelapse playing in the viewer in real time, with the T slider and the time label advancing
:width: 720px

The dialog starts with the timing of the playback controls (*real time* or *fixed fps*, speed). Here the
timelapse of the dialog above plays in *real time* at 1.00 ×: each frame stays for its recorded interval (about
65 ms), as in a video in *Real acquisition time* at speed 1.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| | Real acquisition time | Fixed frame rate |
|---|---|---|
| Video frames | a constant rate (*written at*); each stack frame stays for its recorded interval ÷ speed | one video frame per stack frame |
| Timing | exact to one output frame | evenly spaced, whatever the recording |
| Use for | timelapses with irregular intervals, real speeds | z sweeps, quick previews |
| Available | on a T axis with frame times or a frame interval | always |

- Stack frames shorter than one output frame are skipped; the summary says how many (*… are shorter than one
  output frame and are skipped (raise the output rate or slow down)*).
- The last frame stays for one typical interval.

### What each video frame shows

- The frame as in 2D: LUT, levels, gamma, Composite channels and colours, projection or running mean, binning,
  crop rectangle (straightened).
- A projection over all planes of the animated axis is left out: a z sweep shows the planes, or the slab moving.
- The stamp gives each frame's own time or position: `t = 1.250 s`, `z = 3.2 µm`, or `T 5` / `Z 5` without
  calibration.
- Encoding: H.264 (CRF 16) where ffmpeg has it, else MPEG-4; yuv420p, so the file plays everywhere. An odd width
  or height gets one black row or column.

:::{important}
The video needs **ffmpeg**. The ready-to-run apps include it. From Python, install `imageio-ffmpeg` (or put ffmpeg
on PATH); without it the viewer says *ffmpeg was not found*.
:::

:::{warning}
A file name typed into *File* replaces an existing file without asking. *Browse…* asks first.
:::

## Export frame times as text…

**File ▸ Export frame times as text…** ({kbd}`Ctrl+T`) writes the acquisition time of every frame, for your own
analysis (e.g. a trace against real time).

1. Select a stack with per-frame times (the entry is greyed out otherwise).
2. Press {kbd}`Ctrl+T`; the proposed name is `<file>_S3_PMT_timestamps.txt`.
3. *Save*. The status bar says *Wrote N frame times (s, first frame at X s) to …*.

- **Content**: one value per line, in seconds, as the file stores them (not shifted to start at 0; the T slider
  shows the time since the first frame).
- **Which files**: any with per-frame times: `.msr`, OME-TIFF with `DeltaT`, Zeiss LSM, Nikon ND2 …
- **Precision**: values are written as 32-bit floats: exact for `.msr` (which stores them so), about 7
  significant digits for other formats.
- **Calibration**: a frame interval set in [Tools ▸ Calibration](../formats/calibration.md) replaces the per-frame
  times of an `.msr` stack; the entry is then greyed out.

```python
import numpy as np

t = np.loadtxt("file_S3_PMT_timestamps.txt")   # seconds, one per frame
t -= t[0]                                       # time since the first frame
```

## Remembered between sessions

| Kept | Not kept |
|---|---|
| the last export folder (Save TIFF, Export all, video, frame times; PNG starts there) | the TIFF type chosen |
| *Time / z stamp on PNG and Copy* | video speed, size and overlays (taken from the view each time) |
| the video's *written at* rate | |

While an export runs, *Export all*, *Save TIFF*, *Export video*, *Calibration* and *Close file* are greyed out and
the status bar shows *exporting…*. Closing the window then says *Please wait until the export has finished.*

**See also:** [3D export](../3d/export.md) · [Command line and Python](cli.md) ·
[Calibration](../formats/calibration.md) · [Composite](../viewing/composite.md) ·
[Projections](../viewing/projections.md) · [Stitching](../mosaics/stitching.md) ·
[Playback](../viewing/navigate.md#playback) · [Crop rectangle](../viewing/crop.md)
