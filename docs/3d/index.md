# The 3D view

The 3D view shows a z-stack as a volume that you turn, cut open and light, drawn live on the graphics card.
It works for every file with a Z axis: TIFF / OME-TIFF / ImageJ, Zeiss CZI and LSM, Leica LIF, Nikon ND2,
Olympus OIB / OIF / OIR, Abberior OBF and `.msr`, Imaris IMS, DeltaVision, ICS … and stitched 3D mosaics.

:::{figure} /3d_view.png
:alt: The viewer with a two-channel heart z-stack in the 3D view and the 3D tab on the right
:width: 100%

A two-channel z-stack of heart tissue (38 planes of 1024 × 1024 px) in the 3D view, both channels merged by
Composite. The *3D* tab on the right holds every setting of the view.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **View ▸ 3D view**, {kbd}`3`, *3D view* in the toolbar | switches between the 2D view and the 3D view |
| drag | rotates the volume |
| {kbd}`Shift`+drag, or middle-button drag | moves it |
| wheel | zooms about the pointer |
| **View ▸ Composite**, {kbd}`C` | puts several channels into one volume ([Channels](channels.md)) |
| tab *3D* | every setting: resolution, channels, contrast, lighting, rendering, view, crop box, export |

## How to show a stack in 3D

1. Open a file and select a stack with more than one Z plane in the file list.
2. Press {kbd}`3` (or click *3D view* in the toolbar). The 2D view turns into the 3D view, and the *3D* tab opens.
3. Wait for the volume to load: a progress bar and *Cancel* in the 3D tab show how far it is.
4. Drag to turn the volume, {kbd}`Shift`+drag to move it, turn the wheel to zoom.
5. For several channels, press {kbd}`C` (Composite), before or after switching to 3D.
6. Press {kbd}`3` again to go back to 2D.

:::{tip}
The *3D view* button stays on while you look at 2D-only stacks: the next z-stack opens in 3D again.
:::

## What the 3D view shows

:::{important}
The 3D view shows what the 2D view shows. With Composite off, that is **only the channel selected in the
list**, even when the file has more channels. To see several channels in 3D, switch **Composite** on: the
toolbar button, **View ▸ Composite** or {kbd}`C`, or *Show all N channels* in the 3D tab.
See [Several channels](channels.md).
:::

- **The current stack, or the Composite channels.** With Composite on, each channel of the composite is a
  channel of the volume, in its composite colour and with its 2D Min / Max to start with.
- **All planes at once.** The Z slider is off in 3D.
- **Other axes as in 2D.** Time and other axes are chosen with the sliders below the view.
- **3D mosaics.** A stitched or placed 3D mosaic is a volume like any z-stack
  ([3D mosaic](../mosaics/3d-mosaic.md)).
- **When 3D is not offered.** The command is greyed out for stacks with a single plane. For an `.msr` stack whose
  axis the file does not name (shown as *Q*), it is off too; **Tools ▸ Calibration…** can declare that axis
  Z slices ([Calibration](../formats/calibration.md)).

The status bar reads *3D view · drag: rotate · Shift+drag: move · wheel: zoom* while the 3D view is shown.

## Mouse and keys

:::{figure} /3d_rotate.gif
:alt: Animation of the 3D view: dragging turns the heart volume, Shift-dragging moves it, the wheel zooms, F fits it and R returns to the start view
:width: 80%

Drag to rotate, {kbd}`Shift`+drag to move, turn the wheel to zoom about the pointer. {kbd}`F` fits the volume
to the view without changing the rotation; {kbd}`R` (or {kbd}`Home`) returns to the oblique start view (the *3D* preset).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Mouse | Action |
|---|---|
| drag | rotate; the front of the volume follows the mouse (0.7° per pixel) |
| {kbd}`Alt`+drag or {kbd}`Ctrl`+drag | rotate about one axis only (the main direction of the drag) |
| {kbd}`Shift`+drag, middle-button drag | move (pan) |
| wheel | zoom about the pointer, × 1.2 per notch; wheel up zooms in, as in 2D |

| Key | Action |
|---|---|
| {kbd}`R`, {kbd}`Home` | back to the oblique 3D view, fitted |
| {kbd}`F` | fit the volume to the view; the rotation stays |
| {kbd}`←` {kbd}`→` {kbd}`↑` {kbd}`↓` | rotate by 5°, like a drag in that direction; with {kbd}`Shift` by 1° |
| {kbd}`+` (or {kbd}`=`), {kbd}`-` | zoom in / out by 1.2 about the centre of the view |
| {kbd}`B` | scale bar on / off |
| {kbd}`3` | back to 2D |

:::{note}
Click into the view first: the rotate and zoom keys act while the view has the keyboard focus. Zoom ranges
from 0.05 to 50. Once you move the view, it no longer re-fits itself when the window changes size.
:::

The crop box adds its own gestures while *Edit in view* is on ([Crop box](crop-box.md)).

## The 3D tab

The *3D* tab appears next to *Display* (after the *Mosaic* tab, if there is one) while the 3D view is shown.

:::{figure} /3d_tab_tour.png
:alt: The MSR Viewer with a two-channel heart z-stack in the 3D view and the whole 3D tab shown at full height, with eight numbered callouts
:width: 100%

The 3D tab from top to bottom: resolution and memory, channels, contrast, lighting, rendering, view, crop box
and export. In the app the tab scrolls; here it is shown at its full height.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| # | Group | What it holds | Details |
|---|---|---|---|
| 1 | *Resolution*, *Memory limit* | how much of the stack goes to the graphics card | [Performance](performance.md) |
| 2 | **Channels** | a row per channel: show / hide, colour or LUT | [Channels](channels.md) |
| 3 | **Contrast** | Min / Max on the histogram, *Gamma*, *Weight*, *Opacity γ* | [Contrast](channels.md#contrast-the-transfer-function) |
| 4 | **Lighting** | *Light*, material, light direction, *Shadows* | [Lighting](lighting.md) |
| 5 | **Rendering** | *Algorithm*, *Sampling*, *While moving*, background, overlays, scale bar | [Rendering](rendering.md) |
| 6 | **View** | presets *3D*, *XY*, *XZ*, *YZ*, *Fit*; rotation, zoom, *Z scale* | [View](rendering.md#view-presets-rotation-and-zoom) |
| 7 | **Crop** | the crop box and its numbers | [Crop box](crop-box.md) |
| 8 | **Volume** | *Save PNG…*, *Copy image*, *Animate…*, *360° video…* | [Export](export.md) |

:::{tip}
Clicks on the tab's buttons, lists and sliders leave the keyboard with the 3D view, so its keys keep working.
The mouse wheel scrolls the tab; it changes a number box only after you click into it.
:::

The lines under the title *3D view* describe the volume shown:

- voxels, channels and memory, e.g. *1024 × 1024 × 38 voxels · 2 channels · 159 MB*
- voxel size and box size, e.g. *voxel 0.3943 × 0.3943 × 2 µm · box 403.7 × 403.7 × 76 µm · first to last
  plane 74 µm*
- notes: binning, an upward scan, an assumed z step (e.g. *z step unknown, assumed equal to x*)
- the OpenGL renderer, e.g. *OpenGL: NVIDIA GeForce RTX 5070/PCIe/SSE2, OpenGL 4.6.0 …*

Without a volume the tab says *No volume loaded.*; the **View** group and the **Volume** buttons are greyed out.

## Any format with a Z axis

::::::{grid} 1 1 2 2
:gutter: 3

:::::{grid-item}
::::{figure} /formats_lif_neuron_3d.png
:alt: The viewer's 3D view of a Leica LIF z-stack of a neuron in four channels merged by Composite, with the series and channel names in the list
:width: 100%

A Leica `.lif` z-stack of a neuron, 4 channels (DAPI, ALEXA 488, 546 and 647) merged by Composite. The series
and channel names in the list come from the file.
<span class="credit">Data: Peter Zentis, Zenodo 6606445 (https://doi.org/10.5281/zenodo.6606445), CC BY 4.0</span>
::::
:::::

:::::{grid-item}
::::{figure} /formats_czi_biofilm_3d.png
:alt: The viewer's 3D view of a Zeiss CZI z-stack of a bacterial biofilm in three channels, red, green and blue
:width: 100%

A Zeiss `.czi` z-stack with 3 channels (Cy5, Cy3 and FAM probes): FISH of a bacterial biofilm, 21 planes
0.3 µm apart.
<span class="credit">Data: Faizan Ahmed Sadiq, Zenodo 10659514 (https://doi.org/10.5281/zenodo.10659514), CC BY 4.0</span>
::::
:::::

:::::{grid-item}
::::{figure} /formats_czi_airyscan_3d.png
:alt: The viewer's 3D view of a Zeiss Airyscan z-stack, a neuron nucleus in green with magenta and white foci, and the 3D tab
:width: 100%

A Zeiss LSM 900 Airyscan `.czi` z-stack (2 channels, 44 nm pixels, 27 planes 0.18 µm apart) of a cultured
neuron's nucleus: HaloTag-MeCP2 stained with JFX549 (magenta) and DNA stained with SiR-DNA (green).
<span class="credit">Data: Claudia Cattoglio, Carlo Vetralla, Zenodo 7011051 (https://doi.org/10.5281/zenodo.7011051), CC BY 4.0</span>
::::
:::::

:::::{grid-item}
::::{figure} /formats_oif_brain_3d.png
:alt: The viewer's 3D view of an Olympus OIF two-photon stack of a cleared mouse brain, cropped to a block with yellow-orange neurons above a bright layer
:width: 100%

An Olympus FluoView `.oif` stack (FV1000MPE two-photon) of a SeeDB-cleared Thy1-YFP-H mouse hemi-brain,
241 planes 25 µm apart. A crop box shows planes 33–63 (0.8–1.55 mm deep) in the Fire lookup table.
<span class="credit">Data: Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai, SSBD 25-Ke-SeeDB (https://ssbd.riken.jp/database/project/25), CC BY 4.0</span>
::::
:::::
::::::

The voxel size comes from the file. Where the file has no z step, the 3D tab says so and the
[Z scale](rendering.md#z-scale) field turns orange; **Tools ▸ Calibration…** sets the missing values for any
format ([Calibration](../formats/calibration.md)).

## Time in 3D

:::{figure} /formats_lsm_4d.gif
:alt: A Zeiss LSM timelapse z-stack in the 3D view, changing from one time point to the next
:width: 70%

A Zeiss LSM file with z and time (2 channels × 21 planes × 19 time points): the 3D view follows the T slider
and plays the recorded frame times (about 26 s apart). Both channels of this sample file hold the same data,
hence the yellow.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
:::

1. Switch the 3D view on for a stack with Z and T.
2. Move the T slider, or press *Play* next to it: the 3D view loads each time point.
3. The status bar shows *loading 3D…* while a time point is read.

Contrast, colours, lighting, the crop box and the view stay as they are from one time point to the next.
For a movie of a timelapse in 3D, use an animation script with `change timepoint`
([Timelapse in 3D](../animation/cookbook.md#timelapse-in-3d)).

## What is kept

| Setting | Kept |
|---|---|
| *Memory limit*, *While moving*, *Flip upward scans*, the 360° video's axis, direction, frames, fps, format and folder | between sessions |
| *Z scale* | per file, until it is closed |
| colour or LUT, Min / Max, gamma, weight, visibility, *Opacity γ* and material of each channel | per stack, while its file is open |
| crop box, view (rotation, zoom, position) | while the volume keeps its size (±2 %), e.g. from one time point to the next |
| *Resolution*, *Algorithm*, *Sampling*, background, overlays, scale bar, light direction, *Shadows*, *Follow 2D* | for the session, for every stack; *Resolution* starts at *Auto* |

When 3D is switched off, a volume of up to 1 GiB stays loaded, so it is back at once
([Performance](performance.md#loading-and-what-stays-loaded)).

## Requirements

OpenGL 3.3 (3.0 is accepted; macOS: OpenGL 4.1), which every graphics driver of the last decade provides.
Over remote desktop or in a virtual machine, see [Performance and OpenGL](performance.md#opengl-requirements).

:::{note}
The 3D view is a Python port of the renderer of the Fiji plugin [3Dscript](https://github.com/bene51/3Dscript)
by Benjamin Schmid (Schmid et al., *Nat Methods* 16, 278–280, 2019). If you use the 3D view, please cite it
([Citing 3Dscript](../about.md#citing-3dscript)).
:::

**See also:** [Channels and contrast](channels.md) · [Rendering and view](rendering.md) ·
[Crop box](crop-box.md) · [Lighting and shadows](lighting.md) · [Save PNG and 360° video](export.md) ·
[Performance](performance.md) · [Animation scripts](../animation/index.md)
