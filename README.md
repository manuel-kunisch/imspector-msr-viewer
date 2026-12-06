# imspector-msr-viewer

Viewer and TIFF exporter for **ImSpector** `.msr` files of Miltenyi Biotec (formerly LaVision BioTec):
ImSpector Pro 7.x, TriM Scope. Bio-Formats rejects these files ("Unknown file format"), so this reads them
directly. No ImSpector needed. The same viewer also opens Zeiss CZI and LSM, Leica LIF, Nikon ND2, Olympus
OIB / OIR, Abberior OBF, Imaris IMS, DeltaVision, ICS and Becker & Hickl SDT files, with native Python readers
(no Java).

> [!NOTE]
> Independent project, not affiliated with or endorsed by Miltenyi Biotec. *Imspector* of Abberior Instruments
> is a different software: its `.msr` files use another format (OBF). The viewer tells them apart by their
> first bytes: Abberior files go to the OBF reader, every other `.msr` to the viewer's own ImSpector reader.

> [!TIP]
> **Ready-to-run apps, no Python needed:** download them from the
> [latest release](https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest).
>
> - **Windows 10/11 (64-bit):** `MSR_Viewer_v<version>.zip`, unzip it and start `MSR_Viewer.exe`
> - **macOS (Apple Silicon, macOS 14 or newer):** `MSR_Viewer_AppleSilicon_v<version>.dmg`, drag *MSR Viewer*
>   onto *Applications*
>
> The apps are not signed with a developer certificate, so the first start needs one confirmation:
> *More info* ▸ *Run anyway* on Windows, System Settings ▸ Privacy & Security ▸ *Open Anyway* on macOS.
>
> The viewer's code is under the MIT License; the apps also contain PyQt5 (GNU GPL v3) and ffmpeg (GNU GPL), so
> each app as a whole is under the GNU GPL v3. See [License](#license).


> **v0.9.0, in development.** Tested so far with ImSpector Pro 7.6.4 files (camera, PMT and resonant
> scanner timelapse, compressed files, mosaics of z-stacks with up to 3 channels) and 7.2.5 files (a 3D mosaic
> of 2 channels); the reader also reads the headers of 7.3.6 files. Other acquisition types may not work yet.
> The readers of other formats are tested with about 60 public and lab files ([Other formats](#other-formats)).
> What changed in each version: [CHANGELOG.md](CHANGELOG.md).

![The viewer with a two-channel z-stack in the 3D view, both channels merged by Composite](docs/3d_view.png)

## Features

- Drag & drop `.msr` files or folders into the viewer, also files saved compressed by ImSpector
- Overview of all stacks in the measurement workspace
- Mosaics (tile scans) as one image per channel: the tiles placed at their stage positions, or stitched (the
  overlaps registered by cross-correlation in 2D or 3D, all shifts solved together, inconsistent ones dropped)
  and blended (linear feathering, average, maximum or none); saved as OME-TIFF / ImageJ TIFF, PNG or as MP4
  (z sweep or timelapse) like any other stack. The single tiles stay in a group of their own, the channels of
  a tile together ([how](#mosaics))
- Zoom/pan, scale bar, LUTs, histogram/contrast with display gamma, frame sliders (←/→ the frames, ↑/↓ the Z
  planes of a timelapse z-stack)
- Composite (View ▸ Composite, C): the channels of a file merged as in ImageJ's composite mode, each with its
  own colour and levels; the arrow ▾ next to *Composite* chooses which channels are merged; also for PNG and
  MP4 export and in the 3D view
- Projections in 2D over the Z planes or the T frames (the lists next to the Z and T sliders): maximum,
  minimum, mean, sum or standard deviation of all of them, or of a window of k planes around the slider, i.e.
  a thick slab of a z-stack or a running mean of a timelapse (its frames and timing kept); per channel with its
  contrast, LUT and composite colour, also in PNG and video export ([how](#projections-and-crop-rectangle))
- Binning in 2D (View ▸ Binning, Ctrl+B / Ctrl+Shift+B, or the Binning row of the Display tab): 2 × 2 to
  16 × 16 pixels as their mean, sum or maximum, live while playing; PNG, Copy and video show the binned frame,
  Save TIFF writes the stack as recorded ([how](#binning-gamma-and-orthogonal-views))
- Crop rectangle in 2D (View ▸ Crop rectangle): move, resize and tilt it with handles or type its numbers;
  PNG and video export write only the rectangle ([how](#projections-and-crop-rectangle))
- Orthogonal views (View ▸ Orthogonal views, O): XZ and YZ slices next to the image at a crosshair you click,
  aligned with the image's zoom and scroll; XT / YT for a timelapse without Z
  ([how](#binning-gamma-and-orthogonal-views))
- Measure rectangle and statistics (Measure tab, View ▸ Measure rectangle, M): pixels, area, mean, SD, min,
  max, sum and saturated pixels per channel; the mean over T or Z as a plot with ΔF/F0 and CSV (Tools ▸
  Intensity over T / Z…, Ctrl+Shift+I) ([how](#measuring-and-fft))
- FFT (Tools ▸ FFT, Ctrl+Shift+F): the power spectrum of the frame or the crop rectangle in a window that
  follows the frame, with spatial frequency, period and angle under the cursor ([how](#measuring-and-fft))
- Copy view (Ctrl+C) and Save view as PNG, with the frame's time or z position stamped on (optional)
- 3D view (View ▸ 3D view, 3) of z-stacks and 3D mosaics: interactive volume rendering on the graphics card,
  a Python port of the renderer of the Fiji plugin [3Dscript](https://github.com/bene51/3Dscript); per channel
  colour or lookup table, min / max, gamma and weight, three rendering algorithms, lighting with a light you
  place and shadows ([how](#lighting-and-shadows)), view presets, z scale, PNG snapshots; several channels
  together with Composite ([how](#several-channels-in-3d))
- In 3D also minimum and mean intensity projections, a crop box you move, resize and tilt in the view
  ([how](#crop-box)), and a 360° video of the view without a script ([how](#360-video))
- 3D animations (View ▸ 3D animation…): scripts in the language of 3Dscript, e.g. `From frame 0 to frame 100
  rotate by 360 degrees horizontally`, with autocompletion, key frames recorded from the 3D view (turn it,
  click, the motion is written), a preview in the 3D view and export as MP4, PNG or TIFF frames
  ([how](#animations))
- Timelapse playback in real time (the recorded frame intervals, × speed) or at a fixed frame rate
- All metadata: pixel size, frame timestamps, objective and every ImSpector setting (filter, compare two stacks)
- Export to OME-TIFF or ImageJ TIFF with physical pixel size and frame times, plus a `metadata.json`
- Frame times as plain text, one value (s) per line
- MP4 video of a timelapse or z sweep: real acquisition timing (× speed, e.g. 0.25 = four times slower)
  or a fixed frame rate, with optional scale bar and time stamp
- Pixel data is exported bit-exact, no rescaling
- PSF analysis on demand (Tools ▸ PSF analysis): click a bead, get lateral x/y and (for z-stacks) axial
  widths at FWHM, 1/e or 1/e², from the threshold crossings and a Gaussian fit
- Line scan / correlation on demand (Tools ▸ Line scan / correlation…): pick stacks (also from different files), compare
  their profiles along a line, Pearson r along the line and over the image, optional sub-pixel alignment;
  per frame or as mean / max projection; plot (PNG/PDF/SVG), CSV and image export
- TIFF, OME-TIFF and ImageJ TIFF files open next to `.msr` files for the same viewing and analyses (PSF,
  line scan across both, video, frame times); calibration and frame times are used where the file has them,
  missing ones can be set (Tools ▸ Calibration)
- Other microscopy formats open the same way, read by native Python packages (not Bio-Formats, no Java): Zeiss
  CZI and LSM, Leica LIF / LOF / XLEF, Nikon ND2, Olympus OIB / OIF / OIR, Abberior OBF (also Abberior `.msr`),
  Imaris IMS, DeltaVision DV / R3D, ICS / IDS and Becker & Hickl SDT. Every channel of every image series is a
  stack with its pixel size, z step, frame interval or frame times, channel names and wavelengths, objective
  and acquisition settings; planes are read when needed, so large files open at once
  ([Other formats](#other-formats))
- Wrong calibration recorded in an `.msr` (pixel size, z step, frame interval) can be overridden in
  Tools ▸ Calibration, for one stack or all channels of the scan, with a warning; the file is not changed,
  and *Restore recorded* undoes it. An axis ImSpector recorded without saying what it is (shown as Q, e.g. a
  z scan driven by a script, "Python Ax") can be declared Z slices or time points there: Q becomes Z, with
  the z step from its recorded length, and the 3D view, projections and z-exports work as for any z-stack
- The z step is the scan range over planes − 1: ImSpector's z length runs from the first plane to the last
  (10 µm over 51 planes: 0.2 µm). ImSpector's own OME-TIFF export divides by the planes instead (0.196 µm);
  such TIFFs open with the step of their `.msr`

## Install

Python ≥ 3.10 with numpy, tifffile and PyQt5, plus pyqtgraph and imageio-ffmpeg for the tools and the
video export, for example:

    conda create -n msr -c conda-forge python=3.12 numpy tifffile pyqt pyqtgraph imageio-ffmpeg scipy scikit-image matplotlib

Tested with numpy 1.26–2.5, tifffile 2023.4–2026.6 and PyQt5 5.15.
numpy, tifffile and pyqt are enough to view (also in 3D), stitch and save TIFFs. The PSF analysis and the line
scan need pyqtgraph (it brings colorama along); video export needs ffmpeg, which imageio-ffmpeg bundles (or any ffmpeg
on PATH). scipy, scikit-image and matplotlib are optional (Gaussian fit, spline sampling, sub-pixel alignment,
plot export; scipy also speeds up the stitching filter). An existing environment gets them with
`conda install -n msr -c conda-forge pyqtgraph imageio-ffmpeg scipy scikit-image matplotlib`.
Other formats need their reader package, each only for its format (most need Python 3.12 or newer):
`pip install imagecodecs czifile liffile nd2 oiffile oirfile obffile h5py hdf5plugin mrc sdtfile` (imagecodecs
also opens LZW / JPEG compressed TIFFs, hdf5plugin LZ4-compressed Imaris files as Imaris 10 writes them). Without one, files of that format say which package they need.
Packages installed with `pip install --user` are seen by every environment of the same Python version and can
hide what an environment itself lacks.

## Standalone apps

Windows:

    powershell -ExecutionPolicy Bypass -File build_windows.ps1

builds `dist\MSR_Viewer_v<version>\MSR_Viewer.exe` and a zip of that folder (PyInstaller, one-folder build, no
Python needed on the target PC). The script creates its own `.venv-build` from Python 3.12 (py launcher) with the
packages from requirements.txt, so the exe only contains what the viewer imports: about 390 MB unpacked, mostly
ffmpeg, Qt, scipy and the image codecs of the format readers. `-SkipInstall` reuses the venv as it is, `-NoZip`
skips the zip. Drop .msr, TIFF or other microscopy files onto the exe or use "Open with".

macOS (Apple Silicon), in Terminal on the Mac:

    ./build_macos.sh

builds `dist/MSR Viewer.app` and `dist/MSR_Viewer_AppleSilicon_v<version>.dmg`, in its own `.venv-build-macos`
from a native arm64 Python 3.12+ (3.10 and 3.11 build an app without most readers of other formats; `PYTHON=...` picks one; Xcode command line tools needed, `brew install
create-dmg` optional for a nicer DMG window). `--skip-install` reuses the venv. The app icon comes from
`msr_viewer.png` if present (logo at 1024 px for sharp Retina icons), else from `msr_viewer.ico`. The app is
signed ad hoc only, so macOS asks once: System Settings ▸ Privacy & Security ▸ Open Anyway, or
`xattr -dr com.apple.quarantine "/Applications/MSR Viewer.app"`. Open With and dropping files onto the Dock
icon work for .msr, TIFF and the other microscopy formats.

Both build scripts add the license texts of the app, of Python and of every bundled Python package
(`LICENSE.txt` and `LICENSES/` with `BUNDLED.txt`, the list of what the app contains with versions and
licenses; see build_licenses.py), and stop when they are missing. They also add the texts of the third-party
code compiled into Qt, Python, SciPy, ffmpeg and the HDF5 filters of hdf5plugin (upstream_licenses.py with
upstream_licenses.json): from `LICENSES/upstream/` in the repository, or downloaded into it the first time a
new version is built (commit them). The build stops when it bundles a Qt library or plugin, an ffmpeg configure
option, or an hdf5plugin version or filter the table does not know. See
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [License](#license).

## Usage

Viewer:

    python msr_viewer.py [file.msr | file.tif ...]

On Windows you can also drop files onto `MSR_Viewer.bat`. It uses the conda environment named `msr` (in
`%USERPROFILE%\.conda\envs`, `anaconda3`, `miniconda3`, `miniforge3` or ProgramData), or the one the
environment variable `MSR_VIEWER_ENV` points to.
Wheel = zoom, drag = pan, double-click = fit, ←/→ = frame, ↑/↓ = Z plane (while ←/→ step a timelapse),
Space = play.
Next to the play button you choose *real time* (with a speed factor) or *fixed fps*; File ▸ Export video
writes the same as MP4. In real time each frame is held for its recorded interval; the file itself has a
constant frame rate (60 fps by default), so it plays everywhere and the timing is exact to one video frame.

### Mosaics

When a file contains the tiles of a mosaic (ImSpector *2D Mosaic* or *3D Mosaic*: one stack per tile and
channel), the viewer adds a fused stack per channel, *Mosaic 4 × 4  630/40* (named after ImSpector's channel;
*Mosaic 3 × 3  PMT:0:4* when the file names none), lists these first and opens the first one; the status bar
says what the file holds. The single tiles are in a collapsed *Tiles* group, tile by tile (x = column,
y = row) with the channels of a tile together, e.g. *S10  PMT 450/50 · x1 y1*, and Composite (C) on a tile
merges the channels of that tile. The tiles are found by ImSpector's loops over the stage positions
(*xyz-Table X* and *Y*, in 7.2.5 and 7.6.4 mosaics alike) and the channels by their detectors; the channels of a
PMT scan also form a loop of their own (*PMT Z*, one index per channel, also in 7.3.6), which is not a position,
so Export all stacks writes the channels of a tile (or of any scan) into one file. A file recorded as a mosaic
whose tiles are not recognised gets a warning (the ⚠ next to the file in the list).

![A 4 × 4 mosaic with 3 channels: the fused mosaics first in the list, the Tiles group with the channels of each tile together, the notice in the status bar, the three mosaics merged by Composite, and Save TIFF (3 channels) in the toolbar](docs/mosaic_tiles.png)

![A single tile with Composite on: the three channels of tile x1 y1 next to each other in the list and merged in the channel table](docs/mosaic_tile_channels.png)

The *Mosaic* tab next to *Display* switches between

- the **stage positions** recorded by ImSpector (stage +X to the right, +Y up, as in ImSpector; *Detect*
  tries all eight orientations if another setup differs), and
- **Stitch**: every overlap of neighbouring tiles is registered (high-pass filtered, so the small structures
  count and not the background; the best of several cross-correlation peaks by normalised cross-correlation,
  sub-pixel). *3D: all planes* uses the whole overlap volume of a z-stack (most robust; optionally with a z
  shift between tiles), *2D* the maximum projection or the plane shown. Overlaps with a correlation below
  *Min. correlation* are not used. Where a grid step (column c → c + 1) has three or more overlaps, one
  that is far off the others (more than half the search range, or four robust standard deviations of that
  step) is dropped: a stage tends to repeat its error for the same move, a false peak in an overlap without
  structure lands anywhere in the search range. All links are then solved together (weighted least squares; a tile without a usable overlap follows
  the median error of its grid step, a tile without any overlap stays at its stage position) and links
  that still disagree by more than 3 px are dropped. The table lists every overlap (shift against the
  stage, correlation r, used or why not) and every tile.

Stitching registers the channel shown. The other channels of the mosaic keep their layout until *Apply to
all channels* (below the tables) gives them this one, so a channel can be stitched on its own (e.g. the one
with the most structure) and its positions used for the others. As long as the channels are placed otherwise
(one stitched, the other not), Composite cannot merge them (their fused images differ in size or would not
line up): the Mosaic tab says so in orange under the result with a link that places them alike, the status
bar says why Composite leaves a channel out, and so does the tooltip of the greyed-out *Composite* button.
Shown on a channel that is not stitched, the link (*Place P_6 like P_1*) takes over the stitching (or
orientation) of the other one instead of undoing it; a channel stitched on its own keeps its stitching, and
nothing reacts while a registration runs.

![One channel of the 4 × 4 mosaic stitched: the orange notice in the Mosaic tab with its link, the highlighted Apply to all channels button, and the greyed-out Composite button with the reason in the status bar](docs/mosaic_stitch_notice.png)

Blending: linear feathering across the overlap (hides intensity steps at the seams), average, maximum, or
none (later tiles on top, to inspect the seams). Tiles are placed on whole pixels by default, so every pixel
outside the overlaps keeps its raw value; *Sub-pixel placement* interpolates instead. *Tile outlines* draws
the tiles on the image; the status bar names the tile(s) under the cursor. The fused mosaic is composed
plane by plane from the memory-mapped tiles when shown or saved (≈ 25 ms per 1440 × 1470 plane); the
planes last used are cached, up to 256 MB per view or export (so a small mosaic like the sample, 90 MB,
ends up cached as a whole). *Save TIFF*,
*Video* and *PNG* (or File ▸ Save current stack / Export video) write it as shown, with the layout of the
moment the export starts. With Composite (C) on, *Save TIFF* (also in the toolbar, and File ▸ Save composite,
Ctrl+S) writes the ticked channels in one multi-channel OME-TIFF or ImageJ TIFF: the stitched mosaic of
every channel, as shown, in one file (stitch, *Apply to all channels*, C, *Save TIFF*). Export all stacks also
writes every mosaic next to the tiles, the channels of a mosaic placed alike in one file. Videos of large
mosaics can be written at half or quarter size.

On the 3 × 3 sample (10 % overlap) the tiles are up to ≈ 30 px (23 µm) away from their stage positions
(scan field rotated by ≈ 1.4° against the stage). Stitched in 3D (the default for z-stacks, ≈ 3 s) all
twelve overlaps are used and agree to within 0.6 px; the 2D maximum projection (0.25 s) uses eight of them
(three are too weak, one false peak in the empty corner tile is dropped) and places every tile within
1.3 px of the 3D result.

### Composite

Composite merges the stacks of a file that have the same axes and size (the detectors of one acquisition, the
channels of a TIFF; of a mosaic tile only the channels of that tile), each scaled to its own levels and added in its own colour, as ImageJ does (red, green,
blue, gray, cyan, magenta, yellow; the colour button picks another). A click on a channel in the table makes
Min / Max and the histogram below act on it; frame and zoom stay. Save view as PNG and Export video write
the composite, and Save TIFF (toolbar, Ctrl+S) its channels as one multi-channel TIFF; the PSF tab measures
the selected channel.

All channels of the same size are merged at first. To leave some out, untick them in the table, or tick the
ones you want in the menu of the arrow ▾ next to the *Composite* button (also View ▸ Composite channels and
*Choose channels* in the 3D tab). The menu stays open while you tick; choosing channels there switches
Composite on, and one channel always stays in. The choice holds for 2D, the exports and the 3D view.

![The composite of two channels in 2D: the Composite button with its arrow, and the channel table](docs/composite_2d.png)

### Projections and crop rectangle

**Projections.** The lists next to the Z and T sliders show *Z plane* / *T frame* (the one of the slider) or a
projection: per pixel the *Maximum*, *Minimum*, *Mean* or *Sum* of the planes, or their standard deviation (*SD*,
n − 1, as ImageJ's Z Project). The box next to the list takes *all planes*, or k planes around the one of the
slider: on Z a thick slab that the Z slider moves (a maximum projection of 10 planes is the usual view of
vessels or neurons in a deep stack), on T a running mean that keeps the movie's frames and timing with less
noise. There are k planes also at the ends of the stack, where the window is shifted inwards. Z and T combine:
a running mean over T of maximum projections over Z. Each channel is projected on its own and shown with its
Min / Max, LUT and composite colour as usual; a sum scales Min / Max with it, so the image keeps its
brightness, and SD gets levels of its own (the previous ones come back afterwards). A slider whose planes are
all projected is off meanwhile, the other axes are still chosen with their sliders, and the status bar says what
the frame is (e.g. `max Z · mean T 4–6`). Save view as PNG writes the projection (named e.g. `…_S1_maxZ.png` or
`…_mean5T…`); Export video of a timelapse writes the projection of every time point (a running mean moves along),
a z sweep shows the planes (or the slab). The last processed frames are kept (up to 96 or 512 MB), so switching
back and forth is immediate, and a running mean computes each projection only once.

![The maximum projection of the two-channel heart z-stack as a composite, with the projection list next to the Z slider](docs/projection_2d.png)

**Crop rectangle.** View ▸ Crop rectangle, or *Crop rectangle* in the Crop group of the Display tab, shows
only what lies inside a rectangle and dims the rest. With *Edit in view* the rectangle has handles:

- square handles at the corners and edges: resize
- the round handle on the stem: tilt (Shift: steps of 15°)
- drag inside: move the rectangle; drag outside: move the image as usual

The handle under the mouse is highlighted, and a line at the top of the view says what a drag does there (while
dragging: the size, the centre or the angle). The Crop group shows centre, width, height and tilt in image
pixels and degrees; type a value to set it. *Undo* (Ctrl+Z in the view) goes back step by step, *No tilt*
straightens the rectangle (centre and size stay), *Reset* is the whole image; Esc ends editing. Save view as
PNG and Export video write only the rectangle; a tilted one is straightened (resampled bilinearly, black where
it leaves the image). The rectangle stays from frame to frame and for stacks of the same size; another size
starts it over on the whole image.

![A tilted crop rectangle in 2D with its handles, the hint line at the top and the Crop group with its numbers](docs/crop_2d.png)

PSF analysis opens as an extra tab. A click on a bead snaps the cross to its centre (brightest pixel nearby,
refined by the intensity centroid); drag the white circle to fine-tune. The profiles along both arms are
sampled with cubic splines (bilinear sampling between pixel centres would broaden a PSF by ~2 % at σ = 2 px),
optionally averaged over parallel lines and rotated. Widths are measured above a baseline (profile ends,
a movable background box, or zero); for z-stacks the axial profile is the mean of a small box in every slice.
Results can be copied or saved as CSV / PNG.

Line scan / correlation (Tools ▸ Line scan / correlation…, Ctrl+Shift+L) first asks which stacks to compare
(same X × Y size), then opens its own window: a composite (or one stack at a time) with a line whose ends and
centre can be dragged, the profiles of all stacks along it (optionally averaged over a band and normalized),
and Pearson r for every pair. *Align to first stack* registers each stack to the first one by
cross-correlation of lightly smoothed, Hann-windowed images with sub-pixel refinement (within 0.02 px on
synthetic shifts; plain phase correlation without a window can be off by pixels because of the image edges).
Names and colours are editable in the table. Z-stacks and timelapses are scanned in one frame or in the mean
or maximum projection of each stack. *Save plot…* writes PNG, PDF or SVG, *Export CSV…* the profiles with the
line and the settings, *Save image…* the view with the line and a scale bar. Below, two 170 nm beads 3.9 µm
apart in a z-stack of 101 planes with 17 nm pixels, scanned in the mean projection over ± 6 px:

![Line scan through two 170 nm beads in the mean projection of a z-stack: the line with its averaging band, the profile in µm, and the controls](docs/linescan.png)

TIFF files (`msr_tiff.py`): every channel of every image series becomes a stack, like the detectors of an
`.msr`. Pixel size, z step, frame interval, per-frame times and channel names come from the OME-XML, the
ImageJ metadata (unit, spacing, finterval) or the resolution tags (only cm / mm / µm, a dpi value is not a
calibration). The exports of this tool come back with all ImSpector metadata and settings. Without any axis
information the pages are taken as Z slices, as ImageJ and Bio-Formats do. Tools ▸ Calibration makes them
time points and fills in a missing pixel size, z step or frame interval (until the file is closed; Save
stack writes it into an OME-TIFF). A calibrated ImageJ TIFF without a `spacing` entry has a z step of 1 unit,
as in ImageJ, which writes `spacing` only when it is not 1.

For an `.msr` whose recorded calibration is known to be wrong, Tools ▸ Calibration overrides the pixel size,
z step or frame interval. A stack with an axis ImSpector did not name (Q in the view, e.g. "Python Ax" of a z
scan a script drove) gets a row *'Python Ax' (36) is*: *unknown (Q)*, *Z slices* or *time points*. With
*Z slices* its recorded length (stored without a unit) is taken in µm from the first plane to the last, as for
any z axis, so 35 over 36 planes gives a 1 µm step; a z step typed there replaces it. *Apply to* chooses the
stacks: *this stack*, *the N channels of this scan* (same
size, recorded calibration and time; the default when there are several, so a 3D composite stays
consistent), *the N tiles of this mosaic* or *all N stacks of this file*. Only the values changed in the
dialog are overridden; a warning lists them and the stacks they apply to (a z step only reaches z-stacks)
before anything changes. The file is not changed: the values hold until it is closed, the tooltip and the
Info tab show the recorded ones, the 2D view keeps its zoom and frame, open line-scan windows and the 3D
view follow, saved TIFFs carry the new values and a note that they were set by hand, and `metadata.json`
marks the stack. Typing the recorded value back, or *Restore recorded*, ends the override. A mosaic keeps the
calibration its tiles recorded. A stack with an unnamed axis says so the first time it is selected (status bar),
its Q slider has an orange link *set Z or T…* to Tools ▸ Calibration with the explanation in its tooltip, and
the tooltip of the disabled 3D view button gives the reason. Uncompressed data are
memory-mapped, also when written page by page as cameras do; LZW / JPEG compressed TIFFs need
`pip install imagecodecs` (the apps have it). Export all stacks stays an `.msr` function, single TIFF stacks can
be saved again. Zeiss LSM files (`.lsm`) take their voxel sizes, frame interval, frame times and channel names
from the LSM metadata; MetaMorph `.stk` and BigTIFF `.btf` / `.tf8` / `.tf2` open as TIFFs.

### Other formats

`msr_formats/` reads other microscopy formats with their own Python packages, one adapter per format:

| Format | Files | Package | Notes |
|---|---|---|---|
| Zeiss CZI | `.czi` | czifile | scenes as image series; mosaics stitched at their stored positions (up to 1 GB per plane, larger ones keep a tile axis), pyramids at full resolution; JPEG XR and zstd through imagecodecs; a channel ZEN took only at the centre plane of a z-stack is marked |
| Leica | `.lif`, `.lof`, `.xlef`, `.xlif` | liffile | every image of a project a series; LIF / LOF memory-mapped; tile scans as a tile axis (not stitched) |
| Nikon ND2 | `.nd2` | nd2 | XY positions as series; frame times recorded per frame; colour cameras as R, G, B |
| Olympus FluoView | `.oib`, `.oif`, `.oir` | oiffile, oirfile | calibration from the instrument settings; the OIR reference image is its own series |
| Abberior OBF | `.obf`, Abberior `.msr` | obffile | every stack a series; tile scans as a tile axis; tested with a STEDYCON file |
| Imaris | `.ims` | h5py, hdf5plugin | full resolution level; channel names, colours and wavelengths; LZ4 compression of Imaris 10; Imaris 3 files (TIFF inside) open as TIFFs |
| DeltaVision | `.dv`, `.r3d` | mrc | wavelengths as channels; OMX raw SI files split into angle, z and phase axes (not reconstructed) |
| ICS | `.ics` (+ `.ids`) | own reader | ICS 1 and 2, gzip; Huygens files with y up as in Fiji |
| Becker & Hickl | `.sdt` | sdtfile | per detector an intensity image (sum over the TCSPC bins) and the TCSPC histogram (H axis); the first plane of a block decodes the whole block (seconds for large files) |

Every channel (and RGB sample) of every image series becomes a stack, as for TIFFs. Pixel size, z step (the
distance between planes), frame interval or per-frame times, channel names and wavelengths come from each
format's own metadata, converted to µm and s; the Info tab lists the objective and acquisition settings
(*Acquisition settings*) and how each value was found (*Metadata*), the Settings tab the series' metadata.
Values a file lacks can be set in Tools ▸ Calibration, as for TIFFs. Planes are read when shown, projected,
loaded into 3D or saved: memory-mapped for uncompressed LIF / LOF, OBF, DeltaVision and ICS data, otherwise read
plane by plane; compressed planes (CZI, ND2, OBF, IMS, gzip ICS) and CZI mosaics are decoded once and kept in a
temporary file while the file is open. Single stacks can be saved as OME-TIFF or ImageJ TIFF; Export all stays an `.msr`
function. These readers are not ports of Bio-Formats: the packages parse the formats (the planes of OBF and SDT files are
read by the adapters from the documented layout).

![Nine formats open at once (Imaris, Leica LIF, Zeiss CZI and LSM, Nikon ND2, Olympus OIR, DeltaVision, Abberior `.msr`, Becker & Hickl SDT): the three channels of an Imaris time series merged by Composite, and the Info tab with what the file recorded: channel, acquisition time, pixel size, frame times, objective, microscope and wavelengths](docs/formats_overview.png)

![A Zeiss LSM file with z and time, 2 channels × 21 planes × 19 time points: the 3D view follows the T slider and plays the recorded frame times (about 26 s apart). Both channels of this sample file hold the same data, hence the yellow](docs/formats_lsm_4d.gif)

![A Leica LIF z-stack of a neuron with 4 channels (DAPI, ALEXA 488, 546 and 647) in the 3D view with Composite; the series and channel names in the list come from the file](docs/formats_lif_neuron_3d.png)

![A Zeiss CZI z-stack with 3 channels (Cy5, Cy3 and FAM probes, FISH of a bacterial biofilm) in the 3D view](docs/formats_czi_biofilm_3d.png)

The sample files in these pictures are public data of others:

| File | Format | By | Source | License | Picture |
|---|---|---|---|---|---|
| `Convallaria_3C_3T_2x2grid_confocal.ims` | Imaris | Dave Mason | [OME sample images](https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/) | CC BY 4.0 | nine formats |
| `Project007.lif` | Leica LIF | Peter Zentis | [Zenodo 6606445](https://doi.org/10.5281/zenodo.6606445) | CC BY 4.0 | nine formats, neuron |
| `3Dexample.czi` | Zeiss CZI | Paulo J. B. Girão | [Zenodo 8321543](https://doi.org/10.5281/zenodo.8321543) | CC BY 4.0 | nine formats |
| `100217_OD122_001.nd2` | Nikon ND2 | Jonas Dorn | [OME sample images](https://downloads.openmicroscopy.org/images/ND2/jonas/) | CC BY 4.0 | nine formats |
| `DAPI-mCherry_3T_4Z_5Lambda-420-630-w10nm-s50nm.oir` | Olympus OIR | Nicolas Chiaruttini | [Zenodo 12773657](https://doi.org/10.5281/zenodo.12773657) | CC BY 4.0 | nine formats |
| `l_lower.dv` | DeltaVision | Dickerson et al. | [IDR idr0027](https://ftp.ebi.ac.uk/pub/databases/IDR/idr0027-dickerson-chromatin/) | CC BY 4.0 | nine formats |
| `2chZT.lsm` | Zeiss LSM | Zeiss | [samples.scif.io](https://samples.scif.io/) | CC0 | nine formats, LSM in 4D |
| `20261019tests_4d.msr` | Abberior Imspector `.msr` | test data of [msr-reader](https://github.com/hoerlteam/msr-reader) | GitHub | MIT | nine formats |
| `UFT138w1a_09_920_x63z180nm_500-550_575-610_p2.8_1min_2 ch.sdt` | Becker & Hickl SDT | Dikovskaya et al. | [BioImage Archive S-BIAD1305](https://www.ebi.ac.uk/biostudies/BioImages/studies/S-BIAD1305) | CC BY 4.0 | nine formats |
| `C3_T6h_Sample2.1_R1_pos6_21Zslices.czi` | Zeiss CZI | Faizan Ahmed Sadiq | [Zenodo 10659514](https://doi.org/10.5281/zenodo.10659514) | CC BY 4.0 | biofilm |

The readers were tested with about 60 files: 33 public files that cover each format's variants (CZI scenes,
mosaics and compressions, multi-position ND2 and legacy JPEG 2000 ND2, LIF tile scans and LOF / XLEF projects,
OIB / OIF / OIR, Abberior Imspector and Lightbox files, LSM in lambda mode, LZ4 IMS, DV / R3D, ICS 1 and 2,
SDT), public showcase files with z and time, and about 20 files of a lab's own microscopes (LIF, IMS, DV, SDT).

Export without GUI:

    python msr_mosaic.py file.msr --align        # each mosaic stitched (3D for z-stacks, linear blend) as OME-TIFF
    python msr_mosaic.py file.msr --info         # only list the mosaics and their tiles (with --align: overlaps)
    python msr_reader.py file.msr                # OME-TIFFs, frame times + metadata.json into file_tiff/
    python msr_reader.py folder --imagej         # every .msr in a folder, as ImageJ hyperstacks
    python msr_reader.py file.msr --timestamps   # only the frame times as text, one per line
    python msr_reader.py file.msr --info         # only list what is inside

From Python:

```python
from msr_reader import MSRFile

with MSRFile("file.msr") as msr:
    for s in msr.stacks:
        print(s.source, s.axes, s.shape, s.pixel_size)
        data = s.asarray()   # numpy memmap, nothing is loaded until you index it

import msr_mosaic as mm

with MSRFile("mosaic.msr") as msr:
    for m in mm.find_mosaics(msr):
        m.set_registration(m.register(mm.RegistrationOptions(source="volume")))  # stitch
        plane = m.stack.asarray()[10]   # fused plane 10 (linear blend)
        print(mm.report(m))
```

### Binning, gamma and orthogonal views

**Binning.** View ▸ Binning, or the *Binning* row of the Display tab, combines f × f pixels of the 2D view into
one (*off*, 2 × 2 … 16 × 16; Ctrl+B coarser, Ctrl+Shift+B finer): their *Mean* (the values of the stack, less
noise), *Sum* (counts add up; Min / Max and the histogram are scaled with it, so the image keeps its brightness)
or *Maximum*. It bins the frame as shown, after a projection, every channel alike, and live while playing (a
2048² frame takes 1–3 ms). Rows and columns that do not fill a bin are left out, as ImageJ's Image ▸ Transform ▸
Bin does. The image keeps its place and size on the screen: the crop rectangle, the measure rectangle, mosaic
tile outlines, PSF marks and the scale bar stay as they are. Under the cursor the status bar shows the pixels
of the bin (`x 120–121   y 64–65`), the binned value and the pixel of the stack under the cursor; the Binning row
shows the binned size and pixel size. Save view as PNG, Copy and Export video write the binned frame, with the
scale bar of the larger pixels (the PNG named e.g. `…_bin2.png`; a crop rectangle takes the bins whose centres lie
inside it); Save TIFF writes the stack as recorded, and
the PSF analysis and the measure rectangle measure the stack's own pixels. The binning is not kept between
sessions.

**Gamma.** *Gamma* next to Min / Max in the Display tab shows the range Min – Max as t^gamma (t from 0 to 1, as
the gamma of the 3D view): below 1 brightens dim parts next to bright ones, above 1 darkens them. The histogram
draws the curve. It changes the display, PNG, Copy and video (a PNG of one channel gets e.g. `_gamma0.5` in its
name), not the values; say so when you publish such an image.

![The Convallaria z-stack as the maximum of 10 planes around the Z slider, binned 4 × 4 (Mean) and shown with gamma 0.7: the projection list and its window, the Binning row with the binned size, Gamma with its curve in the histogram, and the status bar](docs/binning_2d.png)

**Orthogonal views.** View ▸ Orthogonal views (O) shows the XZ slice (the row through the crosshair, in every
plane) below the image and the YZ slice (the column through it) to its right, Z stretched by z step / pixel
size. A click in the image moves the crosshair; a click in a slice moves it there and the Z slider to that
plane. The slices follow the image's zoom and scroll, so a column of the stack lies directly under the same
column of the image, and they are made as the frame is: the same levels, LUT, gamma, composite channels,
binning (one bin thick) and running mean over T, but never projected over Z. A timelapse without Z gets XT and
YT instead, straight-line kymographs. Only the rows and columns needed are read, in the background; the corner
shows the position.

![Orthogonal views of the two-channel heart z-stack: the XZ slice below the image, the YZ slice to its right, and the crosshair where the click was](docs/ortho_2d.png)

### Measuring and FFT

**Measure rectangle.** The Measure tab (View ▸ Measure rectangle, M) has a rectangle of its own, apart from the
crop rectangle: move, resize and tilt it with *Edit in view* (handles as for the crop; one of the two is edited
at a time) or type its numbers; *Like the crop* puts it where the crop rectangle is. The table gives, per channel
(the ticked channels of a composite): Pixels, Area, Mean, SD (n − 1, as ImageJ), Min, Max, Sum and Saturated,
the pixels at the full scale of the data type (65535 for 16 bits; for planes and maximum / minimum projections).
Without the rectangle it is about the whole frame. The values are those of the frame as shown, projections and
running means included, but in the stack's own pixels (not binned); a pixel counts when its centre lies inside.
*Copy* puts the table on the clipboard as tab-separated text; the rectangle shows the mean in the view.

**Intensity over T or Z.** *Plot over T…* and *Plot over Z…* in the Measure tab (Tools ▸ Intensity over T / Z…,
Ctrl+Shift+I) plot the mean of the rectangle (or the frame) in every frame against the recorded time in s, or
in every plane against z in µm, one curve per channel, in a window of its own. It is computed in the background
(progress and *Cancel* for long stacks) and reads only the rectangle's rows and columns. It follows the
rectangle, the channels and the other sliders; a dashed line marks the current frame, and a click in the plot
moves the slider there. *ΔF/F0* plots (F − F0) / (F0 − background), with F0 the mean of the frames chosen and a
background value you type. *Copy* and *Save CSV…* write the traces (and ΔF/F0), with the file, the region and
the processing as comment lines.

![The Measure tab with a tilted measure rectangle on the heart z-stack: the statistics of both channels, and the mean of the rectangle in every plane plotted over z](docs/measure_2d.png)

**FFT.** Tools ▸ FFT (Ctrl+Shift+F) shows the power spectrum of the frame as shown, or of the crop rectangle, in
a window that follows the frame: log₁₀ of the power, zero frequency in the middle, the frame's mean subtracted
and a Hann window against the cross of the image edges (it can be switched off), padded to a square. Under the
cursor it gives the spatial frequency, the period (in nm below 1 µm, and in pixels) and the angle; the info line
says the size, the pixel size and what the frame is (binned, cropped, projected). Levels are automatic (1 –
99.99 %) or typed, with a lookup table of its own; *Save PNG…* writes the spectrum. While the view bins pixels,
*Unbinned pixels* shows the spectrum of the stack's own pixels with a dashed circle at the Nyquist frequency of
the bins: what lies outside it is lost by binning. A 2048² spectrum takes about 0.1 s and is computed in the
background, the newest frame first; frames larger than 4096 pixels use their centre 4096 × 4096.

![The FFT window for a plane of the Convallaria z-stack while the view bins 2 × 2: the spectrum of the unbinned pixels with the dashed Nyquist circle of the bins, and the readout under the cursor](docs/fft_2d.png)

**Copy and stamps.** File ▸ Copy view (Ctrl+C) puts the 2D frame on the clipboard as Save view as PNG writes it
(the 3D view while it is shown); in a list or table, such as the PSF results or the statistics, Ctrl+C copies its
own cells instead. With File ▸ Time / z stamp on PNG and Copy (on by default) these images carry the
frame's time or z position, as the video does, e.g. `t = 0.750–1.250 s   max Z` for a running mean over three
frames of a maximum projection.

## 3D view

View ▸ 3D view (key 3, or *3D view* in the toolbar) shows the current z-stack or 3D mosaic as a volume. Every
pixel of the view casts a ray through the stack on the graphics card (orthographic ray casting), a Python port
of the renderer of the Fiji plugin 3Dscript (see below). While Composite is on, the channels of the
composite are shown together; otherwise the stack the 2D view shows (see
[Several channels in 3D](#several-channels-in-3d)). The button stays on while 2D-only stacks are shown, and
the next z-stack opens in 3D again. Other axes such as time are chosen with the sliders below the view as in
2D. The Z slider is off, because all planes are shown.

### Several channels in 3D

> [!IMPORTANT]
> The 3D view shows what the 2D view shows. With Composite off, that is **only the channel selected in the
> list**, even when the file has more channels. To see several channels in 3D, switch **Composite** on: the
> toolbar button, View ▸ Composite or the key **C**, before or after switching to 3D, or *Show all N
> channels* in the 3D tab.

When the file has more channels of the same size, the 3D tab says how many are shown, and the status bar
says so when 3D is switched on:

![3D view with Composite off: only the selected channel is shown, and the 3D tab offers to show all channels](docs/3d_one_channel.png)

With Composite on, each channel of the composite becomes a channel of the volume, with its composite colour
and its 2D Min / Max to start with. All channels of the same size are in it at first. The arrow ▾ next to
*Composite*, View ▸ Composite channels or *Choose channels* in the 3D tab tick which ones are merged; the
volume reloads with them. *Selected channel only* switches Composite off again. The tick box in front of each
channel row of the 3D tab hides a channel in 3D without loading the volume again (2D is not affected).

![3D view with Composite on: the channel menu of the Composite button and the channel rows of the 3D tab](docs/3d_composite.png)

Mouse and keys in the view:

- drag: rotate (the front of the volume follows the mouse; with Alt or Ctrl about one axis only)
- Shift+drag or middle-button drag: move
- wheel: zoom about the cursor (wheel up zooms in, as in 2D); + / −: zoom
- arrow keys: rotate by 5° (Shift: 1°); R or Home: the oblique 3D view; F: fit; B: scale bar

The *3D* tab next to *Display*:

- **Resolution** (at the top): the resolution on the graphics card, Auto, Full, ½ or ¼. *Auto (3 × 3 × 1)*
  names the binning Auto chose for this stack. While the volume is shown binned, an orange line says so and
  why (Auto's limit of 64 M voxels per channel, the memory limit or the texture size of the graphics card), and
  *Full resolution* loads as many voxels as the texture size and the memory limit allow.
- **Memory limit** (below Resolution): how much of the graphics card a volume may take (it matters at
  Resolution *Full*, ½ and ¼; Resolution *Auto* stays at 64 M voxels per channel). *Auto (8.6 GB)* follows the
  free memory, so a volume need not be swapped out and the view should not lag; a size from the list (1 GB to
  64 GB, or *Other…*) is used as it is (above Auto's size the 3D tab warns). Kept between sessions.
- **Channels**: visibility and colour per channel: a colour, or one of the lookup tables Fire, Viridis, HiLo
  and Inverted. A channel starts with its colour in 2D (composite colour or LUT) and its 2D Min / Max. Click a
  channel to edit its contrast. Below the channels, when the file has more channels of this size: how many
  are shown, *Show all N channels* / *Selected channel only* and *Choose channels*.
- **Contrast**: the channel being edited (the list at the top of the group, or click its row above), and the
  histogram of the whole volume with the transfer function, on the same axis as the 2D histogram. Drag the
  yellow lines to set Min / Max, or drag between them to move the window. Below Min a voxel is black and
  transparent; towards Max it gets its full colour and becomes opaque. Gamma (brightness curve), Weight,
  Opacity γ (how fast the opacity rises between Min and Max; 2 as 3Dscript starts), and the buttons Auto
  (0.1–99.9 % of the volume), Full, 2D (the Min / Max of the 2D view and gamma 1) and Reset; Shift+click
  on Auto or 2D does all channels. *Follow 2D* keeps Min / Max of every channel equal to its 2D levels, both
  ways: a change in the Display tab moves the 3D window, a change here moves the 2D levels.
- **Lighting**: *Light* shades the volume (all channels), the material (*Object*, *Diffuse*, *Specular* light
  and *Shininess*), where the light comes from (drag the spot on the ball, or type the azimuth and elevation),
  whether it stays fixed to the view or turns with the sample, and *Shadows* with their strength
  ([below](#lighting-and-shadows)).
- **Rendering**: algorithm, sampling (samples per voxel along each ray: Fast, Normal, Fine), *While moving*
  (below), background colour, bounding box, scale bar and axes; the position and length of the scale bar.
- **View**: the presets 3D (oblique, from above the front), XY (as the 2D view), XZ, YZ and Fit; the rotation
  angles (3Dscript's Euler angles), the zoom and the *Z scale* (below).
- **Crop**: the crop box, its numbers and *Undo*, *No tilt*, *Face the view*, *Reset* ([below](#crop-box)).
- **Volume**: *Save PNG…* (also File ▸ Save view as PNG) and *Copy image* render the view at full quality
  with its overlays; *Animate…* opens the [animation](#animations) window; *360° video…* writes one turn of
  the view ([below](#360-video)).

With the same Min / Max, *Maximum intensity* on a black background looks like the 2D view (in the XY view it
is the maximum projection). The transparency modes look darker: dim voxels are also more transparent
(Opacity γ), and thin structures let the background through.

**While moving**: *Fast* (the default) draws coarser while the view turns, zooms or the contrast changes, then
once at full quality; on large volumes the z planes can show as stripes for that moment. *Smooth* draws at
half resolution without stripes, *Full quality* always at full quality (slower on large volumes). Saved
images and animations are always drawn at full quality. The choice is kept for the next start.

**Scale bar**: the positions are 3Dscript's. *view – lower left* (the default) and the other *view* corners
draw a bar in the plane of the screen; it is exact for lengths parallel to the screen, not along an axis that
is turned out of it (in an edge-on view the depth is not on the screen). The *object* positions draw bars
along the x, y and z edges of the box from that corner, all of the same true length, so they stay right in
any rotation. *Length* Auto picks a round length that follows the zoom.

**Z scale**: stretches the volume in z for display (× 2 shows it twice as deep), without loading it again,
for stacks whose z step is unknown or wrong, or to see thin stacks better. The box, scale bars and axes say
so ("z ×2"); it is kept per file until the file is closed. When the file has no z step, the field is orange
and the z step is taken equal to the pixel size; to show the true depth, set the factor to the true z step
divided by the pixel size, or set the z step in Tools ▸ Calibration.

**Flip upward scans** (under Z scale): ImSpector counts z downward (z > 0: the objective, and so the focal
plane, moves down). A stack with a negative z length was scanned upward, so its first plane is the deepest;
the Info tab says so in *Z scan* (e.g. "xyz-Table Z, 0 → -555 µm (scanned upward), 556 planes"). Shown as
recorded, such a stack is the mirror image in z of the same sample scanned downward. Ticked, the 3D view
shows the planes of upward scans in reverse order, the first plane on top, so both look the same (the volume
loads again). It is off at first and kept between sessions; it changes nothing for stacks scanned downward,
the 2D view or exports, which keep the recorded order.

Rendering algorithms, as in 3Dscript:

- **Independent transparency**: every channel is composited front to back with its own opacity, so a channel
  in front does not hide another channel behind it.
- **Combined transparency**: the opacities of all channels add up along the ray, so the first structure in
  front hides what lies behind it, whatever its channel.
- **Maximum intensity**: the brightest value along each ray. The XY view is the same as a maximum projection
  of the stack.
- **Minimum intensity** and **Mean intensity** (not in 3Dscript): the darkest value along each ray, which
  shows dark structures inside bright tissue, and the mean along the ray (an X-ray-like look). In the XY view
  they are the minimum and the mean projection of the stack. Only the part of a ray inside the volume (and the
  crop box) counts.

The volume is read in the background (progress and Cancel in the 3D tab). After Cancel, or when it could not
be loaded, the view stays empty (it does not show the previous stack instead) and *Reload* in the 3D tab tries
again; only a change of the resolution keeps the volume shown, at its resolution. With resolution *Auto*, a
channel larger than 64 M voxels is averaged down in x and y (in z where its step is finer than the x/y voxels,
or where the texture size requires it). *Full* keeps every voxel, up to the memory limit: one larger than the
limit is averaged further in x and y (the 3D tab says "capped" and names the limit). A channel wider or deeper
than the largest 3D texture of the graphics card (16384 voxels per side on the NVIDIA card tested, 2048 on every
Mac, Intel ones too, and with software OpenGL) is split into bricks of at most that size, which neighbour
bricks overlap by one voxel so the view shows no seams, all in one texture per channel (like a texture atlas):
a 2900 × 2900 × 100 stack, which v0.8.1 averaged down to 1450 × 1450 on a Mac, is shown with every voxel as
4 bricks when the memory limit allows it (about 2.2 GB; *Auto* on a 16 GB Mac, about 2 GB, still averages it,
now for memory). Bricks cost little time (an M1 Pro draws a 2047 × 2047 × 128 volume, forced into 4 bricks, at
75 ms per 1024 × 1024 frame, against 72 ms in one texture) and no extra texture units (each channel still takes
one for its data, so lighting and shadows work as before); the 2900 × 2900 × 100 stack takes 70 ms per frame,
about 3.5 times as long as at 1450 × 1450, for 4 times the voxels. Only a channel of roughly 14 to 17 GB of 16-bit
data or more (a single texture holds at most 2048³ voxels on a Mac) is still averaged down for its size (the
orange line names the 3D texture size).
½ and ¼ are faster on large stacks. A change between modes that give the same binning does not load the volume
again. When 3D is switched off, a volume of up to 1 GiB stays loaded, so it is back at once; a larger one is
released.

The memory limit counts the volume's textures on the graphics card, 1 or 2 bytes per voxel for unsigned 8- or
16-bit data and 4 bytes (32-bit float) for anything else, plus half a byte per voxel for the lighting textures;
for bricks, the voxels they share with their neighbours too (0.1–0.3 % more for stacks of a few thousand voxels
per side). *Auto* takes 85 % of the
free graphics memory that the driver reports (NVIDIA and AMD), but at most 70 % of the free RAM, since the
volume keeps a copy there (on Windows also at most 70 % of half the free commit charge: the graphics driver
reserves as much memory again for each texture). Where the graphics use the RAM (Apple Silicon, integrated
graphics, also AMD's) the texture is in the RAM too: 70 % of half the free RAM. Where the free graphics memory
cannot be read: 2 GB (less with little free RAM); software OpenGL (`MSR_VIEWER_SOFTWARE_GL=1`): 0.5 GB. The
volume shown counts as free, since the next one replaces it; before another volume is loaded (other channels,
another time point; not a change of resolution), the one shown is dropped first if both would not fit in the
free RAM together. Auto measures for each set of
channels, and again when *Auto* is chosen, after *Reload* and after a volume was released; not while you work
(the free memory moves all the time, and a volume is not loaded again for that). During an animation over the
time points of a time-lapse, the interactive volume and one time point are in memory at a time; a time point
that does not fit in the free RAM is not loaded (the status bar says why): the preview shows the interactive
volume in its place, and a video or frame export stops. Up to v0.8.0 the limit was fixed at 512 M voxels per
channel and 1 G in all (2 GiB of 16-bit data); OpenGL itself has no such limit: on an RTX 5070 single 3D
textures of up to 8 GiB, and several with 10 GiB in all, read back correctly, every voxel checked through
checksums (`tools/gl_texture_check.py` checks one), and a 5.4 GB stack turns smoothly at full resolution (GPU
time 8–9 ms per frame while dragging, 16–23 ms with lighting). On a Mac (M1 Pro, 16 GB) single textures of 1 to
5 GiB, also past 4 GiB, and two of 2 GiB together read back correctly; a texture takes its own size in the RAM,
no more. At Auto the Mac did not swap in the test; a fixed 4 GB loaded a 2.5 GB stack at full resolution
(about 28 ms per frame while dragging with *Fast*, 100–120 ms for a full-quality frame), with the memory
pressure at "warn" and about 1 GB swapped out.

Not in this version yet: drawing the opacity curve freely (it follows Min / Max with Opacity γ) and
perspective projection.

### Crop box

*Crop box* (3D tab, Crop) renders only what lies inside a box, which you move, resize and tilt. *Edit in view*
shows a round handle in the middle of each face, coloured by the axis of the box (x red, y green, z blue, as
the axes of the view):

- drag a handle: move that face; the opposite face stays
- drag inside the box: tilt it about its centre, for oblique cuts (it starts only after the mouse has moved
  3 pixels, so a click does not tilt the box)
- Shift-drag inside the box: move it
- drag outside the box: turn the view as usual (Shift: move it)

So that a box is not tilted by accident, the view shows what the mouse is on: the handle under it grows, gets
a white ring and its name (e.g. *+x*), the box is tinted while the mouse is inside it, and a line at the top
of the view says what a drag does there (while dragging: the size, the centre or the tilt). The cursor changes
too.

The Crop group shows the box as numbers: its centre (0 = the centre of the volume) and size in µm, and its
tilt about x, y and z in degrees; type a value to set it. *Undo* (Ctrl+Z in the view) goes back to the box
before each change, up to 100 steps. *No tilt* removes the tilt (centre and size stay), *Face the view* turns
the box so its front face is parallel to the screen (drag that face's handle to slice perpendicular to the
view), *Reset* is the whole volume; Esc ends editing. Unticking *Crop box* keeps the box for the next time.

The box costs nothing to change: each ray is cut to the box while it is cast on the graphics card, so the
volume is not loaded again and the view follows the mouse, on Windows and macOS alike. With *Shadows* on the
shadows are computed again after each change, and what the box cuts away casts none. Saved images, *Copy
image*, animations and 360° videos are cut to the box (without its outline and handles); an animation follows
the box also when it is changed during a preview. The box follows *Z scale* and starts over on the whole
volume when a stack of another size is shown. The crop and clip values of animation scripts and the
crop box apply together.

![The heart z-stack cut by a tilted crop box in edit mode: the handle under the mouse with its ring and name, the hint line, and the Crop group with its numbers](docs/3d_crop.png)

### 360° video

*360° video…* (3D tab, Volume; also View ▸ 360° video of the 3D view…) turns the view once and writes it as a
video, without a script and without the animation window. It starts from the view as it is, with its
contrast, lighting, shadows, crop box, background and overlays; the view itself does not move while the
video is written. It turns about the centre of the crop box, if one is on, so a cropped region stays in the
picture; otherwise about the centre of the volume. The dialog:

- **Axis**: X (horizontal), Y (vertical, the default) or Z (towards you), axes of the screen
- **Direction**: +360° or −360°; next to it, what the front does (e.g. "the front turns to the left")
- **Frames** and **fps**: 360 frames at 30 fps by default, one degree per frame and 12 s (PNG images and TIFF
  have no frame rate: there, fps is the speed of the preview)
- **Size**: the view's aspect is kept unless unticked; *View size* takes the size of the view
- **Format** and **file**: MP4, PNG images or a TIFF stack, as the animation window's Render

**Preview** plays the turn in the 3D view first, at the speed of the video (12 s by default). It is drawn as
the view is drawn while you turn it (*While moving* in the 3D tab), so a large volume may look coarser and
frames the view cannot draw in time are left out; the video has every frame at full quality. Shadows are
computed for every frame, as in the video. Another axis, direction or number of frames starts the turn again,
another fps changes its speed; while it plays, Enter in a box applies the value instead of starting Render.
When the turn is over, and on *Stop preview*, Render or Cancel, the view is back as it was. A dialog that
covers the 3D view moves aside on the first preview.

The choices are kept for the next time. A progress window shows the frames, with Cancel. A file name without
a folder goes into the folder of the last video; PNG images of an earlier video with the same name are deleted
first, after asking, so no old frames stay among the new ones.

![The 360° video dialog](docs/turntable_dialog.png)

### Lighting and shadows

*Light* (3D tab, Lighting) shades the volume by the direction of its intensity gradients, as 3Dscript does:
parts that face the light get brighter, parts that face away keep only the *object light* (the share of the
unlit colour); *specular* light adds highlights, *shininess* makes them smaller. A channel that still has
3Dscript's start values (1, 0, 0), which show nothing, gets object 0.4, diffuse 0.8, specular 0.3 and
shininess 12 when Light is switched on (or the material of the other channels); channels new to the 3D view,
e.g. added with Composite, are lit too. The first time, the normals of each channel are computed in the
background ("Computing the lighting…" in the 3D tab); saved images and videos always wait for them.

![The liver stack unlit, lit, and lit with shadows, and the Lighting group of the 3D tab with the light ball](docs/3d_lighting.png)

Unlike in 3Dscript, the light can come from any direction. At first it comes from the upper left front, as
in 3Dscript; drag the bright spot on the ball, or type the *azimuth* (around the screen: 0° from the right,
90° from above) and the *elevation* (90° from the front, negative from behind). *Fixed to the view* (the
default) keeps the light where it is on the screen while the sample turns, so light and shadows move over
the sample; *Turns with the sample* keeps them on the sample.

![The liver stack turning once with the light fixed to the view: the lit side stays at the upper left, the shadows move over the nuclei](docs/3d_lighting_turn.gif)

*Shadows*: what lies between a point and the light blocks the light, as far as it is opaque and drawn: what
the crop or front/back clipping cuts away casts no shadow. The shadows are computed on the graphics card from
the same opacity as the picture (a shadow volume at half the resolution of the data, at most 128 cells per
side), again for every frame of an animation and while the sample turns with the light fixed to the view;
where one pass takes longer than 30 ms (slow or software graphics) the shadows follow when the turn stops.
*Strength* weakens them. In dense, semi-transparent tissue a light from the front (a high elevation) works
best, as tissue between the light and a point shadows it; a steeper opacity (Opacity γ) gives crisper
surfaces and shadows. Lighting is not drawn with *Maximum*, *Minimum* or *Mean intensity*, which have no depth. With 16 texture
units (OpenGL on macOS), 8 channels cannot all be lit at once; the 3D tab says how many are.

Known limits: shadows are looked up a little away from a surface (1.5 times the depth of a cell of the
shadow volume along the surface's normal, so about 2 cells on oblique surfaces), so structures closer
together than that do not shadow each other. With *Shadows* on, translucent tissue also gets darker where
nothing blocks the light (by 10 to 40 % with a low opacity), from the light absorbed inside it; a steeper
opacity reduces that. The lighting normals of planes wider than about 2900 pixels need a few times the
memory of the channel while they are computed.

Lighting and shadows are drawn in saved images, animations and videos too. Scripts switch lighting per
channel (`change channel 1 lighting to on`) and set the material (`change channel 1 light to (0.4, 0.8, 0.3,
12)`), as in 3Dscript; the direction of the light and the shadows come from the 3D tab.

### Animations

View ▸ 3D animation… (or *Animate…* in the 3D tab) opens an editor for animation scripts in the language of
the Fiji plugin 3Dscript (Schmid et al., 2019): plain sentences that say what happens at which frame. The same
scripts run in both. A script plays on the 3D view of the main window: the stack (or the Composite channels)
it shows, starting from its contrast, colours and settings.

![A 3D animation of the two-channel heart z-stack: one turn about the stack's own axis, a zoom, then channel 2 fades out](docs/3d_animation.gif)

The animation above is this script, on the two-channel heart z-stack with Composite on, rendered with
*Render video…*:

```
From frame 0 to frame 90 rotate by 360 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
From frame 90 to frame 105 zoom by a factor of 1.3 ease
From frame 105 to frame 125 change channel 2 weight to 0
```

The first line turns the stack about its own z axis, like a turntable. The second tilts the whole view
towards you at frame 0 and keeps the tilt, because each line acts on the result of the lines above it (see
[Transformations](#transformations)). Then the view zooms in and channel 2 fades out.

#### Working with the editor

1. **Write** the script, or start from **Examples** (3Dscript's examples), **Key frame** (motions between
   views you set in the 3D tab, [below](#key-frames-from-view-to-view)) or **Record** (it inserts the 3D
   tab's current view, contrast or cropping as script lines). Errors are underlined while you type, and the
   line under the editor says what is expected ("In line 2: Expected 'degrees'"). Help (F1) lists every
   keyword; File ▸ Open / Save keep scripts as text files.
2. **Preview** (Run ▸ Preview, Ctrl+R) plays the script in the 3D view at full quality; the frame slider
   scrubs through it. Stop (or the end) gives the 3D view back its own camera, contrast and settings, unless
   *Keep last frame* is ticked.
3. **Render video…** writes MP4 (needs ffmpeg, as the video export), numbered PNG files or a TIFF stack, at any
   size and frame rate, always at full quality and without the stripes of the moving view. Your view comes
   back afterwards.

#### Key frames: from view to view

To animate from one view to the next without typing numbers, set the views in the 3D tab and record them as
key frames. Open View ▸ 3D animation… and start an empty script (File ▸ New), then:

1. Turn the 3D view in the main window to a position: drag to rotate, Shift+drag to move, wheel to zoom.
2. Click **Key frame** in the toolbar of the animation window (or Record ▸ Key frame), or press Ctrl+Shift+K,
   which also works in the main window. The first click writes this view as the view at frame 0; each further
   click adds a motion from the view the script ends with to the view now, over the next 100 frames.
3. The motion's end frame is selected: type another number to make the motion faster or slower.
4. Repeat 1 and 2 for each further position, then **Preview** plays the motions in the 3D view.

![How to record key frames: turn the 3D view in the main window, click Key frame in the animation window, type another end frame for another speed, then Preview](docs/animation_keyframe_steps.png)

For example, three views of the heart z-stack, recorded this way:

![Three views of the heart z-stack recorded as key frames, and the script Key frame wrote for them](docs/animation_keyframes.png)

The first two key frames above wrote these lines:

```
// Key frame: the view at the start
At frame 0:
- reset transformation
- rotate by -117.5 degrees vertically
- rotate by 21.47 degrees around (0, 0, 1)
- rotate by -13.12 degrees horizontally
- zoom by a factor of 1.0936

// Key frame: motion to the next view
From frame 0 to frame 100:
- rotate by 115 degrees around (0.2414, 0.9656, 0.0966)
- zoom by a factor of 1.6
- translate by (30.578, -15.289, 0)
```

Each motion is one smooth movement of the view, the direct way: a single turn about a fixed axis by the
smaller angle, while zoom and position change evenly. A turn of more than 180 degrees therefore needs a key
frame in between (or edit the degrees: `rotate by 360 degrees horizontally` is a full turn). When the view was
moved sideways at the start of a motion, two `At frame … translate by …` lines around it take that shift out
for the turn and put it back afterwards, so the volume turns where it is on the screen instead of swinging
round. Key frame always continues from the view at the script's last frame, so it also extends a script you
wrote yourself; `ease-in-out` at the end of a motion's lines starts and ends it gently.

#### Autocompletion and Auto-insert

![The animation editor: with Auto-insert off (the default) the completion list opens while a word is typed and Enter, Tab or a click inserts the selected offer; with Auto-insert on, typing F gives "From frame <frame>"](docs/animation_autoinsert.png)

The editor offers what may come next at the caret, with the current value and the range of a property.

- **Auto-insert off (the default), keys as in VS Code:** the list opens while you type a word, and Ctrl+Space
  (or Ctrl+K) opens it anywhere, e.g. after a blank to see what can follow. Up / Down choose, **Enter or Tab
  inserts** the selected offer, and so does a **click** on an offer; Esc closes the list. The list closes when
  the word ends, so Enter after a blank or after a word you typed in full is a line break; nothing is ever
  inserted unless you press Enter or Tab or click an offer.
- **Auto-insert on** (the *Auto-insert* button in the toolbar, or Edit ▸ Auto-insert; the choice is kept):
  completion as in 3Dscript. The list also opens after a blank or Enter, a single fitting offer is inserted
  at once and the next one follows, so typing `F` gives `From frame <frame>` with `<frame>` selected: type the
  number over it.
- In both modes Tab and Shift+Tab move between the `<…>` fields of an inserted template.

#### How a script works

A script describes the frames 0 … N of a movie, N being the largest end frame (N + 1 frames). Each line is one
action, at one frame (`At frame 10 …`) or spread over a range (`From frame 0 to frame 100 …`). A line ending
with `:` is a header: each `- ` line below it is an action over the header's frames. Transformations (rotate,
translate, zoom) are relative: each line adds its own movement, from nothing at its first frame to the full
amount at its last, and keeps it afterwards; the lines act one after the other, in screen space. A `change` sets
a property to a value (absolute): it goes from the value the property has at the line's first frame to the
target and stays there; when two lines set the same property at a frame, the line further down wins. Frame 0
starts from the XY view at zoom 1 (the data just fits the output) and from the 3D tab's current contrast,
colours and settings; to start from the 3D tab's current view instead, Record ▸ Transformation writes it as
script lines (in a script that does not move the view yet, Key frame writes it as the view at frame 0, see
[Key frames](#key-frames-from-view-to-view)). A transition at the end of a line (`ease-in-out`, …) shapes its
speed, `//` starts a comment, and a name in place of a number calls a [macro](#macros).

```
// turn once, then zoom in and fade channel 2 out
From frame 0 to frame 100 rotate by 360 degrees horizontally ease-in-out
From frame 100 to frame 150:
- zoom by a factor of 2
- change channel 2 weight to 0
```

#### Frames and structure

| Syntax | Example | Meaning |
|---|---|---|
| `At frame <frame> <action>` | `At frame 0 zoom by a factor of 0.8` | the action happens at that frame and holds afterwards |
| `From frame <frame> to frame <frame> <action>` | `From frame 0 to frame 100 rotate by 360 degrees horizontally` | the action runs from the first to the second frame |
| `<frames>:` and `- <action>` lines | `From frame 100 to frame 150:`<br>`- zoom by a factor of 2`<br>`- change channel 2 weight to 0` | each `- ` line below a header runs over the header's frames |
| `<action> <transition>` | `From frame 0 to frame 50 rotate by 90 degrees vertically ease-in` | the speed curve of this line (default `linear`) |
| `// <comment>` | `At frame 0 reset transformation // the XY view` | the rest of the line is ignored |

Frame numbers are whole numbers up to 100000; a transformation may start before frame 0 (it is then partly done
at frame 0), a `change` may not.

| Transition | Example | Speed |
|---|---|---|
| `linear` | `From frame 0 to frame 100 rotate by 360 degrees horizontally linear` | constant (also without a transition) |
| `ease-in` | `From frame 0 to frame 100 zoom by a factor of 2 ease-in` | starts slowly |
| `ease-out` | `From frame 0 to frame 100 translate horizontally by 100 ease-out` | ends slowly |
| `ease-in-out` | `From frame 0 to frame 100 change channel 1 max intensity to 2000 ease-in-out` | starts and ends slowly |
| `ease` | `From frame 0 to frame 100 rotate by 90 degrees vertically ease` | starts fast, ends slowly |

The transitions are the cubic Bézier timing curves of CSS.

#### Transformations

| Syntax | Example | Meaning |
|---|---|---|
| `rotate by <degrees> degrees horizontally` | `From frame 0 to frame 100 rotate by 360 degrees horizontally` | about the vertical screen axis |
| `rotate by <degrees> degrees vertically` | `At frame 0 rotate by -30 degrees vertically` | about the horizontal screen axis |
| `rotate by <degrees> degrees around (<vx>, <vy>, <vz>)` | `At frame 0 rotate by 45 degrees around (0, 0, 1)` | about any axis: x right, y down, z into the screen |
| `translate horizontally by <dx>` | `From frame 0 to frame 50 translate horizontally by 100` | µm to the right (negative: left) |
| `translate vertically by <dy>` | `From frame 0 to frame 50 translate vertically by -50` | µm down (negative: up) |
| `translate by (<dx>, <dy>, <dz>)` | `From frame 0 to frame 50 translate by (100, -50, 0)` | µm along the screen axes (dz has no visible effect) |
| `zoom by a factor of <zoom>` | `From frame 0 to frame 50 zoom by a factor of 2` | about the centre of the view (1 = unchanged) |
| `reset transformation` | `At frame 200 reset transformation` | from this frame on, drops the transformations of the lines above it |

Rotations and zooms are about the centre of the view (where the volume centre is at frame 0); translations are
in µm at zoom 1. Each line acts on the result of the lines above it, in screen space: a rotation about the
object's own axis goes first, above the others, and a rotation or zoom below a translation also turns or scales
that shift, so a translation that moves the finished view goes last.

#### Channel properties

`change channel <N> <property> to <value>` changes channel N (1, 2, …), `change all channels' <property> to <value>`
every channel.

| Property | Value | Example | Meaning |
|---|---|---|---|
| `min intensity` | `<min>` | `change channel 1 min intensity to 100` | display Min (data value) |
| `max intensity` | `<max>` | `change channel 1 max intensity to 3000` | display Max (data value) |
| `intensity gamma` | `<gamma>` | `change channel 1 intensity gamma to 0.8` | gamma of the colour curve (1 = linear) |
| `intensity` | `(<min>, <max>, <gamma>)` | `change channel 2 intensity to (50, 1500, 1)` | the three above at once |
| `min alpha` | `<min>` | `change channel 1 min alpha to 200` | below it fully transparent |
| `max alpha` | `<max>` | `change channel 1 max alpha to 3000` | above it fully opaque |
| `alpha gamma` | `<gamma>` | `change channel 1 alpha gamma to 2` | Opacity γ: how fast the opacity rises |
| `alpha` | `(<min>, <max>, <gamma>)` | `change all channels' alpha to (100, 2000, 2)` | the three above at once |
| `color` | `(<red>, <green>, <blue>)` or a colour name | `change channel 2 color to magenta`<br>`change channel 1 color to (255, 128, 0)` | 0 … 255, shown while `lookup table` is `fixed channel color` |
| `lookup table` | `<LUT mode>`, `fixed channel color`, `image lookup table` | `change channel 1 lookup table to fixed channel color` | the colour above, or the lookup table the channel has in the 3D tab (Fire, Viridis, …; a channel without one keeps its colour) |
| `weight` | `<weight>` | `change channel 2 weight to 0` | 0 hides the channel, 1 = full |
| `bounding box min x` | `<x>` | `change all channels' bounding box min x to 256` | crop: first voxel column (0 = all) |
| `bounding box max x` | `<x>` | `change all channels' bounding box max x to 768` | crop: end voxel column (width = all) |
| `bounding box min y` | `<y>` | `change all channels' bounding box min y to 256` | crop: first voxel row (0 = all) |
| `bounding box max y` | `<y>` | `change all channels' bounding box max y to 768` | crop: end voxel row (height = all) |
| `bounding box min z` | `<z>` | `change all channels' bounding box min z to 5` | crop: first plane (0 = all) |
| `bounding box max z` | `<z>` | `change all channels' bounding box max z to 30` | crop: end plane (depth = all) |
| `bounding box x` | `(<xmin>, <xmax>)` | `change all channels' bounding box x to (256, 768)` | crop in x, both ends |
| `bounding box y` | `(<ymin>, <ymax>)` | `change channel 1 bounding box y to (0, 512)` | crop in y, both ends |
| `bounding box z` | `(<zmin>, <zmax>)` | `change channel 2 bounding box z to (0, 19)` | crop in z, both ends |
| `front clipping` | `<front>` | `change all channels' front clipping to 0` | cuts off what lies in front of this depth |
| `back clipping` | `<back>` | `change all channels' back clipping to 10` | cuts off what lies behind this depth |
| `front/back clipping` | `(<front>, <back>)` | `change all channels' front/back clipping to (-5, 5)` | both: a slab |
| `lighting` | `<on/off>`, `on`, `off` | `change channel 1 lighting to on` | lighting on or off; in between blends ([lighting](#lighting-and-shadows)) |
| `object light` | `<weight>` | `change channel 1 object light to 0.4` | the share of the unlit colour |
| `diffuse light` | `<weight>` | `change channel 1 diffuse light to 0.8` | light on parts that face the light |
| `specular light` | `<weight>` | `change channel 1 specular light to 0.3` | highlights |
| `shininess` | `<shininess>` | `change channel 1 shininess to 12` | smaller highlights the higher it is |
| `light` | `(<object>, <diffuse>, <specular>, <shininess>)` | `change channel 1 light to (0.4, 0.8, 0.3, 12)` | the four above at once |

Bounding boxes are in voxels of the original data (before binning). Front/back clipping is a depth along the view
ray from the volume centre, in about voxels, negative towards the viewer; ± half the diagonal of the stack
(≈ 724 for 1024 × 1024 × 38 voxels) cuts nothing. Lighting is drawn as in 3Dscript (not with maximum
intensity); where the light comes from and the shadows are set in the 3D tab ([Lighting and shadows](#lighting-and-shadows)).
As in the 3D tab, a channel's opacity range follows its intensity Min/Max until a line sets `min alpha`,
`max alpha` or `alpha` for that channel (or for all channels); then the two are separate for the whole movie, and
the opacity range starts from the 3D tab's Min/Max.

#### Global properties

`change <property> to <value>`

| Property | Value | Example | Meaning |
|---|---|---|---|
| `background color` | `(<red>, <green>, <blue>)` or a colour name | `change background color to white` | 0 … 255 |
| `timepoint` | `<timepoint>` | `From frame 0 to frame 100 change timepoint to 10` | time point (1 = first, rounded, at most the last), loaded when it changes |
| `rendering algorithm` | `<algorithm>`, `independent transparency`, `combined transparency`, `maximum intensity`, `minimum intensity`, `mean intensity` | `change rendering algorithm to maximum intensity` | as in the 3D tab; the last two are not in 3Dscript |
| `scalebar visibility` | `<on/off>`, `on`, `off` | `change scalebar visibility to off` | show the scale bar |
| `scalebar length` | `<length>` | `change scalebar length to 50` | µm (0 = automatic) |
| `scalebar color` | `(<red>, <green>, <blue>)` or a colour name | `change scalebar color to yellow` | 0 … 255 |
| `scalebar width` | `<width>` | `change scalebar width to 3` | line width (pixels) |
| `scalebar position` | `<position>` or a position name | `change scalebar position to view - lower right` | 0 … 11 or a name (below) |
| `scalebar offset` | `<offset>` | `change scalebar offset to 20` | distance from the corner (pixels) |
| `bounding box visibility` | `<on/off>`, `on`, `off` | `change bounding box visibility to on` | show the box |
| `bounding box color` | `(<red>, <green>, <blue>)` or a colour name | `change bounding box color to (128, 128, 128)` | 0 … 255 |
| `bounding box width` | `<width>` | `change bounding box width to 2` | line width (pixels) |

#### Named values

| Names | Used by |
|---|---|
| `red` = (255, 0, 0), `green` = (0, 255, 0), `blue` = (0, 0, 255), `cyan` = (0, 255, 255), `magenta` = (255, 0, 255), `yellow` = (255, 255, 0), `white` = (255, 255, 255) | `color`, `background color`, `scalebar color`, `bounding box color` |
| `off` = 0, `on` = 1 | `lighting`, `scalebar visibility`, `bounding box visibility` |
| `fixed channel color` = 0, `image lookup table` = 1 | `lookup table` |
| `independent transparency` = 0, `combined transparency` = 1, `maximum intensity` = -1, `minimum intensity` = -2, `mean intensity` = -3 | `rendering algorithm` |

| `scalebar position` | lower left | lower right | upper left | upper right |
|---|---|---|---|---|
| `object - … front` | 0 | 1 | 2 | 3 |
| `object - … back` | 4 | 5 | 6 | 7 |
| `view - …` | 8 | 9 | 10 | 11 |

*object* positions draw bars along the box edges from that corner, *view* positions a bar in the screen plane.

#### Macros

A name in place of a number of an action (not a frame or channel number) is a macro: a function of the frame
`t` in a `script` block, in ImageJ macro syntax. Within the line's range it gives the value for each frame (no
interpolation; transitions are ignored), after the range its last value stays (a transformation also takes its
first value before the range). Values are rounded to 5 decimals, as in 3Dscript.

```
From frame 0 to frame 180 zoom by a factor of zoomf
From frame 0 to frame 180 change channel 2 weight to blink

script
function zoomf(t) {
    return 0.6 + 0.3 * abs(sin(2 * PI * t / 180));
}
function blink(t) {
    if (t % 40 < 20) return 1;
    return 0;
}
```

`script` alone on a line starts a block of one or more functions; a script can have several blocks. The function
a line names takes exactly one parameter (the frame); helper functions can take any number.

| Element | Example | Notes |
|---|---|---|
| variables | `x = t / 10; y = x * x; return y;` | numbers only |
| operators | `return t % 20 < 10 && t > 5;` | `+ - * / %`, `== != < <= > >=`, `&& \|\| !`, `& \| ^ ~ << >>` (`^` is XOR: use `pow`), `++ -- += -= *= /=` |
| `if`, `else` | `if (t < 50) return 0; else return 1;` | also `else if` |
| `while`, `do … while` | `i = 0; while (i * i < t) i++; return i;` | |
| `for`, `break`, `continue` | `s = 0; for (i = 1; i <= 3; i++) s += i * t; return s;` | |
| functions | `function mix(a, b) { return (a + b) / 2; }`<br>`function half(t) { return mix(t, 0); }` | call each other and themselves; not nested |
| maths | `return 0.6 + 0.3 * abs(sin(2 * PI * t / 180));` | `sin cos tan asin acos atan atan2 sqrt pow exp log abs floor round minOf maxOf isNaN d2s` |
| `Math.` functions | `return Math.constrain(t / 100, 0, 1);` | `Math.` + `abs sqr sqrt ceil floor round min max pow log log10 exp sin cos tan asin acos atan atan2 constrain toRadians toDegrees erf signum` |
| constants | `return PI * t / 180;` | `PI`, `NaN`, `true`, `false` |
| comments | `return t; // the frame` | `//` and `/* … */` |
| not supported | | `random()` (a movie must be reproducible), `print()`, strings, arrays, `var`, `?:`, `>>>`, `%=`, `^=` |

| Limit | Value |
|---|---|
| frame numbers | −100000 … 100000 |
| length of an action line | 1000 characters |
| time for the macros of one frame | 3 s, then an error message instead of a frozen viewer |
| steps for one macro value | 2,000,000 loop iterations and function calls |
| nested function calls | 200 |
| nesting inside a function | 64 levels of blocks, parentheses and prefix operators |

Keywords can be typed in any case and with several blanks, `all channels` also without the apostrophe,
`reset transform` for `reset transformation`. The old form `change front clipping to …` (no channel) still works,
for all channels, with a warning.

The 3D view needs OpenGL 3.3 (3.0 is accepted), which every graphics driver of the last decade provides
(macOS: OpenGL 4.1). Where OpenGL is missing or too old, for example over remote desktop or in a virtual
machine, the viewer says so when 3D is switched on. On Windows, the environment variable
`MSR_VIEWER_SOFTWARE_GL=1` then selects Qt's software renderer (Mesa llvmpipe, OpenGL 3.0), for example
`set MSR_VIEWER_SOFTWARE_GL=1` before starting `MSR_Viewer.exe`. It runs on the processor and is much slower
than a graphics card (often 10–100 times: fine for small stacks and occasional use). It works in the packaged
Windows app and with PyQt5 from pip, which include it (`opengl32sw.dll`). conda-forge's Qt is built for desktop
OpenGL only and ignores the variable (Anaconda's own Qt honours it only in an activated environment), and
macOS has no software renderer.

**Acknowledgement.** The 3D view is a port of the interactive renderer of 3Dscript by Benjamin Schmid, and
the animations a port of its animation language, <https://github.com/bene51/3Dscript>, used under the BSD
2-Clause License (full text in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), also shown by Help ▸ Licenses and third-party notices in the
viewer and the app). If you use the 3D view, please cite:

> Schmid B, Tripal P, Fraaß T, Kersten C, Ruder B, Grüneboom A, Huisken J, Palmisano R. 3Dscript: animating
> 3D/4D microscopy data using a natural-language-based syntax. *Nat Methods* 16, 278–280 (2019).
> <https://doi.org/10.1038/s41592-019-0359-1>

## How the file is read

An `.msr` file is the ImSpector workspace (e.g. "Measurement 1") written with Microsoft's MFC `CArchive`
serialization. It is one continuous little-endian object stream, with no offset table and no markers, so it
has to be read front to back, object by object:

- Every object starts with a tag. The first time a class appears, the tag is `FF FF` followed by the schema
  and the class name (e.g. `CDataStack`). After that it is `0x8000 | class index` (e.g. `3D 82`).
- Classes and objects share one running index. Every object has to be counted (each single setting is an
  object), otherwise later tags point to the wrong class.
- Strings are length-prefixed MFC `CString`s, and lists are `count + items`.
- A setting (`CProperty`) is `key, type, label, group, flags, value`. The type says how the value is
  stored: 1 = double, 2/4 = int32, 3 = float, 5 = string.

The stream is divided like this:

```
int32              file version (8)
settings list      count + CProperty × n          global instrument settings (571 here)
workspace fields
stack array        count, then per stack:
  CDataStack         the acquired data        <- pixels live here
  CImageStack        how ImSpector displayed it (LUT, zoom), no pixels
CChildFrame array  window layout
CPropArray         property set of the workspace
```

Inside a `CDataStack`:

```
base header   name, time, source ("Camera", "PMT", "ResonantPMT"), "Key::Value::" metadata
stack header  units, per-frame timestamps (float32), offsets, ...
data array    channel id   "PMT[1]:0:4:0"
              sizes[4]     X, Y, dim3, dim4          e.g. 256, 256, 250, 1
              lengths[4]   physical extent (µm, s)
              labels[4]    "ResonantPMT X", "ResonantPMT Y", "Time T", "None"
              pixels       X·Y·dim3·dim4 × uint16, little-endian, X fastest
settings      count + CProperty × n        snapshot of all settings at acquisition time
```

The pixels are one raw block right after the last axis label, stored in the order `[dim4][dim3][Y][X]`,
so a timelapse is simply 250 consecutive 256×256 frames. There is no marker around the block; it is
separated from the rest purely by its length (`X·Y·dim3·dim4 × bytes per pixel`). As a check, the block
has to end exactly where the stack's settings list starts (a count followed by a `CProperty` tag). The same
check also gives the bytes per pixel. If a header variant is not recognised, the reader locates the data
array by its structure instead, and the same check applies.

Stacks are merged into one multi-channel TIFF only if they were acquired together: same time (up to a
second: the channels of a scan are written one after the other), geometry, settings and mosaic tile, but
different detectors. ImSpector Pro 7 records the channels of a scan as a loop of their own ("PMT Z"), which
is not a position: the channels of one tile merge, other tiles stay apart. Copies or repeats inside a
workspace (like `PMT[1]`) stay separate files.

The full byte layout, open questions and why Bio-Formats fails are in [MSR_FORMAT.md](MSR_FORMAT.md).

## Known limitations

- Reverse engineered from two files, then run over 589 files of ImSpector Pro 7.2.5 to 7.6.4 from one lab
  (multi-channel scans and mosaics with up to 3 channels among them). FLIM/TCSPC and timelapse mosaics are
  not tested yet.
- Stitching corrects translations only (the tiles of one mosaic share one scan orientation, so their
  relations are translations); no intensity or flat-field correction besides blending.
- The minimum and mean projections of a 3D mosaic whose tiles were shifted in z count the empty planes above
  or below a tile as 0: the minimum is then 0 there, and the mean is darker (the maximum is not affected).
- Only uint16 data seen so far. 8/32-bit data is handled but untested.
- Other formats are tested with about 60 files ([Other formats](#other-formats)), a few per format and
  variant; files from other instruments or software versions may still hold surprises. Mosaics of formats
  other than `.msr` and CZI are not stitched (their tiles are an axis). PicoQuant `.ptu` files are not read.
  Orthogonal views and Intensity over Z of a stack that is read plane by plane (not memory-mapped) and larger
  than the file's plane cache (256 MB) read all its planes again for each click: about 0.2 s for 720 MB from
  a local disk.
- Some header fields are still unknown (mostly zero; see MSR_FORMAT.md). The reader reports them as
  `unknown_nonzero` when they are not zero.

## License

The MSR Viewer's own code is under the [MIT License](LICENSE). The parts of the 3D view and the animations
that are ported from 3Dscript are also under its BSD 2-Clause License (see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)); the two licenses fit together, both mainly ask to keep the
copyright notices.

**The ready-to-run apps** (Windows zip, macOS DMG) also contain Python, Qt, PyQt5, ffmpeg and the Python
packages the viewer uses. PyQt5 is under the GNU General Public License v3 and the bundled ffmpeg under the GNU
GPL, so each app as a whole is conveyed under the [GNU GPL v3](LICENSES/GPL-3.0.txt), without any warranty; the
viewer's code in it stays MIT. This holds for every app released so far. The apps released after v0.7.0 carry
the license texts (Help ▸ Licenses and third-party notices ▸ *Open license texts*), with `BUNDLED.txt`, the list
of every bundled package with its version and license; for older apps the GNU texts are in
[LICENSES](LICENSES). The source code of each version is the tag of the same name in this repository (attached
to each release as *Source code*);
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md#source-code-of-the-ready-to-run-apps) says where the source
code of PyQt5, Qt, ffmpeg and the other parts is.
