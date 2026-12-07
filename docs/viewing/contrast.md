# Contrast, histogram and LUTs

Set which values are black and which are full brightness (*Min* / *Max*), pick a lookup table (LUT) and bend the
display with *Gamma*. All of this is in the *Display* tab and changes only how the image looks: the pixel values
of your `.msr`, TIFF, CZI, LIF or ND2 file stay as recorded.

:::{figure} /luts_2d.png
:alt: The same detail of a Convallaria section shown in eight lookup tables: Gray, Fire, Viridis, HiLo, Inverted, Green, Magenta and Cyan
:width: 100%

One plane with the same Min / Max (200 – 20000) in eight of the ten lookup tables. HiLo shows values at or below
Min in blue and at or above Max in red.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

The *Display* tab, from top to bottom:

| Control | What it does |
|---|---|
| *Lookup table* | The colour ramp from Min to Max: *Gray*, *Fire*, *Viridis*, *HiLo*, … ([all ten](#lookup-tables)) |
| Histogram | Values of the frame shown; drag the yellow lines to set Min and Max |
| *Min*, *Max* | The values shown black and full brightness; type a number and press {kbd}`Enter` |
| *Gamma* | Display curve between Min and Max: below 1 brightens dim parts, above 1 darkens them |
| *Auto* | Min / Max = 0.1 % and 99.9 % percentiles of the frame shown |
| *ImSpector* | The display range stored in an `.msr` file by ImSpector |
| *Full* | Min / Max = the whole range of the histogram, e.g. 0 – 4095 for 12-bit data |

Above these controls the *Composite* group appears while [Composite](composite.md) merges channels; below them
follow the *Binning* group ([Projections and binning](projections.md#binning)) and the *Crop* group
([Crop rectangle](crop.md)). While a file's overview is shown (no stack selected), the lookup table, histogram, levels and binning are greyed
out.

With [Composite](composite.md) on, *Min*, *Max*, *Gamma* and the histogram act on the channel selected (bold) in
the channel table, and *Auto all* sets every channel.

## How to set the contrast

1. Select a stack. It opens with an automatic contrast (see [Starting contrast](#starting-contrast)).
2. Click *Auto* for the 0.1 – 99.9 % range of the frame you look at now.
3. Fine-tune: drag the yellow lines in the histogram, or type values into *Min* and *Max*.
4. Pick a *Lookup table*. Use *HiLo* to see which pixels are clipped.
5. If dim structures next to bright ones vanish, try a *Gamma* below 1, e.g. 0.7.

## The histogram

- **What it counts**: 256 bins of the frame as shown, with projections and binning applied. A crop rectangle does
  not cut it: it counts the whole frame.
- **Log scale**: the height is log(1 + count), so rare bright values stay visible.
- **Range**: unsigned integer data (8- and 16-bit camera and PMT data) from 0 to the next 2^n − 1 that holds the
  largest value (at least 8 bits), e.g. 0 – 4095 for 12-bit data in a 16-bit file. Float and signed data from
  their smallest to their largest value. A sum projection that exceeds the range widens it. The upper end is
  printed at the top right.
- **Drawing**: values outside Min – Max are shaded; yellow lines mark Min and Max; the strip below shows the LUT as
  it is applied (with gamma); with a gamma other than 1 the curve t^gamma is drawn between Min and Max.

### How to use it with the mouse

1. Click anywhere in the histogram: the nearer line (Min or Max) jumps to the pointer.
2. Keep the button pressed and drag to move that line.
3. Release. Min always stays below Max; integer data snap to whole values.

Near a line the cursor becomes a double arrow. The wheel and the right mouse button do nothing here.

## Min and Max

- Type a value and press {kbd}`Enter` (or leave the field) to apply it.
- Whole numbers for integer data, 4 decimals otherwise (or when a level has decimals).
- A *Max* at or below *Min* is corrected to *Min* + 1.
- *Sum* projections and *Sum* binning scale Min and Max with the number of values added, so the image keeps its
  brightness; an *SD* projection gets levels of its own. See [Projections](projections.md).

## Auto, ImSpector, Full

| Button | Min / Max become | Notes |
|---|---|---|
| *Auto* | The 0.1 % and 99.9 % percentiles of the current frame | The frame as shown (projection and binning included), the whole frame, not the crop. Integer data are rounded outward to whole values. |
| *ImSpector* | The display range set in ImSpector, stored in the `.msr` file | `.msr` stacks only; greyed out for TIFF, other formats and fused mosaics. The same range is listed in the [Info tab](metadata.md) under *ImSpector display*. |
| *Full* | The whole histogram range | E.g. 0 – 4095 for 12-bit data, not necessarily 0 – 65535 of the data type. |

## Starting contrast

Each stack starts with:

- *Lookup table* *Gray*, *Gamma* 1.00;
- *Min* / *Max* at the 0.1 % and 99.9 % percentiles of up to 7 frames spread over the stack, so the first frame
  shown does not decide alone.

Contrast is kept **per stack**: LUT, Min / Max, gamma and histogram range stay with each stack while its file is
open. Switch to another stack and back: your settings are still there. They are not kept after you close the file
or quit.

## Lookup tables

The *Lookup table* list, with a colour ramp next to each name:

| LUT | Colours from Min to Max | Good for |
|---|---|---|
| *Gray* | black → white | the default; any single channel |
| *Green*, *Magenta*, *Red*, *Cyan*, *Yellow* | black → that colour | one channel in its usual colour |
| *Fire* | black → purple → red → orange → yellow → white | small differences in intensity |
| *Viridis* | dark violet → blue → teal → green → yellow (matplotlib's viridis) | perceptually even steps |
| *Inverted* | white → black | dark structures on a light background, as in print |
| *HiLo* | gray, values at or below Min **blue**, at or above Max **red** | checking clipping before you set the levels |

- The grey line under the buttons reminds you: "HiLo shows values at/below Min in blue and at/above Max in red."
- The LUT is used by the view, *Save view as PNG*, *Copy view* and *Export video*.
- With Composite on the list is greyed out: each channel has a colour instead (see [Composite](composite.md)).
- The 3D view has LUTs per channel too: see [Channels in 3D](../3d/channels.md).

## Gamma

*Gamma* (next to *Max*) shows the range Min – Max as t^gamma, with t going from 0 at Min to 1 at Max, as the gamma
of the 3D view does.

- **Range**: 0.10 to 5.00, step 0.05, default 1.00 (linear).
- **Below 1** brightens dim parts next to bright ones; **above 1** darkens them.
- The histogram draws the curve between the yellow lines.
- Per stack, and per channel in a composite.
- A PNG of a single channel saved with gamma ≠ 1 gets it in its name, e.g. `…_gamma0.7.png`.

:::{figure} /binning_2d.png
:alt: The Convallaria z-stack as the maximum of 10 planes around the Z slider, binned 4 × 4 and shown with gamma 0.7, with the Gamma curve in the histogram
:width: 100%

*Gamma* 0.70 (callout 3): the histogram draws the curve t^0.7 between the yellow Min and Max lines. The frame is
also a maximum projection of 10 planes, binned 4 × 4 (see [Projections and binning](projections.md)).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## Tips for publication

:::{important}
*Gamma* changes the display only: the view, *Save view as PNG*, *Copy view* and the video. The pixel values are not
changed, and *Save TIFF* writes the stack as recorded. When you publish an image with a gamma other than 1, say so
in the figure legend.
:::

- **Same levels for images you compare**: type the same *Min* and *Max* for each stack rather than using *Auto* on
  each one.
- **Check clipping** with *HiLo*: red pixels are at or above *Max*, blue ones at or below *Min*.
- **Quantify on the data**, not on the display: the [Measure tab](../analysis/measure.md) uses the pixel values,
  whatever the LUT, levels or gamma.
- **Note the levels** for the methods section: *Min* / *Max* stand in the *Display* tab, per channel under *Levels*
  in the composite table. The [status bar](navigate.md#status-bar) gives the value of any pixel under the cursor.

**See also:** [Composite](composite.md) · [Projections and binning](projections.md) ·
[Save and export](../export/saving.md) · [Channels in 3D](../3d/channels.md)
