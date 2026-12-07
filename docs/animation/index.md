# 3D animation scripts

Turn the 3D view into a movie by writing what happens in plain sentences, such as
`From frame 0 to frame 90 rotate by 360 degrees horizontally`. Use it for talks, papers and supplementary videos of
any z-stack the 3D view shows: .msr, TIFF, CZI, LIF, ND2 … files.

:::{figure} /3d_animation.gif
:alt: A 3D animation of the two-channel heart z-stack: one turn about the stack's own axis, a zoom, then channel 2 fades out

The heart z-stack with Composite on: one turn about the stack's own axis, a zoom, then channel 2 (green) fades out.
Rendered with *Render video…* from the four lines below.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
From frame 0 to frame 90 rotate by 360 degrees around (0, 0, 1) ease-in-out
At frame 0 rotate by -60 degrees vertically
From frame 90 to frame 105 zoom by a factor of 1.3 ease
From frame 105 to frame 125 change channel 2 weight to 0
```

| Line | What you see |
|---|---|
| 1 | One turn about the stack's own z axis, like a turntable; `ease-in-out` starts and stops it gently. |
| 2 | The whole view tilts towards you at frame 0 and keeps the tilt (each line acts on the result of the lines above it). |
| 3 | The view zooms in by 1.3. |
| 4 | Channel 2 fades out. |

:::{note}
**3Dscript.** The scripts use the language of the Fiji plugin 3Dscript by Benjamin Schmid; the same scripts run in
both. The 3D view is a port of 3Dscript's interactive renderer and the animations a port of its animation language
(BSD 2-Clause License). If you use the 3D view in a publication, please cite:

Schmid B, Tripal P, Fraaß T, Kersten C, Ruder B, Grüneboom A, Huisken J, Palmisano R. 3Dscript: animating 3D/4D
microscopy data using a natural-language-based syntax. *Nat Methods* 16, 278–280 (2019).
<https://doi.org/10.1038/s41592-019-0359-1>

Licenses and acknowledgements: [About](../about.md).
:::

## At a glance

- **Open:** **View ▸ 3D animation…**, or *Animate…* in the 3D tab (Volume group).
- **Needs:** a z-stack in the 3D view. If 3D is off, the viewer switches **View ▸ 3D view** ({kbd}`3`) on for
  a stack with at least 2 z planes.
- **Any format:** the script animates whatever the 3D view shows. With Composite on, all its channels move together.
- **Starts from:** the data's XY view at zoom 1 (the data just fits the output), plus the 3D tab's current contrast,
  colours and settings. What the script does not change keeps the 3D tab's value.
- **Write:** type lines, or let *Examples*, *Key frame* and *Record* write them for you.
- **Preview:** {kbd}`Ctrl+R` plays the script in the main window's 3D view; the *Frame* slider shows any frame.
- **Render:** *Render video…* ({kbd}`Ctrl+Shift+R`) writes MP4, numbered PNG images or a multi-page TIFF.
- **Save:** scripts are plain text files (`.txt`). The window also keeps your script when you close it.

:::{tip}
Only need one full turn? **View ▸ 360° video of the 3D view…** makes it without a script; see
[Save PNG and 360° video](../3d/export.md).
:::

## The animation window

:::{figure} /animation_editor.png
:alt: The 3D animation window with a script on the heart z-stack and its completion list open, below the main window's 3D view showing frame 30 of the animation, with six numbered callouts.

The animation window (**View ▸ 3D animation…**) and the 3D view it drives: the 3D view shows the frame the slider
is on. While you type, the completion list offers what can follow (here the four transitions after `ease`); the
message line gives the length of the movie or what is expected.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| # | Part | What it does |
|---|---|---|
| 1 | *Record*, *Examples* menus | *Examples* loads one of 3Dscript's example scripts. *Record* writes the 3D tab's current view, contrast or cropping as script lines. |
| 2 | *Preview*, *Stop*, *Frame* slider | *Preview* ({kbd}`Ctrl+R`) plays the script in the 3D view; *Stop* ends it. The slider and the number box show any frame. |
| 3 | *Key frame*, *Render video…* | *Key frame* ({kbd}`Ctrl+Shift+K`) adds the current 3D view to the script. *Render video…* writes the movie. |
| 4 | *Auto-insert* | Off (default): offers are inserted with {kbd}`Enter`, {kbd}`Tab` or a click, as in VS Code. On: a single fitting offer goes in at once, as in 3Dscript. |
| 5 | Completion list | Opens while you type a word: what can follow, with a short help. |
| 6 | Message line | The length of the movie (frames, seconds), or what is expected in which line. Click it to jump to the problem. |

The toolbar also has *Keep last frame*: tick it to leave the 3D view as in the last frame after a preview or
rendering. Details: [The animation editor](editor.md).

## Write → preview → render

1. **Write** the script. Type lines (the completion list helps), or start from **Examples**, from
   [Key frames](keyframes.md) (motions between views you set in the 3D tab) or from **Record**. Errors are
   underlined while you type; the message line says what is expected, e.g. "In line 2: Expected 'degrees'".
2. **Preview** with {kbd}`Ctrl+R` (**Run ▸ Preview**): the script plays in the 3D view at full quality.
   {kbd}`Ctrl+R` again pauses. Drag the *Frame* slider to scrub. *Stop* gives the 3D view back its own camera,
   contrast and settings, unless *Keep last frame* is ticked
   ([details](editor.md#preview-stop-and-keep-last-frame)).
3. **Render** with *Render video…* ({kbd}`Ctrl+Shift+R`): MP4, numbered PNG images or a multi-page TIFF, at any
   size and frame rate. Every frame is rendered at full quality, off screen
   ([the dialog](editor.md#render-video)).

:::{tip}
Edit the script while a preview is paused or scrubbed: the 3D view shows the slider's frame again 300 ms after you
stop typing.
:::

:::{note}
On macOS, Cmd (⌘) replaces Ctrl in the shortcuts of the animation window ({kbd}`Cmd+R`, {kbd}`Cmd+K`,
{kbd}`Cmd+Shift+K` …).
:::

## Learn more

::::{grid} 1 2 3 3
:gutter: 3

:::{grid-item-card} Key frames
:link: keyframes
:link-type: doc
:img-top: /animation_keyframes.png

Set views in the 3D tab, click *Key frame*: the script writes itself.
:::

:::{grid-item-card} The editor
:link: editor
:link-type: doc
:img-top: /animation_autoinsert.png

Completion, Auto-insert, errors, Examples, Record, files, Preview, Render video….
:::

:::{grid-item-card} How a script works
:link: language
:link-type: doc
:img-top: /anim_turntable.gif

Frames, headers, relative turns in screen space, `change`, transitions, units, common mistakes.
:::

:::{grid-item-card} Command reference
:link: reference
:link-type: doc
:img-top: /anim_channel_fade.gif

Every action, property and named value in one table per category.
:::

:::{grid-item-card} Macros
:link: macros
:link-type: doc
:img-top: /anim_macro_rock.gif

A function of the frame `t` in place of a number: rocking, blinking, pulsing.
:::

:::{grid-item-card} Cookbook
:link: cookbook
:link-type: doc
:img-top: /anim_zoom_fly.gif

Ready-to-use scripts with their rendered movies: turntable, zoom, slab, crop, light, timelapse.
:::
::::

<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>

**See also:** [The 3D view](../3d/index.md) · [Channels and contrast in 3D](../3d/channels.md) ·
[Crop box](../3d/crop-box.md) · [Lighting and shadows](../3d/lighting.md) ·
[Save PNG and 360° video](../3d/export.md)
