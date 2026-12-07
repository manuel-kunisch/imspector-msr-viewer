# Crop rectangle

The crop rectangle shows only a part of the 2D image, straight or tilted, and the exports write only that part.
Use it to cut a figure panel out of a large field, or to turn a tilted structure (a vessel, a muscle fibre)
horizontal before you save it.

:::{figure} /crop_2d_drag.gif
:alt: Animation of the 2D crop rectangle on a two-channel heart image being resized at a corner, tilted with the round handle and moved by dragging inside
:width: 960px

With *Edit in view* on, a corner handle resizes the crop rectangle, the round handle tilts it and a drag inside
moves it; the hint line at the top of the view and the *Crop* group show the values live.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **View ▸ Crop rectangle**, or *Crop rectangle* in the *Crop* group of the *Display* tab | Crop on / off |
| *Edit in view* (yellow while on) | Shows the handles in the view |
| Square handle at a corner | Drag: resize both sides |
| Square handle in the middle of an edge | Drag: move that edge |
| Round handle on the stem above the top edge | Drag: tilt; with {kbd}`Shift` in steps of 15° |
| Drag inside the rectangle | Move it |
| Drag outside the rectangle | Move (pan) the image as usual |
| *Centre x*, *y*, *Width*, *Height*, *Tilt* | Type the rectangle in image pixels and degrees |
| *Undo* / {kbd}`Ctrl+Z` in the view | Back to the rectangle before the last change |
| *No tilt* | Remove the tilt; centre and size stay |
| *Reset* | The whole image, not tilted |
| {kbd}`Esc` in the view | End editing (the handles go, the crop stays) |

## How to crop a region

1. Choose **View ▸ Crop rectangle**. The rectangle covers the whole image (or comes back where it was for an image of
   this size) and its handles appear (*Edit in view* is switched on).
2. Drag a corner handle to resize; drag inside to move the rectangle over the region you want.
3. To straighten a tilted structure, drag the round handle until it lies horizontal (hold {kbd}`Shift` for steps of
   15°).
4. Fine-tune by typing *Centre x*, *y*, *Width*, *Height* or *Tilt* in the *Crop* group.
5. Press {kbd}`Esc` to hide the handles.
6. Save with **File ▸ Save view as PNG…**, **Copy view** or **Export video (MP4)…**: only the rectangle is written,
   a tilted one straightened.

:::{figure} /crop_2d.png
:alt: A tilted crop rectangle in 2D with its handles, the hint line at the top and the Crop group with its numbers
:width: 100%

A tilted crop rectangle (−18°) on a maximum projection: outside it the image is dimmed. The hint line at the top
says what a drag on the handle under the mouse does; the *Crop* group (bottom right) shows centre, size and tilt.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## In the view

- Outside the rectangle the image is dimmed; the rectangle has a yellow outline.
- The handle under the mouse is drawn larger, and the cursor shows what a drag does there.
- A hint line at the top of the view says what to do:
  - idle: "Crop: drag a square handle to resize · the round handle to tilt · inside to move · outside: move the
    image · Ctrl+Z: undo";
  - over a handle: e.g. "Corner handle: drag to resize", "Edge handle: drag to move this edge", "Tilt handle: drag
    to turn the rectangle (Shift: steps of 15°)", "Inside: drag to move the rectangle";
  - while dragging: the size (`400 × 300 px`), the centre (`Centre x 512.0  y 384.0 px`) or the angle
    (`Tilt 12.5°  (Shift: steps of 15°)`).
- Only one rectangle has handles at a time: switching on the [measure rectangle](../analysis/measure.md) editing
  hides the crop rectangle's handles, and the other way round.

## The numbers

- Image pixels: *Centre x* to the right, *y* downward, from the top-left corner of the image. One decimal.
- *Width* and *Height*: at least 1 px. *Tilt*: −180° to 180°, clockwise on screen, arrows step 5°.
- Type a value and press {kbd}`Enter` (or leave the field) to apply it.
- While the crop is off the fields are greyed out; they show the rectangle that switching on will bring back.

## Undo

- *Undo* goes back one change at a time, up to 100 changes.
- {kbd}`Ctrl+Z` in the view does the same, but only while *Edit in view* is on. The *Undo* button works any time.

## What the exports write

| Uses only the rectangle | Ignores it (whole image) |
|---|---|
| *Save view as PNG*, *Copy view* | *Save TIFF* |
| *Export video (MP4)* | [Measure tab](../analysis/measure.md) statistics |
| [FFT](../analysis/fft.md) (its info line says `crop rectangle`) | [PSF analysis](../analysis/psf.md), [line scan](../analysis/linescan.md) |
| | The histogram and *Auto* (whole frame) |

- **Straight rectangle**: the pixels inside, rounded to whole pixels. A part outside the image is cut off.
- **Tilted rectangle**: resampled straight (bilinear), black where it leaves the image.
- **With binning**: the bins whose centres lie inside the rectangle.

:::{tip}
For statistics of a region, use the [measure rectangle](../analysis/measure.md) instead: it has the same handles
and does not cut the view. Its *Like the crop* button puts it where the crop rectangle is.
:::

## What is kept

- The rectangle stays from frame to frame and for other stacks of the same size (e.g. the other channels).
- A stack of another size starts over with the whole image, and the undo history is cleared.
- Switching the crop off and on again brings back the last rectangle for an image of that size.
- Nothing of it is kept after you quit.
- The crop rectangle is 2D only. The 3D view has a crop box of its own: see [Crop box](../3d/crop-box.md).

**See also:** [Navigate](navigate.md) · [Projections and binning](projections.md) · [Measure](../analysis/measure.md)
· [Save and export](../export/saving.md) · [Crop box in 3D](../3d/crop-box.md) · [FFT](../analysis/fft.md)
