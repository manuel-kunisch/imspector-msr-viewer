# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Orthogonal views (msr_ortho): the slices against numpy (binning, running means, projections over the depth axis
left out, clamping, cancel, only the needed rows read), the loader thread, and the panes offscreen (visibility,
image size and scale, crosshairs, clicks, following the main view's zoom and scroll, re-rendering without reading,
the newest request winning, pane sizes kept in an ini file).  No window is shown on screen and no user setting is
written (run with QT_QPA_PLATFORM=offscreen; every top-level also gets WA_DontShowOnScreen)."""
import math
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402

import msr_ortho as mo  # noqa: E402
import msr_process as mp  # noqa: E402
from msr_widgets import COLOR_TABLES, ImageView, numpy_to_qimage  # noqa: E402

_APP = None


def setUpModule():
    global _APP
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _wait(pred, timeout: float = 10.0) -> bool:
    """Process events until pred() is true or *timeout* seconds have passed."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QtWidgets.QApplication.processEvents()
        if pred():
            return True
        time.sleep(0.003)
    QtWidgets.QApplication.processEvents()
    return bool(pred())


def _ref_bin(block: np.ndarray, f: int, mode: str) -> np.ndarray:
    """(..., h, w) binned by f x f with a reshape (partial bins at the bottom / right dropped), in float64."""
    h, w = block.shape[-2:]
    hh, ww = h // f * f, w // f * f
    b = block[..., :hh, :ww].astype(np.float64)
    b = b.reshape(b.shape[:-2] + (hh // f, f, ww // f, f))
    return {"mean": b.mean(axis=(-3, -1)), "sum": b.sum(axis=(-3, -1)), "max": b.max(axis=(-3, -1))}[mode]


class Spy:
    """An array that records the index of every read (and can be slow), to check what ortho_slices reads."""

    def __init__(self, base: np.ndarray, delay: float = 0.0):
        self.base, self.delay = base, delay
        self.shape, self.dtype = base.shape, base.dtype
        self.ndim = base.ndim
        self.keys: list = []
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def __getitem__(self, key):
        with self._lock:
            self.keys.append(key)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                time.sleep(self.delay)
            return np.asarray(self.base[key])
        finally:
            with self._lock:
                self.active -= 1


def _stack(shape=(4, 6, 11, 13), seed=1, dtype=np.uint16) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 60000, shape).astype(dtype)


# -----------------------------------------------------------------------------
# numpy
# -----------------------------------------------------------------------------

class TestDepthAxis(unittest.TestCase):
    def test_cases(self):
        cases = [("TZ", (5, 10), 1), ("TZ", (5, 1), 0), ("TZ", (1, 1), None), ("ZT", (3, 4), 0),
                 ("Z", (1,), None), ("Z", (2,), 0), ("T", (8,), 0), ("", (), None), ("CZ", (2, 1), None),
                 ("QT", (4, 1), None), ("QT", (4, 2), 1), ("Q", (9,), None), ("CTZ", (2, 9, 1), 1), ("TCZ", (1, 3, 40), 2)]
        for axes, shape, want in cases:
            self.assertEqual(mo.depth_axis(axes, shape), want, (axes, shape))

    def test_aspect(self):
        self.assertAlmostEqual(mo.slice_aspect(2.0, 0.5), 4.0)
        self.assertAlmostEqual(mo.slice_aspect(-1.5, 0.5), 3.0)       # an upward scan
        for step, px in ((None, 0.5), (1.0, None), (1.0, 0.0), (0.0, 1.0), (float("nan"), 1.0)):
            self.assertIsNone(mo.slice_aspect(step, px))


class TestSlices(unittest.TestCase):
    """ortho_slices of a (T, Z, Y, X) uint16 stack with odd Y and X."""

    def setUp(self):
        self.arr = _stack()          # T 4, Z 6, Y 11, X 13
        self.T, self.Z, self.H, self.W = self.arr.shape

    def test_plain(self):
        a = self.arr
        xz, yz = mo.ortho_slices(a, (2, 3), 1, 5.7, 4.2, mp.FrameSpec())
        self.assertEqual(xz.shape, (self.Z, self.W))
        self.assertEqual(yz.shape, (self.H, self.Z))
        self.assertEqual(xz.dtype, np.uint16)
        np.testing.assert_array_equal(xz, a[2, :, 4, :])
        np.testing.assert_array_equal(yz, a[2, :, :, 5].T)
        for t in range(self.T):      # idx[axis] is ignored
            xz2, _ = mo.ortho_slices(a, (t, 99), 1, 5, 4, mp.FrameSpec())
            np.testing.assert_array_equal(xz2, a[t, :, 4, :])

    def test_kymograph(self):
        a = _stack((9, 11, 13), seed=2)
        xt, yt = mo.ortho_slices(a, (0,), 0, 12.9, 0.0, mp.FrameSpec())
        np.testing.assert_array_equal(xt, a[:, 0, :])
        np.testing.assert_array_equal(yt, a[:, :, 12].T)

    def test_binning(self):
        a, t, x, y = self.arr, 1, 7.9, 6.1
        for f in (2, 3):
            for mode in ("mean", "sum", "max"):
                spec = mp.FrameSpec((), f, mode)
                xz, yz = mo.ortho_slices(a, (t, 0), 1, x, y, spec)
                by, bx = int(y) // f, int(x) // f
                self.assertEqual(xz.shape, (self.Z, self.W // f), (f, mode))
                self.assertEqual(yz.shape, (self.H // f, self.Z), (f, mode))
                self.assertEqual(xz.dtype, mp.bin_dtype(np.uint16, mode))
                ref_xz = _ref_bin(a[t, :, by * f:by * f + f, :], f, mode)[:, 0, :]
                ref_yz = _ref_bin(a[t, :, :, bx * f:bx * f + f], f, mode)[:, :, 0].T
                if mode == "mean":
                    np.testing.assert_allclose(xz, ref_xz, rtol=1e-6)
                    np.testing.assert_allclose(yz, ref_yz, rtol=1e-6)
                else:
                    np.testing.assert_array_equal(xz, ref_xz)
                    np.testing.assert_array_equal(yz, ref_yz)
                for k in range(self.Z):          # the same bins as the 2D frame
                    frame = mp.make_frame(a, (t, k), spec)
                    np.testing.assert_array_equal(xz[k], frame[by])
                    np.testing.assert_array_equal(yz[:, k], frame[:, bx])

    def test_running_mean_over_t(self):
        a, x, y = self.arr, 3, 8
        spec = mp.FrameSpec((mp.Projection(0, "mean", 3),))
        for t in (0, 2, 3):
            lo, hi = mp.window_bounds(t, self.T, 3)
            xz, yz = mo.ortho_slices(a, (t, 0), 1, x, y, spec)
            self.assertEqual(xz.dtype, np.float32)
            np.testing.assert_allclose(xz, a[lo:hi, :, y, :].astype(np.float64).mean(0), rtol=1e-6)
            np.testing.assert_allclose(yz, a[lo:hi, :, :, x].astype(np.float64).mean(0).T, rtol=1e-6)
        # and binned: the running mean of the bins
        spec2 = mp.FrameSpec((mp.Projection(0, "mean", 3),), 2, "sum")
        xz, yz = mo.ortho_slices(a, (2, 0), 1, x, y, spec2)
        lo, hi = mp.window_bounds(2, self.T, 3)
        ref = _ref_bin(a[lo:hi, :, 8:10, :], 2, "sum").mean(0)[:, 0, :]
        np.testing.assert_allclose(xz, ref, rtol=1e-6)

    def test_projection_over_depth_ignored(self):
        a, x, y = self.arr, 4, 5
        plain = mo.ortho_slices(a, (1, 0), 1, x, y, mp.FrameSpec())
        for projs in ((mp.Projection(1, "max", 0),), (mp.Projection(1, "sum", 3),)):
            got = mo.ortho_slices(a, (1, 0), 1, x, y, mp.FrameSpec(projs))
            np.testing.assert_array_equal(got[0], plain[0])
            np.testing.assert_array_equal(got[1], plain[1])
        both = mp.FrameSpec((mp.Projection(1, "max", 3), mp.Projection(0, "mean", 3)))
        only_t = mp.FrameSpec((mp.Projection(0, "mean", 3),))
        for g, r in zip(mo.ortho_slices(a, (1, 0), 1, x, y, both), mo.ortho_slices(a, (1, 0), 1, x, y, only_t)):
            np.testing.assert_array_equal(g, r)
        # along T the Z projection stays: a kymograph of maximum projections
        xt, yt = mo.ortho_slices(a, (0, 0), 0, x, y, mp.FrameSpec((mp.Projection(1, "max", 0),)))
        np.testing.assert_array_equal(xt, a[:, :, y, :].max(1))
        np.testing.assert_array_equal(yt, a[:, :, :, x].max(1).T)

    def test_clamping(self):
        a, spec = self.arr, mp.FrameSpec()
        xz, yz = mo.ortho_slices(a, (0, 0), 1, -5.0, 1e9, spec)
        np.testing.assert_array_equal(yz, a[0, :, :, 0].T)
        np.testing.assert_array_equal(xz, a[0, :, self.H - 1, :])
        xz, yz = mo.ortho_slices(a, (0, 0), 1, 1000.0, -3.0, spec)
        np.testing.assert_array_equal(yz, a[0, :, :, self.W - 1].T)
        np.testing.assert_array_equal(xz, a[0, :, 0, :])
        xz, yz = mo.ortho_slices(a, (0, 0), 1, float("nan"), float("nan"), spec)
        np.testing.assert_array_equal(yz, a[0, :, :, 0].T)
        np.testing.assert_array_equal(xz, a[0, :, 0, :])
        # bin 2 on 11 x 13: the last whole bin (rows 8-9, columns 10-11), not the dropped partial one
        xz, yz = mo.ortho_slices(a, (0, 0), 1, 12.5, 10.0, mp.FrameSpec((), 2, "max"))
        np.testing.assert_array_equal(xz, _ref_bin(a[0, :, 8:10, :], 2, "max")[:, 0, :])
        np.testing.assert_array_equal(yz, _ref_bin(a[0, :, :, 10:12], 2, "max")[:, :, 0].T)
        self.assertEqual((mo.bin_index(10, 11, 2), mo.bin_index(12.5, 13, 2), mo.bin_index(-1, 13, 2)), (4, 5, 0))

    def test_progress_and_cancel(self):
        calls = []
        mo.ortho_slices(self.arr, (0, 0), 1, 1, 1, mp.FrameSpec(), progress=lambda d, t: calls.append((d, t)))
        self.assertEqual(calls[-1], (2 * self.Z, 2 * self.Z))
        self.assertEqual(len(calls), 2 * self.Z)
        with self.assertRaises(InterruptedError):
            mo.ortho_slices(self.arr, (0, 0), 1, 1, 1, mp.FrameSpec(), cancel=lambda: True)
        spy = Spy(self.arr)

        def cancel():                    # asked before every read: True once three reads are done
            return len(spy.keys) >= 3

        with self.assertRaises(InterruptedError):
            mo.ortho_slices(spy, (0, 0), 1, 1, 1, mp.FrameSpec(), cancel=cancel)
        self.assertEqual(len(spy.keys), 3)   # stopped before the fourth read

    def test_reads_only_needed_rows(self):
        f, x, y = 2, 9.0, 5.0
        by, bx = int(y) // f, int(x) // f
        spy = Spy(self.arr)
        mo.ortho_slices(spy, (3, 0), 1, x, y, mp.FrameSpec((), f, "mean"))
        self.assertEqual(len(spy.keys), 2 * self.Z)
        rows = [k for k in spy.keys if k[2] == slice(by * f, by * f + f)]
        cols = [k for k in spy.keys if k[3] == slice(bx * f, bx * f + f)]
        self.assertEqual(len(rows), self.Z)
        self.assertEqual(len(cols), self.Z)
        for k in rows:
            self.assertEqual(k[3], slice(0, self.W))
        for k in cols:
            self.assertEqual(k[2], slice(0, self.H))
        self.assertEqual(sorted(k[1] for k in rows), list(range(self.Z)))
        self.assertTrue(all(k[0] == 3 for k in spy.keys))
        spy.keys.clear()
        xz, yz = mo.ortho_slices(spy, (3, 0), 1, x, y, mp.FrameSpec(), want=(False, True))
        self.assertIsNone(xz)
        self.assertEqual(len(spy.keys), self.Z)
        np.testing.assert_array_equal(yz, self.arr[3, :, :, 9].T)

    def test_memmap(self):
        tmp = tempfile.mkdtemp(prefix="msr_ortho_test_")
        try:
            path = os.path.join(tmp, "stack.raw")
            mm = np.memmap(path, dtype=np.uint16, mode="w+", shape=self.arr.shape)
            mm[:] = self.arr
            mm.flush()
            del mm
            ro = np.memmap(path, dtype=np.uint16, mode="r", shape=self.arr.shape)
            xz, yz = mo.ortho_slices(ro, (1, 0), 1, 6, 7, mp.FrameSpec((), 2, "sum"))
            ref = mo.ortho_slices(self.arr, (1, 0), 1, 6, 7, mp.FrameSpec((), 2, "sum"))
            np.testing.assert_array_equal(xz, ref[0])
            np.testing.assert_array_equal(yz, ref[1])
            del ro, xz, yz
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bad_axis(self):
        with self.assertRaises(ValueError):
            mo.ortho_slices(self.arr, (0, 0), 2, 1, 1, mp.FrameSpec())


# -----------------------------------------------------------------------------
# Qt
# -----------------------------------------------------------------------------

class TestLoader(unittest.TestCase):
    def _run(self, loader):
        got = {}
        loader.done.connect(lambda r: got.setdefault("done", r))
        loader.failed.connect(lambda m: got.setdefault("failed", m))
        progress = []
        loader.progress.connect(lambda d, t: progress.append((d, t)))
        return got, progress

    def test_results_in_order(self):
        a = _stack((3, 5, 20, 30), seed=4)
        b = (_stack((3, 5, 20, 30), seed=5).astype(np.float32) * 0.5)
        spec = mp.FrameSpec((mp.Projection(0, "mean", 2),), 2, "mean")
        jobs = [(a, (1, 0), 1, 11.0, 7.0, spec), (b, (1, 0), 1, 11.0, 7.0, mp.FrameSpec())]
        loader = mo.OrthoLoader(jobs)
        got, progress = self._run(loader)
        loader.start()
        self.assertTrue(_wait(lambda: "done" in got or "failed" in got))
        self.assertTrue(loader.wait(5000))
        self.assertNotIn("failed", got)
        self.assertEqual(len(got["done"]), 2)
        for (xz, yz), job in zip(got["done"], jobs):
            rx, ry = mo.ortho_slices(*job)
            np.testing.assert_array_equal(xz, rx)
            np.testing.assert_array_equal(yz, ry)
        _wait(lambda: progress and progress[-1][0] == progress[-1][1], 2.0)
        self.assertEqual(progress[-1], (20, 20))

    def test_cancel(self):
        spy = Spy(_stack((60, 16, 16), seed=6), delay=0.01)
        loader = mo.OrthoLoader([(spy, (0,), 0, 3, 3, mp.FrameSpec())])
        got, _ = self._run(loader)
        loader.start()
        self.assertTrue(_wait(lambda: len(spy.keys) >= 2, 5.0))
        loader.cancel()
        self.assertTrue(_wait(lambda: "done" in got, 5.0))
        self.assertTrue(loader.wait(5000))
        self.assertIsNone(got["done"])
        self.assertLess(len(spy.keys), 120)

    def test_failed(self):
        loader = mo.OrthoLoader([(_stack((2, 4, 4)), (0,), 3, 1, 1, mp.FrameSpec())])
        got, _ = self._run(loader)
        loader.start()
        self.assertTrue(_wait(lambda: "failed" in got or "done" in got))
        loader.wait(5000)
        self.assertTrue(got.get("failed", "").startswith("ValueError"))


class _Renderer:
    """Records what it renders; grey, 0 .. 65535."""

    def __init__(self):
        self.calls: list = []

    def __call__(self, frames):
        self.calls.append([np.array(f) for f in frames])
        f = np.asarray(frames[0], dtype=np.float64)
        return numpy_to_qimage(np.clip(f / 257.0, 0, 255).astype(np.uint8), COLOR_TABLES["Gray"])


class TestViews(unittest.TestCase):
    """OrthoViews offscreen."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="msr_ortho_test_")
        self.widgets: list = []

    def tearDown(self):
        for w in self.widgets:
            if isinstance(w, mo.OrthoViews):
                w.shutdown()
            w.close()
            w.deleteLater()
        QtWidgets.QApplication.processEvents()
        _wait(lambda: not mo._LIVE, 3.0)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _views(self, main=None, size=(900, 700)):
        main = main if main is not None else QtWidgets.QLabel("main")
        ov = mo.OrthoViews(main)
        ov.setAttribute(Qt.WA_DontShowOnScreen, True)
        ov.resize(*size)
        ov.show()
        self.widgets.append(ov)
        QtWidgets.QApplication.processEvents()
        return ov, main

    @staticmethod
    def _idle(ov) -> bool:
        return _wait(lambda: ov._loader is None and ov._pending is None)

    def _shown(self, ov, jobs, aspect=2.5, f=1, pos=None, labels=None):
        x, y = jobs[0][3], jobs[0][4]
        ov.request(jobs, aspect, f, pos or (x, y, 3), labels or {"axis": "Z", "unit": "µm", "step": 0.5})
        self.assertTrue(self._idle(ov))
        QtWidgets.QApplication.processEvents()

    def test_active_toggles_panes(self):
        ov, main = self._views()
        for w in (ov.xz_view, ov.yz_view, ov.corner):
            self.assertTrue(w.isHidden())
        self.assertIsInstance(ov.xz_view, ImageView)
        self.assertFalse(ov.xz_view.show_scalebar)
        self.assertEqual(main.width(), ov.width())
        ov.set_active(True)
        QtWidgets.QApplication.processEvents()
        for w in (ov.xz_view, ov.yz_view, ov.corner):
            self.assertTrue(w.isVisible())
        self.assertAlmostEqual(ov.yz_view.width() / ov.width(), mo.DEFAULT_SIDE, delta=0.03)
        self.assertAlmostEqual(ov.xz_view.height() / ov.height(), mo.DEFAULT_SIDE, delta=0.03)
        self.assertEqual(ov.xz_view.width(), main.width())       # XZ as wide as the image, YZ as the corner
        self.assertEqual(ov.yz_view.width(), ov.corner.width())
        ov.set_active(False)
        QtWidgets.QApplication.processEvents()
        for w in (ov.xz_view, ov.yz_view, ov.corner):
            self.assertTrue(w.isHidden())
        self.assertEqual(main.width(), ov.width())
        self.assertEqual(main.height(), ov.height())

    def test_request_renders_both_panes(self):
        ov, _ = self._views()
        r = _Renderer()
        ov.set_renderer(r)
        ov.set_active(True)
        loading = []
        ov.loading.connect(loading.append)
        a = _stack((3, 7, 40, 50), seed=7)
        self._shown(ov, [(a, (1, 0), 1, 20.0, 10.0, mp.FrameSpec())], aspect=2.5, f=1, pos=(20.0, 10.0, 3))
        self.assertEqual(loading, [True, False])
        self.assertEqual(len(r.calls), 2)
        np.testing.assert_array_equal(r.calls[0][0], a[1, :, 10, :])
        np.testing.assert_array_equal(r.calls[1][0], a[1, :, :, 20].T)
        xz, yz = ov.xz_view, ov.yz_view
        self.assertEqual(xz._item.pixmap().size(), QtCore.QSize(50, 7))
        self.assertEqual(yz._item.pixmap().size(), QtCore.QSize(7, 40))
        self.assertEqual(xz.scene().sceneRect(), QtCore.QRectF(0, 0, 50, 17.5))
        self.assertEqual(yz.scene().sceneRect(), QtCore.QRectF(0, 0, 17.5, 40))
        self.assertEqual(xz.image_scale(), (1.0, 2.5))
        self.assertEqual(yz.image_scale(), (2.5, 1.0))
        self.assertEqual(xz.crosshair, (20.0, 3.5 * 2.5))
        self.assertEqual(yz.crosshair, (3.5 * 2.5, 10.0))
        self.assertIn("x 20 · y 10 · z 4 / 7", ov.corner.text())
        self.assertIn("z = 1.5 µm", ov.corner.text())
        self.assertIn("1 px thick", ov.corner.text())
        self.assertEqual(ov.values_at(33.2, float("nan"), 5), [a[1, 5, 10, 33]])
        self.assertEqual(ov.values_at(float("nan"), 39.0, 6), [a[1, 6, 39, 20]])
        # binned 2 x 2 (odd height): half the pixels, shown twice as large over the stack's whole size
        b = _stack((3, 7, 41, 50), seed=8)
        spec = mp.FrameSpec((), 2, "sum")
        self._shown(ov, [(b, (0, 0), 1, 21.0, 40.0, spec)], aspect=2.5, f=2, pos=(21.0, 40.0, 0))
        self.assertEqual(xz._item.pixmap().size(), QtCore.QSize(25, 7))
        self.assertEqual(yz._item.pixmap().size(), QtCore.QSize(7, 20))
        self.assertEqual(xz.scene().sceneRect(), QtCore.QRectF(0, 0, 50, 17.5))
        self.assertEqual(yz.scene().sceneRect(), QtCore.QRectF(0, 0, 17.5, 41))
        self.assertEqual(xz.image_scale(), (2.0, 2.5))
        self.assertEqual(yz.image_scale(), (2.5, 2.0))
        self.assertIn("rows 38–39 · columns 20–21 (bin 2 × 2)", ov.corner.text())
        np.testing.assert_array_equal(r.calls[-2][0], _ref_bin(b[0, :, 38:40, :], 2, "sum")[:, 0, :])
        # the depth: true geometry when it fits (scale along it = scale along x), else squeezed into the pane
        sx, sy = xz.transform().m11(), xz.transform().m22()
        self.assertAlmostEqual(sy, min(sx, xz.viewport().height() / 17.5), places=6)
        # no aspect (a timelapse): the depth fills the pane
        self._shown(ov, [(b, (0, 0), 0, 21.0, 40.0, spec)], aspect=None, f=2, pos=(21.0, 40.0, 1),
                    labels={"axis": "T"})
        self.assertEqual(xz.scene().sceneRect(), QtCore.QRectF(0, 0, 50, 3))
        self.assertAlmostEqual(xz.transform().m22() * 3, xz.viewport().height(), places=3)
        self.assertAlmostEqual(yz.transform().m11() * 3, yz.viewport().width(), places=3)
        self.assertIn("t 2 / 3", ov.corner.text())
        self.assertTrue(ov.xz_view.toolTip().startswith("XT"))

    def test_default_renderer_and_composite(self):
        ov, _ = self._views()
        ov.set_active(True)
        a, b = _stack((5, 30, 40), seed=9), _stack((5, 30, 40), seed=10).astype(np.float32)
        self._shown(ov, [(a, (0,), 0, 3.0, 4.0, mp.FrameSpec()), (b, (0,), 0, 3.0, 4.0, mp.FrameSpec())],
                    aspect=None, pos=(3.0, 4.0, 0))
        self.assertEqual(ov.xz_view._item.pixmap().size(), QtCore.QSize(40, 5))
        self.assertEqual(ov.yz_view._item.pixmap().size(), QtCore.QSize(5, 30))
        self.assertEqual(len(ov.values_at(5.0, float("nan"), 2)), 2)

    def test_set_position_moves_crosshairs_only(self):
        ov, _ = self._views()
        ov.set_active(True)
        a = _stack((7, 40, 50), seed=11)
        self._shown(ov, [(a, (0,), 0, 20.0, 10.0, mp.FrameSpec())], aspect=2.0, pos=(20.0, 10.0, 3))
        loads = ov.started_loads
        ov.set_position(5.5, 30.25, 6)
        self.assertEqual(ov.xz_view.crosshair, (5.5, 13.0))
        self.assertEqual(ov.yz_view.crosshair, (13.0, 30.25))
        self.assertIn("x 5 · y 30 · z 7 / 7", ov.corner.text())
        QtWidgets.QApplication.processEvents()
        self.assertEqual(ov.started_loads, loads)
        self.assertIsNone(ov._loader)

    def _click(self, view, scene_pt):
        p = QtCore.QPointF(view.mapFromScene(scene_pt))
        for kind, buttons in ((QtCore.QEvent.MouseButtonPress, Qt.LeftButton),
                              (QtCore.QEvent.MouseButtonRelease, Qt.NoButton)):
            ev = QtGui.QMouseEvent(kind, p, Qt.LeftButton, buttons, Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(view.viewport(), ev)

    def test_picked_and_hovered(self):
        ov, _ = self._views()
        ov.set_active(True)
        a = _stack((7, 40, 50), seed=12)
        self._shown(ov, [(a, (0,), 0, 20.0, 10.0, mp.FrameSpec())], aspect=2.0, pos=(20.0, 10.0, 3))
        picked, hovered = [], []
        ov.picked.connect(lambda x, y, k: picked.append((x, y, k)))
        ov.hovered.connect(lambda x, y, k: hovered.append((x, y, k)))
        self._click(ov.xz_view, QtCore.QPointF(12.3, 4.5 * 2.0))
        self.assertEqual(len(picked), 1)
        x, y, k = picked[0]
        self.assertAlmostEqual(x, 12.3, delta=0.5)
        self.assertTrue(math.isnan(y))
        self.assertEqual(k, 4)
        self._click(ov.yz_view, QtCore.QPointF(1.5 * 2.0, 33.7))
        x, y, k = picked[1]
        self.assertTrue(math.isnan(x))
        self.assertAlmostEqual(y, 33.7, delta=0.5)
        self.assertEqual(k, 1)
        # a drag in XZ reports every position (scrubbing)
        v = ov.xz_view
        p0 = QtCore.QPointF(v.mapFromScene(QtCore.QPointF(5.0, 1.0)))
        p1 = QtCore.QPointF(v.mapFromScene(QtCore.QPointF(30.0, 13.0)))
        for kind, pos, button, buttons in ((QtCore.QEvent.MouseButtonPress, p0, Qt.LeftButton, Qt.LeftButton),
                                           (QtCore.QEvent.MouseMove, p1, Qt.NoButton, Qt.LeftButton),
                                           (QtCore.QEvent.MouseButtonRelease, p1, Qt.LeftButton, Qt.NoButton)):
            QtWidgets.QApplication.sendEvent(v.viewport(), QtGui.QMouseEvent(kind, pos, button, buttons,
                                                                             Qt.NoModifier))
        self.assertEqual(len(picked), 3)       # the drag (no click on release after a drag)
        self.assertAlmostEqual(picked[2][0], 30.0, delta=0.5)
        self.assertEqual(picked[2][2], 6)
        # hovering
        hovered.clear()
        pos = QtCore.QPointF(v.mapFromScene(QtCore.QPointF(40.2, 2.5 * 2.0)))
        QtWidgets.QApplication.sendEvent(v.viewport(), QtGui.QMouseEvent(QtCore.QEvent.MouseMove, pos, Qt.NoButton,
                                                                         Qt.NoButton, Qt.NoModifier))
        self.assertTrue(hovered)
        hx, hy, hk = hovered[-1]
        self.assertAlmostEqual(hx, 40.2, delta=0.5)
        self.assertTrue(math.isnan(hy))
        self.assertEqual(hk, 2)

    @staticmethod
    def _gx(view, x: float) -> int:
        return view.viewport().mapToGlobal(view.mapFromScene(QtCore.QPointF(x, 0.0))).x()

    @staticmethod
    def _gy(view, y: float) -> int:
        return view.viewport().mapToGlobal(view.mapFromScene(QtCore.QPointF(0.0, y))).y()

    def _assert_aligned(self, main, ov):
        xz, yz = ov.xz_view, ov.yz_view
        self.assertAlmostEqual(xz.transform().m11(), main.transform().m11(), places=9)
        self.assertAlmostEqual(yz.transform().m22(), main.transform().m22(), places=9)
        tl = main.mapToScene(QtCore.QPoint(0, 0))
        br = main.mapToScene(QtCore.QPoint(main.viewport().width() - 1, main.viewport().height() - 1))
        for t in np.linspace(0.05, 0.95, 7):
            x = tl.x() + t * (br.x() - tl.x())
            y = tl.y() + t * (br.y() - tl.y())
            self.assertLessEqual(abs(self._gx(main, x) - self._gx(xz, x)), 1, (x, main.transform().m11()))
            self.assertLessEqual(abs(self._gy(main, y) - self._gy(yz, y)), 1, (y, main.transform().m22()))

    def test_follow_zoom_and_scroll(self):
        main = ImageView()
        img = numpy_to_qimage((np.arange(300 * 400) % 251).astype(np.uint8).reshape(300, 400), COLOR_TABLES["Gray"])
        main.set_pixmap(QtGui.QPixmap.fromImage(img), True)
        stack = QtWidgets.QStackedWidget()
        stack.addWidget(main)
        ov, _ = self._views(stack, size=(1000, 800))
        ov.set_active(True)
        ov.follow(main)
        a = _stack((5, 300, 400), seed=13)
        self._shown(ov, [(a, (0,), 0, 200.0, 150.0, mp.FrameSpec())], aspect=3.0, pos=(200.0, 150.0, 2))
        _wait(lambda: False, 0.05)
        self._assert_aligned(main, ov)            # fit mode: the image centred, the panes with it
        main.zoom_1to1()
        self._assert_aligned(main, ov)
        for _ in range(4):                        # zoom in with the wheel until it scrolls
            ev = QtGui.QWheelEvent(QtCore.QPointF(50, 60), QtCore.QPointF(50, 60), QtCore.QPoint(0, 0),
                                   QtCore.QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QtWidgets.QApplication.sendEvent(main.viewport(), ev)
        self.assertGreater(main.horizontalScrollBar().maximum(), 0)
        self._assert_aligned(main, ov)
        main.horizontalScrollBar().setValue(main.horizontalScrollBar().maximum() // 3)
        main.verticalScrollBar().setValue(main.verticalScrollBar().maximum() // 2)
        self._assert_aligned(main, ov)
        # the wheel over a slice zooms the main view, and the panes follow
        z = main.transform().m11()
        ev = QtGui.QWheelEvent(QtCore.QPointF(10, 10), QtCore.QPointF(10, 10), QtCore.QPoint(0, 0),
                               QtCore.QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        QtWidgets.QApplication.sendEvent(ov.xz_view.viewport(), ev)
        self.assertAlmostEqual(main.transform().m11(), z / 1.25, places=6)
        self._assert_aligned(main, ov)
        # resizing the panes and the window keeps them aligned
        ov._top.setSizes([600, 400])
        ov._bottom.setSizes([600, 400])
        ov.resize(1100, 760)
        _wait(lambda: False, 0.05)
        self._assert_aligned(main, ov)
        main.fit()
        _wait(lambda: False, 0.05)
        self._assert_aligned(main, ov)
        # the depth of the XZ pane: true geometry (3 scene units per plane at the main zoom) when it fits
        s = main.transform().m11()
        self.assertAlmostEqual(ov.xz_view.transform().m22(), min(s, ov.xz_view.viewport().height() / 15.0), places=6)
        ov.follow(None)
        self.assertAlmostEqual(ov.xz_view.transform().m11() * 400, ov.xz_view.viewport().width(), places=3)

    def test_rerender_without_reading(self):
        ov, _ = self._views()
        r = _Renderer()
        ov.set_renderer(r)
        ov.set_active(True)
        a = _stack((6, 30, 40), seed=14)
        self._shown(ov, [(a, (0,), 0, 9.0, 9.0, mp.FrameSpec())], aspect=1.0, pos=(9.0, 9.0, 0))
        calls, loads = len(r.calls), ov.started_loads
        ov.rerender()
        self.assertEqual(len(r.calls), calls + 2)
        self.assertEqual(ov.started_loads, loads)
        self.assertIsNone(ov._loader)
        # the same request again reads nothing either; a new aspect only shows the slices anew
        ov.request([(a, (0,), 0, 9.4, 9.6, mp.FrameSpec())], 2.0, 1, (9.4, 9.6, 1))
        QtWidgets.QApplication.processEvents()
        self.assertEqual(ov.started_loads, loads)
        self.assertEqual(ov.xz_view.scene().sceneRect(), QtCore.QRectF(0, 0, 40, 12))

    def test_moving_y_keeps_yz(self):
        ov, _ = self._views()
        ov.set_active(True)
        spy = Spy(_stack((8, 30, 40), seed=15))
        self._shown(ov, [(spy, (0,), 0, 9.0, 9.0, mp.FrameSpec())], aspect=1.0, pos=(9.0, 9.0, 0))
        old_yz = ov._slices[0][1]
        spy.keys.clear()
        self._shown(ov, [(spy, (0,), 0, 9.0, 21.0, mp.FrameSpec())], aspect=1.0, pos=(9.0, 21.0, 0))
        self.assertEqual(len(spy.keys), 8)                         # the XZ rows only
        self.assertTrue(all(k[1] == slice(21, 22) for k in spy.keys))
        self.assertIs(ov._slices[0][1], old_yz)
        np.testing.assert_array_equal(ov._slices[0][0], spy.base[:, 21, :])

    def test_newest_request_wins(self):
        ov, _ = self._views()
        r = _Renderer()
        ov.set_renderer(r)
        ov.set_active(True)
        spy = Spy(_stack((20, 30, 40), seed=16), delay=0.002)

        def ask(i):
            ov.request([(spy, (0,), 0, float(i), float(i), mp.FrameSpec())], 1.0, 1, (float(i), float(i), 0))

        # a burst (no events in between): the first request loads, only the newest of the rest follows
        for i in range(15):
            ask(i)
        self.assertTrue(self._idle(ov))
        QtWidgets.QApplication.processEvents()
        self.assertEqual(ov.started_loads, 2)
        np.testing.assert_array_equal(ov._slices[0][0], spy.base[:, 14, :])
        np.testing.assert_array_equal(ov._slices[0][1], spy.base[:, :, 14].T)
        # scrubbing (events in between): one load at a time, the last position shown in the end
        for i in range(20, 5, -1):
            ask(i)
            _wait(lambda: False, 0.01)
        self.assertTrue(self._idle(ov))
        QtWidgets.QApplication.processEvents()
        self.assertEqual(spy.max_active, 1)                        # never two loads at once
        np.testing.assert_array_equal(ov._slices[0][0], spy.base[:, 6, :])
        np.testing.assert_array_equal(ov._slices[0][1], spy.base[:, :, 6].T)
        np.testing.assert_array_equal(r.calls[-1][0], spy.base[:, :, 6].T)
        self.assertEqual(ov.xz_view.crosshair, (6.0, 0.5))
        self.assertLessEqual(len(mo._LIVE), 2)

    def test_inactive_request_waits(self):
        ov, _ = self._views()
        a = _stack((4, 20, 20), seed=17)
        ov.request([(a, (0,), 0, 3.0, 3.0, mp.FrameSpec())], 1.0, 1, (3.0, 3.0, 0))
        QtWidgets.QApplication.processEvents()
        self.assertEqual(ov.started_loads, 0)
        ov.set_active(True)
        self.assertTrue(self._idle(ov))
        self.assertEqual(ov.started_loads, 1)
        self.assertTrue(ov.xz_view.has_image())
        ov.clear()
        self.assertFalse(ov.xz_view.has_image())

    def test_sizes_kept_in_settings(self):
        ini = os.path.join(self.tmp, "t.ini")
        settings = QtCore.QSettings(ini, QtCore.QSettings.IniFormat)
        ov, _ = self._views()
        ov.set_settings(settings)
        ov.set_active(True)
        QtWidgets.QApplication.processEvents()
        total = sum(ov._top.sizes())
        ov._top.moveSplitter(int(total * 0.6), 1)                 # as a drag of the handle
        ov._split.moveSplitter(int(sum(ov._split.sizes()) * 0.65), 1)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(ov._bottom.sizes(), ov._top.sizes())
        fr = mo._parse_fractions(settings.value(mo.SIZES_KEY))
        self.assertIsNotNone(fr)
        self.assertAlmostEqual(fr[0], ov._top.sizes()[1] / sum(ov._top.sizes()), places=3)
        self.assertAlmostEqual(fr[0], 0.4, delta=0.03)
        self.assertAlmostEqual(fr[1], 0.35, delta=0.03)
        settings.sync()
        ov2, _ = self._views()
        ov2.set_settings(QtCore.QSettings(ini, QtCore.QSettings.IniFormat))
        ov2.set_active(True)
        QtWidgets.QApplication.processEvents()
        self.assertAlmostEqual(ov2.yz_view.width() / ov2.width(), fr[0], delta=0.03)
        self.assertEqual(mo._parse_fractions("bad"), None)
        self.assertEqual(mo._parse_fractions(["0.3", "0.2"]), (0.3, 0.2))
        self.assertEqual(mo._parse_fractions("0.99,0.2"), None)


if __name__ == "__main__":
    unittest.main()
