# Metadata: Info and Settings tabs

Everything the file recorded about a stack: pixel size, z step, frame times, objective, the instrument settings.
The *Info* tab shows the essentials in sections; the *Settings* tab lists every setting, filters them and
compares two stacks side by side. Both work for `.msr`, TIFF, CZI, LIF, ND2, IMS and the other formats.

:::{figure} /info_tab.png
:alt: The Info tab of a two-channel heart z-stack with pixel size, field of view, z step, z scan, objective and the ImSpector display range, next to the composite image
:width: 100%

The *Info* tab lists what the file recorded about the stack: acquisition, geometry with the z scan and its
direction, objective and ImSpector's display range. Sections fold; {kbd}`Ctrl+C` copies selected rows.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Where | What you get |
|---|---|
| *Info* tab, stack selected | Sections *Acquisition*, *Geometry*, *Objective*, … of that stack |
| *Info* tab, file row selected | The file: path, size, format, number of stacks, warnings |
| *Settings* tab | Every setting of a stack or of the file, as a table you can filter |
| *Settings* tab, *Compare with* | Two stacks side by side, only the settings that differ |
| Tooltip of a stack in the file list | Channel ID, axes, shape, data type, pixel size |
| Tooltip of a file in the file list | Full path, and the reader's warnings |
| {kbd}`Ctrl+C` in a table | Copies the selected rows as tab-separated text |

## How to find the pixel size, z step and objective

1. Select the stack in the file list.
2. Click the *Info* tab.
3. Read *Geometry* (pixel size, field of view, z step, frame interval) and *Objective* (objective, NA, immersion).
4. To paste values into a lab notebook: select the rows (with {kbd}`Ctrl` or {kbd}`Shift` for several) and press
   {kbd}`Ctrl+C`. Each row is copied as `Property<Tab>Value`.

## The Info tab

Two columns, *Property* and *Value*. Rows without a value are left out, empty sections are hidden. Hover a value to
see it in full. Click the arrow of a section to fold it.

### A stack selected

| Section | Rows |
|---|---|
| *Acquisition* | *Source*, *Channel ID*, *Acquired*, *Instrument mode*, *Measurement mode*; for `.msr` *Workspace* (the stack's place in the file); for other formats *Image series* (`2 of 5  (name)`) and *Frames* when the file has no axis information |
| *Mosaic* | Fused `.msr` mosaics only: tiles, layout, … |
| *Geometry* | *Axes* (e.g. `38 Z × 1024 Y × 1024 X`), *Data type*, *Pixel size*, *Field of view*, *Frame interval* (ms and fps), *Duration*, *Z step*, *Z scan* (`.msr`: drive, from → to in µm, scanned downward or upward, planes), *Calibration* (after a change by hand), *Dimension labels*, *Dimension lengths*, *Units* |
| *Objective* | *Objective*, *NA*, *Immersion* |
| *Acquisition settings* | Other formats (CZI, LIF, ND2, IMS, …): every metadata entry of the stack not shown above, e.g. microscope, pinhole, wavelengths |
| *ImSpector display* | `.msr`: the *Display range* set in ImSpector (the [*ImSpector* button](contrast.md#auto-imspector-full) applies it) and the zoom |
| *PCO camera* | `.msr` camera stacks with a time stamp: camera clock of the first frame, image counter |
| *User* | First and last name, e-mail, institution, group, description, rating, when recorded |
| *File* | Path, where the pixel data lie and their size, how many settings the stack has |

- *Pixel size* says `not in the file (Tools ▸ Calibration)` (for `.msr`: `not in the file`) when the file has none:
  set it in [Calibration](../formats/calibration.md).
- After a calibration change by hand, the *Calibration* row shows the recorded values.
- *Z scan* tells the direction of an ImSpector z scan; see [ImSpector .msr files](../formats/msr.md).

### A file selected

Click the file row (bold) in the file list. The centre shows the overview of all stacks, and the *Info* tab the
file:

- **`.msr`**: section *File* (*Path*, *Size*, *Compression*, *Format version*, *Software*, *Data stacks*, *Mosaics*,
  *Display views*, *Global settings*), one section per *Workspace*, *Stacks* (one row per stack) and *Warnings*.
- **TIFF and other formats**: section *File* (*Path*, *Size*, *Format*, *Software*, *Image series*, *Pages* for TIFF,
  *Stacks*, *Metadata*, and the number of metadata entries), *Stacks* and *Warnings*.

The *Metadata* row says where the values came from, e.g. `OME-XML`, `ImageJ`, `LSM metadata (CZ_LSMINFO)`,
`TIFF tags only`, or notes such as `no axis information: pages taken as Z slices`.

### Other formats

:::{figure} /formats_overview.png
:alt: Nine formats open at once, the three channels of an Imaris time series merged by Composite, and the Info tab with channel, acquisition time, pixel size, frame times, objective, microscope and wavelengths
:width: 100%

The *Info* tab of an Imaris `.ims` time series: frame interval and duration under *Geometry*, objective and NA,
and under *Acquisition settings* the microscope, pinhole, refractive index and wavelengths. Nine formats are open in
the list on the left. The other files in the list: [Data credits](../about.md#public-data-of-others).
<span class="credit">Data: Dave Mason, OME sample images (https://downloads.openmicroscopy.org/images/Imaris-IMS/davemason/), CC BY 4.0</span>
:::

Every channel of every image series is a stack of its own. Pixel size, z step, frame interval or frame times,
channel names and wavelengths come from each format's own metadata, converted to µm and s. What has no row of its
own goes to *Acquisition settings*; the full metadata of the series is in the *Settings* tab. See
[Other formats](../formats/other.md).

## The Settings tab

:::{figure} /settings_compare.png
:alt: The Settings tab comparing a z-stack with a single image of the same file, filtered for z-Stepper, six settings with their differing values side by side
:width: 100%

*Compare with* shows only the settings that differ between two stacks, both values side by side; the filter keeps
the settings whose name, value or description contain the typed word. Here the z-stack (S4) and a single image (S1)
of the same file differ in their z-Stepper settings.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

| Control | What it does |
|---|---|
| *Show* | Which settings: the selected stack first, then the other stacks; for `.msr` also *Global settings (file)* and *Workspace '…' (property set)*; for TIFF and other formats *File metadata* |
| *Compare with* | `— none —` (default), or a second source to compare with |
| *only differences* | On by default: only the settings whose values differ |
| Filter field | Keeps the rows whose setting, value or description contain the text (not case-sensitive) |
| Table | *Setting*, *Value*, *Description* (for `.msr` files ImSpector's label of the setting); sorted by name, click a header to sort |
| Line below | `47 differing settings, 6 match the filter   ·   Ctrl+C copies selected rows` |

### How to compare two stacks

1. Select stack A in the file list (or pick it in *Show*).
2. In *Compare with*, pick stack B.
3. Keep *only differences* ticked.
4. Optionally type a word in the filter, e.g. a device name such as `z-Stepper`, or `Laser`.
5. Differing values are orange; a setting that one of them lacks shows `—`.

The comparison stays when you select another stack, as long as a source of that name exists. Use it to check that
two acquisitions ran with the same laser power, gain or scan settings.

## Tooltips in the file list

- **File row**: the full path. A warning icon next to the file means the reader recorded warnings; the tooltip
  lists them.
- **Stack row**: `<channel ID>  (<source>)`, `axes ZYX, 38 × 1024 × 1024, uint16`, the pixel size in µm/px, and
  `calibration set by hand (recorded: …)` after a change in [Calibration](../formats/calibration.md).
- **Overview** (file row selected): a click on a thumbnail opens that stack; its tooltip names the channel ID and the
  instrument and measurement mode.

**See also:** [Calibration](../formats/calibration.md) · [ImSpector .msr files](../formats/msr.md) ·
[TIFF files](../formats/tiff.md) · [Other formats](../formats/other.md) · [First steps](../getting-started/first-steps.md)
