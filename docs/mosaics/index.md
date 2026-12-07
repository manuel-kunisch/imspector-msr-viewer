# Mosaics (tile scans)

A tile scan covers a sample larger than one field of view: the stage moves, and the microscope records one tile
at each position. For ImSpector `.msr` and Zeiss CZI tile scans the viewer shows the tiles as **one image per
channel**, so you view, project, measure, save and render the whole sample in 3D like any other stack. ImSpector
mosaics can also be [stitched](stitching.md).

:::{figure} /mosaic_tiles.png
:alt: A 4 × 4 mosaic with 3 channels: the fused mosaics first in the list, the Tiles group with the channels of each tile together, the notice in the status bar, the three mosaics merged by Composite, and Save TIFF (3 channels) in the toolbar
:width: 100%

A 4 × 4 mosaic with 3 channels as it opens: one fused mosaic per channel at the top of the list (1), the 48
single tiles in the *Tiles* group (2), the notice in the status bar (3), the three mosaics merged by Composite (4)
and *Save TIFF (3 channels)…* in the toolbar (5).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Your file | What the viewer shows |
|---|---|
| ImSpector `.msr` with a *2D Mosaic* or *3D Mosaic* | One fused mosaic per channel, e.g. *Mosaic 4 × 4  630/40*, with the tiles at their stage positions. The *Mosaic* tab [stitches](stitching.md) them. The single tiles are in a *Tiles* group. |
| Zeiss CZI mosaic | One image per scene. The CZI reader copies the tiles to their stored pixel positions (no registration, no blending: later tiles cover the overlaps, uncovered pixels are 0). A stitched plane larger than 1 GB keeps the tiles as a tile axis **R** instead. No *Mosaic* tab. |
| Leica LIF / LOF / XLEF / XLIF, Abberior OBF (also Abberior's `.msr`) and other files with tiles | A tile axis **R** with its own slider: one tile at a time, not stitched. |

:::{note}
Fused mosaics, the *Mosaic* tab and stitching are an ImSpector `.msr` highlight. An `.msr` file written by
Abberior Imspector (another program with the same file extension) opens with the OBF reader, so its tiles are a
tile axis. See [Other formats](../formats/other.md).
:::

## How to open a mosaic

1. Drag the `.msr` file into the viewer, or use **File ▸ Open…** ({kbd}`Ctrl+O`).
2. The viewer finds the tiles, adds one fused mosaic per channel at the top of the list and shows the first one.
   The status bar says what the file holds, e.g. *mosaic of 4 × 4 tiles, 3 channels (630/40, 450/50, 510/20),
   shown fused at the stage positions*.
3. Press {kbd}`C` (Composite) to merge the channels, each in its own colour.
4. The *Mosaic* tab, next to *Display*, comes to the front with the first mosaic: there you
   [stitch](stitching.md) the tiles.
5. Expand the *Tiles* group to look at a single tile.

:::{tip}
Hover over the image: the status bar names the tile under the cursor, e.g. `tile x1 y0`, or two tiles in an
overlap, `tile x1 y0 + x2 y0`. Outside every tile it says `(no tile)`.
:::

## The file list

- **Fused mosaics first**, one per channel: *Mosaic {nx} × {ny}  {channel}*, e.g. *Mosaic 4 × 4  630/40*. The
  channel name is ImSpector's; when the file names none, the detector: *Mosaic 3 × 3  PMT:0:4*.
- Second line of a mosaic row: its size (planes × height × width) and the acquisition time. The size changes when
  you stitch, e.g. *58 × 3789 × 3789* at the stage positions, *58 × 3853 × 3799* stitched.
- **Tiles group**, collapsed: *Tiles  (48 stacks: 4 × 4, 3 channels)*. Inside, the tiles row by row (x = column,
  y = row), the channels of a tile next to each other: *S10  PMT 450/50 · x1 y1*.
- Click the *Tiles* row: a thumbnail overview of the tiles only (*48 tiles of the 4 × 4 mosaics*). Click a
  thumbnail to open that tile.
- Click the file row: the overview of everything, mosaics first, then other stacks, then the tiles.
- The thumbnail of a mosaic shows its middle z plane. It is redrawn after stitching or a change of blending.
- Right-click a mosaic row: *Save current stack as…*, *Save view as PNG…*, *Export video (MP4)…*, *Export frame
  times as text…*, *Line scan / correlation…*, *Export all stacks as …*, *Show in folder*, *Close file*.
- A file recorded as a mosaic whose tiles were not recognised gets a ⚠ next to its name. Its tooltip gives the
  reason, and the stacks are shown one by one. A mosaic that cannot be assembled leaves the warning
  *mosaic not assembled: …*; the file still opens.

## How the viewer finds the tiles

Only for ImSpector `.msr` files.

| What | Where it comes from |
|---|---|
| Tiles | ImSpector's loops over the stage positions, *xyz-Table X* and *xyz-Table Y* (7.2.5 and 7.6.4 mosaics alike). x is the column, y the row. |
| Channels | One mosaic per detector. The channels of one scan share the grid of tiles. |
| Stage positions | The X / Y position of each tile recorded in the file (µm), as ImSpector's own TIFF export uses them. |
| No stage positions | A grid from the mosaic settings (tile step and overlap). The *Mosaic* tab then says *no stage positions in the file: grid from the mosaic settings*. |
| Orientation | Stage +X to the right, +Y up, as in ImSpector. Another setup: [*Detect*](stitching.md#orientation-and-detect) in the *Mosaic* tab. |
| Pixel size | The pixel size the tiles recorded. |

:::{note}
**Tools ▸ Calibration…** is greyed out on a fused mosaic: its calibration follows its tiles. A calibration you
set by hand on a tile (*Apply to*: *the N tiles of this mosaic*) does not reach the mosaic, which keeps the
recorded values. See [Calibration](../formats/calibration.md).
:::

## Composite of a mosaic and of a tile

- **On a fused mosaic**, {kbd}`C` merges the mosaics of all channels, each with its own colour and levels
  (picture above, callout 4). *Save TIFF (3 channels)…* then writes them into one file.
- Composite merges only channels **placed alike**. After you stitch one channel, click
  [*Apply to all channels*](stitching.md#apply-to-all-channels) so the others get the same layout.
- **On a single tile**, {kbd}`C` merges only the channels of that tile, not all tiles of the same size.
- The *Mosaic* tab is shown only while a fused mosaic is shown. A tile, another stack or the file overview
  hides it. It comes to the front when it appears, not when you pick another channel in the channel table.

:::{figure} /mosaic_tile_channels.png
:alt: A single tile with Composite on: the three channels of tile x1 y1 next to each other in the list and merged in the channel table
:width: 100%

One tile, x1 y1, with Composite on: its three channels sit next to each other in the list (1), and Composite
merges only these three (2).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## Details

- **Memory.** A fused mosaic is never held as a whole. Each plane is composed from the memory-mapped tiles when it
  is shown or saved (about 25 ms for a 1440 × 1470 plane). Planes last used are cached, up to 256 MB per view or
  export.
- **Info tab.** A fused mosaic has a *Mosaic* section: *Tiles*, *Layout*, *Blending*, *Overlap (px)*,
  *Orientation*, *Tile origins (x, y px; z planes)* and, when stitched, *Registration*. *Workspace* lists the
  tiles it is fused from, *File* its size when saved. A saved TIFF carries the same entries. With the file row
  selected, the Info tab lists the *Mosaics* of the file. See [Metadata](../viewing/metadata.md).
- **Settings tab.** A fused mosaic shows the settings of its first tile.
- **Everything else works as for any stack:** projections, binning, crop rectangle, measure rectangle, PSF, line
  scan, orthogonal views, PNG, video and the 3D view.
- **Not kept between sessions:** stitching, blending, sub-pixel placement and orientation last until the file is
  closed. *Search range*, *Z shift* and *Min. correlation* stay for every mosaic until the viewer is closed.

## A large mosaic in 3D

:::{figure} /mosaic_10x3_3d.png
:alt: The stitched 10 × 3 two-channel mosaic in the 3D view, seen obliquely inside its bounding box, with the 3D tab at Resolution ½
:width: 100%

A 3D mosaic of 10 × 3 tiles and two channels, about 10 GB, stitched and shown as one volume of
4059 × 1283 × 372 µm. [Follow it step by step](3d-mosaic.md).
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

::::{grid} 1 2 2 2
:gutter: 3

:::{grid-item-card} Stitching a mosaic
:link: stitching
:link-type: doc
:img-top: /mosaic_stitch_table.png

Register the overlaps in 2D or 3D, blend the seams, give all channels one layout, save the result.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

:::{grid-item-card} A large 3D mosaic, step by step
:link: 3d-mosaic
:link-type: doc
:img-top: /mosaic_10x3_2d.png

30 tiles of 124 planes and two channels: stitched in 3D, merged by Composite, rendered as one volume.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::
::::

**See also:** [Stitching](stitching.md) · [A large 3D mosaic](3d-mosaic.md) ·
[Composite](../viewing/composite.md) · [Projections](../viewing/projections.md) ·
[Saving](../export/saving.md) · [ImSpector .msr](../formats/msr.md) · [Other formats](../formats/other.md)
