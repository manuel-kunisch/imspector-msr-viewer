# Composite: channels merged

*Composite* shows several channels of a file as one colour image, each channel with its own colour and its own
levels, as ImageJ's composite mode. Use it to see where two stains, two detectors or SHG (second-harmonic
generation) and autofluorescence overlap, in 2D, in the exports and in the 3D view.

:::{figure} /composite_2d.png
:alt: The composite of two channels in 2D, with the Composite button and its arrow, and the channel table in the Display tab
:width: 100%

*Composite* ({kbd}`C`) merges the two channels of a heart z-stack; the arrow ▾ next to the button chooses the
channels. The *Composite* group in the *Display* tab lists them with colour and levels.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **View ▸ Composite**, {kbd}`C`, toolbar *Composite* | Merge the channels on / off |
| Arrow ▾ next to *Composite*, **View ▸ Composite channels** | Choose which channels are merged |
| *Composite* group, column *Channel* | Tick box: merged or left out; click a row to select that channel |
| Column *Colour* | The channel's colour: *Red*, *Green*, *Blue*, *Cyan*, *Magenta*, *Yellow*, *Gray*, *Other…* |
| Column *Levels* | The channel's *Min – Max* |
| *Auto all* | 0.1 – 99.9 % of the current frame, for every channel |
| *Min*, *Max*, *Gamma*, histogram | Act on the selected (bold) channel |

## How to merge channels

1. Select one channel of the file in the file list.
2. Press {kbd}`C`, or click *Composite* in the toolbar. In 2D the *Display* tab comes to the front with the channel
   table.
3. Click *Auto all* for a first contrast of every channel.
4. Click a channel in the table (it turns bold), then adjust its *Min*, *Max* and *Gamma* below.
5. Change a colour with the colour button in the *Colour* column.

## Choosing channels

All channels of the same size are merged at first. To leave some out:

- untick them in the *Channel* column of the table, or
- open the menu of the arrow ▾ next to *Composite* (also **View ▸ Composite channels**, and *Choose channels* in the
  3D tab) and tick the ones you want.

:::{figure} /3d_composite.png
:alt: The channels menu of the Composite button open over the 3D view, with tick boxes for two channels and All 2 channels
:width: 100%

The menu of the arrow ▾ (callout 1): *Channels in the composite (2D and 3D)*, a tick box with the colour per
channel, and *All 2 channels*. The choice holds for 2D, the exports and the 3D view (callouts 2 and 3).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

- The menu stays open while you tick, so you can pick several channels in one go.
- Ticking a channel there switches *Composite* on.
- One channel always stays: the last ticked one is greyed out ("The last channel of the composite stays"). Unticking
  it in the table shows "At least one channel stays in the composite" in the status bar.
- *All N channels* ticks them all again.
- With no other channel of the same size, *Composite* and its menu are greyed out (the menu would read *No other
  channel of this size*).

## Colours

- **Default**, by place in the table: red, green, blue, gray (white), cyan, magenta, yellow, then again from red.
  A channel that joins later takes a colour that is still free.
- **Change**: click the colour button in the *Colour* column: *Red*, *Green*, *Blue*, *Cyan*, *Magenta*, *Yellow*,
  *Gray*, or *Other…* for any colour (dialog *Channel colour*).
- A colour you pick stays with that channel while the file is open.
- In a composite the *Lookup table* list is greyed out: each channel is drawn from black to its colour.

## Levels per channel

- Every channel keeps its own *Min*, *Max* and *Gamma*. The *Levels* column shows `Min – Max` of each.
- Click a row (in the *Channel* or *Levels* column) to make that channel the selected one. The file list moves to
  that stack; the frame and the zoom stay.
- *Min*, *Max*, *Gamma*, the histogram and *Auto* below then act on that channel.
- *Auto all* sets every channel of the table (ticked or not) to the 0.1 – 99.9 % percentiles of its current frame
  as shown (projection and binning included).

See [Contrast, histogram and LUTs](contrast.md).

## What Composite merges

Composite merges stacks of **the same file** with **the same axes and size**:

| File | Channels offered |
|---|---|
| `.msr` | Every stack of the file with the same axes and size (also separate scans of the same size) |
| `.msr` mosaic tile | Only the channels of that tile, not the other tiles of the same size |
| Fused `.msr` mosaic | The mosaics of the other channels, when their tiles are placed alike; a channel placed otherwise (one stitched, one not) is left out, and the status bar says why and how to place them alike (see [Stitching](../mosaics/stitching.md)) |
| TIFF, CZI, LIF, ND2, IMS and other formats | The channels of the same image series |

How the merge is computed: each ticked channel is scaled to its own Min / Max and gamma, drawn from black to its
colour, and the channels are added (clipped at full brightness). Where red and green overlap you see yellow.

:::::{grid} 1 1 2 2
:gutter: 3

::::{grid-item}
:::{figure} /mosaic_tile_channels.png
:alt: A single mosaic tile with Composite on, its three channels next to each other in the list and merged in the channel table
:width: 100%

A tile of an `.msr` mosaic: *Composite* merges the three channels of this tile only, not all 48 tiles of the same
size.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::
::::

::::{grid-item}
:::{figure} /formats_overview.png
:alt: Nine formats open at once, with the three channels of an Imaris time series merged by Composite and the Info tab
:width: 100%

An Imaris `.ims` file: its three channels (Red, Green, Blue) merged by *Composite*, as for any other format. The other files in the list: [Data credits](../about.md#public-data-of-others).
<span class="credit">Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>
:::
::::
:::::

## Composite in the status bar, the exports and 3D

- **Status bar**: one value per ticked channel under the cursor, e.g. `PMT 4918  ·  PMT 4913`. See
  [Status bar](navigate.md#status-bar).
- **Save view as PNG**, **Copy view** and **Export video** write the composite as you see it. The PNG name has
  `composite` instead of the stack number, e.g. `…_composite_maxZ.png`.
- **Save TIFF**: with Composite on, the toolbar button reads *Save TIFF (N channels)…* and the File menu
  *Save composite (N channels) as…* ({kbd}`Ctrl+S`). It writes the ticked channels into one multi-channel OME-TIFF
  or ImageJ TIFF, with the values as recorded.
- **3D view**: the ticked channels are shown together as one volume. With Composite off, the 3D view shows the
  selected channel only, and the status bar says how to show all. See [Channels in 3D](../3d/channels.md).
- **Analysis**: the [Measure tab](../analysis/measure.md) gives one column per ticked channel; the
  [PSF analysis](../analysis/psf.md) and the [FFT](../analysis/fft.md) use the selected channel.

:::{figure} /export_png_example.png
:alt: A two-channel maximum projection of heart tissue, collagen fibres in red and autofluorescent tissue in green, with a 100 µm scale bar and the stamp max Z
:width: 560px

What *Save view as PNG* wrote for a composite of two channels, maximum projection over all planes: scale bar and
the stamp "max Z" included. (Shown here at 900 px.)
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

:::{note}
*Composite* on / off, the ticked channels and the colours are not kept after you quit. While the file is open,
*Composite* stays switched on as you move between stacks, also through stacks that have no partner.
:::

**See also:** [Contrast and LUTs](contrast.md) · [Projections](projections.md) ·
[Save and export](../export/saving.md) · [Channels in 3D](../3d/channels.md) · [Mosaics](../mosaics/index.md)
