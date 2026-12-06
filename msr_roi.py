# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""
msr_roi.py -- statistics of the measure rectangle, and its mean intensity along T or Z.

The measure rectangle (msr_widgets.CropRect: centre, size and tilt in image pixels) covers the pixels whose centres
lie inside it.  region_stats measures them on the 2D frame as shown, projections included but not binned, as
ImageJ's Analyze > Measure: pixels, area, mean, SD (n - 1), minimum, maximum, sum and saturated pixels.
region_trace is the mean of the region in every plane along one axis (Image > Stacks > Plot Z-axis Profile),
reading only the region's bounding box of each plane.  TraceWindow plots the traces of several channels, with
ΔF/F0, and saves them as CSV; StatsTable shows the statistics of the channels.

numpy only up to the widgets; TraceWindow needs pyqtgraph, imported when the first one is made.
"""

from __future__ import annotations

import csv
import io
import math
import time
from dataclasses import dataclass

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from msr_process import FrameSpec, RegionArray, describe, make_frame
from msr_widgets import CropRect

DASH = "—"
STAT_LABELS = ("Pixels", "Area", "Mean", "SD", "Min", "Max", "Sum", "Saturated")
STAT_TIPS = {
    "Pixels": "Pixels whose centres lie inside the rectangle",
    "Area": "Pixels × pixel area",
    "Mean": "Mean of the pixel values (pixels without data left out)",
    "SD": "Sample standard deviation (n − 1), as ImageJ",
    "Min": "Smallest pixel value",
    "Max": "Largest pixel value, and how many pixels have it when more than one",
    "Sum": "Sum of the pixel values (ImageJ's RawIntDen)",
    "Saturated": "Pixels at or above the full scale of the data type (65535 for 16 bits)",
}
_EPS = 1e-9            # a pixel centre this close to an edge of a tilted rectangle is inside (as CropRect.contains)
_CHUNK = 1 << 17       # pixels per block of region_stats (a float64 buffer of 1 MB stays in the cache)


# -----------------------------------------------------------------------------
# the region
# -----------------------------------------------------------------------------

def _axis_aligned(rect: CropRect) -> CropRect | None:
    """*rect* as an untilted rectangle when its tilt is a multiple of 90° (sides swapped at 90° and 270°), else
    None."""
    if not rect.tilted():
        return rect
    a = rect.angle % 180.0
    if abs(a - 90.0) <= 1e-9:
        return CropRect(rect.cx, rect.cy, rect.h, rect.w, 0.0)
    if a <= 1e-9 or a >= 180.0 - 1e-9:
        return CropRect(rect.cx, rect.cy, rect.w, rect.h, 0.0)
    return None


def region_mask(rect: CropRect | None, h: int, w: int) -> tuple[slice, slice, np.ndarray | None]:
    """(rows, cols, mask) of the region of *rect* in an image of h x w pixels: the bounding box clipped to the
    image, and a boolean mask over that box of the pixels whose centres lie inside the rectangle (edges included).
    mask None = the whole box: no rectangle (the whole frame), an untilted one (CropRect.slices, so the region is
    exactly crop_plane's; a tilt of 90°, 180° or 270° counts as untilted, sides swapped at 90° and 270°), or a
    tilted one whose box is all inside.  An empty region has zero-size slices."""
    h, w = int(h), int(w)
    if rect is None:
        return slice(0, h), slice(0, w), None
    straight = _axis_aligned(rect)
    if straight is not None:
        rows, cols = straight.slices(w, h)
        return rows, cols, None
    a = math.radians(rect.angle)
    c, s = math.cos(a), math.sin(a)
    hw, hh = rect.w / 2.0, rect.h / 2.0
    ys = rect.corners()[:, 1]
    r0 = min(max(math.ceil(float(ys.min()) - 0.5 - _EPS), 0), h)
    r1 = min(max(math.floor(float(ys.max()) - 0.5 + _EPS) + 1, r0), h)
    if r1 <= r0:
        return slice(r0, r0), slice(0, 0), None
    # every row of pixel centres crosses the rectangle in one interval of x: u = dx c + dy s, v = -dx s + dy c
    dy = np.arange(r0, r1, dtype=np.float64) + 0.5 - rect.cy
    lo = np.full(dy.shape, -np.inf)
    hi = np.full(dy.shape, np.inf)
    for k, lim, e0 in ((c, hw, dy * s), (-s, hh, dy * c)):   # |u| <= w / 2 and |v| <= h / 2, as |dx k + e0| <= lim
        if abs(k) > 1e-12:
            p, q = (-lim - e0) / k, (lim - e0) / k
            np.maximum(lo, np.minimum(p, q), out=lo)
            np.minimum(hi, np.maximum(p, q), out=hi)
        else:                                       # that side is parallel to the rows: all or nothing
            lo[np.abs(e0) > lim + _EPS] = np.inf
    with np.errstate(invalid="ignore"):
        clo = np.ceil(rect.cx + lo - 0.5 - _EPS)
        chi = np.floor(rect.cx + hi - 0.5 + _EPS)
    clo = np.clip(np.nan_to_num(clo, nan=w, posinf=w, neginf=0), 0, w).astype(np.int64)
    chi = np.clip(np.nan_to_num(chi, nan=-1, posinf=w - 1, neginf=-1), -1, w - 1).astype(np.int64)
    full = np.flatnonzero(chi >= clo)
    if not full.size:
        return slice(r0, r0), slice(0, 0), None
    first, last = int(full[0]), int(full[-1]) + 1
    clo, chi = clo[first:last], chi[first:last]
    inside = chi >= clo
    c0, c1 = int(clo[inside].min()), int(chi[inside].max()) + 1
    cols = np.arange(c0, c1, dtype=np.int64)
    mask = (cols >= clo[:, None]) & (cols <= chi[:, None])
    rows = slice(r0 + first, r0 + last)
    return rows, slice(c0, c1), (None if mask.all() else mask)


def rect_text(rect: CropRect | None, h: int, w: int, pixel_size: float | None = None, unit: str = "µm") -> str:
    """Short text of the region, e.g. "centre 120.5, 80 px · 40 × 30 px · tilt 15°" ("whole frame" without a
    rectangle)."""
    if rect is None:
        return f"whole frame, {int(w)} × {int(h)} px"
    g = lambda v: f"{round(float(v), 2):g}"   # noqa: E731
    text = f"centre {g(rect.cx)}, {g(rect.cy)} px · {g(rect.w)} × {g(rect.h)} px"
    if pixel_size:
        text += f" ({rect.w * pixel_size:.4g} × {rect.h * pixel_size:.4g} {unit})"
    if rect.tilted():
        text += f" · tilt {g(rect.angle)}°"
    return text


# -----------------------------------------------------------------------------
# statistics
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class RegionStats:
    """Statistics of a region (as ImageJ's Measure).  n: pixels in the region; finite: those with a finite value
    (the others, NaN where a mosaic has no data, are left out of all values); area: n x pixel area (None without
    a pixel size); sd: sample SD (n - 1; 0 for one pixel); min, max and total are ints for integer data; mean,
    sd, min and max are NaN without a finite pixel.  saturated: pixels at or above *saturation* (None without a
    level); at_max: pixels equal to max."""
    n: int
    area: float | None
    mean: float
    sd: float
    min: float
    max: float
    total: float
    saturated: int | None
    saturation: float | None
    at_max: int
    finite: int

    @property
    def saturated_fraction(self) -> float | None:
        """Saturated pixels per finite pixel (0 .. 1), None without a level or a finite pixel."""
        if self.saturated is None or not self.finite:
            return None
        return self.saturated / self.finite


def saturation_level(dtype) -> float | None:
    """The full scale of an integer data type (255 for uint8, 65535 for uint16, ...), None for floats."""
    dt = np.dtype(dtype)
    if dt == np.bool_:
        return 1.0
    if np.issubdtype(dt, np.integer):
        return float(np.iinfo(dt).max)
    return None


def frame_saturation(dtype, spec: FrameSpec | None = None) -> float | None:
    """The saturation level of a frame made with *spec* from a stack of *dtype*: its full scale when every
    projection is a maximum or minimum (a pixel then is one pixel of the stack); None for float data and for
    mean, sum and SD projections (binning does not count: statistics are of unbinned frames)."""
    if spec is not None and any(p.mode not in ("max", "min") for p in spec.projections):
        return None
    return saturation_level(dtype)


def region_stats(frame: np.ndarray, rect: CropRect | None, saturation: float | None = None,
                 pixel_area: float | None = None) -> RegionStats:
    """Statistics of the pixels of *frame* (Y, X) in *rect* (None: the whole frame); see RegionStats.
    *saturation*: the level that counts as saturated (saturation_level / frame_saturation), None for none;
    *pixel_area*: area of one pixel (unit²) for the area.  One pass over the region in blocks: no copy of the
    frame, float64 sums (exact for integer data), the variance about a shift near the mean."""
    frame = np.asarray(frame)
    if frame.ndim != 2:
        raise ValueError(f"region_stats needs a 2D frame, not {frame.ndim}D")
    h, w = frame.shape
    rows, cols, mask = region_mask(rect, h, w)
    return _box_stats(frame[rows, cols], mask, saturation, pixel_area)


def region_stats_at(arr, idx: tuple, rect: CropRect | None, spec: FrameSpec | None,
                    saturation: float | None = None, pixel_area: float | None = None) -> RegionStats:
    """region_stats of the frame of *arr* at *idx* made with *spec* (without binning), reading and projecting
    only the region's bounding box (msr_process.RegionArray): cheaper than the whole frame when it is not at
    hand, e.g. a small region of a projection that is shown binned."""
    h, w = arr.shape[-2:]
    rows, cols, mask = region_mask(rect, h, w)
    if rows.stop <= rows.start or cols.stop <= cols.start:
        return _box_stats(np.zeros((0, 0), arr.dtype), None, saturation, pixel_area)
    sub = RegionArray(arr, rows.start, rows.stop, cols.start, cols.stop)
    box = make_frame(sub, tuple(int(i) for i in idx), (spec or FrameSpec()).unbinned())
    return _box_stats(np.asarray(box), mask, saturation, pixel_area)


def _box_stats(box: np.ndarray, mask: np.ndarray | None, saturation: float | None,
               pixel_area: float | None) -> RegionStats:
    """region_stats of the pixels of *box* under *mask* (None: all)."""
    if box.dtype == np.bool_:
        box = box.view(np.uint8)
    n = int(box.size if mask is None else np.count_nonzero(mask))
    area = n * float(pixel_area) if pixel_area else None
    sat = None if saturation is None else float(saturation)
    nan = float("nan")
    if n == 0:
        return RegionStats(0, area, nan, nan, nan, nan, 0, None if sat is None else 0, sat, 0, 0)
    integer = box.dtype.kind in "iu"
    acc = np.uint64 if box.dtype.kind == "u" else np.int64
    buf = np.empty(min(_CHUNK, n) + max(box.shape[1], 1), np.float64)
    step = max(1, _CHUNK // max(box.shape[1], 1))
    shift = None
    fin = 0
    s1 = s2 = 0.0
    tot_int = 0
    vmin = vmax = None
    at_max = 0
    n_sat = 0
    for r in range(0, box.shape[0], step):
        v = box[r:r + step]
        v = v[mask[r:r + step]] if mask is not None else v.reshape(-1)
        if not integer:
            ok = np.isfinite(v)
            if not ok.all():
                v = v[ok]
        k = v.size
        if not k:
            continue
        if shift is None:            # near the mean: the single-pass variance loses nothing to cancellation
            shift = float(np.add.reduce(v, dtype=np.float64)) / k
        d = buf[:k]
        np.subtract(v, shift, out=d, dtype=np.float64)
        s1 += float(np.add.reduce(d))
        s2 += float(np.dot(d, d))
        fin += k
        if integer:
            tot_int += int(np.add.reduce(v, dtype=acc))
        lo_, hi_ = v.min(), v.max()
        if vmin is None or lo_ < vmin:
            vmin = lo_
        if vmax is None or hi_ > vmax:
            vmax, at_max = hi_, int(np.count_nonzero(v == hi_))
        elif hi_ == vmax:
            at_max += int(np.count_nonzero(v == hi_))
        if sat is not None:
            n_sat += int(np.count_nonzero(v >= sat))
    if not fin:
        return RegionStats(n, area, nan, nan, nan, nan, 0, None if sat is None else 0, sat, 0, 0)
    if integer:
        mean = tot_int / fin
        total, vmin, vmax = tot_int, int(vmin), int(vmax)
    else:
        mean = shift + s1 / fin
        total, vmin, vmax = shift * fin + s1, float(vmin), float(vmax)
    sd = math.sqrt(max(s2 - s1 * s1 / fin, 0.0) / (fin - 1)) if fin > 1 else 0.0
    return RegionStats(n, area, float(mean), sd, vmin, vmax, total, None if sat is None else n_sat, sat, at_max,
                       fin)


def _num(x, digits: int = 5) -> str:
    """*x* with *digits* significant digits, without an exponent for large values (123457, not 1.2346e+05)."""
    if x is None:
        return DASH
    x = float(x)
    if not math.isfinite(x):
        return DASH
    s = f"{x:.{digits}g}"
    if "e+" in s and abs(x) < 1e15:
        s = f"{x:.0f}"
    return s


def _value(x, integer: bool, digits: int = 5) -> str:
    if x is None or not math.isfinite(float(x)):
        return DASH
    if integer and float(x).is_integer():
        return str(int(x))
    return _num(x, digits)


def _percent(p: float) -> str:
    if p >= 10:
        return f"{p:.1f}"
    if p >= 0.01:
        return f"{p:.2f}"
    return "< 0.01"


def format_stats(st: RegionStats, unit: str = "µm", integer: bool = True) -> list[tuple[str, str]]:
    """(label, value) pairs of *st* for a small table: Pixels, Area, Mean, SD, Min, Max, Sum, Saturated (e.g.
    "0.02 % (12 px at 65535)"; "—" without a level).  *integer*: the data are integers (min, max and sum without
    decimals)."""
    pixels = f"{st.n:,}"
    if st.finite < st.n:
        pixels += f" ({st.finite:,} with data)"
    area = DASH if st.area is None else f"{_num(st.area, 4)} {unit}²"
    vmax = _value(st.max, integer)
    if st.at_max > 1 and vmax != DASH:
        vmax += f" ({st.at_max:,} px)"
    if not st.finite:
        total = DASH
    elif integer and float(st.total).is_integer():
        total = f"{int(st.total):,}"
    else:
        total = _num(st.total, 6)
    if st.saturated is None or st.saturation is None or not st.finite:
        saturated = DASH
    else:
        level = _value(st.saturation, True)
        if st.saturated == 0:
            saturated = f"none at {level}"
        else:
            saturated = f"{_percent(100.0 * st.saturated / st.finite)} % ({st.saturated:,} px at {level})"
    return [("Pixels", pixels), ("Area", area), ("Mean", _num(st.mean)), ("SD", _num(st.sd)),
            ("Min", _value(st.min, integer)), ("Max", vmax), ("Sum", total), ("Saturated", saturated)]


def stats_label(st: RegionStats) -> str:
    """One line for next to the rectangle, e.g. "mean 1234.6 ± 12.35 · 4,096 px" ("" without a finite pixel)."""
    if not st.finite:
        return ""
    return f"mean {_num(st.mean)} ± {_num(st.sd, 4)} · {st.n:,} px"


def _plain(x) -> str:
    """A value for a spreadsheet cell: "" for none, integers without decimals, else 10 significant digits."""
    if x is None:
        return ""
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    x = float(x)
    if not math.isfinite(x):
        return ""
    if x.is_integer() and abs(x) < 2.0 ** 53:
        return str(int(x))
    return f"{x:.10g}"


TSV_COLUMNS = ("Channel", "Pixels", "Area ({unit}²)", "Mean", "SD", "Min", "Max", "Sum", "Saturated (px)",
               "Saturated (%)", "Saturation level", "Pixels at max", "Pixels with data")


def stats_tsv(rows: list[tuple[str, RegionStats]], unit: str) -> str:
    """A header line and one tab-separated line per (channel name, statistics), for the clipboard."""
    lines = ["\t".join(c.format(unit=unit) for c in TSV_COLUMNS)]
    for name, st in rows:
        frac = st.saturated_fraction
        cells = [" ".join(str(name).split()), _plain(st.n), _plain(st.area), _plain(st.mean), _plain(st.sd),
                 _plain(st.min), _plain(st.max), _plain(st.total) if st.finite else "", _plain(st.saturated),
                 "" if frac is None else _plain(100.0 * frac), _plain(st.saturation), _plain(st.at_max),
                 _plain(st.finite)]
        lines.append("\t".join(cells))
    return "\n".join(lines) + "\n"


# -----------------------------------------------------------------------------
# the trace along T or Z
# -----------------------------------------------------------------------------

class _Cancelled(Exception):
    """region_trace was cancelled while reading a plane (caught there: it returns None)."""


class _Polled:
    """*arr* whose reads poll *cancel* first: a projection over many planes stops within one plane."""

    def __init__(self, arr, cancel):
        self.arr, self.cancel = arr, cancel
        self.shape, self.dtype, self.ndim = arr.shape, arr.dtype, arr.ndim

    def __getitem__(self, idx):
        if self.cancel():
            raise _Cancelled
        return self.arr[idx]


def _region_mean(frame: np.ndarray, mask: np.ndarray | None) -> float:
    """NaN-aware mean of *frame* (under *mask*), float64 sums."""
    v = frame if mask is None else frame[mask]
    if not v.size:
        return float("nan")
    total = float(np.add.reduce(v, axis=None, dtype=np.float64))
    if v.dtype.kind in "biu" or math.isfinite(total):
        return total / v.size
    ok = np.isfinite(v)
    k = int(np.count_nonzero(ok))
    return float(np.add.reduce(v[ok], dtype=np.float64)) / k if k else float("nan")


def region_trace(arr, idx: tuple, axis: int, rect: CropRect | None, spec: FrameSpec | None,
                 progress=None, cancel=None) -> np.ndarray | None:
    """Mean of the region of *rect* (None: the whole frame) in every plane along leading axis *axis* of *arr*
    (any array indexed by a tuple, (..., Y, X)), float64, NaN-aware (NaN where a plane has no finite pixel).
    The other leading axes are at *idx* (one int per leading axis; idx[axis] is ignored), the frames made with
    *spec* without binning and without a projection over *axis* itself (spec.unbinned().without_axis(axis));
    only the region's bounding box of each plane is read (msr_process.RegionArray).  progress(done, total) is
    called at most every 50 ms and once at the end; cancel() -> bool is polled before every plane read: the
    result is then None."""
    shape = tuple(int(s) for s in arr.shape)
    lead = len(shape) - 2
    axis = int(axis)
    if lead < 1 or not 0 <= axis < lead:
        raise ValueError(f"no leading axis {axis} in an array of shape {shape}")
    pos = [int(i) for i in idx]
    if len(pos) != lead:
        raise ValueError(f"index {tuple(idx)} does not fit an array of shape {shape}")
    n = shape[axis]
    out = np.full(n, np.nan)
    rows, cols, mask = region_mask(rect, shape[-2], shape[-1])
    if rows.stop <= rows.start or cols.stop <= cols.start:
        if progress is not None:
            progress(n, n)
        return out
    src = RegionArray(arr, rows.start, rows.stop, cols.start, cols.stop)
    if cancel is not None:
        src = _Polled(src, cancel)
    spec = (spec or FrameSpec()).unbinned().without_axis(axis)
    last = time.monotonic()
    try:
        for k in range(n):
            if cancel is not None and cancel():
                return None
            pos[axis] = k
            out[k] = _region_mean(make_frame(src, tuple(pos), spec), mask)
            if progress is not None:
                now = time.monotonic()
                if k + 1 == n or now - last >= 0.05:
                    last = now
                    progress(k + 1, n)
    except _Cancelled:
        return None
    return out


def trace_x(letter: str, n: int, times=None, z_step: float | None = None) -> tuple[np.ndarray, str]:
    """(x, x label) of a trace of *n* planes along axis *letter*: T with frame *times* (s; used when there are n
    of them, finite and increasing) -> time since the first frame, "t (s)"; Z with *z_step* (µm) -> z from the
    first plane, "z (µm)"; else the plane number 1 .. n ("frame" for T, "plane" for Z)."""
    n = int(n)
    if letter == "T" and times is not None:
        ts = np.asarray(times, dtype=np.float64)
        if ts.size == n and n > 1 and np.all(np.isfinite(ts)) and np.all(np.diff(ts) >= 0) and ts[-1] > ts[0]:
            return ts - ts[0], "t (s)"
    if letter == "Z" and z_step:
        return np.arange(n, dtype=np.float64) * float(z_step), "z (µm)"
    label = {"T": "frame", "Z": "plane"}.get(letter, f"{letter} index")
    return np.arange(1, n + 1, dtype=np.float64), label


def trace_meta(axes: str, shape: tuple, idx: tuple, axis: int, spec: FrameSpec | None) -> list[str]:
    """Lines saying what a trace is made of, for TraceWindow.request's *meta*: the axis, the other axes' planes
    and the projections (msr_process.describe)."""
    spec = (spec or FrameSpec()).without_axis(axis)
    lead = tuple(shape[:len(axes)])
    letter = axes[axis] if axis < len(axes) else "?"
    lines = [f"trace along {letter} ({lead[axis] if axis < len(lead) else '?'} planes)"]
    fixed = [f"{a} {int(i) + 1} of {n}" for j, (a, n, i) in enumerate(zip(axes, lead, idx))
             if j != axis and spec.projection_on(j) is None and n > 1]
    if fixed:
        lines.append("at " + ", ".join(fixed))
    text = describe(spec.unbinned(), axes, lead, tuple(idx))
    if text:
        lines.append(f"frames: {text}")
    if spec.bin > 1:
        lines.append(f"the view's binning ({spec.bin} × {spec.bin}) is not applied")
    return lines


def delta_f_over_f0(y: np.ndarray, a: int, b: int, background: float = 0.0) -> np.ndarray:
    """ΔF/F0 of trace *y*: (F - F0) / (F0 - background), F0 = mean of the finite values of frames a .. b
    (1-based, inclusive); all NaN when F0 is not above the background."""
    y = np.asarray(y, dtype=np.float64)
    a, b = max(1, int(a)), max(1, int(b))
    if b < a:
        a, b = b, a
    seg = y[a - 1:b]
    seg = seg[np.isfinite(seg)]
    f0 = float(seg.mean()) if seg.size else float("nan")
    den = f0 - float(background)
    if not math.isfinite(den) or den <= 0:
        return np.full(y.shape, np.nan)
    return (y - f0) / den


# -----------------------------------------------------------------------------
# statistics table
# -----------------------------------------------------------------------------

class StatsTable(QtWidgets.QTableWidget):
    """The statistics of the measure rectangle: a row per quantity (format_stats), a column per channel.  Ctrl+C
    and the context menu copy them as tab-separated text (stats_tsv)."""

    def __init__(self, parent=None):
        super().__init__(len(STAT_LABELS), 1, parent)
        self.setVerticalHeaderLabels(list(STAT_LABELS))
        for r, label in enumerate(STAT_LABELS):
            self.verticalHeaderItem(r).setToolTip(STAT_TIPS[label])
        self.horizontalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setDefaultSectionSize(self.fontMetrics().height() + 6)
        self.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setContextMenuPolicy(Qt.ActionsContextMenu)
        copy = QtWidgets.QAction("Copy", self)     # context menu; Ctrl+C is handled in keyPressEvent
        copy.triggered.connect(self.copy)
        self.addAction(copy)
        self.setToolTip("Statistics of the measure rectangle (right-click to copy)")
        self.rows: list[tuple[str, RegionStats]] = []
        self.unit = "µm"
        self.set_stats([])

    def set_stats(self, cols: list[tuple[str, RegionStats]], unit: str = "µm", integer=True) -> None:
        """Show (channel name, statistics) per column; *integer*: one bool for all columns or one per column."""
        self.rows, self.unit = list(cols), unit
        flags = list(integer) if isinstance(integer, (list, tuple)) else [bool(integer)] * len(cols)
        self.setColumnCount(max(1, len(cols)))
        self.horizontalHeader().setVisible(len(cols) > 1)
        if len(cols) > 1:
            self.setHorizontalHeaderLabels([name for name, _ in cols])
        for c in range(self.columnCount()):
            pairs = format_stats(cols[c][1], unit, flags[c]) if c < len(cols) else [(k, "") for k in STAT_LABELS]
            for r, (_, text) in enumerate(pairs):
                item = QtWidgets.QTableWidgetItem(text)
                item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                self.setItem(r, c, item)

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ShortcutOverride and ev.matches(QtGui.QKeySequence.Copy):
            ev.accept()          # Ctrl+C here copies the table, not what a window-wide Copy action copies
            return True
        return super().event(ev)

    def keyPressEvent(self, ev) -> None:
        if ev.matches(QtGui.QKeySequence.Copy):
            self.copy()
        else:
            super().keyPressEvent(ev)

    def tsv(self) -> str:
        return stats_tsv(self.rows, self.unit) if self.rows else ""

    def copy(self) -> None:
        if self.rows:
            QtWidgets.QApplication.clipboard().setText(self.tsv())


# -----------------------------------------------------------------------------
# trace window
# -----------------------------------------------------------------------------

pg = None   # pyqtgraph, imported by the first TraceWindow


def _pyqtgraph():
    global pg
    if pg is None:
        try:
            import pyqtgraph
        except ImportError as exc:
            raise ImportError("The trace plot needs pyqtgraph (pip install pyqtgraph).") from exc
        pg = pyqtgraph
    return pg


_TRACE_THREADS: set = set()   # running trace threads, also cancelled ones (no Qt parent: a window may close
                              # before they end, and a running QThread must not be destroyed)


def wait_trace_threads(ms: int = 10000) -> None:
    """Cancel the running trace threads and wait until they have stopped (before the application quits)."""
    threads = list(_TRACE_THREADS)
    for t in threads:
        t.cancel()
    for t in threads:
        t.wait(ms)


def _forget_thread(t) -> None:
    _TRACE_THREADS.discard(t)
    t.deleteLater()


class _TraceThread(QtCore.QThread):
    """The traces of a request's jobs, one after the other."""

    progress = QtCore.pyqtSignal(object, int, int)   # thread, planes done, planes in total
    result = QtCore.pyqtSignal(object, object)       # thread, list of traces / None (cancelled) / "error text"

    def __init__(self, jobs: list[dict]):
        super().__init__()
        self.jobs = list(jobs)
        self.request: dict | None = None
        self._cancel = False
        self._last = 0.0

    def cancel(self) -> None:
        self._cancel = True

    def _report(self, done: int, total: int) -> None:
        now = time.monotonic()
        if done >= total or now - self._last >= 0.05:
            self._last = now
            self.progress.emit(self, done, total)

    def run(self) -> None:
        try:
            sizes = [int(j["arr"].shape[int(j["axis"])]) for j in self.jobs]
            total = max(1, sum(sizes))
            base = 0
            out = []
            for job, n in zip(self.jobs, sizes):
                tr = region_trace(job["arr"], job["idx"], job["axis"], job.get("rect"), job.get("spec"),
                                  lambda k, _n, b=base: self._report(b + k, total), lambda: self._cancel)
                if tr is None or self._cancel:
                    self.result.emit(self, None)
                    return
                out.append(tr)
                base += n
            self.result.emit(self, out)
        except Exception as exc:  # shown in the window
            self.result.emit(self, f"{type(exc).__name__}: {exc}")
        finally:
            self.jobs = []


def _qcolor(color) -> QtGui.QColor:
    if isinstance(color, QtGui.QColor):
        return QtGui.QColor(color)
    if isinstance(color, str):
        return QtGui.QColor(color)
    return QtGui.QColor(*(int(v) for v in tuple(color)[:3]))


class TraceWindow(QtWidgets.QMainWindow):
    """Mean of the measure rectangle along T or Z, one curve per channel, with the current plane marked.
    request() computes the traces in a background thread (the latest request wins); a click on the plot asks
    to show the nearest plane (seekRequested).  Deleted when closed (closed is emitted first)."""

    seekRequested = QtCore.pyqtSignal(int)
    closed = QtCore.pyqtSignal()

    def __init__(self, settings: QtCore.QSettings | None = None, parent=None):
        pg = _pyqtgraph()
        super().__init__(parent)
        self.setWindowFlag(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Region trace")
        self.settings = settings
        self._thread: _TraceThread | None = None
        self._pending: dict | None = None
        self._req: dict | None = None             # the request whose traces are shown
        self._traces: list[np.ndarray] = []
        self._x = np.zeros(0)
        self._n = -1
        self._current: int | None = None
        self.curves: list = []

        pg.setConfigOptions(antialias=True, foreground="#c8c8cc")
        self.plot = pg.PlotWidget(background="#1c1c1f")
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.setLabel("left", "mean")
        self.plot.setLabel("bottom", "frame")
        for side in ("left", "bottom"):       # no "(x0.001)" scaling: ΔF/F0 and times read as they are
            self.plot.getPlotItem().getAxis(side).enableAutoSIPrefix(False)
        self.plot.setToolTip("Click to show that plane in the main window")
        self.legend = self.plot.addLegend(offset=(-6, 6), labelTextSize="9pt")
        self.current_line = pg.InfiniteLine(angle=90, movable=False,
                                            pen=pg.mkPen((255, 205, 50), width=1, style=Qt.DashLine))
        self.current_line.setZValue(-5)
        self.current_line.hide()
        self.plot.addItem(self.current_line, ignoreBounds=True)
        self.plot.scene().sigMouseClicked.connect(self._scene_clicked)
        self.plot.scene().sigMouseMoved.connect(self._scene_moved)

        self.dff = QtWidgets.QCheckBox("ΔF/F0")
        self.dff.setToolTip("(F − F0) / (F0 − background), F0 = mean of the frames chosen")
        self.f0_from = QtWidgets.QSpinBox()
        self.f0_to = QtWidgets.QSpinBox()
        for sb in (self.f0_from, self.f0_to):
            sb.setRange(1, 1)
            sb.setToolTip("F0: the mean of these frames (first and last, counted from 1)")
        self.background = QtWidgets.QDoubleSpinBox()
        self.background.setRange(-1e12, 1e12)
        self.background.setDecimals(2)
        self.background.setToolTip("Subtracted from F and F0, e.g. the mean of a region without cells")
        self.copy_button = QtWidgets.QPushButton("Copy")
        self.copy_button.setToolTip("Copy the traces as CSV text")
        self.save_button = QtWidgets.QPushButton("Save CSV…")
        self.save_button.setToolTip("Save the traces as CSV")
        opts = QtWidgets.QHBoxLayout()
        opts.addWidget(self.dff)
        self.f0_label = QtWidgets.QLabel("F0 frames")
        opts.addWidget(self.f0_label)
        opts.addWidget(self.f0_from)
        opts.addWidget(QtWidgets.QLabel("–"))
        opts.addWidget(self.f0_to)
        self.bg_label = QtWidgets.QLabel("Background")
        opts.addSpacing(8)
        opts.addWidget(self.bg_label)
        opts.addWidget(self.background)
        opts.addStretch(1)
        opts.addWidget(self.copy_button)
        opts.addWidget(self.save_button)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setMaximumHeight(14)
        self.cancel_button = QtWidgets.QPushButton("Cancel")
        self.cancel_button.setToolTip("Stop computing the traces")
        self.busy_row = QtWidgets.QWidget()
        busy = QtWidgets.QHBoxLayout(self.busy_row)
        busy.setContentsMargins(0, 0, 0, 0)
        busy.addWidget(QtWidgets.QLabel("Computing…"))
        busy.addWidget(self.progress_bar, 1)
        busy.addWidget(self.cancel_button)
        self.busy_row.hide()
        self._busy_timer = QtCore.QTimer(self)    # the progress row only for a request that takes a while
        self._busy_timer.setSingleShot(True)
        self._busy_timer.setInterval(200)
        self._busy_timer.timeout.connect(lambda: self.busy_row.setVisible(self._thread is not None))

        central = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(central)
        lay.setContentsMargins(8, 8, 8, 4)
        lay.addWidget(self.plot, 1)
        lay.addLayout(opts)
        lay.addWidget(self.busy_row)
        self.setCentralWidget(central)
        self.status = QtWidgets.QLabel()
        self.statusBar().addWidget(self.status, 1)

        self.dff.toggled.connect(self._options_changed)
        self.f0_from.valueChanged.connect(self._f0_changed)
        self.f0_to.valueChanged.connect(self._f0_changed)
        self.background.valueChanged.connect(self._options_changed)
        self.copy_button.clicked.connect(self.copy)
        self.save_button.clicked.connect(self.save_csv)
        self.cancel_button.clicked.connect(self.cancel)
        self._options_changed()

        geometry = settings.value("trace_geometry") if settings is not None else None
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(760, 460)

    # -- requests ----------------------------------------------------------------------------

    def request(self, jobs: list[dict], x: np.ndarray, x_label: str, title: str, meta: list[str] | None = None,
                file_hint: str | None = None) -> None:
        """Compute and plot the traces of *jobs* (dicts with name, color (hex or (r, g, b)), arr, idx, axis,
        rect, spec: region_trace's arguments) against *x* (one value per plane: s, µm or plane number; x_label
        e.g. "t (s)").  A running request is cancelled; the traces shown stay until the new ones are done.
        *meta*: lines for the CSV header (trace_meta); *file_hint*: suggested CSV path."""
        jobs = list(jobs)
        region = ""
        if jobs:
            sh = jobs[0]["arr"].shape
            region = rect_text(jobs[0].get("rect"), sh[-2], sh[-1])
        self._pending = {"jobs": jobs, "x": np.asarray(x, dtype=np.float64).reshape(-1), "x_label": str(x_label),
                         "title": str(title), "meta": [str(m) for m in (meta or [])], "file_hint": file_hint,
                         "names": [str(j.get("name", f"trace {i + 1}")) for i, j in enumerate(jobs)],
                         "colors": [_qcolor(j.get("color", "#ffffff")) for j in jobs], "region": region}
        if self._thread is not None:
            self._thread.cancel()          # its result starts the pending request
            return
        self._start_pending()

    def _start_pending(self) -> None:
        req, self._pending = self._pending, None
        if req is None:
            return
        jobs = req.pop("jobs")
        if not jobs:
            self._apply(req, [])
            return
        t = _TraceThread(jobs)
        t.request = req
        t.progress.connect(self._on_progress)
        t.result.connect(self._on_result)
        t.finished.connect(lambda t=t: _forget_thread(t))
        _TRACE_THREADS.add(t)
        app = QtWidgets.QApplication.instance()
        if app is not None and not getattr(app, "_msr_trace_wait", False):
            app._msr_trace_wait = True
            app.aboutToQuit.connect(wait_trace_threads)
        self._thread = t
        self.progress_bar.setRange(0, 0)
        self._busy_timer.start()
        t.start()

    def busy(self) -> bool:
        """A request is being computed or waits for the running one to stop."""
        return self._thread is not None or self._pending is not None

    def cancel(self) -> None:
        """Stop computing (the traces shown stay)."""
        self._pending = None
        if self._thread is not None:
            self._thread.cancel()

    def _on_progress(self, t, done: int, total: int) -> None:
        if t is self._thread:
            self.progress_bar.setRange(0, max(1, total))
            self.progress_bar.setValue(done)

    def _on_result(self, t, payload) -> None:
        if t is not self._thread:
            return
        self._thread = None
        if self._pending is not None:      # the latest request wins: this one's result is dropped
            self._start_pending()
            return
        self._busy_timer.stop()
        self.busy_row.hide()
        if isinstance(payload, str):
            self.status.setText(f"Could not compute the traces: {payload}")
        elif payload is None:
            self.status.setText("Cancelled" + (": the traces shown are of the previous request." if self._req else "."))
        else:
            self._apply(t.request, payload)

    def _apply(self, req: dict, traces: list[np.ndarray]) -> None:
        x = req["x"]
        n = max((tr.size for tr in traces), default=x.size)
        if x.size != n or not n:
            x = np.arange(1, n + 1, dtype=np.float64)
        same_x = self._x.shape == x.shape and np.array_equal(self._x, x, equal_nan=True)
        self._req = req
        self._x = x
        self._traces = [self._fit(np.asarray(tr, dtype=np.float64), n) for tr in traces]
        # a new region keeps a zoom along x; another axis or length shows everything again
        self.plot.getPlotItem().enableAutoRange(axis="y" if same_x else "xy")
        if n != self._n:
            self._n = n
            for sb in (self.f0_from, self.f0_to):
                sb.blockSignals(True)
                sb.setRange(1, max(1, n))
                sb.blockSignals(False)
            self.f0_from.blockSignals(True)
            self.f0_to.blockSignals(True)
            self.f0_from.setValue(1)
            self.f0_to.setValue(max(1, n // 10))
            self.f0_from.blockSignals(False)
            self.f0_to.blockSignals(False)
        self.setWindowTitle(req["title"] or "Region trace")
        self.plot.setLabel("bottom", req["x_label"])
        self.status.setText(req["region"])
        self._redraw()

    @staticmethod
    def _fit(tr: np.ndarray, n: int) -> np.ndarray:
        if tr.size == n:
            return tr
        out = np.full(n, np.nan)
        out[:min(n, tr.size)] = tr[:n]
        return out

    # -- plot --------------------------------------------------------------------------------

    def values(self) -> list[np.ndarray]:
        """The traces as plotted: the means, or ΔF/F0 when that is on."""
        if not self.dff.isChecked():
            return list(self._traces)
        a, b, bg = self.f0_from.value(), self.f0_to.value(), self.background.value()
        return [delta_f_over_f0(tr, a, b, bg) for tr in self._traces]

    def _redraw(self) -> None:
        for c in self.curves:
            self.plot.removeItem(c)
        self.curves = []
        self.legend.clear()
        if self._req is None:
            return
        n = self._x.size
        dots = 0 < n <= 60
        for name, color, y in zip(self._req["names"], self._req["colors"], self.values()):
            kw = {"symbol": "o", "symbolSize": 5, "symbolBrush": color, "symbolPen": None} if dots else {}
            curve = self.plot.plot(self._x, y, pen=pg.mkPen(color, width=2), name=name, connect="finite", **kw)
            self.curves.append(curve)
        self.plot.setLabel("left", "ΔF/F0" if self.dff.isChecked() else "mean")
        if self.dff.isChecked() and self._traces and all(not np.isfinite(v).any() for v in self.values()):
            self.status.setText("ΔF/F0: F0 is not above the background")
        self._place_current()

    def _options_changed(self, *_) -> None:
        on = self.dff.isChecked()
        for w in (self.f0_label, self.f0_from, self.f0_to, self.bg_label, self.background):
            w.setEnabled(on)
        if self._req is not None:
            self.status.setText(self._req["region"])
        if self.sender() is self.dff:
            self.plot.getPlotItem().enableAutoRange(axis="y")
        self._redraw()

    def _f0_changed(self, *_) -> None:
        if self.sender() is self.f0_from and self.f0_from.value() > self.f0_to.value():
            self.f0_to.blockSignals(True)
            self.f0_to.setValue(self.f0_from.value())
            self.f0_to.blockSignals(False)
        elif self.sender() is self.f0_to and self.f0_to.value() < self.f0_from.value():
            self.f0_from.blockSignals(True)
            self.f0_from.setValue(self.f0_to.value())
            self.f0_from.blockSignals(False)
        if self.dff.isChecked():
            self._redraw()

    def set_current(self, i: int) -> None:
        """Mark plane *i* (0-based; the main window's slider) with a vertical line."""
        self._current = None if i is None else int(i)
        self._place_current()

    def _place_current(self) -> None:
        i = self._current
        if i is not None and 0 <= i < self._x.size and math.isfinite(self._x[i]):
            self.current_line.setPos(float(self._x[i]))
            self.current_line.show()
        else:
            self.current_line.hide()

    def nearest(self, xv: float) -> int | None:
        """Index of the plane whose x is nearest to *xv*, None without traces."""
        if not self._x.size or not math.isfinite(xv):
            return None
        d = np.abs(self._x - xv)
        d[~np.isfinite(d)] = np.inf
        i = int(np.argmin(d))
        return i if math.isfinite(d[i]) else None

    def seek_x(self, xv: float) -> int | None:
        """The click handler in data coordinates: emits seekRequested with the nearest plane (returned)."""
        i = self.nearest(float(xv))
        if i is not None:
            self.seekRequested.emit(i)
        return i

    def _scene_clicked(self, ev) -> None:
        if ev.button() != Qt.LeftButton:
            return
        vb = self.plot.getPlotItem().getViewBox()
        pos = ev.scenePos()
        if vb.sceneBoundingRect().contains(pos):
            self.seek_x(vb.mapSceneToView(pos).x())

    def _scene_moved(self, pos) -> None:
        vb = self.plot.getPlotItem().getViewBox()
        if self._req is None or not vb.sceneBoundingRect().contains(pos):
            return
        i = self.nearest(vb.mapSceneToView(pos).x())
        if i is None:
            return
        label = self._req["x_label"].split(" (")[0]
        vals = "   ".join(f"{name} {_num(y[i])}" for name, y in zip(self._req["names"], self.values()))
        self.status.setText(f"{label} {_num(self._x[i])} (plane {i + 1})   {vals}")

    # -- output ------------------------------------------------------------------------------

    def csv_text(self) -> str:
        """The traces as CSV: '#' lines (title, region unless a meta line starts with "region", meta, ΔF/F0
        settings), a header row, then index (from 1), x and one column per trace (and per ΔF/F0 trace when that
        is on).  "" before the first traces."""
        req = self._req
        if req is None:
            return ""
        lines = [f"# {req['title']}"] if req["title"] else []
        if req["region"] and not any(m.lower().startswith("region") for m in req["meta"]):
            lines.append(f"# region: {req['region']}")
        lines += [f"# {m}" for m in req["meta"]]
        dff = self.dff.isChecked()
        a, b, bg = self.f0_from.value(), self.f0_to.value(), self.background.value()
        if dff:
            lines.append(f"# ΔF/F0 = (F − F0) / (F0 − background), F0 = mean of frames {a}–{b}, "
                         f"background {bg:g}")
        lines = [" ".join(line.split()) for line in lines]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        names = req["names"]
        w.writerow(["index", req["x_label"]] + names + ([f"ΔF/F0 {nm}" for nm in names] if dff else []))
        cols = list(self._traces)
        if dff:
            cols += [delta_f_over_f0(tr, a, b, bg) for tr in self._traces]
        for i in range(self._x.size):
            w.writerow([str(i + 1), _plain(self._x[i])] + [_plain(c[i]) for c in cols])
        return "\n".join(lines) + ("\n" if lines else "") + buf.getvalue()

    def copy(self) -> None:
        text = self.csv_text()
        if text:
            QtWidgets.QApplication.clipboard().setText(text)
            self.status.setText("Traces copied")

    def save_csv(self) -> None:
        text = self.csv_text()
        if not text:
            return
        hint = (self._req or {}).get("file_hint") or "trace.csv"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save traces", hint, "CSV (*.csv)")
        if not path:
            return
        try:
            import msr_reader as mr
            fs_path = mr._fs_path(path)
        except (ImportError, AttributeError):
            fs_path = path
        try:
            with open(fs_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "Save traces", f"Could not write {path}:\n{exc}")
            return
        self.status.setText(f"Saved {path}")

    def closeEvent(self, ev) -> None:
        self._pending = None
        t, self._thread = self._thread, None
        if t is not None:
            for sig, slot in ((t.progress, self._on_progress), (t.result, self._on_result)):
                try:
                    sig.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
            t.cancel()
            t.wait(5000)               # it polls the cancel before every plane read
        if self.settings is not None:
            self.settings.setValue("trace_geometry", self.saveGeometry())
        self.closed.emit()
        super().closeEvent(ev)
