# Key frames

Animate from view to view without typing a single number: turn the 3D view to a position, click *Key frame*, turn
it to the next position, click again. The animation window writes the script lines for you, and you can edit them
like any other script.

:::{figure} /animation_keyframes.png
:alt: Three views of the heart z-stack recorded as key frames, and the script Key frame wrote for them

Three views of the heart z-stack (Composite), *Key frame* clicked after each. The first view becomes the view at
frame 0; each further click adds a motion to the view now, over 100 frames. The end frame of the last motion is
selected: type another number to make it faster or slower.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| *Key frame* (toolbar), **Record ▸ Key frame**, {kbd}`Ctrl+Shift+K` | Records the main window's 3D view as the next key frame. |
| First click (script that does not move the view yet) | Writes this view as the view at frame 0. |
| Each further click | Adds a motion from the view the script ends with to the view now, over the next 100 frames. |
| The selected end frame | Type another number to make the motion faster or slower. |
| {kbd}`Ctrl+Shift+K` in the main window | Works there too, while the animation window is open; the animation window then comes to the front with the caret in the editor. |

## How to record key frames

:::{figure} /animation_keyframe_steps.png
:alt: How to record key frames: turn the 3D view in the main window, click Key frame in the animation window, type another end frame for another speed, then Preview

The four steps, numbered in the main window (top) and in the animation window after the second click (bottom).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

First open **View ▸ 3D animation…** and start an empty script with **File ▸ New** ({kbd}`Ctrl+N`). Then:

1. Turn the 3D view in the main window to a position: drag to rotate, {kbd}`Shift`+drag to move, wheel to zoom.
2. Click *Key frame* in the animation window (or press {kbd}`Ctrl+Shift+K`).
   - First click: the block "the view at the start". Status bar: "Start view recorded at frame 0. Turn the 3D view
     to the next position and click Key frame again."
   - Each further click: a motion over the next 100 frames. Status bar, e.g.: "Motion recorded, frames 0 – 100
     (type another end frame to change its speed). Next: turn the 3D view, click Key frame."
3. The motion's end frame is selected: type another number over it to make the motion faster or slower.
4. Repeat 1 and 2 for each further position, then press *Preview* ({kbd}`Ctrl+R`).

:::{figure} /3d_rotate.gif
:alt: Animation of the 3D view: dragging turns the heart volume, Shift-dragging moves it, the wheel zooms, F fits it and R returns to the start view.
:width: 420px

Step 1 in the main window: drag to rotate, {kbd}`Shift`+drag to move, turn the wheel to zoom about the pointer.
{kbd}`F` fits the volume to the view without changing the rotation; {kbd}`R` (or {kbd}`Home`) returns to the oblique start view (the *3D* preset).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

:::{important}
Start with **File ▸ New**. The window keeps your last script, and at its very first start it holds an example line
that already turns the view: then the first click adds a motion instead of the view at frame 0.
:::

## The lines Key frame writes

This is the script of the picture above: three clicks, three blocks.

```3dscript
// Key frame: the view at the start
At frame 0:
- reset transformation
- rotate by -117.5 degrees vertically
- rotate by 21.47 degrees around (0, 0, 1)
- rotate by -13.12 degrees horizontally
- zoom by a factor of 1.0936

// Key frame: motion to the next view
From frame 0 to frame 100:
- rotate by 115 degrees around (0.2414, 0.9656, 0.0966)
- zoom by a factor of 1.6
- translate by (30.578, -15.289, 0)

// Key frame: motion to the next view
At frame 100 translate by (-30.578, 15.289, 0)
From frame 100 to frame 200:
- rotate by 108.56 degrees around (0.6442, -0.7546, -0.1245)
- zoom by a factor of 0.68751
- translate by (-30.578, 15.289, 0)
At frame 100 translate by (30.578, -15.289, 0)
```

| Block | What it means |
|---|---|
| `At frame 0:` with `- reset transformation` | The view at the start: three turns, a zoom and a shift that rebuild the 3D tab's view. Parts that are zero are left out. |
| `From frame F to frame F+100:` | One smooth motion: a single turn about a fixed axis, by the smaller angle (at most 180°), while zoom and position change evenly. `horizontally` / `vertically` when the axis is a screen axis, else `around (x, y, z)`. |
| `At frame F translate by …` before and after | Only when the view was moved sideways at the start of the motion: they take that shift out for the turn and put it back afterwards, so the volume turns where it is on the screen instead of swinging round. |

- Numbers: degrees with 2 decimals, axes with 4, zoom with at least 4, shifts with 3.
- Translations are in µm, along the screen axes; see [Units](language.md#units).

## Speed

- A motion lasts 100 frames: 4 s at 25 fps, the default frame rate of *Render video…*.
- Type another end frame over the selected one: `50` makes the motion twice as fast, `200` half as fast.
- The next key frame starts where the script now ends.
- To pause between two motions, raise both frames of the next motion's header: after a motion that ends at frame
  100, `From frame 130 to frame 230:` holds the view for 30 frames. Its `At frame 100 translate …` lines can stay.

## Ease-in-out

A motion runs at constant speed. For a gentle start and stop, add a transition to **each** `-` line of the motion:

```3dscript
From frame 0 to frame 100:
- rotate by 115 degrees around (0.2414, 0.9656, 0.0966) ease-in-out
- zoom by a factor of 1.6 ease-in-out
- translate by (30.578, -15.289, 0) ease-in-out
```

:::{warning}
Do not put the transition on the header line (`From frame 0 to frame 100 ease-in-out:`). The header text is placed
in front of each `-` line, so the transition would come before the action, and every `-` line shows the error
"Expected 'rotate by', 'translate', 'zoom by a factor of', 'reset transformation' or 'change'".
:::

All transitions and their speed curves: [Transitions](language.md#transitions).

## Extend your own scripts

- *Key frame* always continues from the view at the script's last frame. So you can type a start yourself and add
  key frames after it, or add key frames to an example.
- The script's last frame counts, whatever line ends there: after `From frame 0 to frame 150 change …` the next
  motion starts at frame 150.
- Only lines that move the view (`rotate`, `zoom`, `translate`, `reset transformation`) decide the first click: a
  script with only `change` lines (contrast, channels, …) still gets the view at frame 0.
- Combine with `change` lines freely: e.g. after recording, add
  `From frame 100 to frame 200 change channel 2 weight to 0` to fade a channel out during the second motion.
- **Record ▸ Transformation** writes the current view as an `At frame X:` block below the caret's line instead of
  at the end, with `X` selected: type the frame number over it. See [Record](editor.md#record).

## When Key frame refuses

| Situation | Message in the status bar |
|---|---|
| The script has an error | "Key frame: correct the script first (In line …)" |
| The 3D view has not changed since the script's end (less than 0.05° of turn, 0.1 % of zoom and 0.005 µm of shift) | "The 3D view is as at frame F, the end of the script: turn it to the next position first." |
| 3D is off in the main window (also in the message line, red) | "The 3D view is switched off in the main window: switch it on (View ▸ 3D view) to preview, render or record the animation." |
| The preview is playing | "Pause the preview first (Ctrl+R): while it plays, the 3D view changes every frame." |
| A video is being rendered | "Recording waits until the video is written (or cancelled)." |
| The script already ends at frame 100000 | "Key frame: the script already ends at frame 100000, the last frame a script can have." |
| The script's last view has a zoom of 0 | "Key frame: The view at frame F has a zoom of 0: no motion can start from it" |

:::{tip}
A turn of more than 180 degrees needs a key frame in between, because a motion always takes the smaller angle. Or
edit the degrees: `rotate by 360 degrees horizontally` is a full turn.
:::

:::{note}
While a preview is paused or scrubbed, a new key frame moves the *Frame* slider to the new end frame, which is the
view you just recorded.
:::

**See also:** [The animation editor](editor.md) · [How a script works](language.md) ·
[Cookbook](cookbook.md) · [The 3D view: mouse and keys](../3d/index.md#mouse-and-keys)
