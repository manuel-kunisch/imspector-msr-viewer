"""Export grouping, safe writing, Composite ticks and colours, the Mosaic tab's links: small synthetic stacks and
mosaics (tiles in a raw file in a temporary folder), no .msr files needed.

    python -m unittest tests.test_export_composite -v
"""
import os
import re
import stat
import sys
import tempfile
import types
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import _gl  # noqa: E402  (a QApplication, nothing on screen)

import msr_mosaic as mm  # noqa: E402
import msr_reader as mr  # noqa: E402

TILE, OVL, PX = 48, 12, 0.5


class FakeMSR:
    """What export_group and find_mosaics use of an MSRFile."""

    def __init__(self, path, stacks):
        self.path, self.stacks, self.warnings, self.property_sets, self.labels = path, stacks, [], [], {}

    def _warn(self, text):
        self.warnings.append(text)


def stack(index, path, *, time="10:00:00", channel="PMT:0:1:0", source="PMT", sizes=(TILE, TILE, 1, 1),
          labels=("X", "Y", "None", "None"), offset=0, header=None, meta=None):
    nbytes = int(np.prod(sizes)) * 2
    return mr.DataStack(index=index, class_name="CDataStack", schema=6, offset=0, path=path, name="img", time=time,
                        source=source, channel_id=channel, sizes=list(sizes),
                        lengths=[sizes[0] * PX, sizes[1] * PX, float(sizes[2]), 0.0], labels=list(labels),
                        units=["um", "um", "um", ""], dtype="uint16", data_offset=offset, data_end=offset + nbytes,
                        header=header or {}, meta=meta or {})


def mosaic_file(folder, chans=("P_1", "P_6"), nx=2, ny=1, times=None, chan_loop=False, name="m"):
    """A mosaic of nx x ny tiles per channel (stage positions in the header, a textured scene) and its fused
    mosaics, as find_mosaics makes them.  *times*: the stack time of each channel."""
    path = os.path.join(folder, name + ".raw")
    rng = np.random.default_rng(0)
    step = TILE - OVL
    scene = (rng.random((ny * step + OVL + 8, nx * step + OVL + 8)) * 4000).astype("<u2")
    stacks, blobs, off = [], [], 0
    for ci, ch in enumerate(chans):
        for iy in range(ny):
            for ix in range(nx):
                data = np.ascontiguousarray(scene[iy * step:iy * step + TILE, ix * step:ix * step + TILE]).tobytes()
                header = {"axis_names": ["xyz-Table X", "xyz-Table Y"] + (["PMT Z"] if chan_loop else []),
                          "axis_ints_3": [nx, ny] + ([len(chans)] if chan_loop else []),
                          "split_index": [ix, iy] + ([ci] if chan_loop else []),
                          "vectors": [[0, 0], [ix * step * PX, -iy * step * PX], [0, 0]]}
                stacks.append(stack(len(stacks), path, time=(times[ci] if times else "10:00:00"),
                                    channel=f"PMT:0:{ci + 1}:0", offset=off, header=header,
                                    source=f"PMT - PMT [{ch} - xyz-Table[{iy}] - xyz-Table[{ix}]] ",
                                    meta={"Measurement Mode": "Mosaic"}))
                blobs.append(data)
                off += len(data)
    with open(path, "wb") as f:
        f.write(b"".join(blobs))
    msr = FakeMSR(path, stacks)
    mosaics = mm.find_mosaics(msr)
    for m in mosaics:
        msr.stacks.append(m.stack)
    return msr, mosaics


class TestWriteOrRemove(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "old.ome.tif")
        with open(self.path, "wb") as f:
            f.write(b"old file")

    def tearDown(self):
        os.chmod(self.path, stat.S_IWRITE | stat.S_IREAD) if os.path.exists(self.path) else None
        self.dir.cleanup()

    def test_a_file_that_cannot_be_opened_stays(self):
        """0.8.3 removed an existing read-only file when writing over it failed (deleting depends on the folder)."""
        os.chmod(self.path, stat.S_IREAD)
        if os.access(self.path, os.W_OK):
            self.skipTest("running with rights that ignore a read-only file")
        with self.assertRaises(PermissionError):
            mr._write_or_remove(self.path, lambda fh: fh.write(b"new"))
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), b"old file")

    def test_a_failed_write_leaves_no_partial_file(self):
        def write(fh):
            fh.write(b"half")
            raise RuntimeError("disk full")
        with self.assertRaises(RuntimeError):
            mr._write_or_remove(self.path, write)
        self.assertFalse(os.path.exists(self.path))

    def test_export_group_onto_a_read_only_file(self):
        with tempfile.TemporaryDirectory() as d:
            msr, _ = mosaic_file(d)
            os.chmod(self.path, stat.S_IREAD)
            if os.access(self.path, os.W_OK):
                self.skipTest("running with rights that ignore a read-only file")
            with self.assertRaises(PermissionError):
                mr.export_group(msr, [msr.stacks[0], msr.stacks[2]], self.path)
            self.assertTrue(os.path.exists(self.path))
            out = os.path.join(d, "new.ome.tif")
            rec = mr.export_group(msr, [msr.stacks[0], msr.stacks[2]], out)   # and a normal save still works
            self.assertEqual(rec["axes"], "CYX")
            import tifffile
            with tifffile.TiffFile(out) as tf:
                self.assertEqual(tf.series[0].shape, (2, TILE, TILE))


class TestGrouping(unittest.TestCase):
    def test_an_axis_declared_on_one_channel_only(self):
        """Two channels of a script-driven z scan ('Python Ax'), the axis declared Z on one: two files (0.8.3
        grouped them and then refused to write either)."""
        kw = dict(sizes=(TILE, TILE, 5, 1), labels=("X", "Y", "Python Ax", "None"))
        a = stack(0, "x", channel="PMT:0:1:0", **kw)
        b = stack(1, "x", channel="PMT:0:2:0", **kw)
        self.assertEqual(len(mr.group_stacks([a, b])[0]), 1)   # both QYX: one image
        a.axis_as = {2: "Z"}
        self.assertEqual((a.axes, b.axes), ("ZYX", "QYX"))
        self.assertEqual(len(mr.group_stacks([a, b])[0]), 2)

    def test_geometry_mode(self):
        """--group geometry: equal stamps merge (as documented), and so do the channels of one scan stamped across a
        second (other detectors); a series of one detector a second apart stays apart (0.8.3 chained it)."""
        series = [stack(i, "x", time=f"12:00:0{i}", channel="CAM:0:0:0") for i in range(5)]
        self.assertEqual(len(mr.group_stacks(series, "geometry")[0]), 5)
        same = [stack(i, "x", time="12:00:00", channel="CAM:0:0:0") for i in range(3)]
        self.assertEqual(len(mr.group_stacks(same, "geometry")[0]), 1)
        scan = [stack(0, "x", time="19:01:56", channel="PMT:0:4:0"), stack(1, "x", time="19:01:55", channel="PMT:0:1:0"),
                stack(2, "x", time="19:01:56", channel="PMT:0:5:0")]
        for order in (scan, scan[::-1]):
            self.assertEqual([len(g) for g in mr.group_stacks(order, "geometry")[0]], [3])
            self.assertEqual([len(g) for g in mr.group_stacks(order)[0]], [3])

    def test_auto_mode_as_in_0_8_3(self):
        """Auto mode: other detectors within a second of a member merge (a scan written over two seconds, in any
        order); one detector's series stays apart (the detector check)."""
        st = [stack(i, "x", time=f"12:00:0{i}", channel=f"PMT:0:{i}:0") for i in range(3)]
        for order in (st, st[::-1], [st[1], st[0], st[2]]):
            self.assertEqual(sorted(sorted(m.index for m in g) for g in mr.group_stacks(order)[0]), [[0, 1, 2]])
        series = [stack(i, "x", time=f"12:00:0{i}", channel="CAM:0:0:0") for i in range(3)]
        self.assertEqual(len(mr.group_stacks(series)[0]), 3)

    def test_channels_of_one_scan_up_to_30_s(self):
        """The channel loop ('PMT Z') still merges the channels of one scan written seconds apart."""
        loop = lambda i: {"axis_names": ["PMT Z"], "axis_ints_3": [2], "split_index": [i]}  # noqa: E731
        a = stack(0, "x", time="12:00:00", channel="PMT:0:1:0", header=loop(0))
        b = stack(1, "x", time="12:00:03", channel="PMT:0:2:0", header=loop(1))
        self.assertEqual(len(mr.group_stacks([a, b])[0]), 1)
        b.header = {}
        self.assertEqual(len(mr.group_stacks([a, b])[0]), 2)


class TestMosaicExportGroups(unittest.TestCase):
    def setUp(self):
        import msr_viewer
        self.groups = msr_viewer._mosaic_export_groups
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def fused(self, **kw):
        msr, mosaics = mosaic_file(self.dir.name, **kw)
        self.assertEqual(len(mosaics), 2)
        return [(i, s) for i, s in enumerate(msr.stacks) if isinstance(s, mm.MosaicStack)], msr

    def test_channels_seconds_apart_by_the_channel_loop(self):
        """The fused channels of a mosaic go into one file whenever their tiles do: also when the channels were
        stamped 3 s apart (0.8.3: one file per channel, the tiles merged)."""
        fused, msr = self.fused(times=("10:00:01", "10:00:04"), chan_loop=True)
        self.assertEqual([len(g) for g in self.groups(fused)], [2])
        tiles = mr.group_stacks([s for s in msr.stacks if not s.virtual])[0]
        self.assertEqual([len(g) for g in tiles], [2, 2])

    def test_without_a_channel_loop_a_second(self):
        fused, _ = self.fused(times=("10:00:01", "10:00:02"))
        self.assertEqual([len(g) for g in self.groups(fused)], [2])
        fused, _ = self.fused(times=("10:00:01", "10:00:04"))
        self.assertEqual([len(g) for g in self.groups(fused)], [1, 1])

    def test_placed_otherwise(self):
        fused, _ = self.fused()
        fused[1][1].mosaic.set_orientation(mm.ORIENTATIONS[1])
        self.assertEqual([len(g) for g in self.groups(fused)], [1, 1])


class TestComposite(unittest.TestCase):
    def setUp(self):
        import msr_viewer
        self.mv = msr_viewer

    def test_colours_differ(self):
        """A channel that joins again (after being placed otherwise) gets a colour no other member has."""
        a, b, c = ("f", 0), ("f", 1), ("f", 2)
        win = self.win()
        names = [self.mv.MainWindow._member_color(win, k, [a, b, c]).name() for k in (a, b, c)]
        self.assertEqual(names, ["#ff0000", "#00ff00", "#0000ff"])   # a first composite: as before
        win = self.win()
        for k in (b, c):   # b and c first seen together, a stitched on its own
            self.mv.MainWindow._member_color(win, k, [b, c])
        names = [self.mv.MainWindow._member_color(win, k, [a, b, c]).name() for k in (a, b, c)]
        self.assertEqual(len(set(names)), 3, names)
        # coloured before, in other groups, both green: they differ when they meet
        green = self.mv.QtGui.QColor("#00ff00")
        win = self.win(comp_colors={a: self.mv.QtGui.QColor(green), c: self.mv.QtGui.QColor(green)})
        names = [self.mv.MainWindow._member_color(win, k, [a, c]).name() for k in (a, c)]
        self.assertEqual(len(set(names)), 2, names)
        # a colour the user picked stays; the automatic one moves
        win = self.win(comp_colors={b: self.mv.QtGui.QColor("#ff0000")}, picked={b})
        names = [self.mv.MainWindow._member_color(win, k, [a, b]).name() for k in (a, b)]
        self.assertEqual(names[1], "#ff0000")
        self.assertNotEqual(names[0], "#ff0000")

    def win(self, comp_colors=None, picked=()):
        w = types.SimpleNamespace(comp_colors=dict(comp_colors or {}), _comp_picked=set(picked))
        w._member_color = lambda k, members: self.mv.MainWindow._member_color(w, k, members)
        return w

    def test_one_channel_stays_ticked(self):
        """The ticked channels left out (placed otherwise): the stack shown is ticked, not an empty composite."""
        stacks = [types.SimpleNamespace(axes="ZYX", shape=(3, 8, 8), split_axes=[], source="", meta={},
                                        header={}) for _ in range(3)]
        win = types.SimpleNamespace(files={"f": types.SimpleNamespace(stacks=stacks)}, cur_key=("f", 1),
                                    comp_on={("f", 0): False, ("f", 1): False, ("f", 2): False},
                                    _mosaics_placed_otherwise=lambda: [])
        cands = self.mv.MainWindow._composite_candidates(win)
        self.assertEqual(len(cands), 3)
        self.assertTrue(win.comp_on[("f", 1)])
        self.assertFalse(win.comp_on[("f", 0)])


class TestMosaicLinks(unittest.TestCase):
    """The Mosaic tab's notice links (msr_stitch.MosaicPanel), three channels."""

    def setUp(self):
        _gl.app()
        import msr_stitch as ms
        self.ms = ms
        self.dir = tempfile.TemporaryDirectory()
        self.msr, self.mosaics = mosaic_file(self.dir.name, chans=("P_1", "P_6", "P_9"))
        self.panel = ms.MosaicPanel()

    def tearDown(self):
        self.panel.deleteLater()
        self.dir.cleanup()

    def show(self, m):
        self.panel.set_mosaic(m, self.mosaics, lambda: ())

    def test_place_like_keeps_an_orientation_of_its_own(self):
        """'Place P_6 like P_1 or P_9': clicking P_1 leaves P_9's own orientation (0.8.3 overwrote it)."""
        p1, p6, p9 = self.mosaics
        p1.set_orientation(mm.ORIENTATIONS[1])
        p9.set_orientation(mm.ORIENTATIONS[2])
        self.show(p6)
        links = re.findall(r"href='([^']+)'", self.panel.sync_note.text())
        self.assertEqual(sorted(links), ["take:0", "take:1"])
        self.panel._sync_link("take:0")
        self.assertTrue(p6.same_placement(p1))
        self.assertEqual(tuple(p9.orientation), tuple(mm.ORIENTATIONS[2]))

    def test_place_like_brings_a_channel_with_that_orientation(self):
        """A third channel already in src's orientation (not stitched) is placed like src too, as in 0.8.3: copying
        undoes nothing of its own."""
        p1, p6, p9 = self.mosaics
        o = mm.ORIENTATIONS[1]
        p1.set_registration(mm.register(p1, mm.RegistrationOptions(source="max"), o))
        p9.set_orientation(o)
        self.show(p6)
        self.assertIn("take:0", self.panel.sync_note.text())
        self.panel._sync_link("take:0")
        self.assertTrue(p6.same_placement(p1) and p9.same_placement(p1))

    def test_links_notify_when_all_are_placed(self):
        """The viewer hears of the changes when every channel is placed (no in-between groups)."""
        p1 = self.mosaics[0]
        p1.set_orientation(mm.ORIENTATIONS[1])
        self.show(p1)
        seen = []
        self.panel.changed.connect(lambda m: seen.append(all(x.same_placement(p1) for x in self.mosaics)))
        self.panel._apply_to_siblings()
        self.assertEqual(seen, [True, True])

    def test_apply_greyed_out_while_registering(self):
        """'Apply to all channels' is greyed out while a registration runs (0.8.3: clickable, the click lost):
        through the real _start and _finished, with a stand-in for the registration thread."""
        from PyQt5 import QtCore

        class Stub(QtCore.QObject):
            progress = QtCore.pyqtSignal(int, int, str)
            done = QtCore.pyqtSignal(object)
            failed = QtCore.pyqtSignal(str)
            finished = QtCore.pyqtSignal()

            def __init__(self, *args):
                super().__init__()
                self.running = False

            def start(self):
                self.running = True

            def isRunning(self):
                return self.running

            def cancel(self):
                self.running = False

        real = self.ms.RegisterThread
        self.ms.RegisterThread = Stub
        try:
            self.show(self.mosaics[0])
            self.assertTrue(self.panel.copy_all.isEnabled())
            self.panel._start(detect=False)
            self.assertFalse(self.panel.copy_all.isEnabled())
            self.panel._sync_controls()   # e.g. the shown channel changed while it runs
            self.assertFalse(self.panel.copy_all.isEnabled())
            self.panel.thread.running = False
            self.panel._finished()
            self.assertTrue(self.panel.copy_all.isEnabled())
        finally:
            self.ms.RegisterThread = real


if __name__ == "__main__":
    unittest.main()
