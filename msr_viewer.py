#!/usr/bin/env python3
"""
msr_viewer.py -- drag & drop viewer for Miltenyi Biotec (formerly LaVision BioTec)
ImSpector (.msr) files.

    python msr_viewer.py [FILE.msr | FILE.tif | FILE.czi | ... | FOLDER ...]

Drop .msr, TIFF or other microscopy files or folders onto the window (or onto MSR_Viewer.bat in Explorer).
Parsing and TIFF export are done by msr_reader.py, which must sit next to this file;
TIFF / OME-TIFF / ImageJ / LSM files are read by msr_tiff.py into the same kind of stacks, and
Zeiss CZI, Leica LIF, Nikon ND2, Olympus OIB/OIR, Abberior OBF, Imaris IMS, DeltaVision, ICS and
Becker & Hickl SDT files by msr_formats.py (with native Python packages).

Playback runs in real time (recorded frame intervals x speed) or at a fixed frame
rate; File > Export video writes the same as MP4 (msr_video.py).  Tools: PSF analysis
(msr_psf.py) and line scan / correlation across stacks (msr_linescan.py), on demand.
Mosaics (tile scans) appear as one more stack, fused from their tiles at the stage
positions or stitched (msr_mosaic.py, Mosaic tab: msr_stitch.py).  View > 3D view shows
z-stacks and 3D mosaics as a volume (msr_volume*.py, after the Fiji plugin 3Dscript;
OpenGL, loaded on demand); View > 3D animation animates it with a script in 3Dscript's
language (msr_animation*.py; this window is the host of msr_animation_ui.AnimationWindow).

Mouse: wheel = zoom, drag = pan, double-click = fit.
Keys:  Left/Right = previous/next frame, Home/End = first/last frame, Space = play
       (while the image has focus); F = fit, 1 = 100 %, B = scale bar, 3 = 3D view.
"""

from __future__ import annotations

import math
import os
import re
import sys
import traceback
import weakref
from dataclasses import dataclass

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msr_formats as mf  # noqa: E402
import msr_mosaic as mm  # noqa: E402
import msr_process as mp  # noqa: E402
import msr_reader as mr  # noqa: E402
import msr_roi  # noqa: E402  (numpy only; its plot window imports pyqtgraph when first opened)
import msr_stitch as ms  # noqa: E402
import msr_tiff as mt  # noqa: E402
import msr_video as mv  # noqa: E402
from msr_widgets import (COLOR_TABLES, COMPOSITE_COLORS, LUTS, CROP_EDIT_STYLE, ROI_EDIT_STYLE,  # noqa: E402
                         CropRect, ElidedLabel, ImageView, IntensityMapper, binned_crop_shape, composite_rgb,
                         crop_binned, crop_plane, numpy_to_qimage, paint_overlays, render_rgb, rgb_to_qimage)

APP_NAME = "MSR Viewer"
__version__ = "0.9.0"
# LUTs that run from black to one colour: a 3D channel takes that colour (the others become its lookup table)
RAMP_LUTS = ("Gray", "Green", "Magenta", "Red", "Cyan", "Yellow")
VOLUME_HINT = "3D view · drag: rotate · Shift+drag: move · wheel: zoom"
KEEP_VOLUME_BYTES = 2 ** 30        # a 3D volume up to this size stays loaded while 3D is off
PROJECTION_CACHE = 96              # processed 2D frames kept (projections, running means, binned frames) ...
PROJECTION_CACHE_BYTES = 512 * 2 ** 20   # ... and their memory at most


# -----------------------------------------------------------------------------
# helpers
# -----------------------------------------------------------------------------

def _fmt_value(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return str(v)


def _specified(v) -> bool:
    return v not in (None, "", "not specified", "not_specified")


def _histogram(frame: np.ndarray, x0: float, x1: float, bins: int = 256):
    """Histogram over [x0, x1]; None if integer data exceed x1 (caller widens)."""
    if frame.dtype in (np.uint8, np.uint16) and x0 == 0 and (int(x1) + 1) % bins == 0:
        c = np.bincount(frame.ravel(), minlength=int(x1) + 1)
        if c.size > int(x1) + 1:
            return None
        return c.reshape(bins, -1).sum(1)
    if np.issubdtype(frame.dtype, np.integer) and frame.size and frame.max() > x1:
        return None   # e.g. sums of a binned or projected frame: np.histogram would leave them out silently
    with np.errstate(invalid="ignore"):
        c, _ = np.histogram(frame[np.isfinite(frame)] if frame.dtype.kind == "f" else frame, bins=bins,
                            range=(x0, x1))
    return c


def _percentiles(values: np.ndarray, lo_pct: float = 0.1, hi_pct: float = 99.9) -> tuple[float, float]:
    lo, hi = (float(v) for v in np.percentile(values, [lo_pct, hi_pct]))
    if np.issubdtype(np.asarray(values).dtype, np.integer):
        lo, hi = float(math.floor(lo)), float(math.ceil(hi))     # whole counts (Min / Max show no decimals)
    if hi <= lo:
        hi = lo + 1.0
    return lo, hi


@dataclass
class DisplayState:
    lo: float
    hi: float
    lut: str
    x0: float                         # histogram range
    x1: float
    auto: tuple
    imspector: tuple | None
    gamma: float = 1.0                # display gamma: the range is shown as t ** gamma
    gain: float = 1.0                 # the frames' values per value of the stack (sum binning / projections)
                                      # that lo, hi, x0, x1, auto and imspector are scaled to
    sd: bool = False                  # lo / hi are levels of a standard deviation projection (another quantity)
    other: tuple | None = None        # the levels of the other kind (values while sd, else SD), per stack value
    needs_auto: bool = False          # lo / hi to be set from the next frame shown (the first SD frame)


def _initial_state(arr: np.ndarray, stack: mr.DataStack) -> DisplayState:
    """Contrast from up to 7 frames spread over the stack (sub-sampled)."""
    lead = arr.shape[:-2]
    n = int(np.prod(lead)) if lead else 1
    picks = np.unique(np.linspace(0, n - 1, min(n, 7)).round().astype(int))
    h, w = arr.shape[-2:]
    step = max(1, int(math.sqrt(h * w / 250_000)))
    parts = []
    for k in picks:
        idx = tuple(int(i) for i in np.unravel_index(int(k), lead)) if lead else ()
        parts.append(np.asarray(arr[idx][::step, ::step]).ravel())
    sample = np.concatenate(parts)
    lo, hi = _percentiles(sample)
    vmin, vmax = float(sample.min()), float(sample.max())
    if np.issubdtype(arr.dtype, np.unsignedinteger):
        bits = max(8, int(math.ceil(math.log2(vmax + 1)))) if vmax > 0 else 8
        x0, x1 = 0.0, float(2 ** bits - 1)
    else:
        x0, x1 = vmin, (vmax if vmax > vmin else vmin + 1.0)
    ims = None
    if stack.view is not None and stack.view.lut and stack.view.lut[1] > stack.view.lut[0]:
        ims = tuple(float(v) for v in stack.view.lut)
    return DisplayState(lo, hi, "Gray", x0, x1, (lo, hi), ims)


def _thumbnail(stack: mr.DataStack, size: int = 200) -> QtGui.QPixmap:
    arr = stack.asarray()
    lead = arr.shape[:-2]
    # first frame, but the middle of a z-stack (the first slice of a bead stack is empty)
    frame = np.asarray(arr[tuple(n // 2 if a == "Z" else 0 for a, n in zip(stack.axes[:-2], lead))])
    h, w = frame.shape
    step = max(1, int(math.ceil(max(h, w) / (2 * size))))
    f = frame[::step, ::step].astype(np.float32)
    lo, hi = _percentiles(f)
    a8 = np.clip((f - lo) * (255.0 / (hi - lo)) + 0.5, 0, 255).astype(np.uint8)
    pix = QtGui.QPixmap.fromImage(numpy_to_qimage(a8, COLOR_TABLES["Gray"]))
    return pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def _stack_label(pos: int, s: mr.DataStack) -> str:
    if isinstance(s, mm.MosaicStack):
        return s.mosaic.title
    series = getattr(s, "series_label", "")   # files of other formats with several image series
    if series:
        return f"S{pos + 1}  {series}" + (f" · {s.channel_id}" if s.channel_id else "")
    label = f"S{pos + 1}  {s.channel_id.split(':')[0] or s.source}"
    channel = mm.channel_name(s)   # 'P_1', '450/50': the channel name ImSpector puts in the source
    tile = _tile_key(s)
    # short: a tile sits two levels deep in the file list (S10  PMT 450/50 · x1 y1 just fits its default width)
    return label + (f" {channel}" if channel else "") + (f" · x{tile[0]} y{tile[1]}" if tile else "")


def _tile_key(s) -> tuple | None:
    """(x, y) index of a mosaic tile of an .msr file, None for any other stack."""
    if not isinstance(s, mr.DataStack) or getattr(s, "virtual", False):
        return None
    idx = mm._tile_index(s)
    return (idx[0], idx[2]) if idx else None


def _tile_order(mosaics: list) -> list[int]:
    """Stack positions of the tiles of *mosaics*, row by row and column by column, the channels of a tile together
    (in the order of the mosaics)."""
    families: list[list] = []   # mosaics of the same tiles (the channels of one scan); others are not interleaved
    for m in mosaics:
        f = next((f for f in families if f[0].same_grid(m)), None)
        families.append([m]) if f is None else f.append(m)
    return [t.pos for f in families
            for _, _, _, t in sorted((t.iy, t.ix, k, t) for k, m in enumerate(f) for t in m.tiles)]


def _grids(mosaics: list) -> str:
    return " and ".join(f"{nx} × {ny}" for nx, ny in sorted({(m.nx, m.ny) for m in mosaics}))


def _mosaic_channels(mosaics: list) -> bool:
    """Several mosaics of one grid from different detectors: the channels of one mosaic scan."""
    return (len(mosaics) > 1 and len({(m.nx, m.ny) for m in mosaics}) == 1
            and len({m.detector_key for m in mosaics}) == len(mosaics))


def _mosaic_notice(name: str, mosaics: list) -> str:
    """Status line for a file with mosaics: grid, channels, where the tiles are."""
    names = ", ".join(m.channel or m.detector for m in mosaics)
    channels = _mosaic_channels(mosaics)
    what = (f", {len(mosaics)} channels ({names})" if channels else
            f", {len(mosaics)} mosaics ({names})" if len(mosaics) > 1 else f" ({names})")
    n = sum(len(m.tiles) for m in mosaics)
    return (f"{name}: mosaic of {_grids(mosaics)} tiles{what}, shown fused at the stage positions. "
            f"The {n} single tiles are under 'Tiles'; the Mosaic tab stitches them"
            + ("; Composite (C) shows the channels together." if channels else "."))


def _tiles_label(mosaics: list) -> str:
    n = sum(len(m.tiles) for m in mosaics)
    more = (f", {len(mosaics)} channels" if _mosaic_channels(mosaics) else
            f", {len(mosaics)} mosaics" if len(mosaics) > 1 else "")
    return f"Tiles  ({n} stacks: {_grids(mosaics)}{more})"


def _file_part(pos: int, s: mr.DataStack) -> str:
    """Stack name for file names: 'S3_PMT', 'mosaic_P_1_stitched' or 'mosaic_PMT_0_4_stage' (no channel name)."""
    if isinstance(s, mm.MosaicStack):
        m = s.mosaic
        return f"mosaic_{mr._safe(m.channel or m.detector)}_{'stitched' if m.layout == 'aligned' else 'stage'}"
    return f"S{pos + 1}_{mr._safe(s.channel_id.split(':')[0] or s.source)}"


def _file_part_many(stacks: list) -> str:
    """File name part for (pos, stack) pairs written together: one as _file_part; several mosaics
    'mosaic_P_1_P_6_stitched', other stacks 'S1_S2_PMT'."""
    if len(stacks) == 1:
        return _file_part(*stacks[0])
    if all(isinstance(s, mm.MosaicStack) for _, s in stacks):
        first = stacks[0][1].mosaic
        return ("mosaic_" + "_".join(mr._safe(s.mosaic.channel or s.mosaic.detector) for _, s in stacks)
                + ("_stitched" if first.layout == "aligned" else "_stage"))
    device = stacks[0][1].channel_id.split(":")[0] or stacks[0][1].source
    return "_".join(f"S{p + 1}" for p, _ in stacks) + f"_{mr._safe(device)}"


def _mosaic_export_groups(stacks: list) -> list[list[tuple]]:
    """Export all stacks: the fused mosaics of *stacks* ((pos, stack) pairs) in groups written as one multi-channel
    file each: the channels of one acquisition, placed and fused alike (same tiles and placement, blending, axes,
    shape and type, other detectors), their first tiles stamped as one scan by the rule that merges the tiles
    themselves (msr_reader.group_stacks: msr_reader._one_scan with a mosaic of the group, a second, 30 s for the
    channels of one scan by its channel loop) and with the settings snapshot of the group's first (two quick scans
    of the same grid with other settings stay apart, as their tiles do)."""
    groups: list[list[tuple]] = []
    for i, s in stacks:
        if not isinstance(s, mm.MosaicStack):
            continue
        m = s.mosaic

        def alike(t, s=s, m=m) -> bool:   # t: the group's first; the same settings snapshot, as group_stacks asks
            return (t.mosaic.same_grid(m) and t.mosaic.same_placement(m) and t.mosaic.blend == m.blend
                    and t.axes == s.axes and tuple(t.shape) == tuple(s.shape) and t.dtype == s.dtype
                    and t.mosaic.first.properties == m.first.properties)
        g = next((g for g in groups if alike(g[0][1]) and all(t.mosaic.detector_key != m.detector_key for _, t in g)
                  and any(mr._one_scan(t.mosaic.first, m.first) for _, t in g)), None)
        if g is None:
            groups.append([(i, s)])
        else:
            g.append((i, s))
    return groups


def _frozen(s: mr.DataStack) -> mr.DataStack:
    """For work in another thread: a mosaic fixed to its current layout (other stacks as they are)."""
    return s.mosaic.frozen_stack() if isinstance(s, mm.MosaicStack) else s


def _add_mosaics(msr) -> list:
    """Append a fused stack for every mosaic of an .msr file to its stacks."""
    if not isinstance(msr, mr.MSRFile):
        return []
    try:
        mosaics = mm.find_mosaics(msr)
    except Exception as exc:  # a broken mosaic must not keep the file from opening
        msr._warn(f"mosaic not assembled: {type(exc).__name__}: {exc}")
        return []
    for m in mosaics:
        msr.stacks.append(m.stack)
    modes = sorted({s.meta.get("Measurement Mode", "") for s in msr.stacks if not s.virtual} - {""})
    if not mosaics and any("mosaic" in mode.lower() for mode in modes):
        msr._warn(f"measurement mode {', '.join(modes)}, but its tiles were not recognised (no loop indices or "
                  f"tile names): the stacks are shown one by one, not as a mosaic")
    return mosaics


def _composite_icon() -> QtGui.QIcon:
    """Three overlapping colour disks, as the merge button in ImSpector."""
    pix = QtGui.QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setCompositionMode(QtGui.QPainter.CompositionMode_Plus)
    p.setPen(Qt.NoPen)
    for color, x, y in (("#ff3030", 11, 12), ("#30ff30", 21, 12), ("#3070ff", 16, 21)):
        p.setBrush(QtGui.QColor(color))
        p.drawEllipse(QtCore.QPointF(x, y), 8.5, 8.5)
    p.end()
    return QtGui.QIcon(pix)


def _volume_icon() -> QtGui.QIcon:
    """A wire-frame cube, for the 3D view."""
    pix = QtGui.QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    front = QtCore.QRectF(5.5, 11.5, 16, 16)
    back = front.translated(6, -6)
    p.setPen(QtGui.QPen(QtGui.QColor(120, 170, 255), 1.6))
    p.drawRect(back)
    for a, b in ((front.topLeft(), back.topLeft()), (front.topRight(), back.topRight()),
                 (front.bottomRight(), back.bottomRight())):
        p.drawLine(a, b)
    p.setPen(QtGui.QPen(QtGui.QColor(225, 225, 230), 2.0))
    p.setBrush(QtGui.QColor(120, 170, 255, 70))
    p.drawRect(front)
    p.end()
    return QtGui.QIcon(pix)


def _z_planes(s: mr.DataStack) -> int:
    """Number of Z planes of a stack (0 without a Z axis)."""
    zi = s.axes[:-2].find("Z")
    return int(s.shape[zi]) if zi >= 0 else 0


NOTICE_COLOR = "#e0a040"   # orange notices (as the 3D tab's)


def unknown_axis_choices(s) -> str:
    """'ZT', 'Z', 'T' or '': what Tools ▸ Calibration can declare the stack's unknown axis (Q) — only an .msr
    stack's own (not a TIFF's, not a mosaic's), only its first unknown axis while that one is still Q, and only
    a letter the stack does not have already."""
    if "Q" not in s.axes[:-2] or isinstance(s, mt.ImportedStack) or getattr(s, "virtual", False) \
            or not hasattr(s, "unknown_axes"):
        return ""
    unknown = s.unknown_axes()
    if not unknown or s.dim_letters[unknown[0][0]] != "Q":
        return ""
    natural = set(s._letters(declared=False))
    return "".join(c for c in "ZT" if c not in natural)


def unknown_axis_text(s, long: bool = False) -> str:
    """What to tell about a stack's axis the file does not name (shown as Q), e.g. the z scan of a script
    ('Python Ax'), when Tools ▸ Calibration can declare it z or t (unknown_axis_choices); "" otherwise."""
    choices = unknown_axis_choices(s)
    if not choices:
        return ""
    k, label, n = s.unknown_axes()[0]
    name = f"'{label or f'axis {k + 1}'}'"
    what = {"ZT": "Z slices or time points", "Z": "Z slices", "T": "time points"}[choices]
    no_3d = _z_planes(s) < 2
    if not long:
        return (f"The file does not say what the axis {name} ({n} planes) is: it is shown as Q"
                + (", and the 3D view is off" if no_3d and "Z" in choices else "")
                + f". Tools ▸ Calibration can declare it {what}.")
    return (f"The file does not say what the axis {name} ({n} planes) is, so it is shown as Q"
            + (",\nand the 3D view, projections and the z step are off" if no_3d and "Z" in choices else "")
            + ".\nIf it is a z scan or a time series (e.g. driven by a script): Tools ▸ Calibration declares it\n"
            + {"ZT": "Z slices (with a z step) or time points (with a frame interval)",
               "Z": "Z slices (with a z step)", "T": "time points (with a frame interval)"}[choices]
            + ". Click 'set " + {"ZT": "Z or T", "Z": "Z", "T": "T"}[choices] + "…' next to the slider.")


def _swatch(color: QtGui.QColor, w: int = 30, h: int = 14) -> QtGui.QIcon:
    pix = QtGui.QPixmap(w, h)
    pix.fill(color)
    return QtGui.QIcon(pix)


def _level(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:.4g}"


def _stack_tooltip(s: mr.DataStack) -> str:
    px = s.pixel_size[0]
    ident = f"{s.channel_id}  ({s.source})" if s.channel_id else s.source
    rec = _recorded_text(s)
    return (f"{ident}\naxes {s.axes}, {_shape_text(s)}, {s.dtype}" + (f"\n{px:.4g} µm/px" if px else "")
            + (f"\ncalibration set by hand (recorded: {rec})" if rec else ""))


def _acquisition(s):
    """What makes stacks channels of one acquisition (composite, calibration 'apply to all'): the group of a stack
    of another format (its image series, or series the format groups), the series of a TIFF; .msr stacks: 0."""
    group = getattr(s, "group", None)
    return group if group is not None else getattr(s, "series", 0)


def _openable(path: str) -> bool:
    return path.lower().endswith((".msr",) + mt.TIFF_EXTENSIONS + mf.EXTENSIONS)


def _open_file(path: str):
    """MSRFile for ImSpector .msr, TIFFFile for TIFF, FormatFile for the formats of msr_formats; any other file
    as whichever reads it.  An .msr goes to msr_formats only when it starts with the Abberior OBF signature."""
    if path.lower().endswith(".msr"):
        return mf.FormatFile(path) if mf.is_obf(path) else mr.MSRFile(path)
    if mt.is_tiff(path):
        return mt.TIFFFile(path)
    if mf.is_supported(path):
        try:
            return mf.FormatFile(path)
        except ValueError:
            if not mt.has_tiff_signature(path):   # a TIFF inside (e.g. an Imaris 3 .ims): the TIFF reader
                raise
        return mt.TIFFFile(path)
    try:
        return mr.MSRFile(path)
    except mr.MSRFormatError:
        pass
    return mt.TIFFFile(path)


_OTHER_FORMATS = " ".join(f"*{e}" for e in mf.EXTENSIONS)
_TIFF_FORMATS = " ".join(f"*{e}" for e in mt.TIFF_EXTENSIONS)
FILE_FILTER = (f"All supported files (*.msr {_TIFF_FORMATS} {_OTHER_FORMATS});;ImSpector files (*.msr);;"
               f"TIFF files ({_TIFF_FORMATS});;"
               + ";;".join(f"{f.kind} ({' '.join('*' + e for e in f.extensions)})" for f in mf.FORMATS)
               + ";;All files (*)")


def _shape_text(s: mr.DataStack) -> str:
    return " × ".join(str(n) for n in s.shape)


def _app_icon() -> QtGui.QIcon:
    """Window and taskbar icon, 16-256 px; the same file is the exe icon (msr_viewer.spec)."""
    return QtGui.QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "msr_viewer.ico"))


def _resource(name: str, folder: bool = False) -> str | None:
    """Path of a file (folder=True: a folder) shipped next to msr_viewer.py (the app bundle's resources when
    frozen), None if missing."""
    dirs = [os.path.dirname(os.path.abspath(__file__)), getattr(sys, "_MEIPASS", "")]
    if getattr(sys, "frozen", False):  # macOS .app: data files are in Contents/Resources
        dirs.append(os.path.join(os.path.dirname(sys.executable), os.pardir, "Resources"))
    exists = os.path.isdir if folder else os.path.isfile
    return next((os.path.normpath(os.path.join(d, name)) for d in dirs if d and exists(os.path.join(d, name))),
                None)


# -----------------------------------------------------------------------------
# widgets
# -----------------------------------------------------------------------------

class HistogramWidget(QtWidgets.QWidget):
    """Log histogram with draggable min/max handles and the LUT underneath."""

    rangeEdited = QtCore.pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(130)
        self.setMouseTracking(True)
        self._counts = None
        self._x0, self._x1 = 0.0, 1.0
        self._lo, self._hi = 0.0, 1.0
        self._lut = "Gray"
        self._gamma = 1.0
        self._drag = None
        self.setToolTip("Drag the yellow lines to set the display range")

    def set_data(self, counts, x0: float, x1: float) -> None:
        self._counts = None if counts is None else np.asarray(counts, dtype=np.float64)
        self._x0, self._x1 = float(x0), float(max(x1, x0 + 1e-9))
        self.update()

    def set_range(self, lo: float, hi: float) -> None:
        self._lo, self._hi = float(lo), float(hi)
        self.update()

    def set_lut(self, name: str) -> None:
        self._lut = name
        self.update()

    def set_gamma(self, gamma: float) -> None:
        self._gamma = float(gamma)
        self.update()

    def _plot_rect(self) -> QtCore.QRectF:
        return QtCore.QRectF(self.rect()).adjusted(8, 8, -8, -24)

    def _to_x(self, v: float, r: QtCore.QRectF) -> float:
        return r.left() + (v - self._x0) / (self._x1 - self._x0) * r.width()

    def _to_v(self, x: float, r: QtCore.QRectF) -> float:
        return self._x0 + (x - r.left()) / max(r.width(), 1) * (self._x1 - self._x0)

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(24, 24, 26))
        r = self._plot_rect()
        if self._counts is not None and self._counts.size:
            c = np.log1p(self._counts)
            top = c.max() or 1.0
            n = c.size
            path = QtGui.QPainterPath(QtCore.QPointF(r.left(), r.bottom()))
            for i, v in enumerate(c):
                y = r.bottom() - v / top * r.height()
                path.lineTo(r.left() + i / n * r.width(), y)
                path.lineTo(r.left() + (i + 1) / n * r.width(), y)
            path.lineTo(r.right(), r.bottom())
            path.closeSubpath()
            p.fillPath(path, QtGui.QColor(155, 155, 160))
        xl = min(max(self._to_x(self._lo, r), r.left()), r.right())
        xh = min(max(self._to_x(self._hi, r), r.left()), r.right())
        shade = QtGui.QColor(0, 0, 0, 120)
        p.fillRect(QtCore.QRectF(r.left(), r.top(), xl - r.left(), r.height()), shade)
        p.fillRect(QtCore.QRectF(xh, r.top(), r.right() - xh, r.height()), shade)
        # colour ramp: which colour each value is shown with
        width = max(1, int(r.width()))
        values = self._x0 + (np.arange(width) + 0.5) / width * (self._x1 - self._x0)
        t = np.clip((values - self._lo) / max(self._hi - self._lo, 1e-12), 0, 1)
        if self._gamma != 1.0:
            t = t ** self._gamma
        rgb = LUTS[self._lut][(t * 255 + 0.5).astype(int)].astype(np.uint32)
        line = np.ascontiguousarray((0xFF << 24) | (rgb[:, 0] << 16) | (rgb[:, 1] << 8) | rgb[:, 2])
        img = QtGui.QImage(line.data, width, 1, 4 * width, QtGui.QImage.Format_RGB32)
        p.drawImage(QtCore.QRectF(r.left(), r.bottom() + 6, r.width(), 10), img)
        if self._gamma != 1.0 and xh - xl > 2:   # the display curve t ** gamma between Min and Max
            n = max(2, int(xh - xl))
            u = np.linspace(0.0, 1.0, n)
            curve = QtGui.QPolygonF([QtCore.QPointF(xl + a * (xh - xl), r.bottom() - (a ** self._gamma) * r.height())
                                     for a in u])
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.setPen(QtGui.QPen(QtGui.QColor(255, 196, 0, 170), 1.2))
            p.drawPolyline(curve)
            p.setRenderHint(QtGui.QPainter.Antialiasing, False)
        pen = QtGui.QPen(QtGui.QColor(255, 196, 0), 2)
        p.setPen(pen)
        for x in (xl, xh):
            p.drawLine(QtCore.QPointF(x, r.top()), QtCore.QPointF(x, r.bottom() + 16))
        p.setPen(QtGui.QColor(140, 140, 145))
        font = p.font()
        font.setPixelSize(10)
        p.setFont(font)
        p.drawText(QtCore.QRectF(r.left(), r.top(), r.width(), 12), Qt.AlignRight | Qt.AlignTop, f"{self._x1:g}")

    def _handle_at(self, x: float) -> str:
        r = self._plot_rect()
        return "lo" if abs(x - self._to_x(self._lo, r)) <= abs(x - self._to_x(self._hi, r)) else "hi"

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self._drag = self._handle_at(ev.x())
            self._drag_to(ev.x())

    def mouseMoveEvent(self, ev) -> None:
        r = self._plot_rect()
        near = min(abs(ev.x() - self._to_x(self._lo, r)), abs(ev.x() - self._to_x(self._hi, r))) < 7
        self.setCursor(Qt.SizeHorCursor if near or self._drag else Qt.ArrowCursor)
        if self._drag:
            self._drag_to(ev.x())

    def mouseReleaseEvent(self, ev) -> None:
        self._drag = None

    def _drag_to(self, x: float) -> None:
        r = self._plot_rect()
        v = min(max(self._to_v(x, r), self._x0), self._x1)
        eps = (self._x1 - self._x0) * 1e-4
        lo, hi = self._lo, self._hi
        if self._drag == "lo":
            lo = min(v, hi - eps)
        else:
            hi = max(v, lo + eps)
        self.set_range(lo, hi)
        self.rangeEdited.emit(lo, hi)


class DisplayPanel(QtWidgets.QWidget):
    """LUT, histogram and display range of the current stack."""

    changed = QtCore.pyqtSignal()
    autoRequested = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state: DisplayState | None = None
        self._integer = True
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.lut = QtWidgets.QComboBox()
        for name in LUTS:
            icon = QtGui.QPixmap.fromImage(numpy_to_qimage(np.tile(np.arange(256, dtype=np.uint8), (12, 1)),
                                                            COLOR_TABLES[name])).scaled(64, 12)
            self.lut.addItem(QtGui.QIcon(icon), name)
        self.lut.setIconSize(QtCore.QSize(64, 12))
        form.addRow("Lookup table", self.lut)
        lay.addLayout(form)
        self.hist = HistogramWidget()
        lay.addWidget(self.hist)
        rng = QtWidgets.QHBoxLayout()
        self.lo = QtWidgets.QDoubleSpinBox()
        self.hi = QtWidgets.QDoubleSpinBox()
        for sb, label in ((self.lo, "Min"), (self.hi, "Max")):
            sb.setRange(-1e12, 1e12)
            sb.setKeyboardTracking(False)
            rng.addWidget(QtWidgets.QLabel(label))
            rng.addWidget(sb, 1)
        self.gamma = QtWidgets.QDoubleSpinBox()
        self.gamma.setRange(0.1, 5.0)
        self.gamma.setDecimals(2)
        self.gamma.setSingleStep(0.05)
        self.gamma.setValue(1.0)
        self.gamma.setKeyboardTracking(False)
        self.gamma.setToolTip("Display gamma: the range Min – Max is shown as t ^ gamma (t from 0 to 1), as the 3D "
                              "view's gamma.\nBelow 1 brightens dim parts next to bright ones, above 1 darkens "
                              "them, 1 is linear.\nOnly the display (and PNG, Copy, video) changes, not the values; "
                              "say so when you publish an image with gamma ≠ 1.")
        rng.addWidget(QtWidgets.QLabel("Gamma"))
        rng.addWidget(self.gamma)
        lay.addLayout(rng)
        buttons = QtWidgets.QHBoxLayout()
        self.b_auto = QtWidgets.QPushButton("Auto")
        self.b_auto.setToolTip("0.1 – 99.9 % of the current frame")
        self.b_ims = QtWidgets.QPushButton("ImSpector")
        self.b_ims.setToolTip("Display range that was set in ImSpector (stored in the file)")
        self.b_full = QtWidgets.QPushButton("Full")
        self.b_full.setToolTip("Whole value range")
        for b in (self.b_auto, self.b_ims, self.b_full):
            buttons.addWidget(b)
        lay.addLayout(buttons)
        self.hint = QtWidgets.QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.hint)
        lay.addStretch(1)

        self.lut.currentTextChanged.connect(self._on_lut)
        self.lo.valueChanged.connect(self._on_spin)
        self.hi.valueChanged.connect(self._on_spin)
        self.gamma.valueChanged.connect(self._on_gamma)
        self.hist.rangeEdited.connect(self._on_hist)
        self.b_auto.clicked.connect(self.autoRequested)
        self.b_ims.clicked.connect(lambda: self._apply(self._state.imspector) if self._state else None)
        self.b_full.clicked.connect(lambda: self._apply((self._state.x0, self._state.x1)) if self._state else None)

    def set_state(self, st: DisplayState, integer: bool) -> None:
        self._state = st
        self._integer = integer
        self.b_ims.setEnabled(st.imspector is not None)
        self.hint.setText("HiLo shows values at/below Min in blue and at/above Max in red.")
        self._refresh()

    def set_histogram(self, counts, x0: float, x1: float) -> None:
        self.hist.set_data(counts, x0, x1)

    def _refresh(self) -> None:
        st = self._state
        for w in (self.lut, self.lo, self.hi, self.gamma):
            w.blockSignals(True)
        # decimals with signals blocked (setDecimals rounds the old value and would apply it to the state); a
        # fractional level shows its decimals also on an integer frame, so what is shown is what is used
        dec = 0 if self._integer and float(st.lo).is_integer() and float(st.hi).is_integer() else 4
        for sb in (self.lo, self.hi):
            sb.setDecimals(dec)
        self.lut.setCurrentText(st.lut)
        self.lo.setValue(st.lo)
        self.hi.setValue(st.hi)
        self.gamma.setValue(st.gamma)
        for w in (self.lut, self.lo, self.hi, self.gamma):
            w.blockSignals(False)
        self.hist.set_range(st.lo, st.hi)
        self.hist.set_lut(st.lut)
        self.hist.set_gamma(st.gamma)

    def _apply(self, rng) -> None:
        if not rng or self._state is None:
            return
        lo, hi = rng
        if hi <= lo:
            hi = lo + 1
        self._state.lo, self._state.hi = float(lo), float(hi)
        self._refresh()
        self.changed.emit()

    def _on_lut(self, name: str) -> None:
        if self._state is not None:
            self._state.lut = name
            self.hist.set_lut(name)
            self.changed.emit()

    def _on_spin(self) -> None:
        if self._state is not None:
            self._apply((self.lo.value(), self.hi.value()))

    def _on_gamma(self, g: float) -> None:
        if self._state is not None:
            self._state.gamma = float(g)
            self.hist.set_gamma(g)
            self.changed.emit()

    def _on_hist(self, lo: float, hi: float) -> None:
        if self._integer:
            lo, hi = round(lo), max(round(hi), round(lo) + 1)
        self._apply((lo, hi))


def _check_action(menu: QtWidgets.QMenu, text: str, icon: QtGui.QIcon, data) -> QtWidgets.QWidgetAction:
    """A tick box with a colour swatch in *menu*: it stays open while boxes are ticked (several in one go),
    and the tick shows next to the colour in every style (a checkable action shows only its icon)."""
    box = QtWidgets.QCheckBox(text)
    box.setIcon(icon)
    box.setIconSize(QtCore.QSize(20, 12))
    holder = QtWidgets.QWidget()
    lay = QtWidgets.QHBoxLayout(holder)
    lay.setContentsMargins(10, 3, 16, 3)
    lay.addWidget(box)
    a = QtWidgets.QWidgetAction(menu)
    a.setDefaultWidget(holder)
    a.setData(data)
    a.setProperty("box", box)
    menu.addAction(a)
    return a


class CompositePanel(QtWidgets.QGroupBox):
    """Channels of the composite: on / off, colour and levels; a click picks the channel Min / Max edit."""

    toggled = QtCore.pyqtSignal(int, bool)            # stack position in the file, on
    colorChanged = QtCore.pyqtSignal(int, QtGui.QColor)
    activated = QtCore.pyqtSignal(int)
    autoAll = QtCore.pyqtSignal()
    COLORS = (("Red", "#ff0000"), ("Green", "#00ff00"), ("Blue", "#0000ff"), ("Cyan", "#00ffff"),
              ("Magenta", "#ff00ff"), ("Yellow", "#ffff00"), ("Gray", "#ffffff"))

    def __init__(self, parent=None):
        super().__init__("Composite", parent)
        self._positions: list[int] = []
        lay = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Channel", "Colour", "Levels"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeToContents)
        lay.addWidget(self.table)
        row = QtWidgets.QHBoxLayout()
        b_auto = QtWidgets.QPushButton("Auto all")
        b_auto.setToolTip("0.1 – 99.9 % of the current frame, for every channel")
        b_auto.clicked.connect(self.autoAll)
        hint = QtWidgets.QLabel("Ticked channels are merged, in 2D and 3D. Min / Max below set the levels of "
                                "the selected channel.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #9a9a9a;")
        row.addWidget(b_auto)
        row.addWidget(hint, 1)
        lay.addLayout(row)
        self.table.itemChanged.connect(self._on_item)
        self.table.cellClicked.connect(lambda r, c: self.activated.emit(self._positions[r]) if c != 1 else None)

    def set_channels(self, rows: list[dict], active: int) -> None:
        """rows: pos, name, color (QColor), on, lo, hi; *active* is the position being edited."""
        for r in range(self.table.rowCount()):
            w = self.table.cellWidget(r, 1)
            if w is not None:
                w.hide()  # replaced below; deleteLater only acts once control returns to the event loop
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        self._positions = [r["pos"] for r in rows]
        bold = QtGui.QFont(self.table.font())
        bold.setBold(True)
        for i, r in enumerate(rows):
            it = QtWidgets.QTableWidgetItem(r["name"])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if r["on"] else Qt.Unchecked)
            if r["pos"] == active:
                it.setFont(bold)
            self.table.setItem(i, 0, it)
            self.table.setCellWidget(i, 1, self._color_button(r["pos"], r["color"]))
            levels = QtWidgets.QTableWidgetItem(f"{_level(r['lo'])} – {_level(r['hi'])}")
            levels.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(i, 2, levels)
        if active in self._positions:
            self.table.selectRow(self._positions.index(active))
        self.table.blockSignals(False)
        rows_shown = min(len(rows), 6)
        self.table.setFixedHeight(self.table.horizontalHeader().height() + 24 * rows_shown + 4)

    def set_levels(self, pos: int, lo: float, hi: float) -> None:
        if pos in self._positions:
            self.table.item(self._positions.index(pos), 2).setText(f"{_level(lo)} – {_level(hi)}")

    def _color_button(self, pos: int, color: QtGui.QColor) -> QtWidgets.QToolButton:
        b = QtWidgets.QToolButton()
        b.setIcon(_swatch(color))
        b.setIconSize(QtCore.QSize(30, 14))
        b.setAutoRaise(True)
        b.setToolTip("Colour of this channel")
        b.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        menu = QtWidgets.QMenu(b)
        for name, hexcol in self.COLORS:
            menu.addAction(_swatch(QtGui.QColor(hexcol), 20, 12), name,
                           lambda c=hexcol: self.colorChanged.emit(pos, QtGui.QColor(c)))
        menu.addSeparator()
        menu.addAction("Other…", lambda: self._pick(pos, color))
        b.setMenu(menu)
        return b

    def _pick(self, pos: int, color: QtGui.QColor) -> None:
        c = QtWidgets.QColorDialog.getColor(color, self, "Channel colour")
        if c.isValid():
            self.colorChanged.emit(pos, c)

    def _on_item(self, it: QtWidgets.QTableWidgetItem) -> None:
        if it.column() == 0:
            self.toggled.emit(self._positions[it.row()], it.checkState() == Qt.Checked)


class InfoPanel(QtWidgets.QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(2)
        self.setHeaderLabels(["Property", "Value"])
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setUniformRowHeights(True)
        self.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        self.header().setStretchLastSection(True)

    def show_sections(self, sections) -> None:
        self.clear()
        bold = QtGui.QFont(self.font())
        bold.setBold(True)
        for title, rows in sections:
            rows = [(k, v) for k, v in rows if _specified(v)]
            if not rows:
                continue
            top = QtWidgets.QTreeWidgetItem([title])
            top.setFont(0, bold)
            top.setFirstColumnSpanned(False)
            self.addTopLevelItem(top)
            for k, v in rows:
                child = QtWidgets.QTreeWidgetItem([k, str(v)])
                child.setToolTip(1, str(v))
                top.addChild(child)
        self.expandAll()

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ShortcutOverride and ev.matches(QtGui.QKeySequence.Copy):
            ev.accept()   # Ctrl+C copies the selected rows here, not the view (Edit ▸ Copy view)
            return True
        return super().event(ev)

    def keyPressEvent(self, ev) -> None:
        if ev.matches(QtGui.QKeySequence.Copy):
            lines = [f"{it.text(0)}\t{it.text(1)}".rstrip() for it in self.selectedItems()]
            QtWidgets.QApplication.clipboard().setText("\n".join(lines))
        else:
            super().keyPressEvent(ev)


class _ItemViewCopyKeys(QtCore.QObject):
    """Ctrl+C in a list or table (any QAbstractItemView but *skip*, the file list) goes to that list, not to the
    window-wide Copy view shortcut: the list copies its own cell or rows."""

    def __init__(self, skip=None, parent=None):
        super().__init__(parent)
        self.skip = skip

    def eventFilter(self, obj, ev) -> bool:
        if (ev.type() == QtCore.QEvent.ShortcutOverride and isinstance(obj, QtWidgets.QAbstractItemView)
                and obj is not self.skip and ev.matches(QtGui.QKeySequence.Copy)):
            ev.accept()
        return False


class CopyTableView(QtWidgets.QTableView):
    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ShortcutOverride and ev.matches(QtGui.QKeySequence.Copy):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev) -> None:
        if ev.matches(QtGui.QKeySequence.Copy):
            rows: dict[int, dict[int, str]] = {}
            for idx in self.selectionModel().selectedIndexes():
                rows.setdefault(idx.row(), {})[idx.column()] = str(idx.data() or "")
            text = "\n".join("\t".join(cols[c] for c in sorted(cols)) for _, cols in sorted(rows.items()))
            QtWidgets.QApplication.clipboard().setText(text)
        else:
            super().keyPressEvent(ev)


class SettingsPanel(QtWidgets.QWidget):
    """All settings of a stack / the file, filterable, with a compare mode."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sources: list[tuple[str, dict]] = []
        self._labels: dict[str, str] = {}
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.source = QtWidgets.QComboBox()
        self.compare = QtWidgets.QComboBox()
        for cb in (self.source, self.compare):
            cb.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(16)
        self.only_diff = QtWidgets.QCheckBox("only differences")
        self.only_diff.setChecked(True)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.compare, 1)
        row.addWidget(self.only_diff)
        form.addRow("Show", self.source)
        form.addRow("Compare with", row)
        lay.addLayout(form)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("Filter (setting, value or description)…")
        self.filter.setClearButtonEnabled(True)
        lay.addWidget(self.filter)
        self.model = QtGui.QStandardItemModel(self)
        self.proxy = QtCore.QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.table = CopyTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(20)
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table, 1)
        self.count = QtWidgets.QLabel()
        self.count.setWordWrap(True)
        self.count.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.count)
        self.source.currentIndexChanged.connect(self._rebuild)
        self.compare.currentIndexChanged.connect(self._rebuild)
        self.only_diff.toggled.connect(self._rebuild)
        self.filter.textChanged.connect(self._on_filter)

    def set_sources(self, sources: list[tuple[str, dict]], labels: dict[str, str]) -> None:
        previous = self.compare.currentText()
        self._sources, self._labels = sources, labels
        for cb in (self.source, self.compare):
            cb.blockSignals(True)
            cb.clear()
        self.source.addItems([name for name, _ in sources])
        self.compare.addItem("— none —")
        self.compare.addItems([name for name, _ in sources])
        i = self.compare.findText(previous)
        self.compare.setCurrentIndex(i if i > 0 else 0)
        for cb in (self.source, self.compare):
            cb.blockSignals(False)
        self._rebuild()

    def _on_filter(self, text: str) -> None:
        self.proxy.setFilterFixedString(text)
        self._update_count()

    def _rebuild(self) -> None:
        self.model.clear()
        if not self._sources:
            self._update_count()
            return
        a_name, a = self._sources[max(self.source.currentIndex(), 0)]
        ci = self.compare.currentIndex() - 1
        b_name, b = self._sources[ci] if ci >= 0 else (None, None)
        highlight = QtGui.QBrush(QtGui.QColor(255, 190, 90))

        def item(text, brush=None):
            it = QtGui.QStandardItem(text)
            it.setEditable(False)
            it.setToolTip(text)
            if brush is not None:
                it.setForeground(brush)
            return it

        if b is None:
            self.model.setHorizontalHeaderLabels(["Setting", "Value", "Description"])
            for k in sorted(a, key=str.lower):
                self.model.appendRow([item(k), item(_fmt_value(a[k])), item(self._labels.get(k, ""))])
        else:
            self.model.setHorizontalHeaderLabels(["Setting", a_name.split("  (")[0], b_name.split("  (")[0],
                                                  "Description"])
            for k in sorted(set(a) | set(b), key=str.lower):
                va, vb = a.get(k), b.get(k)
                differ = (k not in a) or (k not in b) or va != vb
                if self.only_diff.isChecked() and not differ:
                    continue
                brush = highlight if differ else None
                self.model.appendRow([item(k), item("—" if k not in a else _fmt_value(va), brush),
                                      item("—" if k not in b else _fmt_value(vb), brush),
                                      item(self._labels.get(k, ""))])
        vw = max(self.table.viewport().width(), 300)
        n_values = self.model.columnCount() - 2
        self.table.setColumnWidth(0, int(vw * (0.42 if n_values == 1 else 0.40)))
        for c in range(1, 1 + n_values):
            self.table.setColumnWidth(c, int(vw * (0.28 if n_values == 1 else 0.22)))
        self._update_count()

    def _update_count(self) -> None:
        shown, total = self.proxy.rowCount(), self.model.rowCount()
        mode = "differing settings" if self.compare.currentIndex() > 0 and self.only_diff.isChecked() else "settings"
        self.count.setText(f"{total} {mode}" + (f", {shown} match the filter" if shown != total else "")
                           + "   ·   Ctrl+C copies selected rows")


class _ValueLabel(QtWidgets.QLabel):
    """The value label of a frame row ('z = 186 µm', 't = 14.500 s  (28–30)'): as wide as the widest text its row can
    show when there is room, and never narrower than its widest time or z position, so that only the window of a
    projection '(28–30)' gives way when the window is narrow (FrameControls._fit_info sets both per stack and
    projection, not per frame: the row does not move while playing).  It had a minimum of 120 px, at which long
    times were cut, and with the wider macOS font it helped push the file list down."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fit = self._least = 120
        self._full = self._short = ""

    def set_texts(self, full: str, short: str) -> None:
        """The text with the window of a projection, and without it for when the label is too narrow (then the
        whole text is its tooltip; the status bar names the window too)."""
        self._full, self._short = full, short
        self._choose()

    def full_text(self) -> str:
        """The whole text, with the window of a projection, also while the label shows it without."""
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._choose()

    def _choose(self) -> None:
        plain = re.sub(r"<[^>]+>", "", self._full)
        fits = self.fontMetrics().horizontalAdvance(plain) <= self.contentsRect().width()
        text = self._full if fits or not self._short else self._short
        if text != self.text():
            self.setText(text)
        if not fits:                      # the whole text as tooltip; a tooltip of its own (Q axis) stays otherwise
            self.setToolTip(plain)
            self._own_tip = True
        elif getattr(self, "_own_tip", False):
            self.setToolTip("")
            self._own_tip = False

    def set_fit(self, width: int, least: int) -> None:
        least = min(least, width)
        if (width, least) != (self._fit, self._least):
            self._fit, self._least = width, least
            self.updateGeometry()

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self._fit, super().sizeHint().height())

    def minimumSizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self._least, super().minimumSizeHint().height())


class _ShrinkCombo(QtWidgets.QComboBox):
    """The projection list of a frame row: its whole text when there is room, down to about 'Maximum' when the
    window is narrow (with the macOS font the full width pushed the file list down to 152 px); a text that does not
    fit then ends in '…' ('Mean proj…') instead of being cut off ('Mean projec')."""

    def minimumSizeHint(self) -> QtCore.QSize:
        s = super().minimumSizeHint()
        s.setWidth(min(s.width(), self.fontMetrics().horizontalAdvance("Maximum…") + 34))
        return s

    def shown_text(self, opt: QtWidgets.QStyleOptionComboBox | None = None) -> str:
        """The current text as painted: whole when it fits its field, else elided with '…'."""
        if opt is None:
            opt = QtWidgets.QStyleOptionComboBox()
            self.initStyleOption(opt)
        field = self.style().subControlRect(QtWidgets.QStyle.CC_ComboBox, opt,
                                            QtWidgets.QStyle.SC_ComboBoxEditField, self)
        fm = self.fontMetrics()
        if fm.horizontalAdvance(opt.currentText) <= field.width() - 2:
            return opt.currentText
        return fm.elidedText(opt.currentText, Qt.ElideRight, field.width() - 2)

    def paintEvent(self, event) -> None:
        # QComboBox.paintEvent, with the current text elided to its field
        painter = QtWidgets.QStylePainter(self)
        painter.setPen(self.palette().color(QtGui.QPalette.Text))
        opt = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(opt)
        painter.drawComplexControl(QtWidgets.QStyle.CC_ComboBox, opt)
        opt.currentText = self.shown_text(opt)
        painter.drawControl(QtWidgets.QStyle.CE_ComboBoxLabel, opt)


class _WindowSpin(QtWidgets.QSpinBox):
    """Planes of a projection: "all" (value 1, or the maximum) or k >= 2."""

    def __init__(self, unit: str, parent=None):
        super().__init__(parent)
        self._unit = unit
        self.setRange(1, 2)
        self.setValue(1)
        self.setKeyboardTracking(False)
        self.setAccelerated(True)
        self.setMinimumWidth(96)

    def textFromValue(self, v: int) -> str:
        return f"all {self._unit}" if v <= 1 or v >= self.maximum() else f"{v} {self._unit}"

    def valueFromText(self, text: str) -> int:
        digits = re.sub(r"[^0-9]", "", text)
        return int(digits) if digits else 1

    def validate(self, text, pos):
        return (QtGui.QValidator.Acceptable, text, pos)


class _BinSpin(QtWidgets.QSpinBox):
    """Bin factor: "off" (1) or "f × f"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(1, mp.MAX_BIN)
        self.setValue(1)
        self.setKeyboardTracking(False)
        self.setMinimumWidth(78)

    def textFromValue(self, v: int) -> str:
        return "off" if v <= 1 else f"{v} × {v}"

    def valueFromText(self, text: str) -> int:
        digits = re.findall(r"[0-9]+", text)
        return int(digits[0]) if digits else 1

    def validate(self, text, pos):
        return (QtGui.QValidator.Acceptable, text, pos)


class FrameControls(QtWidgets.QWidget):
    """One slider per non-image axis (T, Z, ...), with playback on T.

    Playback runs at a fixed frame rate or in real time: every frame stays on
    screen for its actual acquisition interval (per-frame time stamps), scaled
    by a speed factor.  Real time follows the wall clock, so frames are skipped
    when drawing cannot keep up instead of the movie slowing down.
    """

    indexChanged = QtCore.pyqtSignal()
    projectionChanged = QtCore.pyqtSignal()        # the projection or window of the Z or T row changed
    calibrateRequested = QtCore.pyqtSignal()       # the link next to an unknown axis (Q): Tools ▸ Calibration

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(10, 4, 10, 6)
        self.grid.setHorizontalSpacing(10)
        self.grid.setColumnStretch(1, 1)
        self.rows: list[dict] = []
        self.stack: mr.DataStack | None = None
        self.play_row = 0
        self.timer = QtCore.QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.clock = QtCore.QElapsedTimer()
        self._times: np.ndarray | None = None  # acquisition time of each frame on the play axis
        self._anchor = 0.0                      # data time at clock start
        self._ticking = False                   # slider moved by playback, not by the user
        self._preferred_mode = 0                # what the user picked (0 real time, 1 fixed fps)
        self._configuring = False
        self.play_btn = QtWidgets.QPushButton()
        self.play_btn.setMinimumWidth(84)
        self.play_btn.setToolTip("Play / pause (Space)")
        self.play_btn.clicked.connect(self.toggle_play)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["real time", "fixed fps"])
        self.mode.setToolTip("Real time: frames are held for their actual acquisition interval (× speed)\n"
                             "Fixed fps: one frame per tick")
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.fps = QtWidgets.QSpinBox()
        self.fps.setRange(1, 240)
        self.fps.setSuffix(" fps")
        self.fps.setToolTip("Frames per second in fixed-fps mode")
        self.fps.valueChanged.connect(self._restart_if_playing)
        self.speed = QtWidgets.QDoubleSpinBox()
        self.speed.setRange(0.01, 100.0)
        self.speed.setDecimals(2)
        self.speed.setSingleStep(0.25)
        self.speed.setValue(1.0)
        self.speed.setSuffix(" ×")
        self.speed.setToolTip("Speed in real-time mode: 1 = as recorded, 0.25 = four times slower")
        self.speed.valueChanged.connect(self._restart_if_playing)
        # a projection over the Z planes or the T frames (all, or a window of k around the slider): kept from stack
        # to stack, shown on the Z and T rows
        self.proj: dict[str, dict] = {}
        for letter, what, whats in (("Z", "Z plane", "planes"), ("T", "T frame", "frames")):
            combo = _ShrinkCombo()
            combo.addItem(what, "")
            for mode in mp.PROJECTIONS:
                combo.addItem(f"{'SD' if mode == 'sd' else mp.PROJECTION_NAMES[mode]} projection", mode)
            one = "plane" if letter == "Z" else "frame"
            combo.setToolTip(f"{what}: the {one} of the slider.\n"
                             f"Projection: per pixel the maximum, minimum, mean, sum or standard deviation over the "
                             f"{whats}\n(all of them, or the window of {whats} next to it; per channel; contrast, "
                             f"LUT, composite and exports as usual).\n"
                             + ("A window of Z planes is a thick slab around the plane of the slider."
                                if letter == "Z" else
                                "A mean over a window of frames is a running average: the movie keeps its frames "
                                "and timing, with less noise."))
            win = _WindowSpin(whats)
            win.setToolTip(f"How many {whats} the projection takes: all, or k {whats} around the {one} of the "
                           f"slider\n(k {whats} also at the ends of the stack: there the window is shifted inwards)")
            combo.currentIndexChanged.connect(self._projection_edited)
            win.valueChanged.connect(lambda v, letter=letter: self._window_edited(letter))
            win.valueChanged.connect(self._projection_edited)
            combo.hide()
            win.hide()
            self.proj[letter] = {"combo": combo, "window": win}
        self._windows = {"Z": 0, "T": 0}             # the window chosen per axis (0 = all), whatever n allows
        self.projection = self.proj["Z"]["combo"]   # the Z row's list (tests and older code)
        self.hide()

    @property
    def playing(self) -> bool:
        return self.timer.isActive()

    @property
    def real_time(self) -> bool:
        return self.mode.currentIndex() == 0 and self._times is not None

    def configure(self, stack: mr.DataStack, axes: str, shape: tuple) -> None:
        self.stop()
        for r in self.rows:
            for w in (r["label"], r["slider"], r["spin"], r["info"]):
                self.grid.removeWidget(w)
                w.hide()  # deleteLater only acts once control returns to the event loop
                w.deleteLater()
        proj_widgets = [w for d in self.proj.values() for w in (d["combo"], d["window"])]
        for w in [self.play_btn, self.mode, self.fps, self.speed] + proj_widgets:
            self.grid.removeWidget(w)
        for w in proj_widgets:
            w.hide()
        self.rows, self.stack = [], stack
        for i, (letter, n) in enumerate(zip(axes, shape)):
            label = QtWidgets.QLabel(f"<b>{letter}</b>")
            slider = QtWidgets.QSlider(Qt.Horizontal)
            slider.setMinimumWidth(60)   # room to drag also when the window is narrow (it was a 15 px stub)
            slider.setRange(0, n - 1)
            slider.setPageStep(max(1, n // 10))
            spin = QtWidgets.QSpinBox()
            spin.setRange(1, n)
            spin.setSuffix(f" / {n}")
            info = _ValueLabel()
            slider.valueChanged.connect(lambda v, i=i: self._on_slider(i, v))
            spin.valueChanged.connect(lambda v, i=i: self.rows[i]["slider"].setValue(v - 1))
            link = ""
            if letter == "Q":   # an axis the file does not name: say so, and where to declare it z or t
                tip = unknown_axis_text(stack, long=True)
                choices = unknown_axis_choices(stack)
                if tip and choices:
                    for w in (label, slider, spin, info):
                        w.setToolTip(tip)
                    info.setTextFormat(Qt.RichText)
                    info.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
                    info.linkActivated.connect(lambda _link: self.calibrateRequested.emit())
                    link = "set " + {"ZT": "Z or T", "Z": "Z", "T": "T"}[choices] + "…"
            for col, w in enumerate((label, slider, spin, info)):
                self.grid.addWidget(w, i, col)
                for x in [w] + w.findChildren(QtWidgets.QWidget):
                    x.setAcceptDrops(False)  # let file drops reach the main window
            self.rows.append({"letter": letter, "n": n, "label": label, "slider": slider, "spin": spin,
                              "info": info, "link": link})
            if letter in self.proj and n > 1:
                d = self.proj[letter]
                k = self._windows.get(letter, 0)
                with QtCore.QSignalBlocker(d["window"]):
                    d["window"].setMaximum(n)
                    d["window"].setValue(k if 2 <= k < n else 1)
                self.grid.addWidget(d["combo"], i, 7)
                self.grid.addWidget(d["window"], i, 8)
                d["combo"].show()
                # the window only with a projection (without one it was a greyed-out box taking room)
                d["window"].setVisible(bool(d["combo"].currentData()))
                d["window"].setEnabled(bool(d["combo"].currentData()) and d["combo"].isEnabled())
        self._times = None
        if self.rows:
            self.play_row = next((i for i, r in enumerate(self.rows) if r["letter"] == "T"), 0)
            row = self.rows[self.play_row]
            self._times = mv.frame_times(stack, row["letter"], row["n"])
            for col, w in enumerate((self.play_btn, self.mode, self.fps, self.speed), start=4):
                self.grid.addWidget(w, self.play_row, min(col, 6))
            dt = mv.typical_interval(self._times) if self._times is not None else None
            self.fps.blockSignals(True)
            self.fps.setValue(int(min(60, max(1, round(1.0 / dt)))) if dt else 10)
            self.fps.blockSignals(False)
            for w in (self.play_btn, self.fps, self.speed):  # set_axis_enabled may have turned them off (3D)
                w.setEnabled(True)
            self._configuring = True
            self.mode.setEnabled(self._times is not None)
            # real time / fixed fps only for stacks with frame times: without, it was a greyed-out list taking room
            self.mode.setVisible(self._times is not None)
            self.mode.setCurrentIndex(self._preferred_mode if self._times is not None else 1)
            self._configuring = False
        self._mode_widgets()
        self._set_icon()
        self._update_info()
        self.setVisible(bool(self.rows))

    def index(self) -> tuple:
        return tuple(r["slider"].value() for r in self.rows)

    def projection_mode(self) -> str:
        """The Z projection chosen ("" for one plane) when the stack has a Z row of several planes, else ""."""
        return self.projection_of("Z")[0]

    def projection_of(self, letter: str) -> tuple[str, int]:
        """(mode, window) chosen on the row of axis *letter* (Z or T): mode "" for one plane, window 0 for all
        planes; ("", 0) when the stack has no such row of several planes."""
        d = self.proj.get(letter)
        row = next((r for r in self.rows if r["letter"] == letter), None)
        if d is None or row is None or row["n"] < 2:
            return "", 0
        mode = d["combo"].currentData() or ""
        k = d["window"].value()
        return mode, (0 if not mode or k <= 1 or k >= row["n"] else k)

    def projection_widgets(self, letter: str) -> tuple:
        return self.proj[letter]["combo"], self.proj[letter]["window"]

    def _window_edited(self, letter: str) -> None:
        """The user set the window of row *letter*: kept for stacks with more planes too (0 = all)."""
        w = self.proj[letter]["window"]
        v, m = w.value(), w.maximum()
        self._windows[letter] = v if 2 <= v < m else 0

    def _projection_edited(self, *_) -> None:
        for d in self.proj.values():
            d["window"].setEnabled(bool(d["combo"].currentData()) and d["combo"].isEnabled())
            if not d["combo"].isHidden():   # its row is there (isVisible would also be False while it is hidden)
                d["window"].setVisible(bool(d["combo"].currentData()))
        self._update_info()
        self.projectionChanged.emit()

    def row_index(self, letter: str) -> int | None:
        return next((i for i, r in enumerate(self.rows) if r["letter"] == letter), None)

    def step_other(self, delta: int) -> None:
        """Up / Down in the view: step the slider that playback does not move (Z when T plays)."""
        others = [i for i, r in enumerate(self.rows) if i != self.play_row and r["slider"].isEnabled()]
        if not others:
            return
        i = next((i for i in others if self.rows[i]["letter"] == "Z"), others[0])
        r = self.rows[i]
        r["slider"].setValue(min(max(r["slider"].value() + delta, 0), r["n"] - 1))

    def set_axis_enabled(self, letter: str, on: bool, why: str | None = None) -> None:
        """Enable or disable the row of axis *letter* (the 3D view or a projection shows every Z plane at once)."""
        for i, r in enumerate(self.rows):
            if r["letter"] != letter or r["slider"].isEnabled() == on:
                continue
            for w in (r["label"], r["slider"], r["spin"], r["info"]):
                w.setEnabled(on)
            r["slider"].setToolTip("" if on else (why or f"The 3D view shows all {r['n']} {letter} planes"))
            if i == self.play_row:  # playback steps this axis
                if not on:
                    self.stop()
                for w in (self.play_btn, self.fps, self.speed):
                    w.setEnabled(on)
                self.mode.setEnabled(on and self._times is not None)

    def can_step(self) -> bool:
        """Playback and frame steps are possible: there is a play axis and its row is enabled."""
        return bool(self.rows) and self.rows[self.play_row]["slider"].isEnabled()

    def set_index(self, index: tuple) -> None:
        """Move the sliders without signals (another stack of the same shape keeps the frame)."""
        for r, v in zip(self.rows, index):
            for w, value in ((r["slider"], v), (r["spin"], v + 1)):
                w.blockSignals(True)
                w.setValue(value)
                w.blockSignals(False)
        self._update_info(fit=False)   # only the sliders moved: the widths stay

    def _on_slider(self, i: int, v: int) -> None:
        spin = self.rows[i]["spin"]
        spin.blockSignals(True)
        spin.setValue(v + 1)
        spin.blockSignals(False)
        self._update_info(i)
        if self.playing and self.real_time and i == self.play_row and not self._ticking:
            self._reanchor()  # the user moved the slider during playback
        self.indexChanged.emit()

    def step(self, delta: int) -> None:
        if self.can_step():
            r = self.rows[self.play_row]
            r["slider"].setValue((r["slider"].value() + delta) % r["n"])

    def jump(self, where: int) -> None:
        if self.can_step():
            r = self.rows[self.play_row]
            r["slider"].setValue(0 if where == 0 else r["n"] - 1)

    def toggle_play(self) -> None:
        if not self.can_step():
            return
        if self.timer.isActive():
            self.stop()
        else:
            self._start()

    def _start(self) -> None:
        if self.real_time:
            self._reanchor()
            dt = (mv.typical_interval(self._times) or 0.05) / self.speed.value()
            self.timer.start(int(max(2, min(20, dt * 1000 / 4))))  # poll a few times per frame
        else:
            self.timer.start(max(1, round(1000 / self.fps.value())))
        self._set_icon()

    def stop(self) -> None:
        self.timer.stop()
        self._set_icon()

    def _restart_if_playing(self, *_) -> None:
        if self.playing:
            self.timer.stop()
            self._start()

    def _mode_changed(self, *_) -> None:
        if not self._configuring:
            self._preferred_mode = self.mode.currentIndex()
        self._mode_widgets()
        self._restart_if_playing()

    def _mode_widgets(self) -> None:
        real = self.mode.currentIndex() == 0 and self._times is not None
        self.speed.setVisible(real and bool(self.rows))
        self.fps.setVisible(not real and bool(self.rows))

    def _reanchor(self) -> None:
        r = self.rows[self.play_row]
        self._anchor = float(self._times[r["slider"].value()])
        self.clock.start()

    def _tick(self) -> None:
        if not self.real_time:
            self.step(1)
            return
        r = self.rows[self.play_row]
        ts = self._times
        t = self._anchor + self.clock.elapsed() / 1000.0 * self.speed.value()
        if t >= ts[-1] + (mv.typical_interval(ts) or 0.0):  # past the last frame: loop
            self._anchor = float(ts[0])
            self.clock.start()
            i = 0
        else:
            i = max(0, int(np.searchsorted(ts, t, side="right")) - 1)
        if i != r["slider"].value():
            self._ticking = True
            r["slider"].setValue(i)
            self._ticking = False

    def _set_icon(self) -> None:
        self.play_btn.setText("❚❚  Pause" if self.timer.isActive() else "▶  Play")

    def _update_info(self, only: int | None = None, fit: bool = True) -> None:
        """The value labels (one row, or all); *fit*: their widths anew (stack, projection or 3D changed)."""
        for i, r in enumerate(self.rows):
            if only is not None and i != only:
                continue
            v = r["slider"].value()
            r["info"].set_texts(self._info_text(r, v), self._info_text(r, v, window=False))
        if only is None and fit:
            self._fit_info()

    def _info_text(self, r: dict, v: int, window: bool = True) -> str:
        """The value label of row *r* at slider value *v*: time or z position, and (*window*) the window of a
        projection."""
        text = self._value_format(r)(v)
        k = self._shown_window(r) if window else 0
        return self._with_window(text, v, r["n"], k) if k else text

    def _value_format(self, r: dict):
        """v -> the time or z position text of row *r* (without a projection's window).  The stack's values are
        looked up once, not per value: on long stacks that cost a lot."""
        s = self.stack
        if r["letter"] == "T":
            ts = s.timestamps
            if ts and len(ts) == r["n"]:
                t0 = ts[0]
                return lambda v: f"t = {ts[v] - t0:.3f} s"
            dt = s.time_increment
            if dt:
                return lambda v: f"t = {v * dt:.3f} s"
        elif r["letter"] == "Z":
            dz = s.step("Z")
            if dz:
                unit = (s.axis_info("Z") or {}).get("unit") or "µm"
                return lambda v: f"z = {v * dz:.3g} {unit}"
        elif r["letter"] == "Q" and r.get("link"):   # short: the info column is narrow
            link = f"<a href='calibrate' style='color: {NOTICE_COLOR};'>{r['link']}</a>"
            return lambda v: link
        return lambda v: ""

    def _shown_window(self, r: dict) -> int:
        """The window (k planes) of the projection on row *r* that its label names, 0 for none (all planes, no
        projection, or the 3D view, where the list is off)."""
        if r["letter"] not in self.proj:
            return 0
        mode, k = self.projection_of(r["letter"])
        return k if mode and k and self.proj[r["letter"]]["combo"].isEnabled() else 0

    @staticmethod
    def _with_window(text: str, v: int, n: int, k: int) -> str:
        a, b = mp.window_bounds(v, n, k)
        return f"{text}  ({a + 1}–{b})" if text else f"{a + 1}–{b}"

    def _fit_key(self, r: dict) -> tuple:
        """What the widths of row *r* depend on besides its slider range: the font, the values behind its texts
        and the window its label names."""
        s = self.stack
        if r["letter"] == "T":
            ts = s.timestamps
            values = (("ts", hash(np.asarray(ts, dtype=float).tobytes())) if ts and len(ts) == r["n"]
                      else ("dt", s.time_increment))
        elif r["letter"] == "Z":
            values = ("z", s.step("Z"), (s.axis_info("Z") or {}).get("unit"))
        else:
            values = (r["letter"], r.get("link"))
        f = r["info"].font()   # key() leaves out spacing, stretch and capitalization
        font = (f.key(), f.letterSpacing(), f.wordSpacing(), f.stretch(), int(f.capitalization()))
        return r["n"], font, values, self._shown_window(r)

    def _fit_info(self) -> None:
        """Each value label as wide as the widest text of its row, at least as wide as its widest time or z
        position (or, on a row without them, its widest window), so that no time or z position is cut and the row
        keeps still while it plays.  Every slider value counts (beyond 20000 the ends, an even sample and the
        extreme times); each digit is counted as the font's widest digit, so only the few distinct shapes of the
        texts are measured.  Kept per row until the font, the values or the window change, so a second fit for
        the same state (projection edited, then the Z row synced) costs nothing."""
        for r in self.rows:
            key = self._fit_key(r)
            if r.get("fit_key") == key:
                continue
            n, info = r["n"], r["info"]
            fm = info.fontMetrics()
            if n <= 20000:
                values = range(n)
            else:
                picks = set(range(200)) | set(range(n - 200, n)) | set(np.linspace(0, n - 1, 3000).astype(int).tolist())
                ts = self.stack.timestamps if r["letter"] == "T" else None
                if ts and len(ts) == n:   # times need not grow: the latest and earliest one too (NaN aside)
                    t = np.asarray(ts, dtype=float)
                    finite = np.isfinite(t)
                    if finite.any():
                        picks |= {int(np.nanargmax(np.where(finite, t, np.nan))),
                                  int(np.nanargmin(np.where(finite, t, np.nan)))}
                    if not finite.all():
                        picks.add(int(np.argmin(finite)))   # and one that is not ('t = nan s')
                values = sorted(picks)
            digit = max("0123456789", key=fm.horizontalAdvance)
            as_widest = str.maketrans("0123456789", digit * 10)
            measured: dict[str, int] = {}

            def width(text: str) -> int:
                if "<" in text:
                    text = re.sub(r"<[^>]+>", "", text)
                shape = text.translate(as_widest)
                w = measured.get(shape)
                if w is None:
                    w = measured[shape] = fm.horizontalAdvance(shape)
                return w

            fmt, k = self._value_format(r), key[-1]
            texts = [fmt(v) for v in values]
            least = max(map(width, texts), default=0)
            full = max((width(self._with_window(t, v, n, k)) for t, v in zip(texts, values)), default=0) if k else least
            # without a time or z position the label shows the window alone: it must not be cut to a lone digit
            info.set_fit(full + 8, (least or full) + 8)
            r["fit_key"] = key


class OverviewPage(QtWidgets.QWidget):
    """All stacks of a workspace side by side."""

    stackActivated = QtCore.pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 8)
        self.title = ElidedLabel(mode=Qt.ElideMiddle)
        font = QtGui.QFont(self.title.font())
        font.setPointSizeF(font.pointSizeF() * 1.35)
        font.setBold(True)
        self.title.setFont(font)
        self.subtitle = QtWidgets.QLabel()
        self.subtitle.setWordWrap(True)
        self.subtitle.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.title)
        lay.addWidget(self.subtitle)
        self.list = QtWidgets.QListWidget()
        self.list.setViewMode(QtWidgets.QListView.IconMode)
        self.list.setMovement(QtWidgets.QListView.Static)
        self.list.setResizeMode(QtWidgets.QListView.Adjust)
        self.list.setIconSize(QtCore.QSize(200, 200))
        self.list.setGridSize(QtCore.QSize(236, 280))
        self.list.setWordWrap(True)
        self.list.setSpacing(6)
        self.list.setUniformItemSizes(True)
        self.list.setDragEnabled(False)
        self.list.itemClicked.connect(lambda it: self.stackActivated.emit(it.data(Qt.UserRole)))
        self.list.itemActivated.connect(lambda it: self.stackActivated.emit(it.data(Qt.UserRole)))
        lay.addWidget(self.list, 1)

    def show_file(self, msr: mr.MSRFile, thumbs: dict[int, QtGui.QPixmap], order: list[int] | None = None,
                  what: str = "") -> None:
        """*order*: the stacks to show, in this order (default: all, in file order); *what* names them."""
        ws = ", ".join(ps.get("propset_label", "") for ps in msr.property_sets if ps.get("propset_label"))
        self.title.setText(os.path.basename(msr.path))
        self.title.setToolTip(msr.path)
        kind = f"{msr.kind} · " if isinstance(msr, mt.ImportedFile) else ""
        self.subtitle.setText(f"{kind}{what or f'{len(msr.stacks)} stacks'}{' · workspace ' + ws if ws else ''} · "
                              "click a stack to open it")
        self.list.clear()
        for pos in (range(len(msr.stacks)) if order is None else order):
            s = msr.stacks[pos]
            px = s.pixel_size[0]
            extra = " · ".join(x for x in (s.time, f"{px:.3g} µm/px" if px else "") if x)
            it = QtWidgets.QListWidgetItem(QtGui.QIcon(thumbs[pos]), f"{_stack_label(pos, s)}\n{_shape_text(s)}  "
                                                                     f"({s.axes})\n{extra}")
            it.setData(Qt.UserRole, pos)
            modes = " · ".join(x for x in (s.meta.get("Instrument Mode"), s.meta.get("Measurement Mode")) if x)
            it.setToolTip("\n".join(x for x in (s.channel_id, modes) if x) or s.source)
            self.list.addItem(it)


class WelcomePage(QtWidgets.QWidget):
    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(self.rect()).adjusted(40, 40, -40, -40)
        p.setPen(QtGui.QPen(QtGui.QColor(90, 90, 96), 2, Qt.DashLine))
        p.drawRoundedRect(r, 18, 18)
        font = QtGui.QFont(self.font())
        font.setPointSize(20)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QtGui.QColor(210, 210, 215))
        p.drawText(r.adjusted(0, -40, 0, -40), Qt.AlignCenter, "Drop .msr, TIFF or microscopy files here")
        font.setPointSize(10)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QtGui.QColor(140, 140, 146))
        p.drawText(r.adjusted(0, 50, 0, 50), Qt.AlignCenter,
                   "or File ▸ Open… (Ctrl+O)  ·  files or whole folders\n"
                   "ImSpector workspaces (Miltenyi Biotec, formerly LaVision BioTec): every stack, source and setting\n"
                   "TIFF, OME-TIFF and ImageJ stacks, Zeiss CZI and LSM, Leica LIF, Nikon ND2, Olympus OIB / OIR,\n"
                   "Abberior OBF, Imaris IMS, DeltaVision, ICS and B&H SDT files for the same analyses")


class DropOverlay(QtWidgets.QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def show_over(self, w: QtWidgets.QWidget) -> None:
        self.setGeometry(w.geometry())
        self.raise_()
        self.show()

    def paintEvent(self, ev) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor(16, 40, 72, 248))
        p.setPen(QtGui.QPen(QtGui.QColor(90, 170, 255), 3, Qt.DashLine))
        p.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(14, 14, -14, -14), 16, 16)
        font = QtGui.QFont(self.font())
        font.setPointSize(20)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QtGui.QColor(235, 243, 255))
        p.drawText(self.rect(), Qt.AlignCenter, "Drop to open")
        font.setPointSize(10)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QtGui.QColor(170, 195, 230))
        p.drawText(self.rect().adjusted(0, 70, 0, 70), Qt.AlignCenter, ".msr, TIFF and microscopy files or folders")


def _recorded_text(s: mr.DataStack) -> str:
    """'pixel size 0.1 µm, z step 2 µm' as ImSpector recorded it; '' if the calibration was not set by hand."""
    rec = getattr(s, "recorded", None)
    if not rec:
        return ""
    parts = []
    declared = getattr(s, "axis_as", None) or {}
    for k in declared:   # an unknown axis the user declared z or t
        parts.append(f"axis '{(s.labels[k] if k < len(s.labels) else '').strip() or k + 1}' unknown (Q)")
    for name, letter, unit in (("pixel size", "X", "µm"), ("z step", "Z", "µm"), ("frame interval", "T", "s")):
        if letter not in s.dim_letters:
            continue
        k = s.dim_letters.index(letter)
        if k in declared:
            continue
        length = rec["lengths"][k] if k < len(rec["lengths"]) else 0.0
        if letter == "T" and len(rec["timestamps"]) > 1:
            parts.append("per-frame times")
        elif s.sizes[k] and np.isfinite(length) and length != 0:   # negative: counted the other way, same step
            parts.append(f"{name} {abs(length) / mr.length_steps(letter, s.sizes[k]):.4g} "
                         f"{(rec['units'][k:k + 1] or [''])[0] or unit}")
        else:
            parts.append(f"{name} unknown")
    return ", ".join(parts)


def _as_recorded(s: mr.DataStack) -> mr.DataStack:
    """A copy of *s* with the calibration ImSpector recorded (also when it was set by hand)."""
    import copy

    c = copy.copy(s)   # shallow: the pixels and the settings are shared, the calibration lists are not
    c.lengths, c.units, c.timestamps = list(s.lengths), list(s.units), list(s.timestamps)
    c.recorded = dict(s.recorded) if getattr(s, "recorded", None) else None
    if c.recorded:
        c.restore_calibration()
    return c


def _recorded_lengths(s: mr.DataStack) -> list:
    rec = getattr(s, "recorded", None)
    return list(rec["lengths"] if rec else s.lengths)


def _same_scan(a: mr.DataStack, b: mr.DataStack) -> bool:
    """Channels of one acquisition (the stacks Tools ▸ Calibration changes together by default): the same
    axes and shape, the same recorded calibration and, where known, the same acquisition time.  Another
    scan of the same size (an overview and a zoom) differs in its recorded lengths or time; another tile
    of a mosaic in its stage position."""
    sa, sb = mr._stamp(a), mr._stamp(b)
    if a.axes != b.axes or a.shape != b.shape or (sa and sb and sa != sb):
        return False
    ta, tb = mm._tile_index(a), mm._tile_index(b)
    if ta is not None and tb is not None and (ta[0], ta[2]) != (tb[0], tb[2]):
        return False
    la, lb = _recorded_lengths(a), _recorded_lengths(b)
    n = max(len(la), len(lb))
    la, lb = la + [0.0] * (n - len(la)), lb + [0.0] * (n - len(lb))
    return all(x == y or (x != x and y != y) or mr._close(x, y, 1e-6) for x, y in zip(la, lb))


def _values_for(s: mr.DataStack, values: dict) -> dict:
    """CalibrationDialog.values for stack *s*: the unknown axis only for a stack that has one and not already
    the axis it is declared (a stack with a z axis and another unknown one keeps that one unknown)."""
    q = values.get("q_as")
    if q and (not getattr(s, "unknown_axes", lambda: [])()
              or (q in ("Z", "T") and q in s._letters(declared=False))):
        return {**values, "q_as": None}
    return values


def _overrides(s: mr.DataStack, values: dict) -> bool:
    """Calibration values (CalibrationDialog.values) differ from what ImSpector recorded for *s*.  A stack with
    a declared axis is an override already: the values count when they change it and it stays one (not when
    they undo the declaration or repeat what is set)."""
    if getattr(s, "axis_as", None):
        import copy

        c = copy.copy(s)
        c.lengths, c.units, c.timestamps = list(s.lengths), list(s.units), list(s.timestamps)
        c.recorded = dict(s.recorded) if s.recorded else None
        c.axis_as = dict(s.axis_as)

        def state(t) -> tuple:
            return list(t.lengths), list(t.units), list(t.timestamps), dict(t.axis_as or {})

        before = state(c)
        c.set_calibration(**_values_for(c, values))
        return bool(c.calibration_overridden or c.axis_as) and state(c) != before
    c = _as_recorded(s)
    c.set_calibration(**_values_for(c, values))
    return c.calibration_overridden or bool(getattr(c, "axis_as", None))


def _calibration_applies(s: mr.DataStack, values: dict) -> bool:
    """The values change something of *s*: a pixel size every stack, a z step only a stack with Z (or an
    unknown axis declared z here), a frame interval only one with T, the unknown axis a stack that has one."""
    q = _values_for(s, values).get("q_as")
    unknown = bool(q)
    return (values.get("pixel_size") is not None
            or (values.get("z_step") is not None and ("Z" in s.axes or (unknown and q == "Z")))
            or (values.get("frame_interval") is not None and ("T" in s.axes or (unknown and q == "T")))
            or unknown)


class CalibrationDialog(QtWidgets.QDialog):
    """Pixel size, z step, frame interval (Tools ▸ Calibration).

    TIFF and other imported stacks: the values the file lacks, and what the pages of a plain TIFF are.  .msr stacks:
    an override of what ImSpector recorded, for files whose calibration is known to be wrong; only
    the values changed here are overridden, and *Restore recorded* undoes it.
    """

    def __init__(self, stack: mr.DataStack, n_stacks: int, parent=None, mosaic: str = "", n_channels: int = 1,
                 n_tiles: int = 0, scope: str = "of this file"):
        super().__init__(parent)
        self.setWindowTitle("Calibration")
        self.stack = stack
        self.msr = not isinstance(stack, mt.ImportedStack)
        self.assumed = getattr(stack, "assumed", "")
        self.restore = False   # True: Restore recorded was clicked
        lay = QtWidgets.QVBoxLayout(self)
        if self.msr:
            warn = QtWidgets.QLabel(
                "This overrides the calibration ImSpector recorded in the .msr file. Only change it when you "
                "know the recorded values are wrong: sizes, scale bars, 3D proportions, measurements and "
                "exports then use your values.")
            warn.setWordWrap(True)
            warn.setStyleSheet("color: #e8a040;")
            lay.addWidget(warn)
        form = QtWidgets.QFormLayout()
        lay.addLayout(form)

        def spin(value, suffix: str, decimals: int) -> QtWidgets.QDoubleSpinBox:
            sb = QtWidgets.QDoubleSpinBox()
            sb.setRange(0.0, 1e6)
            sb.setDecimals(decimals)
            sb.setSuffix(suffix)
            sb.setSpecialValueText("unknown")
            sb.setValue(value or 0.0)
            sb.setProperty("initial", sb.value())   # as shown (rounded): unchanged values stay exact (.msr)
            return sb

        self.pixel = spin(stack.pixel_size[0], " µm", 5)
        form.addRow("Pixel size", self.pixel)
        # .msr: an axis ImSpector did not name (Q), e.g. a z scan a script drove, declared z or time points
        unknown = stack.unknown_axes() if self.msr and hasattr(stack, "unknown_axes") else []
        self.q_axis = None
        self._q_now = "Q"
        if unknown:
            k, label, size = unknown[0]
            self._q_dim, self._q_label, self._q_size = k, label or f"axis {k + 1}", size
            self._q_now = (getattr(stack, "axis_as", None) or {}).get(k, "Q")
            natural = set(stack._letters(declared=False))
            self.q_axis = QtWidgets.QComboBox()
            for text, letter in (("unknown (Q)", "Q"), ("Z slices", "Z"), ("time points", "T")):
                self.q_axis.addItem(text, letter)
                if letter != "Q" and letter in natural:   # the stack has that axis already
                    self.q_axis.model().item(self.q_axis.count() - 1).setEnabled(False)
            self.q_axis.setCurrentIndex(self.q_axis.findData(self._q_now))
            self.q_axis.setToolTip(f"ImSpector recorded the axis '{self._q_label}' ({size} planes) without saying "
                                   "what it is, e.g. a z scan driven by a script.\nZ slices: its recorded "
                                   "length is taken in µm, from the first plane to the last, as for any z axis.")
            form.addRow(f"'{self._q_label}' ({size}) is", self.q_axis)
        self.frames = QtWidgets.QComboBox()
        self.frames.addItems(["Z slices", "time points"])
        self.frames.setCurrentIndex(1 if self.assumed == "T" else 0)
        if self.assumed:
            other = "T" if self.assumed == "Z" else "Z"
            self.frames.setEnabled(other not in stack.axes)
            form.addRow("Frames are", self.frames)
        self.z_step = spin(stack.step("Z"), " µm", 5)
        self.interval = spin(stack.time_increment if "T" in stack.axes else None, " s", 6)
        if stack.timestamps and self.msr:
            self.interval.setToolTip("Now the median of the per-frame times in the file; a new value replaces them")
        elif stack.timestamps:
            self.interval.setEnabled(False)
            self.interval.setToolTip("from the per-frame times in the file")
        self.z_label, self.t_label = QtWidgets.QLabel("Z step"), QtWidgets.QLabel("Frame interval")
        form.addRow(self.z_label, self.z_step)
        form.addRow(self.t_label, self.interval)
        if self.msr:   # a value typed back as the spin box shows it is the recorded one, exactly
            rec = _as_recorded(stack)
            for sb, value in ((self.pixel, rec.pixel_size[0]), (self.z_step, rec.step("Z")),
                              (self.interval, rec.time_increment if "T" in stack.axes else None)):
                sb.setProperty("recorded", float(value or 0.0))
        recorded = _recorded_text(stack)
        if recorded:
            rec = QtWidgets.QLabel(f"Set by hand. Recorded: {recorded}.")
            rec.setWordWrap(True)
            lay.addWidget(rec)
        self.all = QtWidgets.QCheckBox(f"Apply to all {n_stacks} stacks {scope}")
        self.all.setChecked(True)
        self.all.setVisible(n_stacks > 1 and not self.msr)
        lay.addWidget(self.all)
        # .msr: the channels of one scan share their calibration (a 3D composite takes it from its first
        # channel), while other stacks of the file may differ on purpose (overview and zoom scans)
        self.scope = QtWidgets.QComboBox()
        self.scope.addItem("this stack", "one")
        if n_channels > 1:
            self.scope.addItem(f"the {n_channels} channels of this scan", "channels")
        if n_channels < n_tiles < n_stacks:
            self.scope.addItem(f"the {n_tiles} tiles of this mosaic", "tiles")
        if n_stacks > n_channels:
            self.scope.addItem(f"all {n_stacks} stacks of this file", "all")
        self.scope.setCurrentIndex(self.scope.findData("channels") if n_channels > 1 else 0)
        self.scope.setToolTip("Which stacks get the changed values (and Restore recorded)")
        if self.msr and self.scope.count() > 1:
            form.addRow("Apply to", self.scope)
        text = ("Used until the file is closed; the .msr file is not changed. Saved TIFFs get these values and "
                "a note that they were set by hand." if self.msr else
                "Used until the file is closed, not written into it. File ▸ Save current stack (OME-TIFF) keeps it.")
        if mosaic:
            text += f" The mosaic '{mosaic}' made from this stack keeps the recorded values."
        note = QtWidgets.QLabel(text)
        note.setWordWrap(True)
        note.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(note)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        if self.msr:
            b = buttons.addButton("Restore recorded", QtWidgets.QDialogButtonBox.ResetRole)
            b.setToolTip("Back to the calibration ImSpector recorded"
                         + (" (of the stacks chosen under Apply to)" if self.scope.count() > 1 else ""))
            b.setEnabled(bool(recorded) or self.scope.count() > 1)
            b.clicked.connect(self._restore)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.frames.currentIndexChanged.connect(self._rows)
        if self.q_axis is not None:
            self.q_axis.currentIndexChanged.connect(self._q_changed)
        self._rows()
        self.setMinimumWidth(380)

    def _q_changed(self) -> None:
        """The unknown axis declared z or t: its step from the recorded length (unchanged values keep it)."""
        letter = self.q_axis.currentData()
        if letter in ("Z", "T") and letter != self._q_now:
            length = abs(float(_recorded_lengths(self.stack)[self._q_dim] or 0.0))
            step = length / mr.length_steps(letter, self._q_size) if length and np.isfinite(length) else 0.0
            sb = self.z_step if letter == "Z" else self.interval
            sb.setValue(step)
            sb.setProperty("initial", sb.value())   # untouched: the recorded length stays (exact)
        self._rows()

    def _restore(self) -> None:
        self.restore = True
        self.accept()

    def _letters(self) -> set:
        letters = set(self.stack.axes[:-2])
        if self.assumed:
            letters.discard(self.assumed)
            letters.add("ZT"[self.frames.currentIndex()])
        if self.q_axis is not None:   # the unknown axis as chosen here
            letters.discard(self._q_now)
            letters.add(self.q_axis.currentData())
        return letters

    def _rows(self) -> None:
        letters = self._letters()
        for label, w, letter in ((self.z_label, self.z_step, "Z"), (self.t_label, self.interval, "T")):
            label.setVisible(letter in letters)
            w.setVisible(letter in letters)

    def _value(self, sb: QtWidgets.QDoubleSpinBox) -> float | None:
        """The spin box's value; None when it was not changed (the value stays as it is, also in the other stacks
        it applies to), and for .msr stacks the exact recorded value for the recorded one as the spin box rounds it."""
        if sb.value() == sb.property("initial"):
            return None
        rec = sb.property("recorded") if self.msr else None
        if rec is not None and sb.value() > 0 and abs(sb.value() - rec) <= 0.5 * 10 ** -sb.decimals() * (1 + 1e-9):
            return float(rec)
        return sb.value()

    def values(self) -> dict:
        """Keyword arguments for set_calibration of TIFFStack and DataStack."""
        letters = self._letters()
        out = {"pixel_size": self._value(self.pixel),
               "frames": "ZT"[self.frames.currentIndex()] if self.assumed else None,
               "z_step": self._value(self.z_step) if "Z" in letters else None,
               "frame_interval": self._value(self.interval) if "T" in letters and self.interval.isEnabled()
               else None}
        if self.msr:   # DataStack only: the unknown axis declared z or t (None: as it is)
            q = self.q_axis.currentData() if self.q_axis is not None else None
            out["q_as"] = q if q is not None and q != self._q_now else None
        return out

    def changed(self) -> list[str]:
        """What the values set, e.g. ['z step 2 µm'] (.msr stacks); a recorded value is marked so."""
        v = self.values()
        out = []
        if v.get("q_as"):
            out.append(f"axis '{self._q_label}' as " + {"Z": "Z slices", "T": "time points",
                                                         "Q": "an unknown axis (Q), as recorded"}[v["q_as"]])
        return out + [f"{name} {'unknown' if not x else f'{x:g} {unit}'}"
                      + (" (as recorded)" if self.msr and x and x == sb.property("recorded") else "")
                      for name, x, unit, sb in (("pixel size", v["pixel_size"], "µm", self.pixel),
                                                ("z step", v["z_step"], "µm", self.z_step),
                                                ("frame interval", v["frame_interval"], "s", self.interval))
                      if x is not None]


class Task(QtCore.QThread):
    """Runs a function in the background (exports)."""

    done = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self.fn())
        except Exception as exc:  # reported in the GUI
            self.failed.emit(f"{type(exc).__name__}: {exc}")


# -----------------------------------------------------------------------------
# main window
# -----------------------------------------------------------------------------

class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.qsettings = QtCore.QSettings("MSRViewer", "MSRViewer")
        self.files: dict[str, mr.MSRFile] = {}
        self.file_items: dict[str, QtWidgets.QTreeWidgetItem] = {}
        self.stack_items: dict[str, dict[int, QtWidgets.QTreeWidgetItem]] = {}  # file key -> stack -> its item
        self.thumbs: dict[str, dict[int, QtGui.QPixmap]] = {}
        self.states: dict[tuple, DisplayState] = {}
        self.cur_key: tuple | None = None
        self.arr = None
        self.frame: np.ndarray | None = None
        self.mapper = IntensityMapper()
        self._hist_skip = 0
        self.tasks: set[Task] = set()
        self.psf = None  # msr_psf.PSFPanel, created when first switched on
        self.comp_colors: dict[tuple, QtGui.QColor] = {}   # composite colour and on / off per (file, stack)
        self._comp_picked: set[tuple] = set()               # ... the colours the user picked (kept as they are)
        self._comp_last: frozenset = frozenset()            # ... the members of the composite coloured last
        self.comp_on: dict[tuple, bool] = {}
        self._comp_stand_in: set[tuple] = set()   # ticked only because a group made anew had none ticked
        self._comp_arrays: dict[tuple, np.ndarray] = {}
        self._comp_mappers: dict[tuple, IntensityMapper] = {}
        self.linescan_windows: list = []
        self.mosaics: dict[str, list] = {}       # file key -> msr_mosaic.Mosaic objects
        self._outline_items: list = []
        self._layout_versions: dict[int, int] = {}   # id(mosaic) -> number of layout changes (3D reload key)
        # 3D view (msr_volume_view / msr_volume_panel, created when it is first switched on)
        self.volume_view = None
        self.volume_panel = None
        self.volume_scroll: QtWidgets.QScrollArea | None = None
        self._vol_loader = None                  # VolumeLoadThread of the volume being loaded
        self._vol_threads: set = set()           # loaders still running (cancelled ones finish on their own)
        self._vol_key = None                     # load key of the volume in the 3D view
        self._vol_skip_key = None                # load key that failed or was cancelled: not retried by itself
        self._vol_channels: dict[tuple, object] = {}   # (file, stack) -> its 3D ChannelSettings, kept while open
        self._vol_looks: dict[tuple, tuple] = {}       # (file, stack) -> (colour, lut) last taken from the 2D view
        self._vol_resolution = "auto"            # resolution mode asked for (the 3D tab's Resolution)
        # 3D memory limit: 0 = Auto (follows the free graphics memory and RAM), else GB set in the 3D tab (kept)
        try:
            self._vol_limit_gb = float(self.qsettings.value("volume_memory_limit_gb", 0.0))
        except (TypeError, ValueError):
            self._vol_limit_gb = 0.0
        if not math.isfinite(self._vol_limit_gb) or self._vol_limit_gb < 0:
            self._vol_limit_gb = 0.0
        self._vol_limit_gb = min(self._vol_limit_gb, 4096.0)
        self._vol_limit_cache = None             # {channel keys: (bytes, why, memory status)} of Auto, or None
        # 3D tab "Flip upward scans": stacks with a negative z length in reverse plane order (kept between sessions)
        self._vol_flip_up = self.qsettings.value("volume_flip_upward", False) in (True, "true", "1", 1)
        self._vol_mode = None                    # ... of the volume in the 3D view
        self._vol_load_mode = "auto"             # ... of the volume being loaded
        self._vol_gpu = ""                       # renderer of the 3D view (or why OpenGL failed)
        self._vol_gl_ok = True
        self._vol_load_text = ""                 # "Loading <stack>…"
        self._vol_load_message = False           # show the loading progress over the 3D view
        self._vol_zscale: dict[str, float] = {}  # file -> z scale of its volumes (the 3D tab's Z scale)
        self._render_2d_later = QtCore.QTimer(self)   # the 2D frame after Follow 2D took levels from the 3D tab
        self._render_2d_later.setSingleShot(True)
        self._render_2d_later.setInterval(150)
        self._render_2d_later.timeout.connect(lambda: self._render_frame(histogram=False))
        # 3D animation (msr_animation_ui, opened on demand); this window is its host
        self.animation_window = None
        self._turntable = None                   # the 360° video being rendered (msr_turntable.TurntableRenderer)
        self._turntable_dialog = None            # its dialog while open (its preview turns the 3D view)
        # (stack key, array id, shape, index without Z, mode) -> (weak reference to the array, projected frame);
        # least recently used first
        self._proj_cache: dict = {}
        self._bin = 1                            # 2D binning: bin factor (1 = off) and method, the same for every
        self._bin_mode = "mean"                  # stack, not kept between sessions
        self.trace_window = None                 # msr_roi.TraceWindow (intensity over T / Z), opened on demand
        self.fft_window = None                   # msr_fft.FFTWindow (power spectrum of the 2D frame)
        self.ortho = None                        # msr_ortho.OrthoViews around the view (created on first use)
        self._ortho_pos: tuple | None = None     # crosshair (x, y) in pixels of the stack
        self._trace_letter = "T"                 # the axis it plots over (the last request's)
        self._trace_wanted = "T"                 # the axis the user chose
        self._trace_key = None                   # what its last request was (not repeated)
        self._trace_file = None                  # the file its last request reads
        self._roi_last: CropRect | None = None   # the measure rectangle when switched off, and its image size
        self._roi_size: tuple | None = None
        self._anim_saved: tuple | None = None    # (volume, load key) of the 3D view while an animation replaced it
        self._anim_t: int | None = None          # time point the animation put into the 3D view
        self._build_ui()
        self._build_actions()
        for w in self.findChildren(QtWidgets.QWidget):
            w.setAcceptDrops(False)
        self.setAcceptDrops(True)
        geometry = self.qsettings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1480, 900)
        self._update_actions()

    # -- construction ---------------------------------------------------------

    def _build_ui(self) -> None:
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setIconSize(QtCore.QSize(40, 40))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.currentItemChanged.connect(self._on_tree_current)

        self.view = ImageView()
        self.view.mouseMoved.connect(self._on_mouse)
        self.view.mouseLeft.connect(lambda: self.pixel_label.setText(""))
        self.view.zoomChanged.connect(lambda z: self._update_zoom_label())
        self.frames = FrameControls()
        self.frames.indexChanged.connect(self._index_changed)
        self.frames.projectionChanged.connect(self._projection_changed)
        # as Tools ▸ Calibration: not while an export reads the stacks
        self.frames.calibrateRequested.connect(lambda: self.a_calibrate.isEnabled() and self.edit_calibration())
        self._q_told: set = set()   # (file, stack) keys whose unknown axis the status bar has explained
        self.view.cropChanged.connect(self._crop_2d_to_widgets)
        self.view.cropEditChanged.connect(self._crop_2d_to_widgets)
        self.view.roiChanged.connect(lambda settled: self._roi_changed(settled))
        self.view.cropChanged.connect(lambda settled: settled and self._fft_feed())
        self.view.clicked.connect(self._ortho_clicked)
        self.view.roiEditChanged.connect(self._roi_to_widgets)
        self.view.stepRequested.connect(self.frames.step)
        self.view.jumpRequested.connect(self.frames.jump)
        self.view.playRequested.connect(self.frames.toggle_play)
        self.view.stepOtherRequested.connect(self.frames.step_other)
        self.view_stack = QtWidgets.QStackedWidget()   # the 2D view, and the 3D view once it is used
        self.view_stack.addWidget(self.view)
        self.viewer_page = QtWidgets.QWidget()
        vl = QtWidgets.QVBoxLayout(self.viewer_page)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(0)
        vl.addWidget(self.view_stack, 1)
        vl.addWidget(self.frames)
        self.overview = OverviewPage()
        self.overview.stackActivated.connect(self._select_stack)
        self.welcome = WelcomePage()
        self.center = QtWidgets.QStackedWidget()
        for page in (self.welcome, self.overview, self.viewer_page):
            self.center.addWidget(page)

        self.display = DisplayPanel()
        self.display.changed.connect(self._display_changed)
        self.display.autoRequested.connect(self._auto_contrast)
        self.composite = CompositePanel()
        self.composite.hide()
        self.composite.toggled.connect(self._composite_toggled)
        self.composite.colorChanged.connect(self._composite_color)
        self.composite.activated.connect(self._select_stack)
        self.composite.autoAll.connect(self._composite_auto_all)
        self.info = InfoPanel()
        self.settings_panel = SettingsPanel()
        self.mosaic_panel = ms.MosaicPanel()
        self.mosaic_panel.changed.connect(self._mosaic_changed)
        self.mosaic_panel.outlinesToggled.connect(lambda _: self._update_outlines())
        self.mosaic_panel.taskStarted.connect(self._track_task)
        self.mosaic_scroll = QtWidgets.QScrollArea()
        self.mosaic_scroll.setWidgetResizable(True)
        self.mosaic_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.mosaic_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.mosaic_scroll.setWidget(self.mosaic_panel)
        self.display.setEnabled(False)
        display_tab = QtWidgets.QWidget()
        dl = QtWidgets.QVBoxLayout(display_tab)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.composite)
        dl.addWidget(self.display, 1)
        dl.addWidget(self._build_binning_2d())
        dl.addWidget(self._build_crop_2d())
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(display_tab, "Display")
        self.measure_tab = self._build_measure_tab()
        self.tabs.addTab(self.measure_tab, "Measure")
        self.tabs.currentChanged.connect(lambda _: self._update_stats_soon())
        self.tabs.addTab(self.info, "Info")
        self.tabs.addTab(self.settings_panel, "Settings")

        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.addWidget(self.tree)
        splitter.addWidget(self.center)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        tree_w = self._tree_width()
        splitter.setSizes([tree_w, 820 - (tree_w - 270), 390])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

        sb = self.statusBar()
        self.pixel_label = ElidedLabel()
        self.zoom_label = QtWidgets.QLabel()
        self.busy = QtWidgets.QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(140)
        self.busy.setFormat("exporting…")
        self.busy.hide()
        sb.addWidget(self.pixel_label, 1)
        sb.addPermanentWidget(self.busy)
        sb.addPermanentWidget(self.zoom_label)
        self.overlay = DropOverlay(self)

    def _tree_width(self) -> int:
        """Default width of the file list: the second line of a 3D tile's label ('124 × 1024 × 1024  ·  15:49:52',
        up to 3-digit planes and 4-digit sides, in the widest digits) two levels deep beside its 40 px thumbnail and
        the scroll bar of the expanded Tiles group, in the list's font.  Labels one level up (the fused mosaics)
        have 20 px more.  Fusion on every platform: the same margins, only the font differs; the macOS system font
        is wider than Segoe UI 9 pt, and these lines were cut at the former fixed 270 px."""
        t = self.tree
        line = t.fontMetrics().horizontalAdvance("000 × 0000 × 0000  ·  00:00:00")
        icon = t.iconSize().width() + 14   # thumbnail + the item's margins (12-13 px in Fusion)
        scroll = t.style().pixelMetric(QtWidgets.QStyle.PM_ScrollBarExtent, None, t)
        return max(270, 2 * t.frameWidth() + 3 * t.indentation() + icon + line + scroll)

    def _build_actions(self) -> None:
        st = self.style()

        def act(text, slot, shortcut=None, icon=None, tip=None):
            a = QtWidgets.QAction(text, self)
            if shortcut:
                a.setShortcut(QtGui.QKeySequence(shortcut))
            if icon is not None:
                a.setIcon(st.standardIcon(icon))
            if tip:
                a.setToolTip(tip)
                a.setStatusTip(tip)
            a.triggered.connect(slot)
            return a

        S = QtWidgets.QStyle
        self.a_open = act("&Open…", self.open_dialog, QtGui.QKeySequence.Open, S.SP_DialogOpenButton,
                          "Open .msr, TIFF or other microscopy files (or drop them onto the window)")
        self.a_close = act("&Close file", self.close_current_file, "Ctrl+W", S.SP_DialogCloseButton)
        self.a_export = act("Export all stacks as &OME-TIFF…", lambda: self.export_file(False), "Ctrl+E",
                            S.SP_DialogSaveButton, "Export every stack of the file (OME-TIFF + metadata.json)")
        self.a_export_ij = act("Export all stacks as &ImageJ TIFF…", lambda: self.export_file(True))
        self.a_save_stack = act("&Save current stack as…", self.save_stack, QtGui.QKeySequence.Save,
                                tip="Save the displayed stack as OME-TIFF or ImageJ TIFF")
        self.a_save_png = act("Save view as &PNG…", self.save_png, "Ctrl+Shift+S",
                              tip="Current frame with LUT (and scale bar) at full resolution")
        self.a_copy = act("&Copy view", self.copy_view, QtGui.QKeySequence.Copy,
                          tip="The 2D frame as Save PNG writes it (or the 3D view) to the clipboard (Ctrl+C)")
        # Ctrl+C copies the view from anywhere in the window, except where a list or table has the focus: there it
        # copies the list's own selection (PSF results, statistics, channel tables), as it did before
        self._copy_keys = _ItemViewCopyKeys(self.tree)
        QtWidgets.QApplication.instance().installEventFilter(self._copy_keys)
        self.a_stamp = act("Time / z &stamp on PNG and Copy", self._toggle_stamp,
                           tip="Write the frame's time (t = … s) or z position on saved and copied 2D images, as "
                               "the video does")
        self.a_stamp.setCheckable(True)
        self.a_stamp.setChecked(self.qsettings.value("png_stamp", True) in (True, "true", "1", 1))
        self.a_export_ts = act("Export frame &times as text…", self.export_timestamps, "Ctrl+T",
                               tip="Acquisition time of every frame of the current stack, one value (s) per line")
        self.a_video = act("Export &video (MP4)…", self.export_video, "Ctrl+Shift+V",
                           tip="Timelapse or z sweep as MP4: real acquisition timing (× speed) or a fixed frame rate")
        self.a_quit = act("&Quit", self.close, QtGui.QKeySequence.Quit)
        self.a_fit = act("&Fit to window", self._fit, "F", tip="Fit (F, or double-click the image)")
        self.a_1to1 = act("&Actual pixels", self.view.zoom_1to1, "1", tip="100 %: one image pixel per screen pixel (1)")
        self.a_scalebar = act("Scale &bar", self._toggle_scalebar, "B", tip="Show scale bar (B)")
        self.a_scalebar.setCheckable(True)
        self.a_scalebar.setChecked(True)
        self.a_composite = QtWidgets.QAction(_composite_icon(), "&Composite", self)
        self.a_composite.setCheckable(True)
        self.a_composite.setShortcut(QtGui.QKeySequence("C"))
        self._composite_tip = ("Merge the channels of the file that have the same size, each with its own colour "
                               "and levels (C), in 2D and 3D.\nThe arrow ▾ chooses the channels.")
        self.a_composite.setToolTip(self._composite_tip)
        self.a_composite.setStatusTip("Merge the channels of the file that have the same size (C), in 2D and 3D; "
                                      "the arrow chooses the channels")
        self.a_composite.toggled.connect(self._toggle_composite)
        # which channels are merged: the arrow of the Composite button, View ▸ Composite channels, the 3D tab
        self.comp_menu = QtWidgets.QMenu("Composite c&hannels", self)
        self.comp_menu.setToolTipsVisible(True)
        self.comp_menu.aboutToShow.connect(self._fill_composite_menu)
        self.a_volume = QtWidgets.QAction(_volume_icon(), "&3D view", self)
        self.a_volume.setCheckable(True)
        self.a_volume.setShortcut(QtGui.QKeySequence("3"))
        self.a_volume.setToolTip("Show z-stacks and 3D mosaics as a volume: drag rotates, Shift+drag moves, "
                                 "wheel zooms (3)")
        self.a_volume.setStatusTip(self.a_volume.toolTip())
        self._volume_tip = self.a_volume.toolTip()   # _update_actions adds why a stack has no 3D view
        self.a_volume.toggled.connect(self.toggle_volume)
        self.a_animation = act("3D &animation…", self.open_animation,
                               tip="Animate the 3D view with a script in 3Dscript's language; preview it and render "
                                   "it as MP4, PNG images or TIFF")
        self.a_crop2d = act("C&rop rectangle", self._toggle_crop_2d,
                            tip="Show only a rectangle of the 2D image (move, resize and tilt it); exports write "
                                "only the rectangle")
        self.a_crop2d.setCheckable(True)
        self.a_roi = act("&Measure rectangle", lambda on: self.roi_on.setChecked(on), "M",
                         tip="A rectangle for statistics (Measure tab): mean, SD, min, max, sum, area, saturated "
                             "pixels; it does not cut the view or exports (M)")
        self.a_roi.setCheckable(True)
        self.a_ortho = act("&Orthogonal views", self.toggle_ortho, "O",
                           tip="XZ and YZ slices next to the image at the crosshair (a click in the image moves it); "
                               "XT / YT for a timelapse without Z (O)")
        self.a_ortho.setCheckable(True)
        self.a_fft = act("&FFT (power spectrum)", self.toggle_fft, "Ctrl+Shift+F",
                         tip="Power spectrum of the 2D frame (or the crop rectangle) in a window of its own that "
                             "follows the frame: spatial frequency, period and angle under the cursor")
        self.a_fft.setCheckable(True)
        self.a_trace = act("&Intensity over T / Z…", lambda: self.open_trace(None), "Ctrl+Shift+I",
                           tip="Mean of the measure rectangle (or the frame) in every T frame (or Z plane): a plot "
                               "with ΔF/F0 and CSV, in a window of its own")
        self.a_turntable = act("&360° video of the 3D view…", self.open_turntable,
                               tip="One full turn of the 3D view as it is now, as an MP4 video, PNG images or a TIFF")
        # binning of the 2D view: View ▸ Binning, and the Binning group of the Display tab
        self.bin_menu = QtWidgets.QMenu("&Binning", self)
        self.bin_menu.setToolTipsVisible(True)
        group = QtWidgets.QActionGroup(self)
        self.bin_actions = []
        for f in (1, 2, 3, 4, 8, 16):
            a = QtWidgets.QAction("Off" if f == 1 else f"{f} × {f}", self, checkable=True)
            a.setData(f)
            a.setActionGroup(group)
            a.triggered.connect(lambda _=False, f=f: self.bin_spin.setValue(f))
            self.bin_menu.addAction(a)
            self.bin_actions.append(a)
        self.bin_menu.addSeparator()
        self.a_bin_coarser = act("&Coarser binning", lambda: self._step_bin(1), "Ctrl+B",
                                 tip="One more pixel per bin side (Ctrl+B)")
        self.a_bin_finer = act("&Finer binning", lambda: self._step_bin(-1), "Ctrl+Shift+B",
                               tip="One pixel less per bin side (Ctrl+Shift+B)")
        self.bin_menu.addAction(self.a_bin_coarser)
        self.bin_menu.addAction(self.a_bin_finer)
        self.bin_menu.addSeparator()
        group = QtWidgets.QActionGroup(self)
        self.bin_mode_actions = []
        for mode in mp.BIN_MODES:
            a = QtWidgets.QAction(mp.BIN_NAMES[mode], self, checkable=True)
            a.setData(mode)
            a.setActionGroup(group)
            a.triggered.connect(lambda _=False, m=mode: self.bin_mode_box.setCurrentIndex(
                self.bin_mode_box.findData(m)))
            self.bin_menu.addAction(a)
            self.bin_mode_actions.append(a)
        self._sync_bin_menu()
        self.a_play = act("&Play / pause", self.frames.toggle_play, "P")
        self.a_prev = act("Previous frame", lambda: self.frames.step(-1), ",")
        self.a_next = act("Next frame", lambda: self.frames.step(1), ".")
        self.a_about = act("&About", self.about)
        self.a_notices = act("&Licenses and third-party notices…", self.show_notices,
                             tip="The viewer's code is under the MIT license; the ready-to-run app bundles PyQt5 "
                                 "(GNU GPL v3) and ffmpeg (GNU GPL), so the app as a whole is under the GNU GPL v3. "
                                 "Licenses and sources of 3Dscript and the bundled software")
        self.a_psf = QtWidgets.QAction("&PSF analysis", self)
        self.a_psf.setCheckable(True)
        self.a_psf.setShortcut(QtGui.QKeySequence("Ctrl+Shift+P"))
        self.a_psf.setToolTip("Measure bead widths (FWHM, 1/e): click a bead, lateral x/y and axial z profiles")
        self.a_psf.toggled.connect(self.toggle_psf)
        self.a_linescan = act("&Line scan / correlation…", self.open_linescan, "Ctrl+Shift+L",
                              tip="Profiles of several stacks along a line, alignment and correlation (own window)")
        self.a_calibrate = act("&Calibration…", self.edit_calibration,
                               tip="Pixel size, z step and frame interval: what a TIFF or another file lacks, "
                                   "or an override of wrong values recorded in an .msr")
        self.a_mosaic_tiff = act("Save TIFF…", self.save_stack,
                                 tip="The fused mosaic as shown (layout and blending) as OME-TIFF or ImageJ TIFF")
        self.a_mosaic_video = act("Video…", self.export_video,
                                  tip="Z sweep (or timelapse) of the fused mosaic as MP4")
        self.a_mosaic_png = act("PNG…", self._save_2d_png,   # the plane also while the 3D view is shown
                                tip="The current plane of the fused mosaic, as shown (PNG)")
        self.mosaic_panel.add_output_actions([self.a_mosaic_tiff, self.a_mosaic_video, self.a_mosaic_png])

        mb = self.menuBar()
        m = mb.addMenu("&File")
        for a in (self.a_open, None, self.a_export, self.a_export_ij, self.a_save_stack, self.a_save_png,
                  self.a_copy, self.a_stamp, self.a_video, self.a_export_ts, None, self.a_close, self.a_quit):
            m.addSeparator() if a is None else m.addAction(a)
        m = mb.addMenu("&View")
        for a in (self.a_fit, self.a_1to1, self.a_scalebar, self.a_crop2d, self.a_roi, self.a_ortho,
                  self.bin_menu.menuAction(),
                  self.a_composite, self.comp_menu.menuAction(),
                  self.a_volume, self.a_animation, self.a_turntable, None, self.a_play, self.a_prev, self.a_next):
            m.addSeparator() if a is None else m.addAction(a)
        self.view_menu = m
        self.tools_menu = mb.addMenu("&Tools")
        self.tools_menu.addAction(self.a_psf)
        self.tools_menu.addAction(self.a_linescan)
        self.tools_menu.addAction(self.a_trace)
        self.tools_menu.addAction(self.a_fft)
        self.tools_menu.addSeparator()
        self.tools_menu.addAction(self.a_calibrate)
        m = mb.addMenu("&Help")
        m.addAction(self.a_about)
        m.addAction(self.a_notices)

        tb = self.addToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.a_save_stack.setIconText("Save TIFF…")   # short in the toolbar; the menu keeps the full text
        for a in (self.a_open, self.a_save_stack, self.a_export, self.a_video, None, self.a_fit, self.a_1to1,
                  self.a_scalebar,
                  self.a_composite, self.a_volume, None, self.a_psf, self.a_linescan):
            tb.addSeparator() if a is None else tb.addAction(a)
        comp_button = tb.widgetForAction(self.a_composite)   # click: Composite on / off; arrow: its channels
        if isinstance(comp_button, QtWidgets.QToolButton):
            comp_button.setMenu(self.comp_menu)
            comp_button.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
        self.toolbar = tb

    # -- file handling -------------------------------------------------------------

    def open_dialog(self) -> None:
        start = self.qsettings.value("last_dir", os.path.expanduser("~"))
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Open ImSpector, TIFF or other microscopy files", start, FILE_FILTER)
        if paths:
            self.open_paths(paths)

    def open_paths(self, paths) -> None:
        files = []
        for p in paths:
            if os.path.isdir(mr._fs_path(p)):
                found = sorted(os.path.join(p, f) for f in os.listdir(mr._fs_path(p)) if _openable(f))
                if len(found) > 40 and QtWidgets.QMessageBox.question(
                        self, APP_NAME, f"{len(found)} image files in\n{p}\n\nOpen all of them?") \
                        != QtWidgets.QMessageBox.Yes:
                    continue
                files += found
            elif os.path.isfile(mr._fs_path(p)):
                files.append(p)
        errors, last, notices = [], None, []
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for f in files:
                key = os.path.normcase(os.path.abspath(f))
                if key in self.files:
                    last = self.file_items[key]
                    continue
                try:
                    msr = _open_file(f)
                    if not msr.stacks:
                        msr.close()
                        raise mr.MSRFormatError("no image data found")
                except Exception as exc:
                    errors.append(f"{os.path.basename(f)}:\n    {exc}")
                    continue
                self.files[key] = msr
                self.mosaics[key] = _add_mosaics(msr)
                last = self._add_file_item(key, msr)
                if self.mosaics[key]:
                    notices.append(_mosaic_notice(os.path.basename(f), self.mosaics[key]))
                elif any(w.startswith("measurement mode") for w in msr.warnings):
                    notices.append(f"{os.path.basename(f)}: recorded as a mosaic, but its tiles were not recognised "
                                   f"(see the file's warnings)")
                self.qsettings.setValue("last_dir", os.path.dirname(os.path.abspath(f)))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if last is not None:
            key = last.data(0, Qt.UserRole)[1]
            stacks = self.files[key].stacks
            first = next((i for i, s in enumerate(stacks) if isinstance(s, mm.MosaicStack)), 0)  # a mosaic first
            self.tree.setCurrentItem(self.stack_items[key].get(first) or last)
            self._focus_view()
        if notices:   # after the selection: showing the stack may write its own status line
            self._open_notice = "   ".join(notices)
            self.statusBar().showMessage(self._open_notice, 20000)
        elif files and self.statusBar().currentMessage() == getattr(self, "_open_notice", None):
            self.statusBar().clearMessage()   # the notice of the file opened before
        if errors:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Could not open:\n\n" + "\n\n".join(errors))
        self._update_actions()

    def _add_file_item(self, key: str, msr: mr.MSRFile) -> QtWidgets.QTreeWidgetItem:
        top = QtWidgets.QTreeWidgetItem([os.path.basename(msr.path)])
        font = QtGui.QFont(self.tree.font())
        font.setBold(True)
        top.setFont(0, font)
        top.setData(0, Qt.UserRole, ("file", key))
        warn = f"\n\n{len(msr.warnings)} warning(s):\n" + "\n".join(msr.warnings) if msr.warnings else ""
        top.setToolTip(0, msr.path + warn)
        if msr.warnings:
            top.setIcon(0, self.style().standardIcon(QtWidgets.QStyle.SP_MessageBoxWarning))
        self.thumbs[key] = {}
        items = self.stack_items[key] = {}
        for pos, s in enumerate(msr.stacks):
            try:
                thumb = _thumbnail(s)
            except Exception:
                thumb = QtGui.QPixmap(200, 200)
                thumb.fill(QtGui.QColor(60, 30, 30))
            self.thumbs[key][pos] = thumb
            child = QtWidgets.QTreeWidgetItem([f"{_stack_label(pos, s)}\n{_shape_text(s)}"
                                               + (f"  ·  {s.time}" if s.time else "")])
            child.setIcon(0, QtGui.QIcon(thumb))
            child.setData(0, Qt.UserRole, ("stack", key, pos))
            child.setToolTip(0, _stack_tooltip(s))
            items[pos] = child
        # the mosaics first; their tiles in a group of their own (collapsed), not as a long list of single stacks,
        # tile by tile with the channels of a tile together
        mosaics = self.mosaics.get(key, [])
        tiles = _tile_order(mosaics)
        tile_set = set(tiles)
        group = None
        for pos in sorted(items, key=lambda p: (not isinstance(msr.stacks[p], mm.MosaicStack), p)):
            if pos not in tile_set:
                top.addChild(items[pos])
            elif group is None:
                group = QtWidgets.QTreeWidgetItem([_tiles_label(mosaics)])
                group.setData(0, Qt.UserRole, ("tiles", key))
                group.setToolTip(0, "The single tiles of the mosaics above, as recorded: tile by tile (x column, "
                                    "y row), the channels of a tile together")
                top.addChild(group)
                for p in tiles:
                    group.addChild(items[p])
        self.tree.addTopLevelItem(top)
        top.setExpanded(True)
        self.file_items[key] = top
        return top

    def _current_file_key(self) -> str | None:
        it = self.tree.currentItem()
        if it is None:
            return None
        return it.data(0, Qt.UserRole)[1]

    def _exporting(self) -> bool:
        """An export (not just a registration) is running."""
        reg = self.mosaic_panel.thread
        return any(t is not reg for t in self.tasks)

    def _stop_registration(self) -> None:
        """Cancel a running registration and wait for it (it stops after the current overlap)."""
        thread = self.mosaic_panel.thread
        if thread is not None and thread.isRunning():
            thread.cancel()
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                thread.wait(30000)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QApplication.processEvents()

    def close_current_file(self) -> None:
        key = self._current_file_key()
        if key is None:
            return
        if self._exporting():
            QtWidgets.QMessageBox.information(self, APP_NAME, "Please wait until the export has finished.")
            return
        self._stop_registration()
        self._release_volume_of(key)  # before the file closes: loaders read from it
        self._release_tools(key)
        if self.cur_key and self.cur_key[0] == key:
            self.frames.stop()
            self.frames.configure(self.files[key].stacks[0], "", ())
            self.arr, self.frame, self.cur_key = None, None, None
            if self.psf is not None:
                self.psf.clear()
            self.view.clear()
            self.composite.hide()
        if self.mosaic_panel.mosaic is not None and self.mosaic_panel.mosaic in self.mosaics.get(key, []):
            self._show_mosaic_tab(None)
            self.mosaic_panel.set_mosaic(None)
        self.mosaics.pop(key, None)
        self._update_outlines()
        item = self.file_items[key]
        # the file's own row current first: removing it then moves the selection to the next file (Qt sends no
        # signal when a stack or the Tiles group of the file is current, and the closed file would stay on screen)
        self.tree.setCurrentItem(item)
        del self.file_items[key]
        self.stack_items.pop(key, None)
        self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
        self.thumbs.pop(key, None)
        for d in (self.states, self._comp_arrays, self._comp_mappers):
            for k in [k for k in d if k[0] == key]:
                del d[k]
        for ck in [ck for ck in self._proj_cache if ck[0][0] == key]:   # its processed frames (projections, bins)
            del self._proj_cache[ck]
        # line scans of stacks of other formats read their planes through the file, which closes now (.msr and TIFF
        # stacks are memory-mapped or loaded and stay usable, as before)
        stacks = [t for t in self.files[key].stacks if isinstance(t, mf.FormatStack)]
        for w in list(self.linescan_windows):
            try:
                if any(ch["stack"] is t for ch in w.channels for t in stacks):
                    w.close()
            except RuntimeError:   # a window being closed
                pass
        self.files.pop(key).close()
        if not self.files:
            self.center.setCurrentWidget(self.welcome)
            self.info.clear()
            self.settings_panel.set_sources([], {})
            self.setWindowTitle(APP_NAME)
        self._update_bin_info()
        self._update_actions()

    def _release_tools(self, key: str | None = None) -> None:
        """Before file *key* closes (None: every file, the main window closes): the intensity plot, the FFT window
        and the orthogonal views stop reading it and drop what they hold of it."""
        current = key is None or (self.cur_key is not None and self.cur_key[0] == key)
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            # every worker stops and is waited for (an older job may still read the file closing, even when the
            # current stack is of another file); each stops within one plane read
            if self.trace_window is not None:
                self.trace_window.cancel()          # also a request waiting for the running one
                msr_roi.wait_trace_threads()        # the window keeps its last curves
                self._trace_key = None
            if self.fft_window is not None:
                self.fft_window.stop()
            if self.ortho is not None:
                self.ortho.shutdown()
                self._ortho_key = None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if current:
            if self.fft_window is not None:
                self.fft_window.set_frame(None, (None, None), "µm", "")
            if self.ortho is not None:
                self.ortho.clear()
                self.view.set_crosshair(None)
        else:   # the current stack's tools carry on
            QtCore.QTimer.singleShot(0, self._restart_tools)

    def _restart_tools(self) -> None:
        """After another file closed: the intensity plot, the FFT and the orthogonal views of the current stack
        compute again (their jobs were stopped while the file closed)."""
        self._request_trace()
        if self.fft_window is not None:
            self.fft_window.refresh()
        self._request_ortho(force=True)

    # -- selection ---------------------------------------------------------------

    def _select_stack(self, pos: int) -> None:
        key = self._current_file_key()
        item = self.stack_items.get(key, {}).get(pos)
        if item is not None:
            self.tree.setCurrentItem(item)
            self._focus_view()

    def _on_tree_current(self, cur, prev) -> None:
        if cur is None:
            self.center.setCurrentWidget(self.welcome)
        else:
            data = cur.data(0, Qt.UserRole)
            if data[0] in ("file", "tiles"):
                self._show_file(data[1], tiles=data[0] == "tiles")
            else:
                self._show_stack(data[1], data[2])
        self._update_actions()

    def _show_file(self, key: str, tiles: bool = False) -> None:
        """The file's overview, in the order of the tree (mosaics first); *tiles*: only the tiles of its mosaics."""
        msr = self.files[key]
        self.frames.stop()
        mosaics = self.mosaics.get(key, [])
        if tiles and mosaics:
            order = _tile_order(mosaics)
            self.overview.show_file(msr, self.thumbs[key], order, f"{len(order)} tiles of the {_grids(mosaics)} "
                                    f"mosaic{'s' if len(mosaics) > 1 else ''}")
        else:   # as the tree: the mosaics, the other stacks, then the tiles tile by tile
            tiles = _tile_order(mosaics)
            order = ([p for p, t in enumerate(msr.stacks) if isinstance(t, mm.MosaicStack)]
                     + [p for p, t in enumerate(msr.stacks) if not isinstance(t, mm.MosaicStack) and p not in tiles]
                     + tiles)
            self.overview.show_file(msr, self.thumbs[key], order)
        self.center.setCurrentWidget(self.overview)
        self.info.show_sections(self._file_sections(msr))
        self.settings_panel.set_sources(self._setting_sources(msr, None), msr.labels)
        self.display.setEnabled(False)
        self.composite.hide()
        self._show_mosaic_tab(None)
        self._leave_volume(release=True)
        self.pixel_label.setText("")
        self.setWindowTitle(f"{os.path.basename(msr.path)} — {APP_NAME}")

    def _show_stack(self, key: str, pos: int) -> None:
        msr = self.files[key]
        s = msr.stacks[pos]
        if self.cur_key != (key, pos):
            prev = self.files[self.cur_key[0]].stacks[self.cur_key[1]] \
                if self.cur_key and self.cur_key[0] in self.files else None
            same = prev is not None and prev.axes == s.axes and prev.shape == s.shape  # another channel
            index = self.frames.index()
            self.frames.stop()
            self.arr = s.asarray()
            self.cur_key = (key, pos)
            self.frames.configure(s, s.axes[:-2], self.arr.shape[:-2])
            if same:
                self.frames.set_index(index)
            self._sync_z_row()
            st = self._member_state(self.cur_key)   # after the rows: their projections set the levels' gain
            self.view.pixel_size = s.pixel_size[0]
            self.view.unit = s.units[0] if s.units and s.units[0] else "µm"
            self.display.set_state(st, self._frame_integer())
            self._render_frame(reset=not same, new_stack=True)
            self._update_bin_info()
            self._request_trace()
            why = unknown_axis_text(s)
            if why and (key, pos) not in self._q_told:
                # why there is a Q slider (and no 3D view), and where to change that: once per stack, as the
                # message hides the pixel readout meanwhile (the slider's link and tooltips stay)
                self._q_told.add((key, pos))
                self.statusBar().showMessage(why, 10000)
            elif not why and self.statusBar().currentMessage().startswith("The file does not say what"):
                self.statusBar().clearMessage()
        self.center.setCurrentWidget(self.viewer_page)
        self.display.setEnabled(True)
        self._update_composite_panel()
        self._show_mosaic_tab(s.mosaic if isinstance(s, mm.MosaicStack) else None, key)
        self._update_outlines()
        self.info.show_sections(self._stack_sections(msr, s, pos))
        self.settings_panel.set_sources(self._setting_sources(msr, s), msr.labels)
        ident = f"{_stack_label(pos, s)} · {s.channel_id}" if s.channel_id else _stack_label(pos, s)
        self.setWindowTitle(f"{ident} — {os.path.basename(msr.path)} — {APP_NAME}")
        self._update_volume()
        # back from the overview to the same stack (nothing rendered): the tools that follow the frame again
        self._update_bin_info()
        self._processing_changed()
        self._fft_feed()

    # -- rendering ------------------------------------------------------------------

    def _index_changed(self) -> None:
        """A frame slider moved: the 2D frame, and the 3D volume when another T (or other non-Z) index is shown."""
        self._render_frame()
        if self._volume_shown():
            self._update_volume()
        self._request_trace()

    def _display_changed(self) -> None:
        """LUT or levels of the current stack edited in the Display tab."""
        self._render_frame(histogram=False)
        if self.ortho is not None and self.a_ortho.isChecked():
            self.ortho.rerender()
        self._sync_volume_looks()
        self._sync_volume_levels()

    def _render_frame(self, reset: bool = False, histogram: bool = True, new_stack: bool | None = None) -> None:
        if self.arr is None or self.cur_key is None:
            return
        idx = self.frames.index()
        self.frame = self._frame_of(self.cur_key, self.arr, idx)
        st = self._member_state(self.cur_key)
        if self._auto_if_needed(st, self.frame):
            self.display.set_state(st, self._frame_integer())
        members = self._composite_members()
        if members:
            img = rgb_to_qimage(self._composite_rgb(members, idx))
            self.composite.set_levels(self.cur_key[1], st.lo, st.hi)
        else:
            img = numpy_to_qimage(self.mapper.map(self.frame, st.lo, st.hi, st.gamma), COLOR_TABLES[st.lut])
        h, w = self.arr.shape[-2:]
        # a binned frame is shown scaled up by its bin factor: the scene stays in pixels of the stack, so the crop
        # rectangle, the measure rectangle, tile outlines, PSF marks, the scale bar and the zoom stay as they are
        self.view.set_pixmap(QtGui.QPixmap.fromImage(img), reset, scale=self._bin_factor(), size=(w, h))
        self._update_zoom_label()
        if self.view.image_size() != self._crop2d_size:
            self._crop_2d_new_image()
        if self.view.image_size() != self._roi_size:
            self._roi_new_image()
        self._psf_feed(new_stack=reset if new_stack is None else new_stack)
        self._update_stats_soon()
        self._fft_feed()
        self._ortho_frame_rendered()
        if histogram:
            if self.frames.playing and self._hist_skip > 0:
                self._hist_skip -= 1
            else:
                self._hist_skip = 5
                counts = _histogram(self.frame, st.x0, st.x1)
                if counts is None:
                    m = float(self.frame.max())
                    st.x1 = float(2 ** int(math.ceil(math.log2(m + 1))) - 1) if m >= 0 else m
                    counts = _histogram(self.frame, st.x0, st.x1)
                    self._sync_volume_axes()
                self.display.set_histogram(counts, st.x0, st.x1)

    def _z_index(self, key: tuple | None = None) -> int | None:
        """Position of Z among the leading axes of stack *key* (default: the current one), None without Z."""
        key = key or self.cur_key
        if key is None or key[0] not in self.files:
            return None
        axes = self.files[key[0]].stacks[key[1]].axes[:-2]
        return axes.index("Z") if "Z" in axes else None

    def _projection(self) -> str:
        """The Z projection of the 2D view ("" = one plane)."""
        return self.frames.projection_mode()

    def _spec(self, key: tuple | None = None, raw: bool = False) -> mp.FrameSpec:
        """How the 2D frame of stack *key* (default: the current one) is made: the projections chosen on the Z and
        T rows (Z innermost: a running mean over T of Z projections), then the binning; *raw*: without binning.
        While the 3D view is shown the hidden 2D view shows the plane as stored (it is drawn again on leaving 3D)."""
        key = key or self.cur_key
        if key is None or key[0] not in self.files or self._volume_shown():
            return mp.FrameSpec()
        s = self.files[key[0]].stacks[key[1]]
        axes, shape = s.axes[:-2], tuple(s.shape[:-2])
        projs = []
        for letter in ("Z", "T"):
            mode, window = self.frames.projection_of(letter)
            if mode and letter in axes and shape[axes.index(letter)] > 1:
                projs.append(mp.Projection(axes.index(letter), mode, window))
        return mp.FrameSpec(tuple(projs), 1 if raw else self._bin, self._bin_mode)

    def _bin_factor(self, key: tuple | None = None) -> int:
        """The bin factor of the 2D frame of stack *key* (default: the current one): 1 when binning is off, never
        more than the image's smaller side."""
        key = key or self.cur_key
        if key is None or key[0] not in self.files:
            return 1
        h, w = self.files[key[0]].stacks[key[1]].shape[-2:]
        return mp.effective_bin(self._spec(key).bin, h, w)

    def _frame_integer(self, key: tuple | None = None) -> bool:
        """The 2D frame of stack *key* has integer values (not a mean, SD or mean bin)."""
        key = key or self.cur_key
        if key is None or key[0] not in self.files:
            return True
        return bool(np.issubdtype(self._spec(key).output_dtype(self._member_array(key).dtype), np.integer))

    def _projected(self, key: tuple, arr, idx: tuple) -> bool:
        """The 2D frame of stack *key* is not the plane as stored (a projection, a running mean or binned)."""
        return not self._spec(key).plain

    def _frame_of(self, key: tuple, arr, idx: tuple, raw: bool = False) -> np.ndarray:
        """The 2D frame of stack *key* at *idx*: that plane, or its projections over Z / T, binned (cached:
        playback over T and the composite's channels compute each one once; a running mean reuses the projections
        of the frames it shares with the last one).  *raw*: without binning (the PSF analysis, statistics)."""
        spec = self._spec(key, raw)
        if spec.plain:
            return np.asarray(arr[idx] if idx else arr)
        slow = any(p.window <= 0 or p.window > 8 for p in spec.projections)

        def inner(k: tuple, compute):
            return self._cached_frame(key, arr, k, compute)

        return self._cached_frame(key, arr, (mp.neutral_index(idx, spec), spec),
                                  lambda: mp.make_frame(arr, idx, spec, cache=inner), slow)

    def _cached_frame(self, key: tuple, arr, sub: tuple, compute, slow: bool = False) -> np.ndarray:
        """A processed frame of stack *key* from the cache, or compute() kept there.  *sub*: (index with the axes
        projected over all planes neutral, spec or inner projections)."""
        ck = (key, id(arr), arr.shape) + sub
        hit = self._proj_cache.pop(ck, None)
        if hit is not None and hit[0]() is arr:   # the same array (an id can be reused by a new mosaic plan)
            self._proj_cache[ck] = hit             # most recently used
            return hit[1]
        if slow:
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            frame = compute()
        finally:
            if slow:
                QtWidgets.QApplication.restoreOverrideCursor()
        try:
            ref = weakref.ref(arr)
        except TypeError:   # an array type without weak references: not cached
            return frame
        # least recently used out first, but never a frame of the same index and processing (the other channels of
        # the composite being drawn): those stay even beyond the cap, or each channel would push out the next one
        total = sum(f.nbytes for _, f in self._proj_cache.values())
        for old in list(self._proj_cache):
            if len(self._proj_cache) < PROJECTION_CACHE and total + frame.nbytes <= PROJECTION_CACHE_BYTES:
                break
            if old[3:] != sub:
                total -= self._proj_cache.pop(old)[1].nbytes
        self._proj_cache[ck] = (ref, frame)
        return frame

    def _projection_changed(self) -> None:
        """A projection or its window changed on the Z or T row."""
        self._sync_z_row()
        self._sync_display_state()    # gains and level kinds (values / SD) follow in _member_state
        self._render_frame()
        self._update_actions()
        self._processing_changed()

    def _sync_z_row(self) -> None:
        """The Z and T sliders are off while a projection over all their planes is shown, and Z also while the 3D
        view shows every plane (where no projection applies; the T slider picks the 3D view's time point)."""
        volume = self._volume_shown()
        for letter in ("Z", "T"):
            combo, win = self.frames.projection_widgets(letter)
            combo.setEnabled(not volume)
            win.setEnabled(not volume and bool(combo.currentData()))
            mode, window = self.frames.projection_of(letter)
            every = bool(mode) and window == 0
            name = mp.PROJECTION_NAMES.get(mode, "").lower()
            if letter == "Z":
                self.frames.set_axis_enabled("Z", not volume and not every,
                                             None if volume else f"The {name} projection uses every Z plane")
            else:
                self.frames.set_axis_enabled("T", volume or not every, f"The {name} projection uses every frame")
        self.frames._update_info()

    def _sync_display_state(self) -> None:
        """The Display tab after the levels' gain may have changed (sum binning or projection on or off)."""
        if self.cur_key is None or self.cur_key[0] not in self.files or self.arr is None:
            return
        self.display.set_state(self._member_state(self.cur_key), self._frame_integer())
        self._update_composite_panel()

    def _processing_changed(self) -> None:
        """Projections or binning changed: the tools that show the 2D frame follow (FFT, orthogonal views,
        statistics)."""
        self._update_zoom_label()
        self._update_stats_soon()
        self._request_trace()
        self._request_ortho()

    def _update_zoom_label(self) -> None:
        """Zoom, and what the 2D frame is when it is not the plane as stored (e.g. "max Z · bin 2 × 2")."""
        text = f"{self.view.zoom() * 100:.0f} %"
        if self.cur_key is not None and self.cur_key[0] in self.files and self.arr is not None:
            s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
            spec = self._spec()
            if self._bin_factor() != spec.bin:
                spec = mp.FrameSpec(spec.projections, self._bin_factor(), spec.bin_mode)
            desc = mp.describe(spec, s.axes[:-2], tuple(s.shape[:-2]), self.frames.index())
            if desc:
                text = f"{desc}  ·  {text}"
        self.zoom_label.setText(text)

    # -- 2D binning ------------------------------------------------------------------------

    def _build_binning_2d(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Binning")
        lay = QtWidgets.QHBoxLayout(box)
        self.bin_spin = _BinSpin()
        self.bin_spin.setToolTip("Bin f × f pixels of the 2D view into one (off, 2 × 2 … 16 × 16): less noise and a "
                                 "smaller image, live while playing.\nCtrl+B coarser, Ctrl+Shift+B finer. The same "
                                 "for every channel; rows and columns that do not fill a bin are left out.\n"
                                 "The view, Save PNG, Copy and the video show the binned frame; Save TIFF writes the "
                                 "stack as recorded;\nthe PSF analysis and the measure rectangle measure the stack's "
                                 "own pixels.")
        self.bin_mode_box = QtWidgets.QComboBox()
        for mode in mp.BIN_MODES:
            self.bin_mode_box.addItem(mp.BIN_NAMES[mode], mode)
        self.bin_mode_box.setItemData(0, "The mean of the f × f pixels: values as in the stack, less noise",
                                      Qt.ToolTipRole)
        self.bin_mode_box.setItemData(1, "Their sum: counts add up (photon counting); Min / Max and the histogram "
                                         "scale with it, so the image keeps its brightness", Qt.ToolTipRole)
        self.bin_mode_box.setItemData(2, "The brightest of them: small bright structures stay", Qt.ToolTipRole)
        self.bin_mode_box.setToolTip("How the f × f pixels of a bin are combined (mean, sum or maximum)")
        self.bin_info = ElidedLabel()
        self.bin_info.setStyleSheet("color: #9a9a9a;")
        self.bin_spin.valueChanged.connect(self._binning_changed)
        self.bin_mode_box.currentIndexChanged.connect(self._binning_changed)
        lay.addWidget(self.bin_spin)
        lay.addWidget(self.bin_mode_box)
        lay.addWidget(self.bin_info, 1)
        return box

    def _binning_changed(self, *_) -> None:
        self._bin = int(self.bin_spin.value())
        self._bin_mode = self.bin_mode_box.currentData() or "mean"
        self._sync_bin_menu()
        if self.cur_key is not None and self.arr is not None and self.center.currentWidget() is self.viewer_page:
            self._sync_display_state()
            self._render_frame()
        self._update_bin_info()
        self._update_actions()
        self._processing_changed()

    def _step_bin(self, delta: int) -> None:
        if self.bin_spin.isEnabled():
            self.bin_spin.setValue(min(max(self.bin_spin.value() + delta, 1), mp.MAX_BIN))

    def _update_bin_info(self) -> None:
        """'→ 512 × 512 px of 0.83 µm': the binned frame's size and pixel size."""
        text = ""
        if (self.cur_key is not None and self.cur_key[0] in self.files and self._bin > 1
                and self.center.currentWidget() is self.viewer_page):
            s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
            h, w = s.shape[-2:]
            f = mp.effective_bin(self._bin, h, w)
            text = f"→ {w // f} × {h // f} px"
            px = s.pixel_size[0]
            if px:
                unit = s.units[0] if s.units and s.units[0] else "µm"
                text += f" of {px * f:.3g} {unit}"
            if f != self._bin:
                text += f" (bin {f}: the image is smaller)"
        self.bin_info.setText(text)
        self.bin_info.setToolTip(text)

    def _sync_bin_menu(self) -> None:
        for a in self.bin_actions:              # only triggered is connected, which setChecked does not emit
            a.setChecked(a.data() == self._bin)
        for a in self.bin_mode_actions:
            a.setChecked(a.data() == self._bin_mode)

    # -- measure rectangle and statistics ------------------------------------------------------------

    def _build_measure_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)
        box = QtWidgets.QGroupBox("Measure rectangle")
        bl = QtWidgets.QVBoxLayout(box)
        top = QtWidgets.QHBoxLayout()
        self.roi_on = QtWidgets.QCheckBox("Measure rectangle")
        self.roi_on.setToolTip("A rectangle (move, resize and tilt it) whose statistics the table shows; without it "
                               "the table shows the whole frame.\nIt does not cut the view or exports (that is the "
                               "Crop rectangle of the Display tab). M switches it on and off.")
        self.roi_on.toggled.connect(self._roi_on)
        self.roi_edit_btn = QtWidgets.QToolButton()
        self.roi_edit_btn.setText("Edit in view")
        self.roi_edit_btn.setCheckable(True)
        self.roi_edit_btn.setStyleSheet(ROI_EDIT_STYLE)
        self.roi_edit_btn.setToolTip("Show the rectangle's handles in the view:\n"
                                     "• square handles: resize · round handle: tilt (Shift: 15° steps)\n"
                                     "• drag inside: move · drag outside: move the image as usual\n"
                                     "Ctrl+Z undoes a change, Esc leaves editing")
        self.roi_edit_btn.toggled.connect(lambda on: (self.view.set_roi_edit(on), self.view.setFocus()))
        top.addWidget(self.roi_on)
        top.addStretch(1)
        top.addWidget(self.roi_edit_btn)
        bl.addLayout(top)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(4)
        self.roi_fields = {}
        specs = (("cx", "Centre x", "px"), ("cy", "y", "px"), ("w", "Width", "px"), ("h", "Height", "px"),
                 ("angle", "Tilt", "°"))
        for n, (key, label, unit) in enumerate(specs):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setDecimals(1)
            sb.setRange(-180.0, 180.0) if key == "angle" else sb.setRange(-1e6, 1e6)
            if key in ("w", "h"):
                sb.setMinimum(1.0)
            sb.setSuffix(f" {unit}")
            sb.setKeyboardTracking(False)
            sb.setSingleStep(5.0 if key == "angle" else 1.0)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            sb.valueChanged.connect(self._roi_fields_edited)
            self.roi_fields[key] = sb
            row, col = (n // 2, (n % 2) * 2) if key != "angle" else (2, 0)
            grid.addWidget(QtWidgets.QLabel(label), row, col)
            grid.addWidget(sb, row, col + 1)
        bl.addLayout(grid)
        brow = QtWidgets.QHBoxLayout()
        self.roi_undo = QtWidgets.QToolButton()
        self.roi_undo.setText("Undo")
        self.roi_undo.setToolTip("Back to the rectangle before the last change (Ctrl+Z in the view)")
        self.roi_undo.clicked.connect(lambda: self.view.undo_roi())
        self.roi_untilt = QtWidgets.QToolButton()
        self.roi_untilt.setText("No tilt")
        self.roi_untilt.setToolTip("Remove the tilt (centre and size stay)")
        self.roi_untilt.clicked.connect(lambda: self.view.roi and self.view.set_roi(self.view.roi.replaced(angle=0.0)))
        self.roi_from_crop = QtWidgets.QToolButton()
        self.roi_from_crop.setText("Like the crop")
        self.roi_from_crop.setToolTip("The measure rectangle where the crop rectangle is")
        self.roi_from_crop.clicked.connect(lambda: self.view.crop and self.view.set_roi(self.view.crop))
        for b in (self.roi_undo, self.roi_untilt, self.roi_from_crop):
            b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            brow.addWidget(b)
        bl.addLayout(brow)
        lay.addWidget(box)

        sbox = QtWidgets.QGroupBox("Statistics")
        sl = QtWidgets.QVBoxLayout(sbox)
        self.stats_table = msr_roi.StatsTable()
        self.stats_table.setToolTip("Statistics of the measure rectangle (or the whole frame) in the frame as shown "
                                    "but in the stack's own pixels:\nprojections and running means as on screen, "
                                    "binning not (the PSF analysis measures those pixels too).\nSD is the sample "
                                    "standard deviation (n − 1), as ImageJ; Saturated counts pixels at the data "
                                    "type's full scale (not for means and sums).\nOne column per channel of the "
                                    "composite.")
        sl.addWidget(self.stats_table, 1)
        self.stats_note = QtWidgets.QLabel()
        self.stats_note.setWordWrap(True)
        self.stats_note.setStyleSheet("color: #9a9a9a;")
        sl.addWidget(self.stats_note)
        row = QtWidgets.QHBoxLayout()
        self.stats_copy = QtWidgets.QPushButton("Copy")
        self.stats_copy.setToolTip("The table as tab-separated text (one line per channel) to the clipboard")
        self.stats_copy.clicked.connect(self._copy_stats)
        self.trace_t = QtWidgets.QPushButton("Plot over T…")
        self.trace_t.setToolTip("Mean of the rectangle (or frame) in every T frame: a plot with ΔF/F0 and CSV "
                                "(Ctrl+Shift+I); the line follows the T slider, a click moves it")
        self.trace_t.clicked.connect(lambda: self.open_trace("T"))
        self.trace_z = QtWidgets.QPushButton("Plot over Z…")
        self.trace_z.setToolTip("Mean of the rectangle (or frame) in every Z plane: e.g. the signal's fall with depth")
        self.trace_z.clicked.connect(lambda: self.open_trace("Z"))
        for b in (self.stats_copy, self.trace_t, self.trace_z):
            row.addWidget(b)
        sl.addLayout(row)
        lay.addWidget(sbox, 1)
        self._stats_rows: list = []
        self._stats_timer = QtCore.QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(60)        # during playback at most ~16 updates per second
        self._stats_timer.timeout.connect(self._update_stats)
        self._roi_to_widgets()
        return tab

    def _default_roi(self) -> CropRect | None:
        """A new measure rectangle: the last one for an image of this size, else a quarter of the image, centred."""
        w, h = self.view.image_size()
        if not w or not h:
            return None
        if self._roi_last is not None and self._roi_size == (w, h):
            return self._roi_last
        return CropRect(w / 2.0, h / 2.0, max(1.0, w / 2.0), max(1.0, h / 2.0), 0.0)

    def _roi_on(self, on: bool) -> None:
        if on:
            self.view.set_roi(self._default_roi())
            self._roi_size = self.view.image_size()
            self.view.set_roi_edit(True)
        else:
            self._roi_last = self.view.roi
            self.view.set_roi(None)
        self._sync_roi_action()

    def _roi_fields_edited(self, *_) -> None:
        if self.view.roi is None:
            return
        v = {k: sb.value() for k, sb in self.roi_fields.items()}
        self.view.set_roi(self.view.roi.replaced(**v))

    def _roi_to_widgets(self, *_) -> None:
        rect = self.view.roi
        shown = rect if rect is not None else self._default_roi()
        with QtCore.QSignalBlocker(self.roi_on), QtCore.QSignalBlocker(self.roi_edit_btn):
            self.roi_on.setChecked(rect is not None)
            self.roi_edit_btn.setChecked(self.view.roi_edit)
        for k, sb in self.roi_fields.items():
            sb.setEnabled(rect is not None)
            if shown is not None:
                with QtCore.QSignalBlocker(sb):
                    sb.setValue(getattr(shown, k))
        self.roi_edit_btn.setEnabled(rect is not None)
        self.roi_undo.setEnabled(bool(self.view.roi_history))
        self.roi_untilt.setEnabled(rect is not None and rect.tilted())
        self.roi_from_crop.setEnabled(self.view.crop is not None)
        self._sync_roi_action()

    def _sync_roi_action(self) -> None:
        a = getattr(self, "a_roi", None)
        if a is not None:
            with QtCore.QSignalBlocker(a):
                a.setChecked(self.view.roi is not None)

    def _roi_changed(self, settled: bool) -> None:
        self._roi_to_widgets()
        self._update_stats_soon()
        if settled:
            self._request_trace()

    def _roi_new_image(self) -> None:
        """Another image size: the measure rectangle starts over (centred quarter)."""
        size = self.view.image_size()
        if self._roi_size == size:
            return
        self._roi_size = size
        self._roi_last = None
        self.view.roi_history.clear()
        if self.view.roi is not None:
            self.view.set_roi(self._default_roi(), record=False)
        self._roi_to_widgets()

    def _stats_wanted(self) -> bool:
        return self.tabs.currentWidget() is self.measure_tab or self.view.roi is not None

    def _update_stats_soon(self) -> None:
        if self._stats_wanted() and not self._stats_timer.isActive():
            self._stats_timer.start()

    def _measured_members(self) -> list[tuple]:
        """The stacks the statistics and the intensity plot measure: the ticked channels of the composite, else the
        current stack."""
        members = [k for k in self._composite_members() if self.comp_on.get(k, True)]
        return members or ([self.cur_key] if self.cur_key is not None else [])

    def _member_name(self, k: tuple) -> str:
        """Short name of a channel for table columns and plot legends: "S2 PMT" (detectors are often all "PMT")."""
        s = self.files[k[0]].stacks[k[1]]
        name = s.channel_id.split(":")[0] or s.source
        return f"S{k[1] + 1} {name}" if name else f"S{k[1] + 1}"

    def _update_stats(self) -> None:
        """The Measure tab's table: statistics of the measure rectangle (or the whole frame) per channel."""
        showing = (self.cur_key is not None and self.arr is not None and self.cur_key[0] in self.files
                   and self.center.currentWidget() is self.viewer_page and not self._volume_shown())
        if not showing:
            self.stats_table.set_stats([])
            self.stats_note.setText("Statistics of the 2D view." if self._volume_shown() else "")
            self._stats_rows = []
            self.view.roi_label = ""
            return
        idx, rect = self.frames.index(), self.view.roi
        rows, members = [], self._measured_members()
        for k in members:
            arr = self._member_array(k)
            s = self.files[k[0]].stacks[k[1]]
            spec = self._spec(k, raw=True)
            # saturation means the data type's full scale: in the plane as stored or a maximum / minimum of planes
            sat = msr_roi.frame_saturation(arr.dtype, spec)
            px, py = s.pixel_size
            area = px * py if px and py else None
            if spec.projections and self._bin_factor(k) > 1 and rect is not None:
                # the unbinned projection is not at hand (the view shows the binned one): project only the box
                st = msr_roi.region_stats_at(arr, idx, rect, spec, sat, area)
            else:
                st = msr_roi.region_stats(self._frame_of(k, arr, idx, raw=True), rect, sat, area)
            rows.append((self._member_name(k), st))
        self._stats_rows = rows
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        unit = s.units[0] if s.units and s.units[0] else "µm"
        integer = bool(np.issubdtype(self._spec(raw=True).output_dtype(self.arr.dtype), np.integer))
        self.stats_table.set_stats(rows, unit, integer)
        where = (f"Rectangle {rect.w:.0f} × {rect.h:.0f} px" + (f", tilted {rect.angle:.1f}°" if rect.tilted() else "")
                 if rect is not None else "Whole frame")
        desc = mp.describe(self._spec(raw=True), s.axes[:-2], tuple(s.shape[:-2]), idx)
        note = where + (f" · {desc}" if desc else "")
        if self._bin_factor() > 1:
            note += " · unbinned pixels"
        self.stats_note.setText(note)
        label = msr_roi.stats_label(rows[0][1]) if rect is not None and len(rows) == 1 else ""
        if label != self.view.roi_label:
            self.view.roi_label = label
            self.view.viewport().update()

    def _copy_stats(self) -> None:
        if not self._stats_rows:
            return
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]] if self.cur_key else None
        unit = s.units[0] if s is not None and s.units and s.units[0] else "µm"
        QtWidgets.QApplication.clipboard().setText(msr_roi.stats_tsv(self._stats_rows, unit))
        self.statusBar().showMessage("Copied the statistics to the clipboard", 4000)

    # -- FFT ------------------------------------------------------------------------------------------------

    def toggle_fft(self, on: bool) -> None:
        """Tools ▸ FFT: the power spectrum window, following the 2D frame."""
        if on:
            if self.fft_window is None:
                import msr_fft
                win = msr_fft.FFTWindow(self.qsettings)
                win.closed.connect(self._fft_closed)
                win.stepRequested.connect(self.frames.step)
                win.unbinnedChanged.connect(lambda _: self._fft_feed())
                self.fft_window = win
            self.fft_window.show()
            self.fft_window.raise_()
            self._fft_feed()
        elif self.fft_window is not None:
            win, self.fft_window = self.fft_window, None
            win.close()
        self._update_actions()

    def _fft_closed(self) -> None:
        self.fft_window = None
        with QtCore.QSignalBlocker(self.a_fft):
            self.a_fft.setChecked(False)
        self._update_actions()

    def _fft_feed(self) -> None:
        """The FFT window gets the 2D frame of the current channel as shown (or its unbinned pixels), cut to the
        crop rectangle; it computes the newest frame it gets when it is free."""
        win = self.fft_window
        if win is None:
            return
        f = self._bin_factor()
        win.set_unbinned_available(f > 1)
        if (self.frame is None or self.cur_key is None or self.arr is None or self._volume_shown()
                or self.center.currentWidget() is not self.viewer_page):
            win.set_frame(None, (None, None), "µm", "")
            return
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        unbinned = f > 1 and win.unbinned()
        win.set_guide_bin(f if unbinned else 1)
        if unbinned:
            frame = crop_plane(self._frame_of(self.cur_key, self.arr, self.frames.index(), raw=True), self.view.crop)
            f = 1
        else:
            frame = self._cropped(self.frame)
        px, py = s.pixel_size
        notes = []
        if f > 1:
            notes.append(f"bin {f} × {f}")
        elif unbinned:
            notes.append("unbinned pixels")
        if self.view.crop is not None:
            notes.append("crop rectangle" + (" (straightened)" if self.view.crop.tilted() else ""))
        desc = mp.describe(self._spec(raw=True), s.axes[:-2], tuple(s.shape[:-2]), self.frames.index())
        if desc:
            notes.append(desc)
        unit = s.units[0] if s.units and s.units[0] else "µm"
        title = f"{_stack_label(self.cur_key[1], s)} — {os.path.basename(self.files[self.cur_key[0]].path)}"
        win.set_frame(frame, (px * f if px else None, py * f if py else None), unit, title, " · ".join(notes))

    # -- orthogonal views ----------------------------------------------------------------------------------

    def toggle_ortho(self, on: bool) -> None:
        """View ▸ Orthogonal views: XZ below and YZ beside the image at the crosshair (XT / YT without Z)."""
        if on and self.ortho is None:
            import msr_ortho
            vl = self.viewer_page.layout()
            i = vl.indexOf(self.view_stack)
            vl.removeWidget(self.view_stack)
            self.ortho = msr_ortho.OrthoViews(self.view_stack)
            vl.insertWidget(i, self.ortho, 1)
            self.ortho.set_settings(self.qsettings)
            self.ortho.set_renderer(self._render_slices)
            self.ortho.picked.connect(self._ortho_picked)
            self.ortho.hovered.connect(self._ortho_hovered)
            self.ortho.failed.connect(self._ortho_failed)
            self.ortho.follow(self.view)
            for w in [self.ortho] + self.ortho.findChildren(QtWidgets.QWidget):
                w.setAcceptDrops(False)
        if self.ortho is None:
            return
        self.ortho.set_active(on)
        if on:
            w, h = self.view.image_size()
            if self._ortho_pos is None or not (0 <= self._ortho_pos[0] < w and 0 <= self._ortho_pos[1] < h):
                self._ortho_pos = (w / 2.0, h / 2.0)
            self._request_ortho(force=True)
        else:
            self.view.set_crosshair(None)
        self._update_actions()

    def _ortho_depth(self) -> tuple | None:
        """(depth axis index, its letter) of the current stack for the orthogonal views, or None."""
        import msr_ortho
        if self.cur_key is None or self.cur_key[0] not in self.files:
            return None
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        axis = msr_ortho.depth_axis(s.axes[:-2], tuple(s.shape[:-2]))
        return None if axis is None else (axis, s.axes[axis])

    def _request_ortho(self, force: bool = False) -> None:
        """New slices for the orthogonal views: the crosshair, the other sliders or the processing changed."""
        if self.ortho is None or not self.a_ortho.isChecked():
            return
        depth = self._ortho_depth()
        showing = (depth is not None and self.arr is not None and not self._volume_shown()
                   and self.center.currentWidget() is self.viewer_page)
        if not showing or self._ortho_pos is None:
            self.view.set_crosshair(None)
            self._ortho_key = None
            self.ortho.clear()
            return
        axis, letter = depth
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        h, w = s.shape[-2:]
        if not (0 <= self._ortho_pos[0] < w and 0 <= self._ortho_pos[1] < h):   # a smaller stack than before
            self._ortho_pos = (w / 2.0, h / 2.0)
        self._ortho_axis = axis
        idx = self.frames.index()
        x, y = self._ortho_pos
        members = [k for k in self._composite_members() if self.comp_on.get(k, True)] or [self.cur_key]
        jobs = [(self._member_array(k), idx, axis, x, y, self._spec(k)) for k in members]
        key = (tuple(members), tuple(v for i, v in enumerate(idx) if i != axis), int(x), int(y), self._spec(),
               self._layout_versions.get(id(getattr(s, "mosaic", None)), 0))
        self.view.set_crosshair((x, y))
        if not force and key == getattr(self, "_ortho_key", None):
            self.ortho.set_position(x, y, idx[axis])
            self.ortho.rerender()     # levels, LUT, gamma or colours may have changed (cheap: two slices)
            return
        self._ortho_key = key
        px = s.pixel_size[0]
        step = s.step(letter)
        aspect = step / px if letter == "Z" and step and px else None
        unit = ((s.axis_info(letter) or {}).get("unit") or ("µm" if letter == "Z" else "s"))
        self._ortho_members = members
        self.ortho.request(jobs, aspect, self._bin_factor(), (x, y, idx[axis]),
                           {"axis": letter, "unit": unit, "step": step or 0, "n": s.shape[axis]})

    def _ortho_frame_rendered(self) -> None:
        """After a 2D frame: the slices follow when another slider than the depth axis moved (or what they show
        changed), else only their crosshair lines move."""
        if self.ortho is not None and self.a_ortho.isChecked():
            self._request_ortho()

    def _render_slices(self, frames: list) -> QtGui.QImage:
        """Orthogonal slices (one per channel of the composite, else of the current stack) -> image, with the
        levels, LUT, gamma and colours of the 2D view."""
        members = getattr(self, "_ortho_members", None) or [self.cur_key]
        axis = getattr(self, "_ortho_axis", None)

        def levels(k: tuple, frame: np.ndarray) -> tuple[float, float]:
            # the slices are never projected over their own axis: a sum's gain or SD levels of it do not apply
            spec = self._spec(k)
            sliced = spec.without_axis(axis) if axis is not None else spec
            if (axis is not None and spec.projection_on(axis) is not None
                    and any(p.mode == "sd" for p in sliced.projections)):
                # an SD over another axis, of single planes here but of projections in the view: another quantity
                import msr_ortho
                return msr_ortho.auto_range(frame)
            return self._levels_for(k, sliced)

        if len(frames) > 1:
            layers, mappers = [], []
            all_members = self._composite_members() or members
            cols = self._member_colors(all_members)   # once, not once per channel
            for i, (k, fr) in enumerate(zip(members, frames)):
                st = self._member_state(k)
                # the slices may come from a composite that changed since (computed in another thread)
                c = cols.get(k) or self.comp_colors.get(k) or QtGui.QColor(COMPOSITE_COLORS[i % len(COMPOSITE_COLORS)])
                layers.append((fr,) + levels(k, fr) + (c.getRgb()[:3], st.gamma))
                mappers.append(IntensityMapper())
            return rgb_to_qimage(composite_rgb(layers, mappers))
        st = self._member_state(members[0])
        lo, hi = levels(members[0], frames[0])
        return numpy_to_qimage(IntensityMapper().map(frames[0], lo, hi, st.gamma), COLOR_TABLES[st.lut])

    def _ortho_clicked(self, x: float, y: float) -> None:
        """A click in the 2D image moves the crosshair of the orthogonal views."""
        if self.ortho is None or not self.a_ortho.isChecked():
            return
        w, h = self.view.image_size()
        self._ortho_pos = (min(max(x, 0.0), w - 1e-3), min(max(y, 0.0), h - 1e-3))
        self._request_ortho()

    def _ortho_picked(self, x: float, y: float, k: int) -> None:
        """A click in a slice: the crosshair there, and the depth slider to its plane."""
        if self._ortho_pos is None:
            return
        ox, oy = self._ortho_pos
        self._ortho_pos = (ox if math.isnan(x) else x, oy if math.isnan(y) else y)
        depth = self._ortho_depth()
        if depth is not None and k >= 0:
            r = self.frames.row_index(depth[1])
            if r is not None and self.frames.rows[r]["slider"].isEnabled():
                self.frames.rows[r]["slider"].setValue(int(k))   # renders, and requests the slices
        self._request_ortho()

    def _ortho_failed(self, message: str) -> None:
        """A slice load failed: say so, and try again with the next frame or crosshair move."""
        self._ortho_key = None
        self.statusBar().showMessage(f"Orthogonal views: {message}", 8000)

    def _ortho_hovered(self, x: float, y: float, k: int) -> None:
        depth = self._ortho_depth()
        if depth is None:
            return
        parts = []
        if not math.isnan(x):
            parts.append(f"x {int(x)}")
        if not math.isnan(y):
            parts.append(f"y {int(y)}")
        if k >= 0:
            parts.append(f"{depth[1]} {k + 1}")
        self.pixel_label.setText("   ".join(parts))

    # -- intensity over T / Z -------------------------------------------------------------------------------

    def open_trace(self, letter: str | None = None) -> None:
        """Intensity over T (or Z) of the measure rectangle, or the whole frame, in a window of its own."""
        if self.cur_key is None or self.arr is None or self.center.currentWidget() is not self.viewer_page:
            return
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        axes, shape = s.axes[:-2], tuple(s.shape[:-2])
        usable = [a for a in ("T", "Z") if a in axes and shape[axes.index(a)] > 1]
        if letter is None or letter not in usable:
            letter = usable[0] if usable else None
        if letter is None:
            self.statusBar().showMessage("The stack has no T frames or Z planes to plot over", 5000)
            return
        if self.trace_window is None:
            try:
                win = msr_roi.TraceWindow(self.qsettings)
            except ImportError as exc:
                QtWidgets.QMessageBox.warning(self, APP_NAME, "The intensity plot needs pyqtgraph:\n\n"
                                              f"    pip install pyqtgraph\n\n({exc})")
                return
            win.seekRequested.connect(self._trace_seek)
            win.closed.connect(self._trace_closed)
            self.trace_window = win
        self._trace_letter = self._trace_wanted = letter
        self._trace_key = None
        self._request_trace()
        self.trace_window.show()
        self.trace_window.raise_()
        self.trace_window.activateWindow()

    def _trace_closed(self) -> None:
        self.trace_window = None
        self._trace_key = None

    def _request_trace(self) -> None:
        """(Re)compute the intensity plot when what it shows changed: stack, channels, rectangle, the other
        sliders, projections."""
        win = self.trace_window
        if win is None or self.cur_key is None or self.arr is None or self.cur_key[0] not in self.files:
            return
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        axes, shape = s.axes[:-2], tuple(s.shape[:-2])
        usable = [a for a in ("T", "Z") if a in axes and shape[axes.index(a)] > 1]
        if not usable:
            return
        self._trace_letter = self._trace_wanted if self._trace_wanted in usable else usable[0]
        axis = axes.index(self._trace_letter)
        n = shape[axis]
        idx = self.frames.index()
        rest = tuple(v for i, v in enumerate(idx) if i != axis)
        members = self._measured_members()
        rect = self.view.roi
        spec = self._spec(raw=True).without_axis(axis)
        cols = self._member_colors(members) if len(members) > 1 else {}   # once, not once per channel
        key = (tuple(members), rest, rect, spec, self._trace_letter, tuple(c.name() for c in cols.values()))
        if key == self._trace_key:
            win.set_current(idx[axis])
            return
        self._trace_key = key
        if self._trace_letter == "T":
            ts = mv.frame_times(s, "T", n)
            x, label = ((np.asarray(ts, float) - float(ts[0]), "t (s)") if ts is not None
                        else (np.arange(1, n + 1, dtype=float), "frame"))
        else:
            dz = s.step("Z")
            unit = (s.axis_info("Z") or {}).get("unit") or "µm"
            x, label = ((np.arange(n, dtype=float) * dz, f"z ({unit})") if dz
                        else (np.arange(1, n + 1, dtype=float), "plane"))
        jobs = []
        for k in members:
            color = cols[k].name() if len(members) > 1 else "#e8e8e8"
            jobs.append({"name": self._member_name(k), "color": color, "arr": self._member_array(k), "idx": idx,
                         "axis": axis, "rect": rect, "spec": spec})
        msr = self.files[self.cur_key[0]]
        where = (f"rectangle {rect.w:.0f} × {rect.h:.0f} px at ({rect.cx:.1f}, {rect.cy:.1f})"
                 + (f", tilt {rect.angle:.1f}°" if rect.tilted() else "") if rect is not None else "whole frame")
        title = f"{os.path.basename(msr.path)} · {_stack_label(self.cur_key[1], s)} · {where}"
        desc = mp.describe(spec, axes, shape, idx)
        meta = [f"file: {msr.path}", f"stack: {_stack_label(self.cur_key[1], s)}", f"region: {where}"]
        every = {p.axis for p in spec.projections if p.window <= 0}    # projected over all planes: no index
        others = [f"{a} {v + 1}" for i, (a, v) in enumerate(zip(axes, idx)) if i != axis and i not in every]
        if others:
            meta.append("at " + ", ".join(others))
        if desc:
            meta.append(f"frames: {desc}")
        self._trace_file = self.cur_key[0]
        win.request(jobs, x, label, title, meta=meta)
        win.set_current(idx[axis])

    def _trace_seek(self, i: int) -> None:
        """A click in the intensity plot: the slider of its axis to that frame."""
        r = self.frames.row_index(self._trace_letter)
        if r is not None and self.frames.rows[r]["slider"].isEnabled():
            self.frames.rows[r]["slider"].setValue(int(i))

    # -- 2D crop rectangle ---------------------------------------------------------------

    def _build_crop_2d(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Crop")
        lay = QtWidgets.QVBoxLayout(box)
        top = QtWidgets.QHBoxLayout()
        self.crop2d_on = QtWidgets.QCheckBox("Crop rectangle")
        self.crop2d_on.setToolTip("Show only what lies inside a rectangle that you can move, resize and tilt;\n"
                                  "Save PNG and Export video write only the rectangle (a tilted one straightened)")
        self.crop2d_on.toggled.connect(self._crop_2d_on)
        self.crop2d_edit = QtWidgets.QToolButton()
        self.crop2d_edit.setText("Edit in view")
        self.crop2d_edit.setCheckable(True)
        self.crop2d_edit.setStyleSheet(CROP_EDIT_STYLE)
        self.crop2d_edit.setToolTip("Show the rectangle's handles in the view:\n"
                                    "• square handles: resize · round handle: tilt (Shift: 15° steps)\n"
                                    "• drag inside: move · drag outside: move the image as usual\n"
                                    "Ctrl+Z undoes a change, Esc leaves editing")
        self.crop2d_edit.toggled.connect(lambda on: (self.view.set_crop_edit(on), self.view.setFocus()))
        top.addWidget(self.crop2d_on)
        top.addStretch(1)
        top.addWidget(self.crop2d_edit)
        lay.addLayout(top)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(4)
        self.crop2d_fields = {}
        specs = (("cx", "Centre x", "px"), ("cy", "y", "px"), ("w", "Width", "px"), ("h", "Height", "px"),
                 ("angle", "Tilt", "°"))
        for n, (key, label, unit) in enumerate(specs):
            sb = QtWidgets.QDoubleSpinBox()
            sb.setDecimals(1)
            sb.setRange(-180.0, 180.0) if key == "angle" else sb.setRange(-1e6, 1e6)
            if key in ("w", "h"):
                sb.setMinimum(1.0)
            sb.setSuffix(f" {unit}")
            sb.setKeyboardTracking(False)
            sb.setSingleStep(5.0 if key == "angle" else 1.0)
            sb.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            sb.valueChanged.connect(self._crop_2d_fields)
            self.crop2d_fields[key] = sb
            row, col = (n // 2, (n % 2) * 2) if key != "angle" else (2, 0)
            grid.addWidget(QtWidgets.QLabel(label), row, col)
            grid.addWidget(sb, row, col + 1)
        lay.addLayout(grid)
        brow = QtWidgets.QHBoxLayout()
        self.crop2d_undo = QtWidgets.QToolButton()
        self.crop2d_undo.setText("Undo")
        self.crop2d_undo.setToolTip("Back to the rectangle before the last change (Ctrl+Z in the view)")
        self.crop2d_undo.clicked.connect(lambda: self.view.undo_crop())
        self.crop2d_untilt = QtWidgets.QToolButton()
        self.crop2d_untilt.setText("No tilt")
        self.crop2d_untilt.setToolTip("Remove the tilt (centre and size stay)")
        self.crop2d_untilt.clicked.connect(lambda: self.view.crop and self.view.set_crop(self.view.crop.replaced(angle=0.0)))
        self.crop2d_reset = QtWidgets.QToolButton()
        self.crop2d_reset.setText("Reset")
        self.crop2d_reset.setToolTip("The whole image, not tilted")
        self.crop2d_reset.clicked.connect(lambda: self.view.crop and self.view.set_crop(self._full_crop_2d()))
        for b in (self.crop2d_undo, self.crop2d_untilt, self.crop2d_reset):
            b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            brow.addWidget(b)
        lay.addLayout(brow)
        self._crop2d_last: CropRect | None = None
        self._crop2d_size: tuple | None = None     # image size the rectangle belongs to
        self._crop_2d_to_widgets()
        return box

    def _full_crop_2d(self) -> CropRect | None:
        w, h = self.view.image_size()
        return CropRect.full(w, h) if w and h else None

    def _crop_2d_offer(self) -> CropRect | None:
        """The rectangle switching the crop on gives: the last one for an image of this size, else the whole image."""
        last = self._crop2d_last if self._crop2d_size == self.view.image_size() else None
        return last or self._full_crop_2d()

    def _crop_2d_on(self, on: bool) -> None:
        if on:
            self.view.set_crop(self._crop_2d_offer())
            self._crop2d_size = self.view.image_size()
            self.view.set_crop_edit(True)
        else:
            self._crop2d_last = self.view.crop
            self.view.set_crop(None)
        self._sync_crop_action()

    def _crop_2d_fields(self, *_) -> None:
        if self.view.crop is None:
            return
        v = {k: sb.value() for k, sb in self.crop2d_fields.items()}
        self.view.set_crop(self.view.crop.replaced(**v))

    def _crop_2d_to_widgets(self, *_) -> None:
        rect = self.view.crop
        shown = rect if rect is not None else self._crop_2d_offer()   # while off: what switching on brings back
        with QtCore.QSignalBlocker(self.crop2d_on), QtCore.QSignalBlocker(self.crop2d_edit):
            self.crop2d_on.setChecked(rect is not None)
            self.crop2d_edit.setChecked(self.view.crop_edit)
        for k, sb in self.crop2d_fields.items():
            sb.setEnabled(rect is not None)
            if shown is not None:
                with QtCore.QSignalBlocker(sb):
                    sb.setValue(getattr(shown, k))
        self.crop2d_edit.setEnabled(rect is not None)
        self.crop2d_undo.setEnabled(bool(self.view.crop_history))
        self.crop2d_untilt.setEnabled(rect is not None and rect.tilted())
        self.crop2d_reset.setEnabled(rect is not None)
        if getattr(self, "roi_from_crop", None) is not None:
            self.roi_from_crop.setEnabled(rect is not None)
        self._sync_crop_action()

    def _sync_crop_action(self) -> None:
        a = getattr(self, "a_crop2d", None)
        if a is not None:
            with QtCore.QSignalBlocker(a):
                a.setChecked(self.view.crop is not None)

    def _toggle_crop_2d(self, on: bool) -> None:
        self.crop2d_on.setChecked(on)

    def _crop_2d_new_image(self) -> None:
        """Another image size (another stack, a stitched mosaic): the rectangle starts over on the whole image."""
        size = self.view.image_size()
        if self._crop2d_size == size:
            return
        self._crop2d_size = size
        self._crop2d_last = None
        self.view.crop_history.clear()
        if self.view.crop is not None:
            self.view.set_crop(self._full_crop_2d(), record=False)
        self._crop_2d_to_widgets()

    def _cropped(self, frame: np.ndarray) -> np.ndarray:
        """*frame* (a 2D frame of the current stack as shown, binned or not) cut to the crop rectangle."""
        crop = self.view.crop
        if crop is None or self.arr is None:
            return crop_plane(frame, crop)
        h, w = self.arr.shape[-2:]
        f = mp.effective_bin(self._bin, h, w) if frame.shape[-2:] != (h, w) else 1
        return crop_binned(frame, crop, f, w, h)

    def _auto_contrast(self) -> None:
        if self.frame is None or self.cur_key is None:
            return
        f = self.frame
        step = max(1, int(math.sqrt(f.size / 1_000_000)))
        lo, hi = _percentiles(f[::step, ::step])
        self.display._apply((lo, hi))

    def _on_mouse(self, x: float, y: float) -> None:
        if self.frame is None or self.cur_key is None:
            return
        ix, iy = int(math.floor(x)), int(math.floor(y))
        h, w = self.arr.shape[-2:] if self.arr is not None else self.frame.shape
        f = self._bin_factor()
        bx, by = ix // f, iy // f      # the pixel of the (binned) frame under the cursor
        if not (0 <= ix < w and 0 <= iy < h and by < self.frame.shape[0] and bx < self.frame.shape[1]):
            self.pixel_label.setText("")   # outside, or in the rows and columns binning leaves out
            return
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        v = self.frame[by, bx]
        px, py = s.pixel_size
        if f > 1:
            text = f"x {bx * f}–{bx * f + f - 1}   y {by * f}–{by * f + f - 1}"
            cx, cy = (bx + 0.5) * f, (by + 0.5) * f
        else:
            text = f"x {ix}   y {iy}"
            cx, cy = ix + 0.5, iy + 0.5
        if px and py:
            text += f"   ({cx * px:.2f}, {cy * py:.2f} µm)"
        members = self._composite_members()
        idx = self.frames.index()
        if members:  # every channel of the composite
            stacks, parts = self.files[self.cur_key[0]].stacks, []
            for k in members:
                if self.comp_on.get(k, True):
                    arr = self._member_array(k)
                    c = (self._frame_of(k, arr, idx)[by, bx] if self._projected(k, arr, idx)
                         else arr[idx + (iy, ix)])
                    name = stacks[k[1]].channel_id.split(":")[0] or stacks[k[1]].source
                    parts.append(f"{name} {c:.5g}" if isinstance(c, np.floating) else f"{name} {c}")
            text += "   " + "  ·  ".join(parts)
        else:
            text += f"   value {v:.5g}" if isinstance(v, np.floating) else f"   value {v}"
        if f > 1:   # what a value of the frame is: the bin, and the pixel of the stack under the cursor
            text += f"  ({f} × {f} {self._bin_mode}"
            if not members:
                raw = self._frame_of(self.cur_key, self.arr, idx, raw=True)[iy, ix]
                text += f"; pixel {raw:.5g})" if isinstance(raw, np.floating) else f"; pixel {raw})"
            else:
                text += ")"
        if isinstance(self.arr, mm.MosaicArray):
            tiles = self.arr.coverage(iy, ix, self.frames.index())
            m = self.arr.mosaic
            text += ("   tile " + " + ".join(m.tile_label(k) for k in tiles)) if tiles else "   (no tile)"
        self.pixel_label.setText(text)

    def _toggle_scalebar(self) -> None:
        if self._volume_shown():  # B acts on the view that is shown
            settings = self.volume_view.settings
            settings.show_scalebar = not settings.show_scalebar   # the 3D tab may have changed it meanwhile
            self.a_scalebar.setChecked(settings.show_scalebar)
            self.volume_panel.refresh()
            self.volume_view.settings_changed()
            return
        self.view.show_scalebar = self.a_scalebar.isChecked()
        self.view.viewport().update()

    def _fit(self) -> None:
        if self._volume_shown():
            self.volume_view.set_preset("fit")
        else:
            self.view.fit()

    def _focus_view(self) -> None:
        """Keyboard focus to the 2D or the 3D view, whichever is shown."""
        (self.volume_view if self._volume_shown() else self.view).setFocus()

    # -- composite --------------------------------------------------------------------

    def _composite_candidates(self) -> list[tuple]:
        """(file, stack) keys that can be merged with the current stack: same file, axes and shape; of a mosaic
        tile only the channels of the same tile, not the other tiles; of TIFF and other formats only the stacks of
        the same acquisition (the series of a file are separate acquisitions)."""
        if self.cur_key is None or self.cur_key[0] not in self.files:
            return []
        key, pos = self.cur_key
        stacks = self.files[key].stacks
        s = stacks[pos]
        tile = _tile_key(s)
        left_out = self._mosaics_placed_otherwise()
        cands = [(key, i) for i, t in enumerate(stacks) if t.axes == s.axes and t.shape == s.shape
                 and _tile_key(t) == tile and not (isinstance(t, mm.MosaicStack) and t.mosaic in left_out)
                 and _acquisition(t) == _acquisition(s)]
        # one channel stays ticked, also in a group made anew (another channel stitched or placed otherwise, the
        # ticked ones left out): else 2D would show nothing while 3D and Save fall back to the stack shown.  The
        # channel shown stands in, alone; when a channel the user ticked is in the group again, the user's choice
        # comes back
        if len(cands) > 1:
            on = [k for k in cands if self.comp_on.get(k, True)]
            if any(k not in self._comp_stand_in for k in on):   # a channel the user ticked is in the group
                for k in on:
                    if k in self._comp_stand_in:
                        self.comp_on[k] = False
                        self._comp_stand_in.discard(k)
            else:   # none ticked, or only stand-ins: the channel shown stands in
                for k in on:
                    if k != self.cur_key:
                        self.comp_on[k] = False
                        self._comp_stand_in.discard(k)
                self.comp_on[self.cur_key] = True
                self._comp_stand_in.add(self.cur_key)
        return cands

    def _mosaics_placed_otherwise(self) -> list:
        """The other channels of the mosaic shown (same tiles) whose tiles are placed otherwise (one stitched, the
        other not, or stitched apart): their fused images do not line up, so Composite leaves them out, also when
        their sizes happen to match."""
        if self.cur_key is None or self.cur_key[0] not in self.files:
            return []
        key, pos = self.cur_key
        s = self.files[key].stacks[pos]
        if not isinstance(s, mm.MosaicStack):
            return []
        m = s.mosaic
        return [o for o in self.mosaics.get(key, []) if o is not m and o.same_grid(m) and not o.same_placement(m)]

    def _composite_members(self) -> list[tuple]:
        """The merged stacks while Composite is on and there is more than one, else []."""
        if not self.a_composite.isChecked():
            return []
        members = self._composite_candidates()
        return members if len(members) > 1 else []

    def _member_array(self, k: tuple) -> np.ndarray:
        if k == self.cur_key and self.arr is not None:
            return self.arr
        arr = self._comp_arrays.get(k)
        # a fused mosaic whose layout has changed since (the Mosaic tab copies a layout to several channels first and
        # tells the viewer then, one by one): planned anew, else its old size breaks the composite
        if arr is None or (isinstance(arr, mm.MosaicArray) and arr.version != arr.mosaic.version):
            arr = self._comp_arrays[k] = self.files[k[0]].stacks[k[1]].asarray()
        return arr

    def _member_state(self, k: tuple) -> DisplayState:
        """The display state of stack *k*, its levels scaled to the 2D frame's values (see _sync_gain)."""
        if k not in self.states:
            self.states[k] = _initial_state(self._member_array(k), self.files[k[0]].stacks[k[1]])
        st = self.states[k]
        self._sync_gain(k, st)
        return st

    def _sync_gain(self, k: tuple, st: DisplayState) -> None:
        """A sum (sum binning, a sum projection) makes the frame's values larger than the stack's: scale the levels
        and the histogram range by the same factor, so the image keeps its brightness when the binning or the
        projection changes, and Min / Max read in the frame's values.  Mean, maximum and the others keep them."""
        if k[0] not in self.files:
            return
        s = self.files[k[0]].stacks[k[1]]
        spec = self._spec(k)
        g = float(spec.gain(tuple(s.shape[:-2]), *s.shape[-2:]))
        if g <= 0 or st.gain <= 0:
            return
        r = g / st.gain
        want_sd = any(p.mode == "sd" for p in spec.projections)
        if want_sd != st.sd:
            # a standard deviation is another quantity than the values: each kind keeps its own levels (per
            # stack); the first SD frame gets levels from itself
            mine = None if st.sd and st.needs_auto else (st.lo / st.gain, st.hi / st.gain)   # SD never shown: none
            other, st.other, st.sd = st.other, mine, want_sd
            if other is not None:
                st.lo, st.hi, st.needs_auto = other[0] * g, other[1] * g, False
            else:
                st.lo, st.hi, st.needs_auto = st.lo * r, st.hi * r, want_sd
        elif r != 1:
            st.lo, st.hi = st.lo * r, st.hi * r
        if r == 1:
            return
        st.x0 = st.x0 * r
        # an integer histogram range keeps its 2^k - 1 form (4095 -> 16383 for a 2 x 2 sum, and back)
        integer = np.issubdtype(self._member_array(k).dtype, np.integer)
        st.x1 = (st.x1 + 1.0) * r - 1.0 if integer and st.x0 == 0 else st.x1 * r
        st.auto = tuple(v * r for v in st.auto)
        if st.imspector is not None:
            st.imspector = tuple(v * r for v in st.imspector)
        st.gain = g

    @staticmethod
    def _raw_levels(st: DisplayState) -> tuple[float, float]:
        """Min / Max of a display state for the stack's values (the 3D view shows them), also while a standard
        deviation projection has levels of its own."""
        if st.sd:
            return st.other if st.other is not None else (st.auto[0] / st.gain, st.auto[1] / st.gain)
        return st.lo / st.gain, st.hi / st.gain

    def _levels_for(self, k: tuple, spec: mp.FrameSpec) -> tuple[float, float]:
        """Min / Max of stack *k* for frames made with *spec* instead of the view's (a video that animates a
        projected axis, the orthogonal slices): the view's levels, scaled to that spec's sums and of its kind
        (values or standard deviation)."""
        st = self._member_state(k)
        s = self.files[k[0]].stacks[k[1]]
        g = float(spec.gain(tuple(s.shape[:-2]), *s.shape[-2:]))
        want_sd = any(p.mode == "sd" for p in spec.projections)
        if want_sd == st.sd:
            raw = (st.lo / st.gain, st.hi / st.gain)
        elif not want_sd:
            raw = self._raw_levels(st)
        else:
            raw = st.other if st.other is not None else (st.lo / st.gain, st.hi / st.gain)
        return raw[0] * g, raw[1] * g

    def _auto_if_needed(self, st: DisplayState, frame: np.ndarray) -> bool:
        """Levels from *frame* when the state waits for them (the first standard deviation frame)."""
        if not st.needs_auto or frame is None or not frame.size:
            return False
        step = max(1, int(math.sqrt(frame.size / 1_000_000)))
        sample = frame[::step, ::step]
        if sample.dtype.kind == "f":
            sample = sample[np.isfinite(sample)]
        if sample.size:
            st.lo, st.hi = _percentiles(sample)
        st.needs_auto = False
        return True

    def _member_color(self, k: tuple, members: list[tuple]) -> QtGui.QColor:
        """The colour of channel *k* in the composite: by its place among *members* at first, and not one that
        another member has while one is free (a channel that joins again after being placed otherwise or left out
        takes a free colour; a colour the user picked stays)."""
        return self._member_colors(members)[k]

    def _member_colors(self, members: list[tuple]) -> dict[tuple, QtGui.QColor]:
        """The colours of all *members* (see _member_color), without asking each member for those before it again
        (that took 2**n steps: 1.2 s per frame for 20 channels of one size).  Three passes: the colours the user
        picked stay; then the members of the composite shown last keep theirs, then the others theirs, where still
        free (a channel that joins does not push the shown ones to other colours); a new or clashing member gets the
        colour of its place, or the first free one (a first composite: red, green, blue, ... as before)."""
        picked, stored = self._comp_picked, self.comp_colors
        out = {m: stored[m] for m in members if m in picked and m in stored}
        taken = {c.name() for c in out.values()}
        last = getattr(self, "_comp_last", frozenset())
        for m in sorted(members, key=lambda m: m not in last):    # stable: in their order within each part
            c = stored.get(m)
            if m not in out and c is not None and c.name() not in taken:
                out[m] = c
                taken.add(c.name())
        for i, m in enumerate(members):
            if m not in out:
                pref = COMPOSITE_COLORS[i % len(COMPOSITE_COLORS)]
                if QtGui.QColor(pref).name() in taken:   # more members than colours: the place's colour again
                    pref = next((x for x in COMPOSITE_COLORS if QtGui.QColor(x).name() not in taken), pref)
                out[m] = stored[m] = QtGui.QColor(pref)
                taken.add(out[m].name())
        self._comp_last = frozenset(members)
        return out

    def _composite_layers(self, members: list[tuple], idx: tuple) -> tuple[list, list]:
        layers, mappers = [], []
        cols = self._member_colors(members) if members else {}
        for k in members:
            if self.comp_on.get(k, True):
                arr, st = self._member_array(k), self._member_state(k)
                frame = self._frame_of(k, arr, idx)
                if self._auto_if_needed(st, frame):
                    self.composite.set_levels(k[1], st.lo, st.hi)
                    if k == self.cur_key:
                        self.display.set_state(st, self._frame_integer())
                layers.append((frame, st.lo, st.hi, cols[k].getRgb()[:3], st.gamma))
                mappers.append(self._comp_mappers.setdefault(k, IntensityMapper()))
        return layers, mappers

    def _composite_rgb(self, members: list[tuple], idx: tuple) -> np.ndarray:
        rgb = composite_rgb(*self._composite_layers(members, idx))
        return rgb if rgb is not None else np.zeros(self.frame.shape + (3,), dtype=np.uint8)

    def _update_composite_panel(self) -> None:
        self._composite_mosaic_note()
        members = self._composite_members() if self.center.currentWidget() is self.viewer_page else []
        self.composite.setVisible(bool(members))
        self.display.lut.setEnabled(not members)
        self.display.lut.setToolTip("Composite: each channel has a colour (above)" if members else "")
        if not members:
            return
        stacks = self.files[self.cur_key[0]].stacks
        rows = []
        cols = self._member_colors(members)
        for k in members:
            st = self._member_state(k)
            rows.append({"pos": k[1], "name": _stack_label(k[1], stacks[k[1]]), "color": cols[k],
                         "on": self.comp_on.get(k, True), "lo": st.lo, "hi": st.hi})
        self.composite.set_channels(rows, self.cur_key[1])

    def _placement_text(self) -> str:
        """Why Composite leaves out other channels of the mosaic shown, and the way to place them alike (copying
        the stitching, never undoing it); '' when none is left out."""
        left = self._mosaics_placed_otherwise()
        if not left:
            return ""
        m = self.files[self.cur_key[0]].stacks[self.cur_key[1]].mosaic
        name = m.channel or m.detector
        names = ", ".join(o.channel or o.detector for o in left)
        what = "channels" if _mosaic_channels([m] + left) else "mosaics"
        default = tuple(m.orientation) == tuple(mm.DEFAULT_ORIENTATION)
        # a layout of its own (stitching, an orientation set) that "Apply to all" would undo: take it instead
        own = next((o for o in left if o.layout == "aligned" or (default and tuple(o.orientation) != tuple(m.orientation))),
                   None)
        how = (f"Mosaic tab ▸ Place {name} like {own.channel or own.detector}"
               if own is not None and m.layout != "aligned" else f"Mosaic tab ▸ Apply to all {what}")
        return (f"Composite leaves out {names}: placed otherwise than {name} ({m.placement_difference(left[0])}). "
                f"{how} places them alike.")

    def _composite_mosaic_note(self) -> None:
        """Composite on a mosaic whose other channels are placed otherwise: the status bar says why they are not
        merged and where to make them alike (once per state; cleared when they are alike again)."""
        note = self._placement_text() if self.a_composite.isChecked() else ""
        current = self.statusBar().currentMessage()
        if note and note != getattr(self, "_comp_mosaic_note", ""):
            self.statusBar().showMessage(note, 20000)
        elif not note and current and current == getattr(self, "_comp_mosaic_note", ""):
            self.statusBar().clearMessage()
        self._comp_mosaic_note = note

    def _toggle_composite(self, on: bool) -> None:
        if (on and self._composite_members() and self.tabs.currentWidget() is not self.psf
                and not self._volume_shown()):   # in 3D the 3D tab stays: it lists the channels too
            self.tabs.setCurrentIndex(0)  # the channel table is in the Display tab
        if on and self.statusBar().currentMessage().startswith("3D shows the selected channel only"):
            self.statusBar().clearMessage()
        self._update_composite_panel()
        self._render_frame(histogram=False)
        self._update_volume()
        self._update_actions()

    def _composite_toggled(self, pos: int, on: bool) -> None:
        """A tick box of the composite table: channel *pos* merged or not (one always stays)."""
        self._set_composite_channel((self.cur_key[0], pos), on)

    def _set_composite_channel(self, k: tuple, on: bool) -> None:
        """Channel *k* in the composite or not; the last one stays.  Picking channels switches Composite on."""
        cands = self._composite_candidates()
        if k not in cands:
            return
        if not on and not any(self.comp_on.get(c, True) for c in cands if c != k):
            # undo the tick box (later: it may be the table item whose signal this is)
            QtCore.QTimer.singleShot(0, self._update_composite_panel)
            self._sync_composite_menu()
            self.statusBar().showMessage("At least one channel stays in the composite", 4000)
            return
        self._comp_stand_in -= set(cands)   # the user picks: what is ticked now is the user's choice
        self.comp_on[k] = on
        self._sync_composite_menu()
        if not self.a_composite.isChecked():
            self.a_composite.setChecked(True)   # -> _toggle_composite renders 2D and 3D
            return
        self._update_composite_panel()
        self._render_frame(histogram=False)
        self._update_volume()
        self._update_actions()   # Save TIFF says how many channels it writes

    def _all_composite_channels(self) -> None:
        for k in self._composite_candidates():
            self.comp_on[k] = True
            self._comp_stand_in.discard(k)
        QtCore.QTimer.singleShot(0, self._update_actions)   # Save TIFF says how many channels it writes
        self._sync_composite_menu()
        if not self.a_composite.isChecked():
            self.a_composite.setChecked(True)
            return
        self._update_composite_panel()
        self._render_frame(histogram=False)
        self._update_volume()

    def _fill_composite_menu(self) -> None:
        """The composite channels menu, built when it opens: a tick box per channel of the current size."""
        menu = self.comp_menu
        menu.clear()
        cands = self._composite_candidates()
        if len(cands) < 2:
            a = menu.addAction("No other channel of this size")
            a.setEnabled(False)
            return
        head = menu.addAction("Channels in the composite (2D and 3D)")
        head.setEnabled(False)
        stacks = self.files[self.cur_key[0]].stacks
        cols = self._member_colors(cands)
        for k in cands:
            s = stacks[k[1]]
            a = _check_action(menu, _stack_label(k[1], s), _swatch(cols[k], 20, 12), k)
            box = a.property("box")
            box.setToolTip(_stack_tooltip(s))
            box.toggled.connect(lambda on, k=k: self._set_composite_channel(k, on))
        menu.addSeparator()
        a = menu.addAction(f"All {len(cands)} channels", self._all_composite_channels)
        a.setData("all")
        self._sync_composite_menu()

    def _sync_composite_menu(self) -> None:
        """Tick marks of the composite channels menu as in comp_on; the only ticked channel cannot be unticked."""
        cands = self._composite_candidates()
        ticked = [k for k in cands if self.comp_on.get(k, True)]
        cols = None
        for a in self.comp_menu.actions():
            k = a.data()
            box = a.property("box")
            if isinstance(box, QtWidgets.QCheckBox) and isinstance(k, tuple):
                with QtCore.QSignalBlocker(box):
                    box.setChecked(k in ticked)
                box.setEnabled(ticked != [k])
                box.setToolTip(_stack_tooltip(self.files[k[0]].stacks[k[1]]) if ticked != [k] else
                               "The last channel of the composite stays")
                if k in cands:
                    if cols is None:
                        cols = self._member_colors(cands)
                    box.setIcon(_swatch(cols[k], 20, 12))
            elif k == "all":
                a.setEnabled(len(ticked) < len(cands) or not self.a_composite.isChecked())

    def _sync_volume_composite(self) -> None:
        """The composite line of the 3D tab: how many channels are shown, and how to show the others."""
        if self.volume_panel is None:
            return
        cands = self._composite_candidates()
        on = self.a_composite.isChecked() and len(cands) > 1
        shown = sum(self.comp_on.get(k, True) for k in cands) if on else 1
        name = _stack_label(self.cur_key[1], self.files[self.cur_key[0]].stacks[self.cur_key[1]]) \
            if self.cur_key is not None and self.cur_key[0] in self.files else ""
        self.volume_panel.set_composite(len(cands), shown, on, name)

    def _composite_color(self, pos: int, color: QtGui.QColor) -> None:
        self.comp_colors[(self.cur_key[0], pos)] = color
        self._comp_picked.add((self.cur_key[0], pos))
        self._update_composite_panel()
        self._render_frame(histogram=False)
        self._sync_volume_looks()

    def _composite_auto_all(self) -> None:
        idx = self.frames.index()
        for k in self._composite_members():
            arr = self._member_array(k)
            f = self._frame_of(k, arr, idx)     # the frame as shown (projection, binning)
            step = max(1, int(math.sqrt(f.size / 1_000_000)))
            st = self._member_state(k)
            st.lo, st.hi = _percentiles(f[::step, ::step])
        self.display.set_state(self._member_state(self.cur_key), self._frame_integer())
        self._update_composite_panel()
        self._render_frame(histogram=False)
        self._sync_volume_levels()

    # -- mosaics -----------------------------------------------------------------------

    def _show_mosaic_tab(self, mosaic, key: str | None = None) -> None:
        """Mosaic tab next to Display / Info / Settings while a mosaic is shown."""
        i = self.tabs.indexOf(self.mosaic_scroll)
        if mosaic is None:
            if i >= 0:
                self.tabs.removeTab(i)
            if not self.mosaic_panel.busy:
                self.mosaic_panel.set_mosaic(None)
            return
        first = i < 0
        if first:
            i = self.tabs.insertTab(1, self.mosaic_scroll, "Mosaic")
        if self.mosaic_panel.mosaic is not mosaic:
            self.mosaic_panel.set_mosaic(mosaic, self.mosaics.get(key, []), self.frames.index)
        # to the front when the tab appears, not when another mosaic is picked while it is there (e.g. the other
        # channel in the Display tab's channel table: the tab stays where the user is)
        if first and self.tabs.currentWidget() is not self.psf:
            self.tabs.setCurrentWidget(self.mosaic_scroll)

    def _mosaic_changed(self, mosaic) -> None:
        """Layout, blending or registration of a mosaic changed: refresh what shows it."""
        key = next((k for k, group in self.mosaics.items() if mosaic in group), None)
        if key is None or key not in self.files:
            return
        self._layout_versions[id(mosaic)] = self._layout_versions.get(id(mosaic), 0) + 1   # a 3D volume reloads
        stacks = self.files[key].stacks
        pos = next((i for i, t in enumerate(stacks) if t is mosaic.stack), None)
        for k in [k for k in self._comp_arrays if k[0] == key and k[1] == pos]:
            del self._comp_arrays[k]
        if pos is not None:
            thumb = _thumbnail(mosaic.stack)
            self.thumbs[key][pos] = thumb
            item = self.stack_items[key][pos]
            item.setIcon(0, QtGui.QIcon(thumb))
            item.setText(0, f"{_stack_label(pos, mosaic.stack)}\n{_shape_text(mosaic.stack)}"
                         + (f"  ·  {mosaic.stack.time}" if mosaic.stack.time else ""))
            item.setToolTip(0, _stack_tooltip(mosaic.stack))
        showing = self.center.currentWidget() is self.viewer_page
        if pos is not None and self.cur_key == (key, pos) and self.arr is not None and showing:
            old = self.arr.shape
            index = self.frames.index()
            self.arr = mosaic.stack.asarray()
            for ck in [ck for ck in self._proj_cache if ck[0][0] == key]:
                del self._proj_cache[ck]
            if self.arr.shape[:-2] != old[:-2]:  # z range changed (tiles shifted in z)
                self.frames.configure(mosaic.stack, mosaic.stack.axes[:-2], self.arr.shape[:-2])
                self.frames.set_index(tuple(min(i, n - 1) for i, n in zip(index, self.arr.shape[:-2])))
                self._sync_z_row()
            self._update_composite_panel()
            self._render_frame(new_stack=True)
            self._update_bin_info()       # stitching changes the mosaic's size
            self._update_outlines()
            self.info.show_sections(self._stack_sections(self.files[key], mosaic.stack, pos))
        elif pos is not None and self.cur_key == (key, pos) and self.arr is not None:
            self.arr = self.frame = None  # reloaded by _show_stack when it is shown again
            self.cur_key = None
        elif self.cur_key and self.cur_key[0] == key and showing:
            self._update_composite_panel()
            self._render_frame(histogram=False)
        self._update_volume()
        self._update_actions()

    def _update_outlines(self) -> None:
        for it in self._outline_items:
            self.view.scene().removeItem(it)
        self._outline_items = []
        if not (isinstance(self.arr, mm.MosaicArray) and self.mosaic_panel.outlines.isChecked()
                and self.center.currentWidget() is self.viewer_page):
            return
        m = self.arr.mosaic
        pen = QtGui.QPen(QtGui.QColor(255, 200, 40, 220), 0)
        pen.setCosmetic(True)
        font = QtGui.QFont(self.font())
        font.setBold(True)
        for k, (x, y, w, h) in enumerate(self.arr.tile_rects()):
            rect = self.view.scene().addRect(QtCore.QRectF(x, y, w, h), pen)
            rect.setZValue(5)
            label = self.view.scene().addSimpleText(f"{m.tile_label(k)}  S{m.tiles[k].pos + 1}", font)
            label.setBrush(QtGui.QColor(255, 200, 40))
            label.setFlag(QtWidgets.QGraphicsItem.ItemIgnoresTransformations)
            label.setPos(x + 4, y + 4)
            label.setZValue(6)
            self._outline_items += [rect, label]

    def _track_task(self, thread) -> None:
        self.tasks.add(thread)
        thread.finished.connect(lambda: (self.tasks.discard(thread), self._update_actions()))
        self._update_actions()

    # -- 3D view -----------------------------------------------------------------------

    def toggle_volume(self, on: bool) -> None:
        """3D view of z-stacks and 3D mosaics on or off; it stays on as a preference while a stack has no Z."""
        if on and self.volume_view is None and not self._create_volume_view():
            self.a_volume.setChecked(False)
            return
        self._vol_skip_key = None  # switching on again retries a load that failed or was cancelled
        self._update_volume()
        if on and self._volume_shown() and self.tabs.currentWidget() is not self.volume_scroll:
            self.tabs.setCurrentWidget(self.volume_scroll)
        n = len(self._composite_candidates())
        if on and self._volume_shown() and n > 1 and not self.a_composite.isChecked():
            self.statusBar().showMessage(f"3D shows the selected channel only. Composite (C) shows all {n} channels "
                                         "of this size together; its arrow ▾ chooses them.", 10000)
        if self.center.currentWidget() is self.viewer_page:
            self._focus_view()
        self._update_actions()

    def _create_volume_view(self) -> bool:
        """The 3D view and its tab, on first use; False (after a message) if they cannot run here."""
        try:
            import msr_volume_panel
            import msr_volume_view
        except ImportError as exc:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "The 3D view could not be loaded (msr_volume.py, "
                                          "msr_volume_view.py and msr_volume_panel.py belong next to "
                                          f"msr_viewer.py):\n\n{exc}")
            return False
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:  # a context that cannot be made would break the whole window once a GL widget is in it
            problem = msr_volume_view.opengl_problem()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if problem:
            QtWidgets.QMessageBox.warning(self, APP_NAME, problem)
            return False
        view = msr_volume_view.VolumeView()
        view.glReady.connect(self._volume_gl_ready)
        preview = str(self.qsettings.value("volume_preview", "fast"))
        if preview in msr_volume_panel.PREVIEW_MODES:   # "While moving" of the 3D tab, kept between sessions
            view.set_preview(preview)
        self.view_stack.addWidget(view)
        panel = msr_volume_panel.VolumePanel(view)
        panel.set_resolution(self._vol_resolution)
        panel.resolutionChanged.connect(self._volume_resolution)
        panel.set_memory_limit(self._vol_limit_gb, None, "", None, {})
        panel.memoryLimitChanged.connect(self._volume_memory_limit)
        panel.fromTwoDRequested.connect(self._volume_from_2d)
        panel.linkChanged.connect(lambda on: self._sync_volume_levels() if on else None)
        panel.windowEdited.connect(self._volume_window_edited)
        panel.saveRequested.connect(self.save_png)
        panel.copyRequested.connect(self._copy_volume_image)
        panel.animateRequested.connect(self.open_animation)
        panel.turntableRequested.connect(self.open_turntable)
        panel.cancelRequested.connect(self._cancel_volume_load)
        panel.reloadRequested.connect(self._reload_volume)
        panel.overlayChanged.connect(self._sync_scalebar_action)   # the panel's Scale bar box -> B's check mark
        panel.previewChanged.connect(lambda mode: self.qsettings.setValue("volume_preview", mode))
        panel.zScaleChanged.connect(self._volume_z_scale)
        panel.set_flip_upward(self._vol_flip_up)
        panel.flipUpwardChanged.connect(self._volume_flip_upward)
        panel.set_composite_menu(self.comp_menu, _composite_icon())
        panel.compositeRequested.connect(self._composite_from_volume)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setFocusPolicy(Qt.NoFocus)   # a click on the tab's background leaves the keys with the 3D view
        scroll.setWidget(panel)
        for w in [scroll] + scroll.findChildren(QtWidgets.QWidget):
            w.setAcceptDrops(False)
        self.volume_view, self.volume_panel, self.volume_scroll = view, panel, scroll
        return True

    def _current_stack(self) -> mr.DataStack | None:
        """The stack on the viewer page, or None (file overview or welcome page)."""
        if (self.cur_key is None or self.cur_key[0] not in self.files
                or self.center.currentWidget() is not self.viewer_page):
            return None
        return self.files[self.cur_key[0]].stacks[self.cur_key[1]]

    def _volume_shown(self) -> bool:
        return (self.volume_view is not None and self.view_stack.currentWidget() is self.volume_view
                and self.center.currentWidget() is self.viewer_page)

    def _update_volume(self) -> None:
        """Show the 3D view while it is on and the current stack has Z planes; load its volume when needed."""
        s = self._current_stack()
        if not (self.a_volume.isChecked() and self.volume_view is not None and s is not None and _z_planes(s) > 1):
            self._leave_volume()
            return
        self._enter_volume()
        self._sync_volume_composite()
        key, keys, index, factor = self._volume_request(s)
        if key in (self._vol_key, self._vol_skip_key):
            if self._vol_loader is not None:  # back to what is shown (or failed): the other load is not needed
                self._stop_volume_loads()
            if key == self._vol_key:  # what is shown is what is selected: no note about another request
                self._vol_mode = self._vol_resolution   # (another mode may give the same volume)
                self.volume_view.set_message(None)
                self.volume_panel.show_reload(False)
                self._volume_info()
                self._sync_volume_resolution()
            self._sync_volume_looks()
            self._sync_volume_levels()
            return
        if (self._vol_loader is not None and self._vol_loader.key == key) or not self._vol_gl_ok:
            return
        self._start_volume_load(key, keys, index, factor)

    def _volume_request(self, s: mr.DataStack) -> tuple:
        """(load key, (file, stack) keys, frame index, downsampling) of the volume to show.

        The channels are the active composite channels while Composite is on, else the
        current stack: what the 2D view shows.  The key changes with anything that changes
        the volume: stacks, non-Z frame index, mosaic layout, calibration, downsampling
        (the factors after the memory cap, so modes that give the same volume do not reload)
        and the plane order (Flip upward scans, for a stack scanned upward).
        """
        stacks = self.files[self.cur_key[0]].stacks
        members = self._composite_members()
        keys = [k for k in members if self.comp_on.get(k, True)] or [self.cur_key]
        index = self.frames.index()
        others = tuple((a, i) for a, i in zip(s.axes[:-2], index) if a != "Z")
        factor, effective = self._volume_factors(s, self._vol_resolution, keys)

        def ident(k: tuple) -> tuple:
            t = stacks[k[1]]
            layout = self._layout_versions.get(id(t.mosaic), 0) if isinstance(t, mm.MosaicStack) else 0
            return k, layout, t.axes, tuple(t.shape), t.step("X"), t.step("Y"), t.step("Z"), tuple(t.units)

        import msr_volume
        reverse = bool(self._vol_flip_up and msr_volume.scanned_upward(stacks[keys[0][1]]))
        return (tuple(ident(k) for k in keys), others, effective, reverse), keys, index, factor

    def _volume_factors(self, s: mr.DataStack, mode: str, keys: list) -> tuple[tuple, tuple]:
        """(downsampling of resolution *mode*, the same after load_volume's memory cap for the channels *keys*).
        A channel larger than the 3D texture size is drawn as bricks (msr_volume.brick_layout): only one
        whose bricks do not fit one texture is binned for its size, and the cap counts the bricks' overlap."""
        import msr_volume
        max_dim = self.volume_view.max_texture_size()
        factor = msr_volume.stack_factors(s, mode, max_dim, bricks=True)
        zi = s.axes[:-2].find("Z")
        shape = (int(s.shape[zi]), int(s.shape[-2]), int(s.shape[-1]))
        limit, why = self._volume_limit(keys)[:2]
        stacks = [self.files[k[0]].stacks[k[1]] for k in keys if k[0] in self.files] or [s]
        per_channel, total, _text = msr_volume.volume_caps(stacks, limit, why)
        return factor, msr_volume.cap_factors(shape, factor, len(keys), per_channel, total, max_dim=max_dim)[0]

    def _volume_limit(self, keys: list) -> tuple[int, str, int, dict]:
        """(bytes, why, Auto's bytes, memory status) a volume of the channels *keys* may take on the graphics card.

        Auto is measured once per set of channels and kept (_vol_limit_cache), not measured at every update:
        the free memory moves all the time, and the load key, which holds the capped factors, must not follow
        it (that would reload the volume for nothing).  It is measured again when Auto or a size is chosen in
        the 3D tab, when GL comes up, after Reload, and once the volume is released (3D off with a large
        volume, file closed).  The volume shown counts as free (memory_limit's own bytes): it is replaced.
        A limit set in the 3D tab wins over Auto."""
        import msr_volume
        ident = tuple(tuple(k) for k in keys)
        cached = self._vol_limit_cache.get(ident) if self._vol_limit_cache else None
        if cached is None:
            status = self.volume_view.memory_status() if self.volume_view is not None else {}
            ram = msr_volume.system_memory()
            auto, why = msr_volume.memory_limit(status.get("free"), status.get("own", 0), status.get("shared", False),
                                                ram, software=status.get("software", False),
                                                ram_own=status.get("ram_own", 0))
            cached = (auto, why, dict(status, ram=ram, auto_why=why))
            if status.get("gl"):   # before GL is up nothing is known about the graphics: measured again later
                if self._vol_limit_cache is None or len(self._vol_limit_cache) >= 16:
                    self._vol_limit_cache = {}
                self._vol_limit_cache[ident] = cached
        auto, why, status = cached
        if self._vol_limit_gb > 0:
            limit, why_set = msr_volume.memory_limit(override=self._vol_limit_gb * 1e9)
            return limit, why_set, auto, status
        return auto, why, auto, status

    def _shared_graphics_memory(self) -> bool:
        """The graphics use the RAM (VolumeView.memory_status's verdict: by renderer name, and AMD processors'
        graphics by the memory they report)."""
        if self.volume_view is None or self.volume_view.renderer.gl is None:
            return False
        return bool(self.volume_view.memory_status().get("shared"))

    def _make_room(self, keys: list, key: tuple) -> None:
        """Before another volume is loaded (other channels, another time point, the other plane order): drop
        the volume shown if both would not fit in the free RAM together.  Auto counts the volume shown as
        free, as the next one replaces it, but it stays on screen while the next one loads.  A change of the
        resolution only keeps it on screen (the README promises so; the two are of related sizes)."""
        import msr_volume
        shown = self.volume_view.volume if self.volume_view is not None else None
        if shown is None or not shown.channels:
            return
        old = self._vol_key
        if old is not None and tuple(key[:2]) == tuple(old[:2]) and tuple(key[3:]) == tuple(old[3:]):
            return   # the same channels and frame at another resolution
        if self._anim_saved is not None:   # an animation's time point is shown: its interactive volume is the base
            return
        stacks = [self.files[k[0]].stacks[k[1]] for k in keys if k[0] in self.files]
        s = stacks[0] if stacks else None
        if s is None:
            return
        zi = s.axes[:-2].find("Z")
        nz, ny, nx = int(s.shape[zi]), int(s.shape[-2]), int(s.shape[-1])
        fx, fy, fz = (int(f) for f in key[2])
        voxels = -(-nz // fz) * -(-ny // fy) * -(-nx // fx)
        need = voxels * sum(msr_volume.voxel_bytes(msr_volume.stack_dtype(t)) for t in stacks)
        ram = msr_volume.system_memory()   # now, with the volume shown counted as used
        shared = self._shared_graphics_memory()
        room = None
        if ram.get("available"):
            room = msr_volume.RAM_FREE_SHARE * ram["available"] / (2 if shared else 1)
        if ram.get("commit"):   # Windows: the copy and the driver's reservation of the texture
            commit_room = msr_volume.RAM_FREE_SHARE * ram["commit"] / 2
            room = commit_room if room is None else min(room, commit_room)
        if room is not None and need > room:
            cache = self._vol_limit_cache   # measured with the volume shown counted as free: still right
            self._drop_volume()   # its RAM and textures go first; the view says "Loading…" meanwhile
            self._vol_limit_cache = cache

    def _volume_memory_limit(self, gb: float) -> None:
        """Memory limit of the 3D tab: 0 = Auto (measured again now), else GB; kept between sessions."""
        self._vol_limit_gb = max(0.0, float(gb))
        self.qsettings.setValue("volume_memory_limit_gb", self._vol_limit_gb)
        self._vol_limit_cache = None
        self._vol_skip_key = None
        self._update_volume()
        self._sync_volume_resolution()
        if not self._shown_volume_keys() and self.volume_panel is not None:   # nothing shown: the row still follows
            s = self._current_stack()
            keys = None
            if s is not None and self.volume_view is not None and self.a_volume.isChecked():
                members = self._composite_members()
                keys = [k for k in members if self.comp_on.get(k, True)] or [self.cur_key]
            if keys:
                self.volume_panel.set_memory_limit(self._vol_limit_gb, *self._volume_limit(keys))
            else:
                self.volume_panel.set_memory_limit(self._vol_limit_gb, None, "", None, {})

    def _shown_volume_keys(self) -> list[tuple]:
        """(file, stack) keys of the channels of the volume in the 3D view (the interactive one), [] if none."""
        key = self._anim_saved[1] if self._anim_saved is not None else self._vol_key
        keys = [ident[0] for ident in key[0]] if key else []
        return keys if keys and keys[0][0] in self.files else []

    def _start_volume_load(self, key: tuple, keys: list, index: tuple, factor: tuple) -> None:
        import msr_volume_view
        self._stop_volume_loads()
        stacks = self.files[self.cur_key[0]].stacks
        sources = [(_stack_label(k[1], stacks[k[1]]), _frozen(stacks[k[1]]), k) for k in keys]
        limit, why = self._volume_limit(keys)[:2]
        self._make_room(keys, key)
        thread = msr_volume_view.VolumeLoadThread(sources, index, factor=factor, key=key,
                                                  reverse_z=bool(key[3]) if len(key) > 3 else False,
                                                  limit_bytes=limit, limit_why=why, bricks=True,
                                                  max_dim=self.volume_view.max_texture_size(), parent=self)
        thread.progress.connect(lambda done, total, t=thread: self._volume_progress(t, done, total))
        thread.done.connect(lambda volume, t=thread: self._volume_loaded(t, volume))
        thread.failed.connect(lambda msg, t=thread: self._volume_failed(t, msg))
        thread.finished.connect(lambda t=thread: self._volume_thread_finished(t))
        self._vol_loader = thread
        self._vol_threads.add(thread)
        self._vol_skip_key = None
        self._vol_load_mode = self._vol_resolution
        what = sources[0][0] if len(sources) == 1 else f"{len(sources)} channels"
        self._vol_load_text = f"Loading {what}…"
        # other stacks than the volume on screen: say so over it (not for another time point of the same)
        shown = [ident[0] for ident in self._vol_key[0]] if self._vol_key else []
        self._vol_load_message = shown != keys
        self.volume_panel.set_loading(self._vol_load_text, 0, len(keys) * _z_planes(stacks[keys[0][1]]))
        self.volume_view.set_message(self._vol_load_text if self._vol_load_message else None)
        self._volume_info()
        thread.start()
        self._update_actions()

    def _volume_progress(self, thread, done: int, total: int) -> None:
        if thread is not self._vol_loader:
            return
        self.volume_panel.set_loading(self._vol_load_text, done, total)
        if self._vol_load_message:
            self.volume_view.set_message(f"{self._vol_load_text} {100 * done // max(total, 1)} %")

    def _volume_loaded(self, thread, volume) -> None:
        if thread is not self._vol_loader:  # superseded or cancelled
            return
        self._vol_loader = None
        self.volume_panel.set_loading(None)
        self.volume_view.set_message(None)
        if volume is not None:
            # an animation session ends first: the new volume takes the interactive camera, channels and settings
            self._animation_volume_changing("The 3D view gets another volume.")
            self._anim_saved = self._anim_t = None    # a new interactive volume replaces any animation's
            self.volume_view.set_z_scale(self._vol_zscale.get(thread.key[0][0][0][0], 1.0))   # (per file)
            self.volume_view.set_volume(volume, self._volume_channel_settings(volume), keep_view=True)
            self._vol_key, self._vol_mode = thread.key, self._vol_load_mode
            self.volume_panel.set_volume(volume)
            self._sync_volume_resolution()
            self._sync_volume_axes()
            self._sync_volume_levels()
        self._update_actions()

    def _volume_failed(self, thread, msg: str) -> None:
        if thread is not self._vol_loader:
            return
        self._vol_loader = None
        self.volume_panel.set_loading(None)
        self._load_stopped(thread.key, f"The volume could not be loaded: {msg}")
        self._update_actions()

    def _volume_thread_finished(self, thread) -> None:
        self._vol_threads.discard(thread)
        thread.deleteLater()
        self._update_actions()

    def _stop_volume_loads(self, wait: bool = False) -> None:
        """Cancel the 3D loaders; *wait* until they have stopped (before their file closes)."""
        if self._vol_loader is not None:
            self._vol_loader = None
            self.volume_panel.set_loading(None)
            self.volume_view.set_message(None)
        for t in list(self._vol_threads):
            t.cancel()
        running = [t for t in self._vol_threads if t.isRunning()] if wait else []
        if running:
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                for t in running:
                    t.wait(30000)  # a cancelled loader stops after the plane it reads
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()

    def _cancel_volume_load(self) -> None:
        """Cancel in the 3D tab: stop loading; the same volume is not loaded again by itself."""
        thread = self._vol_loader
        self._stop_volume_loads()
        self.volume_panel.set_loading(None)
        if thread is not None:
            self._load_stopped(thread.key, "Loading was cancelled.")
        self._update_actions()

    def _load_stopped(self, key: tuple, text: str) -> None:
        """The load of *key* was cancelled or failed (*text*); it is not retried by itself.

        If it differs from the volume shown in the resolution only, that volume stays and the
        resolution goes back to its mode.  Otherwise the view is cleared (the old volume is not
        what the tree and the sliders select) and the 3D tab offers Reload.
        """
        self._vol_skip_key = key
        if self._vol_key is not None and key[:2] == self._vol_key[:2]:
            self._vol_resolution = self._vol_mode
            self.volume_panel.set_resolution(self._vol_mode)
            if key[3:] != self._vol_key[3:]:   # Flip upward scans: back to the plane order shown
                self._set_flip_upward(bool(self._vol_key[3:4] and self._vol_key[3]))
            self.volume_view.set_message(None)
            self._volume_info(f"{text} The volume stays as it was.")
            return
        self._drop_volume()
        self.volume_view.set_message(f"{text}\nReload in the 3D tab tries again.")
        self.volume_panel.show_reload(True)
        self._volume_info(text)

    def _volume_flip_upward(self, on: bool) -> None:
        """Flip upward scans in the 3D tab: kept, and the volume loaded again when its plane order changes."""
        self._set_flip_upward(on)
        self._vol_skip_key = None  # switched in the 3D tab: always tried, also after a cancel or failure
        self._update_volume()

    def _set_flip_upward(self, on: bool) -> None:
        self._vol_flip_up = bool(on)
        self.qsettings.setValue("volume_flip_upward", self._vol_flip_up)
        if self.volume_panel is not None:
            self.volume_panel.set_flip_upward(self._vol_flip_up)

    def _reload_volume(self) -> None:
        """Reload in the 3D tab, after a cancelled or failed load."""
        self._vol_skip_key = None
        self._vol_limit_cache = None   # Auto's memory limit is measured again (memory may have been freed)
        self._update_volume()

    def _drop_volume(self) -> None:
        """No volume in the 3D view, its textures freed (the 3D settings of every stack stay)."""
        if self.volume_view.volume is not None or self.volume_view.channels:
            self._animation_volume_changing("The 3D view no longer shows a volume.")
        self._anim_saved = self._anim_t = None    # also the interactive volume an animation kept
        if self.volume_view.volume is not None or self.volume_view.channels:
            self.volume_view.release()          # the textures
            self.volume_view.set_volume(None, [])
            self.volume_panel.set_volume(None)
        self._vol_key = self._vol_mode = None
        self._vol_limit_cache = None            # its memory is free again: Auto is measured anew next time

    def _enter_volume(self) -> None:
        """The 3D view in place of the 2D view, its tab, and the Z slider off."""
        before = self._spec()
        if self.view_stack.currentWidget() is not self.volume_view:
            self.view_stack.setCurrentWidget(self.volume_view)
            self._sync_scalebar_action()
            self.pixel_label.setText(VOLUME_HINT)
            self.zoom_label.hide()  # the zoom of the 2D view
        if self.tabs.indexOf(self.volume_scroll) < 0:
            i = self.tabs.indexOf(self.mosaic_scroll)
            self.tabs.insertTab(i + 1 if i >= 0 else 1, self.volume_scroll, "3D")
            if self.psf is None or self.tabs.currentWidget() is not self.psf:
                self.tabs.setCurrentWidget(self.volume_scroll)
        self._sync_z_row()
        self._sync_display_state()
        if not before.plain and self.cur_key is not None and self.arr is not None:
            self._hist_skip = 0    # the histogram now, also during playback
            self._render_frame()   # the hidden 2D frame as the plane (PNG of the Mosaic tab, histogram, Auto)
        self._processing_changed()

    def _leave_volume(self, release: bool = False) -> None:
        """Back to the 2D view without the 3D tab, loading stopped; *release* also drops the volume.

        A volume larger than KEEP_VOLUME_BYTES is dropped too; a smaller one stays (RAM and
        textures), so that switching 3D on again shows it at once.
        """
        if self.volume_view is None:
            return
        self._animation_volume_changing("The 3D view was switched off.")   # nobody would see the frames
        self._stop_volume_loads(wait=release)
        shown = self.view_stack.currentWidget() is self.volume_view
        if shown:
            self.view_stack.setCurrentWidget(self.view)
            self._sync_scalebar_action()
            self.zoom_label.show()
            if self.pixel_label.text() == VOLUME_HINT:
                self.pixel_label.setText("")
        i = self.tabs.indexOf(self.volume_scroll)
        if i >= 0:
            current = self.tabs.currentIndex() == i
            self.tabs.removeTab(i)
            if current:
                self.tabs.setCurrentIndex(0)  # the Display tab rather than whichever tab is next
        self._sync_z_row()
        if shown and self.cur_key is not None and self.arr is not None and not self._spec().plain:
            self._sync_display_state()
            self._hist_skip = 0
            self._render_frame()   # the hidden 2D view showed the plane while 3D was on (histogram too)
        if shown:
            self._processing_changed()
        volume = self.volume_view.volume
        if release or (volume is not None and volume.nbytes > KEEP_VOLUME_BYTES):
            self._drop_volume()
            self.volume_view.set_message(None)
            self.volume_panel.show_reload(False)
            self._vol_skip_key = None

    def _release_volume_of(self, key: str) -> None:
        """File *key* is about to close: stop every 3D loader and drop what the 3D view holds of it."""
        for m in self.mosaics.get(key, []):
            self._layout_versions.pop(id(m), None)
        if self.volume_view is None:
            return
        self._stop_volume_loads(wait=True)
        shown = self._vol_key is not None and any(ident[0][0] == key for ident in self._vol_key[0])
        if shown or (self.cur_key is not None and self.cur_key[0] == key):
            self._leave_volume(release=True)
        for d in (self._vol_channels, self._vol_looks):
            for k in [k for k in d if k[0] == key]:
                del d[k]
        if self._vol_limit_cache:   # Auto's measurements of its channels (the file may be opened again later)
            for k in [k for k in self._vol_limit_cache if any(ch[0] == key for ch in k)]:
                del self._vol_limit_cache[k]
        self._vol_zscale.pop(key, None)
        self.volume_panel.forget(key)   # Reset snapshots live as long as the settings above

    def _sync_scalebar_action(self) -> None:
        """Scale bar (B) checked as in the view that is shown."""
        on = self.volume_view.settings.show_scalebar if self._volume_shown() else self.view.show_scalebar
        self.a_scalebar.setChecked(bool(on))

    def _volume_look(self, k: tuple, members: list[tuple], cols: dict | None = None) -> tuple:
        """(colour, lut) of a 3D channel as stack *k* looks in 2D: composite colour, or its LUT."""
        if k in members:
            c = cols[k] if cols is not None else self._member_color(k, members)
            return (c.redF(), c.greenF(), c.blueF()), None
        lut = self._member_state(k).lut
        if lut in RAMP_LUTS:
            return tuple(float(v) / 255.0 for v in LUTS[lut][-1]), None
        return (1.0, 1.0, 1.0), lut

    def _follow_look(self, cs, look: tuple) -> bool:
        """Give a 3D channel the colour of the 2D view unless it was changed in the 3D tab; True if it changed."""
        old = self._vol_looks.get(cs.key)
        if look == old or (old is not None and (tuple(cs.color), cs.lut) != old):
            return False
        cs.color, cs.lut = look
        self._vol_looks[cs.key] = look
        return True

    def _volume_channel_settings(self, volume) -> list:
        """3D settings of the volume's channels: kept per stack while its file is open, new ones from 2D."""
        import msr_volume
        members = self._composite_members()
        cols = self._member_colors(members) if any(vc.key in members for vc in volume.channels) else None
        out = []
        for vc in volume.channels:
            k = vc.key
            look = self._volume_look(k, members, cols)
            cs = self._vol_channels.get(k)
            if cs is None:
                st = self._member_state(k)
                cs = msr_volume.ChannelSettings(name=vc.name, color=look[0], lut=look[1], key=k)
                cs.set_window(st.lo, st.hi)
                self._vol_channels[k] = cs
                self._vol_looks[k] = look
            else:
                self._follow_look(cs, look)
            out.append(cs)
        return out

    def _sync_volume_looks(self) -> None:
        """Colours of the 3D channels after a 2D LUT or composite colour change."""
        if self.volume_view is None or not self.volume_view.channels:
            return
        members = self._composite_members()
        cols = None
        changed = False
        for cs in self.volume_view.channels:
            if cs.key is not None and cs.key[0] in self.files:
                if cols is None and cs.key in members:
                    cols = self._member_colors(members)
                changed |= self._follow_look(cs, self._volume_look(cs.key, members, cols))
        if changed:
            self.volume_panel.refresh()
            self.volume_view.settings_changed()

    def _volume_info(self, error: str | None = None) -> None:
        """Renderer (or why OpenGL failed) and an error under the volume summary of the 3D tab."""
        gpu = (f"OpenGL: {self._vol_gpu}" if self._vol_gl_ok else self._vol_gpu) if self._vol_gpu else ""
        self.volume_panel.set_info("\n".join(t for t in (gpu, error) if t))

    def _volume_gl_ready(self, ok: bool, text: str) -> None:
        self._vol_gl_ok, self._vol_gpu = ok, text
        self._vol_limit_cache = None   # the graphics memory can be read now (or another context came up)
        if not ok:
            self._stop_volume_loads()
        self._volume_info()
        if ok:  # the texture size limit is known now; reloads only if it changes the downsampling
            QtCore.QTimer.singleShot(0, self._update_volume)

    def _composite_from_volume(self, on: bool) -> None:
        """The buttons of the 3D tab's composite line: all channels of this size together, or the selected one."""
        if on:
            self._all_composite_channels()
        else:
            self.a_composite.setChecked(False)

    def _volume_resolution(self, mode: str) -> None:
        self._vol_resolution = mode
        self._vol_skip_key = None  # picked in the 3D tab: always tried, also after a cancel or failure
        self._update_volume()

    def _volume_from_2d(self, i: int) -> None:
        """2D button of the 3D tab: channel *i* gets the Min / Max of its stack in the 2D view and gamma 1."""
        chans = self.volume_view.channels
        if not 0 <= i < len(chans) or chans[i].key is None or chans[i].key[0] not in self.files:
            return
        st = self._member_state(chans[i].key)
        chans[i].set_window(*self._raw_levels(st))
        chans[i].cgamma = 1.0
        self.volume_panel.refresh()
        self.volume_view.settings_changed()

    def _sync_volume_levels(self) -> None:
        """Follow 2D in the 3D tab: every 3D channel gets the 2D levels of its stack."""
        if self.volume_panel is None or not self.volume_panel.linked_to_2d():
            return
        changed = False
        for cs in self.volume_view.channels:
            if cs.key is not None and cs.key[0] in self.files:
                lo, hi = self._raw_levels(self._member_state(cs.key))
                if (cs.cmin, cs.cmax) != (lo, hi):
                    cs.set_window(lo, hi)
                    changed = True
        if changed:
            self.volume_panel.refresh()
            self.volume_view.settings_changed()

    def _volume_window_edited(self, i: int, lo: float, hi: float) -> None:
        """Follow 2D: Min / Max of 3D channel *i* edited in the 3D tab become the 2D levels of its stack.

        The 2D frame (hidden behind the 3D view) is rendered once the edits pause.
        """
        if not self.volume_panel.linked_to_2d():
            return
        chans = self.volume_view.channels
        if not 0 <= i < len(chans) or chans[i].key is None or chans[i].key[0] not in self.files:
            return
        k = chans[i].key
        st = self._member_state(k)
        if st.sd:     # the value levels, kept while the 2D view shows a standard deviation
            st.other = (float(lo), float(hi))
        else:
            st.lo, st.hi = float(lo) * st.gain, float(hi) * st.gain
        if k == self.cur_key and self.arr is not None:
            self.display.set_state(st, self._frame_integer())
        if self.cur_key is not None and k[0] == self.cur_key[0]:
            self.composite.set_levels(k[1], st.lo, st.hi)
        self._render_2d_later.start()

    def _sync_volume_axes(self) -> None:
        """The 2D histogram axis of each 3D channel's stack -> the 3D tab's transfer function."""
        if self.volume_panel is None:
            return
        states = {cs.key: self._member_state(cs.key) for cs in self.volume_view.channels
                  if cs.key is not None and cs.key[0] in self.files}
        self.volume_panel.set_axes({k: (st.x0 / st.gain, (st.x1 + 1.0) / st.gain - 1.0 if st.x0 == 0 and st.gain != 1
                                        else st.x1 / st.gain) for k, st in states.items()})

    def _sync_volume_resolution(self) -> None:
        """What Auto and Full load for the volume shown, and its mode -> the 3D tab's Resolution row."""
        if self.volume_panel is None:
            return
        keys = self._shown_volume_keys()
        if not keys:
            self.volume_panel.set_resolution_info(None, None, None)
            return
        s = self.files[keys[0][0]].stacks[keys[0][1]]
        auto = self._volume_factors(s, "auto", keys)[1]
        full, full_loaded = self._volume_factors(s, "full", keys)
        limit, why, auto_limit, status = self._volume_limit(keys)
        self.volume_panel.set_memory_limit(self._vol_limit_gb, limit, why, auto_limit, status)
        self.volume_panel.set_resolution_info(auto, full_loaded, self._vol_mode, tuple(full) != tuple(full_loaded))

    def _volume_z_scale(self, k: float) -> None:
        """Z scale of the 3D tab: kept for the file of the volume shown (its next volumes get it too)."""
        keys = self._shown_volume_keys()
        old = self._vol_zscale.get(keys[0][0], 1.0) if keys else 1.0
        win, view = self.animation_window, self.volume_view
        active = win is not None and getattr(win, "session_active", lambda: False)()
        if active and old != k and view is not None:
            # the session's camera is for the old z scale: end it there, then rescale the restored
            # camera, so x and y keep their size and place as without an animation
            view.set_z_scale(old)
            self._animation_volume_changing("The z scale of the 3D view changed.")
            view.set_z_scale(k)
        else:
            self._animation_volume_changing("The z scale of the 3D view changed.")
        if keys:
            if k == 1.0:
                self._vol_zscale.pop(keys[0][0], None)
            else:
                self._vol_zscale[keys[0][0]] = float(k)

    def _render_volume_image(self) -> QtGui.QImage | None:
        """Full-quality image of the 3D view with its overlays, or None (after a message)."""
        if self.volume_view.volume is None:
            QtWidgets.QMessageBox.information(self, APP_NAME, "The volume is not loaded yet.")
            return None
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            img, error = self.volume_view.render_image(), None
        except RuntimeError as exc:
            img, error = None, str(exc)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if error:
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Could not render the 3D view:\n\n{error}")
        return img

    def _copy_volume_image(self) -> None:
        img = self._render_volume_image()
        if img is not None:
            QtWidgets.QApplication.clipboard().setImage(img)
            self.statusBar().showMessage(f"3D view copied to the clipboard ({img.width()} × {img.height()} px)", 5000)

    def _save_volume_png(self) -> None:
        """Save view as PNG while the 3D view is shown: the rendered view with its overlays.

        The file is named after the volume shown, which differs from the selection while
        another stack or time point loads.
        """
        named = self._volume_stem()
        if named is None:
            QtWidgets.QMessageBox.information(self, APP_NAME, "The volume is not loaded yet.")
            return
        msr, stem = named
        start = os.path.join(self.qsettings.value("export_dir", os.path.dirname(msr.path)), f"{stem}_3d.png")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save 3D view as PNG", start, "PNG image (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        img = self._render_volume_image()
        if img is not None and not img.save(path):
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Could not write {path}")

    def _volume_stem(self) -> tuple | None:
        """(file, name stem) of the volume shown in 3D: file, stack (or composite) and frame; None if none."""
        keys = [ident[0] for ident in self._vol_key[0]] if self._vol_key else []   # (file, stack) of each channel
        if self.volume_view is None or self.volume_view.volume is None or not keys or keys[0][0] not in self.files:
            return None
        msr = self.files[keys[0][0]]
        pos = keys[0][1]
        s = msr.stacks[pos]
        part = ("composite" if len(keys) > 1 else
                _file_part(pos, s) if isinstance(s, mm.MosaicStack) else f"S{pos + 1}")
        frame_txt = "_".join(f"{a}{i + 1}" for a, i in self._vol_key[1])
        return msr, f"{mr.file_stem(msr.path)}_{part}{'_' + frame_txt if frame_txt else ''}"

    # -- 360° video ----------------------------------------------------------------------

    def open_turntable(self) -> None:
        """View ▸ 360° video of the 3D view… (or 360° video… in the 3D tab): a small dialog, then one full turn
        of the view as it is now rendered into a file (msr_turntable), without the animation window."""
        if self._turntable is not None:
            return
        if not self._volume_shown() or self.volume_view is None or self.volume_view.volume is None:
            QtWidgets.QMessageBox.information(self, APP_NAME, "The 360° video needs a volume in the 3D view: "
                                              "select a z-stack and switch on View ▸ 3D view (3).")
            return
        aw = self.animation_window
        if aw is not None and getattr(aw, "rendering", False):
            QtWidgets.QMessageBox.information(self, APP_NAME, "An animation is being rendered from the 3D view; "
                                              "start the 360° video when it is done.")
            return
        self.frames.stop()   # playback would show other volumes during the render
        if aw is not None and aw.session_active():
            aw.pause()       # a running preview would turn the view under the video
        try:
            import msr_turntable as mt
        except Exception as exc:   # a broken file next to the viewer: say so instead of failing
            QtWidgets.QMessageBox.warning(self, APP_NAME, f"The 360° video could not be loaded:\n\n"
                                          f"{type(exc).__name__}: {exc}")
            return
        view = self.volume_view
        dpr = view.devicePixelRatioF()
        size = (round(view.width() * dpr), round(view.height() * dpr))
        named = self._volume_stem()
        msr, stem = named if named is not None else (None, "volume")
        folder = self.qsettings.value("turntable_dir", "") or self.qsettings.value(
            "export_dir", os.path.dirname(msr.path) if msr is not None else "")
        dlg = mt.TurntableDialog(self, size, os.path.join(folder, f"{stem}_360.mp4"), self.qsettings, view)
        self._turntable_dialog = dlg
        try:
            accepted = dlg.exec_() == QtWidgets.QDialog.Accepted
            options = dlg.options() if accepted else None
        finally:
            self._turntable_dialog = None
            dlg.deleteLater()      # with its preview: no volume kept alive
        if not accepted:
            return
        try:
            r = mt.TurntableRenderer(view, options, self)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"The 360° video cannot be written:\n\n"
                                           f"{type(exc).__name__}: {exc}")
            return
        self._turntable = r
        r.finished.connect(lambda error, cancelled, r=r: self._turntable_done(r, error, cancelled))
        r.start(self)

    def _turntable_done(self, r, error: str, cancelled: bool) -> None:
        self._turntable = None
        text = r.summary(cancelled)
        if error:
            QtWidgets.QMessageBox.critical(self, APP_NAME, text)
        else:
            self.statusBar().showMessage(text, 15000)
        r.deleteLater()

    # -- 3D animation -------------------------------------------------------------------

    def open_animation(self) -> None:
        """View ▸ 3D animation… (or Animate… in the 3D tab): the animation window; the 3D view is switched on."""
        if not self._volume_shown():
            s = self._current_stack()
            if s is None or _z_planes(s) < 2:
                QtWidgets.QMessageBox.information(self, APP_NAME, "The 3D animation needs a z-stack in the 3D "
                                                  "view: select one and switch on View ▸ 3D view (3).")
                return
            self.a_volume.setChecked(True)
            if not self._volume_shown():   # the 3D view could not be made (a message said why)
                return
        if self.animation_window is None:
            try:
                import msr_animation_ui
            except Exception as exc:   # also a broken file next to the viewer: say so instead of failing
                QtWidgets.QMessageBox.warning(self, APP_NAME, "The 3D animation could not be loaded "
                                              "(msr_animation.py and msr_animation_ui.py belong next to "
                                              f"msr_viewer.py):\n\n{type(exc).__name__}: {exc}")
                return
            win = msr_animation_ui.AnimationWindow(self)
            win.destroyed.connect(self._animation_window_gone)
            self.animation_window = win
        self.animation_window.show()
        self.animation_window.raise_()
        self.animation_window.activateWindow()

    def _animation_window_gone(self, *_) -> None:
        self.animation_window = None

    def _animation_volume_changing(self, why: str) -> None:
        """The 3D view is about to get another volume of the host (not the animation's own time points),
        to be hidden or to be emptied: an animation session ends first (the window restores the interactive
        camera, channels, settings and time point; a rendering stops).  A 360° preview stops too (the view
        gets its camera back first, so a volume that keeps the view does not keep the preview's turn)."""
        dlg = self._turntable_dialog
        if dlg is not None and dlg.preview is not None and dlg.preview.playing:
            try:
                dlg.preview.stop("The preview stopped: " + why[:1].lower() + why[1:])
            except Exception:
                traceback.print_exc()
        win = self.animation_window
        if win is None:
            return
        try:
            win.host_volume_changing(why)
        except Exception:   # the viewer's own change must happen anyway
            traceback.print_exc()

    # The host protocol of msr_animation_ui.AnimationWindow: besides volume_view and volume_panel,
    # the methods below.  The window edits the view's channels, settings and camera itself.

    def animation_channels(self) -> list:
        """The 3D view's ChannelSettings, as rendered (the window edits them in place)."""
        return self.volume_view.channels if self.volume_view is not None else []

    def animation_view_shown(self) -> bool:
        """True while the 3D view is shown (a hidden one may keep a small volume, but frames would be invisible)."""
        return self._volume_shown()

    def animation_render_settings(self):
        """The 3D view's RenderSettings (live)."""
        if self.volume_view is None:
            import msr_volume
            return msr_volume.RenderSettings()
        return self.volume_view.settings

    def _animation_volume(self):
        """The interactive volume of the 3D view (also while an animation shows another time point)."""
        if self._anim_saved is not None:
            return self._anim_saved[0]
        return self.volume_view.volume if self.volume_view is not None else None

    def _animation_stack(self) -> mr.DataStack | None:
        keys = self._shown_volume_keys()
        return self.files[keys[0][0]].stacks[keys[0][1]] if keys else None

    def animation_timepoints(self) -> int:
        """Number of time points (T) of the stacks of the 3D view; 1 without T."""
        s = self._animation_stack()
        ti = s.axes[:-2].find("T") if s is not None else -1
        return int(s.shape[ti]) if ti >= 0 else 1

    @staticmethod
    def _key_timepoint(key) -> int:
        """Time point (1-based) of a 3D load key; 1 without T."""
        return next((int(i) + 1 for a, i in key[1] if a == "T"), 1) if key else 1

    def animation_current_timepoint(self) -> int:
        """Time point (1-based) of the volume in the 3D view."""
        if self._anim_t is not None:
            return self._anim_t
        return self._key_timepoint(self._anim_saved[1] if self._anim_saved is not None else self._vol_key)

    def animation_load_timepoint(self, t: int):
        """Volume of time point *t* (1-based, clamped to 1..T) of the same stacks at the same resolution, shown
        in the 3D view with the same channel settings and camera; None if there is no volume or it cannot be read.

        Synchronous (may take seconds), with the lighting normals of the lit channels: preview and scrubbed
        frames are lit and shadowed like rendered ones.  The interactive volume stays in memory until
        animation_restore().
        """
        view = self.volume_view
        s = self._animation_stack()
        if view is None or view.volume is None or s is None:
            return None
        t = min(max(int(round(t)), 1), self.animation_timepoints())
        if self._anim_saved is None:
            self._anim_saved = (view.volume, self._vol_key)
        base, key = self._anim_saved
        if t == self._key_timepoint(key):
            volume = base
        elif t == self._anim_t:
            volume = view.volume
        else:
            import msr_volume
            keys = self._shown_volume_keys()
            stacks = self.files[keys[0][0]].stacks
            others = dict(key[1])
            index = tuple(t - 1 if a == "T" else 0 if a == "Z" else others.get(a, 0) for a in s.axes[:-2])
            sources = [(_stack_label(k[1], stacks[k[1]]), _frozen(stacks[k[1]]), k) for k in keys]
            if view.volume is not base:
                # the previous time point goes first (its RAM and textures): with the base volume kept for the
                # interactive view, two volumes are in memory at a time, not three.  The view gets the base
                # back (the same box: camera, crop box and its history stay) without its textures; nothing
                # is drawn before the next time point replaces it (the load is synchronous).
                view.set_volume(base, view.channels, keep_view=True)
                self.volume_panel.volume = base
                view.release_textures()
                self._anim_t = None
            short = self._timepoint_memory_short(base)
            if short:
                self._timepoint_failed(view, base, f"Time point {t} was not loaded: {short}")
                return None
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                # base.factor is already capped by the memory limit it was loaded with: no cap again
                volume = msr_volume.load_volume(sources, index, factor=tuple(base.factor),
                                                reverse_z=bool(getattr(base, "reversed_z", False)),
                                                limit_bytes=2 ** 62)
            except Exception as exc:   # the window carries on without it
                self._timepoint_failed(view, base, f"Time point {t} could not be loaded: {exc}")
                return None
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            capped = next((p for p in (base.note or "").split("; ") if p.startswith("binned further (capped)")), "")
            if capped and capped not in (volume.note or ""):   # binned like the base: the notice says why
                volume.note = "; ".join(p for p in (volume.note, capped) if p)
            if self.statusBar().currentMessage().startswith("Time point "):   # an earlier time point's failure
                self.statusBar().clearMessage()
        if view.volume is not volume:
            view.set_volume(volume, view.channels, keep_view=True)
            self.volume_panel.set_volume(volume)
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            view.compute_lighting()   # not in the background as for the interactive view
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._anim_t = t
        return volume

    def _timepoint_memory_short(self, base) -> str:
        """Why another time point of *base*'s size does not fit in the free RAM now ("" if it does or the RAM is
        unknown): its copy in the RAM (with shared graphics memory its texture too), on Windows also the commit
        charge (the copy and the driver's reservation of the texture)."""
        import msr_volume
        ram = msr_volume.system_memory()
        # the data and, for lit channels, the lighting normals computed right after the load
        need = int(base.nbytes) + sum(int(c.gradient.nbytes) for c in base.channels
                                      if getattr(c, "gradient", None) is not None)
        shared = self._shared_graphics_memory()
        avail, commit = ram.get("available"), ram.get("commit")
        if avail and avail * 0.9 < need * (2 if shared else 1):
            return (f"it needs {msr_volume.gigabytes(need * (2 if shared else 1))} of RAM, "
                    f"{msr_volume.gigabytes(avail)} are free")
        if commit and commit * 0.9 < 2 * need:
            return f"it needs {msr_volume.gigabytes(2 * need)} of memory, {msr_volume.gigabytes(commit)} are free"
        return ""

    def _timepoint_failed(self, view, base, text: str) -> None:
        """A time point could not be loaded: the view shows the base volume (uploaded again at the next frame),
        and the status bar says why."""
        if view.volume is not base:
            view.set_volume(base, view.channels, keep_view=True)
        self.volume_panel.set_volume(base)
        self._anim_t = self._key_timepoint(self._anim_saved[1]) if self._anim_saved is not None else None
        self.statusBar().showMessage(text, 10000)

    def animation_restore(self) -> None:
        """Back to the interactive volume after an animation showed other time points (the window restores
        channels, settings and camera)."""
        saved, self._anim_saved, self._anim_t = self._anim_saved, None, None
        view = self.volume_view
        if view is None:
            return
        if saved is not None and view.volume is not saved[0] and self._vol_key == saved[1]:
            view.set_volume(saved[0], view.channels, keep_view=True)
            self.volume_panel.set_volume(saved[0])
        self.animation_after_frame()

    def animation_voxel_um(self) -> tuple[float, float, float]:
        """(x, y, z) voxel size of the source data, before binning (3Dscript's voxel-index properties)."""
        v = self._animation_volume()
        return tuple(float(x) for x in v.source_voxel) if v is not None else (1.0, 1.0, 1.0)

    def animation_source_shape(self) -> tuple[int, int, int]:
        """(W, H, D): voxels of the source data in x, y and z, before binning."""
        v = self._animation_volume()
        if v is None:
            return 1, 1, 1
        d, h, w = (int(n) for n in v.source_shape)
        return w, h, d

    def animation_after_frame(self) -> None:
        """A frame was applied to the 3D view: its tab and the scale bar's check mark follow."""
        if self.volume_panel is not None:
            self.volume_panel.refresh()
        if self._volume_shown():
            self._sync_scalebar_action()

    # -- panels ---------------------------------------------------------------------

    @staticmethod
    def _file_sections(msr: mr.MSRFile):
        first = msr.stacks[0] if msr.stacks else None
        stacks = ("Stacks", [(_stack_label(i, s), " · ".join(x for x in (s.channel_id, _shape_text(s), s.time) if x))
                             for i, s in enumerate(msr.stacks)])
        warnings = ("Warnings", [(str(i + 1), w) for i, w in enumerate(msr.warnings)])
        if isinstance(msr, mt.ImportedFile):
            tiff = isinstance(msr, mt.TIFFFile)
            rows = [("Path", msr.path),
                    ("Size", f"{os.path.getsize(mr._fs_path(msr.path)) / 1e6:.1f} MB"),
                    ("Format", msr.version),
                    ("Software", msr.software),
                    ("Image series", msr.series_count)]
            if msr.page_count is not None:
                rows.append(("Pages", msr.page_count))
            rows += [("Stacks", len(msr.stacks)),
                     ("Metadata", ", ".join(msr.metadata) or ("TIFF tags only" if tiff else "")),
                     (msr.properties_label, len(msr.properties))]
            return [("File", rows), stacks, warnings]
        comp = msr.compression
        mosaics = [s for s in msr.stacks if isinstance(s, mm.MosaicStack)]
        rows = [("Path", msr.path),
                ("Size", f"{os.path.getsize(mr._fs_path(msr.path)) / 1e6:.1f} MB"),
                ("Compression", f"zlib ('spc' container), {comp['inflated_bytes'] / 1e6:.1f} MB inflated "
                                "into a temporary file" if comp else "none"),
                ("Format version", msr.version),
                ("Software", first.meta.get("VersionNr") if first else ""),
                ("Data stacks", len(msr.stacks) - len(mosaics)),
                ("Mosaics", ", ".join(s.mosaic.title for s in mosaics)),
                ("Display views", len(msr.views)),
                ("Global settings", len(msr.properties))]
        sections = [("File", rows)]
        for ps in msr.property_sets:
            sections.append((f"Workspace '{ps.get('propset_label', '')}'",
                             [("Autosave prefix", ps.get("seq_autosave_prefix")), ("Id", ps.get("propset_id")),
                              ("Settings", len(ps.get("properties", {})))]))
        return sections + [stacks, warnings]

    @staticmethod
    def _stack_sections(msr: mr.MSRFile, s: mr.DataStack, pos: int):
        m = s.meta
        px, py = s.pixel_size
        fov = [s.axis_info(a) for a in "XY"]
        dt = s.time_increment if "T" in s.axes else None
        tiff = isinstance(s, mt.ImportedStack)
        acq = [("Source", s.source), ("Channel ID", s.channel_id), ("Acquired", m.get("Creation Date", s.time)),
               ("Instrument mode", m.get("Instrument Mode")), ("Measurement mode", m.get("Measurement Mode"))]
        if tiff:
            frames = {"Z": "Z slices", "T": "time points"}.get(s.assumed)
            acq += [("Image series", f"{s.series + 1} of {msr.series_count}" + (f"  ({s.name})" if s.name else "")),
                    ("Frames", f"taken as {frames} (the file has no axis information; Tools ▸ Calibration)"
                     if frames else "")]
        else:
            acq.append(("Workspace", f"S{pos + 1} (element {s.index} of the stack array)"))
        rec_px = _as_recorded(s).pixel_size[0] if getattr(s, "recorded", None) else None
        geo = [("Axes", " × ".join(f"{n} {a}" for a, n in zip(s.axes, s.shape))),
               ("Data type", s.dtype),
               ("Pixel size", f"{px:.4g} × {py:.4g} µm" if px and py
                else "unknown (set by hand)" if rec_px
                else "not in the file" + (" (Tools ▸ Calibration)" if tiff else "")),
               ("Field of view", f"{abs(fov[0]['length']):.4g} × {abs(fov[1]['length']):.4g} µm" if px and py and all(fov)
                else "")]
        if dt:
            geo.append(("Frame interval", f"{dt * 1000:.3f} ms ({1 / dt:.2f} fps)"))
        if len(s.timestamps) > 1:
            geo.append(("Duration", f"{s.timestamps[-1] - s.timestamps[0]:.3f} s "
                                    f"(first frame at {s.timestamps[0]:.3f} s)"))
        if "Z" in s.axes and s.step("Z"):
            geo.append(("Z step", f"{s.step('Z'):.4g} {(s.axis_info('Z') or {}).get('unit') or 'µm'}"))
        zs = getattr(s, "z_scan", None) if "Z" in s.axes else None
        if zs:   # the axis config: device, range and direction (ImSpector counts z downward: z > 0 = focus down)
            rng = (f"{zs['start']:g} → {zs['end']:g} µm" if zs["start"] is not None and zs["end"] is not None
                   else f"{zs['length']:g} µm" if zs["length"] is not None else "")
            way = ("scanned downward" if (zs["length"] or 0) > 0 else "scanned upward" if (zs["length"] or 0) < 0
                   else "")
            geo.append(("Z scan", ", ".join(t for t in (zs["device"], rng + (f" ({way})" if way else ""),
                                                          f"{zs['steps']} planes" if zs["steps"] else "") if t)))
        if _recorded_text(s):
            geo.append(("Calibration", f"set by hand (Tools ▸ Calibration); recorded: {_recorded_text(s)}"))
        geo += [("Dimension labels", ", ".join(s.labels)),
                ("Dimension lengths", ", ".join(f"{v:g}" for v in s.lengths)),
                ("Units", ", ".join(u or "–" for u in s.units))]
        obj = [("Objective", m.get("ObjectiveID")), ("NA", m.get("ObjectiveNA")),
               ("Immersion", m.get("ObjectiveImmersion"))]
        disp = []
        if s.view is not None and s.view.lut:
            disp = [("Display range", f"{s.view.lut[0]:g} – {s.view.lut[1]:g}"),
                    ("Zoom in ImSpector", f"{s.view.header.get('zoom', 0):.3g}")]
        cam = []
        if s.camera_stamp:
            cam = [("First frame (camera clock)", s.camera_stamp["time"]),
                   ("Camera image counter", s.camera_stamp["image_counter"]),
                   ("Note", "the first 14 pixels of each frame hold this BCD time stamp")]
        user = [(k, v) for k, v in m.items() if k in ("First Name", "Last Name", "Email", "Institution",
                                                        "Group", "Description", "Rating")]
        if isinstance(s, mm.MosaicStack):
            mo = s.mosaic
            acq[-1] = ("Workspace", f"fused from {len(mo.tiles)} stacks: "
                                    + ", ".join(f"S{t.pos + 1}" for t in mo.tiles))
            mos = [(k[len("Mosaic "):].capitalize() if k != "Mosaic" else "Tiles", v)
                   for k, v in m.items() if k.startswith("Mosaic")]
            f = [("Path", msr.path), ("Pixel data", "composed from the tiles when shown or saved"),
                 ("Size when saved", f"{s.nbytes / 1e6:.2f} MB"), ("Settings", "snapshot of the first tile")]
            return [("Acquisition", acq), ("Mosaic", mos), ("Geometry", geo), ("Objective", obj),
                    ("User", user), ("File", f)]
        if tiff:
            f = [("Path", msr.path), ("Format", msr.version),
                 ("Pixel data", s.access + (f" (offset {s.data_offset:,} bytes)" if s.access == "memory-mapped" else "")),
                 ("Pixel data size", f"{s.nbytes / 1e6:.2f} MB"),
                 (s.settings_label, len(s.properties) if s.properties else "")]
        else:
            f = [("Path", msr.path), ("Pixel data offset", f"{s.data_offset:,} bytes"),
                 ("Pixel data size", f"{s.nbytes / 1e6:.2f} MB"), ("Settings in snapshot", len(s.properties)),
                 ("Header parse", s.parse_mode)]
        shown = {"ObjectiveID", "ObjectiveNA", "ObjectiveImmersion", "Creation Date", "Instrument Mode",
                 "Measurement Mode", "Objective", "NA", "Immersion"}
        details = ([(k, v) for k, v in m.items() if k not in shown and v not in ("", None)]
                   if isinstance(s, mf.FormatStack) else [])
        return [("Acquisition", acq), ("Geometry", geo), ("Objective", obj), ("Acquisition settings", details),
                ("ImSpector display", disp), ("PCO camera", cam), ("User", user), ("File", f)]

    @staticmethod
    def _setting_sources(msr: mr.MSRFile, s: mr.DataStack | None):
        sources = []
        stacks = [(f"{_stack_label(i, t)}  ({', '.join(x for x in (t.channel_id, t.time) if x) or t.source})",
                   t.properties) for i, t in enumerate(msr.stacks)]
        if isinstance(msr, mt.ImportedFile):
            # TIFF stacks have ImSpector settings only when the file is an msr_reader export; stacks of other
            # formats have the metadata of their image series
            first = [x for t, x in zip(msr.stacks, stacks) if t is s and t.properties]
            others = [x for t, x in zip(msr.stacks, stacks) if t is not s and t.properties]
            return first + [(msr.properties_title, msr.properties)] + others
        if s is not None:
            pos = msr.stacks.index(s)
            sources.append(stacks[pos])
            sources += [x for i, x in enumerate(stacks) if i != pos]
        sources.append(("Global settings  (file)", msr.properties))
        for ps in msr.property_sets:
            sources.append((f"Workspace '{ps.get('propset_label', '')}'  (property set)", ps.get("properties", {})))
        if s is None:
            sources += stacks
        return sources

    # -- export -------------------------------------------------------------------

    def _run_task(self, fn, on_done, what: str) -> None:
        task = Task(fn, self)
        self.tasks.add(task)
        task.done.connect(on_done)
        task.failed.connect(lambda msg: QtWidgets.QMessageBox.critical(self, APP_NAME, f"{what} failed:\n\n{msg}"))
        task.finished.connect(lambda: (self.tasks.discard(task), self._update_actions()))
        self._update_actions()
        task.start()

    def _done_box(self, text: str, details: str, folder: str, warn: bool = False) -> None:
        icon = QtWidgets.QMessageBox.Warning if warn else QtWidgets.QMessageBox.Information
        box = QtWidgets.QMessageBox(icon, APP_NAME, text, parent=self)
        if details:
            box.setDetailedText(details)
        open_btn = box.addButton("Open folder", QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Ok)
        box.exec_()
        if box.clickedButton() is open_btn:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))

    def export_file(self, imagej: bool) -> None:
        key = self._current_file_key()
        if key is None:
            return
        msr = self.files[key]
        if isinstance(msr, mt.ImportedFile):  # whole-file export is for .msr files
            return
        start = self.qsettings.value("export_dir", os.path.dirname(msr.path))
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Export into folder (a '<name>_tiff' subfolder will be created)", start)
        if not folder:
            return
        self.qsettings.setValue("export_dir", folder)
        path, lines = msr.path, []
        out = os.path.join(folder, mr.file_stem(path) + "_tiff")
        # the fused mosaics as they are shown now (copies fixed to this layout); the channels of one mosaic placed
        # alike (same tiles and placement, other detectors) go into one multi-channel file, as their tiles do
        groups = _mosaic_export_groups(list(enumerate(msr.stacks)))
        mosaics = [(f"M{n:02d}_{_file_part_many(g)}_{g[0][1].mosaic.blend}" + (".tif" if imagej else ".ome.tif"),
                    [_frozen(s) for _, s in g]) for n, g in enumerate(groups, 1)]

        def work():
            written = mr.export(path, folder, imagej=imagej, log=lines.append, msr=msr)  # no second inflate
            for name, stacks in mosaics:
                try:   # as mr.export does for the tiles: one file that cannot be written does not stop the rest
                    rec = mr.export_group(msr, stacks, os.path.join(out, name), imagej=imagej)
                except (ValueError, OSError) as exc:
                    lines.append(f"  ERROR {name}: {exc}")
                    continue
                titles = ", ".join(s.mosaic.title for s in stacks)
                lines.append(f"  -> {name}  ({titles}, {stacks[0].meta.get('Mosaic layout')}) "
                             f"axes={rec['axes']} shape={'x'.join(map(str, rec['shape']))}")
                written.append(rec)
            return written

        def done(written):
            failed = sum(line.lstrip().startswith("ERROR") for line in lines)
            text = f"Exported {len(written)} image file(s) + metadata.json to\n{out}"
            if failed:   # the reasons are in the details; the box must not read as a success
                text += f"\n\n{failed} file(s) could not be written: see Show Details."
            self._done_box(text, "\n".join(lines), out, warn=bool(failed))

        self._run_task(work, done, "Export")

    def _saved_channels(self) -> list[tuple]:
        """What Save TIFF writes: while Composite is on, its ticked channels (as shown: a stitched mosaic composite
        as one multi-channel file), else the stack shown."""
        if self.cur_key is None:
            return []
        stack = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        if "C" in stack.axes:   # channels of its own: no further channel axis in one file
            return [self.cur_key]
        members = [k for k in self._composite_members() if self.comp_on.get(k, True)]
        return members or [self.cur_key]   # one ticked: that one, as the view shows it (also when not the current)

    def save_stack(self) -> None:
        """File ▸ Save current stack (Ctrl+S), the toolbar's Save TIFF and the Mosaic tab's Save TIFF: the stack shown,
        or the channels of the composite in one multi-channel file while Composite is on."""
        if self.cur_key is None or self.center.currentWidget() is not self.viewer_page:
            return
        msr = self.files[self.cur_key[0]]
        keys = self._saved_channels()
        stacks = [msr.stacks[p] for _, p in keys]
        s = stacks[0]
        # what is shown at the click, fixed now: a registration that ends while the dialog is open must not change it
        frozen = [_frozen(t) for t in stacks]
        stem = mr.file_stem(msr.path)
        name = f"{stem}_{_file_part_many([(p, msr.stacks[p]) for _, p in keys])}.ome.tif"
        start = os.path.join(self.qsettings.value("export_dir", os.path.dirname(msr.path)), name)
        title = (f"Save composite ({len(stacks)} channels)" if len(stacks) > 1 else
                 "Save mosaic" if isinstance(s, mm.MosaicStack) else "Save stack")
        filters, flt = "OME-TIFF (*.ome.tif);;ImageJ TIFF (*.tif)", ""
        while True:
            path, flt = QtWidgets.QFileDialog.getSaveFileName(self, title, start, filters, flt)
            if not path:
                return
            imagej = flt.startswith("ImageJ")
            dtype = np.result_type(*[np.dtype(t.dtype) for t in stacks])   # what export_group writes
            if imagej and dtype.char not in "BHhf":   # tifffile's ImageJ writer: uint8, uint16, int16, float32
                QtWidgets.QMessageBox.information(
                    self, title, f"ImageJ TIFF holds 8-bit, 16-bit or 32-bit float data, not {dtype.name}.\n"
                                 "Save it as OME-TIFF, which keeps the data as it is.")
                start, flt = path, "OME-TIFF (*.ome.tif)"
                continue
            chosen = path   # the name the dialog checked for overwriting
            path = re.sub(r"(\.ome)?\.tiff?$", "", path, flags=re.I) + (".tif" if imagej else ".ome.tif")
            fs, fs_chosen = mr._fs_path(path), mr._fs_path(chosen)
            if not os.path.exists(fs) or (os.path.exists(fs_chosen) and os.path.samefile(fs, fs_chosen)):
                break
            # the extension that goes with the type names another file than the one the dialog asked about
            if QtWidgets.QMessageBox.warning(
                    self, title, f"{os.path.basename(path)} already exists.\nDo you want to replace it?",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No) == QtWidgets.QMessageBox.Yes:
                break
            start = path   # No: back to the dialog, at that name, as the dialog's own question does
        self.qsettings.setValue("export_dir", os.path.dirname(path))
        names = ", ".join(_stack_label(p, msr.stacks[p]) for _, p in keys)
        self._run_task(lambda: mr.export_group(msr, frozen, path, imagej=imagej),
                       lambda rec: self._done_box(
                           f"Saved {os.path.basename(path)}\n"
                           + (f"{len(frozen)} channels: {names}\n" if len(frozen) > 1 else "")
                           + f"axes {rec['axes']}, shape {' × '.join(map(str, rec['shape']))}", "",
                           os.path.dirname(path)), "Saving")

    def save_png(self) -> None:
        """Save view as PNG: the 3D view while it is shown, else the 2D frame."""
        if self._volume_shown():
            self._save_volume_png()
        else:
            self._save_2d_png()

    def _image_2d(self) -> QtGui.QImage | None:
        """The current 2D frame (or composite) as shown, at full resolution of the (binned) frame: LUT, levels, gamma,
        cut to the crop rectangle, with the scale bar and (File ▸ Time / z stamp) the frame's time or z position.
        What Save view as PNG writes and Copy view puts on the clipboard."""
        if self.frame is None or self.cur_key is None or self.arr is None:
            return None
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        st = self._member_state(self.cur_key)
        members = self._composite_members()
        if members:     # the composite as shown, each channel cut to the crop rectangle
            layers, mappers = self._composite_layers(members, self.frames.index())
            rgb = composite_rgb([(self._cropped(layer[0]),) + tuple(layer[1:]) for layer in layers], mappers)
            img = rgb_to_qimage(rgb if rgb is not None else np.zeros(self._cropped(self.frame).shape + (3,), np.uint8))
        else:
            img = rgb_to_qimage(render_rgb(self._cropped(self.frame), st.lo, st.hi, st.lut, self.mapper, st.gamma))
        px = s.pixel_size[0]
        stamp = self._frame_stamp() if self.a_stamp.isChecked() else ""
        return paint_overlays(img, px * self._bin_factor() if px else None, self.view.unit, self.view.show_scalebar,
                              stamp or None)

    def _frame_stamp(self) -> str:
        """The current frame's position for a saved image: "t = 12.345 s   z = 3.2 µm", a window as a range,
        a projection over all planes as e.g. "max Z" ("" for a single image)."""
        if self.cur_key is None or self.cur_key[0] not in self.files:
            return ""
        s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
        spec, idx, parts = self._spec(), self.frames.index(), []
        for i, (a, n) in enumerate(zip(s.axes[:-2], s.shape[:-2])):
            if n < 2 or a not in "TZ" or i >= len(idx):
                continue
            p = spec.projection_on(i)
            if p is not None and p.window <= 0:
                parts.append(f"{mp.PROJECTION_SHORT[p.mode]} {a}")
                continue
            lo, hi = mp.window_bounds(idx[i], n, p.window) if p is not None else (idx[i], idx[i] + 1)
            if a == "T":
                ts = mv.frame_times(s, "T", n)
                if ts is None:
                    parts.append(f"T {lo + 1}" if hi - lo == 1 else f"T {lo + 1}–{hi}")
                elif hi - lo == 1:
                    parts.append(f"t = {ts[lo] - ts[0]:.3f} s")
                else:
                    parts.append(f"t = {ts[lo] - ts[0]:.3f}–{ts[hi - 1] - ts[0]:.3f} s")
            else:
                dz = s.step("Z")
                unit = (s.axis_info("Z") or {}).get("unit") or "µm"
                if not dz:
                    parts.append(f"Z {lo + 1}" if hi - lo == 1 else f"Z {lo + 1}–{hi}")
                elif hi - lo == 1:
                    parts.append(f"z = {lo * dz:.3g} {unit}")
                else:
                    parts.append(f"z = {lo * dz:.3g}–{(hi - 1) * dz:.3g} {unit}")
        return "   ".join(parts)

    def _toggle_stamp(self, on: bool) -> None:
        self.qsettings.setValue("png_stamp", bool(on))

    def copy_view(self) -> None:
        """Copy view (Ctrl+C): the 3D view while it is shown, else the 2D frame as Save PNG writes it."""
        if self._volume_shown():
            self._copy_volume_image()
            return
        img = self._image_2d()
        if img is None:
            return
        QtWidgets.QApplication.clipboard().setImage(img)
        self.statusBar().showMessage(f"Copied the view ({img.width()} × {img.height()} px) to the clipboard", 4000)

    def _save_2d_png(self) -> None:
        """The current 2D frame (or composite) with its LUT and scale bar, at full resolution."""
        img = self._image_2d()
        if img is None:
            return
        msr = self.files[self.cur_key[0]]
        pos = self.cur_key[1]
        s = msr.stacks[pos]
        members = self._composite_members()
        stem = mr.file_stem(msr.path)
        spec = self._spec()
        projected = {p.axis for p in spec.projections if p.window <= 0}
        frame_txt = "_".join(f"{a}{i + 1}" for k, (a, i) in enumerate(zip(s.axes[:-2], self.frames.index()))
                             if k not in projected)
        tag = mp.file_tag(mp.FrameSpec(spec.projections, self._bin_factor(), spec.bin_mode), s.axes[:-2],
                          tuple(s.shape[:-2]))
        gamma = self._member_state(self.cur_key).gamma if not members else None
        if gamma is not None and abs(gamma - 1.0) > 1e-9:
            tag = f"{tag}_gamma{gamma:g}" if tag else f"gamma{gamma:g}"
        frame_txt = "_".join(t for t in (tag, frame_txt) if t)
        part = "composite" if members else (_file_part(pos, s) if isinstance(s, mm.MosaicStack) else f"S{pos + 1}")
        name = f"{stem}_{part}{'_' + frame_txt if frame_txt else ''}.png"
        start = os.path.join(self.qsettings.value("export_dir", os.path.dirname(msr.path)), name)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save view as PNG", start, "PNG image (*.png)")
        if path:
            if not path.lower().endswith(".png"):
                path += ".png"
            if not img.save(path):
                QtWidgets.QMessageBox.critical(self, APP_NAME, f"Could not write {path}")

    def export_timestamps(self) -> None:
        if self.cur_key is None or self.center.currentWidget() is not self.viewer_page:
            return
        msr = self.files[self.cur_key[0]]
        pos = self.cur_key[1]
        s = msr.stacks[pos]
        if not s.timestamps:
            QtWidgets.QMessageBox.information(self, APP_NAME, "This stack has no per-frame times.")
            return
        stem = mr.file_stem(msr.path)
        name = f"{stem}_S{pos + 1}_{mr._safe(s.channel_id.split(':')[0] or s.source)}_timestamps.txt"
        start = os.path.join(self.qsettings.value("export_dir", os.path.dirname(msr.path)), name)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export frame times", start, "Text file (*.txt)")
        if not path:
            return
        if not path.lower().endswith(".txt"):
            path += ".txt"
        self.qsettings.setValue("export_dir", os.path.dirname(path))
        try:
            n = mr.write_timestamps(s, path)
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Could not write {path}:\n{exc}")
            return
        self.statusBar().showMessage(f"Wrote {n} frame times (s, first frame at {s.timestamps[0]:.6g} s) to "
                                     f"{os.path.basename(path)}", 8000)

    def export_video(self) -> None:
        if self.cur_key is None or self.center.currentWidget() is not self.viewer_page or not self.frames.rows:
            return
        msr = self.files[self.cur_key[0]]
        pos = self.cur_key[1]
        s = msr.stacks[pos]
        st = self._member_state(self.cur_key)
        self.frames.stop()
        stem = mr.file_stem(msr.path)
        lo, hi = self._levels_for(self.cur_key, mv.renderer_spec(self._spec(), self.frames.play_row))
        defaults = {
            "real_time": self.frames.mode.currentIndex() == 0, "speed": self.frames.speed.value(),
            "fps": self.frames.fps.value(), "out_fps": int(self.qsettings.value("video_out_fps", 60)),
            "scalebar": self.view.show_scalebar, "lut": st.lut, "lo": lo, "hi": hi, "gamma": st.gamma,
            "stem": f"{stem}_{_file_part(pos, s)}",
            "folder": self.qsettings.value("export_dir", os.path.dirname(msr.path)),
        }
        f = self._bin_factor()
        h, w = self.arr.shape[-2:]
        if self.view.crop is not None and self.frame is not None:
            defaults["frame_hw"] = binned_crop_shape(self.view.crop, f, w, h)
        elif f > 1 and self.frame is not None:
            defaults["frame_hw"] = tuple(self.frame.shape[-2:])
        members = self._composite_members()
        s = _frozen(s)
        layer_keys = [k for k in members if self.comp_on.get(k, True)]
        if members:  # the video shows the composite as on screen; timing from the selected channel
            cols = self._member_colors(members)
            defaults["layers"] = [(_frozen(msr.stacks[k[1]]), cols[k].getRgb()[:3],
                                   self._member_state(k).lo, self._member_state(k).hi, self._member_state(k).gamma)
                                  for k in layer_keys]
            defaults["stem"] = f"{stem}_composite"
        dlg = mv.VideoExportDialog(s, self.arr.shape[:-2], self.frames.index(), self.frames.play_row, defaults, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        settings = dlg.settings()
        settings.projection, settings.z_axis = self._projection(), self._z_index()   # as the view shows it
        settings.spec = self._spec()      # projections over Z / T and binning, as the view shows them
        settings.crop = self.view.crop
        # the levels of the frames the video renders: without a projection over all planes of the animated axis
        # (a sum's gain, a standard deviation's own levels then do not apply)
        spec_r = mv.renderer_spec(settings.spec, settings.axis)
        settings.lo, settings.hi = self._levels_for(self.cur_key, spec_r)
        if settings.layers:
            settings.layers = [(layer[0], layer[1]) + self._levels_for(k, spec_r) + tuple(layer[4:])
                               for layer, k in zip(settings.layers, layer_keys)]
        self.qsettings.setValue("export_dir", os.path.dirname(settings.path))
        self.qsettings.setValue("video_out_fps", int(settings.out_fps))
        self._start_video_export(s, self.frames.index(), settings)

    def _start_video_export(self, s: mr.DataStack, index: tuple, settings: mv.VideoSettings) -> mv.VideoExportThread:
        thread = mv.VideoExportThread(s, index, settings, self)
        progress = QtWidgets.QProgressDialog(f"Writing {os.path.basename(settings.path)}…", "Cancel", 0, 1, self)
        progress.setWindowTitle("Export video")
        progress.setWindowModality(Qt.NonModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.canceled.connect(thread.cancel)
        thread.progress.connect(lambda k, n: (progress.setMaximum(n), progress.setValue(k)))

        def done(info: dict) -> None:
            progress.close()
            if info.get("cancelled"):
                self.statusBar().showMessage("Video export cancelled", 5000)
                return
            w, h = info["size"]
            self._done_box(f"Wrote {os.path.basename(info['path'])}\n{info['duration']:.2f} s, {info['frames']} "
                           f"frames at {info['fps']:g} fps, {w} × {h} px", info["summary"],
                           os.path.dirname(info["path"]))

        def failed(msg: str) -> None:
            progress.close()
            QtWidgets.QMessageBox.critical(self, APP_NAME, f"Video export failed:\n\n{msg}")

        thread.done.connect(done)
        thread.failed.connect(failed)
        thread.finished.connect(lambda: (self.tasks.discard(thread), self._update_actions()))
        self.tasks.add(thread)
        self._update_actions()
        progress.show()
        thread.start()
        return thread

    # -- tools ------------------------------------------------------------------------

    def toggle_psf(self, on: bool) -> None:
        """PSF analysis as an extra, closable tab next to Display / Info / Settings."""
        if on:
            if self.psf is None:
                try:
                    import msr_psf
                except ImportError as exc:
                    self.a_psf.setChecked(False)
                    QtWidgets.QMessageBox.warning(self, APP_NAME, "PSF analysis needs pyqtgraph:\n\n"
                                                  f"    pip install pyqtgraph\n\n({exc})")
                    return
                self.psf = msr_psf.PSFPanel(self.view)
                for w in [self.psf] + self.psf.findChildren(QtWidgets.QWidget):
                    w.setAcceptDrops(False)
            i = self.tabs.addTab(self.psf, "PSF")
            close = QtWidgets.QToolButton()
            close.setText("×")
            close.setAutoRaise(True)
            close.setToolTip("Close PSF analysis (Ctrl+Shift+P)")
            close.clicked.connect(lambda: self.a_psf.setChecked(False))
            self.tabs.tabBar().setTabButton(i, QtWidgets.QTabBar.RightSide, close)
            self.tabs.setCurrentWidget(self.psf)
            self.psf.activate()
            self._psf_feed(new_stack=True)
        elif self.psf is not None:
            self.psf.deactivate()
            i = self.tabs.indexOf(self.psf)
            if i >= 0:
                self.tabs.removeTab(i)
        self._update_actions()

    def open_linescan(self) -> None:
        """Pick stacks, then compare them along a line in a separate window."""
        if not self.files:
            return
        try:
            import msr_linescan
        except ImportError as exc:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "The line scan needs pyqtgraph:\n\n"
                                          f"    pip install pyqtgraph\n\n({exc})")
            return
        current = self.cur_key if self.center.currentWidget() is self.viewer_page else None
        dlg = msr_linescan.StackPickerDialog(self.files, current, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        stacks, names = dlg.selection()
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            win = msr_linescan.LineScanWindow(stacks, names, self)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.linescan_windows.append(win)
        win.destroyed.connect(lambda *_, w=win: self.linescan_windows.remove(w)
                              if w in self.linescan_windows else None)
        win.show()

    def edit_calibration(self) -> None:
        """Set pixel size, z step and frame interval: what a TIFF lacks, or an override of what an .msr
        recorded (with a warning; Restore recorded undoes it).  The view and the tools follow."""
        if self.cur_key is None or self.center.currentWidget() is not self.viewer_page:
            return
        key, pos = self.cur_key
        f = self.files[key]
        s = f.stacks[pos]
        if s.virtual:
            return
        stacks = [t for t in f.stacks if not t.virtual]
        # the channels of this scan (not another scan of the same size: an overview and a zoom differ in
        # their recorded calibration or time)
        channels = [t for t in stacks if _same_scan(t, s)]
        mosaic = next((t.mosaic for t in f.stacks if isinstance(t, mm.MosaicStack)
                       and any(tile.stack is s for tile in t.mosaic.tiles)), None)
        tiles = [tile.stack for tile in mosaic.tiles] if mosaic is not None else []
        # TIFF and other formats: the stacks of this image series (the series of a file are separate acquisitions:
        # a LIF project's images, a CZI's scenes, an OIR's reference image)
        imported = isinstance(s, mt.ImportedStack)
        peers = [t for t in stacks if _acquisition(t) == _acquisition(s)] if imported else stacks
        several = imported and len({_acquisition(t) for t in stacks}) > 1
        dlg = CalibrationDialog(s, len(peers), self, mosaic=mosaic.title if mosaic is not None else "",
                                n_channels=len(channels), n_tiles=len(tiles),
                                scope="of this image series" if several else "of this file")
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        axes = s.axes
        where = {id(t): i for i, t in enumerate(f.stacks)}
        if dlg.msr:
            targets = {"one": [s], "channels": channels, "tiles": tiles, "all": stacks}[dlg.scope.currentData()]
        else:
            targets = peers if dlg.all.isChecked() else [s]
        values = dlg.values()
        if dlg.msr and dlg.restore:
            targets = [t for t in targets if t.calibration_overridden]
            for t in targets:
                t.restore_calibration()
        elif dlg.msr:
            changes = dlg.changed()
            targets = [t for t in targets if _calibration_applies(t, values)]
            if not changes or not targets:
                return
            if any(_overrides(t, values) for t in targets):   # not when only recorded values are typed back
                n = len(targets)
                rest = len(channels) - 1 if len(targets) == 1 and targets[0] is s else 0
                labels = [_stack_label(where[id(t)], t).replace("  ", " ") for t in targets]
                if len(labels) > 8:
                    labels = labels[:6] + [f"… and {len(labels) - 6} more"]
                answer = QtWidgets.QMessageBox.warning(
                    self, APP_NAME,
                    f"Override the calibration ImSpector recorded for {n} stack{'s' if n > 1 else ''}?\n\n"
                    + "\n".join(f"  {c}" for c in changes)
                        + f"\n\nStacks: {', '.join(labels)}"
                    + (f"\n\nThe other {rest} channel{'s' if rest > 1 else ''} of this scan keep{'' if rest > 1 else 's'} "
                       f"{'their' if rest > 1 else 'its'} values; a 3D composite uses the calibration of its first "
                       "channel." if rest else "")
                    + "\n\nOnly do this when the recorded values are known to be wrong. The .msr file is not "
                      "changed; Tools ▸ Calibration ▸ Restore recorded undoes it.",
                    QtWidgets.QMessageBox.Ok | QtWidgets.QMessageBox.Cancel, QtWidgets.QMessageBox.Cancel)
                if answer != QtWidgets.QMessageBox.Ok:
                    return
        errors = []
        for t in ([] if dlg.restore else targets):
            try:
                t.set_calibration(**(_values_for(t, values) if dlg.msr else values))
            except ValueError as exc:
                errors.append(f"{_stack_label(where[id(t)], t)}: {exc}")
        for i, t in enumerate(f.stacks):
            self.stack_items[key][i].setToolTip(0, _stack_tooltip(t))
        # shown again (sliders' times, scale bar, Info, PSF tab, 3D view use the new values); the frame and
        # the 2D zoom and pan stay
        view = self.view
        fitted = getattr(view, "_fit_mode", True)
        transform = view.transform()
        scroll = (view.horizontalScrollBar().value(), view.verticalScrollBar().value())
        index = self.frames.index() if s.axes == axes else None
        self.cur_key = None
        self._show_stack(key, pos)
        if index is not None and self.frames.index() != index:   # the same frame as before
            self.frames.set_index(index)
            self._index_changed()
        if not fitted:
            view.setTransform(transform)
            view.horizontalScrollBar().setValue(scroll[0])
            view.verticalScrollBar().setValue(scroll[1])
            view._fit_mode = False
            view._zoomed()
        for w in list(self.linescan_windows):   # open line scans of these stacks: distances in the new unit
            try:
                if any(ch["stack"] is t for ch in w.channels for t in targets):
                    w.calibration_changed()
            except RuntimeError:   # a window being closed
                pass
        self._update_actions()
        if errors:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Not changed:\n\n" + "\n".join(errors))

    def _psf_feed(self, new_stack: bool = False) -> None:
        if self.psf is None or not self.psf.active or self.cur_key is None or self.frame is None:
            return
        # the stack's own pixels (projections as shown, not binned): widths in pixels of the stack, and the PSF
        # marks in the view's scene, which stays in those pixels
        frame = self.frame if self._bin_factor() == 1 else self._frame_of(self.cur_key, self.arr,
                                                                          self.frames.index(), raw=True)
        if new_stack or self.psf.stack is None:
            s = self.files[self.cur_key[0]].stacks[self.cur_key[1]]
            self.psf.set_stack(s, self.arr, self.frames.index(), frame)
        else:
            self.psf.set_frame(frame, self.frames.index())

    # -- misc -------------------------------------------------------------------------

    def _update_actions(self) -> None:
        has_file = self._current_file_key() is not None
        showing_stack = self.cur_key is not None and self.center.currentWidget() is self.viewer_page
        busy = self._exporting()  # a running registration blocks nothing; exports use a fixed copy
        is_msr = has_file and not isinstance(self.files[self._current_file_key()], mt.ImportedFile)
        for a in (self.a_export, self.a_export_ij):
            a.setEnabled(is_msr and not busy)
        self.a_close.setEnabled(has_file and not busy)
        for a in (self.a_save_stack,):
            a.setEnabled(showing_stack and not busy)
        volume = self._volume_shown()
        for a in (self.a_save_png, self.a_fit, self.a_copy):
            a.setEnabled(showing_stack)
        bin_ok = showing_stack and not volume
        for w in [self.bin_spin, self.bin_mode_box, self.a_bin_coarser, self.a_bin_finer] + self.bin_actions \
                + self.bin_mode_actions:
            w.setEnabled(bin_ok)
        self.bin_menu.menuAction().setEnabled(bin_ok)
        self.a_1to1.setEnabled(showing_stack and not volume)
        self.a_crop2d.setEnabled(showing_stack and not volume)
        self.a_roi.setEnabled(showing_stack and not volume)
        self.roi_on.setEnabled(showing_stack and not volume)
        stack_axes = self.files[self.cur_key[0]].stacks[self.cur_key[1]] if showing_stack else None
        plot_axes = ([a for a in ("T", "Z") if a in stack_axes.axes[:-2]
                      and stack_axes.shape[stack_axes.axes[:-2].index(a)] > 1] if stack_axes is not None else [])
        self.a_trace.setEnabled(bool(plot_axes) and not volume)
        self.a_fft.setEnabled(showing_stack or self.a_fft.isChecked())
        has_depth = stack_axes is not None and any(a in "ZT" and n > 1 for a, n in zip(stack_axes.axes[:-2],
                                                                                    stack_axes.shape[:-2]))
        self.a_ortho.setEnabled((showing_stack and not volume and has_depth) or self.a_ortho.isChecked())
        self.trace_t.setEnabled("T" in plot_axes and not volume)
        self.trace_z.setEnabled("Z" in plot_axes and not volume)
        stack = self.files[self.cur_key[0]].stacks[self.cur_key[1]] if showing_stack else None
        self.a_volume.setEnabled(stack is not None and _z_planes(stack) > 1)
        why = unknown_axis_text(stack) if stack is not None and not self.a_volume.isEnabled() else ""
        tip = self._volume_tip + (f"\n\n{why}" if why else "")
        if self.a_volume.toolTip() != tip:
            self.a_volume.setToolTip(tip)
            self.a_volume.setStatusTip(why or self._volume_tip)   # the reason alone fits the status bar
        self.a_animation.setEnabled(self.a_volume.isEnabled())
        self.a_turntable.setEnabled(self.a_volume.isEnabled())
        for a in (self.a_play, self.a_prev, self.a_next):
            a.setEnabled(showing_stack and self.frames.can_step())  # not on the Z row in 3D
        has_times = showing_stack and bool(self.files[self.cur_key[0]].stacks[self.cur_key[1]].timestamps)
        self.a_export_ts.setEnabled(has_times)
        self.a_video.setEnabled(showing_stack and bool(self.frames.rows) and not busy)
        self.a_psf.setEnabled(showing_stack or self.a_psf.isChecked())
        self.a_linescan.setEnabled(bool(self.files))
        self.a_composite.setEnabled(showing_stack and len(self._composite_candidates()) > 1)
        n_save = len(self._saved_channels()) if showing_stack else 1   # Composite on: Save writes its channels
        if n_save > 1:
            self.a_save_stack.setText(f"&Save composite ({n_save} channels) as…")
            self.a_save_stack.setIconText(f"Save TIFF ({n_save} channels)…")
            self.a_save_stack.setToolTip(f"Save the {n_save} ticked channels of the composite, as shown (a mosaic in "
                                         "its layout), in one multi-channel OME-TIFF or ImageJ TIFF")
            self.a_mosaic_tiff.setText(f"Save TIFF ({n_save} channels)…")
            self.a_mosaic_tiff.setToolTip(f"The fused mosaics of the {n_save} composite channels, as shown (layout "
                                          "and blending), in one multi-channel OME-TIFF or ImageJ TIFF")
        else:
            self.a_save_stack.setText("&Save current stack as…")
            self.a_save_stack.setIconText("Save TIFF…")
            self.a_save_stack.setToolTip("Save the displayed stack as OME-TIFF or ImageJ TIFF; with Composite (C) on, "
                                         "its channels in one multi-channel file")
            self.a_mosaic_tiff.setText("Save TIFF…")
            self.a_mosaic_tiff.setToolTip("The fused mosaic as shown (layout and blending) as OME-TIFF or ImageJ TIFF; "
                                          "with Composite (C) on, all its channels in one file")
        self.a_save_stack.setStatusTip(self.a_save_stack.toolTip())
        placement = self._placement_text() if showing_stack else ""   # greyed out because of the mosaic layout
        self.a_composite.setToolTip(self._composite_tip + (f"\n\n{placement}" if placement else ""))
        self.comp_menu.menuAction().setEnabled(self.a_composite.isEnabled())
        self.a_calibrate.setEnabled(showing_stack and not busy
                                    and not self.files[self.cur_key[0]].stacks[self.cur_key[1]].virtual)
        showing_mosaic = showing_stack and isinstance(self.files[self.cur_key[0]].stacks[self.cur_key[1]],
                                                      mm.MosaicStack)
        self.a_mosaic_tiff.setEnabled(showing_mosaic and not busy)
        self.a_mosaic_video.setEnabled(showing_mosaic and bool(self.frames.rows) and not busy)
        self.a_mosaic_png.setEnabled(showing_mosaic)
        self.busy.setFormat("exporting…" if busy else "registering…" if self.tasks else "loading 3D…")
        self.busy.setVisible(bool(self.tasks) or self._vol_loader is not None)

    def _tree_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        menu = QtWidgets.QMenu(self)
        if item.data(0, Qt.UserRole)[0] == "stack":
            menu.addAction(self.a_save_stack)
            menu.addAction(self.a_save_png)
            menu.addAction(self.a_video)
            menu.addAction(self.a_export_ts)
            menu.addSeparator()
            menu.addAction(self.a_linescan)
            if self.a_calibrate.isEnabled():
                menu.addAction(self.a_calibrate)
            menu.addSeparator()
        menu.addAction(self.a_export)
        menu.addAction(self.a_export_ij)
        menu.addSeparator()
        key = item.data(0, Qt.UserRole)[1]
        menu.addAction("Show in folder", lambda: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(os.path.dirname(self.files[key].path))))
        menu.addAction(self.a_close)
        menu.exec_(self.tree.viewport().mapToGlobal(pos))

    def about(self) -> None:
        QtWidgets.QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME} {__version__}</b><br>Viewer for ImSpector .msr files of Miltenyi Biotec "
            "(formerly LaVision BioTec)<br>"
            "and TIFF / OME-TIFF / ImageJ stacks, compressed files and mosaics (stitching);<br>"
            "Zeiss CZI and LSM, Leica LIF, Nikon ND2, Olympus OIB / OIR, Abberior OBF, Imaris IMS, DeltaVision, "
            "ICS and B&amp;H SDT files through native Python readers (msr_formats.py).<br><br>"
            f"Reader: msr_reader.py {mr.__version__} (format notes: MSR_FORMAT.md)<br>"
            "Wheel: zoom · drag: pan · double-click: fit<br>"
            "Left/Right: frame · Space: play · F: fit · 1: 100 % · B: scale bar · 3: 3D view<br><br>"
            "The 3D view and the 3D animations are Python ports of the renderer and the animation language of "
            "the Fiji plugin "
            "<a href='https://github.com/bene51/3Dscript'>3Dscript</a> (Copyright © 2016, Benjamin Schmid; "
            "BSD 2-Clause License):<br>"
            "Schmid B et al. 3Dscript: animating 3D/4D microscopy data using a natural-language-based syntax. "
            "<i>Nat Methods</i> 16, 278–280 (2019).<br><br>"
            "Copyright © 2026 Manuel Kunisch. The viewer's code is under the MIT License. The ready-to-run app "
            "also contains PyQt5 (GNU GPL v3) and ffmpeg (GNU GPL), so the app as a whole is conveyed under "
            "the GNU GPL v3; it comes with no warranty. Licenses and sources: Help ▸ Licenses and "
            "third-party notices, "
            "<a href='https://github.com/manuel-kunisch/imspector-msr-viewer'>github.com/manuel-kunisch/"
            "imspector-msr-viewer</a>.<br><br>"
            "Independent project, not affiliated with or endorsed by Miltenyi Biotec.")

    def show_notices(self) -> None:
        """Help ▸ Licenses and third-party notices: THIRD_PARTY_NOTICES.md (shipped next to the viewer) in a
        dialog, with a button that opens the folder of license texts (LICENSES)."""
        self._notices_dialog().exec_()

    def _notices_dialog(self) -> QtWidgets.QDialog:
        path = _resource("THIRD_PARTY_NOTICES.md")
        text = "THIRD_PARTY_NOTICES.md was not found next to the viewer."
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except OSError as exc:
                text = f"Could not read {path}: {exc}"
        dlg = QtWidgets.QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.setWindowTitle(f"Licenses and third-party notices — {APP_NAME}")
        browser = QtWidgets.QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setMarkdown(text)    # read-only; the license itself is a code block, shown verbatim
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        folder = _resource("LICENSES", folder=True)
        if folder:   # GPL / LGPL v3 texts, and in the app each bundled package's license files
            b = buttons.addButton("Open license texts", QtWidgets.QDialogButtonBox.ActionRole)
            b.setToolTip(f"Opens the folder {folder}: the GNU GPL and LGPL v3 and, in the ready-to-run app, "
                         "BUNDLED.txt and the license files of each bundled package")
            b.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder)))
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(browser)
        lay.addWidget(buttons)
        dlg.resize(760, 640)
        return dlg

    # -- drag & drop ------------------------------------------------------------------

    @staticmethod
    def _paths(mime: QtCore.QMimeData) -> list[str]:
        out = []
        if mime.hasUrls():
            for url in mime.urls():
                p = url.toLocalFile()
                if p and (os.path.isdir(p) or _openable(p)):
                    out.append(p)
        return out

    def dragEnterEvent(self, ev) -> None:
        if self._paths(ev.mimeData()):
            ev.acceptProposedAction()
            self.overlay.show_over(self.centralWidget())
        else:
            ev.ignore()

    def dragMoveEvent(self, ev) -> None:
        if self._paths(ev.mimeData()):
            ev.acceptProposedAction()
        else:
            ev.ignore()

    def dragLeaveEvent(self, ev) -> None:
        self.overlay.hide()

    def dropEvent(self, ev) -> None:
        self.overlay.hide()
        paths = self._paths(ev.mimeData())
        if paths:
            ev.acceptProposedAction()
            QtCore.QTimer.singleShot(0, lambda: self.open_paths(paths))

    def closeEvent(self, ev) -> None:
        if self._exporting():
            QtWidgets.QMessageBox.information(self, APP_NAME, "Please wait until the export has finished.")
            ev.ignore()
            return
        if self.animation_window is not None and not self.animation_window.close():
            ev.ignore()   # e.g. a video still being written
            return
        if self._turntable is not None:   # a 360° video being rendered: stop it (an MP4 is deleted)
            self._turntable.cancel = True
            self._turntable._done(cancelled=True)
        self._stop_registration()
        self._stop_volume_loads(wait=True)  # they read from the files closed below
        self._release_tools()
        for w in (self.trace_window, self.fft_window):   # windows of their own: they close with this one
            if w is not None:
                w.close()
        if self.volume_view is not None:
            self.volume_view.release()
        self.qsettings.setValue("geometry", self.saveGeometry())
        self.frames.stop()
        self.arr = self.frame = None
        for msr in self.files.values():
            msr.close()
        ev.accept()


# -----------------------------------------------------------------------------
# application
# -----------------------------------------------------------------------------

class _Application(QtWidgets.QApplication):
    """Opens the files the macOS Finder sends (Open With, drop onto the Dock icon) as QFileOpenEvent."""

    window = None

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.FileOpen and self.window is not None and ev.file():
            path = ev.file()
            QtCore.QTimer.singleShot(0, lambda: self.window.open_paths([path]))
            return True
        return super().event(ev)


def _dark_palette(app: QtWidgets.QApplication) -> None:
    app.setStyle("Fusion")
    p = QtGui.QPalette()
    c = QtGui.QColor
    p.setColor(QtGui.QPalette.Window, c(37, 37, 40))
    p.setColor(QtGui.QPalette.WindowText, c(222, 222, 226))
    p.setColor(QtGui.QPalette.Base, c(28, 28, 31))
    p.setColor(QtGui.QPalette.AlternateBase, c(43, 43, 47))
    p.setColor(QtGui.QPalette.ToolTipBase, c(50, 50, 54))
    p.setColor(QtGui.QPalette.ToolTipText, c(230, 230, 230))
    p.setColor(QtGui.QPalette.Text, c(222, 222, 226))
    p.setColor(QtGui.QPalette.Button, c(48, 48, 52))
    p.setColor(QtGui.QPalette.ButtonText, c(222, 222, 226))
    p.setColor(QtGui.QPalette.BrightText, c(255, 80, 80))
    p.setColor(QtGui.QPalette.Link, c(90, 165, 255))
    p.setColor(QtGui.QPalette.Highlight, c(40, 110, 190))
    p.setColor(QtGui.QPalette.HighlightedText, c(255, 255, 255))
    for role in (QtGui.QPalette.Text, QtGui.QPalette.ButtonText, QtGui.QPalette.WindowText):
        p.setColor(QtGui.QPalette.Disabled, role, c(115, 115, 120))
    # Fusion etches disabled menu text: a copy in Light, 1 px down-right.  Left white, that made greyed-out
    # entries look brighter than active ones on the dark background.
    p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Light, c(0, 0, 0, 0))
    app.setPalette(p)
    app.setStyleSheet("QToolTip { color: #e6e6e6; background-color: #323236; border: 1px solid #55555a; }")


def _install_excepthook() -> None:
    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        if sys.stderr:
            sys.stderr.write(text)
        if QtWidgets.QApplication.instance() is not None:
            QtWidgets.QMessageBox.critical(None, APP_NAME, "Unexpected error:\n\n" + text[-4000:])
    sys.excepthook = hook


def _init_opengl() -> None:
    """OpenGL set-up for the 3D view; must run before the QApplication is created.

    No context is made here: OpenGL is loaded when 3D is first switched on.  (Qt's
    AA_ShareOpenGLContexts would create one at every start, and the 3D view never moves
    to another window, so it needs no shared context.)
    """
    if sys.platform == "darwin":  # macOS offers OpenGL above 2.1 only as a core profile, which must be the default
        fmt = QtGui.QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QtGui.QSurfaceFormat.CoreProfile)
        QtGui.QSurfaceFormat.setDefaultFormat(fmt)
    if os.environ.get("MSR_VIEWER_SOFTWARE_GL", "").strip() not in ("", "0"):
        QtCore.QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)  # Qt's Mesa llvmpipe (Windows builds)


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    if sys.stdout is None:  # pythonw
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MSRViewer.MSRViewer")
        except Exception:
            pass
    QtWidgets.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    _init_opengl()
    app = _Application(argv)
    app.setApplicationName(APP_NAME)
    if sys.platform == "win32" and "Segoe UI" in QtGui.QFontDatabase().families():
        app.setFont(QtGui.QFont("Segoe UI", 9))  # Qt5 default is 'MS Shell Dlg 2' 8 pt
    app.setWindowIcon(_app_icon())
    _dark_palette(app)
    _install_excepthook()
    win = MainWindow()
    win.show()
    app.window = win
    paths = [a for a in argv[1:] if not a.startswith("-")]
    if paths:
        QtCore.QTimer.singleShot(0, lambda: win.open_paths(paths))
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
