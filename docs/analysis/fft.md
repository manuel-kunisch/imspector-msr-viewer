# FFT: power spectrum

The power spectrum of the 2D frame, in a window of its own that follows the frame while you move the sliders or
play. Hover over a peak to read its spatial frequency, period and angle (the spacing of stripes, sarcomeres or a
grating), or see what binning throws away. Works on every stack: .msr, TIFF, CZI, LIF, ND2 … files.

:::{figure} /fft_2d.png
:alt: The FFT window with the spectrum of the unbinned pixels of a plane, a dashed Nyquist circle of the 2 × 2 bins, the controls and the readout under the cursor
:width: 560px
:align: center

The FFT window for a plane of a Convallaria z-stack while the view bins 2 × 2. *Unbinned pixels* (1) shows the
spectrum of the stack's own pixels with a dashed circle at the Nyquist frequency of the bins; the status bar (2)
reads `0.206 cycles/µm · period 4.85 µm (12.3 px) · 33° · log₁₀ P 11.96` under the cursor.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control | What it does |
|---|---|
| **Tools ▸ FFT (power spectrum)**, {kbd}`Ctrl+Shift+F` | opens the FFT window; the same entry (or closing the window) closes it |
| *LUT* | lookup table of the spectrum: Gray (default), Green, Magenta, Red, Cyan, Yellow, Fire, Viridis, Inverted, HiLo |
| *Auto levels* | levels of every new spectrum from its 1 % and 99.99 % percentiles (on by default) |
| *Min*, *Max* | levels in log₁₀ power; typing one switches *Auto levels* off |
| *Hann window* | weights the frame before the FFT against the cross of the image edges (on by default) |
| *Unbinned pixels* | while the view bins: the spectrum of the stack's own pixels, with the Nyquist circle of the bins |
| *Save PNG…* | writes the spectrum as shown, n × n pixels |
| info line | frame size, FFT size n, pixel size and what the frame is |
| status bar | frequency, period, angle and log₁₀ P under the cursor |

## How to measure a period

1. Show the frame: a plane, a projection or a slab. To take one region only, draw a
   [crop rectangle](../viewing/crop.md) around it.
2. Press {kbd}`Ctrl+Shift+F` (**Tools ▸ FFT (power spectrum)**). The FFT window opens.
3. Zoom into the centre with the mouse wheel, drag to pan, double-click to fit.
4. Hover over a bright peak: the status bar gives its frequency, period and angle.
5. Move the Z or T slider, or press {kbd}`←` / {kbd}`→` in the FFT window: the spectrum follows the frame.
6. Click *Save PNG…* to keep the spectrum.

## What is computed

1. **Input:** the 2D frame as shown, after [projection, binning](../viewing/projections.md) and crop rectangle (a
   tilted one straightened). With Composite on: the channel selected in the channel table.
2. **Size limit:** a side longer than 4096 px is cut to its centred 4096 px (8192 × 2048 becomes 4096 × 2048).
3. **Missing data:** pixels without a value (e.g. the gaps of a stitched mosaic) get the mean of the others.
4. **Mean subtracted:** no spike at zero frequency.
5. **Hann window** (optional): the frame is weighted by a Hann window in x and y, the mean under the window
   subtracted first.
6. **Padding:** zeros up to an even square n × n, n at least the longer side and without prime factors above 5
   (fast FFT sizes).
7. **Power:** the squared magnitude of the 2D Fourier transform, shown as log₁₀, floored 10 decades below its
   maximum.
8. **Layout:** zero frequency in the middle, oriented as the image: right of the centre the horizontal
   frequencies to the right, below it the vertical frequencies downward.

:::{note}
Why the Hann window? The FFT treats the frame as if it repeated, so the jump between opposite edges adds a bright
cross along both axes of the spectrum. The window fades the edges out. Switch it off and the info line says
`no window`.
:::

## Reading the spectrum

| Part of the readout | Meaning |
|---|---|
| `0.206 cycles/µm` | spatial frequency, in cycles per unit of the pixel size; `cycles/px` without a pixel size |
| `period 4.85 µm` | 1 / frequency: in nm below 1 µm, in mm from 1000 µm; `period ∞` at the centre |
| `(12.3 px)` | the period in pixels of the frame (bins while the view bins and *Unbinned pixels* is off) |
| `33°` | direction of the wave vector: 0–180°, counter-clockwise from the image's x axis as seen on the screen |
| `log₁₀ P 11.96` | the value of the spectrum pixel under the cursor |

- Vertical stripes (the intensity changes along x) give two peaks left and right of the centre: 0°.
- Horizontal stripes give peaks above and below: 90°. A peak and its mirror through the centre read the same angle.
- The edge of the spectrum, half its width from the centre, is the Nyquist frequency of the frame:
  1 / (2 × pixel size).
- After a tilted crop rectangle the frame is straightened, so angles count from the rectangle's own x axis.
- Frequency and period have 3 significant digits (whole numbers from 100 on), the angle whole degrees, log₁₀ P two
  decimals.

The info line under the controls lists, joined by `·`, e.g.
`1024 × 1024 → n 1024 · pixel 0.394 µm · unbinned pixels · dashed circle: Nyquist of bin 2 × 2`:

| Part | Example |
|---|---|
| frame size → FFT size | `1024 × 1024 → n 1024` |
| pixel size | `pixel 0.394 µm` |
| a cut to 4096 px | `centre 4096 × 4096 of 6000 × 5000` |
| Hann window off | `no window` |
| binning | `bin 2 × 2`, or `unbinned pixels` |
| crop | `crop rectangle`, `crop rectangle (straightened)` |
| projection | `max Z 12–21` |
| Nyquist circle | `dashed circle: Nyquist of bin 2 × 2` |

## Unbinned pixels and the Nyquist circle

- *Unbinned pixels* is enabled only while the 2D view bins (**View ▸ Binning**, {kbd}`Ctrl+B`; see
  [Binning](../viewing/projections.md#binning)).
- Off: the spectrum of the binned frame, the one you see.
- On: the spectrum of the stack's own pixels, cut to the crop rectangle, with a dashed yellow circle at the
  Nyquist frequency of the f × f bins (radius n / 2f).
- What lies outside the circle is detail that binning loses.
- Not kept between sessions.

## Levels, LUT and saving

- *Auto levels*: every new spectrum gets the 1 % and 99.99 % percentiles of its values.
- *Min* / *Max*: log₁₀ power, 2 decimals, steps of 0.1. Typing a value switches *Auto levels* off; the typed levels
  then hold for every new spectrum. Ticking *Auto levels* again takes the automatic levels of the spectrum shown.
- *LUT* and *Hann window* are remembered between sessions, as are the window's size and place.
- *Save PNG…*: dialog *Save spectrum*, default name `<stack> — <file>_FFT.png` (characters not allowed in file
  names become `_`). It writes n × n pixels with the LUT and levels, without the dashed circle.

## Mouse and keys in the FFT window

| Mouse or key | Action |
|---|---|
| wheel | zoom |
| drag | pan |
| double-click | fit the spectrum to the window |
| {kbd}`←` / {kbd}`→` | previous / next frame of the main window |

## Notes and limits

- 2D only: the window is empty while the 3D view is shown, on the file overview page and when the file closes.
- With Composite on, one channel at a time: the one selected in the channel table.
- Computed in the background at low priority, newest frame first, and only while the window is visible (not
  minimised). A 2048 × 2048 spectrum takes about 0.1 s; the same pixels are not computed again.
- The window title says what is shown: `FFT — <stack> — <file>`.

:::{tip}
A peak far from the centre is fine detail. For a clean peak of one periodic structure (stripes, sarcomeres, a
grating), crop to that structure first: the rest of the image then adds no background to the spectrum.
:::

**See also:** [Projections and binning](../viewing/projections.md) · [Crop rectangle](../viewing/crop.md) ·
[Contrast and LUTs](../viewing/contrast.md) · [Measure](measure.md) · [Keyboard shortcuts](../reference/shortcuts.md)
