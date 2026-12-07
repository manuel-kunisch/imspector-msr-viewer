# MSR Viewer

:::{div} hero-lead
**A free viewer and analysis tool for microscopy images, in 2D and 3D.** It began as the only reader for
**ImSpector `.msr`** files of TriM Scope multiphoton microscopes and now opens a large variety of formats:
TIFF, OME-TIFF, ImageJ TIFF, Zeiss CZI and LSM, Leica LIF / LOF / XLEF, Nikon ND2, Olympus OIB / OIF / OIR,
Abberior OBF, Imaris IMS, DeltaVision, ICS and Becker & Hickl SDT. No ImSpector, no Fiji, no Java: download, unzip, open.
:::

::::{grid} 1 2 3 3
:gutter: 2

:::{grid-item}
```{button-link} https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest
:color: primary
:expand:
Download (Windows, macOS)
```
:::
:::{grid-item}
```{button-ref} getting-started/first-steps
:ref-type: doc
:color: secondary
:expand:
First steps in 5 minutes
```
:::
:::{grid-item}
```{button-ref} animation/reference
:ref-type: doc
:color: secondary
:expand:
3D animation: command reference
```
:::
::::

:::{figure} /mosaic_10x3_turn.gif
:alt: A stitched mosaic of 10 × 3 tiles with two channels turning in the 3D view
:width: 100%

A mosaic of 10 × 3 tiles and two channels, stitched in 3D by the viewer and turned in its 3D view.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## What you can do

::::{grid} 1 2 4 4
:gutter: 3

:::{grid-item-card} View in 2D
:link: viewing/navigate
:link-type: doc
:img-top: /playback_timelapse.gif

Zoom and pan, step through Z and T, play a timelapse in its recorded timing; LUTs, gamma and Composite on the
pages that follow.
:::

:::{grid-item-card} Projections, slabs, binning
:link: viewing/projections
:link-type: doc
:img-top: /binning_2d.png

Maximum / mean / SD over Z or T, a slab the slider moves, a running mean, binning.
:::

:::{grid-item-card} Orthogonal views
:link: viewing/ortho
:link-type: doc
:img-top: /ortho_2d.png

XZ / YZ slices through a click; XT / YT kymographs of a timelapse.
:::

:::{grid-item-card} Crop rectangle
:link: viewing/crop
:link-type: doc
:img-top: /crop_2d.png

A straight or tilted rectangle; PNG and video write only that part, straightened.
:::

:::{grid-item-card} Measure: statistics and ΔF/F0
:link: analysis/measure
:link-type: doc
:img-top: /measure_2d.png

Mean, SD, saturated pixels of a region; its mean over T or Z, as ΔF/F0; CSV export.
:::

:::{grid-item-card} FFT: power spectrum
:link: analysis/fft
:link-type: doc
:img-top: /fft_2d.png

Spatial frequency, period and angle of a peak; what binning loses.
:::

:::{grid-item-card} PSF analysis
:link: analysis/psf
:link-type: doc
:img-top: /psf_beads.png

FWHM of beads in x, y and z, from the threshold crossings and a Gaussian fit.
:::

:::{grid-item-card} Line scan and correlation
:link: analysis/linescan
:link-type: doc
:img-top: /linescan.png

Profiles of several stacks along a line, Pearson r, sub-pixel alignment.
:::

:::{grid-item-card} 3D view
:link: 3d/index
:link-type: doc
:img-top: /3d_view.png

Volume rendering on the graphics card: several channels, five algorithms, large stacks binned to fit.
:::

:::{grid-item-card} Light and shadows
:link: 3d/lighting
:link-type: doc
:img-top: /3d_lighting.png

A light you place anywhere, and shadows that give nuclei and vessels depth.
:::

:::{grid-item-card} Crop box
:link: 3d/crop-box
:link-type: doc
:img-top: /3d_crop.png

An oblique box you drag and tilt to cut the volume open.
:::

:::{grid-item-card} 3D animation scripts
:link: animation/index
:link-type: doc
:img-top: /3d_animation.gif

Movies from plain sentences (3Dscript's language), key frames, MP4 export.
:::

:::{grid-item-card} Mosaics, stitched
:link: mosaics/index
:link-type: doc
:img-top: /mosaic_tiles.png

Tiles placed at their stage positions or stitched in 2D / 3D, blended, saved as one file.
:::

:::{grid-item-card} Save and export
:link: export/saving
:link-type: doc
:img-top: /export_png_example.png

Bit-exact OME-TIFF / ImageJ TIFF, PNG with scale bar, MP4 in real time.
:::

:::{grid-item-card} Many file formats
:link: formats/other
:link-type: doc
:img-top: /formats_overview.png

`.msr`, TIFF, CZI, LSM, LIF, ND2, OIB / OIF / OIR, OBF, IMS, DV, ICS, SDT.
:::

:::{grid-item-card} Shortcuts and menus
:link: reference/shortcuts
:link-type: doc
:img-top: /main_window_tour.png

Every key, mouse gesture and menu entry on one page each.
:::
::::

<span class="credit">Data: © Manuel Kunisch, Bielefeld University (all pictures but *Many file formats*)</span>
<span class="credit">*Many file formats*: Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>

## Start here

::::{grid} 1 1 3 3
:gutter: 3

:::{grid-item-card} Biologists
:link: recipes-biologists
:link-type: ref

Figures with Composite and scale bar, maximum projections, timelapse videos, a 3D movie for your talk.
:::

:::{grid-item-card} Physicists
:link: recipes-physicists
:link-type: ref

PSF widths of beads, FFT and resolution, line profiles and correlation, calibration checks.
:::

:::{grid-item-card} Physicians and tissue imaging
:link: recipes-tissue
:link-type: ref

Large stitched mosaics, 3D tissue blocks with light and shadows, a crop box to look inside.
:::
::::

:::{note}
This documentation describes version {{ version }}. The MSR Viewer is an independent project, not affiliated with
or endorsed by Miltenyi Biotec. Pictures show data © Manuel Kunisch, Bielefeld University, unless their caption
says otherwise; see [Data credits](about.md#data-credits).
:::

:::{toctree}
:caption: Getting started
:hidden:

getting-started/install
getting-started/first-steps
getting-started/recipes
:::

:::{toctree}
:caption: Viewing in 2D
:hidden:

viewing/navigate
viewing/contrast
viewing/composite
viewing/projections
viewing/crop
viewing/ortho
viewing/metadata
:::

:::{toctree}
:caption: Measure and analyse
:hidden:

analysis/measure
analysis/fft
analysis/psf
analysis/linescan
:::

:::{toctree}
:caption: Mosaics
:hidden:

mosaics/index
mosaics/stitching
mosaics/3d-mosaic
:::

:::{toctree}
:caption: 3D view
:hidden:

3d/index
3d/channels
3d/rendering
3d/crop-box
3d/lighting
3d/export
3d/performance
:::

:::{toctree}
:caption: 3D animation scripts
:hidden:

animation/index
animation/keyframes
animation/editor
animation/language
animation/reference
animation/macros
animation/cookbook
:::

:::{toctree}
:caption: Save and export
:hidden:

export/saving
export/cli
:::

:::{toctree}
:caption: File formats
:hidden:

formats/msr
formats/tiff
formats/other
formats/calibration
:::

:::{toctree}
:caption: Reference
:hidden:

reference/shortcuts
reference/menus
reference/troubleshooting
about
Changelog <https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/CHANGELOG.md>
:::
