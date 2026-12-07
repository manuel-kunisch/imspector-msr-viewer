# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""The 2D view's processing in the real main window (offscreen, settings in a temp ini): binning with its level
gain, the Z / T window projections, gamma, the cursor readout, PNG / Copy, the video frames, the measure rectangle
and the tools that follow the frame."""
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import importlib.util  # noqa: E402

import numpy as np  # noqa: E402

from tests import _gl  # noqa: E402  (temp settings: never the user's registry)

T, Z, H, W = 6, 5, 67, 81


HAS_PYQTGRAPH = importlib.util.find_spec("pyqtgraph") is not None


def _wait(app, cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


class TestView2D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tifffile
        cls.app = _gl.app()
        import msr_viewer
        cls.mvw = msr_viewer
        cls.tmp = tempfile.mkdtemp(prefix="view2d_")
        rng = np.random.default_rng(0)
        cls.data = rng.integers(100, 4000, (T, Z, H, W), dtype=np.uint16)
        cls.data[:, :, 10, 10] = 65535
        cls.path = os.path.join(cls.tmp, "tz.tif")
        tifffile.imwrite(cls.path, cls.data, imagej=True, resolution=(1 / 0.5, 1 / 0.5),
                         metadata={"axes": "TZYX", "spacing": 2.0, "unit": "um", "finterval": 0.25})
        cls.zdata = rng.integers(100, 4000, (Z, H, W), dtype=np.uint16)       # a second file: Z only
        cls.zpath = os.path.join(cls.tmp, "z.tif")
        tifffile.imwrite(cls.zpath, cls.zdata, imagej=True, resolution=(1 / 0.5, 1 / 0.5),
                         metadata={"axes": "ZYX", "spacing": 2.0, "unit": "um"})

    def setUp(self):
        self.win = self.mvw.MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        self.win.open_paths([self.path])
        _wait(self.app, lambda: bool(self.win.files))
        if self.win.cur_key is None:
            self.win._show_stack(next(iter(self.win.files)), 0)
        self.app.processEvents()

    def tearDown(self):
        for w in (self.win.fft_window, self.win.trace_window):
            if w is not None:
                w.close()
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def test_binning_levels_readout(self):
        win = self.win
        self.assertEqual(win.frame.shape, (H, W))
        win.bin_spin.setValue(2)
        self.assertEqual(win.frame.shape, (H // 2, W // 2))
        self.assertEqual(win.frame.dtype, np.float32)
        self.assertEqual(win.view.image_size(), (W, H))           # the scene stays in pixels of the stack
        st = win._member_state(win.cur_key)
        lo, hi, x1 = st.lo, st.hi, st.x1
        win.bin_mode_box.setCurrentIndex(win.bin_mode_box.findData("sum"))
        self.assertEqual(win.frame.dtype, np.uint32)
        self.assertAlmostEqual(st.lo, 4 * lo)
        self.assertAlmostEqual(st.hi, 4 * hi)
        self.assertEqual(st.x1, (x1 + 1) * 4 - 1)
        win.bin_mode_box.setCurrentIndex(win.bin_mode_box.findData("mean"))
        self.assertAlmostEqual(st.lo, lo)
        self.assertEqual(st.x1, x1)
        win._on_mouse(10.5, 7.5)
        self.assertIn("x 10–11", win.pixel_label.text())
        self.assertIn("pixel", win.pixel_label.text())
        # the crop rectangle survives a bin change; PNG and video cut the binned frame at its scale
        win.crop2d_on.setChecked(True)
        rect = self.mvw.CropRect(40, 30, 20, 16, 0)
        win.view.set_crop(rect)
        win.bin_spin.setValue(3)
        self.assertEqual(win.view.crop, rect)
        img = win._image_2d()           # columns 30..49, rows 22..37 -> the bins whose centres lie inside
        self.assertEqual((img.width(), img.height()), (7, 6))
        # the PSF analysis and statistics get the unbinned frame
        self.assertEqual(win._frame_of(win.cur_key, win.arr, win.frames.index(), raw=True).shape, (H, W))
        win.bin_spin.setValue(1)
        self.assertEqual(win.frame.shape, (H, W))

    def test_window_projections_video_parity(self):
        import msr_process as mp
        import msr_video as mv
        win = self.win
        zc, zw = win.frames.projection_widgets("Z")
        tc, tw = win.frames.projection_widgets("T")
        zc.setCurrentIndex(zc.findData("max"))
        tc.setCurrentIndex(tc.findData("mean"))
        tw.setValue(3)
        win.bin_spin.setValue(3)
        zrow = win.frames.rows[win.frames.row_index("Z")]
        trow = win.frames.rows[win.frames.row_index("T")]
        self.assertFalse(zrow["slider"].isEnabled())
        self.assertTrue(trow["slider"].isEnabled())
        for t in range(T):
            trow["slider"].setValue(t)
            lo, hi = mp.window_bounds(t, T, 3)
            ref = self.data[lo:hi].max(axis=1).astype(np.float64).mean(0)
            ref = ref[:H // 3 * 3, :W // 3 * 3].reshape(H // 3, 3, W // 3, 3).mean(axis=(1, 3))
            np.testing.assert_allclose(win.frame, ref, rtol=1e-5)
        self.assertIn("max Z", win.zoom_label.text())
        # the window of frames: in the label when it fits, else in its tooltip (and in the status bar, as above)
        self.assertIn("(4–6)", trow["info"].full_text())
        self.assertIn("(4–6)", trow["info"].text() + trow["info"].toolTip())
        win.resize(2400, 800)          # with room the label itself shows it
        lab = trow["info"]
        _wait(self.app, lambda: "(4–6)" in lab.text())
        if lab.width() >= lab.sizeHint().width():   # (offscreen Qt without QT_QPA_FONTDIR draws far wider glyphs)
            self.assertIn("(4–6)", lab.text())
            self.assertEqual(lab.toolTip(), "")
        win.resize(1200, 800)
        win.display.gamma.setValue(0.5)
        st = win._member_state(win.cur_key)
        self.assertEqual(st.gamma, 0.5)
        win.crop2d_on.setChecked(True)
        win.view.set_crop(self.mvw.CropRect(40, 30, 21, 17, 20.0))
        s = win.files[win.cur_key[0]].stacks[win.cur_key[1]]
        settings = mv.VideoSettings(path=os.path.join(self.tmp, "x.mp4"), axis=0, first=0, last=T - 1,
                                    real_time=False, lut=st.lut, lo=st.lo, hi=st.hi, gamma=st.gamma,
                                    scalebar=False, label=False)
        settings.spec, settings.crop = win._spec(), win.view.crop
        r = mv.FrameRenderer(s, win.frames.index(), settings)
        np.testing.assert_allclose(r.plane(r.arr, win.frames.index()), win._cropped(win.frame), rtol=1e-6)
        self.assertEqual(r.per_px, 0.5 * 3)
        self.assertIn("max Z", win._frame_stamp())
        # SD: its own levels
        zc.setCurrentIndex(zc.findData("sd"))
        self.assertEqual(win.frame.dtype, np.float32)
        self.assertLess(st.hi, 2000)
        zc.setCurrentIndex(0)
        self.assertTrue(zrow["slider"].isEnabled())
        z0 = zrow["slider"].value()
        win.frames.step_other(1)
        self.assertEqual(zrow["slider"].value(), min(z0 + 1, Z - 1))

    def test_sum_projection_gain(self):
        win = self.win
        zc, zw = win.frames.projection_widgets("Z")
        st = win._member_state(win.cur_key)
        lo = st.lo
        zc.setCurrentIndex(zc.findData("sum"))
        self.assertAlmostEqual(st.lo, lo * Z)
        zw.setValue(2)
        self.assertAlmostEqual(st.lo, lo * 2)
        zc.setCurrentIndex(0)
        self.assertAlmostEqual(st.lo, lo)

    def test_measure_rectangle_stats(self):
        win = self.win
        win.tabs.setCurrentWidget(win.measure_tab)
        win.roi_on.setChecked(True)
        win.view.set_roi(self.mvw.CropRect(20.0, 15.0, 10.0, 8.0, 0.0))
        self.assertTrue(_wait(self.app, lambda: win.stats_table.rowCount() > 0 and "Rectangle 10" in
                              win.stats_note.text()))
        idx = win.frames.index()
        region = self.data[idx][11:19, 15:25].astype(np.float64)
        st = win._stats_rows[0][1]
        self.assertEqual(st.n, region.size)
        self.assertAlmostEqual(st.mean, region.mean(), places=6)
        self.assertAlmostEqual(st.sd, region.std(ddof=1), places=6)
        win.bin_spin.setValue(2)            # statistics stay on the stack's own pixels
        self.assertTrue(_wait(self.app, lambda: "unbinned" in win.stats_note.text()))
        self.assertEqual(win._stats_rows[0][1].n, region.size)
        win.roi_on.setChecked(False)
        self.assertTrue(_wait(self.app, lambda: "Whole frame" in win.stats_note.text()))
        self.assertEqual(win._stats_rows[0][1].n, H * W)

    def test_fft_window_follows_the_frame(self):
        win = self.win
        win.a_fft.trigger()
        fw = win.fft_window
        self.assertIsNotNone(fw)
        self.assertTrue(_wait(self.app, lambda: fw.spectrum() is not None and not fw.busy()))
        n = fw.spectrum().shape[0]
        self.assertEqual(fw.spectrum().shape, (n, n))
        self.assertGreaterEqual(n, max(H, W))
        self.assertFalse(fw.unbinned_box.isEnabled())
        win.bin_spin.setValue(2)                       # the binned frame: half the size
        self.assertTrue(_wait(self.app, lambda: not fw.busy() and fw.spectrum().shape[0] < n))
        self.assertTrue(fw.unbinned_box.isEnabled())
        fw.unbinned_box.setChecked(True)               # the stack's own pixels again
        self.assertTrue(_wait(self.app, lambda: not fw.busy() and fw.spectrum().shape[0] == n))
        fw.close()
        self.app.processEvents()
        self.assertIsNone(win.fft_window)
        self.assertFalse(win.a_fft.isChecked())

    def test_orthogonal_views(self):
        win = self.win
        win.a_ortho.trigger()
        ov = win.ortho
        self.assertTrue(_wait(self.app, lambda: ov.xz_view.has_image() and ov.yz_view.has_image()))
        aspect = 2.0 / 0.5                             # z step / pixel size
        self.assertEqual(ov.xz_view.image_size(), (W, int(Z * aspect)))
        self.assertEqual(ov.yz_view.image_size(), (int(Z * aspect), H))
        x, y = win._ortho_pos
        t = win.frames.index()[0]
        self.assertEqual(ov.values_at(x, float("nan"), 2), [self.data[t, 2, int(y), int(x)]])
        win._ortho_clicked(12.3, 40.7)                 # a click in the image moves the crosshair
        self.assertTrue(_wait(self.app, lambda: ov.values_at(12.3, float("nan"), 1)
                              == [self.data[t, 1, 40, 12]]))
        self.assertEqual(win.view.crosshair, (12.3, 40.7))
        win._ortho_picked(30.0, float("nan"), 3)       # a click in XZ: x and the Z slider
        self.assertEqual(win.frames.index()[1], 3)
        win.bin_spin.setValue(2)                       # binned slices
        self.assertTrue(_wait(self.app, lambda: ov.values_at(30.0, float("nan"), 3) is not None
                              and ov._shown is not None and ov._shown.bin == 2))
        win.a_ortho.trigger()
        self.assertIsNone(win.view.crosshair)

    def test_intensity_plot(self):
        if not HAS_PYQTGRAPH:
            self.skipTest("pyqtgraph missing")
        win = self.win
        win.open_trace("T")
        tw = win.trace_window
        self.assertIsNotNone(tw)
        self.assertTrue(_wait(self.app, lambda: not tw.busy() and len(tw.values()) == 1))
        z = win.frames.index()[1]
        np.testing.assert_allclose(tw.values()[0], self.data[:, z].reshape(T, -1).mean(1), rtol=1e-9)
        win.roi_on.setChecked(True)
        win.view.set_roi(self.mvw.CropRect(20.0, 15.0, 10.0, 8.0, 0.0))
        self.assertTrue(_wait(self.app, lambda: not tw.busy() and np.allclose(
            tw.values()[0], self.data[:, z, 11:19, 15:25].reshape(T, -1).mean(1))))
        win._trace_seek(4)
        self.assertEqual(win.frames.index()[0], 4)
        self.assertIn("t (s)", tw.csv_text().splitlines()[[i for i, line in enumerate(tw.csv_text().splitlines())
                                                           if not line.startswith("#")][0]])

    def test_close_file_with_tools_open(self):
        win = self.win
        win.a_fft.trigger()
        win.a_ortho.trigger()
        if HAS_PYQTGRAPH:
            win.open_trace("T")
        win.bin_spin.setValue(2)
        win.close_current_file()
        self.app.processEvents()
        self.assertFalse(win.files)
        self.assertIsNone(win.fft_window.spectrum() if win.fft_window is not None else None)
        self.assertFalse(win.ortho.xz_view.has_image())

    # -- regressions found by the review ------------------------------------------------------------------

    def test_fractional_levels_survive_mean_sum_switches(self):
        """Min / Max with decimals: the spin boxes' decimals change with the frame's type and must not write their
        rounded old values back (mean -> sum left the image white)."""
        win = self.win
        st = win._member_state(win.cur_key)
        win.display._apply((104.44, 3996.25))
        win.bin_spin.setValue(2)                                    # mean: float frame, 4 decimals
        self.assertAlmostEqual(st.lo, 104.44)
        win.bin_mode_box.setCurrentIndex(win.bin_mode_box.findData("sum"))   # integer frame, 0 decimals
        self.assertAlmostEqual(st.lo, 4 * 104.44)
        self.assertAlmostEqual(st.hi, 4 * 3996.25)
        win.bin_mode_box.setCurrentIndex(win.bin_mode_box.findData("mean"))
        self.assertAlmostEqual(st.lo, 104.44)
        zc, _ = win.frames.projection_widgets("Z")
        win.bin_spin.setValue(1)
        zc.setCurrentIndex(zc.findData("mean"))
        win.display._apply((648.52, 3519.96))
        zc.setCurrentIndex(zc.findData("sum"))
        self.assertAlmostEqual(st.lo, Z * 648.52, places=4)

    def test_sd_levels_per_stack_and_for_other_specs(self):
        import msr_process as mp
        import msr_video as mv
        win = self.win
        st = win._member_state(win.cur_key)
        win.display._apply((500.5, 3000.25))
        zc, _ = win.frames.projection_widgets("Z")
        zc.setCurrentIndex(zc.findData("sd"))
        self.assertTrue(st.sd)
        self.assertLess(st.hi, 2000)                                 # levels of its own, from the SD frame
        sd_levels = (st.lo, st.hi)
        # what the video (animating Z: SD left out) and the 3D view get: the value levels
        spec_r = mv.renderer_spec(win._spec(), 1)
        self.assertEqual(spec_r.projections, ())
        self.assertEqual(win._levels_for(win.cur_key, spec_r), (500.5, 3000.25))
        self.assertEqual(win._raw_levels(st), (500.5, 3000.25))
        zc.setCurrentIndex(0)
        self.assertEqual((st.lo, st.hi), (500.5, 3000.25))
        zc.setCurrentIndex(zc.findData("sd"))                        # its SD levels come back
        self.assertEqual((st.lo, st.hi), sd_levels)
        zc.setCurrentIndex(zc.findData("sum"))
        self.assertAlmostEqual(win._levels_for(win.cur_key, mp.FrameSpec())[0], 500.5)
        self.assertAlmostEqual(st.lo, Z * 500.5)
        zc.setCurrentIndex(0)

    def test_ortho_slices_get_levels_without_the_depth_projection(self):
        win = self.win
        zc, _ = win.frames.projection_widgets("Z")
        st = win._member_state(win.cur_key)
        lo, hi = st.lo, st.hi
        zc.setCurrentIndex(zc.findData("sum"))
        win.a_ortho.trigger()
        self.assertTrue(_wait(self.app, lambda: win.ortho.xz_view.has_image()))
        spec = win._spec().without_axis(win._ortho_axis)
        self.assertEqual(win._levels_for(win.cur_key, spec), (lo, hi))
        win.a_ortho.trigger()

    def test_binned_crop_takes_the_bins_inside(self):
        from msr_widgets import binned_crop_shape, crop_binned
        win = self.win
        win.bin_spin.setValue(2)
        win.crop2d_on.setChecked(True)
        win.view.set_crop(self.mvw.CropRect(2.5, 2.5, 3.0, 3.0, 0.0))     # columns and rows 1..3
        out = win._cropped(win.frame)
        self.assertEqual(out.shape, (1, 1))
        np.testing.assert_allclose(out, win.frame[1:2, 1:2])             # bin 1 (2-3): centre 2.0 inside
        rect = self.mvw.CropRect(10.0, 10.0, 8.0, 8.0, 0.0)               # 6..13: bins 3..6
        self.assertEqual(crop_binned(win.frame, rect, 2, W, H).shape, binned_crop_shape(rect, 2, W, H))
        self.assertEqual(binned_crop_shape(rect, 2, W, H), (4, 4))

    def test_projection_window_kept_per_axis(self):
        win = self.win
        tc, tw = win.frames.projection_widgets("T")
        tc.setCurrentIndex(tc.findData("mean"))
        tw.setValue(T)                                   # stepped to the top: "all"
        self.assertEqual(win.frames.projection_of("T"), ("mean", 0))
        self.assertEqual(win.frames._windows["T"], 0)
        tw.setValue(3)
        self.assertEqual(win.frames._windows["T"], 3)
        s = win.files[win.cur_key[0]].stacks[win.cur_key[1]]
        win.frames.configure(s, s.axes[:-2], tuple(s.shape[:-2]))      # the same stack again: 3 kept
        self.assertEqual(win.frames.projection_of("T"), ("mean", 3))
        tc.setCurrentIndex(0)

    def test_copy_keys_of_lists_and_tables(self):
        """Ctrl+C copies the view window-wide, but a focused list or table (not the file list) keeps its own."""
        from PyQt5 import QtCore, QtGui
        from PyQt5.QtCore import Qt
        win = self.win
        self.assertEqual(win.a_copy.shortcutContext(), Qt.WindowShortcut)
        for widget, taken in ((win.stats_table, True), (win.info, True), (win.tree, False)):
            ev = QtGui.QKeyEvent(QtCore.QEvent.ShortcutOverride, Qt.Key_C, Qt.ControlModifier)
            ev.ignore()
            win._copy_keys.eventFilter(widget, ev)
            self.assertEqual(ev.isAccepted(), taken, widget)

    # -- regressions found by the second pass ----------------------------------------------------------------

    def test_fractional_levels_shown_on_integer_frames(self):
        win = self.win
        win.display._apply((100.0, 2502.5))
        self.assertEqual(win.display.hi.decimals(), 4)
        self.assertAlmostEqual(win.display.hi.value(), 2502.5)
        win.display._apply((100.0, 2502.0))
        self.assertEqual(win.display.hi.decimals(), 0)

    def test_auto_gives_whole_counts_on_integer_frames(self):
        win = self.win
        win.display.b_auto.click()
        st = win.display._state
        self.assertTrue(float(st.lo).is_integer() and float(st.hi).is_integer(), (st.lo, st.hi))
        self.assertEqual(win.display.hi.decimals(), 0)
        lo, hi = self.mvw._percentiles(np.array([0, 1, 2, 1000], np.uint16))
        self.assertEqual((lo, hi), (0.0, 998.0))             # 997.003 rounded up
        lo, hi = self.mvw._percentiles(np.array([0.5, 1.25, 999.75], np.float32))
        self.assertFalse(float(hi).is_integer())

    def test_binned_crop_narrow_and_fractional(self):
        from msr_widgets import binned_crop_slices
        rect = self.mvw.CropRect(3.0, 3.0, 2.0, 2.0, 0.0)        # columns / rows 2..3: inside bin 0 of 4
        self.assertEqual(binned_crop_slices(rect, 4, W, H), (slice(0, 1), slice(0, 1)))
        rect = self.mvw.CropRect(1.5, 1.5, 1.0, 1.0, 0.0)        # column 1 only: bin 0 of 2
        self.assertEqual(binned_crop_slices(rect, 2, W, H), (slice(0, 1), slice(0, 1)))
        rect = self.mvw.CropRect(3.3, 3.3, 5.6, 5.6, 0.0)        # 0.5 .. 6.1: bins 0..2 of 2
        self.assertEqual(binned_crop_slices(rect, 2, W, H), (slice(0, 3), slice(0, 3)))
        rect = self.mvw.CropRect(-10.0, 30.0, 8.0, 8.0, 0.0)     # wholly left of the image
        rows, cols = binned_crop_slices(rect, 2, W, H)
        self.assertEqual(cols.stop - cols.start, 0)

    def test_window_of_the_other_row_survives(self):
        win = self.win
        tc, tw = win.frames.projection_widgets("T")
        zc, zw = win.frames.projection_widgets("Z")
        tc.setCurrentIndex(tc.findData("mean"))
        tw.setValue(4)
        s = win.files[win.cur_key[0]].stacks[win.cur_key[1]]
        win.frames.configure(s, "TZ", (3, Z))          # a shorter stack: the T window shows "all"
        self.assertEqual(win.frames.projection_of("T"), ("mean", 0))
        zc.setCurrentIndex(zc.findData("max"))         # an edit of the Z row
        tc.setCurrentIndex(tc.findData("max"))         # and of the T list (not its window)
        win.frames.configure(s, "TZ", (T, Z))
        self.assertEqual(win.frames.projection_of("T"), ("max", 4))
        tc.setCurrentIndex(0)
        zc.setCurrentIndex(0)

    def test_trace_keeps_the_chosen_axis(self):
        if not HAS_PYQTGRAPH:
            self.skipTest("pyqtgraph missing")
        win = self.win
        tz_key = win.cur_key
        win.open_trace("T")
        win.open_paths([self.zpath])
        _wait(self.app, lambda: len(win.files) == 2)
        zkey = next(k for k in win.files if k != tz_key[0])
        win._show_stack(zkey, 0)
        self.assertEqual(win._trace_letter, "Z")       # this stack has no T: over Z for now
        self.assertEqual(win._trace_wanted, "T")
        win._show_stack(*tz_key)
        self.assertEqual(win._trace_letter, "T")

    def test_closing_another_file_keeps_the_current_tools(self):
        win = self.win
        tz_key = win.cur_key
        win.open_paths([self.zpath])
        _wait(self.app, lambda: len(win.files) == 2)
        win._show_stack(*tz_key)
        win.a_ortho.trigger()
        win.a_fft.trigger()
        self.assertTrue(_wait(self.app, lambda: win.ortho.xz_view.has_image()))
        zkey = next(k for k in win.files if k != tz_key[0])
        win.tree.setCurrentItem(win.file_items[zkey])
        win.close_current_file()
        self.assertEqual(list(win.files), [tz_key[0]])
        win._show_stack(*tz_key)                       # the stack picked again after the file overview
        self.assertTrue(_wait(self.app, lambda: win.ortho.xz_view.has_image()))
        self.assertTrue(_wait(self.app, lambda: win.fft_window.spectrum() is not None and not win.fft_window.busy()))
        win.a_ortho.trigger()

    def test_video_cache_keeps_only_the_window(self):
        import msr_process as mp
        import msr_video as mv
        win = self.win
        s = win.files[win.cur_key[0]].stacks[win.cur_key[1]]
        settings = mv.VideoSettings(path=os.path.join(self.tmp, "c.mp4"), axis=0, first=0, last=T - 1,
                                    real_time=False, scalebar=False, label=False)
        settings.spec = mp.FrameSpec((mp.Projection(1, "max"), mp.Projection(0, "mean", 3)))
        r = mv.FrameRenderer(s, (0, 0), settings)
        sizes = []
        for i in range(T):
            np.testing.assert_allclose(
                r.plane(r.arr, (i, 0)) if False else mp.make_frame(r.arr, (i, 0), settings.spec),
                self.data[slice(*mp.window_bounds(i, T, 3))].max(axis=1).astype(np.float64).mean(0), rtol=1e-6)
            r.render(i)
            sizes.append(len(r._cache))
        self.assertLessEqual(max(sizes), 3)


    def test_binning_menu_keeps_its_check(self):
        win = self.win
        win.bin_spin.setValue(2)
        a2 = next(a for a in win.bin_actions if a.data() == 2)
        a2.trigger()
        self.assertTrue(a2.isChecked())
        self.assertEqual(win.bin_spin.value(), 2)

    def test_copy_view(self):
        from PyQt5 import QtWidgets
        self.win.bin_spin.setValue(2)
        self.win.copy_view()
        size = QtWidgets.QApplication.clipboard().image().size()
        self.assertEqual((size.width(), size.height()), (W // 2, H // 2))


if __name__ == "__main__":
    unittest.main()
