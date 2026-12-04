# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Bricks: a channel larger than the 3D texture size (GL_MAX_3D_TEXTURE_SIZE, 2048 on a Mac) is split into bricks
in one texture (msr_volume.BrickLayout).  The layouts and their atlas are checked in numpy against the channel; the
renderer, with a small texture size forced, against the same volume in one texture and against render_cpu."""
import os
import unittest

import numpy as np

from tests import _gl


def _blob_volume(shape, dtype=np.uint16, seed=3, n_channels=1):
    """Channels of a few blobs over noise: structure in every brick, edges inside and across bricks."""
    import msr_volume as mv
    rng = np.random.default_rng(seed)
    z, y, x = np.mgrid[0:shape[0], 0:shape[1], 0:shape[2]].astype(np.float32)
    channels = []
    for c in range(n_channels):
        a = np.zeros(shape, np.float32)
        for _ in range(6):
            cz, cy, cx = (rng.uniform(0, n) for n in shape)
            r = rng.uniform(0.12, 0.3) * np.array(shape, np.float32)
            a += np.exp(-(((z - cz) / r[0]) ** 2 + ((y - cy) / r[1]) ** 2 + ((x - cx) / r[2]) ** 2))
        a = a / a.max() + rng.uniform(0, 0.12, size=shape)
        if np.dtype(dtype) == np.uint16:
            data = (a * 40000).astype(np.uint16)
        elif np.dtype(dtype) == np.uint8:
            data = np.clip(a * 200, 0, 255).astype(np.uint8)
        else:
            data = (a * 3.0 - 0.5).astype(np.float32)
        channels.append(mv._channel(f"c{c}", data, None))
    return mv.Volume(channels, (0.2, 0.25, 0.6))


def _atlas(data, layout, max_bytes):
    """The atlas of *data* assembled from msr_volume.atlas_blocks (NaN where a block wrote nothing)."""
    import msr_volume as mv
    atlas = np.full(layout.atlas_shape + data.shape[3:], np.nan, np.float64)
    for (x, y, z), block in mv.atlas_blocks(data, layout, max_bytes):
        assert block.flags.c_contiguous
        d, h, w = block.shape[:3]
        atlas[z:z + d, y:y + h, x:x + w] = block
    return atlas


class TestLayout(unittest.TestCase):
    """brick_layout, atlas_blocks and atlas_coords in numpy."""

    SHAPES = [((100, 2900, 2900), 2048), ((600, 2100, 2100), 2048), ((1100, 2000, 3000), 2048),
              ((5000, 512, 512), 2048), ((64, 8000, 8000), 2048), ((1, 16384, 16384), 2048),
              ((24, 160, 300), 128), ((16, 150, 300), 128), ((300, 40, 30), 80), ((7, 9, 130), 24)]

    def test_layouts_fit_and_cover(self):
        import msr_volume as mv
        for shape, m in self.SHAPES:
            lay = mv.brick_layout(shape, m)
            self.assertIsNotNone(lay, shape)
            self.assertFalse(lay.single)
            self.assertLessEqual(max(lay.atlas_shape), m, shape)
            self.assertGreaterEqual(lay.grid[0] * lay.grid[1] * lay.grid[2], lay.bricks)
            n = (shape[2], shape[1], shape[0])
            for a in range(3):   # every voxel in a brick; bricks share exactly one voxel; no empty brick
                k = lay.count[a]
                if k == 1:
                    self.assertEqual((lay.stride[a], lay.slot[a]), (n[a], n[a]))
                    continue
                self.assertEqual(lay.slot[a], lay.stride[a] + 1)
                self.assertGreaterEqual((k - 1) * lay.stride[a] + lay.slot[a], n[a])
                self.assertLess((k - 1) * lay.stride[a], n[a] - 1)
            # the texture holds the channel, the shared voxels and little padding
            vox = shape[0] * shape[1] * shape[2]
            self.assertGreaterEqual(lay.atlas_voxels, vox)
            self.assertLess(lay.atlas_voxels, vox * (1.05 if m >= 2048 else 1.4), shape)
            self.assertEqual(mv.texture_voxels(shape, m), lay.atlas_voxels)

    def test_single_and_too_large(self):
        import msr_volume as mv
        lay = mv.brick_layout((2000, 2048, 2048), 2048)
        self.assertTrue(lay.single)
        self.assertEqual(lay.atlas_shape, (2000, 2048, 2048))
        self.assertIsNone(mv.brick_layout((2049, 2048, 2048), 2048))    # more voxels than any texture holds
        self.assertIsNone(mv.brick_layout((10, 10, 600), 8))
        self.assertFalse(mv.textures_fit((10, 10, 600), 8))
        self.assertIsNone(mv.texture_voxels((10, 10, 600), 8))

    def test_atlas_reads_like_the_channel(self):
        """_trilinear of the atlas at atlas_coords(p) = _trilinear of the channel at p: random points, the
        brick boundaries (exactly, and a hair to either side), the edges and points outside the box."""
        import msr_volume as mv
        rng = np.random.default_rng(7)
        cases = [((24, 160, 300), 128, np.uint16), ((16, 150, 300), 128, np.float32), ((300, 40, 30), 80, np.uint8),
                 ((7, 9, 130), 24, np.uint16), ((33, 70, 50), 56, np.float32)]
        for shape, m, dtype in cases:
            lay = mv.brick_layout(shape, m)
            data = (rng.random(shape) * (60000 if dtype == np.uint16 else 250 if dtype == np.uint8 else 1)
                    ).astype(dtype)
            atlas = _atlas(data, lay, max_bytes=3000)           # small blocks: several per slot
            self.assertFalse(np.isnan(atlas).any(), f"{shape}: voxels of the atlas left unwritten")
            n = np.array([shape[2], shape[1], shape[0]], np.float64)
            pts = [rng.uniform(-0.05, 1.05, size=(4000, 3))]
            for a in range(3):   # exact brick boundaries and a hair beside them, along each axis
                for b in range(1, lay.count[a] + 1):
                    for eps in (0.0, 1e-7, -1e-7, 0.5, -0.5):
                        p = rng.uniform(0, 1, size=(40, 3))
                        p[:, a] = (min(b * lay.stride[a], n[a] - 1) + eps + 0.5) / n[a]
                        pts.append(p)
            pts.append(np.array([[0, 0, 0], [1, 1, 1], [0.5 / n[0], 0.5 / n[1], 0.5 / n[2]],
                                 [1 - 0.5 / n[0], 1 - 0.5 / n[1], 1 - 0.5 / n[2]]], np.float64))
            p = np.concatenate(pts)
            want = mv._trilinear(data.reshape(-1), shape, p)
            got = mv._trilinear(atlas.reshape(-1), lay.atlas_shape, mv.atlas_coords(lay, p))
            scale = float(np.abs(data).max()) or 1.0
            self.assertLess(float(np.abs(got - want).max()) / scale, 1e-9, f"{shape} at max_dim {m}")

    def test_gradient_atlas(self):
        """(Z, Y, X, 4) uint8 (the lighting gradients) go into an atlas the same way, per component."""
        import msr_volume as mv
        g = np.random.default_rng(2).integers(0, 256, size=(12, 80, 150, 4), dtype=np.uint8)
        lay = mv.brick_layout(g.shape[:3], 64)
        atlas = _atlas(g, lay, max_bytes=10000)
        self.assertFalse(np.isnan(atlas).any())
        p = np.random.default_rng(3).uniform(0, 1, size=(3000, 3))
        q = mv.atlas_coords(lay, p)
        for k in range(4):
            want = mv._trilinear(g[..., k].reshape(-1), g.shape[:3], p)
            got = mv._trilinear(np.ascontiguousarray(atlas[..., k]).reshape(-1), lay.atlas_shape, q)
            self.assertLess(float(np.abs(got - want).max()), 1e-9)


class _Stack:
    """The parts of an msr_reader.DataStack that stack_factors and load_volume use."""

    def __init__(self, data, voxel=(0.1, 0.1, 0.1)):
        self.data, self.axes, self.shape, self.dtype = data, "ZYX", data.shape, data.dtype
        self._steps = dict(zip("XYZ", voxel))

    def step(self, letter):
        return self._steps.get(letter)

    def axis_info(self, letter):
        return {"unit": "µm", "length": self._steps[letter] * self.shape["ZYX".index(letter)]}

    def asarray(self):
        return self.data


class _ShapeOnly(_Stack):
    def __init__(self, shape, voxel=(0.1, 0.1, 0.1)):
        self.data, self.axes, self.shape, self.dtype = None, "ZYX", tuple(shape), np.dtype(np.uint16)
        self._steps = dict(zip("XYZ", voxel))


class TestFactors(unittest.TestCase):
    """With bricks the texture side no longer bins the volume; without them nothing changed."""

    def test_full_keeps_every_voxel(self):
        import msr_volume as mv
        s = _ShapeOnly((100, 2900, 2900))
        self.assertEqual(mv.stack_factors(s, "full", 2048), (2, 2, 1))              # as before: averaged down
        self.assertEqual(mv.stack_factors(s, "full", 2048, bricks=True), (1, 1, 1))
        self.assertEqual(mv.stack_factors(s, "half", 2048, bricks=True)[:2], (2, 2))
        deep = _ShapeOnly((3000, 512, 512))
        self.assertEqual(mv.stack_factors(deep, "full", 2048), (1, 1, 2))
        self.assertEqual(mv.stack_factors(deep, "full", 2048, bricks=True), (1, 1, 1))
        # more voxels than one texture holds: binned until the bricks fit
        huge = _ShapeOnly((2100, 2100, 2100))
        f = mv.stack_factors(huge, "full", 2048, bricks=True)
        self.assertTrue(mv.textures_fit((-(-2100 // f[2]), -(-2100 // f[1]), -(-2100 // f[0])), 2048), f)

    def test_auto(self):
        import msr_volume as mv
        self.assertEqual(mv.choose_factors((4, 4000, 4000), (0.1, 0.1, 0.1), 2048), (2, 2, 1))
        self.assertEqual(mv.choose_factors((4, 4000, 4000), (0.1, 0.1, 0.1), 2048, bricks=True), (1, 1, 1))
        # the budget still bins (Auto keeps <= 64 M voxels)
        self.assertEqual(mv.choose_factors((100, 2900, 2900), (0.1, 0.1, 0.1), 2048, bricks=True),
                         mv.choose_factors((100, 2900, 2900), (0.1, 0.1, 0.1), 2048))

    def test_cap_counts_the_overlap(self):
        import msr_volume as mv
        shape = (100, 2900, 2900)
        vox = 100 * 2900 * 2900
        lay = mv.brick_layout(shape, 2048)
        self.assertGreater(lay.atlas_voxels, vox)
        self.assertEqual(mv.cap_factors(shape, (1, 1, 1), 1, vox, vox), ((1, 1, 1), False))   # voxels only
        f, capped = mv.cap_factors(shape, (1, 1, 1), 1, vox, vox, max_dim=2048)               # + shared voxels
        self.assertTrue(capped)
        self.assertNotEqual(f, (1, 1, 1))
        self.assertEqual(mv.cap_factors(shape, (1, 1, 1), 1, lay.atlas_voxels, lay.atlas_voxels, max_dim=2048),
                         ((1, 1, 1), False))
        # the limit in bytes: per_voxel bytes times texture voxels
        per, _total = mv.limit_voxels(lay.atlas_voxels * (2 + mv.LIGHT_BYTES_PER_VOXEL), [np.uint16])
        self.assertEqual(mv.cap_factors(shape, (1, 1, 1), 1, per, per, max_dim=2048)[0], (1, 1, 1))
        per, _total = mv.limit_voxels(vox * (2 + mv.LIGHT_BYTES_PER_VOXEL), [np.uint16])
        self.assertTrue(mv.cap_factors(shape, (1, 1, 1), 1, per, per, max_dim=2048)[1])

    def test_load_volume(self):
        import msr_volume as mv
        data = np.random.default_rng(1).integers(0, 1000, size=(6, 50, 90), dtype=np.uint16)
        v = mv.load_volume([("c", _Stack(data), None)], (0,), max_dim=40)
        self.assertEqual(v.factor, (3, 3, 1))                       # 90 / 40: averaged down, as before
        v = mv.load_volume([("c", _Stack(data), None)], (0,), max_dim=40, bricks=True)
        self.assertEqual(v.factor, (1, 1, 1))
        np.testing.assert_array_equal(v.channels[0].data, data)
        lay = mv.brick_layout(data.shape, 40)
        v = mv.load_volume([("c", _Stack(data), None)], (0,), max_dim=40, bricks=True,
                           limit_bytes=int(data.size * (2 + mv.LIGHT_BYTES_PER_VOXEL)))
        self.assertNotEqual(v.factor, (1, 1, 1))                    # the shared voxels do not fit the limit
        self.assertIn("capped", v.note)
        v = mv.load_volume([("c", _Stack(data), None)], (0,), max_dim=40, bricks=True,
                           limit_bytes=int(lay.atlas_voxels * (2 + mv.LIGHT_BYTES_PER_VOXEL)) + 1)
        self.assertEqual(v.factor, (1, 1, 1))


class TestShaderSource(unittest.TestCase):
    def test_unbricked_source_unchanged(self):
        """Without bricks the ray caster and the shadow pass are generated as before (no brick code)."""
        import msr_volume_view as vv
        for algo in ("independent", "combined", "mip", "minip", "mean"):
            for lit in ((), (True, False)):
                a = vv.fragment_source(2, algo, ranged=True, lit=lit, shadow=bool(lit), cropped=True)
                self.assertEqual(a, vv.fragment_source(2, algo, ranged=True, lit=lit, shadow=bool(lit), cropped=True,
                                                       bricks=(False, False)))
                self.assertNotIn("brick", a)
                b = vv.fragment_source(2, algo, ranged=True, lit=lit, shadow=bool(lit), cropped=True,
                                       bricks=(True, True))
                self.assertIn("vec3 pa = vbrick(p);", b)
                self.assertNotIn("textureLod(u_vol0, p,", b)
                self.assertEqual("gbrick(p * u_gtex)" in b, bool(lit) and algo not in ("mip", "minip", "mean"))
        self.assertNotIn("brick", vv.shadow_source(2, cropped=True))
        self.assertIn("vbrick(p)", vv.shadow_source(2, cropped=True, bricked=True))


class TestBrickedRendering(unittest.TestCase):
    """The renderer with a small 3D texture size forced: bricked = one texture = render_cpu."""

    SIZE = 96

    @classmethod
    def setUpClass(cls):
        _gl.app()
        import msr_volume as mv
        import msr_volume_view as vv
        cls.mv, cls.vv = mv, vv
        cls.off = vv.OffscreenRenderer()
        cls.real_max = cls.off.renderer.max_3d

    @classmethod
    def tearDownClass(cls):
        cls.off.release()

    def _render(self, volume, chans, settings, cam, max_dim):
        r, ctx = self.off.renderer, self.off.context
        self.assertTrue(ctx.makeCurrent(self.off.surface))
        try:
            r.release_volume()
            r.max_3d = max_dim
        finally:
            ctx.doneCurrent()
        img = _gl.image_array(self.off.render(volume, chans, settings, cam, self.SIZE, self.SIZE))
        return img, r._layouts[0], (r._grads[0][2] if 0 in r._grads else None)

    def _compare(self, volume, chans, settings, cam, max_dim, what, cpu=True, want_bricked_grads=None):
        single, lay1, _ = self._render(volume, chans, settings, cam, self.real_max)
        bricked, lay, glay = self._render(volume, chans, settings, cam, max_dim)
        self.assertTrue(lay1.single)
        self.assertFalse(lay.single, f"{what}: not bricked at {max_dim}")
        if want_bricked_grads is not None:
            self.assertIsNotNone(glay, what)
            self.assertEqual(not glay.single, want_bricked_grads, what)
        self.assertGreater(int(single.max()), 20, f"{what}: nothing drawn")
        d = np.abs(single.astype(int) - bricked.astype(int))
        self.assertLessEqual(int(d.max()), 1, f"{what}: bricked differs from one texture by {int(d.max())}")
        self.assertLess(float(d.mean()), 0.01, what)
        if cpu:   # as close to the reference as one texture is
            ref = self.mv.render_cpu(volume, chans, settings, cam, self.SIZE, self.SIZE).astype(int)
            e1, e2 = np.abs(single.astype(int) - ref), np.abs(bricked.astype(int) - ref)
            self.assertLessEqual(int(e2.max()), max(int(e1.max()), 2), f"{what}: vs render_cpu")
            self.assertLessEqual(float(e2.mean()), float(e1.mean()) + 0.01, f"{what}: vs render_cpu")
        return single, bricked

    def _scene(self, volume, algo="independent", **kw):
        mv = self.mv
        n = len(volume.channels)
        chans = []
        for c, vc in enumerate(volume.channels):
            lo, hi = vc.window
            cs = mv.ChannelSettings(cmin=lo, cmax=hi, amin=lo + 0.1 * (hi - lo), amax=hi, weight=1.0,
                                    alpha_linked=False, k_object=0.6, k_diffuse=0.7, k_specular=0.4,
                                    color=((1.0, 0.3, 0.25), (0.25, 0.8, 1.0), (0.5, 1.0, 0.3))[c % 3])
            chans.append(cs)
        st = mv.RenderSettings(algorithm=algo, **kw)
        cam = mv.Camera()
        cam.preset("3D", volume.extent, self.SIZE, self.SIZE)
        cam.zoom = 1.3
        return chans[:n], st, cam

    def test_algorithms(self):
        v = _blob_volume((24, 160, 300))
        for algo in self.mv.ALGORITHMS:
            chans, st, cam = self._scene(v, algo)
            self._compare(v, chans, st, cam, 128, f"{algo} (2D slot grid)")
            self._compare(v, chans, st, cam, 200, f"{algo} (stacked along z)", cpu=False)

    def test_views_along_the_axes(self):
        """Rays along x, y and z cross every brick boundary head-on."""
        v = _blob_volume((24, 160, 300))
        for preset in ("XY", "XZ", "YZ"):
            chans, st, cam = self._scene(v, "mip")
            cam.preset(preset, v.extent, self.SIZE, self.SIZE)
            self._compare(v, chans, st, cam, 128, f"mip {preset}", cpu=False)
            chans, st, cam = self._scene(v)
            cam.preset(preset, v.extent, self.SIZE, self.SIZE)
            cam.zoom = 3.0      # the middle of the volume, where the bricks meet
            self._compare(v, chans, st, cam, 128, f"independent {preset} zoomed", cpu=False)

    def test_lighting_and_shadows(self):
        v = _blob_volume((24, 160, 300))
        chans, st, cam = self._scene(v)
        for cs in chans:
            cs.use_light = True
        # gradients 12 x 80 x 150: bricked at 128 too, in one texture at 200
        self._compare(v, chans, st, cam, 128, "lit, gradients bricked", want_bricked_grads=True)
        self._compare(v, chans, st, cam, 200, "lit, gradients in one texture", cpu=False, want_bricked_grads=False)
        st.shadows = True
        st.shadow_strength = 0.8
        self._compare(v, chans, st, cam, 128, "lit with shadows", want_bricked_grads=True)

    def test_channels_crop_and_ranges(self):
        mv = self.mv
        v = _blob_volume((24, 160, 300), n_channels=2)
        chans, st, cam = self._scene(v, "combined")
        self._compare(v, chans, st, cam, 128, "2 channels combined")
        chans[1].crop = (0.3, 0.9, 0.0, 0.7, 0.1, 1.0)     # its own box: the ranged ray caster
        chans[0].near = -5.0
        self._compare(v, chans, st, cam, 128, "2 channels, ranged")
        st.crop_box = mv.CropBox.make((0.5, -1.0, 0.2), (40.0, 25.0, 9.0), mv._rot_z(25.0) @ mv._rot_x(10.0))
        self._compare(v, chans, st, cam, 128, "2 channels, ranged, crop box")
        for cs in chans:
            cs.use_light = True
        st.shadows = True
        self._compare(v, chans, st, cam, 128, "2 channels, ranged, crop box, lit, shadows", cpu=False)

    def test_z_cut(self):
        """A deep stack: the bricks cut z (and the lit channel's gradients too), slots side by side in x and y."""
        mv = self.mv
        v = _blob_volume((300, 40, 30), seed=9)
        self.assertEqual(mv.brick_layout((300, 40, 30), 80).count[2], 4)
        self.assertGreater(mv.brick_layout((150, 20, 15), 80).count[2], 1)
        for algo in ("independent", "mip"):
            chans, st, cam = self._scene(v, algo)
            self._compare(v, chans, st, cam, 80, f"{algo}, z cut")
        chans, st, cam = self._scene(v)
        cam.preset("XZ", v.extent, self.SIZE, self.SIZE)
        for cs in chans:
            cs.use_light = True
        st.shadows = True
        self._compare(v, chans, st, cam, 80, "lit with shadows, z cut", want_bricked_grads=True)
        v.z_fraction = 0.93
        chans, st, cam = self._scene(v, "mip")
        cam.preset("XZ", v.extent, self.SIZE, self.SIZE)
        self._compare(v, chans, st, cam, 80, "mip XZ, z cut, z_fraction 0.93", cpu=False)

    def test_failed_upload_frees_the_atlas(self):
        """An exception while the bricks are uploaded (a MemoryError of a block) deletes the texture at once, in
        the context that holds it, and leaves no volume behind."""
        import msr_volume_view as vv
        v = _blob_volume((24, 160, 300))
        r, ctx = self.off.renderer, self.off.context
        orig = vv.atlas_blocks

        def failing(data, layout, *a, **k):
            for i, item in enumerate(orig(data, layout, *a, **k)):
                if i == 3:
                    raise MemoryError("simulated")
                yield item

        made = []
        real_tex = vv.QtGui.QOpenGLTexture

        class Recorder(real_tex):
            def __init__(self, *a):
                super().__init__(*a)
                made.append(self)

        self.assertTrue(ctx.makeCurrent(self.off.surface))
        try:
            r.release_volume()
            r.max_3d = 128
            vv.atlas_blocks, vv.QtGui.QOpenGLTexture = failing, Recorder
            with self.assertRaises(MemoryError):
                r.upload(v)
        finally:
            vv.atlas_blocks, vv.QtGui.QOpenGLTexture = orig, real_tex
            r.max_3d = self.real_max
            ctx.doneCurrent()
        self.assertEqual(len(made), 1)
        self.assertFalse(made[0].isCreated(), "the half-filled atlas is still there")
        self.assertEqual((r._textures, r.gpu_bytes()), ([], 0))

    def test_data_types(self):
        for dtype in (np.uint8, np.float32):
            v = _blob_volume((16, 150, 300), dtype=dtype, seed=5)
            chans, st, cam = self._scene(v)
            self._compare(v, chans, st, cam, 128, f"{np.dtype(dtype).name}")

    def test_z_fraction_and_scale(self):
        """A partly filled last block of planes (z_fraction) and a stretched z: texture space as before."""
        v = _blob_volume((24, 160, 300))
        v.z_fraction, v.z_scale = 0.9, 2.0
        chans, st, cam = self._scene(v)
        self._compare(v, chans, st, cam, 128, "z_fraction 0.9, z_scale 2")

    def test_memory_and_errors(self):
        mv = self.mv
        v = _blob_volume((24, 160, 300))
        chans, st, cam = self._scene(v)
        for cs in chans:
            cs.use_light = True
        self._render(v, chans, st, cam, 128)
        r = self.off.renderer
        lay = mv.brick_layout((24, 160, 300), 128)
        glay = mv.brick_layout((12, 80, 150), 128)
        self.assertEqual(r.gpu_bytes(), lay.atlas_voxels * 2 + glay.atlas_voxels * 4)
        self.assertTrue(self.off.context.makeCurrent(self.off.surface))
        try:
            r.release_volume()
            r.max_3d = 8                           # 300 x 160 x 24 cannot be packed into 8 x 8 x 8
            with self.assertRaises(RuntimeError) as cm:
                r.upload(v)
            self.assertIn("not even as bricks", str(cm.exception))
            self.assertEqual(r._textures, [])
            self.assertEqual(r.gpu_bytes(), 0)
        finally:
            r.max_3d = self.real_max
            self.off.context.doneCurrent()


if __name__ == "__main__":
    unittest.main()
