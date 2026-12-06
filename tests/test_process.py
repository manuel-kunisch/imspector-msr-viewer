# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""msr_process: binning, window projections and the frame pipeline shared by the 2D view and the video export,
checked against plain numpy references."""
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import msr_process as mp  # noqa: E402


def _bin_ref(a, f, mode):
    h, w = a.shape[-2:]
    f = max(1, min(f, h, w))
    hh, ww = h // f * f, w // f * f
    r = a[..., :hh, :ww].reshape(a.shape[:-2] + (hh // f, f, ww // f, f)).astype(np.float64)
    return {"mean": r.mean(axis=(-3, -1)), "sum": r.sum(axis=(-3, -1)), "max": r.max(axis=(-3, -1))}[mode]


def _proj_ref(planes, mode):
    p = np.asarray(planes, np.float64)
    return {"max": p.max(0), "min": p.min(0), "mean": p.mean(0), "sum": p.sum(0),
            "sd": p.std(0, ddof=1) if len(p) > 1 else np.zeros(p.shape[1:])}[mode]


class TestBin(unittest.TestCase):
    def setUp(self):
        self.a = np.random.default_rng(1).integers(0, 4096, (33, 47), dtype=np.uint16)

    def test_modes_and_factors(self):
        for mode in mp.BIN_MODES:
            for f in (2, 3, 4, 5, 16, 33, 100):
                b = mp.bin2d(self.a, f, mode)
                ref = _bin_ref(self.a, f, mode)
                self.assertEqual(b.shape, ref.shape, (mode, f))
                np.testing.assert_allclose(b, ref, rtol=1e-6, err_msg=f"{mode} {f}")
                self.assertEqual(b.dtype, mp.bin_dtype(np.uint16, mode))

    def test_one_is_identity(self):
        self.assertIs(mp.bin2d(self.a, 1, "sum"), self.a)

    def test_odd_sizes_drop_the_remainder(self):
        self.assertEqual(mp.bin2d(np.ones((5, 7), np.uint8), 2, "mean").shape, (2, 3))
        self.assertEqual(mp.bin2d(np.ones((5, 7), np.uint8), 9, "mean").shape, (1, 1))   # clamped to 5

    def test_sum_does_not_overflow(self):
        a = np.full((32, 32), 65535, np.uint16)
        b = mp.bin2d(a, 16, "sum")
        self.assertEqual(b.dtype, np.uint32)
        self.assertEqual(int(b[0, 0]), 65535 * 256)
        self.assertEqual(mp.bin2d(np.full((4, 4), 2 ** 31, np.uint32), 2, "sum").dtype, np.uint64)

    def test_float_and_nan(self):
        a = np.arange(16, dtype=np.float64).reshape(4, 4)
        a[0, 0] = np.nan
        b = mp.bin2d(a, 2, "mean")
        self.assertEqual(b.dtype, np.float64)
        self.assertTrue(np.isnan(b[0, 0]))
        self.assertEqual(b[1, 1], a[2:, 2:].mean())

    def test_gain(self):
        self.assertEqual(mp.bin_gain(3, "sum"), 9)
        self.assertEqual(mp.bin_gain(3, "mean"), 1)
        self.assertEqual(mp.bin_gain(3, "max"), 1)


class TestWindow(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(mp.window_bounds(0, 7, 3), (0, 3))
        self.assertEqual(mp.window_bounds(6, 7, 3), (4, 7))
        self.assertEqual(mp.window_bounds(3, 7, 3), (2, 5))
        self.assertEqual(mp.window_bounds(3, 7, 4), (2, 6))     # even: one more after the plane
        self.assertEqual(mp.window_bounds(3, 7, 0), (0, 7))
        self.assertEqual(mp.window_bounds(3, 7, 7), (0, 7))
        self.assertEqual(mp.window_bounds(3, 7, 99), (0, 7))
        for n in range(1, 12):
            for k in range(1, n + 1):
                for i in range(n):
                    a, b = mp.window_bounds(i, n, k)
                    self.assertEqual(b - a, k if k < n else n)
                    self.assertTrue(0 <= a <= i < b <= n or k >= n)

    def test_projections_of_a_window(self):
        rng = np.random.default_rng(2)
        a = rng.integers(0, 4096, (9, 12, 10), dtype=np.uint16)
        for mode in mp.PROJECTIONS:
            for k in (0, 1, 2, 3, 9):
                spec = mp.FrameSpec((mp.Projection(0, mode, k),))
                for i in (0, 4, 8):
                    lo, hi = mp.window_bounds(i, 9, k)
                    got = mp.make_frame(a, (i,), spec)
                    np.testing.assert_allclose(got, _proj_ref(a[lo:hi], mode), rtol=1e-5, atol=1e-4,
                                               err_msg=f"{mode} k={k} i={i}")
                    self.assertEqual(got.dtype, mp.projection_dtype(np.uint16, mode))

    def test_constant_sd_is_zero(self):
        a = np.full((5, 4, 4), 1234.5, np.float32)
        sd = mp.make_frame(a, (2,), mp.FrameSpec((mp.Projection(0, "sd"),)))
        self.assertTrue(np.all(sd == 0))


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.a = np.random.default_rng(3).integers(0, 4096, (6, 5, 21, 26), dtype=np.uint16)   # T Z Y X

    def test_plane(self):
        spec = mp.FrameSpec()
        self.assertTrue(spec.plain)
        np.testing.assert_array_equal(mp.make_frame(self.a, (2, 3), spec), self.a[2, 3])

    def test_running_mean_of_max_projections_binned(self):
        spec = mp.FrameSpec((mp.Projection(1, "max"), mp.Projection(0, "mean", 3)), bin=2, bin_mode="sum")
        store, calls = {}, []

        def cache(key, compute):
            calls.append(key)
            if key not in store:
                store[key] = compute()
            return store[key]

        for t in range(6):
            got = mp.make_frame(self.a, (t, 1), spec, cache)
            lo, hi = mp.window_bounds(t, 6, 3)
            ref = _bin_ref(self.a[lo:hi].max(axis=1).astype(np.float64).mean(0), 2, "sum")
            np.testing.assert_allclose(got, ref, rtol=1e-5)
        # every max projection over Z was computed once: 6 distinct inner keys
        self.assertEqual(len(store), 6)
        self.assertTrue(all(k[0][1] == -1 for k in calls))   # the Z index is neutral (all planes)

    def test_gain_and_dtype(self):
        spec = mp.FrameSpec((mp.Projection(1, "sum"), mp.Projection(0, "sum", 3)), bin=2, bin_mode="sum")
        self.assertEqual(spec.gain((6, 5), 21, 26), 5 * 3 * 4)
        self.assertEqual(spec.output_dtype(np.uint16), np.uint64)      # a sum of sums widens twice
        self.assertEqual(mp.make_frame(self.a, (2, 0), spec).dtype, spec.output_dtype(np.uint16))
        self.assertEqual(mp.FrameSpec((mp.Projection(1, "mean"),), bin=2).output_dtype(np.uint16), np.float32)
        self.assertEqual(mp.FrameSpec((), bin=40).gain((6, 5), 21, 26), 1)      # mean
        self.assertEqual(mp.FrameSpec((), bin=40, bin_mode="sum").gain((6, 5), 21, 26), 21 * 21)

    def test_spec_helpers(self):
        spec = mp.FrameSpec((mp.Projection(1, "max"), mp.Projection(0, "mean", 3)), bin=2)
        self.assertEqual(spec.unbinned().bin, 1)
        self.assertIsNone(spec.without_axis(0).projection_on(0))
        self.assertEqual(spec.window(0, 5, 6), (3, 6))
        self.assertIsNone(spec.window(2, 0, 4))
        self.assertEqual(mp.neutral_index((4, 2), spec), (4, -1))
        self.assertEqual(mp.describe(spec, "TZ", (6, 5), (4, 0)), "max Z · mean T 4–6 · bin 2 × 2")
        self.assertEqual(mp.file_tag(spec, "TZ", (6, 5)), "maxZ_mean3T_bin2")
        self.assertEqual(mp.describe(mp.FrameSpec(), "TZ", (6, 5)), "")
        hash(spec)

    def test_region_array(self):
        r = mp.RegionArray(self.a, 5, 15, 3, 20)
        self.assertEqual(r.shape, (6, 5, 10, 17))
        spec = mp.FrameSpec((mp.Projection(1, "mean", 3),))
        np.testing.assert_allclose(mp.make_frame(r, (2, 2), spec), self.a[2, 1:4, 5:15, 3:20].mean(0), rtol=1e-6)
        clipped = mp.RegionArray(self.a, -4, 99, 20, 99)
        self.assertEqual(clipped.shape, (6, 5, 21, 6))
        empty = mp.RegionArray(self.a, 30, 40, 0, 5)
        self.assertEqual(empty.shape[-2:], (0, 5))
        plane = mp.RegionArray(self.a[0, 0], 1, 3, 2, 6)
        self.assertEqual(mp.make_frame(plane, (), mp.FrameSpec()).shape, (2, 4))
        with self.assertRaises(IndexError):
            r[1]


if __name__ == "__main__":
    unittest.main()
