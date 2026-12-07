# The animation editor

The animation window is a small code editor made for 3D animation scripts: it offers what may come next while you
type, underlines mistakes at once, plays the script in the 3D view and renders it as a movie. Open it with
**View ▸ 3D animation…** or *Animate…* in the 3D tab.

:::{figure} /animation_autoinsert.png
:alt: The animation editor: with Auto-insert off (the default) the completion list opens while a word is typed and Enter, Tab or a click inserts the selected offer; with Auto-insert on, typing F gives "From frame <frame>"

Top: *Auto-insert* off (the default). The list opens while you type a word; {kbd}`Enter`, {kbd}`Tab` or a click
inserts the selected offer. Bottom: *Auto-insert* on, as in 3Dscript. Typing {kbd}`F` on a new line gives
`From frame <frame>` with `<frame>` selected: type the number over it.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| *Preview* / *Pause* ({kbd}`Ctrl+R`) | Plays the script in the main window's 3D view at full quality; again: pause. |
| *Stop* | Ends the preview; the 3D view gets its own settings back (unless *Keep last frame*). |
| *Frame* slider, number box, `/ N` | Shows any frame in the 3D view; `N` is the last frame. |
| *Keep last frame* | After a preview or rendering, the 3D view stays as in the last frame. |
| *Key frame* ({kbd}`Ctrl+Shift+K`) | Adds the current 3D view to the script ([Key frames](keyframes.md)). |
| *Render video…* ({kbd}`Ctrl+Shift+R`) | Writes MP4, numbered PNG images or a multi-page TIFF ([below](#render-video)). |
| *Auto-insert* | Completion as in 3Dscript (on) or as in VS Code (off, the default). |
| Menus | *File*, *Edit*, *Run*, *Record*, *Examples*, *Help*. |
| Message line (under the editor) | The length of the movie, or the first problem: "In line 2: Expected 'degrees'". |
| Status bar (bottom) | The result of the last action ("Frame 30 (Stop returns to the interactive view)"). |

## Autocompletion

The editor offers what may come next at the caret: keywords, properties, values, transitions, channel numbers and
your macros, each with a short help.

### How to complete a line

1. Type the first letters of a word. After a moment the list opens with the offers that fit.
2. Choose with {kbd}`Up` / {kbd}`Down` (or {kbd}`Page Up` / {kbd}`Page Down`).
3. Press {kbd}`Enter` or {kbd}`Tab`, or click the offer, to insert it.
4. A template such as `rotate by <degrees> degrees horizontally` comes with its first `<…>` field selected: type over
   it, then {kbd}`Tab` to the next field.
5. To see what can follow after a blank, press {kbd}`Ctrl+Space` (or {kbd}`Ctrl+K`).

| Key | Action |
|---|---|
| {kbd}`Ctrl+Space`, {kbd}`Ctrl+K` | Open the list at the caret (**Edit ▸ Complete**) |
| {kbd}`Up`, {kbd}`Down`, {kbd}`Page Up`, {kbd}`Page Down` | Choose an offer |
| {kbd}`Enter`, {kbd}`Tab`, click | Insert the chosen offer |
| {kbd}`Esc` | Close the list |
| {kbd}`Tab`, {kbd}`Shift+Tab` | Select the next / previous `<…>` field of the caret's line; after the last field of a template, jump to its end |

What the list shows:

- Under the list: the help of the selected offer, e.g. "Starts and ends slowly." for `ease-in-out`.
- At a value (after `to`, e.g. `change channel 1 max intensity to `): the value field `<max>` with "Now:" (the
  value in the 3D view now) and "Range:" (e.g. the channel's data minimum and maximum, or 0 … 255 for colours).
  Press {kbd}`Ctrl+Space` after the blank to see it.
- After `change channel `: the channel numbers, each with the channel's name.
- Your macros: the functions of the script's `script` blocks that take one parameter.

### Auto-insert off (default): keys as in VS Code

- The list opens while you type a word, and closes when the word ends.
- {kbd}`Enter` after a blank, or after a word you typed in full, is a line break.
- Nothing is inserted unless you press {kbd}`Enter` or {kbd}`Tab` or click an offer.
- An offer that only repeats the typed word is preselected, so {kbd}`Enter` stays a line break: typing `ease` does
  not turn into `ease-in-out`.
- After a blank the list stays open only while a keyword of several words goes on (`max` → `max intensity`).
- Moving the caret ({kbd}`Left`, {kbd}`Right`, {kbd}`Home`, {kbd}`End`), a click in the text, scrolling or leaving
  the editor closes the list.
- An italic hint line in the list says "Enter, Tab or a click inserts · Esc closes".

### Auto-insert on: as in 3Dscript

Switch it on with the *Auto-insert* button or **Edit ▸ Auto-insert**; the choice is kept.

- The list also opens after a blank or {kbd}`Enter`.
- A single fitting offer is inserted at once, and the next one follows: typing `F` gives `From frame <frame>`.
- {kbd}`Enter` inserts only an offer you chose with the arrow keys, from a {kbd}`Ctrl+K` list, or partly typed.

## Errors and the message line

The script is checked on every key press.

- **Underline:** a wavy red line under an error, an orange one under a warning (e.g. "Ignored text: ',5'").
- **Gutter:** the line number turns red (error) or orange (warning) with a dot; hover over it to list the line's
  problems.
- **Message line** (under the editor):
  - the error of the caret's line, else the first error, plus "(and N more)";
  - else a problem of a macro found while playing;
  - else a warning;
  - else the length of the movie: "131 frames (0 – 130), 5.2 s at 25 fps." (at the frame rate of *Render video…*).
- **Click the message line** to select the faulty text in the editor.
- **Hover** over a word for its help: a keyword ("Starts and ends slowly."), a colour name (`(255, 0, 0)`), a macro
  ("Macro zoomf(t), line 5").

Channel numbers are checked against the stack in the 3D view: `change channel 3 …` on a two-channel stack gives
"Channel 3 does not exist (channels 1..2)". The usual mistakes and their messages:
[Common mistakes](language.md#common-mistakes).

## Editing helpers

| Key | Action |
|---|---|
| {kbd}`Enter` after a `…:` header or a `- …` line | The new line starts with `- ` |
| {kbd}`Enter` on an empty `- ` line | Removes the `- ` |
| {kbd}`Enter` on a line that uses an undefined macro | Appends `script` / `function name(t) {` / `return 0;` / `}` at the end of the script ([Macros](macros.md)) |
| {kbd}`Enter` inside a `script` block | Keeps the indentation (one more after `{`) |
| {kbd}`Shift+Enter` | A plain line break, without any of the above |
| {kbd}`Ctrl+/` | **Edit ▸ Comment / uncomment lines**: adds `// ` to the selected lines, or removes it if all are comments |
| {kbd}`Ctrl+Z` | Undo (redo: {kbd}`Ctrl+Y` on Windows, {kbd}`Cmd+Shift+Z` on macOS) |

Syntax colours: keywords blue, numbers orange, named values (`white`, `on`, `maximum intensity` …) green,
transitions violet, macro names yellow, comments grey and italic; a `script` block has a background of its own.
The colours follow the dark or light theme.

## Examples

**Examples** replaces the script with one of 3Dscript's examples (the old script stays one {kbd}`Ctrl+Z` away;
unsaved changes are offered to be saved first).

| Menu entry | What it does |
|---|---|
| *Full rotation (README)* | One turn horizontally over frames 0–200. |
| *Rotation with ease-in (wiki)* | One turn over 0–100, starting slowly. |
| *Rotate and fade out channel 1 (manual)* | One turn while channel 1 fades out, 0–180. |
| *Rotation around two axes, scroll-through (gallery 1)* | Turns about two axes while the front clipping moves through the stack. |
| *Time-lapse with rotation and zoom (gallery 2)* | Plays the time points while turning and zooming (needs a stack with time points). |
| *Pivoting and channel switching with a macro (gallery 3)* | A macro pivots the view back and forth; channels 1–3 are shown in turn (needs 3 channels). |
| *Zoom-in and scroll-through at two positions (gallery 4)* | Zooms to two positions and sweeps the front clipping at each. |
| *Dynamic zoom with a macro, rotating scroll-through (gallery 5, wiki)* | A macro zooms; the bounding box shrinks in z while the view turns. |
| *Rotation with macros for zoom and translation (gallery, BigDataViewer)* | One turn with macros for zoom and sideways shift (two `script` blocks), then shifts in depth, which this orthographic view does not show. |
| *Starting orientation, then a rotation (wiki)* | A start view, then a turn about the screen axis. |
| *Rotation about the object's own axis (wiki)* | The same lines, the turn first: the object turns about its own axis. |

:::{note}
The gallery examples were written for 3Dscript's sample data: positions, clipping depths and channel numbers may not
fit your stack. Adjust the numbers (the "Range:" of the completion list helps).
:::

## Record

**Record** writes the 3D view's current state as script lines. *Transformation*, *Contrast* and *Cropping* insert
them below the caret's line (on it, if it is empty) as an `At frame X:` block with `X` selected: type the frame
number over it (until then the line is an error). *Key frame* appends at the end of the script. Each block starts
with a comment, e.g. `// Record contrast`.

| Entry | Writes |
|---|---|
| *Transformation* | The 3D tab's view: `reset transformation`, three rotations, `zoom by a factor of …`, `translate by (…)`, with one decimal; parts that are zero are left out |
| *Key frame* ({kbd}`Ctrl+Shift+K`) | The next key frame, at the end of the script ([Key frames](keyframes.md)) |
| *Contrast* | Per channel `intensity`, `alpha`, `color`, `lookup table`, `light`, `lighting`, `weight`; then `rendering algorithm` and `background color`. A channel with a LUT gets the LUT's brightest colour as `color`. |
| *Cropping* | `bounding box x`, `y`, `z` (voxels of the original data) and `front/back clipping` for all channels (the values of channel 1; no clipping is ± half the stack's diagonal) |

Use it to start a movie from the view you set up in the 3D tab, or to make a contrast or crop setting part of the
movie.

## Help (F1)

**Help ▸ Language reference** ({kbd}`F1`; macOS: {kbd}`Cmd+?`) opens "3D animation: language reference" in a
window of its own, which can stay open beside the editor: actions, transitions, every channel and global property
with its value form and help, macros, the keys, and how the language maps to this viewer. The full tables are also
on [Command reference](reference.md).

## Script files

| Menu entry | Key |
|---|---|
| **File ▸ New** | {kbd}`Ctrl+N` |
| **File ▸ Open script…** | {kbd}`Ctrl+O` |
| **File ▸ Save script** | {kbd}`Ctrl+S` |
| **File ▸ Save script as…** | {kbd}`Ctrl+Shift+S` |
| **File ▸ Render video…** | {kbd}`Ctrl+Shift+R` |
| **File ▸ Save frame as PNG…** | — |
| **File ▸ Close** | {kbd}`Ctrl+W` |

- Scripts are plain text files (`*.txt`, UTF-8); `.txt` is added when you give no extension.
- *Open script…* and *Save script as…* start in the last script folder, else in the viewer's export folder.
- The window title shows the file name, with `*` while there are unsaved changes.
- *New*, *Open script…* and *Examples* ask first if the script has unsaved changes.
- *New* and *Examples* can be undone ({kbd}`Ctrl+Z` brings the old script back); *Open script…* cannot.
- The script text is kept when you close the window and comes back next time; closing does not ask.
- The window's size and position, *Keep last frame* and *Auto-insert* are kept as well.

## Preview, Stop and Keep last frame

| Action | What happens |
|---|---|
| *Preview* ({kbd}`Ctrl+R`) | Plays from the slider's frame (from 0 if the slider is at the end), each frame at full quality, no faster than the frame rate of *Render video…* (25 fps by default). |
| {kbd}`Ctrl+R` again | Pauses. |
| End of the movie | The last frame is held for 0.6 s, then the preview stops. |
| *Frame* slider or number box | Shows that frame: "Frame t (Stop returns to the interactive view)". |
| Editing while paused or scrubbed | The 3D view shows the slider's frame again 300 ms after you stop typing. |
| *Stop* | The 3D view gets back its camera, contrast, colours, channels, settings and time point. |
| *Keep last frame* ticked | After *Stop*, the end of the preview, a rendering or closing the window, the 3D view keeps the last frame shown (the time point still returns to the one chosen in the viewer). |

- While a script plays, the 3D tab follows its values.
- The light direction, the shadows and the crop box of the 3D tab are not part of the script: change them during a
  preview and they stay.
- The preview stops by itself, and the 3D view gets its settings back, when the main window shows another stack,
  switches 3D off, or changes the resolution or the Z scale.
- Frames are made for the output size of *Render video…*; the preview shows that frame fitted into the 3D view, so
  you see what the video will show.
- Only opening the window switches 3D on (for a z-stack); later the window never does. Without a volume in the 3D
  view, *Preview*, the slider, *Render video…* and *Record* refuse; the message line says why, in red, until the
  3D view is back:
  - "The 3D view shows no volume: show a z-stack in 3D first."
  - "The 3D view is switched off in the main window: switch it on (View ▸ 3D view) to preview, render or record
    the animation."

:::{tip}
Want to keep the look of frame 80 for a still picture? Drag the slider to 80, tick *Keep last frame*, click *Stop*.
Or use **File ▸ Save frame as PNG…**, which saves the slider's frame at the output size, at full quality
(`frame_0080.png`).
:::

## Render video…

:::{figure} /animation_render_dialog.png
:alt: The Render animation dialog with format, file, size, frame rate and frame range of the video.

*Render video…* ({kbd}`Ctrl+Shift+R`) asks for the format (MP4, numbered PNG images or a multi-page TIFF), the file,
the size (the 3D view's size by default), the frame rate and the frame range. Every frame is rendered at full
quality, off screen.
:::

### How to render a movie

1. Fix all errors (the message line shows the length of the movie, no red text).
2. Click *Render video…* ({kbd}`Ctrl+Shift+R`).
3. Choose *Format*, *File*, *Size*, *Frame rate* and *Frames*.
4. Click *Render*. A progress window shows the latest frame and "Frame t (k of n), x.x frames/s"; *Cancel* (or
   {kbd}`Esc`) stops it.
5. The status bar says where the file went, e.g. "131 frames of 836 × 810 px written to …".

| Field | Choices | Default | Notes |
|---|---|---|---|
| *Format* | *MP4 video (H.264)*, *PNG images, one per frame*, *Multi-page TIFF (RGB)* | the last one, else MP4 | Changing it swaps the file extension. |
| *File* | path, *Browse…* | `animation.mp4` (or the script's file name) in the last render folder, else the viewer's export folder | A name without a folder goes into that folder; a missing extension is added. |
| *Size* | width × height in px, *View size* | the 3D view's size, or the size you chose last time | 16 – 16384 px. MP4 rounds odd sizes down to even ("(MP4 needs even sizes)"). |
| *Frame rate* | fps, 2 decimals | the last one, else 25 | 1 – 240 fps; MP4 only. Also sets the preview's speed limit and the seconds in the message line. |
| *Frames* | first *to* last | 0 to the last frame | Render a part of the movie. |
| summary | | | e.g. "131 frames of 836 × 810 px, 5.24 s at 25 fps. Every frame is rendered at full quality, off screen." |

| Format | What you get |
|---|---|
| MP4 | One H.264 video (libx264, CRF 16). Needs ffmpeg: the apps include it; from Python install `imageio-ffmpeg`. |
| PNG | One file per frame, numbered by the script's frame: `animation_0000.png`, `animation_0001.png` … (at least 4 digits). |
| TIFF | One multi-page 8-bit RGB TIFF (BigTIFF above 3.5 GB). |

- Every frame is rendered off screen at the chosen size, at full quality (sampling at least *Normal*), with the
  lighting, shadows and crop box of the 3D tab. No stripes of a moving view.
- After the rendering: with *Keep last frame* ticked the 3D view keeps the last frame; if a preview was open, it
  returns to the slider's frame; else your own view comes back.
- *Cancel* deletes an unfinished MP4; PNG images and TIFF pages written so far stay.
- A file name typed into *File* is overwritten without asking; older PNG frames of the same name are not deleted.
- While a video renders, the script cannot be edited and the window cannot be closed.
- A time point that cannot be loaded stops the rendering, so that no frame shows another time point in its place.

:::{warning}
"ffmpeg was not found." means MP4 cannot be written in this Python environment. Install `imageio-ffmpeg`
(`conda install imageio-ffmpeg`) or put ffmpeg on PATH, or render PNG images or a TIFF.
:::

## Menus

| Menu | Entries |
|---|---|
| *File* | *New*, *Open script…*, *Save script*, *Save script as…*, *Render video…*, *Save frame as PNG…*, *Close* |
| *Edit* | *Undo*, *Redo*, *Cut*, *Copy*, *Paste*, *Select all*, *Complete*, *Auto-insert*, *Comment / uncomment lines* |
| *Run* | *Preview* (*Pause* while playing), *Stop*, *Render video…*, *Keep last frame* |
| *Record* | *Transformation*, *Key frame*, *Contrast*, *Cropping* |
| *Examples* | the 11 example scripts ([above](#examples)) |
| *Help* | *Language reference* |

## All keys

| Key | Action |
|---|---|
| {kbd}`Ctrl+R` | Preview / pause |
| {kbd}`Ctrl+Shift+R` | Render video… |
| {kbd}`Ctrl+Shift+K` | Key frame (also in the main window while this window is open) |
| {kbd}`Ctrl+K`, {kbd}`Ctrl+Space` | Complete |
| {kbd}`Tab`, {kbd}`Shift+Tab` | Insert the chosen offer / next and previous `<…>` field |
| {kbd}`Ctrl+/` | Comment / uncomment lines |
| {kbd}`Shift+Enter` | Plain line break |
| {kbd}`F1` | Help ▸ Language reference |
| {kbd}`Ctrl+N`, {kbd}`Ctrl+O`, {kbd}`Ctrl+S`, {kbd}`Ctrl+Shift+S` | New, Open script…, Save script, Save script as… |
| {kbd}`Ctrl+W` | Close the window |

On macOS, Cmd (⌘) replaces Ctrl in these shortcuts.

**See also:** [Key frames](keyframes.md) · [How a script works](language.md) · [Command reference](reference.md) ·
[Macros](macros.md) · [Cookbook](cookbook.md) · [Video export of 2D stacks](../export/saving.md#export-video-mp4)
