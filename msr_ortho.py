# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""
msr_ortho.py -- orthogonal views of the 2D view, as Fiji's Image > Stacks > Orthogonal Views.

At a crosshair position (x, y) the XZ slice (the row through y of every plane) is shown below the image and the YZ
slice (the column through x of every plane) to its right; a timelapse without Z gets XT / YT instead (straight-line
kymographs).  A slice is made as the 2D frame is (msr_process.FrameSpec: the projections over the other axes, e.g. a
running mean over T, and the same binning, so a slice is one bin thick), but never projected over the axis it runs
along.  Only the rows and columns needed are read (msr_process.RegionArray: a memory map reads those rows, a mosaic
composes only that strip), in a background thread (OrthoLoader), the newest request first.  The main window renders
the slices (levels, LUT, gamma, composite) through a callback; the panes follow its zoom and scroll, so a column of
the stack lies directly under the same column of the image and a row directly beside the same row.

ortho_slices and depth_axis are numpy only; OrthoLoader and OrthoViews need Qt.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, replace

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

import msr_process as mp
from msr_widgets import (COLOR_TABLES, COMPOSITE_COLORS, ImageView, IntensityMapper, composite_rgb, numpy_to_qimage,
                         rgb_to_qimage)

DEFAULT_SIDE = 0.28          # share of the width (YZ) and of the height (XZ) the slice panes take at first
SIDE_RANGE = (0.05, 0.85)    # shares kept from the settings
SIZES_KEY = "ortho_sizes"    # settings: "<YZ share>,<XZ share>"
KEEP_REMAINING_S = 0.15      # a running load that will be done sooner is let finish (newer requests wait for it)
PROGRESS_INTERVAL_S = 0.05
NAN = float("nan")


# -----------------------------------------------------------------------------
# slices (numpy)
# -----------------------------------------------------------------------------

def depth_axis(axes: str, shape: tuple) -> int | None:
    """The leading axis the orthogonal views slice along: Z when it has more than one plane, else T when it has more
    than one frame, else None.  *axes*: letters of the leading axes ("TZ"); *shape*: their sizes."""
    for letter in "ZT":
        i = axes.find(letter)
        if 0 <= i < len(shape) and int(shape[i]) > 1:
            return i
    return None


def slice_aspect(step: float | None, pixel: float | None) -> float | None:
    """Scene units (pixels of the stack) per plane along the depth axis: |z step| / pixel size, None when either is
    unknown (the depth is then stretched to fill its pane)."""
    try:
        a = abs(float(step)) / float(pixel)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return a if math.isfinite(a) and a > 0 else None


def bin_index(v: float, n: int, f: int) -> int:
    """The bin of *f* pixels that holds coordinate *v* on an axis of *n* pixels, *v* clamped into the axis (NaN: 0);
    at most the last whole bin (a partial bin at the end is dropped, as in msr_process.bin2d)."""
    v = float(v)
    if not math.isfinite(v):
        v = 0.0
    i = int(min(max(v, 0.0), n - 1))
    return min(i // f, max(n // f - 1, 0))


def ortho_slices(arr, idx: tuple, axis: int, x: float, y: float, spec: mp.FrameSpec, progress=None, cancel=None, *,
                 want: tuple = (True, True)) -> tuple[np.ndarray | None, np.ndarray | None]:
    """(xz, yz) of *arr* (..., Y, X) through (x, y), for every plane k along leading axis *axis*, the other leading
    axes at *idx* (idx[axis] is ignored).  Each plane is made with *spec* without its projection over *axis* and
    binned as the 2D frame (f = effective_bin(spec.bin, H, W)): xz (n, W // f) holds bin row y // f of every plane,
    yz (H // f, n) bin column x // f (rows = y, columns = planes: ready to show right of the image).  x and y are
    clamped into the image.  Reads only those rows / columns (RegionArray).  *progress(done, total)* after each
    plane of a slice, *cancel()* before it (InterruptedError when True).  *want*: (xz, yz) to compute; a slice not
    wanted is None."""
    shape = tuple(int(n) for n in arr.shape)
    lead = len(shape) - 2
    axis = int(axis)
    if not 0 <= axis < lead:
        raise ValueError(f"axis {axis} is not a leading axis of an array of shape {shape}")
    pos = [int(i) for i in tuple(idx)[:lead]]
    pos += [0] * (lead - len(pos))
    h, w = shape[-2:]
    n = shape[axis]
    f = mp.effective_bin(spec.bin, h, w)
    sp = replace(spec.without_axis(axis), bin=f)
    bx, by = bin_index(x, w, f), bin_index(y, h, f)
    if cancel is not None:
        arr = _Polled(arr, cancel)       # every read checks: a projection over many planes stops within one read
    regions = []
    if want[0]:
        regions.append((0, mp.RegionArray(arr, by * f, by * f + f, 0, w)))
    if want[1]:
        regions.append((1, mp.RegionArray(arr, 0, h, bx * f, bx * f + f)))
    out: list = [None, None]
    if n == 0:
        dt = sp.output_dtype(arr.dtype)
        return (np.empty((0, w // f), dt) if want[0] else None), (np.empty((h // f, 0), dt) if want[1] else None)
    total, done = n * len(regions), 0
    for k in range(n):
        pos[axis] = k
        for which, region in regions:
            if cancel is not None and cancel():
                raise InterruptedError("the orthogonal views were cancelled")
            frame = mp.make_frame(region, tuple(pos), sp)
            if which == 0:
                if out[0] is None:
                    out[0] = np.empty((n, frame.shape[1]), frame.dtype)
                out[0][k] = frame[0]
            else:
                if out[1] is None:
                    out[1] = np.empty((frame.shape[0], n), frame.dtype)
                out[1][:, k] = frame[:, 0]
            done += 1
            if progress is not None:
                progress(done, total)
    return out[0], out[1]


def _kind(jobs: list) -> list:
    """What a load reads and how (arrays, depth axis, frame spec), without the positions."""
    return [(id(j[0]), tuple(j[0].shape), int(j[2]), j[5]) for j in jobs]


class _Polled:
    """*arr* whose reads check *cancel* first (InterruptedError when it says so)."""

    def __init__(self, arr, cancel):
        self.arr, self.cancel = arr, cancel
        self.shape, self.dtype = tuple(arr.shape), arr.dtype
        self.ndim = len(self.shape)

    def __getitem__(self, idx):
        if self.cancel():
            raise InterruptedError("the orthogonal views were cancelled")
        return self.arr[idx]


def auto_range(frame) -> tuple[float, float]:
    """0.1 and 99.9 percentiles of the finite values ((0, 1) if none; hi > lo)."""
    v = np.asarray(frame, dtype=np.float64)
    v = v[np.isfinite(v)]
    if not v.size:
        return 0.0, 1.0
    lo, hi = (float(t) for t in np.percentile(v, [0.1, 99.9]))
    return lo, (hi if hi > lo else lo + 1.0)


def default_render(frames: list) -> QtGui.QImage:
    """The slices' look when no renderer is set: grey (one frame) or an additive composite in ImageJ's colours,
    each frame scaled from its 0.1 to its 99.9 percentile."""
    frames = [np.asarray(f) for f in frames]
    if len(frames) == 1:
        lo, hi = auto_range(frames[0])
        return numpy_to_qimage(IntensityMapper().map(frames[0], lo, hi), COLOR_TABLES["Gray"])
    layers = []
    for i, fr in enumerate(frames):
        c = QtGui.QColor(COMPOSITE_COLORS[i % len(COMPOSITE_COLORS)])
        layers.append((fr, *auto_range(fr), (c.red(), c.green(), c.blue())))
    return rgb_to_qimage(composite_rgb(layers))


# -----------------------------------------------------------------------------
# background loading
# -----------------------------------------------------------------------------

class OrthoLoader(QtCore.QThread):
    """ortho_slices of several arrays (the channels of a composite) in the background.  *jobs*: (arr, idx, axis, x,
    y, spec) each; done(list of (xz, yz) per job, in order; None when cancelled), failed("Type: message"),
    progress(planes done, planes in total).  *want*: (xz, yz) to compute (see ortho_slices).  The arrays must not
    be used by another thread meanwhile if their reads are not thread-safe (a mosaic plan caches planes)."""

    done = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)
    progress = QtCore.pyqtSignal(int, int)

    def __init__(self, jobs: list, parent=None, want: tuple = (True, True)):
        super().__init__(parent)
        self.jobs = [tuple(j) for j in jobs]
        self.want = (bool(want[0]), bool(want[1]))
        self.request = None          # the caller's note of what this load is for
        self.seconds = 0.0           # how long run() took
        self._cancel = False
        self._last_emit = 0.0

    def cancel(self) -> None:
        self._cancel = True

    def cancelled(self) -> bool:
        return self._cancel

    def _progress(self, done: int, total: int) -> None:
        now = time.monotonic()
        if done >= total or now - self._last_emit > PROGRESS_INTERVAL_S:
            self._last_emit = now
            self.progress.emit(done, total)

    def run(self) -> None:
        t0 = time.monotonic()
        try:
            parts = int(self.want[0]) + int(self.want[1])
            sizes = [(int(j[0].shape[int(j[2])]) if 0 <= int(j[2]) < len(j[0].shape) - 2 else 0) * parts
                     for j in self.jobs]       # a bad axis: ortho_slices says so
            total, base, out = sum(sizes), 0, []
            for (arr, idx, axis, x, y, spec), size in zip(self.jobs, sizes):
                out.append(ortho_slices(arr, idx, axis, x, y, spec,
                                        lambda d, _t, b=base: self._progress(b + d, total), self.cancelled,
                                        want=self.want))
                base += size
            self.done.emit(None if self._cancel else out)
        except InterruptedError:
            self.done.emit(None)
        except Exception as exc:  # shown by the caller
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.jobs = []           # frozen mosaics hold a plane cache: let it go
            self.seconds = time.monotonic() - t0


_LIVE: set = set()       # loaders until they have finished (a QThread must not be deleted while it runs)


def _release(loader: OrthoLoader) -> None:
    loader.wait()
    _LIVE.discard(loader)


@dataclass
class _Request:
    """One request of OrthoViews: the jobs and how to show their slices."""
    jobs: list
    aspect: float | None
    bin: int
    position: tuple
    labels: dict
    size: tuple              # (W, H) of the stack's planes
    n: int                   # planes along the depth axis
    xz_key: tuple
    yz_key: tuple
    reuse: tuple = (None, None)   # the slices on screen that this request shares (not read again)

    @property
    def scale(self) -> float:
        """Scene units per plane: the aspect, 1 when unknown."""
        return self.aspect if self.aspect else 1.0

    def keys(self) -> tuple:
        return self.xz_key, self.yz_key


def _slice_keys(jobs: list) -> tuple[tuple, tuple]:
    """What the XZ and the YZ slices of *jobs* depend on (equal keys: the same slices)."""
    xz, yz = [], []
    for arr, idx, axis, x, y, spec in jobs:
        h, w = (int(v) for v in arr.shape[-2:])
        f = mp.effective_bin(spec.bin, h, w)
        lead = len(arr.shape) - 2
        pos = [int(i) for i in tuple(idx)[:lead]] + [0] * max(0, lead - len(idx))
        if 0 <= int(axis) < lead:        # else ortho_slices reports the error (failed)
            pos[int(axis)] = 0
        common = (id(arr), tuple(int(v) for v in arr.shape), tuple(pos), int(axis),
                  replace(spec.without_axis(int(axis)), bin=f))
        xz.append(common + (bin_index(y, h, f),))
        yz.append(common + (bin_index(x, w, f),))
    return tuple(xz), tuple(yz)


def _parse_fractions(value) -> tuple[float, float] | None:
    """(YZ share, XZ share) from the settings value ("0.28,0.3" or a list of two numbers), None if not usable."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.split(",")
    try:
        fx, fy = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    lo, hi = SIDE_RANGE
    if not all(math.isfinite(v) and lo <= v <= hi for v in (fx, fy)):
        return None
    return fx, fy


# -----------------------------------------------------------------------------
# widgets
# -----------------------------------------------------------------------------

class SliceView(ImageView):
    """A slice pane: an ImageView whose transform OrthoViews sets (no zoom, pan or fit of its own).  A left drag
    reports every position (dragged); the wheel and a double click are passed on (wheeled, mainFitRequested) to the
    main view the panes follow."""

    dragged = QtCore.pyqtSignal(float, float)
    fitRequested = QtCore.pyqtSignal()           # placed anew (new image, resized)
    wheeled = QtCore.pyqtSignal(object)          # the QWheelEvent (direct connection only)
    mainFitRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.show_scalebar = False
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.NoAnchor)
        self.setResizeAnchor(QtWidgets.QGraphicsView.NoAnchor)
        self.setDragMode(QtWidgets.QGraphicsView.NoDrag)
        self.setFocusPolicy(Qt.NoFocus)          # the keys stay with the main view
        self.viewport().setCursor(Qt.CrossCursor)
        self.setMinimumSize(24, 24)

    def has_image(self) -> bool:
        return self._has_image

    def fit(self) -> None:
        if self._has_image:
            self._fit_mode = True
            self.fitRequested.emit()

    def place(self, sx: float, sy: float, x0: float, y0: float) -> None:
        """Show scene point (x0, y0) at the viewport's top left, *sx* / *sy* screen pixels per scene unit."""
        if not (sx > 0 and sy > 0 and math.isfinite(sx) and math.isfinite(sy)):
            return
        vp = self.viewport()
        vw, vh = max(vp.width(), 1), max(vp.height(), 1)
        self.setTransform(QtGui.QTransform.fromScale(sx, sy))
        # a scene rectangle exactly the viewport's size: no scrolling, the left / top alignment puts x0, y0 at 0, 0
        self.setSceneRect(QtCore.QRectF(float(x0), float(y0), vw / sx, vh / sy))
        self._zoomed(emit=False)

    def _zoomed(self, emit: bool = True) -> None:
        t, dpr = self.transform(), self.devicePixelRatioF()
        sx, sy = self._scale
        sharp = abs(t.m11()) * sx * dpr >= 1 and abs(t.m22()) * sy * dpr >= 1
        self._item.setTransformationMode(Qt.FastTransformation if sharp else Qt.SmoothTransformation)
        if emit:
            self.zoomChanged.emit(self.zoom())
        self.viewport().update()

    def wheelEvent(self, ev: QtGui.QWheelEvent) -> None:
        self.wheeled.emit(ev)

    def mouseDoubleClickEvent(self, ev) -> None:
        self.mainFitRequested.emit()

    def mouseMoveEvent(self, ev) -> None:
        super().mouseMoveEvent(ev)
        if (self._press is not None and ev.buttons() & Qt.LeftButton and self._has_image
                and (ev.pos() - self._press).manhattanLength() >= 4):
            p = self.mapToScene(ev.pos())
            self.dragged.emit(p.x(), p.y())


class OrthoViews(QtWidgets.QWidget):
    """The main view widget with the orthogonal slices: [main | YZ] over [XZ | corner].

    *main* (the main window's stack of the 2D and 3D views) is put at the top left.  While the views are off
    (set_active) the panes are hidden and *main* fills everything.  The slices come from request() (in the
    background, the newest request first), are rendered with the main window's renderer (set_renderer) and follow
    the main view's zoom and scroll (follow).  Scene coordinates: XZ (x in pixels of the stack, k * aspect), YZ
    (k * aspect, y in pixels of the stack), k the plane.  Along the depth the panes show the true geometry (aspect
    times the main view's zoom) when that fits the pane, else the depth is squeezed to fit; with no aspect (T) or
    fill_depth it fills the pane.  picked(x, y, k): a click or drag in a slice (XZ: y NaN, YZ: x NaN);
    hovered(x, y, k): the mouse over a slice (NaN / k = -1 off the slice); loading(bool); failed(str)."""

    picked = QtCore.pyqtSignal(float, float, int)
    hovered = QtCore.pyqtSignal(float, float, int)
    loading = QtCore.pyqtSignal(bool)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, main: QtWidgets.QWidget, parent=None):
        super().__init__(parent)
        self.main = main
        self.fill_depth = False                  # stretch the depth to fill its pane even with a known aspect
        self.started_loads = 0                   # loads started so far (diagnostics, tests)
        self._active = False
        self._renderer = None
        self._settings: QtCore.QSettings | None = None
        self._fractions = (DEFAULT_SIDE, DEFAULT_SIDE)
        self._main_view: ImageView | None = None
        self._follow_links: list = []
        self._loader: OrthoLoader | None = None
        self._pending: _Request | None = None
        self._latest: _Request | None = None     # the newest request (crosshair, corner)
        self._shown: _Request | None = None      # the request whose slices are on screen
        self._slices: list = []                  # [(xz, yz)] per job of _shown
        self._pos = (NAN, NAN, 0)
        self._busy = False
        self._progress = (0, 0)
        self._t_start = 0.0
        self._last_seconds = 0.0
        self._superseded = False     # a load was cancelled for a newer request: the next one is let finish, so
                                     # the panes keep up (late) while requests come faster than loads end

        self.xz_view = SliceView()
        self.yz_view = SliceView()
        for v in (self.xz_view, self.yz_view):
            v.fitRequested.connect(self._sync_views)
            v.wheeled.connect(self._wheel, Qt.DirectConnection)
            v.mainFitRequested.connect(self._fit_main)
            v.mouseLeft.connect(self._left)
        self.xz_view.clicked.connect(self._xz_pick)
        self.xz_view.dragged.connect(self._xz_pick)
        self.xz_view.mouseMoved.connect(self._xz_hover)
        self.yz_view.clicked.connect(self._yz_pick)
        self.yz_view.dragged.connect(self._yz_pick)
        self.yz_view.mouseMoved.connect(self._yz_hover)
        self.corner = QtWidgets.QLabel()
        self.corner.setAlignment(Qt.AlignCenter)
        self.corner.setWordWrap(True)
        self.corner.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.corner.setMinimumSize(1, 1)
        self.corner.setStyleSheet("QLabel { background-color: rgb(16, 16, 16); color: rgb(200, 200, 200); "
                                  "padding: 4px; }")
        self.corner.setToolTip("Position of the orthogonal views (x, y in pixels; the plane of the slider)\n"
                               "Click in the image or in a slice to move it")
        self._top = QtWidgets.QSplitter(Qt.Horizontal)
        self._top.addWidget(main)
        self._top.addWidget(self.yz_view)
        self._bottom = QtWidgets.QSplitter(Qt.Horizontal)
        self._bottom.addWidget(self.xz_view)
        self._bottom.addWidget(self.corner)
        self._split = QtWidgets.QSplitter(Qt.Vertical)
        self._split.addWidget(self._top)
        self._split.addWidget(self._bottom)
        for s in (self._top, self._bottom, self._split):
            s.setChildrenCollapsible(False)
        self._top.splitterMoved.connect(lambda *_: self._mirror(self._top, self._bottom))
        self._bottom.splitterMoved.connect(lambda *_: self._mirror(self._bottom, self._top))
        self._split.splitterMoved.connect(lambda *_: self._store_fractions())
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._split)
        self._sync_timer = QtCore.QTimer(self)   # once more after a resize, when the layout has settled
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(0)
        self._sync_timer.timeout.connect(self._sync_views)
        self._set_panes_visible(False)
        self._update_tips("Z")

    # -- state ------------------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return self._active

    @property
    def shown_labels(self) -> dict:
        """The labels of the request whose slices are on screen (a renderer can tell its members from them)."""
        return dict(self._shown.labels) if self._shown is not None else {}

    def set_active(self, on: bool) -> None:
        """Show (on) or hide the panes; off cancels the loads."""
        on = bool(on)
        if on == self._active:
            return
        self._active = on
        self._set_panes_visible(on)
        if on:
            self._apply_sizes()
            self._sync_views()
            self._sync_timer.start()
            if self._pending is not None and self._loader is None:
                self._start_next()
        else:
            self.cancel()

    def set_renderer(self, fn) -> None:
        """fn(frames: list of 2D arrays, one per job) -> QImage, called in the GUI thread; None: default_render."""
        self._renderer = fn

    def set_settings(self, settings: QtCore.QSettings | None) -> None:
        """Where the pane sizes are kept ("ortho_sizes"); None: not kept."""
        self._settings = settings
        if settings is not None:
            fr = _parse_fractions(settings.value(SIZES_KEY))
            if fr is not None:
                self._fractions = fr
                self._apply_sizes()

    def set_fill_depth(self, on: bool) -> None:
        self.fill_depth = bool(on)
        self._sync_views()

    def clear(self) -> None:
        """No slices (another stack): cancels the loads, empties the panes."""
        self.cancel()
        self._superseded = False
        self._shown = self._latest = None
        self._slices = []
        for v in (self.xz_view, self.yz_view):
            v.clear()
            v.set_crosshair(None)
        self.corner.setText("")

    def cancel(self) -> None:
        """Drop the pending request and cancel the running load (loading(False) once it has stopped)."""
        self._pending = None
        if self._loader is not None:
            self._loader.cancel()

    def shutdown(self, timeout_ms: int = 30000) -> None:
        """Cancel and wait for the running load (before its file closes; the main window's closeEvent); it stops
        within one read."""
        self.cancel()
        if self._loader is not None:
            self._loader.wait(int(timeout_ms))

    # -- requests ---------------------------------------------------------------------------------

    def request(self, jobs: list, aspect: float | None, bin_factor: int, position: tuple,
                labels: dict | None = None) -> None:
        """Load the slices of *jobs* ((arr, idx, axis, x, y, spec) per channel, see ortho_slices) and show them.
        *aspect*: scene units per plane (None: the depth fills its pane); *bin_factor*: f of the main frame (the
        slices are shown f times larger along x / y); *position*: (x, y, k) of the crosshair; *labels*: e.g.
        {"axis": "Z", "unit": "µm", "step": 0.5, "note": "mean 3 T"} for the corner.  The newest request wins:
        while a load runs, only the newest request waits; the running load is cancelled unless it is nearly done.
        Slices already on screen are not read again (moving y keeps the YZ slice)."""
        jobs = [tuple(j) for j in jobs]
        if not jobs:
            return
        arr0, axis0 = jobs[0][0], int(jobs[0][2])
        h, w = (int(v) for v in arr0.shape[-2:])
        try:
            a = float(aspect) if aspect is not None else None
        except (TypeError, ValueError):
            a = None
        if a is not None and not (math.isfinite(a) and a > 0):
            a = None
        xz_key, yz_key = _slice_keys(jobs)
        req = _Request(jobs, a, max(1, int(bin_factor)), tuple(position), dict(labels or {}), (w, h),
                       int(arr0.shape[axis0]), xz_key, yz_key)
        self._latest = req
        self._update_tips(str(req.labels.get("axis") or "Z"))
        self.set_position(*position)
        if self._shown is not None and req.keys() == self._shown.keys():
            # these slices are on screen (the aspect or the labels may be new): an older load must not replace them
            self._pending = None
            if self._loader is not None:
                self._loader.cancel()
            new_look = (req.aspect, req.bin) != (self._shown.aspect, self._shown.bin)
            self._shown = req
            if new_look and self._active:
                self.rerender()
            return
        running = self._loader
        if running is not None and not running.cancelled() and running.request.keys() == req.keys():
            self._pending = None                 # loading these already: show them with the newest look
            running.request = replace(req, reuse=running.request.reuse)
            return
        self._pending = req
        if not self._active:
            return
        if running is None:
            self._start_next()
            return
        if _kind(running.request.jobs) != _kind(req.jobs):
            self._superseded = False             # another stack or processing: the old load is of no use
        if not self._superseded and self._should_cancel():
            running.cancel()
            self._superseded = True

    def _should_cancel(self) -> bool:
        """The running load will take longer than KEEP_REMAINING_S (estimated from its progress or the last load)."""
        elapsed = time.monotonic() - self._t_start
        done, total = self._progress
        remaining = elapsed * (total - done) / done if done > 0 and total > 0 else \
            max(self._last_seconds - elapsed, elapsed)
        return remaining > KEEP_REMAINING_S

    def _start_next(self) -> None:
        req, self._pending = self._pending, None
        if req is None or not self._active:
            self._set_busy(False)
            return
        shown = self._shown
        want = (shown is None or req.xz_key != shown.xz_key, shown is None or req.yz_key != shown.yz_key)
        req.reuse = (None if want[0] else [s[0] for s in self._slices],
                     None if want[1] else [s[1] for s in self._slices])
        if not any(want):                        # on screen after all (a load finished meanwhile)
            self._shown = replace(req, reuse=(None, None))
            self.rerender()
            self._set_busy(False)
            return
        loader = OrthoLoader(req.jobs, want=want)
        loader.request = req
        loader.done.connect(self._on_done)
        loader.failed.connect(self._on_failed)
        loader.progress.connect(self._on_progress)
        loader.finished.connect(self._on_finished)
        _LIVE.add(loader)
        self._loader = loader
        self._t_start = time.monotonic()
        self._progress = (0, 0)
        self.started_loads += 1
        self._set_busy(True)
        loader.start()

    def _on_progress(self, done: int, total: int) -> None:
        if self.sender() is self._loader:
            self._progress = (done, total)

    def _on_done(self, result) -> None:
        loader = self.sender()
        if loader is not self._loader or loader is None or loader.cancelled() or result is None:
            return
        req = loader.request
        slices = []
        for i, (xz, yz) in enumerate(result):
            slices.append((xz if xz is not None else req.reuse[0][i], yz if yz is not None else req.reuse[1][i]))
        self._shown, self._slices = replace(req, reuse=(None, None)), slices
        self._superseded = False
        try:
            self.rerender()
        except Exception as exc:  # a renderer error must not end the application (a slot)
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    def _on_failed(self, message: str) -> None:
        if self.sender() is self._loader:
            self.failed.emit(message)

    def _on_finished(self) -> None:
        loader = self.sender()
        if loader is None:
            return
        if not loader.cancelled():
            self._last_seconds = loader.seconds
        QtCore.QTimer.singleShot(0, lambda l=loader: _release(l))
        if loader is not self._loader:
            return
        self._loader = None
        if self._pending is not None and self._active:
            self._start_next()
        else:
            self._set_busy(False)

    def _set_busy(self, on: bool) -> None:
        if on != self._busy:
            self._busy = on
            self.loading.emit(on)

    # -- showing ------------------------------------------------------------------------------------

    def _render(self, frames: list) -> QtGui.QImage:
        img = (self._renderer or default_render)(frames)
        if img is None or img.isNull():
            raise ValueError("the renderer gave no image")
        return img

    def rerender(self) -> None:
        """Render the slices on screen again (levels, LUT or colours changed; nothing is read)."""
        req, slices = self._shown, self._slices
        if req is None or not slices:
            return
        xs, ys = [s[0] for s in slices], [s[1] for s in slices]
        if not xs[0].size or not ys[0].size:
            return
        n, a, f = xs[0].shape[0], req.scale, req.bin
        w, h = req.size
        img_xz, img_yz = self._render(xs), self._render(ys)
        self.xz_view.set_pixmap(QtGui.QPixmap.fromImage(img_xz), False, scale=(f, a), size=(w, n * a))
        self.yz_view.set_pixmap(QtGui.QPixmap.fromImage(img_yz), False, scale=(a, f), size=(n * a, h))
        self._apply_crosshair()
        self._update_corner()
        self._sync_views()

    def set_position(self, x: float, y: float, k: int) -> None:
        """Move the crosshair lines of the slices (and the corner text) to (x, y) and plane k; nothing is read."""
        self._pos = (float(x), float(y), int(k))
        self._apply_crosshair()
        self._update_corner()

    def _apply_crosshair(self) -> None:
        req = self._shown or self._latest
        if req is None:
            return
        x, y, k = self._pos
        d = (k + 0.5) * req.scale
        self.xz_view.set_crosshair((x, d) if math.isfinite(x) else None)
        self.yz_view.set_crosshair((d, y) if math.isfinite(y) else None)

    def _update_corner(self) -> None:
        req = self._latest or self._shown
        if req is None:
            self.corner.setText("")
            return
        x, y, k = self._pos
        lab = req.labels
        letter = str(lab.get("axis") or "Z").lower()
        xs = str(int(math.floor(x))) if math.isfinite(x) else "–"
        ys = str(int(math.floor(y))) if math.isfinite(y) else "–"
        lines = [f"x {xs} · y {ys} · {letter} {k + 1} / {req.n}"]
        step, unit = lab.get("step"), lab.get("unit")
        try:
            step = float(step) if step is not None else None
        except (TypeError, ValueError):
            step = None
        if step and math.isfinite(step) and unit:
            lines.append(f"{letter} = {k * abs(step):.4g} {unit}")
        f = req.bin
        if f > 1 and math.isfinite(x) and math.isfinite(y):
            w, h = req.size
            bx, by = bin_index(x, w, f), bin_index(y, h, f)
            lines.append(f"rows {by * f}–{by * f + f - 1} · columns {bx * f}–{bx * f + f - 1} (bin {f} × {f})")
        else:
            lines.append("slices 1 px thick")
        if lab.get("note"):
            lines.append(str(lab["note"]))
        self.corner.setText("\n".join(lines))

    def _update_tips(self, letter: str) -> None:
        what = {"Z": "plane", "T": "frame"}.get(letter.upper(), "plane")
        tail = "Click or drag: move the crosshair · wheel: zoom the image · double click: fit the image"
        self.xz_view.setToolTip(f"X{letter.upper()}: the row through the crosshair in every {what}\n{tail}")
        self.yz_view.setToolTip(f"Y{letter.upper()}: the column through the crosshair in every {what}\n{tail}")

    def values_at(self, x: float, y: float, k: int) -> list | None:
        """The slices' values (one per job) at a hovered point: XZ when y is NaN, YZ when x is NaN; None outside."""
        req = self._shown
        if req is None or not self._slices or not 0 <= int(k) < req.n:
            return None
        f = req.bin
        if math.isfinite(x) and not math.isfinite(y) and x >= 0:
            c = int(x) // f
            return [s[0][int(k), c] for s in self._slices] if c < self._slices[0][0].shape[1] else None
        if math.isfinite(y) and not math.isfinite(x) and y >= 0:
            r = int(y) // f
            return [s[1][r, int(k)] for s in self._slices] if r < self._slices[0][1].shape[0] else None
        return None

    # -- mouse ----------------------------------------------------------------------------------------

    def _plane_at(self, d: float) -> int:
        req = self._shown
        return int(min(max(math.floor(d / req.scale), 0), req.n - 1))

    def _xz_pick(self, sx: float, sy: float) -> None:
        req = self._shown
        if req is None:
            return
        w = req.size[0]
        self.picked.emit(min(max(sx, 0.0), w - 1e-3), NAN, self._plane_at(sy))

    def _yz_pick(self, sx: float, sy: float) -> None:
        req = self._shown
        if req is None:
            return
        h = req.size[1]
        self.picked.emit(NAN, min(max(sy, 0.0), h - 1e-3), self._plane_at(sx))

    def _xz_hover(self, sx: float, sy: float) -> None:
        req = self._shown
        if req is not None and 0 <= sx < req.size[0] and 0 <= sy < req.n * req.scale:
            self.hovered.emit(sx, NAN, self._plane_at(sy))
        else:
            self.hovered.emit(NAN, NAN, -1)

    def _yz_hover(self, sx: float, sy: float) -> None:
        req = self._shown
        if req is not None and 0 <= sy < req.size[1] and 0 <= sx < req.n * req.scale:
            self.hovered.emit(NAN, sy, self._plane_at(sx))
        else:
            self.hovered.emit(NAN, NAN, -1)

    def _left(self) -> None:
        self.hovered.emit(NAN, NAN, -1)

    def _wheel(self, ev) -> None:
        m = self._following()
        if m is not None:
            m.wheelEvent(ev)      # zooms about the main view's centre (the mouse is not over it)

    def _fit_main(self) -> None:
        m = self._following()
        if m is not None:
            m.fit()

    # -- following the main view ------------------------------------------------------------------------

    def follow(self, main_view: ImageView | None) -> None:
        """Link the panes to *main_view* (None: unlink, the slices then fit their panes): the XZ pane takes its
        horizontal zoom and scroll, the YZ pane its vertical ones, so a column x of the stack lies directly under
        the same column of the image and a row y directly beside the same row."""
        old = self._main_view
        for sig, slot in self._follow_links:
            try:
                sig.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        if old is not None:
            try:
                old.removeEventFilter(self)
                old.viewport().removeEventFilter(self)
            except RuntimeError:
                pass
        self._follow_links = []
        self._main_view = main_view
        if main_view is not None:
            links = [(main_view.zoomChanged, self._main_moved)]
            for bar in (main_view.horizontalScrollBar(), main_view.verticalScrollBar()):
                links += [(bar.valueChanged, self._main_moved), (bar.rangeChanged, self._main_moved)]
            for sig, slot in links:
                sig.connect(slot)
            self._follow_links = links
            main_view.installEventFilter(self)
            main_view.viewport().installEventFilter(self)
        self._sync_views()

    def _main_moved(self, *_) -> None:
        self._sync_views()

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show, QtCore.QEvent.Move) and self._active:
            self._sync_views()
            self._sync_timer.start()
        return False

    def _following(self) -> ImageView | None:
        """The main view when the panes can follow it (shown, with an image)."""
        m = self._main_view
        if m is None:
            return None
        try:
            if not m.isVisible() or m.image_size() == (0, 0) or m.viewport().width() < 1:
                return None
        except RuntimeError:     # deleted
            return None
        return m

    def _sync_views(self) -> None:
        """Place both panes (see the class docstring): after zoom, scroll, resize and new slices."""
        if not self._active:
            return
        m = self._following()
        fill = self.fill_depth or (self._shown is not None and self._shown.aspect is None)
        origin = QtCore.QPoint(0, 0)
        for pane in (self.xz_view, self.yz_view):
            if not pane.has_image():
                continue
            vp = pane.viewport()
            vw, vh = max(vp.width(), 1), max(vp.height(), 1)
            r = pane.scene().sceneRect()
            if pane is self.xz_view:
                width, depth = max(r.width(), 1e-9), max(r.height(), 1e-9)
                if m is not None:
                    s = m.transform().m11()
                    dx = vp.mapToGlobal(origin).x() - m.viewport().mapToGlobal(origin).x()
                    x0 = m.mapToScene(QtCore.QPoint(dx, 0)).x()
                else:
                    s, x0 = vw / width, 0.0
                t = vh / depth if fill else min(s, vh / depth)
                pane.place(s, t, x0, 0.0)
            else:
                depth, height = max(r.width(), 1e-9), max(r.height(), 1e-9)
                if m is not None:
                    s = m.transform().m22()
                    dy = vp.mapToGlobal(origin).y() - m.viewport().mapToGlobal(origin).y()
                    y0 = m.mapToScene(QtCore.QPoint(0, dy)).y()
                else:
                    s, y0 = vh / height, 0.0
                t = vw / depth if fill else min(s, vw / depth)
                pane.place(t, s, 0.0, y0)

    # -- pane sizes -----------------------------------------------------------------------------------------

    def _set_panes_visible(self, on: bool) -> None:
        for w in (self.yz_view, self.xz_view, self.corner, self._bottom):
            w.setVisible(on)

    def _apply_sizes(self) -> None:
        """The panes at their shares of the width and height (DEFAULT_SIDE or as kept in the settings)."""
        if not self._active:
            return
        fx, fy = self._fractions
        w, h = max(self._top.width(), 100), max(self._split.height(), 100)
        side_w, side_h = max(1, round(w * fx)), max(1, round(h * fy))
        self._top.setSizes([max(1, w - side_w), side_w])
        self._bottom.setSizes(self._top.sizes())
        self._split.setSizes([max(1, h - side_h), side_h])

    def _mirror(self, src: QtWidgets.QSplitter, dst: QtWidgets.QSplitter) -> None:
        """The other row's splitter like the one the user moved (YZ as wide as the corner, XZ as the image)."""
        dst.setSizes(src.sizes())
        self._store_fractions()

    def _store_fractions(self) -> None:
        a, b = self._top.sizes(), self._split.sizes()
        if len(a) < 2 or len(b) < 2 or sum(a) <= 0 or sum(b) <= 0:
            return
        lo, hi = SIDE_RANGE
        self._fractions = (min(max(a[1] / sum(a), lo), hi), min(max(b[1] / sum(b), lo), hi))
        if self._settings is not None:
            self._settings.setValue(SIZES_KEY, f"{self._fractions[0]:.4f},{self._fractions[1]:.4f}")
        self._sync_views()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._apply_sizes()       # the panes keep their shares
        self._sync_timer.start()

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self._apply_sizes()
        self._sync_timer.start()
