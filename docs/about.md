# About

The MSR Viewer is a free viewer and analysis tool for microscopy images in 2D and 3D. It began as a reader for
ImSpector `.msr` files, which Bio-Formats does not open, and now opens a large variety of formats: one tool for the
files of many microscopes in a lab.

:::{figure} /formats_overview.png
:alt: Nine files of different formats open in one list, the three channels of an Imaris time series merged by Composite, and the Info tab
:width: 100%

Nine formats open at once (Imaris, Leica LIF, Zeiss CZI and LSM, Nikon ND2, Olympus OIR, DeltaVision, Abberior
`.msr`, Becker & Hickl SDT). Shown: the three channels of an Imaris time series merged by Composite, and the Info
tab with what the file recorded. The other files in the list: [Public data of others](#public-data-of-others).
<span class="credit">Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>
:::

## At a glance

| Item | Details |
|---|---|
| Version | {{ version }}; what changed in each version: [CHANGELOG](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/CHANGELOG.md) |
| Author | Manuel Kunisch, Bielefeld University |
| Source code | [github.com/manuel-kunisch/imspector-msr-viewer](https://github.com/manuel-kunisch/imspector-msr-viewer) |
| Apps | Windows and macOS (Apple Silicon): [releases](https://github.com/manuel-kunisch/imspector-msr-viewer/releases) |
| License | the viewer's code: MIT; the ready-to-run apps as a whole: GNU GPL v3 ([below](#license)) |
| 3D view and animations | Python ports of the Fiji plugin 3Dscript by Benjamin Schmid: please [cite 3Dscript](#citing-3dscript) |
| Pictures in these docs | data © Manuel Kunisch, Bielefeld University, unless the caption says otherwise ([Data credits](#data-credits)) |

## What the project is

- **A viewer for many microscopy formats**: TIFF, OME-TIFF and ImageJ TIFF, Zeiss CZI and LSM, Leica LIF / LOF /
  XLEF, Nikon ND2, Olympus OIB / OIF / OIR, Abberior OBF, Imaris IMS, DeltaVision, ICS, Becker & Hickl SDT and
  ImSpector `.msr`. They are read by native Python readers, not by Bio-Formats: no Java. See
  [Other formats](formats/other.md) and [TIFF](formats/tiff.md).
- **The same tools for every file**: Composite, projections, binning, measurements, FFT, PSF analysis, line scan,
  the 3D view, 3D animations, TIFF, PNG and MP4 export.
- **The reader for ImSpector `.msr` files** of Miltenyi Biotec (formerly LaVision BioTec): ImSpector Pro 7.x,
  TriM Scope. Bio-Formats rejects these files ("Unknown file format"); the viewer reads them directly, no
  ImSpector needed, and adds the Mosaic tab (stitching of their tiles) and *Export all stacks*. How the file is
  read: [ImSpector .msr](formats/msr.md) and
  [MSR_FORMAT.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/MSR_FORMAT.md).

### From .msr viewer to many formats

| Version | Date | New |
|---|---|---|
| v0.2 | 2026-09-24 | first version: the `.msr` reader, OME-TIFF / ImageJ TIFF export with `metadata.json`, the viewer |
| v0.3.0 | 2026-09-25 | real-time playback and MP4 export, PSF analysis, line scan |
| v0.3.1 | 2026-09-25 | the Windows app |
| v0.4.0 | 2026-10-02 | TIFF, OME-TIFF and ImageJ files; Tools ▸ Calibration; Composite |
| v0.5.0 | 2026-11-26 | compressed `.msr` files, mosaics and stitching; the macOS app |
| v0.6.0 | 2026-11-26 | the 3D view |
| v0.7.0 | 2026-11-30 | 3D animations in the language of 3Dscript |
| v0.7.1 | 2026-11-30 | key frames for 3D animations; license texts in the apps |
| v0.7.2 | 2026-11-30 | lighting with a light you place, and shadows |
| v0.8.0 | 2026-12-03 | projections, a 360° video without a script, the crop box |
| v0.8.4 | 2026-12-06 | binning, slab and running-mean projections, gamma, Measure tab, FFT, orthogonal views |
| v0.9.0 | 2026-12-06 | other microscopy formats with native Python readers |

Every version with its details: [CHANGELOG](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/CHANGELOG.md).
Apps of every version: [releases](https://github.com/manuel-kunisch/imspector-msr-viewer/releases).

## License

| Part | License |
|---|---|
| The MSR Viewer's own code | [MIT License](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/LICENSE), Copyright (c) 2026 Manuel Kunisch |
| The parts of the 3D view and the animations ported from 3Dscript | also 3Dscript's BSD 2-Clause License, Copyright (c) 2016, Benjamin Schmid |
| The ready-to-run apps (Windows zip, macOS DMG) as a whole | [GNU GPL v3](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/LICENSES/GPL-3.0.txt), without any warranty |

- The apps also contain Python, Qt, PyQt5, ffmpeg and the Python packages the viewer uses. PyQt5 is under the GNU
  GPL v3 and the bundled ffmpeg under the GNU GPL, so each app as a whole is conveyed under the GNU GPL v3. The
  viewer's code in it stays MIT.
- MIT and BSD 2-Clause fit together: both mainly ask to keep the copyright notices.
- In the app: **Help ▸ Licenses and third-party notices…** shows the notices; *Open license texts* opens the folder
  of license texts, with `BUNDLED.txt`, the list of every bundled package with its version and license (apps
  from v0.7.1 on).
- The source code of each version is the tag of the same name in the repository, attached to each release as
  *Source code*.
- Every third-party part, its license and where its source code is:
  [THIRD_PARTY_NOTICES.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/THIRD_PARTY_NOTICES.md).

## Citing 3Dscript

The 3D view is a Python port of the interactive renderer of the Fiji plugin
[3Dscript](https://github.com/bene51/3Dscript) by Benjamin Schmid; the 3D animations are a port of its animation
language. If you use the 3D view or the animations in your work, please cite 3Dscript:

> Schmid B, Tripal P, Fraaß T, Kersten C, Ruder B, Grüneboom A, Huisken J, Palmisano R. 3Dscript: animating
> 3D/4D microscopy data using a natural-language-based syntax. *Nat Methods* 16, 278–280 (2019).
> <https://doi.org/10.1038/s41592-019-0359-1>

:::{note}
3Dscript is used under the BSD 2-Clause License (Copyright (c) 2016, Benjamin Schmid). Its full text is in
[THIRD_PARTY_NOTICES.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/THIRD_PARTY_NOTICES.md#3dscript)
and in **Help ▸ Licenses and third-party notices…**; **Help ▸ About** names the citation too.
:::

To refer to the MSR Viewer itself, give its name, the version you used and the link to the
[GitHub repository](https://github.com/manuel-kunisch/imspector-msr-viewer).

## Acknowledgements

- **3Dscript** by Benjamin Schmid: the renderer of the 3D view and the animation language are ported from it, and
  the scripts run in both.
- **The readers of other formats**: by Christoph Gohlke czifile, liffile, oiffile, oirfile, obffile, sdtfile,
  tifffile (TIFF) and imagecodecs (compressed data); by Talley Lambert nd2 and mrc; h5py with hdf5plugin (Imaris
  files).
- **The open-source parts** the viewer is built on: Python, numpy, Qt and PyQt5, pyqtgraph, SciPy,
  scikit-image, matplotlib and ffmpeg (all listed in
  [THIRD_PARTY_NOTICES.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/THIRD_PARTY_NOTICES.md)).
- **Prof. Friedemann Kiefer, University of Münster**, for the 10 × 3 tile 3D mosaic shown in these docs.
- **The authors of the public sample files** below, who shared their data under open licenses.
- **The testers** whose feedback on the 3D view went into v0.7.0.

## Data credits

The caption of every picture with image data ends with its credit line. The pictures show these data.

### Own data

Credit line: *Data: © Manuel Kunisch, Bielefeld University*. ImSpector `.msr` measurements:

| Sample | Where you see it |
|---|---|
| Heart tissue, z-stack with two channels (38 planes of 1024 × 1024 px) | [Home](index.md), [Install](getting-started/install.md), [First steps](getting-started/first-steps.md), [Recipes](getting-started/recipes.md), [Composite](viewing/composite.md), [Projections](viewing/projections.md), [Crop](viewing/crop.md), [Orthogonal views](viewing/ortho.md), [Metadata](viewing/metadata.md), [Measure](analysis/measure.md), [Saving](export/saving.md), [ImSpector .msr](formats/msr.md), [3D view](3d/index.md), [Channels in 3D](3d/channels.md), [Rendering](3d/rendering.md), [Crop box](3d/crop-box.md), [3D animation](animation/index.md), [Key frames](animation/keyframes.md), [Editor](animation/editor.md), [How a script works](animation/language.md), [Command reference](animation/reference.md), [Macros](animation/macros.md), [Cookbook](animation/cookbook.md), [Shortcuts](reference/shortcuts.md), [Menus](reference/menus.md), [Troubleshooting](reference/troubleshooting.md) |
| Heart tissue, mosaic of 4 × 4 tiles with 3 channels | [Home](index.md), [First steps](getting-started/first-steps.md), [Composite](viewing/composite.md), [Mosaics](mosaics/index.md), [Stitching](mosaics/stitching.md), [Saving](export/saving.md), [ImSpector .msr](formats/msr.md) |
| Liver slice, cell nuclei (z-stack) | [Home](index.md), [Lighting and shadows](3d/lighting.md), [3D animation](animation/index.md), [Command reference](animation/reference.md), [Cookbook](animation/cookbook.md) |
| Liver slice, resonant-scanner timelapse (the sample moving in z at 0.4 Hz) | playback in real time ([Navigate](viewing/navigate.md), [Saving](export/saving.md)), intensity over T with ΔF/F0 ([Measure](analysis/measure.md)) |
| Convallaria, z-stack | [Home](index.md), [First steps](getting-started/first-steps.md), [Navigate](viewing/navigate.md), [Contrast and LUTs](viewing/contrast.md), [Projections and binning](viewing/projections.md), [Metadata](viewing/metadata.md), [ImSpector .msr](formats/msr.md), [FFT](analysis/fft.md), [Channels in 3D](3d/channels.md), [Menus](reference/menus.md) |
| Beads of 170 nm | [Home](index.md), [Recipes](getting-started/recipes.md), [PSF analysis](analysis/psf.md), [Line scan](analysis/linescan.md) |

### Courtesy data

Credit line: *Data: courtesy of Prof. Friedemann Kiefer, University of Münster*.

| Sample | Where you see it |
|---|---|
| ImSpector `.msr` 3D mosaic of 10 × 3 tiles (833 × 833 px, 124 planes each) with two channels, stitched by the viewer | [Home](index.md), [Recipes](getting-started/recipes.md), [Mosaics](mosaics/index.md), [3D mosaic](mosaics/3d-mosaic.md), [3D export](3d/export.md), [Performance and OpenGL](3d/performance.md), [Command line](export/cli.md), [Troubleshooting](reference/troubleshooting.md) |

### Public data of others

The sample files of other formats are public data, used under their licenses
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/),
[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), MIT). The pictures show them as the viewer displays
them: levels, colours and lookup tables, projections, binning, crops and 3D renderings were chosen for the
pictures; the files themselves are not changed.

| File | Format | By | Source | License | Pictures |
|---|---|---|---|---|---|
| `Convallaria_3C_3T_2x2grid_confocal.ims` | Imaris | Dave Mason | [OME sample images](https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `Project007.lif` | Leica LIF | Peter Zentis | [Zenodo 6606445](https://doi.org/10.5281/zenodo.6606445) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats, neuron in 3D; its name in the main window tour |
| `3Dexample.czi` | Zeiss CZI | Paulo J. B. Girão | [Zenodo 8321543](https://doi.org/10.5281/zenodo.8321543) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats; its name in the main window tour |
| `100217_OD122_001.nd2` | Nikon ND2 | Jonas Dorn | [OME sample images](https://downloads.openmicroscopy.org/images/ND2/jonas/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `DAPI-mCherry_3T_4Z_5Lambda-420-630-w10nm-s50nm.oir` | Olympus OIR | Nicolas Chiaruttini | [Zenodo 12773657](https://doi.org/10.5281/zenodo.12773657) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `l_lower.dv` | DeltaVision | Dickerson et al. | [IDR idr0027](https://ftp.ebi.ac.uk/pub/databases/IDR/idr0027-dickerson-chromatin/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `2chZT.lsm` | Zeiss LSM | Zeiss | [samples.scif.io](https://samples.scif.io/) | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | nine formats, LSM in 4D, the timelapse in 3D of the cookbook and the command reference |
| `20261019tests_4d.msr` | Abberior Imspector `.msr` | test data of [msr-reader](https://github.com/hoerlteam/msr-reader) | GitHub | MIT | nine formats |
| `UFT138w1a_09_920_x63z180nm_500-550_575-610_p2.8_1min_2 ch.sdt` | Becker & Hickl SDT | Dikovskaya et al. | [BioImage Archive S-BIAD1305](https://www.ebi.ac.uk/biostudies/BioImages/studies/S-BIAD1305) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | nine formats |
| `C3_T6h_Sample2.1_R1_pos6_21Zslices.czi` | Zeiss CZI | Faizan Ahmed Sadiq | [Zenodo 10659514](https://doi.org/10.5281/zenodo.10659514) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | biofilm in 3D |
| `Image0009_01.oif` (dataset Fig3E_Thy1-YFP-H) | Olympus OIF | Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai | [SSBD 25-Ke-SeeDB](https://ssbd.riken.jp/database/project/25) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | cleared mouse brain in 3D |
| `20180209_mitoBFP_Drp1GFP_KDEL-RFP.lif` | Leica LIF | Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley | [Zenodo 4648097](https://doi.org/10.5281/zenodo.4648097) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | live-cell timelapse |
| `P1.15_50nM_JFX549_500nM_siRDNA_63X_SR_Zstack_001_3D_autofilter.czi` | Zeiss CZI (Airyscan) | Claudia Cattoglio, Carlo Vetralla | [Zenodo 7011051](https://doi.org/10.5281/zenodo.7011051) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | neuron nucleus in 3D |

::::{grid} 1 2 3 3
:gutter: 3

:::{grid-item}
```{figure} /formats_lif_neuron_3d.png
:alt: A Leica LIF z-stack of a neuron with 4 channels in the 3D view with Composite
:width: 100%

Leica `.lif`: a neuron, 4 channels, in 3D.
<span class="credit">Data: Peter Zentis, Zenodo 6606445 (https://doi.org/10.5281/zenodo.6606445), CC BY 4.0</span>
```
:::

:::{grid-item}
```{figure} /formats_czi_biofilm_3d.png
:alt: A Zeiss CZI z-stack with 3 channels of a bacterial biofilm in the 3D view
:width: 100%

Zeiss `.czi`: FISH of a bacterial biofilm, 3 channels, in 3D.
<span class="credit">Data: Faizan Ahmed Sadiq, Zenodo 10659514 (https://doi.org/10.5281/zenodo.10659514), CC BY 4.0</span>
```
:::

:::{grid-item}
```{figure} /formats_lsm_4d.gif
:alt: A Zeiss LSM z-stack with two channels in the 3D view, following the T slider
:width: 100%

Zeiss `.lsm` with z and time: the 3D view plays the time points.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
```
:::

:::{grid-item}
```{figure} /formats_oif_brain_3d.png
:alt: An Olympus OIF two-photon stack of a cleared mouse brain in the 3D view, cut by the crop box, in the Fire lookup table
:width: 100%

Olympus `.oif`: a cleared mouse brain (two-photon), crop box, Fire.
<span class="credit">Data: Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai, SSBD 25-Ke-SeeDB (https://ssbd.riken.jp/database/project/25), CC BY 4.0</span>
```
:::

:::{grid-item}
```{figure} /formats_lif_live.gif
:alt: A Leica live-cell timelapse with three channels playing in the 2D view
:width: 100%

Leica `.lif`: a live-cell timelapse, 3 channels, played in real time × 50.
<span class="credit">Data: Dora Mahecic, Lina Carlini, Tatjana Kleele, Adai Colom, Antoine Goujon, Stefan Matile, Aurelien Roux, Suliana Manley, Zenodo 4648097 (https://doi.org/10.5281/zenodo.4648097), CC BY 4.0</span>
```
:::

:::{grid-item}
```{figure} /formats_czi_airyscan_3d.png
:alt: A Zeiss Airyscan z-stack of a neuron nucleus with two channels in the 3D view
:width: 100%

Zeiss `.czi` (Airyscan): a neuron's nucleus, 2 channels, in 3D.
<span class="credit">Data: Claudia Cattoglio, Carlo Vetralla, Zenodo 7011051 (https://doi.org/10.5281/zenodo.7011051), CC BY 4.0</span>
```
:::
::::

## Disclaimer

- The MSR Viewer is an **independent project, not affiliated with or endorsed by Miltenyi Biotec**.
- ***Imspector* of Abberior Instruments is a different software**: its `.msr` files use another format (OBF).
  The viewer tells them apart by their first bytes: Abberior files go to the OBF reader, every other `.msr` to the
  viewer's own ImSpector reader.
- The apps come with no warranty, to the extent permitted by applicable law (GNU GPL v3).

## Links

| Link | Where |
|---|---|
| Source code | <https://github.com/manuel-kunisch/imspector-msr-viewer> |
| Latest apps | <https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest> |
| All releases | <https://github.com/manuel-kunisch/imspector-msr-viewer/releases> |
| Changelog | [CHANGELOG.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/CHANGELOG.md) |
| The `.msr` format | [MSR_FORMAT.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/MSR_FORMAT.md) |
| Licenses | [LICENSE](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/THIRD_PARTY_NOTICES.md) |
| This documentation | <https://manuel-kunisch.github.io/imspector-msr-viewer/>, sources in `docs/` of the repository |

**See also:** [Install](getting-started/install.md) · [Other formats](formats/other.md) ·
[Menus and toolbar](reference/menus.md) · [Troubleshooting](reference/troubleshooting.md)
