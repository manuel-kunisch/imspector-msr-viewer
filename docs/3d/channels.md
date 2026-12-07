# Channels and contrast in 3D

Show several channels as one volume, each in its own colour or lookup table, and set per channel how bright
and how transparent each value is. This is what makes thin structures stand out and hides the background.

::::::{grid} 1 1 2 2
:gutter: 3

:::::{grid-item}
::::{figure} /3d_one_channel.png
:alt: 3D view with Composite off, showing only the selected channel, and the 3D tab offering to show all channels
:width: 100%

Composite off: the 3D view shows only the channel selected in the list. The 3D tab says *1 of 2 channels
shown* and offers *Show all 2 channels*; the status bar says so when 3D is switched on.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::
:::::

:::::{grid-item}
::::{figure} /3d_composite.png
:alt: 3D view with Composite on, the channel menu of the Composite button and the channel rows of the 3D tab
:width: 100%

Composite on: both channels in one volume. The arrow ▾ next to *Composite* chooses the channels; the 3D tab
has a row per channel.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::
:::::
::::::

## At a glance

| Control | What it does |
|---|---|
| *Composite* ({kbd}`C`), *Show all N channels* | every channel of the same size in one volume |
| *Selected channel only* | Composite off: only the channel selected in the list |
| *Choose channels* ▾ | ticks the channels of the composite; the volume loads again |
| tick box of a channel row | hides the channel in 3D, without loading again (2D is not affected) |
| colour box of a channel row | a colour or a lookup table |
| yellow lines in the histogram | *Min* / *Max* of the channel |
| *Gamma* | brightness curve between Min and Max |
| *Weight* | share of the channel in the picture; 0 hides it |
| *Opacity γ* | how fast the opacity rises between Min and Max |
| *Auto* / *Full* / *2D* / *Reset* | contrast from the volume, its full range, the 2D view, or the start values |
| *Follow 2D* | keeps Min / Max equal to the 2D levels, both ways |

## How to show several channels

1. Select one channel of the file in the list.
2. Press {kbd}`C` (or click *Composite*, or *Show all N channels* in the 3D tab). Order does not matter:
   before or after {kbd}`3`.
3. To leave a channel out of the volume, click *Choose channels* ▾ in the 3D tab (or the arrow ▾ next to
   *Composite*, or **View ▸ Composite channels**) and untick it. The volume loads again.
4. To hide a channel for a moment, untick the box in its row. Nothing loads again.
5. Click a channel row to edit its contrast below.

:::{note}
At most 8 channels are drawn at once. With more switched on, the tab says
*N channels are switched on; only the first 8 are rendered.* Rows of channels that are not drawn
(unticked, weight 0, or beyond 8) are grey.
:::

## How to set the contrast of a channel

1. Click the channel's row in **Channels** (or choose it in the list at the top of **Contrast**).
2. Click *Auto*: Min / Max from 0.1 % to 99.9 % of the volume.
3. Drag the yellow lines to fine-tune Min and Max; drag between them to move the window.
4. Raise *Opacity γ* for crisper surfaces, lower it for a hazier, more transparent look.
5. {kbd}`Shift`+click *Auto* to do every channel at once.

## Channel colours and lookup tables

:::{figure} /3d_luts.png
:alt: A Convallaria rhizome z-stack in 3D in gray and in the Fire, Viridis, HiLo and Inverted lookup tables, with the colour menu of the channel row
:width: 100%

One channel in its colour and in the four lookup tables of the colour menu. HiLo marks voxels at or above
Max in red; values below Min are transparent in 3D, so its blue does not show.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

Click the colour box of a row:

| Entry | Result |
|---|---|
| *Red*, *Green*, *Blue*, *Cyan*, *Magenta*, *Yellow*, *Gray* | black-to-colour ramp |
| *Fire*, *Viridis*, *HiLo*, *Inverted* | lookup table |
| *Other…* | any colour (dialog *Colour of …*; the view follows live, *Cancel* restores) |

- **Start values.** A channel new to 3D takes its 2D colour: a 2D ramp LUT (Gray, Green, Magenta, Red, Cyan,
  Yellow) becomes that colour, the other LUTs (Fire, Viridis, Inverted, HiLo) stay LUTs. Window: its 2D
  Min / Max. Gamma: 1.
- **2D changes.** Later colour changes in 2D are followed, unless you changed the colour in the 3D tab.
- **Kept** per stack while its file is open: colour, window, gamma, weight, visibility, Opacity γ and the
  lighting material.
- **Row tooltip:** name, colour or LUT, window, gamma and weight of the channel.

## Contrast: the transfer function

The plot in the **Contrast** group shows how the values of the channel become colour and opacity.

| In the plot | Meaning |
|---|---|
| tinted histogram | the values of the whole loaded volume (heights on a log scale), in the channel's colour |
| yellow lines | *Min* and *Max*; outside them the plot is shaded |
| light grey curve | brightness between Min and Max (*Gamma*) |
| dashed blue curve | opacity between Min and Max (*Opacity γ*) |
| colour strip below | the colour of every value |
| numbers below | the values at both ends of the axis, and the value under the mouse |

| Mouse | Result |
|---|---|
| drag a yellow line | sets Min or Max |
| drag between the lines | moves the window |
| click outside the window | the nearer line jumps there and follows the drag |

- **Min:** values at or below are black and fully transparent.
- **Max:** values at or above have the full colour and opacity.
- Typed values apply on {kbd}`Enter`. Integer data takes whole numbers. A *Min* typed above *Max* pushes
  *Max* along, and the other way round.
- The x axis spans at least the axis of the 2D histogram and the window.

| Field | Range | Default | Effect |
|---|---|---|---|
| *Gamma* | 0.10–5.00 | 1.00 | below 1 brightens dim voxels, above 1 darkens them |
| *Weight* | 0–100 % | 100 % | share of the channel in the rendering (3Dscript's channel weight); 0 hides it |
| *Opacity γ* | 0.10–5.00 | 2.00 | above 1, dim voxels are more transparent; 1 = opacity in proportion to the value |

:::{tip}
The opacity follows the window: what Min / Max cut off is transparent. With a higher *Opacity γ* only the
bright structures stay opaque, which gives crisper surfaces and crisper [shadows](lighting.md).
:::

## Auto, Full, 2D and Reset

| Button | Sets | {kbd}`Shift`+click |
|---|---|---|
| *Auto* | Min / Max at 0.1 % and 99.9 % of the volume | every channel |
| *Full* | Min / Max at the whole value range of the volume | every channel |
| *2D* | Min / Max of the 2D view of this channel, and gamma 1 | every channel |
| *Reset* | every channel back to the colour, window, gamma, *Opacity γ*, weight, visibility and lighting (on or off, material) it had when it was first shown in 3D | — (always every channel) |

*Reset* keeps the direction of the light and the shadows.

:::{tip}
*2D* with *Maximum intensity* on a black background looks like the 2D view; in the *XY* view it is the
maximum projection. The transparency algorithms look darker: dim voxels are also more transparent
([Rendering](rendering.md#algorithms)).
:::

## Follow 2D

*Follow 2D* (next to *Opacity γ*) keeps Min / Max of every channel equal to its 2D levels, both ways:

- a change in the *Display* tab moves the 3D window;
- a change in the 3D tab moves the 2D levels;
- ticking it copies the 2D levels at once.

Off at first; not kept between sessions.

**See also:** [The 3D view](index.md) · [Composite in 2D](../viewing/composite.md) ·
[Contrast in 2D](../viewing/contrast.md) · [Rendering](rendering.md) · [Lighting](lighting.md)
