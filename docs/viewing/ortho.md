# Orthogonal views

Orthogonal views show a z-stack from the side: the XZ slice below the image and the YZ slice to its right, through
a crosshair you click. Use them to check the depth of a structure, the tilt of a sample or the z resolution
without switching to 3D. A timelapse without Z gets XT and YT slices (kymographs) instead.

:::{figure} /ortho_click.gif
:alt: Animation of the orthogonal views of a two-channel heart z-stack, clicks in the image move the crosshair and the XZ and YZ slices, a click in the XZ slice moves the Z slider to plane 8
:width: 836px

A click in the image moves the crosshair, and the XZ and YZ slices show the row and the column through it; a click
in a slice also moves the Z slider to that plane (here from plane 19 to plane 8).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **View ▸ Orthogonal views**, {kbd}`O` | Orthogonal views on / off |
| Click in the image | Move the crosshair there |
| Click or drag in a slice | Move the crosshair and the Z slider (or T slider) to that point |
| Wheel over a slice | Zoom the main image |
| Double-click in a slice | Fit the main image |
| Drag the borders between the panes | Make the slices wider or narrower |
| Corner bottom right | The position: `x 600 · y 429 · z 19 / 38`, `z = 36 µm`, `slices 1 px thick` |

## How to look at a z-stack from the side

1. Select a z-stack and press {kbd}`O` (or choose **View ▸ Orthogonal views**).
2. Click on a structure in the image: the dashed crosshair moves there, and the slices show the row (XZ) and the
   column (YZ) through it, in every plane.
3. Click in the XZ or YZ slice at the depth you want: the Z slider jumps to that plane.
4. Zoom into the image with the wheel: the slices follow, so a column of the stack stays right under the same column
   of the image.

:::{figure} /ortho_2d.png
:alt: Orthogonal views of the two-channel heart z-stack, the XZ slice below the image, the YZ slice to its right, and the crosshair where the click was
:width: 100%

XZ below the image (1), YZ to its right (2), both through the crosshair (3); the corner between them gives the
position.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## XZ / YZ or XT / YT

| Stack | Slices |
|---|---|
| z-stack (also a timelapse of z-stacks) | XZ and YZ: the row and the column through the crosshair in every Z plane |
| Timelapse without Z (or with one plane) | XT and YT: the row and the column in every frame, straight-line kymographs |

The views are offered when the stack has more than one Z plane or T frame, in the 2D view.

## What the slices follow

- **Zoom and scroll** of the main image: XZ follows it horizontally, YZ vertically.
- **Display**: the same levels, lookup table and gamma, the ticked channels of a [composite](composite.md), and
  [binning](projections.md#binning) (one bin thick, drawn as large as the bin).
- **T**: a running mean or projection over T applies to the slices too.
- **Never projected over the depth axis**: with a maximum projection over Z in the image, the slices still show
  every plane. The sum gain and the SD levels of a Z projection do not apply to them.
- **Depth scale**: Z is stretched by z step / pixel size, so the slice has its true shape, as long as that fits
  the pane. A deeper stack is squeezed to fit; without a z step (and for T) the depth fills the pane.

## Details

- The crosshair starts in the centre of the image. It stays where it is when you select another stack, if it lies
  inside the new image.
- A click moves the crosshair only when the mouse moved less than 4 px; a longer drag pans the image as usual.
- In a slice, a click or a drag moves the crosshair and the depth slider. With a projection over all Z planes the Z
  slider is off, so only the crosshair moves.
- Hover over a slice: the status bar shows e.g. `x 120   Z 15`.
- The corner reads `x … · y … · z k / n`, then `z = … µm` when the z step is known, then `slices 1 px thick`, or
  with binning e.g. `rows 64–65 · columns 120–121 (bin 2 × 2)`.
- Only the rows and columns needed are read, in the background, so the views also work for large stacks.
- The slice panes take 28 % of the width and height at first. Their sizes are kept for the next session; the
  on / off state is not.
- The slices are not part of *Save view as PNG*, *Copy view* or *Export video*: these write the main image only.
- In the [3D view](../3d/index.md) the slices are empty.

:::{tip}
For a quick check of the z resolution, open a bead stack, press {kbd}`O` and click a bead: the XZ slice shows the
elongated axial profile. For numbers (FWHM in x, y and z), use the [PSF analysis](../analysis/psf.md).
:::

**See also:** [Navigate](navigate.md) · [Projections and binning](projections.md) · [3D view](../3d/index.md) ·
[PSF analysis](../analysis/psf.md)
