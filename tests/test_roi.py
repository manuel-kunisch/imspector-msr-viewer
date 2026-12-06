# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""The measure rectangle (msr_roi): its pixels (region_mask) against CropRect and crop_plane, its statistics against
numpy, their text, the mean along T / Z with projections, binning and cancelling, and the trace window offscreen
(its worker, ΔF/F0, CSV, current plane, clicks, closing)."""
import csv
import importlib.util
import io
import math
import os
import tempfile
import time
import unittest

import numpy as np
from PyQt5 import QtCore, QtWidgets

import msr_roi as roi
from msr_process import FrameSpec, Projection
from msr_widgets import CropRect, crop_plane

HAVE_PG = importlib.util.find_spec("pyqtgraph") is not None
_app = None


def setUpModule():
    global _app
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _full_mask(rect, h, w):
    """region_mask as a boolean image."""
    rows, cols, mask = roi.region_mask(rect, h, w)
    full = np.zeros((h, w), bool)
    full[rows, cols] = True if mask is None else mask
    return full


def _contains_image(rect, h, w):
    """The pixels whose centres CropRect.contains, by brute force."""
    return np.array([[rect.contains(c + 0.5, r + 0.5) for c in range(w)] for r in range(h)], bool)


class _Slow:
    """An array whose reads take *delay* s (a stack on a slow drive); keeps the indices it was read with."""

    def __init__(self, a, delay=0.0):
        self.a, self.delay = a, delay
        self.shape, self.dtype, self.ndim = a.shape, a.dtype, a.ndim
        self.reads = []

    def __getitem__(self, idx):
        self.reads.append(idx)
        if self.delay:
            time.sleep(self.delay)
        return self.a[idx]


class TestRegionMask(unittest.TestCase):

    def test_whole_frame(self):
        rows, cols, mask = roi.region_mask(None, 30, 40)
        self.assertEqual((rows, cols, mask), (slice(0, 30), slice(0, 40), None))

    def test_untilted_is_crop_plane(self):
        frame = np.arange(50 * 60, dtype=np.uint16).reshape(50, 60)
        for rect in (CropRect(30, 25, 20, 10), CropRect(10.3, 7.7, 13.4, 9.5), CropRect(2, 3, 30, 30),
                     CropRect(58.5, 49.5, 8, 8), CropRect(30, 25, 60, 50), CropRect(30.5, 25.5, 1, 1)):
            rows, cols, mask = roi.region_mask(rect, 50, 60)
            self.assertIsNone(mask)
            self.assertEqual((rows, cols), rect.slices(60, 50), rect)
            np.testing.assert_array_equal(frame[rows, cols], crop_plane(frame, rect))

    def test_quarter_turns_are_untilted(self):
        r0 = CropRect(30, 25, 20, 10)
        self.assertEqual(roi.region_mask(r0.replaced(angle=180), 50, 60)[:2], r0.slices(60, 50))
        r90 = roi.region_mask(r0.replaced(angle=90), 50, 60)
        self.assertIsNone(r90[2])
        self.assertEqual(r90[:2], CropRect(30, 25, 10, 20).slices(60, 50))
        self.assertEqual(roi.region_mask(r0.replaced(angle=-90), 50, 60)[:2], r90[:2])

    def test_tilted_45(self):
        rect = CropRect(100, 100, 60, 40, 45)
        rows, cols, mask = roi.region_mask(rect, 200, 200)
        self.assertIsNotNone(mask)
        self.assertEqual(mask.shape, (rows.stop - rows.start, cols.stop - cols.start))
        self.assertLess(abs(int(mask.sum()) - 60 * 40), 0.02 * 60 * 40)
        np.testing.assert_array_equal(_full_mask(rect, 200, 200), _contains_image(rect, 200, 200))

    def test_tilted_matches_contains(self):
        rng = np.random.default_rng(5)
        for _ in range(60):
            h, w = (int(v) for v in rng.integers(4, 50, 2))
            rect = CropRect(rng.uniform(-8, w + 8), rng.uniform(-8, h + 8), rng.uniform(0.5, 40),
                            rng.uniform(0.5, 40), rng.uniform(-179, 179))
            np.testing.assert_array_equal(_full_mask(rect, h, w), _contains_image(rect, h, w), str(rect))

    def test_tilted_inside_clipped_box_is_whole(self):
        rows, cols, mask = roi.region_mask(CropRect(10, 10, 100, 100, 30), 20, 20)
        self.assertEqual((rows, cols, mask), (slice(0, 20), slice(0, 20), None))

    def test_empty(self):
        for rect in (CropRect(-50, -50, 10, 10), CropRect(-50, 10, 10, 10, 30), CropRect(100, 200, 4, 4, 20)):
            rows, cols, mask = roi.region_mask(rect, 30, 40)
            self.assertEqual((rows.stop - rows.start) * (cols.stop - cols.start), 0, rect)
            self.assertEqual(np.zeros((30, 40))[rows, cols].size, 0)


class TestRegionStats(unittest.TestCase):

    def _check(self, frame, rect, sat=None, pixel_area=None):
        st = roi.region_stats(frame, rect, sat, pixel_area)
        full = _full_mask(rect, *frame.shape) if rect is not None else np.ones(frame.shape, bool)
        v = frame[full]
        self.assertEqual(st.n, v.size)
        fin = v[np.isfinite(v)] if v.dtype.kind == "f" else v
        self.assertEqual(st.finite, fin.size)
        ref = fin.astype(np.float64)
        self.assertAlmostEqual(st.mean, ref.mean(), delta=1e-9 * max(1.0, abs(ref.mean())))
        self.assertAlmostEqual(st.sd, ref.std(ddof=1), delta=1e-9 * max(1.0, ref.std()))
        self.assertEqual(st.min, fin.min())
        self.assertEqual(st.max, fin.max())
        self.assertEqual(st.at_max, int(np.count_nonzero(fin == fin.max())))
        if v.dtype.kind in "iu":
            self.assertEqual(st.total, int(fin.astype(np.int64).sum()))
            self.assertIsInstance(st.total, int)
        else:
            self.assertAlmostEqual(st.total, ref.sum(), delta=1e-9 * abs(ref.sum()) + 1e-9)
        if sat is None:
            self.assertIsNone(st.saturated)
        else:
            self.assertEqual(st.saturated, int(np.count_nonzero(fin >= sat)))
        if pixel_area:
            self.assertAlmostEqual(st.area, v.size * pixel_area)
        else:
            self.assertIsNone(st.area)
        return st

    def test_uint16_saturated(self):
        rng = np.random.default_rng(1)
        frame = rng.integers(0, 4000, (300, 400), dtype=np.uint16)
        frame[50:53, 60:64] = 65535
        frame[200, 10] = 65535
        st = self._check(frame, CropRect(80, 70, 100, 80), roi.saturation_level(frame.dtype), 0.25)
        self.assertEqual((st.saturated, st.at_max, st.max), (12, 12, 65535))
        st = self._check(frame, None, 65535)
        self.assertEqual(st.saturated, 13)
        self._check(frame, CropRect(150, 120, 180, 90, 33), 65535, 0.1)
        self._check(frame, CropRect(390, 290, 60, 60, -20), 65535)     # partly outside

    def test_large_region_blocks(self):
        # more pixels than one block of region_stats, and rows wider than a block
        rng = np.random.default_rng(2)
        self._check(rng.integers(0, 255, (700, 900), dtype=np.uint8), CropRect(450, 350, 800, 600, 12), 255)
        self._check(rng.normal(5, 2, (3, 200_000)).astype(np.float32), None)

    def test_float_nan(self):
        rng = np.random.default_rng(3)
        frame = rng.normal(100, 15, (120, 160)).astype(np.float32)
        frame[10:40, 20:50] = np.nan
        frame[100, 100] = np.inf
        st = self._check(frame, CropRect(60, 50, 100, 80, 10))
        self.assertLess(st.finite, st.n)
        self.assertIsNone(roi.saturation_level(frame.dtype))

    def test_signed_and_precision(self):
        rng = np.random.default_rng(4)
        self._check(rng.integers(-3000, 3000, (64, 64), dtype=np.int16), CropRect(30, 30, 40, 20, 70))
        big = 1e9 + rng.normal(0, 0.5, (100, 100))      # large offset, small spread: no cancellation
        self._check(big, None)

    def test_constant_and_single_pixel(self):
        st = roi.region_stats(np.full((20, 20), 7, np.uint16), CropRect(10, 10, 8, 8))
        self.assertEqual((st.mean, st.sd, st.min, st.max, st.at_max), (7.0, 0.0, 7, 7, 64))
        st = roi.region_stats(np.arange(100, dtype=np.float32).reshape(10, 10), CropRect(3.5, 4.5, 1, 1))
        self.assertEqual((st.n, st.mean, st.sd), (1, 43.0, 0.0))

    def test_empty_region(self):
        for frame in (np.ones((20, 20), np.uint16), np.full((20, 20), np.nan, np.float32)):
            for rect in (CropRect(-30, -30, 5, 5), CropRect(-30, 5, 5, 5, 40)):
                st = roi.region_stats(frame, rect, 65535, 0.5)
                self.assertEqual((st.n, st.finite, st.saturated, st.area), (0, 0, 0, 0.0))
                self.assertTrue(math.isnan(st.mean) and math.isnan(st.sd))
                roi.format_stats(st)
                roi.stats_tsv([("a", st)], "µm")
        st = roi.region_stats(np.full((20, 20), np.nan, np.float32), None)
        self.assertEqual((st.n, st.finite), (400, 0))
        self.assertTrue(math.isnan(st.max))

    def test_stats_at_reads_the_box(self):
        rng = np.random.default_rng(6)
        a = rng.integers(0, 4000, (5, 3, 40, 50), dtype=np.uint16)
        spec = FrameSpec((Projection(1, "max"),), bin=4)
        for rect in (CropRect(20, 15, 12, 9), CropRect(25, 20, 30, 14, 35), None, CropRect(-30, -30, 4, 4)):
            ref = roi.region_stats(a[2].max(axis=0), rect, 65535, 0.5)
            slow = _Slow(a)
            st = roi.region_stats_at(slow, (2, 0), rect, spec, 65535, 0.5)
            if not ref.n:
                self.assertEqual((st.n, st.finite, st.saturated, len(slow.reads)), (0, 0, 0, 0))
                continue
            self.assertEqual(st, ref)
            if rect is not None:
                rows, cols, _ = roi.region_mask(rect, 40, 50)
                self.assertTrue(all(idx[-2:] == (rows, cols) for idx in slow.reads))
        st = roi.region_stats(a[0, 0], CropRect(20, 15, 12, 9))
        self.assertTrue(roi.stats_label(st).startswith("mean "))
        self.assertTrue(roi.stats_label(st).endswith(" · 108 px"))
        self.assertEqual(roi.stats_label(roi.region_stats(a[0, 0], CropRect(-30, -30, 4, 4))), "")

    def test_saturation_levels(self):
        self.assertEqual(roi.saturation_level(np.uint8), 255)
        self.assertEqual(roi.saturation_level(np.uint16), 65535)
        self.assertEqual(roi.saturation_level(np.uint32), 4294967295)
        self.assertIsNone(roi.saturation_level(np.float32))
        z = 1
        self.assertEqual(roi.frame_saturation(np.uint16, FrameSpec((Projection(z, "max"),), bin=2)), 65535)
        self.assertIsNone(roi.frame_saturation(np.uint16, FrameSpec((Projection(z, "mean"),))))
        self.assertEqual(roi.frame_saturation(np.uint8, None), 255)

    def test_speed(self):
        frame = np.random.default_rng(0).integers(0, 4000, (2048, 2048), dtype=np.uint16)
        best = min(self._time(lambda: roi.region_stats(frame, None, 65535)) for _ in range(5))
        self.assertLess(best, 0.030)
        best = min(self._time(lambda: roi.region_stats(frame, CropRect(1024, 1024, 1500, 1200, 25), 65535))
                   for _ in range(5))
        self.assertLess(best, 0.030)

    @staticmethod
    def _time(fn):
        t0 = time.perf_counter()
        fn()
        return time.perf_counter() - t0


class TestFormat(unittest.TestCase):

    def test_format_integer(self):
        st = roi.RegionStats(n=65536, area=52.3, mean=1234.5678, sd=12.34567, min=3, max=65535, total=80912345,
                             saturated=12, saturation=65535.0, at_max=12, finite=65536)
        self.assertEqual(roi.format_stats(st), [
            ("Pixels", "65,536"), ("Area", "52.3 µm²"), ("Mean", "1234.6"), ("SD", "12.346"), ("Min", "3"),
            ("Max", "65535 (12 px)"), ("Sum", "80,912,345"), ("Saturated", "0.02 % (12 px at 65535)")])

    def test_format_float_and_missing(self):
        st = roi.RegionStats(n=1000, area=None, mean=123456.7, sd=0.000123456, min=0.5, max=2.25, total=1.5e9,
                             saturated=None, saturation=None, at_max=1, finite=900)
        d = dict(roi.format_stats(st, integer=False))
        self.assertEqual(d["Pixels"], "1,000 (900 with data)")
        self.assertEqual(d["Area"], "—")
        self.assertEqual(d["Mean"], "123457")
        self.assertEqual(d["SD"], "0.00012346")
        self.assertEqual((d["Min"], d["Max"]), ("0.5", "2.25"))
        self.assertEqual(d["Sum"], "1500000000")
        self.assertEqual(d["Saturated"], "—")
        none = roi.RegionStats(10, 2.5, 4.0, 1.0, 1, 9, 40, 0, 255.0, 1, 10)
        d = dict(roi.format_stats(none, unit="nm"))
        self.assertEqual((d["Area"], d["Saturated"], d["Max"]), ("2.5 nm²", "none at 255", "9"))
        many = roi.RegionStats(10, None, 4.0, 1.0, 1, 255, 40, 4, 255.0, 4, 10)
        self.assertEqual(dict(roi.format_stats(many))["Saturated"], "40.0 % (4 px at 255)")

    def test_tsv(self):
        a = roi.RegionStats(100, 6.25, 12.5, 2.0, 3, 40, 1250, 0, 65535.0, 2, 100)
        b = roi.RegionStats(100, 6.25, float("nan"), float("nan"), float("nan"), float("nan"), 0, None, None, 0, 0)
        text = roi.stats_tsv([("Ch 1\tgreen", a), ("Ch2", b)], "µm")
        lines = text.splitlines()
        self.assertEqual(len(lines), 3)
        head = lines[0].split("\t")
        self.assertEqual(head[:4], ["Channel", "Pixels", "Area (µm²)", "Mean"])
        row = dict(zip(head, lines[1].split("\t")))
        self.assertEqual(len(lines[1].split("\t")), len(head))
        self.assertEqual((row["Channel"], row["Pixels"], row["Area (µm²)"], row["Mean"], row["SD"]),
                         ("Ch 1 green", "100", "6.25", "12.5", "2"))
        self.assertEqual((row["Min"], row["Max"], row["Sum"], row["Saturated (px)"], row["Saturated (%)"]),
                         ("3", "40", "1250", "0", "0"))
        row = dict(zip(head, lines[2].split("\t")))
        self.assertEqual((row["Mean"], row["Sum"], row["Saturated (px)"], row["Pixels with data"]), ("", "", "", "0"))

    def test_rect_text(self):
        self.assertEqual(roi.rect_text(None, 30, 40), "whole frame, 40 × 30 px")
        self.assertEqual(roi.rect_text(CropRect(120.5, 80, 40, 30, 15), 200, 200),
                         "centre 120.5, 80 px · 40 × 30 px · tilt 15°")
        self.assertIn("(20 × 15 µm)", roi.rect_text(CropRect(120.5, 80, 40, 30), 200, 200, 0.5))


class TestTrace(unittest.TestCase):

    def setUp(self):
        rng = np.random.default_rng(7)
        self.arr = rng.integers(0, 1000, (6, 4, 30, 36), dtype=np.uint16)     # T, Z, Y, X

    def _manual(self, frames, rect):
        full = _full_mask(rect, *frames[0].shape) if rect is not None else np.ones(frames[0].shape, bool)
        return np.array([np.nanmean(np.asarray(f, np.float64)[full]) for f in frames])

    def test_over_t(self):
        for rect in (CropRect(15, 12, 10, 8), CropRect(18, 15, 16, 10, 30), None):
            tr = roi.region_trace(self.arr, (0, 2), 0, rect, FrameSpec())
            self.assertEqual(tr.dtype, np.float64)
            np.testing.assert_allclose(tr, self._manual([self.arr[t, 2] for t in range(6)], rect), rtol=1e-12)

    def test_over_z(self):
        rect = CropRect(20, 10, 12, 6, -15)
        tr = roi.region_trace(self.arr, (3, 0), 1, rect, None)
        np.testing.assert_allclose(tr, self._manual([self.arr[3, z] for z in range(4)], rect), rtol=1e-12)

    def test_z_projection(self):
        rect = CropRect(15, 12, 10, 8, 20)
        spec = FrameSpec((Projection(1, "max"),))
        tr = roi.region_trace(self.arr, (0, 0), 0, rect, spec)
        np.testing.assert_allclose(tr, self._manual([self.arr[t].max(axis=0) for t in range(6)], rect), rtol=1e-12)
        spec = FrameSpec((Projection(1, "mean", 3),))           # a slab of 3 planes around z = 1: planes 0..2
        tr = roi.region_trace(self.arr, (0, 1), 0, rect, spec)
        np.testing.assert_allclose(tr, self._manual([self.arr[t, 0:3].mean(axis=0) for t in range(6)], rect),
                                   rtol=1e-6)

    def test_binning_and_own_axis_ignored(self):
        rect = CropRect(15, 12, 10, 8)
        plain = roi.region_trace(self.arr, (0, 2), 0, rect, FrameSpec())
        for spec in (FrameSpec(bin=4, bin_mode="sum"), FrameSpec((Projection(0, "mean", 3),), bin=2),
                     FrameSpec((Projection(0, "max"),))):
            np.testing.assert_array_equal(roi.region_trace(self.arr, (0, 2), 0, rect, spec), plain)

    def test_reads_only_the_box(self):
        slow = _Slow(self.arr)
        rect = CropRect(15, 12, 10, 8)
        rows, cols, _ = roi.region_mask(rect, 30, 36)
        roi.region_trace(slow, (0, 1), 0, rect, FrameSpec((Projection(1, "max"),)))
        self.assertEqual(len(slow.reads), 6 * 4)
        for idx in slow.reads:
            self.assertEqual(idx[-2:], (rows, cols))

    def test_nan_planes(self):
        a = self.arr.astype(np.float32)
        a[2, 1] = np.nan
        a[4, 1, :15] = np.nan
        tr = roi.region_trace(a, (0, 1), 0, CropRect(18, 15, 20, 20), FrameSpec())
        self.assertTrue(math.isnan(tr[2]))
        self.assertTrue(np.isfinite(np.delete(tr, 2)).all())
        np.testing.assert_allclose(tr[4], np.nanmean(a[4, 1][5:25, 8:28].astype(np.float64)), rtol=1e-9)

    def test_empty_region(self):
        tr = roi.region_trace(self.arr, (0, 0), 0, CropRect(-40, -40, 5, 5), FrameSpec())
        self.assertEqual(tr.shape, (6,))
        self.assertTrue(np.isnan(tr).all())

    def test_progress_and_cancel(self):
        calls = []
        tr = roi.region_trace(self.arr, (0, 0), 0, None, FrameSpec(), progress=lambda d, n: calls.append((d, n)))
        self.assertEqual(calls[-1], (6, 6))
        self.assertIsNotNone(tr)
        self.assertIsNone(roi.region_trace(self.arr, (0, 0), 0, None, FrameSpec(), cancel=lambda: True))
        polls = []

        def cancel():              # true from the 6th poll on: inside the Z projection of a later frame
            polls.append(1)
            return len(polls) > 5
        self.assertIsNone(roi.region_trace(self.arr, (0, 0), 0, None, FrameSpec((Projection(1, "max"),)),
                                           cancel=cancel))
        self.assertLess(len(polls), 10)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            roi.region_trace(self.arr[0, 0], (), 0, None, FrameSpec())
        with self.assertRaises(ValueError):
            roi.region_trace(self.arr, (0, 0), 2, None, FrameSpec())
        with self.assertRaises(ValueError):
            roi.region_trace(self.arr, (0,), 0, None, FrameSpec())

    def test_helpers(self):
        x, label = roi.trace_x("T", 4, [10.0, 10.5, 11.0, 12.0])
        np.testing.assert_allclose(x, [0, 0.5, 1, 2])
        self.assertEqual(label, "t (s)")
        x, label = roi.trace_x("T", 4, [1.0, 2.0])                   # not one time per frame
        self.assertEqual((list(x), label), ([1, 2, 3, 4], "frame"))
        x, label = roi.trace_x("Z", 3, z_step=0.5)
        self.assertEqual((list(x), label), ([0, 0.5, 1.0], "z (µm)"))
        self.assertEqual(roi.trace_x("Z", 2)[1], "plane")
        y = np.array([10, 12, 11, 20, np.nan, 30], np.float64)
        np.testing.assert_allclose(roi.delta_f_over_f0(y, 1, 3, 1.0), (y - 11.0) / 10.0)
        np.testing.assert_allclose(roi.delta_f_over_f0(y, 3, 1), (y - 11.0) / 11.0)
        self.assertTrue(np.isnan(roi.delta_f_over_f0(y, 1, 3, 50.0)).all())
        meta = roi.trace_meta("TZ", (6, 4, 30, 36), (2, 1), 0, FrameSpec((Projection(1, "max"),), bin=2))
        self.assertEqual(meta[0], "trace along T (6 planes)")
        self.assertIn("frames: max Z", meta)
        self.assertTrue(any("binning" in m for m in meta))
        self.assertIn("at Z 2 of 4", roi.trace_meta("TZ", (6, 4, 30, 36), (2, 1), 0, FrameSpec()))


class TestStatsTable(unittest.TestCase):

    def test_table(self):
        frame = np.arange(100, dtype=np.uint16).reshape(10, 10)
        a = roi.region_stats(frame, CropRect(5, 5, 4, 4), 65535, 0.25)
        b = roi.region_stats(frame.astype(np.float32) / 2, CropRect(5, 5, 4, 4))
        t = roi.StatsTable()
        t.set_stats([("A", a), ("B", b)], "µm", [True, False])
        self.assertEqual(t.columnCount(), 2)
        self.assertEqual(t.item(0, 0).text(), "16")
        self.assertEqual(t.item(1, 0).text(), "4 µm²")
        self.assertEqual(t.item(2, 1).text(), str(b.mean))
        self.assertEqual(t.item(7, 1).text(), "—")
        self.assertEqual(len(t.tsv().splitlines()), 3)
        t.set_stats([])
        self.assertEqual((t.columnCount(), t.tsv()), (1, ""))
        t.deleteLater()


class _Click:
    def __init__(self, pos):
        self._pos = pos

    def button(self):
        return QtCore.Qt.LeftButton

    def scenePos(self):
        return self._pos


@unittest.skipUnless(HAVE_PG, "pyqtgraph is not installed")
class TestTraceWindow(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = QtCore.QSettings(os.path.join(self.tmp.name, "t.ini"), QtCore.QSettings.IniFormat)
        self.win = roi.TraceWindow(self.settings)
        self.closed = []
        self.seeks = []
        self.win.closed.connect(lambda: self.closed.append(True))
        self.win.seekRequested.connect(self.seeks.append)
        rng = np.random.default_rng(11)
        self.a = rng.integers(100, 1000, (20, 3, 24, 32), dtype=np.uint16)
        self.b = rng.integers(100, 1000, (20, 3, 24, 32), dtype=np.uint16)
        self.rect = CropRect(16, 12, 10, 8, 20)
        self.x = np.arange(20) * 0.5

    def tearDown(self):
        if not self.closed:
            self.win.close()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self._wait_threads()
        del self.settings
        self.tmp.cleanup()

    def _wait(self, timeout=20.0):
        deadline = time.monotonic() + timeout
        while self.win.busy() and time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.002)
        QtWidgets.QApplication.processEvents()
        self.assertFalse(self.win.busy())

    @staticmethod
    def _wait_threads(timeout=10.0):
        deadline = time.monotonic() + timeout
        while roi._TRACE_THREADS and time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.002)

    def _jobs(self, a=None, b=None, spec=FrameSpec()):
        return [{"name": "Ch1", "color": "#3ddc84", "arr": self.a if a is None else a, "idx": (0, 1), "axis": 0,
                 "rect": self.rect, "spec": spec},
                {"name": "Ch2", "color": (255, 80, 80), "arr": self.b if b is None else b, "idx": (0, 1), "axis": 0,
                 "rect": self.rect, "spec": spec}]

    def _expected(self, arr, z=1):
        full = _full_mask(self.rect, 24, 32)
        return np.array([arr[t, z][full].astype(np.float64).mean() for t in range(arr.shape[0])])

    def test_request_plot_csv(self):
        self.win.show()
        self.win.request(self._jobs(), self.x, "t (s)", "Trace test", meta=["frames: plane"])
        self._wait()
        ea, eb = self._expected(self.a), self._expected(self.b)
        self.assertEqual(len(self.win.curves), 2)
        for curve, e in zip(self.win.curves, (ea, eb)):
            cx, cy = curve.getData()
            np.testing.assert_allclose(cx, self.x)
            np.testing.assert_allclose(cy, e, rtol=1e-12)
        self.assertEqual(self.win.plot.getPlotItem().getAxis("left").labelText, "mean")
        self.assertEqual(self.win.windowTitle(), "Trace test")
        self.assertEqual((self.win.f0_from.value(), self.win.f0_to.value(), self.win.f0_to.maximum()), (1, 2, 20))

        # ΔF/F0 with F0 = mean of frames 2..4 and a background
        self.win.dff.setChecked(True)
        self.win.f0_to.setValue(4)
        self.win.f0_from.setValue(2)
        self.win.background.setValue(50.0)
        f0 = ea[1:4].mean()
        np.testing.assert_allclose(self.win.curves[0].getData()[1], (ea - f0) / (f0 - 50.0), rtol=1e-10)
        self.assertEqual(self.win.plot.getPlotItem().getAxis("left").labelText, "ΔF/F0")

        text = self.win.csv_text()
        comments = [ln for ln in text.splitlines() if ln.startswith("#")]
        self.assertEqual(comments[0], "# Trace test")
        self.assertTrue(any(ln.startswith("# region: centre 16, 12 px") for ln in comments))
        self.assertIn("# frames: plane", comments)
        self.assertTrue(any("frames 2–4" in ln and "background 50" in ln for ln in comments))
        rows = list(csv.reader(io.StringIO("\n".join(ln for ln in text.splitlines() if not ln.startswith("#")))))
        self.assertEqual(rows[0], ["index", "t (s)", "Ch1", "Ch2", "ΔF/F0 Ch1", "ΔF/F0 Ch2"])
        self.assertEqual(len(rows), 21)
        data = np.array(rows[1:], dtype=np.float64)
        np.testing.assert_allclose(data[:, 0], np.arange(1, 21))
        np.testing.assert_allclose(data[:, 1], self.x)
        np.testing.assert_allclose(data[:, 2], ea, rtol=1e-9)
        np.testing.assert_allclose(data[:, 3], eb, rtol=1e-9)
        np.testing.assert_allclose(data[:, 4], (ea - f0) / (f0 - 50.0), rtol=1e-8, atol=1e-12)
        self.win.dff.setChecked(False)
        self.assertEqual(next(csv.reader([self.win.csv_text().splitlines()[3]])), ["index", "t (s)", "Ch1", "Ch2"])

        # the current plane and clicks
        self.win.set_current(3)
        self.assertTrue(self.win.current_line.isVisible())
        self.assertEqual(self.win.current_line.value(), self.x[3])
        self.win.set_current(99)
        self.assertFalse(self.win.current_line.isVisible())
        self.assertEqual(self.win.seek_x(self.x[7] + 0.2), 7)
        self.assertEqual(self.seeks, [7])
        QtWidgets.QApplication.processEvents()
        vb = self.win.plot.getPlotItem().getViewBox()
        vb.autoRange()
        y_mid = float(np.mean(vb.viewRange()[1]))
        self.win._scene_clicked(_Click(vb.mapViewToScene(QtCore.QPointF(self.x[12], y_mid))))
        self.assertEqual(self.seeks, [7, 12])

        self.win.close()
        self.assertEqual(self.closed, [True])
        self.assertIsNotNone(self.settings.value("trace_geometry"))

    def test_latest_request_wins(self):
        slow = _Slow(self.a, delay=0.02)                    # 20 frames: 0.4 s per trace
        t0 = time.monotonic()
        self.win.request(self._jobs(a=slow, b=slow), self.x, "t (s)", "first")
        time.sleep(0.05)
        self.win.request(self._jobs(a=self.b, b=self.a), self.x, "t (s)", "second")
        self._wait()
        self.assertLess(time.monotonic() - t0, 0.6)           # the first one stopped early
        self.assertEqual(self.win.windowTitle(), "second")
        np.testing.assert_allclose(self.win.curves[0].getData()[1], self._expected(self.b), rtol=1e-12)
        np.testing.assert_allclose(self.win.curves[1].getData()[1], self._expected(self.a), rtol=1e-12)

    def test_z_trace_with_projection_over_t(self):
        jobs = [{"name": "Ch1", "color": "#ffffff", "arr": self.a, "idx": (4, 0), "axis": 1, "rect": self.rect,
                 "spec": FrameSpec((Projection(0, "max"), Projection(1, "max")))}]
        self.win.request(jobs, np.array([0.0, 1.5, 3.0]), "z (µm)", "z", meta=["region: my rectangle"])
        self._wait()
        comments = [ln for ln in self.win.csv_text().splitlines() if ln.startswith("#")]
        self.assertEqual(comments, ["# z", "# region: my rectangle"])     # the caller's region line only
        full = _full_mask(self.rect, 24, 32)
        e = [self.a[:, z].max(axis=0)[full].astype(np.float64).mean() for z in range(3)]
        np.testing.assert_allclose(self.win.curves[0].getData()[1], e, rtol=1e-12)

    def test_cancel_keeps_previous(self):
        self.win.request(self._jobs(), self.x, "t (s)", "first")
        self._wait()
        self.win.request(self._jobs(a=_Slow(self.a, 0.02), b=self.b), self.x, "t (s)", "second")
        time.sleep(0.05)
        self.win.cancel()
        self._wait()
        self.assertEqual(self.win.windowTitle(), "first")
        self.assertIn("Cancelled", self.win.status.text())
        np.testing.assert_allclose(self.win.curves[0].getData()[1], self._expected(self.a), rtol=1e-12)

    def test_error_is_shown(self):
        jobs = self._jobs()
        jobs[0]["axis"] = 5
        self.win.request(jobs, self.x, "t (s)", "bad")
        self._wait()
        self.assertIn("Could not compute", self.win.status.text())
        self.assertEqual(self.win.csv_text(), "")

    def test_close_stops_thread(self):
        self.win.show()
        self.win.request(self._jobs(a=_Slow(self.a, 0.05), b=self.b), self.x, "t (s)", "slow")
        time.sleep(0.05)
        t = self.win._thread
        self.assertTrue(t.isRunning())
        t0 = time.monotonic()
        self.win.close()
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertFalse(t.isRunning())
        self.assertEqual(self.closed, [True])
        self._wait_threads()
        self.assertFalse(roi._TRACE_THREADS)


if __name__ == "__main__":
    unittest.main()
