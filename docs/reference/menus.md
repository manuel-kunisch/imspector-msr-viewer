# Menus and toolbar

Every menu entry and toolbar button of the main window and of the animation window, with its key, what it does
and the page that explains it. At the end: what the viewer remembers between sessions, and its environment
variables.

:::{figure} /main_window_tour.png
:alt: The main window with a CZI, a LIF and two .msr files open, a Convallaria z-stack in the Fire lookup table, and six numbered callouts on its parts.
:width: 100%

The menu bar (*File*, *View*, *Tools*, *Help*) and the toolbar (2) sit at the top of the main window. Files of
different formats share one file list (1).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Menu | What is in it |
|---|---|
| **File** | open, save TIFF, PNG and video, copy the view, export frame times, close |
| **View** | zoom, scale bar, rectangles, orthogonal views, binning, Composite, 3D view, animation, playback |
| **Tools** | PSF analysis, line scan, intensity over T / Z, FFT, calibration |
| **Help** | About, licenses |
| Toolbar | the most used entries of these menus as buttons |
| Right-click on the file list | the save and export entries for that stack or file, *Show in folder*, *Close file* |

Greyed-out entries do not apply to what is shown, for example *Export all stacks* for files other than ImSpector .msr.

## File

| Entry | Key | What it does | Page |
|---|---|---|---|
| **Open…** | {kbd}`Ctrl+O` | open files of any supported format (several at once) | [First steps](../getting-started/first-steps.md) |
| **Export all stacks as OME-TIFF…** | {kbd}`Ctrl+E` | every stack of an ImSpector .msr file as OME-TIFF + `metadata.json`, into a `<name>_tiff` folder; ImSpector .msr files only | [Saving](../export/saving.md) |
| **Export all stacks as ImageJ TIFF…** | – | the same as ImageJ hyperstacks; ImSpector .msr files only | [Saving](../export/saving.md) |
| **Save current stack as…** | {kbd}`Ctrl+S` | the stack shown as OME-TIFF or ImageJ TIFF, bit-exact; with Composite on it reads **Save composite (N channels) as…** and writes one multi-channel file | [Saving](../export/saving.md) |
| **Save view as PNG…** | {kbd}`Ctrl+Shift+S` | the frame as shown (LUT, levels, projection, crop, scale bar) at full resolution; in 3D the rendered view | [Saving](../export/saving.md) |
| **Copy view** | {kbd}`Ctrl+C` | the same image to the clipboard | [Saving](../export/saving.md) |
| **Time / z stamp on PNG and Copy** | – | tick: write the frame's time or z position on saved and copied 2D images (on by default) | [Saving](../export/saving.md) |
| **Export video (MP4)…** | {kbd}`Ctrl+Shift+V` | a timelapse or z sweep as MP4, in real acquisition time (× speed) or at a fixed frame rate | [Saving](../export/saving.md) |
| **Export frame times as text…** | {kbd}`Ctrl+T` | the acquisition time of every frame, one value (s) per line; only for stacks with per-frame times | [Saving](../export/saving.md) |
| **Close file** | {kbd}`Ctrl+W` | close the file of the selected row (not while an export runs) | [First steps](../getting-started/first-steps.md) |
| **Quit** | {kbd}`Cmd+Q` (macOS) | close the viewer (Windows has no key for it: close the window) | – |

## View

| Entry | Key | What it does | Page |
|---|---|---|---|
| **Fit to window** | {kbd}`F` | the whole image in the view; in 3D the volume (also: double-click the 2D image) | [Navigate](../viewing/navigate.md) |
| **Actual pixels** | {kbd}`1` | 100 %: one image pixel per screen pixel (2D only) | [Navigate](../viewing/navigate.md) |
| **Scale bar** | {kbd}`B` | tick: scale bar on / off, in 2D or in 3D (on at every start) | [Navigate](../viewing/navigate.md) |
| **Crop rectangle** | – | tick: show only a rectangle of the 2D image; PNG, Copy and video write only the rectangle | [Crop](../viewing/crop.md) |
| **Measure rectangle** | {kbd}`M` | tick: a rectangle for statistics (Measure tab); it does not cut the view | [Measure](../analysis/measure.md) |
| **Orthogonal views** | {kbd}`O` | tick: XZ and YZ slices at a crosshair; XT / YT for a timelapse without Z | [Orthogonal views](../viewing/ortho.md) |
| **Binning ▸** | – | *Off*, *2 × 2*, *3 × 3*, *4 × 4*, *8 × 8*, *16 × 16*; *Coarser binning* {kbd}`Ctrl+B`, *Finer binning* {kbd}`Ctrl+Shift+B`; *Mean*, *Sum*, *Maximum* | [Projections and binning](../viewing/projections.md) |
| **Composite** | {kbd}`C` | tick: merge the channels of the same size, each with its colour and levels, in 2D and 3D | [Composite](../viewing/composite.md) |
| **Composite channels ▸** | – | tick the channels of the composite; *All N channels* | [Composite](../viewing/composite.md) |
| **3D view** | {kbd}`3` | tick: the z-stack (or 3D mosaic) as a volume | [3D view](../3d/index.md) |
| **3D animation…** | – | the animation window: scripts in 3Dscript's language | [3D animation](../animation/index.md) |
| **360° video of the 3D view…** | – | one full turn of the 3D view as MP4, PNG images or TIFF | [3D export](../3d/export.md) |
| **Play / pause** | {kbd}`P` | play the T frames (or the first slider) | [Navigate](../viewing/navigate.md) |
| **Previous frame** | {kbd}`,` | one frame back, wraps round | [Navigate](../viewing/navigate.md) |
| **Next frame** | {kbd}`.` | one frame on, wraps round | [Navigate](../viewing/navigate.md) |

*Composite channels* shows a header *Channels in the composite (2D and 3D)* and one tick box per channel; the menu
stays open while you tick. With no partner channel it shows *No other channel of this size*.

## Tools

| Entry | Key | What it does | Page |
|---|---|---|---|
| **PSF analysis** | {kbd}`Ctrl+Shift+P` | tick: a *PSF* tab; click a bead, get lateral x / y and axial z widths | [PSF analysis](../analysis/psf.md) |
| **Line scan / correlation…** | {kbd}`Ctrl+Shift+L` | profiles of several stacks along a line, alignment, Pearson r (own window) | [Line scan](../analysis/linescan.md) |
| **Intensity over T / Z…** | {kbd}`Ctrl+Shift+I` | the mean of the measure rectangle (or the frame) in every T frame, or Z plane; ΔF/F0, CSV | [Measure](../analysis/measure.md) |
| **FFT (power spectrum)** | {kbd}`Ctrl+Shift+F` | tick: the power spectrum of the frame (or the crop rectangle) in its own window | [FFT](../analysis/fft.md) |
| **Calibration…** | – | pixel size, z step, frame interval: what a file lacks, or an override of wrong .msr values | [Calibration](../formats/calibration.md) |

## Help

| Entry | What it does | Page |
|---|---|---|
| **About** | version, reader version, short key list, 3Dscript credit and citation, license note, GitHub link, the note that the project is independent of Miltenyi Biotec | [About](../about.md) |
| **Licenses and third-party notices…** | the third-party notices; *Open license texts* opens the folder of license texts (where present) | [About](../about.md) |

On macOS, Qt moves *About* and *Quit* into the application menu (the first menu, named after the app), as Mac
apps do.

## Toolbar

From left to right:

| Button | Same as |
|---|---|
| *Open…* | **File ▸ Open…** |
| *Save TIFF…* (*Save TIFF (N channels)…* with Composite on) | **File ▸ Save current stack as…** |
| *Export all stacks as OME-TIFF…* | **File ▸ Export all stacks as OME-TIFF…** (ImSpector .msr only) |
| *Export video (MP4)…* | **File ▸ Export video (MP4)…** |
| *Fit to window* | **View ▸ Fit to window** |
| *Actual pixels* | **View ▸ Actual pixels** |
| *Scale bar* | **View ▸ Scale bar** |
| *Composite* ▾ | click: **View ▸ Composite**; the arrow ▾: **View ▸ Composite channels** |
| *3D view* | **View ▸ 3D view** |
| *PSF analysis* | **Tools ▸ PSF analysis** |
| *Line scan / correlation…* | **Tools ▸ Line scan / correlation…** |

## Right-click on the file list

| On | Entries |
|---|---|
| a stack | *Save current stack as…*, *Save view as PNG…*, *Export video (MP4)…*, *Export frame times as text…*, *Line scan / correlation…*, *Calibration…* (when it applies), then the entries below |
| a file, the *Tiles* row or a stack | *Export all stacks as OME-TIFF…*, *Export all stacks as ImageJ TIFF…* (ImSpector .msr only), *Show in folder* (opens the file's folder), *Close file* |

## Buttons in the tabs

Controls in the tabs and under the image that repeat a menu entry, or add an export of their own:

| Tab | Button or control | Same as, or does |
|---|---|---|
| Display | *Crop rectangle* (group *Crop*) | **View ▸ Crop rectangle** |
| Display | group *Binning* | **View ▸ Binning ▸** |
| Measure | *Measure rectangle* | **View ▸ Measure rectangle** {kbd}`M` |
| Measure | *Plot over T…* / *Plot over Z…* | **Tools ▸ Intensity over T / Z…** |
| Mosaic | *Save TIFF…* | the fused mosaic as shown (layout and blending) as OME-TIFF or ImageJ TIFF |
| Mosaic | *Video…* | a z sweep (or timelapse) of the fused mosaic as MP4 |
| Mosaic | *PNG…* | the current plane of the fused mosaic as shown, also while 3D is on |
| 3D | *Show all N channels* / *Selected channel only* | **View ▸ Composite** {kbd}`C` |
| 3D | *Choose channels* | **View ▸ Composite channels ▸** |
| 3D | *Scale bar* (group *Rendering*) | **View ▸ Scale bar** {kbd}`B` while 3D is shown |
| 3D | *Fit* (group *View*) | **View ▸ Fit to window** {kbd}`F` while 3D is shown |
| 3D | *Save PNG…* / *Copy image* | the rendered view, full quality, with the overlays |
| 3D | *Animate…* | **View ▸ 3D animation…** |
| 3D | *360° video…* | **View ▸ 360° video of the 3D view…** |
| PSF | × on the tab | **Tools ▸ PSF analysis** (off) |
| frame sliders | *▶ Play* | **View ▸ Play / pause** {kbd}`P` |
| frame sliders (Q row of an .msr) | link *set Z or T…* (or *set Z…*, *set T…*) | **Tools ▸ Calibration…** |

See [Stitching](../mosaics/stitching.md) and [3D export](../3d/export.md).

## Animation window

:::{figure} /animation_editor.png
:alt: The 3D animation window with a script on the heart z-stack and its completion list open, below the main window's 3D view showing frame 30 of the animation, with six numbered callouts.
:width: 80%

The animation window (**View ▸ 3D animation…**) with its menus *File*, *Edit*, *Run*, *Record*, *Examples*,
*Help* and its toolbar; above it the main window's 3D view, which shows the frame of the slider.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

### File

| Entry | Key | What it does |
|---|---|---|
| **New** | {kbd}`Ctrl+N` | an empty script (asks to save unsaved changes) |
| **Open script…** | {kbd}`Ctrl+O` | a script from a `.txt` file |
| **Save script** | {kbd}`Ctrl+S` | save the script |
| **Save script as…** | {kbd}`Ctrl+Shift+S` | save it under a new name (`.txt`) |
| **Render video…** | {kbd}`Ctrl+Shift+R` | write the frames as MP4, PNG images or a multi-page TIFF, full quality |
| **Save frame as PNG…** | – | the frame of the slider at the output size, full quality |
| **Close** | {kbd}`Ctrl+W` | close the window (the script is kept for the next start) |

### Edit

| Entry | Key | What it does |
|---|---|---|
| **Undo** / **Redo** | {kbd}`Ctrl+Z` / {kbd}`Ctrl+Y` (macOS {kbd}`Cmd+Shift+Z`) | undo / redo in the editor |
| **Cut**, **Copy**, **Paste**, **Select all** | {kbd}`Ctrl+X`, {kbd}`Ctrl+C`, {kbd}`Ctrl+V`, {kbd}`Ctrl+A` | in the editor |
| **Complete** | {kbd}`Ctrl+K` or {kbd}`Ctrl+Space` | open the completion list |
| **Auto-insert** | – | tick: a single fitting offer is inserted at once, as in 3Dscript (off by default) |
| **Comment / uncomment lines** | {kbd}`Ctrl+/` | add or remove `// ` at the selected lines |

### Run

| Entry | Key | What it does |
|---|---|---|
| **Preview** (**Pause** while playing) | {kbd}`Ctrl+R` | play the frames in the 3D view at full quality |
| **Stop** | – | end the preview; the 3D view gets its settings back (unless *Keep last frame*) |
| **Render video…** | {kbd}`Ctrl+Shift+R` | as in *File* |
| **Keep last frame** | – | tick: after the preview or rendering the 3D view stays as in the last frame |

### Record

| Entry | Key | What it does |
|---|---|---|
| **Transformation** | – | the current view of the 3D tab as script lines (rotation, zoom, translation) |
| **Key frame** | {kbd}`Ctrl+Shift+K` | the 3D view as the next key frame: a motion from the end of the script to the view now |
| **Contrast** | – | the channels' contrast, colours, lighting, the algorithm and the background as script lines |
| **Cropping** | – | the bounding box and the clipping as script lines |

*Transformation*, *Contrast* and *Cropping* insert an `At frame X:` block below the caret's line, with the `X`
selected: type the frame number over it. See [Key frames](../animation/keyframes.md).

### Examples

The examples of 3Dscript, each replacing the whole script:

*Full rotation (README)* · *Rotation with ease-in (wiki)* · *Rotate and fade out channel 1 (manual)* ·
*Rotation around two axes, scroll-through (gallery 1)* · *Time-lapse with rotation and zoom (gallery 2)* ·
*Pivoting and channel switching with a macro (gallery 3)* · *Zoom-in and scroll-through at two positions
(gallery 4)* · *Dynamic zoom with a macro, rotating scroll-through (gallery 5, wiki)* · *Rotation with macros for
zoom and translation (gallery, BigDataViewer)* · *Starting orientation, then a rotation (wiki)* · *Rotation about
the object's own axis (wiki)*

Some need a time series or three channels; the editor underlines a channel your stack does not have.

### Help

| Entry | Key | What it does |
|---|---|---|
| **Language reference** | {kbd}`F1` (macOS {kbd}`Cmd+?`) | a window with the actions, properties, macros and keys of the language |

### Toolbar

*Preview* · *Stop* · *Frame* slider, frame number and `/ N` · *Keep last frame* · *Key frame* · *Render video…* ·
*Auto-insert*. See [The editor](../animation/editor.md) and [Command reference](../animation/reference.md).

## What the viewer remembers between sessions

The viewer keeps these settings for the next start. On Windows they are in the registry under
`HKEY_CURRENT_USER\Software\MSRViewer\MSRViewer`; on macOS in a preferences file of Qt in `~/Library/Preferences/`
whose name contains *MSRViewer*.

| What | Setting key | Default |
|---|---|---|
| Size and place of the main window | `geometry` | 1480 × 900 |
| Folder of the last opened file (start of **File ▸ Open…**) | `last_dir` | your home folder |
| Last export folder (Save TIFF, Export all, frame times, video; start folder of Save view as PNG) | `export_dir` | the file's folder |
| **File ▸ Time / z stamp on PNG and Copy** | `png_stamp` | on |
| Frame rate of the MP4 file of **Export video** (*written at*) | `video_out_fps` | 60 fps |
| 3D tab: *Memory limit* | `volume_memory_limit_gb` | 0 = *Auto* |
| 3D tab: *Flip upward scans* | `volume_flip_upward` | off |
| 3D tab: *While moving* | `volume_preview` | *Fast (z planes may show)* |
| Sizes of the orthogonal-view panes | `ortho_sizes` | 28 % of width and height |
| FFT window: *Hann window* | `fft_hann` | on |
| FFT window: lookup table | `fft_lut` | *Gray* |
| FFT window: size and place | `fft_geometry` | 720 × 800 |
| Intensity over T / Z window: size and place | `trace_geometry` | 760 × 460 |
| 360° video: axis, direction, frames, fps, format, folder (saved when you click *Render*) | `turntable_axis`, `turntable_sign`, `turntable_frames`, `turntable_fps`, `turntable_format`, `turntable_dir` | Y, + 360°, 360 frames, 30 fps, MP4, the export folder |
| Animation window: the script in the editor (saved when the window closes) | `animation_script` | a comment and one rotation line |
| Animation window: size and place | `animation_geometry` | 860 × 640 |
| Animation window: *Keep last frame* | `animation_keep` | off |
| Animation window: *Auto-insert* | `animation_auto_insert` | off |
| Folder of **Open script…** / **Save script as…** | `animation_script_dir` | the export folder, else your home folder |
| Render video: format | `animation_render_format` | MP4 |
| Render video: folder | `animation_render_dir` | the export folder, else your home folder |
| Render video: frame rate (also the speed limit of the preview) | `animation_render_fps` | 25 fps |
| Render video: size, if it differed from the view | `animation_render_size` | the view's size |

**Not remembered** (back to the default at every start): LUTs, Min / Max, gamma, Composite and its colours,
projections, binning, the scale bar (on), zoom, the widths of the file list, the image and the tabs (the file list
starts at 270 px or more, the tabs at 390 px; drag the borders between them, no pane can be closed), playback mode
and speed, crop rectangles and the crop box, the 3D
*Resolution* (*Auto*) and the other 3D tab settings, Z scale (kept per file until it is closed), calibration
overrides (until the file is closed), the PSF, line-scan and Mosaic tab settings, the size of the 360° video.

:::{tip}
To start with fresh settings, close the viewer and delete the registry key above (Windows) or that preferences
file (macOS). This also deletes the script of the animation editor: save it first.
:::

## Environment variables

| Variable | Effect |
|---|---|
| `MSR_VIEWER_SOFTWARE_GL` | any value other than empty or `0`, e.g. `1`: the 3D view uses Qt's software OpenGL renderer (Mesa llvmpipe, much slower; 3D *Memory limit* *Auto* at most 0.5 GB). Works on Windows in the packaged app and with PyQt5 from pip; conda-forge's Qt ignores it, macOS has no software renderer. See [Troubleshooting](troubleshooting.md) |
| `MSR_VIEWER_ENV` | `MSR_Viewer.bat` (Windows, running from the source code): the folder of the Python environment to use (it must contain `pythonw.exe`); else it looks for a conda environment named `msr` |
| `PYTHON` | `build_macos.sh` (building the Mac app): the Python that creates the build environment (default `python3`) |

Set a variable for one start, on Windows in a Command Prompt in the folder of the app:

```console
set MSR_VIEWER_SOFTWARE_GL=1
MSR_Viewer.exe
```

**See also:** [Keyboard shortcuts and mouse](shortcuts.md) · [Troubleshooting](troubleshooting.md) ·
[Install](../getting-started/install.md) · [About](../about.md)
