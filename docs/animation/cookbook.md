# Cookbook

Ready-made scripts, each with the movie it renders. Copy a script into the animation window, change a few numbers,
and you have the same movie of your own stack, from an .msr, TIFF, CZI, LIF, ND2 … file.

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item-card} Turntable
:link: cookbook-turntable
:link-type: ref
:img-top: /anim_turntable.gif
:::

:::{grid-item-card} Rock and fade a channel
:link: cookbook-channel-fade
:link-type: ref
:img-top: /anim_channel_fade.gif
:::

:::{grid-item-card} Zoom onto a detail
:link: cookbook-zoom
:link-type: ref
:img-top: /anim_zoom_fly.gif
:::

:::{grid-item-card} A slab through the stack
:link: cookbook-slab
:link-type: ref
:img-top: /anim_clip_slab.gif
:::

:::{grid-item-card} Build the stack plane by plane
:link: cookbook-build-up
:link-type: ref
:img-top: /anim_crop_reveal.gif
:::

:::{grid-item-card} Fade the lighting in and out
:link: cookbook-lighting
:link-type: ref
:img-top: /anim_lighting.gif
:::

:::{grid-item-card} Timelapse in 3D
:link: cookbook-timelapse
:link-type: ref
:img-top: /anim_timelapse_3d.gif
:::

:::{grid-item-card} White background for print
:link: cookbook-white
:link-type: ref
:img-top: /anim_white_background.gif
:::
::::

<span class="credit">Data: © Manuel Kunisch, Bielefeld University (all movies but *Timelapse in 3D*)</span>
<span class="credit">*Timelapse in 3D*: Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>

## At a glance

| Recipe | The lines that do it |
|---|---|
| [Turntable](#turntable) | `rotate by 360 degrees around (0, 0, 1)` above a tilt |
| [Rock and fade a channel](#rock-and-fade-a-channel) | two opposite turns, `change channel 2 weight to 0` |
| [Zoom onto a detail](#zoom-onto-a-detail) | `translate by (…)`, then `zoom by a factor of …` |
| [A slab through the stack](#a-slab-through-the-stack) | `change all channels' front/back clipping to (…, …)` |
| [Build the stack plane by plane](#build-the-stack-plane-by-plane) | `change all channels' bounding box min z to …` |
| [Fade the lighting in and out](#fade-the-lighting-in-and-out) | `change channel 1 lighting to on` |
| [Timelapse in 3D](#timelapse-in-3d) | `change timepoint to …` |
| [White background for print](#white-background-for-print) | `change background color to white` |
| [Scale bar and box](#scale-bar-and-box) | `change scalebar position to …` |
| [Play the time points, then turn](#play-the-time-points-then-turn) | `change timepoint`, then `rotate` |
| [Switch the rendering algorithm](#switch-the-rendering-algorithm) | `change rendering algorithm to maximum intensity` |
| [Brighten a channel](#brighten-a-channel) | `change channel 1 max intensity to …` |
| [From one channel to the other](#from-one-channel-to-the-other) | two `weight` lines under one header |
| [Start from the view of the 3D tab](#start-from-the-view-of-the-3d-tab) | **Record ▸ Transformation** |

## How to use a recipe

1. Show your z-stack in the 3D view. Set contrast, colours and channels in the 3D tab: the script starts from them.
2. Open **View ▸ 3D animation…** (or *Animate…* in the 3D tab) and start with **File ▸ New** ({kbd}`Ctrl+N`).
3. Copy the script with the button at the upper right of its block and paste it into the editor.
4. Press {kbd}`Ctrl+R` to preview. Pause, then change frames and numbers: the 3D view follows your edits.
5. Click *Render video…* ({kbd}`Ctrl+Shift+R`) to write MP4, PNG images or a TIFF.

:::{note}
How the movies on this page were made: each script rendered by *Render video…* as PNG images of 560 × 420 px,
scaled to 480 × 360 px. The 3D tab had its defaults unless a recipe says otherwise (*Independent transparency*,
*Bounding box*, *Scale bar* and *Axes* on, black background). The frame counter at the upper left is added for
this page; the app does not draw it. The GIFs play at about 14 frames per second: a video at the default 25 fps
runs faster.
:::

(cookbook-turntable)=
## Turntable

:::{figure} /anim_turntable.gif
:alt: A two-channel heart tissue z-stack, tilted towards the viewer, turns once about its own vertical axis.
:width: 480px

The turntable: one turn about the stack's own z axis (the line above the tilt), started and stopped gently by
`ease-in-out`. The tilt at frame 0 stays for the whole movie.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// tilt the stack towards you, then turn it once about its own z axis
At frame 0 rotate by 30 degrees around (0, 0, 1)
From frame 0 to frame 72 rotate by 360 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
At frame 0 zoom by a factor of 0.85
```

- **Change:** `72` is the last frame (fewer frames turn faster), `-60` the tilt, `0.85` the zoom, `30` the start
  angle.
- The turn line must stay above the tilt: below it, the stack would turn about the screen's axis
  ([Order matters](language.md#order-matters)).
- Without `ease-in-out` the turn runs at a constant speed and loops without a pause
  ([Seamless loops](#seamless-loops)).

(cookbook-channel-fade)=
## Rock and fade a channel

:::{figure} /anim_channel_fade.gif
:alt: A two-channel heart tissue stack rocks gently while its green channel fades out, leaving the red channel alone, and fades back in.
:width: 480px

`weight` 0 hides a channel and 1 shows it fully; in between it fades. Here the green channel 2 fades out, the red
channel 1 is seen alone, then green fades back in. Two rotations of +40° and −40° make a rocking motion that loops
without a jump.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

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

- **Change:** `channel 2` to the channel to fade; frames 6–26 fade it out, 44–64 back in.
- `40` and `-40` set how far the stack rocks. The two turns cancel, so frame 72 equals frame 0.

(cookbook-zoom)=
## Zoom onto a detail

:::{figure} /anim_zoom_fly.gif
:alt: The view of a two-channel liver stack zooms in onto a group of nuclei, stays there a moment, and zooms back out to the whole stack.
:width: 480px

Translate first, then zoom: the translation brings the detail (a group of nuclei in the upper middle) to the
centre of the view, and the zoom below it enlarges about that centre. The second block undoes both in the reverse
order, so the movie ends where it began.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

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

- **Change:** `(4, 38, 0)` is the shift in µm that brings your detail to the centre (x right, y down). Find it by
  trying: drag the *Frame* slider to 34 and edit the numbers; the 3D view follows.
- `2.5` is the zoom; the way back uses 1 ÷ 2.5 = `0.4` and the opposite shift.
- Frames 34–46 hold the close-up; delete the second block for a movie that ends zoomed in.

(cookbook-slab)=
## A slab through the stack

:::{figure} /anim_clip_slab.gif
:alt: Inside the outline of a tilted heart tissue stack, a slab of tissue moves from the front to the back while everything in front of and behind it is cut away.
:width: 480px

`front/back clipping` cuts away what lies in front of the first and behind the second depth; changing both over the
frames sweeps a slab through the stack. Depths are measured along the view ray from the volume centre, negative
towards you.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// a slab of the stack (front/back clipping) sweeps from the front to the back
At frame 0 rotate by -45 degrees vertically
At frame 0 rotate by 25 degrees horizontally
At frame 0 zoom by a factor of 0.85
At frame 0 change all channels' front/back clipping to (-400, -310)
From frame 5 to frame 85 change all channels' front/back clipping to (310, 400)
```

- **Change:** the slab is `back − front` units thick: 90 here, about 46 µm at this view (a unit is about one voxel).
- Start and end beyond the stack: here the box reaches from about −472 to +472. ± half the stack's diagonal
  (≈ 724 for 1024 × 1024 × 38 voxels) lies outside at any angle.
- **Record ▸ Cropping** writes the 3D tab's current clipping as a line ([Record](editor.md#record)).

(cookbook-build-up)=
## Build the stack plane by plane

:::{figure} /anim_crop_reveal.gif
:alt: A heart tissue stack is built up plane by plane, from the bottom to the top, inside its outline.
:width: 480px

The bounding box crops the volume in voxels of the original data; moving `bounding box min z` from the last plane
to 0 adds one plane after the other.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// build the stack up plane by plane from the bottom: the bounding box grows in z
At frame 0 rotate by -60 degrees vertically
At frame 0 rotate by 25 degrees horizontally
At frame 0 zoom by a factor of 0.85
At frame 0 change all channels' bounding box min z to 37
From frame 5 to frame 80 change all channels' bounding box min z to 0
```

- **Change:** `37` is the last plane of this 38-plane stack: use your number of planes − 1.
- To build it from the first plane instead, move `bounding box max z` from `1` to your number of planes.
- `bounding box min x` / `max x` and `min y` / `max y` work the same way, in voxel columns and rows.

(cookbook-lighting)=
## Fade the lighting in and out

:::{figure} /anim_lighting.gif
:alt: Cell nuclei in a liver slice turn once in 3D while lighting with shadows fades in, making them look sculpted, and fades out again.
:width: 480px

Cell nuclei of a liver slice (one channel, white) turn once. `lighting` between off and on blends from the unlit to
the lit picture. Where the light comes from and the shadows are set in the 3D tab; the script sets the material
with `light`.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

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

- **Before:** tick *Light* and *Shadows* in the 3D tab (Lighting group). The light's direction and the shadows are
  not script properties ([Lighting and shadows](../3d/lighting.md)).
- **Change:** `light` is (object, diffuse, specular, shininess); `channel 1` to your channel, or `all channels'`.

(cookbook-timelapse)=
## Timelapse in 3D

:::{figure} /anim_timelapse_3d.gif
:alt: A Zeiss LSM timelapse shown in 3D with the Fire lookup table turns slowly while its 19 time points play.
:width: 480px

A public Zeiss LSM file (19 time points of 21 planes) in 3D with the Fire lookup table: `change timepoint to 19`
over 90 frames plays the timelapse; each time point is loaded when the rounded value changes. The rotation runs at
the same time, so the movie shows space and time together.
<span class="credit">Data: Zeiss, samples.scif.io (https://samples.scif.io/2chZT.zip), CC0</span>
:::

```3dscript
// play the 19 time points while the stack turns a little
At frame 0 rotate by -30 degrees around (0, 0, 1)
From frame 0 to frame 90 rotate by 60 degrees around (0, 0, 1)
At frame 0 rotate by -55 degrees vertically
At frame 0 zoom by a factor of 0.75
From frame 0 to frame 90 change timepoint to 19
```

- **Change:** `19` to your last time point. Frames per time point = frames ÷ time points (about 5 here).
- The time points start from the one the viewer shows. To start from the first, add
  `At frame 0 change timepoint to 1` as the first line.

(cookbook-white)=
## White background for print

:::{figure} /anim_white_background.gif
:alt: A heart tissue stack turns slightly while its black background changes to white and the box and scale bar turn black, as for print.
:width: 480px

For print and slides: `background color`, `bounding box color` and `scalebar color` change like any other
property, here over 25 frames. Colours are (red, green, blue) from 0 to 255 or a name such as `white`.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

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

- **Change:** for white from the first frame, write `At frame 0:` instead of `From frame 10 to frame 35:`.
- Colour names: `red`, `green`, `blue`, `cyan`, `magenta`, `yellow`, `white`; black is `(0, 0, 0)`.

## Recipes without a movie

Short scripts for common tasks. Each one runs as it is; then change the numbers for your stack.

### Scale bar and box

```3dscript
// a 50 µm scale bar at the lower right of the picture, no box
At frame 0:
- change scalebar position to view - lower right
- change scalebar length to 50
- change scalebar width to 4
- change scalebar offset to 20
- change bounding box visibility to off
From frame 0 to frame 100 rotate by 360 degrees horizontally
```

- `view - …` puts a bar in the screen plane at a corner of the picture; `object - …` draws bars along the box edges
  from a corner of the stack. All 12 names: [Scale bar positions](reference.md#scale-bar-positions).
- Length in µm (0 = automatic); width and offset in pixels. `change scalebar visibility to off` hides the bar.

### Play the time points, then turn

```3dscript
// play the time points from the first one, then turn the last one
At frame 0 change timepoint to 1
From frame 0 to frame 90 change timepoint to 10
From frame 90 to frame 190 rotate by 360 degrees horizontally ease-in-out
```

- **Change:** `10` to your last time point. The first line starts from time point 1, whatever the viewer shows.
- The turn starts when the time points are done, at frame 90.

### Switch the rendering algorithm

```3dscript
// two turns: the first as set in the 3D tab, the second as a maximum intensity projection
From frame 0 to frame 200 rotate by 720 degrees horizontally
At frame 100 change rendering algorithm to maximum intensity
```

- Names: `independent transparency`, `combined transparency`, `maximum intensity`, `minimum intensity`,
  `mean intensity` (the last two are not in 3Dscript).
- `At frame` switches at once: the second turn shows the same views in the other algorithm.

### Brighten a channel

```3dscript
// brighten channel 1 while the view turns once
From frame 0 to frame 100 rotate by 360 degrees horizontally
From frame 0 to frame 60 change channel 1 max intensity to 2000 ease-in-out
```

- `max intensity` is a data value, like the channel's Max in the 3D tab: a lower Max is brighter.
- {kbd}`Ctrl+Space` after `to ` shows the value now and the channel's data range.
- `change channel 1 intensity to (<min>, <max>, <gamma>)` sets all three at once.

### From one channel to the other

```3dscript
// show channel 1, then fade over to channel 2
At frame 0 change channel 2 weight to 0
From frame 20 to frame 60:
- change channel 1 weight to 0 ease-in-out
- change channel 2 weight to 1 ease-in-out
```

- For a stack with Composite on. Weight 0 hides a channel, 1 shows it fully.

### Start from the view of the 3D tab

Frame 0 of a script is the XY view at zoom 1. To start from a view you set up in the 3D tab:

1. Turn the 3D view in the main window: drag to rotate, {kbd}`Shift`+drag to move, wheel to zoom.
2. In the animation window: **File ▸ New**, then **Record ▸ Transformation**. A block `At frame X:` appears with
   `X` selected: type `0`.
3. Below the block, add the motion, e.g. `From frame 0 to frame 100 rotate by 360 degrees horizontally`.

- The block starts with `reset transformation`: lines above it have no effect, so put the motion below it.
- A turn below the block turns about the screen's axes. For motions from view to view, use
  [Key frames](keyframes.md).

## Tips

### Seamless loops

- A movie loops without a jump when its last frame equals its first: a full turn (360°), a rock that turns back
  (+40°, then −40°), or a [macro](macros.md) that repeats every N frames.
- Render frames 0 to N − 1 (*Frames* in *Render video…*): frame N is a copy of frame 0 and would show twice.
- Without a transition the motion keeps its speed across the loop point; with `ease-in-out` it slows down there.

### Speed and length

- Seconds = frames ÷ frame rate: 100 frames at 25 fps are 4 s.
- To slow a motion down, give it more frames; the frame rate of *Render video…* stays.
- The message line under the editor shows the length: "131 frames (0 – 130), 5.2 s at 25 fps."

:::{tip}
Several recipes combine: put their lines into one script. Frames may overlap, and every line keeps its own
frames. When two lines set the same property at a frame, the line further down wins
([`change` is absolute](language.md#change-is-absolute)).
:::

**See also:** [How a script works](language.md) · [Command reference](reference.md) · [Macros](macros.md) ·
[Key frames](keyframes.md) · [The animation editor](editor.md) · [Save PNG and 360° video](../3d/export.md)
