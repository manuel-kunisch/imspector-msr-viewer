# How a script works

A script is a list of plain sentences; each one says what happens at which frames. Read this page once to
understand frames, headers, the order of turns and the units. Then look things up in the
[Command reference](reference.md).

:::{figure} /anim_turntable.gif
:alt: A two-channel heart tissue z-stack, tilted towards the viewer, turns once about its own vertical axis.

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

| Line | What it does |
|---|---|
| 1 | A comment. |
| 2 | Turns the stack by 30° in the screen plane, at frame 0. At frame 0 the screen's z axis is the stack's z axis. |
| 3 | One full turn about the same axis over frames 0–72, starting and ending slowly. |
| 4 | Tilts the whole view by −60° about the horizontal screen axis: you look at the stack at a slant, and it turns like a turntable. |
| 5 | Zooms out a little, so that the tilted stack fits. |

## At a glance

| Form | Example | Meaning |
|---|---|---|
| `At frame <frame> <action>` | `At frame 0 zoom by a factor of 0.8` | At that frame; holds afterwards. |
| `From frame <frame> to frame <frame> <action>` | `From frame 0 to frame 100 rotate by 360 degrees horizontally` | Spread over the range. |
| `<frames>:` and `- <action>` lines | `From frame 100 to frame 150:` / `- zoom by a factor of 2` | Each `- ` line runs over the header's frames. |
| `<action> <transition>` | `… rotate by 90 degrees vertically ease-in` | The speed curve of this line (default `linear`). |
| `// <comment>` | `At frame 0 reset transformation // the XY view` | The rest of the line is ignored. |
| a name in place of a number | `… rotate by rock degrees horizontally` | A [macro](macros.md): a function of the frame. |

The actions: `rotate by`, `translate`, `zoom by a factor of`, `reset transformation` (they move the view) and
`change` (it sets a property). All of them: [Command reference](reference.md).

## How to write a line

1. Choose the frames: `At frame 10` for one frame, `From frame 0 to frame 100` for a range.
2. Add the action: `rotate by 360 degrees horizontally`.
3. Optional: add a transition at the end: `ease-in-out`.

```3dscript
From frame 0 to frame 100 rotate by 360 degrees horizontally ease-in-out
```

In the editor, the completion list offers each part in turn; see [Autocompletion](editor.md#autocompletion).

## Frames

- A script describes the frames 0 … N of a movie, N being the largest end frame: N + 1 frames.
- The message line says it: "131 frames (0 – 130), 5.2 s at 25 fps."
- Length in seconds = frames ÷ frame rate: 100 frames at 25 fps are 4 s.
- Frame numbers are whole numbers from −100000 to 100000.
- Each frame is computed on its own: frame 5000 is as fast as frame 5, and scrubbing in any order shows the same
  pictures.
- A transformation may start before frame 0: it is then partly done at frame 0.
- A `change` may not: a range from before frame 0 to frame 0 or later gives "A change cannot start before frame 0".
  A `change` that lies wholly before frame 0 has no effect.
- A range written backwards (`From frame 50 to frame 10 …`) is no error, but rarely what you want: a
  transformation jumps to its full amount at frame 10, a `change` has no effect, and the movie ends at frame 10.

## Headers and `-` lines

A line ending with `:` is a header. Each `- ` line below it is the header text plus the line text:

```3dscript
From frame 100 to frame 150:
- zoom by a factor of 2
- change channel 2 weight to 0
```

is the same as

```3dscript
From frame 100 to frame 150 zoom by a factor of 2
From frame 100 to frame 150 change channel 2 weight to 0
```

- The header can hold more than the frames: `From frame 0 to frame 10 change channel 1:` with `- weight to 0`.
- A `-` line belongs to the last header above it, also across blank lines, comments and other lines.
- Put a transition on each `-` line, never on the header.
- In the editor, {kbd}`Enter` after a header or a `-` line starts the next line with `- `.

## Transformations are relative

`rotate`, `translate` and `zoom` add a movement: nothing at the line's first frame, the full amount at its last,
and they keep it afterwards.

- Every frame starts from the view of frame 0. Then the lines act **one after the other, in screen space**: each
  line acts on the result of the lines above it.
- Rotations and zooms are about the centre of the view (where the volume centre is at frame 0).
- `reset transformation` drops the transformations of the lines above it, from its (first) frame on.
- A zoom goes evenly in its factor: `zoom by a factor of 2` over frames 0–10 is 1.4 at frame 4.
- A negative zoom is shown as a turn by 180° in the screen plane; the message line adds a note saying so.

### Screen axes

| Axis | Direction | Turn about it | A positive angle |
|---|---|---|---|
| x | right | `rotate by <degrees> degrees vertically` | the front turns downwards |
| y | down | `rotate by <degrees> degrees horizontally` | the front turns to the left |
| z | into the screen | `rotate by <degrees> degrees around (0, 0, 1)`: a turn in the screen plane | the picture turns clockwise |

- Negative angles turn the other way. The *+ 360°* of the [360° video](../3d/export.md) turns the same way.
- `around (<vx>, <vy>, <vz>)` takes any axis in these coordinates; its length does not matter.
- The view is orthographic: the `dz` of `translate by (dx, dy, dz)` has no visible effect.
- At frame 0 the screen axes are the data's axes (the XY view): a line about `(0, 0, 1)` at the top of the script
  turns about the stack's own z axis.

### Order matters

Two examples from the [3Dscript](https://github.com/bene51/3Dscript) wiki (in the *Examples* menu) have the same
lines in another order:

::::{grid} 1 1 2 2
:gutter: 3

:::{grid-item-card} Turn about the screen axis

*Starting orientation, then a rotation (wiki)*

```3dscript
At frame 0:
- rotate by 10 degrees vertically
- rotate by 10 degrees horizontally
- zoom by a factor of 0.6

From frame 0 to frame 90 rotate by 180 degrees vertically
```
The turn is the last line: it turns the finished view about the horizontal axis of the screen.
:::

:::{grid-item-card} Turn about the object's own axis

*Rotation about the object's own axis (wiki)*

```3dscript
From frame 0 to frame 90 rotate by 180 degrees vertically
At frame 0:
- rotate by 10 degrees vertically
- rotate by 10 degrees horizontally
- zoom by a factor of 0.6
```
The turn is the first line: it turns the object about its own axis, and the start orientation is applied after it.
:::
::::

Rules of thumb:

- A turn about the object's own axis goes **first**, above the other lines.
- A translation that moves the finished view goes **last**.
- A rotation or zoom **below** a translation also turns or scales that shift. `translate by (1, 2, 3)` followed by
  `zoom by a factor of 2` doubles the shift; the zoom first and the translation second leaves it as it is.
- To zoom onto a detail, translate it to the centre first, then zoom: see
  [Zoom onto a detail](cookbook.md#zoom-onto-a-detail).

## `change` is absolute

`change` sets a property to a value: contrast, colour, weight, crop, clipping, light, background, scale bar, time
point …

- From its first frame to its last, the property goes from the value it has at the first frame to the target; then
  it stays.
- `At frame N` sets the value at frame N.
- Values the script does not change keep the 3D tab's values. Those are also the start values at frame 0.
- When two lines set the same property at a frame, the line **further down** wins:

```3dscript
At frame 0 change channel 1 weight to 0
At frame 5 change channel 1 weight to 1
From frame 0 to frame 10 change channel 1 weight to 0.5
```

At frame 5 the weight is 0.25, not 1: the third line wins and goes from 0 (its value at frame 0) to 0.5.

| Scope | Example |
|---|---|
| one channel (1, 2, …) | `change channel 2 weight to 0` |
| every channel | `change all channels' max intensity to 2000` |
| global | `change background color to white` |

:::{note}
As in the 3D tab, a channel's opacity range (*alpha*) follows its intensity Min / Max, until a line sets
`min alpha`, `max alpha` or `alpha` for that channel or for all channels. Then the two are separate for the whole
movie.
:::

## Transitions

:::{figure} /anim_transitions.gif
:alt: Four copies of the heart z-stack turning by 120 degrees in step, with the transitions linear, ease-in, ease-out and ease-in-out, each with a bar showing how far its turn has got.

The same line with four transitions, rendered frame by frame: `linear` turns at a constant speed, `ease-in` starts
slowly, `ease-out` ends slowly, `ease-in-out` does both. All four start and end at the same frames and the same
angle; the bars show how far each turn is at that frame.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

One rendering per transition; this is the script of the `ease-in-out` panel:

```3dscript
From frame 0 to frame 60 rotate by 120 degrees around (0, 0, 1) ease-in-out
At frame 0:
- rotate by 30 degrees around (0, 0, 1)
- rotate by -60 degrees vertically
- zoom by a factor of 0.9
```

| Transition | Speed | Done after 25 % / 50 % / 75 % of the frames |
|---|---|---|
| `linear` | constant (also without a transition) | 25 % / 50 % / 75 % |
| `ease-in` | starts slowly | 9 % / 32 % / 62 % |
| `ease-out` | ends slowly | 38 % / 68 % / 91 % |
| `ease-in-out` | starts and ends slowly | 13 % / 50 % / 87 % |
| `ease` | a short gentle start, then fast, ends slowly | 41 % / 80 % / 96 % |

- The transitions are the cubic Bézier timing curves of CSS.
- They shape transformations and numeric `change` values; they do nothing on `At frame` lines and on macro values.
- A transition needs a blank before it: `horizontallyease` gives the warning "Ignored text: 'ease'".

## Comments

- `//` starts a comment anywhere in a line; the rest of the line is ignored.
- `/* … */` is a comment only inside `script` blocks. In an action line it gives the warning
  "Ignored text: '/* … */'".
- {kbd}`Ctrl+/` comments or uncomments the selected lines.

## Macros in one line

Write a name in place of a number and define it as a function of the frame `t` in a `script` block:

```3dscript
From frame 0 to frame 90 rotate by rock degrees horizontally

script
function rock(t) {
    return 30 * sin(2 * PI * t / 90);
}
```

Within the line's range the function gives the value for each frame. Everything else: [Macros](macros.md).

## Where frame 0 starts

- **View:** the data's XY view at zoom 1: the data just fits the output. This is not the 3D tab's current view.
- **To start from the 3D tab's view:** **Record ▸ Transformation** writes it as lines, or *Key frame* in a script
  that does not move the view yet ([Key frames](keyframes.md)).
- **Everything else:** the 3D tab's current contrast, colours, weights, algorithm, background, scale bar and box,
  and the time point the viewer shows.
- **Not in the script:** the light direction, the shadows and the oblique crop box (set them in the 3D tab), and
  the other settings of the 3D tab (sampling, Z scale, axes …).

## Units

| Quantity | Unit |
|---|---|
| rotation | degrees |
| `translate` | µm along the screen axes, measured at zoom 1 (a zoom line below the translation scales it) |
| `zoom by a factor of` | factor; 1 = unchanged |
| `bounding box …` | voxels of the original data, before binning; `min` = first voxel, `max` = end (width, height or depth = all) |
| `front clipping`, `back clipping` | about voxels along the view ray from the volume centre, negative towards you; ± half the stack's diagonal cuts nothing (≈ 724 for 1024 × 1024 × 38 voxels) |
| colours | (red, green, blue), 0 … 255 each, or a name such as `white` |
| `timepoint` | 1 = the first time point; rounded, at most the last |
| channel numbers | 1, 2, … as in the viewer |
| `scalebar length` | µm (0 = automatic); `scalebar width` and `scalebar offset` in pixels |

## Spelling

- Keywords work in any case and with several blanks: `AT FRAME 0   ZOOM BY A FACTOR OF 2`.
- `all channels` also works without the apostrophe; `reset transform` means `reset transformation`.
- The blank after `to` is needed: `color to (255, 0, 0)`, not `color to(255, 0, 0)`.
- Numbers use a decimal point: `1.5`, `.5`, `1e3`. A comma ends the number: `1,5` is read as 1, with a warning.
- Named values need their blanks: `view - lower right`, not `view-lower right`.
- Text after a complete line that is not a transition is skipped, with the warning "Ignored text: '…'".

## Common mistakes

The message line shows "In line N:" followed by the message. Click it to select the faulty text.

| You wrote | Message | Write instead |
|---|---|---|
| `rotate by 360 degree horizontally` | Expected 'degrees' | `360 degrees` |
| `From frame 0 to 100 …` | Expected 'to frame' | `From frame 0 to frame 100 …` |
| `Frame 0 zoom by a factor of 2` | Expected 'From frame' or 'At frame' | `At frame 0 zoom by a factor of 2` |
| `At frame 1.5 …` | Expected a space character but found . | whole frame numbers |
| `change channel 1 color to(255, 0, 0)` | Expected a space character but found ( | a blank after `to` |
| `change channel 1 weight 0` | Expected 'to' | `weight to 0` |
| `change channel 1 color to 255` | Expected '(<red>, <green>, <blue>)', 'red', 'magenta', 'green', 'blue', 'white', 'yellow' or 'cyan' | `color to (255, 0, 0)` or `color to red` |
| `translate horizontally 5` | Expected 'by' | `translate horizontally by 5` |
| `At frame 0 reset` | Expected 'reset transformation' | `reset transformation` |
| `change rendering algorithm to maximum` | No macro for 'maximum': define it in a script block (script / function maximum(t) { ... }) | `maximum intensity`: a misspelt name is read as a macro |
| `- zoom by a factor of 2` without a header | A '-' line needs a line ending with ':' above it (e.g. 'At frame 0:' or 'From frame 0 to frame 10:') | a header such as `From frame 0 to frame 10:` above it |
| `From frame 0 to frame 10 ease-in-out:` | Expected 'rotate by', 'translate', 'zoom by a factor of', 'reset transformation' or 'change' (on each `-` line) | the transition at the end of each `-` line |
| `From frame -10 to frame 10 change …` | A change cannot start before frame 0 | start at frame 0 or later |
| `rotate by 30 degrees around (0, 0, 0)` | The rotation axis must not be (0, 0, 0) | an axis such as `(0, 0, 1)` |
| `change channel 3 …` on a two-channel stack | Channel 3 does not exist (channels 1..2) | a channel the stack has |
| `zoom by a factor of 1,5` | warning: Ignored text: ',5' | `1.5` |
| `change front clipping to 0` | warning: Old form: 'change front clipping' is applied to all channels; write 'change all channels' front clipping ...' | `change all channels' front clipping to 0` |

**See also:** [Command reference](reference.md) · [Macros](macros.md) · [Key frames](keyframes.md) ·
[The animation editor](editor.md) · [Cookbook](cookbook.md)
