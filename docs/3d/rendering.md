# Rendering and view

Choose how the rays turn the voxels into a picture, how finely they sample, which overlays are drawn and from
where you look. Pick *Maximum intensity* for a quick overview, a transparency algorithm for depth and lighting.

:::{figure} /3d_algorithms.png
:alt: The same two-channel heart volume rendered with the five algorithms of the 3D tab, side by side
:width: 100%

The five rendering algorithms on the same view and contrast. Maximum intensity is brightest, combined
transparency lets the channels hide each other, and minimum intensity is almost black on fluorescence, where
every ray passes dark voxels.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control (3D tab) | What it does | Default |
|---|---|---|
| *Algorithm* | how the values along each ray are combined | *Independent transparency* |
| *Sampling* | samples per voxel along each ray | *Normal (1 per voxel)* |
| *While moving* | what is drawn while the view turns or the contrast changes | *Fast (z planes may show)* |
| *Background* | colour behind the volume | black |
| *Bounding box*, *Scale bar*, *Axes* | overlays in the view and in exports | all on |
| *Scale bar* row | position and length of the scale bar | *view - lower left*, *Auto* |
| *3D*, *XY*, *XZ*, *YZ*, *Fit* | view presets | — |
| *Rotation*, *Zoom* | the view as numbers | — |
| *Z scale* | stretches the volume in z for display | × 1.00 |
| *Flip upward scans* | `.msr` stacks scanned upward shown first plane on top | off |

- *Algorithm*, *Sampling*, background, overlays and scale bar apply to every stack and stay for the session.
- *While moving* and *Flip upward scans* are also kept between sessions.
- *Z scale* is kept per file until it is closed; for the view, see [below](#view-presets-rotation-and-zoom).

## How to get a picture that matches 2D

1. **Rendering ▸ Algorithm:** *Maximum intensity*.
2. **Contrast:** {kbd}`Shift`+click *2D* (Min / Max of the 2D view for every channel).
3. **View:** *XY*.

On a black background this is the maximum projection of the stack, with the same Min / Max as in 2D.

## Algorithms

| Algorithm | What it shows | Lighting |
|---|---|---|
| *Independent transparency* | every channel composited front to back with its own opacity: a channel in front does not hide another channel behind it | yes |
| *Combined transparency* | the opacities of all channels add up along the ray: the first structure in front hides what lies behind it, whatever its channel | yes |
| *Maximum intensity* | the brightest value along each ray; in the *XY* view the maximum projection | no |
| *Minimum intensity* | the darkest value along each ray: dark structures inside bright tissue; in *XY* the minimum projection | no |
| *Mean intensity* | the mean along each ray, an X-ray-like look; in *XY* the mean projection | no |

- The first three are 3Dscript's; *Minimum* and *Mean intensity* are not in 3Dscript.
- Only the part of a ray inside the volume (and inside the [crop box](crop-box.md)) counts.
- The transparency modes look darker than *Maximum intensity*: dim voxels are also more transparent
  (*Opacity γ*), and thin structures let the background through.
- [Lighting and shadows](lighting.md) need a transparency algorithm: the intensity projections have no depth.

## Sampling

| Choice | Samples per voxel along a ray |
|---|---|
| *Fast (0.5 per voxel)* | coarser, faster |
| *Normal (1 per voxel)* | the default |
| *Fine (2 per voxel)* | smoother, slower |

Saved images and animations use at least *Normal*.

## While moving

What the view draws while it turns, zooms or the contrast changes. Once the view rests, it draws at full
quality.

| Choice | While moving |
|---|---|
| *Fast (z planes may show)* | larger ray steps: on large volumes the z planes can show as stripes for a moment (the default) |
| *Smooth* | half resolution at the normal step, no stripes |
| *Full quality* | always full quality; slower on large volumes |

- Kept between sessions.
- A full-quality frame follows 200 ms after the last change.
- If a full-quality frame takes 12 ms or less, every moving frame is full quality anyway.
- *Fast* also halves the resolution when a full-quality frame takes more than 40 ms.
- Saved images, animations and videos are always drawn at full quality.

## Background and overlays

| Control | Effect |
|---|---|
| *Background* | colour button (black at first); the dialog *Background colour* shows the result live, *Cancel* restores |
| *Bounding box* | grey outline of the edges of the volume that face you |
| *Scale bar* | scale bar ({kbd}`B`); position and length in the row below |
| *Axes* | x (red), y (green), z (blue) axes of the volume, lower right; lower left while the scale bar is at *view - lower right*. An axis that points at you is a dot |

Overlays are drawn in the view and in saved images, copies, animations and videos.

:::{tip}
For print or slides, set the background to white; an animation script can also change the colours of the
background, box and scale bar ([Cookbook](../animation/cookbook.md)).
:::

## Scale bar

The positions are 3Dscript's:

| Position | Drawn as |
|---|---|
| *view - lower left* (default), *view - lower right*, *view - upper left*, *view - upper right* | a bar in the plane of the screen at that corner; exact for lengths parallel to the screen, not along an axis turned out of it |
| *object - lower left front* … *object - upper right back* (8 corners of the box) | three bars of the same true length along the x, y and z edges of the box from that corner, with one label; exact in any rotation |

- The length box next to the position: *Auto* (0) or a length in µm (or the unit of the volume).
- *Auto*, view positions: a round length (1, 2, 5 × 10ⁿ) near 18 % of the view width; it follows the zoom.
- *Auto*, object positions: the largest round length that fits the shortest side of the box (if that is at
  least 20 px on the screen; else as for the view positions).
- With a [Z scale](#z-scale), the label says so, e.g. *100 µm (z ×3)*.
- Position and length are enabled only while *Scale bar* is ticked.

## View: presets, rotation and zoom

| Button | View |
|---|---|
| *3D* | oblique view from above the front ({kbd}`R` or {kbd}`Home` in the view) |
| *XY* | looking along z: x right, y down, as the 2D view |
| *XZ* | x right, z down |
| *YZ* | y right, z down |
| *Fit* | zoom so the volume fills the view; rotation unchanged ({kbd}`F` in the view) |

Every preset is fitted.

| Field | Range | Meaning |
|---|---|---|
| *Rotation* X, Y, Z | −180° to 180° | 3Dscript's angles (R = Ry · Rz · Rx); type a value or watch them while you drag |
| *Zoom* | 0.05–50 | 1 = the whole volume fits the view at any rotation; the wheel zooms too |

A new volume of the same size (±2 %), such as the next time point, keeps the view. A volume of another size
starts at the *3D* preset, fitted.

## Z scale

:::{figure} /3d_zscale.png
:alt: The thin heart z-stack in 3D at Z scale 1 and stretched three times in z, from the same angle
:width: 100%

Z scale stretches z for display only, without reloading: the 76 µm thin stack (403.7 µm wide) at × 1 and
× 3. The scale bar and the axes say z ×3 while it is stretched.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

*Z scale* stretches the volume in z for display (× 2 shows it twice as deep), without loading it again.
Use it to see thin stacks better, or when the z step of a file is unknown or wrong.

- Range × 0.05 to × 50; default × 1.00.
- Labels: the tripod *z ×3*, the scale bar *(z ×3)*, the 3D tab's info line *shown z ×3*. An object scale
  bar's z leg keeps its true length.
- The opacity is not changed: the volume looks equally dense.
- Kept per file until the file is closed.
- **Orange** when the z step was guessed: the file has no z step (it is taken equal to the pixel size) or no
  calibration. The tooltip names the z step of the file.

:::{tip}
To show the true depth of a file without z step, set *Z scale* to the true z step divided by the pixel size,
or enter the z step in **Tools ▸ Calibration…** for any format ([Calibration](../formats/calibration.md)).
:::

## Flip upward scans

For ImSpector `.msr` stacks only. ImSpector counts z downward (z > 0: the objective, and so the focal plane,
moves down). A stack with a negative z length was scanned upward: its first plane is the deepest. The Info tab
says so in *Z scan*, e.g. *xyz-Table Z, 0 → -555 µm (scanned upward), 556 planes*.

- Shown as recorded, such a stack is the mirror image in z of the same sample scanned downward.
- Ticked, the 3D view shows the planes of upward scans in reverse order, the first plane on top; the volume
  loads again. The info line then says *scanned upward: planes in reverse order (Flip upward scans)*.
- Enabled only for a stack scanned upward. Off at first; kept between sessions.
- The 2D view and exports keep the recorded order.

See [ImSpector .msr](../formats/msr.md) for how the z step and direction are read.

**See also:** [Channels and contrast](channels.md) · [Lighting](lighting.md) · [Crop box](crop-box.md) ·
[Performance](performance.md) · [The 3D view](index.md)
