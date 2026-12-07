# Crop box

Cut the volume open: the 3D view renders only what lies inside a box that you move, resize and tilt with the
mouse. Use it for oblique cuts through tissue, to look inside a dense sample, or to show one block of a deep
stack.

:::{figure} /3d_crop_drag.gif
:alt: Animation of the crop box in the 3D view: the +x face handle is dragged inwards, the box is tilted by dragging inside it and moved with Shift-drag
:width: 80%

With *Edit in view* on, drag a round handle to move that face, drag inside the box to tilt it and
{kbd}`Shift`+drag inside to move it. The line at the top of the view says what the mouse does and shows the
size, tilt or centre while you drag.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

With *Edit in view* on:

| In the view | Result |
|---|---|
| drag a round handle | moves that face; the opposite face stays |
| drag inside the box | tilts the box about its centre (starts after the mouse has moved 3 px, so a click does not tilt it) |
| {kbd}`Alt`+drag or {kbd}`Ctrl`+drag inside | tilts about one axis only |
| {kbd}`Shift`+drag inside | moves the box in the plane of the screen |
| drag outside the box | turns the view as usual ({kbd}`Shift`: moves the view) |
| {kbd}`Ctrl+Z` (macOS: {kbd}`Cmd+Z`) | undoes the last change, up to 100 steps (not during a drag) |
| {kbd}`Esc` | leaves editing; the cut stays |

## How to cut an oblique slice

1. In the 3D tab, group **Crop**, tick *Crop box*. *Edit in view* switches on with it, and the view gets a
   round handle in the middle of each face.
2. Drag the handles to shrink the box around the region you want.
3. Drag inside the box to tilt it; {kbd}`Shift`+drag inside to move it.
4. Or click *Face the view*: the box turns so its front face is parallel to the screen. Drag that face's
   handle to slice perpendicular to the view.
5. Click *Edit in view* again (or press {kbd}`Esc`) to hide the handles. The cut stays.

:::{figure} /3d_crop.png
:alt: The heart z-stack cut by a tilted crop box in edit mode, the handle under the mouse with its ring and name, the hint line, and the Crop group with its numbers
:width: 100%

A tilted crop box in edit mode: the handle under the mouse with its ring and name, the hint line at the top of
the view, and the **Crop** group with the box's centre, size and tilt.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## What the view shows while editing

- **Handles:** a round handle at the centre of each face, coloured by the axis of the box: x red, y green,
  z blue. Filled for faces towards you, hollow for faces at the back.
- **Edges:** front edges solid, back edges dashed. Without *Edit in view*, only the front edges, faint.
- **Hover:** the handle under the mouse grows, gets a white ring and its name (*+x*, *−y* …). Inside the box,
  the box is tinted. The cursor changes too.
- **A face that looks at you** follows the vertical drag: up pulls it towards you.
- The box is amber; its outline and handles never appear in exports.

The hint line at the top of the view:

| Where the mouse is | Hint |
|---|---|
| outside the box | *Crop box: drag a handle to move that face · drag inside the box to tilt it, Shift-drag to move it · outside: turn the view · Ctrl+Z: undo* |
| on a handle | *Handle of the +x face: drag to move this face* |
| inside the box | *Inside the box: drag to tilt it · Shift-drag to move it* |
| inside, {kbd}`Shift` held | *Shift-drag: move the box* |
| dragging a face | the size, e.g. *x size 270.512 µm* |
| moving | *Centre …* (x, y, z) |
| tilting | *Tilt x …°  y …°  z …°* |

## The numbers

The **Crop** group shows the box as numbers. Type a value to set it.

| Row | x, y, z | Range |
|---|---|---|
| *Centre* | centre of the box along the volume's axes; 0 = centre of the volume | ±3 × the volume's diagonal |
| *Size* | edge lengths of the box along its own axes (the x, y, z handles) | 0.01 to 3 × the diagonal (µm, or the volume's unit) |
| *Tilt* | tilt of the box about the volume's axes in degrees (box = Rz · Ry · Rx); 0, 0, 0: not tilted | −180° to 180° |

The numbers are greyed out while *Crop box* is off; they show the box that ticking it brings back.

## Buttons

| Button | Effect |
|---|---|
| *Edit in view* | shows or hides the handles in the view (amber while on); gives the view the keyboard focus |
| *Undo* | back to the box before the last change ({kbd}`Ctrl+Z` in the view); up to 100 steps |
| *No tilt* | removes the tilt: the faces along the volume's axes again; centre and size stay (only for a tilted box) |
| *Face the view* | turns the box so its front face is parallel to the screen; it grows to hold the box as it was |
| *Reset* | the whole volume, not tilted |

## Keeping the box

- Unticking *Crop box* keeps the box: ticking it again brings it back, if the volume has the same size
  (±2 %).
- A stack of another size starts over at the whole volume, and the undo history is cleared.
- The box follows [Z scale](rendering.md#z-scale).

## With shadows, exports and animations

- **No reloading.** Each ray is cut to the box on the graphics card, so the view follows the mouse.
- **Shadows** are computed again after each change; what the box cuts away casts no shadow
  ([Lighting](lighting.md)).
- **Exports.** *Save PNG…*, *Copy image*, animations and 360° videos are cut to the box, without its outline
  and handles ([Export](export.md)).
- **360° video** turns about the centre of the box, so the cropped region stays in the picture.
- **Animations** follow the box, also when you change it during a preview. The crop and clip values of an
  animation script and the crop box apply together; the box itself is not scriptable
  ([Animation scripts](../animation/index.md)).

:::{figure} /formats_oif_brain_3d.png
:alt: The viewer's 3D view of an Olympus OIF two-photon stack of a cleared mouse brain, cropped to a block with yellow-orange neurons above a bright layer
:width: 100%

A deep stack is a thin bar in 3D; the crop box shows one block of it. Here an Olympus FluoView `.oif` stack of a
SeeDB-cleared Thy1-YFP-H mouse hemi-brain (241 planes 25 µm apart, 6 mm deep), cropped to planes 33–63
(0.8–1.55 mm deep), Fire lookup table.
<span class="credit">Data: Meng-Tsen Ke, Satoshi Fujimoto, Takeshi Imai, SSBD 25-Ke-SeeDB (https://ssbd.riken.jp/database/project/25), CC BY 4.0</span>
:::

**See also:** [2D crop rectangle](../viewing/crop.md) · [Lighting and shadows](lighting.md) ·
[Save PNG and 360° video](export.md) · [Animation cookbook](../animation/cookbook.md) · [The 3D view](index.md)
