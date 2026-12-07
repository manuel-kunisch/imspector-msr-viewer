# Troubleshooting

Quick answers when something does not work: the app does not start, the 3D view stays off or looks coarse, a file
does not open, sizes are wrong. Each answer says what you see, why, and what to do. The known limitations close the
page.

::::{grid} 1 1 2 2
:gutter: 3

:::{grid-item}
```{figure} /3d_one_channel.png
:alt: The 3D view with Composite off showing one channel, with callouts on the selected stack, the Composite button and the 3D tab's offer to show all channels
:width: 100%

**Only one channel in 3D?** With Composite off, the 3D view shows the channel selected in the list (1).
*Composite* merges the channels (2); the 3D tab offers *Show all 2 channels* (3).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
```
:::

:::{grid-item}
```{figure} /mosaic_10x3_3d.png
:alt: A stitched two-channel mosaic in the 3D view; under Memory limit an orange line says it is shown at reduced resolution
:width: 100%

**3D looks coarse?** The orange line under *Memory limit* says when the volume is binned, and why: here
*Shown at reduced resolution (binned 2 × 2 × 1, Resolution ½)*.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
```
:::
::::

## At a glance

| Problem | First thing to try |
|---|---|
| Windows warns at the first start | *More info* ▸ *Run anyway* ([details](#windows-warns-at-the-first-start)) |
| macOS blocks the first start | **System Settings ▸ Privacy & Security** ▸ *Open Anyway* ([details](#macos-blocks-the-first-start)) |
| `MSR_Viewer.exe` does not start | keep it in its folder, next to `_internal` ([details](#the-exe-does-not-start-after-you-moved-it)) |
| 3D: *could not create an OpenGL context* | update the graphics driver; on Windows `MSR_VIEWER_SOFTWARE_GL=1` ([details](#3d-says-opengl-is-missing)) |
| 3D looks coarse, blurred or striped | *Full resolution*, a larger *Memory limit*, *While moving* ([details](#3d-looks-coarse-blurred-or-striped)) |
| only one channel in 3D | *Composite*, {kbd}`C` ([details](#only-one-channel-in-3d)) |
| *3D view* is greyed out | the stack needs 2 or more Z planes; an unknown axis Q: **Tools ▸ Calibration…** ([details](#the-3d-view-button-is-greyed-out)) |
| a file does not open | read the *Could not open:* message ([table](#a-file-does-not-open)) |
| wrong pixel size, z step or frame interval | **Tools ▸ Calibration…** ([details](#wrong-pixel-size-z-step-or-frame-interval)) |
| *ffmpeg was not found* | the apps contain it; from Python install imageio-ffmpeg ([details](#ffmpeg-was-not-found)) |
| large files, little memory | close files, *Resolution* ½ ([details](#large-files-and-memory)) |
| *Unexpected error:* | keep the text for a report ([details](#unexpected-error)) |

## Start-up

### Windows warns at the first start

- **You see**: a SmartScreen warning instead of the viewer.
- **Why**: `MSR_Viewer.exe` is not signed with a developer certificate, so Windows does not know it yet.
- **Do**: click *More info* ▸ *Run anyway*. Only the first start asks.

### macOS blocks the first start

- **Why**: the app is not notarized by Apple (it is signed ad hoc only).
- **Do**:
  1. Close the message.
  2. Open **System Settings ▸ Privacy & Security**.
  3. Click *Open Anyway* (under *Security*) and confirm. After that the app starts normally.
- **Or** clear the quarantine flag in Terminal:

  ```console
  $ xattr -dr com.apple.quarantine "/Applications/MSR Viewer.app"
  ```

- The app needs a Mac with Apple Silicon (M1 or newer) and macOS 14 Sonoma or newer. Intel Macs are not
  supported.

### The exe does not start after you moved it

- **Why**: `MSR_Viewer.exe` needs the `_internal` folder next to it. That folder holds Python, Qt and all
  libraries; the exe does not start without it.
- **Do**: move or copy the whole folder `MSR_Viewer_v<version>`, never the exe alone.
- **For the desktop**: right-click `MSR_Viewer.exe` ▸ *Send to* ▸ *Desktop (create shortcut)* (Windows 11: under
  *Show more options*). Files dropped onto the shortcut open too.

### From Python: nothing happens

- `MSR_Viewer.bat` starts the viewer with `pythonw.exe`, without a console, so an error at start shows nowhere.
- **Do**: in a terminal of the environment, run `python msr_viewer.py`: the error is printed there, e.g. a missing
  package.
- No environment found: the `.bat` says *No conda environment "msr" found …*. Create one
  (`conda create -n msr python=3.12 numpy tifffile pyqt`) or set `MSR_VIEWER_ENV` to the folder of an environment
  ([Environment variables](menus.md#environment-variables)).
- Which package does what: [Install](../getting-started/install.md).

### Start with fresh settings

- The viewer keeps window sizes, folders and some 3D and animation choices between sessions
  ([the full list](menus.md#what-the-viewer-remembers-between-sessions)).
- **Do**: close the viewer, then delete `HKEY_CURRENT_USER\Software\MSRViewer\MSRViewer` in the registry
  (Windows) or the Qt preferences file whose name contains *MSRViewer* in `~/Library/Preferences/` (macOS).

:::{warning}
This also deletes the script of the animation editor. Save it first (**File ▸ Save script as…** in the animation
window).
:::

## 3D view

### 3D says OpenGL is missing

- **You see**, when you switch 3D on: *The 3D view could not create an OpenGL context. It needs OpenGL 3.3 (3.0 at
  least).* or *The 3D view needs OpenGL 3.0 or newer (this computer provides OpenGL X.Y).* *3D view* switches off
  again.
- **Why**: the 3D view needs OpenGL 3.3 (3.0 is accepted; macOS: OpenGL 4.1). Every graphics driver of the last
  decade provides it, but over remote desktop or in a virtual machine it can be missing.
- **Do**: update the graphics driver (or the operating system). On Windows without a graphics driver, use Qt's
  software renderer:

::::{tab-set}

:::{tab-item} Command Prompt
In the folder of the app:

```console
set MSR_VIEWER_SOFTWARE_GL=1
MSR_Viewer.exe
```
:::

:::{tab-item} PowerShell
In the folder of the app:

```powershell
$env:MSR_VIEWER_SOFTWARE_GL = "1"
.\MSR_Viewer.exe
```
:::

:::{tab-item} From Python
With PyQt5 from pip:

```console
set MSR_VIEWER_SOFTWARE_GL=1
python msr_viewer.py
```
:::

::::

- The software renderer (Mesa llvmpipe, OpenGL 3.0) runs on the processor: often 10–100 times slower than a
  graphics card. Fine for small stacks and occasional use.
- With it, *Memory limit* *Auto* is at most 0.5 GB, and shadows follow a turn once it stops.
- It works in the Windows app and with PyQt5 from pip. conda-forge's Qt ignores the variable; macOS has no software
  renderer.
- The 3D tab names the renderer in use: *OpenGL:*, the graphics card and the OpenGL version; the software renderer
  shows as *llvmpipe*.
- All OpenGL messages: [Performance and OpenGL](../3d/performance.md#opengl-requirements).

### 3D looks coarse, blurred or striped

- **Binned**: an orange line under *Memory limit* says *Shown at reduced resolution (binned …)* and why.
  1. Click *Full resolution*, or choose *Full* under *Resolution*.
  2. If the line then names the memory limit, choose a larger *Memory limit*. Above *Auto*'s size the tab warns:
     the view can lag.
- *Resolution* *Auto* keeps at most 64 M voxels per channel; *Full* every voxel the memory limit allows
  ([Resolution](../3d/performance.md#resolution), [Memory limit](../3d/performance.md#memory-limit)).
- **Coarse or striped only while you turn**: that is *While moving* *Fast (z planes may show)*, the default.
  Choose *Smooth* or *Full quality* under **Rendering** ([While moving](../3d/rendering.md#while-moving)). Saved
  images and animations are always drawn at full quality.
- **Coarse also at rest, with Sampling *Fast***: *Fast* takes 0.5 samples per voxel along a ray; *Normal* (the
  default) or *Fine* is smoother ([Sampling](../3d/rendering.md#sampling)).
- **Flat or stretched in z**: the z step is unknown or wrong. The *Z scale* field is orange when the file has no
  z step; set the z step in **Tools ▸ Calibration…** or use *Z scale* ([Z scale](../3d/rendering.md#z-scale)).

### Only one channel in 3D

- **Why**: the 3D view shows what the 2D view shows. With Composite off, that is only the channel selected in the
  list.
- **Do**: switch *Composite* on: the toolbar button, **View ▸ Composite** or {kbd}`C`, or *Show all N channels* in
  the 3D tab. *Choose channels* (or the arrow ▾ next to *Composite*) picks which ones.
- *Composite* greyed out: the file has no other channel with the same axes and size (TIFF, CZI, LIF …: in the
  same image series; a tile of an `.msr` mosaic: of the same tile).
- A stitched mosaic: Composite leaves out channels that are placed otherwise; **Mosaic** tab ▸ *Apply to all
  channels* places them alike ([Apply to all channels](../mosaics/stitching.md#apply-to-all-channels)).
- A channel row's tick box in the 3D tab hides that channel in 3D. See
  [Channels in 3D](../3d/channels.md#how-to-show-several-channels).

### The 3D view button is greyed out

- The 3D view needs a Z axis with 2 planes or more: a z-stack or a 3D mosaic. A timelapse without Z has no 3D
  view.
- **ImSpector .msr, an axis shown as Q**: ImSpector did not record what the axis is, e.g. a z scan driven by a
  script ("Python Ax"). The tooltip of *3D view* says so. Declare it *Z slices* in **Tools ▸ Calibration…**, or
  click *set Z…* (or *set Z or T…*) next to its slider ([Calibration](../formats/calibration.md)).
- *3D animation…* and *360° video…* need the 3D view too: *The 3D animation needs a z-stack in the 3D view:
  select one and switch on View ▸ 3D view (3).*

### 3D looks darker than 2D, or the light does nothing

- The transparency algorithms look darker than 2D: dim voxels are also more transparent (*Opacity γ*). With the
  same Min / Max, *Maximum intensity* on a black background looks like the 2D view
  ([How to get a picture that matches 2D](../3d/rendering.md#how-to-get-a-picture-that-matches-2d)).
- *Light* needs a transparency algorithm: the intensity projections (*Maximum*, *Minimum*, *Mean intensity*) have
  no depth.
- macOS: 8 channels cannot all be lit at once (16 texture units); the 3D tab says how many are lit
  ([Lighting](../3d/lighting.md)).

### The volume could not be loaded or shown

- **You see** in the view: *The volume could not be loaded: …* or *The volume could not be shown: … (out of
  graphics memory)*.
- **Do**: *Reload* in the 3D tab tries again. Out of graphics memory: choose a smaller *Memory limit*, or
  *Resolution* ½ or ¼.

## Files

### A file does not open

The viewer shows *Could not open:* with the file name and the reason:

| The message contains | Why | Do |
|---|---|---|
| *… files need the Python package … (pip install …)* | from Python: the reader package of this format is missing | install it (`pip install czifile`, …); the apps contain all of them |
| *… (pip install imagecodecs)* | a compressed TIFF (LZW, JPEG …) | `pip install imagecodecs` |
| *… which h5py cannot decode: it needs the hdf5plugin package (pip install hdf5plugin)* | an Imaris file with LZ4 compression, as Imaris 10 writes | `pip install hdf5plugin` |
| *no image stacks found (not an ImSpector .msr file?)* | an `.msr` that is neither ImSpector's nor Abberior's, or a damaged one | see [Abberior or ImSpector](#abberior-or-imspector-msr) |
| *empty file* | the file has 0 bytes | copy it again |
| *compressed data are corrupt …*, *compressed data are truncated …* | a compressed ImSpector file is damaged or incomplete | copy it again |
| *… GB of compressed or scattered pixel data is too much to read into memory; save the file uncompressed* | a TIFF of more than 8 GiB of pixel data that cannot be memory-mapped | save it uncompressed |
| *no image data found* | the file holds no image stacks | – |

- **Not offered in File ▸ Open…, not taken when dropped**: the viewer does not read this extension. It reads
  `.msr`, TIFF (`.tif`, `.tiff`, `.lsm`, `.stk`, `.btf`, `.tf8`, `.tf2`), `.czi`, `.lif`, `.lof`, `.xlef`, `.xlif`,
  `.nd2`, `.oib`, `.oif`, `.oir`, `.obf`, `.ims`, `.dv`, `.r3d`, `.ics` and `.sdt`. PicoQuant `.ptu` files are not
  read.
- **ICS**: open the `.ics` file; the viewer finds its `.ids` data file.
- A file of another extension, picked with *All files (\*)* in the Open dialog, is tried as ImSpector `.msr`,
  then as TIFF.
- **Opened with a warning sign** (⚠) in the file list: the reader found something odd. The tooltip lists the
  warnings; so does *Warnings* in the Info tab ([Metadata](../viewing/metadata.md)).
- A file that is already open is not opened again: its row is selected.
- Formats and their packages: [Missing packages](../formats/other.md#missing-packages), [Install](../getting-started/install.md).

### Abberior or ImSpector .msr?

Two programs write `.msr` files: ImSpector Pro of Miltenyi Biotec (formerly LaVision BioTec), e.g. on TriM Scope
microscopes, and *Imspector* of Abberior Instruments, a different software whose `.msr` files use another format
(OBF).

- The viewer reads the first bytes: an Abberior file goes to the OBF reader, every other `.msr` to the viewer's
  own ImSpector reader. You need not choose.
- Abberior `.msr` from Python needs the package `obffile` (the apps contain it).
- *Export all stacks* and the Mosaic tab are ImSpector functions; tile scans of Abberior files are a tile axis,
  not stitched.
- An `.msr` that says *no image stacks found (not an ImSpector .msr file?)* is neither an ImSpector nor an
  Abberior file, or it is damaged. Tested ImSpector versions: see [Known limitations](#known-limitations).

More: [ImSpector .msr files](../formats/msr.md#abberior-msr-files-are-another-format).

### Wrong pixel size, z step or frame interval

The Info tab shows the values the viewer uses ([Metadata](../viewing/metadata.md)). **Tools ▸ Calibration…** sets
what a file lacks, or overrides wrong values.

:::{figure} /calibration_dialog.png
:alt: The Calibration dialog of an .msr stack with an orange override warning, the pixel size, the axis 'Python Ax' declared as Z slices, the z step and Apply to
:width: 60%

**Tools ▸ Calibration…** for an `.msr` stack: an orange warning (it overrides what ImSpector recorded), the axis
*'Python Ax' (36)* declared as *Z slices* with its z step, and *Apply to* *the 2 channels of this scan*.
:::

| You see | Why | Do |
|---|---|---|
| no scale bar | the file has no pixel size | *Pixel size* in Calibration |
| the 3D view flat or stretched; *Z scale* orange | no z step: the 3D view takes it equal to the pixel size | *Z step* in Calibration |
| an ImageJ TIFF with a z step of 1 unit | no `spacing` in the file: ImageJ's default | *Z step* in Calibration |
| a TIFF's pages on the Z slider, but they are time points | no axis information: pages are taken as Z slices (Info: *Frames*) | *Frames are* ▸ *time points* ([details](../formats/tiff.md#pages-without-axis-information)) |
| an `.msr` axis shown as Q, no 3D view | ImSpector did not record what the axis is | declare it *Z slices* or *time points* |
| a value recorded in an `.msr` is wrong | wrong at acquisition | override it; *Restore recorded* undoes it |
| an `.msr` z-stack upside down in 3D | scanned upward (negative z length) | 3D tab ▸ *Flip upward scans* ([details](../3d/rendering.md#flip-upward-scans)) |

- The z step of an `.msr` is the scan range over planes − 1: ImSpector's z length runs from the first plane to the
  last. ImSpector's own OME-TIFF export divides by the planes; such TIFFs open with the step of their `.msr`.
- Calibration lasts until the file is closed; the file is not changed. **File ▸ Save current stack as…**
  (OME-TIFF) writes the values; TIFFs saved from an `.msr` also get a note that they were set by hand.
- Fused mosaics have no Calibration: the calibration of a mosaic follows its tiles.
- Details: [Calibration](../formats/calibration.md).

### Export all stacks is greyed out

- *Export all stacks as OME-TIFF…* and *… as ImageJ TIFF…* are for ImSpector `.msr` files only.
- **Other formats**: **File ▸ Save current stack as…** saves the stack shown; with Composite on, all its channels in
  one file ([Saving](../export/saving.md)).
- *ImageJ TIFF holds 8-bit, 16-bit or 32-bit float data, not …*: save that stack as OME-TIFF, which keeps the data
  as it is (e.g. 32-bit integer sums of an SDT file).

## Export

### ffmpeg was not found

- MP4 needs ffmpeg: **File ▸ Export video (MP4)…**, *Render video…* of the animation window and the 360° video.
- The apps contain ffmpeg.
- **From Python**: install imageio-ffmpeg, which bundles ffmpeg (`conda install imageio-ffmpeg` or
  `pip install imageio-ffmpeg`), or put any ffmpeg on PATH.
- **Without ffmpeg**: *Render video…* and the 360° video can write PNG images or a TIFF instead.
- *Video export failed:* shows ffmpeg's last output.

See [Export video (MP4)](../export/saving.md#export-video-mp4) and [3D export](../3d/export.md).

## Large files and memory

The viewer reads planes when they are shown, projected, loaded into 3D or saved, so large files open at once.

| Situation | What the viewer does | What you can do |
|---|---|---|
| a compressed ImSpector `.msr` | inflates it once into a temporary file, deleted when the file is closed; the Info tab says how many MB | keep free space on the drive of the temporary folder |
| compressed planes of other formats (CZI, ND2, OBF, IMS, gzip ICS) and CZI mosaics | decoded once and kept in a temporary file while the file is open; stops below 5 GB free there (a file warning says so), then decodes again when needed | free disk space |
| a compressed or scattered TIFF of more than 8 GiB | cannot read it into memory | save it uncompressed |
| decoded planes of other formats in memory | at most 256 MB per file | – |
| orthogonal views, Intensity over Z of a stack read plane by plane and larger than 256 MB | reads all planes again for each click: about 0.2 s for 720 MB from a local disk | – |
| processed frames (projections, binning) | kept up to 512 MB; freed when the file is closed | close files you no longer need: **File ▸ Close file** ({kbd}`Ctrl+W`) |
| the 3D view | the volume on the graphics card and a copy in the RAM, up to the *Memory limit* (*Auto* follows the free memory) | *Resolution* ½ or ¼ ([Performance](../3d/performance.md)) |
| 3D switched off | a volume of up to 1 GiB stays loaded, a larger one is released | – |
| an animation over time points | one time point at a time; one that does not fit: *Time point t was not loaded: it needs … of RAM, … are free* | *Resolution* ½, fewer channels |
| a folder of more than 40 image files | asks *Open all of them?* | – |

## Unexpected error

- **You see**: *Unexpected error:* and a traceback (the last lines of the error).
- **Do**: keep the text for a bug report: it names the file and the line where it failed. Started from a terminal
  (`python msr_viewer.py`), the full text is printed there too.
- Feedback and sample files are welcome on [GitHub](https://github.com/manuel-kunisch/imspector-msr-viewer).

## Known limitations

- **ImSpector `.msr`**: reverse engineered from two files, then run over 589 files of ImSpector Pro 7.2.5 to 7.6.4
  from one lab (multi-channel scans and mosaics with up to 3 channels among them). FLIM / TCSPC and timelapse
  mosaics are not tested yet; other acquisition types may not work yet.
- Only 16-bit `.msr` data seen so far; 8- and 32-bit data are handled but untested.
- Some `.msr` header fields are still unknown (mostly zero); the reader reports them as `unknown_nonzero` when they
  are not zero ([MSR_FORMAT.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/MSR_FORMAT.md)).
- **Stitching** corrects translations only; no intensity or flat-field correction besides blending.
- The minimum and mean projections of a 3D mosaic whose tiles were shifted in z count the empty planes above or
  below a tile as 0: the minimum is then 0 there, and the mean is darker (the maximum is not affected).
- **Other formats** are tested with about 60 files, a few per format and variant; files from other instruments or
  software versions may still hold surprises. Mosaics of formats other than ImSpector `.msr` and CZI are not
  stitched (their tiles are an axis); CZI tiles are placed at their stored positions by the reader, without
  registration or blending. PicoQuant `.ptu` files are not read.
- *Export all stacks* and the Mosaic tab are ImSpector `.msr` functions.
- **3D view**, not in this version yet: drawing the opacity curve freely (it follows Min / Max with *Opacity γ*),
  and perspective projection.

**See also:** [Install](../getting-started/install.md) · [Performance and OpenGL](../3d/performance.md) ·
[Calibration](../formats/calibration.md) · [Menus and toolbar](menus.md) · [Keyboard shortcuts and mouse](shortcuts.md) ·
[About](../about.md)
