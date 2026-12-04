# SPDX-License-Identifier: MIT AND BSD-2-Clause
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE). Portions derived from 3Dscript,
# Copyright (c) 2016, Benjamin Schmid (BSD 2-Clause License, see THIRD_PARTY_NOTICES.md).
"""
msr_animation_ui.py -- the 3D animation window: 3Dscript scripts, preview and video rendering.

View > 3D animation... (or Animate... in the 3D tab) opens AnimationWindow(host).  The editor
speaks the animation language of the Fiji plugin 3Dscript (msr_animation.py):

* completion with 3Dscript's offers, keys as in VS Code: the offers open by themselves while a word
  is typed (and with Ctrl+K or Ctrl+Space anywhere); Up / Down / PgUp / PgDn choose, Enter or Tab
  inserts the chosen offer, so does a click on an offer, Esc closes; the list closes when the word ends (a blank, unless a
  keyword of several words goes on), so Enter at the end of a line or after a blank is a line
  break, and so is Enter on an offer that only repeats the word typed.  Nothing is inserted by
  itself unless Auto-insert is on (toolbar and Edit menu, off by default): then it works as in
  3Dscript: the offers also open after a blank or Enter, a single fitting offer is inserted at once
  and the next one follows, so typing "F" gives "From frame <frame>", and Enter inserts an offer
  chosen with the arrow keys, from a Ctrl+K list or partly typed.  Placeholders such as <degrees>
  are selected so typing overwrites them, Tab and Shift+Tab move between them;
* Enter after a "...:" line or a "- ..." line starts the next "- " line; Enter on a line that
  uses an undefined macro appends its skeleton (3Dscript);
* syntax colouring, errors underlined, the error at the caret in the message bar ("In line 3:
  Expected 'degrees'"), help on hover.

Preview plays the frames in the 3D view at full quality, as fast as possible up to the video frame
rate (frame slider to scrub); Render video writes them as MP4 (msr_video.FFmpegWriter), PNG files
or a multi-page TIFF, each frame made off screen by VolumeView.render_image at final quality
(never the widget's pixels).  Afterwards the 3D view gets its interactive camera, contrast,
settings and time point back, unless "Keep last frame" is ticked.  All GL work runs in the GUI
thread, driven by QTimer steps (the window stays responsive and Cancel works); files are written
by a small thread with a bounded queue, which the GUI never waits for long (a stalled ffmpeg or disk).
The window works on the 3D view shown in the main window: with 3D switched off, Preview, scrubbing,
Render video and Record refuse with a message (the window does not switch it on: the main window hides
it for its own reasons and would load whatever is selected now).

How a frame maps onto the 3D view (FrameMapper)
-----------------------------------------------
* transform M = T(t) T(c) sR T(-c) (msr_animation.decompose): camera rotation R about the
  volume centre; zoom s relative to 3Dscript's zoom 1, where the x/y extent of the data fits the
  output (the data width fills it when the aspect ratios agree; Renderer3D.setTargetSize);
  translation t in µm along the screen axes (t_z is invisible in an orthographic view).  Frame 0
  starts from the identity (the data's XY view), as in 3Dscript; Record > Transformation writes
  the current view as script lines, Record > Key frame (toolbar) as the view at frame 0 of a script
  that does not move the view yet, else as a direct motion to it from the script's last frame
  (msr_animation.record_view / record_motion).
* channels: min/max/gamma intensity -> cmin/cmax/cgamma; alpha -> amin/amax/agamma (the opacity
  window stops following the colour window when the script sets alpha); colour / 255 with no
  LUT when "lookup table" is 0, the channel's own LUT while it is 1; weight; bounding box (voxel
  indices of the source data) -> ChannelSettings.crop; front/back clipping (3Dscript's depth in
  input voxels along the view ray from the volume centre) -> near/far in µm; lighting (0..1),
  object / diffuse / specular light and shininess -> use_light, light_weight, k_* (drawn as in
  3Dscript in the transparency modes; the light's direction and shadows come from the 3D tab).
* globals: background colour, rendering algorithm (< 0 maximum intensity, -2 minimum and -3 mean
  intensity (this viewer's additions), rounded 0 independent, >= 1 combined), scale bar and bounding box properties, time point (loaded through the host when
  its rounded value changes).
* The interactive state is the start state: properties the script does not change keep their
  interactive values (also the automatic scale bar length).

Host protocol (msr_viewer.MainWindow implements it)
---------------------------------------------------
host.volume_view                       the VolumeView (channels, settings, camera edited in place)
host.volume_panel                      the VolumePanel
host.animation_channels()              the live ChannelSettings, as rendered
host.animation_render_settings()       the live RenderSettings
host.animation_timepoints()            number of time points of the 3D source (1 without T)
host.animation_current_timepoint()     its time point, 1-based
host.animation_load_timepoint(t)       shows time point t in the view (synchronous): Volume or None
host.animation_restore()               back to the interactive volume after other time points
host.animation_voxel_um()              (vx, vy, vz) of the source data, before binning
host.animation_source_shape()          (W, H, D) source voxels
host.animation_after_frame()           a frame was applied (the panel follows)
host.animation_view_shown()            optional: True while the 3D view is shown (else the widget's visibility)
host.qsettings                         optional QSettings for the window's preferences

The host calls window.host_volume_changing(why) before it gives the 3D view another volume of its own
(another stack, time point or resolution), hides it or empties it: a session ends first, so the user's
interactive state goes to the new volume, and a rendering stops.  Without that call the window notices
it at the next frame (other channel objects or another volume than its own) and still restores.
"""

from __future__ import annotations

import bisect
import dataclasses
import html
import math
import os
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

import msr_animation as A
from msr_volume import SCALEBAR_POSITIONS, Camera, ChannelSettings, RenderSettings, scalebar_geometry
from msr_widgets import qimage_to_rgb, rgb_to_qimage

AUTO_DELAY_MS = 150          # completion opens this long after a typed letter (Auto-insert: also a blank, Enter)
CHAIN_LIMIT = 24             # completions inserted one after another without a key press (Auto-insert)
LIVE_DELAY_MS = 300          # an edited script is evaluated in a session this long after the last edit
COMPLETION_HINT = "Enter, Tab or a click inserts · Esc closes"   # in the completion list while Auto-insert is off


def _word_char(ch: str) -> bool:
    """A character of a keyword or name ("ease-in-out", "channels'", "zoomf2"): typing it keeps the list."""
    return bool(ch) and (ch.isalnum() or ch in "_-'")
MAX_HIGHLIGHT = 200_000      # no colouring above this many characters (errors are still underlined)
PREVIEW_FPS = 25.0           # default video frame rate (also the preview's speed limit)
KEY_FRAME_LENGTH = 100       # frames of a motion added by Record > Key frame (4 s at PREVIEW_FPS)
AFTER_FRAME_MS = 100         # the 3D panel follows the preview at most this often
PUT_WAIT_S = 0.0             # a render step does not wait for room in the writer's queue: it yields
WRITER_POLL_MS = 15          # ... and tries again this much later (the window stays responsive, Cancel works)
ABORT_WAIT_S = 1.0           # Cancel waits at most this long for ffmpeg and the writer thread (a hung disk)
FORMATS = {"mp4": "MP4 video (H.264)", "png": "PNG images, one per frame", "tif": "Multi-page TIFF (RGB)"}
EXTENSIONS = {"mp4": ".mp4", "png": ".png", "tif": ".tif"}
ALGORITHM_VALUES = {"independent": 0.0, "combined": 1.0, "mip": -1.0, "minip": -2.0, "mean": -3.0}
DEFAULT_SCRIPT = ("// 3D animation in the language of 3Dscript: Ctrl+K completes, Ctrl+R previews\n"
                  "From frame 0 to frame 100 rotate by 360 degrees horizontally\n")
_ALPHA_PROPS = frozenset({"min alpha", "max alpha", "alpha"})
# RenderSettings that no script sets (the light, the crop box): frames and the end of a session take the 3D tab's
# current ones
_LIGHT_SETTINGS = ("light_frame", "light_from", "shadows", "shadow_strength", "crop_box")
_VIEW_KINDS = frozenset({"rotate", "zoom", "translate", "reset"})   # script lines that move the view
_BOX_KEYS = ("bounding box min x", "bounding box max x", "bounding box min y", "bounding box max y",
             "bounding box min z", "bounding box max z")
_MIN_ZOOM = 1e-4
_ASTRAL = re.compile("[\U00010000-\U0010ffff]")
_PLACEHOLDER = re.compile(r"<[^<>\n]*>")


# -----------------------------------------------------------------------------
# small helpers
# -----------------------------------------------------------------------------

def _jround(x: float) -> int:
    """Java's Math.round (3Dscript rounds colours, boxes and time points this way)."""
    return int(math.floor(float(x) + 0.5))


def _finite(x, default: float) -> float:
    x = float(x)
    return x if math.isfinite(x) else float(default)


def _rgb01(v) -> tuple[float, float, float]:
    """A 0..255 colour of the script (rounded like 3Dscript) as 0..1."""
    return tuple(min(max(_jround(_finite(c, 0.0)), 0), 255) / 255.0 for c in tuple(v)[:3])


def _rgb255(c) -> tuple[float, float, float]:
    return tuple(min(max(float(x), 0.0), 1.0) * 255.0 for x in tuple(c)[:3])


def _assign(dst, src) -> None:
    """Copy every field of the dataclass *src* into *dst* (the live object keeps its identity)."""
    for f in dataclasses.fields(src):
        setattr(dst, f.name, getattr(src, f.name))


def _same_camera(a: Camera | None, b: Camera | None) -> bool:
    """True if both cameras show the same view (rotation, zoom and pan)."""
    if a is None or b is None:
        return False
    return (np.allclose(np.asarray(a.rotation, dtype=np.float64), np.asarray(b.rotation, dtype=np.float64),
                        atol=1e-9) and math.isclose(float(a.zoom), float(b.zoom), rel_tol=1e-9)
            and all(math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-9) for x, y in zip(a.pan, b.pan)))


def _media_icon(kind: str, color: QtGui.QColor) -> QtGui.QIcon:
    """Play / pause / stop icons in the text colour (the style's icons are black on the dark theme)."""
    icon = QtGui.QIcon()
    for size in (16, 32):
        pm = QtGui.QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        s = size / 16.0
        if kind == "play":
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(4 * s, 2.5 * s), QtCore.QPointF(13.5 * s, 8 * s),
                                           QtCore.QPointF(4 * s, 13.5 * s)]))
        elif kind == "pause":
            p.drawRect(QtCore.QRectF(4 * s, 3 * s, 3 * s, 10 * s))
            p.drawRect(QtCore.QRectF(9 * s, 3 * s, 3 * s, 10 * s))
        else:
            p.drawRect(QtCore.QRectF(3.5 * s, 3.5 * s, 9 * s, 9 * s))
        p.end()
        icon.addPixmap(pm)
    return icon


def _full_path(path: str) -> bool:
    """True for a path that names one place by itself: on Windows a drive (or UNC share) and a root
    ("C:\\x", "\\\\server\\share\\x"), not "\\x" (the current drive) or "D:x" (D:'s current folder)."""
    if os.name != "nt":
        return os.path.isabs(path)
    drive, rest = os.path.splitdrive(path)
    return bool(drive) and rest[:1] in ("\\", "/")


def _editor_font() -> QtGui.QFont:
    font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
    if "Consolas" in QtGui.QFontDatabase().families():
        font = QtGui.QFont("Consolas")
    font.setStyleHint(QtGui.QFont.Monospace)
    font.setPointSizeF(max(font.pointSizeF(), 10.0))
    return font


def _u16(text: str, i: int) -> int:
    """Qt (UTF-16) offset of the Python offset *i* in *text*."""
    return i + len(_ASTRAL.findall(text, 0, i)) if _ASTRAL.search(text) else i


def _py(text: str, p16: int) -> int:
    """Python offset of the Qt (UTF-16) offset *p16* in *text*."""
    if not _ASTRAL.search(text):
        return p16
    n = 0
    for i, ch in enumerate(text):
        if n >= p16:
            return i
        n += 2 if ord(ch) > 0xFFFF else 1
    return len(text)


# -----------------------------------------------------------------------------
# mapping: 3Dscript frames -> camera, channels, settings
# -----------------------------------------------------------------------------

def output_pixel_um(extent, w: float, h: float) -> float:
    """µm per output pixel at 3Dscript's zoom 1: the x/y extent of the data fits a w x h output
    (Renderer3D.setTargetSize; the data width fills the output when the aspect ratios agree)."""
    return max(float(extent[0]) / max(float(w), 1.0), float(extent[1]) / max(float(h), 1.0))


def _camera_scale(extent, out_size, view_size=None) -> float:
    """Camera units (zoom, pan) per 3Dscript unit for an output of out_size pixels; with
    *view_size* that output is shown fitted (centred, aspect kept) in a view of that size."""
    ow, oh = (max(float(v), 1.0) for v in out_size)
    px = output_pixel_um(extent, ow, oh)
    if view_size is not None:
        vw, vh = (max(float(v), 1.0) for v in view_size)
        px /= min(vw / ow, vh / oh)
        ow, oh = vw, vh
    return Camera.base_um_per_px(extent, ow, oh) / px


def script_camera(rotation, scale: float, translation, extent, out_size, view_size=None) -> Camera:
    """The Camera that shows 3Dscript's M = T(t) T(c) s R T(-c) in an output of out_size pixels.

    A negative scale is shown as a rotation by 180 degrees in the screen plane (the camera has
    no mirror); scale 0 becomes a tiny zoom.
    """
    k = _camera_scale(extent, out_size, view_size)
    rot = np.asarray(rotation, dtype=np.float64)
    s = float(scale)
    if s < 0:
        rot = np.diag([-1.0, -1.0, 1.0]) @ rot
        s = -s
    return Camera(rot.copy(), max(s * k, _MIN_ZOOM), (float(translation[0]) * k, float(translation[1]) * k))


def camera_pose(camera: Camera, extent, out_size, view_size=None) -> tuple[np.ndarray, float, tuple[float, float, float]]:
    """(R, s, t) of 3Dscript's transform that gives *camera* in an output of out_size pixels, shown
    fitted in a view of view_size if given (the inverse of script_camera; for Record)."""
    k = _camera_scale(extent, out_size, view_size)
    return (np.asarray(camera.rotation, dtype=np.float64).copy(), float(camera.zoom) / k,
            (float(camera.pan[0]) / k, float(camera.pan[1]) / k, 0.0))


def clip_um_per_unit(rotation, voxel) -> float:
    """µm along the view ray per unit of 3Dscript's front/back clipping.

    3Dscript measures the clipping depth in input voxels along the ray (OpenCLRaycaster: the
    output z of the volume centre times the length of the inverse transform's z column): one unit
    is 1 / |n / v| µm for the view direction n (model space) and the voxel size v; v for cubic
    voxels.
    """
    n = np.asarray(rotation, dtype=np.float64)[2]
    v = np.asarray(voxel, dtype=np.float64)
    q = float(np.linalg.norm(n / np.where(v > 0, v, 1.0)))
    return 1.0 / q if q > 0 and math.isfinite(q) else float(v[0])


def algorithm_name(value: float) -> str:
    """3Dscript's "rendering algorithm" value as an msr_volume algorithm."""
    v = _finite(value, 0.0)
    if v < 0:     # 3Dscript: any negative value is maximum intensity; -2 and -3 are this viewer's additions
        return "mean" if v <= -2.5 else "minip" if v <= -1.5 else "mip"
    return "independent" if _jround(v) == 0 else "combined"


@dataclass
class Frame:
    """What one animation frame shows: copies to assign to the view."""
    index: int
    camera: Camera
    channels: list[ChannelSettings]
    settings: RenderSettings
    timepoint: int


class Baseline:
    """The interactive state an animation starts from and returns to.

    3Dscript starts every run from the renderer's current state; here that is the 3D view's
    camera, channels (copied, plus the live objects for the restore), render settings and time
    point.  *view* needs volume, camera, width(), height() and devicePixelRatioF().
    """

    def __init__(self, view, channels: list[ChannelSettings], settings: RenderSettings, timepoint: int = 1,
                 n_timepoints: int = 1, source_shape=None, source_voxel=None):
        vol = view.volume
        self.volume = vol
        self.shown = vol          # the volume the session shows (AnimationWindow: also its time points)
        self.camera = view.camera.copy()
        self.live = list(channels)
        self.channels = [cs.copy() for cs in channels]
        self.settings_live = settings
        self.settings = settings.copy()
        self.auto_fit = ((view._auto_fit, view._fit_state)
                         if hasattr(view, "_auto_fit") and hasattr(view, "_fit_state") else None)
        self.timepoint = max(1, int(timepoint))
        self.n_timepoints = max(1, int(n_timepoints))
        if source_shape is None:
            d, h, w = vol.source_shape if vol is not None else (1, 1, 1)
            source_shape = (w, h, d)
        self.source_shape = tuple(max(1, int(v)) for v in source_shape)
        sv = source_voxel or (vol.source_voxel if vol is not None else (1.0, 1.0, 1.0))
        self.z_scale = float(getattr(vol, "z_scale", 1.0) or 1.0) if vol is not None else 1.0
        self.voxel = (float(sv[0]), float(sv[1]), float(sv[2]) * self.z_scale)   # model µm per source voxel
        self.extent = tuple(float(e) for e in vol.extent) if vol is not None else (1.0, 1.0, 1.0)
        self.center = tuple(e / 2.0 for e in self.extent)
        self.logical_size = (max(1, view.width()), max(1, view.height()))
        dpr = float(view.devicePixelRatioF()) if hasattr(view, "devicePixelRatioF") else 1.0
        self.size = tuple(max(1, round(v * dpr)) for v in self.logical_size)
        w, h, d = self.source_shape
        self.half_diagonal = 0.5 * math.sqrt(w * w + h * h + d * d)
        self.initial = A.initial_state(len(self.channels), self.source_shape,
                                       [self._channel_state(cs) for cs in self.channels], self._global_state())

    @classmethod
    def from_host(cls, host) -> "Baseline":
        return cls(host.volume_view, host.animation_channels(), host.animation_render_settings(),
                   host.animation_current_timepoint(), host.animation_timepoints(),
                   host.animation_source_shape(), host.animation_voxel_um())

    def _channel_state(self, cs: ChannelSettings) -> dict:
        w, h, d = self.source_shape
        unit = clip_um_per_unit(self.camera.rotation, self.voxel)
        color = tuple(float(c) for c in cs.lut_table()[255]) if cs.lut else _rgb255(cs.color)
        x0, x1, y0, y1, z0, z1 = (float(c) for c in cs.crop)
        amin, amax = (cs.cmin, cs.cmax) if cs.alpha_linked else (cs.amin, cs.amax)
        return {
            "min intensity": float(cs.cmin), "max intensity": float(cs.cmax), "intensity gamma": float(cs.cgamma),
            "min alpha": float(amin), "max alpha": float(amax), "alpha gamma": float(cs.agamma),
            "weight": float(cs.weight), "color": color,
            "bounding box min x": x0 * w, "bounding box max x": x1 * w, "bounding box min y": y0 * h,
            "bounding box max y": y1 * h, "bounding box min z": z0 * d, "bounding box max z": z1 * d,
            "front clipping": -self.half_diagonal if cs.near is None else float(cs.near) / unit,
            "back clipping": self.half_diagonal if cs.far is None else float(cs.far) / unit,
            "lighting": min(max(float(cs.light_weight), 0.0), 1.0) if cs.use_light else 0.0,
            "object light": float(cs.k_object),
            "diffuse light": float(cs.k_diffuse), "specular light": float(cs.k_specular),
            "shininess": float(cs.shininess), "lookup table": 1.0 if cs.lut else 0.0,
        }

    def _global_state(self) -> dict:
        s = self.settings
        length = s.scalebar_length
        if length is None:   # the automatic length shown now
            bar = scalebar_geometry(self.camera, self.volume, dataclasses.replace(s, show_scalebar=True),
                                    *self.logical_size) if self.volume is not None else None
            length = bar.length if bar is not None else 100.0
        pos = SCALEBAR_POSITIONS.index(s.scalebar_position) if s.scalebar_position in SCALEBAR_POSITIONS else 8
        return {
            "background color": _rgb255(s.background), "timepoint": float(self.timepoint),
            "rendering algorithm": ALGORITHM_VALUES.get(s.algorithm, 0.0),
            "scalebar visibility": 1.0 if s.show_scalebar else 0.0, "scalebar color": _rgb255(s.scalebar_color),
            "scalebar length": float(length), "scalebar width": float(s.scalebar_width),
            "scalebar position": float(pos), "scalebar offset": float(s.scalebar_offset),
            "bounding box visibility": 1.0 if s.show_box else 0.0, "bounding box color": _rgb255(s.box_color),
            "bounding box width": float(s.box_width),
        }

    def ranges(self) -> dict:
        """Valid ranges of the properties, for the completion's descriptions."""
        w, h, d = self.source_shape
        out: dict = {}
        if self.volume is not None and self.volume.channels:
            per = [(float(c.data_min), float(c.data_max)) for c in self.volume.channels]
            for key in ("min intensity", "max intensity", "min alpha", "max alpha", "intensity", "alpha"):
                out[key] = per
        for axis, n in (("x", w), ("y", h), ("z", d)):
            for key in (f"bounding box min {axis}", f"bounding box max {axis}", f"bounding box {axis}"):
                out[key] = (0.0, float(n))
        for key in ("front clipping", "back clipping", "front/back clipping"):
            out[key] = (-self.half_diagonal, self.half_diagonal)
        out.update({"timepoint": (1.0, float(self.n_timepoints)), "weight": (0.0, 1.0), "lighting": (0.0, 1.0),
                    "rendering algorithm": (-3.0, 1.0), "scalebar position": (0.0, 11.0),
                    "scalebar visibility": (0.0, 1.0), "bounding box visibility": (0.0, 1.0)})
        for key in ("color", "background color", "scalebar color", "bounding box color"):
            out[key] = (0.0, 255.0)
        return out


class FrameMapper:
    """Frames of a parsed script -> Frame (camera, channels, settings, time point) for the view."""

    def __init__(self, program: A.Program, base: Baseline):
        self.program = program
        self.base = base
        self.evaluator = program.evaluator(base.initial, base.center)   # AnimationError: channel out of range
        n = len(base.channels)
        self.alpha_set = [False] * n
        for a in program.actions:
            if a.kind != "change" or a.prop is None:
                continue
            if a.prop.keyword in _ALPHA_PROPS:
                for c in range(n):
                    if a.scope == "all" or (a.scope == "channel" and a.channel == c):
                        self.alpha_set[c] = True
        self.notes: list[str] = []

    @property
    def frame_count(self) -> int:
        return self.program.frame_count

    def frame(self, t: int, out_size, view_size=None) -> Frame:
        """Frame *t* for an output of out_size pixels (shown in a view of view_size, if given).

        Raises msr_animation.AnimationError when a macro fails.
        """
        st = self.evaluator.state(t)
        b = self.base
        rot, s, tr = A.decompose(st.transform, b.center)
        if s < 0 and not any(n.startswith("A negative zoom") for n in self.notes):
            self.notes.append("A negative zoom is shown as a rotation by 180 degrees in the screen plane.")
        cam = script_camera(rot, s, tr, b.extent, out_size, view_size)
        unit = clip_um_per_unit(cam.rotation, b.voxel)
        channels = [self._channel(c, d, unit) for c, d in enumerate(st.channels)]
        g = st.globals
        tp = _finite(g["timepoint"], b.timepoint)
        return Frame(st.frame, cam, channels, self._settings(g), min(max(_jround(tp), 1), b.n_timepoints))

    def _channel(self, c: int, d: dict, unit: float) -> ChannelSettings:
        b = self.base
        d0, cs = b.initial.channels[c], b.channels[c].copy()

        def changed(key: str) -> bool:
            return d[key] != d0[key]

        cs.cmin, cs.cmax = float(d["min intensity"]), float(d["max intensity"])
        cs.cgamma = float(d["intensity gamma"])
        if self.alpha_set[c]:
            cs.alpha_linked = False
            cs.amin, cs.amax = float(d["min alpha"]), float(d["max alpha"])
        elif cs.alpha_linked:
            cs.amin, cs.amax = cs.cmin, cs.cmax
        cs.agamma = float(d["alpha gamma"])
        cs.weight = float(d["weight"])
        if not d["lookup table"] > 0 and (cs.lut is not None or changed("color")):
            cs.lut = None                 # fixed channel colour (with the LUT on, the LUT is used)
            cs.color = _rgb01(d["color"])
        w, h, dz = b.source_shape
        crop = list(cs.crop)
        for i, (key, n) in enumerate(zip(_BOX_KEYS, (w, w, h, h, dz, dz))):
            if changed(key):
                crop[i] = min(max(_jround(_finite(d[key], crop[i] * n)) / n, 0.0), 1.0)
        cs.crop = tuple(crop)
        if changed("front clipping"):
            v = float(d["front clipping"])
            cs.near = None if not math.isfinite(v) or v <= -b.half_diagonal else v * unit
        if changed("back clipping"):
            v = float(d["back clipping"])
            cs.far = None if not math.isfinite(v) or v >= b.half_diagonal else v * unit
        if changed("lighting"):   # 3Dscript's 0..1 value: in between blends from unlit to lit
            v = _finite(d["lighting"], 0.0)
            cs.use_light, cs.light_weight = v > 0, min(max(v, 0.0), 1.0)
        cs.k_object, cs.k_diffuse = float(d["object light"]), float(d["diffuse light"])
        cs.k_specular, cs.shininess = float(d["specular light"]), float(d["shininess"])
        return cs

    def _settings(self, g: dict) -> RenderSettings:
        g0, s = self.base.initial.globals, self.base.settings.copy()
        live = self.base.settings_live
        for f in _LIGHT_SETTINGS:     # not in the script language: always the 3D tab's light and crop box as they are now
            setattr(s, f, getattr(live, f))

        def changed(key: str) -> bool:
            return g[key] != g0[key]

        def value(key: str, default: float) -> float:
            return _finite(g[key], default)

        if changed("background color"):
            s.background = _rgb01(g["background color"])
        if changed("rendering algorithm"):
            s.algorithm = algorithm_name(g["rendering algorithm"])
        if changed("scalebar visibility"):
            s.show_scalebar = value("scalebar visibility", 1.0) > 0.5
        if changed("scalebar color"):
            s.scalebar_color = _rgb01(g["scalebar color"])
        if changed("scalebar length"):
            v = value("scalebar length", 0.0)
            s.scalebar_length = v if v > 0 else None
        if changed("scalebar width"):
            s.scalebar_width = max(value("scalebar width", s.scalebar_width), 0.0)
        if changed("scalebar position"):
            s.scalebar_position = SCALEBAR_POSITIONS[min(max(int(value("scalebar position", 8.0)), 0), 11)]
        if changed("scalebar offset"):
            s.scalebar_offset = value("scalebar offset", s.scalebar_offset)
        if changed("bounding box visibility"):
            s.show_box = value("bounding box visibility", 1.0) > 0.5
        if changed("bounding box color"):
            s.box_color = _rgb01(g["bounding box color"])
        if changed("bounding box width"):
            s.box_width = max(value("bounding box width", s.box_width), 0.0)
        return s


# -----------------------------------------------------------------------------
# writing frames
# -----------------------------------------------------------------------------

@dataclass
class RenderOptions:
    """What Render video writes: fmt "mp4" | "png" | "tif", the size in pixels, the frame range."""
    path: str
    fmt: str = "mp4"
    width: int = 640
    height: int = 480
    fps: float = PREVIEW_FPS
    first: int = 0
    last: int | None = None      # None: the last frame of the script


def _call_with_timeout(fn: Callable[[], None], timeout: float) -> bool:
    """Call fn in a daemon thread and wait at most *timeout* s for it (True if it returned by then).

    For calls that may hang on the system: killing a process that is stuck on a network share."""
    t = threading.Thread(target=fn, name="animation-writer-stop", daemon=True)
    t.start()
    t.join(max(0.0, timeout))
    return not t.is_alive()


class FrameWriter:
    """Writes RGB frames ((h, w, 3) uint8) in a thread with a bounded queue: an MP4
    (msr_video.FFmpegWriter), numbered PNG files (name_0000.png ...) or one multi-page TIFF.

    The thread owns the file: it writes the frames and finishes the file after finish(), so the GUI
    never waits for the disk or ffmpeg (put() with a timeout, finish() and done return at once).
    abort() stops ffmpeg first, then waits a bounded time for the thread.  A failed or aborted MP4 is
    deleted (ffmpeg stopped, its log closed); PNG files and TIFF pages written so far stay.
    """

    def __init__(self, fmt: str, path: str, width: int, height: int, fps: float = PREVIEW_FPS,
                 n_frames: int = 1, digits: int = 4):
        if fmt not in FORMATS:
            raise ValueError(f"unknown format {fmt!r}")
        self.fmt, self.path, self.width, self.height, self.fps = fmt, path, int(width), int(height), float(fps)
        self.digits = max(4, int(digits))
        self.error: str | None = None
        self.files: list[str] = []
        self.count = 0
        self._aborted = False
        self._finishing = False
        self._sink_lock = threading.Lock()
        self._sink_ended = False
        self._sink = None
        if fmt == "mp4":
            import msr_video
            self._sink = msr_video.FFmpegWriter(path, self.width, self.height, self.fps)
        elif fmt == "tif":
            import msr_reader
            import tifffile
            big = self.width * self.height * 3 * max(1, int(n_frames)) > 3_500_000_000
            self._sink = tifffile.TiffWriter(msr_reader._fs_path(path), bigtiff=big)
        self._queue: queue.Queue = queue.Queue(maxsize=4)
        self._thread = threading.Thread(target=self._run, name="animation-writer", daemon=True)
        self._thread.start()

    def frame_path(self, index: int) -> str:
        base, ext = os.path.splitext(self.path)
        return f"{base}_{int(index):0{self.digits}d}{ext or '.png'}"

    @property
    def done(self) -> bool:
        """True once the thread has ended: the file is finished, failed or abandoned."""
        return not self._thread.is_alive()

    def put(self, rgb: np.ndarray, index: int, timeout: float | None = None) -> bool:
        """Queue one frame: True when it is queued, False if four frames were still pending after
        *timeout* seconds (None: wait as long as the thread writes).  RuntimeError after a write
        error, abort() or finish(), or when the thread has ended: it never waits for a writer that
        is gone."""
        deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        while True:
            if self.error:
                raise RuntimeError(self.error)
            if self._aborted or self._finishing or not self._thread.is_alive():
                raise RuntimeError("the file is no longer written (the writer was stopped)")
            step = 0.1 if deadline is None else min(0.1, max(0.0, deadline - time.monotonic()))
            try:
                self._queue.put((int(index), rgb), timeout=step)
            except queue.Full:
                if deadline is not None and time.monotonic() >= deadline:
                    return False
                continue
            if self._aborted:            # room made by abort() itself: the frame is not written
                raise RuntimeError("the file is no longer written (the writer was stopped)")
            return True

    def _run(self) -> None:
        ok = False
        try:
            while True:
                item = self._queue.get()
                if item is None or self._aborted:
                    ok = item is None and not self._aborted
                    break
                try:
                    self._write(*item)
                    self.count += 1
                except Exception as exc:   # reported by put() / close() in the GUI thread
                    self.error = f"{type(exc).__name__}: {exc}"
                    break
        except BaseException as exc:      # the thread must always end the file
            self.error = self.error or f"{type(exc).__name__}: {exc}"
        finally:
            self._drain()
            self._end_sink(ok and self.error is None and not self._aborted)

    def _drain(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _end_sink(self, ok: bool) -> None:
        """Finish the file (ok) or abandon it, once: an MP4 that failed is deleted (also when ffmpeg
        fails while finishing it: no corrupt video, no open log or pipe); a TIFF keeps its pages."""
        with self._sink_lock:
            if self._sink_ended:
                return
            self._sink_ended = True
        sink = self._sink
        if sink is None:
            return
        if ok:
            try:
                sink.close()
                return
            except Exception as exc:
                self.error = self.error or f"{type(exc).__name__}: {exc}"
                if self.fmt != "mp4":
                    return
        try:
            if self.fmt == "mp4":
                sink.abort()          # kills ffmpeg if it still runs, closes its log, deletes the file
            else:
                sink.close()
        except Exception:
            pass

    def _write(self, index: int, rgb: np.ndarray) -> None:
        rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
        if self.fmt == "mp4":
            self._sink.write(rgb.tobytes())
        elif self.fmt == "tif":
            self._sink.write(rgb, photometric="rgb", contiguous=True)
        else:
            path = self.frame_path(index)
            if not rgb_to_qimage(rgb).save(path, "PNG"):
                raise OSError(f"could not write {path}")
            self.files.append(path)

    def finish(self) -> bool:
        """Ask the thread to finish the file after the pending frames; returns at once (see done).
        False while the queue is full: call again."""
        if self._finishing or not self._thread.is_alive():
            self._finishing = True
            return True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            return False
        self._finishing = True
        return True

    def close(self, timeout: float | None = None) -> None:
        """Write the pending frames and finish the file, waiting for the thread (at most *timeout* s,
        None: until it has ended); RuntimeError if anything failed or it is not finished by then."""
        deadline = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        while not self.finish():
            if deadline is not None and time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        self._thread.join(None if deadline is None else max(0.0, deadline - time.monotonic()))
        if self._thread.is_alive():
            raise RuntimeError(self.error or "the file is still being written")
        if self.error:
            raise RuntimeError(self.error)

    def abort(self, timeout: float = ABORT_WAIT_S) -> bool:
        """Stop writing (cancel or error) without waiting long: an MP4 is deleted, PNG files and TIFF
        pages written so far stay.

        ffmpeg is stopped first (a write or the finishing blocked on its pipe returns), then the
        thread is given at most *timeout* s; True if it has ended by then (otherwise it finishes the
        clean-up by itself once the disk answers)."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        self._aborted = True
        self._drain()
        try:
            self._queue.put_nowait(None)      # wakes the thread if it waits for a frame
        except queue.Full:
            pass
        if self.fmt == "mp4" and self._sink is not None:
            with self._sink_lock:
                self._sink_ended = True       # the thread does not finish the file any more
            _call_with_timeout(self._kill_sink, timeout)
        self._thread.join(max(0.0, deadline - time.monotonic()))
        return not self._thread.is_alive()

    def _kill_sink(self) -> None:
        try:
            self._sink.abort()                # FFmpegWriter.abort: kill, close the log, delete the file
        except Exception:
            pass


# -----------------------------------------------------------------------------
# editor: analysis, colouring, completion
# -----------------------------------------------------------------------------

@dataclass
class ScriptContext:
    """What the completion knows about the data (see msr_animation.complete)."""
    n_channels: int | None = None
    names: list[str] = field(default_factory=list)
    state: A.State | None = None
    ranges: dict | None = None


def _internal_text(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text if len(text) <= 300 else text[:297] + "…"


class _TimepointMissing(Exception):
    """A time point of the script could not be loaded while rendering (the text says why)."""


class _BrokenProgram:
    """Stands in for msr_animation.Program when reading the script failed unexpectedly (a bug or an
    exhausted resource in the language core): one error, nothing to play, the editor stays usable."""

    ok = False

    def __init__(self, text: str, exc: BaseException):
        self.text = text
        self.actions: list = []
        self.functions: dict = {}
        self.frame_count = 1
        end = text.find("\n")
        end = len(text) if end < 0 else end
        self.errors = [A.ScriptError(1, 0, f"The script could not be read (internal error: {_internal_text(exc)})",
                                     0, max(end, 0))]
        self.warnings: list = []

    def check(self, n_channels: int) -> list:
        return []

    def evaluator(self, *args, **kwargs):
        raise A.AnimationError(self.errors[0].message)


class _Analysis:
    """One parse of the editor text: errors, warnings and the colouring spans of every line.

    An unexpected exception of the language core (parse, check, highlight) becomes an error of the
    script instead of reaching Qt: typing, colouring and the gutter go on working."""

    def __init__(self, text: str, n_channels: int | None):
        self.text = text
        self.n_channels = n_channels
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        try:
            self._analyse(text, n_channels)
        except Exception as exc:
            self._analyse(text, n_channels, broken=exc)

    def _analyse(self, text: str, n_channels: int | None, broken: Exception | None = None) -> None:
        self.program = None
        if broken is None:
            try:
                self.program = A.parse(text)
            except Exception as exc:
                broken = exc
        if broken is not None:
            self.program = _BrokenProgram(text, broken)
        try:
            extra = self.program.check(n_channels) if n_channels else []
        except Exception:
            extra = []
        self.errors = sorted(self.program.errors + extra, key=lambda e: (e.line, e.column))
        self.warnings = list(self.program.warnings)
        self.lines: list[list[tuple[int, int, str]]] = [[] for _ in self.starts]
        self.blocks: list[tuple[int, int]] = []     # script blocks (document offsets)
        problems = [A.Span(e.start, e.end, e.severity) for e in self.program.errors + self.program.warnings]
        spans = problems
        if len(text) <= MAX_HIGHLIGHT and broken is None:
            try:
                spans = A.highlight(text, self.program)
            except Exception:
                spans = problems
        spans = spans + [A.Span(e.start, e.end, "error") for e in extra]
        for sp in spans:
            if sp.kind == "script":
                self.blocks.append((sp.start, sp.end))
            self._add(sp.start, sp.end, sp.kind)
        self.problems: dict[int, list[A.ScriptError]] = {}
        for e in self.errors + self.warnings:
            self.problems.setdefault(e.line - 1, []).append(e)

    def _add(self, s: int, e: int, kind: str) -> None:
        """Split a span into per-line (start column, end column, kind) pieces."""
        n = len(self.starts)
        i = max(bisect.bisect_right(self.starts, s) - 1, 0)
        while i < n:
            ls = self.starts[i]
            le = self.starts[i + 1] - 1 if i + 1 < n else len(self.text)
            a, b = max(s, ls), min(e, le)
            if b > a:
                self.lines[i].append((a - ls, b - ls, kind))
            elif kind in ("error", "warning") and s >= le:   # at the end of the line: its last character
                self.lines[i].append((max(le - ls - 1, 0), max(le - ls, 1), kind))
                break
            if e <= le:
                break
            i += 1

    def sig(self, i: int) -> int:
        """A signature of line i's spans (the block state, so changed lines are recoloured)."""
        return hash(tuple(self.lines[i])) & 0x3FFFFFFF if 0 <= i < len(self.lines) else 0

    def severity(self, i: int) -> str | None:
        probs = self.problems.get(i, ())
        if any(p.severity == "error" for p in probs):
            return "error"
        return "warning" if probs else None

    def in_script(self, pos: int) -> bool:
        return any(s <= pos <= e for s, e in self.blocks)


_DARK_STYLE = {"keyword": ("#79b8ff", False), "number": ("#f0a35e", False), "value": ("#85e89d", False),
               "transition": ("#d2a8ff", False), "macro": ("#ffd866", False), "comment": ("#7f8a93", True)}
_LIGHT_STYLE = {"keyword": ("#0550ae", False), "number": ("#b35900", False), "value": ("#116329", False),
                "transition": ("#8250df", False), "macro": ("#7d5400", False), "comment": ("#6e7781", True)}
UNDERLINE = {"error": "#ff5555", "warning": "#e0a040"}


def _formats(dark: bool) -> dict[str, QtGui.QTextCharFormat]:
    out = {}
    for kind, (color, italic) in (_DARK_STYLE if dark else _LIGHT_STYLE).items():
        f = QtGui.QTextCharFormat()
        f.setForeground(QtGui.QColor(color))
        f.setFontItalic(italic)
        out[kind] = f
    f = QtGui.QTextCharFormat()
    f.setBackground(QtGui.QColor("#25272d" if dark else "#f1f3f6"))
    out["script"] = f
    return out


class ScriptHighlighter(QtGui.QSyntaxHighlighter):
    """Colours the script from the editor's analysis (msr_animation.highlight)."""

    def __init__(self, editor: "ScriptEditor"):
        super().__init__(editor.document())
        self.editor = editor
        self.formats = _formats(editor.palette().color(QtGui.QPalette.Base).lightness() < 128)

    def highlightBlock(self, text: str) -> None:
        an = self.editor.analysis()
        i = self.currentBlock().blockNumber()
        spans = an.lines[i] if i < len(an.lines) else []
        astral = _ASTRAL.search(text) is not None
        for a, b, kind in spans:
            if astral:
                a, b = _u16(text, a), _u16(text, b)
            if kind in UNDERLINE:
                for k in range(a, max(b, a + 1)):
                    f = QtGui.QTextCharFormat(self.format(k))
                    f.setUnderlineStyle(QtGui.QTextCharFormat.SpellCheckUnderline)
                    f.setUnderlineColor(QtGui.QColor(UNDERLINE[kind]))
                    self.setFormat(k, 1, f)
            elif kind in self.formats:
                f = QtGui.QTextCharFormat(self.format(a))
                f.merge(self.formats[kind])
                self.setFormat(a, b - a, f)
        self.setCurrentBlockState(an.sig(i))


class _SecondClickGuard(QtCore.QObject):
    """After a click on an offer inserted it: the rest of a double click at that spot is dropped.

    The list is gone by then (or shows the next offers, with Auto-insert), so the second click would move
    the text cursor and select a word, or insert the next offer. Qt's double-click rule decides: a left press
    within the double-click interval of the click's press, by the events' timestamps (a slow click, or one
    queued while the GUI thread was busy, counts from when it was made), and within the double-click distance
    of it on each axis (the double-tap distance for touch and pen); a move off that distance ends it, as in Qt.
    That press is dropped up to its release; anything else ends it. The timer only removes the filter.
    """

    _TYPES = (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick, QtCore.QEvent.MouseButtonRelease,
              QtCore.QEvent.MouseMove)

    def __init__(self, parent: QtCore.QObject):
        super().__init__(parent)
        self.pos = QtCore.QPoint()
        self.armed = False
        self._stamp = 0         # the click's press: its timestamp (ms, 0: made by code) ...
        self._seen = 0.0        # ... and when it arrived (time.monotonic(), for events without a timestamp)
        self._held = False      # a press was dropped: its moves and release are dropped too
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._expire)

    def arm(self, press: tuple) -> None:
        """*press*: (global position, timestamp, time.monotonic()) of the press of the click."""
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        self.pos, self._stamp, self._seen = QtCore.QPoint(press[0]), press[1], press[2]
        self._held = False
        if not self.armed:
            app.installEventFilter(self)
            self.armed = True
        self._timer.start(max(QtWidgets.QApplication.doubleClickInterval(), 1))

    def disarm(self) -> None:
        self._timer.stop()
        self._held = False
        if self.armed:
            self.armed = False
            app = QtWidgets.QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)

    def _expire(self) -> None:
        if self._held:
            self._timer.start()   # a dropped press is still down: wait for its release
        else:
            self.disarm()

    def _soon(self, ev) -> bool:
        """Within the double-click interval of the click's press (Qt: press to press, by timestamp)."""
        ts = ev.timestamp()
        dt = ts - self._stamp if ts and self._stamp else (time.monotonic() - self._seen) * 1000.0
        return 0 <= dt < QtWidgets.QApplication.doubleClickInterval()

    def _near(self, ev) -> bool:
        """Within the double-click distance of the click's press on each axis (Qt's rule)."""
        hints = QtGui.QGuiApplication.styleHints()
        name = "mouseDoubleClickDistance" if ev.source() == Qt.MouseEventNotSynthesized else "touchDoubleTapDistance"
        d = getattr(hints, name, QtWidgets.QApplication.startDragDistance)()
        p = ev.globalPos() - self.pos
        return abs(p.x()) <= d and abs(p.y()) <= d

    def eventFilter(self, obj, ev) -> bool:
        t = ev.type()
        if not self.armed or t not in self._TYPES:
            return False
        if t == QtCore.QEvent.MouseMove:
            if self._held and ev.buttons() & Qt.LeftButton:
                return True     # the dropped press is dragged
            if self._held or not self._near(ev):
                self.disarm()   # (its release was lost) / moved off: the next press is no double click
            return False
        if ev.button() != Qt.LeftButton:
            self.disarm()       # another button: not the rest of the double click
            return False
        if t == QtCore.QEvent.MouseButtonRelease:
            if not self._held:
                return False
            self.disarm()       # the double click is over
            return True
        if self._held:
            return True         # the double-click event of the dropped press
        if not (self._soon(ev) and self._near(ev)):
            self.disarm()       # another click: not the rest of the double click
            return False
        self._held = True
        return True


class CompletionPopup(QtWidgets.QFrame):
    """The completion list (3Dscript's offers, the first selected) with the help of the selected one.

    A tool-tip window: it never takes the focus, the editor handles the keys; a click on an offer
    inserts it (as in VS Code), without taking the focus from the editor either.
    """

    chosen = QtCore.pyqtSignal(int)

    def __init__(self, editor: "ScriptEditor"):
        # WindowDoesNotAcceptFocus: a click does not activate it (Windows would take the focus from the
        # editor, which then closes the list before the click arrives)
        super().__init__(editor, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("completion")
        self.setStyleSheet("QFrame#completion { border: 1px solid #5a5a60; }")
        pal = editor.palette()
        self.setPalette(pal)
        self.setAutoFillBackground(True)
        self.list = QtWidgets.QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.list.setUniformItemSizes(True)
        self.list.setFont(editor.font())
        self.list.setPalette(pal)
        self.help = QtWidgets.QLabel()
        self.help.setWordWrap(True)
        self.help.setTextFormat(Qt.PlainText)
        self.help.setContentsMargins(6, 4, 6, 5)
        dim = "color: #a8a8ae;" if pal.color(QtGui.QPalette.Base).lightness() < 128 else "color: #555;"
        self.help.setStyleSheet(dim)
        self.keys = QtWidgets.QLabel()          # the keys hint (Auto-insert off), under the description
        self.keys.setTextFormat(Qt.PlainText)
        self.keys.setContentsMargins(6, 0, 6, 4)
        self.keys.setStyleSheet(dim + " font-style: italic;")
        self.keys.hide()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.help)
        lay.addWidget(self.keys)
        self.items: list[A.Completion] = []
        self.list.currentRowChanged.connect(self._row_changed)
        # one click inserts (VS Code); the rest of a double click is dropped (_SecondClickGuard)
        self._press = (QtCore.QPoint(), 0, 0.0)
        self._second_click = _SecondClickGuard(self)
        self.list.viewport().installEventFilter(self)
        self.list.itemClicked.connect(self._clicked)
        self.list.viewport().setCursor(Qt.PointingHandCursor)

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QtCore.QEvent.MouseButtonPress and obj is self.list.viewport():
            # where and when the click was pressed, for _SecondClickGuard (Qt times a double click from it)
            self._press = (QtCore.QPoint(ev.globalPos()), ev.timestamp(), time.monotonic())
        return False

    def _clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        self._second_click.arm(self._press)
        self.chosen.emit(self.list.row(item))

    def set_items(self, items: list[A.Completion]) -> None:
        self.items = list(items)
        self.list.clear()
        for c in self.items:
            self.list.addItem(c.label)
        self.list.setCurrentRow(0)
        fm = QtGui.QFontMetrics(self.list.font())
        width = max([fm.horizontalAdvance(c.label) for c in self.items] + [120]) + 36
        self.resize_for(min(max(width, 300), 560))

    def set_hint(self, text: str) -> None:
        """A short line about the keys under the description ("" hides it)."""
        if text != self.keys.text():
            self.keys.setText(text)
        self.keys.setVisible(bool(text))
        if self.isVisible():
            self.adjustSize()

    def hint(self) -> str:
        return self.keys.text() if not self.keys.isHidden() else ""

    def resize_for(self, width: int) -> None:
        rows = min(len(self.items), 10)
        row_h = max(self.list.sizeHintForRow(0), QtGui.QFontMetrics(self.list.font()).height() + 4)
        self.list.setFixedHeight(rows * row_h + 4)
        self.help.setFixedWidth(width - 2)
        self.keys.setFixedWidth(width - 2)
        self._row_changed(self.list.currentRow())
        self.setFixedWidth(width)
        self.adjustSize()

    def current(self) -> A.Completion | None:
        r = self.list.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def navigate(self, key: int) -> None:
        n = len(self.items)
        if not n:
            return
        page = max(1, min(n, 10) - 1)
        r = self.list.currentRow()
        r = {Qt.Key_Up: r - 1, Qt.Key_Down: r + 1, Qt.Key_PageUp: r - page, Qt.Key_PageDown: r + page}.get(key, r)
        self.list.setCurrentRow(min(max(r, 0), n - 1))

    def _row_changed(self, r: int) -> None:
        text = self.items[r].description if 0 <= r < len(self.items) else ""
        self.help.setText(text)
        self.help.setVisible(bool(text))
        if self.isVisible():
            self.adjustSize()


class _Gutter(QtWidgets.QWidget):
    """Line numbers and error marks beside the editor."""

    def __init__(self, editor: "ScriptEditor"):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, ev) -> None:
        self.editor.paint_gutter(ev)

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ToolTip:
            text = self.editor.gutter_help(ev.pos().y())
            if text:
                QtWidgets.QToolTip.showText(ev.globalPos(), text, self)
            else:
                QtWidgets.QToolTip.hideText()
            return True
        return super().event(ev)


class ScriptEditor(QtWidgets.QPlainTextEdit):
    """The script editor: line numbers, colouring, errors and 3Dscript's completion.

    *context* is a callable giving a ScriptContext (channel count and names, current values,
    ranges) for the completion; n_channels is used for the channel-number errors.  auto_insert
    (off by default): a single fitting offer is inserted at once and the next offers follow, as in
    3Dscript; off, offers are shown while a word is typed and Enter, Tab or a click inserts the chosen
    one, as in VS Code.
    """

    analysed = QtCore.pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.n_channels: int | None = None
        self.context: Callable[[], ScriptContext] = ScriptContext
        self._auto_insert = False     # Auto-insert: a single offer is inserted at once and chained (3Dscript)
        self.auto_delay = AUTO_DELAY_MS
        self._an: _Analysis | None = None
        self._dirty = True
        self._pending = False
        self._template: tuple[QtGui.QTextCursor, QtGui.QTextCursor] | None = None
        self._navigated = False       # an offer was chosen with the arrow keys
        self._manual = False          # the list was opened with Ctrl+K / Ctrl+Space
        self._chain = 0
        self._popup_start = 0         # document offset where the popup's offers replace text
        self._popup_block = -1
        font = _editor_font()
        self.setFont(font)
        self.setTabStopDistance(4 * QtGui.QFontMetricsF(font).horizontalAdvance(" "))
        self.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.document().contentsChange.connect(self._contents_change)   # before the highlighter reads the analysis
        self.highlighter = ScriptHighlighter(self)
        self.popup = CompletionPopup(self)
        self.popup.chosen.connect(self._accept_row)
        self.gutter = _Gutter(self)
        self.blockCountChanged.connect(self._gutter_width)
        self.updateRequest.connect(self._gutter_update)
        self.cursorPositionChanged.connect(self._caret_moved)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.popup.hide())
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.popup.hide())
        self._auto = QtCore.QTimer(self)
        self._auto.setSingleShot(True)
        self._auto.timeout.connect(self.complete)
        self.viewport().installEventFilter(self)
        self._gutter_width()

    @property
    def auto_insert(self) -> bool:
        """Auto-insert: a single fitting offer is inserted at once and the next ones follow (3Dscript)."""
        return self._auto_insert

    @auto_insert.setter
    def auto_insert(self, on: bool) -> None:
        self._auto_insert = bool(on)
        if self.popup.isVisible():
            self.popup.set_hint("" if self._auto_insert else COMPLETION_HINT)

    # -- analysis --------------------------------------------------------------------

    def analysis(self) -> _Analysis:
        """The parse of the current text (computed again only after a change)."""
        if self._an is None or self._dirty:
            text = self.toPlainText()
            if self._an is None or text != self._an.text or self.n_channels != self._an.n_channels:
                self._an = _Analysis(text, self.n_channels)
                self._schedule_sync()
            self._dirty = False
        return self._an

    def set_channels(self, n: int | None) -> None:
        """The number of channels the script may use (errors for others)."""
        if n != self.n_channels:
            self.n_channels = n
            self._dirty = True
            self._schedule_sync()

    def _contents_change(self, pos: int, removed: int, added: int) -> None:
        if removed or added:
            self._dirty = True
            self._schedule_sync()

    def _schedule_sync(self) -> None:
        if not self._pending:
            self._pending = True
            QtCore.QTimer.singleShot(0, self._sync)

    def _sync(self) -> None:
        """Recolour the lines whose spans changed elsewhere (errors move, headers change dash lines)."""
        self._pending = False
        an = self.analysis()
        block, i = self.document().begin(), 0
        while block.isValid():
            if block.userState() != an.sig(i):
                self.highlighter.rehighlightBlock(block)
            block, i = block.next(), i + 1
        self.gutter.update()
        self.analysed.emit()

    # -- gutter ------------------------------------------------------------------------

    def gutter_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return 18 + self.fontMetrics().horizontalAdvance("9") * max(digits, 2) + 6

    def _gutter_width(self, *_) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _gutter_update(self, rect: QtCore.QRect, dy: int) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._gutter_width()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        cr = self.contentsRect()
        self.gutter.setGeometry(QtCore.QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))
        self.popup.hide()

    def paint_gutter(self, ev) -> None:
        p = QtGui.QPainter(self.gutter)
        pal = self.palette()
        dark = pal.color(QtGui.QPalette.Base).lightness() < 128
        p.fillRect(ev.rect(), QtGui.QColor(34, 34, 38) if dark else QtGui.QColor(240, 240, 242))
        an = self.analysis()
        block = self.firstVisibleBlock()
        n = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        fh = self.fontMetrics().height()
        current = self.textCursor().blockNumber()
        normal = QtGui.QColor(120, 120, 126) if dark else QtGui.QColor(150, 150, 155)
        strong = QtGui.QColor(200, 200, 205) if dark else QtGui.QColor(60, 60, 65)
        while block.isValid() and top <= ev.rect().bottom():
            if block.isVisible() and bottom >= ev.rect().top():
                sev = an.severity(n)
                if sev is not None:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QtGui.QColor(UNDERLINE[sev]))
                    p.drawEllipse(QtCore.QRectF(4.0, top + fh / 2.0 - 3.5, 7.0, 7.0))
                p.setPen(QtGui.QColor(UNDERLINE[sev]) if sev else (strong if n == current else normal))
                p.drawText(0, int(top), self.gutter.width() - 6, fh, Qt.AlignRight | Qt.AlignVCenter, str(n + 1))
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            n += 1
        p.end()

    def gutter_help(self, y: int) -> str:
        block = self.cursorForPosition(QtCore.QPoint(0, y)).block()
        return "\n".join(str(e) for e in self.analysis().problems.get(block.blockNumber(), []))

    # -- keys --------------------------------------------------------------------------

    @staticmethod
    def _is_complete_key(ev) -> bool:
        mods = ev.modifiers() & ~Qt.KeypadModifier
        if not mods & Qt.ControlModifier or mods & Qt.AltModifier:
            return False
        return (ev.key() == Qt.Key_K and not mods & Qt.ShiftModifier) or ev.key() == Qt.Key_Space

    def event(self, ev) -> bool:
        if ev.type() == QtCore.QEvent.ShortcutOverride and self._is_complete_key(ev):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev) -> None:
        key, mods = ev.key(), ev.modifiers()
        if key not in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            self._chain = 0
        if self._is_complete_key(ev):
            self.complete(manual=True)
            return
        plain = not mods & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        vscode = not self.auto_insert
        if (vscode and key not in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta)
                and not (ev.text() and ev.text().isprintable())):
            # a key that types nothing (Enter, Esc, arrows, ...): a list pending from the last letter must not
            # open after it (Enter would then take an offer on the new line)
            self._auto.stop()
        if self.popup.isVisible():
            if key in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
                self.popup.navigate(key)
                self._navigated = True
                return
            if key == Qt.Key_Escape:
                self.popup.hide()
                return
            if vscode and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
                self.popup.hide()   # the caret leaves the word (VS Code closes the list)
            if key == Qt.Key_Tab and plain and not mods & Qt.ShiftModifier:
                self._accept_row(self.popup.list.currentRow())
                return
            if key in (Qt.Key_Return, Qt.Key_Enter) and plain and not mods & Qt.ShiftModifier:
                row = self.popup.list.currentRow()
                if vscode:
                    # as in VS Code: Enter takes the selected offer; one that only repeats the word
                    # already typed (or inserts nothing, "(none)") closes the list, and Enter is a line break
                    c = self.popup.items[row] if 0 <= row < len(self.popup.items) else None
                    if c is not None and c.insert_text.strip() and not self._repeats(c):
                        self._accept_row(row)
                        return
                elif self._manual or self._navigated or self._typed_prefix():
                    # Auto-insert (3Dscript): an offer chosen with the arrow keys, from a Ctrl+K list or
                    # partly typed; else Enter at the end of a line stays Enter
                    self._accept_row(row)
                    return
                self.popup.hide()
        if key == Qt.Key_Tab and plain and not mods & Qt.ShiftModifier:
            if self._to_placeholder(1) or self._leave_template():
                return
        if key == Qt.Key_Backtab or (key == Qt.Key_Tab and mods & Qt.ShiftModifier):
            self._to_placeholder(-1)
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and plain:
            self.newline(plain=bool(mods & Qt.ShiftModifier))
            return
        super().keyPressEvent(ev)
        text = ev.text()
        erase = key in (Qt.Key_Backspace, Qt.Key_Delete)
        if self.auto_insert:   # 3Dscript: the list follows every key and opens after a letter or a blank
            if self.popup.isVisible() and (text or erase):
                self._refresh()
            if text and plain and (text[-1].isalpha() or text[-1] == " ") and not self._mid_word():
                self._auto.start(self.auto_delay)
            elif erase:
                self._auto.stop()
            return
        # VS Code: the list opens while a word is typed and closes when the word ends, so Enter at the
        # end of a line (or after a blank) is always a line break
        ch = text[-1] if text else ""
        if self.popup.isVisible() and (text or erase):
            if _word_char(ch) or (erase and _word_char(self._char_before())):
                self._refresh()
            elif ch == " " or (erase and self._char_before() == " "):
                self._refresh(continuing=True)   # open only while a keyword of several words goes on
            else:
                self.popup.hide()
        if text and plain and ch.isalpha() and not self._mid_word():
            self._auto.start(self.auto_delay)
        elif erase or (text and not _word_char(ch)):
            self._auto.stop()

    def _char_before(self) -> str:
        cur = self.textCursor()
        line = cur.block().text()
        col = _py(line, cur.positionInBlock())
        return line[col - 1] if col > 0 else ""

    def _repeats(self, c: A.Completion) -> bool:
        """True when an offer would only put back what is typed (the word is already complete)."""
        if c.placeholders:
            return False
        typed = self.toPlainText()[c.replace_start:c.replace_end]
        return bool(typed) and typed.rstrip() == c.insert_text.rstrip()   # offers end with their blank

    def _mid_word(self) -> bool:
        """True when a word goes on right of the caret (editing inside a word: no automatic completion)."""
        cur = self.textCursor()
        line = cur.block().text()
        col = _py(line, cur.positionInBlock())
        return col < len(line) and (line[col].isalnum() or line[col] == "_")

    def focusOutEvent(self, ev) -> None:
        super().focusOutEvent(ev)
        QtCore.QTimer.singleShot(0, self._hide_unfocused)

    def _hide_unfocused(self) -> None:
        if not self.hasFocus():
            self._auto.stop()   # no list opening later in an editor that lost the keyboard
            self.popup.hide()

    def hideEvent(self, ev) -> None:
        self._auto.stop()
        self.popup.hide()
        super().hideEvent(ev)

    # -- completion ----------------------------------------------------------------------

    def _offers(self) -> list[A.Completion]:
        """3Dscript's offers at the caret; a selection (a placeholder) is replaced by the offer.
        Never raises (the completion must never break typing)."""
        cur = self.textCursor()
        text = self.toPlainText()
        a, b = _py(text, cur.selectionStart()), _py(text, cur.selectionEnd())
        work = text[:a] + text[b:] if b > a else text
        try:
            ctx = self.context()
        except Exception:   # the data is not known now: offers without names, values and ranges
            ctx = ScriptContext(self.n_channels)
        try:
            items = list(A.complete(work, a, ctx.n_channels, ctx.state, ctx.ranges, ctx.names))
            for c in items:
                c.replace_end = b
        except Exception:
            items = []
        return items

    def complete(self, manual: bool = False) -> None:
        """Offer completions at the caret (Ctrl+K: *manual*, or by itself after a letter, a blank or Enter).
        With Auto-insert a single offer is inserted at once (3Dscript, also with Ctrl+K), else it is
        shown as a list of one."""
        self._auto.stop()
        if not manual and not self.isVisible():
            return   # (a hidden editor gets no list)
        if not manual and not self.auto_insert and self.popup.isVisible():
            self._refresh()   # already open: follow the typing, keep the offer chosen with the arrow keys
            return
        items = self._offers()
        if not items or (not manual and not self.auto_insert and all(self._repeats(c) for c in items)):
            self.popup.hide()   # (a word typed in full is not offered again by itself)
            return
        if len(items) == 1 and self.auto_insert and self._chain < CHAIN_LIMIT:
            self._accept(items[0])
            return
        self._show(items)
        self._manual = manual
        if not self.auto_insert:
            self._preselect()

    def _refresh(self, continuing: bool = False) -> None:
        """Filter the open list after a key (a single offer is not inserted here).  *continuing* (a blank
        typed): the list stays only for offers that go on from before the blank ("max" -> "max
        intensity").  Without Auto-insert a list opened with Ctrl+K or chosen in with the arrow keys
        stays so, with the offer chosen still selected if it is still offered."""
        items = self._offers()
        if continuing:
            caret = _py(self.toPlainText(), self.textCursor().position())
            items = items if any(c.replace_start < caret for c in items) else []
        if not items:
            self.popup.hide()
            return
        if self.auto_insert:   # 3Dscript: the list starts over
            self._show(items)
            return
        manual, navigated = self._manual, self._navigated
        row = self.popup.list.currentRow()
        chosen = self.popup.items[row].label if navigated and 0 <= row < len(self.popup.items) else None
        self._show(items)
        self._manual, self._navigated = manual, navigated
        labels = [c.label for c in items]
        if chosen in labels:
            self.popup.list.setCurrentRow(labels.index(chosen))
        else:
            self._navigated = False
            self._preselect()

    def _preselect(self) -> None:
        """VS Code: an offer that matches the word typed in full is selected (Enter is then a line break),
        so "ease" is not taken for "ease-in-out"."""
        for i, c in enumerate(self.popup.items):
            if self._repeats(c):
                self.popup.list.setCurrentRow(i)
                return

    def _show(self, items: list[A.Completion]) -> None:
        self._popup_start = min(c.replace_start for c in items)
        self._popup_block = self.textCursor().blockNumber()
        self._navigated = self._manual = False
        self.popup.set_hint("" if self.auto_insert else COMPLETION_HINT)
        self.popup.set_items(items)
        text = self.toPlainText()
        cur = QtGui.QTextCursor(self.document())
        cur.setPosition(min(_u16(text, self._popup_start), self.document().characterCount() - 1))
        rect = self.cursorRect(cur)
        pt = self.viewport().mapToGlobal(rect.bottomLeft())
        screen = QtWidgets.QApplication.screenAt(pt) or QtWidgets.QApplication.primaryScreen()
        avail = screen.availableGeometry()
        size = self.popup.size()
        x = min(max(pt.x() - 4, avail.left()), avail.right() - size.width())
        y = pt.y() + 2
        if y + size.height() > avail.bottom():
            y = self.viewport().mapToGlobal(rect.topLeft()).y() - size.height() - 2
        self.popup.move(x, max(y, avail.top()))
        self.popup.show()
        self.popup.raise_()

    def _typed_prefix(self) -> bool:
        return _py(self.toPlainText(), self.textCursor().position()) > self._popup_start

    def _accept_row(self, row: int) -> None:
        if 0 <= row < len(self.popup.items):
            self._accept(self.popup.items[row])

    def _accept(self, c: A.Completion) -> None:
        """Insert an offer; select its first placeholder, else go on completing: the offers at the new
        position are shown (with Auto-insert a single one is inserted at once: 3Dscript chains)."""
        if self.isReadOnly():   # (while a video renders; a QTextCursor edits a read-only editor too)
            self.popup.hide()
            return
        if not self.auto_insert:
            self._auto.stop()   # nothing opens by itself after an insertion (VS Code)
        self.popup.hide()
        self._navigated = False
        text = self.toPlainText()
        s16, e16 = _u16(text, c.replace_start), _u16(text, c.replace_end)
        ins = c.insert_text
        cur = self.textCursor()
        cur.beginEditBlock()
        cur.setPosition(s16)
        cur.setPosition(e16, QtGui.QTextCursor.KeepAnchor)
        cur.insertText(ins)
        cur.endEditBlock()
        end16 = s16 + _u16(ins, len(ins))
        template = None
        if c.placeholders:
            a, b = c.placeholders[0]
            cur.setPosition(s16 + _u16(ins, a))
            cur.setPosition(s16 + _u16(ins, b), QtGui.QTextCursor.KeepAnchor)
            start = QtGui.QTextCursor(self.document())
            start.setPosition(s16)
            start.setKeepPositionOnInsert(True)
            end = QtGui.QTextCursor(self.document())
            end.setPosition(end16)
            template = (start, end)
        else:
            cur.setPosition(end16)
        self._template = None
        self.setTextCursor(cur)
        self._template = template
        if self.auto_insert and ins and not c.placeholders and (ins[-1] == " " or ins[-1].isalpha()):
            self._chain += 1     # 3Dscript goes on completing; without Auto-insert the list closes (VS Code)
            self._auto.start(0)

    # -- placeholders, Enter ---------------------------------------------------------------

    def _caret_moved(self) -> None:
        cur = self.textCursor()
        if self._template is not None:
            s, e = self._template[0].position(), self._template[1].position()
            if not (s <= cur.selectionStart() and cur.selectionEnd() <= e):
                self._template = None
        if self.popup.isVisible():
            p = _py(self.toPlainText(), cur.position())
            if p < self._popup_start or cur.blockNumber() != self._popup_block:
                self.popup.hide()
            elif not self.auto_insert and (cur.hasSelection() or self._mid_word()):
                self.popup.hide()   # VS Code: a selection or a caret inside a word closes the list

    def _to_placeholder(self, direction: int) -> bool:
        """Select the next (or previous) <placeholder> of the caret's line."""
        cur = self.textCursor()
        block = cur.block()
        line, base = block.text(), block.position()
        a, b = cur.selectionStart() - base, cur.selectionEnd() - base
        found = [(_u16(line, m.start()), _u16(line, m.end())) for m in _PLACEHOLDER.finditer(line)]
        if direction > 0:
            found = [m for m in found if m[0] >= b]
        else:
            found = [m for m in found if m[1] <= a][::-1]
        if not found:
            return False
        s, e = found[0]
        cur.setPosition(base + s)
        cur.setPosition(base + e, QtGui.QTextCursor.KeepAnchor)
        self.setTextCursor(cur)
        return True

    def _leave_template(self) -> bool:
        """Move the caret to the end of the last inserted template if it is still inside it."""
        if self._template is None:
            return False
        end = self._template[1].position()
        cur = self.textCursor()
        self._template = None
        if cur.hasSelection() or cur.position() < end:
            cur.setPosition(end)
            self.setTextCursor(cur)
            return True
        return False

    def newline(self, plain: bool = False) -> None:
        """Enter: "- " after a "...:" or "- ..." line (an empty "- " line is cleared instead), the
        indentation inside script blocks, and the skeleton of an undefined macro (3Dscript)."""
        if self.isReadOnly():   # (while a video renders)
            return
        if not plain and self._leave_template():
            return
        self._template = None
        cur = self.textCursor()
        if cur.hasSelection():
            cur.removeSelectedText()
        block = cur.block()
        line = block.text()
        col = _py(line, cur.positionInBlock())
        before, after = line[:col], line[col:]
        if not plain and before.strip() == "-" and not after.strip():
            cur.beginEditBlock()
            try:
                cur.movePosition(QtGui.QTextCursor.StartOfBlock)
                cur.movePosition(QtGui.QTextCursor.EndOfBlock, QtGui.QTextCursor.KeepAnchor)
                cur.removeSelectedText()
            finally:
                cur.endEditBlock()
            self.setTextCursor(cur)
            return
        an = self.analysis()
        in_script = an.in_script(_py(an.text, cur.position()))
        insert = "\n"
        if in_script and not plain:
            indent = re.match(r"[ \t]*", before).group()
            insert = "\n" + indent + ("\t" if before.rstrip().endswith("{") else "")
        elif not plain:
            try:
                insert = "\n" + str(A.continue_list(before) or "")
            except Exception:   # Enter must always insert its line break
                insert = "\n"
        skeleton = ""
        if not plain and not in_script:
            try:
                skeleton = "".join(A.macro_skeleton(n) for n in self._missing_macros(line))
            except Exception:
                skeleton = ""
        cur.beginEditBlock()        # one undo step; always closed again (an open block would swallow later edits)
        try:
            cur.insertText(insert)
            if skeleton:
                keep = cur.position()
                text = self.toPlainText()
                end = QtGui.QTextCursor(self.document())
                end.movePosition(QtGui.QTextCursor.End)
                sep = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
                end.insertText(sep + skeleton)
                cur.setPosition(keep)
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.ensureCursorVisible()
        if self.auto_insert and not in_script and not plain and not after.strip():
            self._auto.start(self.auto_delay)

    def _missing_macros(self, line: str) -> list[str]:
        try:
            names = A.undefined_macros(self.toPlainText())
        except Exception:   # Enter must always insert its line break
            return []
        return [n for n in names if re.search(rf"(?<![\w']){re.escape(n)}(?!\w)", line)]

    # -- editing helpers --------------------------------------------------------------------

    def replace_all(self, text: str) -> None:
        """Replace the whole text (one undo step)."""
        cur = QtGui.QTextCursor(self.document())
        cur.beginEditBlock()
        cur.select(QtGui.QTextCursor.Document)
        cur.insertText(text)
        cur.endEditBlock()
        cur.movePosition(QtGui.QTextCursor.Start)
        self.setTextCursor(cur)

    def toggle_comment(self) -> None:
        """Comment or uncomment the selected lines with //."""
        cur = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cur.selectionStart())
        last = doc.findBlock(cur.selectionEnd())
        if last.blockNumber() > first.blockNumber() and cur.selectionEnd() == last.position():
            last = last.previous()
        blocks = []
        b = first
        while b.isValid():
            blocks.append(b)
            if b == last:
                break
            b = b.next()
        texts = [b.text() for b in blocks]
        undo = all(t.lstrip().startswith("//") for t in texts if t.strip()) and any(t.strip() for t in texts)
        edit = QtGui.QTextCursor(doc)
        edit.beginEditBlock()
        for b, t in zip(blocks, texts):
            if undo:
                if not t.strip():
                    continue
                i = len(t) - len(t.lstrip())
                n = 3 if t[i + 2:i + 3] == " " else 2
                edit.setPosition(b.position() + _u16(t, i))
                edit.setPosition(b.position() + _u16(t, i + n), QtGui.QTextCursor.KeepAnchor)
                edit.removeSelectedText()
            else:
                edit.setPosition(b.position())
                edit.insertText("// ")
        edit.endEditBlock()

    # -- hover help ------------------------------------------------------------------------

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.viewport() and ev.type() == QtCore.QEvent.MouseButtonPress and not self.auto_insert:
            self._auto.stop()   # VS Code: a click in the text closes the list (and no pending one opens)
            self.popup.hide()
        if obj is self.viewport() and ev.type() == QtCore.QEvent.ToolTip:
            text = self.help_at(ev.pos())
            if text:
                QtWidgets.QToolTip.showText(ev.globalPos(), text, self.viewport())
            else:
                QtWidgets.QToolTip.hideText()
            return True
        return super().eventFilter(obj, ev)

    def help_at(self, pos: QtCore.QPoint) -> str:
        """The problem, keyword help or macro under a viewport point."""
        cur = self.cursorForPosition(pos)
        if abs(self.cursorRect(cur).center().x() - pos.x()) > self.fontMetrics().horizontalAdvance("M") * 1.5:
            return ""
        block = cur.block()
        i, line = block.blockNumber(), block.text()
        col = _py(line, cur.positionInBlock())
        an = self.analysis()
        offset = an.starts[i] + col if i < len(an.starts) else -1
        for e in an.problems.get(i, []):
            if e.start <= offset <= e.end:
                return str(e)
        for a, b, kind in (an.lines[i] if i < len(an.lines) else []):
            if a <= col <= b and kind in ("keyword", "value", "transition", "macro"):
                return _word_help(line[a:b], kind, an.program)
        return ""


def _word_help(word: str, kind: str, program: A.Program) -> str:
    w = word.strip().lower()
    if kind == "macro":
        fn = program.functions.get(word.strip())
        return f"Macro {fn.name}(t), line {fn.line}" if fn is not None else f"Macro {word.strip()}: not defined yet"
    for key, text in A.KEYWORD_HELP.items():
        if key.lower() == w and text:
            return text
    if w in A.COLORS:
        return "(" + ", ".join(f"{c:g}" for c in A.COLORS[w]) + ")"
    if w in A.SCALEBAR_POSITIONS:
        return f"Scale bar position {A.SCALEBAR_POSITIONS.index(w)}"
    if w in A.RENDERING_ALGORITHMS:
        return f"Rendering algorithm {A.RENDERING_ALGORITHMS[w]:g}"
    return ""


class _MessageBar(QtWidgets.QLabel):
    """The error / status line under the editor ("In line 3: Expected 'degrees'"); a click jumps there."""

    clicked = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setContentsMargins(8, 4, 8, 4)
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)

    def show_text(self, text: str, kind: str = "") -> None:
        color = {"error": "#ff6b6b", "warning": "#e0a040", "ok": "#9aa0a6"}.get(kind, "#9aa0a6")
        self.setStyleSheet(f"color: {color};")
        self.setText(text)

    def mousePressEvent(self, ev) -> None:
        self.clicked.emit()
        super().mousePressEvent(ev)


# -----------------------------------------------------------------------------
# dialogs
# -----------------------------------------------------------------------------

class RenderDialog(QtWidgets.QDialog):
    """Format, file, size, frame rate and frame range of Render video."""

    def __init__(self, parent, n_frames: int, view_size: tuple[int, int], defaults: dict):
        super().__init__(parent)
        self.setWindowTitle("Render animation")
        self.view_size = (int(view_size[0]), int(view_size[1]))
        self._user_ext = False
        folder = str(defaults.get("dir") or os.path.dirname(str(defaults.get("path", ""))) or "")
        self.folder = folder if _full_path(folder) else os.path.expanduser("~")   # for a bare file name
        form = QtWidgets.QFormLayout(self)
        self.fmt = QtWidgets.QComboBox()
        for key, text in FORMATS.items():
            self.fmt.addItem(text, key)
        i = self.fmt.findData(defaults.get("fmt", "mp4"))
        self.fmt.setCurrentIndex(max(i, 0))
        form.addRow("Format", self.fmt)

        path_row = QtWidgets.QHBoxLayout()
        self.path = QtWidgets.QLineEdit(defaults.get("path", ""))
        browse = QtWidgets.QPushButton("Browse…")
        path_row.addWidget(self.path, 1)
        path_row.addWidget(browse)
        form.addRow("File", path_row)

        size_row = QtWidgets.QHBoxLayout()
        self.w_spin = QtWidgets.QSpinBox()
        self.h_spin = QtWidgets.QSpinBox()
        for sb in (self.w_spin, self.h_spin):
            sb.setRange(16, 16384)
            sb.setSuffix(" px")
        size = defaults.get("size") or self.view_size
        self.w_spin.setValue(int(size[0]))
        self.h_spin.setValue(int(size[1]))
        view_btn = QtWidgets.QPushButton("View size")
        view_btn.setToolTip(f"The size of the 3D view: {self.view_size[0]} × {self.view_size[1]} px")
        size_row.addWidget(self.w_spin)
        size_row.addWidget(QtWidgets.QLabel("×"))
        size_row.addWidget(self.h_spin)
        size_row.addWidget(view_btn)
        size_row.addStretch(1)
        form.addRow("Size", size_row)

        self.fps = QtWidgets.QDoubleSpinBox()
        self.fps.setRange(1.0, 240.0)
        self.fps.setDecimals(2)
        self.fps.setSuffix(" fps")
        self.fps.setValue(float(defaults.get("fps", PREVIEW_FPS)))
        form.addRow("Frame rate", self.fps)

        rng = QtWidgets.QHBoxLayout()
        self.first = QtWidgets.QSpinBox()
        self.last = QtWidgets.QSpinBox()
        for sb in (self.first, self.last):
            sb.setRange(0, max(0, n_frames - 1))
        self.last.setValue(max(0, n_frames - 1))
        rng.addWidget(self.first)
        rng.addWidget(QtWidgets.QLabel("to"))
        rng.addWidget(self.last)
        rng.addStretch(1)
        form.addRow("Frames", rng)

        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        self.summary.setMinimumWidth(440)
        self.summary.setStyleSheet("color: #9a9a9a;")
        form.addRow("", self.summary)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Render")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        browse.clicked.connect(self._browse)
        view_btn.clicked.connect(self._use_view_size)
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        for w in (self.w_spin, self.h_spin, self.first, self.last):
            w.valueChanged.connect(self._update)
        self.fps.valueChanged.connect(self._update)
        self._fmt_changed()

    def _use_view_size(self) -> None:
        self.w_spin.setValue(self.view_size[0])
        self.h_spin.setValue(self.view_size[1])

    def _fmt_changed(self, *_) -> None:
        fmt = self.fmt.currentData()
        path = self.path.text().strip()
        if path:
            base, ext = os.path.splitext(path)
            if ext.lower() in (".mp4", ".png", ".tif", ".tiff", ""):
                self.path.setText(base + EXTENSIONS[fmt])
        self.fps.setEnabled(fmt == "mp4")
        self._update()

    def _size(self) -> tuple[int, int]:
        w, h = self.w_spin.value(), self.h_spin.value()
        if self.fmt.currentData() == "mp4":
            w, h = w - w % 2, h - h % 2
        return w, h

    def _update(self, *_) -> None:
        if self.first.value() > self.last.value():
            self.last.setValue(self.first.value())
        n = self.last.value() - self.first.value() + 1
        w, h = self._size()
        text = f"{n} frames of {w} × {h} px"
        fmt = self.fmt.currentData()
        if fmt == "mp4":
            text += f", {n / self.fps.value():.2f} s at {self.fps.value():g} fps"
            if (w, h) != (self.w_spin.value(), self.h_spin.value()):
                text += " (MP4 needs even sizes)"
        elif fmt == "png":
            base, ext = os.path.splitext(os.path.basename(self.path.text().strip()) or "animation.png")
            text += f": {base}_{self.first.value():04d}{ext or '.png'} …"
        self.summary.setText(text + ". Every frame is rendered at full quality, off screen.")

    def _browse(self) -> None:
        fmt = self.fmt.currentData()
        filters = {"mp4": "MP4 video (*.mp4)", "png": "PNG images (*.png)", "tif": "TIFF (*.tif *.tiff)"}
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Render animation", self.path.text(), filters[fmt])
        if path:
            if not os.path.splitext(path)[1]:
                path += EXTENSIONS[fmt]
            self.path.setText(path)
            self._update()

    def _accept(self) -> None:
        if not self.path.text().strip():
            return
        if self.fmt.currentData() == "mp4":
            import msr_video
            if msr_video.find_ffmpeg() is None:
                QtWidgets.QMessageBox.warning(self, "Render animation", "ffmpeg was not found.\n\nInstall "
                                              "imageio-ffmpeg (conda install imageio-ffmpeg) or put ffmpeg on "
                                              "PATH, or render PNG images or a TIFF.")
                return
        self.accept()

    def options(self) -> RenderOptions:
        """The choices; a file name without a full folder goes into the dialog's folder (the last one
        used), never into the process's working directory: also "\\clip.mp4" and "D:clip.mp4" (only
        a drive or UNC share plus a root counts as a full path)."""
        fmt = self.fmt.currentData()
        path = os.path.expanduser(self.path.text().strip())
        if not os.path.splitext(path)[1]:
            path += EXTENSIONS[fmt]
        if not _full_path(path):
            drive, rest = os.path.splitdrive(path)
            if os.name == "nt":
                if drive[:2] in ("\\\\", "//", "\\/", "/\\"):   # a UNC share without a root: a typo
                    rest = path
                rest = rest.lstrip("\\/") or "animation" + EXTENSIONS[fmt]
            path = os.path.normpath(os.path.join(self.folder, rest))
        w, h = self._size()
        return RenderOptions(path=path, fmt=fmt, width=w, height=h, fps=self.fps.value(),
                             first=self.first.value(), last=self.last.value())


class _RenderProgress(QtWidgets.QDialog):
    """Progress of a rendering, with the latest frame and Cancel (application modal, not blocking)."""

    cancelled = QtCore.pyqtSignal()

    def __init__(self, parent, n: int):
        super().__init__(parent)
        self.setWindowTitle("Rendering the animation")
        self.setWindowModality(Qt.ApplicationModal)
        lay = QtWidgets.QVBoxLayout(self)
        self.thumb = QtWidgets.QLabel()
        self.thumb.setFixedSize(384, 216)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background: #111;")
        self.text = QtWidgets.QLabel("Starting…")
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, max(1, n))
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self._cancel)
        lay.addWidget(self.thumb, 0, Qt.AlignCenter)
        lay.addWidget(self.text)
        lay.addWidget(self.bar)
        lay.addWidget(cancel, 0, Qt.AlignRight)

    def update_progress(self, done: int, text: str, img: QtGui.QImage | None = None) -> None:
        self.bar.setValue(done)
        self.text.setText(text)
        if img is not None:
            self.thumb.setPixmap(QtGui.QPixmap.fromImage(img.scaled(self.thumb.size(), Qt.KeepAspectRatio,
                                                                     Qt.SmoothTransformation)))

    def _cancel(self) -> None:
        self.text.setText("Cancelling…")
        self.cancelled.emit()

    def reject(self) -> None:   # Esc and the close button cancel
        self._cancel()

    def closeEvent(self, ev) -> None:
        self._cancel()
        ev.ignore()


def reference_html() -> str:
    """The Help page: the language with every keyword, the keys, and how it maps to this viewer."""
    def values(p: A.Property) -> str:
        v = p.descriptions[0] if len(p.descriptions) == 1 else "(" + ", ".join(p.descriptions) + ")"
        if p.named:
            v += " or " + ", ".join(p.named)
        return html.escape(v)

    def table(props) -> str:
        rows = "".join(f"<tr><td><code>{html.escape(p.keyword)}</code></td><td><code>{values(p)}</code></td>"
                       f"<td>{html.escape(p.help)}</td></tr>" for p in props)
        return f"<table cellspacing=0 cellpadding=3>{rows}</table>"

    transitions = ", ".join(f"<code>{html.escape(t)}</code>" for t in A.TRANSITIONS)
    return f"""
<h2>3D animation scripts</h2>
<p>The language of the Fiji plugin 3Dscript (B. Schmid et al., Nature Methods 16:278-280, 2019).
Each line describes what happens at one frame or over a range of frames:</p>
<pre>At frame 0 zoom by a factor of 1.5
From frame 0 to frame 100 rotate by 360 degrees horizontally ease-in-out
From frame 100 to frame 150:
- change channel 1 weight to 0
- change all channels' max intensity to 2000
</pre>
<p>A line ending with <code>:</code> starts a block; each following line starting with <code>-</code> adds
an action to it.  The movie has frames 0 to T, T being the largest end frame (T + 1 frames).
Lines starting with <code>//</code> and text after <code>//</code> are comments.</p>
<h3>Actions</h3>
<table cellspacing=0 cellpadding=3>
<tr><td><code>rotate by &lt;degrees&gt; degrees horizontally</code></td><td>about the vertical screen axis</td></tr>
<tr><td><code>rotate by &lt;degrees&gt; degrees vertically</code></td><td>about the horizontal screen axis</td></tr>
<tr><td><code>rotate by &lt;degrees&gt; degrees around (x, y, z)</code></td><td>about any axis (screen coordinates:
x right, y down, z into the screen)</td></tr>
<tr><td><code>translate horizontally by &lt;dx&gt;</code>, <code>vertically by &lt;dy&gt;</code>,
<code>by (dx, dy, dz)</code></td><td>µm along the screen axes</td></tr>
<tr><td><code>zoom by a factor of &lt;zoom&gt;</code></td><td>about the volume centre</td></tr>
<tr><td><code>reset transformation</code></td><td>removes the transformations of the lines above it</td></tr>
<tr><td><code>change channel N &lt;property&gt; to &lt;value&gt;</code></td><td>one channel (N = 1, 2, …)</td></tr>
<tr><td><code>change all channels' &lt;property&gt; to &lt;value&gt;</code></td><td>every channel</td></tr>
<tr><td><code>change &lt;global property&gt; to &lt;value&gt;</code></td><td>see below</td></tr>
</table>
<p>Transformations are relative and stay after their range; later lines act in screen space (put a rotation
first to turn the object about its own axis).  <code>change</code> goes from the value at its first frame to
the target.  Transitions after an action: {transitions}.</p>
<h3>Channel properties</h3>
{table(A.CHANNEL_PROPERTIES)}
<h3>Global properties</h3>
{table(A.GLOBAL_PROPERTIES)}
<h3>Macros</h3>
<p>Write a name instead of a number and define it as a function of the frame t:</p>
<pre>From frame 0 to frame 90 zoom by a factor of zoomf
script
function zoomf(t) {{
    return 0.6 - 0.3 * abs(sin(2 * PI * t / 180));
}}
</pre>
<p>Numbers, variables, if / else, while, for, return and the ImageJ maths functions
(sin, cos, tan, asin, acos, atan, atan2, sqrt, pow, exp, log, abs, floor, round, minOf, maxOf, PI).</p>
<h3>Keys</h3>
<table cellspacing=0 cellpadding=3>
<tr><td>Ctrl+K, Ctrl+Space</td><td>completion here (the offers also open by themselves while you type a
word)</td></tr>
<tr><td>Up, Down, Page Up, Page Down</td><td>choose an offer</td></tr>
<tr><td>Click on an offer</td><td>insert it (as in VS Code)</td></tr>
<tr><td>Enter, Tab</td><td>insert the chosen offer (as in VS Code). The list closes when the word ends, so
Enter at the end of a line, after a blank or on a word typed in full is a line break</td></tr>
<tr><td>Esc</td><td>closes the list</td></tr>
<tr><td>Auto-insert</td><td>(toolbar, Edit menu; off by default) as in 3Dscript: the offers also open after a
blank or Enter, a single fitting offer is inserted at once and the next one follows, so typing F gives
<code>From frame &lt;frame&gt;</code>; Enter inserts an offer chosen with the arrow keys, from a Ctrl+K
list or partly typed.</td></tr>
<tr><td>Tab, Shift+Tab</td><td>next / previous &lt;placeholder&gt; of the line (typing overwrites it)</td></tr>
<tr><td>Enter</td><td>after a <code>…:</code> or <code>- …</code> line the next line starts with
<code>- </code></td></tr>
<tr><td>Ctrl+/</td><td>comment or uncomment the lines</td></tr>
<tr><td>Ctrl+R</td><td>preview in the 3D view (again: pause)</td></tr>
<tr><td>Ctrl+Shift+K</td><td>Record ▸ Key frame (also in the toolbar); works in the main window too</td></tr>
</table>
<h3>In this viewer</h3>
<ul>
<li>Frame 0 starts from the data's XY view at zoom 1 (the data fills the output's width), as in 3Dscript;
Record ▸ Transformation writes the current view of the 3D tab as script lines.</li>
<li>Key frames (Record ▸ Key frame, or the toolbar) animate from view to view: turn the 3D tab's view and
click Key frame for each position. In a script that does not move the view yet, the first click writes the
view as the view from frame 0; every further click adds a motion from the view at the script's last frame
to the 3D tab's view, over the next {KEY_FRAME_LENGTH} frames, with that end frame selected so typing another
makes the motion faster or slower. A motion takes the direct way: one turn about a fixed axis by at most 180
degrees (a longer turn needs a key frame in between), zoom and position changing evenly. If the view was
moved sideways, two <code>translate</code> lines take that shift out for the turn and put it back, so the
volume turns where it is on the screen.</li>
<li>Every property other than the view starts from the 3D tab's current settings.</li>
<li>Bounding boxes are in voxels of the original data (before binning); front/back clipping in voxels along the
view ray from the volume centre.</li>
<li>Lighting is drawn as in 3Dscript (not with maximum intensity, which has no depth). Where the light comes from
and whether it casts shadows is set in the 3D tab (Lighting), not in the script: the script language is
3Dscript's.  <code>timepoint</code> loads the time point (this may take a while per time point).</li>
<li>After the preview or rendering, the 3D view gets its settings back unless "Keep last frame" is ticked.</li>
</ul>
"""


# -----------------------------------------------------------------------------
# window
# -----------------------------------------------------------------------------

class _ShowWatcher(QtCore.QObject):
    """An event filter that emits shown when the object it watches gets a Show event."""

    shown = QtCore.pyqtSignal()

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QtCore.QEvent.Show:
            self.shown.emit()
        return False


@dataclass
class _Job:
    options: RenderOptions
    width: int
    height: int
    frames: list[int]
    writer: FrameWriter
    dialog: _RenderProgress | None
    started: float
    new_session: bool
    k: int = 0
    cancel: bool = False
    last_thumb: float = 0.0
    pending: tuple | None = None      # (rgb, frame, image) rendered, waiting for room in the writer's queue
    waiting: float = 0.0              # since when (perf_counter) it waits
    finishing: bool = False           # every frame queued: the writer finishes the file


class AnimationWindow(QtWidgets.QMainWindow):
    """The 3D animation window (non-modal): script editor, preview in the 3D view, video rendering."""

    def __init__(self, host, parent=None):
        if parent is None and isinstance(host, QtWidgets.QWidget):
            parent = host
        super().__init__(parent)
        self.setWindowFlag(Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.host = host
        self.qsettings = getattr(host, "qsettings", None) or QtCore.QSettings("MSRViewer", "MSRViewer")
        self.path: str | None = None
        self.last_render: dict | None = None
        self._base: Baseline | None = None
        self._mapper: FrameMapper | None = None
        # (out_size, view_size) of the frame last put into the 3D view, and of a frame left there by Keep last
        # frame: Record reads such a camera back with the same framing (_view_pose)
        self._framing: tuple | None = None
        self._kept_framing: tuple | None = None
        self._playing = False
        self._play_gen = 0
        self._shown_t: int | None = None
        self._t_loaded = False
        self._t_failed = False
        self._job: _Job | None = None
        self._runtime_error: str | None = None
        self._last_camera: Camera | None = None    # the camera the session last put into the view
        self._view_note: str | None = None         # the message why no session could start (no 3D view)
        self._last_text: str | None = None
        self._after_frame_t = 0.0
        self._fps_clock: tuple[float, int] = (0.0, 0)
        self._help: QtWidgets.QDialog | None = None
        self._watched = None                       # the view watched for its Show event (see _say_no_view)
        self._live = QtCore.QTimer(self)           # an edited script is evaluated once typing pauses
        self._live.setSingleShot(True)
        self._live.setInterval(LIVE_DELAY_MS)
        self._live.timeout.connect(self._live_update)
        self._view_check = QtCore.QTimer(self)     # the 3D view was shown: is the refusal out of date?
        self._view_check.setSingleShot(True)
        self._view_check.setInterval(0)
        self._view_check.timeout.connect(self._refresh_channels)
        self._show_watcher = _ShowWatcher(self)
        self._show_watcher.shown.connect(self._view_check.start)   # once the host has finished switching 3D on

        self.editor = ScriptEditor()
        self.editor.context = self._context
        self.editor.auto_insert = self._setting_bool("animation_auto_insert", False)
        self.message = _MessageBar()
        self.message.clicked.connect(self._goto_problem)
        central = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.editor, 1)
        lay.addWidget(self.message)
        self.setCentralWidget(central)
        self.status = QtWidgets.QLabel()
        self.statusBar().addWidget(self.status, 1)

        self._build_actions()
        self._build_toolbar()
        self._build_menus()
        self._play_timer = QtCore.QTimer(self)
        self._play_timer.setSingleShot(True)
        self._play_timer.timeout.connect(self._play_step)

        self.editor.analysed.connect(self._script_changed)
        self.editor.cursorPositionChanged.connect(self._update_message)
        self.editor.document().modificationChanged.connect(lambda _: self._update_title())
        view = getattr(host, "volume_view", None)
        if hasattr(view, "cameraChanged"):      # also emitted when the view gets another volume
            view.cameraChanged.connect(self._refresh_channels)
        self._refresh_channels()
        text = self.qsettings.value("animation_script", None)
        self.editor.setPlainText(DEFAULT_SCRIPT if text is None else str(text))   # an empty script stays empty
        self.editor.document().setModified(False)
        self.resize(860, 640)
        geometry = self.qsettings.value("animation_geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        self._update_title()
        self._update_play_action()

    # -- construction --------------------------------------------------------------------

    def _setting_bool(self, key: str, default: bool) -> bool:
        v = self.qsettings.value(key, default)
        return v in (True, "true", "1", 1) if not isinstance(v, bool) else v

    def _build_actions(self) -> None:
        color = self.palette().color(QtGui.QPalette.ButtonText)
        self._icons = {k: _media_icon(k, color) for k in ("play", "pause", "stop")}
        self.a_play = QtWidgets.QAction(self._icons["play"], "Preview", self)
        self.a_play.setShortcut("Ctrl+R")
        self.a_play.triggered.connect(self.toggle_play)
        self.a_stop = QtWidgets.QAction(self._icons["stop"], "Stop", self)
        self.a_stop.setToolTip("Stop the preview; the 3D view gets its settings back (unless Keep last frame)")
        self.a_stop.triggered.connect(self.stop)
        self.a_render = QtWidgets.QAction("Render video…", self)
        self.a_render.setShortcut("Ctrl+Shift+R")
        self.a_render.setToolTip("Write the frames as MP4, PNG images or a TIFF (full quality, off screen)")
        self.a_render.triggered.connect(self.render_dialog)
        self.a_keep = QtWidgets.QAction("Keep last frame", self, checkable=True)
        self.a_keep.setChecked(self._setting_bool("animation_keep", False))
        self.a_keep.setToolTip("After the preview or rendering, leave the 3D view as in the last frame (the time "
                               "point returns to the one chosen in the viewer)")
        self.a_key = QtWidgets.QAction("Key frame", self)     # toolbar and Record menu
        self.a_key.setShortcut("Ctrl+Shift+K")
        # also while the main window is active: turn the 3D view there, press the key, turn on
        self.a_key.setShortcutContext(Qt.ApplicationShortcut)
        self.a_key.setToolTip("<p>Record the 3D view as the next key frame: in a script that does not move the view "
                              "yet as the view at frame 0, then each time as a smooth motion from the view at the "
                              f"end of the script to the view now, over {KEY_FRAME_LENGTH} frames. Ctrl+Shift+K, "
                              "also in the main window.</p>")   # rich text: the tooltip wraps
        self.a_key.triggered.connect(self.record_key_frame)
        self.a_complete = QtWidgets.QAction("Complete", self)
        self.a_complete.setShortcuts([QtGui.QKeySequence("Ctrl+K"), QtGui.QKeySequence("Ctrl+Space")])
        self.a_complete.triggered.connect(lambda: self.editor.complete(manual=True))
        self.a_single = QtWidgets.QAction("Auto-insert", self, checkable=True)   # toolbar and Edit menu
        self.a_single.setChecked(self.editor.auto_insert)
        self.a_single.setToolTip('When on, a single fitting offer is inserted at once as in 3Dscript (typing F '
                                 'gives "From frame &lt;frame&gt;"); when off, offers are shown while you type '
                                 'a word and Enter, Tab or a click inserts the chosen one, as in VS Code.')
        # (rich text: wrapped, &lt; shown as <)
        self.a_single.toggled.connect(self._single_toggled)
        self.a_auto_insert = self.a_single

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("Animation")
        tb.setObjectName("animation_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addAction(self.a_play)
        tb.addAction(self.a_stop)
        tb.addSeparator()
        self.slider = QtWidgets.QSlider(Qt.Horizontal)
        self.slider.setMinimumWidth(160)
        self.slider.setToolTip("Frame: drag to see the frames in the 3D view")
        self.frame_spin = QtWidgets.QSpinBox()
        self.frame_spin.setKeyboardTracking(False)
        self.frame_total = QtWidgets.QLabel()
        tb.addWidget(QtWidgets.QLabel(" Frame "))
        tb.addWidget(self.slider)
        tb.addWidget(self.frame_spin)
        tb.addWidget(self.frame_total)
        tb.addSeparator()
        self.keep_box = QtWidgets.QCheckBox("Keep last frame")
        self.keep_box.setToolTip(self.a_keep.toolTip())
        self.keep_box.setChecked(self.a_keep.isChecked())
        self.keep_box.toggled.connect(self.a_keep.setChecked)
        self.a_keep.toggled.connect(self.keep_box.setChecked)
        tb.addWidget(self.keep_box)
        tb.addSeparator()
        tb.addAction(self.a_key)
        tb.addAction(self.a_render)
        tb.addSeparator()
        tb.addAction(self.a_single)          # Auto-insert (the same action as in the Edit menu)
        self.toolbar = tb
        self.slider.valueChanged.connect(self._slider_moved)
        self.frame_spin.valueChanged.connect(self._spin_moved)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&File")
        for text, key, slot in (("New", "Ctrl+N", self.new_script), ("Open script…", "Ctrl+O", self.open_script),
                                ("Save script", "Ctrl+S", self.save_script),
                                ("Save script as…", "Ctrl+Shift+S", self.save_script_as)):
            a = m.addAction(text, slot)
            a.setShortcut(key)
        m.addSeparator()
        m.addAction(self.a_render)
        m.addAction("Save frame as PNG…", self.save_frame)
        m.addSeparator()
        m.addAction("Close", self.close).setShortcut("Ctrl+W")

        m = mb.addMenu("&Edit")
        for text, key, slot in (("Undo", QtGui.QKeySequence.Undo, self.editor.undo),
                                ("Redo", QtGui.QKeySequence.Redo, self.editor.redo)):
            m.addAction(text, slot).setShortcut(key)
        m.addSeparator()
        for text, key, slot in (("Cut", QtGui.QKeySequence.Cut, self.editor.cut),
                                ("Copy", QtGui.QKeySequence.Copy, self.editor.copy),
                                ("Paste", QtGui.QKeySequence.Paste, self.editor.paste),
                                ("Select all", QtGui.QKeySequence.SelectAll, self.editor.selectAll)):
            a = m.addAction(text, slot)
            a.setShortcut(key)
            a.setShortcutContext(Qt.WidgetShortcut)   # the editor handles these keys itself
        m.addSeparator()
        m.addAction(self.a_complete)
        m.addAction(self.a_single)
        m.addAction("Comment / uncomment lines", self.editor.toggle_comment).setShortcut("Ctrl+/")
        m.setToolTipsVisible(True)           # Auto-insert's explanation (only actions with a tooltip of their own)

        m = mb.addMenu("&Run")
        m.addAction(self.a_play)
        m.addAction(self.a_stop)
        m.addSeparator()
        m.addAction(self.a_render)
        m.addAction(self.a_keep)

        m = mb.addMenu("Re&cord")
        m.addAction("Transformation", self.record_transformation).setToolTip(
            "The current view of the 3D tab as script lines (rotation, zoom, translation)")
        m.addAction(self.a_key)
        m.addSeparator()
        m.addAction("Contrast", self.record_contrast)
        m.addAction("Cropping", self.record_cropping)
        m.setToolTipsVisible(True)

        m = mb.addMenu("E&xamples")
        for title, text in A.EXAMPLES:
            m.addAction(title, lambda text=text: self.load_example(text))

        m = mb.addMenu("&Help")
        a = m.addAction("Language reference", self.show_help)
        a.setShortcut(QtGui.QKeySequence.HelpContents)

    # -- context for the editor --------------------------------------------------------------

    def _view(self):
        view = getattr(self.host, "volume_view", None)
        return view if view is not None and view.volume is not None else None

    def _view_shown(self) -> bool:
        """True if the host shows the 3D view (host.animation_view_shown(), else the widget's
        visibility): a hidden view may keep its volume, but nobody would see the frames."""
        fn = getattr(self.host, "animation_view_shown", None)
        if callable(fn):
            try:
                return bool(fn())
            except Exception:
                return False
        visible = getattr(getattr(self.host, "volume_view", None), "isVisible", None)
        return bool(visible()) if callable(visible) else True

    def _session_view(self):
        """The 3D view frames may be shown in: it has a volume and the host shows it; else None."""
        view = self._view()
        return view if view is not None and self._view_shown() else None

    def _no_view_text(self) -> str:
        if self._view() is None:
            return "The 3D view shows no volume: show a z-stack in 3D first."
        return ("The 3D view is switched off in the main window: switch it on (View ▸ 3D view) to preview, "
                "render or record the animation.")

    def _say_no_view(self) -> None:
        """Refuse a session: the reason in the message bar (until the view is there again, see
        _refresh_channels).  The window does not switch 3D on itself: the main window hides it for a
        stack without Z, the file overview or the user's choice, and would load another volume."""
        self._view_note = self._no_view_text()
        self._say(self._view_note, "error")
        self._watch_view(True)

    def _watch_view(self, on: bool) -> None:
        """Watch the 3D view's Show event while a refusal is in the message bar: switching 3D on again
        with the volume kept emits nothing else (no cameraChanged), so the refusal would stay until the
        window is activated."""
        view = getattr(self.host, "volume_view", None) if on else None
        if view is self._watched:
            return
        if self._watched is not None:
            try:
                self._watched.removeEventFilter(self._show_watcher)
            except (RuntimeError, TypeError):   # the view was deleted meanwhile
                pass
            self._watched = None
        if isinstance(view, QtCore.QObject):
            view.installEventFilter(self._show_watcher)
            self._watched = view

    def _stale(self, base: Baseline | None = None) -> bool:
        """True if the 3D view no longer shows what the session started from: other channels, or
        another volume than the session's own (the interactive one or a time point the animation
        loaded through host.animation_load_timepoint), e.g. after the host reloaded the same stacks
        at another time point or resolution.  Its frames must not be applied any more."""
        base = base or self._base
        view = getattr(self.host, "volume_view", None)
        if base is None or view is None:
            return False
        if len(view.channels) != len(base.live) or any(a is not b for a, b in zip(view.channels, base.live)):
            return True
        return view.volume is not base.shown

    def _refresh_channels(self) -> None:
        try:
            n = len(self.host.animation_channels())
        except Exception:
            n = None
        self.editor.set_channels(n or None)
        if self._view_note is not None and self._runtime_error != self._view_note:
            self._view_note = None                         # another message replaced the refusal
        elif self._view_note is not None and self._session_view() is not None:
            self._runtime_error = self._view_note = None   # the 3D view is back: the refusal is out of date
            self._update_message()
        if self._view_note is None:
            self._watch_view(False)

    def _context(self) -> ScriptContext:
        """What the completion knows about the data (never raises: without the data, the offers
        come without names, current values or ranges)."""
        try:
            base = self._base or (Baseline.from_host(self.host) if self._view() is not None else None)
        except Exception:
            base = None
        if base is None:
            return ScriptContext(self.editor.n_channels)
        try:
            n = len(base.channels)
        except Exception:
            return ScriptContext(self.editor.n_channels)
        try:
            names = [str(getattr(cs, "name", "") or f"Channel {i + 1}") for i, cs in enumerate(base.channels)]
        except Exception:
            names = []
        try:
            ranges = base.ranges()
        except Exception:
            ranges = None
        return ScriptContext(n, names, getattr(base, "initial", None), ranges)

    def changeEvent(self, ev) -> None:
        if ev.type() == QtCore.QEvent.ActivationChange:
            if self.isActiveWindow():
                self._refresh_channels()
            else:
                self.editor.popup.hide()
        super().changeEvent(ev)

    def moveEvent(self, ev) -> None:
        self.editor.popup.hide()
        super().moveEvent(ev)

    # -- script ---------------------------------------------------------------------------

    def _script_changed(self) -> None:
        self._refresh_channels()      # the 3D view may have loaded another volume meanwhile
        an = self.editor.analysis()
        if an.program.ok:
            n = an.program.frame_count
            # in a session, a slider on the last frame stays on the last frame (e.g. after Key frame, while
            # another end frame is typed): the next update shows the script's end, not a frame inside it
            at_end = self._base is not None and self.slider.value() >= self.slider.maximum() > 0
            for w in (self.slider, self.frame_spin):
                w.blockSignals(True)
                w.setRange(0, max(n - 1, 0))
                w.blockSignals(False)
            if at_end:
                self._set_frame(max(n - 1, 0))
            self.frame_total.setText(f" / {n - 1}  ")
        if self._mapper is not None and an.program.ok and self._mapper.program is not an.program:
            self._live.start()        # evaluated once typing pauses (a slow macro must not stall every key)
        elif an.text != self._last_text:
            self._runtime_error = None
        self._last_text = an.text
        self._update_message()

    def _live_update(self) -> None:
        """LIVE_DELAY_MS after the last edit in a session: the edited script's mapper, and the slider's
        frame in the 3D view (not while playing or rendering: their next frame uses it)."""
        if self._mapper is None or self._base is None:
            return
        try:
            an = self.editor.analysis()
            if not an.program.ok or self._mapper.program is an.program:
                return
            try:
                self._mapper = FrameMapper(an.program, self._base)
                self._runtime_error = None
            except Exception as exc:   # AnimationError, or an unexpected failure of the language core
                self._runtime_error = self._error_text(exc)
            else:
                if not self._playing and self._job is None:
                    self._show_frame(self.slider.value(), "scrub")
            self._update_message()
        except Exception as exc:       # never Qt's error box from a timer
            self._internal_error(exc, "Showing the edited script")

    def _update_message(self) -> None:
        an = self.editor.analysis()
        line = self.editor.textCursor().blockNumber() + 1
        if an.errors:
            e = next((e for e in an.errors if e.line == line), an.errors[0])
            more = f"   (and {len(an.errors) - 1} more)" if len(an.errors) > 1 else ""
            self.message.show_text(str(e) + more, "error")
        elif self._runtime_error:
            self.message.show_text(self._runtime_error, "error")
        elif an.warnings:
            w = next((w for w in an.warnings if w.line == line), an.warnings[0])
            self.message.show_text(str(w), "warning")
        else:
            n, fps = an.program.frame_count, self._fps()
            notes = " ".join(self._mapper.notes) if self._mapper is not None else ""
            self.message.show_text(f"{n} frames (0 – {n - 1}), {n / fps:.1f} s at {fps:g} fps."
                                   + (" " + notes if notes else ""), "ok")

    def _fps(self) -> float:
        """The video frame rate (Render video), also the preview's speed limit."""
        try:
            fps = float(self.qsettings.value("animation_render_fps", PREVIEW_FPS))
        except (TypeError, ValueError):
            return PREVIEW_FPS
        return fps if math.isfinite(fps) and fps > 0 else PREVIEW_FPS

    def _goto_problem(self) -> None:
        an = self.editor.analysis()
        probs = an.errors or an.warnings
        if not probs:
            return
        line = self.editor.textCursor().blockNumber() + 1
        e = next((e for e in probs if e.line == line), probs[0])
        cur = self.editor.textCursor()
        cur.setPosition(_u16(an.text, e.start))
        cur.setPosition(_u16(an.text, min(e.end, len(an.text))), QtGui.QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cur)
        self.editor.setFocus()

    def _update_title(self) -> None:
        name = os.path.basename(self.path) if self.path else "untitled"
        mod = "*" if self.editor.document().isModified() else ""
        self.setWindowTitle(f"3D animation · {name}{mod}")

    def _single_toggled(self, on: bool) -> None:
        """Auto-insert switched (toolbar button or Edit menu: one action); kept for the next time."""
        self.editor.auto_insert = bool(on)
        self.qsettings.setValue("animation_auto_insert", bool(on))

    def _changes_saved(self, what: str) -> bool:
        """Before *what* replaces the script: offer to save unsaved changes; False if the user cancels."""
        if not self.editor.document().isModified() or not self.editor.toPlainText().strip():
            return True
        name = os.path.basename(self.path) if self.path else "The script"
        box = QtWidgets.QMessageBox.question(
            self, "3D animation", f"{name} has unsaved changes. Save them before {what}?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Save)
        if box == QtWidgets.QMessageBox.Save:
            return self.save_script()
        return box == QtWidgets.QMessageBox.Discard

    def new_script(self) -> None:
        """An empty script (one undo step; unsaved changes are offered to be saved first)."""
        if not self._changes_saved("starting a new script"):
            return
        self.path = None
        self.editor.replace_all("")
        self.editor.document().setModified(False)
        self._update_title()

    def load_example(self, text: str) -> None:
        """Replace the script by an example (one undo step; unsaved changes are offered to be saved first)."""
        if not self._changes_saved("loading the example"):
            return
        self.path = None
        self.editor.replace_all(text)
        self._update_title()

    def _script_dir(self) -> str:
        return str(self.qsettings.value("animation_script_dir", self.qsettings.value("export_dir",
                                                                                   os.path.expanduser("~"))))

    def open_script(self) -> None:
        """Open a script file (unsaved changes are offered to be saved first).  Not undoable: Undo would
        bring back the previous script under the opened file's name, and Save would overwrite the file."""
        if not self._changes_saved("opening another script"):
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open animation script", self._script_dir(),
                                                        "Animation scripts (*.txt);;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "Open animation script", f"{path}\n\n{exc}")
            return
        self.editor.replace_all(text)
        self.editor.document().clearUndoRedoStacks()   # the opened file's history starts here
        self.editor.document().setModified(False)
        self.path = path
        self.qsettings.setValue("animation_script_dir", os.path.dirname(path))
        self._update_title()

    def save_script(self) -> bool:
        if not self.path:
            return self.save_script_as()
        try:
            with open(self.path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.editor.toPlainText())
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "Save animation script", f"{self.path}\n\n{exc}")
            return False
        self.editor.document().setModified(False)
        self._update_title()
        return True

    def save_script_as(self) -> bool:
        start = os.path.join(self._script_dir(), os.path.basename(self.path) if self.path else "animation.txt")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save animation script", start,
                                                        "Animation scripts (*.txt);;All files (*)")
        if not path:
            return False
        if not os.path.splitext(path)[1]:
            path += ".txt"
        self.path = path
        self.qsettings.setValue("animation_script_dir", os.path.dirname(path))
        return self.save_script()

    def show_help(self) -> None:
        if self._help is None:
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("3D animation: language reference")
            browser = QtWidgets.QTextBrowser()
            browser.setOpenExternalLinks(True)
            browser.setHtml(reference_html())
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addWidget(browser)
            dlg.resize(760, 680)
            self._help = dlg
        self._help.show()
        self._help.raise_()

    # -- recording -------------------------------------------------------------------------

    def _insert_record(self, text: str, title: str) -> None:
        """Insert recorded lines after the caret's line with the frame placeholder X selected (3Dscript)."""
        ed = self.editor
        cur = ed.textCursor()
        cur.clearSelection()
        cur.movePosition(QtGui.QTextCursor.EndOfBlock)
        prefix = "\n" if cur.block().text().strip() else ""
        if not prefix:
            cur.movePosition(QtGui.QTextCursor.StartOfBlock)
        body = f"// {title}\n{text}"
        start = cur.position() + len(prefix)
        cur.beginEditBlock()
        cur.insertText(prefix + body)
        cur.endEditBlock()
        i = body.find("frame X")
        if i >= 0:
            cur.setPosition(start + _u16(body, i + len("frame ")))
            cur.setPosition(start + _u16(body, i + len("frame X")), QtGui.QTextCursor.KeepAnchor)
        ed.setTextCursor(cur)
        ed.setFocus()

    def _append_record(self, text: str, title: str, select: tuple[str, str] = ("", "")) -> None:
        """Append recorded lines at the end of the script, after a blank line (one undo step).  With
        *select* = (context, part), *part* within the last *context* in the text is selected so typing
        replaces it; else the caret goes to the end."""
        ed = self.editor
        doc = ed.toPlainText()
        prefix = "" if not doc.strip() or doc.endswith("\n\n") else ("\n" if doc.endswith("\n") else "\n\n")
        body = f"// {title}\n{text}"
        cur = QtGui.QTextCursor(ed.document())
        cur.movePosition(QtGui.QTextCursor.End)
        start = cur.position() + len(prefix)
        cur.beginEditBlock()
        cur.insertText(prefix + body)
        cur.endEditBlock()
        context, part = select
        i = body.rfind(context) if context and part in context else -1
        if i >= 0:
            i += context.index(part)
            cur.setPosition(start + _u16(body, i))
            cur.setPosition(start + _u16(body, i + len(part)), QtGui.QTextCursor.KeepAnchor)
        ed.setTextCursor(cur)
        ed.ensureCursorVisible()
        ed.setFocus()

    def _record_base(self) -> Baseline | None:
        if self._job is not None:     # the script must stay as it is while the video is written
            self._say("Recording waits until the video is written (or cancelled).")
            return None
        if self._playing:             # the view changes every frame: a record would take whichever frame passes
            self._say("Pause the preview first (Ctrl+R): while it plays, the 3D view changes every frame.")
            return None
        if self._session_view() is None:
            self._say_no_view()
            return None
        try:
            return Baseline.from_host(self.host)
        except Exception as exc:
            self._say(f"The 3D view cannot be recorded: {_internal_text(exc)}", "error")
            return None

    def _record(self, make: Callable[[Baseline], str], title: str) -> None:
        base = self._record_base()
        if base is None:
            return
        try:
            text = make(base)
        except Exception as exc:   # an unexpected failure of the language core: a message, not Qt's error box
            self._say(f"{title} failed (internal error: {_internal_text(exc)})", "error")
            return
        self._insert_record(text, title)

    def _view_pose(self, base: Baseline) -> tuple[np.ndarray, float, tuple[float, float, float]]:
        """The 3D view's camera as 3Dscript's (R, s, t).

        The user's own camera maps to the output as the data's fit in the view maps to its fit in the
        output (so the video shows what the view showed, also for a render size of another aspect ratio).
        A camera the window put there (a preview frame, in a session or kept by Keep last frame, and
        turned on from there) is read back with the framing it was made with, so recording an unchanged
        frame again changes nothing."""
        framing = self._framing if self._base is not None else self._kept_framing
        if framing is not None:
            return camera_pose(base.camera, base.extent, *framing)
        return camera_pose(base.camera, base.extent, self._out_size(base))

    def record_transformation(self) -> None:
        """The 3D view's current rotation, zoom and translation as 3Dscript lines."""
        self._record(lambda base: A.record_transformation(*self._view_pose(base)), "Record transformation")

    def record_key_frame(self) -> None:
        """Record > Key frame: the 3D view as the script's next key frame.  A script that does not move
        the view yet gets it as its view from frame 0; otherwise a direct motion from the view at the
        script's last frame to this one is appended (msr_animation.record_motion), over the next
        KEY_FRAME_LENGTH frames, with the end frame selected so typing gives the motion another length."""
        an = self.editor.analysis()
        if not an.program.ok:
            self._say(f"Key frame: correct the script first ({an.errors[0]}).")
            return
        base = self._record_base()
        if base is None:
            return
        program = an.program
        try:
            rot, zoom, shift = self._view_pose(base)
            if not any(a.kind in _VIEW_KINDS for a in program.actions):
                self._append_record(A.record_view(rot, zoom, shift, 0), "Key frame: the view at the start")
                self._come_forward()
                self._say("Start view recorded at frame 0. Turn the 3D view to the next position and click "
                          "Key frame again.")
                return
            first = max(program.frame_count - 1, 0)
            last = min(first + KEY_FRAME_LENGTH, A.MAX_FRAME)
            if last <= first:
                self._say(f"Key frame: the script already ends at frame {A.MAX_FRAME}, the last frame a script can "
                          "have.")
                return
            state = program.evaluator(base.initial, base.center).state(first)
            start = A.decompose(state.transform, base.center)
            if start[1] < 0:
                # a mirrored view (negative zoom) is shown as a 180-degree turn in the screen plane with the
                # zoom's size (script_camera): the same camera in the script's convention, so the motion
                # neither turns by 180 degrees nor passes through zoom 0
                rot, zoom = np.diag([-1.0, -1.0, 1.0]) @ np.asarray(rot, dtype=np.float64), -zoom
            # the 3D view has no depth translation: the end keeps the script's
            text = A.record_motion(start, (rot, zoom, (shift[0], shift[1], float(start[2][2]))), first, last)
        except Exception as exc:   # AnimationError (a macro, a channel out of range), or a failure of the core
            self._say(f"Key frame: {self._error_text(exc)}", "error")
            return
        if not text:
            self._say(f"The 3D view is as at frame {first}, the end of the script: turn it to the next position "
                      "first.")
            return
        self._append_record(text, "Key frame: motion to the next view", select=(f"to frame {last}:", str(last)))
        if self._base is not None:
            # a preview session (scrubbed or paused): its next update shows the slider's frame, so the slider
            # goes to the new end frame, which is the view just recorded (not back to an older frame)
            for w in (self.slider, self.frame_spin):
                w.blockSignals(True)
                w.setRange(0, max(w.maximum(), last))
                w.blockSignals(False)
            self._set_frame(last)
        self._come_forward()
        self._say(f"Motion recorded, frames {first} – {last} (type another end frame to change its speed). "
                  "Next: turn the 3D view, click Key frame.")

    def _come_forward(self) -> None:
        """After Ctrl+Shift+K in another window of the app (the main window): this window comes to the front
        with the keyboard focus in the editor, so a typed end frame goes into the script and not to the
        main window's single-key shortcuts (3 would switch the 3D view off)."""
        if self.isVisible() and not self.isActiveWindow():
            self.raise_()
            self.activateWindow()
        self.editor.setFocus()

    def record_contrast(self) -> None:
        self._record(lambda base: A.record_contrast(base.initial.channels, base.initial.globals), "Record contrast")

    def record_cropping(self) -> None:
        self._record(lambda base: A.record_cropping(base.initial.channels), "Record cropping")

    # -- session: showing frames in the 3D view ------------------------------------------------

    def _say(self, text: str, kind: str = "") -> None:
        if kind == "error":
            self._runtime_error = text
            self._update_message()
        self.status.setText(text)

    @staticmethod
    def _error_text(exc: Exception, t: int | None = None) -> str:
        """The message for a failed evaluation: 3Dscript's run-time error, or an unexpected exception of
        the language core (a bug, RecursionError, MemoryError) said as such."""
        if isinstance(exc, A.AnimationError):
            return str(exc)
        where = f"Frame {t} could not be computed" if t is not None else "The script cannot be run"
        return f"{where} (internal error: {_internal_text(exc)})"

    def _internal_error(self, exc: Exception, what: str) -> None:
        """An unexpected exception in a slot: stop the preview cleanly and say so in the message bar
        (never Qt's error box, once per slider step)."""
        self._playing = False
        self._play_timer.stop()
        self._update_play_action()
        try:
            self._say(f"{what} failed (internal error: {_internal_text(exc)})", "error")
        except Exception:
            pass

    def _saved_size(self) -> tuple[int, int] | None:
        """The output size chosen for rendering if it is not the view's."""
        size = str(self.qsettings.value("animation_render_size", "") or "")
        try:
            w, h = (int(v) for v in size.split("x"))
        except ValueError:
            return None
        return (w, h) if w > 0 and h > 0 else None

    def _out_size(self, base: Baseline | None = None) -> tuple[int, int]:
        """The output size frames are made for: the size chosen for rendering, else the view's."""
        size = self._saved_size()
        if size is not None:
            return size
        if base is not None:
            return base.size
        view = getattr(self.host, "volume_view", None)
        if view is None:
            return 640, 480
        dpr = view.devicePixelRatioF()
        return max(1, round(view.width() * dpr)), max(1, round(view.height() * dpr))

    def _view_size(self) -> tuple[int, int]:
        view = self.host.volume_view
        return max(1, view.width()), max(1, view.height())

    @property
    def active(self) -> bool:
        """True while the 3D view shows animation frames (until Stop restores it)."""
        return self._base is not None

    @property
    def rendering(self) -> bool:
        return self._job is not None

    def _begin(self) -> bool:
        """Capture the interactive state (once) and parse the script; False with a message if not possible."""
        if self._base is not None and (self._stale() or self._session_view() is None):
            self._end(keep=False)     # another volume in the 3D view, or the view hidden: start again
        if self._base is None:
            self._refresh_channels()
        an = self.editor.analysis()
        if not an.program.ok:
            self._say(str(an.errors[0]), "error")
            return False
        if self._session_view() is None:
            self._say_no_view()
            return False
        if self._base is None:
            try:
                base = Baseline.from_host(self.host)
            except Exception as exc:
                self._say(f"The 3D view cannot be animated: {_internal_text(exc)}", "error")
                return False
            try:
                self._mapper = FrameMapper(an.program, base)
            except Exception as exc:   # AnimationError, or an unexpected failure of the language core
                self._say(self._error_text(exc), "error")
                return False
            self._base = base
            self._framing = self._kept_framing = None
            self._last_camera = None
            self._shown_t = base.timepoint
            self._t_loaded = self._t_failed = False
            self._update_play_action()
        elif self._mapper is None or self._mapper.program is not an.program:
            try:
                self._mapper = FrameMapper(an.program, self._base)
            except Exception as exc:
                self._say(self._error_text(exc), "error")
                return False
        self._runtime_error = None
        self._update_message()
        return True

    def _show_frame(self, t: int, mode: str, size: tuple[int, int] | None = None) -> bool:
        """Apply frame t to the 3D view; mode "play" (full quality now), "scrub" (coarse passes while
        it changes) or "render" (for an output of *size* pixels, no redraw: rendered off screen).

        False (the preview paused, the reason in the message bar) if the frame cannot be computed; the
        session ends (the view restored) if the view is hidden or shows another volume by now."""
        view = self._session_view()
        if view is None or self._mapper is None or self._stale():
            if self._base is not None:
                why = ("The 3D view no longer shows a volume" if self._view() is None
                       else "The 3D view was switched off" if view is None
                       else "The 3D view shows another volume")
                self._end(keep=False)
                self.status.setText(f"{why}: the animation stopped; the view has its own settings back.")
            return False
        try:
            framing = (tuple(size), None) if mode == "render" else (self._out_size(self._base), self._view_size())
            fr = self._mapper.frame(t, *framing)
        except Exception as exc:   # a macro failed (AnimationError), or the language core itself
            self._say(self._error_text(exc, t), "error")
            self.pause()
            return False
        try:
            self._framing = framing
            self._apply(fr, mode)
        except _TimepointMissing as exc:   # rendering: the reason in the message bar, the render stops
            self._say(str(exc), "error")
            return False
        except Exception as exc:   # the view may be half way: back to the interactive state
            self._internal_error(exc, f"Showing frame {t}")
            try:
                self._end(keep=False)
            except Exception:
                pass
            return False
        return True

    def _apply(self, fr: Frame, mode: str) -> None:
        view = self.host.volume_view
        if self._base.n_timepoints > 1 and fr.timepoint != self._shown_t:
            volume = None
            self._base.shown = None   # no reference of ours keeps the previous time point while the next loads
            try:
                volume = self.host.animation_load_timepoint(fr.timepoint)
            except Exception as exc:   # the frame is shown with the volume there is
                self.status.setText(f"Time point {fr.timepoint} could not be loaded: {exc}")
            self._t_loaded = True
            self._shown_t = fr.timepoint      # tried once; a failed time point is not read again per frame
            if volume is None and not self._t_failed:
                self._t_failed = True
                self.status.setText(f"Time point {fr.timepoint} could not be loaded.")
            view = self.host.volume_view
            self._base.shown = view.volume    # the animation's own load: not another volume of the host
            if volume is None and mode == "render":   # a video must not show another time point in its place
                why = ""
                try:
                    msg = self.host.statusBar().currentMessage()
                    why = f" ({msg.split(': ', 1)[1]})" if msg.startswith("Time point ") and ": " in msg else ""
                except Exception:
                    pass
                raise _TimepointMissing(f"Time point {fr.timepoint} could not be loaded{why}; the rendering "
                                        "stopped, so that no frame shows another time point in its place.")
        for live, cs in zip(view.channels, fr.channels):
            _assign(live, cs)
        _assign(view.settings, fr.settings)
        if mode == "render":
            view.camera.rotation = np.array(fr.camera.rotation, dtype=np.float64)
            view.camera.zoom = float(fr.camera.zoom)
            view.camera.pan = tuple(fr.camera.pan)
        else:
            final = mode == "play"
            view.set_camera(fr.camera, final=final)
            view.settings_changed(final=final)
            if final:
                view.repaint()
        self._last_camera = view.camera.copy()
        now = time.perf_counter()
        if mode != "play" or now - self._after_frame_t > AFTER_FRAME_MS / 1000.0:
            self._after_frame_t = now
            if mode != "render":
                self._after_frame()

    def _after_frame(self) -> None:
        try:
            self.host.animation_after_frame()
        except Exception:
            pass

    def _end(self, keep: bool) -> None:
        """Stop showing frames: the 3D view gets its interactive camera, channels, settings and time
        point back (only the time point with *keep*).

        Also after the host gave the view another volume meanwhile: the session's channel objects get
        their values back, and the camera too if the new volume kept the animation's camera (the host
        keeps the view for a volume of the same extent; another extent gets the host's own camera)."""
        self._playing = False
        self._play_timer.stop()
        self._play_gen += 1
        if self._live.isActive():       # an edit not evaluated yet: the error of the text before is out of date
            self._live.stop()
            if self._runtime_error != self._view_note:
                self._runtime_error = None
        base = self._base
        stale = base is not None and self._stale(base)   # before the time point goes back (that is ours)
        if base is not None:     # a kept frame stays in the view with the framing it was shown with
            self._kept_framing = self._framing if keep and not stale else None
        self._framing = None
        self._base, self._mapper = None, None
        last, self._last_camera = self._last_camera, None
        self._update_play_action()
        if base is None:
            return
        if self._t_loaded:
            self._t_loaded = False
            try:
                self.host.animation_restore()
            except Exception as exc:
                self.status.setText(f"The time point could not be restored: {exc}")
        self._shown_t = None
        view = getattr(self.host, "volume_view", None)
        if view is None:
            return
        if not keep:
            for live, saved in zip(base.live, base.channels):   # also when the view shows others by now
                _assign(live, saved)
            if view.settings is base.settings_live:   # the light and crop box set in the 3D tab meanwhile stay
                light = {f: getattr(view.settings, f) for f in _LIGHT_SETTINGS}
                _assign(view.settings, dataclasses.replace(base.settings, **light))
        try:
            if not keep and view.volume is not None and (not stale or _same_camera(view.camera, last)):
                view.set_camera(base.camera)
                if base.auto_fit is not None:
                    view._auto_fit, view._fit_state = base.auto_fit
            view.settings_changed(final=True)
        except Exception as exc:   # e.g. the view is being destroyed
            self.status.setText(f"The 3D view could not be redrawn: {_internal_text(exc)}")
        self._after_frame()
        self._update_message()

    def session_active(self) -> bool:
        """Host protocol: True while a preview, scrub or rendering has the 3D view (until it is restored)."""
        return self._job is not None or self._base is not None

    def host_volume_changing(self, why: str = "") -> None:
        """Host protocol: the 3D view is about to get another volume that the host loaded (another stack,
        time point or resolution; not the animation's own time points) or to be hidden or emptied.

        A rendering stops; a session ends first, so the view takes the user's interactive camera,
        channels, settings and time point to the new volume (also with Keep last frame: the frames were
        made for the old one)."""
        self._kept_framing = None       # the view's camera is the host's again
        if self._job is None and self._base is None:
            return
        why = why or "The 3D view gets another volume."
        if self._job is not None:
            self._job.new_session = True        # no preview frame to go back to
            self._render_done(error=why)
        if self._base is not None:
            playing = self._playing
            self._end(keep=False)
            self.status.setText(f"{why} The {'preview' if playing else 'animation'} stopped; the 3D view has "
                                "its own settings back.")

    # -- preview ---------------------------------------------------------------------------

    def _update_play_action(self) -> None:
        if self._playing:
            self.a_play.setIcon(self._icons["pause"])
            self.a_play.setText("Pause")
            self.a_play.setToolTip("Pause the preview (Ctrl+R)")
        else:
            self.a_play.setIcon(self._icons["play"])
            self.a_play.setText("Preview")
            self.a_play.setToolTip("Play the frames in the 3D view at full quality (Ctrl+R)")
        self.a_stop.setEnabled(self._base is not None)

    def toggle_play(self) -> None:
        if self._playing:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        """Play the frames in the 3D view at full quality, as fast as possible but not faster than the video
        frame rate."""
        if self._job is not None or not self._begin():
            return
        if self.slider.value() >= self._mapper.frame_count - 1:
            self._set_frame(0)
        self._playing = True
        self._play_gen += 1
        self._fps_clock = (time.perf_counter(), 0)
        self._update_play_action()
        self._play_timer.start(0)

    def pause(self) -> None:
        self._playing = False
        self._play_timer.stop()
        self._update_play_action()

    def stop(self) -> None:
        """Stop the preview; the 3D view is restored unless Keep last frame is ticked."""
        if self._job is not None:
            return
        self._end(keep=self.a_keep.isChecked())
        self.status.setText("Kept the last frame." if self.a_keep.isChecked() else "")

    def _set_frame(self, t: int) -> None:
        for w in (self.slider, self.frame_spin):
            w.blockSignals(True)
            w.setValue(t)
            w.blockSignals(False)

    def _play_step(self) -> None:
        if not self._playing or self._mapper is None:
            return
        try:
            self._play_frame()
        except Exception as exc:   # never Qt's error box per step, never a preview stuck "playing"
            self._internal_error(exc, "The preview")

    def _play_frame(self) -> None:
        t0 = time.perf_counter()
        t = self.slider.value()
        if not self._show_frame(t, "play"):
            return
        start, n = self._fps_clock
        n += 1
        self._fps_clock = (start, n)
        elapsed = time.perf_counter() - start
        last = self._mapper.frame_count - 1
        self.status.setText(f"Preview: frame {t} of {last}" + (f", {n / elapsed:.1f} fps" if elapsed > 0.2 else ""))
        if t >= last:
            self._playing = False
            self._update_play_action()
            gen = self._play_gen
            QtCore.QTimer.singleShot(600, lambda: self._finish_play(gen))
            return
        self._set_frame(t + 1)
        spent = (time.perf_counter() - t0) * 1000.0
        self._play_timer.start(int(max(0.0, 1000.0 / self._fps() - spent)))

    def _finish_play(self, gen: int) -> None:
        """The last frame was held briefly: restore the view (unless Keep last frame)."""
        if gen == self._play_gen and not self._playing and self._job is None and self._base is not None:
            self.stop()

    def _slider_moved(self, t: int) -> None:
        self.frame_spin.blockSignals(True)
        self.frame_spin.setValue(t)
        self.frame_spin.blockSignals(False)
        self._scrub(t)

    def _spin_moved(self, t: int) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(t)
        self.slider.blockSignals(False)
        self._scrub(t)

    def _scrub(self, t: int) -> None:
        if self._playing or self._job is not None:
            return       # playing: the next step continues from here
        self._play_gen += 1
        try:
            if self._begin() and self._show_frame(t, "scrub"):
                self.status.setText(f"Frame {t} (Stop returns to the interactive view)")
        except Exception as exc:
            self._internal_error(exc, f"Showing frame {t}")

    # -- rendering -------------------------------------------------------------------------

    def _render_dir(self) -> str:
        """The folder for rendered files: the last one used, else the viewer's export folder, else home
        (never a relative folder: that would be the process's working directory)."""
        for key in ("animation_render_dir", "export_dir"):
            folder = str(self.qsettings.value(key, "") or "")
            if folder and _full_path(folder):
                return folder
        return os.path.expanduser("~")

    def render_dialog(self) -> None:
        if self._job is not None:
            return
        an = self.editor.analysis()
        if not an.program.ok:
            self._say(str(an.errors[0]), "error")
            return
        if self._session_view() is None:
            self._say_no_view()
            return
        view = self.host.volume_view
        dpr = view.devicePixelRatioF()
        view_size = (max(1, round(view.width() * dpr)), max(1, round(view.height() * dpr)))
        fmt = str(self.qsettings.value("animation_render_format", "mp4"))
        fmt = fmt if fmt in FORMATS else "mp4"
        folder = self._render_dir()
        stem = os.path.splitext(os.path.basename(self.path))[0] if self.path else "animation"
        defaults = {"fmt": fmt, "path": os.path.join(folder, stem + EXTENSIONS[fmt]), "dir": folder,
                    "fps": self._fps(), "size": self._saved_size()}
        dlg = RenderDialog(self, an.program.frame_count, view_size, defaults)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        opts = dlg.options()
        self.qsettings.setValue("animation_render_format", opts.fmt)
        self.qsettings.setValue("animation_render_dir", os.path.dirname(os.path.abspath(opts.path)))
        self.qsettings.setValue("animation_render_fps", opts.fps)
        same = (opts.width, opts.height) in (view_size, (view_size[0] - view_size[0] % 2,
                                                         view_size[1] - view_size[1] % 2))
        self.qsettings.setValue("animation_render_size", "" if same else f"{opts.width}x{opts.height}")
        self.render(opts)

    def render(self, opts: RenderOptions, progress: bool = True) -> bool:
        """Render frames opts.first..opts.last into opts.path (asynchronous: QTimer steps; see
        last_render when rendering is False again).  Each frame: the view's render_image at final
        quality and the output size, never the widget's pixels."""
        if self._job is not None:
            return False
        self.pause()
        new_session = self._base is None
        if not self._begin():
            return False
        n = self._mapper.frame_count
        first = min(max(int(opts.first), 0), n - 1)
        last = n - 1 if opts.last is None else min(max(int(opts.last), first), n - 1)
        w, h = max(2, int(opts.width)), max(2, int(opts.height))
        if opts.fmt == "mp4":
            w, h = w - w % 2, h - h % 2
        frames = list(range(first, last + 1))
        try:
            writer = FrameWriter(opts.fmt, opts.path, w, h, opts.fps, len(frames), len(str(last)))
        except Exception as exc:
            self._say(f"{opts.path} cannot be written: {type(exc).__name__}: {exc}", "error")
            if new_session:
                self._end(keep=False)
            return False
        dialog = None
        if progress:
            dialog = _RenderProgress(self, len(frames))
            dialog.cancelled.connect(self.cancel_render)
            dialog.show()
        self._job = _Job(opts, w, h, frames, writer, dialog, time.perf_counter(), new_session)
        self.last_render = None
        self.editor.setReadOnly(True)
        self.status.setText(f"Rendering {len(frames)} frames…")
        QtCore.QTimer.singleShot(0, self._render_step)
        return True

    def cancel_render(self) -> None:
        if self._job is not None:
            self._job.cancel = True

    def frame_image(self, t: int, width: int, height: int) -> QtGui.QImage | None:
        """Frame t rendered at width x height (full quality, off screen, as in a video); the 3D view
        then shows frame t until Stop.  None with a message if the script or the view cannot."""
        if self._job is not None or not self._begin():
            return None
        self.pause()
        if not self._show_frame(t, "render", (width, height)):
            return None
        try:
            img = self.host.volume_view.render_image(int(width), int(height))
        except Exception as exc:
            self._say(f"The frame could not be rendered: {_internal_text(exc)}", "error")
            img = None
        self._show_frame(t, "scrub")
        return img

    def save_frame(self) -> None:
        """File > Save frame as PNG: the slider's frame at the output size."""
        if self._session_view() is None:
            self._say_no_view()
            return
        t = self.slider.value()
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save frame",
                                                        os.path.join(self._render_dir(), f"frame_{t:04d}.png"),
                                                        "PNG image (*.png)")
        if not path:
            return
        w, h = self._out_size()
        was_active = self.active
        img = self.frame_image(t, w, h)
        if not was_active:
            self._end(keep=False)
        if img is not None and not img.save(path, "PNG"):
            self._say(f"{path} could not be written.", "error")
        elif img is not None:
            self.status.setText(f"Frame {t} ({w} × {h} px) saved to {path}")

    def _render_step(self) -> None:
        """One step of a rendering (a QTimer slot): make the next frame, or hand the frame made to the
        writer once its queue has room, then let the writer finish the file.  It never waits long for
        the writer (a slow disk, a stalled ffmpeg): the window stays responsive and Cancel works."""
        job = self._job
        if job is None:
            return
        if job.cancel:
            self._render_done(cancelled=True)
            return
        t = job.frames[min(job.k, len(job.frames) - 1)]
        try:
            if job.finishing:
                if job.writer.finish() and job.writer.done:
                    self._render_done()
                else:
                    self._render_wait(job, {"mp4": "Finishing the video…", "png": "Writing the last images…",
                                            "tif": "Finishing the TIFF…"}[job.options.fmt])
                return
            if job.pending is None:
                view = self._session_view()
                if view is None:
                    self._render_done(error=self._no_view_text())
                    return
                if self._stale():
                    self._render_done(error="The 3D view shows another volume.")
                    return
                if not self._show_frame(t, "render", (job.width, job.height)):
                    self._render_done(error=self._runtime_error or f"Frame {t} could not be made.")
                    return
                img = view.render_image(job.width, job.height)
                job.pending = (qimage_to_rgb(img), t, img)
            rgb, t, img = job.pending
            if not job.writer.put(rgb, t, timeout=PUT_WAIT_S):
                job.waiting = job.waiting or time.perf_counter()
                self._render_wait(job, f"Frame {t}: waiting for the file to be written…")
                return
        except Exception as exc:
            self._render_done(error=f"Frame {t}: {type(exc).__name__}: {exc}")
            return
        job.pending, job.waiting = None, 0.0
        job.k += 1
        now = time.perf_counter()
        if job.dialog is not None:
            thumb = img if (now - job.last_thumb > 0.25 or job.k == len(job.frames)) else None
            if thumb is not None:
                job.last_thumb = now
            rate = job.k / max(now - job.started, 1e-6)
            job.dialog.update_progress(job.k, f"Frame {t} ({job.k} of {len(job.frames)}), {rate:.1f} frames/s",
                                       thumb)
        if job.k >= len(job.frames):
            job.finishing = True
        QtCore.QTimer.singleShot(0, self._render_step)

    def _render_wait(self, job: _Job, text: str) -> None:
        """Try the step again shortly (the event loop runs meanwhile: Cancel is seen); say why after a while."""
        if job.dialog is not None and (job.finishing or time.perf_counter() - job.waiting > 0.5):
            job.dialog.update_progress(job.k, text)
        QtCore.QTimer.singleShot(WRITER_POLL_MS, self._render_step)

    def _render_done(self, cancelled: bool = False, error: str | None = None) -> None:
        job, self._job = self._job, None
        if job is None:
            return
        ended = True
        if error is None and not cancelled:
            try:
                job.writer.close(timeout=ABORT_WAIT_S)   # the thread has ended (done): returns at once
            except RuntimeError as exc:
                error = str(exc)
                if not job.writer.done:
                    ended = job.writer.abort()
        else:
            ended = job.writer.abort()          # ffmpeg stopped first; a bounded wait for the thread
        if job.dialog is not None:
            job.dialog.hide()
            job.dialog.deleteLater()
        self.editor.setReadOnly(False)
        elapsed = time.perf_counter() - job.started
        o = job.options
        self.last_render = {"path": o.path, "fmt": o.fmt, "frames": job.k, "size": (job.width, job.height),
                            "fps": o.fps, "seconds": elapsed, "cancelled": cancelled, "error": error,
                            "files": list(job.writer.files)}
        keep = self.a_keep.isChecked() and not cancelled and error is None
        if keep and self._mapper is not None and self._session_view() is not None:
            self._show_frame(job.frames[-1], "scrub")      # the last frame, framed for the view
        if keep or job.new_session:
            self._end(keep)
        else:
            self._show_frame(self.slider.value(), "scrub")   # back to the preview frame
        later = "" if ended else " The file is still being closed (the disk does not answer)."
        if error:
            gone = " The incomplete video was deleted." if o.fmt == "mp4" else ""
            self._say(f"Rendering failed: {error}{gone}{later}", "error")
        elif cancelled:
            what = {"mp4": "The video was deleted.", "png": f"{job.writer.count} images were written.",
                    "tif": f"{job.writer.count} frames are in the TIFF."}[o.fmt]
            self.status.setText(f"Rendering cancelled. {what}{later}")
        else:
            extra = f", {job.k / o.fps:.2f} s at {o.fps:g} fps" if o.fmt == "mp4" else ""
            self.status.setText(f"{job.k} frames of {job.width} × {job.height} px written to {o.path}{extra} "
                                f"in {elapsed:.1f} s.")

    # -- closing -----------------------------------------------------------------------------

    def closeEvent(self, ev) -> None:
        if self._job is not None:
            if self._job.dialog is not None:
                self._job.dialog.raise_()
            ev.ignore()
            return
        self.editor.popup.hide()
        self._end(keep=self.a_keep.isChecked())
        self._watch_view(False)
        self.qsettings.setValue("animation_script", self.editor.toPlainText())
        self.qsettings.setValue("animation_geometry", self.saveGeometry())
        self.qsettings.setValue("animation_keep", self.a_keep.isChecked())
        if self._help is not None:
            self._help.close()
        ev.accept()
