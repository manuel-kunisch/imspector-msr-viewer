# Other microscopy formats

Zeiss CZI, Leica LIF / LOF / XLEF, Nikon ND2, Olympus OIB / OIF / OIR, Abberior OBF, Imaris IMS, DeltaVision, ICS
and Becker & Hickl SDT files open like TIFF and `.msr` files, with the viewer's tools: 2D and 3D, projections,
crop, measurements, PSF, line scan, video and Save TIFF. They are read by native Python packages, not by
Bio-Formats: no Java.

:::{figure} /formats_overview.png
:alt: Nine files of different formats open in one list, the three channels of an Imaris time series merged by Composite, and the Info tab
:width: 100%

Nine formats open at once (Imaris, Leica LIF, Zeiss CZI and LSM, Nikon ND2, Olympus OIR, DeltaVision, Abberior
`.msr`, Becker & Hickl SDT). Shown: the three channels of an Imaris time series merged by Composite, and the Info
tab with what the file recorded: channel, acquisition time, pixel size, frame interval, objective, microscope and
wavelengths. The *Pixel data* row says how the planes are read. The other files in the list: [Data credits](../about.md#public-data-of-others).
<span class="credit">Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>
:::

## At a glance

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

- Zeiss LSM and the TIFF family: [TIFF files](tiff.md). ImSpector `.msr`: [ImSpector .msr files](msr.md).
- An ICS file in two parts: open the `.ics`; its `.ids` data file is found.
- An Abberior `.msr` is told apart from an ImSpector `.msr` by its first bytes ([more](msr.md#abberior-msr-files-are-another-format)).

## Gallery

:::::{grid} 1 1 2 2
:gutter: 3

::::{grid-item}
:::{figure} /formats_lif_neuron_3d.png
:alt: A Leica LIF z-stack of a neuron with four channels in the 3D view with Composite, the series and channel names in the file list
:width: 100%

A Leica `.lif` z-stack of a neuron with 4 channels (DAPI, ALEXA 488, 546 and 647) in the 3D view with Composite;
the series and channel names in the list come from the file.
<span class="credit">Data: Peter Zentis, Zenodo 6606445 (https://doi.org/10.5281/zenodo.6606445), CC BY 4.0</span>
:::
::::

::::{grid-item}
:::{figure} /formats_czi_biofilm_3d.png
:alt: A Zeiss CZI z-stack of a bacterial biofilm with three FISH channels in the 3D view
:width: 100%

A Zeiss `.czi` z-stack with 3 channels (Cy5, Cy3 and FAM probes, FISH of a bacterial biofilm) in the 3D view.
<span class="credit">Data: Faizan Ahmed Sadiq, Zenodo 10659514 (https://doi.org/10.5281/zenodo.10659514), CC BY 4.0</span>
:::
::::

::::{grid-item}
:::{figure} /formats_czi_airyscan_3d.png
:alt: The 3D view of a Zeiss Airyscan z-stack: a neuron nucleus in green with magenta and white foci, and the 3D tab with the two channels
:width: 100%

A Zeiss LSM 900 Airyscan `.czi` z-stack (2 channels, 44 nm pixels, 27 planes 0.18 µm apart) of a cultured
neuron's nucleus in the 3D view: HaloTag-MeCP2 stained with JFX549 (magenta) and DNA stained with SiR-DNA (green).
<span class="credit">Data: Claudia Cattoglio, Carlo Vetralla, Zenodo 7011051 (https://doi.org/10.5281/zenodo.7011051), CC BY 4.0</span>
:::
::::

::::{grid-item}
:::{figure} /formats_oif_brain_3d.png
:alt: The 3D view of an Olympus OIF two-photon stack of a cleared mouse brain, cropped to a block in which neurons float above a bright curved layer
:width: 100%

An Olympus FluoView `.oif` stack (FV1000MPE two-photon) of a SeeDB-cleared Thy1-YFP-H mouse hemi-brain: 241
planes 25 µm apart, 6 mm deep. The crop box shows planes 33–63 (0.8–1.55 mm deep) with the Fire lookup table;
YFP-labelled neurons appear as bright spots above a densely labelled layer.
<span class="credit">Data: Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai, SSBD 25-Ke-SeeDB (https://ssbd.riken.jp/database/project/25), CC BY 4.0</span>
:::
::::

::::{grid-item}
:::{figure} /formats_lif_live.gif
:alt: A Leica live-cell timelapse playing in the 2D view, red mitochondria moving among green and blue signal while the T slider and time stamp advance
:width: 100%

A Leica `.lif` live-cell timelapse (TCS SP8, 3 channels, 61 frames every 5 s) playing in 2D with Composite at
real time × 50, binned 2 × 2. Red: mitochondria (mitoBFP), green: Drp1-GFP, blue: ER (KDEL-RFP); the mitoBFP
signal bleaches during the 5 minutes.
<span class="credit">Data: Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley, Zenodo 4648097 (https://doi.org/10.5281/zenodo.4648097), CC BY 4.0</span>
:::
::::

::::{grid-item}
:::{figure} /formats_lsm_4d.gif
:alt: A Zeiss LSM timelapse z-stack in the 3D view, changing from one time point to the next
:width: 100%

A Zeiss `.lsm` file with z and time (2 channels × 21 planes × 19 time points): the 3D view follows the T slider
and plays the recorded frame times (about 26 s apart). Both channels of this sample file hold the same data,
hence the yellow.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
:::
::::
:::::

## How to open a file

1. Drag the file (or a folder) onto the window, or use **File ▸ Open…** ({kbd}`Ctrl+O`). The file dialog has a
   filter per format.
2. Every channel of every image series is a stack. With several series the label names the series and the
   channel, e.g. *S2  Cell 1 Dendrites zoom 1.5 · ALEXA 488* (the neuron in the gallery above).
3. Select a stack. The Info tab shows the calibration, objective and wavelengths; its *Metadata* row says how
   each value was found.
4. A missing value: set it in [Tools ▸ Calibration…](calibration.md). A missing package: see
   [below](#missing-packages).

## What becomes a stack

- **Every channel and every RGB sample** of every image series is a stack, as for TIFFs. Unnamed channels are
  *C1*, *C2* …, colour samples *R*, *G*, *B* (*A*).
- **The channels of one series** belong together: *Composite* merges them, and Tools ▸ Calibration applies to all
  of them by default.
- **Calibration** in µm and s: pixel size, z step (the distance between planes), frame interval.
- **Per-frame times** are used when there is one per frame, all valid and not decreasing. Otherwise the frame
  interval is used, and the *Metadata* row says *time stamps not usable (missing, constant or decreasing)*.
- **Metadata**: channel names, emission and excitation wavelengths, channel colour, objective (name, NA,
  immersion, magnification) and acquisition date in the Info tab (*Objective*, *Acquisition settings*); the
  series' metadata and the file's metadata in the Settings tab.
- **Axes**: T, Z, C (channel), RGB samples, H (lifetime / TCSPC bins), E (wavelength, lambda scans), R (tiles,
  stage positions), A (angle), P (phase), Q (other).

## How planes are read

Opening reads the metadata and one plane per stack for its thumbnail. All other planes are read when they are
shown, projected, loaded into 3D or saved, so large files open at once. The Info tab's *Pixel data* row says how:

| *Pixel data* | Formats | What it means |
|---|---|---|
| *memory-mapped* | uncompressed LIF / LOF, OBF, DeltaVision, ICS | read straight from the file, nothing copied |
| *read plane by plane* | the others | each plane is read when needed |
| *read plane by plane, decoded planes kept in a temporary file* | compressed planes (CZI, ND2, OBF, IMS, gzip ICS), CZI mosaics | each plane is decoded once while the file is open |

- **Cache**: the planes used last stay in memory, up to 256 MB per file.
- **Temporary file**: grows with the planes decoded and is deleted when you close the file. When less than 5 GB
  are free on the drive of the temporary folder, the viewer stops adding planes (warning *decoded planes are no
  longer kept in a temporary file (…); they are decoded again when needed*).
- **Becker & Hickl SDT**: the first plane of a block decodes the whole block, which takes seconds for large files.

## What Calibration can fill in

**Tools ▸ Calibration…** sets what a file lacks, or replaces a value it has:

| Value | Can be set | Note |
|---|---|---|
| Pixel size | always | x and y together |
| Z step | stacks with a Z axis | |
| Frame interval | stacks with a T axis | greyed out when the file has per-frame times (*from the per-frame times in the file*) |

- *Apply to all N stacks of this image series* (ticked): every channel of the series gets the values.
- No warning and no *Restore recorded*: those are for `.msr` overrides.
- The values hold until you close the file; the file is not changed. **File ▸ Save current stack as…** writes them
  into the TIFF.
- A Q axis of these formats stays Q: only an `.msr` axis can be declared Z or T.

See [Calibration](calibration.md).

## Mosaics and tile scans

- **Zeiss CZI**: tiles are placed at their stored pixel positions by czifile (no registration, no blending;
  uncovered pixels are 0). A stitched plane above 1 GB keeps the tiles as a tile axis instead.
- **Leica and Abberior** (e.g. STEDYCON): tile scans are a tile axis (R), one tile per slider step.
- Registered stitching with blending (the Mosaic tab) is for ImSpector `.msr` mosaics:
  [Mosaics](../mosaics/index.md).

## Missing packages

The ready-to-run apps include every reader. From Python, each format needs its package, only for that format:

```console
pip install imagecodecs czifile liffile nd2 oiffile oirfile obffile h5py hdf5plugin mrc "sdtfile<=2026.12.4"
```

- `pip install -r requirements.txt` installs them at the versions tested or newer; sdtfile only up to 2026.12.4
  (the reader uses a private helper of sdtfile, which newer releases may move).
- Most of them need **Python 3.12 or newer**; on an older Python those formats are not available.
- Without its package a file does not open; the message names the package:
  *Could not open: … Zeiss CZI files need the Python package czifile (pip install czifile): No module named …*.
  The module named at the end is the one that is missing: CZI files also need imagecodecs.
- **Imaris 10 (LZ4)** without hdf5plugin: *the pixel data are compressed with HDF5 filter(s) [32004] (LZ4, as
  Imaris 10 writes), which h5py cannot decode: it needs the hdf5plugin package (pip install hdf5plugin)*.
- **CZI** compressed with a codec imagecodecs lacks: warning *subblocks are compressed with …, but imagecodecs has
  no … codec: planes cannot be decoded*.
- Packages installed with `pip install --user` are seen by every environment of the same Python version and can
  hide what an environment itself lacks.

Versions tested:

| Package | Version | Format |
|---|---|---|
| imagecodecs | ≥ 2026.11.11 | compressed TIFF (LZW, JPEG …), CZI (JPEG XR, zstd) |
| czifile | ≥ 2026.11.26 | Zeiss CZI |
| liffile | ≥ 2026.11.12 | Leica LIF / LOF / XLEF |
| nd2 | ≥ 0.12.1 | Nikon ND2 |
| oiffile | ≥ 2026.10.15 | Olympus OIB / OIF |
| oirfile | ≥ 2026.10.22 | Olympus OIR |
| obffile | ≥ 2026.10.20 | Abberior OBF |
| h5py | ≥ 3.16.0 | Imaris IMS |
| hdf5plugin | ≥ 7.1.0 | Imaris IMS compressed with LZ4 (Imaris 10) and other HDF5 filters |
| mrc | ≥ 0.4.0 | DeltaVision |
| sdtfile | 2026.11.6 – 2026.12.4 (pinned: the reader uses a private helper of sdtfile) | Becker & Hickl SDT |

See [Install](../getting-started/install.md).

## Limits

- The readers were tested with about 60 files: 33 public files that cover each format's variants, public
  showcase files with z and time, and about 20 files of a lab's own microscopes. Files from other instruments or
  software versions may still hold surprises.
- PicoQuant `.ptu` files are not read.
- These readers are not ports of Bio-Formats: the packages parse the formats (the planes of OBF and SDT files are
  read by the viewer's adapters from the documented layout).
- Orthogonal views and Intensity over Z of a stack read plane by plane and larger than the 256 MB cache read all
  its planes again for each click: about 0.2 s for 720 MB from a local disk.

**Per format** (the Info tab's *Warnings* section or *Metadata* row says when one applies to a file):

| Format | Limit |
|---|---|
| Zeiss CZI | a part of a multi-file CZI reads only its own subblocks |
| Leica | `.xlcf`, `.xllf` and `.lifext` are not opened (only `.lif`, `.lof`, `.xlef`, `.xlif`); raw FLIM / TCSPC images are skipped |
| Nikon ND2 | ROIs drawn in NIS-Elements are only counted (*N ROIs (not shown)*), not drawn |
| Olympus OIB / OIF | planes missing in the file are shown as zeros |
| Abberior OBF | an SI scale factor other than 1 is noted, not applied |
| Imaris | only the first data set and the full-resolution level are read; missing time points or channels are read as zeros |
| DeltaVision | multi-position files are not split into positions |
| ICS | version-1 files compressed with `compress` (LZW) do not open; gzip works |
| Becker & Hickl SDT | FCS, MCS and single decay-curve blocks are left out (warning); tiles are an R axis, not stitched |

## Sample files in these pictures

The sample files in these pictures are public data of others, used under their licenses. The pictures show them as the viewer displays them (levels, colours, projections, crops and 3D renderings chosen for the pictures); the files themselves are not changed.

| File | Format | By | Source | License | Picture |
|---|---|---|---|---|---|
| `Convallaria_3C_3T_2x2grid_confocal.ims` | Imaris | Dave Mason | [OME sample images](https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `Project007.lif` | Leica LIF | Peter Zentis | [Zenodo 6606445](https://doi.org/10.5281/zenodo.6606445) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats, neuron |
| `3Dexample.czi` | Zeiss CZI | Paulo J. B. Girão | [Zenodo 8321543](https://doi.org/10.5281/zenodo.8321543) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `100217_OD122_001.nd2` | Nikon ND2 | Jonas Dorn | [OME sample images](https://downloads.openmicroscopy.org/images/ND2/jonas/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `DAPI-mCherry_3T_4Z_5Lambda-420-630-w10nm-s50nm.oir` | Olympus OIR | Nicolas Chiaruttini | [Zenodo 12773657](https://doi.org/10.5281/zenodo.12773657) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `l_lower.dv` | DeltaVision | Dickerson et al. | [IDR idr0027](https://ftp.ebi.ac.uk/pub/databases/IDR/idr0027-dickerson-chromatin/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `2chZT.lsm` | Zeiss LSM | Zeiss | [samples.scif.io](https://samples.scif.io/) | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | nine formats, LSM in 4D |
| `20261019tests_4d.msr` | Abberior Imspector `.msr` | test data of [msr-reader](https://github.com/hoerlteam/msr-reader) | GitHub | MIT | nine formats |
| `UFT138w1a_09_920_x63z180nm_500-550_575-610_p2.8_1min_2 ch.sdt` | Becker & Hickl SDT | Dikovskaya et al. | [BioImage Archive S-BIAD1305](https://www.ebi.ac.uk/biostudies/BioImages/studies/S-BIAD1305) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `C3_T6h_Sample2.1_R1_pos6_21Zslices.czi` | Zeiss CZI | Faizan Ahmed Sadiq | [Zenodo 10659514](https://doi.org/10.5281/zenodo.10659514) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | biofilm |
| `P1.15_50nM_JFX549_500nM_siRDNA_63X_SR_Zstack_001_3D_autofilter.czi` | Zeiss CZI | Claudia Cattoglio, Carlo Vetralla | [Zenodo 7011051](https://doi.org/10.5281/zenodo.7011051) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Airyscan nucleus |
| `Image0009_01.oif` (dataset Fig3E_Thy1-YFP-H) | Olympus OIF | Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai | [SSBD 25-Ke-SeeDB](https://ssbd.riken.jp/database/project/25) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | cleared brain |
| `20180209_mitoBFP_Drp1GFP_KDEL-RFP.lif` | Leica LIF | Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley | [Zenodo 4648097](https://doi.org/10.5281/zenodo.4648097) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | live timelapse |

**See also:** [TIFF files](tiff.md) · [ImSpector .msr files](msr.md) · [Calibration](calibration.md) ·
[Install](../getting-started/install.md) · [Metadata: Info and Settings tabs](../viewing/metadata.md) ·
[Mosaics](../mosaics/index.md) · [3D view of any format](../3d/index.md#any-format-with-a-z-axis)
