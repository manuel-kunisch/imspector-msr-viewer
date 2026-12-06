# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""
msr_fft.py -- the power spectrum of the 2D frame (Tools > FFT): a separate window that follows the current frame
live, as Fiji's Process > FFT does for one image.

The spectrum is log10 of the power of the frame's 2D Fourier transform.  The frame (its centred max_side x max_side
part when larger) has its non-finite pixels replaced by the mean of the others, its mean subtracted (no spike at
zero frequency), is weighted by a Hann window (optional: suppresses the cross that the image edges give) and
zero-padded to an even square n x n, n >= its longer side and without prime factors above 5 (fast FFT sizes).

Orientation: the spectrum is shown as the image is, row 0 at the top (numpy's fftshift order).  Zero frequency is
pixel (n // 2, n // 2); columns to its right are horizontal frequencies to the right, rows below it vertical
frequencies downward (image y).  So a peak lies in the direction of its wave vector as both are seen on screen: a
cosine that varies along the direction 30° counter-clockwise from the x axis (crests at right angles to it) peaks
at 30° and 210° around the centre, and spectrum_coords reports 30° for both (angles 0 .. 180, on the screen).

power_spectrum, spectrum_coords and the other functions are numpy only; FFTWindow computes in a QThread, newest
frame first.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from msr_widgets import COLOR_TABLES, LUTS, ElidedLabel, ImageView, numpy_to_qimage

MAX_SIDE = 4096              # larger frames: their centred MAX_SIDE x MAX_SIDE part
FLOOR = 1e-10                # power floor relative to the largest power: at most 10 decades below the top
AUTO_PERCENTILES = (1.0, 99.99)
LEVEL_SAMPLES = 2_000_000    # values the auto levels look at (every k-th row and column of a larger spectrum)
GUIDE_COLOR = (255, 205, 50)


# -----------------------------------------------------------------------------
# sizes and regions
# -----------------------------------------------------------------------------

def fast_len(n: int) -> int:
    """Smallest length >= n without prime factors above 5 (fast FFT sizes)."""
    n = max(1, int(n))
    best = 1 << (n - 1).bit_length()
    p5 = 1
    while p5 < best:
        p35 = p5
        while p35 < best:
            q = p35
            while q < n:
                q *= 2
            best = min(best, q)
            p35 *= 3
        p5 *= 5
    return best


def fft_size(m: int) -> int:
    """Side n of the spectrum of a frame whose longer side is *m*: the smallest even length >= m without prime
    factors above 5 (even: zero frequency falls on pixel n // 2)."""
    return 2 * fast_len((max(int(m), 1) + 1) // 2)


def centred_region(h: int, w: int, max_side: int = MAX_SIDE) -> tuple[int, int, int, int]:
    """(y0, y1, x0, x1) of the centred max_side x max_side part of an h x w frame (a side that fits is taken
    whole; max_side <= 0: no limit)."""
    def span(m: int) -> tuple[int, int]:
        if max_side is None or max_side <= 0 or m <= max_side:
            return 0, m
        a = (m - int(max_side)) // 2
        return a, a + int(max_side)
    y0, y1 = span(int(h))
    x0, x1 = span(int(w))
    return y0, y1, x0, x1


def _hann(m: int) -> np.ndarray:
    """Hann window of m samples (float32); ones for m < 3 (numpy's window of 1 or 2 samples is 1 or all 0)."""
    return np.ones(m, np.float32) if m < 3 else np.hanning(m).astype(np.float32)


# -----------------------------------------------------------------------------
# the spectrum
# -----------------------------------------------------------------------------

def prepare_frame(frame: np.ndarray, window: bool = True,
                  max_side: int = MAX_SIDE) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """(x, region): the float32 array whose FFT power_spectrum takes, and region = (y0, y1, x0, x1) of *frame* it
    comes from (its centred max_side x max_side part).  Non-finite pixels become the mean of the finite ones (all
    non-finite: zeros); then the mean is subtracted (with *window*: the mean under the window, so that the DC term
    is zero) and x is weighted by the Hann window np.outer(hanning(h), hanning(w)).  *frame*: (h, w), or (w,) as
    one row."""
    a = np.asarray(frame)
    if a.ndim == 1:
        a = a[None, :]
    if a.ndim != 2:
        raise ValueError(f"a frame has 2 dimensions, not {a.ndim}")
    if a.size == 0:
        raise ValueError("empty frame")
    region = centred_region(a.shape[0], a.shape[1], max_side)
    y0, y1, x0, x1 = region
    sub = a[y0:y1, x0:x1]
    with np.errstate(over="ignore", invalid="ignore"):
        x = np.array(sub, dtype=np.float32)                # a copy, C-contiguous
    if sub.dtype.kind not in "biu":                       # integers are always finite
        bad = ~np.isfinite(x)                             # (float64 beyond float32's range too)
        if bad.any():
            good = x[~bad]
            x[bad] = np.float32(good.mean(dtype=np.float64)) if good.size else np.float32(0.0)
    x -= np.float32(x.mean(dtype=np.float64))
    if window:
        wy, wx = _hann(x.shape[0]), _hann(x.shape[1])
        # the mean weighted by the window, so that sum(x * W) = 0 after the subtraction: no DC term at all
        m = float(wy.astype(np.float64) @ (x @ wx).astype(np.float64))
        m /= float(wy.sum(dtype=np.float64)) * float(wx.sum(dtype=np.float64))
        x -= np.float32(m)
        x *= wy[:, None]
        x *= wx[None, :]
    return x, region


def _mirror(half: np.ndarray, n: int) -> np.ndarray:
    """The full n x n spectrum (n even), zero frequency at (n // 2, n // 2) as np.fft.fftshift puts it, from the
    half plane of rfft2 (n, n // 2 + 1) of any function of the power (power, its log): a real input has
    P(-ky, -kx) = P(ky, kx).  Slices only (no fancy indexing): two passes over n² values."""
    h = n // 2
    out = np.empty((n, n), half.dtype)
    out[h:, h:] = half[:h, :h]                     # kx 0 .. h-1: the half plane, rows shifted by h
    out[:h, h:] = half[h:, :h]
    # kx -h .. -1: P(ky, kx) = P(-ky, -kx), -kx = h .. 1 (columns h down to 1), -ky row by row:
    out[0, :h] = half[h, h:0:-1]                   # ky = -h (its own mirror)
    out[1:h + 1, :h] = half[h - 1::-1, h:0:-1]     # ky = -h+1 .. 0 -> rows h-1 .. 0
    out[h + 1:, :h] = half[n - 1:h:-1, h:0:-1]     # ky = 1 .. h-1 -> rows n-1 .. h+1
    return out


def power_spectrum(frame: np.ndarray, window: bool = True,
                   max_side: int = MAX_SIDE) -> tuple[np.ndarray, int, tuple[int, int, int, int]]:
    """(spectrum, n, region): log10 of the power of *frame*'s 2D FFT as an n x n float32 array, zero frequency at
    pixel (n // 2, n // 2), rows and columns in the image's orientation (see the module docstring), and region =
    (y0, y1, x0, x1) of the frame used (its centred max_side x max_side part when larger; prepare_frame says how
    the pixels are prepared).  Always finite: the power is floored at FLOOR times its maximum (a constant frame
    gives zeros).  rfft2 of float32 (complex64) and the mirrored half plane: about half the work of fft2."""
    x, region = prepare_frame(frame, window, max_side)
    n = fft_size(max(x.shape))
    # float32 holds power up to 3e38: scale very large (or very small) values first, add the scale back in log10
    top = max(float(x.max()), -float(x.min()))
    scale = 1.0
    if top > 1e8 or 0.0 < top < 1e-8:
        scale = top
        x *= np.float32(1.0 / top)
    half = np.fft.rfft2(x, s=(n, n))
    del x
    p = np.square(half.real)
    p += np.square(half.imag)
    del half
    pmax = float(p.max())
    if not (pmax > 0.0 and math.isfinite(pmax)):
        return np.zeros((n, n), np.float32), n, region
    p += np.float32(max(pmax * FLOOR, float(np.finfo(np.float32).tiny)))
    np.log10(p, out=p)
    if scale != 1.0:
        p += np.float32(2.0 * math.log10(scale))
    return _mirror(p, n), n, region


def auto_levels(spectrum: np.ndarray, low: float = AUTO_PERCENTILES[0],
                high: float = AUTO_PERCENTILES[1]) -> tuple[float, float]:
    """(lo, hi): the *low* and *high* percentiles of the finite values of *spectrum* (of every k-th row and column
    of a large one, LEVEL_SAMPLES values at most); hi > lo always."""
    s = np.asarray(spectrum)
    step = max(1, int(math.ceil(math.sqrt(s.size / LEVEL_SAMPLES))))
    v = s[::step, ::step] if s.ndim == 2 else s[::step]
    v = v[np.isfinite(v)]
    if not v.size:
        return 0.0, 1.0
    lo, hi = (float(q) for q in np.percentile(v, [low, high]))
    return lo, (hi if hi > lo else lo + 1.0)


def spectrum_to_8bit(spectrum: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """0 .. 255 for a display range lo .. hi (rounded as msr_widgets.IntensityMapper; non-finite values: 0)."""
    t = np.subtract(spectrum, np.float32(lo), dtype=np.float32)
    t *= np.float32(255.0 / max(float(hi) - float(lo), 1e-12))
    t += np.float32(0.5)
    np.clip(t, 0.0, 255.0, out=t)
    np.nan_to_num(t, copy=False, nan=0.0)
    return t.astype(np.uint8)


# -----------------------------------------------------------------------------
# coordinates and readout
# -----------------------------------------------------------------------------

def _size(v) -> float | None:
    """A pixel size as a positive float, None if unknown (None, 0, NaN)."""
    try:
        v = abs(float(v))
    except (TypeError, ValueError):
        return None
    return v if v > 0 and math.isfinite(v) else None


def spectrum_coords(u: float, v: float, n: int, px: float | None, py: float | None) -> dict:
    """What spectrum point (u, v) means.  u, v: spectrum pixel coordinates as the viewer's scene (pixel col covers
    [col, col + 1), so zero frequency is at n // 2 + 0.5); px, py: pixel size of the frame (one of them: both;
    neither: per pixel).  Keys: kx (to the right), ky (upward on the screen) and r in cycles per unit (per pixel
    without a pixel size), period = 1 / r (units, inf at the centre), period_px (pixels of the frame), angle of
    the wave vector in degrees 0 .. 180 counter-clockwise from the image x axis (in the pixel grid, as the views
    show it), valid (inside the spectrum)."""
    n = int(n)
    c = n // 2 + 0.5
    du, dv = float(u) - c, c - float(v)
    px, py = _size(px), _size(py)
    if px is None and py is None:
        px = py = 1.0
    else:
        px, py = px or py, py or px
    kx, ky = du / (n * px), dv / (n * py)
    r = math.hypot(kx, ky)
    rp = math.hypot(du, dv)
    return {"kx": kx, "ky": ky, "r": r, "period": 1.0 / r if r > 0 else math.inf,
            "period_px": n / rp if rp > 0 else math.inf,
            "angle": math.degrees(math.atan2(dv, du)) % 180.0 if rp > 0 else 0.0,
            "valid": 0.0 <= float(u) < n and 0.0 <= float(v) < n}


def _num(v: float) -> str:
    """3 significant digits (whole numbers from 100 on)."""
    if v == 0:
        return "0"
    return f"{v:.0f}" if abs(v) >= 100 else f"{v:.3g}"


def _length(v: float, unit: str) -> str:
    """A length with its unit; µm below 1 in nm, from 1000 on in mm."""
    if unit in ("µm", "um"):
        if v < 1:
            return f"{_num(v * 1000)} nm"
        if v >= 1000:
            return f"{_num(v / 1000)} mm"
        return f"{_num(v)} µm"
    return f"{_num(v)} {unit}"


def format_readout(coords: dict, value: float | None, unit: str | None) -> str:
    """The status line for spectrum_coords' *coords*, e.g. "1.22 cycles/µm · period 820 nm (4.1 px) · 30° ·
    log₁₀ P 5.31"; *unit* None (no pixel size): "0.122 cycles/px · period 8.2 px · 30° · …"."""
    r, per = coords["r"], coords["period"]
    if unit:
        parts = [f"{_num(r)} cycles/{unit}",
                 "period ∞" if math.isinf(per) else f"period {_length(per, unit)} ({_num(coords['period_px'])} px)"]
    else:
        parts = [f"{_num(r)} cycles/px", "period ∞" if math.isinf(per) else f"period {_num(per)} px"]
    if r > 0:
        parts.append(f"{coords['angle']:.0f}°")
    if value is not None and math.isfinite(value):
        parts.append(f"log₁₀ P {value:.2f}")
    return " · ".join(parts)


# -----------------------------------------------------------------------------
# background computation
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class _Info:
    """What is said about a frame: pixel size (None: unknown), unit and the caller's note."""
    px: float | None = None
    py: float | None = None
    unit: str = "µm"
    note: str = ""


@dataclass
class _Job:
    """A spectrum to compute from *frame*, or the shown *spectrum* to map to 8 bits again (other levels)."""
    gen: int
    frame: np.ndarray | None = None
    spectrum: np.ndarray | None = None
    info: _Info = _Info()
    window: bool = True
    max_side: int = MAX_SIDE
    levels: tuple[float, float] | None = None    # None: the new spectrum's auto levels


@dataclass
class _Result:
    gen: int
    frame: np.ndarray | None = None              # None: a new mapping of the shown spectrum
    spectrum: np.ndarray | None = None
    info: _Info = _Info()
    n: int = 0
    region: tuple = (0, 0, 0, 0)
    shape: tuple = (0, 0)
    window: bool = True
    auto: tuple[float, float] | None = None      # its auto levels (rounded as the spin boxes show them)
    levels: tuple[float, float] = (0.0, 1.0)     # levels of *image*
    image: QtGui.QImage | None = None            # n x n Indexed8 (the window sets the LUT's colour table)
    error: str = ""


def _round_levels(levels: tuple[float, float], decimals: int = 2) -> tuple[float, float]:
    lo, hi = round(levels[0], decimals), round(levels[1], decimals)
    return lo, (hi if hi > lo else lo + 10.0 ** -decimals)


def compute(job: _Job) -> _Result:
    """Do *job* (in a worker thread; QImage is safe there, QPixmap is not)."""
    if job.frame is not None:
        spec, n, region = power_spectrum(job.frame, job.window, job.max_side)
        shape = tuple(np.shape(job.frame))
        shape = (1,) + shape if len(shape) == 1 else shape
        auto = _round_levels(auto_levels(spec))
    else:
        spec, n, region, shape, auto = job.spectrum, job.spectrum.shape[0], (0, 0, 0, 0), (0, 0), None
    levels = auto if job.levels is None else job.levels
    image = numpy_to_qimage(spectrum_to_8bit(spec, *levels), COLOR_TABLES["Gray"])
    return _Result(job.gen, job.frame, spec, job.info, n, region, shape, job.window, auto, levels, image)


_THREADS: set = set()   # running SpectrumThreads, without a Qt parent: a window may go away before they end, and
                        # a running QThread must not be destroyed
_CLOSING: set = set()   # windows just closed, kept until the event loop is back: a receiver of *closed* may drop
                        # the last reference, and Qt still works on the window after closeEvent (title bar close)


class SpectrumThread(QtCore.QThread):
    """One _Job in the background; *result* when finished (an error as _Result.error)."""

    def __init__(self, job: _Job):
        super().__init__()
        self.job = job
        self.result: _Result | None = None

    def run(self) -> None:
        job = self.job
        try:
            self.result = compute(job)
        except Exception as exc:  # e.g. MemoryError: shown in the window
            self.result = _Result(job.gen, job.frame, info=job.info, error=f"{type(exc).__name__}: {exc}")
        finally:
            self.job = None


def wait_fft_threads(ms: int = 30000) -> None:
    """Wait until the spectra being computed are done (before the application quits: a running QThread must not
    be destroyed)."""
    for t in list(_THREADS):
        if t.wait(ms):
            _THREADS.discard(t)


def _same_array(a: np.ndarray | None, b: np.ndarray | None) -> bool:
    """*a* and *b* are the same pixels: the same object, or read-only views of the same memory (a memory-mapped
    plane read again), which nobody can change."""
    if a is None or b is None:
        return False
    if a is b:
        return True
    if a.flags.writeable or b.flags.writeable:
        return False
    return (a.shape == b.shape and a.dtype == b.dtype and a.strides == b.strides
            and a.__array_interface__["data"][0] == b.__array_interface__["data"][0])


def _bool(v, default: bool) -> bool:
    if v is None:
        return default
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes")
    return bool(v)


# -----------------------------------------------------------------------------
# window
# -----------------------------------------------------------------------------

class FFTWindow(QtWidgets.QMainWindow):
    """Tools > FFT: the power spectrum of the frame set_frame gives, computed in a QThread (newest frame first:
    while one is computed only the latest frame waits).  A frame given while the window is hidden or minimised is
    kept and computed when it is shown.  Left / Right in the view emit stepRequested."""

    closed = QtCore.pyqtSignal()
    stepRequested = QtCore.pyqtSignal(int)
    unbinnedChanged = QtCore.pyqtSignal(bool)

    def __init__(self, settings: QtCore.QSettings | None = None, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.Window)
        self.setWindowTitle("FFT")
        self._settings = settings
        self.max_side = MAX_SIDE          # larger frames: their centred part (change, then refresh())
        self.save_dir = ""                # where Save PNG… starts
        self._frame: np.ndarray | None = None
        self._info = _Info()
        self._title = ""
        self._pending = False             # self._frame waits to be computed
        self._dirty = False               # the shown spectrum waits to be mapped with other levels
        self._job: SpectrumThread | None = None
        self._gen = 0                     # set_frame calls
        self._clear_gen = 0               # the last set_frame(None): results asked for before it are dropped
        self._shown: _Result | None = None
        self._shown_info = _Info()
        self._mouse: tuple[float, float] | None = None
        self._guide_bin = 1
        self._computed = 0                # spectra shown (tests)
        self._kick_later = QtCore.QTimer(self)    # owned by the window: never fires after it is gone
        self._kick_later.setSingleShot(True)
        self._kick_later.setInterval(0)
        self._kick_later.timeout.connect(self._kick)
        self._build_ui()
        hann, lut, geometry = True, "Gray", None
        if settings is not None:
            hann = _bool(settings.value("fft_hann", True), True)
            lut = str(settings.value("fft_lut", "Gray") or "Gray")
            geometry = settings.value("fft_geometry")
        with QtCore.QSignalBlocker(self.hann), QtCore.QSignalBlocker(self.lut):
            self.hann.setChecked(hann)
            self.lut.setCurrentText(lut if lut in LUTS else "Gray")
        if isinstance(geometry, (QtCore.QByteArray, bytes)) and len(geometry):
            self.restoreGeometry(geometry)
        else:
            self.resize(720, 800)

    # -- construction ---------------------------------------------------------

    def _build_ui(self) -> None:
        self.view = ImageView()
        self.view.show_scalebar = False
        self.view.mouseMoved.connect(self._on_mouse)
        self.view.mouseLeft.connect(self._on_mouse_left)
        self.view.stepRequested.connect(self.stepRequested)
        self._guide = QtWidgets.QGraphicsEllipseItem()
        pen = QtGui.QPen(QtGui.QColor(*GUIDE_COLOR, 210), 1.2)
        pen.setCosmetic(True)
        pen.setDashPattern([5, 4])
        self._guide.setPen(pen)
        self._guide.setZValue(10)
        self._guide.hide()
        self.view.scene().addItem(self._guide)

        self.lut = QtWidgets.QComboBox()
        self.lut.addItems(list(LUTS))
        self.lut.setToolTip("Lookup table of the spectrum")
        self.lut.currentTextChanged.connect(self._lut_changed)
        self.auto = QtWidgets.QCheckBox("Auto levels")
        self.auto.setChecked(True)
        self.auto.setToolTip("Levels of every new spectrum from the 1 % and 99.99 % percentiles of its values")
        self.auto.toggled.connect(self._auto_toggled)
        self.min_spin, self.max_spin = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for sb, tip in ((self.min_spin, "Lowest log₁₀ power shown (the bottom of the lookup table)"),
                        (self.max_spin, "Highest log₁₀ power shown (the top of the lookup table)")):
            sb.setDecimals(2)
            sb.setRange(-1000.0, 1000.0)
            sb.setSingleStep(0.1)
            sb.setKeyboardTracking(False)
            sb.setToolTip(tip + "; editing it turns Auto levels off")
            sb.valueChanged.connect(self._levels_edited)
        with QtCore.QSignalBlocker(self.max_spin):
            self.max_spin.setValue(1.0)
        self.hann = QtWidgets.QCheckBox("Hann window")
        self.hann.setChecked(True)
        self.hann.setToolTip("Weight the frame with a Hann window before the FFT: suppresses the cross of the image "
                             "edges")
        self.hann.toggled.connect(self._hann_toggled)
        self.unbinned_box = QtWidgets.QCheckBox("Unbinned pixels")
        self.unbinned_box.toggled.connect(self.unbinnedChanged)
        self.set_unbinned_available(False)
        self.save_button = QtWidgets.QPushButton("Save PNG…")
        self.save_button.setToolTip("Save the spectrum as shown (n × n pixels, with its lookup table and levels)")
        self.save_button.clicked.connect(self._save_clicked)    # a bound method: a lambda would keep the window
        self.save_button.setEnabled(False)
        self.info = ElidedLabel()

        grid = QtWidgets.QGridLayout()
        grid.setContentsMargins(10, 6, 10, 6)
        grid.setHorizontalSpacing(8)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("LUT"))
        row.addWidget(self.lut)
        row.addSpacing(8)
        row.addWidget(self.auto)
        row.addWidget(QtWidgets.QLabel("Min"))
        row.addWidget(self.min_spin)
        row.addWidget(QtWidgets.QLabel("Max"))
        row.addWidget(self.max_spin)
        row.addStretch(1)
        grid.addLayout(row, 0, 0)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.hann)
        row.addSpacing(8)
        row.addWidget(self.unbinned_box)
        row.addStretch(1)
        row.addWidget(self.save_button)
        grid.addLayout(row, 1, 0)
        grid.addWidget(self.info, 2, 0)
        controls = QtWidgets.QWidget()
        controls.setLayout(grid)
        central = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.view, 1)
        lay.addWidget(controls)
        self.setCentralWidget(central)
        self.readout = QtWidgets.QLabel()
        self.statusBar().addWidget(self.readout, 1)

    # -- public ---------------------------------------------------------------

    def set_frame(self, frame: np.ndarray | None, pixel_size: tuple[float | None, float | None], unit: str,
                  title: str, note: str = "") -> None:
        """Show the spectrum of *frame* (2D; None clears the window).  *pixel_size*: (x, y) of the frame's pixels
        (of the binned pixels for a binned frame; None: unknown), *unit* (e.g. "µm"), *title* for the window
        title, *note* for the info line (e.g. "bin 2 × 2", "crop rectangle").  Returns at once; the same pixels
        again (the same array, or a read-only view of the same memory) are not computed again."""
        self._gen += 1
        self.setWindowTitle(f"FFT — {title}" if title else "FFT")
        self._title = title or ""
        if frame is None:
            self._clear_gen = self._gen
            self._frame, self._pending, self._dirty = None, False, False
            self._shown, self._shown_info, self._mouse = None, _Info(), None
            self.view.clear()
            self.view.viewport().update()
            self._guide.hide()
            self.info.setText("")
            self.info.setToolTip("")
            self.readout.setText("")
            self.save_button.setEnabled(False)
            return
        frame = np.asarray(frame)
        if frame.ndim == 1:
            frame = frame[None, :]
        if frame.ndim != 2 or frame.size == 0:
            raise ValueError(f"set_frame takes a 2D frame, not shape {frame.shape}")
        px, py = tuple(pixel_size) if pixel_size is not None else (None, None)
        info = _Info(_size(px), _size(py), unit or "µm", note or "")
        same = _same_array(frame, self._frame)
        self._frame, self._info = frame, info
        if same and not self._pending:
            # the same pixels: their spectrum is shown or being computed; only what is said about it may change
            if self._shown is not None and _same_array(frame, self._shown.frame):
                self._shown_info = info
                self._update_info()
                self._refresh_readout()
            return
        self._pending = True
        self._kick()

    def unbinned(self) -> bool:
        """The main window should give the frame of the stack's own pixels (Unbinned pixels on, and available)."""
        return self.unbinned_box.isEnabled() and self.unbinned_box.isChecked()

    def set_unbinned_available(self, on: bool) -> None:
        """Unbinned pixels can be chosen (the 2D view bins its pixels) or not."""
        self.unbinned_box.setEnabled(bool(on))
        self.unbinned_box.setToolTip("The spectrum of the stack's own pixels, not of the binned frame" if on else
                                     "The spectrum of the stack's own pixels: only while the 2D view bins pixels")

    def set_guide_bin(self, f: int) -> None:
        """A dashed circle at the Nyquist frequency of f × f binned pixels (radius n / 2f), for a spectrum of
        unbinned pixels while the 2D view bins them by f; f <= 1: no circle."""
        try:
            self._guide_bin = max(1, int(f))
        except (TypeError, ValueError):
            self._guide_bin = 1
        self._update_guide()

    def refresh(self) -> None:
        """Compute the current frame again (e.g. after max_side changed)."""
        if self._frame is not None:
            self._pending = True
            self._kick()

    def busy(self) -> bool:
        """A spectrum is being computed, or waits to be (while the window is shown)."""
        return self._job is not None or ((self._pending or self._dirty) and self._can_compute())

    def spectrum(self) -> np.ndarray | None:
        """The shown spectrum (n x n log10 power), None if there is none."""
        return None if self._shown is None else self._shown.spectrum

    def image(self) -> QtGui.QImage:
        """The spectrum as shown (n × n pixels, lookup table and levels; no guide circle) as an RGB32 image, a null
        image when there is none."""
        if self._shown is None or self._shown.image is None:
            return QtGui.QImage()
        img = QtGui.QImage(self._shown.image)
        img.setColorTable(COLOR_TABLES[self._lut_name()])
        return img.convertToFormat(QtGui.QImage.Format_RGB32)

    def save_png(self, path: str | None = None) -> bool:
        """Save image() as PNG to *path* (None: ask with a file dialog); True if written."""
        if self._shown is None:
            return False
        if path is None:
            stem = re.sub(r'[\\/:*?"<>|]+', "_", self._title).strip(" ._") or "spectrum"
            start = os.path.join(self.save_dir, f"{stem}_FFT.png") if self.save_dir else f"{stem}_FFT.png"
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save spectrum", start, "PNG (*.png)")
            if not path:
                return False
            self.save_dir = os.path.dirname(path)
        return bool(self.image().save(path, "PNG"))

    def readout_at(self, u: float, v: float) -> str:
        """The readout for scene point (u, v) of the view: the pixel under it ("" outside the spectrum)."""
        r = self._shown
        if r is None or r.spectrum is None:
            return ""
        col, row = math.floor(u), math.floor(v)
        if not (0 <= col < r.n and 0 <= row < r.n):
            return ""
        info = self._shown_info
        has_size = info.px is not None or info.py is not None
        c = spectrum_coords(col + 0.5, row + 0.5, r.n, info.px, info.py)
        return format_readout(c, float(r.spectrum[row, col]), (info.unit or "µm") if has_size else None)

    def stop(self) -> None:
        """Wait for the spectrum being computed (well under a second) and take its result; starts nothing new."""
        if self._job is not None:
            self._job.wait()
            self._collect()

    # -- computing ------------------------------------------------------------

    def _can_compute(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def _wanted_levels(self) -> tuple[float, float] | None:
        if self.auto.isChecked():
            return None if self._shown is None else self._shown.auto
        lo, hi = self.min_spin.value(), self.max_spin.value()
        return lo, (hi if hi > lo else lo + 0.01)

    def _kick(self) -> None:
        """Start the next job when none is running: the newest frame, else new levels for the shown spectrum."""
        if self._job is not None or not self._can_compute():
            return
        if self._pending and self._frame is not None:
            job = _Job(self._gen, frame=self._frame, info=self._info, window=self.hann.isChecked(),
                       max_side=int(self.max_side), levels=None if self.auto.isChecked() else self._wanted_levels())
            self._pending = self._dirty = False
        elif self._dirty and self._shown is not None and self._wanted_levels() is not None:
            job = _Job(self._shown.gen, spectrum=self._shown.spectrum, levels=self._wanted_levels())
            self._dirty = False
        else:
            self._pending = self._dirty = False
            return
        for t in list(_THREADS):
            if t.isFinished():
                _THREADS.discard(t)
        t = SpectrumThread(job)
        t.finished.connect(self._job_finished)
        _THREADS.add(t)
        self._job = t
        t.start(QtCore.QThread.LowPriority)

    @QtCore.pyqtSlot()
    def _job_finished(self) -> None:
        if self._collect():
            self._kick()

    def _collect(self) -> bool:
        """Take the result of the finished job (False if none has finished: a late signal of an earlier one)."""
        t = self._job
        if t is None or t.isRunning():
            return False
        t.wait()
        self._job = None
        _THREADS.discard(t)
        res, t.result = t.result, None
        if res is not None and res.gen > self._clear_gen:
            self._show(res)
        return True

    def _show(self, res: _Result) -> None:
        if res.error:
            self.info.setText(f"No spectrum: {res.error}")
            self.info.setToolTip(self.info.text())
            if _same_array(res.frame, self._frame) and not self._pending:
                self._frame = None             # the same frame given again is tried again
            return
        if res.frame is None:                  # new levels for the shown spectrum
            if self._shown is None or res.spectrum is not self._shown.spectrum:
                return
            self._shown.image, self._shown.levels = res.image, res.levels
            self._update_pixmap(False)
            self._levels_changed()
            return
        reset = self._shown is None or self._shown.n != res.n or self.view.image_size() != (res.n, res.n)
        self._shown = res
        self._shown_info = self._info if _same_array(res.frame, self._frame) else res.info
        self._computed += 1
        if self.auto.isChecked() and res.auto is not None:
            self._set_spins(res.auto)
        self._update_pixmap(reset)
        self._update_info()
        self._update_guide()
        self._refresh_readout()
        self.save_button.setEnabled(True)
        self._levels_changed()

    # -- display --------------------------------------------------------------

    def _lut_name(self) -> str:
        name = self.lut.currentText()
        return name if name in COLOR_TABLES else "Gray"

    def _update_pixmap(self, reset: bool) -> None:
        img = self._shown.image
        img.setColorTable(COLOR_TABLES[self._lut_name()])
        self.view.set_pixmap(QtGui.QPixmap.fromImage(img), reset)

    def _update_info(self) -> None:
        r, info = self._shown, self._shown_info
        if r is None:
            return
        y0, y1, x0, x1 = r.region
        w, h = x1 - x0, y1 - y0
        parts = [f"{w} × {h} → n {r.n}"]
        if info.px is not None or info.py is not None:
            px, py = info.px or info.py, info.py or info.px
            size = _num(px) if abs(px - py) <= 1e-9 * max(px, py) else f"{_num(px)} × {_num(py)}"
            parts.append(f"pixel {size} {info.unit}")
        if (h, w) != tuple(r.shape):
            parts.append(f"centre {w} × {h} of {r.shape[1]} × {r.shape[0]}")
        if not r.window:
            parts.append("no window")
        if info.note:
            parts.append(info.note)
        if self._guide.isVisible():
            parts.append(f"dashed circle: Nyquist of bin {self._guide_bin} × {self._guide_bin}")
        text = " · ".join(parts)
        self.info.setText(text)
        self.info.setToolTip(text)

    def _update_guide(self) -> None:
        r = self._shown
        visible = r is not None and self._guide_bin > 1
        if visible:
            rad = r.n / (2.0 * self._guide_bin)
            c = r.n // 2 + 0.5
            self._guide.setRect(QtCore.QRectF(c - rad, c - rad, 2 * rad, 2 * rad))
            self._guide.setToolTip(f"Nyquist frequency of {self._guide_bin} × {self._guide_bin} binned pixels")
        if visible != self._guide.isVisible():
            self._guide.setVisible(visible)
            self._update_info()

    def _set_spins(self, levels: tuple[float, float]) -> None:
        with QtCore.QSignalBlocker(self.min_spin), QtCore.QSignalBlocker(self.max_spin):
            self.min_spin.setValue(levels[0])
            self.max_spin.setValue(levels[1])

    def _levels_changed(self) -> None:
        """Map the shown spectrum again if the levels wanted are not those of its image."""
        if self._shown is None:
            return
        want = self._wanted_levels()
        if want is not None and want != tuple(self._shown.levels):
            self._dirty = True
            self._kick()

    def _levels_edited(self, *_) -> None:
        if self.auto.isChecked():
            with QtCore.QSignalBlocker(self.auto):
                self.auto.setChecked(False)
        self._levels_changed()

    def _auto_toggled(self, on: bool) -> None:
        if on and self._shown is not None and self._shown.auto is not None:
            self._set_spins(self._shown.auto)
        self._levels_changed()

    def _lut_changed(self, name: str) -> None:
        if self._settings is not None and name in LUTS:
            self._settings.setValue("fft_lut", name)
        if self._shown is not None and self._shown.image is not None:
            self._update_pixmap(False)

    def _save_clicked(self, *_) -> None:
        self.save_png()

    def _hann_toggled(self, on: bool) -> None:
        if self._settings is not None:
            self._settings.setValue("fft_hann", bool(on))
        self.refresh()

    # -- mouse ----------------------------------------------------------------

    def _on_mouse(self, x: float, y: float) -> None:
        self._mouse = (x, y)
        self.readout.setText(self.readout_at(x, y))

    def _on_mouse_left(self) -> None:
        self._mouse = None
        self.readout.setText("")

    def _refresh_readout(self) -> None:
        if self._mouse is not None:
            self.readout.setText(self.readout_at(*self._mouse))

    # -- events ---------------------------------------------------------------

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self._kick_later.start()

    def changeEvent(self, ev) -> None:
        super().changeEvent(ev)
        if ev.type() == QtCore.QEvent.WindowStateChange and hasattr(self, "_kick_later"):
            self._kick_later.start()    # restored from minimised: the frame given meanwhile

    def closeEvent(self, ev) -> None:
        self.stop()
        if self._settings is not None:
            self._settings.setValue("fft_geometry", self.saveGeometry())
        super().closeEvent(ev)
        if ev.isAccepted():
            _CLOSING.add(self)
            QtCore.QTimer.singleShot(0, lambda w=self: _CLOSING.discard(w))
            self.closed.emit()
