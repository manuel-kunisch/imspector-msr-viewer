# Command reference

Every command of the 3D animation language on one page: syntax, a copy-paste example and what it does. The
language is that of the Fiji plugin 3Dscript (3Dscript scripts run here unchanged). It animates whatever z-stack
the 3D view shows: TIFF, CZI, LIF, ND2, .msr or any other file the viewer opens.

**Jump to:** [Cheat sheet](#cheat-sheet) · [Units](#units-at-a-glance) ·
[Frames and structure](#frames-and-structure) · [Transitions](#transitions) ·
[Transformations](#transformations) · [Channel properties](#channel-properties) ·
[Global properties](#global-properties) · [Named values](#named-values) · [Macros](#macros) ·
[Limits](#limits) · [Typing rules](#typing-rules) · [Error messages](#error-messages)

:::{figure} /anim_channel_fade.gif
:alt: A two-channel heart tissue stack rocks gently while its green channel fades out, leaving the red channel alone, and fades back in.
:width: 480px

Commands of this page at work: a tilt, a turn back and forth about the stack's own axis, and
`change channel 2 weight` fading the green channel out and in again, all with `ease-in-out`.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// rock the stack gently while channel 2 fades out and in again
At frame 0 rotate by 10 degrees around (0, 0, 1)
From frame 0 to frame 36 rotate by 40 degrees around (0, 0, 1) ease-in-out
From frame 36 to frame 72 rotate by -40 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
At frame 0 zoom by a factor of 0.85
From frame 6 to frame 26 change channel 2 weight to 0 ease-in-out
From frame 44 to frame 64 change channel 2 weight to 1 ease-in-out
```
::::

## Cheat sheet

Every statement form and the most used actions in one script. In the tables below, `<…>` stands for a number, a
tuple `(a, b, c)`, a [named value](#named-values) or a [macro](#macros) name.

:::{div} cheatsheet
```3dscript
// a comment: the rest of the line is ignored
At frame 0 rotate by 30 degrees around (0, 0, 1)                 // at one frame; holds afterwards
From frame 0 to frame 100 rotate by 360 degrees around (0, 0, 1) ease-in-out   // over a range, with a transition
At frame 0 rotate by -60 degrees vertically                      // acts on the result of the lines above
From frame 100 to frame 150:                                     // a header: the '- ' lines below run over 100-150
- zoom by a factor of 1.5 ease-out
- translate by (20, -10, 0)                                      // µm at zoom 1: x right, y down, z into the screen
- change channel 2 weight to 0                                   // one channel: 1, 2, ...
From frame 150 to frame 200 change all channels' front clipping to 0     // every channel
At frame 150 change channel 1 color to magenta                   // a named value, or (255, 0, 255)
At frame 150 change background color to (255, 255, 255)          // a global property: no channel
From frame 0 to frame 200 change timepoint to 20                 // stacks with time points
From frame 200 to frame 290 rotate by rock degrees horizontally  // a name in place of a number: a macro
At frame 300 reset transformation                                // back to the XY view at zoom 1

script
function rock(t) {
    return 20 * sin(2 * PI * (t - 200) / 90);
}
```
:::

## Units at a glance

| Quantity | Unit |
|---|---|
| frames | whole numbers; the movie runs from frame 0 to the largest end frame |
| angles | degrees, about screen axes: x right, y down, z into the screen |
| `translate` | µm along the screen axes, measured at zoom 1 |
| `zoom` | a factor, 1 = unchanged; frame 0 is the XY view at zoom 1 (the data just fits the picture) |
| intensity and alpha (Min, Max) | data values of the channel, as in its histogram |
| gamma | 1 = linear |
| colours | 0 … 255 for red, green and blue |
| `weight`, `lighting` | 0 … 1 |
| bounding box (crop) | voxels of the original stack, before binning: 0 … width, height or depth |
| clipping | about one voxel per unit, along the view ray from the volume centre; negative = towards you |
| `timepoint` | 1 = the first time point |
| scale bar | length in µm; width and offset in pixels |

## How to use an example

1. Show a z-stack in the 3D view, then open **View ▸ 3D animation…** (or *Animate…* in the 3D tab).
2. Copy a line (every example below is a complete line) or a block (copy button at its upper right) into the
   editor.
3. Change frames and numbers, then press {kbd}`Ctrl+R` (*Preview*) to play it in the 3D view.
4. If a line is wrong, it is underlined and the line under the editor says what is expected: look it up in
   [Error messages](#error-messages).

:::{tip}
- Examples with `channel 2` need two channels in the 3D view (Composite on).
- {kbd}`F1` in the animation window (**Help ▸ Language reference**) opens a short version of these tables in a
  separate window that can stay open while you type. The completion list ({kbd}`Ctrl+Space` or {kbd}`Ctrl+K`) shows each property's
  current value and range. See [The animation editor](editor.md).
:::

## Frames and structure

| Syntax | Example | Meaning |
|---|---|---|
| `At frame <frame> <action>` | `At frame 0 zoom by a factor of 0.8` | the action happens at that frame and holds afterwards |
| `From frame <frame> to frame <frame> <action>` | `From frame 0 to frame 100 rotate by 360 degrees horizontally` | the action runs from the first to the second frame, then holds |
| `<frames>:` then `- <action>` lines | `From frame 100 to frame 150:`<br>`- zoom by a factor of 2`<br>`- change channel 2 weight to 0` | a header: each `-` line below it runs over the header's frames |
| `<action> <transition>` | `From frame 0 to frame 50 rotate by 90 degrees vertically ease-in` | the speed curve of this line (default `linear`), see [Transitions](#transitions) |
| `// <comment>` | `At frame 0 reset transformation // the XY view` | the rest of the line is ignored |
| `script` then `function <name>(t) { … }` | see [Macros](#macros) | a block of macro functions |

**The movie**

- The frames run from 0 to N, N being the largest end frame of all lines: N + 1 frames.
  `From frame 0 to frame 100 …` alone makes 101 frames.
- Frame numbers are whole numbers from -100000 to 100000.
- `From frame A to frame B`: nothing happens before A, all of it is done at B and kept afterwards.
- A transformation may start before frame 0: it is then partly done at frame 0
  (`From frame -10 to frame 10 zoom by a factor of 3` starts at zoom 2).
- A `change` whose range starts before frame 0 and ends at 0 or later is an error; one that lies wholly before
  frame 0 has no effect.
- A transition after an `At frame` line changes nothing.
- A reversed range (`From frame 50 to frame 10 …`) is a jump at frame 10.

**Headers and `-` lines**

- A header is any line that ends with `:`. Its text is put in front of each `-` line below it, so it can hold
  more than the frames:

  ```3dscript
  // the same as: From frame 0 to frame 50 change channel 1 max intensity to 2000 (and so on)
  From frame 0 to frame 50 change channel 1:
  - max intensity to 2000
  - weight to 0.5 ease-out
  ```

- A `-` line belongs to the last header above it, also across blank lines, comments and other lines.
- The blank after `-` is optional, and `-` lines may be indented.
- Put a transition at the end of each `-` line, never on the header: there it would stand before the action.
- A header without `-` lines does nothing.

## Transitions

:::{figure} /anim_transitions.gif
:alt: Four copies of the heart z-stack turning by 120 degrees in step, with the transitions linear, ease-in, ease-out and ease-in-out, each with a bar showing how far its turn has got.
:width: 100%

The same line with four transitions: all start and end at the same frames and the same angle; the bars show how
far each turn has got at that frame.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Transition | Example | Speed | Done at 25 / 50 / 75 % of the time |
|---|---|---|---|
| `linear` | `From frame 0 to frame 100 rotate by 360 degrees horizontally linear` | constant (also without a transition) | 25 / 50 / 75 % |
| `ease-in` | `From frame 0 to frame 100 zoom by a factor of 2 ease-in` | starts slowly | 9 / 32 / 62 % |
| `ease-out` | `From frame 0 to frame 100 translate horizontally by 100 ease-out` | ends slowly | 38 / 68 / 91 % |
| `ease-in-out` | `From frame 0 to frame 100 change channel 1 max intensity to 2000 ease-in-out` | starts and ends slowly | 13 / 50 / 87 % |
| `ease` | `From frame 0 to frame 100 rotate by 90 degrees vertically ease` | a short gentle start, then fast, ends slowly | 41 / 80 / 96 % |

- The transition is the last word of a line, after a blank.
- It shapes transformations and the numbers of a `change`; macro values ignore it.
- The curves are the cubic Bézier timing curves of CSS, as in 3Dscript. `(none)` from the completion list means
  `linear`.

## Transformations

| Syntax | Example | Meaning |
|---|---|---|
| `rotate by <degrees> degrees horizontally` | `From frame 0 to frame 100 rotate by 360 degrees horizontally` | about the vertical screen axis |
| `rotate by <degrees> degrees vertically` | `At frame 0 rotate by -30 degrees vertically` | about the horizontal screen axis |
| `rotate by <degrees> degrees around (<vx>, <vy>, <vz>)` | `At frame 0 rotate by 45 degrees around (0, 0, 1)` | about any axis in screen coordinates (its length does not matter) |
| `translate horizontally by <dx>` | `From frame 0 to frame 50 translate horizontally by 100` | µm to the right (negative: left) |
| `translate vertically by <dy>` | `From frame 0 to frame 50 translate vertically by -50` | µm down (negative: up) |
| `translate by (<dx>, <dy>, <dz>)` | `From frame 0 to frame 50 translate by (100, -50, 0)` | µm along the screen axes; dz has no visible effect |
| `zoom by a factor of <zoom>` | `From frame 0 to frame 50 zoom by a factor of 2` | about the centre of the view (1 = unchanged) |
| `reset transformation` | `At frame 200 reset transformation` | from this frame on, drops the transformations of the lines above it |

- **Relative.** Each line adds its own movement: none at its first frame, all of it at its last, kept afterwards.
- **Sign.** A positive angle turns `horizontally` the front to the left, `vertically` the front downwards and
  `around (0, 0, 1)` the picture clockwise; a negative angle turns the other way.
- **Order.** Each line acts on the result of the lines above it, in screen space. A rotation about the object's own
  axis goes first; a translation that moves the finished view goes last
  ([Order matters](language.md#order-matters)).
- **Frame 0** is the data's XY view at zoom 1, not the 3D tab's view. **Record ▸ Transformation** or *Key frame*
  write the 3D tab's view as lines ([Key frames](keyframes.md)).
- **Centre.** Rotations and zooms act about the centre of the view, where the volume centre is at frame 0.
- **µm at zoom 1.** A zoom line below a translation also scales the shift; a zoom line above it does not.
- **Zoom over a range** grows the factor evenly: `zoom by a factor of 2` over frames 0–10 is 1.4 at frame 4.
- **The view is orthographic**: a shift in z (into the screen) shows nothing.
- **Reset** keeps the lines below it, which act from the XY view on. Over a range it acts from the first frame.
- A negative zoom is shown as a rotation by 180 degrees in the screen plane (the line under the editor says so);
  zoom 0 becomes a tiny zoom.

::::::{grid} 1 1 2 2
:gutter: 3

:::::{grid-item}
::::{figure} /anim_turntable.gif
:alt: A two-channel heart tissue z-stack, tilted towards the viewer, turns once about its own vertical axis.
:width: 100%

Own axis first: the turn about (0, 0, 1) stands above the tilt, so the tilted stack turns about its own z axis.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// tilt the stack towards you, then turn it once about its own z axis
At frame 0 rotate by 30 degrees around (0, 0, 1)
From frame 0 to frame 72 rotate by 360 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
At frame 0 zoom by a factor of 0.85
```
::::
:::::

:::::{grid-item}
::::{figure} /anim_zoom_fly.gif
:alt: The view of a two-channel liver stack zooms in onto a group of nuclei, stays there a moment, and zooms back out to the whole stack.
:width: 100%

Translate, then zoom: the shift brings a group of nuclei to the centre, the zoom below it enlarges about the
centre. The second block undoes both in reverse order.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// zoom in onto a group of nuclei, stay a moment, then back out
At frame 0 rotate by 20 degrees around (0, 0, 1)
At frame 0 rotate by -50 degrees vertically
At frame 0 zoom by a factor of 0.85
From frame 8 to frame 34:
- translate by (4, 38, 0) ease-in-out
- zoom by a factor of 2.5 ease-in-out
From frame 46 to frame 72:
- zoom by a factor of 0.4 ease-in-out
- translate by (-4, -38, 0) ease-in-out
```
::::
:::::
::::::

## Channel properties

| Scope | Example | Changes |
|---|---|---|
| `change channel <N> <property> to <value>` | `At frame 0 change channel 2 weight to 0` | one channel, N = 1, 2, … of the channels the 3D view shows |
| `change all channels' <property> to <value>` | `At frame 0 change all channels' max intensity to 2000` | every channel |

- **Absolute.** A `change` goes from the value the property has at the line's first frame to the target, then
  stays there.
- **Start values** are the 3D tab's (contrast, colour, weight, lighting) when the preview starts; a property no line
  changes keeps the 3D tab's value.
- **Two lines on one property** at the same frame: the line further down wins.
- **Values:** a number, a tuple `(a, b, c)`, a named value or a macro name; a tuple may mix numbers and macro names.

**Jump to:** [Intensity and opacity](#intensity-and-opacity) · [Colour and lookup table](#colour-and-lookup-table) ·
[Weight](#weight) · [Bounding box](#bounding-box) · [Clipping](#clipping) · [Lighting](#lighting)

### Intensity and opacity

| Property | Value | Example | Meaning |
|---|---|---|---|
| `min intensity` | `<min>` | `At frame 0 change channel 1 min intensity to 100` | display Min (data value), 3D tab *Min* |
| `max intensity` | `<max>` | `From frame 0 to frame 50 change channel 1 max intensity to 3000` | display Max (data value), 3D tab *Max* |
| `intensity gamma` | `<gamma>` | `At frame 0 change channel 1 intensity gamma to 0.8` | brightness curve between Min and Max (1 = linear), 3D tab *Gamma* |
| `intensity` | `(<min>, <max>, <gamma>)` | `At frame 0 change channel 2 intensity to (50, 1500, 1)` | the three above at once |
| `min alpha` | `<min>` | `At frame 0 change channel 1 min alpha to 200` | below this value the channel is fully transparent |
| `max alpha` | `<max>` | `At frame 0 change channel 1 max alpha to 3000` | above this value it is fully opaque |
| `alpha gamma` | `<gamma>` | `At frame 0 change channel 1 alpha gamma to 2` | how fast the opacity rises, 3D tab *Opacity γ* |
| `alpha` | `(<min>, <max>, <gamma>)` | `At frame 0 change all channels' alpha to (100, 2000, 2)` | the three above at once |

:::{note}
**The opacity range follows Min / Max.** As in the 3D tab, a channel's `min alpha` and `max alpha` stay equal to
its `min intensity` and `max intensity`. A line that sets `min alpha`, `max alpha` or `alpha` for that channel (or
for `all channels'`) separates them for the whole movie, also before that line's frame; the opacity range then
starts from the 3D tab's Min / Max.
:::

### Colour and lookup table

| Property | Value | Example | Meaning |
|---|---|---|---|
| `color` | `(<red>, <green>, <blue>)` or a colour name | `At frame 0 change channel 2 color to magenta`<br>`At frame 0 change channel 1 color to (255, 128, 0)` | 0 … 255 each; shown while `lookup table` is `fixed channel color` |
| `lookup table` | `fixed channel color`, `image lookup table` (or 0, 1) | `At frame 40 change channel 1 lookup table to fixed channel color` | the colour above, or the LUT the channel has in the 3D tab (Fire, Viridis, HiLo, Inverted) |

- Start: `image lookup table` for a channel with a LUT, else `fixed channel color`. The start colour of a channel
  with a LUT is the LUT's brightest colour.
- Colours are rounded to whole numbers and kept within 0 … 255; over a range they blend smoothly.
- With `image lookup table`, a channel without a LUT keeps its 3D-tab colour and `color` lines do not show.

```3dscript
// channel 1 has the Fire LUT in the 3D tab: switch to a fixed colour, then blend it to cyan
At frame 40 change channel 1 lookup table to fixed channel color
From frame 40 to frame 80 change channel 1 color to cyan
```

### Weight

| Property | Value | Example | Meaning |
|---|---|---|---|
| `weight` | `<weight>` | `From frame 105 to frame 125 change channel 2 weight to 0` | 0 hides the channel, 1 = full, in between fades (3D tab *Weight*, 0–100 %) |

### Bounding box

| Property | Value | Example | Meaning |
|---|---|---|---|
| `bounding box min x` | `<x>` | `At frame 0 change all channels' bounding box min x to 256` | crop: first voxel column (0 = all) |
| `bounding box max x` | `<x>` | `At frame 0 change all channels' bounding box max x to 768` | crop: end voxel column (the width = all) |
| `bounding box min y` | `<y>` | `At frame 0 change all channels' bounding box min y to 256` | crop: first voxel row (0 = all) |
| `bounding box max y` | `<y>` | `At frame 0 change all channels' bounding box max y to 768` | crop: end voxel row (the height = all) |
| `bounding box min z` | `<z>` | `At frame 0 change all channels' bounding box min z to 5` | crop: first plane (0 = all) |
| `bounding box max z` | `<z>` | `At frame 0 change all channels' bounding box max z to 30` | crop: end plane (the depth = all) |
| `bounding box x` | `(<xmin>, <xmax>)` | `At frame 0 change all channels' bounding box x to (256, 768)` | crop in x, both ends |
| `bounding box y` | `(<ymin>, <ymax>)` | `At frame 0 change channel 1 bounding box y to (0, 512)` | crop in y, both ends |
| `bounding box z` | `(<zmin>, <zmax>)` | `At frame 0 change channel 2 bounding box z to (0, 19)` | crop in z, both ends |

- **Units:** voxels of the original stack, before binning; the 3D tab's *Resolution* does not change the numbers.
- `max` is the end: the width, height or depth (number of planes) keeps everything. Start: the whole stack.
- Values are rounded to whole voxels and kept within 0 … the size.
- The box lies along the data's own axes and turns with the volume. The tilted [crop box](../3d/crop-box.md) of
  the 3D tab is not scriptable: it applies as set there.

:::{figure} /anim_crop_reveal.gif
:alt: A heart tissue stack is built up plane by plane, from the bottom to the top, inside its outline.
:width: 400px

`bounding box min z` from the last plane (37 of 38) to 0: the stack is built up plane by plane.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// build the stack up plane by plane from the bottom: the bounding box grows in z
At frame 0 rotate by -60 degrees vertically
At frame 0 rotate by 25 degrees horizontally
At frame 0 zoom by a factor of 0.85
At frame 0 change all channels' bounding box min z to 37
From frame 5 to frame 80 change all channels' bounding box min z to 0
```
::::

### Clipping

| Property | Value | Example | Meaning |
|---|---|---|---|
| `front clipping` | `<front>` | `At frame 0 change all channels' front clipping to 0` | cuts off what lies in front of this depth |
| `back clipping` | `<back>` | `At frame 0 change all channels' back clipping to 10` | cuts off what lies behind this depth |
| `front/back clipping` | `(<front>, <back>)` | `At frame 0 change all channels' front/back clipping to (-5, 5)` | both: a slab |

- **Depth** along the view ray from the volume centre; negative = towards you. The cuts stay parallel to the
  screen while the volume turns.
- **Unit:** about one voxel of the original stack (exactly the voxel size for cubic voxels; otherwise it depends on
  the view direction).
- **No clipping:** ± half the diagonal of the stack, 0.5 · √(width² + height² + depth²) voxels: ≈ 724 for
  1024 × 1024 × 38. This is also the start value and the range the completion list shows.

:::{figure} /anim_clip_slab.gif
:alt: Inside the outline of a tilted heart tissue stack, a slab of tissue moves from the front to the back while everything in front of and behind it is cut away.
:width: 400px

`front/back clipping` from (-400, -310) to (310, 400): a slab 90 units thick sweeps from the front to the back
of the stack.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// a slab of the stack (front/back clipping) sweeps from the front to the back
At frame 0 rotate by -45 degrees vertically
At frame 0 rotate by 25 degrees horizontally
At frame 0 zoom by a factor of 0.85
At frame 0 change all channels' front/back clipping to (-400, -310)
From frame 5 to frame 85 change all channels' front/back clipping to (310, 400)
```
::::

### Lighting

| Property | Value | Example | Meaning |
|---|---|---|---|
| `lighting` | `on`, `off` (or 0 … 1) | `From frame 6 to frame 26 change channel 1 lighting to on ease-in-out` | lit or unlit; in between blends the two pictures |
| `object light` | `<weight>` | `At frame 0 change channel 1 object light to 0.4` | the share of the unlit colour that is kept, 3D tab *Object* |
| `diffuse light` | `<weight>` | `At frame 0 change channel 1 diffuse light to 0.8` | brightness of the surfaces that face the light, *Diffuse* |
| `specular light` | `<weight>` | `At frame 0 change channel 1 specular light to 0.3` | strength of the highlights, *Specular* |
| `shininess` | `<shininess>` | `At frame 0 change channel 1 shininess to 12` | higher = smaller, sharper highlights, *Shininess* |
| `light` | `(<object>, <diffuse>, <specular>, <shininess>)` | `At frame 0 change channel 1 light to (0.4, 0.8, 0.3, 12)` | the four above at once |

- Start: on for a channel the 3D tab's *Light* lights, else off; the material from the 3D tab's *Lighting* group.
- Where the light comes from, *Fixed to the view* or *Turns with the sample*, and the shadows are set in the 3D tab
  ([Lighting and shadows](../3d/lighting.md)); no script line changes them.
- Lighting needs a transparency algorithm: it is not drawn with maximum, minimum or mean intensity.

:::{figure} /anim_lighting.gif
:alt: Cell nuclei in a liver slice turn once in 3D while lighting with shadows fades in, making them look sculpted, and fades out again.
:width: 400px

`lighting` from `off` to `on` and back blends the unlit and the lit picture; `light` sets the material. *Light*
and *Shadows* are ticked in the 3D tab.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// the nuclei turn once; the lighting fades in and out again
// (Light and Shadows are ticked in the 3D tab)
At frame 0 change channel 1 light to (0.5, 1.0, 0.6, 20)
At frame 0 change channel 1 lighting to off
At frame 0 rotate by 30 degrees around (0, 0, 1)
From frame 0 to frame 72 rotate by 360 degrees around (0, 0, 1)
At frame 0 rotate by -50 degrees vertically
At frame 0 zoom by a factor of 0.85
From frame 6 to frame 26 change channel 1 lighting to on ease-in-out
From frame 48 to frame 68 change channel 1 lighting to off ease-in-out
```
::::

:::{tip}
A channel that was never lit in the 3D tab has the material object 1, diffuse 0, specular 0, which looks unlit.
Set `light` as well, e.g. `At frame 0 change channel 1 light to (0.4, 0.8, 0.3, 12)` (what *Light* in the 3D tab
sets).
:::

## Global properties

`change <property> to <value>`, without `channel`.

| Property | Value | Example | Meaning |
|---|---|---|---|
| `background color` | `(<red>, <green>, <blue>)` or a colour name | `From frame 10 to frame 35 change background color to white` | 0 … 255 each |
| `timepoint` | `<timepoint>` | `From frame 0 to frame 90 change timepoint to 19` | time point, 1 = first; rounded, kept within 1 … the last, loaded when it changes |
| `rendering algorithm` | an algorithm name or a number | `At frame 30 change rendering algorithm to maximum intensity` | as in the 3D tab, see [Named values](#named-values) |
| `scalebar visibility` | `on`, `off` | `At frame 0 change scalebar visibility to off` | show the scale bar |
| `scalebar length` | `<length>` | `At frame 0 change scalebar length to 50` | µm (0 = automatic) |
| `scalebar color` | `(<red>, <green>, <blue>)` or a colour name | `At frame 0 change scalebar color to yellow` | 0 … 255 each |
| `scalebar width` | `<width>` | `At frame 0 change scalebar width to 3` | line width (pixels) |
| `scalebar position` | a position name or 0 … 11 | `At frame 0 change scalebar position to view - lower right` | see [Scale bar positions](#scale-bar-positions) |
| `scalebar offset` | `<offset>` | `At frame 0 change scalebar offset to 20` | distance from the corner (pixels) |
| `bounding box visibility` | `on`, `off` | `At frame 0 change bounding box visibility to on` | show the outline of the volume |
| `bounding box color` | `(<red>, <green>, <blue>)` or a colour name | `At frame 0 change bounding box color to (128, 128, 128)` | 0 … 255 each |
| `bounding box width` | `<width>` | `At frame 0 change bounding box width to 2` | line width (pixels) |

- `timepoint` needs a stack with time points (any format with a T axis); 0 and below count as 1.
- An automatic scale bar starts at the length it shows now; 0 or less switches back to automatic.
- Switch the algorithm with `At frame`: there is nothing to blend between two algorithms.
- `bounding box visibility`, `color` and `width` are the outline; cropping is the channel property
  [`bounding box min x` …](#bounding-box).
- Not in the language: the light direction, shadows, the tilted crop box, *Sampling*, *Z scale*, *Axes* and the
  other 3D-tab settings. They stay as set in the 3D tab.

::::::{grid} 1 1 2 2
:gutter: 3

:::::{grid-item}
::::{figure} /anim_white_background.gif
:alt: A heart tissue stack turns slightly while its black background changes to white and the box and scale bar turn black, as for print.
:width: 100%

For print: `background color` to `white`, `bounding box color` and `scalebar color` to (0, 0, 0) over 25 frames.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// for print: a white background with a black box and scale bar
At frame 0 rotate by 20 degrees around (0, 0, 1)
From frame 0 to frame 60 rotate by 30 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
At frame 0 zoom by a factor of 0.85
From frame 10 to frame 35:
- change background color to white
- change bounding box color to (0, 0, 0)
- change scalebar color to (0, 0, 0)
```
::::
:::::

:::::{grid-item}
::::{figure} /anim_timelapse_3d.gif
:alt: A Zeiss LSM timelapse shown in 3D with the Fire lookup table turns slowly while its 19 time points play.
:width: 100%

A Zeiss LSM timelapse: `change timepoint to 19` over 90 frames plays the 19 time points while the stack turns.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
::::

::::{dropdown} Script of this movie
:icon: code

```3dscript
// play the 19 time points while the stack turns a little
At frame 0 rotate by -30 degrees around (0, 0, 1)
From frame 0 to frame 90 rotate by 60 degrees around (0, 0, 1)
At frame 0 rotate by -55 degrees vertically
At frame 0 zoom by a factor of 0.75
From frame 0 to frame 90 change timepoint to 19
```
::::
:::::
::::::

## Named values

| Named values | Number | Used by |
|---|---|---|
| `red` · `green` · `blue` | (255, 0, 0) · (0, 255, 0) · (0, 0, 255) | `color`, `background color`, `scalebar color`, `bounding box color` |
| `cyan` · `magenta` · `yellow` · `white` | (0, 255, 255) · (255, 0, 255) · (255, 255, 0) · (255, 255, 255) | the same |
| `off` · `on` | 0 · 1 | `lighting`, `scalebar visibility`, `bounding box visibility` |
| `fixed channel color` · `image lookup table` | 0 · 1 | `lookup table` |
| `independent transparency` · `combined transparency` | 0 · 1 | `rendering algorithm` |
| `maximum intensity` · `minimum intensity` · `mean intensity` | -1 · -2 · -3 | `rendering algorithm` (-2 and -3 are not in 3Dscript) |

There is no `black`: write `(0, 0, 0)`. A number works in place of a name:

| Property | A number is read as |
|---|---|
| `lookup table` | above 0: the LUT; 0 or less: the fixed colour |
| `lighting` | above 0: lit, with the value (at most 1) as the blend; 0 or less: unlit |
| `scalebar visibility`, `bounding box visibility` | above 0.5: shown |
| `rendering algorithm` | 0.5 and above: combined transparency; 0 to below 0.5: independent transparency; below 0 and above -1.5: maximum intensity; -1.5 to above -2.5: minimum intensity; -2.5 and below: mean intensity |
| `scalebar position` | cut to a whole number and kept within 0 … 11 |

### Scale bar positions

| Value | Name | Value | Name | Value | Name |
|---|---|---|---|---|---|
| 0 | `object - lower left front` | 4 | `object - lower left back` | 8 | `view - lower left` |
| 1 | `object - lower right front` | 5 | `object - lower right back` | 9 | `view - lower right` |
| 2 | `object - upper left front` | 6 | `object - upper left back` | 10 | `view - upper left` |
| 3 | `object - upper right front` | 7 | `object - upper right back` | 11 | `view - upper right` |

- *object*: three legs of the same true length along the box edges x, y and z from that corner of the volume
  (front = the first plane, back = the last). *view*: one bar in the plane of the screen, in that corner of the
  picture.
- Write the blanks around ` - `: `view-lower right` is not a position.

## Macros

A name in place of a number calls a function of the frame `t`, written in a `script` block in ImageJ macro syntax.
Every element of the macro language, more examples and its errors: [Macros](macros.md).

| Syntax | Example | Meaning |
|---|---|---|
| a name in place of a number | `From frame 0 to frame 90 rotate by rock degrees horizontally` | the function `rock(t)` gives the value at each frame |
| a name inside a tuple | `From frame 0 to frame 100 change channel 1 color to (255, g, 0)` | any element may be a macro |
| `script` | `script` | starts a block of functions (alone on a line, with a `//` comment, or followed by `function` on the same line) |
| `function <name>(t) { … }` | `function rock(t) { return 30 * sin(2 * PI * t / 90); }` | `t` = the frame number of the movie |

**Inside a function** (the numeric part of the ImageJ macro language; examples and errors:
[Macros](macros.md#what-you-can-use)):

| Element | What you can write |
|---|---|
| statements | `return`, `if` / `else`, `while`, `do … while`, `for`, `break`, `continue`; variables `x = …` (numbers only, local to each call) |
| operators | `+ - * / %`, `== != < <= > >=`, `&& \|\| !`, `& \| ^ ~ << >>` (`^` is XOR: use `pow`), `++ -- += -= *= /=` |
| functions | `sin cos tan asin acos atan atan2 sqrt pow exp log abs floor round minOf maxOf isNaN d2s` |
| `Math.` functions | `Math.abs sqr sqrt ceil floor round min max pow log log10 exp sin cos tan asin acos atan atan2 constrain toRadians toDegrees erf signum` |
| constants | `PI`, `NaN`, `true` (1), `false` (0) |
| numbers | `3`, `0.5`, `.5`, `1e-3`, `0x1F` |
| comments | `//` and `/* … */` |
| not supported | `random()` (a movie must be reproducible), `print()`, strings, arrays, `var`, `?:`, `>>>`, `%=`, `^=` |

:::{figure} /anim_macro_rock.gif
:alt: The heart z-stack, tilted towards the viewer, rocking left and right by 30 degrees, with the macro that gives the angle and its value at each frame.
:width: 480px

A macro in place of the degrees: `rock(t)` swings between +30° and -30° once in 90 frames.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// rock the tilted stack by ±30 degrees: a macro gives the angle at each frame t
At frame 0:
- rotate by 30 degrees around (0, 0, 1)
- rotate by -60 degrees vertically
- zoom by a factor of 0.9
From frame 0 to frame 90 rotate by rock degrees horizontally

script
function rock(t) {
    return 30 * sin(2 * PI * t / 90);
}
```

- **Where:** any number of an action (degrees, axis, shifts, zoom, every `change` value); not frame or channel
  numbers.
- **Within the range** the function's value at every frame, no interpolation; transitions are ignored.
- **After the range** the last value stays. **Before it** a transformation takes the first value; a `change` keeps
  the value it had.
- Values are rounded to 5 decimals, as in 3Dscript.
- The function a line names takes exactly one parameter; helper functions may take any number.
- A script may have several `script` blocks, before or after the action lines.
- Names: letters, digits and `_`, not starting with a digit; upper and lower case differ (`F` is not `f`).
- Where a property takes names (colours, `on` / `off`, …), a macro name must not start with one: `greenish` reads as
  `green` plus ignored text.
- {kbd}`Enter` on a line with an unknown name appends an empty function for it at the end of the script.

## Limits

| Limit | Value | Message |
|---|---|---|
| frame numbers | -100000 … 100000 | `The frame number is too large (at most 100000)` / `The frame number is too small (at least -100000)` |
| length of an action line | 1000 characters, without the comment | `The line is too long (more than 1000 characters)` |
| time for the macros of one frame | 3 s, then an error instead of a frozen viewer | `The function takes too long (more than 3 s for one frame: endless loop?)` |
| steps for one macro value | 2,000,000 loop steps and function calls | `The function takes too long (endless loop?)` / `The function takes too long (too many function calls: endless recursion?)` |
| nested function calls | 200 | `Too many nested function calls (endless recursion?)` |
| nesting inside a function | 64 levels of blocks, parentheses and operators | `Too deeply nested (more than 64 levels of blocks, parentheses or operators)` |
| syntax colours | scripts up to 200000 characters (longer ones are still checked and underlined) | |

Each frame is computed on its own: frame 100000 takes no longer than frame 10, and scrubbing in any order gives
the same pictures.

## Typing rules

| Rule | Example |
|---|---|
| Keywords, properties and named values in any case | `AT FRAME 0 ZOOM BY A FACTOR OF 2` |
| A blank in a keyword: one or more blanks or tabs | `At frame 0   zoom by  a factor of 2` |
| The blank before `(` is optional after `around` and `translate by` | `At frame 0 rotate by 45 degrees around(0, 0, 1)` |
| The blank after `to` is required | `At frame 0 change background color to (255, 0, 0)`, not `to(255, 0, 0)` |
| Blanks inside a tuple are optional | `At frame 0 change channel 1 color to (255,0,0)` |
| `all channels'` also without the apostrophe, or with ’ | `At frame 0 change all channels weight to 0` |
| `reset transform` = `reset transformation` | `At frame 0 reset transform` |
| Numbers: sign, decimal point, exponent | `-30`, `+5`, `0.5`, `.5`, `5.`, `1e3` |
| A decimal point, never a comma | `1,5` is read as 1 with the warning `Ignored text: ',5'` |
| Frame and channel numbers are whole numbers | `At frame 1.5 …` is an error |
| Old form without a channel for crop and clipping | `At frame 0 change front clipping to 0`: all channels, with a warning; also `back clipping`, `front/back clipping` and the nine `bounding box` crop properties |
| A blank before the transition | `horizontallyease` is read as `horizontally` and the warning `Ignored text: 'ease'` |
| Text after a complete action is a warning, not an error | `At frame 0 reset transformations` gives `Ignored text: 's'` |
| Comments: `//` only (`/* … */` only inside `script` blocks) | `At frame 0 reset transformation // the XY view` |
| Named values come before macro names | a misspelt `to maximum` gives `No macro for 'maximum'` |
| Names with a dash need their blanks | `view - lower right`, not `view-lower right` |
| `script` starts a block, in any case, also with a comment after it | `script // macros` |
| `function` in lower case | `Function f(t)` gives `Expected 'function'` |

## Error messages

- The line under the editor shows `In line <N>: <message>`: the problem of the caret's line, else the first one,
  with "(and K more)".
- Click it to select the problem in the script. Errors are underlined red, warnings orange.
- With no problem it shows the length of the movie, e.g. `131 frames (0 – 130), 5.2 s at 25 fps.`
- More: [The animation editor](editor.md#errors-and-the-message-line).

**Jump to:** [While you type](#errors-while-you-type) · [Warnings](#warnings) ·
[In a script block](#errors-in-a-script-block) · [While the script runs](#errors-while-the-script-runs)

### Errors while you type

| Message | Meaning | Fix |
|---|---|---|
| `Expected 'From frame' or 'At frame'` | the line does not start with its frames | start with `At frame N` or `From frame A to frame B`; check for text left over after a `script` block |
| `Expected 'to frame'` | `From frame 0 to 10` | `From frame 0 to frame 10` |
| `Expected an integer number <frame>` | no whole number after `frame` | `At frame 10` |
| `Expected a space character` | the line ends too early | complete it: `rotate by 30 degrees horizontally` |
| `Expected a space character but found <c>` | a character where a blank belongs: `to(`, `At frame 1.5` | add the blank; frames are whole numbers |
| `Expected 'rotate by', 'translate', 'zoom by a factor of', 'reset transformation' or 'change'` | unknown action; also every `-` line under a header with a transition | use one of these; put the transition on the `-` lines |
| `Expected 'degrees'` | `degree`, `degres`, or no number before `degrees` | `rotate by 30 degrees` |
| `Expected 'horizontally', 'vertically' or 'around'` | no axis after `degrees` | add one |
| `Expected 'horizontally', 'vertically' or 'by (X, Y, Z)'` | `translate (1, 2, 3)` | `translate by (1, 2, 3)` |
| `Expected 'by'` | `translate horizontally 5` | `translate horizontally by 5` |
| `Expected 'reset transformation'` | `reset` alone | `reset transformation` |
| `Expected 'channel', 'all channels'', 'background color', … or 'bounding box width'` | unknown property after `change` | a [channel property](#channel-properties) needs `channel N` or `all channels'` |
| `Expected 'min intensity', 'max intensity', … or 'front/back clipping'` | unknown channel property, or a global one after `channel N` | check the spelling; drop `channel N` for a [global property](#global-properties) |
| `Expected an integer number <channel>` | `channel x` | `channel 2` |
| `Expected 'to'` | `weight 0` | `weight to 0` |
| `Expected a real number <zoom>` (or `<degrees>`, `<dx>`, `<weight>`, …) | the number is unreadable: a lone `-`, `)`, `1e999` | write a number |
| `Expected (<vx>, <vy>, <vz>)` (or `(<min>, <max>, <gamma>)`, `(<xmin>, <xmax>)`, …) | a tuple without brackets; with 3 or 4 values also a wrong count | `around (0, 0, 1)` |
| `Expected a 3-tuple '(<number>, <number>, <number>)'` | `translate by 5` | `translate by (5, 0, 0)` |
| `Expected ',' but found )` | too few values in a pair or in `translate by`: `(256)`, `(1, 2)` | `bounding box x to (256, 768)` |
| `Expected ')' but found ,` | too many values in a pair or in `translate by`: `(1, 2, 3)` | `front/back clipping to (-5, 5)` |
| `Expected '(<red>, <green>, <blue>)', 'red', 'magenta', …` | a colour as a single number or with too many values | three values or a [name](#named-values) |
| `No macro for 'NAME': define it in a script block (script / function NAME(t) { ... })` | an undefined macro, a misspelt named value, a name in the wrong case | define the function, or correct the spelling |
| `Function 'NAME' must take one parameter (the frame)` | the function a line names has no or several parameters | `function NAME(t)` |
| `The rotation axis must not be (0, 0, 0)` | an axis of zeros | e.g. `around (0, 0, 1)` |
| `A change cannot start before frame 0` | a `change` range from a negative frame to 0 or later | start it at 0 or later |
| `A '-' line needs a line ending with ':' above it (e.g. 'At frame 0:' or 'From frame 0 to frame 10:')` | a `-` line without a header | add a header line |
| `The frame number is too large (at most 100000)` | see [Limits](#limits) | use a smaller frame |
| `The line is too long (more than 1000 characters)` | see [Limits](#limits) | split it with a header and `-` lines |
| `Channel 3 does not exist (channels 1..2)` | the 3D view shows fewer channels (e.g. Composite is off) | change the number or show more channels in 3D |
| `There are no channels` | nothing is shown in 3D | show a z-stack in the 3D view |

### Warnings

The script still runs.

| Message | Meaning | Fix |
|---|---|---|
| `Ignored text: '…'` | text after a complete action: a typo, a missing blank, a decimal comma, `/* … */` | correct or delete it |
| `Old form: 'change front clipping' is applied to all channels; write 'change all channels' front clipping ...'` | a crop or clipping property without a channel | add `all channels'` or `channel N` |
| `Text between 'script' and 'function' is ignored` | other text inside a `script` block | delete it |

### Errors in a script block

| Message | Meaning | Fix |
|---|---|---|
| `Expected 'function'` | `Function` with a capital, or other text where a function must start | write `function` in lower case |
| `Could not find keyword 'function' for script` | a `script` line without a function after it | add a function, or delete `script` |
| `Expected a function name but found 'if'` | a keyword as a function name | choose another name |
| `Expected a parameter name but found …` | a keyword, number or other sign in the brackets of `function f(…)` | `function f(t)` |
| `'sin' is a built-in function; please choose another name` | the name of a built-in function | rename it |
| `Function 'f' is defined twice` | two functions with one name | rename or delete one |
| `Could not find opening { for function f` | the `{` is missing | `function f(t) {` |
| `Could not find closing } for function f` | the `}` is missing, or a `/*` without `*/` | close the function and the comment |
| `Expected ')' but found ';'` (or `'{'`, …) | a bracket is not closed | close it: `return (1 + t);` |
| `Functions cannot be nested` | a function inside a function | write it after the other one |
| `'else' without 'if'` | an `else` with no `if` before it | add the `if` or delete `else` |
| `Expected 'while' after 'do'` | `do …` without `while (…)` | `do k++; while (k < 4);` |
| `sin() takes 1 argument(s), not 2` | a built-in function with the wrong number of arguments | correct the arguments |
| `Expected a function name after 'Math.'` | `Math.` with no name after it | e.g. `Math.abs(x)` |
| `Unknown function 'Math.foo'` | not one of the `Math.` functions | see [What you can use](macros.md#what-you-can-use) |
| `Unexpected character '#'` | a character the macro language does not know | delete it |
| `random() is not supported …`, `'var' is not supported …`, `Unexpected '['`, … | not part of the language here | see [What you cannot use](macros.md#what-you-cannot-use) |

### Errors while the script runs

Shown by Preview, the frame slider or Render video…; the preview pauses. For a macro, `L` is mostly the line of the
`script` block where it went wrong (else the action line).

| Message | Meaning | Fix |
|---|---|---|
| `In line L: Macro 'NAME' (frame T): Unknown function 'f'` | the function calls something that does not exist | define `f`, or correct the spelling |
| `In line L: Macro 'NAME' (frame T): Function 'g' takes 2 argument(s), not 1` | a call with the wrong number of arguments | correct the call |
| `In line L: Macro 'NAME' (frame T): Undefined variable 'x'` | a variable is read before it gets a value | assign it first; variables are local to each call |
| `In line L: Macro 'NAME' (frame T): Function 'NAME' ended without 'return'` | a path through the function has no `return` | end every path with `return` |
| `In line L: Macro 'NAME' (frame T): 'break' or 'continue' outside a loop` | `break` or `continue` outside `for`, `while`, `do` | move or delete it |
| `In line L: Macro 'NAME' (frame T): The function takes too long (endless loop?)` | see [Limits](#limits) | make the loop end |
| `In line L: Macro 'NAME' (frame T): Too many nested function calls (endless recursion?)` | see [Limits](#limits) | stop the recursion |
| `In line L: Invalid value nan at frame T` | a macro of a transformation gave no number (e.g. `0 / 0`) | return a number at every frame |
| `In line L: Invalid rotation axis (0.0, 0.0, 0.0) at frame T` | macros made the rotation axis zero | keep at least one axis value non-zero |

**See also:** [3D animation scripts](index.md) · [How a script works](language.md) ·
[The animation editor](editor.md) · [Key frames](keyframes.md) · [Macros](macros.md) · [Cookbook](cookbook.md) ·
[Lighting and shadows](../3d/lighting.md) · [Crop box](../3d/crop-box.md)
