# A large 3D mosaic, step by step

A showcase and a tutorial: a 3D tile scan of 10 × 3 tiles with 124 planes each and two channels, about 10 GB,
stitched in 3D and turned as one volume. The same steps work for any ImSpector 3D mosaic.

:::{figure} /mosaic_10x3_turn.gif
:alt: The stitched 3D mosaic of the vessel network turning once around the vertical axis inside its bounding box
:width: 100%

One 360° turn of the stitched two-channel mosaic, rendered by the 3D tab's *360° video…* as 90 PNG frames. The
scale bar's three legs are 200 µm each along x, y and z.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## At a glance

| What | This mosaic |
|---|---|
| File | ImSpector 7.2.5 `.msr`, measurement mode *3D Mosaic*, about 10 GB |
| Tiles | 10 × 3, each 833 × 833 px × 124 planes |
| Channels | 2: P_1 and P_6 |
| Pixel size, z step | 0.5333 µm, 3 µm |
| Overlap | 10 % (44.4 µm) |
| At the stage positions | 7580 × 2332 px (width × height) × 124 planes per channel |
| Stitched | 7609 × 2405 px × 124 planes per channel: 4059 × 1283 × 372 µm |
| One fused plane | about 37 MB (16-bit), composed from the tiles when needed |

What you do: **open ▸ stitch in 3D ▸ *Apply to all channels* ▸ Composite ▸ 3D view ▸ Resolution**.

## 1. Open the file

1. Drag the `.msr` file into the viewer. The tiles are memory-mapped: nothing is read until a plane is shown.
2. The list shows *Mosaic 10 × 3  P_1*, *Mosaic 10 × 3  P_6* and the group *Tiles  (60 stacks: 10 × 3, 2 channels)*.
3. The first mosaic, P_1, opens with its tiles at the stage positions. The status bar says: *mosaic of 10 × 3
   tiles, 2 channels (P_1, P_6), shown fused at the stage positions*.

## 2. Stitch in 3D

1. The *Mosaic* tab is in front. Its header reads *30 tiles of 833 × 833 px × 124 planes, 0.5333 µm/px ·
   overlap 10 % (44.4 µm)*.
2. Leave *Use* at *3D: all planes* (the default for z-stacks): each overlap is correlated as a volume.
3. Tick *Stitch: align the overlapping tiles*. On the test PC this took 148–166 s.
4. The summary reads: "**Stitched.** 41 of 47 overlaps used (r 0.52–0.98), tiles moved by up to 21.2 µm relative
   to their stage positions, max residual 0.77 px; source: 3D volume".

What the *Overlaps* table tells you here:

- The 6 overlaps not used all touch the first row, y0, and all have r below *Min. correlation* 0.30
  (e.g. `x0 y0 → x0 y1`, r 0.10). Their tiles follow the median shift of the other overlaps of the same grid step.
- That works because the stage repeats its error for the same move. The x part of *Shift vs. stage* for some
  column steps, in all three rows:

| Grid step | Row y0 | Row y1 | Row y2 |
|---|---|---|---|
| x2 → x3 | +7.73 µm | +6.99 µm | +5.68 µm |
| x3 → x4 | −3.59 µm | −2.80 µm | −2.61 µm |
| x4 → x5 | +5.33 µm | +5.56 µm | +5.59 µm |
| x7 → x8 | +5.68 µm | +5.81 µm | +6.17 µm |

- Every row step that correlates is 4.1–7.4 µm longer than the stage says.
- One row reads `correlation 0.30 < 0.30`: r was just below 0.30 and is shown rounded to two decimals.

## 3. One layout for both channels

1. Click *Apply to all channels*. The summary adds "Applied to P_6.".
2. Press {kbd}`C` (Composite): P_1 in red, P_6 in green.
3. Set the levels of each channel: click it in the channel table of the *Display* tab, then type *Min* and *Max*
   (in the pictures P_1 1000–5000, P_6 1200–7000).

:::{warning}
Do not stitch P_6 on its own as well. Registered separately, the two channels land about 1 px apart (2405 and
2406 px high), and Composite leaves one out as "stitched apart". Stitch one channel, then *Apply to all
channels*.
:::

## 4. A 2D overview of the whole mosaic

1. Click *Fit to window* ({kbd}`F`, or double-click the image).
2. In the list next to the Z slider choose *Maximum projection* over *all planes*
   ([Projections](../viewing/projections.md#how-to-make-a-maximum-projection)). The status bar shows `max Z`.
3. The viewer composes all 124 planes of the 30 tiles: about 40 s on the test PC.

:::{figure} /mosaic_10x3_2d.png
:alt: A 10 × 3 tile, two-channel 3D mosaic stitched and shown as a maximum projection over Z, with the Mosaic tab's stitching summary
:width: 100%

The whole stitched mosaic, 7609 × 2405 px, as a maximum projection over Z with both channels merged by Composite.
The *Mosaic* tab shows the summary; the first rows of the table are overlaps of row y0 that were not used (grey).
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## 5. The whole mosaic in 3D

1. Press {kbd}`3` (or *3D view* in the toolbar). With Composite on, both channels load; the 3D tab says
   *Composite: 2 of 2 channels, as in 2D*.
2. *Resolution* *Auto* loads a quick overview: binned 6 × 6 × 1, 1269 × 401 × 124 voxels per channel. The list
   then reads *Auto (6 × 6 × 1)*, and an orange line says *Shown at reduced resolution (binned 6 × 6 × 1, Auto
   keeps ≤ 64 M voxels per channel)*.
3. For finer detail choose *Resolution* *½*: 3805 × 1203 × 124 voxels per channel, 2270 MB for both. It loaded in
   64 s on the test PC. An orange line says *Shown at reduced resolution (binned 2 × 2 × 1, Resolution ½)*.
4. Drag to turn, Shift+drag to move, wheel to zoom. Set the 3D levels in the *Contrast* group (in the pictures
   P_1 1000–4000, P_6 1200–5000).
5. For a movie: [*360° video…*](../3d/export.md#how-to-write-a-360-video) in the *Volume* group of the 3D tab,
   as for the turn at the top of this page.

:::{figure} /mosaic_10x3_3d.png
:alt: The stitched 10 × 3 two-channel mosaic in the 3D view, seen obliquely inside its bounding box, with the 3D tab at Resolution ½
:width: 100%

The whole stitched mosaic, 4059 × 1283 × 372 µm and both channels, in the 3D view at Resolution ½ (binned 2 × 2
in x and y: 3805 × 1203 × 124 voxels per channel, 2270 MB), rendered with independent transparency. The 3D tab
shows the size, the binning, *Memory limit* *Auto (9.8 GB)* and the channels.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

- The volume is read plane by plane: each fused plane is composed from the 30 tiles and averaged down to the 3D
  resolution. The 10 GB file is never in memory at once.
- A change of stitching, blending, orientation or sub-pixel placement loads the volume again.

## Resolution and memory limit for large volumes

Every voxel of both channels takes about 11.4 GB on the graphics card (2 bytes per 16-bit voxel, plus half a byte
for lighting). *Resolution* and *Memory limit* at the top of the 3D tab decide how much of it you get. Binning
for this mosaic, from the viewer's own rules:

| *Resolution* | *Memory limit* | Binning per channel | Voxels per channel |
|---|---|---|---|
| *Auto* | any | 6 × 6 × 1 (≤ 64 M voxels) | 1269 × 401 × 124 |
| *¼* | 1 GB or more | 4 × 4 × 1 | 1903 × 602 × 124 |
| *½* | 4 GB or more, e.g. *Auto (9.8 GB)* on the test PC | 2 × 2 × 1 | 3805 × 1203 × 124 |
| *½* or *Full* | 2 GB | 3 × 3 × 1, *binned further (capped)* | 2537 × 802 × 124 |
| *Full* | 4 GB to 11.3 GB | 2 × 2 × 1, *binned further (capped)* (as *½*) | 3805 × 1203 × 124 |
| *Full* | 11.4 GB or more (*16 GB*, or *Other…*) | 1 × 1 × 1: every voxel | 7609 × 2405 × 124 |

- z is never binned here: the z step (3 µm) is already coarser than the binned pixels.
- *Memory limit* offers *Auto*, 1, 2, 4, 8, 16, 32 and 64 GB and *Other…* (any size from 0.5 GB). A capped
  volume says so in the 3D tab's header (*binned further (capped): the 3D memory limit of …*) and in the orange
  line.
- *Auto* (Memory limit) follows the free graphics memory and RAM; it read *Auto (9.8 GB)* on the test PC.
- A size above Auto's makes the 3D tab warn in orange: the volume may not fit in the free graphics memory, and the
  view can lag or the volume fail to load.
- *Memory limit* is kept between sessions; *Resolution* starts at *Auto* at every start.

**Bricks.** A channel longer than the largest 3D texture of the graphics card is split into bricks, all in one
texture per channel:

- The NVIDIA card tested takes 16384 voxels per side: this mosaic fits as it is.
- Every Mac, and software OpenGL, take 2048: at *½* (3805 voxels long) and *Full* the mosaic is drawn as bricks.
- Bricks cost little time.

More in [Memory limit](../3d/performance.md#memory-limit) and [Bricks](../3d/performance.md#bricks).

## Save and share

| What | How |
|---|---|
| Both stitched channels in one file | Composite on, then *Save TIFF (2 channels)…*: one two-channel OME-TIFF of about 9.1 GB (BigTIFF), axes ZCYX. |
| A z sweep as video | *Video…* in the *Mosaic* tab: *Size* starts at ½× for an image this large. |
| A figure of one plane | *PNG…* in the *Mosaic* tab: the 2D plane, also while the 3D view is shown. |
| A picture of the 3D view | *Save PNG…* or *Copy image* in the 3D tab's *Volume* group. |
| A turn of the volume | *360° video…* in the 3D tab. |

## Times on the test PC

| Step | Time |
|---|---|
| Stitch P_1, *3D: all planes* | 148–166 s |
| Maximum projection over Z of the whole mosaic | about 40 s |
| One fused plane at the stage positions | about 0.17 s |
| Load both channels in 3D at *½* | 64 s |
| Command line, `msr_mosaic.py --align --info` (both channels registered, nothing written) | 379 s |

The test PC: NVIDIA GeForce RTX 5070, the file on a local disk.

**See also:** [Mosaics](index.md) · [Stitching](stitching.md) · [3D view](../3d/index.md) ·
[Several channels in 3D](../3d/channels.md) · [3D performance](../3d/performance.md) ·
[360° video and export](../3d/export.md)
