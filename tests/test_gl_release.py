# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""GLRenderer.release_volume frees the textures at once (Apple's OpenGL frees a deleted texture only at the next
draw call: _flush_deletes), so the next volume's upload does not find the old one still in memory."""
import sys
import time
import unittest

import numpy as np

from tests import _gl


def _settled(read, ok, timeout=2.0):
    """read() until ok(value) or *timeout* s (the driver frees a texture shortly after the draw completes)."""
    t0 = time.time()
    v = read()
    while not ok(v) and time.time() - t0 < timeout:
        time.sleep(0.05)
        v = read()
    return v


class TestRelease(unittest.TestCase):
    def setUp(self):
        _gl.app()
        import msr_volume as mv
        import msr_volume_view as vv
        self.mv, self.vv = mv, vv
        self.off = vv.OffscreenRenderer()

    def tearDown(self):
        self.off.release()

    def _volume(self, seed: int, shape=(64, 1024, 1024)):
        data = np.random.default_rng(seed).integers(0, 65536, size=shape, dtype=np.uint16)
        return self.mv.Volume([self.mv._channel("c", data, None)], (0.1, 0.1, 0.2))

    def test_old_textures_freed_before_the_next_upload(self):
        mv = self.mv
        a, b = self._volume(1), self._volume(2)
        size = a.nbytes                                    # 128 MiB each
        chans = [mv.ChannelSettings(cmin=0, cmax=65535)]
        cam = mv.Camera()
        cam.fit(a.extent, 64, 64)
        self.off.render(a, chans, mv.RenderSettings(), cam, 64, 64)
        ctx = self.off.context
        self.assertTrue(ctx.makeCurrent(self.off.surface))
        try:
            before = _gl.graphics_bytes()
            self.off.renderer.upload(b)                     # release_volume (a), then b: no draw in between
            self.off.renderer.gl.glFinish()
            after = _settled(_gl.graphics_bytes, lambda v: v is None or v < before + size // 2)
            self.assertEqual(self.off.renderer.gl.glGetError(), 0)
        finally:
            ctx.doneCurrent()
        if after is not None:   # macOS: a's texture is gone, only b's is there (not a's + b's)
            self.assertLess(after, before + size // 2, f"graphics memory {before} -> {after}")
        img = self.off.render(b, chans, mv.RenderSettings(), cam, 64, 64)
        self.assertFalse(img.isNull())

    @unittest.skipUnless(sys.platform == "darwin", "Apple's OpenGL defers the release")
    def test_release_volume_returns_the_memory(self):
        mv = self.mv
        a = self._volume(3)
        chans = [mv.ChannelSettings(cmin=0, cmax=65535)]
        cam = mv.Camera()
        cam.fit(a.extent, 64, 64)
        self.off.render(a, chans, mv.RenderSettings(), cam, 64, 64)
        ctx = self.off.context
        self.assertTrue(ctx.makeCurrent(self.off.surface))
        try:
            before = _gl.graphics_bytes()
            self.off.renderer.release_volume()
            after = _settled(_gl.graphics_bytes, lambda v: v < before - a.nbytes // 2)
        finally:
            ctx.doneCurrent()
        self.assertLess(after, before - a.nbytes // 2, f"graphics memory {before} -> {after}")


class TestWidgetSwitch(unittest.TestCase):
    """VolumeView: another volume replaces the shown one inside paintGL (upload -> release_volume ->
    _flush_deletes): the widget's framebuffer is bound again and the frame equals the offscreen render."""

    def test_switch_volumes(self):
        app = _gl.app()
        import msr_volume as mv
        import msr_volume_view as vv
        from PyQt5 import QtWidgets

        def vol(seed):
            data = np.random.default_rng(seed).integers(0, 40000, size=(48, 96, 80), dtype=np.uint16)
            return mv.Volume([mv._channel("c", data, None)], (0.1, 0.1, 0.15))

        top = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(top)
        lay.setContentsMargins(0, 0, 0, 0)
        view = vv.VolumeView()
        lay.addWidget(view)
        top.resize(200, 160)
        top.show()
        app.processEvents()
        view.settings.show_box = view.settings.show_axes = view.settings.show_scalebar = False
        chans = [mv.ChannelSettings(cmin=0, cmax=40000)]
        off = vv.OffscreenRenderer()
        try:
            for seed in (1, 2, 3):
                v = vol(seed)
                view.set_volume(v, chans)
                img = view.grabFramebuffer()
                self.assertIsNone(view._upload_error)
                self.assertIsNone(view._draw_error)
                ref = off.render(v, chans, view.settings, view.camera, img.width(), img.height())
                a, b = _gl.image_array(img), _gl.image_array(ref)
                self.assertGreater(int(a.max()), 0, "a black frame after the switch")
                self.assertLessEqual(int(np.abs(a.astype(int) - b.astype(int)).max()), 1)
        finally:
            off.release()
            view.release()   # its textures, while its context can be made current
            top.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
