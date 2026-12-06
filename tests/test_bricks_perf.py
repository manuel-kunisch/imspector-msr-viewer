# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Frame times of one volume in one texture against the same volume as 4 bricks (a 2 x 2 atlas forced by a smaller
3D texture size), and the graphics memory of both.  Needs about 2.5 GB of RAM: run it on purpose,

    MSR_TEST_PERF=1 python -m unittest tests.test_bricks_perf -v

It prints the times; it fails only if bricks are much slower (1.5x) or take more memory than the shared voxels
(the textures' bytes, and on a Mac also the graphics memory of the process)."""
import os
import time
import unittest

import numpy as np

from tests import _gl

# (Z, Y, X) uint16, 1 GiB.  2047 voxels, so that the 2 x 2 bricks (strides of 1023 and one shared voxel) have
# slots of 1024: Apple's OpenGL pads a 16-bit 3D texture to multiples of 128 voxels in x and 64 in y (a 1025 x 1025
# texture takes 1.19x its size, bricks or not), and the comparison is about bricks, not that padding.
SHAPE = (128, 2047, 2047)
FRAME = 1024                       # output pixels per side
FRAMES = 10


@unittest.skipUnless(os.environ.get("MSR_TEST_PERF"), "set MSR_TEST_PERF=1 (allocates about 2.5 GB)")
class TestBrickFrameTimes(unittest.TestCase):
    def test_one_against_four_bricks(self):
        _gl.app()
        import msr_volume as mv
        import msr_volume_view as vv
        from PyQt5 import QtGui
        z, y, x = np.ogrid[0:SHAPE[0], 0:SHAPE[1], 0:SHAPE[2]]
        rng = np.random.default_rng(0)
        data = np.empty(SHAPE, np.uint16)
        for k in range(SHAPE[0]):   # plane by plane: no float copy of the whole volume
            plane = (np.sin(x[0, 0] / 37.0) * np.cos(y[0] / 53.0) * np.sin(k / 9.0 + 0.3)) ** 2 * 30000
            data[k] = plane + rng.integers(0, 4000, size=SHAPE[1:], dtype=np.uint16)
        vol = mv.Volume([mv._channel("c", data, None)], (0.1, 0.1, 0.3))
        off = vv.OffscreenRenderer()
        r, ctx = off.renderer, off.context
        real = r.max_3d
        chans = [mv.ChannelSettings(cmin=2000, cmax=30000, amin=6000, amax=34000, k_object=0.6, k_diffuse=0.6,
                                    k_specular=0.3)]
        rows, mem = [], {}
        try:
            self.assertTrue(ctx.makeCurrent(off.surface))
            fmt = QtGui.QOpenGLFramebufferObjectFormat()
            fmt.setInternalTextureFormat(vv.GL_RGBA8)
            fbo = QtGui.QOpenGLFramebufferObject(FRAME, FRAME, fmt)
            for label, max_dim in (("1 texture", real), ("4 bricks", 1025)):
                r.release_volume()
                r.max_3d = max_dim
                t0 = time.perf_counter()
                r.upload(vol)
                r.gl.glFinish()
                upload = time.perf_counter() - t0
                time.sleep(0.5)                              # the textures freed before are gone by now
                self.assertEqual(r._layouts[0].bricks, 1 if max_dim == real else 4)
                mem[label] = (_gl.graphics_bytes(), r.gpu_bytes())
                for what, algo, preset, lit in (("independent 3D", "independent", "3D", False),
                                                ("independent XY", "independent", "XY", False),
                                                ("max intensity 3D", "mip", "3D", False),
                                                ("lit 3D", "independent", "3D", True)):
                    chans[0].use_light = lit
                    st = mv.RenderSettings(algorithm=algo)
                    cam = mv.Camera()
                    cam.preset(preset, vol.extent, FRAME, FRAME)
                    r.prepare(chans, st, cam, vol)          # gradients (lit) before the framebuffer is bound
                    fbo.bind()
                    times = []
                    for _ in range(FRAMES + 2):
                        t0 = time.perf_counter()
                        r.draw(chans, st, cam, vol, FRAME, FRAME)
                        r.gl.glFinish()
                        times.append((time.perf_counter() - t0) * 1000.0)
                    fbo.release()
                    rows.append((label, what, float(np.median(times[2:])), float(min(times[2:])), upload))
            r.release_volume()
            r.max_3d = real
            fbo.release()
            ctx.doneCurrent()
        finally:
            off.release()
        print(f"\n{SHAPE[2]} x {SHAPE[1]} x {SHAPE[0]} uint16, {FRAME} x {FRAME} pixels, {r.info}")
        for label, what, med, best, upload in rows:
            print(f"  {label:10s} {what:17s} median {med:7.1f} ms   best {best:7.1f} ms   (upload {upload:.2f} s)")
        for label, (graphics, own) in mem.items():
            g = f"{graphics / 2 ** 30:.2f} GiB graphics (footprint), " if graphics is not None else ""
            print(f"  {label:10s} {g}{own / 2 ** 30:.3f} GiB of textures")
        by = {(lab, what): med for lab, what, med, _b, _u in rows}
        for what in {w for _l, w, *_ in rows}:
            self.assertLess(by[("4 bricks", what)], 1.5 * by[("1 texture", what)] + 2.0, what)
        self.assertLess(mem["4 bricks"][1], mem["1 texture"][1] * 1.01)
        if mem["1 texture"][0] is not None:
            self.assertLess(mem["4 bricks"][0], mem["1 texture"][0] * 1.02)


if __name__ == "__main__":
    unittest.main()
