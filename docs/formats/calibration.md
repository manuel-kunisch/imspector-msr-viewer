# Calibration

**Tools ▸ Calibration…** sets the pixel size, z step and frame interval of a stack: what a TIFF or another file
lacks, or, for an ImSpector `.msr` file, an override of values known to be wrong. Scale bars, 3D proportions,
measurements and exports then use your values. The file on disk is never changed.

:::{figure} /calibration_dialog.png
:alt: The Calibration dialog with the unnamed ImSpector axis 'Python Ax' declared as Z slices and a z step of 1 µm, applied to both channels of the scan
:width: 380px

An axis ImSpector did not name (Q, here *Python Ax* of a script-driven z scan) declared *Z slices*: its z step
(1 µm) follows from the recorded length. *Apply to* gives the values to both channels of the scan. The override
lasts until the file is closed; the `.msr` file is not changed.
:::

## At a glance

| Row | What it does | Shown for |
|---|---|---|
| orange text | *This overrides the calibration ImSpector recorded in the .msr file. …* | `.msr` stacks |
| *Pixel size* | x and y pixel size in µm; 0 shows *unknown* | every stack |
| *'Python Ax' (36) is* | the unnamed axis (its label and planes): *unknown (Q)*, *Z slices* or *time points* | `.msr` stacks with a Q axis |
| *Frames are* | *Z slices* or *time points* | TIFF pages without axis information |
| *Z step* | distance between planes, µm | stacks with Z, or an axis declared Z here |
| *Frame interval* | time between frames, s | stacks with T, or an axis declared T here |
| *Apply to all N stacks of this file* (or *… of this image series*) | the channels that get the values; ticked at first | TIFF and other formats with several stacks |
| *Apply to* | *this stack*, *the N channels of this scan*, *the N tiles of this mosaic*, *all N stacks of this file* | `.msr`, when there is a choice |
| grey note | how long the values hold and what saved files get | every stack |
| *Restore recorded* | back to what ImSpector recorded | `.msr` stacks |

Open it with **Tools ▸ Calibration…**, *Calibration…* in the right-click menu of a stack in the file list, or the
orange link *set Z or T…* next to a Q slider. It is greyed out for a fused mosaic and while an export runs.

## How to

### Fill in what a file lacks

For TIFF, CZI, LIF, ND2 … files without a pixel size, z step or frame interval.

1. Select the stack. Without a pixel size, the Info tab says *not in the file (Tools ▸ Calibration)*.
2. Open **Tools ▸ Calibration…**.
3. Type the values you know. Rows you leave as they are keep their values.
4. Keep *Apply to all N stacks …* ticked to give every channel of the series the same values.
5. Click *OK*. The view keeps its frame and zoom; scale bar, slider times and Info tab follow.

### Turn TIFF pages into time points

A plain multi-page TIFF is taken as a z-stack. For a timelapse:

1. Select the stack and open **Tools ▸ Calibration…**.
2. Set *Frames are* to *time points*. The *Z step* row becomes *Frame interval*.
3. Type the frame interval in s (and the pixel size), then *OK*.

The T slider, playback and video in real time now use the interval.
See [TIFF files](tiff.md#pages-without-axis-information).

### Declare a Q axis

For `.msr` stacks only. ImSpector sometimes records an axis without saying what it is, e.g. *Python Ax* of a z
scan a script drove; the viewer shows it as Q, without 3D view, z projections or z step.

1. Click the orange link *set Z or T…* next to the Q slider, or open **Tools ▸ Calibration…**.
2. In *'Python Ax' (36) is*, choose *Z slices* (or *time points*). The *Z step* row appears, filled in from the
   recorded length.
3. Keep *Apply to: the N channels of this scan*, so that a 3D composite stays consistent.
4. Click *OK*, then *OK* in the warning.

Q becomes Z: the 3D view, projections and z exports work as for any z-stack.

### Override a wrong .msr value

Only when you know the recorded value is wrong.

1. Select the stack and open **Tools ▸ Calibration…**. Read the orange text.
2. Change only the value that is wrong. Values left as shown stay as recorded.
3. Choose who gets it under *Apply to*.
4. Click *OK*. A warning lists the changes and the stacks; click *OK* to apply (*Cancel* is the default).

### Restore the recorded values

- Click *Restore recorded*: the stacks chosen under *Apply to* that were set by hand get ImSpector's values back,
  at once, without a question.
- Or type the recorded value back: when nothing differs from the recording any more, the override ends.

## Apply to (.msr)

| Choice | Stacks | Offered |
|---|---|---|
| *this stack* | the selected one | always |
| *the N channels of this scan* | same axes and size, same recorded calibration and time, same tile | with several channels; the default then |
| *the N tiles of this mosaic* | every tile of the mosaic this stack belongs to | for a tile |
| *all N stacks of this file* | every stack | when the file has more stacks than channels |

- A pixel size goes to every stack of the choice; a z step only to stacks with Z (or a Q declared Z); a frame
  interval only to stacks with T; the Q declaration only to stacks with an unnamed axis.
- The channels of one scan share their calibration: a 3D composite uses the calibration of its first channel.

## The warning

Before an `.msr` override, a box asks *Override the calibration ImSpector recorded for N stacks?* and lists:

- the changes, e.g. *pixel size 0.05 µm*, *z step 2 µm*, *frame interval 0.5 s*, *axis 'Python Ax' as Z slices*
  (a value typed back is marked *(as recorded)*);
- the stacks (up to 8 names);
- for one stack of several channels: *The other K channels of this scan keep their values; a 3D composite uses
  the calibration of its first channel.*;
- *Only do this when the recorded values are known to be wrong. The .msr file is not changed; Tools ▸
  Calibration ▸ Restore recorded undoes it.*

No warning when you only type recorded values back, and none for TIFF and other formats.

## The rules

### Only changed values count

- A row left as the dialog shows it keeps the stack's value, also in the other stacks of the choice.
- 0 makes a value *unknown*.
- `.msr`: a value typed back as the box shows the recorded one is taken as exactly the recorded value.

### Q axis to Z slices or time points

| Declared | Step from the recorded length (no unit in the file) |
|---|---|
| *Z slices* | length ÷ (planes − 1), in µm: from the first plane to the last, as for any ImSpector z axis |
| *time points* | length ÷ frames, in s |

- Example: a recorded length of 35 over 36 planes gives a 1 µm z step.
- A z step typed in the dialog replaces the one from the length.
- Only the first unnamed axis can be declared, and only as a letter the stack does not have yet (the others are
  greyed out). *unknown (Q)* undoes it.
- TIFF and other formats: their pages are set with *Frames are*, not with this row.

### Frame interval and per-frame times

| Stack | *Frame interval* |
|---|---|
| `.msr` with per-frame times | shows their median; a new value **replaces** the per-frame times with a constant interval |
| TIFF / other format with per-frame times | greyed out (*from the per-frame times in the file*) |
| without per-frame times | type the interval |

After the replacement, playback and video in real time use the constant interval, and **File ▸ Export frame
times as text…** is greyed out. Typing the median back keeps the recorded times.

## What changes

- **The view** is drawn again with the same frame, zoom and scroll position.
- **Scale bar, slider times, Info tab, PSF tab, 3D view and open line-scan windows** use the new values.
- **File list tooltip** of an `.msr` stack: *calibration set by hand (recorded: …)*.
- **Info tab**, *Geometry*: *Calibration: set by hand (Tools ▸ Calibration); recorded: …*.
- **The dialog** shows *Set by hand. Recorded: pixel size 0.1 µm, z step 2 µm.* the next time.

## What saved files get

| Export | Gets |
|---|---|
| **File ▸ Save current stack as…**, *Save composite* | the new values: OME `PhysicalSizeX` / `Y` / `Z` and `TimeIncrement`, or ImageJ's resolution, `spacing` and `finterval` |
| the same, from an `.msr` | also the note `stack\|calibration`: *set by the user, not as recorded; recorded lengths: …* |
| **Export all stacks** (`.msr`) | the TIFFs as above; `metadata.json` marks the stack with a `calibration` block (who set it, the recorded lengths and units) |
| PNG, Copy view, video | the scale bar and stamps in the new units |

- The values hold until the file is closed; nothing is kept between sessions.
- For TIFF and other formats the grey note says: *Used until the file is closed, not written into it.
  File ▸ Save current stack (OME-TIFF) keeps it.*

## Mosaics

- **A fused mosaic** cannot be calibrated (greyed out): it keeps the values its tiles recorded, also when a tile
  was set by hand.
- **A tile**: *Apply to* offers *the N tiles of this mosaic*; the note says *The mosaic '…' made from this stack
  keeps the recorded values.*

## Messages

| Message | Meaning |
|---|---|
| *Not changed:* + stack: reason | the values could not be applied to these stacks |
| *the stack has a Z axis already* | an `.msr` axis cannot be declared Z when the stack has Z |
| *the stack already has a T axis* | TIFF pages cannot become time points when the stack has T |

**See also:** [ImSpector .msr files](msr.md) · [TIFF files](tiff.md) · [Other formats](other.md) ·
[Save and export](../export/saving.md) · [Metadata: Info and Settings tabs](../viewing/metadata.md) ·
[Navigate](../viewing/navigate.md#the-q-axis-of-an-msr-file)
