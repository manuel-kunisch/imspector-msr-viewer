# Macros

A macro is a small function of the frame `t` that gives a number for every frame. Use it where a constant speed or
a transition is not enough: rocking, blinking, pulsing, steps, or any formula you like.

:::{figure} /anim_macro_rock.gif
:alt: The heart z-stack, tilted towards the viewer, rocking left and right by 30 degrees, with the macro that gives the angle and its value at each frame.

A macro in place of the degrees: `rock(t)` gives the angle for each frame, here a sine that swings between +30° and
−30° once in 90 frames. Within the line's range the macro's value is used as it is (no interpolation, transitions
are ignored).
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// rock the tilted stack by ±30 degrees: a macro gives the angle at each frame t
At frame 0:
- rotate by 30 degrees around (0, 0, 1)
- rotate by -60 degrees vertically
- zoom by a factor of 0.9
From frame 0 to frame 90 rotate by rock degrees horizontally

script
function rock(t) {
    return 30 * sin(2 * PI * t / 90);
}
```

## At a glance

- **Where:** in place of any number of an action: degrees, the axis of `around (…)`, translations, the zoom factor,
  every `change` value and each element of a tuple such as `(r, 0, 0)`.
- **Not:** in place of frame numbers or channel numbers.
- **Define:** a line `script`, then `function name(t) { … return value; }`.
- **Language:** the numeric part of the ImageJ macro language.
- **`t`:** the frame number of the movie (0, 1, 2 …), not counted from the line's first frame.
- **Values:** rounded to 5 decimals, as in 3Dscript.

## How to add a macro

1. Write a name in place of a number:
   `From frame 0 to frame 90 rotate by rock degrees horizontally`.
   The name is underlined: "No macro for 'rock': define it in a script block (script / function rock(t) { ... })".
2. Press {kbd}`Enter` at the end of the line. The editor appends a skeleton at the end of the script:

   ```3dscript
   script
   function rock(t) {
   	return 0;
   }
   ```

3. Replace `return 0;` with your formula, e.g. `return 30 * sin(2 * PI * t / 90);`.
4. Press {kbd}`Ctrl+R` to preview. A macro that fails while playing pauses the preview; the message line says why.

## Values over the frames

| Frames | A transformation (rotate, translate, zoom) | A `change` |
|---|---|---|
| before the line's range | the value at its first frame | the value before (as without the line) |
| within the range | `f(t)` at every frame | `f(t)` at every frame |
| after the range | the value at its last frame | the value at its last frame |

- No interpolation and no transitions: the function alone shapes the curve.
- A transformation macro must give a finite number: `return 0/0;` gives "Invalid value nan at frame …".
- In a tuple, macros and numbers can be mixed: `change channel 1 color to (r, 0, 0)`. The numbers in it still go
  evenly from the value at the line's first frame to the target.

## Script blocks

- A line `script` starts a block (any case; a `// comment` after it is fine).
- The block holds one or more functions. It ends at the first text after a function that is not a function; the
  lines after it are animation lines again.
- A script can have several blocks, before or after the animation lines.
- `function` is written in lowercase.
- The function that an action line names takes exactly **one** parameter (the frame). Helper functions can take
  any number, also none.
- Names: letters, digits and `_`, not starting with a digit; **case-sensitive** (`Zoomf` does not find
  `function zoomf`). Not the name of a built-in function (`sin` …). Each name once.
- Variables are local to each call: a helper does not see its caller's variables.

## Examples

**Blink and breathe** (from the README):

```3dscript
From frame 0 to frame 180 zoom by a factor of zoomf
From frame 0 to frame 180 change channel 2 weight to blink

script
function zoomf(t) {
    return 0.6 + 0.3 * abs(sin(2 * PI * t / 180));
}
function blink(t) {
    if (t % 40 < 20) return 1;
    return 0;
}
```

**Pulse a channel** smoothly between 1 and 0 every 60 frames:

```3dscript
From frame 0 to frame 120 change channel 2 weight to pulse

script
function pulse(t) {
    return 0.5 + 0.5 * cos(2 * PI * t / 60);
}
```

**Turn in steps** of 30° every 10 frames, like a stop-motion turntable:

```3dscript
From frame 0 to frame 120 rotate by steps degrees around (0, 0, 1)

script
function steps(t) {
    return 30 * floor(t / 10);   // 30 degrees every 10 frames
}
```

**A helper function** for a smooth start and stop of a zoom from 1 to 2:

```3dscript
From frame 0 to frame 100 zoom by a factor of z

script
function smooth(u) {
    return u * u * (3 - 2 * u);
}
function z(t) {
    return 1 + smooth(t / 100);
}
```

More: *Examples* ▸ *Pivoting and channel switching with a macro (gallery 3)* and
*Dynamic zoom with a macro, rotating scroll-through (gallery 5, wiki)* in the [editor](editor.md#examples).

## What you can use

| Element | Example | Notes |
|---|---|---|
| numbers | `3`, `0.5`, `.5`, `1e-3`, `0x1F` | |
| variables | `x = t / 10; y = x * x; return y;` | numbers only; local to the call |
| operators | `return t % 20 < 10 && t > 5;` | `+ - * / %`, `== != < <= > >=`, `&& \|\| !`, `& \| ^ ~ << >>` (`^` is XOR: use `pow`), `++ -- += -= *= /=` |
| `if`, `else` | `if (t < 50) return 0; else return 1;` | also `else if` |
| `while`, `do … while` | `i = 0; while (i * i < t) i++; return i;` | |
| `for`, `break`, `continue` | `s = 0; for (i = 1; i <= 3; i++) s += i * t; return s;` | |
| functions | `function mix(a, b) { return (a + b) / 2; }` | call each other and themselves; not nested |
| maths | `return 0.6 + 0.3 * abs(sin(2 * PI * t / 180));` | `sin cos tan asin acos atan atan2 sqrt pow exp log abs floor round minOf maxOf isNaN d2s` |
| `Math.` functions | `return Math.constrain(t / 100, 0, 1);` | `Math.` + `abs sqr sqrt ceil floor round min max pow log log10 exp sin cos tan asin acos atan atan2 constrain toRadians toDegrees erf signum` |
| constants | `return PI * t / 180;` | `PI`, `NaN`, `true`, `false` |
| comments | `return t; // the frame` | `//` and `/* … */` |

- `&&` and `||` evaluate both sides, as in ImageJ.
- `round(x)` rounds halves up; `d2s(x, n)` returns the number rounded to `n` decimals.

## What you cannot use

| Thing | Message |
|---|---|
| `random()` | random() is not supported (an animation must be reproducible) |
| `print()` | print() is not supported in animation functions |
| `var` | 'var' is not supported in animation functions |
| strings (`"a"`) | Strings are not supported in animation functions |
| arrays (`a[1]`) | Unexpected '[' |
| `? :` | Unexpected '?' (or: The '?:' operator is not supported by the ImageJ macro language) |
| `>>>` | '>>>' is not supported by the ImageJ macro language |
| `%=`, `^=` | '%=' is not supported by the ImageJ macro language (the same for `^=`) |
| other ImageJ functions (`newArray`, `getTime` …) | while playing: Unknown function 'newArray' |

## Errors while playing

Some problems show only when a frame is computed (preview, slider, rendering). The preview pauses and the message
line turns red: "In line L: Macro 'name' (frame t): …", with L the line of the script where the function failed
(e.g. "In line 5: Macro 'z' (frame 3): Undefined variable 'y'").

| Message | Cause |
|---|---|
| Undefined variable 'x' | a variable read before it got a value (also one of the caller) |
| Function 'f' ended without 'return' | a path through the function without `return` |
| The function takes too long (endless loop?) | a loop that does not end (more than 2,000,000 steps) |
| The function takes too long (too many function calls: endless recursion?) | more than 2,000,000 function calls for one value |
| Too many nested function calls (endless recursion?) | a function that calls itself without end (more than 200 deep) |
| The function takes too long (more than 3 s for one frame: endless loop?) | the macros of one frame took longer than 3 s |
| Unknown function 'newArray' | an ImageJ function that animation macros do not have |
| Invalid value nan at frame t | a transformation macro gave no finite number (this one has no "Macro '…'" part) |

## Limits

| Limit | Value |
|---|---|
| time for the macros of one frame | 3 s, then an error message instead of a frozen viewer |
| steps for one macro value | 2,000,000 loop iterations and function calls |
| nested function calls | 200 |
| nesting inside a function | 64 levels of blocks, parentheses and prefix operators |
| length of an action line | 1000 characters |
| frame numbers | −100000 … 100000 |

**See also:** [How a script works](language.md) · [Command reference](reference.md) ·
[The animation editor](editor.md) · [Cookbook](cookbook.md)
