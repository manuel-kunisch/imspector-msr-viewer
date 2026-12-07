# PSF analysis

Click a bead and get its widths in x, y and (for a z-stack) z, at FWHM (full width at half maximum), 1/e or 1/e² of
the peak, from the threshold crossings and from a Gaussian fit. Use it to check the resolution of an objective, the axial stretch of a setup or the
effect of an alignment. Works on bead images of every format: .msr, TIFF, CZI, LIF, ND2 … files.

:::{figure} /psf_beads.png
:alt: The PSF tab measuring a 170 nm bead: the cross on the bead in the image, lateral and axial profiles with Gaussian fits, and a table of FWHM values
:width: 100%

PSF analysis of a 170 nm bead in plane 57 of a bead z-stack (*Scan length* 2 µm, *Average* ± 6 px). A click
snapped the cross to the bead (1); the profiles in x (green), y (magenta) and z (cyan) with their Gaussian fits
dashed and the FWHM in white (2); the table (3): FWHM 323 nm in x, 459 nm in y and 1.26 µm in z from the threshold
crossings, 357 nm, 485 nm and 1.25 µm from the Gaussian fits.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Option | Default | What it does |
|---|---|---|
| *Scan length* | 3.00 µm (8.00 px without a pixel size) | length of each scan line (x and y), centred on the bead; 0.05 to 5000 |
| *Average* | ± 1 px | lateral: the mean of 2k + 1 parallel lines, 1 px apart; axial: a box of (2k + 1) × (2k + 1) px; 0 to 25 |
| *Angle* | 0.0 ° | turns the cross (the x line; y stays perpendicular); −180 to 180 |
| *Width at* | *FWHM (50 %)* | *FWHM (50 %)*, *1/e (36.8 %)* or *1/e² (13.5 %)* of the peak above the baseline |
| *Baseline* | *profile ends* | *profile ends*, *background box* or *zero* |
| *Gaussian fit* | on | fits a Gaussian to every profile: the dashed curves and the *Gaussian* column (needs scipy) |
| *Snap to bead* | on | a click snaps the cross to the bead's centre |
| *Copy results* | | the settings and widths as tab-separated text to the clipboard |
| *Save profiles (CSV)…* | | the profiles and the results as CSV |
| *Save plot…* | | both plots as PNG |

Every change recomputes at once; so does a move of a slider.

## How to measure a bead

1. Open a bead image or z-stack with a pixel size (and a z step for the axial width). Missing values can be set in
   [Tools ▸ Calibration](../formats/calibration.md).
2. Press {kbd}`Ctrl+Shift+P` (**Tools ▸ PSF analysis**, or *PSF analysis* in the toolbar). A *PSF* tab opens at the
   end of the tabs.
3. Move the Z slider to the plane where the bead is in focus.
4. Click the bead: the cross snaps to its centre.
5. To fine-tune, drag the white circle: it moves the centre without snapping.
6. Read the widths in the plot titles and the table.
7. Click *Copy results*, *Save profiles (CSV)…* or *Save plot…*.
8. Close the tab with its **×** or {kbd}`Ctrl+Shift+P` again.

:::{tip}
The lateral widths are of the plane shown. The axial plot shows where the bead is brightest: step the Z slider to
that plane for the lateral widths in focus.
:::

## Mouse in the image

| Mouse | Action |
|---|---|
| click on the image (without dragging) | sets the centre. With *Snap to bead*: the brightest pixel within 4 px of the click, refined by the intensity centroid of the 5 × 5 pixels around it. Clicks outside the image are ignored |
| drag the white circle | moves the centre freely (no snapping) |
| drag inside the yellow dashed box | moves the background box (only with *Baseline* = *background box*) |
| drag the box's square corner (lower right) | resizes the background box |

- The cross: x line green, y line magenta, each *Scan length* long; with *Average* above 0 a translucent band shows
  the lines averaged.
- The first centre is the middle of the image. Another stack keeps it when it lies inside the new image.
- While the PSF tab is open, every click in the image moves the cross, also with another tab in front. Close the
  tab when you are done.
- The PSF marks stay in the stack's pixels also while the view is binned.

## How the profiles are made

| Profile | Source | Sampling |
|---|---|---|
| lateral x and y | along the two lines through the centre, in the frame as the 2D view shows it (a projection or running mean included), in the stack's own pixels (never binned); with Composite on: the channel selected in the channel table | 4 samples per pixel, by cubic splines; the mean of 2k + 1 parallel lines (*Average* ± k) |
| axial z (stacks with a Z axis) | the mean of a (2k + 1) × (2k + 1) px box around the centre in every Z plane, read from the stack itself at the positions of the other sliders (not from a projection) | one value per plane |

- Distances in µm (in px without a pixel size), 0 at the centre; z in µm from the first plane (`slice` without a
  z step).
- *Angle* turns both lines together: measure an elongated or tilted bead image along its own axes.
- Why cubic splines: linear interpolation between pixel centres would broaden a PSF by about 2 % at σ = 2 px.
  Without scipy the profiles are sampled bilinearly.

## How the widths are measured

**Threshold** (column *threshold*, the white segment in the plot):

1. Level = baseline + *Width at* × (peak − baseline).
2. On each side of the maximum, the first sample below the level; the crossing is interpolated linearly.
3. Width = the distance between the two crossings.
4. `—` when the peak is less than 3 × the noise above the baseline: no bead there.

**Gaussian fit** (column *Gaussian*, the dashed curve): a least-squares fit of a·exp(−(x − m)² / 2s²) + c to
the profile; the width at the level is 2s·√(2 ln(1 / level)):

| *Width at* | Gaussian width |
|---|---|
| *FWHM (50 %)* | 2.355 s |
| *1/e (36.8 %)* | 2.828 s |
| *1/e² (13.5 %)* | 4 s |

- The fit has its own offset c: its width does not depend on *Baseline*.
- It is rejected (`—`) when the fit fails, the amplitude is not positive, s is not smaller than the profile's
  length, the centre m lies outside the profile, or R² is below 0.5 (a flat or noise-only profile is not a PSF).

**Baseline and noise.**

| *Baseline* | Baseline | Noise (for the 3 × noise test and the SNR) |
|---|---|---|
| *profile ends* | median of the outer 15 % of the samples at both ends | 1.4826 × MAD of those samples (a robust SD) |
| *background box* | mean of the yellow box in the frame shown (for the axial profile too) | SD in the box |
| *zero* | 0 | from the profile ends |

The background box first sits near the top-left corner, 12 % of the image size; drag it onto an empty area.

## Results

| Where | What it shows |
|---|---|
| plot titles | threshold widths, e.g. `lateral FWHM: x 323 nm · y 459 nm` and `axial FWHM: z 1.26 µm` (the first word of *Width at*) |
| curves | the profile solid, the Gaussian fit dashed in the same colour, the threshold width as a white segment, the baseline grey dotted; x green, y magenta, z cyan |
| axial plot | hidden for a stack without Z |
| table | rows x, y, z; columns *threshold* and *Gaussian* with R², e.g. `357 nm   (R² 0.971)`; `no Z axis` without Z |
| info line | `peak 1293 · baseline 366.8 · SNR 22 · centre (6.53, 3.88) µm · frame Z 57`: of the x profile; SNR = (peak − baseline) / noise; the frame as slider positions from 1; `no peak above the baseline` when x has none |

Widths below 1 µm are given in whole nm (`323 nm`), others with 3 significant digits and their unit (`1.26 µm`,
`8.5 px`, `3.2 slice`). {kbd}`Ctrl+C` in the table copies the current cell.

## Copy and save

| Button | Writes |
|---|---|
| *Copy results* | tab-separated rows: stack, width at, baseline, scan length, average, angle, info, then `x threshold`, `x Gaussian`, `y threshold`, … |
| *Save profiles (CSV)…* | columns `x_distance_µm`, `x_intensity`, `y_distance_µm`, `y_intensity`, `z_position_µm`, `z_intensity` (`px` / `slice` without calibration), 6 significant digits, an empty cell where there is no data; after a blank row the *Copy results* rows, each starting with `#`. Default name `<file>_psf.csv` |
| *Save plot…* | both plots as on the screen (dark background) as PNG, twice as wide as on the screen and at least 800 px. Default name `<file>_psf.png` |

## Tips and notes

:::{tip}
Noisy profiles? Raise *Average*. The bead above was measured with ± 6 px. With the default ± 1 px the profiles of
this single plane are ragged: the threshold FWHM drop to 195 / 322 nm (x / y), the Gaussian fits give 339 /
477 nm. On a clean profile the *threshold* and *Gaussian* columns are close; a large gap points to noise or to a
profile that is not Gaussian.
:::

- Choose *Scan length* so that no neighbouring bead lies on the lines, and the ends of the profiles reach the
  background: the *profile ends* baseline is taken from their outer 15 %.
- The widths are those of the bead's image: for the PSF itself use beads clearly smaller than the resolution.
- Without a pixel size the widths are in px, without a z step the axial width is in slices.
- Nothing of the PSF tab is kept between sessions; it does not reopen at the next start.
- From Python the PSF analysis needs pyqtgraph, and scipy for the Gaussian fit and the spline sampling; the
  ready-to-run apps include both ([Install](../getting-started/install.md)).

**See also:** [Line scan](linescan.md) · [Measure](measure.md) · [Calibration](../formats/calibration.md) ·
[Composite](../viewing/composite.md) · [Projections](../viewing/projections.md) ·
[Orthogonal views](../viewing/ortho.md) · [Keyboard shortcuts](../reference/shortcuts.md)
