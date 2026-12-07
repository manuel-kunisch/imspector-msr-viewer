# imspector-msr-viewer

**MSR Viewer: a free viewer and analysis tool for microscopy images, in 2D and 3D.** It began as the reader for
**ImSpector** `.msr` files of Miltenyi Biotec (formerly LaVision BioTec; ImSpector Pro 7.x, TriM Scope), which
Bio-Formats rejects ("Unknown file format"), and now opens a large variety of microscopy formats: TIFF, OME-TIFF
and ImageJ TIFF, Zeiss CZI and LSM, Leica LIF / LOF / XLEF, Nikon ND2, Olympus OIB / OIF / OIR, Abberior OBF,
Imaris IMS, DeltaVision, ICS and Becker & Hickl SDT, with native Python readers. No ImSpector, Fiji or Java needed.

> [!TIP]
> **📖 Documentation and tutorials: <https://manuel-kunisch.github.io/imspector-msr-viewer/>**
> step-by-step guides with pictures and GIFs for every feature, recipes for biologists, physicists and
> physicians, the [3D-script command reference](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/reference.html)
> and [all keyboard shortcuts](https://manuel-kunisch.github.io/imspector-msr-viewer/reference/shortcuts.html).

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

> [!NOTE]
> Independent project, not affiliated with or endorsed by Miltenyi Biotec. *Imspector* of Abberior Instruments
> is a different software: its `.msr` files use another format (OBF). The viewer tells them apart by their
> first bytes: Abberior files go to the OBF reader, every other `.msr` to the viewer's own ImSpector reader.

> **v0.9.0, in development.** Tested so far with ImSpector Pro 7.6.4 files (camera, PMT and resonant
> scanner timelapse, compressed files, mosaics of z-stacks with up to 3 channels) and 7.2.5 files (a 3D mosaic
> of 2 channels); the reader also reads the headers of 7.3.6 files. Other acquisition types may not work yet.
> The readers of other formats are tested with about 60 public and lab files ([Other formats](#other-formats)).
> What changed in each version: [CHANGELOG.md](CHANGELOG.md).

![The viewer with a two-channel z-stack in the 3D view, both channels merged by Composite](docs/3d_view.png)

## Highlights

### 3D view on the graphics card

Z-stacks and 3D mosaics as volumes, interactive and at full resolution where the graphics card allows it
(a Python port of the renderer of the Fiji plugin [3Dscript](https://github.com/bene51/3Dscript)): several
channels with their own colour or lookup table, five rendering algorithms, a light you place with shadows, an
oblique crop box, PNG snapshots and 360° videos.
[▸ 3D view in the docs](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/index.html)

![The liver stack turning once with the light fixed to the view: the lit side stays at the upper left, the shadows move over the nuclei](docs/3d_lighting_turn.gif)

### Large mosaics, stitched in 3D

The tiles of an ImSpector mosaic become one image per channel: placed at their stage positions or stitched
(every overlap registered in 2D or 3D, all shifts solved together, outliers dropped) and blended. Below, a
mosaic of 10 × 3 tiles of 833 × 833 × 124 voxels and two channels (about 10 GB), stitched in 3D and shown
in the 3D view. *Data: courtesy of Prof. Friedemann Kiefer, University of Münster.*
[▸ Mosaics in the docs](https://manuel-kunisch.github.io/imspector-msr-viewer/mosaics/index.html)

![A mosaic of 10 × 3 tiles with two channels, stitched in 3D, in the 3D view (data: courtesy of Prof. Friedemann Kiefer, University of Münster)](docs/mosaic_10x3_3d.png)

### 3D animations from plain sentences

Movies in the language of 3Dscript, e.g. `From frame 0 to frame 100 rotate by 360 degrees horizontally`, with
autocompletion, key frames recorded from the 3D view, a preview and export as MP4, PNG or TIFF frames.
[▸ Animation tutorial](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/index.html) ·
[▸ command reference](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/reference.html) ·
[▸ cookbook](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/cookbook.html)

![A 3D animation of the two-channel heart z-stack: one turn about the stack's own axis, a zoom, then channel 2 fades out](docs/3d_animation.gif)

```
From frame 0 to frame 90 rotate by 360 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
From frame 90 to frame 105 zoom by a factor of 1.3 ease
From frame 105 to frame 125 change channel 2 weight to 0
```

### Many microscopy formats

![Nine formats open at once (Imaris, Leica LIF, Zeiss CZI and LSM, Nikon ND2, Olympus OIR, DeltaVision, Abberior `.msr`, Becker & Hickl SDT): the three channels of an Imaris time series merged by Composite, and the Info tab with what the file recorded](docs/formats_overview.png)

Every channel of every image series becomes a stack with its pixel size, z step, frame times, channel names and
acquisition settings; planes are read when needed, so large files open at once.
[▸ File formats in the docs](https://manuel-kunisch.github.io/imspector-msr-viewer/formats/other.html)

### Measure and analyse in 2D

| | | |
|:-:|:-:|:-:|
| [![Binning, slab projection and gamma](docs/binning_2d.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/projections.html) | [![Orthogonal views](docs/ortho_2d.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/ortho.html) | [![Measure tab with a plot over z](docs/measure_2d.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/measure.html) |
| Projections, slabs, binning, gamma | Orthogonal views | Statistics, intensity over T / Z, ΔF/F0 |
| [![FFT window](docs/fft_2d.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/fft.html) | [![Line scan through two beads](docs/linescan.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/linescan.html) | [![A mosaic of 4 × 4 tiles with 3 channels](docs/mosaic_tiles.png)](https://manuel-kunisch.github.io/imspector-msr-viewer/mosaics/stitching.html) |
| FFT power spectrum | Line scan / correlation, PSF | Tiles, stitching, blending |

## Features

Each line links to its page in the [documentation](https://manuel-kunisch.github.io/imspector-msr-viewer/).

- [Open](https://manuel-kunisch.github.io/imspector-msr-viewer/getting-started/first-steps.html) `.msr`, TIFF
  and other microscopy files or whole folders by drag & drop; ImSpector files also when saved compressed
- [Zoom, pan, frame sliders, real-time playback](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/navigate.html)
  of timelapses (the recorded frame intervals, × speed) or at a fixed frame rate; scale bar
- [Contrast](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/contrast.html): histogram, Min / Max,
  ten lookup tables, display gamma
- [Composite](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/composite.html) (C): channels merged
  as in ImageJ, each with its own colour and levels, in 2D, 3D and the exports
- [Projections](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/projections.html) over Z or T
  (maximum, minimum, mean, sum, SD), slabs and running means, binning 2 × 2 to 16 × 16
- [Crop rectangle](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/crop.html) (tilted, for the
  exports) and [orthogonal views](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/ortho.html) (O)
- [Measure rectangle](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/measure.html) (M) with
  statistics, intensity over T / Z with ΔF/F0 and CSV;
  [FFT](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/fft.html) power spectrum
- [PSF analysis](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/psf.html) of beads (lateral and
  axial FWHM, 1/e, 1/e²) and [line scan / correlation](https://manuel-kunisch.github.io/imspector-msr-viewer/analysis/linescan.html)
  across stacks and files
- [Mosaics](https://manuel-kunisch.github.io/imspector-msr-viewer/mosaics/stitching.html): stage positions or
  stitched in 2D / 3D, blended, saved as one OME-TIFF / ImageJ TIFF per mosaic or one file for all channels
- [3D view](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/index.html) (3) with
  [lighting and shadows](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/lighting.html),
  [crop box](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/crop-box.html) and
  [360° video](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/export.html)
- [3D animation scripts](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/index.html) with
  autocompletion, [key frames](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/keyframes.html),
  preview and MP4 / PNG / TIFF export
- [Export](https://manuel-kunisch.github.io/imspector-msr-viewer/export/saving.html): OME-TIFF or ImageJ TIFF
  (bit-exact, with pixel size and frame times, plus `metadata.json`), PNG and clipboard with scale bar and
  time / z stamp, MP4 video in real time, frame times as text
- [All metadata](https://manuel-kunisch.github.io/imspector-msr-viewer/viewing/metadata.html): pixel size,
  frame times, objective and every acquisition setting (filter, compare two stacks)
- [Calibration](https://manuel-kunisch.github.io/imspector-msr-viewer/formats/calibration.html): fill in what a
  file lacks, or override wrong values recorded in an `.msr`, without changing the file
- [Command line and Python API](https://manuel-kunisch.github.io/imspector-msr-viewer/export/cli.html) for
  batch export and stitching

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
`pip install imagecodecs czifile liffile nd2 oiffile oirfile obffile h5py hdf5plugin mrc "sdtfile<=2026.12.4"` (imagecodecs
also opens LZW / JPEG compressed TIFFs, hdf5plugin LZ4-compressed Imaris files as Imaris 10 writes them). Without one, files of that format say which package they need.
Packages installed with `pip install --user` are seen by every environment of the same Python version and can
hide what an environment itself lacks.

### OpenGL for the 3D view

The 3D view needs OpenGL 3.3 (3.0 is accepted), which every graphics driver of the last decade provides
(macOS: OpenGL 4.1). Where OpenGL is missing or too old, for example over remote desktop or in a virtual
machine, the viewer says so when 3D is switched on. On Windows, the environment variable
`MSR_VIEWER_SOFTWARE_GL=1` then selects Qt's software renderer (Mesa llvmpipe, OpenGL 3.0), for example
`set MSR_VIEWER_SOFTWARE_GL=1` before starting `MSR_Viewer.exe`. It runs on the processor and is much slower
than a graphics card (often 10–100 times: fine for small stacks and occasional use). It works in the packaged
Windows app and with PyQt5 from pip, which include it (`opengl32sw.dll`). conda-forge's Qt is built for desktop
OpenGL only and ignores the variable (Anaconda's own Qt honours it only in an activated environment), and
macOS has no software renderer.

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
For a stack with frame times you choose next to the play button *real time* (with a speed factor) or *fixed
fps*; other stacks play at a fixed rate. File ▸ Export video writes the same as MP4. In real time each
frame is held for its recorded interval; the file itself has a constant frame rate (60 fps by default), so
it plays everywhere and the timing is exact to one video frame.

Everything else, step by step with pictures: the [documentation](https://manuel-kunisch.github.io/imspector-msr-viewer/), e.g. [first steps](https://manuel-kunisch.github.io/imspector-msr-viewer/getting-started/first-steps.html) and [keyboard shortcuts](https://manuel-kunisch.github.io/imspector-msr-viewer/reference/shortcuts.html).

## Other formats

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

## Command line and Python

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

More in the documentation: [command line and Python API](https://manuel-kunisch.github.io/imspector-msr-viewer/export/cli.html).

## Acknowledgement and citation

The 3D view is a port of the interactive renderer of 3Dscript by Benjamin Schmid, and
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
- In `.msr` files only uint16 data has been seen so far (8/32-bit data is handled but untested).
- Other formats are tested with about 60 files ([Other formats](#other-formats)), a few per format and
  variant; files from other instruments or software versions may still hold surprises. Mosaics of formats
  other than ImSpector `.msr` and CZI are not stitched (their tiles are an axis). PicoQuant `.ptu` files are not read.
  Orthogonal views and Intensity over Z of a stack that is read plane by plane (not memory-mapped) and larger
  than the file's plane cache (256 MB) read all its planes again for each click: about 0.2 s for 720 MB from
  a local disk.
- Some header fields are still unknown (mostly zero; see MSR_FORMAT.md). The reader reports them as
  `unknown_nonzero` when they are not zero.

## Data in the pictures

The pictures of the viewer here and in the documentation show:

- ImSpector `.msr` measurements of the heart, liver, Convallaria, bead and mosaic samples:
  © Manuel Kunisch, Bielefeld University
- The 10 × 3 mosaic of two channels (stitched, in 3D): courtesy of Prof. Friedemann Kiefer, University of
  Münster
- The files of other formats: public data of others, with author, source and license in the table under
  [Other formats](#other-formats) and in the [documentation's data credits](https://manuel-kunisch.github.io/imspector-msr-viewer/about.html#data-credits)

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
