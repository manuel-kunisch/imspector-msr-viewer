# Recipes: "I want to …"

A task index: find what you want to do, see the menu, key or button in one line, and follow the link to the page
that shows how. It works for any file the viewer opens; the few `.msr`-only tasks say so.

::::{grid} 1 1 3 3
:gutter: 3

:::{grid-item-card} For biologists
:link: recipes-biologists
:link-type: ref
:img-top: /export_png_example.png

Figures with Composite and scale bar, projections, timelapse videos, 3D movies.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

:::{grid-item-card} For physicists
:link: recipes-physicists
:link-type: ref
:img-top: /psf_beads.png

PSF widths of beads, FFT, line profiles and correlation, calibration checks.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

:::{grid-item-card} For physicians and tissue imaging
:link: recipes-tissue
:link-type: ref
:img-top: /mosaic_10x3_3d.png

Large stitched mosaics, tissue blocks in 3D with light, a crop box to look inside.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::
::::

New to the viewer? Start with [Install](install.md) and [First steps](first-steps.md).

(recipes-biologists)=
## For biologists

| I want to … | Do this | How |
|---|---|---|
| make a figure: channels in colour with a scale bar | {kbd}`C` (the scale bar is on; {kbd}`B` toggles it), then **File ▸ Save view as PNG…** {kbd}`Ctrl+Shift+S` | [Composite](../viewing/composite.md#how-to-merge-channels) · [Save view as PNG](../export/saving.md#save-view-as-png-and-copy-view) |
| paste the view into a slide | **File ▸ Copy view** {kbd}`Ctrl+C`: the same image as the PNG | [Copy view](../export/saving.md#save-view-as-png-and-copy-view) |
| choose the channels to merge | the arrow ▾ next to *Composite* | [Composite](../viewing/composite.md#choosing-channels) |
| give a channel another colour | the colour button in the *Composite* table | [Composite](../viewing/composite.md#colours) |
| show a maximum projection of a z-stack | list next to the Z slider ▸ *Maximum projection* | [Projections](../viewing/projections.md#how-to-make-a-maximum-projection) |
| look through a stack with a thick slab | the box next to that list: e.g. *10 planes*, then move the Z slider | [Projections](../viewing/projections.md#how-to-look-through-a-stack-with-a-slab) |
| smooth a noisy timelapse | list next to the T slider ▸ *Mean projection*, a window of a few frames | [Projections](../viewing/projections.md#how-to-smooth-a-timelapse-running-mean) |
| find a good contrast | *Display* tab ▸ *Auto*, or drag the yellow lines | [Contrast](../viewing/contrast.md#how-to-set-the-contrast) |
| see which pixels the display clips | lookup table *HiLo*: at or below *Min* blue, at or above *Max* red | [Contrast](../viewing/contrast.md#lookup-tables) |
| brighten dim structures next to bright ones | *Gamma* below 1 (display only) | [Contrast](../viewing/contrast.md#gamma) |
| calm a dim, noisy image | **View ▸ Binning** ({kbd}`Ctrl+B`): 2 × 2 up to 16 × 16 pixels as their mean, sum or maximum | [Binning](../viewing/projections.md#binning) |
| see all stacks of a file side by side | click the bold file row: thumbnails of every stack | [First steps](first-steps.md#the-file-list) |
| play a timelapse at its recorded speed | *Play* with *real time* and a speed factor | [Navigate](../viewing/navigate.md#how-to-play-a-timelapse-in-real-time) |
| make a video (MP4) of a timelapse or a z sweep | **File ▸ Export video (MP4)…** {kbd}`Ctrl+Shift+V` | [Export video](../export/saving.md#export-video-mp4) |
| turn a z-stack once around for a talk | {kbd}`3`, then **View ▸ 360° video of the 3D view…** | [360° video](../3d/export.md#how-to-write-a-360-video) |
| a 3D movie with zoom and fading channels | **View ▸ 3D animation…**: a script or recorded key frames | [Animation scripts](../animation/index.md) · [Key frames](../animation/keyframes.md#how-to-record-key-frames) · [Cookbook](../animation/cookbook.md) |
| plot a cell's intensity over time, with ΔF/F0 | {kbd}`M`, *Measure* tab ▸ *Plot over T…*, tick *ΔF/F0* | [Measure](../analysis/measure.md#how-to-plot-a-trace) |
| open the stack in Fiji | **File ▸ Save current stack as…** {kbd}`Ctrl+S`: OME-TIFF or ImageJ TIFF | [Save current stack](../export/saving.md#save-current-stack-as) |
| open a LIF, CZI, ND2 or OIR file | drag it onto the window | [Other formats](../formats/other.md#how-to-open-a-file) |
| see a LIF, CZI or ND2 z-stack in 3D | select a stack with Z planes, {kbd}`3` | [3D view](../3d/index.md#any-format-with-a-z-axis) |

(recipes-physicists)=
## For physicists

| I want to … | Do this | How |
|---|---|---|
| measure the PSF of beads: FWHM in x, y and z | **Tools ▸ PSF analysis** {kbd}`Ctrl+Shift+P`, click a bead | [PSF analysis](../analysis/psf.md#how-to-measure-a-bead) |
| measure the period of a structure in the power spectrum | **Tools ▸ FFT (power spectrum)** {kbd}`Ctrl+Shift+F`, point at a peak | [FFT](../analysis/fft.md#how-to-measure-a-period) |
| see up to which spatial frequency an image holds signal | FFT window: hover the edge of the signal; the status bar gives frequency and period (the spectrum's edge is Nyquist) | [FFT](../analysis/fft.md#reading-the-spectrum) |
| see what binning loses | FFT window ▸ *Unbinned pixels*: the dashed Nyquist circle of the bins | [FFT](../analysis/fft.md#unbinned-pixels-and-the-nyquist-circle) · [Binning](../viewing/projections.md#binning) |
| draw a line profile across two beads | **Tools ▸ Line scan / correlation…** {kbd}`Ctrl+Shift+L` | [Line scan](../analysis/linescan.md#how-to-compare-two-channels) |
| compare two channels or two files along a line, Pearson r | the same window: tick several stacks, also from other files | [Line scan](../analysis/linescan.md#how-to-compare-two-channels) · [Pearson r](../analysis/linescan.md#pearson-r) |
| get mean, SD, min, max and saturated pixels of a region | {kbd}`M`, *Measure* tab | [Measure](../analysis/measure.md#how-to-measure-a-region) |
| plot the mean of a region over the Z planes | {kbd}`M`, *Measure* tab ▸ *Plot over Z…*; CSV export | [Intensity over T or Z](../analysis/measure.md#intensity-over-t-or-z) |
| check pixel size, z step, frame interval, objective | *Info* tab | [Metadata](../viewing/metadata.md#how-to-find-the-pixel-size-z-step-and-objective) |
| compare the acquisition settings of two stacks | *Settings* tab ▸ *Compare with*, *only differences* | [Metadata](../viewing/metadata.md#how-to-compare-two-stacks) |
| fill in a pixel size, z step or frame interval a TIFF or another file lacks | **Tools ▸ Calibration…** | [Calibration](../formats/calibration.md#fill-in-what-a-file-lacks) |
| override a wrong calibration recorded in an `.msr` | **Tools ▸ Calibration…**; *Restore recorded* undoes it | [Calibration](../formats/calibration.md#override-a-wrong-msr-value) |
| declare an unnamed `.msr` axis (Q) as Z or T | the orange *set Z or T…* link next to its slider | [Calibration](../formats/calibration.md#declare-a-q-axis) · [ImSpector .msr](../formats/msr.md#an-axis-without-a-name-q) |
| know how the `.msr` z step is defined | z length (first to last plane) / (planes − 1) | [ImSpector .msr](../formats/msr.md#the-z-step-length-over-n-1) |
| export the frame times in s | **File ▸ Export frame times as text…** {kbd}`Ctrl+T` | [Frame times](../export/saving.md#export-frame-times-as-text) |
| make a kymograph (XT / YT) of a timelapse without Z | {kbd}`O`, click in the image | [Orthogonal views](../viewing/ortho.md#xz--yz-or-xt--yt) |
| convert many `.msr` files or stitch from a script | `msr_reader.py`, `msr_mosaic.py`, the Python API | [Command line and Python](../export/cli.md) |

(recipes-tissue)=
## For physicians and tissue imaging

| I want to … | Do this | How |
|---|---|---|
| open a large ImSpector mosaic (`.msr`) | drag it onto the window: one fused mosaic per channel | [Mosaics](../mosaics/index.md#how-to-open-a-mosaic) |
| remove the seams between tiles (`.msr`) | *Mosaic* tab ▸ *Stitch: align the overlapping tiles* | [Stitching](../mosaics/stitching.md#how-to-stitch) |
| save the stitched mosaic, all channels in one file (`.msr`) | *Apply to all channels*, {kbd}`C`, *Save TIFF…* | [Stitching](../mosaics/stitching.md#saving-the-fused-mosaic) |
| open a Zeiss CZI tile scan as one image | drag it onto the window: the tiles at their stored positions | [Mosaics](../mosaics/index.md#at-a-glance) |
| see a stitched 3D mosaic as a volume (`.msr`) | {kbd}`3` on the fused mosaic | [A 3D mosaic, step by step](../mosaics/3d-mosaic.md#5-the-whole-mosaic-in-3d) |
| show a tissue block in 3D | {kbd}`3`; drag rotates, wheel zooms | [3D view](../3d/index.md#how-to-show-a-stack-in-3d) |
| light it, with shadows | 3D tab ▸ *Lighting* ▸ *Light*, *Shadows* | [Lighting](../3d/lighting.md#how-to-light-a-volume) |
| look inside the tissue: an oblique cut | 3D tab ▸ *Crop* ▸ *Crop box*, *Edit in view* | [Crop box](../3d/crop-box.md#how-to-cut-an-oblique-slice) |
| stretch a thin stack in z | 3D tab ▸ *View* ▸ *Z scale* | [Rendering](../3d/rendering.md#z-scale) |
| show a large volume on a small graphics card | 3D tab ▸ *Resolution*, *Memory limit* | [Resolution](../3d/performance.md#resolution) · [Memory limit](../3d/performance.md#memory-limit) |
| look at XZ and YZ sections | {kbd}`O`, click in the image | [Orthogonal views](../viewing/ortho.md#how-to-look-at-a-z-stack-from-the-side) |
| cut out a tilted region for a figure or video | **View ▸ Crop rectangle** | [Crop rectangle](../viewing/crop.md#how-to-crop-a-region) |
| read objective, NA and z scan of an acquisition | *Info* tab | [Metadata](../viewing/metadata.md#the-info-tab) |
| hand a whole `.msr` to other software | **File ▸ Export all stacks as OME-TIFF…** {kbd}`Ctrl+E`, with `metadata.json` | [Export all stacks](../export/saving.md#export-all-stacks) |
| send results to colleagues without the viewer | PNG, MP4 video or OME-TIFF; a 360° video of the 3D view | [Which export for what](../export/saving.md#which-export-for-what) · [360° video](../3d/export.md#how-to-write-a-360-video) |

:::{tip}
Every key in one place: [Shortcuts](../reference/shortcuts.md). Every menu entry: [Menus](../reference/menus.md).
Something does not work: [Troubleshooting](../reference/troubleshooting.md).
:::

**See also:** [First steps](first-steps.md) · [Install](install.md) · [File formats](../formats/other.md)
