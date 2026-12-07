# Command line and Python

Convert ImSpector `.msr` files to TIFF in batch, stitch mosaics on a server, or read any file the viewer opens
into numpy from your own scripts. Same readers, same results as in the viewer.

:::{figure} /mosaic_10x3_2d.png
:alt: A 10 × 3 tile, two-channel 3D mosaic stitched and shown as a maximum projection over Z, with the Mosaic tab's stitching summary and the Copy report button
:width: 100%

A 10 × 3 mosaic stitched in the Mosaic tab: *41 of 47 overlaps used (r 0.52–0.98), … max residual 0.77 px*.
The options shown (*3D: all planes*, search range auto, no z shift, min. correlation 0.30, default orientation)
are the defaults of `msr_mosaic.py --align`, which runs the same registration. *Copy report* puts on the
clipboard the text that `msr_mosaic.py --align --info` prints.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## At a glance

| Tool | Does | Files |
|---|---|---|
| `msr_viewer.py` | starts the viewer with the files or folders given | any format |
| `msr_reader.py` | exports every stack to OME-TIFF or ImageJ TIFF, with frame times and `metadata.json`; `--info` lists the contents | ImSpector `.msr` |
| `msr_mosaic.py` | fuses or stitches the mosaics, one TIFF per mosaic | ImSpector `.msr` |
| Python modules `msr_reader`, `msr_tiff`, `msr_formats`, `msr_mosaic` | stacks as numpy arrays, metadata, export, stitching | any format |

:::{important}
- The ready-to-run apps contain the viewer only.
- The command-line tools and the Python modules run from the source code: clone or download the
  [repository](https://github.com/manuel-kunisch/imspector-msr-viewer) and use a Python environment as in
  [Install](../getting-started/install.md).
- `msr_reader.py` and `msr_mosaic.py` need only numpy and tifffile; `msr_mosaic.py` uses scipy's Gaussian filter
  when it is installed (an FFT filter otherwise).
:::

## The viewer

```console
python msr_viewer.py                          # empty window
python msr_viewer.py cells.czi stack.ome.tif  # open these files
python msr_viewer.py D:\data\2026_12_01       # every supported file of the folder (not sub-folders)
```

Arguments starting with `-` are ignored. On Windows you can also drop files onto `MSR_Viewer.bat`: it starts the
viewer from the conda environment named `msr`, or from the one the environment variable `MSR_VIEWER_ENV` points to.

## msr_reader.py: .msr to TIFF

```console
python msr_reader.py FILE_OR_FOLDER [...] [-o OUTDIR] [--imagej] [--group auto|geometry|none]
                     [--compress zlib|lzw|zstd] [--timestamps] [--info]
```

| Option | Default | What it does |
|---|---|---|
| `FILE_OR_FOLDER …` | – | `.msr` files, or folders: every `.msr` in them (not in sub-folders) |
| `-o DIR`, `--outdir DIR` | next to each file | parent folder; each file gets its own `<name>_tiff` subfolder |
| `--imagej` | OME-TIFF | ImageJ hyperstacks (`.tif`) instead of OME-TIFF (`.ome.tif`) |
| `--group auto` | `auto` | merges only channels acquired together, as File ▸ Export all stacks does |
| `--group geometry` | | merges stacks of equal geometry acquired together, also with other settings or a detector's copies (equal time stamp) |
| `--group none` | | one file per stack |
| `--compress zlib\|lzw\|zstd` | none | lossless compression of the TIFFs |
| `--timestamps` | off | only the frame times as text (one value in s per line), no TIFFs |
| `--info` | off | only print what the file holds; writes nothing |

It writes what **File ▸ Export all stacks** writes (see [Export all stacks](saving.md#export-all-stacks)): the
TIFFs `S01_…`, `…_timestamps.txt` and `metadata.json` in `<name>_tiff/`. Fused mosaics are not written here: use
`msr_mosaic.py`, or the viewer.

```console
python msr_reader.py file.msr                       # OME-TIFFs, frame times + metadata.json into file_tiff\
python msr_reader.py D:\data\day1 -o D:\export      # every .msr of a folder; D:\export\<name>_tiff\ for each
python msr_reader.py file.msr --imagej              # ImageJ hyperstacks
python msr_reader.py file.msr --compress zlib       # smaller files, same pixels
python msr_reader.py file.msr --group none          # one file per stack
python msr_reader.py file.msr --timestamps          # only the frame times as text
python msr_reader.py file.msr --info                # only list what is inside
```

`--info` prints one line per file and one per stack (its index in ImSpector's stack array, source, channel id,
time, axes, shape, data type, pixel size, `dt=` frame interval, `[scanned]` when its header was not recognised),
then the warnings of the reader. For a compressed
3 × 3 mosaic (shortened):

```text
mosaic_10_perc_overlap_403um_fov.msr: format version 8, 571 global settings, 11 data stacks, zlib-compressed (85.2 MB -> 113.9 MB)
  #0  ResonantPMT  ResonantPMT:0:0:0  17:20:45  YX    512x512          uint16   0.2892 um/px
  #2  PMT - xyz-Table[0] - xyz-Table[0] PMT:0:4:0          17:46:32  ZYX   22x512x512       uint16   0.7886 um/px
  #4  Camera       Camera:0:0:0       17:33:59  YX    2048x2048        uint16   0.234 um/px
  …
```

- **Exit code**: 1 when a file could not be read (the error goes to stderr), else 0. *no .msr files found* when
  the inputs hold none.
- **A file that cannot be written** is reported as `ERROR <name>: …`; the others are still written.
- **Only ImSpector `.msr`**: TIFF, CZI and the other formats (and Abberior `.msr` files) are saved from the viewer
  (*Save current stack as…*) or with the Python API below.
- **Compression**: `zlib` works with tifffile alone; `lzw` and `zstd` need the imagecodecs package
  (`pip install imagecodecs`).

## msr_mosaic.py: fuse and stitch mosaics

```console
python msr_mosaic.py FILE.msr [...] [--align] [--blend linear|average|max|overwrite]
                     [--source auto|max|volume] [--z-shift N] [--min-r R] [--subpixel] [--imagej]
                     [-o OUTDIR] [--info]
```

| Option | Default | What it does | In the Mosaic tab |
|---|---|---|---|
| `FILE.msr …` | – | one or more ImSpector `.msr` files | |
| `--align` | off: stage positions | register the overlaps (stitch) | *Stitch: align the overlapping tiles* |
| `--blend` | `linear` | `linear` (feather across the overlap), `average`, `max`, `overwrite` (later tiles on top, hard seams) | *Blending* |
| `--source` | `auto` | `volume`: all planes (3D); `max`: the maximum projection; `auto`: 3D for z-stacks | *Use* |
| `--z-shift N` | 0 | allowed z shift between tiles, in planes (3D registration only; 0 or more) | *Z shift* |
| `--min-r R` | 0.3 | minimum overlap correlation of a used link | *Min. correlation* |
| `--subpixel` | off | place tiles with sub-pixel accuracy (interpolated) | *Sub-pixel placement* |
| `--imagej` | OME-TIFF | ImageJ hyperstack TIFF | |
| `-o DIR`, `--outdir DIR` | next to each file | output folder (created if needed) | |
| `--info` | off | only print the mosaics (and the registration); writes nothing | *Copy report* |

- **One file per mosaic**, i.e. per channel: `<name>_M01_mosaic_<detector>_<stitched|stage>_<blend>.ome.tif`,
  e.g. `<name>_M01_mosaic_PMT_0_4_stitched_linear.ome.tif`. For all channels in one file, use the viewer's
  *Save TIFF (N channels)…* or the Python API.
- **Fixed on the command line**: the search range (auto: the overlap width) and the orientation (the default,
  stage X →, stage Y ↑). Other choices: Mosaic tab, or Python.
- **Exit code** 1 when a file failed; *<file>: no mosaic found* for a file without a mosaic.

```console
python msr_mosaic.py file.msr --info                       # list the mosaics and their tiles, write nothing
python msr_mosaic.py file.msr --align --info               # stitch and print every overlap, write nothing
python msr_mosaic.py file.msr --align                      # stitched (3D for z-stacks), linear blend, OME-TIFF
python msr_mosaic.py file.msr --align --source max         # faster: registration on the maximum projection
python msr_mosaic.py file.msr --align --min-r 0.2          # also use overlaps with r from 0.2 on
python msr_mosaic.py file.msr --blend overwrite            # stage positions, hard seams: to inspect the overlaps
python msr_mosaic.py file.msr --align --z-shift 3 -o D:\export   # tiles may lie up to 3 planes apart in z
```

The report (`--info`, and *Copy report* in the Mosaic tab) gives the mosaic, every tile with its stage position
and its position in the mosaic (x, y in px, z in planes), and with `--align` the registration and every overlap
(nominal and measured shift, r, used or not, residual, note). The 3 × 3 sample stitched in 3D (shortened):

```text
Mosaic 3 x 3  PMT:0:4: 9 tiles of 22 x 512 x 512 (ZYX), 0.7886 µm/px, layout aligned, blend linear
  x0 y0    S2   stage (491.23, 543.09) µm  ->  x    24.32  y     0.33  z  0.00
  x1 y0    S4   stage (854.60, 543.09) µm  ->  x   491.71  y    10.80  z  0.00
  …
  registration: 12 of 12 overlaps used (r 0.37–0.87), tiles moved by up to 23.8 µm relative to their stage positions, max residual 0.59 px; source: 3D volume
      x0 y0 -> x1 y0   nominal ( +460.80,    +0.00)  measured ( +467.37,   +10.52, -0.00)  r  0.87  used  residual 0.07
      x0 y0 -> x0 y1   nominal (   +0.00,  +460.80)  measured (  -11.29,  +466.46, -0.00)  r  0.63  used  residual 0.13
  …
```

:::{tip}
In a Windows console, µm may print as `?` or `�`. Set the console to UTF-8 first: `$env:PYTHONIOENCODING = "utf-8"`
in PowerShell, `set PYTHONIOENCODING=utf-8` in cmd.
:::

How the registration works and what the numbers mean: [Stitching](../mosaics/stitching.md).

## Python: ImSpector .msr

```python
from msr_reader import MSRFile

with MSRFile("file.msr") as msr:            # also files ImSpector saved compressed
    print(msr.summary())                     # what msr_reader.py --info prints
    for s in msr.stacks:
        print(s.source, s.channel_id, s.axes, s.shape, s.dtype)
        print(s.pixel_size, s.step("Z"), s.time_increment)   # µm, µm, s (None when unknown)
        data = s.asarray()                   # read-only numpy memmap with axes s.axes; nothing is read yet
        plane = data[10]                     # e.g. plane 10 of a ZYX stack: only this plane is read
```

Call `asarray()` inside the `with` block: for a compressed file it raises `ValueError: … was closed` afterwards.

| `MSRFile` | Holds |
|---|---|
| `stacks` | the stacks (`DataStack`), one per detector channel of each acquisition |
| `properties`, `labels` | the global instrument settings and their names |
| `views`, `property_sets` | ImSpector's display objects and property sets |
| `warnings`, `compression` | what the reader noticed; the compression of the file |
| `summary()`, `to_dict()` | the `--info` text; what `metadata.json` holds (without `exports` and `grouping_notes`) |

| `DataStack` | Holds |
|---|---|
| `source`, `channel_id`, `time`, `name` | e.g. `PMT`, `PMT[1]:0:4:0`, `17:46:32` |
| `axes`, `shape`, `dtype` | e.g. `ZYX`, `(22, 512, 512)`, `uint16` |
| `pixel_size`, `step("Z")`, `time_increment` | x and y pixel size (µm), z step (µm), frame interval (s) |
| `timestamps` | per-frame times in s, as stored (empty when there are none) |
| `meta`, `properties` | ImSpector's metadata and the settings at acquisition |
| `offsets`, `z_scan` | stage position of a tile; the z device, start, end and direction |
| `asarray()` | the pixels as a read-only memory map |
| `set_calibration(pixel_size=, z_step=, frame_interval=, q_as=)`, `restore_calibration()` | as [Tools ▸ Calibration](../formats/calibration.md), in memory only |

Functions of `msr_reader`: `export(path, outdir=None, imagej=False, group="auto", compression=None)` does what
the command line does; `export_group(file, stacks, path, imagej=False)` writes one TIFF (several stacks as its
channels); `write_timestamps(stack, path)` writes the frame times.

## Python: TIFF and the other formats

`msr_tiff` reads the TIFF family, `msr_formats` the other formats; their stacks have the same interface as above.

```python
import msr_formats as mf
import msr_tiff as mt
import msr_reader as mr

with mf.FormatFile("cells.czi") as f:       # CZI, LIF, ND2, OIB / OIR, OBF, IMS, DV, ICS, SDT
    for s in f.stacks:                       # one stack per channel of every image series
        print(s.channel_id, s.axes, s.shape, s.pixel_size, s.step("Z"))
        plane = s.asarray()[0]               # planes are read when indexed
    mr.export_group(f, [f.stacks[0]], "cells_S1.ome.tif")   # as File ▸ Save current stack as…

with mt.TIFFFile("stack.ome.tif") as f:     # TIFF, OME-TIFF, ImageJ TIFF, LSM, STK, BigTIFF
    print(f.kind, f.summary())               # kind: 'OME-TIFF', 'ImageJ TIFF', 'Zeiss LSM' or 'TIFF'
```

- `s.asarray()` is a memory map or an array that reads planes on demand: index it (ints, slices, `...`);
  `numpy.asarray(s.asarray())` reads everything.
- A file of a format whose package is missing raises an error that names the package; see
  [Other formats](../formats/other.md#missing-packages).

## Python: mosaics

```python
from msr_reader import MSRFile
import msr_reader as mr
import msr_mosaic as mm

with MSRFile("mosaic.msr") as msr:
    mosaics = mm.find_mosaics(msr)                   # one per channel (detector) and acquisition
    m = mosaics[0]
    print(m.title, m.nx, m.ny)                       # Mosaic 3 × 3  PMT:0:4 3 3
    reg = m.register(mm.RegistrationOptions(source="volume"))   # measure: does not move the tiles
    print(reg.summary)                               # '12 of 12 overlaps used (r 0.37–0.87), …'
    m.set_registration(reg)                          # apply: the mosaic is now stitched
    m.set_blend("linear")                            # 'linear', 'average', 'max' or 'overwrite'
    plane = m.stack.asarray()[10]                    # fused plane 10, composed from the tiles on demand
    print(mm.report(m))                              # the text msr_mosaic.py --info prints
    for other in mosaics[1:]:
        other.copy_layout(m)                         # as Apply to all channels (same tiles needed)
    mr.export_group(msr, [x.stack for x in mosaics], "mosaic.ome.tif")   # all channels in one file
```

| `RegistrationOptions` | Default | Meaning | Mosaic tab |
|---|---|---|---|
| `source` | `"auto"` | `"volume"` (all planes, 3D), `"max"` (maximum projection), `"plane"`; auto: 3D for z-stacks | *Use* |
| `plane` | `()` | index of the leading axes for `"plane"` | |
| `max_shift_um` | `0.0` | search range around the stage position in µm; 0: the overlap width | *Search range* |
| `max_z_shift` | `0` | allowed z shift between tiles in planes (`"volume"` only) | *Z shift* |
| `min_r` | `0.3` | overlaps with a lower correlation are not used | *Min. correlation* |
| `consistency` | `True` | check every link against the other links of its grid step | (always on) |
| `max_residual_px` | `3.0` | links that disagree more with the solution are dropped | (Python only) |
| `coarse_sigma` | `8.0` | high-pass filter: background removed above this scale (px) | (Python only) |

Also in `msr_mosaic`: `Mosaic.set_layout("stage" | "aligned")`, `set_subpixel(True)`, `set_orientation(o)` with
`ORIENTATIONS`, `detect_orientation(mosaic)` (mean r per orientation, best first), `BLEND_MODES`.

**See also:** [Save and export](saving.md) · [Stitching](../mosaics/stitching.md) ·
[ImSpector .msr](../formats/msr.md) · [Other formats](../formats/other.md) · [Install](../getting-started/install.md)
