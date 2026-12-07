# Performance and OpenGL

How much of a stack goes to the graphics card, and how to keep the 3D view fast with large stacks and
mosaics: *Resolution*, *Memory limit*, bricks, and what the 3D view needs from OpenGL.

:::{figure} /mosaic_10x3_3d.png
:alt: The stitched 10 x 3 two-channel mosaic in the 3D view, seen obliquely inside its bounding box, with the 3D tab at Resolution half
:width: 100%

A stitched 3D mosaic of 7609 × 2405 × 124 voxels per channel at *Resolution* ½: the orange line says
*Shown at reduced resolution (binned 2 × 2 × 1, Resolution ½)*; the info lines give the voxels shown (2270 MB
for both channels) and the size of the file's volume.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## At a glance

| Control (top of the 3D tab) | What it does |
|---|---|
| *Resolution* | *Auto*, *Full*, *½*, *¼*: how finely the stack is sampled on the graphics card |
| *Memory limit* | *Auto (… GB)*, 1–64 GB, *Other…*: the largest volume the graphics card may take |
| orange line + *Full resolution* | the volume shown is binned, and why; the button loads every voxel the limits allow |
| *Cancel*, *Reload* | stop loading; load again after a cancel or an error |
| *While moving* (**Rendering**) | coarser frames while you turn the view ([Rendering](rendering.md#while-moving)) |

## How to see a large stack at full resolution

1. Read the orange line under *Memory limit*: it says whether the volume is binned and why.
2. Click *Full resolution* (or choose *Full* under *Resolution*). The volume loads again.
3. If the line now names *the 3D memory limit*, choose a larger *Memory limit*. Above Auto's size the tab
   warns: the view can lag or the volume fail to load.
4. If turning the view lags, keep *While moving* at *Fast*, or go back to *½*.

## Resolution

| Choice | Loads |
|---|---|
| *Auto* | the finest resolution with at most 64 M voxels per channel. Shows *Auto (full)* when that is every voxel, else the binning, e.g. *Auto (3 × 3 × 1)* |
| *Full* | every voxel, as far as the memory limit allows; a channel larger than the graphics card's 3D textures is drawn as [bricks](#bricks) |
| *½* | half of *Full* in x and y (z too where its step is finer) |
| *¼* | a quarter of *Full* in x and y (z too where its step is finer) |

- *Auto* bins x and y together; z is kept first, then binned only while z voxels stay no coarser than x/y.
- The memory limit caps every choice, *Auto* included: a volume larger than the limit is binned further in x
  and y, and the info line says *binned further (capped)*.
- A change between choices that give the same binning loads nothing again.
- Not kept between sessions: every start begins at *Auto*.
- Binning takes the mean of each block of voxels. Unsigned 8- and 16-bit data stay integer (rounded); other
  types become 32-bit float.

:::{note}
In a binned volume each voxel is the mean of several voxels of the file: fine detail is lost, and small bright
features are dimmer than in 2D.
:::

The orange line, *Shown at reduced resolution (binned fx × fy × fz, …)*, names the reason:

| Reason in the line | Means |
|---|---|
| *Auto keeps ≤ 64 M voxels per channel* | *Auto*'s budget; *Full resolution* loads more |
| *the 3D memory limit of X GB (…)* | the memory limit; raise it under *Memory limit* |
| *the largest 3D texture of the graphics card* | even bricks do not fit; see [Bricks](#bricks) |
| *Resolution ½*, *Resolution ¼* | your choice |

## Memory limit

How much of the graphics card a volume may take, lighting textures included. A larger volume is binned.

| Choice | Effect |
|---|---|
| *Auto (… GB)*, e.g. *Auto (9.8 GB)* | follows the free memory, so the volume need not be swapped out and the view does not lag; the size is measured |
| *1 GB* … *64 GB* | used as it is, also above the free memory |
| *Other…* | any size from 0.5 to 4096 GB (dialog *3D memory limit*) |

- Kept between sessions.
- Above Auto's size, an orange warning says the volume may not fit and the view can lag.
- The tooltip ends with the figures measured now, e.g. *Now: free graphics memory … (NVIDIA); free RAM …;
  Auto allows ….*
- Choosing *Auto* again measures anew.

How *Auto* is measured:

| Computer | Auto |
|---|---|
| graphics card whose driver reports its free memory (NVIDIA, AMD) | 85 % of the free graphics memory, at most 70 % of the free RAM (the volume keeps a copy there); on Windows also at most 70 % of half the free commit charge |
| graphics that use the RAM (Apple Silicon, Intel and AMD integrated graphics) | 70 % of half the free RAM |
| graphics card whose free memory cannot be read | 2 GB (less with little free RAM) |
| software OpenGL | at most 0.5 GB |
| any | at least 250 MB |

- **What counts:** 1 byte per voxel for unsigned 8-bit data, 2 bytes for unsigned 16-bit, 4 bytes (32-bit
  float) for anything else, plus half a byte per voxel for the lighting texture; for all channels together. Bricks count the
  voxels they share with their neighbours too (0.1–0.3 % more).
- **The volume shown counts as free**, since the next one replaces it.
- **Measured** for each set of channels, and again when *Auto* is chosen, after *Reload* and after a volume
  was released; not while you work, so the volume is not loaded again because the free memory moved.

## Bricks

A channel wider or deeper than the largest 3D texture of the graphics card is split into bricks of at most
that size. Neighbouring bricks overlap by one voxel, so the view shows no seams, and all bricks of a channel
sit in one texture (like a texture atlas).

- Largest 3D texture: 16384 voxels per side on the NVIDIA card tested; 2048 on every Mac (Intel ones too) and
  with software OpenGL.
- Bricks cost little time and no extra texture units: lighting and shadows work as before.
- Only a channel of roughly 14 to 17 GB of 16-bit data or more (a single texture holds at most 2048³ voxels on
  a Mac) is still binned for its size; the orange line then names the 3D texture size.

## Loading and what stays loaded

- The volume is read in the background: *Loading …*, a progress bar of the planes read, and *Cancel*. While
  other channels load, the view shows *Loading … %* over the volume shown until then.
- After *Cancel*, or when the volume could not be loaded, the view stays empty and says
  *Reload in the 3D tab tries again.* Only a change of *Resolution* keeps the old volume shown.
- When 3D is switched off, a volume of up to 1 GiB stays loaded, so it is back at once; a larger one is
  released.
- Before another volume loads (other channels, another time point; not a change of resolution), the one shown
  is dropped first if both would not fit in the free RAM together.
- During an animation over the time points of a timelapse, the interactive volume and one time point are in
  memory at a time. A time point that does not fit in the free RAM is not loaded (the status bar says why).

## OpenGL requirements

- **OpenGL 3.3** (3.0 is accepted), desktop OpenGL, not OpenGL ES. macOS: OpenGL 4.1.
- Every graphics driver of the last decade provides it. Over remote desktop or in a virtual machine it can be
  missing.
- Checked when 3D is switched on for the first time; on a problem a message says why, and *3D view* is
  switched off again.
- The 3D tab names the renderer, e.g. *OpenGL: NVIDIA GeForce RTX 5070/PCIe/SSE2, OpenGL 4.6.0 …*.

| Message | Means |
|---|---|
| *The 3D view could not create an OpenGL context. It needs OpenGL 3.3 (3.0 at least).* | no usable OpenGL (remote desktop, virtual machine, old driver) |
| *The 3D view needs OpenGL 3.0 or newer (this computer provides OpenGL X.Y).* | the driver is too old |
| *The 3D view could not load the OpenGL functions of this graphics driver.* | a driver problem |
| *The 3D view could not compile its shader: …* | a driver problem |
| *The 3D view cannot use OpenGL on this computer: …* | OpenGL failed during the check |
| *The volume could not be shown: … (out of graphics memory)* | the volume does not fit; lower *Memory limit* or *Resolution* |
| *The 3D view could not draw the volume: …* | drawing failed (shown in the view) |

The messages about the OpenGL context and version add advice: update the graphics driver, or on Windows
use the software renderer below.

## Software OpenGL

Where OpenGL is missing, Qt's software renderer (Mesa llvmpipe, OpenGL 3.0) runs the 3D view on the processor.

::::{tab-set}

:::{tab-item} Windows app
Set the environment variable before starting the viewer:

```console
set MSR_VIEWER_SOFTWARE_GL=1
MSR_Viewer.exe
```

In PowerShell:

```powershell
$env:MSR_VIEWER_SOFTWARE_GL = "1"
.\MSR_Viewer.exe
```
:::

:::{tab-item} From Python (Windows)
Works with PyQt5 from pip, which includes the renderer (`opengl32sw.dll`):

```console
set MSR_VIEWER_SOFTWARE_GL=1
python msr_viewer.py
```

conda-forge's Qt is built for desktop OpenGL only and ignores the variable (Anaconda's own Qt honours it
only in an activated environment).
:::

:::{tab-item} macOS
macOS has no software renderer. On macOS the 3D view asks for OpenGL 4.1, which Macs provide.
:::

::::

- Much slower than a graphics card, often 10–100 times: fine for small stacks and occasional use.
- *Memory limit* *Auto* is at most 0.5 GB; textures are at most 2048 voxels per side.

## Numbers measured

| Computer | Test | Result |
|---|---|---|
| NVIDIA RTX 5070 | single 3D textures | up to 8 GiB, and several with 10 GiB in all, read back correctly (every voxel checked) |
| NVIDIA RTX 5070 | 5.4 GB stack at full resolution | turns smoothly: GPU time 8–9 ms per frame while dragging, 16–23 ms with lighting |
| Mac M1 Pro, 16 GB | single textures | 1 to 5 GiB, also past 4 GiB, and two of 2 GiB together read back correctly |
| Mac M1 Pro, 16 GB | *Memory limit* *Auto* | no swapping in the test |
| Mac M1 Pro, 16 GB | 2.5 GB stack, *Memory limit* 4 GB, full resolution | about 28 ms per frame while dragging with *Fast*, 100–120 ms for a full-quality frame; memory pressure "warn", about 1 GB swapped out |
| Mac M1 Pro | 2047 × 2047 × 128 volume, 1024 × 1024 frame | 75 ms forced into 4 bricks, 72 ms in one texture |
| Mac M1 Pro | 2900 × 2900 × 100 stack | every voxel as 4 bricks when the limit allows (about 2.2 GB): 70 ms per frame, about 3.5 times as long as at 1450 × 1450 for 4 times the voxels; *Auto* on a 16 GB Mac (about 2 GB) still bins it |

Up to v0.8.0 the limit was fixed at 512 M voxels per channel and 1 G voxels in all; OpenGL itself has no such
limit.

**See also:** [The 3D view](index.md) · [Rendering: While moving](rendering.md#while-moving) ·
[A large 3D mosaic](../mosaics/3d-mosaic.md) · [Install](../getting-started/install.md) ·
[Troubleshooting](../reference/troubleshooting.md)
