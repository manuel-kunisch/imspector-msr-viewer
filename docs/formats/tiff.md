# TIFF, OME-TIFF, ImageJ TIFF, LSM, STK, BigTIFF

The TIFF family opens like any other file: every channel of every image series becomes a stack, with the pixel
size, z step, frame interval and frame times the file records: TIFFs from Fiji, from microscope software and
cameras, or the TIFFs this viewer writes.

:::{figure} /formats_lsm_4d.gif
:alt: A Zeiss LSM timelapse z-stack in the 3D view, changing from one time point to the next
:width: 70%

A Zeiss `.lsm` file (2 channels × 21 planes × 19 time points) read by the TIFF reader: voxel size, frame times and
channel names come from the LSM metadata, so the 3D view plays the recorded time points (about 26 s apart). Both
channels of this sample file hold the same data, hence the yellow.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
:::

## At a glance

| File | Extensions | Calibration and times from |
|---|---|---|
| OME-TIFF | `.ome.tif`, `.tif`, `.tiff` | the OME-XML: pixel size, z step, frame interval, per-plane times (`DeltaT`), channel names, date, objective |
| ImageJ TIFF | `.tif`, `.tiff` | ImageJ's `unit` with the resolution tags, `spacing`, `finterval` |
| Zeiss LSM | `.lsm` | the LSM metadata: voxel sizes, time interval, time stamps, channel names |
| MetaMorph STK | `.stk` | opens as a TIFF |
| BigTIFF | `.btf`, `.tf8`, `.tf2` (or any of the above) | as its kind; Info shows e.g. *OME-TIFF (BigTIFF)* |
| Plain TIFF | `.tif`, `.tiff` | the resolution tags, only in cm, mm or µm |

- The Info tab's *Format* row says which kind was found: *OME-TIFF*, *ImageJ TIFF*, *Zeiss LSM* or *TIFF*.
- Its *Metadata* row lists what was used, e.g. *OME-XML*, *ImageJ*, *LSM metadata (CZ_LSMINFO)*, or *TIFF tags only*.
- What a file lacks can be set in [Tools ▸ Calibration…](calibration.md).

## How to open a TIFF

1. Drag the file onto the window, or **File ▸ Open…** ({kbd}`Ctrl+O`): the filter *TIFF files* lists
   `.tif .tiff .lsm .stk .btf .tf8 .tf2`.
2. Each channel appears as its own stack; *Composite* ({kbd}`C`) merges the channels of a series.
3. Check the Info tab: pixel size, z step, frame interval. *not in the file (Tools ▸ Calibration)* means none was
   found.
4. Pages without axis information are taken as Z slices: the Info tab says so in *Frames*. A timelapse? Set
   *Frames are: time points* in **Tools ▸ Calibration…** ([below](#pages-without-axis-information)).

## Where calibration and frame times come from

The first source the file has wins:

| Order | Source | Pixel size | Z step | Frame interval | Per-frame times |
|---|---|---|---|---|---|
| 1 | OME-XML | `PhysicalSizeX` / `Y` | `PhysicalSizeZ` | `TimeIncrement` | `DeltaT` of the planes |
| 2 | ImageJ metadata | resolution tags in ImageJ's `unit` | `spacing` | `finterval` (+ `tunit`) | – |
| 3 | LSM metadata (only without OME and ImageJ) | `VoxelSizeX` / `Y` | `VoxelSizeZ` | `TimeIntervall` | `TimeStamps`, from the first frame |
| 4 | TIFF resolution tags | when the unit is cm, mm or µm | – | – | – |

- Units are converted to µm and s.
- Without a pixel size in the OME or ImageJ metadata, the resolution tags are tried.
- **Per-frame times** of an OME-TIFF are taken when every T frame has a `DeltaT` (of its first z plane).
- **Resolution tags in inches** (or without a unit) are a print resolution, not a calibration: ignored. So is a
  value above 100 µm per pixel (72 dpi stored per cm, and the like).
- **Channel names**: OME `Channel Name`, the LSM channel names, or the names an export of this viewer stored.

### ImageJ TIFF without spacing

ImageJ writes `spacing` only when the z step is not 1. A calibrated ImageJ TIFF without it has a z step of
**1 unit**, as Fiji shows it. The Info tab's *Metadata* row says *ImageJ: no z spacing in the file, 1 micron
(ImageJ's default)*, with the unit the file names.

### ImSpector's own OME-TIFF export

ImSpector's OME-TIFF export writes the z length ÷ planes as `PhysicalSizeZ`, but its z length runs from the first
plane to the last ([The z step](msr.md#the-z-step-length-over-n-1)).

- The viewer recognises these files (ImSpector's `CustomAttributes` with the z length) and uses
  length ÷ (planes − 1), the step of the `.msr`: 0.2 µm, not 0.196 µm, for 10 µm over 51 planes.
- The Info tab's *Metadata* row says so: *z step … = ImSpector's z length … over n steps; its OME-TIFF export
  writes length / planes = …*.
- Other OME-TIFFs are left alone.

### TIFFs saved by this viewer

**File ▸ Save current stack as…** stores the metadata and settings of its source (for an `.msr`: every
ImSpector setting) in the TIFF (an OME map annotation, or ImageJ's *Info*). Opened again, such a TIFF shows the same Info and Settings tabs as its source; the
*Metadata* row says *ImSpector metadata (msr_reader export)*.

## Series and channels

- **Every image series** of the file is read, except the reduced levels of a pyramid.
- **Every channel and every colour sample** of a series becomes a stack, like the detectors of an `.msr`.
- **Names**: the channel name of the file; an RGB image gives *R*, *G*, *B* (and *A*); unnamed channels *C1*,
  *C2* …
- **Axes** tifffile recognises: Z, T, lambda (E), lifetime (H), tile (R), angle (A), phase (P).
- **Pixel types**: 8- to 64-bit integers and floats; 1-bit images as uint8. Complex data cannot be opened.

## Pages without axis information

A multi-page TIFF that does not say what its pages are (no OME-XML, no ImageJ hyperstack):

- The pages are taken as **Z slices**, as ImageJ and Bio-Formats do (as time points when the file has Z already).
- Info tab, *Frames*: *taken as Z slices (the file has no axis information; Tools ▸ Calibration)*.
- A second unlabelled axis is shown as Q (*Frame*).

To make them time points:

1. Select the stack and open **Tools ▸ Calibration…**.
2. Set *Frames are* to *time points*; type the *Frame interval* (s) and the *Pixel size* if you know them.
3. Keep *Apply to all N stacks of this file* ticked for all channels. Click *OK*.

The setting holds until you close the file. **File ▸ Save current stack as…** writes it into the TIFF.
See [Calibration](calibration.md#turn-tiff-pages-into-time-points).

## Compression and pixel access

The Info tab's *Pixel data* row says how the pixels are read:

| *Pixel data* | When | What it means |
|---|---|---|
| *memory-mapped* | uncompressed, one block | nothing is loaded; planes are read when shown |
| *memory-mapped (page by page)* | uncompressed pages at a constant spacing, as cameras write them | the same |
| *read into memory* | compressed, scattered, big-endian or packed-bit data | the whole series is read into memory when first needed |

- **Compressed TIFFs** (LZW, JPEG and others; zlib / Deflate also works without) need the Python package
  imagecodecs. The apps include it. From Python: `pip install imagecodecs`; without it the error message ends
  with *(pip install imagecodecs)*.
- **Limit**: a series that must be read into memory and is larger than 8 GiB is not read (*… GB of compressed or
  scattered pixel data is too much to read into memory; save the file uncompressed*). Uncompressed files of any
  size are memory-mapped.

## Saving again

- **File ▸ Save current stack as…** ({kbd}`Ctrl+S`) writes any TIFF stack as OME-TIFF or ImageJ TIFF, with the
  values set in Tools ▸ Calibration; with Composite on, the ticked channels in one file.
- **Export all stacks** is for ImSpector `.msr` files only.
- Details, file names and what the TIFF contains: [Save and export](../export/saving.md#save-current-stack-as).

## Metadata in the Settings tab

The Settings tab lists the file's metadata under *File metadata  (TIFF tags, ImageJ, OME)*:

| Entry | Holds |
|---|---|
| `TIFF <tag>` | every TIFF tag of the first page (not the offsets and tables) |
| `ImageJ <key>` | ImageJ's metadata |
| `OME <path> <attribute>` | the OME-XML, flattened (up to 3000 entries) |
| `LSM <key>` | the LSM metadata |

Filter by a word, e.g. `Physical` or `spacing`, to see where a value came from.

## Messages

| Message | Meaning |
|---|---|
| *no readable image data (…)* | no series could be read; the reason is in brackets |
| *series i (axes shape): …* (warning) | one series could not be read; the others open |
| *… (pip install imagecodecs)* | compressed data and no imagecodecs |
| *… pixels are not supported* | complex or other unusual pixel types |
| *unsupported axis order …*, *no image plane in axes …* | the planes are not Y × X |
| *OME-XML could not be parsed: …*, *LSM metadata could not be read: …* (warnings) | the pixels open without that metadata |

**See also:** [Calibration](calibration.md) · [ImSpector .msr files](msr.md) · [Other formats](other.md) ·
[Save and export](../export/saving.md) · [Metadata: Info and Settings tabs](../viewing/metadata.md)
