# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""
msr_turntable.py -- 1-click 360° video of the 3D view.

One full turn of the 3D view about a screen axis (x horizontal, y vertical, z towards the
viewer), starting from the view as it is now, written like the animation editor's Render
video (msr_animation_ui.FrameWriter: MP4, numbered PNG images or one multi-page TIFF)
without the animation window.  Frame k shows the camera turned by sign * 360° * k / N, so
the last frame is one step before the first and the video loops without a stutter.  Each
frame is the view's render_image at full quality (crop box, lighting and overlays as set).

Preview (TurntablePreview) plays the turn in the 3D view itself at the video's speed, drawn as
the view draws while it moves; afterwards the view has its camera back.
"""

from __future__ import annotations

import os
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from msr_volume import Camera

AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}   # screen axes (x right, y down)
AXIS_LABELS = {"x": "X (horizontal)", "y": "Y (vertical)", "z": "Z (towards you)"}
# what the front of the volume does for the + direction (Camera.rotate_axis in screen space)
DIRECTION_TEXT = {("x", 1): "the front turns downwards", ("x", -1): "the front turns upwards",
                  ("y", 1): "the front turns to the left", ("y", -1): "the front turns to the right",
                  ("z", 1): "the picture turns clockwise", ("z", -1): "the picture turns counter-clockwise"}
DEFAULT_FRAMES = 360            # one degree per frame ...
DEFAULT_FPS = 30.0              # ... 12 s
MAX_SIDE = 8192                 # largest output side


@dataclass
class TurntableOptions:
    path: str
    axis: str = "y"             # one of AXES
    sign: int = 1               # +1 | -1
    frames: int = DEFAULT_FRAMES
    fps: float = DEFAULT_FPS
    width: int = 1280
    height: int = 720
    fmt: str = "mp4"            # msr_animation_ui.FORMATS


def frame_camera(start: Camera, axis: str, sign: int, k: int, n: int, pivot=None) -> Camera:
    """The camera of frame k of n: *start* turned by sign * 360 * k / n degrees about the screen *axis*,
    through the volume centre, or through the model point *pivot* (it stays where it is on the screen)."""
    cam = start.copy()
    angle = float(sign) * 360.0 * float(k) / float(max(int(n), 1))
    if angle:
        cam.rotate_axis(AXES[axis], angle, "screen")
        if pivot is not None:   # screen = zoom * R @ p + pan: move the pan so the pivot keeps its place
            c = np.asarray(pivot, dtype=np.float64)
            r0, r1 = np.asarray(start.rotation, dtype=np.float64), np.asarray(cam.rotation, dtype=np.float64)
            d = float(start.zoom) * (r0 @ c - r1 @ c)
            cam.pan = (float(start.pan[0] + d[0]), float(start.pan[1] + d[1]))
    return cam


def turn_pivot(view):
    """The point a 360° video turns about: the centre of the crop box, if there is one (a cropped region
    stays in the picture), else the volume centre (None)."""
    box = getattr(view.settings, "crop_box", None)
    return None if box is None else tuple(box.center)


def even_size(fmt: str, w: int, h: int) -> tuple[int, int]:
    """The output size: at least 2 px a side, even for MP4 (H.264 with yuv420p)."""
    w, h = max(2, int(w)), max(2, int(h))
    if fmt == "mp4":
        w, h = w - w % 2, h - h % 2
    return w, h


class TurntableDialog(QtWidgets.QDialog):
    """Axis, direction, frames and frame rate, size, format and file of a 360° video."""

    def __init__(self, parent, view_size: tuple[int, int], start_path: str, qsettings: QtCore.QSettings | None = None,
                 view=None):
        super().__init__(parent)
        from msr_animation_ui import EXTENSIONS, FORMATS
        self._ext = EXTENSIONS
        self.qs = qsettings
        self.setWindowTitle("360° video of the 3D view")
        self.view_size = (max(2, int(view_size[0])), max(2, int(view_size[1])))
        form = QtWidgets.QFormLayout(self)
        intro = QtWidgets.QLabel("One full turn of the 3D view about a screen axis, starting from the view as it "
                                 "is now (crop box, lighting and overlays as set).")
        intro.setWordWrap(True)
        form.addRow(intro)

        def value(key, default, kind):
            v = self.qs.value(f"turntable_{key}", default) if self.qs is not None else default
            try:
                return kind(v)
            except (TypeError, ValueError):
                return default

        self.axis_group = QtWidgets.QButtonGroup(self)
        arow = QtWidgets.QHBoxLayout()
        self.axis_buttons = {}
        for axis in AXES:
            b = QtWidgets.QRadioButton(AXIS_LABELS[axis])
            b.setToolTip({"x": "About the horizontal screen axis: the volume tips over",
                          "y": "About the vertical screen axis: a turntable",
                          "z": "About the axis that points at you: the picture spins in the screen plane"}[axis])
            self.axis_group.addButton(b)
            self.axis_buttons[axis] = b
            arow.addWidget(b)
        arow.addStretch(1)
        form.addRow("Axis", arow)
        axis = value("axis", "y", str)
        self.axis_buttons[axis if axis in AXES else "y"].setChecked(True)
        drow = QtWidgets.QHBoxLayout()
        self.plus = QtWidgets.QRadioButton("+ 360°")
        self.minus = QtWidgets.QRadioButton("− 360°")
        self.sign_group = QtWidgets.QButtonGroup(self)
        self.sign_group.addButton(self.plus)
        self.sign_group.addButton(self.minus)
        (self.minus if value("sign", 1, int) < 0 else self.plus).setChecked(True)
        self.dir_text = QtWidgets.QLabel()
        self.dir_text.setStyleSheet("color: gray;")
        drow.addWidget(self.plus)
        drow.addWidget(self.minus)
        drow.addWidget(self.dir_text, 1)
        form.addRow("Direction", drow)

        frow = QtWidgets.QHBoxLayout()
        self.frames = QtWidgets.QSpinBox()
        self.frames.setRange(4, 36000)
        self.frames.setValue(value("frames", DEFAULT_FRAMES, int))
        self.frames.setToolTip("Frames of the whole turn (360: one degree per frame)")
        self.fps = QtWidgets.QDoubleSpinBox()
        self.fps.setRange(1.0, 240.0)
        self.fps.setDecimals(2)
        self.fps.setValue(value("fps", DEFAULT_FPS, float))
        self.fps.setSuffix(" fps")
        self.duration = QtWidgets.QLabel()
        self.duration.setStyleSheet("color: gray;")
        frow.addWidget(self.frames)
        frow.addWidget(QtWidgets.QLabel("at"))
        frow.addWidget(self.fps)
        frow.addWidget(self.duration, 1)
        form.addRow("Frames", frow)

        srow = QtWidgets.QHBoxLayout()
        self.w = QtWidgets.QSpinBox()
        self.h = QtWidgets.QSpinBox()
        for sb in (self.w, self.h):
            sb.setRange(2, MAX_SIDE)
            sb.setSuffix(" px")
        self.w.setValue(self.view_size[0])
        self.h.setValue(self.view_size[1])
        self.keep = QtWidgets.QCheckBox("Keep the view's aspect")
        self.keep.setChecked(True)
        self.keep.setToolTip("The video shows what the view shows; another aspect shows more or less at the sides")
        self.keep.toggled.connect(lambda on: on and self._aspect(self.w))
        b_view = QtWidgets.QToolButton()
        b_view.setText("View size")
        b_view.setToolTip(f"The size of the 3D view on the screen: {self.view_size[0]} × {self.view_size[1]} px")
        b_view.clicked.connect(self._view_size)
        srow.addWidget(self.w)
        srow.addWidget(QtWidgets.QLabel("×"))
        srow.addWidget(self.h)
        srow.addWidget(b_view)
        srow.addStretch(1)
        form.addRow("Size", srow)
        form.addRow("", self.keep)

        self.fmt = QtWidgets.QComboBox()
        for key, text in FORMATS.items():
            self.fmt.addItem(text, key)
        fmt = value("format", "mp4", str)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(fmt)))
        form.addRow("Format", self.fmt)
        prow = QtWidgets.QHBoxLayout()
        self.folder = os.path.dirname(start_path)   # where a bare file name goes
        self.path = QtWidgets.QLineEdit(start_path)
        browse = QtWidgets.QToolButton()
        browse.setText("Browse…")
        browse.clicked.connect(self._browse)
        prow.addWidget(self.path, 1)
        prow.addWidget(browse)
        form.addRow("File", prow)
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: gray;")
        form.addRow(self.note)
        self.play_info = QtWidgets.QLabel()
        self.play_info.setWordWrap(True)
        self.play_info.setStyleSheet("color: gray;")
        self.play_info.hide()
        form.addRow(self.play_info)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.button(QtWidgets.QDialogButtonBox.Ok).setText("Render")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        self.preview: TurntablePreview | None = None
        self.b_preview: QtWidgets.QPushButton | None = None
        self._moved_off = False
        brow = QtWidgets.QHBoxLayout()
        if view is not None:
            self.preview = TurntablePreview(view, self)
            self.b_preview = QtWidgets.QPushButton("Preview")
            self.b_preview.setToolTip("Play the turn in the 3D view at the video's speed, drawn as the view draws "
                                      "while it moves (While moving in the 3D tab); afterwards the view is as before")
            self.b_preview.clicked.connect(self.toggle_preview)
            self.preview.progress.connect(self._preview_progress)
            self.preview.stopped.connect(self._preview_stopped)
            brow.addWidget(self.b_preview)
        brow.addWidget(buttons, 1)
        form.addRow(brow)

        self.axis_group.buttonToggled.connect(self._turn_changed)
        self.sign_group.buttonToggled.connect(self._turn_changed)
        self.frames.valueChanged.connect(self._turn_changed)
        self.fps.valueChanged.connect(self._fps_changed)
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        self.w.valueChanged.connect(lambda v: self._aspect(self.w))
        self.h.valueChanged.connect(lambda v: self._aspect(self.h))
        self._fmt_changed()
        self._update()

    # -- state ----------------------------------------------------------------------------

    def axis(self) -> str:
        return next(a for a, b in self.axis_buttons.items() if b.isChecked())

    def sign(self) -> int:
        return -1 if self.minus.isChecked() else 1

    def options(self) -> TurntableOptions:
        fmt = self.fmt.currentData()
        w, h = even_size(fmt, self.w.value(), self.h.value())
        return TurntableOptions(self._full_path(), self.axis(), self.sign(), self.frames.value(), self.fps.value(),
                                w, h, fmt)

    def _full_path(self) -> str:
        """The file: the format's extension; a name without a full folder goes into the dialog's folder (the
        start path's), never into the process's working directory (as the animation window's Render)."""
        from msr_animation_ui import _full_path as is_full
        path = os.path.expanduser(self.path.text().strip())
        ext = self._ext[self.fmt.currentData()]
        if path and not path.lower().endswith(ext):
            path = os.path.splitext(path)[0] + ext
        if path and not is_full(path) and self.folder:
            rest = os.path.splitdrive(path)[1].lstrip("\\/") or "volume_360" + ext
            path = os.path.normpath(os.path.join(self.folder, rest))
        return path

    def _existing(self, path: str) -> list[str]:
        """The files of an earlier output that this one would replace (PNG: every name_NNNN.png)."""
        if self.fmt.currentData() != "png":
            return [path] if os.path.exists(path) else []
        import glob
        import re
        base = os.path.splitext(path)[0]
        pat = re.compile(re.escape(os.path.basename(base)) + r"_\d{4,}\.png$", re.IGNORECASE)
        return sorted(p for p in glob.glob(glob.escape(base) + "_*.png") if pat.match(os.path.basename(p)))

    def _update(self, *_) -> None:
        n, fps = self.frames.value(), self.fps.value()
        self.dir_text.setText(DIRECTION_TEXT[(self.axis(), self.sign())])
        what = "" if self.fmt.currentData() == "mp4" else "preview "
        self.duration.setText(f"{what}{n / fps:.1f} s · {360.0 / n:.2f}° per frame")

    def _turn_changed(self, *_) -> None:
        """Axis, direction or frames: a playing preview starts the turn again with them."""
        self._update()
        if self.preview is not None and self.preview.playing:
            self.preview.play(self.axis(), self.sign(), self.frames.value(), self.fps.value())

    def _fps_changed(self, *_) -> None:
        self._update()
        if self.preview is not None:
            self.preview.set_fps(self.fps.value())

    # -- preview -----------------------------------------------------------------------------

    def toggle_preview(self) -> None:
        if self.preview is None:
            return
        if self.preview.playing:
            self.preview.stop()
            return
        self._clear_view()
        self.preview.play(self.axis(), self.sign(), self.frames.value(), self.fps.value())
        if self.preview.playing:
            self.b_preview.setText("Stop preview")

    def _preview_progress(self, shown: float, total: float, rate: float) -> None:
        text = f"Preview: {shown:.1f} s of {total:.1f} s"
        if 0.0 < rate < 0.95 * self.fps.value():
            text += f", {rate:.0f} frames/s drawn (the frames the view cannot draw in time are left out)"
        self.play_info.setText(text)
        self.play_info.show()

    def _preview_stopped(self, why: str) -> None:
        if self.b_preview is not None:
            self.b_preview.setText("Preview")
        self.play_info.setText(why)
        self.play_info.setVisible(bool(why))

    def _clear_view(self) -> None:
        """Before the first preview: move the dialog off the 3D view where it covers it (the side with the
        least overlap that fits on the screen)."""
        if self._moved_off or self.preview is None or not self.isVisible():
            return
        self._moved_off = True
        view = self.preview.view
        vr = QtCore.QRect(view.mapToGlobal(QtCore.QPoint(0, 0)), view.size())
        fr = self.frameGeometry()
        screen = QtWidgets.QApplication.screenAt(vr.center()) or QtWidgets.QApplication.primaryScreen()
        if screen is None or not fr.intersects(vr):
            return
        avail = screen.availableGeometry()
        w, h, gap = fr.width(), fr.height(), 8

        def placed(x: int, y: int) -> QtCore.QRect:
            x = max(avail.left(), min(x, avail.right() - w + 1))
            y = max(avail.top(), min(y, avail.bottom() - h + 1))
            return QtCore.QRect(x, y, w, h)

        def overlap(r: QtCore.QRect) -> int:
            i = r.intersected(vr)
            return 0 if i.isEmpty() else i.width() * i.height()

        best = min((placed(vr.right() + 1 + gap, fr.top()), placed(vr.left() - w - gap, fr.top()),
                    placed(fr.left(), vr.bottom() + 1 + gap), placed(fr.left(), vr.top() - h - gap)), key=overlap)
        if overlap(best) < overlap(fr):
            self.move(best.topLeft())     # a window's move() places its frame

    def keyPressEvent(self, e: QtGui.QKeyEvent) -> None:
        """Enter in a box while the preview plays applies the value (the boxes do that as typed), never Render."""
        if self.preview is not None and self.preview.playing and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            e.accept()
            return
        super().keyPressEvent(e)

    def done(self, r: int) -> None:
        """Render, Cancel, Esc or the close button: a playing preview stops (the view gets its camera back)."""
        if self.preview is not None:
            self.preview.stop()
        super().done(r)

    def _fmt_changed(self, *_) -> None:
        fmt = self.fmt.currentData()
        self.fps.setToolTip("The frame rate of the video, also the speed of the preview" if fmt == "mp4" else
                            "The speed of the preview: PNG images and TIFF frames have no frame rate")
        self._update()
        path = self.path.text().strip()
        if path:
            with QtCore.QSignalBlocker(self.path):
                self.path.setText(os.path.splitext(path)[0] + self._ext[fmt])
        self.note.setText({"mp4": "MP4 sizes are rounded down to even numbers.",
                           "png": "One PNG per frame: name_0000.png, name_0001.png, …",
                           "tif": "All frames in one multi-page RGB TIFF."}[fmt])

    def _aspect(self, changed: QtWidgets.QSpinBox) -> None:
        if not self.keep.isChecked():
            return
        vw, vh = max(self.view_size[0], 1), max(self.view_size[1], 1)
        w, h = self.w.value(), self.h.value()
        if changed is self.w:
            w = min(w, MAX_SIDE * vw // vh)          # its partner stays within MAX_SIDE, so the aspect holds
            h = max(2, min(MAX_SIDE, round(w * vh / vw)))
        else:
            h = min(h, MAX_SIDE * vh // vw)
            w = max(2, min(MAX_SIDE, round(h * vw / vh)))
        with QtCore.QSignalBlocker(self.w), QtCore.QSignalBlocker(self.h):
            self.w.setValue(w)
            self.h.setValue(h)

    def _view_size(self) -> None:
        with QtCore.QSignalBlocker(self.w), QtCore.QSignalBlocker(self.h):
            self.w.setValue(self.view_size[0])
            self.h.setValue(self.view_size[1])

    def _browse(self) -> None:
        from msr_animation_ui import FORMATS
        fmt = self.fmt.currentData()
        ext = self._ext[fmt]
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save the 360° video", self._full_path(),
                                                        f"{FORMATS[fmt]} (*{ext})")
        if path:
            self.path.setText(path)
            self._fmt_changed()

    def _accept(self) -> None:
        if self.preview is not None:
            self.preview.stop()      # the view as it is: the video starts from there
        path = self._full_path()
        if not path:
            QtWidgets.QMessageBox.information(self, self.windowTitle(), "Choose a file to write.")
            return
        folder = os.path.dirname(os.path.abspath(path))
        if not os.path.isdir(folder):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), f"The folder {folder} does not exist.")
            return
        old = self._existing(path)
        if old:
            what = (f"{os.path.basename(path)} exists. Replace it?" if len(old) == 1 and old[0] == path else
                    f"{len(old)} images named {os.path.basename(os.path.splitext(path)[0])}_NNNN.png exist. "
                    f"Delete them and write the new ones?")
            if QtWidgets.QMessageBox.question(self, self.windowTitle(), what, QtWidgets.QMessageBox.Yes
                                              | QtWidgets.QMessageBox.No) != QtWidgets.QMessageBox.Yes:
                return
            if self.fmt.currentData() == "png":   # no images of the earlier run left among the new ones
                for p in old:
                    try:
                        os.remove(p)
                    except OSError as exc:
                        QtWidgets.QMessageBox.warning(self, self.windowTitle(), f"{p} cannot be deleted: {exc}")
                        return
        self.path.setText(path)
        if self.qs is not None:
            o = self.options()
            for key, v in (("axis", o.axis), ("sign", o.sign), ("frames", o.frames), ("fps", o.fps),
                           ("format", o.fmt), ("dir", folder)):
                self.qs.setValue(f"turntable_{key}", v)
        self.accept()


class TurntablePreview(QtCore.QObject):
    """Plays a turn in a VolumeView at the video's speed: at each step the frame due by then, drawn as the view
    draws while it moves (its While moving quality; frames it cannot draw in time are left out), with the
    shadows of each frame (VolumeView.exact_shadows).  When the turn is over or stopped, the view has its camera
    back (frame N is frame 0).  The camera is set directly, as the animation sets a rendered frame: no
    cameraChanged per frame, the view's auto-fit kept.  The host stops the preview before it gives the view
    another volume (MainWindow._animation_volume_changing).

    progress(seconds shown, seconds of the turn, frames drawn per second); stopped(why: "" at the end or on
    stop(), else what ended it)."""

    progress = QtCore.pyqtSignal(float, float, float)
    stopped = QtCore.pyqtSignal(str)

    def __init__(self, view, parent: QtCore.QObject | None = None):
        super().__init__(parent)
        self.view = view
        self.playing = False
        self.start_camera: Camera | None = None
        self.volume = None
        self.pivot = None
        self.axis, self.sign, self.n, self.fps = "y", 1, DEFAULT_FRAMES, DEFAULT_FPS
        self.shown: list[int] = []    # the frames drawn in this turn (tests)
        self._last: Camera | None = None   # the camera of the frame drawn last
        self._drawn_at: deque = deque()    # times of the frames drawn in the last second (the rate shown)
        self._t0 = 0.0
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._step)

    def play(self, axis: str, sign: int, n: int, fps: float) -> None:
        """Play the turn from its first frame; while playing: again from the start, with these options (the
        turn still starts from the view as it was before the preview)."""
        view = self.view
        if not self.playing:
            if view.volume is None:
                self.stopped.emit("The 3D view shows no volume.")
                return
            self.start_camera = view.camera.copy()
            self.volume = view.volume
            self.pivot = turn_pivot(view)
        self.axis, self.sign = axis, -1 if int(sign) < 0 else 1
        self.n, self.fps = max(int(n), 1), max(float(fps), 0.01)
        self.playing = True
        self.shown = []
        self._drawn_at.clear()
        self._t0 = time.perf_counter()
        view.exact_shadows = True
        self._timer.start(0)

    def set_fps(self, fps: float) -> None:
        """Another speed; a playing turn goes on from where it is."""
        fps = max(float(fps), 0.01)
        if self.playing:
            now = time.perf_counter()
            self._t0 = now - (now - self._t0) * self.fps / fps
            self._drawn_at.clear()       # the rate at the new speed
            self._timer.start(0)         # a faster speed at once, not at the old frame's time
        self.fps = fps

    def stop(self, why: str = "") -> None:
        if not self.playing:
            return
        self.playing = False
        self._timer.stop()
        view = self.view
        view.exact_shadows = False
        last, cam = self._last, view.camera
        kept = (last is not None and np.array_equal(cam.rotation, last.rotation) and cam.zoom == last.zoom
                and tuple(cam.pan) == tuple(last.pan))     # another volume that kept the view's camera
        if self.start_camera is not None and (view.volume is self.volume or kept):
            self._put(self.start_camera)
            if view.volume is not self.volume:
                view.cameraChanged.emit()   # set_volume announced the turned camera
            view.settings_changed()         # full quality once settled; lighting normals stay in their thread
        self.volume = self.start_camera = self.pivot = self._last = None   # no volume kept alive by the dialog
        self.stopped.emit(why)

    def _put(self, cam: Camera) -> None:
        c = self.view.camera
        c.rotation = np.array(cam.rotation, dtype=np.float64)
        c.zoom = float(cam.zoom)
        c.pan = (float(cam.pan[0]), float(cam.pan[1]))

    def _step(self) -> None:
        if not self.playing:
            return
        view = self.view
        if view.volume is not self.volume:
            self.stop("The preview stopped: the 3D view shows another volume.")
            return
        if not view.isVisible():
            self.stop("The preview stopped: the 3D view is hidden.")
            return
        now = time.perf_counter()
        k = int((now - self._t0) * self.fps)
        if self.shown and k <= self.shown[-1]:     # the timer came a little early: wait for the next frame
            k = self.shown[-1] + 1
            wait = (self._t0 + k / self.fps - now) * 1000.0
            if wait > 0.5:
                self._timer.start(int(np.ceil(wait)))
                return
        if k >= self.n:
            self.stop()
            return
        try:
            self._last = frame_camera(self.start_camera, self.axis, self.sign, k, self.n, self.pivot)
            self._put(self._last)
            view.settings_changed()     # the passes of a moving view; full quality once it stops
            view.repaint()
        except Exception as exc:        # never an error box per step, never a preview stuck "playing"
            self.stop(f"The preview stopped: {type(exc).__name__}: {exc}")
            return
        self.shown.append(k)
        now = time.perf_counter()
        drawn = self._drawn_at
        drawn.append(now)
        while drawn[0] < now - 1.0:
            drawn.popleft()
        span = drawn[-1] - drawn[0]
        self.progress.emit(k / self.fps, self.n / self.fps, (len(drawn) - 1) / span if span > 0.5 else 0.0)
        due = self._t0 + (k + 1) / self.fps      # the next frame's time
        self._timer.start(max(0, int(np.ceil((due - time.perf_counter()) * 1000.0))))


class TurntableRenderer(QtCore.QObject):
    """Renders the frames of a 360° video from a VolumeView into a FrameWriter, one frame per event-loop step
    (the progress dialog's Cancel works; the writer's thread writes the file).  *finished* (error, cancelled)."""

    finished = QtCore.pyqtSignal(str, bool)

    def __init__(self, view, options: TurntableOptions, parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        from msr_animation_ui import FrameWriter
        self.view, self.o = view, options
        self.start_camera = view.camera.copy()
        self.pivot = turn_pivot(view)
        self.volume = view.volume
        self.k = 0
        self.cancel = False
        self.finishing = False
        self.pending = None
        self.last_thumb = 0.0
        self.started = time.perf_counter()
        self.error = ""
        self._ended = False
        self.writer = FrameWriter(options.fmt, options.path, options.width, options.height, options.fps,
                                  options.frames, len(str(options.frames - 1)))
        self.dialog = None

    def start(self, parent: QtWidgets.QWidget | None, progress: bool = True) -> None:
        if progress:
            from msr_animation_ui import _RenderProgress
            self.dialog = _RenderProgress(parent, self.o.frames)
            self.dialog.setWindowTitle("Rendering the 360° video")
            self.dialog.cancelled.connect(self._cancel)
            self.dialog.show()
        QtCore.QTimer.singleShot(0, self._step)

    def _cancel(self) -> None:
        self.cancel = True

    def _image(self, k: int) -> QtGui.QImage:
        view = self.view
        saved = view.camera
        view.camera = frame_camera(self.start_camera, self.o.axis, self.o.sign, k, self.o.frames, self.pivot)
        try:
            return view.render_image(self.o.width, self.o.height)
        finally:
            view.camera = saved

    def _step(self) -> None:
        from msr_widgets import qimage_to_rgb
        if self._ended:
            return
        if self.cancel:
            self._done(cancelled=True)
            return
        try:
            if self.finishing:
                if self.writer.finish() and self.writer.done:
                    self._done()
                else:
                    if self.dialog is not None:
                        self.dialog.update_progress(self.k, {"mp4": "Finishing the video…",
                                                             "png": "Writing the last images…",
                                                             "tif": "Finishing the TIFF…"}[self.o.fmt])
                    QtCore.QTimer.singleShot(15, self._step)
                return
            if self.pending is None:
                if self.view.volume is not self.volume or self.volume is None:
                    self._done(error="The 3D view shows another volume.")
                    return
                img = self._image(self.k)
                self.pending = (qimage_to_rgb(img), img)
            rgb, img = self.pending
            if not self.writer.put(rgb, self.k, timeout=0.0):
                QtCore.QTimer.singleShot(15, self._step)    # the writer's queue is full: try again shortly
                return
        except Exception as exc:
            self._done(error=f"Frame {self.k}: {type(exc).__name__}: {exc}")
            return
        self.pending = None
        self.k += 1
        now = time.perf_counter()
        if self.dialog is not None:
            thumb = img if (now - self.last_thumb > 0.25 or self.k == self.o.frames) else None
            if thumb is not None:
                self.last_thumb = now
            rate = self.k / max(now - self.started, 1e-6)
            self.dialog.update_progress(self.k, f"Frame {self.k} of {self.o.frames}, {rate:.1f} frames/s", thumb)
        if self.k >= self.o.frames:
            self.finishing = True
        QtCore.QTimer.singleShot(0, self._step)

    def _done(self, cancelled: bool = False, error: str = "") -> None:
        if self._ended:
            return
        self._ended = True
        if error or cancelled:
            self.writer.abort()
        else:
            try:
                self.writer.close(timeout=1.0)
            except RuntimeError as exc:
                error = str(exc)
                if not self.writer.done:
                    self.writer.abort()
        if self.dialog is not None:
            self.dialog.hide()
            self.dialog.deleteLater()
            self.dialog = None
        self.error = error
        self.finished.emit(error, cancelled)

    def summary(self, cancelled: bool) -> str:
        o = self.o
        if self.error:
            return f"The 360° video failed: {self.error}" + (" The incomplete video was deleted." if o.fmt == "mp4" else "")
        if cancelled:
            return {"mp4": "The 360° video was cancelled and deleted.",
                    "png": f"Cancelled: {self.writer.count} images were written.",
                    "tif": f"Cancelled: {self.writer.count} frames are in the TIFF."}[o.fmt]
        extra = f", {self.k / o.fps:.1f} s at {o.fps:g} fps" if o.fmt == "mp4" else ""
        return (f"360° video: {self.k} frames of {o.width} × {o.height} px written to {o.path}{extra} "
                f"in {time.perf_counter() - self.started:.1f} s")


def turntable_frames(view, axis: str = "y", sign: int = 1, n: int = DEFAULT_FRAMES, width: int = 320,
                     height: int = 240, which=None) -> list[np.ndarray]:
    """RGB frames of a turn without writing a file (tests): frames *which* (default all) of n."""
    from msr_widgets import qimage_to_rgb
    start = view.camera.copy()
    out = []
    saved = view.camera
    try:
        for k in (range(n) if which is None else which):
            view.camera = frame_camera(start, axis, sign, k, n, turn_pivot(view))
            out.append(qimage_to_rgb(view.render_image(width, height)))
    finally:
        view.camera = saved
    return out
