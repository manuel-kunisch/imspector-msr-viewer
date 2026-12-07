# Projections and binning

Project a z-stack or a timelapse in 2D: maximum, minimum, mean, sum or SD (standard deviation) over all planes, or
over a window that moves with the slider (a slab, a running mean). Binning merges f × f pixels for less noise. Both
work live, for every format.

:::{figure} /projection_slab.gif
:alt: Animated maximum projection of 10 planes of a Convallaria z-stack whose slab the Z slider moves from the top to the bottom of the stack and back
:width: 720px

A maximum projection over a window of 10 planes is a slab that follows the Z slider; the text next to the slider
says which planes it covers (1–10 at the top, 41–50 at the bottom of the 50 planes).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

On the Z row and on the T row of the frame sliders (when the axis has more than one plane):

| Control | Choices | What it does |
|---|---|---|
| List | *Z plane* / *T frame* | The plane of the slider (default) |
| | *Maximum projection*, *Minimum projection*, *Mean projection*, *Sum projection*, *SD projection* | Per pixel, over the planes of the window |
| Window box (shown with a projection) | *all planes* / *all frames* | Every plane of the axis (default) |
| | *k planes* / *k frames* | k planes around the slider: a slab (Z) or a running mean (T) |

In the *Display* tab, group *Binning* (also **View ▸ Binning**):

| Control | Choices | What it does |
|---|---|---|
| Factor | *off*, *2 × 2* … *16 × 16* | f × f pixels become one; {kbd}`Ctrl+B` coarser, {kbd}`Ctrl+Shift+B` finer |
| Mode | *Mean*, *Sum*, *Maximum* | How the pixels of a bin are combined |

The right end of the status bar says what the frame is, e.g. `max Z 21–30 · bin 4 × 4  ·  150 %`.

## How to make a maximum projection

1. Select a z-stack.
2. In the list at the right end of the Z row, choose *Maximum projection*.
3. Leave the window box that appears next to the list at *all planes*. The Z slider is greyed out: every plane is
   used.
4. Set the contrast ([Auto](contrast.md#auto-imspector-full)) and save it with **File ▸ Save view as PNG…**
   ({kbd}`Ctrl+Shift+S`).

## How to look through a stack with a slab

1. Choose *Maximum projection* on the Z row.
2. Type `10` into the window box and press {kbd}`Enter`: it reads *10 planes*.
3. Drag the Z slider: the slab moves through the stack. The text next to the slider shows the planes, e.g.
   `z = 26.9 µm  (21–30)` (in a narrow window in the tooltip of that text; the status bar shows them too).

A maximum of about 10 planes is the usual view of vessels or neurons in a deep stack: thick enough to follow them,
thin enough not to stack everything on top of each other.

## How to smooth a timelapse (running mean)

1. Choose *Mean projection* on the T row.
2. Set the window box to e.g. *3 frames*.
3. Play the timelapse: every frame is the mean of 3 frames around it. The movie keeps its frames and its timing,
   with less noise.

## What each projection computes

| Projection | Per pixel | Data type of the result |
|---|---|---|
| *Maximum projection* | The largest value | As the stack |
| *Minimum projection* | The smallest value | As the stack |
| *Mean projection* | The mean | 32-bit float (64-bit for 64-bit float data) |
| *Sum projection* | The sum | Integers widen (8 and 16 bit → 32 bit, 32 bit → 64 bit); float stays float |
| *SD projection* | The sample standard deviation (n − 1, as ImageJ's Z Project); 0 for a single plane | 32-bit float (64-bit for 64-bit float data) |

- **Sum**: *Min* / *Max* and the histogram range are scaled with the number of planes, so the image keeps its
  brightness.
- **SD** gets levels of its own (it is another quantity); the value levels come back when you leave SD.
- **Composite**: each channel is projected on its own and shown with its own levels and colour.

## Windows: slabs and running means

- The window box goes from 1 to the number of planes; 1 and the full number both read *all planes*. So the smallest
  real window is 2 planes.
- The box appears only while the list shows a projection; with *Z plane* / *T frame* it is hidden. In the 3D view
  it is greyed out together with the list.
- A window of k planes is centred on the plane of the slider. For an even k there is one more plane after the
  slider than before it.
- At the ends of the stack the window is shifted inwards, so it always has k planes (the same noise and, for a sum,
  the same brightness on every frame).
- With a window the info text of the row adds the planes used, e.g. `(21–30)`, when there is room; in a narrow
  window they move into the tooltip of that text. The status bar always shows them, e.g. `max Z 21–30`.
- A projection over **all** planes greys out the slider of that axis. Its tooltip says why, e.g. "The maximum
  projection uses every Z plane".

## Combining Z and T

Z and T projections combine: the Z projection is made first, then the T projection. Example: a timelapse of
z-stacks with *Maximum projection* (all planes) on Z and *Mean projection*, *3 frames* on T shows a running mean
over time of maximum projections. The status bar reads e.g. `max Z · mean T 4–6`.

The choice (list and window) is kept when you select another stack, and the window size is remembered per axis.
It is not kept after you quit.

## Saving projections

:::::{grid} 1 1 2 2
:gutter: 3

::::{grid-item}
:::{figure} /projection_2d.png
:alt: The maximum projection of the two-channel heart z-stack as a composite, with the projection list next to the Z slider
:width: 100%

*Maximum projection* over all 38 planes of a two-channel heart z-stack, as a composite. The Z slider is greyed out.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

::::{grid-item}
:::{figure} /export_png_example.png
:alt: A two-channel maximum projection of heart tissue with a 100 µm scale bar and the stamp max Z
:width: 100%

What *Save view as PNG* wrote: the composite projection with scale bar and the stamp "max Z". Proposed name:
`…_composite_maxZ.png`.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::
:::::

- **Save view as PNG**, **Copy view** and **Export video** write the projected frame.
- **Save TIFF** writes the stack as recorded (all planes), not the projection.
- **Measure tab** statistics use the projected frame, in the stack's own pixels (not binned). The intensity
  traces over T or Z use the projections over the other axes, never over the plotted one. See
  [Measure](../analysis/measure.md).
- **Export video** of a timelapse writes the projection of every time point (a running mean moves along). In a
  z sweep a projection over all Z planes is left out, so the video shows the planes; a slab moves along.

### PNG file names

The proposed name tells what the frame is:
`<file>_<stack>[_<projection>][_<binning>][_gamma<g>][_<planes>].png`, where `<stack>` is `S1`, `S2`, … or
`composite` (a fused `.msr` mosaic: `mosaic_<channel>_stitched` or `…_stage`). Planes are counted from 1; an axis
projected over all planes has no plane number.

| Frame (file `sample.czi`, stack S1) | Proposed name |
|---|---|
| One plane: plane 12 of a z-stack | `sample_S1_Z12.png` |
| Maximum over all planes | `sample_S1_maxZ.png` |
| The same at time point 5 of a timelapse of z-stacks | `sample_S1_maxZ_T5.png` |
| Maximum of 10 planes around plane 12 | `sample_S1_max10Z_Z12.png` |
| Running mean of 5 frames at frame 7 of a timelapse | `sample_S1_mean5T_T7.png` |
| SD / sum / minimum over all Z planes | `…_sdZ.png`, `…_sumZ.png`, `…_minZ.png` |
| Composite, maximum over all planes | `sample_composite_maxZ.png` |
| Binned 2 × 2 (Mean), 4 × 4 Sum, 2 × 2 Maximum | `…_bin2…`, `…_bin4sum…`, `…_bin2max…` |
| One channel (not a composite) with gamma 0.7 | `…_gamma0.7…` |

With **File ▸ Time / z stamp on PNG and Copy** (on by default) the image also carries the stamp: `max Z` for all
planes, `z = 2–4 µm` for a slab, `t = 0.750–1.250 s` for a running mean. See
[Save and export](../export/saving.md).

## Binning

:::{figure} /binning_2d.png
:alt: The Convallaria z-stack as the maximum of 10 planes around the Z slider, binned 4 × 4 (Mean) and shown with gamma 0.7, with callouts on the projection list, the Binning row, Gamma and the status bar
:width: 100%

Maximum of 10 planes around the Z slider (1), binned 4 × 4 with *Mean*: 256 × 256 bins of 1.58 µm (2), gamma 0.7
(3), and the status bar saying what the frame is (4).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

### How to bin

1. In the *Display* tab, group *Binning*, set the factor, e.g. *4 × 4* (or press {kbd}`Ctrl+B` to go one step
   coarser, {kbd}`Ctrl+Shift+B` one step finer).
2. Choose the mode: *Mean*, *Sum* or *Maximum*.
3. Read the result next to it, e.g. `→ 256 × 256 px of 1.58 µm`.

| Mode | A bin is | Use it for |
|---|---|---|
| *Mean* (default) | The mean of the f × f pixels | Values as in the stack, less noise |
| *Sum* | Their sum | Counts add up (photon counting); Min / Max and the histogram scale with it, so the image keeps its brightness |
| *Maximum* | The brightest of them | Small bright structures stay |

### Details

- **Factors**: every value from 2 × 2 to 16 × 16 in the box, {kbd}`Ctrl+B` and {kbd}`Ctrl+Shift+B` step by 1.
  **View ▸ Binning** offers *Off*, *2 × 2*, *3 × 3*, *4 × 4*, *8 × 8*, *16 × 16*, *Coarser binning*,
  *Finer binning* and the three modes.
- **Order**: binning comes after the projections: it bins the frame as shown. Live while playing.
- **Every channel alike**: the same factor for every stack and every channel of a composite.
- **Edges**: rows and columns that do not fill a bin are left out, as ImageJ's Image ▸ Transform ▸ Bin does.
- **Small images**: the factor is limited by the image size; the info then adds `(bin f: the image is smaller)`.
- **Data types**: *Mean* gives 32-bit float (64-bit for 64-bit float data and 32- or 64-bit integers), *Sum* widens
  integers, *Maximum* keeps the type.
- **On screen** the image keeps its place and size: crop rectangle, measure rectangle, mosaic tile outlines, PSF
  marks and the scale bar stay where they are.
- **Status bar** under the cursor: the pixels of the bin, the binned value and the stack's pixel, e.g.
  `x 120–121   y 64–65   …   value V  (2 × 2 mean; pixel P)`. With Composite on, the stack's pixel is left out.
- Binning is off in the 3D view, and it is not kept after you quit.

### What binning changes, and what not

| Binned | Not binned (the stack's own pixels) |
|---|---|
| The view, the histogram, *Auto* | *Save TIFF* (writes the stack as recorded) |
| *Save view as PNG*, *Copy view*: one image pixel per bin, scale bar of the larger pixels | [Measure tab](../analysis/measure.md) statistics and intensity traces |
| *Export video* | [PSF analysis](../analysis/psf.md) |
| [Orthogonal views](ortho.md) (one bin thick) | |
| [FFT](../analysis/fft.md) (its *Unbinned pixels* box shows the stack's pixels instead) | |

:::{tip}
Binning trades resolution for noise. The [FFT](../analysis/fft.md) window shows what is lost: with *Unbinned pixels*
it draws the Nyquist frequency of the bins as a dashed circle.
:::

## Notes

- Projections and binning are 2D only: in the [3D view](../3d/index.md) the lists and the binning are greyed out.
  The 3D view has projections of its own (maximum, minimum and mean intensity): see
  [3D rendering](../3d/rendering.md).
- The last processed frames are kept (up to 96 frames or 512 MB), so switching back and forth is immediate. A
  projection over all planes, or over a window of more than 8 planes, shows a wait cursor while it is computed.

**See also:** [Contrast](contrast.md) · [Composite](composite.md) · [Orthogonal views](ortho.md) ·
[Crop rectangle](crop.md) · [Save and export](../export/saving.md) · [Measure](../analysis/measure.md) ·
[FFT](../analysis/fft.md) · [3D algorithms](../3d/rendering.md#algorithms)
