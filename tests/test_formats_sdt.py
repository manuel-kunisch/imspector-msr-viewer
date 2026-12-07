"""Becker & Hickl SDT through msr_formats (the adapter becker_hickl.py), with files written by sdtfile.sdtwrite: an image
of power-of-two size and one that sdtwrite stores padded to powers of two (6 x 10 -> 8 x 16), whose reshaping needs
sdtfile's private padded-shape helper (on SdtFile up to 2026.11.6, on DataBlock from 2026.12.4).

    python -m unittest tests.test_formats_sdt -v
"""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import sdtfile
    import msr_formats as mf
except ImportError as exc:   # sdtfile needs Python 3.12+; the viewer then says the format is not available
    sdtfile = None
    _SKIP = f"sdtfile not available: {exc}"
else:
    _SKIP = ""


@unittest.skipIf(sdtfile is None, _SKIP)
class TestSdt(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def check(self, ny, nx, nbins=32):
        rng = np.random.default_rng(ny * 100 + nx)
        data = rng.integers(0, 50, (ny, nx, nbins)).astype(np.uint16)
        path = os.path.join(self.dir.name, f"img_{ny}x{nx}.sdt")
        sdtfile.sdtwrite(path, data, 12.5e-9)
        with sdtfile.SdtFile(path) as sd:   # sdtfile itself reads it
            self.assertTrue(np.array_equal(np.asarray(sd.data[0]).reshape(ny, nx, nbins), data))
        with mf.FormatFile(path) as f:
            hist = [s for s in f.stacks if "H" in s.axes]
            inten = [s for s in f.stacks if "H" not in s.axes]
            self.assertEqual(len(hist), 1)
            self.assertEqual(len(inten), 1)
            self.assertEqual((hist[0].axes, tuple(hist[0].shape)), ("HYX", (nbins, ny, nx)))
            self.assertTrue(np.array_equal(np.asarray(hist[0].asarray()[...]), data.transpose(2, 0, 1)))
            self.assertEqual((inten[0].axes, tuple(inten[0].shape)), ("YX", (ny, nx)))
            self.assertTrue(np.array_equal(np.asarray(inten[0].asarray()[...]), data.sum(axis=2)))

    def test_power_of_two_image(self):
        self.check(8, 16)

    def test_padded_image(self):
        """6 x 10 is stored as 8 x 16 curves: v0.9.0 refused the file with sdtfile 2026.12.4 (AttributeError)."""
        self.check(6, 10)


if __name__ == "__main__":
    unittest.main()
