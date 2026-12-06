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
            self.assertTrue(spin.isVisible() or not self.fc.isVisible())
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


if __name__ == "__main__":
    unittest.main()
