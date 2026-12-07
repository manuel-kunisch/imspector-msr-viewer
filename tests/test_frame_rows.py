"""The value labels of the frame rows under the image (FrameControls): wide enough for the text of every slider value,
also for z steps whose positions differ in length ('z = 4 µm', 'z = 0.75 µm') and for long times with the window of
a running average; only the window '(a–b)' may give way when the window is narrow.  No window is shown.

    python -m unittest tests.test_frame_rows -v
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import _gl  # noqa: E402  (a QApplication, nothing on screen)

import msr_reader as mr  # noqa: E402


def stack(sizes, labels, lengths, timestamps=()):
    return mr.DataStack(index=0, class_name="CDataStack", schema=6, offset=0, path="x", name="s", time="12:00:00",
                        source="PMT", channel_id="PMT:0:1:0", sizes=list(sizes), lengths=list(lengths),
                        labels=list(labels), units=["um", "um", "um", "s"], timestamps=list(timestamps))


class TestValueLabels(unittest.TestCase):
    def setUp(self):
        _gl.app()
        import msr_viewer
        self.fc = msr_viewer.FrameControls()

    def tearDown(self):
        self.fc.deleteLater()

    def configure(self, s):
        self.fc.configure(s, s.axes[:-2], tuple(s.shape[:-2]))

    def assert_fits(self):
        for r in self.fc.rows:
            fm, lab = r["info"].fontMetrics(), r["info"]
            for v in range(r["n"]):
                full = re.sub(r"<[^>]+>", "", self.fc._info_text(r, v))
                value = re.sub(r"<[^>]+>", "", self.fc._info_text(r, v, window=False))
                self.assertLessEqual(fm.horizontalAdvance(full), lab.sizeHint().width(), (r["letter"], v, full))
                self.assertLessEqual(fm.horizontalAdvance(value), lab.minimumSizeHint().width(), (r["letter"], v, value))

    def test_z_positions_of_differing_length(self):
        """17 planes of 0.25 µm and 41 of 0.1 µm: 'z = 0.75 µm' is longer than the 'z = 4 µm' of the planes a few
        samples would see (0.9.0 cut them at 120 px only for long texts, the first fix at the sampled widths)."""
        for n, dz in ((17, 0.25), (41, 0.1), (125, 0.129)):
            self.configure(stack((8, 8, n, 1), ("X", "Y", "Z", "None"), (4.0, 4.0, (n - 1) * dz, 0)))
            self.assert_fits()
            combo, spin = self.fc.projection_widgets("Z")
            spin.setValue(3)
            combo.setCurrentIndex(combo.findData("max"))
            self.assertFalse(spin.isHidden())   # the window box comes with a projection
            self.assert_fits()
            combo.setCurrentIndex(0)

    def test_long_times_with_a_running_average(self):
        """300 frames 10 s apart, a running mean of 5: 't = 2990.000 s  (296–300)' fits; the time alone is the least
        width, so only the window gives way when space is short."""
        s = stack((8, 8, 300, 1), ("X", "Y", "T", "None"), (4.0, 4.0, 2990.0, 0), [10.0 * i for i in range(300)])
        self.configure(s)
        self.assert_fits()
        combo, spin = self.fc.projection_widgets("T")
        spin.setValue(5)
        combo.setCurrentIndex(combo.findData("mean"))
        self.assert_fits()
        lab = self.fc.rows[0]["info"]
        self.assertLess(lab.minimumSizeHint().width(), lab.sizeHint().width())

    def test_widths_do_not_follow_the_slider(self):
        """The widths are set per stack and projection: stepping the slider never changes them (no movement)."""
        self.configure(stack((8, 8, 41, 1), ("X", "Y", "Z", "None"), (4.0, 4.0, 4.0, 0)))
        lab = self.fc.rows[0]["info"]
        seen = set()
        for v in range(41):
            self.fc.rows[0]["slider"].setValue(v)
            seen.add((lab.sizeHint().width(), lab.minimumSizeHint().width()))
        self.assertEqual(len(seen), 1)

    def test_window_alone_is_not_cut(self):
        """A stack without z step or frame interval: the label holds only the window ('150–152'), which is then its
        least width too (the Mac fix gave it 8 px, and a narrow window cut it to a lone '1')."""
        self.configure(stack((8, 8, 300, 1), ("X", "Y", "T", "None"), (4.0, 4.0, 0.0, 0)))
        combo, spin = self.fc.projection_widgets("T")
        spin.setValue(3)
        combo.setCurrentIndex(combo.findData("max"))
        r = self.fc.rows[0]
        self.assertEqual(self.fc._info_text(r, 150, window=False), "")
        self.assertEqual(self.fc._info_text(r, 150), "150–152")
        fm = r["info"].fontMetrics()
        widest = max(fm.horizontalAdvance(self.fc._info_text(r, v)) for v in range(300))
        self.assertGreaterEqual(r["info"].minimumSizeHint().width(), widest)

    def test_window_in_the_label_when_there_is_room(self):
        """With room the label shows the window itself; when narrow, the time alone and the whole text as tooltip."""
        s = stack((8, 8, 300, 1), ("X", "Y", "T", "None"), (4.0, 4.0, 2990.0, 0), [10.0 * i for i in range(300)])
        self.configure(s)
        combo, spin = self.fc.projection_widgets("T")
        spin.setValue(5)
        combo.setCurrentIndex(combo.findData("mean"))
        r = self.fc.rows[0]
        r["slider"].setValue(150)
        self.fc.resize(2000, 60)
        self.fc.show()
        _gl.app().processEvents()
        self.assertEqual(r["info"].text(), "t = 1500.000 s  (149–153)")
        r["info"].resize(r["info"].minimumSizeHint().width(), r["info"].height())
        self.assertEqual(r["info"].text(), "t = 1500.000 s")
        self.assertEqual(r["info"].toolTip(), "t = 1500.000 s  (149–153)")
        self.assertEqual(r["info"].full_text(), "t = 1500.000 s  (149–153)")

    def test_projection_set_while_hidden(self):
        """A projection chosen while the row is not on screen still brings its window box."""
        self.configure(stack((8, 8, 41, 1), ("X", "Y", "Z", "None"), (4.0, 4.0, 4.0, 0)))
        self.fc.hide()
        combo, spin = self.fc.projection_widgets("Z")
        combo.setCurrentIndex(combo.findData("mean"))
        self.assertFalse(spin.isHidden())
        combo.setCurrentIndex(0)
        self.assertTrue(spin.isHidden())

    def test_long_stacks_refit_fast(self):
        """5000 frames whose times do not match the frame count (the frame interval comes from them): a window step
        took about 2.3 s with the Mac fix (every text measured, the interval recomputed per frame)."""
        import time
        s = stack((8, 8, 5000, 1), ("X", "Y", "T", "None"), (4.0, 4.0, 49990.0, 0), [10.0 * i for i in range(4999)])
        self.configure(s)
        combo, spin = self.fc.projection_widgets("T")
        combo.setCurrentIndex(combo.findData("mean"))
        t0 = time.perf_counter()
        for k in range(3, 8):
            spin.setValue(k)
        self.assertLess((time.perf_counter() - t0) / 5, 0.5)
        self.assert_fits()

    def test_elided_projection_text(self):
        """The projection list, narrower than its text, paints it elided ('Mean proj…', not a cut 'Mean projec'); at
        its least width 'Maximum…' still shows the whole word; with room the whole text."""
        from PyQt5 import QtGui, QtWidgets
        self.configure(stack((8, 8, 41, 1), ("X", "Y", "Z", "None"), (4.0, 4.0, 4.0, 0)))
        combo, _ = self.fc.projection_widgets("Z")
        combo.setCurrentIndex(combo.findData("mean"))
        combo.resize(combo.minimumSizeHint())
        shown = combo.shown_text()
        self.assertTrue(shown.endswith("…") and "Mean projection".startswith(shown[:-1]), shown)
        self.assertFalse(combo.grab().isNull())
        combo.setCurrentIndex(combo.findData("max"))
        self.assertTrue(combo.shown_text().startswith("Maximum"), combo.shown_text())
        combo.resize(combo.sizeHint().width() + 40, combo.height())
        self.assertEqual(combo.shown_text(), "Maximum projection")
        # painted like a plain QComboBox with the elided text: same pixels
        combo.resize(combo.minimumSizeHint())
        ref = QtWidgets.QComboBox()
        ref.addItem(combo.shown_text())
        ref.setFont(combo.font())
        ref.setStyle(combo.style())
        ref.setPalette(combo.palette())
        ref.resize(combo.size())
        argb = QtGui.QImage.Format_ARGB32
        self.assertEqual(combo.grab().toImage().convertToFormat(argb), ref.grab().toImage().convertToFormat(argb))

    def test_nan_times_on_a_long_stack(self):
        """30000 frames whose times do not grow, one of them NaN: the latest finite time is measured too (beyond
        20000 values only a sample is), so its text fits the least width."""
        ts = [float(i) for i in range(30000)]
        ts[12345] = 999999.5         # the latest time, one digit longer, between the sampled values
        ts[7] = float("nan")
        self.configure(stack((8, 8, 30000, 1), ("X", "Y", "T", "None"), (4.0, 4.0, 29999.0, 0), ts))
        r = self.fc.rows[0]
        fm, lab = r["info"].fontMetrics(), r["info"]
        for v in (7, 12345, 29999):
            self.assertLessEqual(fm.horizontalAdvance(self.fc._info_text(r, v, window=False)),
                                 lab.minimumSizeHint().width(), v)


if __name__ == "__main__":
    unittest.main()
