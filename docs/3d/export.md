# Save PNG and 360° video

Save what the 3D view shows: a PNG or a copy for your slides at full quality, or one full turn of the volume as
an MP4 video, PNG images or a TIFF, without writing a script.

:::{figure} /mosaic_10x3_turn.gif
:alt: The stitched 3D mosaic of a vessel network turning once around the vertical axis inside its bounding box
:width: 100%

One 360° turn of a stitched two-channel mosaic of a vessel network, rendered by *360° video…* in the 3D tab as
90 PNG frames (axis Y, − 360°: the front turns to the right) and cropped here to the rows the volume covers. The
scale bar's three legs are 200 µm each along x, y and z.
<span class="credit">Data: courtesy of Prof. Friedemann Kiefer, University of Münster</span>
:::

## At a glance

| Command | Writes |
|---|---|
| *Save PNG…* (3D tab, **Volume**), **File ▸ Save view as PNG…** {kbd}`Ctrl+Shift+S` | a PNG of the view at full quality, with its overlays |
| *Copy image* (3D tab), **File ▸ Copy view** {kbd}`Ctrl+C` | the same picture to the clipboard |
| *360° video…* (3D tab), **View ▸ 360° video of the 3D view…** | one full turn as MP4, PNG images or a multi-page TIFF |
| *Animate…* (3D tab), **View ▸ 3D animation…** | anything else that moves: a script ([Animation scripts](../animation/index.md)) |

While the 3D view is shown, the **File** menu commands act on the 3D view.

## How to save a PNG

1. Set up the view: contrast, lighting, crop box, background and overlays.
2. Click *Save PNG…* in the **Volume** group (or press {kbd}`Ctrl+Shift+S`).
3. Keep or change the proposed name and click *Save*.

| Save PNG | |
|---|---|
| Dialog | *Save 3D view as PNG* |
| Proposed name | file name + stack (`_S1`, or `_composite` for several channels; a mosaic's name) + time point + `_3d.png`, e.g. `heart_S1_3d.png`, `heart_composite_T3_3d.png` |
| Folder | the last export folder, else the file's folder |
| Size | the 3D view's size in device pixels (on a high-DPI screen, its full pixel resolution) |

What is in the picture:

- **Full quality:** never a coarse frame; *Sampling* at least *Normal*.
- **Lighting and shadows**, waiting for the lighting normals first.
- **Crop box:** the volume cut to the box, without its outline and handles.
- **Overlays:** background, bounding box, scale bar and axes, as switched on in **Rendering**.

*Copy image* puts the same picture on the clipboard; the status bar says
*3D view copied to the clipboard (W × H px)*. Before the volume has loaded, both say
*The volume is not loaded yet.*

:::{note}
The time / z stamp of **File ▸ Time / z stamp on PNG and Copy** is for 2D images only
([Saving and export](../export/saving.md)).
:::

## How to write a 360° video

1. Set up the view as it should start: rotation, zoom, contrast, lighting, crop box, overlays.
2. Click *360° video…* in the **Volume** group (or **View ▸ 360° video of the 3D view…**).
3. Choose *Axis*, *Direction*, *Frames* and the frame rate.
4. Click *Preview* to watch the turn in the 3D view; *Stop preview* ends it.
5. Choose *Format* and *File*, then click *Render*. A progress window shows each frame, with *Cancel*.

:::{figure} /turntable_dialog.png
:alt: The 360° video dialog with axis, direction, frames and frame rate, size, format and file
:width: 50%

The 360° video dialog: Y axis, 360 frames at 30 fps (12 s, one degree per frame), MP4.
:::

## The dialog

| Row | Choices | Default | Notes |
|---|---|---|---|
| *Axis* | *X (horizontal)*, *Y (vertical)*, *Z (towards you)* | Y | axes of the screen: X tips the volume over, Y is a turntable, Z spins the picture in the screen plane |
| *Direction* | *+ 360°*, *− 360°* | + | the grey text says what the front does: X *the front turns downwards* / *upwards*, Y *to the left* / *to the right*, Z *the picture turns clockwise* / *counter-clockwise* (for + / −) |
| *Frames* … *at* … *fps* | 4–36000 frames; 1–240 fps | 360 at 30.00 fps | grey text: duration and degrees per frame, e.g. *12.0 s · 1.00° per frame* (*preview …* for PNG and TIFF) |
| *Size* | width × height, 2–8192 px each; *View size* | the size of the 3D view in device pixels | *View size* sets it back to that |
| *Keep the view's aspect* | tick box | ticked | another aspect shows more or less at the sides |
| *Format* | *MP4 video (H.264)*, *PNG images, one per frame*, *Multi-page TIFF (RGB)* | MP4 | |
| *File* | name, *Browse…* | file + stack + `_360.mp4` | in the folder of the last 360° video, else the export folder; a name without a folder goes there too |

Buttons: *Preview* / *Stop preview*, *Render*, *Cancel*.

- PNG images and TIFF frames have no frame rate: there, *fps* is only the speed of the preview.
- Kept for the next time, when you click *Render*: axis, direction, frames, fps, format and folder.
  *Size* always starts at the size of the view, and *Keep the view's aspect* is always ticked.

## The turn

- It starts from the view as it is, with its contrast, lighting, shadows, crop box, background and overlays.
- It turns about the centre of the [crop box](crop-box.md) if one is on, so a cropped region stays in the
  picture; otherwise about the centre of the volume.
- The last frame is one step before the first, so the video loops without a jump.
- Every frame is full quality, with shadows computed for each frame.
- The view itself does not move while the video is written.

## Preview

- Plays the turn in the 3D view at the chosen fps, drawn as the view draws while you turn it
  (*While moving*, [Rendering](rendering.md#while-moving)). Frames it cannot draw in time are left out;
  the video has every frame.
- Below the fields: *Preview: 3.2 s of 12.0 s*, plus the frames drawn per second when the view cannot keep up.
- Another axis, direction or number of frames starts the turn again; another fps changes its speed.
  {kbd}`Enter` in a box applies the value; it does not start *Render*.
- At the end, and on *Stop preview*, *Render*, *Cancel* or {kbd}`Esc`, the view is back as it was.
- A dialog that covers the 3D view moves aside on the first preview.

## Output

| Format | File |
|---|---|
| *MP4 video (H.264)* | written by ffmpeg; sizes are rounded down to even numbers |
| *PNG images, one per frame* | `name_0000.png`, `name_0001.png`, …; PNG images of an earlier video with the same name are deleted first, after asking |
| *Multi-page TIFF (RGB)* | all frames in one file (BigTIFF above 3.5 GB) |

An MP4 or TIFF that exists already is replaced only after asking (*… exists. Replace it?*).

When done, the status bar says e.g. *360° video: 360 frames of 832 × 830 px written to … , 12.0 s at 30 fps
in … s*. A cancelled MP4 is deleted; cancelled PNG images and TIFF frames stay.

:::{note}
The 360° video needs a volume in the 3D view. Opening the dialog stops the playback of the time axis and pauses
a running animation preview. For turns about the stack's own axis, zooms, fades or several motions, write an
animation script ([Cookbook](../animation/cookbook.md)).
:::

**See also:** [Animation scripts](../animation/index.md) · [Crop box](crop-box.md) ·
[Lighting](lighting.md) · [Saving and export in 2D](../export/saving.md) · [The 3D view](index.md)
