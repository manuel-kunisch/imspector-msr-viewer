# SPDX-License-Identifier: MIT AND BSD-2-Clause
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE). Portions derived from 3Dscript,
# Copyright (c) 2016, Benjamin Schmid (BSD 2-Clause License, see THIRD_PARTY_NOTICES.md).
"""
msr_volume_panel.py -- the 3D tab of the viewer: channels, contrast, lighting, rendering and view of the 3D view.

Controls for msr_volume_view.VolumeView: the resolution of the volume; per channel
visibility, colour or lookup table, intensity window (min / max / gamma, edited on the
histogram with the transfer function drawn on top), opacity gamma and weight; lighting
(on or off and the material of every channel, the direction of the light on a ball or as
angles, fixed to the view or turning with the sample, and shadows); the
rendering algorithm, sampling, what is drawn while the view moves, background and
overlays (scale bar position and length); view presets, rotation, zoom and the z scale;
snapshots and the animation window.  The panel edits the view's ChannelSettings /
RenderSettings / Camera in place and then calls view.settings_changed(); it does not
import the view module, so it works with any object that has the same attributes and
signals (the tests use a stub; set_preview / set_z_scale are used when the view has them).

The controls follow the interactive raycaster of the Fiji plugin 3Dscript
(B. Schmid et al., "3Dscript: animating 3D/4D microscopy data using a
natural-language-based syntax", Nature Methods 16:278-280, 2019;
https://github.com/bene51/3Dscript), Copyright (c) 2016, Benjamin Schmid, under the
BSD 2-Clause License; see THIRD_PARTY_NOTICES.md for the full license text.

Only PyQt5 and numpy are needed.
"""

from __future__ import annotations

import copy
import dataclasses
import math
from contextlib import contextmanager

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from msr_volume import (ALGORITHM_LABELS, ALGORITHMS, DEFAULT_BUDGET, LIGHT_FRAME_LABELS, LIGHT_FRAMES,
                        LIGHT_FROM_DEFAULT, MAX_CHANNELS, PREVIEW_LABELS, FALLBACK_LIMIT_BYTES, GPU_FREE_SHARE,
                        RAM_FREE_SHARE, SOFTWARE_LIMIT_BYTES, gigabytes,
                        PREVIEW_MODES, PROJECTIONS, SCALEBAR_DEFAULT, SCALEBAR_POSITIONS, ChannelSettings, Volume,
                        VolumeChannel, CROP_KEEP_RTOL, crop_align, crop_untilted, light_angles, light_from_angles, light_from_in_frame, z_scale_text)
from msr_widgets import CROP_EDIT_STYLE, LUTS, ElidedLabel, nice_length, rgb_to_qimage

# colour menu of a channel: plain colours (black to colour ramps) ...
COLORS = (("Red", "#ff0000"), ("Green", "#00ff00"), ("Blue", "#0000ff"), ("Cyan", "#00ffff"),
          ("Magenta", "#ff00ff"), ("Yellow", "#ffff00"), ("Gray", "#ffffff"))
# ... and the lookup tables that are not ramps (ChannelSettings.lut)
LUT_NAMES = ("Fire", "Viridis", "HiLo", "Inverted")
SAMPLING = (("Fast", 0.5), ("Normal", 1.0), ("Fine", 2.0))           # samples per voxel along the ray
RESOLUTIONS = (("Auto", "auto"), ("Full", "full"), ("½", "half"), ("¼", "quarter"))
MEMORY_LIMIT_CHOICES = (1, 2, 4, 8, 16, 32, 64)   # GB in the Memory limit list (besides Auto and Other…)
Z_SCALE_RANGE = (0.05, 50.0)
HINT_STYLE = "color: #9a9a9a;"
NOTICE_STYLE = "color: #e0a040;"
HANDLE_COLOR = QtGui.QColor(255, 196, 0)     # as the 2D histogram's handles
ALPHA_COLOR = QtGui.QColor(79, 140, 255)     # opacity curve (3Dscript draws it blue)
# lighting: the material of a channel (ChannelSettings fields) ...
MATERIAL_FIELDS = ("k_object", "k_diffuse", "k_specular", "shininess")
MATERIAL_3DSCRIPT = (1.0, 0.0, 0.0, 5.0)     # ... 3Dscript's default, which looks unlit
LIGHT_MATERIAL = (0.4, 0.8, 0.3, 12.0)       # ... what "Light" sets over that default: visible shading
MIP_LIGHT_TIP = "Lighting needs a transparency algorithm (the intensity projections have no depth)"
CROP_AXIS_COLORS = {"x": (235, 85, 85), "y": (95, 205, 95), "z": (95, 145, 255)}   # as the view's axes and handles


# -----------------------------------------------------------------------------
# helpers
# -----------------------------------------------------------------------------

def _fmt(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:.4g}"


def _qcolor(rgb) -> QtGui.QColor:
    """(r, g, b) in 0..1 -> QColor."""
    return QtGui.QColor.fromRgbF(*(min(max(float(c), 0.0), 1.0) for c in tuple(rgb)[:3]))


def _rgb(c: QtGui.QColor) -> tuple[float, float, float]:
    return (c.redF(), c.greenF(), c.blueF())


def _framed(pix: QtGui.QPixmap) -> QtGui.QPixmap:
    """A thin grey frame, so black and dark swatches stay visible on the dark background."""
    p = QtGui.QPainter(pix)
    p.setPen(QtGui.QColor(110, 110, 116))
    p.drawRect(0, 0, pix.width() - 1, pix.height() - 1)
    p.end()
    return pix


def _color_icon(color: QtGui.QColor, w: int = 30, h: int = 14) -> QtGui.QIcon:
    pix = QtGui.QPixmap(w, h)
    pix.fill(color)
    return QtGui.QIcon(_framed(pix))


def _lut_icon(table: np.ndarray, w: int = 30, h: int = 14) -> QtGui.QIcon:
    cols = np.asarray(table)[np.linspace(0, 255, w).round().astype(int)]
    pix = QtGui.QPixmap.fromImage(rgb_to_qimage(np.repeat(cols[None], h, 0)))
    return QtGui.QIcon(_framed(pix))


def _channel_icon(cs: ChannelSettings, w: int = 30, h: int = 14) -> QtGui.QIcon:
    """Swatch of a channel: its colour, or the gradient of its lookup table."""
    if cs.lut and cs.lut in LUTS:
        return _lut_icon(LUTS[cs.lut], w, h)
    return _color_icon(_qcolor(cs.color), w, h)


def _tint(cs: ChannelSettings) -> QtGui.QColor:
    """Histogram colour of a channel: its colour (the middle of a LUT), dark colours lightened."""
    r, g, b = (float(v) for v in cs.lut_table()[128])
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    f = min(max((110.0 - luma) / max(255.0 - luma, 1.0), 0.0), 1.0)   # mix with white up to a minimum brightness
    return QtGui.QColor(*(int(round(c + (255.0 - c) * f)) for c in (r, g, b)))


def _no_drops(widget: QtWidgets.QWidget) -> None:
    """Let file drops reach the main window (line edits inside spin boxes accept text drops)."""
    for w in [widget] + widget.findChildren(QtWidgets.QWidget):
        w.setAcceptDrops(False)


class _WheelGuard(QtCore.QObject):
    """Event filter: the wheel edits a combo box, spin box or slider only while it has the keyboard focus.

    Otherwise the event is ignored and goes on to the scroll area of the tab, which scrolls.
    """

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QtCore.QEvent.Wheel and not obj.hasFocus():
            ev.ignore()
            return True
        return False


def _quiet_focus(widget: QtWidgets.QWidget, guard: _WheelGuard) -> None:
    """Controls of *widget* that do not take the keyboard from the 3D view (its arrow keys, R, F, +/-).

    Spin boxes take the focus on a click (to type into) but not from the wheel; combo boxes,
    buttons, check boxes and sliders only by Tab.  The wheel acts on a control only while it
    has the focus (_WheelGuard), so scrolling the tab does not change Resolution or contrast.
    """
    for w in [widget] + widget.findChildren(QtWidgets.QWidget):
        if isinstance(w, QtWidgets.QAbstractButton):
            w.setFocusPolicy(Qt.TabFocus)
        elif isinstance(w, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox, QtWidgets.QSlider)):
            w.setFocusPolicy(Qt.StrongFocus if isinstance(w, QtWidgets.QAbstractSpinBox) else Qt.TabFocus)
            w.installEventFilter(guard)   # (installing it again keeps one)


@contextmanager
def _blocked(*objects):
    """Block the signals of *objects* for programmatic updates."""
    old = [o.blockSignals(True) for o in objects]
    try:
        yield
    finally:
        for o, was in zip(objects, old):
            o.blockSignals(was)


def _tool_button(text: str, tip: str, slot) -> QtWidgets.QToolButton:
    """Text button that may shrink below Fusion's 80 px push-button minimum (rows of several in a narrow tab)."""
    b = QtWidgets.QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setToolButtonStyle(Qt.ToolButtonTextOnly)
    b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
    b.clicked.connect(slot)
    return b


def _megabytes(nbytes: float) -> str:
    mb = nbytes / 1e6
    return f"{mb:.0f} MB" if mb >= 10 else f"{mb:.2g} MB"


def _factor_text(f) -> str:
    return " × ".join(str(int(v)) for v in f)


def _volume_text(v: Volume) -> str:
    """Size, voxel size, z scale, the distance of the first and the last plane and downsampling of a volume for
    the info line.

    The box is the true one; a z scale other than 1 is named after it ("shown z ×2").
    """
    d, h, w = v.shape
    n = len(v.channels)
    unit = v.unit or "µm"
    k = float(v.z_scale or 1.0)
    ex = v.extent
    nz = int(v.source_shape[0]) if v.source_shape else d
    span = (nz - 1) * float(v.source_voxel[2]) if nz > 1 and v.source_voxel else 0.0
    # each plane is a slab one z step thick (like a pixel), so the box is planes x step deep, and the first and the
    # last plane are one step less apart: ImSpector's z length (10.2 µm box, 10 µm first to last for 51 planes)
    box = (f"box {ex[0]:.4g} × {ex[1]:.4g} × {ex[2] / k:.4g} {unit}" + ("" if v.calibrated else " (uncalibrated)")
           + ("" if k == 1.0 else f" · shown {z_scale_text(k)}")
           + (f" · first to last plane {span:.4g} {unit}" if span > 0 and v.calibrated else ""))
    lines = [f"{w} × {h} × {d} voxels · {n} channel{'s' if n != 1 else ''} · {_megabytes(v.nbytes)}",
             f"voxel {v.voxel[0]:.4g} × {v.voxel[1]:.4g} × {v.voxel[2]:.4g} {unit} · {box}"]
    if tuple(v.factor) != (1, 1, 1):
        sd, sh, sw = v.source_shape
        sv = v.source_voxel
        lines.append(f"binned {_factor_text(v.factor)} from {sw} × {sh} × {sd} voxels of "
                     f"{sv[0]:.4g} × {sv[1]:.4g} × {sv[2]:.4g} {unit}")
    if getattr(v, "upward", False):
        lines.append("scanned upward: planes in reverse order (Flip upward scans)" if v.reversed_z else
                     "scanned upward: first plane the deepest (as recorded)")
    if v.note:
        lines.append(v.note)
    return "\n".join(lines)


def _z_unknown(v: Volume | None) -> bool:
    """The z step of *v* was guessed (not stored in the file)."""
    return v is not None and ("z step unknown" in (v.note or "") or not v.calibrated)


def _material(cs: ChannelSettings) -> tuple[float, float, float, float]:
    """(k_object, k_diffuse, k_specular, shininess) of a channel."""
    return tuple(float(getattr(cs, f)) for f in MATERIAL_FIELDS)


def _unit3(v) -> np.ndarray:
    """*v* as a (3,) unit vector; LIGHT_FROM_DEFAULT when it has no direction."""
    a = np.asarray(v, dtype=np.float64).reshape(3)
    n = float(np.linalg.norm(a))
    if not (math.isfinite(n) and n > 1e-12):
        return np.asarray(LIGHT_FROM_DEFAULT, dtype=np.float64)
    return a / n


class _ValueSpin(QtWidgets.QDoubleSpinBox):
    """Spin box for data values whose size hint does not grow with its (wide) range."""

    def sizeHint(self) -> QtCore.QSize:
        s = super().sizeHint()
        return QtCore.QSize(min(s.width(), 110), s.height())

    def minimumSizeHint(self) -> QtCore.QSize:
        s = super().minimumSizeHint()
        return QtCore.QSize(min(s.width(), 64), s.height())


class _AngleSpin(QtWidgets.QDoubleSpinBox):
    """Angle in degrees, -180..180; stepping past either end wraps round (175 + 10 = -175)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(-180.0, 180.0)
        self.setWrapping(True)    # keeps the arrows enabled at the ends; stepBy does the wrapping

    def stepBy(self, steps: int) -> None:
        self.interpretText()      # a typed value not yet committed (keyboard tracking off): step from it
        v = (self.value() + steps * self.singleStep() + 180.0) % 360.0 - 180.0
        self.setValue(180.0 if v == -180.0 and steps > 0 else v)   # 175 + 5 = 180, not -180


class _AzimuthSpin(QtWidgets.QDoubleSpinBox):
    """Azimuth in degrees, 0..360; stepping past either end wraps round (355 + 10 = 5)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0.0, 360.0)
        self.setWrapping(True)    # keeps the arrows enabled at the ends; stepBy does the wrapping

    def stepBy(self, steps: int) -> None:
        self.interpretText()
        self.setValue((self.value() + steps * self.singleStep()) % 360.0)


# -----------------------------------------------------------------------------
# transfer function
# -----------------------------------------------------------------------------

class TransferFunctionWidget(QtWidgets.QWidget):
    """Histogram of one channel with its transfer function: min / max handles, brightness and opacity curves.

    The x axis spans the histogram range, or the axis given with set_axis (the 2D
    view's histogram axis), widened to contain the window (fixed while dragging).
    The bars are log1p counts tinted in the channel colour; the light grey
    curve is the brightness t^gamma between min and max, the dashed blue one the linked
    opacity (alpha gamma), the strip below the colour every value is shown with.  A
    handle (5 px tolerance) moves min or max, dragging between them moves the window, a
    click elsewhere moves the nearer handle there; *windowEdited* reports every step.
    """

    windowEdited = QtCore.pyqtSignal(float, float)   # min, max, while dragging
    TOLERANCE = 5.0                                  # px around a handle that grab it

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self._counts: np.ndarray | None = None       # histogram bin counts
        self._h0, self._h1 = 0.0, 1.0                # histogram range
        self._bars: tuple[np.ndarray, np.ndarray] | None = None   # (edges in values, log1p heights) as drawn
        self._lo, self._hi, self._gamma = 0.0, 1.0, 1.0
        self._alo, self._ahi, self._agamma = 0.0, 1.0, 2.0
        self._table = LUTS["Gray"]
        self._tint = QtGui.QColor(200, 200, 204)
        self._integer = False
        self._empty = True                              # no channel: nothing to draw or drag
        self._fixed: tuple[float, float] | None = None  # axis of the 2D view (set_axis)
        self._axis: tuple[float, float] | None = None   # frozen while dragging
        self._drag: str | None = None                   # "lo" | "hi" | "both" | "either"
        self._hover: str | None = None
        self._mouse_x: float | None = None
        self._press_x = 0.0
        self._press_window = (0.0, 1.0)
        self.setToolTip("Drag the yellow lines to set Min / Max, drag between them to move the window.\n"
                        "Grey curve: brightness (gamma).  Dashed blue: opacity, which follows the window\n"
                        "(dim voxels are more transparent).  The strip shows the colour of each value.")

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(300, 110)

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(120, 110)

    # -- data ----------------------------------------------------------------------------

    def set_histogram(self, counts, lo: float, hi: float) -> None:
        """Bin counts over [lo, hi] (None: no histogram, only the axis)."""
        self._counts = None if counts is None else np.asarray(counts, dtype=np.float64)
        self._h0 = float(lo)
        self._h1 = float(hi) if hi > lo else float(lo) + 1.0
        self._bars = None
        self.update()

    def set_channel(self, cs: ChannelSettings) -> None:
        """Window, gammas and colours of *cs*."""
        self._lo, self._hi, self._gamma = float(cs.cmin), float(cs.cmax), float(cs.cgamma)
        self._alo, self._ahi, self._agamma = float(cs.amin), float(cs.amax), float(cs.agamma)
        self._table = cs.lut_table()
        self._tint = _tint(cs)
        self._empty = False
        self.update()

    def set_axis(self, axis: tuple[float, float] | None) -> None:
        """Plot at least the values *axis* (lo, hi), e.g. the 2D histogram's axis; None: the histogram range."""
        axis = (float(axis[0]), float(axis[1])) if axis is not None and axis[1] > axis[0] else None
        if axis != self._fixed:
            self._fixed = axis
            self.update()

    def set_integer(self, on: bool) -> None:
        """Integer data: dragged values are whole numbers, the histogram is drawn per value."""
        if bool(on) != self._integer:
            self._integer = bool(on)
            self._bars = None
            self.update()

    def clear(self) -> None:
        """No channel: an empty plot that ignores the mouse."""
        self._counts = self._bars = None
        self._drag = self._axis = self._hover = self._mouse_x = None
        self._empty = True
        self.update()

    def window(self) -> tuple[float, float]:
        return self._lo, self._hi

    def axis_range(self) -> tuple[float, float]:
        """Values at the left and right end of the plot."""
        if self._axis is not None:
            return self._axis
        x0 = min(self._h0, self._lo, self._alo)
        x1 = max(self._h1, self._hi, self._ahi)
        if self._fixed is not None:
            x0, x1 = min(x0, self._fixed[0]), max(x1, self._fixed[1])
        return (x0, x1) if x1 > x0 else (x0, x0 + 1.0)

    def value_to_x(self, v: float) -> float:
        """Widget x coordinate of a value (also for tests)."""
        return self._to_x(v, self._plot_rect(), self.axis_range())

    # -- geometry ------------------------------------------------------------------------

    def _plot_rect(self) -> QtCore.QRectF:
        return QtCore.QRectF(self.rect()).adjusted(8, 7, -8, -28)

    @staticmethod
    def _to_x(v: float, r: QtCore.QRectF, axis: tuple[float, float]) -> float:
        return r.left() + (v - axis[0]) / (axis[1] - axis[0]) * r.width()

    @staticmethod
    def _to_v(x: float, r: QtCore.QRectF, axis: tuple[float, float]) -> float:
        return axis[0] + (x - r.left()) / max(r.width(), 1.0) * (axis[1] - axis[0])

    def _histogram_bars(self) -> tuple[np.ndarray, np.ndarray] | None:
        """Bin edges (values) and log1p heights to draw.

        For integer data the bins are narrower than or not a multiple of one count
        (512 bins over e.g. 0..255 or 0..3200), so some hold no whole number or one more
        than their neighbours: they are drawn as counts per value, a bin without a whole
        number joining the previous one (no comb, no ripple).
        """
        if self._bars is None and self._counts is not None and self._counts.size:
            c = self._counts
            edges = np.linspace(self._h0, self._h1, c.size + 1)
            if self._integer:
                first = np.ceil(edges[:-1] - 1e-9)
                per_bin = np.ceil(edges[1:] - 1e-9) - first
                per_bin[-1] = np.floor(edges[-1] + 1e-9) - first[-1] + 1     # numpy's last bin is closed
                keep = (per_bin > 0) | (c > 0)
                c = c[keep] / np.maximum(per_bin[keep], 1)
                edges = np.append(edges[:-1][keep], edges[-1])
            self._bars = (edges, np.log1p(c))
        return self._bars

    def _hit(self, x: float) -> str | None:
        """What a press at *x* grabs: a handle, the window ("both"), or nothing."""
        r, axis = self._plot_rect(), self.axis_range()
        xl, xh = self._to_x(self._lo, r, axis), self._to_x(self._hi, r, axis)
        dl, dh = abs(x - xl), abs(x - xh)
        if dl <= self.TOLERANCE and dh <= self.TOLERANCE:
            if abs(xh - xl) < 1.0:
                return "either"          # the lines coincide: the drag direction decides
            return "lo" if dl < dh else "hi"
        if dl <= self.TOLERANCE:
            return "lo"
        if dh <= self.TOLERANCE:
            return "hi"
        return "both" if xl < x < xh else None

    # -- painting ------------------------------------------------------------------------

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(24, 24, 26))
        r = self._plot_rect()
        if self._empty or r.width() < 4 or r.height() < 4:
            return
        axis = self.axis_range()
        x0, x1 = axis
        # histogram
        bars = self._histogram_bars()
        if bars is not None and bars[1].size and bars[1].max() > 0:
            edges = r.left() + (bars[0] - x0) / (x1 - x0) * r.width()
            ys = r.bottom() - bars[1] / bars[1].max() * r.height()
            poly = QtGui.QPolygonF()
            poly.append(QtCore.QPointF(edges[0], r.bottom()))
            for i in range(ys.size):
                poly.append(QtCore.QPointF(edges[i], ys[i]))
                poly.append(QtCore.QPointF(edges[i + 1], ys[i]))
            poly.append(QtCore.QPointF(edges[-1], r.bottom()))
            path = QtGui.QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()
            p.save()
            p.setClipRect(r)
            tint = QtGui.QColor(self._tint)
            tint.setAlpha(165)
            p.fillPath(path, tint)
            p.restore()
        p.setPen(QtGui.QColor(62, 62, 68))
        p.drawLine(QtCore.QPointF(r.left(), r.bottom()), QtCore.QPointF(r.right(), r.bottom()))
        # outside the window: shaded
        xl = min(max(self._to_x(self._lo, r, axis), r.left()), r.right())
        xh = min(max(self._to_x(self._hi, r, axis), r.left()), r.right())
        shade = QtGui.QColor(0, 0, 0, 115)
        p.fillRect(QtCore.QRectF(r.left(), r.top(), xl - r.left(), r.height()), shade)
        p.fillRect(QtCore.QRectF(xh, r.top(), r.right() - xh, r.height()), shade)
        # curves, sampled per pixel column
        w = max(2, int(r.width()))
        frac = np.arange(w + 1) / w
        values = x0 + frac * (x1 - x0)
        xs = r.left() + frac * r.width()

        def curve(lo: float, hi: float, g: float) -> QtGui.QPolygonF:
            t = np.clip((values - lo) / max(hi - lo, 1e-12), 0.0, 1.0) ** g
            ys = r.bottom() - t * r.height()
            return QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in zip(xs, ys)])

        p.setRenderHint(QtGui.QPainter.Antialiasing)
        alpha = QtGui.QColor(ALPHA_COLOR)
        alpha.setAlpha(190)
        p.setPen(QtGui.QPen(alpha, 1.3, Qt.DashLine))
        p.drawPolyline(curve(self._alo, self._ahi, self._agamma))
        p.setPen(QtGui.QPen(QtGui.QColor(228, 228, 232), 1.6))
        p.drawPolyline(curve(self._lo, self._hi, self._gamma))
        # colour strip: the colour each value is shown with
        mid = values[:-1] + (values[1] - values[0]) / 2
        t = np.clip((mid - self._lo) / max(self._hi - self._lo, 1e-12), 0.0, 1.0) ** self._gamma
        rgb = np.asarray(self._table)[(t * 255 + 0.5).astype(int)]
        p.drawImage(QtCore.QRectF(r.left(), r.bottom() + 4, r.width(), 8), rgb_to_qimage(rgb[None]))
        # handles: lines with a grip on top
        for which, x in (("lo", xl), ("hi", xh)):
            grabbed = self._drag if self._drag is not None else self._hover
            active = grabbed in (which, "either") or self._drag == "both"
            p.setPen(QtGui.QPen(HANDLE_COLOR, 2.6 if active else 1.7))
            p.drawLine(QtCore.QPointF(x, r.top()), QtCore.QPointF(x, r.bottom() + 12))
            p.setPen(Qt.NoPen)
            p.setBrush(HANDLE_COLOR)
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x - 4.5, r.top() - 6), QtCore.QPointF(x + 4.5, r.top() - 6),
                                           QtCore.QPointF(x, r.top())]))
        # axis ends, and the value under the mouse
        font = QtGui.QFont(p.font())
        font.setPixelSize(10)
        p.setFont(font)
        p.setPen(QtGui.QColor(140, 140, 146))
        ty = r.bottom() + 14
        half = r.width() / 2
        p.drawText(QtCore.QRectF(r.left(), ty, half, 13), Qt.AlignLeft | Qt.AlignTop, _fmt(x0))
        p.drawText(QtCore.QRectF(r.left() + half, ty, half, 13), Qt.AlignRight | Qt.AlignTop, _fmt(x1))
        if self._mouse_x is not None and r.left() <= self._mouse_x <= r.right():
            v = self._to_v(self._mouse_x, r, axis)
            p.setPen(QtGui.QColor(200, 200, 205))
            p.drawText(QtCore.QRectF(r.left(), ty, r.width(), 13), Qt.AlignHCenter | Qt.AlignTop,
                       _fmt(round(v) if self._integer else v))

    # -- mouse ---------------------------------------------------------------------------

    def mousePressEvent(self, ev) -> None:
        if ev.button() != Qt.LeftButton or self._empty:
            return
        x = ev.localPos().x()
        r = self._plot_rect()
        self._axis = self.axis_range()
        kind = self._hit(x)
        self._press_x = x
        self._press_window = (self._lo, self._hi)
        if kind is None:  # outside the window: the nearer handle jumps here, then follows the mouse
            kind = "lo" if x < self._to_x(self._lo, r, self._axis) else "hi"
            v = min(max(self._to_v(x, r, self._axis), self._axis[0]), self._axis[1])
            self._press_window = (v, self._hi) if kind == "lo" else (self._lo, v)
        self._drag = kind
        self.setCursor(Qt.ClosedHandCursor if kind == "both" else Qt.SizeHorCursor)
        self._drag_to(x)

    def mouseMoveEvent(self, ev) -> None:
        x = ev.localPos().x()
        if self._drag is not None:
            if ev.buttons() & Qt.LeftButton:
                self._drag_to(x)
                return
            self._drag = self._axis = None   # the release was missed (e.g. a dialog opened during the drag)
        if self._empty:
            return
        self._mouse_x = x
        hover = self._hit(x)
        if hover != self._hover:
            self._hover = hover
        self.setCursor(Qt.SizeHorCursor if hover in ("lo", "hi", "either") else
                       Qt.OpenHandCursor if hover == "both" else Qt.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() != Qt.LeftButton or self._drag is None:
            return
        self._drag_to(ev.localPos().x())
        self._drag = None
        self._axis = None             # the axis may follow the window again
        self._hover = self._hit(ev.localPos().x())
        self.update()

    def leaveEvent(self, ev) -> None:
        self._mouse_x = None
        self._hover = None
        self.update()
        super().leaveEvent(ev)

    def _drag_to(self, x: float) -> None:
        """Move the grabbed handle(s) by the mouse movement since the press."""
        axis = self._axis or self.axis_range()
        x0, x1 = axis
        r = self._plot_rect()
        dv = (x - self._press_x) / max(r.width(), 1.0) * (x1 - x0)
        lo, hi = self._press_window
        gap = 1.0 if self._integer else (x1 - x0) * 1e-4
        kind = self._drag
        if kind == "either":
            if abs(x - self._press_x) < 1.0:
                return
            kind = self._drag = "hi" if x > self._press_x else "lo"
        if kind == "both":
            width = hi - lo
            lo = min(max(lo + dv, x0), max(x1 - width, x0))
            if self._integer:
                lo = float(round(lo))
            hi = lo + width
        elif kind == "lo":
            lo = min(max(lo + dv, x0), hi - gap)
            if self._integer:
                lo = float(min(round(lo), math.floor(hi - gap)))
        else:
            hi = max(min(hi + dv, x1), lo + gap)
            if self._integer:
                hi = float(max(round(hi), math.ceil(lo + gap)))
        if (lo, hi) != (self._lo, self._hi):
            self._lo, self._hi = lo, hi
            self.update()
            self.windowEdited.emit(lo, hi)


# -----------------------------------------------------------------------------
# light direction
# -----------------------------------------------------------------------------

class _LightBall(QtWidgets.QWidget):
    """A sphere seen from the viewer, lit from where the light comes from; a click or drag moves the light.

    The direction is (azimuth, elevation) in degrees relative to the view, as
    msr_volume.light_from_angles: the dot is at (cos el cos az, cos el sin az) of the disc
    (x right, y up), the centre is light from the front, the rim light from the side, and a
    hollow dot light from behind (elevation below 0).  A drag sets the elevation from the
    distance to the centre (acos r): the front hemisphere, or the back one when the light
    was behind at the press.  *directionEdited* reports every step; set_direction does not emit.
    """

    directionEdited = QtCore.pyqtSignal(float, float)   # azimuth, elevation, while dragging
    SIZE = 84                                            # px, square

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setFocusPolicy(Qt.NoFocus)                  # the 3D view keeps its keys
        self.setCursor(Qt.CrossCursor)
        self._az, self._el = light_angles(LIGHT_FROM_DEFAULT)
        self._drag = False
        self._behind = False                             # the drag keeps the light behind the sample
        self.setToolTip("Where the light comes from, as seen in the view: click or drag the dot.\n"
                        "Centre: light from the front. Rim: light from the side. A hollow dot is light from\n"
                        "behind (Elevation below 0); dragging keeps it behind.")

    def set_direction(self, azimuth: float, elevation: float) -> None:
        """Show the light at *azimuth*, *elevation* (degrees, relative to the view) without emitting."""
        az, el = float(azimuth) % 360.0, min(max(float(elevation), -90.0), 90.0)
        if (az, el) != (self._az, self._el):
            self._az, self._el = az, el
            self.update()

    def direction(self) -> tuple[float, float]:
        return self._az, self._el

    def _disc(self) -> tuple[QtCore.QPointF, float]:
        return QtCore.QPointF(self.width() / 2.0, self.height() / 2.0), min(self.width(), self.height()) / 2.0 - 5.0

    def dot(self) -> QtCore.QPointF:
        """Widget position of the dot (also for tests)."""
        c, r = self._disc()
        a, e = math.radians(self._az), math.radians(self._el)
        return QtCore.QPointF(c.x() + r * math.cos(e) * math.cos(a), c.y() - r * math.cos(e) * math.sin(a))

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(24, 24, 26))
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        c, r = self._disc()
        dot = self.dot()
        on, behind = self.isEnabled(), self._el < 0.0
        grad = QtGui.QRadialGradient(c, r, c + (dot - c) * 0.85)   # bright where the light comes from
        if not on:
            stops = ((0.0, (112, 112, 116)), (1.0, (44, 44, 48)))
        elif behind:                                               # lit from behind: the front stays dim
            stops = ((0.0, (128, 128, 134)), (0.55, (64, 64, 70)), (1.0, (36, 36, 40)))
        else:
            stops = ((0.0, (250, 250, 250)), (0.4, (164, 164, 170)), (1.0, (42, 42, 46)))
        for t, rgb in stops:
            grad.setColorAt(t, QtGui.QColor(*rgb))
        p.setPen(QtGui.QPen(QtGui.QColor(96, 96, 102), 1.0))
        p.setBrush(QtGui.QBrush(grad))
        p.drawEllipse(c, r, r)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 40), 1.0))   # the screen axes
        p.drawLine(QtCore.QPointF(c.x() - r, c.y()), QtCore.QPointF(c.x() + r, c.y()))
        p.drawLine(QtCore.QPointF(c.x(), c.y() - r), QtCore.QPointF(c.x(), c.y() + r))
        color = QtGui.QColor(HANDLE_COLOR) if on else QtGui.QColor(140, 140, 146)
        if behind:
            p.setPen(QtGui.QPen(color, 2.0))
            p.setBrush(Qt.NoBrush)
        else:
            p.setPen(QtGui.QPen(QtGui.QColor(24, 24, 26), 1.2))
            p.setBrush(color)
        p.drawEllipse(dot, 4.5, 4.5)

    def mousePressEvent(self, ev) -> None:
        if ev.button() != Qt.LeftButton:
            return
        self._drag = True
        self._behind = self._el < 0.0
        self._drag_to(ev.localPos())

    def mouseMoveEvent(self, ev) -> None:
        if self._drag:
            if ev.buttons() & Qt.LeftButton:
                self._drag_to(ev.localPos())
            else:
                self._drag = False   # the release was missed

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton and self._drag:
            self._drag_to(ev.localPos())
            self._drag = False

    def wheelEvent(self, ev) -> None:
        ev.ignore()                  # the tab scrolls

    def _drag_to(self, pos: QtCore.QPointF) -> None:
        c, r = self._disc()
        x, y = (pos.x() - c.x()) / r, (c.y() - pos.y()) / r
        d = math.hypot(x, y)
        el = math.degrees(math.acos(min(d, 1.0)))
        if self._behind:
            el = -el
        az = math.degrees(math.atan2(y, x)) % 360.0 if d > 1e-9 else self._az
        if (az, el) != (self._az, self._el):
            self._az, self._el = az, el
            self.update()
            self.directionEdited.emit(az, el)


# -----------------------------------------------------------------------------
# channel list
# -----------------------------------------------------------------------------

class _ChannelRow(QtWidgets.QWidget):
    """One channel: visibility, colour menu, name and window; a click selects it for the contrast editor."""

    clicked = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected = False
        self._hover = False
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(5, 2, 6, 2)
        lay.setSpacing(6)
        self.visible = QtWidgets.QCheckBox()
        self.visible.setToolTip("Show this channel in 3D")
        self.color = QtWidgets.QToolButton()
        self.color.setIconSize(QtCore.QSize(30, 14))
        self.color.setAutoRaise(True)
        self.color.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.color.setToolTip("Colour or lookup table of this channel")
        self.name = ElidedLabel()
        self.levels = QtWidgets.QLabel()
        self.levels.setStyleSheet(HINT_STYLE)
        self.levels.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.visible)
        lay.addWidget(self.color)
        lay.addWidget(self.name, 1)
        lay.addWidget(self.levels)

    def set_selected(self, on: bool) -> None:
        if on == self.selected and self.name.font().bold() == on:
            return
        self.selected = on
        font = QtGui.QFont(self.name.font())
        font.setBold(on)
        self.name.setFont(font)
        self.update()

    def set_dimmed(self, on: bool) -> None:
        color = QtGui.QColor("#9a9a9a") if on else self.palette().color(QtGui.QPalette.WindowText)
        pal = self.name.palette()
        if pal.color(QtGui.QPalette.WindowText) != color:
            pal.setColor(QtGui.QPalette.WindowText, color)
            self.name.setPalette(pal)
            self.name.update()

    def paintEvent(self, ev) -> None:
        if self.selected or self._hover:
            p = QtGui.QPainter(self)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(40, 110, 190, 120) if self.selected else QtGui.QColor(255, 255, 255, 14))
            p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)

    def enterEvent(self, ev) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, ev) -> None:
        self._hover = False
        self.update()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()


# -----------------------------------------------------------------------------
# panel
# -----------------------------------------------------------------------------

class VolumePanel(QtWidgets.QWidget):
    """Controls of the 3D view (the viewer's 3D tab); edits the view's settings in place.

    *view* needs the VolumeView attributes channels, settings, camera, volume, the
    signal cameraChanged and the methods settings_changed() and set_preset(name);
    preview / set_preview, z_scale / set_z_scale and the signal lightNotice(str) (a
    notice under Lighting, "" for none) are used when it has them.  The
    info line shows the volume (set_volume) and, below it, the text of set_info (e.g.
    the GPU or an error).  The viewer tells the Resolution row which factors Auto and
    Full mean (set_resolution_info) and the 2D histogram axis of each channel (set_axes).
    """

    resolutionChanged = QtCore.pyqtSignal(str)    # "auto" | "full" | "half" | "quarter"
    memoryLimitChanged = QtCore.pyqtSignal(float)  # "Memory limit": 0 = Auto, else GB
    fromTwoDRequested = QtCore.pyqtSignal(int)    # channel index: copy the 2D display range, gamma 1 (viewer, then
    #                                               refresh()); once per channel with Shift
    linkChanged = QtCore.pyqtSignal(bool)         # "Follow 2D" switched: 2D levels -> 3D windows and back
    windowEdited = QtCore.pyqtSignal(int, float, float)   # channel index, min, max edited here (for Follow 2D)
    saveRequested = QtCore.pyqtSignal()           # "Save PNG…"
    copyRequested = QtCore.pyqtSignal()           # "Copy image"
    animateRequested = QtCore.pyqtSignal()        # "Animate…"
    turntableRequested = QtCore.pyqtSignal()      # "360° video…"
    cancelRequested = QtCore.pyqtSignal()         # cancel loading
    reloadRequested = QtCore.pyqtSignal()         # "Reload" after a cancelled or failed load (show_reload)
    overlayChanged = QtCore.pyqtSignal()          # bounding box, scale bar or axes switched in the panel
    compositeRequested = QtCore.pyqtSignal(bool)  # composite line: True all channels of this size, False selected only
    previewChanged = QtCore.pyqtSignal(str)       # "While moving" (PREVIEW_MODES), already set on the view
    zScaleChanged = QtCore.pyqtSignal(float)      # "Z scale", already set on the view
    flipUpwardChanged = QtCore.pyqtSignal(bool)   # "Flip upward scans" switched (the volume is loaded again)

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.volume: Volume | None = None
        self.current = 0                          # channel shown in the contrast editor
        self.rows: list[_ChannelRow] = []
        self._initial: dict = {}                  # snapshot key -> ChannelSettings when first shown (Reset; also
                                                  # the channels seen in 3D: set_volume lights only new ones)
        self._shown: list[ChannelSettings] = []   # the channels of the last volume shown (set_volume: were they lit)
        self._axes: dict = {}                     # snapshot key -> 2D histogram axis (set_axes)
        self._auto_factor: tuple | None = None    # set_resolution_info: what Auto and Full load ...
        self._full_factor: tuple | None = None
        self._shown_mode: str | None = None       # ... the resolution mode of the volume shown
        self._full_capped = False                 # ... and whether Full is binned by the memory cap
        self._loading = False
        self._wheel_guard = _WheelGuard(self)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.title = QtWidgets.QLabel("3D view")
        font = QtGui.QFont(self.title.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title.setFont(font)
        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet(HINT_STYLE)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.extra = QtWidgets.QLabel()
        self.extra.setWordWrap(True)
        self.extra.setStyleSheet(HINT_STYLE)
        self.extra.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.extra.hide()
        lay.addWidget(self.title)
        lay.addWidget(self.info)
        lay.addWidget(self.extra)
        # resolution, and a notice while the volume is binned
        rrow = QtWidgets.QHBoxLayout()
        rrow.setSpacing(6)
        self.res_combo = QtWidgets.QComboBox()
        for label, key in RESOLUTIONS:
            self.res_combo.addItem(label, key)
        self.res_combo.currentIndexChanged.connect(lambda _: self.resolutionChanged.emit(self.resolution()))
        rrow.addWidget(QtWidgets.QLabel("Resolution"))
        rrow.addWidget(self.res_combo, 1)
        lay.addLayout(rrow)
        # memory limit of a volume: Auto (the free memory) or a size set here
        mrow = QtWidgets.QHBoxLayout()
        mrow.setSpacing(6)
        self.mem_combo = QtWidgets.QComboBox()
        self.mem_combo.addItem("Auto", 0.0)
        for gb in MEMORY_LIMIT_CHOICES:
            self.mem_combo.addItem(f"{gb:g} GB", float(gb))
        self.mem_combo.addItem("Other…", -1.0)
        self.mem_combo.activated.connect(self._memory_chosen)
        mrow.addWidget(QtWidgets.QLabel("Memory limit"))
        mrow.addWidget(self.mem_combo, 1)
        lay.addLayout(mrow)
        self.mem_warn = QtWidgets.QLabel()
        self.mem_warn.setWordWrap(True)
        self.mem_warn.setStyleSheet(NOTICE_STYLE)
        self.mem_warn.hide()
        lay.addWidget(self.mem_warn)
        self._limit_gb = 0.0                      # set_memory_limit: the setting (0 = Auto) ...
        self._limit = None                        # ... the limit in bytes, why, Auto's limit, memory status
        self._limit_why = ""
        self._auto_limit = None
        self._mem_status: dict = {}
        nrow = QtWidgets.QHBoxLayout()
        nrow.setSpacing(6)
        self.binned = QtWidgets.QLabel()
        self.binned.setWordWrap(True)
        self.binned.setStyleSheet(NOTICE_STYLE)
        self.b_full_res = QtWidgets.QPushButton("Full resolution")
        self.b_full_res.clicked.connect(lambda: self.res_combo.setCurrentIndex(self.res_combo.findData("full")))
        nrow.addWidget(self.binned, 1)
        nrow.addWidget(self.b_full_res, 0, Qt.AlignTop)
        lay.addLayout(nrow)
        self.binned.hide()
        self.b_full_res.hide()
        self._resolution_tips()
        # loading
        self.load_label = ElidedLabel()
        self.load_label.hide()
        load_row = QtWidgets.QHBoxLayout()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setFormat("%v / %m")
        self.progress.hide()
        self.cancel = QtWidgets.QPushButton("Cancel")
        self.cancel.setToolTip("Stop loading the volume")
        self.cancel.clicked.connect(self._on_cancel)
        self.cancel.hide()
        load_row.addWidget(self.progress, 1)
        load_row.addWidget(self.cancel)
        lay.addWidget(self.load_label)
        lay.addLayout(load_row)
        self.reload = QtWidgets.QPushButton("Reload")
        self.reload.setToolTip("Load the volume of the current selection again")
        self.reload.clicked.connect(self.reloadRequested)
        self.reload.hide()
        reload_row = QtWidgets.QHBoxLayout()
        reload_row.addWidget(self.reload)
        reload_row.addStretch(1)
        lay.addLayout(reload_row)

        # -- channels --------------------------------------------------------------------
        self.channels_box = QtWidgets.QGroupBox("Channels")
        cl = QtWidgets.QVBoxLayout(self.channels_box)
        cl.setSpacing(4)
        self.rows_lay = QtWidgets.QVBoxLayout()
        self.rows_lay.setSpacing(1)
        cl.addLayout(self.rows_lay)
        # composite line (set_composite): which of the file's channels of this size are shown, and how to add them
        self.comp_frame = QtWidgets.QFrame()
        self.comp_frame.setObjectName("compositeLine")
        fl = QtWidgets.QVBoxLayout(self.comp_frame)
        fl.setContentsMargins(8, 6, 8, 6)
        fl.setSpacing(5)
        self.comp_text = QtWidgets.QLabel()
        self.comp_text.setWordWrap(True)
        fl.addWidget(self.comp_text)
        crow = QtWidgets.QHBoxLayout()
        crow.setSpacing(4)
        self.comp_all = QtWidgets.QPushButton()
        self.comp_all.clicked.connect(lambda: self.compositeRequested.emit(not self._comp_on))
        self.comp_choose = QtWidgets.QPushButton("Choose channels")   # a menu (set_composite_menu)
        self.comp_choose.setToolTip("Tick the channels of the composite (also the arrow ▾ next to Composite\n"
                                    "in the toolbar, or View ▸ Composite channels)")
        crow.addWidget(self.comp_all)
        crow.addWidget(self.comp_choose)
        crow.addStretch(1)
        fl.addLayout(crow)
        self.comp_frame.hide()
        self._comp_on = False
        self._comp_icon: QtGui.QIcon | None = None
        cl.addWidget(self.comp_frame)
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #e0a040;")
        self.note.hide()
        cl.addWidget(self.note)
        self.rows_hint = QtWidgets.QLabel("Click a channel or choose it under Contrast to edit its contrast.")
        self.rows_hint.setWordWrap(True)
        self.rows_hint.setStyleSheet(HINT_STYLE)
        cl.addWidget(self.rows_hint)
        lay.addWidget(self.channels_box)

        # -- contrast --------------------------------------------------------------------
        self.contrast_box = QtWidgets.QGroupBox("Contrast")
        vl = QtWidgets.QVBoxLayout(self.contrast_box)
        self.ch_combo = QtWidgets.QComboBox()
        self.ch_combo.setIconSize(QtCore.QSize(22, 12))
        self.ch_combo.setToolTip("The channel whose contrast is edited below (or click it in the list above)")
        self.ch_combo.currentIndexChanged.connect(self.select_channel)
        vl.addWidget(self.ch_combo)
        self.tf = TransferFunctionWidget()
        self.tf.windowEdited.connect(self._on_tf)
        vl.addWidget(self.tf)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(6)
        self.cmin = _ValueSpin()
        self.cmax = _ValueSpin()
        self.cmin.setToolTip("Values at or below Min are black and fully transparent")
        self.cmax.setToolTip("Values at or above Max have the full colour and opacity")
        for sb in (self.cmin, self.cmax):
            sb.setKeyboardTracking(False)
            sb.setRange(-1e9, 1e9)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.cmin.valueChanged.connect(self._on_min)
        self.cmax.valueChanged.connect(self._on_max)
        self.gamma = QtWidgets.QDoubleSpinBox()
        self.gamma.setRange(0.10, 5.00)
        self.gamma.setSingleStep(0.05)
        self.gamma.setDecimals(2)
        self.gamma.setValue(1.0)
        self.gamma.setKeyboardTracking(False)
        self.gamma.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.gamma.setToolTip("Brightness curve between Min and Max: below 1 brightens dim voxels,\n"
                              "above 1 darkens them (1 = linear)")
        self.gamma.valueChanged.connect(self._on_gamma)
        self.weight = QtWidgets.QSlider(Qt.Horizontal)
        self.weight.setRange(0, 100)
        self.weight.setValue(100)
        self.weight.setToolTip("Weight of this channel in the rendering (3Dscript's channel weight); 0 hides it")
        self.weight.valueChanged.connect(self._on_weight)
        self.weight_label = QtWidgets.QLabel("100 %")
        self.weight_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.weight_label.setFixedWidth(self.weight_label.fontMetrics().horizontalAdvance("100 %") + 4)
        wrow = QtWidgets.QHBoxLayout()
        wrow.setSpacing(4)
        wrow.addWidget(self.weight, 1)
        wrow.addWidget(self.weight_label)
        self.agamma = QtWidgets.QDoubleSpinBox()
        self.agamma.setRange(0.10, 5.00)
        self.agamma.setSingleStep(0.1)
        self.agamma.setDecimals(2)
        self.agamma.setValue(2.0)
        self.agamma.setKeyboardTracking(False)
        self.agamma.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.agamma.setToolTip("Opacity curve between Min and Max (3Dscript's alpha gamma, dashed blue): above 1 dim\n"
                               "voxels are more transparent (2 is the default), 1 = opacity in proportion to the value.\n"
                               "Not used by Maximum intensity.")
        self.agamma.valueChanged.connect(self._on_agamma)
        self.follow_2d = QtWidgets.QCheckBox("Follow 2D")
        self.follow_2d.setToolTip("Keep Min / Max of every channel equal to the levels of its stack in the 2D view:\n"
                                  "edits in the Display tab move the 3D window, edits here move the 2D levels.")
        self.follow_2d.toggled.connect(self.linkChanged)
        grid.addWidget(QtWidgets.QLabel("Min"), 0, 0)
        grid.addWidget(self.cmin, 0, 1)
        grid.addWidget(QtWidgets.QLabel("Max"), 0, 2)
        grid.addWidget(self.cmax, 0, 3)
        grid.addWidget(QtWidgets.QLabel("Gamma"), 1, 0)
        grid.addWidget(self.gamma, 1, 1)
        grid.addWidget(QtWidgets.QLabel("Weight"), 1, 2)
        grid.addLayout(wrow, 1, 3)
        grid.addWidget(QtWidgets.QLabel("Opacity γ"), 2, 0)
        grid.addWidget(self.agamma, 2, 1)
        grid.addWidget(self.follow_2d, 2, 2, 1, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        vl.addLayout(grid)
        brow = QtWidgets.QHBoxLayout()
        brow.setSpacing(4)
        self.b_auto = _tool_button("Auto", "0.1 – 99.9 % of the volume\nShift+click: every channel", self._auto)
        self.b_full = _tool_button("Full", "Whole value range of the volume\nShift+click: every channel", self._full)
        self.b_2d = _tool_button("2D", "Min / Max of the 2D view of this channel, and gamma 1\n"
                                 "Shift+click: every channel\n"
                                 "Maximum intensity on a black background then looks as in 2D. The transparency\n"
                                 "modes look darker: dim voxels are also more transparent (dashed curve).",
                                 self._from_2d)
        self.b_reset = _tool_button("Reset", "Every channel back to the colour, window, gamma, weight, visibility and\n"
                                    "lighting (on or off, material) it had when it was first shown in 3D.\n"
                                    "The direction of the light and the shadows stay.", self._reset)
        for b in (self.b_auto, self.b_full, self.b_2d, self.b_reset):
            brow.addWidget(b)
        vl.addLayout(brow)
        lay.addWidget(self.contrast_box)

        # -- lighting --------------------------------------------------------------------
        self.light_box = QtWidgets.QGroupBox("Lighting")
        ll = QtWidgets.QVBoxLayout(self.light_box)
        self._light_parts: list[QtWidgets.QWidget] = []   # enabled while Light is on
        self.light_on = QtWidgets.QCheckBox("Light")
        o, d, s, n = LIGHT_MATERIAL
        self._light_tip = ("Light every channel (3Dscript's lighting), from the direction below.\n"
                           "Switched on while every channel has 3Dscript's default material (object 1, diffuse 0,\n"
                           f"specular 0, which shows no light), every channel gets object {o:g}, diffuse {d:g},\n"
                           f"specular {s:g} and shininess {n:g}.\n"
                           "Scripts can light channels one by one (change channel 1 lighting to on).")
        self.light_on.setToolTip(self._light_tip)
        # clicked, not toggled: a click on the partly ticked box (some channels lit) lights every channel
        self.light_on.clicked.connect(lambda *_: self._on_light(self.light_on.checkState() != Qt.Unchecked))
        ll.addWidget(self.light_on)
        mgrid = QtWidgets.QGridLayout()
        mgrid.setHorizontalSpacing(6)
        self.material: dict[str, QtWidgets.QDoubleSpinBox] = {}
        materials = (("k_object", "Object", 2.0, 0.05, 2,
                      "Object light (3Dscript): the share of the unlit colour that is kept (1: all of it)"),
                     ("k_diffuse", "Diffuse", 2.0, 0.05, 2,
                      "Diffuse light (3Dscript): brightness of the surfaces that face the light"),
                     ("k_specular", "Specular", 2.0, 0.05, 2,
                      "Specular light (3Dscript): strength of the highlights that reflect the light to the viewer"),
                     ("shininess", "Shininess", 100.0, 1.0, 1,
                      "Shininess (3Dscript): higher values make the highlights smaller and sharper"))
        for k, (attr, label, top, step, decimals, tip) in enumerate(materials):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setRange(0.0, top)
            sb.setSingleStep(step)
            sb.setDecimals(decimals)
            sb.setKeyboardTracking(False)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            sb.setToolTip(tip + ".\nShows the channel chosen under Contrast; an edit applies to every channel.")
            sb.valueChanged.connect(lambda v, attr=attr: self._on_material(attr, v))
            text = QtWidgets.QLabel(label)
            text.setToolTip(sb.toolTip())
            mgrid.addWidget(text, k // 2, 2 * (k % 2))
            mgrid.addWidget(sb, k // 2, 2 * (k % 2) + 1)
            self.material[attr] = sb
            self._light_parts += [text, sb]
        mgrid.setColumnStretch(1, 1)
        mgrid.setColumnStretch(3, 1)
        ll.addLayout(mgrid)
        drow = QtWidgets.QHBoxLayout()   # direction: the ball, the angles relative to the view, the frame
        drow.setSpacing(8)
        self.light_ball = _LightBall()
        self.light_ball.directionEdited.connect(self._on_light_ball)
        drow.addWidget(self.light_ball, 0, Qt.AlignTop)
        dgrid = QtWidgets.QGridLayout()
        dgrid.setHorizontalSpacing(6)
        self.light_az = _AzimuthSpin()
        self.light_az.setToolTip("Where the light comes from in the plane of the screen, counter-clockwise from the\n"
                                 "right: 0° from the right, 90° from above, 180° from the left, 270° from below")
        self.light_el = QtWidgets.QDoubleSpinBox()
        self.light_el.setRange(-90.0, 90.0)
        self.light_el.setToolTip("Height of the light towards the viewer: 90° from the front, 0° from the side,\n"
                                 "below 0 from behind the sample (-90° from straight behind)")
        for sb in (self.light_az, self.light_el):
            sb.setDecimals(1)
            sb.setSingleStep(5.0)
            sb.setSuffix("°")
            sb.setKeyboardTracking(False)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            sb.valueChanged.connect(self._on_light_angles)
        self.light_frame = QtWidgets.QComboBox()
        for frame in LIGHT_FRAMES:
            self.light_frame.addItem(LIGHT_FRAME_LABELS[frame], frame)
        tip = ("Fixed to the view: the light keeps its place on the screen while the sample turns.\n"
               "Turns with the sample: the light turns with the sample, as if fixed to it.\n"
               "The ball and the angles always show the light as seen in the view now.")
        self.light_frame.setToolTip(tip)
        self.light_frame.currentIndexChanged.connect(self._on_light_frame)
        az_label, el_label = QtWidgets.QLabel("Azimuth"), QtWidgets.QLabel("Elevation")
        az_label.setToolTip(self.light_az.toolTip())
        el_label.setToolTip(self.light_el.toolTip())
        dgrid.addWidget(az_label, 0, 0)
        dgrid.addWidget(self.light_az, 0, 1)
        dgrid.addWidget(el_label, 1, 0)
        dgrid.addWidget(self.light_el, 1, 1)
        dgrid.addWidget(self.light_frame, 2, 0, 1, 2)
        dgrid.setColumnStretch(1, 1)
        dgrid.setRowStretch(3, 1)
        drow.addLayout(dgrid, 1)
        ll.addLayout(drow)
        self._light_parts += [self.light_ball, az_label, self.light_az, el_label, self.light_el, self.light_frame]
        shrow = QtWidgets.QHBoxLayout()
        shrow.setSpacing(4)
        self.shadows = QtWidgets.QCheckBox("Shadows")
        self.shadows.setToolTip("The light is blocked by the volume between a point and the light (not in 3Dscript).\n"
                                "The shadow volume is recomputed while the sample turns with the light fixed to the "
                                "view;\non slow graphics it follows when the turn stops.\n"
                                "With dense tissue, light from the front (high Elevation) works best.")
        self.shadows.toggled.connect(self._on_shadows)
        self.strength_label = QtWidgets.QLabel("Strength")
        self.shadow_strength = QtWidgets.QSlider(Qt.Horizontal)
        self.shadow_strength.setRange(0, 100)
        self.shadow_strength.setValue(100)
        self.shadow_strength.setToolTip("Strength of the shadows: 100 % blocks the light fully, 0 % casts no shadow")
        self.shadow_strength.valueChanged.connect(self._on_shadow_strength)
        self.shadow_label = QtWidgets.QLabel("100 %")
        self.shadow_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.shadow_label.setFixedWidth(self.shadow_label.fontMetrics().horizontalAdvance("100 %") + 4)
        for w in (self.strength_label, self.shadow_label):
            w.setToolTip(self.shadow_strength.toolTip())
        shrow.addWidget(self.shadows)
        shrow.addSpacing(6)
        shrow.addWidget(self.strength_label)
        shrow.addWidget(self.shadow_strength, 1)
        shrow.addWidget(self.shadow_label)
        ll.addLayout(shrow)
        self._light_parts.append(self.shadows)
        self.light_notice = QtWidgets.QLabel()   # the renderer's notices (set_light_notice)
        self.light_notice.setWordWrap(True)
        self.light_notice.setStyleSheet(NOTICE_STYLE)
        self.light_notice.hide()
        ll.addWidget(self.light_notice)
        lay.addWidget(self.light_box)

        # -- rendering -------------------------------------------------------------------
        self.render_box = QtWidgets.QGroupBox("Rendering")
        rf = QtWidgets.QFormLayout(self.render_box)
        self.algorithm = QtWidgets.QComboBox()
        for key in ALGORITHMS:
            self.algorithm.addItem(ALGORITHM_LABELS[key], key)
        self.algorithm.setToolTip("Independent transparency: every channel is composited front to back on its own.\n"
                                  "Combined transparency: the opacities of the channels attenuate each other.\n"
                                  "Maximum intensity: the brightest value along each ray (as the 2D maximum "
                                  "projection).\n"
                                  "Minimum intensity: the darkest value along each ray (inside the volume or the crop box).\n"
                                  "Mean intensity: the mean value along each ray (an average projection).\n\n"
                                  "Maximum intensity on a black background shows the same Min / Max as 2D. The\n"
                                  "transparency modes look darker: dim voxels are also more transparent (Opacity γ),\n"
                                  "and thin structures let the background through.")
        self.algorithm.currentIndexChanged.connect(self._on_algorithm)
        rf.addRow("Algorithm", self.algorithm)
        self.sampling = QtWidgets.QComboBox()
        for label, value in SAMPLING:
            self.sampling.addItem(f"{label} ({value:g} per voxel)", value)
        self.sampling.setToolTip("Samples per voxel along each ray: Fast is coarser, Fine smoother but slower.\n"
                                 "Saved images and animations use at least Normal.")
        self.sampling.currentIndexChanged.connect(self._on_sampling)
        rf.addRow("Sampling", self.sampling)
        self.preview = QtWidgets.QComboBox()
        for mode in PREVIEW_MODES:
            self.preview.addItem(PREVIEW_LABELS[mode], mode)
        self.preview.setToolTip("What is drawn while the view turns or zooms and while the contrast changes:\n"
                                "Fast: larger ray steps, where the z planes may show as stripes (half resolution\n"
                                "when frames are slow)\n"
                                "Smooth: half resolution at the normal step, no stripes\n"
                                "Full quality: always full quality (slower on large volumes)\n"
                                "Once the view rests, and in saved images and animations, it is always full quality.")
        self.preview.currentIndexChanged.connect(self._on_preview)
        rf.addRow("While moving", self.preview)
        self.background = QtWidgets.QToolButton()
        self.background.setIconSize(QtCore.QSize(30, 14))
        self.background.setToolTip("Background colour of the 3D view")
        self.background.clicked.connect(self._pick_background)
        rf.addRow("Background", self.background)
        orow = QtWidgets.QHBoxLayout()
        self.show_box = QtWidgets.QCheckBox("Bounding box")
        self.show_box.setToolTip("Outline the edges of the volume that face the viewer")
        self.show_scalebar = QtWidgets.QCheckBox("Scale bar")
        self.show_scalebar.setToolTip("Scale bar (B); its position and length below")
        self.show_axes = QtWidgets.QCheckBox("Axes")
        self.show_axes.setToolTip("x (red), y (green) and z (blue) axes of the volume, lower right\n"
                                  "(lower left while the scale bar is lower right)")
        for cb, attr in ((self.show_box, "show_box"), (self.show_scalebar, "show_scalebar"),
                         (self.show_axes, "show_axes")):
            cb.toggled.connect(lambda on, attr=attr: self._on_overlay(attr, on))
            orow.addWidget(cb)
        orow.addStretch(1)
        rf.addRow(orow)
        self.sb_position = QtWidgets.QComboBox()
        views = [p for p in SCALEBAR_POSITIONS if p.startswith("view")]
        for p in views + [p for p in SCALEBAR_POSITIONS if p not in views]:
            if p == SCALEBAR_POSITIONS[0]:
                self.sb_position.insertSeparator(self.sb_position.count())
            self.sb_position.addItem(p, p)
        self.sb_position.setToolTip("Where the scale bar is drawn (3Dscript's positions):\n"
                                    "view – …: a bar in the plane of the screen at that corner; exact for lengths\n"
                                    "parallel to the screen, not along axes turned out of it.\n"
                                    "object – …: bars along the x, y and z edges of the box from that corner, all of\n"
                                    "the same true length; exact in any rotation (z too, with a z scale).")
        self.sb_position.currentIndexChanged.connect(self._on_scalebar_position)
        self.sb_length = _ValueSpin()
        self.sb_length.setRange(0.0, 1e5)
        self.sb_length.setDecimals(2)
        self.sb_length.setStepType(QtWidgets.QAbstractSpinBox.AdaptiveDecimalStepType)
        self.sb_length.setSpecialValueText("Auto")
        self.sb_length.setSuffix(" µm")
        self.sb_length.setKeyboardTracking(False)
        self.sb_length.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.sb_length.setToolTip("Length of the scale bar; Auto (0): a round length that follows the zoom")
        self.sb_length.valueChanged.connect(self._on_scalebar_length)
        srow = QtWidgets.QHBoxLayout()
        srow.setSpacing(4)
        srow.addWidget(self.sb_position, 3)
        srow.addWidget(self.sb_length, 2)
        rf.addRow("Scale bar", srow)
        lay.addWidget(self.render_box)

        # -- view ------------------------------------------------------------------------
        self.view_box = QtWidgets.QGroupBox("View")
        vf = QtWidgets.QFormLayout(self.view_box)
        prow = QtWidgets.QHBoxLayout()
        prow.setSpacing(4)
        tips = {"3D": "Oblique view from above the front (R or Home in the view)",
                "XY": "Looking along z: x right, y down, as the 2D view",
                "XZ": "x right, z down",
                "YZ": "y right, z down",
                "Fit": "Zoom so the volume fills the view, rotation unchanged (F in the view)"}
        self.preset_buttons: dict[str, QtWidgets.QToolButton] = {}
        for name in ("3D", "XY", "XZ", "YZ", "Fit"):
            b = _tool_button(name, tips[name], lambda _=False, n=name: self.view.set_preset("fit" if n == "Fit" else n))
            self.preset_buttons[name] = b
            prow.addWidget(b)
        vf.addRow(prow)
        rot = QtWidgets.QHBoxLayout()
        rot.setSpacing(4)
        self.rot_x, self.rot_y, self.rot_z = (_AngleSpin() for _ in range(3))
        for axis, sb in zip("XYZ", (self.rot_x, self.rot_y, self.rot_z)):
            sb.setDecimals(1)
            sb.setSingleStep(5.0)
            sb.setSuffix("°")
            sb.setKeyboardTracking(False)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            sb.setToolTip(f"Rotation about {axis} in degrees (3Dscript's angles: R = Ry · Rz · Rx)")
            sb.valueChanged.connect(self._on_rotation)
            label = QtWidgets.QLabel(axis)
            label.setStyleSheet(HINT_STYLE)
            rot.addWidget(label)
            rot.addWidget(sb, 1)
        vf.addRow("Rotation", rot)
        self.zoom = QtWidgets.QDoubleSpinBox()
        self.zoom.setRange(0.05, 50.0)
        self.zoom.setDecimals(3)
        self.zoom.setStepType(QtWidgets.QAbstractSpinBox.AdaptiveDecimalStepType)
        self.zoom.setKeyboardTracking(False)
        self.zoom.setValue(1.0)
        self.zoom.setToolTip("1 = the whole volume fits the view at any rotation (wheel in the view zooms too)")
        self.zoom.valueChanged.connect(self._on_zoom)
        vf.addRow("Zoom", self.zoom)
        self.zscale = QtWidgets.QDoubleSpinBox()
        self.zscale.setRange(*Z_SCALE_RANGE)
        self.zscale.setDecimals(2)
        self.zscale.setStepType(QtWidgets.QAbstractSpinBox.AdaptiveDecimalStepType)
        self.zscale.setKeyboardTracking(False)
        self.zscale.setPrefix("× ")
        self.zscale.setValue(1.0)
        self.zscale.valueChanged.connect(self._on_z_scale)
        self.zscale_label = QtWidgets.QLabel("Z scale")
        vf.addRow(self.zscale_label, self.zscale)
        self._z_scale_tip()
        self.flip_up = QtWidgets.QCheckBox("Flip upward scans")
        self.flip_up.toggled.connect(self._on_flip_up)
        vf.addRow("", self.flip_up)
        self._flip_tip()
        hint = QtWidgets.QLabel("In the view: drag rotates · Shift+drag moves · wheel zooms")
        hint.setWordWrap(True)
        hint.setStyleSheet(HINT_STYLE)
        vf.addRow(hint)
        lay.addWidget(self.view_box)
        self._build_crop(lay)

        # -- volume ----------------------------------------------------------------------
        self.volume_box = QtWidgets.QGroupBox("Volume")
        of = QtWidgets.QHBoxLayout(self.volume_box)
        self.b_save = QtWidgets.QPushButton("Save PNG…")
        self.b_save.setToolTip("Save the rendered view as a PNG image, full quality, with the overlays")
        self.b_save.clicked.connect(self.saveRequested)
        self.b_copy = QtWidgets.QPushButton("Copy image")
        self.b_copy.setToolTip("Copy the rendered view to the clipboard")
        self.b_copy.clicked.connect(self.copyRequested)
        self.b_animate = QtWidgets.QPushButton("Animate…")
        self.b_animate.setToolTip("Animate the 3D view with a script in 3Dscript's language: preview it here,\n"
                                  "render it as MP4, PNG images or TIFF (View ▸ 3D animation…)")
        self.b_animate.clicked.connect(self.animateRequested)
        self.b_turn = QtWidgets.QPushButton("360° video…")
        self.b_turn.setToolTip("One full turn of the view as it is now, as an MP4 video, PNG images or a TIFF\n"
                               "(View ▸ 360° video of the 3D view…)")
        self.b_turn.clicked.connect(self.turntableRequested)
        of.addWidget(self.b_save)
        of.addWidget(self.b_copy)
        of.addWidget(self.b_animate)
        of.addWidget(self.b_turn)
        of.addStretch(1)
        lay.addWidget(self.volume_box)

        for combo in (self.algorithm, self.sampling, self.preview, self.sb_position, self.res_combo,
                      self.ch_combo, self.light_frame):   # long entries must not widen the tab
            combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8 if combo is self.sb_position else 12)
        foot = QtWidgets.QLabel("Rendering after 3Dscript (Schmid et al., Nat. Methods 2019; BSD-2)")
        foot.setWordWrap(True)
        foot.setStyleSheet(HINT_STYLE)
        foot.setToolTip("B. Schmid et al., \"3Dscript: animating 3D/4D microscopy data using a natural-language-"
                        "based syntax\",\nNature Methods 16:278-280 (2019); https://github.com/bene51/3Dscript")
        lay.addWidget(foot)
        lay.addStretch(1)

        view.cameraChanged.connect(self._camera_to_widgets)
        notice = getattr(view, "lightNotice", None)   # VolumeView: when lighting cannot be drawn as set
        if notice is not None:
            notice.connect(self.set_light_notice)
        _no_drops(self)
        _quiet_focus(self, self._wheel_guard)
        self.set_volume(getattr(view, "volume", None))

    # -- crop box ------------------------------------------------------------------------

    def _build_crop(self, lay: QtWidgets.QVBoxLayout) -> None:
        """The Crop group: crop box on / off, its handles in the view, and its numbers (editable)."""
        self.crop_box_group = QtWidgets.QGroupBox("Crop")
        cl = QtWidgets.QVBoxLayout(self.crop_box_group)
        top = QtWidgets.QHBoxLayout()
        self.crop_on = QtWidgets.QCheckBox("Crop box")
        self.crop_on.setToolTip("Render only what lies inside a box that you can move, resize and tilt\n"
                                "(applies to the view, Save PNG / Copy image, animations and 360° videos)")
        self.crop_on.toggled.connect(self._on_crop_on)
        self.crop_edit = QtWidgets.QToolButton()
        self.crop_edit.setText("Edit in view")
        self.crop_edit.setCheckable(True)
        self.crop_edit.setStyleSheet(CROP_EDIT_STYLE)
        self.crop_edit.setToolTip("Show the box's handles in the view:\n"
                                  "• drag a round handle: move that face (the opposite face stays)\n"
                                  "• drag inside the box: tilt it · Shift-drag inside: move it\n"
                                  "• drag outside the box: turn the view as usual\n"
                                  "Ctrl+Z undoes a change, Esc leaves editing")
        self.crop_edit.toggled.connect(self._on_crop_edit)
        top.addWidget(self.crop_on)
        top.addStretch(1)
        top.addWidget(self.crop_edit)
        cl.addLayout(top)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(3)
        for col, axis in enumerate("xyz", start=1):
            head = QtWidgets.QLabel(axis)
            head.setAlignment(Qt.AlignCenter)
            r, g, b = CROP_AXIS_COLORS[axis]
            head.setStyleSheet(f"color: rgb({r}, {g}, {b}); font-weight: bold;")
            grid.addWidget(head, 0, col)
        self.crop_center, self.crop_size, self.crop_tilt = [], [], []
        rows = (("Centre", self.crop_center, "Centre of the box along the volume's {a} axis (0 = volume centre)"),
                ("Size", self.crop_size, "Edge length of the box along its own {a} axis (the {a} handles)"),
                ("Tilt", self.crop_tilt, "Tilt of the box about the volume's {a} axis in degrees "
                                         "(box = Rz · Ry · Rx); 0, 0, 0: not tilted"))
        for row, (name, boxes, tip) in enumerate(rows, start=1):
            grid.addWidget(QtWidgets.QLabel(name), row, 0)
            for col, axis in enumerate("xyz", start=1):
                sb = _AngleSpin() if name == "Tilt" else QtWidgets.QDoubleSpinBox()
                if name == "Tilt":
                    sb.setDecimals(1)
                    sb.setSingleStep(5.0)
                    sb.setSuffix("°")
                else:
                    sb.setDecimals(2)
                    sb.setStepType(QtWidgets.QAbstractSpinBox.AdaptiveDecimalStepType)
                sb.setKeyboardTracking(False)
                sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
                sb.setToolTip(tip.format(a=axis))
                sb.valueChanged.connect(self._on_crop_fields)
                boxes.append(sb)
                grid.addWidget(sb, row, col)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        cl.addLayout(grid)
        brow = QtWidgets.QHBoxLayout()
        brow.setSpacing(4)
        self.crop_undo = _tool_button("Undo", "Back to the box before the last change (Ctrl+Z in the view)",
                                      lambda _=False: self.view.undo_crop())
        self.crop_untilt = _tool_button("No tilt", "Remove the tilt: the box's faces along the volume's axes again "
                                        "(centre and size stay)", self._on_crop_untilt)
        self.crop_align = _tool_button("Face the view", "Turn the box so its front face is parallel to the screen "
                                       "(it grows to hold the box as it was):\ndrag that face's handle to slice "
                                       "perpendicular to the view", self._on_crop_align)
        self.crop_reset = _tool_button("Reset", "The whole volume, not tilted", self._on_crop_reset)
        for b in (self.crop_undo, self.crop_untilt, self.crop_align, self.crop_reset):
            brow.addWidget(b)
        cl.addLayout(brow)
        lay.addWidget(self.crop_box_group)
        self._crop_last = (None, None)   # (box, volume extent) while the crop is off: switching it on brings it back
        self._crop_ranges = None         # (diagonal, unit) the Centre and Size ranges were set for
        changed = getattr(self.view, "cropChanged", None)
        if changed is not None:
            changed.connect(self._crop_to_widgets)
            self.view.cropEditChanged.connect(self._crop_edit_to_widgets)
        self._crop_to_widgets()

    def _crop_view(self) -> bool:
        return hasattr(self.view, "set_crop_box") and self.volume is not None

    def _on_crop_on(self, on: bool) -> None:
        if not self._crop_view():
            return
        if on:
            self.view.set_crop_box(self._crop_offer())
            self.view.set_crop_edit(True)
        else:
            self._crop_last = (self.view.settings.crop_box, tuple(self.volume.extent))
            self.view.set_crop_box(None)

    def _crop_offer(self):
        """The box switching the crop on gives: the box of the last time, if it was for a volume of this size,
        else the whole volume."""
        last, ext = self._crop_last
        same = ext is not None and np.allclose(ext, self.volume.extent, rtol=CROP_KEEP_RTOL)
        return last if last is not None and same else self.view.full_crop_box()

    def _on_crop_edit(self, on: bool) -> None:
        if self._crop_view():
            self.view.set_crop_edit(on)
            if on:
                self.view.setFocus(Qt.OtherFocusReason)

    def _on_crop_fields(self, *_) -> None:
        box = self.view.settings.crop_box if self._crop_view() else None
        if box is None:
            return
        center = [sb.value() for sb in self.crop_center]
        size = [sb.value() for sb in self.crop_size]
        tilt = [sb.value() for sb in self.crop_tilt]
        new = box.with_(center=center, size=size)
        if any(abs(a - b) > 0.05 for a, b in zip(tilt, box.tilt_deg())):
            new = new.with_tilt(*tilt)
        self.view.set_crop_box(new)

    def _on_crop_untilt(self, *_) -> None:
        box = self.view.settings.crop_box if self._crop_view() else None
        if box is not None:
            self.view.set_crop_box(crop_untilted(box))

    def _on_crop_align(self, *_) -> None:
        box = self.view.settings.crop_box if self._crop_view() else None
        if box is not None:
            self.view.set_crop_box(crop_align(box, self.view.camera))

    def _on_crop_reset(self, *_) -> None:
        if self._crop_view() and self.view.settings.crop_box is not None:
            self.view.set_crop_box(self.view.full_crop_box())

    def _crop_edit_to_widgets(self, on: bool) -> None:
        with _blocked(self.crop_edit):
            self.crop_edit.setChecked(bool(on))

    def _crop_to_widgets(self, *_) -> None:
        """The view's crop box -> the Crop group (no signals)."""
        view, volume = self.view, self.volume
        ok = hasattr(view, "set_crop_box") and volume is not None
        box = view.settings.crop_box if ok else None
        shown = box if box is not None or not ok else self._crop_offer()   # while off: what switching on brings back
        self.crop_box_group.setEnabled(ok)
        with _blocked(self.crop_on, self.crop_edit, *self.crop_center, *self.crop_size, *self.crop_tilt):
            self.crop_on.setChecked(box is not None)
            self.crop_edit.setChecked(bool(getattr(view, "crop_edit", False)) and box is not None)
            for sb in self.crop_center + self.crop_size + self.crop_tilt:
                sb.setEnabled(box is not None)
            ranges = (float(np.linalg.norm(volume.extent)), volume.unit) if ok else None
            if ranges is not None and ranges != self._crop_ranges:   # not on every move of a drag (relayout)
                self._crop_ranges = ranges
                diag, unit = ranges[0], f" {volume.unit}" if volume.unit else ""
                for sb in self.crop_center:
                    sb.setRange(-3.0 * diag, 3.0 * diag)
                    sb.setSuffix(unit)
                for sb in self.crop_size:
                    sb.setRange(0.01, 3.0 * diag)
                    sb.setSuffix(unit)
            if shown is not None:
                for sb, v in zip(self.crop_center, shown.center):
                    sb.setValue(v)
                for sb, v in zip(self.crop_size, shown.size):
                    sb.setValue(v)
                for sb, v in zip(self.crop_tilt, shown.tilt_deg()):
                    sb.setValue(v)
        self.crop_edit.setEnabled(box is not None)
        self.crop_undo.setEnabled(ok and bool(getattr(view, "crop_history", None)))
        self.crop_untilt.setEnabled(box is not None and box.tilted())
        self.crop_align.setEnabled(box is not None)
        self.crop_reset.setEnabled(box is not None)

    # -- public ------------------------------------------------------------------------

    def set_volume(self, volume: Volume | None) -> None:
        """Show *volume*: channel rows from view.channels, histograms from volume.channels (same order).

        While the channels shown before were lit, channels new to the 3D view (Composite,
        another stack: no Reset snapshot yet) that still have 3Dscript's unlit default are lit
        too, with the material of the others (in place, without a repaint: the view draws them
        on its next frame).  A channel shown before that comes back (Composite off and on)
        keeps its own state.
        """
        self.volume = volume
        chans = list(self.view.channels)
        prev = self._shown
        new = []                # channels without a snapshot: new to the 3D view
        if volume is not None:  # the first snapshot of every channel, for Reset (until forget())
            for i, cs in enumerate(chans):
                k = self._snapshot_key(i, cs)
                if k not in self._initial:
                    self._initial[k] = cs.copy()
                    new.append(cs)
            self.reload.hide()
        self._show_info()
        self.current = min(max(self.current, 0), max(len(chans) - 1, 0))
        if volume is not None and chans:   # (after the snapshots: Reset goes back to unlit)
            if any(c.use_light for c in prev):
                ref = self._reference_material(prev)
                for cs in new:
                    if not cs.use_light and _material(cs) == MATERIAL_3DSCRIPT:
                        cs.use_light, cs.light_weight = True, 1.0
                        for f, v in zip(MATERIAL_FIELDS, ref):
                            setattr(cs, f, v)
            self._shown = chans
        has_vol = volume is not None
        for w in (self.view_box, self.b_save, self.b_copy, self.b_animate, self.b_turn):
            w.setEnabled(has_vol)
        self._crop_to_widgets()
        unit = (volume.unit if volume is not None else "") or "µm"
        self.sb_length.setSuffix(f" {unit}")
        self._z_scale_tip()
        self._flip_tip()
        self._sync_binning()
        self.refresh()        # new rows only for another number of channels (a T step keeps them)

    def set_resolution_info(self, auto: tuple | None, full: tuple | None, shown: str | None = None,
                            full_capped: bool = False) -> None:
        """What Auto and Full load for the stack shown (factors after every cap; None: unknown), the
        resolution mode the volume shown was loaded with, and whether Full is binned by the memory cap
        (not only by the texture size): item texts, tooltips and the binning notice."""
        self._auto_factor = tuple(int(f) for f in auto) if auto is not None else None
        self._full_factor = tuple(int(f) for f in full) if full is not None else None
        self._shown_mode = shown
        self._full_capped = bool(full_capped)
        a = self._auto_factor
        self.res_combo.setItemText(self.res_combo.findData("auto"),
                                   "Auto" if a is None else "Auto (full)" if a == (1, 1, 1) else
                                   f"Auto ({_factor_text(a)})")
        self._resolution_tips()
        self._sync_binning()

    def set_memory_limit(self, setting_gb: float, limit: int | None, why: str, auto: int | None,
                         status: dict) -> None:
        """The Memory limit row: the setting (0 = Auto, else GB), the limit in bytes and why (None: not known yet),
        what Auto would allow, and the memory status it was measured from (VolumeView.memory_status, with "ram")."""
        self._limit_gb = max(0.0, float(setting_gb))
        self._limit, self._limit_why, self._auto_limit = limit, why, auto
        self._mem_status = dict(status or {})
        with _blocked(self.mem_combo):
            i = self.mem_combo.findData(0.0) if self._limit_gb <= 0 else self.mem_combo.findData(self._limit_gb)
            if i < 0:   # a size from Other…: one item of its own before Other… (replaces an earlier one)
                for j in range(self.mem_combo.count() - 1, 0, -1):
                    d = float(self.mem_combo.itemData(j))
                    if d > 0 and d not in MEMORY_LIMIT_CHOICES:
                        self.mem_combo.removeItem(j)
                self.mem_combo.insertItem(self.mem_combo.count() - 1, f"{self._limit_gb:g} GB", self._limit_gb)
                i = self.mem_combo.findData(self._limit_gb)
            self.mem_combo.setCurrentIndex(i)
            self.mem_combo.setItemText(self.mem_combo.findData(0.0),
                                       "Auto" if auto is None else f"Auto ({gigabytes(auto)})")
        over = self._limit_gb > 0 and auto is not None and self._limit_gb * 1e9 > auto
        if over:
            auto_why = self._mem_status.get("auto_why") or "the free memory"
            self.mem_warn.setText(f"{self._limit_gb:g} GB is more than Auto's {gigabytes(auto)} ({auto_why}): "
                                  "a volume this large may not fit in the free graphics memory, and the view can lag "
                                  "or the volume fail to load.")
        self.mem_warn.setVisible(over)
        self._memory_tips()
        self._resolution_tips()
        self._sync_binning()

    def memory_limit_setting(self) -> float:
        """The Memory limit row's setting: 0 = Auto, else GB."""
        return self._limit_gb

    def _memory_chosen(self, index: int) -> None:
        gb = float(self.mem_combo.itemData(index))
        if gb < 0:   # Other…
            start = self._limit_gb or (round(self._auto_limit / 1e9, 1) if self._auto_limit else 4.0)
            gb, ok = QtWidgets.QInputDialog.getDouble(self, "3D memory limit",
                                                      "Largest volume on the graphics card (GB):",
                                                      max(0.5, start), 0.5, 4096.0, 2)
            if not ok:
                self.set_memory_limit(self._limit_gb, self._limit, self._limit_why, self._auto_limit, self._mem_status)
                return
        if gb > 0 and gb == self._limit_gb:   # the same size again: nothing changes (Auto again measures anew)
            self.set_memory_limit(self._limit_gb, self._limit, self._limit_why, self._auto_limit, self._mem_status)
            return
        self.memoryLimitChanged.emit(max(0.0, float(gb)))

    def _memory_tips(self) -> None:
        st = self._mem_status
        ram = st.get("ram") or {}
        now = []
        if st.get("free") is not None:
            total = f" of {gigabytes(st['total'])}" if st.get("total") else ""
            now.append(f"free graphics memory {gigabytes(st['free'])}{total} ({st.get('driver') or 'driver'})")
            if st.get("own"):
                now.append(f"the volume shown takes {gigabytes(st['own'])} of it")
        elif st.get("gl"):
            now.append("software OpenGL" if st.get("software") else
                       "the graphics memory is shared with the RAM" if st.get("shared") else
                       "the driver does not report its free graphics memory")
        if ram.get("available"):
            now.append(f"free RAM {gigabytes(ram['available'])}")
        if self._auto_limit is not None:
            now.append(f"Auto allows {gigabytes(self._auto_limit)}")
        self.mem_combo.setToolTip(
            "How much of the graphics card a 3D volume may take, the textures for lighting included; a larger\n"
            "volume is binned (Resolution). Auto keeps it within the free memory, so the view does not lag:\n"
            f"{GPU_FREE_SHARE:.0%} of the free graphics memory (NVIDIA and AMD drivers report it), at most "
            f"{RAM_FREE_SHARE:.0%} of the free RAM\n"
            "(the volume keeps a copy there; on Windows the driver reserves as much again). Where the graphics use\n"
            "the RAM (Apple Silicon, integrated graphics) half of that; where the free graphics memory cannot be\n"
            f"read, {gigabytes(FALLBACK_LIMIT_BYTES)}; software OpenGL at most {gigabytes(SOFTWARE_LIMIT_BYTES)}. "
            "The volume shown counts as free\n(the next one replaces it). Auto measures for each set of channels, "
            "and again when Auto is chosen here\nor after Reload; not while you work, so the volume is not loaded "
            "again because the free memory moved.\nA size set here is used as it is, also above the free memory."
            + (f"\n\nNow: {'; '.join(now)}." if now else ""))

    def _limit_reason(self) -> str:
        """'the 3D memory limit of 8.2 GB (free graphics memory)' for the notices."""
        if self._limit is None:
            return "the 3D memory limit"
        return f"the 3D memory limit of {gigabytes(self._limit)} ({self._limit_why or 'Memory limit'})"

    def set_axes(self, axes: dict) -> None:
        """2D histogram axis (lo, hi) per channel key: the transfer function spans at least that axis."""
        self._axes = dict(axes)
        cs = self._channel()
        self.tf.set_axis(self._axes.get(self._snapshot_key(self.current, cs)) if cs is not None else None)

    def linked_to_2d(self) -> bool:
        """'Follow 2D' is on."""
        return self.follow_2d.isChecked()

    def set_loading(self, text: str | None, done: int = 0, total: int = 0) -> None:
        """Progress of loading the volume, with Cancel; None hides it."""
        if text is None:
            self._loading = False
            for w in (self.load_label, self.progress, self.cancel):
                w.hide()
            return
        if not self._loading:  # a new load
            self._loading = True
            self.cancel.setEnabled(True)
            self.cancel.setText("Cancel")
            self.reload.hide()
        self.load_label.setText(text)
        if total > 0:
            self.progress.setRange(0, int(total))
            self.progress.setValue(int(min(max(done, 0), total)))
        else:
            self.progress.setRange(0, 0)   # busy indicator
        for w in (self.load_label, self.progress, self.cancel):
            w.show()

    def show_reload(self, on: bool) -> None:
        """The Reload button (reloadRequested), after a load was cancelled or failed; hidden by the next load."""
        self.reload.setVisible(bool(on))

    def set_composite_menu(self, menu: QtWidgets.QMenu | None, icon: QtGui.QIcon | None = None) -> None:
        """The menu of *Choose channels* (the viewer's composite channels menu) and the icon of the composite."""
        self.comp_choose.setMenu(menu)
        self._comp_icon = icon

    def set_composite(self, total: int, shown: int, on: bool, name: str = "") -> None:
        """The composite line: *total* channels of the file have the size of the selected stack (*name*);
        Composite is *on* with *shown* of them, or off (only the selected one).  Hidden below two channels."""
        self._comp_on = bool(on)
        if total < 2:
            self.comp_frame.hide()
            return
        icon = self._comp_icon
        if on:
            self.comp_text.setText(f"Composite: {shown} of {total} channels, as in 2D.")
            self.comp_text.setToolTip("")
            self.comp_text.setStyleSheet(HINT_STYLE)
            self.comp_all.setText("Selected channel only")
            self.comp_all.setIcon(QtGui.QIcon())
            self.comp_all.setToolTip("Composite off: 2D and 3D show the channel selected in the list (C)")
            self.comp_frame.setStyleSheet("QFrame#compositeLine { border: 1px solid rgba(128, 128, 128, 110); "
                                          "border-radius: 4px; }")
        else:
            self.comp_text.setText(f"<b>1 of {total} channels shown</b>: the one selected in the list. "
                                   f"Composite (C) shows the {total} channels of this size together.")
            self.comp_text.setToolTip(f"Shown: {name}" if name else "")
            self.comp_text.setStyleSheet("")
            self.comp_all.setText(f"Show all {total} channels")
            self.comp_all.setIcon(icon or QtGui.QIcon())
            self.comp_all.setToolTip("Composite on with every channel of this size, in 2D and 3D (C)")
            self.comp_frame.setStyleSheet("QFrame#compositeLine { background: rgba(40, 110, 190, 55); "
                                          "border: 1px solid rgba(80, 150, 230, 200); border-radius: 4px; }")
        self.comp_frame.show()

    def set_info(self, text: str | None) -> None:
        """Extra line under the volume info (renderer, errors)."""
        self.extra.setText(text or "")
        self.extra.setVisible(bool(text))

    def set_light_notice(self, text: str | None) -> None:
        """The renderer's notice under Lighting (view.lightNotice), e.g. when not every channel can be lit;
        empty: none."""
        self.light_notice.setText(text or "")
        self.light_notice.setVisible(bool(text))

    def forget(self, file_key) -> None:
        """Drop the Reset snapshots of the channels of file *file_key* (closed: its settings are gone; opened
        again, its channels are new to the 3D view)."""
        self._initial = {k: v for k, v in self._initial.items()
                         if not (isinstance(k, tuple) and k and k[0] == file_key)}

    def refresh(self) -> None:
        """Re-read the view's channels, settings and camera into the controls (no signals)."""
        if len(self.rows) != len(self.view.channels):
            self._build_rows()
            self.current = min(max(self.current, 0), max(len(self.rows) - 1, 0))
        for i in range(len(self.rows)):
            self._sync_row(i)
        self._update_channel_state()
        self._sync_contrast()
        self._sync_rendering()
        if self.volume is not None:
            self._camera_to_widgets()

    def select_channel(self, i: int) -> None:
        """Edit channel *i* in the contrast editor."""
        if 0 <= i < len(self.rows):
            self.current = i
            for j, row in enumerate(self.rows):
                row.set_selected(j == i)
            self._sync_contrast()     # also the channel combo
            self._sync_lighting()     # the material shown is that of the selected channel

    def current_channel(self) -> int:
        return self.current

    def resolution(self) -> str:
        return self.res_combo.currentData() or "auto"

    def set_resolution(self, mode: str) -> None:
        """Show resolution *mode* without emitting resolutionChanged."""
        i = self.res_combo.findData(mode)
        with _blocked(self.res_combo):
            self.res_combo.setCurrentIndex(max(i, 0))

    # -- helpers -----------------------------------------------------------------------

    @staticmethod
    def _snapshot_key(i: int, cs: ChannelSettings):
        k = cs.key
        try:
            hash(k)
        except TypeError:
            k = None
        return ("#", i, cs.name) if k is None else k

    def _channel(self, i: int | None = None) -> ChannelSettings | None:
        i = self.current if i is None else i
        chans = self.view.channels
        return chans[i] if 0 <= i < len(chans) else None

    def _vchannel(self, i: int | None = None) -> VolumeChannel | None:
        i = self.current if i is None else i
        v = self.volume
        return v.channels[i] if v is not None and 0 <= i < len(v.channels) else None

    def _name(self, i: int) -> str:
        cs, vc = self._channel(i), self._vchannel(i)
        return (cs.name if cs is not None and cs.name else None) or (vc.name if vc is not None and vc.name else
                                                                      f"Channel {i + 1}")

    def _is_integer(self, i: int | None = None) -> bool:
        vc = self._vchannel(i)
        return vc is not None and vc.data.dtype.kind in "ui"

    def _gap(self) -> float:
        """Smallest Min-Max distance: one count for integer data, the last shown decimal otherwise."""
        return 1.0 if self._is_integer() else 10.0 ** -self.cmin.decimals()

    def _changed(self) -> None:
        self.view.settings_changed()

    def _show_info(self) -> None:
        v = self.volume
        self.info.setText(_volume_text(v) if v is not None and v.channels else "No volume loaded.")

    # -- resolution ----------------------------------------------------------------------

    def _resolution_tips(self) -> None:
        """Tooltips of the Resolution combo and its items, with the factors of set_resolution_info."""
        budget = DEFAULT_BUDGET / 2 ** 20
        auto, full = self._auto_factor, self._full_factor
        auto_tip = f"The finest resolution with at most {budget:g} M voxels per channel"
        if auto is not None:
            auto_tip += (": every voxel for this stack" if auto == (1, 1, 1) else
                         f": binned {_factor_text(auto)} for this stack")
        full_tip = (f"Every voxel, as far as {self._limit_reason()} allows (Memory limit below);\n"
                    "a channel larger than the graphics card's 3D textures is drawn as bricks")
        if full is not None:
            full_tip += (": every voxel for this stack" if full == (1, 1, 1) else
                         f": still binned {_factor_text(full)} for this stack")
        tips = {"auto": auto_tip, "full": full_tip, "half": "Half of Full in x and y (z too where its step is finer)",
                "quarter": "A quarter of Full in x and y (z too where its step is finer)"}
        for key, tip in tips.items():
            self.res_combo.setItemData(self.res_combo.findData(key), tip, Qt.ToolTipRole)
        self.res_combo.setToolTip("Resolution of the volume on the graphics card; changing it reloads the volume.\n"
                                  f"Auto: {auto_tip}.\nFull: {full_tip}.\n½ and ¼: coarser, for speed.")

    def _sync_binning(self) -> None:
        """The orange notice and the Full resolution button while the volume shown is binned."""
        v = self.volume
        factor = tuple(int(f) for f in v.factor) if v is not None and v.channels else (1, 1, 1)
        if factor == (1, 1, 1):
            self.binned.hide()
            self.b_full_res.hide()
            return
        mode = self._shown_mode or self.resolution()
        note = v.note or ""
        if "binned further (capped): " in note:   # the limit this volume was loaded with (not a newer setting)
            why = note.split("binned further (capped): ", 1)[1].split(";")[0]
        elif mode == "full" and self._full_capped:
            why = self._limit_reason()
        elif mode == "auto":
            why = f"Auto keeps ≤ {DEFAULT_BUDGET / 2 ** 20:g} M voxels per channel"
        elif mode == "full":
            why = "the largest 3D texture of the graphics card"
        else:
            why = f"Resolution {dict((k, t) for t, k in RESOLUTIONS).get(mode, mode)}"
        self.binned.setText(f"Shown at reduced resolution (binned {_factor_text(factor)}, {why})")
        self.binned.setToolTip(f"Each voxel is the mean of {_factor_text(factor)} voxels of the file: fine detail is "
                               "lost, and small bright\nfeatures are dimmer than in 2D. Full resolution loads every "
                               "voxel (Resolution above).")
        self.binned.show()
        full = self._full_factor
        if mode == "full" or (full is not None and full == factor):
            self.b_full_res.hide()
            return
        sd, sh, sw = v.source_shape
        fx, fy, fz = full or (1, 1, 1)
        n = -(-sw // fx) * -(-sh // fy) * -(-sd // fz)
        size = _megabytes(n * v.channels[0].data.dtype.itemsize)
        what = "every voxel" if (fx, fy, fz) == (1, 1, 1) else f"binned {_factor_text((fx, fy, fz))}"
        self.b_full_res.setToolTip(f"Load the volume at full resolution ({what}: {-(-sw // fx)} × {-(-sh // fy)} × "
                                   f"{-(-sd // fz)} voxels, about {size} per channel).\nIt takes longer to load and "
                                   "to render and needs more memory.")
        self.b_full_res.show()

    # -- z scale -------------------------------------------------------------------------

    def _z_scale_tip(self) -> None:
        """Tooltip of the Z scale box with the z step of the volume; highlighted when the z step was guessed."""
        v = self.volume
        tip = ("Stretches the volume in z for display, without reloading: exaggerates a thin stack, or corrects\n"
               "a wrong z step. The box, the scale bar and the axes use the stretched z; their labels say z ×k.")
        unknown = _z_unknown(v)
        if v is not None and v.channels:
            unit = v.unit or "µm"
            k = self.zscale.value()
            vz = float(v.source_voxel[2])
            tip += f"\nz step of the file: {vz:.4g} {unit}" + (f", shown as {vz * k:.4g} {unit}" if k != 1.0 else "")
            if unknown:
                tip = (f"The file has no z step: it was taken equal to x ({float(v.source_voxel[0]):.4g} {unit}).\n"
                       "Set this factor to the true z step divided by that.\n\n" + tip)
        self.zscale.setToolTip(tip)
        self.zscale_label.setToolTip(tip)
        style = NOTICE_STYLE if unknown else ""
        if self.zscale_label.styleSheet() != style:
            self.zscale_label.setStyleSheet(style)
            self.zscale.setStyleSheet(f"QDoubleSpinBox {{ {style} }}" if style else "")

    # -- flip upward scans -----------------------------------------------------------------

    def set_flip_upward(self, on: bool) -> None:
        """The state of Flip upward scans (kept by the main window), without the signal."""
        blocker = QtCore.QSignalBlocker(self.flip_up)
        self.flip_up.setChecked(bool(on))
        del blocker
        self._flip_tip()

    def _on_flip_up(self, on: bool) -> None:
        self._flip_tip()
        self.flipUpwardChanged.emit(bool(on))

    def _flip_tip(self) -> None:
        """Enabled for a volume scanned upward; the tooltip says what it does and why."""
        v = self.volume
        upward = bool(v is not None and v.channels and getattr(v, "upward", False))
        tip = ("ImSpector counts z downward (z > 0: the objective moves down), so a stack with a negative z length\n"
               "was scanned upward: its first plane is the deepest. Ticked, the 3D view shows the planes of such\n"
               "stacks in reverse order, the first plane on top, like a stack scanned downward; unticked, as\n"
               "recorded (a mirror image in z of the same sample scanned downward). The 2D view and exports keep\n"
               "the recorded order. Kept for every stack scanned upward; switching loads the volume again.")
        if v is not None and v.channels:
            tip = (("This stack was scanned upward (negative z length).\n\n" if upward else
                    "This stack was scanned downward (or has no z direction): its planes are shown as recorded,\n"
                    "the option applies to stacks scanned upward only.\n\n") + tip)
        self.flip_up.setEnabled(upward)
        self.flip_up.setToolTip(tip)

    # -- channel rows --------------------------------------------------------------------

    def _build_rows(self) -> None:
        for row in self.rows:
            self.rows_lay.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        for i in range(len(self.view.channels)):
            row = _ChannelRow()
            row.visible.toggled.connect(lambda on, i=i: self._on_visible(i, on))
            row.color.setMenu(self._color_menu(i, row.color))
            row.clicked.connect(lambda i=i: self.select_channel(i))
            self.rows_lay.addWidget(row)
            self.rows.append(row)
        with _blocked(self.ch_combo):
            self.ch_combo.clear()
            for i, cs in enumerate(self.view.channels):
                self.ch_combo.addItem(_channel_icon(cs, 22, 12), self._name(i))
        self.rows_hint.setVisible(len(self.rows) > 1)
        _no_drops(self.channels_box)
        _quiet_focus(self.channels_box, self._wheel_guard)

    def _color_menu(self, i: int, button: QtWidgets.QToolButton) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(button)
        group = QtWidgets.QActionGroup(menu)
        for name, hexcol in COLORS:
            a = menu.addAction(_color_icon(QtGui.QColor(hexcol), 20, 12), name)
            a.setCheckable(True)
            a.setData(("color", hexcol))
            group.addAction(a)
            a.triggered.connect(lambda _=False, c=hexcol: self._set_color(i, QtGui.QColor(c)))
        menu.addSeparator()
        for name in LUT_NAMES:
            a = menu.addAction(_lut_icon(LUTS[name], 20, 12), name)
            a.setCheckable(True)
            a.setData(("lut", name))
            group.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self._set_lut(i, n))
        menu.addSeparator()
        menu.addAction("Other…", lambda: self._other_color_later(i))
        menu.aboutToShow.connect(lambda: self._check_menu(i, menu))
        return menu

    def _check_menu(self, i: int, menu: QtWidgets.QMenu) -> None:
        """Tick the entry of the channel's current colour or lookup table."""
        cs = self._channel(i)
        if cs is None:
            return
        current = _qcolor(cs.color).name()
        for a in menu.actions():
            kind = a.data()
            if a.isCheckable():
                a.setChecked(bool(kind) and ((kind[0] == "lut" and cs.lut == kind[1]) or
                                             (kind[0] == "color" and not cs.lut and kind[1] == current)))

    def _sync_row(self, i: int) -> None:
        cs, row = self._channel(i), self.rows[i]
        if cs is None:
            return
        with _blocked(row.visible):
            row.visible.setChecked(bool(cs.visible))
        row.color.setIcon(_channel_icon(cs))
        row.name.setText(self._name(i))
        row.set_selected(i == self.current)
        if i < self.ch_combo.count():
            self.ch_combo.setItemIcon(i, _channel_icon(cs, 22, 12))
            self.ch_combo.setItemText(i, self._name(i))
        self._row_text(i)

    def _row_text(self, i: int) -> None:
        """Window and tooltip of row *i* (cheap: called on every drag step)."""
        cs, row = self._channel(i), self.rows[i]
        if cs is None:
            return
        row.levels.setText(f"{_fmt(cs.cmin)} – {_fmt(cs.cmax)}")
        look = cs.lut or "colour " + _qcolor(cs.color).name()
        row.setToolTip(f"{row.name.text()}\n{look} · window {_fmt(cs.cmin)} – {_fmt(cs.cmax)} · "
                       f"gamma {cs.cgamma:.2f} · weight {cs.weight * 100:.0f} %")

    def _update_channel_state(self) -> None:
        """Dim channels that are not rendered; note when more are on than can be rendered."""
        chans = self.view.channels
        on = [i for i, cs in enumerate(chans) if cs.visible and cs.weight > 0]
        rendered = set(on[:MAX_CHANNELS])
        dim = QtGui.QBrush(QtGui.QColor("#9a9a9a"))
        for i, row in enumerate(self.rows):
            row.set_dimmed(i not in rendered)
            if i < self.ch_combo.count():
                self.ch_combo.setItemData(i, None if i in rendered else dim, Qt.ForegroundRole)
        if len(on) > MAX_CHANNELS:
            self.note.setText(f"{len(on)} channels are switched on; only the first {MAX_CHANNELS} are rendered.")
        self.note.setVisible(len(on) > MAX_CHANNELS)
        self.channels_box.setEnabled(bool(chans))

    def _on_visible(self, i: int, on: bool) -> None:
        cs = self._channel(i)
        if cs is not None:
            cs.visible = bool(on)
            self._sync_row(i)
            self._update_channel_state()
            self._changed()

    def _set_color(self, i: int, color: QtGui.QColor) -> None:
        cs = self._channel(i)
        if cs is None or not color.isValid():
            return
        cs.color, cs.lut = _rgb(color), None
        self._color_edited(i)

    def _set_lut(self, i: int, name: str) -> None:
        cs = self._channel(i)
        if cs is not None:
            cs.lut = name
            self._color_edited(i)

    def _color_edited(self, i: int) -> None:
        self._sync_row(i)
        if i != self.current:
            self.select_channel(i)   # show the edited channel (its histogram changes colour too)
        else:
            self._sync_contrast()
        self._changed()

    def _other_color_later(self, i: int) -> None:
        """'Other…' of channel *i*: the dialog opens once the menu has closed.

        A load that finishes while the dialog is open rebuilds the rows; opened from inside the
        menu, Qt would return through the deleted menu and button.
        """
        cs = self._channel(i)
        if cs is not None:
            title = f"Colour of {self._name(i)}"
            QtCore.QTimer.singleShot(0, lambda: self._other_color(cs, title))

    def _other_color(self, cs: ChannelSettings, title: str) -> None:
        """Colour dialog for *cs* itself (not by index: the view may show other channels when it closes)."""
        old = (cs.color, cs.lut)

        def put(color, lut) -> None:
            cs.color, cs.lut = color, lut
            i = next((k for k, c in enumerate(self.view.channels) if c is cs), None)
            if i is not None:   # still shown
                self._color_edited(i)

        self._pick_color(_qcolor(cs.color), title, lambda c: put(_rgb(c), None), lambda: put(*old))

    def _pick_color(self, initial: QtGui.QColor, title: str, apply, restore) -> None:
        """QColorDialog whose current colour is applied live; Cancel restores the previous state."""
        dlg = QtWidgets.QColorDialog(initial, self)
        dlg.setWindowTitle(title)
        dlg.currentColorChanged.connect(lambda c: apply(c) if c.isValid() else None)
        try:
            if dlg.exec_() == QtWidgets.QDialog.Accepted and dlg.selectedColor().isValid():
                apply(dlg.selectedColor())
            else:
                restore()
        finally:
            dlg.deleteLater()

    # -- contrast ------------------------------------------------------------------------

    def _sync_contrast(self) -> None:
        """Show the selected channel in the contrast editor."""
        cs, vc = self._channel(), self._vchannel()
        self.contrast_box.setEnabled(cs is not None)
        with _blocked(self.ch_combo):
            self.ch_combo.setCurrentIndex(self.current if cs is not None else -1)
        self.ch_combo.setEnabled(self.ch_combo.count() > 1)
        if cs is None:
            self.tf.set_axis(None)
            self.tf.clear()
            return
        integer = self._is_integer()
        if vc is not None:
            lo_v, hi_v = min(vc.data_min, vc.hist_lo), max(vc.data_max, vc.hist_hi)
        else:
            lo_v, hi_v = cs.cmin, cs.cmax
        span = max(hi_v - lo_v, abs(cs.cmax - cs.cmin), 1e-12)
        if integer:
            info = np.iinfo(vc.data.dtype)
            decimals, limits = 0, (float(info.min), float(info.max))
            step = max(1.0, round(nice_length(span / 200)))
        else:
            decimals = min(6, max(2, 4 - int(math.floor(math.log10(span)))))
            lim = 10.0 ** (math.ceil(math.log10(max(abs(lo_v), abs(hi_v), abs(cs.cmin), abs(cs.cmax), 1.0))) + 1)
            limits = (-lim, lim)
            step = nice_length(span / 200) or 10.0 ** -decimals
        with _blocked(self.cmin, self.cmax, self.gamma, self.agamma, self.weight):
            for sb in (self.cmin, self.cmax):
                sb.setDecimals(decimals)
                sb.setRange(*limits)
                sb.setSingleStep(step)
            self.cmin.setValue(cs.cmin)
            self.cmax.setValue(cs.cmax)
            self.gamma.setValue(cs.cgamma)
            self.agamma.setValue(cs.agamma)
            self.weight.setValue(int(round(cs.weight * 100)))
        self.weight_label.setText(f"{int(round(cs.weight * 100))} %")
        if vc is not None:
            self.tf.set_histogram(vc.histogram, vc.hist_lo, vc.hist_hi)
        else:
            self.tf.set_histogram(None, cs.cmin, cs.cmax)
        self.tf.set_axis(self._axes.get(self._snapshot_key(self.current, cs)))
        self.tf.set_integer(integer)
        self.tf.set_channel(cs)
        for b in (self.b_auto, self.b_full):
            b.setEnabled(vc is not None)

    def _show_window(self) -> None:
        """Window of the selected channel -> spin boxes, transfer function and its row."""
        cs = self._channel()
        if cs is None:
            return
        with _blocked(self.cmin, self.cmax):
            self.cmin.setValue(cs.cmin)
            self.cmax.setValue(cs.cmax)
        self.tf.set_channel(cs)
        self._row_text(self.current)

    def _apply_window(self, lo: float, hi: float, i: int | None = None) -> None:
        """Set the window of channel *i* (default: the selected one) and repaint."""
        i = self.current if i is None else i
        cs = self._channel(i)
        if cs is None:
            return
        if hi <= lo:
            hi = lo + (1.0 if self._is_integer(i) else max(abs(lo) * 1e-6, 1e-12))
        cs.set_window(lo, hi)
        if i == self.current:
            self._show_window()
        else:
            self._row_text(i)
        self.windowEdited.emit(i, cs.cmin, cs.cmax)

    def _on_tf(self, lo: float, hi: float) -> None:
        self._apply_window(lo, hi)
        self._changed()

    def _on_min(self, v: float) -> None:
        cs = self._channel()
        if cs is None:
            return
        lo, hi = float(v), cs.cmax
        if hi <= lo:  # push Max along
            hi = lo + self._gap()
        self._apply_window(lo, hi)
        self._changed()

    def _on_max(self, v: float) -> None:
        cs = self._channel()
        if cs is None:
            return
        lo, hi = cs.cmin, float(v)
        if hi <= lo:  # push Min along
            lo = hi - self._gap()
        self._apply_window(lo, hi)
        self._changed()

    def _on_gamma(self, v: float) -> None:
        cs = self._channel()
        if cs is not None:
            cs.cgamma = float(v)
            self.tf.set_channel(cs)
            self._row_text(self.current)
            self._changed()

    def _on_agamma(self, v: float) -> None:
        cs = self._channel()
        if cs is not None:
            cs.agamma = float(v)
            self.tf.set_channel(cs)
            self._changed()

    def _on_weight(self, v: int) -> None:
        cs = self._channel()
        self.weight_label.setText(f"{v} %")
        if cs is not None:
            cs.weight = v / 100.0
            self._row_text(self.current)
            self._update_channel_state()
            self._changed()

    def _targets(self) -> list[int]:
        """The selected channel, or every channel with Shift held."""
        if QtWidgets.QApplication.keyboardModifiers() & Qt.ShiftModifier:
            return list(range(len(self.view.channels)))
        return [self.current]

    def _auto(self) -> None:
        for i in self._targets():
            vc = self._vchannel(i)
            if vc is not None:
                self._apply_window(*vc.window, i=i)
        self._changed()

    def _full(self) -> None:
        for i in self._targets():
            vc = self._vchannel(i)
            if vc is not None:
                self._apply_window(vc.data_min, vc.data_max, i=i)
        self._changed()

    def _from_2d(self) -> None:
        """2D: the 2D window and gamma 1 for the selected channel, or every channel with Shift (the viewer)."""
        for i in self._targets():
            self.fromTwoDRequested.emit(i)

    def _reset(self) -> None:
        """Every channel back to its settings when it was first shown (name and key stay)."""
        reset = []
        for i, cs in enumerate(self.view.channels):
            init = self._initial.get(self._snapshot_key(i, cs))
            if init is None:
                continue
            for f in dataclasses.fields(cs):
                if f.name not in ("name", "key"):
                    setattr(cs, f.name, copy.copy(getattr(init, f.name)))
            reset.append((i, cs))
        self.refresh()
        for i, cs in reset:
            self.windowEdited.emit(i, cs.cmin, cs.cmax)
        self._changed()

    # -- rendering -----------------------------------------------------------------------

    def _sync_rendering(self) -> None:
        s = self.view.settings
        boxes = (self.algorithm, self.sampling, self.preview, self.show_box, self.show_scalebar, self.show_axes,
                 self.sb_position, self.sb_length)
        with _blocked(*boxes):
            self.algorithm.setCurrentIndex(max(0, self.algorithm.findData(s.algorithm)))
            values = [v for _, v in SAMPLING]
            self.sampling.setCurrentIndex(int(np.argmin([abs(math.log(v / max(s.sampling, 1e-6))) for v in values])))
            self.preview.setCurrentIndex(max(0, self.preview.findData(getattr(self.view, "preview", "fast"))))
            self.show_box.setChecked(bool(s.show_box))
            self.show_scalebar.setChecked(bool(s.show_scalebar))
            self.show_axes.setChecked(bool(s.show_axes))
            i = self.sb_position.findData(s.scalebar_position)
            self.sb_position.setCurrentIndex(i if i >= 0 else self.sb_position.findData(SCALEBAR_DEFAULT))
            self.sb_length.setValue(float(s.scalebar_length) if s.scalebar_length else 0.0)
        self._scalebar_enabled()
        self.background.setIcon(_color_icon(_qcolor(s.background)))
        self._sync_lighting()     # depends on the algorithm

    def _scalebar_enabled(self) -> None:
        on = self.show_scalebar.isChecked()
        self.sb_position.setEnabled(on)
        self.sb_length.setEnabled(on)

    def _on_algorithm(self, *_) -> None:
        self.view.settings.algorithm = self.algorithm.currentData()
        self._sync_lighting()     # no lighting with Maximum intensity
        self._changed()

    def _on_sampling(self, *_) -> None:
        self.view.settings.sampling = float(self.sampling.currentData())
        self._changed()

    def _on_preview(self, *_) -> None:
        mode = self.preview.currentData()
        set_preview = getattr(self.view, "set_preview", None)
        if set_preview is not None:
            set_preview(mode)
        self.previewChanged.emit(mode)

    def _on_overlay(self, attr: str, on: bool) -> None:
        setattr(self.view.settings, attr, bool(on))
        self._scalebar_enabled()
        self._changed()
        self.overlayChanged.emit()

    def _on_scalebar_position(self, *_) -> None:
        pos = self.sb_position.currentData()
        if pos:
            self.view.settings.scalebar_position = pos
            self._changed()

    def _on_scalebar_length(self, v: float) -> None:
        self.view.settings.scalebar_length = float(v) if v > 0 else None
        self._changed()

    def _set_background(self, color: QtGui.QColor) -> None:
        if color.isValid():
            self.view.settings.background = _rgb(color)
            self.background.setIcon(_color_icon(color))
            self._changed()

    def _pick_background(self) -> None:
        old = tuple(self.view.settings.background)
        self._pick_color(_qcolor(old), "Background colour", self._set_background,
                         lambda: self._set_background(_qcolor(old)))

    # -- lighting ------------------------------------------------------------------------

    def _sync_lighting(self) -> None:
        """Lighting controls from the view's channels and settings (no signals).

        Light is ticked when every channel is fully lit, partly ticked when only some are lit or
        some only partly (scripts: lighting below 1; channels that joined unlit); the material is
        that of the selected channel.
        """
        chans, s = self.view.channels, self.view.settings
        mip = s.algorithm in PROJECTIONS
        n = sum(1 for c in chans if c.use_light)
        weak = sum(1 for c in chans if c.use_light and float(c.light_weight) < 1.0)   # a script's lighting < 1
        partial = 0 < n < len(chans) or weak > 0
        self.light_box.setEnabled(bool(chans) and self.volume is not None and not mip)
        self.light_box.setToolTip(MIP_LIGHT_TIP if mip else "")
        tip = self._light_tip
        if partial:
            part = f" ({weak} only partly: a script's lighting below 1)" if weak else ""
            tip = f"{n} of {len(chans)} channels are lit{part}; a click lights every channel fully.\n\n{tip}"
        self.light_on.setToolTip(f"{MIP_LIGHT_TIP}.\n\n{tip}" if mip else tip)
        cs = self._channel()
        strength = int(round(min(max(float(s.shadow_strength), 0.0), 1.0) * 100))
        with _blocked(self.light_on, self.shadows, self.shadow_strength, self.light_frame, *self.material.values()):
            if partial:
                self.light_on.setTristate(True)
                self.light_on.setCheckState(Qt.PartiallyChecked)
            else:
                self.light_on.setCheckState(Qt.Checked if n else Qt.Unchecked)
                self.light_on.setTristate(False)
            if cs is not None:
                for attr, sb in self.material.items():
                    sb.setValue(float(getattr(cs, attr)))
            self.shadows.setChecked(bool(s.shadows))
            self.shadow_strength.setValue(strength)
            self.light_frame.setCurrentIndex(max(0, self.light_frame.findData(s.light_frame)))   # else drawn as "view"
        self.shadow_label.setText(f"{strength} %")
        self._sync_light_direction()
        self._light_enabled()

    def _light_enabled(self) -> None:
        """Direction, material and shadows only while Light is on (or partly); the strength only with shadows."""
        on = self.light_on.checkState() != Qt.Unchecked
        for w in self._light_parts:
            w.setEnabled(on)
        for w in (self.strength_label, self.shadow_strength, self.shadow_label):
            w.setEnabled(on and self.shadows.isChecked())

    def _reference_material(self, extra=()) -> tuple[float, float, float, float]:
        """The material for channels at 3Dscript's default: the selected channel's own, else that of the first
        channel with its own (view.channels, then *extra*), else LIGHT_MATERIAL."""
        cs = self._channel()
        for c in ([cs] if cs is not None else []) + list(self.view.channels) + list(extra):
            m = _material(c)
            if m != MATERIAL_3DSCRIPT:
                return m
        return LIGHT_MATERIAL

    def _light_view(self) -> np.ndarray:
        """The direction towards the light relative to the view (screen axes: x right, y down, z into the screen)."""
        s = self.view.settings
        v = _unit3(s.light_from)
        if s.light_frame == "sample":    # model -> screen
            v = _unit3(np.asarray(self.view.camera.rotation, dtype=np.float64) @ v)
        return v

    def _set_light_view(self, v) -> None:
        """Store the direction *v*, relative to the view, in the frame of the settings (a tuple of floats)."""
        s = self.view.settings
        v = _unit3(v)
        if s.light_frame == "sample":    # screen -> model
            v = _unit3(np.asarray(self.view.camera.rotation, dtype=np.float64).T @ v)
        s.light_from = tuple(float(x) for x in v)

    def _sync_light_direction(self) -> None:
        """Ball and angles: the light as seen in the view now (moves with the camera when it turns with the sample)."""
        v = self._light_view()
        az, el = light_angles(v)
        if abs(el) < 1e-6:                    # a rim light after a rotation: not "behind" by rounding
            el = 0.0
        if math.hypot(v[0], v[1]) < 1e-9:     # straight from the front or behind: the azimuth shown stays
            az = self.light_ball.direction()[0]
        with _blocked(self.light_az, self.light_el):
            self.light_az.setValue(az)
            self.light_el.setValue(el)
        self.light_ball.set_direction(az, el)

    def _on_light(self, on: bool) -> None:
        """Light on or off for every channel.  On: full lighting (a script's partial lighting weight becomes 1,
        as the box shows), and channels at 3Dscript's default material, which looks unlit, get the reference
        material (_reference_material); channels with their own keep it."""
        chans = self.view.channels
        ref = self._reference_material() if on else None
        for cs in chans:
            cs.use_light = bool(on)
            if on:
                cs.light_weight = 1.0
                if _material(cs) == MATERIAL_3DSCRIPT:
                    for f, v in zip(MATERIAL_FIELDS, ref):
                        setattr(cs, f, v)
        self._sync_lighting()
        self._changed()

    def _on_material(self, attr: str, v: float) -> None:
        for cs in self.view.channels:   # one material for every channel
            setattr(cs, attr, float(v))
        self._changed()

    def _on_light_ball(self, az: float, el: float) -> None:
        self._set_light_view(light_from_angles(az, el))
        with _blocked(self.light_az, self.light_el):
            self.light_az.setValue(az)
            self.light_el.setValue(el)
        self._changed()

    def _on_light_angles(self, *_) -> None:
        az, el = self.light_az.value(), self.light_el.value()
        self._set_light_view(light_from_angles(az, el))
        self.light_ball.set_direction(az, el)
        self._changed()

    def _on_light_frame(self, *_) -> None:
        s, frame = self.view.settings, self.light_frame.currentData()
        if frame not in LIGHT_FRAMES:
            return
        s.light_from = light_from_in_frame(s, self.view.camera, frame)   # the light stays where it is
        s.light_frame = frame
        self._sync_light_direction()
        self._changed()

    def _on_shadows(self, on: bool) -> None:
        self.view.settings.shadows = bool(on)
        self._light_enabled()
        self._changed()

    def _on_shadow_strength(self, v: int) -> None:
        self.view.settings.shadow_strength = v / 100.0
        self.shadow_label.setText(f"{v} %")
        self._changed()

    # -- view ----------------------------------------------------------------------------

    def _camera_to_widgets(self) -> None:
        """Rotation and zoom of the view's camera, and its z scale -> spin boxes (no signals)."""
        cam = self.view.camera
        ax, ay, az = cam.euler_deg()
        with _blocked(self.rot_x, self.rot_y, self.rot_z, self.zoom):
            self.rot_x.setValue(ax)
            self.rot_y.setValue(ay)
            self.rot_z.setValue(az)
            self.zoom.setValue(cam.zoom)
        k = float(getattr(self.view, "z_scale", 1.0))
        if abs(k - self.zscale.value()) > 1e-9:
            with _blocked(self.zscale):
                self.zscale.setValue(k)
            self._z_scale_tip()
            self._show_info()
        self._sync_light_direction()   # a light that turns with the sample moves in the view

    def _on_rotation(self, *_) -> None:
        self.view.camera.set_euler_deg(self.rot_x.value(), self.rot_y.value(), self.rot_z.value())
        self._sync_light_direction()   # no cameraChanged here: a light that turns with the sample moves in the view
        self._changed()

    def _on_zoom(self, v: float) -> None:
        self.view.camera.zoom = float(v)
        self._changed()

    def _on_z_scale(self, v: float) -> None:
        set_z_scale = getattr(self.view, "set_z_scale", None)
        if set_z_scale is not None:
            set_z_scale(float(v))      # emits cameraChanged: zoom and pan keep the size on screen
        self._z_scale_tip()
        self._show_info()
        self.zScaleChanged.emit(float(v))

    # -- loading -------------------------------------------------------------------------

    def _on_cancel(self) -> None:
        self.cancel.setEnabled(False)
        self.cancel.setText("Cancelling…")
        self.cancelRequested.emit()
