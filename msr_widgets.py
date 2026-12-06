"""
msr_widgets.py -- image display building blocks shared by the viewer and its tools.

Lookup tables, 8-bit intensity mapping, a zoomable image view with scale bar,
and small painting helpers.  Nothing ImSpector-specific lives here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt


# -----------------------------------------------------------------------------
# lookup tables
# -----------------------------------------------------------------------------

def _ramp_lut(r: int, g: int, b: int) -> np.ndarray:
    x = np.arange(256, dtype=np.float64) / 255.0
    return np.stack([x * r, x * g, x * b], 1).round().astype(np.uint8)


def _anchor_lut(anchors) -> np.ndarray:
    pos = np.array([a[0] for a in anchors], dtype=np.float64)
    rgb = np.array([a[1:] for a in anchors], dtype=np.float64)
    x = np.linspace(0.0, 1.0, 256)
    return np.stack([np.interp(x, pos, rgb[:, i]) for i in range(3)], 1).round().astype(np.uint8)


LUTS = {
    "Gray": _ramp_lut(255, 255, 255),
    "Green": _ramp_lut(0, 255, 0),
    "Magenta": _ramp_lut(255, 0, 255),
    "Red": _ramp_lut(255, 0, 0),
    "Cyan": _ramp_lut(0, 255, 255),
    "Yellow": _ramp_lut(255, 255, 0),
    "Fire": _anchor_lut([(0, 0, 0, 0), (0.15, 30, 0, 130), (0.3, 100, 0, 220), (0.45, 175, 0, 150),
                         (0.6, 230, 50, 30), (0.75, 255, 140, 0), (0.9, 255, 230, 60), (1, 255, 255, 255)]),
    "Viridis": _anchor_lut([(0, 68, 1, 84), (0.125, 71, 44, 122), (0.25, 59, 81, 139),
                            (0.375, 44, 113, 142), (0.5, 33, 144, 141), (0.625, 39, 173, 129),
                            (0.75, 92, 200, 99), (0.875, 170, 220, 50), (1, 253, 231, 37)]),
    "Inverted": _ramp_lut(255, 255, 255)[::-1].copy(),
}
_hilo = LUTS["Gray"].copy()
_hilo[0] = (0, 0, 255)      # at or below min: blue
_hilo[255] = (255, 0, 0)    # at or above max: red
LUTS["HiLo"] = _hilo
COLOR_TABLES = {name: [0xFF000000 | (int(r) << 16) | (int(g) << 8) | int(b) for r, g, b in lut]
                for name, lut in LUTS.items()}


class IntensityMapper:
    """Maps raw pixel values to 0..255 for a display range (min, max).

    For 8/16-bit data the mapping is a cached lookup table, so repeated frames
    (playback, video export) cost one indexing operation each.  Not shared
    between threads: every thread uses its own instance.
    """

    def __init__(self):
        self._key = None
        self._table = None

    def map(self, frame: np.ndarray, lo: float, hi: float, gamma: float = 1.0) -> np.ndarray:
        """*gamma*: the display range is mapped as t ** gamma (t = 0 at lo, 1 at hi), as the 3D view's gamma:
        below 1 brightens dim values, above 1 darkens them; 1 is linear."""
        gamma = float(gamma) if gamma and math.isfinite(gamma) and gamma > 0 else 1.0
        scale = 1.0 / max(hi - lo, 1e-12)
        if frame.dtype in (np.uint8, np.uint16):
            key = (frame.dtype.str, lo, hi, gamma)
            if self._key != key:
                x = np.arange(256 if frame.dtype == np.uint8 else 65536, dtype=np.float32)
                self._table = _to_8bit(np.clip((x - lo) * scale, 0, 1), gamma)
                self._key = key
            return self._table[frame]
        with np.errstate(invalid="ignore"):       # NaN pixels (float data, empty mosaic areas) map to 0
            t = np.clip((frame.astype(np.float32) - np.float32(lo)) * np.float32(scale), 0, 1)
            return _to_8bit(np.nan_to_num(t, copy=False), gamma)


def _to_8bit(t: np.ndarray, gamma: float) -> np.ndarray:
    """0..1 -> 0..255 (rounded), through t ** gamma."""
    if gamma != 1.0:
        t = t ** np.float32(gamma)
    return (t * 255.0 + 0.5).astype(np.uint8)


def render_rgb(frame: np.ndarray, lo: float, hi: float, lut: str,
               mapper: IntensityMapper | None = None, gamma: float = 1.0) -> np.ndarray:
    """Frame -> (h, w, 3) uint8 RGB with a lookup table and display range (and gamma)."""
    mapper = mapper or IntensityMapper()
    return LUTS[lut][mapper.map(frame, lo, hi, gamma)]


# channel colours of a composite, in ImageJ's order
COMPOSITE_COLORS = ("#ff0000", "#00ff00", "#0000ff", "#ffffff", "#00ffff", "#ff00ff", "#ffff00")


def composite_rgb(layers, mappers=None) -> np.ndarray | None:
    """Additive colour merge of channels, as ImageJ's composite mode.

    *layers*: (frame, lo, hi, (r, g, b)) or (frame, lo, hi, (r, g, b), gamma) per channel,
    each scaled to its own display range (and gamma) and tinted with its colour; overlapping
    colours add up (clipped at 255).  *mappers*: one IntensityMapper per layer, kept by the
    caller so the lookup tables are reused from frame to frame.  None if there is no layer.
    """
    out = None
    for i, layer in enumerate(layers):
        frame, lo, hi, color = layer[:4]
        gamma = layer[4] if len(layer) > 4 else 1.0
        mapper = mappers[i] if mappers else IntensityMapper()
        tint = (np.arange(256, dtype=np.uint16)[:, None] * np.asarray(color[:3], dtype=np.uint16)) // 255
        part = tint[mapper.map(frame, lo, hi, gamma)]
        if out is None:
            out = part
        else:
            out += part
    return None if out is None else np.minimum(out, 255).astype(np.uint8)


# -----------------------------------------------------------------------------
# z projections and the 2D crop rectangle (numpy)
# -----------------------------------------------------------------------------

PROJECTION_MODES = ("", "max", "min", "mean")    # "" = one plane
PROJECTION_LABELS = {"": "Plane", "max": "Maximum", "min": "Minimum", "mean": "Mean"}


def z_projection(arr, idx: tuple, z: int, mode: str) -> np.ndarray:
    """The projection of *arr* (any array-like indexed by a tuple, (..., Y, X)) along its leading axis *z*,
    the other leading axes at *idx* (idx[z] is ignored): "max" / "min" keep the data type, "mean" is float32.
    Plane by plane, so a memory-mapped or lazily read stack needs no more than two planes of memory."""
    if mode not in ("max", "min", "mean"):
        raise ValueError(f"unknown projection {mode!r}")
    n = int(arr.shape[z])
    pos = list(idx)
    out = None
    for k in range(n):
        pos[z] = k
        plane = np.asarray(arr[tuple(pos)])
        if out is None:
            out = plane.astype(np.float64) if mode == "mean" else plane.copy()
        elif mode == "max":
            np.maximum(out, plane, out=out)
        elif mode == "min":
            np.minimum(out, plane, out=out)
        else:
            out += plane
    if mode == "mean":
        out = (out / max(n, 1)).astype(np.float32)
    return out


@dataclass(frozen=True)
class CropRect:
    """A crop rectangle in image pixels (x right, y down; pixel (row, col) covers [col, col+1) x [row, row+1)):
    its centre, width and height along its own axes, and its tilt in degrees (clockwise on the screen)."""
    cx: float
    cy: float
    w: float
    h: float
    angle: float = 0.0

    @staticmethod
    def full(width: int, height: int) -> "CropRect":
        return CropRect(width / 2.0, height / 2.0, float(width), float(height), 0.0)

    def tilted(self) -> bool:
        return abs(((self.angle + 180.0) % 360.0) - 180.0) > 1e-9

    def axes(self) -> tuple[np.ndarray, np.ndarray]:
        a = math.radians(self.angle)
        return np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])

    def corners(self) -> np.ndarray:
        """(4, 2): top left, top right, bottom right, bottom left (in the rectangle's own frame)."""
        ex, ey = self.axes()
        c = np.array([self.cx, self.cy])
        return np.array([c + sx * self.w / 2.0 * ex + sy * self.h / 2.0 * ey
                         for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])

    def local(self, x: float, y: float) -> tuple[float, float]:
        """(u, v) of an image point in the rectangle's frame (centre at 0)."""
        ex, ey = self.axes()
        d = np.array([x - self.cx, y - self.cy])
        return float(d @ ex), float(d @ ey)

    def contains(self, x: float, y: float) -> bool:
        u, v = self.local(x, y)
        return abs(u) <= self.w / 2.0 and abs(v) <= self.h / 2.0

    def replaced(self, **kw) -> "CropRect":
        d = {"cx": self.cx, "cy": self.cy, "w": self.w, "h": self.h, "angle": self.angle}
        d.update(kw)
        d["w"], d["h"] = max(float(d["w"]), 1.0), max(float(d["h"]), 1.0)
        d["angle"] = ((float(d["angle"]) + 180.0) % 360.0) - 180.0
        return CropRect(**{k: float(v) for k, v in d.items()})

    def scaled(self, k: float) -> "CropRect":
        """The same rectangle in an image scaled by *k* (a frame binned by f: k = 1 / f); the tilt stays."""
        return CropRect(self.cx * k, self.cy * k, max(self.w * k, 1.0), max(self.h * k, 1.0), self.angle)

    def output_size(self) -> tuple[int, int]:
        return max(1, int(round(self.w))), max(1, int(round(self.h)))

    def slices(self, width: int, height: int) -> tuple[slice, slice]:
        """(rows, cols) of an untilted rectangle, rounded to whole pixels (halves up, so the slice is always
        output_size() wide and high before clipping) and clipped to the image."""
        ow, oh = self.output_size()
        x0 = math.floor(self.cx - self.w / 2.0 + 0.5)
        y0 = math.floor(self.cy - self.h / 2.0 + 0.5)
        x1, y1 = x0 + ow, y0 + oh
        x0, x1 = min(max(x0, 0), width), min(max(x1, 0), width)
        y0, y1 = min(max(y0, 0), height), min(max(y1, 0), height)
        return slice(y0, max(y1, y0)), slice(x0, max(x1, x0))

    def output_shape(self, width: int, height: int) -> tuple[int, int]:
        """(rows, cols) of crop_plane's result for an image of width x height, without computing it."""
        if self.tilted():
            ow, oh = self.output_size()
            return oh, ow
        rows, cols = self.slices(width, height)
        if rows.stop > rows.start and cols.stop > cols.start:
            return rows.stop - rows.start, cols.stop - cols.start
        ow, oh = self.output_size()
        return oh, ow


def crop_plane(frame: np.ndarray, rect: CropRect | None) -> np.ndarray:
    """*frame* (Y, X) cut to *rect*: an untilted one is a slice (clipped to the image, data type kept); a tilted
    one is resampled straight, one output pixel per image pixel along its axes (bilinear, float32, 0 outside)."""
    if rect is None:
        return frame
    h, w = frame.shape[:2]
    if not rect.tilted():
        rows, cols = rect.slices(w, h)
        out = frame[rows, cols]
        if out.size:
            return out
        ow, oh = rect.output_size()      # wholly outside the image: black, as a tilted rectangle there
        return np.zeros((oh, ow) + frame.shape[2:], frame.dtype)
    ow, oh = rect.output_size()
    ex, ey = rect.axes()
    u = np.arange(ow, dtype=np.float64) + 0.5 - ow / 2.0
    v = np.arange(oh, dtype=np.float64) + 0.5 - oh / 2.0
    uu, vv = np.meshgrid(u, v)
    x = rect.cx + uu * ex[0] + vv * ey[0] - 0.5      # index space: the centre of pixel col is col + 0.5
    y = rect.cy + uu * ex[1] + vv * ey[1] - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
    src = np.asarray(frame, dtype=np.float32)
    out = np.zeros((oh, ow), np.float32)
    for dy, wy in ((0, 1.0 - fy), (1, fy)):
        for dx, wx in ((0, 1.0 - fx), (1, fx)):
            xi, yi = x0 + dx, y0 + dy
            ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
            out[ok] += (wy * wx)[ok] * src[yi[ok], xi[ok]]
    return out


def binned_crop_slices(rect: CropRect, f: int, width: int, height: int) -> tuple[slice, slice]:
    """(rows, cols) of the bins (f x f, of an image of width x height pixels) that an untilted crop rectangle
    takes: those whose centres lie inside it, from its own (unrounded) edges clipped to the image; when no bin
    centre lies inside (a crop narrower than a bin), the bin that holds the crop's centre."""

    def bins(lo: float, hi: float, size: int) -> slice:
        n = size // f
        lo, hi = min(max(lo, 0.0), float(size)), min(max(hi, 0.0), float(size))
        b0 = int(math.floor(lo / f + 0.5))
        b1 = int(math.floor(hi / f + 0.5))
        if hi <= lo:                       # wholly outside the image: no bin (crop_binned draws it black)
            b0 = b1 = min(max(b0, 0), n)
        elif b1 <= b0:
            b0 = int(math.floor((lo + hi) / (2.0 * f)))
            b1 = b0 + 1
        b0 = min(max(b0, 0), n)
        return slice(b0, min(max(b1, b0), n))

    return (bins(rect.cy - rect.h / 2.0, rect.cy + rect.h / 2.0, height),
            bins(rect.cx - rect.w / 2.0, rect.cx + rect.w / 2.0, width))


def crop_binned(frame: np.ndarray, rect: CropRect | None, f: int, width: int, height: int) -> np.ndarray:
    """*frame*, binned by f from an image of width x height pixels, cut to the crop rectangle *rect* (given in the
    image's pixels): an untilted one takes the bins whose centres lie inside it, a tilted one is resampled at the
    bins' scale (crop_plane)."""
    if rect is None or f <= 1:
        return crop_plane(frame, rect)
    if not rect.tilted():
        rows, cols = binned_crop_slices(rect, f, width, height)
        out = frame[rows, cols]
        if out.size:
            return out
    return crop_plane(frame, rect.scaled(1.0 / f))


def binned_crop_shape(rect: CropRect, f: int, width: int, height: int) -> tuple[int, int]:
    """(rows, cols) of crop_binned's result, without computing it."""
    if f <= 1:
        return rect.output_shape(width, height)
    if not rect.tilted():
        rows, cols = binned_crop_slices(rect, f, width, height)
        if rows.stop > rows.start and cols.stop > cols.start:
            return rows.stop - rows.start, cols.stop - cols.start
    return rect.scaled(1.0 / f).output_shape(width // f, height // f)


# -----------------------------------------------------------------------------
# images and painting
# -----------------------------------------------------------------------------

def numpy_to_qimage(a8: np.ndarray, colors) -> QtGui.QImage:
    """8-bit array -> indexed QImage (copied, so the array may be freed)."""
    h, w = a8.shape
    if w % 4:
        padded = np.zeros((h, (w + 3) // 4 * 4), np.uint8)
        padded[:, :w] = a8
        a8 = padded
    a8 = np.ascontiguousarray(a8)
    img = QtGui.QImage(a8.data, w, h, a8.strides[0], QtGui.QImage.Format_Indexed8)
    img.setColorTable(colors)
    return img.copy()


def rgb_to_qimage(rgb: np.ndarray) -> QtGui.QImage:
    """(h, w, 3) uint8 array -> QImage (copied)."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w = rgb.shape[:2]
    return QtGui.QImage(rgb.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).copy()


def qimage_to_rgb(img: QtGui.QImage) -> np.ndarray:
    """QImage -> (h, w, 3) uint8 array."""
    img = img.convertToFormat(QtGui.QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    raw = img.constBits().asstring(h * bpl)
    return np.frombuffer(raw, np.uint8).reshape(h, bpl)[:, :3 * w].reshape(h, w, 3).copy()


def nice_length(x: float) -> float:
    """1, 2 or 5 times a power of ten, closest to x."""
    if not x or x <= 0 or not math.isfinite(x):
        return 0.0
    e = math.floor(math.log10(x))
    candidates = [c * 10.0 ** k for k in (e - 1, e, e + 1) for c in (1, 2, 5)]
    return min(candidates, key=lambda c: abs(math.log(c / x)))


def fmt_length(v: float, unit: str) -> str:
    if unit in ("µm", "um"):
        if v >= 1000:
            return f"{v / 1000:g} mm"
        if v < 1:
            return f"{v * 1000:g} nm"
        return f"{v:g} µm"
    return f"{v:g} {unit}"


def paint_scalebar(p: QtGui.QPainter, width: float, height: float, per_px: float, unit: str,
                   font_px: int = 12, bar_h: float = 5, margin: float = 18, target: float = 0.18,
                   corner: str = "lower left", color: QtGui.QColor | None = None, length: float | None = None,
                   suffix: str = "") -> None:
    """Scale bar in a corner of a width x height pixel area, *margin* from its edges.

    *corner*: "lower left", "lower right", "upper left" or "upper right" (the label is
    on the side away from the edge).  *length* in units, None: 1, 2 or 5 times a power
    of ten near *target* of the width.  *color*: bar and label (white); a dark colour
    gets a light backing box.  *suffix* is appended to the label.
    """
    if not per_px or per_px <= 0:
        return
    if length is None:
        length = nice_length(target * width * per_px)
    px = length / per_px
    if px < 4:
        return
    font = QtGui.QFont(p.font())
    font.setPixelSize(font_px)
    font.setBold(True)
    fm = QtGui.QFontMetrics(font)
    text = fmt_length(length, unit) + suffix
    tw, th = fm.horizontalAdvance(text), fm.height()
    span = max(px, tw)
    right = "right" in corner
    x_bar = width - margin - px if right else margin
    x_text = x_bar + px - span if right else x_bar
    if "upper" in corner:
        y_bar = margin
        y_text = y_bar + bar_h + 4
        box = QtCore.QRectF(x_text - 6, y_bar - 6, span + 12, th + bar_h + 14)
    else:
        y_bar = height - margin - bar_h
        y_text = y_bar - th - 4
        box = QtCore.QRectF(x_text - 6, y_bar - th - 8, span + 12, th + bar_h + 14)
    col = QtGui.QColor(color) if color is not None else QtGui.QColor(255, 255, 255)
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 140) if col.lightnessF() >= 0.4 else QtGui.QColor(255, 255, 255, 160))
    p.drawRoundedRect(box, 4, 4)
    p.setBrush(col)
    p.drawRect(QtCore.QRectF(x_bar, y_bar, px, bar_h))
    p.setPen(col)
    p.setFont(font)
    if right:
        p.drawText(QtCore.QRectF(x_text - 2, y_text, span + 2, th), Qt.AlignRight | Qt.AlignVCenter, text)
    else:
        p.drawText(QtCore.QRectF(x_text, y_text, span + 2, th), Qt.AlignLeft | Qt.AlignVCenter, text)
    p.restore()


def paint_label(p: QtGui.QPainter, text: str, font_px: int = 12, margin: float = 18) -> None:
    """Text on a dark box in the top-left corner (frame time etc.)."""
    font = QtGui.QFont(p.font())
    font.setPixelSize(font_px)
    font.setBold(True)
    fm = QtGui.QFontMetrics(font)
    tw, th = fm.horizontalAdvance(text), fm.height()
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 140))
    p.drawRoundedRect(QtCore.QRectF(margin - 6, margin - 4, tw + 12, th + 8), 4, 4)
    p.setPen(QtGui.QColor(255, 255, 255))
    p.setFont(font)
    p.drawText(QtCore.QRectF(margin, margin, tw + 2, th), Qt.AlignLeft | Qt.AlignVCenter, text)
    p.restore()


def paint_overlays(img: QtGui.QImage, per_px: float | None, unit: str, scalebar: bool = True,
                   label: str | None = None) -> QtGui.QImage:
    """Scale bar and/or label burned into an image, sized relative to the image."""
    if not ((scalebar and per_px) or label):
        return img
    out = img.convertToFormat(QtGui.QImage.Format_RGB32)
    w, h = out.width(), out.height()
    font_px, margin = max(12, h // 28), max(8, w // 40)
    p = QtGui.QPainter(out)
    if scalebar and per_px:
        paint_scalebar(p, w, h, per_px, unit, font_px=font_px, bar_h=max(3, h // 110), margin=margin)
    if label:
        paint_label(p, label, font_px=font_px, margin=margin)
    p.end()
    return out


def paint_hint(p: QtGui.QPainter, text: str, w: float, color=(255, 205, 50)) -> None:
    """A one-line hint centred at the top of a view (crop editing)."""
    if not text:
        return
    p.save()
    font = QtGui.QFont(p.font())
    font.setPixelSize(12)
    p.setFont(font)
    fm = QtGui.QFontMetricsF(font)
    text = fm.elidedText(text, Qt.ElideRight, max(w - 40.0, 60.0))
    tw = fm.horizontalAdvance(text) if hasattr(fm, "horizontalAdvance") else fm.width(text)
    box = QtCore.QRectF((w - tw) / 2.0 - 10.0, 8.0, tw + 20.0, fm.height() + 8.0)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 175))
    p.drawRoundedRect(box, 5.0, 5.0)
    p.setPen(QtGui.QColor(*color))
    p.drawText(box, int(Qt.AlignCenter), text)
    p.restore()


# -----------------------------------------------------------------------------
# widgets
# -----------------------------------------------------------------------------

CROP_COLOR_2D = (255, 205, 50)
# an "Edit in view" button that is on: in the colour of the crop handles, so it is plain that a drag edits the crop
CROP_EDIT_STYLE = ("QToolButton:checked { background-color: rgb(255, 205, 50); color: black; "
                   "border: 1px solid rgb(190, 145, 20); border-radius: 3px; padding: 2px 6px; }")
CROP_HANDLE_2D = 4.5       # half side of a square handle (viewport pixels)
CROP_HIT_2D = 9.0          # how near the mouse must be to take a handle
CROP_STEM_2D = 26.0        # the tilt handle's distance from the top edge
CROP_UNDO_2D = 100
ROI_COLOR_2D = (90, 210, 255)          # the measure rectangle
ROI_EDIT_STYLE = ("QToolButton:checked { background-color: rgb(90, 210, 255); color: black; "
                  "border: 1px solid rgb(40, 150, 200); border-radius: 3px; padding: 2px 6px; }")
CROSSHAIR_COLOR = (255, 110, 110)      # the orthogonal views' position
_CORNER_SIGNS = ((-1, -1), (1, -1), (1, 1), (-1, 1))   # CropRect.corners order
_EDGE_SIGNS = ((0, -1), (1, 0), (0, 1), (-1, 0))       # top, right, bottom, left

class ElidedLabel(QtWidgets.QLabel):
    """Single-line label that shortens its text instead of widening the window."""

    def __init__(self, text: str = "", mode=Qt.ElideRight, parent=None):
        super().__init__(text, parent)
        self._mode = mode
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(0)

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setPen(self.palette().color(QtGui.QPalette.WindowText))
        r = self.contentsRect()
        p.drawText(r, int(Qt.AlignLeft | Qt.AlignVCenter), self.fontMetrics().elidedText(self.text(), self._mode, r.width()))


class Handle(QtWidgets.QGraphicsObject):
    """Draggable marker that keeps its size on screen at any zoom.

    Its position is in the parent's coordinates (scene = image pixels for
    top-level handles); *moved* reports every position change.
    """

    moved = QtCore.pyqtSignal(float, float)
    released = QtCore.pyqtSignal()

    def __init__(self, color="#ffffff", radius: float = 6.0, square: bool = False, parent=None):
        super().__init__(parent)
        self._r = float(radius)
        self._color = QtGui.QColor(color)
        self._square = square
        self.setFlags(QtWidgets.QGraphicsItem.ItemIsMovable | QtWidgets.QGraphicsItem.ItemSendsGeometryChanges
                      | QtWidgets.QGraphicsItem.ItemIgnoresTransformations)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(20)

    def boundingRect(self) -> QtCore.QRectF:
        r = self._r + 2
        return QtCore.QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, p: QtGui.QPainter, option, widget=None) -> None:
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        rect = QtCore.QRectF(-self._r, -self._r, 2 * self._r, 2 * self._r)
        for pen in (QtGui.QPen(QtGui.QColor(0, 0, 0, 190), 3.5), QtGui.QPen(self._color, 1.6)):
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(rect) if self._square else p.drawEllipse(rect)

    def itemChange(self, change, value):
        if change == QtWidgets.QGraphicsItem.ItemPositionHasChanged:
            self.moved.emit(self.pos().x(), self.pos().y())
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, ev) -> None:
        super().mouseReleaseEvent(ev)
        self.released.emit()


class ImageView(QtWidgets.QGraphicsView):
    """Zoomable image with a scale bar overlay.

    Scene coordinates are image pixels (the pixmap sits at 0, 0), so overlay
    items can be placed directly in pixel units.  A binned image is shown scaled
    up by its bin factor (set_pixmap's *scale*), so the scene stays in pixels of
    the stack.  A click that is not a pan (and not on a movable overlay item) is
    reported by *clicked*.  Two rectangles can be edited with handles, one at a
    time: the crop rectangle (dims the rest) and the measure rectangle (an outline).
    """

    clicked = QtCore.pyqtSignal(float, float)
    mouseMoved = QtCore.pyqtSignal(float, float)
    mouseLeft = QtCore.pyqtSignal()
    zoomChanged = QtCore.pyqtSignal(float)
    cropChanged = QtCore.pyqtSignal(bool)        # the crop rectangle changed: True when settled (not mid-drag)
    cropEditChanged = QtCore.pyqtSignal(bool)    # its handles shown / hidden
    roiChanged = QtCore.pyqtSignal(bool)         # the measure rectangle changed: True when settled
    roiEditChanged = QtCore.pyqtSignal(bool)
    stepRequested = QtCore.pyqtSignal(int)
    jumpRequested = QtCore.pyqtSignal(int)
    playRequested = QtCore.pyqtSignal()
    stepOtherRequested = QtCore.pyqtSignal(int)  # Up / Down: the other slider (Z while Left / Right steps T)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QtWidgets.QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = QtWidgets.QGraphicsPixmapItem()
        self._item.setShapeMode(QtWidgets.QGraphicsPixmapItem.BoundingRectShape)
        self._scene.addItem(self._item)
        self._has_image = False
        self._fit_mode = True
        self._scale = (1.0, 1.0)               # image pixel -> scene units (the bin factor; z aspect in slices)
        self.pixel_size: float | None = None
        self.unit = "µm"
        self.show_scalebar = True
        self.roi: CropRect | None = None        # measure rectangle (image pixels): an outline, for statistics
        self.roi_history: list[CropRect | None] = []
        self.roi_label = ""                     # drawn next to the measure rectangle
        self.crosshair: tuple[float, float] | None = None   # (x, y) in scene units, or None
        self._editing: str | None = None        # "crop" or "roi": whose handles are shown
        self.setDragMode(QtWidgets.QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QtWidgets.QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.FullViewportUpdate)
        self.setBackgroundBrush(QtGui.QColor(16, 16, 16))
        self.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self._press: QtCore.QPoint | None = None
        self.crop: CropRect | None = None       # crop rectangle (image pixels): dims the rest, cuts exports
        self.crop_history: list[CropRect | None] = []
        self._crop_hover = None
        self._crop_drag = None
        self._crop_press_rect: CropRect | None = None
        self._crop_press_scene: QtCore.QPointF | None = None

    @property
    def crop_edit(self) -> bool:
        """The crop rectangle's handles are shown and take the mouse."""
        return self._editing == "crop"

    @property
    def roi_edit(self) -> bool:
        """The measure rectangle's handles are shown and take the mouse."""
        return self._editing == "roi"

    def image_size(self) -> tuple[int, int]:
        """(width, height) of the shown image in pixels of the stack (scene units; a binned image counts with
        its unbinned size), (0, 0) if none."""
        if not self._has_image:
            return 0, 0
        r = self._scene.sceneRect()
        return int(round(r.width())), int(round(r.height()))

    def image_scale(self) -> tuple[float, float]:
        """Scene units per pixel of the shown image (the bin factor; 1 for an unbinned image)."""
        return self._scale

    # -- crop and measure rectangles -------------------------------------------------------------

    def _rect(self, which: str | None = None) -> CropRect | None:
        which = which or self._editing
        return self.crop if which == "crop" else self.roi if which == "roi" else None

    def _history(self, which: str) -> list:
        return self.crop_history if which == "crop" else self.roi_history

    def _store_rect(self, which: str, rect: CropRect | None, settled: bool) -> None:
        if which == "crop":
            self.crop = rect
            self.cropChanged.emit(settled)
        else:
            self.roi = rect
            self.roiChanged.emit(settled)

    def set_crop(self, rect: CropRect | None, record: bool = True) -> None:
        """Crop to *rect* (image pixels; None: no crop); *record*: undo_crop can bring back the one before."""
        self._set_rect("crop", rect, record)

    def set_roi(self, rect: CropRect | None, record: bool = True) -> None:
        """Measure rectangle *rect* (image pixels; None: none); *record*: undo_roi can bring back the one before."""
        self._set_rect("roi", rect, record)

    def _set_rect(self, which: str, rect: CropRect | None, record: bool) -> None:
        if rect == self._rect(which):
            return
        if record:
            self._push_rect(which, self._rect(which))
        if rect is None:
            self._set_editing(which, False)
        self._store_rect(which, rect, True)
        self.viewport().update()

    def set_crop_edit(self, on: bool) -> None:
        self._set_editing("crop", on)

    def set_roi_edit(self, on: bool) -> None:
        self._set_editing("roi", on)

    def _set_editing(self, which: str, on: bool) -> None:
        """Show (or hide) the handles of rectangle *which*; showing one hides the other's."""
        on = bool(on and self._rect(which) is not None)
        new = which if on else (None if self._editing == which else self._editing)
        if new == self._editing:
            return
        old, self._editing = self._editing, new
        self._crop_hover = None
        self._crop_drag = self._crop_press_rect = self._crop_press_scene = None
        self.viewport().setCursor(Qt.OpenHandCursor)
        if "crop" in (old, new):
            self.cropEditChanged.emit(new == "crop")
        if "roi" in (old, new):
            self.roiEditChanged.emit(new == "roi")
        self.viewport().update()

    def undo_crop(self) -> bool:
        return self._undo("crop")

    def undo_roi(self) -> bool:
        return self._undo("roi")

    def _undo(self, which: str) -> bool:
        history = self._history(which)
        if not history:
            return False
        rect = history.pop()
        if rect is None:
            self._set_editing(which, False)
        self._store_rect(which, rect, True)
        self.viewport().update()
        return True

    def _push_crop(self, rect: CropRect | None) -> None:
        self._push_rect("crop", rect)

    def _push_rect(self, which: str, rect: CropRect | None) -> None:
        history = self._history(which)
        if not history or history[-1] != rect:
            history.append(rect)
            del history[:-CROP_UNDO_2D]

    def _crop_points(self, which: str | None = None) -> dict | None:
        """A rectangle on the viewport (default: the one being edited): corners, edge middles, the tilt handle."""
        rect = self._rect(which)
        if rect is None or not self._has_image:
            return None
        pts = [self.mapFromScene(QtCore.QPointF(*c)) for c in rect.corners()]
        pts = [QtCore.QPointF(p) for p in pts]
        mids = [(pts[i] + pts[(i + 1) % 4]) / 2.0 for i in range(4)]       # top, right, bottom, left
        up = mids[0] - (mids[0] + mids[2]) / 2.0
        n = math.hypot(up.x(), up.y())
        if n < 1e-9:
            ex, ey = rect.axes()
            up = QtCore.QPointF(float(-ey[0]), float(-ey[1]))
            n = 1.0
        tilt = mids[0] + up * (CROP_STEM_2D / n)
        return {"corners": pts, "edges": mids, "tilt": tilt}

    def _crop_hit(self, pos):
        pts = self._crop_points()
        if pts is None:
            return None
        pos = QtCore.QPointF(pos)

        def near(p):
            return math.hypot(pos.x() - p.x(), pos.y() - p.y()) <= CROP_HIT_2D

        if near(pts["tilt"]):
            return ("tilt",)
        for i, p in enumerate(pts["corners"]):
            if near(p):
                return ("corner", i)
        for i, p in enumerate(pts["edges"]):
            if near(p):
                return ("edge", i)
        sp = self.mapToScene(pos.toPoint())
        if self._rect().contains(sp.x(), sp.y()):
            return ("inside",)
        return None

    def _resize_cursor(self, hit) -> Qt.CursorShape:
        ex, ey = self._rect().axes()
        sx, sy = _CORNER_SIGNS[hit[1]] if hit[0] == "corner" else _EDGE_SIGNS[hit[1]]
        d = sx * ex + sy * ey
        a = math.degrees(math.atan2(-d[1], d[0])) % 180.0
        return [Qt.SizeHorCursor, Qt.SizeBDiagCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor][int(((a + 22.5) % 180) // 45)]

    def _crop_set_cursor(self, hit) -> None:
        if hit is None:
            self.viewport().setCursor(Qt.OpenHandCursor)
        elif hit[0] == "inside":
            self.viewport().setCursor(Qt.SizeAllCursor)
        elif hit[0] == "tilt":
            self.viewport().setCursor(Qt.PointingHandCursor)
        else:
            self.viewport().setCursor(self._resize_cursor(hit))

    def crop_hint(self) -> str:
        """The hint over the view while a rectangle is edited."""
        c = self._rect()
        if self._crop_drag is not None and c is not None:
            if self._crop_drag[0] == "tilt":
                return f"Tilt {c.angle:.1f}°  (Shift: steps of 15°)"
            if self._crop_drag[0] == "inside":
                return f"Centre x {c.cx:.1f}  y {c.cy:.1f} px"
            return f"{c.w:.0f} × {c.h:.0f} px"
        hit = self._crop_hover
        if hit is None:
            what = "Measure rectangle" if self.roi_edit else "Crop"
            return (f"{what}: drag a square handle to resize · the round handle to tilt · inside to move · "
                    "outside: move the image · Ctrl+Z: undo")
        return {"tilt": "Tilt handle: drag to turn the rectangle (Shift: steps of 15°)",
                "corner": "Corner handle: drag to resize", "edge": "Edge handle: drag to move this edge",
                "inside": "Inside: drag to move the rectangle"}[hit[0]]

    def _paint_rect(self, p: QtGui.QPainter, which: str) -> None:
        """The crop rectangle (the rest dimmed) or the measure rectangle (an outline with its label), with
        handles while it is edited."""
        pts = self._crop_points(which)
        if pts is None:
            return
        color = CROP_COLOR_2D if which == "crop" else ROI_COLOR_2D
        poly = QtGui.QPolygonF(pts["corners"])
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        if which == "crop":
            outside = QtGui.QPainterPath()
            outside.addRect(QtCore.QRectF(self.viewport().rect()))
            inner = QtGui.QPainterPath()
            inner.addPolygon(poly)
            inner.closeSubpath()
            p.fillPath(outside.subtracted(inner), QtGui.QColor(0, 0, 0, 165))
        edit = self._editing == which
        hot = (self._crop_drag if self._crop_drag is not None else self._crop_hover) if edit else None
        inside = edit and hot is not None and hot[0] == "inside"
        if which == "roi":       # a dark line under the outline: visible on bright and dark images
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 150), 3.2))
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(poly)
        p.setPen(QtGui.QPen(QtGui.QColor(*color, 235 if edit or which == "roi" else 140), 2.2 if inside else 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(poly)
        if which == "roi" and self.roi_label:
            top = min(pts["corners"], key=lambda q: (q.y(), q.x()))
            font = QtGui.QFont(p.font())
            font.setPixelSize(11)
            font.setBold(True)
            p.setFont(font)
            fm = QtGui.QFontMetricsF(font)
            box = QtCore.QRectF(top.x(), top.y() - fm.height() - 6, fm.horizontalAdvance(self.roi_label) + 10,
                                fm.height() + 4)
            if box.top() < 2:
                box.moveTop(top.y() + 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(0, 0, 0, 170))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QtGui.QColor(*color))
            p.drawText(box, int(Qt.AlignCenter), self.roi_label)
        if not edit:
            return
        p.setPen(QtGui.QPen(QtGui.QColor(*color, 200), 1.2))
        p.drawLine(pts["edges"][0], pts["tilt"])
        for kind, plist in (("corner", pts["corners"]), ("edge", pts["edges"])):
            for i, q in enumerate(plist):
                is_hot = hot is not None and hot[0] == kind and hot[1] == i
                r = CROP_HANDLE_2D * (1.5 if is_hot else 1.0)
                p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if is_hot else QtGui.QColor(20, 20, 20), 1.4))
                p.setBrush(QtGui.QColor(*color))
                p.drawRect(QtCore.QRectF(q.x() - r, q.y() - r, 2 * r, 2 * r))
        is_hot = hot is not None and hot[0] == "tilt"
        r = CROP_HANDLE_2D * (1.6 if is_hot else 1.1)
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255) if is_hot else QtGui.QColor(20, 20, 20), 1.4))
        p.setBrush(QtGui.QColor(*color))
        p.drawEllipse(pts["tilt"], r, r)
        paint_hint(p, self.crop_hint(), self.viewport().width(), color)

    def _paint_crop(self, p: QtGui.QPainter) -> None:
        self._paint_rect(p, "crop")

    def _paint_crosshair(self, p: QtGui.QPainter) -> None:
        """Lines through the crosshair across the whole image (the position the orthogonal views show)."""
        x, y = self.crosshair
        r = self._scene.sceneRect()
        pen = QtGui.QPen(QtGui.QColor(*CROSSHAIR_COLOR, 210), 1.0)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        a, b = self.mapFromScene(QtCore.QPointF(r.left(), y)), self.mapFromScene(QtCore.QPointF(r.right(), y))
        p.drawLine(a, b)
        a, b = self.mapFromScene(QtCore.QPointF(x, r.top())), self.mapFromScene(QtCore.QPointF(x, r.bottom()))
        p.drawLine(a, b)

    def set_crosshair(self, pos: tuple[float, float] | None) -> None:
        """Dashed lines through *pos* (scene units) across the image, None: none."""
        pos = None if pos is None else (float(pos[0]), float(pos[1]))
        if pos != self.crosshair:
            self.crosshair = pos
            self.viewport().update()

    def _crop_drag_to(self, pos, shift: bool) -> None:
        r0, kind = self._crop_press_rect, self._crop_drag
        sp = self.mapToScene(pos)
        if kind[0] == "inside":
            d = sp - self._crop_press_scene
            new = r0.replaced(cx=r0.cx + d.x(), cy=r0.cy + d.y())
        elif kind[0] == "tilt":
            a0 = math.atan2(self._crop_press_scene.y() - r0.cy, self._crop_press_scene.x() - r0.cx)
            a1 = math.atan2(sp.y() - r0.cy, sp.x() - r0.cx)
            angle = r0.angle + math.degrees(a1 - a0)
            if shift:
                angle = round(angle / 15.0) * 15.0
            new = r0.replaced(angle=angle)
        else:
            sx, sy = _CORNER_SIGNS[kind[1]] if kind[0] == "corner" else _EDGE_SIGNS[kind[1]]
            u, v = r0.local(sp.x(), sp.y())
            ex, ey = r0.axes()
            w, h, c = r0.w, r0.h, np.array([r0.cx, r0.cy])
            if sx:
                w = max(1.0, sx * u + r0.w / 2.0)
                c = c + ex * sx * (w - r0.w) / 2.0
            if sy:
                h = max(1.0, sy * v + r0.h / 2.0)
                c = c + ey * sy * (h - r0.h) / 2.0
            new = r0.replaced(cx=c[0], cy=c[1], w=w, h=h)
        if new != self._rect():
            self._store_rect(self._editing, new, False)
        self.viewport().update()

    def mousePressEvent(self, ev) -> None:
        if self._editing and ev.button() == Qt.LeftButton:
            hit = self._crop_hit(ev.pos())
            if hit is not None:
                self._crop_drag, self._crop_press_rect = hit, self._rect()
                self._crop_press_scene = self.mapToScene(ev.pos())
                self._press = None
                ev.accept()
                return
        on_item = any(it is not self._item and it.flags() & QtWidgets.QGraphicsItem.ItemIsMovable
                      for it in self.items(ev.pos()))
        self._press = ev.pos() if ev.button() == Qt.LeftButton and not on_item else None
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        if self._crop_drag is not None and ev.button() == Qt.LeftButton:
            which = self._editing
            self._crop_drag_to(ev.pos(), bool(ev.modifiers() & Qt.ShiftModifier))
            if self._rect() != self._crop_press_rect:
                self._push_rect(which, self._crop_press_rect)
            self._crop_drag = self._crop_press_rect = self._crop_press_scene = None
            self._store_rect(which, self._rect(which), True)
            self._crop_hover = self._crop_hit(ev.pos())
            self._crop_set_cursor(self._crop_hover)
            self.viewport().update()
            ev.accept()
            return
        super().mouseReleaseEvent(ev)
        if (self._press is not None and ev.button() == Qt.LeftButton and self._has_image
                and (ev.pos() - self._press).manhattanLength() < 4):
            p = self.mapToScene(ev.pos())
            self.clicked.emit(p.x(), p.y())
        self._press = None

    def set_pixmap(self, pix: QtGui.QPixmap, reset: bool, scale=1.0, size: tuple | None = None) -> None:
        """Show *pix*.  *scale*: scene units per pixel of *pix*, a number or (sx, sy) (the bin factor of a
        binned image; the z aspect of a slice); *size*: (width, height) of the scene, default pix's size times
        *scale* (a binned image whose bins leave out a few rows and columns still covers the whole stack's
        size).  *reset*: fit the new image to the window."""
        sx, sy = (float(scale), float(scale)) if np.isscalar(scale) else (float(scale[0]), float(scale[1]))
        if (sx, sy) != self._scale:
            self._scale = (sx, sy)
            self._item.setTransform(QtGui.QTransform.fromScale(sx, sy))
        self._item.setPixmap(pix)
        if size is None:
            size = (pix.width() * sx, pix.height() * sy)
        rect = QtCore.QRectF(0, 0, float(size[0]), float(size[1]))
        if reset or not self._has_image:
            self._scene.setSceneRect(rect)
            self._has_image = True
            self.fit()
        else:
            if self._scene.sceneRect() != rect:  # same stack, new size (e.g. a mosaic after stitching)
                self._scene.setSceneRect(rect)
                if self._fit_mode:
                    self.fit()
            self._zoomed(emit=False)            # the smoothing follows the scale of the image's pixels
            self.viewport().update()

    def clear(self) -> None:
        self._item.setPixmap(QtGui.QPixmap())
        self._has_image = False

    def zoom(self) -> float:
        """Screen pixels per pixel of the stack (scene unit)."""
        return self.transform().m11() * self.devicePixelRatioF()

    def fit(self) -> None:
        if not self._has_image:
            return
        self._fit_mode = True
        self.fitInView(self._scene.sceneRect(), Qt.KeepAspectRatio)
        self._zoomed()

    def zoom_1to1(self) -> None:
        if not self._has_image:
            return
        self._fit_mode = False
        s = 1.0 / self.devicePixelRatioF()
        self.setTransform(QtGui.QTransform.fromScale(s, s))
        self._zoomed()

    def _zoomed(self, emit: bool = True) -> None:
        z = self.zoom()
        # sharp pixels once a pixel of the shown image (a bin) covers a screen pixel, smooth when shrunk
        self._item.setTransformationMode(Qt.FastTransformation if z * min(self._scale) >= 1
                                         else Qt.SmoothTransformation)
        if emit:
            self.zoomChanged.emit(z)
        self.viewport().update()

    def wheelEvent(self, ev: QtGui.QWheelEvent) -> None:
        if not self._has_image:
            return
        factor = 1.25 ** (ev.angleDelta().y() / 120.0)
        cur = self.transform().m11()
        new = min(max(cur * factor, 0.01), 64.0 / self.devicePixelRatioF())
        self.scale(new / cur, new / cur)
        self._fit_mode = False
        self._zoomed()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if self._fit_mode:
            self.fit()

    def mouseDoubleClickEvent(self, ev) -> None:
        self.fit()

    def mouseMoveEvent(self, ev) -> None:
        if self._crop_drag is not None:
            self._crop_drag_to(ev.pos(), bool(ev.modifiers() & Qt.ShiftModifier))
            ev.accept()
            return
        if self._editing and not ev.buttons():
            hit = self._crop_hit(ev.pos())
            if hit != self._crop_hover:
                self._crop_hover = hit
                self._crop_set_cursor(hit)
                self.viewport().update()
        super().mouseMoveEvent(ev)
        if self._editing and not ev.buttons() and self._crop_hover is not None:
            self._crop_set_cursor(self._crop_hover)     # QGraphicsView may have set its own cursor
        if self._has_image:
            p = self.mapToScene(ev.pos())
            self.mouseMoved.emit(p.x(), p.y())

    def leaveEvent(self, ev) -> None:
        self.mouseLeft.emit()
        super().leaveEvent(ev)

    def keyPressEvent(self, ev) -> None:
        k = ev.key()
        if self._editing and ev.matches(QtGui.QKeySequence.Undo):
            self._undo(self._editing)
            return
        if self._editing and k == Qt.Key_Escape:
            self._set_editing(self._editing, False)
            return
        if k in (Qt.Key_Left, Qt.Key_Right):
            self.stepRequested.emit(-1 if k == Qt.Key_Left else 1)
        elif k in (Qt.Key_Up, Qt.Key_Down):
            self.stepOtherRequested.emit(1 if k == Qt.Key_Up else -1)
        elif k in (Qt.Key_Home, Qt.Key_End):
            self.jumpRequested.emit(0 if k == Qt.Key_Home else -1)
        elif k == Qt.Key_Space:
            self.playRequested.emit()
        else:
            super().keyPressEvent(ev)

    def event(self, ev) -> bool:
        if (ev.type() == QtCore.QEvent.ShortcutOverride and self._editing
                and (ev.matches(QtGui.QKeySequence.Undo) or ev.key() == Qt.Key_Escape)):
            ev.accept()
            return True
        return super().event(ev)

    def drawForeground(self, painter: QtGui.QPainter, rect) -> None:
        if not self._has_image:
            return
        painter.save()
        painter.resetTransform()
        vp = self.viewport().rect()
        if self.crop is not None:
            self._paint_rect(painter, "crop")
        if self.roi is not None:
            self._paint_rect(painter, "roi")
        if self.crosshair is not None:
            self._paint_crosshair(painter)
        if self.show_scalebar and self.pixel_size:
            paint_scalebar(painter, vp.width(), vp.height(), self.pixel_size / self.transform().m11(), self.unit)
        painter.restore()
