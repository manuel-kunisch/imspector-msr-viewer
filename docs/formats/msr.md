# ImSpector .msr files

ImSpector Pro 7.x (Miltenyi Biotec, formerly LaVision BioTec; e.g. on a TriM Scope) saves a measurement
workspace as one `.msr` file. Fiji and Bio-Formats reject these files; the viewer reads them directly, with every
stack, its calibration, frame times and every instrument setting. No ImSpector needed.

:::{figure} /info_tab.png
:alt: The Info tab of a two-channel heart z-stack: pixel size, field of view, z step, z scan, objective and the ImSpector display range, next to the composite image
:width: 90%

The Info tab of an ImSpector stack: pixel size, field of view, z step and the z scan (which drive, from where to
where, in which direction), the objective, and the display range set in ImSpector, all read from the `.msr` file.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| The file holds | The viewer shows it |
|---|---|
| Every stack of the workspace: each detector channel of each acquisition, copies such as `PMT[1]` too | the file list, e.g. *S3  PMT 450/50* |
| Axes X, Y and up to two more (Z, T, …) | the frame sliders |
| Pixel size, z step, frame interval, per-frame times | scale bar, slider labels, Info tab, every measurement and export |
| Source, channel id, metadata (date, measurement mode, objective, NA, immersion) | Info tab |
| Every setting at acquisition (one snapshot per stack) and the global settings | Settings tab: filter, compare two stacks |
| ImSpector's display range and zoom | Info tab *ImSpector display*; the *ImSpector* button of the Display tab applies the range |
| Mosaic tiles | one fused mosaic per channel, stitching in the Mosaic tab ([Mosaics](../mosaics/index.md)) |
| A compressed workspace | opened like any other `.msr` file |

Only for ImSpector `.msr` files:

- [mosaic stitching](../mosaics/stitching.md);
- *Export all stacks* with `metadata.json` ([Save and export](../export/saving.md#export-all-stacks));
- the command line `msr_reader.py` and `msr_mosaic.py` ([Command line](../export/cli.md));
- in [Tools ▸ Calibration…](calibration.md): the Q axis declaration, *Apply to* and *Restore recorded*.

Everything else (2D, 3D, measurements, Save TIFF, video) works for every format.

## How to open an .msr file

1. Drag the file (or a folder of files) onto the window, or use **File ▸ Open…** ({kbd}`Ctrl+O`).
2. The file list shows its stacks. A file with a mosaic opens its first fused mosaic; others open their first stack.
3. Click a stack. The Info tab shows what was recorded, the Settings tab every setting.
4. A ⚠ next to the file: the reader noticed something. The file's tooltip and the *Warnings* section of its
   Info tab say what.

:::{tip}
A workspace holds everything ImSpector kept in it: every acquisition (camera, PMT, resonant scanner), repeats and
copies. Stacks of the same detector (`PMT` and `PMT[1]`) are repeats or copies, not two channels.
:::

## What is read

### Stacks and axes

- **One stack per detector channel** of each acquisition. Label: list number, detector or source, and
  ImSpector's channel name, e.g. *S3  PMT 450/50*; a mosaic tile also gets its position, *S10  PMT 450/50 · x1 y1*.
- **Sources** as ImSpector names them: *Camera*, *PMT*, *ResonantPMT*.
- **Axes**: X and Y, plus the dimensions of size > 1. Each gets a letter from ImSpector's label, the first rule
  that fits:

| ImSpector label contains | Axis |
|---|---|
| tcspc, tdc, lifetime, flim | H (lifetime) |
| lambda, wavelength, spectr | E (wavelength) |
| channel | C |
| a last word X, Y, Z or T (*xyz-Table Z*, *Time T*) | X, Y, Z, T |
| tile, mosaic | R |
| angle / phase / time | A / P / T |
| anything else (e.g. *Python Ax*) | Q: unknown, see [below](#an-axis-without-a-name-q) |

- A letter that is taken already becomes the next free one of Q, Z, T, C.
- **Data types**: the bytes per pixel follow from where the pixel block must end. 2 bytes: uint16 (all files
  seen so far); 1: uint8; 8: float64; 4: float32 or uint32, guessed from the bit pattern, with a warning
  *stack N: 4 bytes/pixel, guessed float32* (or *uint32*).

### Calibration and time

| Value | From the file |
|---|---|
| Pixel size | x and y length (the field of view) ÷ pixels |
| Z step | z length ÷ (planes − 1): see [The z step](#the-z-step-length-over-n-1) |
| Frame interval | the median interval of the per-frame times; without them, the T length ÷ frames |
| Per-frame times | stored per stack (seconds); the T slider shows the time since the first frame |
| Z scan | the device that drove z, start → end, direction and planes (Info tab *Z scan*) |
| Stage position of a tile | the X / Y offset of each tile (µm), used to place it in the mosaic |

### Metadata and settings

- **Info tab** of a stack: *Acquisition* (source, channel id, date, instrument and measurement mode),
  *Geometry*, *Objective*, *ImSpector display*, *User*, *File* (pixel data, settings in the snapshot, header
  parse). Of the file: compression, format version, ImSpector version, stacks, mosaics, global settings.
- **Settings tab**: the snapshot of all settings the stack was acquired with, the other stacks' snapshots,
  *Global settings (file)* and the workspace's property sets. Filter by a word, or compare two stacks.
- **PCO camera**: the time stamp a PCO camera writes into the first 14 pixels of each frame is decoded (Info tab
  *PCO camera*: first frame time and image counter).

:::{figure} /settings_compare.png
:alt: The Settings tab comparing a z-stack with a single image of the same file, filtered for z-Stepper: six settings with their differing values side by side
:width: 85%

The Settings tab compares two stacks of one file: here only the settings that differ and contain *z-Stepper*,
among them the z device's range (*ZPosMin*, *ZPosMax*, *ZLen*), its planes (*ZRes*) and the axis it drove
(*FirAxis*).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

See [Metadata: Info and Settings tabs](../viewing/metadata.md).

### Mosaics

ImSpector stores a mosaic (*2D Mosaic*, *3D Mosaic*) as one stack per tile and channel. The viewer finds the
tiles by ImSpector's loops over the stage positions and adds one fused mosaic per channel, at the stage
positions; the Mosaic tab stitches them.

:::{figure} /mosaic_tiles.png
:alt: A 4 × 4 mosaic with 3 channels: the fused mosaics first in the list, the Tiles group, the notice in the status bar, Composite, and Save TIFF (3 channels)
:width: 100%

A 4 × 4 mosaic with three channels: one fused mosaic per channel first in the list, the 48 single tiles in the
*Tiles* group, and the status bar saying what the file holds.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

See [Mosaics](../mosaics/index.md) and [Stitching](../mosaics/stitching.md).

## Versions tested

| ImSpector Pro | Tested with |
|---|---|
| 7.6.4 | camera, PMT and resonant scanner timelapse, compressed files, mosaics of z-stacks with up to 3 channels |
| 7.2.5 | a 3D mosaic of 10 × 3 tiles with 2 channels |
| 7.3.6 | the stack headers are read |

- Developed on two files, then run over 589 files of ImSpector Pro 7.2.5 to 7.6.4 from one lab.
- Not tested yet: FLIM / TCSPC data and timelapse mosaics. Only uint16 data seen so far; 8-bit and 32-bit data
  are handled but untested.
- A header the reader does not know: the pixels are found by their structure instead (Info *Header parse*:
  *scanned*), with a warning.

## Compressed files

ImSpector can save a workspace compressed. Such a file starts with `spc` and holds one zlib stream.

- Opened like any other `.msr` file: inflated once into a temporary file, then memory-mapped.
- The temporary file is removed when you close the file (also after a crash).
- Info tab, *File*: *Compression: zlib ('spc' container), N MB inflated into a temporary file*.
- The 85 MB sample (114 MB inflated) opens in about a second.
- A broken or cut-off file: an error (*compressed data are corrupt after … inflated bytes*, *compressed data are
  truncated*) or, when something could be read, the warning *compressed data end early: the file is incomplete*.

## The z step: length over N-1

ImSpector records the z length **from the first plane to the last**. The step is that length divided by the
planes **minus one**:

| Recorded | Planes | Z step |
|---|---|---|
| 10 µm | 51 | 10 / 50 = **0.2 µm** |
| 74 µm (142.982 → 216.982 µm, the picture at the top) | 38 | 74 / 37 = **2 µm** |

- The x and y lengths are the field of view: pixel size = length ÷ pixels.
- The measurement's axis config (*FirAxis* … *FthAxis*, and the device's *ZLen* / *ZRes*) is checked against the
  stack. A z axis without a label or length is filled in from it, with a warning; when both disagree, the stack's
  value is used, with a warning.
- A single plane: its recorded length.

:::{important}
ImSpector's own OME-TIFF export writes the z length ÷ planes as the z step: 0.196 µm instead of 0.2 µm for
10 µm over 51 planes. The viewer opens such TIFFs with the step of their `.msr` and says so in the Info tab
(*Metadata*). See [TIFF files](tiff.md#imspectors-own-ome-tiff-export).
:::

## Scanned upward: negative z length

ImSpector counts z downward (z > 0: the objective moves down). A negative z length means the stack was scanned
upward: its first plane is the deepest.

- The z step is the same; the planes keep the recorded order.
- The Info tab says so in *Z scan*, e.g. *(scanned upward)*.
- The 3D tab's *Flip upward scans* (kept between sessions) shows such stacks with the first plane on top. The 2D
  view and exports keep the recorded order. See [Flip upward scans](../3d/rendering.md#flip-upward-scans).

## An axis without a name (Q)

ImSpector sometimes records an axis without saying what it is, e.g. *Python Ax* of a z scan a script drove. The
viewer shows it as **Q**: no 3D view, no z projections, no z step.

1. Select the stack. The tooltip of the Q slider (and of the greyed-out *3D view* button) says *The file does not
   say what the axis 'Python Ax' (36 planes) is …*.
2. Click the orange link *set Z or T…* next to the Q slider (*set Z…* or *set T…* when the stack has the other
   axis already), or **Tools ▸ Calibration…**.
3. Choose *Z slices* (or *time points*) and click *OK*.
4. Confirm the warning with *OK*.

Q becomes Z, with the z step from its recorded length. Details: [Calibration](calibration.md#declare-a-q-axis).

## Abberior .msr files are another format

*Imspector* of Abberior Instruments is a different software. Its `.msr` files use Abberior's OBF format.

- The viewer tells them apart by their first bytes (`OMAS_BF`): Abberior files go to the OBF reader (obffile),
  every other `.msr` to the viewer's own ImSpector reader.
- An Abberior `.msr` is handled like the [other formats](other.md): tile scans as a tile axis (not stitched), no
  *Export all stacks*, values the file lacks can be set in Tools ▸ Calibration.

## Why other tools cannot read it

- **Bio-Formats** (8.4.0) looks for the word `CDataStack` in the first 32 bytes. ImSpector Pro 7.x files begin
  with the global settings list and `CDataStack` comes much later, so the file is rejected as an unknown format.
- **Compressed files** start with `spc` instead of the archive, so they were rejected as well.

## How the file is read

An `.msr` file is the ImSpector workspace written with Microsoft's MFC `CArchive` serialization: one continuous
stream of objects, without an offset table or markers, read front to back.

| Part | Holds |
|---|---|
| file version | e.g. 8 |
| global settings | every instrument setting (e.g. 571) |
| stack array | per acquisition and detector: a `CDataStack` (header, frame times, sizes, lengths, labels, **pixels**, settings snapshot) and a `CImageStack` (how ImSpector displayed it) |
| window layout, property sets | the workspace |

- The pixels are one raw block (X fastest), found by their length: the block must end exactly where the
  stack's settings list starts. The same check gives the bytes per pixel.
- The pixels are memory-mapped: only what is shown or saved is read (and one plane per stack for the
  thumbnails of the file list).
- Header fields that are still unknown are reported as `unknown_nonzero` when they are not zero.

The full byte layout, the open questions and why Bio-Formats fails:
[MSR_FORMAT.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/MSR_FORMAT.md) on GitHub.

## Messages

| Message | Meaning |
|---|---|
| *no image stacks found (not an ImSpector .msr file?)* | the file holds no stack array |
| *empty file* | 0 bytes |
| *stack array element i at offset n: …* (warning) | one stack could not be read; the reader goes on with the next |
| *header layout not recognised (…); pixel block located by structure scan* (warning) | an unknown header variant; the pixels were found by their structure |
| *stack N: 4 bytes/pixel, guessed float32* (warning) | 32-bit data: float or integer was guessed |
| *recorded as a mosaic, but its tiles were not recognised* (status bar) | the tiles are shown one by one, not fused |

**See also:** [Calibration](calibration.md) · [TIFF files](tiff.md) · [Other formats](other.md) ·
[Mosaics](../mosaics/index.md) · [Save and export](../export/saving.md) · [Command line and Python](../export/cli.md)
