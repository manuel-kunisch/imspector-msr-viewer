# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""FFT tool (msr_fft): the power spectrum against numpy's full FFT, its orientation (direction and period of a
cosine), awkward inputs, and the window offscreen (worker thread, newest frame first, levels, LUT, readout, keys,
settings only in a temp ini)."""
import math
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402

import msr_fft as mf  # noqa: E402

APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([sys.argv[0]])


def _cosine(h: int, w: int, period: float, angle_deg: float) -> np.ndarray:
    """A cosine whose wave vector points angle_deg counter-clockwise from the x axis on the screen (y down)."""
    y, x = np.mgrid[0:h, 0:w] + 0.5
    t = math.radians(angle_deg)
    return np.cos(2 * np.pi * (x * math.cos(t) - y * math.sin(t)) / period)


def _sample(h: int = 96, w: int = 80, seed: int = 0, offset: float = 1000.0) -> np.ndarray:
    """Noise, a blob and stripes over an offset: power at every frequency."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    blob = 300 * np.exp(-((x - w * 0.4) ** 2 + (y - h * 0.6) ** 2) / (2 * (0.15 * min(h, w)) ** 2))
    return offset + blob + 40 * _cosine(h, w, 6.0, 20.0) + rng.normal(0, 15, (h, w))


def _reference(x: np.ndarray, n: int) -> np.ndarray:
    """log10 power of numpy's full FFT, floored as power_spectrum floors it."""
    p = np.fft.fftshift(np.abs(np.fft.fft2(x.astype(np.float64), s=(n, n))) ** 2)
    top = p.max()
    return np.log10(p + mf.FLOOR * top) if top > 0 else np.zeros_like(p)


class TestSizes(unittest.TestCase):

    def test_fft_size_even_smooth_minimal(self):
        def smooth(k):
            for p in (2, 3, 5):
                while k % p == 0:
                    k //= p
            return k == 1
        for m in range(1, 400):
            n = mf.fft_size(m)
            self.assertGreaterEqual(n, m)
            self.assertEqual(n % 2, 0, m)
            self.assertTrue(smooth(n), (m, n))
            self.assertFalse(any(k % 2 == 0 and smooth(k) for k in range(m, n)), (m, n))
        self.assertEqual(mf.fft_size(4096), 4096)
        self.assertEqual(mf.fft_size(2405), 2430)

    def test_centred_region(self):
        self.assertEqual(mf.centred_region(100, 300, 64), (18, 82, 118, 182))
        self.assertEqual(mf.centred_region(2405, 7610, 4096), (0, 2405, 1757, 5853))
        self.assertEqual(mf.centred_region(50, 60, 4096), (0, 50, 0, 60))
        self.assertEqual(mf.centred_region(50, 60, 0), (0, 50, 0, 60))


class TestSpectrum(unittest.TestCase):

    SHAPES = [(64, 64), (50, 64), (63, 41), (1, 16), (16, 1), (2, 2), (7, 5), (3, 300)]

    def test_mirror_is_fftshift_of_full_fft(self):
        """The mirrored half plane of rfft2 equals fftshift(|fft2|²) exactly (float64)."""
        rng = np.random.default_rng(1)
        for shape in self.SHAPES:
            x = rng.normal(0, 1, shape)
            n = mf.fft_size(max(shape))
            full = np.fft.fftshift(np.abs(np.fft.fft2(x, s=(n, n))) ** 2)
            half = np.abs(np.fft.rfft2(x, s=(n, n))) ** 2
            np.testing.assert_allclose(mf._mirror(half, n), full, rtol=1e-9, atol=1e-12 * full.max(),
                                       err_msg=str(shape))

    def test_power_spectrum_matches_full_fft(self):
        rng = np.random.default_rng(2)
        for shape in self.SHAPES:
            for window in (True, False):
                f = rng.normal(100, 10, shape)
                spec, n, region = mf.power_spectrum(f, window)
                self.assertEqual(n, mf.fft_size(max(shape)))
                self.assertEqual(spec.shape, (n, n))
                self.assertEqual(spec.dtype, np.float32)
                self.assertEqual(region, (0, shape[0], 0, shape[1]))
                x, _ = mf.prepare_frame(f, window)
                np.testing.assert_allclose(spec, _reference(x, n), atol=2e-3, err_msg=f"{shape} {window}")

    def test_dc_suppressed(self):
        f = _sample().astype(np.uint16)
        for window in (True, False):
            spec, n, _ = mf.power_spectrum(f, window)
            c = n // 2
            self.assertLess(spec[c, c], spec.max() - 8, window)        # the floor is 10 decades below the top
            self.assertLessEqual(spec[c, c], np.percentile(spec, 1), window)
            x, _ = mf.prepare_frame(f, window)
            self.assertLess(abs(float(x.sum(dtype=np.float64))), 1e-3 * float(np.abs(x).sum(dtype=np.float64)))

    def test_constant_and_degenerate_frames(self):
        cases = [np.full((32, 48), 7, np.uint16), np.full((5, 5), 2.5), np.full((4, 6), np.nan, np.float32),
                 np.zeros((1, 1)), np.arange(16, dtype=np.uint16), np.arange(12.0).reshape(1, 12),
                 np.arange(12.0).reshape(12, 1), np.array([[1, 2], [3, 4]], np.uint8), np.eye(9, dtype=bool),
                 np.arange(40, dtype=np.int64).reshape(5, 8) * 10 ** 15, np.full((6, 6), 3e300)]
        for f in cases:
            spec, n, region = mf.power_spectrum(f)
            self.assertTrue(np.isfinite(spec).all(), f"{f.dtype} {f.shape}")
            self.assertEqual(spec.shape, (n, n))
            self.assertEqual(n % 2, 0)
        spec, n, _ = mf.power_spectrum(np.full((32, 48), 7, np.uint16))
        self.assertTrue((spec == 0).all())
        lo, hi = mf.auto_levels(spec)
        self.assertGreater(hi, lo)

    def test_large_values_scaled(self):
        """float64 values beyond float32's power range: the same spectrum, shifted by the scale in log10."""
        f = _sample(40, 40)
        a, n, _ = mf.power_spectrum(f)
        b, _, _ = mf.power_spectrum(f * 1e12)
        np.testing.assert_allclose(b - a, 24.0, atol=1e-3)

    def test_non_finite_replaced_by_mean(self):
        f = _sample(64, 64).astype(np.float32)
        bad = f.copy()
        bad[3:9, 10:14] = np.nan
        bad[40, 2] = np.inf
        filled = bad.copy()
        mask = ~np.isfinite(filled)
        filled[mask] = filled[~mask].mean(dtype=np.float64)
        for window in (True, False):
            spec, n, _ = mf.power_spectrum(bad, window)
            self.assertTrue(np.isfinite(spec).all())
            np.testing.assert_allclose(spec, mf.power_spectrum(filled, window)[0], atol=1e-4)

    def test_cosine_direction_and_period(self):
        """A cosine of period 8 px whose wave vector points 30° (120°) counter-clockwise on the screen peaks where
        spectrum_coords says period 8 px at 30° (120°); its mirrored peak says the same."""
        for h, w in ((256, 256), (200, 300)):
            for angle in (30.0, 120.0):
                for window in (True, False):
                    spec, n, _ = mf.power_spectrum(_cosine(h, w, 8.0, angle), window)
                    r, c = np.unravel_index(int(np.argmax(spec)), spec.shape)
                    co = mf.spectrum_coords(c + 0.5, r + 0.5, n, None, None)
                    msg = f"{h}x{w} {angle} {window}"
                    self.assertAlmostEqual(co["period_px"], 8.0, delta=0.3, msg=msg)
                    self.assertAlmostEqual(co["angle"], angle, delta=2.0, msg=msg)
                    self.assertTrue(co["valid"])
                    self.assertLess(r, n // 2, msg)                 # both point upward on the screen
                    mr, mc = n - r, n - c                           # the mirror about pixel (n // 2, n // 2)
                    self.assertAlmostEqual(float(spec[mr, mc]), float(spec[r, c]), places=3, msg=msg)
                    mco = mf.spectrum_coords(mc + 0.5, mr + 0.5, n, None, None)
                    self.assertAlmostEqual(mco["angle"], co["angle"], places=6)
                    self.assertAlmostEqual(mco["period_px"], co["period_px"], places=6)
                    phys = mf.spectrum_coords(c + 0.5, r + 0.5, n, 0.1, 0.1)
                    self.assertAlmostEqual(phys["period"], 0.8, delta=0.03)
                    self.assertAlmostEqual(phys["r"], 1.25, delta=0.05)

    def test_max_side_takes_the_centre(self):
        f = _sample(100, 300)
        spec, n, region = mf.power_spectrum(f, max_side=64)
        self.assertEqual(region, (18, 82, 118, 182))
        self.assertEqual(n, 64)
        np.testing.assert_allclose(spec, mf.power_spectrum(f[18:82, 118:182])[0], atol=1e-6)
        spec, n, region = mf.power_spectrum(f, max_side=0)
        self.assertEqual((n, region), (300, (0, 100, 0, 300)))

    def test_spectrum_coords(self):
        n = 64
        c = mf.spectrum_coords(32.5, 32.5, n, 0.2, 0.2)
        self.assertEqual((c["r"], c["kx"], c["ky"]), (0.0, 0.0, 0.0))
        self.assertTrue(math.isinf(c["period"]) and math.isinf(c["period_px"]))
        self.assertTrue(c["valid"])
        up = mf.spectrum_coords(32.5, 24.5, n, None, None)          # 8 bins above the centre
        self.assertAlmostEqual(up["angle"], 90.0)
        self.assertAlmostEqual(up["ky"], 8 / 64)
        self.assertAlmostEqual(up["period_px"], 8.0)
        left = mf.spectrum_coords(24.5, 32.5, n, None, None)        # 180° -> 0°
        self.assertAlmostEqual(left["angle"], 0.0)
        self.assertAlmostEqual(left["kx"], -8 / 64)
        one = mf.spectrum_coords(40.5, 32.5, n, 0.5, None)          # one size known: used for both
        self.assertAlmostEqual(one["r"], 8 / (64 * 0.5))
        self.assertAlmostEqual(one["period"], 4.0)
        aniso = mf.spectrum_coords(40.5, 24.5, n, 0.5, 0.25)
        self.assertAlmostEqual(aniso["kx"], 8 / (64 * 0.5))
        self.assertAlmostEqual(aniso["ky"], 8 / (64 * 0.25))
        self.assertAlmostEqual(aniso["angle"], 45.0)                # in the pixel grid
        self.assertFalse(mf.spectrum_coords(64.0, 10, n, None, None)["valid"])
        self.assertFalse(mf.spectrum_coords(10, -0.1, n, None, None)["valid"])

    def test_format_readout(self):
        co = mf.spectrum_coords(32.5 + 3.9, 32.5 - 2.25, 64, 0.05, 0.05)    # 64 / 4.5 = 14.2 px, 711 nm
        text = mf.format_readout(co, 5.314, "µm")
        self.assertIn("1.41 cycles/µm", text)
        self.assertIn("period 711 nm (14.2 px)", text)
        self.assertIn("30°", text)
        self.assertIn("log₁₀ P 5.31", text)
        bare = mf.format_readout(mf.spectrum_coords(40.5, 32.5, 64, None, None), 1.0, None)
        self.assertEqual(bare, "0.125 cycles/px · period 8 px · 0° · log₁₀ P 1.00")
        centre = mf.format_readout(mf.spectrum_coords(32.5, 32.5, 64, 0.2, 0.2), 0.5, "µm")
        self.assertIn("period ∞", centre)
        self.assertNotIn("°", centre.replace("log₁₀", ""))
        self.assertIn("2.5 µm", mf.format_readout(mf.spectrum_coords(40.5, 32.5, 64, 0.3125, 0.3125), None, "µm"))

    def test_speed(self):
        f = np.random.default_rng(0).integers(0, 4000, (2048, 2048), dtype=np.uint16)
        t = time.perf_counter()
        spec, n, _ = mf.power_spectrum(f)
        dt = time.perf_counter() - t
        print(f"\n  power_spectrum 2048 x 2048: {dt * 1000:.0f} ms")
        self.assertEqual(n, 2048)
        self.assertLess(dt, 3.0)


class TestWindow(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="msr_fft_test_")
        self.settings = QtCore.QSettings(os.path.join(self.tmp, "t.ini"), QtCore.QSettings.IniFormat)
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            w.close()
            w.deleteLater()
        APP.processEvents()
        mf.wait_fft_threads()
        self.settings.sync()
        self.assertTrue(set(self.settings.allKeys()) <= {"fft_geometry", "fft_hann", "fft_lut"},
                        self.settings.allKeys())
        del self.settings
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _window(self, settings="temp", show=True) -> mf.FFTWindow:
        w = mf.FFTWindow(self.settings if settings == "temp" else settings)
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        w.resize(640, 700)
        self.windows.append(w)
        if show:
            w.show()
            APP.processEvents()
        return w

    def _wait(self, w: mf.FFTWindow, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        while w.busy() and time.monotonic() < end:
            APP.processEvents(QtCore.QEventLoop.AllEvents, 20)
            time.sleep(0.002)
        APP.processEvents()
        self.assertFalse(w.busy(), "the spectrum took too long")

    def test_hidden_frame_computed_when_shown(self):
        w = self._window(show=False)
        f = _sample(100, 120)
        w.set_frame(f, (0.83, 0.83), "µm", "S1 · test")
        self.assertEqual(w.windowTitle(), "FFT — S1 · test")
        APP.processEvents()
        self.assertIsNone(w._job)
        self.assertFalse(w.busy())
        self.assertIsNone(w.spectrum())
        w.show()
        self._wait(w)
        n = mf.fft_size(120)
        self.assertEqual(w.spectrum().shape, (n, n))
        self.assertEqual(w.view.image_size(), (n, n))
        np.testing.assert_allclose(w.spectrum(), mf.power_spectrum(f)[0])
        self.assertIn(f"120 × 100 → n {n}", w.info.text())
        self.assertIn("pixel 0.83 µm", w.info.text())

    def test_readout(self):
        w = self._window()
        w.set_frame(_cosine(128, 128, 8.0, 30.0), (0.1, 0.1), "µm", "cosine")
        self._wait(w)
        spec = w.spectrum()
        r, c = np.unravel_index(int(np.argmax(spec)), spec.shape)
        w.view.mouseMoved.emit(c + 0.7, r + 0.2)              # anywhere in the pixel: its centre
        text = w.readout.text()
        self.assertIn("cycles/µm", text)
        self.assertRegex(text, r"period 79\d nm \(7\.9\d px\)")
        self.assertIn("30°", text)
        self.assertIn(f"log₁₀ P {spec[r, c]:.2f}", text)
        self.assertEqual(text, w.readout_at(c + 0.5, r + 0.5))
        w.view.mouseLeft.emit()
        self.assertEqual(w.readout.text(), "")
        self.assertEqual(w.readout_at(-1, 5), "")
        self.assertEqual(w.readout_at(5, 128), "")
        w.set_frame(_cosine(128, 128, 8.0, 30.0), (None, None), "µm", "no size")
        self._wait(w)
        w.view.mouseMoved.emit(c + 0.5, r + 0.5)
        self.assertIn("cycles/px", w.readout.text())
        self.assertNotIn("µm", w.readout.text())

    def test_info_line_note_and_centre(self):
        w = self._window()
        w.max_side = 64
        w.set_frame(_sample(100, 300), (0.83, 0.9), "µm", "big", "bin 2 × 2")
        self._wait(w)
        text = w.info.text()
        self.assertIn("64 × 64 → n 64", text)
        self.assertIn("pixel 0.83 × 0.9 µm", text)
        self.assertIn("centre 64 × 64 of 300 × 100", text)
        self.assertIn("bin 2 × 2", text)

    def test_auto_levels_and_manual_levels(self):
        w = self._window()
        f = _sample(80, 80)
        w.set_frame(f, (None, None), "µm", "a")
        self._wait(w)
        self.assertTrue(w.auto.isChecked())
        lo, hi = mf._round_levels(mf.auto_levels(w.spectrum()))
        self.assertAlmostEqual(w.min_spin.value(), lo)
        self.assertAlmostEqual(w.max_spin.value(), hi)
        self.assertEqual(tuple(w._shown.levels), (lo, hi))
        w.min_spin.setValue(lo + 1.0)                        # editing a level turns Auto off ...
        self.assertFalse(w.auto.isChecked())
        self._wait(w)
        self.assertEqual(tuple(w._shown.levels), (lo + 1.0, hi))   # ... and maps the spectrum again
        computed = w._computed
        w.set_frame(_sample(80, 80, seed=5), (None, None), "µm", "b")
        self._wait(w)
        self.assertEqual(w._computed, computed + 1)
        self.assertAlmostEqual(w.min_spin.value(), lo + 1.0)  # kept for the new spectrum
        self.assertEqual(tuple(w._shown.levels), (lo + 1.0, hi))
        w.auto.setChecked(True)                               # back to the new spectrum's auto levels
        self._wait(w)
        self.assertEqual(tuple(w._shown.levels), w._shown.auto)
        self.assertAlmostEqual(w.min_spin.value(), w._shown.auto[0])
        w.max_spin.setValue(w._shown.auto[1] + 0.5)
        self.assertFalse(w.auto.isChecked())

    def test_lut_image_and_save(self):
        w = self._window()
        w.set_frame(_sample(60, 70), (None, None), "µm", "lut test")
        self._wait(w)
        n = w.spectrum().shape[0]
        img = w.image()
        self.assertEqual((img.width(), img.height()), (n, n))
        self.assertEqual(img.format(), QtGui.QImage.Format_RGB32)
        lo, hi = w._shown.levels                              # a pixel half way up the lookup table
        r, c = np.unravel_index(int(np.argmin(np.abs(w.spectrum() - (lo + hi) / 2))), w.spectrum().shape)
        gray = QtGui.QColor(img.pixel(int(c), int(r)))
        self.assertTrue(60 < gray.red() < 200, gray.red())
        self.assertEqual(gray.red(), gray.green())
        self.assertEqual(gray.green(), gray.blue())
        w.lut.setCurrentText("Fire")
        fire = QtGui.QColor(w.image().pixel(int(c), int(r)))
        self.assertNotEqual((fire.red(), fire.green(), fire.blue()), (gray.red(), gray.green(), gray.blue()))
        self.assertEqual(self.settings.value("fft_lut"), "Fire")
        path = os.path.join(self.tmp, "spectrum.png")
        self.assertTrue(w.save_png(path))
        saved = QtGui.QImage(path)
        self.assertEqual((saved.width(), saved.height()), (n, n))

    def test_newest_frame_wins(self):
        w = self._window()
        frames = [_sample(256, 256, seed=k) for k in range(6)]
        for f in frames:                                      # no events between: one job runs, the rest wait
            w.set_frame(f, (None, None), "µm", "burst")
        self._wait(w)
        self.assertEqual(w._computed, 2)                      # the first and the last, nothing in between
        np.testing.assert_allclose(w.spectrum(), mf.power_spectrum(frames[-1])[0])

    def test_same_pixels_not_computed_again(self):
        w = self._window()
        f = _sample(64, 64)
        f.flags.writeable = False
        w.set_frame(f, (0.5, 0.5), "µm", "a")
        self._wait(w)
        self.assertEqual(w._computed, 1)
        w.set_frame(f, (0.25, 0.25), "µm", "a", "calibrated")  # the same array: only the text changes
        w.set_frame(f[:, :], (0.25, 0.25), "µm", "a", "calibrated")   # a read-only view of the same memory
        self._wait(w)
        self.assertEqual(w._computed, 1)
        self.assertIn("pixel 0.25 µm", w.info.text())
        self.assertIn("calibrated", w.info.text())
        w.set_frame(f.copy(), (0.25, 0.25), "µm", "a")         # equal values, other memory: computed
        self._wait(w)
        self.assertEqual(w._computed, 2)

    def test_hann_toggle_recomputes_and_is_kept(self):
        w = self._window()
        f = _sample(64, 64)
        w.set_frame(f, (None, None), "µm", "hann")
        self._wait(w)
        with_window = w.spectrum().copy()
        w.hann.setChecked(False)
        self._wait(w)
        self.assertEqual(w._computed, 2)
        np.testing.assert_allclose(w.spectrum(), mf.power_spectrum(f, window=False)[0])
        self.assertFalse(np.allclose(w.spectrum(), with_window))
        self.assertIn(self.settings.value("fft_hann"), (False, "false"))
        self.assertIn("no window", w.info.text())

    def test_clear(self):
        w = self._window()
        w.set_frame(_sample(64, 64), (None, None), "µm", "x")
        self._wait(w)
        w.set_frame(None, (None, None), "", "")
        self.assertIsNone(w.spectrum())
        self.assertEqual(w.view.image_size(), (0, 0))
        self.assertEqual(w.info.text(), "")
        self.assertEqual(w.windowTitle(), "FFT")
        self.assertTrue(w.image().isNull())
        self.assertFalse(w.save_png(os.path.join(self.tmp, "none.png")))
        w.set_frame(_sample(512, 512), (None, None), "µm", "x")   # cleared while computing: dropped
        w.set_frame(None, (None, None), "", "")
        self._wait(w)
        self.assertIsNone(w.spectrum())

    def test_unbinned_and_guide(self):
        w = self._window()
        got = []
        w.unbinnedChanged.connect(got.append)
        self.assertFalse(w.unbinned_box.isEnabled())
        self.assertFalse(w.unbinned())
        w.set_unbinned_available(True)
        w.unbinned_box.setChecked(True)
        self.assertEqual(got, [True])
        self.assertTrue(w.unbinned())
        w.set_unbinned_available(False)
        self.assertFalse(w.unbinned())
        w.set_frame(_sample(64, 64), (None, None), "µm", "g")
        self._wait(w)
        w.set_guide_bin(2)
        self.assertTrue(w._guide.isVisible())
        rect = w._guide.rect()
        self.assertAlmostEqual(rect.width(), 64 / 2)
        self.assertAlmostEqual(rect.center().x(), 32.5)
        self.assertIn("Nyquist of bin 2 × 2", w.info.text())
        w.set_guide_bin(1)
        self.assertFalse(w._guide.isVisible())

    def test_step_keys(self):
        w = self._window()
        w.set_frame(_sample(64, 64), (None, None), "µm", "keys")
        self._wait(w)
        steps = []
        w.stepRequested.connect(steps.append)
        QtTest.QTest.keyClick(w.view, Qt.Key_Left)
        QtTest.QTest.keyClick(w.view, Qt.Key_Right)
        self.assertEqual(steps, [-1, 1])

    def test_close_waits_for_the_worker(self):
        w = self._window()
        closed = []
        w.closed.connect(lambda: closed.append(True))
        f = _sample(1024, 1024)
        w.set_frame(f, (None, None), "µm", "close")
        self.assertIsNotNone(w._job)
        w.close()
        self.assertEqual(closed, [True])
        self.assertIsNone(w._job)
        self.assertFalse(any(t.isRunning() for t in mf._THREADS))
        self.assertEqual(w.spectrum().shape, (1024, 1024))    # the result was taken, not lost
        self.settings.sync()
        self.assertIsNotNone(self.settings.value("fft_geometry"))
        g = self._window(show=False)                           # a new window takes the saved geometry
        self.assertEqual(g.geometry().size(), w.geometry().size())
        w.set_frame(_sample(64, 64), (None, None), "µm", "again")   # closed (hidden): kept until shown
        APP.processEvents()
        self.assertIsNone(w._job)
        w.show()
        self._wait(w)
        self.assertEqual(w.spectrum().shape, (64, 64))

    def test_closed_window_freed_after_the_event_loop(self):
        """A receiver of *closed* may drop the last reference (as the main window does): the window lives until
        the event loop is back (Qt still works on it after closeEvent), then it is freed (no reference cycles)."""
        holder = {"w": mf.FFTWindow(None)}
        holder["w"].setAttribute(Qt.WA_DontShowOnScreen, True)
        holder["w"].show()
        holder["w"].set_frame(_sample(64, 64), (None, None), "µm", "life")
        self._wait(holder["w"])
        destroyed = []
        holder["w"].destroyed.connect(lambda *_: destroyed.append(True))
        holder["w"].closed.connect(lambda: holder.pop("w", None))
        QtCore.QMetaObject.invokeMethod(holder["w"], "close", Qt.DirectConnection)
        self.assertEqual(holder, {})
        self.assertEqual(destroyed, [])                       # still alive right after close
        for _ in range(5):
            APP.processEvents()
        self.assertEqual(destroyed, [True])
        self.assertEqual(len(mf._CLOSING), 0)

    def test_settings_restored_and_none(self):
        self.settings.setValue("fft_hann", False)
        self.settings.setValue("fft_lut", "Viridis")
        w = self._window(show=False)
        self.assertFalse(w.hann.isChecked())
        self.assertEqual(w.lut.currentText(), "Viridis")
        self.settings.setValue("fft_lut", "no such LUT")
        self.assertEqual(self._window(show=False).lut.currentText(), "Gray")
        n = self._window(settings=None)
        self.assertTrue(n.hann.isChecked())
        n.set_frame(_sample(32, 32), (None, None), "µm", "none")
        self._wait(n)
        n.lut.setCurrentText("Fire")
        n.hann.setChecked(False)
        self._wait(n)
        n.close()

    def test_error_shown_and_retried(self):
        w = self._window()
        f = _sample(64, 64)
        with mock.patch.object(mf, "power_spectrum", side_effect=MemoryError("too big")):
            w.set_frame(f, (None, None), "µm", "err")
            self._wait(w)
        self.assertIsNone(w.spectrum())
        self.assertIn("No spectrum: MemoryError: too big", w.info.text())
        w.set_frame(f, (None, None), "µm", "err")              # the same frame again: tried again
        self._wait(w)
        self.assertEqual(w.spectrum().shape, (64, 64))

    def test_never_opens_the_users_settings(self):
        """The window only uses the QSettings it is given (QSettings("MSRViewer", "MSRViewer") would write the
        registry): constructing one inside msr_fft fails this test."""
        with mock.patch.object(QtCore, "QSettings", side_effect=AssertionError("QSettings constructed")):
            for settings in ("temp", None):
                w = self._window(settings=settings)
                w.set_frame(_sample(48, 48), (0.2, 0.2), "µm", "s")
                self._wait(w)
                w.lut.setCurrentText("Cyan")
                w.hann.setChecked(not w.hann.isChecked())
                self._wait(w)
                w.close()


if __name__ == "__main__":
    unittest.main()
