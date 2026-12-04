# SPDX-License-Identifier: MIT AND BSD-2-Clause
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE). Portions derived from 3Dscript,
# Copyright (c) 2016, Benjamin Schmid (BSD 2-Clause License, see THIRD_PARTY_NOTICES.md).
"""
msr_volume.py -- volume rendering core of the 3D view (numpy only, no Qt).

A port of the renderer of the Fiji plugin 3Dscript (B. Schmid et al., "3Dscript:
animating 3D/4D microscopy data using a natural-language-based syntax", Nature
Methods 16:278-280, 2019; https://github.com/bene51/3Dscript), without the
animation language.  Orthographic ray casting with per-channel transfer functions
(intensity min/max/gamma for the colour, the same for the opacity), front-to-back
compositing ("independent transparency", "combined transparency") or a maximum,
minimum or mean intensity projection along the ray, an oblique crop box (CropBox),
opacity correction for the sampling distance, and 3Dscript's
mouse interaction (drag rotates about the screen axes, shift-drag moves, the wheel
zooms about the cursor).

This module holds everything that is independent of Qt and OpenGL:

* the settings (ChannelSettings, RenderSettings) and the camera (Camera),
* the volume (Volume, VolumeChannel) and how it is read from image stacks, with
  downsampling to a GPU texture budget (load_volume),
* the ray geometry shared by the GLSL shader and the numpy reference renderer
  (ray_setup, channel_range), the overlay geometry (box_edges, axes_tripod,
  scalebar_geometry),
* render_cpu: the reference renderer (slow; tests and fallback).

The OpenGL widget is msr_volume_view.py, the controls are msr_volume_panel.py.

Portions are derived from 3Dscript, Copyright (c) 2016, Benjamin Schmid, under the
BSD 2-Clause License; see THIRD_PARTY_NOTICES.md for the full license text.

Conventions
-----------
* Arrays are (Z, Y, X), C order.  Voxel (x, y, z) is data[z, y, x].
* Model space: physical units (µm, z times Volume.z_scale), origin at the centre
  of the volume box, +x = increasing column, +y = increasing row (down in the 2D
  view), +z = increasing plane index.  The box spans +-extent/2.
* Texture space: u = (x + 0.5) / W, v = (y + 0.5) / H, w = (z + 0.5) / D; the
  volume box is [0, 1]^3 (z: [0, z_fraction] when the last block of binned planes
  is partly filled).  Crop boxes are fractions of the volume box.
* Screen space (3Dscript's output space): x right, y down, z into the screen,
  orthographic.  S = zoom * R @ P + (pan_x, pan_y, 0) for a model point P (µm), so
  rotations are about the volume centre and the pan is in screen µm at zoom 1.
* Output pixels: (px, py) with row 0 at the top; the centre of pixel (col, row) is
  (col + 0.5, row + 0.5).  S.xy = ((px, py) - (w, h) / 2) * base_um_per_px(w, h).
  At zoom 1 the whole box fits the window at any rotation.
"""

from __future__ import annotations

import functools
import itertools
import math
import threading
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import numpy as np

# rendering algorithms: 3Dscript's, in the order of its combo box, then the minimum and mean intensity projections
ALGORITHMS = ("independent", "combined", "mip", "minip", "mean")
ALGORITHM_LABELS = {
    "independent": "Independent transparency",
    "combined": "Combined transparency",
    "mip": "Maximum intensity",
    "minip": "Minimum intensity",
    "mean": "Mean intensity",
}
PROJECTIONS = ("mip", "minip", "mean")   # projections along the ray: no depth, so no lighting or shadows
# view presets of Camera.preset
PRESETS = ("3D", "XY", "XZ", "YZ")
# scale bar positions, in the order of 3Dscript's ordinals (Scalebar.Position): "object - *" is a bar of
# three legs along the box edges from that corner, "view - *" a bar in the plane of the screen
SCALEBAR_POSITIONS = ("object - lower left front", "object - lower right front", "object - upper left front",
                      "object - upper right front", "object - lower left back", "object - lower right back",
                      "object - upper left back", "object - upper right back", "view - lower left",
                      "view - lower right", "view - upper left", "view - upper right")
SCALEBAR_DEFAULT = "view - lower left"
# what the 3D view renders while it changes (VolumeView.set_preview)
PREVIEW_MODES = ("fast", "smooth", "full")
PREVIEW_LABELS = {"fast": "Fast (z planes may show)", "smooth": "Smooth", "full": "Full quality"}
RESOLUTIONS = ("auto", "full", "half", "quarter")   # resolution modes of the 3D tab (stack_factors)
MAX_CHANNELS = 8                # channels rendered at once (one 3D texture each)
DEFAULT_BUDGET = 64 * 2 ** 20    # voxels per channel in the GPU texture
DEFAULT_MAX_DIM = 2048           # texture side cap until the GL limit is known
BRICK_CUTS = 8                   # brick counts per axis that brick_layout tries beyond the fewest (packing)
ATLAS_SLAB_BYTES = 64 * 2 ** 20  # bytes per block of a bricked upload (atlas_blocks)
FIT_MARGIN = 0.9                 # fraction of min(w, h) the box diagonal fills at zoom 1
ROT_SPEED = 0.7                  # degrees per dragged pixel (3Dscript)
WHEEL_STEP = 1.2                 # zoom factor per wheel notch
ZOOM_RANGE = (0.05, 50.0)        # zoom limits of the interaction
PRESET_3D = (-25.0, -60.0)       # rotate_by() angles of the "3D" preset from identity
SATURATED = 0.99                 # accumulated opacity at which a ray stops (3Dscript)
TF_EPS = 1e-12                   # smallest transfer-function window (max - min)
MAX_RAY_STEPS = 65536            # safety cap on the samples per ray (a 16384^3 box at 2 samples per voxel needs 56756)
MAX_VOXELS_CHANNEL = 512 * 2 ** 20   # the fixed cap of earlier versions, per channel ... (load_volume without
MAX_VOXELS_TOTAL = 2 ** 30           # ... a memory limit; 2 GiB of uint16 in all)
# memory limit of a loaded volume (memory_limit): bytes of its textures, gradients included
GPU_FREE_SHARE = 0.85            # of the free graphics memory (frame buffers, other programs, what the driver pads)
RAM_FREE_SHARE = 0.7             # of the available RAM, for the CPU copy of the volume (and the GPU copy: shared memory)
FALLBACK_LIMIT_BYTES = 2 * 10 ** 9   # graphics memory that cannot be read and is not shared with the RAM
SOFTWARE_LIMIT_BYTES = 500 * 10 ** 6  # software OpenGL (llvmpipe): slow, and its textures stop near 1 GB each
MIN_LIMIT_BYTES = 250 * 10 ** 6      # never less (the volume is binned; a tiny limit would show nothing useful)
LIGHT_BYTES_PER_VOXEL = 0.5      # a lit channel's gradient texture: RGBA8 at half resolution in x, y and z
_CHUNK = 1 << 22                 # voxels per step of the histogram and NaN passes (bounded temporaries)
# lighting (3Dscript's model) and shadows (not in 3Dscript)
LIGHT_FRAMES = ("view", "sample")   # the light keeps its place on the screen / turns with the sample
LIGHT_FRAME_LABELS = {"view": "Fixed to the view", "sample": "Turns with the sample"}
_S3 = 1.0 / math.sqrt(3.0)
LIGHT_FROM_DEFAULT = (-_S3, -_S3, -_S3)   # towards the light, screen axes: 3Dscript's light travels along (1, 1, 1)
LIGHT_EPS = 1e-6                 # shorter gradients have no direction (no light)
GRADIENT_SLAB_VOXELS = 1 << 21   # half-resolution voxels per step of gradient_volume (bounded temporaries)
SHADOW_GRID = 128                # cells per side of the shadow volume at most (half the data grid below that)
SHADOW_STEP = 2.0                # data voxels per step of the march towards the light
SHADOW_MAX_STEPS = 4096          # cap on the steps of one march
SHADOW_T_MIN = 1.0 / 512.0       # a march stops below this transmittance
SHADOW_BIAS = 1.0                # steps a march skips first: a surface does not shadow itself
SHADOW_OFFSET = 1.5              # a lookup moves this many shadow cells (their extent along the normal) outwards
MIN_CROP_UM = 1e-3               # smallest edge of a crop box (model µm)
# a crop box is kept for a volume whose extent differs by up to this much (the same stack loaded at another
# resolution: binning rounds the extent up to whole binned voxels), as the view is kept
CROP_KEEP_RTOL = 0.02


# -----------------------------------------------------------------------------
# settings
# -----------------------------------------------------------------------------

@dataclass
class ChannelSettings:
    """Rendering settings of one channel (3Dscript's per-channel properties).

    All intensities are raw data values.  The opacity window follows the colour
    window while alpha_linked (like 3Dscript's start state).  crop is this
    channel's bounding box (fractions of the volume box, intersected with
    RenderSettings.crop); near / far clip it in depth: model µm along the viewing
    direction from the volume centre, negative towards the viewer (3Dscript's front
    and back clipping).

    Lighting (3Dscript's): with use_light, the colour of a ray becomes
    ko * colour + (kd * max(0, L.N) + ks * max(0, H.N)^shininess) * tint, N the
    opacity-weighted sum of the normalized intensity gradients along the ray
    (light_coefficients, light_tint, render_cpu).  light_weight is 3Dscript's
    "lighting" value: 1 lit, 0 unlit, in between a blend (scripts).
    """
    name: str = ""
    color: tuple[float, float, float] = (1.0, 1.0, 1.0)   # 0..1, used when lut is None
    lut: str | None = None       # msr_widgets.LUTS key of a non-ramp table (Fire, Viridis, HiLo, Inverted)
    visible: bool = True
    weight: float = 1.0          # 0..1, 3Dscript's channel weight
    cmin: float = 0.0            # colour (intensity) transfer function
    cmax: float = 1.0
    cgamma: float = 1.0
    amin: float = 0.0            # opacity transfer function
    amax: float = 1.0
    agamma: float = 2.0
    alpha_linked: bool = True    # amin/amax follow cmin/cmax
    use_light: bool = False      # lighting (3Dscript's model; light direction and shadows: RenderSettings)
    k_object: float = 1.0        # 3Dscript's "object light": the share of the unlit colour
    k_diffuse: float = 0.0       # "diffuse light"
    k_specular: float = 0.0      # "specular light"
    shininess: float = 5.0
    light_weight: float = 1.0    # 3Dscript's "lighting" value while use_light: 0..1 blends from unlit to lit
    crop: tuple[float, float, float, float, float, float] = (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)  # x0 x1 y0 y1 z0 z1
    near: float | None = None    # front clipping depth (µm), None: none
    far: float | None = None     # back clipping depth (µm), None: none
    key: Any = None              # the caller's identifier of the source stack

    def set_window(self, lo: float, hi: float) -> None:
        """Set the colour window (and the opacity window while it is linked)."""
        self.cmin, self.cmax = float(lo), float(hi)
        if self.alpha_linked:
            self.amin, self.amax = self.cmin, self.cmax

    def lut_table(self) -> np.ndarray:
        """(256, 3) uint8: LUTS[lut], or a ramp from black to *color*."""
        if self.lut:
            from msr_widgets import LUTS  # lazy: msr_widgets needs Qt, this module does not
            if self.lut in LUTS:
                return LUTS[self.lut]
        x = np.arange(256, dtype=np.float64)[:, None]
        rgb = np.clip(np.asarray(self.color[:3], dtype=np.float64), 0.0, 1.0)[None, :]
        return np.rint(x * rgb).astype(np.uint8)

    def light_coefficients(self) -> tuple[float, float, float, float]:
        """(ko, kd, ks, shininess) as 3Dscript's ray caster uses them: the lighting weight w (light_weight
        while use_light, else 0) blends from unlit (1, 0, 0) to (k_object, k_diffuse, k_specular)."""
        w = min(max(float(self.light_weight), 0.0), 1.0) if self.use_light else 0.0
        return (1.0 + (float(self.k_object) - 1.0) * w, float(self.k_diffuse) * w, float(self.k_specular) * w,
                float(self.shininess))

    def lit(self) -> bool:
        """True if lighting changes this channel's picture (else it is drawn exactly as unlit)."""
        ko, kd, ks, _ = self.light_coefficients()
        return ko != 1.0 or kd != 0.0 or ks != 0.0

    def light_tint(self) -> np.ndarray:
        """(3,) 0..1: the colour of the diffuse and specular light.  3Dscript adds them as one intensity,
        coloured like the channel for a fixed colour and white for a lookup table."""
        if self.lut:
            from msr_widgets import LUTS  # lazy, as lut_table
            if self.lut in LUTS:
                return np.ones(3)
        return np.clip(np.asarray(self.color[:3], dtype=np.float64), 0.0, 1.0)

    def copy(self) -> "ChannelSettings":
        return replace(self)


@dataclass(frozen=True)
class CropBox:
    """An oblique crop box (OsiriX's 3D crop): only what lies inside it is rendered.

    Model space (µm, z times Volume.z_scale, origin at the volume centre): *center*; *size*: the edge
    lengths along the box's own axes; *rotation*: those axes as the columns of a rotation matrix (model
    space).  Immutable, so RenderSettings.copy can share it.  Rays are trimmed to it in the shader
    (crop_from_tex), in render_cpu and in the shadow pass.
    """
    center: tuple[float, float, float] = (0.0, 0.0, 0.0)
    size: tuple[float, float, float] = (1.0, 1.0, 1.0)
    rotation: tuple[tuple[float, float, float], ...] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

    @staticmethod
    def full(extent) -> "CropBox":
        """The whole volume box, untilted."""
        return CropBox(size=tuple(float(v) for v in _extent(extent)))

    @staticmethod
    def make(center, size, rotation) -> "CropBox":
        """A box from array-likes; the rotation is made orthonormal, the sizes at least MIN_CROP_UM."""
        r = _orthonormal(np.asarray(rotation, dtype=np.float64).reshape(3, 3))
        return CropBox(tuple(float(v) for v in np.asarray(center, dtype=np.float64).reshape(3)),
                       tuple(max(float(v), MIN_CROP_UM) for v in np.asarray(size, dtype=np.float64).reshape(3)),
                       tuple(tuple(float(v) for v in row) for row in r))

    def matrix(self) -> np.ndarray:
        """(3, 3) rotation: column i is box axis i in model space."""
        return np.asarray(self.rotation, dtype=np.float64)

    def tilted(self) -> bool:
        return not np.allclose(self.matrix(), np.eye(3), atol=1e-9)

    def tilt_deg(self) -> tuple[float, float, float]:
        """Euler angles (x, y, z) in degrees about the model axes: rotation = Rz(z) @ Ry(y) @ Rx(x)."""
        m = self.matrix()
        sy = -m[2, 0]
        if abs(sy) > 1.0 - 1e-12:      # gimbal lock: only x -+ z is defined; z = 0
            ay = math.copysign(90.0, sy)
            ax = math.degrees(math.atan2(-m[1, 2], m[1, 1]))
            return ax, ay, 0.0
        ax = math.degrees(math.atan2(m[2, 1], m[2, 2]))
        ay = math.degrees(math.asin(max(-1.0, min(1.0, sy))))
        az = math.degrees(math.atan2(m[1, 0], m[0, 0]))
        return ax, ay, az

    def with_tilt(self, ax: float, ay: float, az: float) -> "CropBox":
        return CropBox.make(self.center, self.size, _rot_z(az) @ _rot_y(ay) @ _rot_x(ax))

    def with_(self, center=None, size=None, rotation=None) -> "CropBox":
        return CropBox.make(self.center if center is None else center, self.size if size is None else size,
                            self.matrix() if rotation is None else rotation)

    def corners(self) -> np.ndarray:
        """(8, 3) model points, indexed like _CORNERS (4 * ix + 2 * iy + iz)."""
        return np.asarray(self.center) + (_CORNERS * np.asarray(self.size)) @ self.matrix().T

    def box_from_model(self) -> np.ndarray:
        """4x4: model point -> box coordinates, the box being [-1, 1]^3."""
        r = self.matrix()
        k = np.diag(2.0 / np.maximum(np.asarray(self.size, dtype=np.float64), MIN_CROP_UM))
        m = np.eye(4)
        m[:3, :3] = k @ r.T
        m[:3, 3] = -(k @ r.T @ np.asarray(self.center, dtype=np.float64))
        return m

    def z_scaled(self, r: float) -> "CropBox":
        """The box after z is stretched by *r* (a z scale change). Exact for an untilted box; a tilted box would
        become a parallelepiped, so the faces across its thinnest axis (an oblique cut) are kept exactly, on the
        same planes of the sample, and the other two axes are the nearest orthonormal pair in their plane."""
        r = float(r)
        if r == 1.0:
            return self
        s = np.diag([1.0, 1.0, r])
        s_inv_t = np.diag([1.0, 1.0, 1.0 / r])
        rot = self.matrix()
        size = np.asarray(self.size, dtype=np.float64)
        t = int(np.argmin(size))
        others = [i for i in range(3) if i != t]
        normal = s_inv_t @ rot[:, t]                 # a plane's normal maps with S^-T
        n_len = float(np.linalg.norm(normal))
        edges = s @ rot[:, others]                   # the edges in that plane map with S (and stay normal to it)
        lengths = np.linalg.norm(edges, axis=0)
        u, _, vt = np.linalg.svd(edges, full_matrices=False)
        axes = np.zeros((3, 3))
        axes[:, t] = normal / n_len
        axes[:, others] = u @ vt                     # the orthonormal pair nearest to the stretched edges
        if np.linalg.det(axes) < 0:
            axes[:, t] *= -1.0
        new_size = size.copy()
        new_size[t] = size[t] / n_len
        new_size[others] = size[others] * lengths
        return CropBox.make(s @ np.asarray(self.center, dtype=np.float64), new_size, axes)


@dataclass
class RenderSettings:
    """Global rendering settings.

    The scale bar: scalebar_position is one of SCALEBAR_POSITIONS; scalebar_length is in
    volume units (None: a 1-2-5 length that follows the zoom); width and offset are in
    logical pixels (see scalebar_geometry).  box_width is the line width of the box.

    The light of the lit channels (ChannelSettings.use_light): light_from is the
    direction towards the light, in screen axes (x right, y down, z into the screen)
    when light_frame is "view" (the light keeps its place while the sample turns), in
    model axes when it is "sample" (the light turns with it); the default is
    3Dscript's light from the upper left front.  shadows: the light is attenuated by
    the volume between a sample and the light (light_volume), shadow_strength 0..1.
    """
    algorithm: str = "independent"                         # one of ALGORITHMS
    background: tuple[float, float, float] = (0.0, 0.0, 0.0)
    sampling: float = 1.0        # samples per voxel along the ray: 0.5 fast, 1 normal, 2 fine
    show_box: bool = True
    box_color: tuple[float, float, float] = (0.5, 0.5, 0.5)
    box_width: float = 1.0
    show_scalebar: bool = True
    scalebar_position: str = SCALEBAR_DEFAULT
    scalebar_length: float | None = None
    scalebar_color: tuple[float, float, float] = (1.0, 1.0, 1.0)
    scalebar_width: float = 5.0
    scalebar_offset: float = 18.0
    show_axes: bool = True
    crop: tuple[float, float, float, float, float, float] = (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)  # x0 x1 y0 y1 z0 z1 (box fractions)
    double_alpha: bool = True    # 3Dscript's final A*C + (1-A)*bg (transparency modes); False: C + (1-A)*bg
    light_frame: str = "view"                                       # one of LIGHT_FRAMES
    light_from: tuple[float, float, float] = LIGHT_FROM_DEFAULT     # towards the light (unit), see the docstring
    shadows: bool = False
    shadow_strength: float = 1.0                                    # 0 no shadow .. 1 full
    crop_box: CropBox | None = None                                 # oblique crop box (None: none)

    def copy(self) -> "RenderSettings":
        return replace(self)


# -----------------------------------------------------------------------------
# camera
# -----------------------------------------------------------------------------

def _rot_x(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _rot_y(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rot_z(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _rot_axis(axis, deg: float) -> np.ndarray:
    """Right-handed rotation by *deg* about *axis* (Rodrigues; 3Dscript's "rotate by ... around")."""
    k = np.asarray(axis, dtype=np.float64).reshape(3)
    norm = float(np.linalg.norm(k))
    if not norm > 1e-12 or not math.isfinite(norm):
        raise ValueError(f"rotation axis {tuple(axis)} has no direction")
    kx, ky, kz = k / norm
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    cross = np.array([[0.0, -kz, ky], [kz, 0.0, -kx], [-ky, kx, 0.0]])
    return c * np.eye(3) + s * cross + (1.0 - c) * np.outer((kx, ky, kz), (kx, ky, kz))


def _orthonormal(m: np.ndarray) -> np.ndarray:
    """The rotation closest to *m* (removes the drift of many small rotations)."""
    u, _, vt = np.linalg.svd(np.asarray(m, dtype=np.float64))
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1
        r = u @ vt
    return r


def _extent(extent) -> np.ndarray:
    e = np.asarray(extent, dtype=np.float64).reshape(3)
    return np.where(np.isfinite(e) & (e > 0), e, 1.0)


# rotations of the axis-aligned presets (rows: the model axes that become screen x, y, z)
_PRESET_ROTATIONS = {
    "XY": np.eye(3),                                                          # x right, y down, looking along +z
    "XZ": np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]]),    # x right, z down, looking along -y
    "YZ": np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]]),     # y right, z down, looking along +x
}


@dataclass
class Camera:
    """Orthographic view: rotation about the volume centre, zoom and pan (see the module docstring)."""
    rotation: np.ndarray = field(default_factory=lambda: np.eye(3))   # model -> screen
    zoom: float = 1.0
    pan: tuple[float, float] = (0.0, 0.0)                             # screen µm at zoom 1

    def copy(self) -> "Camera":
        return Camera(np.array(self.rotation, dtype=np.float64), float(self.zoom), tuple(self.pan))

    def to_matrix(self) -> np.ndarray:
        """4x4 model -> screen matrix: S = zoom * R @ P + (pan_x, pan_y, 0) (µm at zoom 1)."""
        m = np.eye(4)
        m[:3, :3] = float(self.zoom) * np.asarray(self.rotation, dtype=np.float64)
        m[:2, 3] = self.pan
        return m

    @staticmethod
    def from_matrix(m) -> "Camera":
        """The camera of a to_matrix() matrix: a rotation times a uniform positive scale, plus a
        translation (its z part is dropped: the projection is orthographic)."""
        m = np.asarray(m, dtype=np.float64)
        a = m[:3, :3]
        det = float(np.linalg.det(a))
        if not det > 1e-300 or not math.isfinite(det):
            raise ValueError("the matrix is not a rotation with a positive scale")
        zoom = det ** (1.0 / 3.0)
        return Camera(_orthonormal(a / zoom), float(zoom), (float(m[0, 3]), float(m[1, 3])))

    def rotate_axis(self, axis, deg: float, frame: str = "screen") -> None:
        """Rotate by *deg* about *axis* (right-handed) through the volume centre.

        frame "screen": the axis is in screen space (x right, y down, z into the screen),
        R = Rot @ R; rotate_axis((0, 1, 0), a) is rotate_by(a, 0).  frame "model": the
        axis is a model axis, R = R @ Rot.
        """
        rot = _rot_axis(axis, deg)
        r = np.asarray(self.rotation, dtype=np.float64)
        if frame == "screen":
            self.rotation = _orthonormal(rot @ r)
        elif frame == "model":
            self.rotation = _orthonormal(r @ rot)
        else:
            raise ValueError(f"unknown rotation frame {frame!r}")

    @staticmethod
    def base_um_per_px(extent: tuple[float, float, float], w: float, h: float) -> float:
        """µm per output pixel at zoom 1: the box diagonal fills FIT_MARGIN * min(w, h)."""
        diag = float(np.linalg.norm(_extent(extent)))
        return diag / (FIT_MARGIN * max(min(float(w), float(h)), 1.0))

    def um_per_px(self, extent, w: float, h: float) -> float:
        """µm per output pixel in the screen plane (for the scale bar)."""
        return self.base_um_per_px(extent, w, h) / self.zoom

    def rotate_by(self, ax_deg: float, ay_deg: float) -> None:
        """R = Ry(ax) @ Rx(ay) @ R: rotation about the screen y and x axes (3Dscript).

        A drag by (dx, dy) pixels is rotate_by(-ROT_SPEED * dx, ROT_SPEED * dy): the front
        of the volume follows the mouse.
        """
        self.rotation = _orthonormal(_rot_y(ax_deg) @ _rot_x(ay_deg) @ np.asarray(self.rotation, dtype=np.float64))

    def pan_by_pixels(self, dx: float, dy: float, extent, w: float, h: float) -> None:
        """Move the volume by (dx, dy) output pixels."""
        mu0 = self.base_um_per_px(extent, w, h)
        self.pan = (float(self.pan[0] + dx * mu0), float(self.pan[1] + dy * mu0))

    def zoom_about(self, px: float, py: float, factor: float, extent, w: float, h: float) -> None:
        """Multiply the zoom by *factor*, keeping the point under output pixel (px, py) in place."""
        new = min(max(self.zoom * float(factor), ZOOM_RANGE[0]), ZOOM_RANGE[1])
        f = new / self.zoom
        mu0 = self.base_um_per_px(extent, w, h)
        sx, sy = (px - w / 2.0) * mu0, (py - h / 2.0) * mu0
        self.pan = (float(sx - f * (sx - self.pan[0])), float(sy - f * (sy - self.pan[1])))
        self.zoom = float(new)

    def fit(self, extent, w: float, h: float, margin: float = 0.92) -> None:
        """Zoom and centre so the projected box fills *margin* of the window (rotation unchanged)."""
        mu0 = self.base_um_per_px(extent, w, h)
        corners = np.array(list(itertools.product((-0.5, 0.5), repeat=3))) * _extent(extent)
        s = corners @ np.asarray(self.rotation, dtype=np.float64).T
        half_x, half_y = float(np.abs(s[:, 0]).max()), float(np.abs(s[:, 1]).max())
        zooms = [margin * n / 2.0 * mu0 / e for n, e in ((max(w, 1.0), half_x), (max(h, 1.0), half_y)) if e > 1e-12]
        zoom = min(zooms) if zooms else 1.0
        self.zoom = float(min(max(zoom, ZOOM_RANGE[0]), ZOOM_RANGE[1]))
        self.pan = (0.0, 0.0)

    def preset(self, name: str, extent, w: float, h: float) -> None:
        """Rotation of a preset (PRESETS), then fit().

        XY: identity (looking along +z, x right, y down: the 2D view).  XZ: x right, z down,
        looking along -y, i.e. from the +y side (the bottom edge of the 2D view); a proper
        rotation cannot look along +y with x right and z down.  YZ: y right, z down, looking
        along +x (from the -x side).  3D: rotate_by(-25, -60) from identity (PRESET_3D): the
        z = 0 face is seen from above at 60 degrees, so x stays to the right, y and z both run
        down the screen; the +y face is the front face below it and the -x face is the side
        face on the left.  This was checked on rendered images of an asymmetric test volume.
        """
        if name == "3D":
            self.rotation = np.eye(3)
            self.rotate_by(*PRESET_3D)
        elif name in _PRESET_ROTATIONS:
            self.rotation = _PRESET_ROTATIONS[name].copy()
        else:
            raise ValueError(f"unknown view preset {name!r}")
        self.fit(extent, w, h)

    def euler_deg(self) -> tuple[float, float, float]:
        """3Dscript's Euler angles (x, y, z) in degrees, R = Ry(y) @ Rz(z) @ Rx(x)."""
        m = np.asarray(self.rotation, dtype=np.float64)
        cz = math.hypot(m[0, 0], m[2, 0])   # cos z; the general formulas hold until z is within ~1e-9 of 90
        if cz < 1e-9:   # gimbal lock: only y + x (or y - x) is defined
            ax, ay, az = 0.0, math.atan2(m[0, 2], m[2, 2]), math.copysign(math.pi / 2, m[1, 0])
        else:
            ay = math.atan2(-m[2, 0], m[0, 0])
            az = math.atan2(m[1, 0], cz)
            ax = math.atan2(-m[1, 2], m[1, 1])
        return math.degrees(ax), math.degrees(ay), math.degrees(az)

    def set_euler_deg(self, ax: float, ay: float, az: float) -> None:
        """Rotation from 3Dscript's Euler angles in degrees (see euler_deg)."""
        self.rotation = _rot_y(ay) @ _rot_z(az) @ _rot_x(ax)

    def screen_from_model(self, extent, w: float, h: float) -> np.ndarray:
        """4x4 matrix: model point (µm, homogeneous) -> (px, py, depth µm, 1)."""
        mu0 = self.base_um_per_px(extent, w, h)
        view = np.eye(4)
        view[:3, :3] = self.zoom * np.asarray(self.rotation, dtype=np.float64)
        view[:2, 3] = self.pan
        pix = np.array([[1.0 / mu0, 0.0, 0.0, w / 2.0],
                        [0.0, 1.0 / mu0, 0.0, h / 2.0],
                        [0.0, 0.0, 1.0, 0.0],
                        [0.0, 0.0, 0.0, 1.0]])
        return pix @ view

    def project(self, points: np.ndarray, extent, w: float, h: float) -> np.ndarray:
        """(N, 3) model points (µm) -> (N, 3) output (px, py, depth)."""
        m = self.screen_from_model(extent, w, h)
        p = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        return p @ m[:3, :3].T + m[:3, 3]


# -----------------------------------------------------------------------------
# volume
# -----------------------------------------------------------------------------

@dataclass
class VolumeChannel:
    """One channel of a volume, ready for a texture."""
    name: str
    data: np.ndarray             # (Z, Y, X) uint8 | uint16 | float32, C-contiguous
    data_min: float = 0.0
    data_max: float = 1.0
    histogram: np.ndarray = field(default_factory=lambda: np.zeros(256, np.int64))
    hist_lo: float = 0.0         # histogram range (data_min .. 99.99th percentile)
    hist_hi: float = 1.0
    window: tuple[float, float] = (0.0, 1.0)   # suggested display range (0.1 / 99.9 percentiles)
    key: Any = None              # the caller's identifier of the source stack
    gradient: np.ndarray | None = field(default=None, repr=False, compare=False)   # channel_gradient's cache

    @property
    def value_scale(self) -> float:
        """Raw value of a texture value of 1.0: 255 (uint8), 65535 (uint16) or 1 (float32)."""
        return {np.dtype(np.uint8): 255.0, np.dtype(np.uint16): 65535.0}.get(self.data.dtype, 1.0)


@dataclass
class Volume:
    """Channels on one (Z, Y, X) grid with their physical voxel size.

    z_scale stretches the box in z for display (exaggerate or correct the z step
    without reloading): the model space, the box and the scale bar use the scaled
    voxel, while the opacity correction uses the true path length (ray_setup), so
    the volume looks as opaque as unscaled.  z_fraction < 1 when the last block of
    binned planes is only partly filled: the box ends at the last source plane.
    """
    channels: list[VolumeChannel]
    voxel: tuple[float, float, float]          # (x, y, z) size of a data voxel in µm (after downsampling)
    unit: str = "µm"
    factor: tuple[int, int, int] = (1, 1, 1)   # downsampling (x, y, z)
    source_shape: tuple[int, int, int] = (1, 1, 1)   # (Z, Y, X) before downsampling
    source_voxel: tuple[float, float, float] = (1.0, 1.0, 1.0)  # voxel size before downsampling
    calibrated: bool = True                    # False when a voxel size was guessed
    note: str = ""                             # e.g. "z step unknown, assumed equal to x"
    z_scale: float = 1.0                       # display factor of z (VolumeView.set_z_scale)
    z_fraction: float = 1.0                    # source planes / (planes * factor z): the filled part of the texture
    upward: bool = False                       # the stack was scanned upward (negative z length: scanned_upward)
    reversed_z: bool = False                   # its planes were loaded in reverse order (Flip upward scans)

    @property
    def shape(self) -> tuple[int, int, int]:
        return tuple(int(n) for n in self.channels[0].data.shape) if self.channels else (0, 0, 0)

    @property
    def scaled_voxel(self) -> tuple[float, float, float]:
        """The voxel size in model space: z times z_scale."""
        return (self.voxel[0], self.voxel[1], self.voxel[2] * self.z_scale)

    @property
    def extent(self) -> tuple[float, float, float]:
        """(x, y, z) size of the box in model µm (z with z_fraction and z_scale)."""
        d, h, w = self.shape
        return (w * self.voxel[0], h * self.voxel[1], d * self.voxel[2] * self.z_fraction * self.z_scale)

    @property
    def nbytes(self) -> int:
        return sum(int(c.data.nbytes) for c in self.channels)


def choose_factors(shape_zyx: tuple[int, int, int], voxel_xyz: tuple[float, float, float],
                   max_dim: int = DEFAULT_MAX_DIM, budget: int = DEFAULT_BUDGET,
                   bricks: bool = False) -> tuple[int, int, int]:
    """Integer downsampling (fx, fy, fz) so the volume fits *budget* voxels and *max_dim* per side.

    x and y are reduced together first.  At each x/y factor z is first kept (binned only
    as far as the side cap requires), then binned as far as its voxels stay no coarser
    than the x/y voxels (stacks whose z step is finer than the pixels); only then are x
    and y reduced further.  *bricks*: a channel larger than *max_dim* per side is split into
    bricks (brick_layout), so the side cap becomes "fits one texture as bricks".
    """
    nz, ny, nx = (max(1, int(n)) for n in shape_zyx)
    vx, vy, vz = (float(v) if v and math.isfinite(v) and v > 0 else 1.0 for v in voxel_xyz)
    max_dim, budget = max(1, int(max_dim)), max(1, int(budget))
    vxy = min(vx, vy)
    fz_cap = min(-(-nz // max_dim), nz)
    for f in range(1, max(nx, ny) + 1):
        cx, cy = -(-nx // f), -(-ny // f)
        if bricks:
            fz_cap = _brick_fz(nz, cy, cx, max_dim)
            if fz_cap is None:
                continue
        elif max(cx, cy) > max_dim:
            continue
        # z voxels never become coarser than the x/y voxels: largest fz with fz * vz <= f * vxy
        fz_iso = min(max(fz_cap, int(f * vxy / vz + 1e-9), 1), nz)
        for fz in (fz_cap, fz_iso):
            if cx * cy * -(-nz // fz) <= budget and (not bricks or textures_fit((-(-nz // fz), cy, cx), max_dim)):
                return f, f, fz
    f = max(nx, ny)   # one voxel in x/y and still too large: only z is left
    if bricks:
        fz_cap = _brick_fz(nz, 1, 1, max_dim) or nz
    return f, f, min(max(fz_cap, -(-nz // budget)), nz)


def stack_factors(stack, mode: str = "auto", max_dim: int = DEFAULT_MAX_DIM,
                  budget: int = DEFAULT_BUDGET, bricks: bool = False) -> tuple[int, int, int]:
    """Downsampling (fx, fy, fz) of a stack's volume for a resolution *mode* (RESOLUTIONS).

    auto: choose_factors with *budget*; full: only what the texture side cap *max_dim*
    requires (in x/y and in z separately); half / quarter: the full factors times 2 / 4
    in x and y, and in z as far as the z voxels stay no coarser than the x/y voxels (the
    rule of choose_factors).  load_volume caps the result at the memory limit (volume_caps,
    cap_factors).  *bricks*: a channel larger than *max_dim* per side is split into bricks in
    one texture (brick_layout), so full keeps every voxel of any channel whose bricks fit.
    """
    zi = stack.axes[:-2].find("Z")
    if zi < 0:
        raise ValueError(f"the stack has no Z axis (axes {stack.axes})")
    shape = (int(stack.shape[zi]), int(stack.shape[-2]), int(stack.shape[-1]))
    voxel = _voxel_size(stack)[0]
    if mode == "auto":
        return choose_factors(shape, voxel, max_dim, budget, bricks)
    k = {"full": 1, "half": 2, "quarter": 4}.get(mode)
    if k is None:
        raise ValueError(f"unknown resolution {mode!r}")
    nz, ny, nx = (max(1, n) for n in shape)
    max_dim = max(1, int(max_dim))
    if bricks:
        fx, fy, fz = _full_brick_factors(shape, voxel, max_dim)
    else:
        fx = fy = min(-(-max(nx, ny) // max_dim), max(nx, ny))   # the side cap only (a fine z step stays)
        fz = min(-(-nz // max_dim), nz)
    if k > 1:
        fx, fy = min(fx * k, nx), min(fy * k, ny)
        coarsest = int(min(fx * voxel[0], fy * voxel[1]) / voxel[2] + 1e-9)   # z voxel <= x/y voxel
        fz = min(max(fz, min(fz * k, coarsest)), nz)
    return fx, fy, fz


def cap_factors(shape_zyx: tuple[int, int, int], factor: tuple[int, int, int], n_channels: int = 1,
                per_channel: int = MAX_VOXELS_CHANNEL, total: int = MAX_VOXELS_TOTAL,
                max_dim: int | None = None) -> tuple[tuple[int, int, int], bool]:
    """((fx, fy, fz), capped): *factor* binned further in x/y (z only if x/y cannot) so a
    channel has at most *per_channel* voxels and *n_channels* channels at most *total*.

    *max_dim*: channels larger than that per side are split into bricks (brick_layout), and a channel's
    voxels are those of its texture, the bricks' shared voxels and the atlas padding included
    (texture_voxels); one whose bricks do not fit is binned further too."""
    nz, ny, nx = (max(1, int(n)) for n in shape_zyx)
    fx, fy, fz = (max(1, int(f)) for f in factor)
    fx, fy, fz = min(fx, nx), min(fy, ny), min(fz, nz)
    limit = max(1, min(int(per_channel), int(total) // max(1, int(n_channels))))

    def voxels(fx: int, fy: int, fz: int) -> float:
        shape = (-(-nz // fz), -(-ny // fy), -(-nx // fx))
        if max_dim is None:
            return shape[0] * shape[1] * shape[2]
        n = texture_voxels(shape, max_dim)
        return math.inf if n is None else n

    if voxels(fx, fy, fz) <= limit:
        return (fx, fy, fz), False
    for f in range(max(fx, fy) + 1, max(nx, ny) + 1):
        gx, gy = min(max(fx, f), nx), min(max(fy, f), ny)
        if voxels(gx, gy, fz) <= limit:
            return (gx, gy, fz), True
    fx, fy = nx, ny   # one voxel in x/y and still too large: z too
    return (fx, fy, min(max(fz, -(-nz // limit)), nz)), True


# -----------------------------------------------------------------------------
# bricks: a channel larger than the 3D texture size, in one texture
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class BrickLayout:
    """A (Z, Y, X) channel in one 3D texture of at most max_dim voxels per side (brick_layout).

    A channel that fits is one brick, and the texture is the channel (single).  A larger one is cut into
    bricks along each axis of n voxels: brick b holds the voxels [b * stride, b * stride + stride], one voxel
    shared with the next brick so linear filtering has no seams, and the last brick ends at n - 1 (an axis
    that is not cut has stride = slot = n).  The bricks are numbered x fastest (k = bx + cx * (by + cy * bz)),
    and brick k sits in slot k of the texture (the atlas): a grid of slots of *slot* voxels each, again
    numbered x fastest.  atlas_coords (the shader's vbrick) maps texture coordinates of the channel to the
    atlas, where linear filtering reads the same voxels with the same weights as in the channel.
    The per-axis tuples are (x, y, z); shape and atlas_shape are (Z, Y, X), like the arrays.
    """
    shape: tuple[int, int, int]    # (Z, Y, X) of the channel
    count: tuple[int, int, int]    # bricks per axis
    stride: tuple[int, int, int]   # voxels from the start of one brick to the next
    slot: tuple[int, int, int]     # voxels of a slot: stride + 1 (the axis' voxels when it is not cut)
    grid: tuple[int, int, int]     # slots per axis of the atlas

    @property
    def single(self) -> bool:
        """The channel fits one texture of its own: no bricks."""
        return self.count == (1, 1, 1)

    @property
    def bricks(self) -> int:
        return self.count[0] * self.count[1] * self.count[2]

    @property
    def atlas_shape(self) -> tuple[int, int, int]:
        """(Z, Y, X) voxels of the texture."""
        return (self.grid[2] * self.slot[2], self.grid[1] * self.slot[1], self.grid[0] * self.slot[0])

    @property
    def atlas_voxels(self) -> int:
        d, h, w = self.atlas_shape
        return d * h * w

    def slot_offset(self, k: int) -> tuple[int, int, int]:
        """(x, y, z) voxel of the atlas where slot k starts."""
        gx, gy, _ = self.grid
        return ((k % gx) * self.slot[0], (k // gx) % gy * self.slot[1], k // (gx * gy) * self.slot[2])

    def brick(self, k: int) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
        """((x, y, z) first voxel, (x, y, z) voxels) of brick k in the channel."""
        cx, cy, _ = self.count
        b = (k % cx, (k // cx) % cy, k // (cx * cy))
        n = (self.shape[2], self.shape[1], self.shape[0])
        first = tuple(b[a] * self.stride[a] for a in range(3))
        return first, tuple(min(self.slot[a], n[a] - first[a]) for a in range(3))


def _axis_cuts(n: int, max_dim: int) -> list[tuple[int, int, int]]:
    """(bricks, stride, slot) of the ways to cut an axis of *n* voxels into bricks of at most *max_dim*: not at
    all if it fits, the fewest bricks, and up to BRICK_CUTS more (smaller bricks pack more freely)."""
    cuts = [(1, n, n)] if n <= max_dim else []
    if n < 3 or max_dim < 2:
        return cuts
    first = max(2, -(-(n - 1) // (max_dim - 1)))
    for k in range(first, first + BRICK_CUTS + 1):
        s = -(-(n - 1) // k)
        if (k - 1) * s < n - 1:   # else the last brick holds only the voxel it shares (k - 1 bricks do)
            cuts.append((k, s, s + 1))
    return cuts


@functools.lru_cache(maxsize=4096)
def _brick_layout(shape: tuple[int, int, int], max_dim: int) -> BrickLayout | None:
    d, h, w = shape
    if max(d, h, w) <= max_dim:
        return BrickLayout(shape, (1, 1, 1), (w, h, d), (w, h, d), (1, 1, 1))
    if max_dim < 2 or d * h * w > max_dim ** 3:
        return None
    combos = sorted((cx[0] * cy[0] * cz[0] * cx[2] * cy[2] * cz[2], cx[0] * cy[0] * cz[0], cx, cy, cz)
                    for cx in _axis_cuts(w, max_dim) for cy in _axis_cuts(h, max_dim)
                    for cz in _axis_cuts(d, max_dim))
    best, best_key = None, None
    for lower, nb, cx, cy, cz in combos:   # lower: the slots' voxels, a bound of the atlas' voxels
        if best_key is not None and (lower, nb) >= best_key:
            break
        sx, sy, sz = cx[2], cy[2], cz[2]
        gxm, gym, gzm = max_dim // sx, max_dim // sy, max_dim // sz
        if gxm * gym * gzm < nb:
            continue
        for gx in range(1, min(gxm, nb) + 1):
            for gy in range(1, min(gym, -(-nb // gx)) + 1):
                gz = -(-nb // (gx * gy))
                key = (gx * gy * gz * sx * sy * sz, nb)
                if gz <= gzm and (best_key is None or key < best_key):
                    best_key, best = key, (cx, cy, cz, (gx, gy, gz))
    if best is None:
        return None
    cx, cy, cz, grid = best
    return BrickLayout(shape, (cx[0], cy[0], cz[0]), (cx[1], cy[1], cz[1]), (cx[2], cy[2], cz[2]), grid)


def brick_layout(shape_zyx: tuple[int, int, int], max_dim: int) -> BrickLayout | None:
    """How a (Z, Y, X) channel goes into one 3D texture of at most *max_dim* voxels per side (BrickLayout), or
    None if it cannot.  A channel that fits is a single brick.  Otherwise each axis is cut into bricks of equal
    stride, and the bricks fill a grid of slots: the layout with the fewest texture voxels, then the fewest
    bricks (usually the fewest bricks per axis, stacked along z)."""
    return _brick_layout(tuple(max(1, int(n)) for n in shape_zyx), max(1, int(max_dim)))


def textures_fit(shape_zyx: tuple[int, int, int], max_dim: int) -> bool:
    """A (Z, Y, X) channel fits one 3D texture of at most *max_dim* voxels per side, as bricks if need be."""
    return brick_layout(shape_zyx, max_dim) is not None


def texture_voxels(shape_zyx: tuple[int, int, int], max_dim: int) -> int | None:
    """Voxels of the 3D texture of a (Z, Y, X) channel: its own, or with bricks those of their atlas (the shared
    voxels and the padding of the slots included); None if it does not fit (brick_layout)."""
    lay = brick_layout(shape_zyx, max_dim)
    return None if lay is None else lay.atlas_voxels


def _brick_fz(nz: int, cy: int, cx: int, max_dim: int) -> int | None:
    """The least z binning with which a (nz, cy, cx) channel fits one texture as bricks; None if none does."""
    fz = max(1, -(-nz * cy * cx // max_dim ** 3))   # the texture holds at most max_dim ** 3 voxels
    while fz <= nz:
        cz = -(-nz // fz)
        if textures_fit((cz, cy, cx), max_dim):
            return fz
        fz = max(fz + 1, -(-nz // (cz - 1))) if cz > 1 else nz + 1   # the next fz with fewer planes
    return None


def _full_brick_factors(shape_zyx: tuple[int, int, int], voxel_xyz: tuple[float, float, float],
                        max_dim: int) -> tuple[int, int, int]:
    """Resolution full with bricks: every voxel if the channel fits one texture as bricks.  Else (more than
    max_dim ** 3 voxels) as choose_factors: z is binned while its voxels stay no coarser than the x/y voxels
    (or as far as the side cap would have), then x and y."""
    nz, ny, nx = (max(1, int(n)) for n in shape_zyx)
    vx, vy, vz = (float(v) if v and math.isfinite(v) and v > 0 else 1.0 for v in voxel_xyz)
    vxy = min(vx, vy)
    for f in range(1, max(nx, ny) + 1):
        cx, cy = -(-nx // f), -(-ny // f)
        fz = _brick_fz(nz, cy, cx, max_dim)
        if fz is not None and fz <= max(1, -(-nz // max_dim), int(f * vxy / vz + 1e-9)):
            return f, f, fz
    f = max(nx, ny)
    return f, f, _brick_fz(nz, 1, 1, max_dim) or nz


def atlas_blocks(data: np.ndarray, layout: BrickLayout, max_bytes: int = ATLAS_SLAB_BYTES):
    """The atlas of *data* ((Z, Y, X) or (Z, Y, X, C), the channel of *layout*) in C-contiguous blocks of whole
    planes of a slot: ((x, y, z) voxel of the atlas, (planes, slot y, slot x[, C]) block), each at most about
    *max_bytes*.  Every voxel of the atlas is written: a brick smaller than its slot (the last along an axis)
    is padded with copies of its last voxels (as clamp to edge) and an unused slot with zeros, so the texture
    holds no undefined value (no NaN in a float texture: a weight of 0 still multiplies what it reads)."""
    sx, sy, sz = layout.slot
    tail = tuple(data.shape[3:])
    plane = sx * sy * int(np.prod(tail, dtype=np.int64)) * data.itemsize
    step = max(1, int(max_bytes) // max(1, plane))
    gx, gy, gz = layout.grid
    for k in range(gx * gy * gz):
        ox, oy, oz = layout.slot_offset(k)
        if k >= layout.bricks:
            for z0 in range(0, sz, step):
                yield (ox, oy, oz + z0), np.zeros((min(step, sz - z0), sy, sx) + tail, data.dtype)
            continue
        (x0, y0, zb), (w, h, d) = layout.brick(k)
        for z0 in range(0, sz, step):
            n = min(step, sz - z0)
            za = min(z0, d - 1)              # planes past the brick's last one repeat it
            block = data[zb + za:zb + min(z0 + n, d), y0:y0 + h, x0:x0 + w]
            pad = ((0, n - block.shape[0]), (0, sy - h), (0, sx - w)) + ((0, 0),) * len(tail)
            if any(p[1] for p in pad):
                block = np.pad(block, pad, mode="edge")
            yield (ox, oy, oz + z0), np.ascontiguousarray(block)


def atlas_coords(layout: BrickLayout, p: np.ndarray) -> np.ndarray:
    """Texture coordinates p (n, 3) of a channel -> those of its atlas (BrickLayout): the shader's vbrick() in
    numpy (tests).  _trilinear reads the same there as in the channel at p: x is clamped to the voxel centres
    (clamp to edge), and a brick holds the voxel it shares with the next, so it serves every x below it."""
    n = np.array([layout.shape[2], layout.shape[1], layout.shape[0]], dtype=np.float64)
    stride = np.array(layout.stride, dtype=np.int64)
    x = np.clip(np.asarray(p, dtype=np.float64).reshape(-1, 3) * n - 0.5, 0.0, n - 1.0)
    b = np.minimum(np.floor(x / stride).astype(np.int64), np.array(layout.count, dtype=np.int64) - 1)
    k = b[:, 0] + layout.count[0] * (b[:, 1] + layout.count[1] * b[:, 2])
    gx, gy = layout.grid[0], layout.grid[1]
    slot = np.stack([k % gx, (k // gx) % gy, k // (gx * gy)], axis=1)
    d, h, w = layout.atlas_shape
    return (slot * np.array(layout.slot) - b * stride + x + 0.5) / np.array([w, h, d], dtype=np.float64)


# -----------------------------------------------------------------------------
# memory limit of a volume
# -----------------------------------------------------------------------------

def voxel_bytes(dtype) -> int:
    """Bytes per voxel of a channel loaded from data of *dtype*: uint8 and uint16 stay, the rest is float32."""
    dt = np.dtype(dtype)
    return 1 if dt.kind == "u" and dt.itemsize == 1 else 2 if dt.kind == "u" and dt.itemsize == 2 else 4


def limit_voxels(limit_bytes: float, dtypes) -> tuple[int, int]:
    """(per channel, total) voxels for cap_factors so the channels of *dtypes* (one per channel) take at most
    *limit_bytes*, a gradient texture each included (lighting can be switched on later).  Texture voxels:
    cap_factors with max_dim counts a bricked channel with its shared voxels and padding (texture_voxels)."""
    dtypes = list(dtypes) or [np.uint16]
    per_voxel = max(voxel_bytes(d) for d in dtypes) + LIGHT_BYTES_PER_VOXEL
    total = max(1, int(float(limit_bytes) // per_voxel))
    return total, total   # one channel may take it all


def gigabytes(nbytes: float) -> str:
    """'7.9 GB' (decimal units, as the 3D tab's MB)."""
    gb = float(nbytes) / 1e9
    return f"{gb:.0f} GB" if gb >= 99.95 else f"{gb:.1f} GB" if gb >= 9.95 else f"{gb:.2g} GB"


def stack_dtype(stack) -> np.dtype:
    """The data type of a stack without reading it (DataStack.dtype, MosaicStack.dtype; else its array's)."""
    dt = getattr(stack, "dtype", None)
    try:
        return np.dtype(dt) if dt is not None else np.dtype(stack.asarray().dtype)
    except TypeError:
        return np.dtype(np.uint16)


def volume_caps(stacks, limit_bytes: int | None = None, limit_why: str = "") -> tuple[int, int, str]:
    """(voxels per channel, voxels in all, text for the note) for cap_factors: from *limit_bytes* (memory_limit)
    and the stacks' data types, or the fixed caps of earlier versions when there is no limit.  Texture voxels,
    the overlap of bricks included (limit_voxels)."""
    if limit_bytes is None:
        return (MAX_VOXELS_CHANNEL, MAX_VOXELS_TOTAL,
                f"at most {MAX_VOXELS_CHANNEL / 2 ** 20:g} M voxels per channel and {MAX_VOXELS_TOTAL / 2 ** 30:g} G "
                "in all")
    per_channel, total = limit_voxels(limit_bytes, [stack_dtype(s) for s in stacks])
    why = f", {limit_why}" if limit_why else ""
    return per_channel, total, f"the 3D memory limit of {gigabytes(limit_bytes)}{why}"


def _windows_memory() -> dict:
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    st = MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(st)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return {}
    # ullAvailPageFile is the commit charge still available (RAM + page file): the graphics driver reserves
    # system memory for each texture there, besides the volume's own copy
    return {"total": int(st.ullTotalPhys), "available": int(st.ullAvailPhys), "commit": int(st.ullAvailPageFile)}


def _mac_memory() -> dict:
    import os
    import re
    import subprocess
    out = {}
    try:
        out["total"] = int(os.sysconf("SC_PHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE"))
    except (ValueError, OSError, AttributeError):
        pass
    try:   # free + inactive + speculative + purgeable pages: what macOS can hand out without swapping
        text = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3).stdout
        page = int(re.search(r"page size of (\d+) bytes", text).group(1))
        pages = 0
        for name in ("free", "inactive", "speculative", "purgeable"):
            m = re.search(rf"Pages {name}:\s+(\d+)", text)
            pages += int(m.group(1)) if m else 0
        if pages:
            out["available"] = pages * page
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return out


def _linux_memory() -> dict:
    out = {}
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemAvailable"):
                    out["total" if key == "MemTotal" else "available"] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return out


def system_memory() -> dict:
    """RAM of this computer: {"total", "available"} in bytes, on Windows also "commit" (the commit charge still
    available); keys that cannot be read are missing."""
    import sys
    try:
        if sys.platform == "win32":
            return _windows_memory()
        if sys.platform == "darwin":
            return _mac_memory()
        return _linux_memory()
    except Exception:   # never let a memory query stop the 3D view
        return {}


def memory_limit(gpu_free: int | None = None, gpu_own: int = 0, shared: bool = False,
                 ram: dict | None = None, override: float | None = None, software: bool = False,
                 ram_own: int = 0) -> tuple[int, str]:
    """(bytes, why) a loaded volume may take on the graphics card, gradient textures included.

    *override* (bytes > 0, at least MIN_LIMIT_BYTES) is the user's setting and wins.  Otherwise:
    *gpu_free*: free graphics memory the driver reports (NVIDIA, AMD), or None;  *shared*: the graphics use
    the RAM (Apple Silicon, integrated graphics, software OpenGL);  *ram*: system_memory().
    *gpu_own* / *ram_own*: what the volume shown takes on the graphics card / in the RAM now.  The next
    volume replaces it, so both count as free (else Auto, measured again while a large volume is shown,
    would come out smaller each time and load the same volume binned).

    The limit is GPU_FREE_SHARE of the free graphics memory, at most RAM_FREE_SHARE of the available RAM
    for the volume's copy there; on Windows also at most RAM_FREE_SHARE of half the available commit charge
    (the copy and the driver's reservation of the texture).  With shared memory the texture is in the RAM
    too: RAM_FREE_SHARE of half the available RAM (and commit).  Graphics memory that cannot be read on a
    card of its own: FALLBACK_LIMIT_BYTES.  *software* OpenGL (llvmpipe): at most SOFTWARE_LIMIT_BYTES (it
    draws on the processor, and its textures stop near 1 GB each).
    """
    if override is not None and math.isfinite(override) and override > 0:
        return max(MIN_LIMIT_BYTES, int(override)), "your setting"
    if software:
        limit, why = memory_limit(gpu_free, gpu_own, True, ram, ram_own=ram_own)
        return (min(limit, SOFTWARE_LIMIT_BYTES), "software OpenGL" if limit > SOFTWARE_LIMIT_BYTES else why)
    ram = ram or {}
    gpu_own, ram_own = max(0, int(gpu_own or 0)), max(0, int(ram_own or 0))
    avail, commit = ram.get("available"), ram.get("commit")
    ram_budget = None
    if avail:
        avail += ram_own + (gpu_own if shared else 0)
        ram_budget = RAM_FREE_SHARE * avail / (2 if shared else 1)
        if commit:   # Windows: the copy in the RAM and the driver's reservation of the texture
            ram_budget = min(ram_budget, RAM_FREE_SHARE * (commit + ram_own + gpu_own) / 2)
    if gpu_free is not None and gpu_free > 0:
        gpu_budget = GPU_FREE_SHARE * (gpu_free + gpu_own)
        if ram_budget is not None and ram_budget < gpu_budget:
            limit, why = ram_budget, "free RAM"
        else:
            limit, why = gpu_budget, "free graphics memory"
    elif shared:
        if ram_budget is None:
            limit, why = FALLBACK_LIMIT_BYTES, "default (free memory unknown)"
        else:
            limit, why = ram_budget, "free memory (shared by the graphics)"
    else:
        limit, why = FALLBACK_LIMIT_BYTES, "default (graphics memory unknown)"
        if ram_budget is not None and ram_budget < limit:
            limit, why = ram_budget, "free RAM"
    return max(MIN_LIMIT_BYTES, int(limit)), why


# length units -> µm, for a z step stored in another unit than x/y
_LENGTH_UM = {"µm": 1.0, "um": 1.0, "micron": 1.0, "microns": 1.0, "micrometer": 1.0, "nm": 1e-3,
              "nanometer": 1e-3, "pm": 1e-6, "å": 1e-4, "mm": 1e3, "millimeter": 1e3, "cm": 1e4, "m": 1e6,
              "meter": 1e6}


def _unit_um(unit) -> float | None:
    u = str(unit or "").strip().replace("μ", "µ").lower()
    return _LENGTH_UM.get(u)


def _voxel_size(stack) -> tuple[tuple[float, float, float], str, bool, str]:
    """((x, y, z) voxel size, unit, calibrated, note) of a stack, with fallbacks for missing steps."""
    def unit(letter: str) -> str:
        return str((stack.axis_info(letter) or {}).get("unit") or "")

    def step(letter: str) -> float | None:
        v = stack.step(letter)
        return float(v) if v is not None and math.isfinite(v) and v > 0 else None

    vx, vy, vz = step("X"), step("Y"), step("Z")
    notes = []
    if vx is None and vy is None:
        return (1.0, 1.0, 1.0), "px", False, "no pixel size: 1 px per voxel"
    if vx is None or vy is None:
        vx = vy = vx or vy
        notes.append("x/y pixel size assumed square")
    xunit = unit("X") or unit("Y") or "µm"
    if vz is None:
        vz = vx
        notes.append("z step unknown, assumed equal to x")
    else:
        sx, sz = _unit_um(xunit), _unit_um(unit("Z") or xunit)
        if sx and sz and sx != sz:
            vz = vz * sz / sx
    return (float(vx), float(vy), float(vz)), xunit, not notes, "; ".join(notes)


def _block_mean(plane: np.ndarray, fy: int, fx: int) -> np.ndarray:
    """Mean of fy x fx blocks; the last row/column of blocks averages the pixels that exist."""
    h, w = plane.shape
    hc, wc = -(-h // fy), -(-w // fx)
    work = np.float32 if fy * fx <= 256 and plane.dtype.itemsize <= 2 else np.float64
    a = plane.astype(work)
    if hc * fy != h or wc * fx != w:
        padded = np.zeros((hc * fy, wc * fx), work)
        padded[:h, :w] = a
        a = padded
        rows = np.minimum(fy, h - np.arange(hc) * fy).astype(work)
        cols = np.minimum(fx, w - np.arange(wc) * fx).astype(work)
        return a.reshape(hc, fy, wc, fx).sum(axis=(1, 3)) / np.outer(rows, cols)
    return a.reshape(hc, fy, wc, fx).mean(axis=(1, 3), dtype=work)


def _store(block: np.ndarray, dtype: np.dtype) -> np.ndarray:
    """A block mean in the output dtype (rounded and clipped for integers)."""
    if dtype == np.float32 or block.dtype == dtype:
        return block
    info = np.iinfo(dtype)
    return np.clip(np.rint(block), info.min, info.max)


def _percentile_counts(cdf: np.ndarray, q: float) -> float:
    """Smallest value whose cumulative count reaches q percent (at least one voxel)."""
    return float(np.searchsorted(cdf, max(q / 100.0 * cdf[-1], 1), side="left"))


def _channel(name: str, data: np.ndarray, key) -> VolumeChannel:
    """A VolumeChannel with the range, histogram and suggested window of *data* (sanitised in place).

    Works in chunks of _CHUNK voxels: np.bincount converts its input to intp, which for the
    whole volume would need 8 bytes per voxel on top of the data.
    """
    flat = data.reshape(-1)
    chunks = range(0, flat.size, _CHUNK)
    if data.dtype in (np.uint8, np.uint16):
        nbins = 256 if data.dtype == np.uint8 else 65536
        counts = np.zeros(nbins, np.int64)
        for i in chunks:
            counts += np.bincount(flat[i:i + _CHUNK], minlength=nbins)
        used = np.flatnonzero(counts)
        dmin, dmax = float(used[0]), float(used[-1])
        cdf = np.cumsum(counts)
        p_lo, p_hi, p_top = (_percentile_counts(cdf, q) for q in (0.1, 99.9, 99.99))
        hist_lo, hist_hi = dmin, (p_top if p_top > dmin else dmax)
        values, weights = np.arange(counts.size, dtype=np.float64), counts
    else:
        lo, hi, bad = math.inf, -math.inf, False
        for i in chunks:
            part = flat[i:i + _CHUNK]
            finite = np.isfinite(part)
            if not finite.all():
                bad = True
                part = part[finite]
            if part.size:
                lo, hi = min(lo, float(part.min())), max(hi, float(part.max()))
        if bad:
            fill = lo if lo <= hi else 0.0
            for i in chunks:                        # the shader must never see NaN or inf
                part = flat[i:i + _CHUNK]
                part[~np.isfinite(part)] = fill
            lo, hi = min(lo, fill), max(hi, fill)
        dmin, dmax = (lo, hi) if flat.size else (0.0, 1.0)
        sample = flat[::max(1, flat.size // 4_000_000)]   # percentiles and histogram from <= ~4 M voxels
        p_lo, p_hi, p_top = (float(v) for v in np.percentile(sample, [0.1, 99.9, 99.99]))
        hist_lo, hist_hi = dmin, (p_top if p_top > dmin else dmax)
        values, weights = sample, None
    if hist_hi <= hist_lo:
        hist_hi = hist_lo + 1.0
    hist = np.histogram(values, bins=512, range=(hist_lo, hist_hi), weights=weights)[0]
    if not p_hi > p_lo:
        p_lo, p_hi = dmin, dmax
    if not p_hi > p_lo:
        p_hi = p_lo + 1.0
    return VolumeChannel(name=name, data=data, data_min=dmin, data_max=dmax,
                         histogram=np.rint(hist).astype(np.int64), hist_lo=float(hist_lo), hist_hi=float(hist_hi),
                         window=(float(p_lo), float(p_hi)), key=key)


def scanned_upward(stack) -> bool:
    """The stack's z length is negative: ImSpector counts z downward (z > 0: the objective moves down),
    so the stack was scanned upward and its first plane is the deepest."""
    try:   # (stacks of other kinds: no axis_info, or no length in it)
        info = stack.axis_info("Z") if stack is not None else None
        length = float(info.get("length", 0.0)) if info else 0.0
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return bool(math.isfinite(length) and length < 0)


def load_volume(sources: list[tuple[str, Any, Any]], index: tuple, *,
                max_dim: int = DEFAULT_MAX_DIM, budget: int = DEFAULT_BUDGET,
                factor: tuple[int, int, int] | None = None,
                progress: Callable[[int, int], None] | None = None,
                cancelled: Callable[[], bool] | None = None, reverse_z: bool = False,
                limit_bytes: int | None = None, limit_why: str = "", bricks: bool = False) -> Volume:
    """Read the (Z, Y, X) volume of each source at *index*.

    *sources*: (name, stack, key) per channel; stack is an msr_reader.DataStack (mosaics
    already frozen by the caller), all with the same axes and shape.  *index*: one entry
    per axis of stack.axes[:-2] (the entry of the Z axis is ignored and may be a slice;
    missing entries are 0).  *factor* forces a downsampling, otherwise choose_factors
    decides; either is capped by cap_factors so the volume fits *limit_bytes* (memory_limit, its
    reason *limit_why*; without one: MAX_VOXELS_CHANNEL per channel, MAX_VOXELS_TOTAL in all), and the
    volume's note then says "capped".  Planes are read
    one at a time and block averaged (x/y blocks at the right and bottom edges, and the
    last group of planes, average the pixels that exist; the voxel size is factor times
    the source voxel, and the box ends at the last source plane: Volume.z_fraction), and
    *progress(done, total)* /
    *cancelled()* are called per plane (InterruptedError when cancelled).  uint8/uint16
    data stay integer (rounded means), everything else becomes float32 (NaN and inf are
    replaced by the smallest finite value).  *reverse_z* reads the planes last to first (Flip upward
    scans: a stack scanned upward shown like one scanned downward); Volume.upward and reversed_z say
    so.  *bricks*: channels larger than *max_dim* per side are drawn as bricks (brick_layout): choose_factors
    and the cap allow them, and the cap counts their textures' voxels.  Raises ValueError if the stacks have
    no Z axis or differ in axes or shape.
    """
    if not sources:
        raise ValueError("no channels to load")
    first = sources[0][1]
    axes, shape = first.axes, tuple(int(n) for n in first.shape)
    lead = axes[:-2]
    zi = lead.find("Z")
    if zi < 0:
        raise ValueError(f"{sources[0][0] or 'the stack'} has no Z axis (axes {axes})")
    for name, stack, _key in sources[1:]:
        if stack.axes != axes or tuple(int(n) for n in stack.shape) != shape:
            raise ValueError(f"{name}: axes {stack.axes} {tuple(stack.shape)} differ from {axes} {shape}")
    nz, ny, nx = shape[zi], shape[-2], shape[-1]
    index = tuple(index)
    idx = [0 if k == zi or k >= len(index) else int(index[k]) for k in range(len(lead))]
    voxel, unit, calibrated, note = _voxel_size(first)
    if factor is None:
        factor = choose_factors((nz, ny, nx), voxel, max_dim, budget, bricks)
    per_channel, total_voxels, cap_text = volume_caps([s for _n, s, _k in sources], limit_bytes, limit_why)
    (fx, fy, fz), capped = cap_factors((nz, ny, nx), factor, len(sources), per_channel, total_voxels,
                                       max_dim=max_dim if bricks else None)
    if capped:
        note = "; ".join(t for t in (note, f"binned further (capped): {cap_text}") if t)
    cz, cy, cx = -(-nz // fz), -(-ny // fy), -(-nx // fx)
    total, done = len(sources) * nz, 0
    channels = []
    for name, stack, key in sources:
        arr = stack.asarray()
        dt = np.dtype(arr.dtype)
        out_dtype = (np.dtype(np.uint8) if dt.kind == "u" and dt.itemsize == 1 else
                     np.dtype(np.uint16) if dt.kind == "u" and dt.itemsize == 2 else np.dtype(np.float32))
        out = np.empty((cz, cy, cx), out_dtype)
        acc, n_acc = None, 0
        for z in range(nz):
            if cancelled is not None and cancelled():
                raise InterruptedError("loading the volume was cancelled")
            idx[zi] = nz - 1 - z if reverse_z else z
            plane = np.asarray(arr[tuple(idx)])
            if fx == fy == fz == 1:
                out[z] = plane                       # casts float64 etc. to float32
            else:
                block = _block_mean(plane, fy, fx) if fx > 1 or fy > 1 else plane.astype(np.float64)
                if fz == 1:
                    out[z] = _store(block, out_dtype)
                else:
                    acc = block.astype(np.float64) if acc is None else acc + block
                    n_acc += 1
                    if n_acc == fz or z == nz - 1:
                        out[z // fz] = _store(acc / n_acc, out_dtype)
                        acc, n_acc = None, 0
            done += 1
            if progress is not None:
                progress(done, total)
        # a frozen mosaic caches every composed plane; each plane was needed only once
        cache = getattr(arr, "_cache", None)
        if hasattr(cache, "clear"):
            cache.clear()
        del arr
        channels.append(_channel(name, out, key))
    return Volume(channels=channels, voxel=(voxel[0] * fx, voxel[1] * fy, voxel[2] * fz), unit=unit,
                  factor=(fx, fy, fz), source_shape=(nz, ny, nx), source_voxel=voxel, calibrated=calibrated,
                  note=note, z_fraction=1.0 if nz % fz == 0 else nz / (cz * fz),
                  upward=scanned_upward(first), reversed_z=bool(reverse_z))


# -----------------------------------------------------------------------------
# ray geometry, overlays, reference renderer
# -----------------------------------------------------------------------------

@dataclass
class RaySetup:
    """Per-frame ray geometry, shared by the shader and render_cpu."""
    tex_from_pixel: np.ndarray   # 4x4: (px, py, s, 1) -> (u, v, w, 1); s = depth along the ray in screen µm
    step: float                  # distance between samples in s units
    alphacorr: float             # opacity correction exponent: physical step / reference length
    max_steps: int               # cap on samples per ray


def _positive(v, default: float = 1.0) -> float:
    v = float(v)
    return v if math.isfinite(v) and v > 0 else default


def _z_fraction(volume: Volume) -> float:
    f = _positive(getattr(volume, "z_fraction", 1.0))   # getattr: duck-typed volumes of older callers
    return f if f < 1.0 else 1.0


def _z_scale(volume: Volume) -> float:
    return _positive(getattr(volume, "z_scale", 1.0))


def ray_setup(camera: Camera, volume: Volume, w: int, h: int, sampling: float = 1.0,
              step_scale: float = 1.0) -> RaySetup:
    """Ray geometry for an output of w x h pixels (see the design notes for the formulas).

    M = T(0.5) @ diag(1/E) @ (1/zoom) [R^T | -R^T pan] @ Spix maps an output pixel and a
    depth s (screen µm) to texture coordinates; it is the inverse of
    Camera.screen_from_model up to the texture affine (whose z part covers only the
    filled part of the texture, Volume.z_fraction).  The samples are one (scaled) voxel
    apart along the ray direction (scaled by step_scale / sampling).  The opacity
    correction refers to the x voxel of the source data, so downsampling keeps the
    look, and to the true length of a step (z without Volume.z_scale), so stretching
    z does not change how opaque the volume looks.
    """
    ext = _extent(volume.extent)
    w, h = max(int(w), 1), max(int(h), 1)
    mu0 = Camera.base_um_per_px(ext, w, h)
    rot = np.asarray(camera.rotation, dtype=np.float64)
    zoom = float(camera.zoom)
    pix = np.array([[mu0, 0.0, 0.0, -w / 2.0 * mu0],
                    [0.0, mu0, 0.0, -h / 2.0 * mu0],
                    [0.0, 0.0, 1.0, 0.0],
                    [0.0, 0.0, 0.0, 1.0]])
    model = np.eye(4)
    model[:3, :3] = rot.T / zoom
    model[:3, 3] = -rot.T @ np.array([camera.pan[0], camera.pan[1], 0.0]) / zoom
    zf = _z_fraction(volume)
    tex = np.diag([1.0 / ext[0], 1.0 / ext[1], zf / ext[2], 1.0])
    tex[:3, 3] = (0.5, 0.5, 0.5 * zf)
    m = tex @ model @ pix
    n = rot[2]                                   # R^T e_z: the ray direction in model space
    k = _z_scale(volume)
    vox = np.array([v if v > 0 else 1.0 for v in (volume.voxel[0], volume.voxel[1], volume.voxel[2] * k)],
                   dtype=np.float64)
    base = 1.0 / math.sqrt(float(np.sum((n / vox) ** 2)))
    step_phys = base * float(step_scale) / max(float(sampling), 1e-6)
    ref = float(volume.source_voxel[0]) if volume.source_voxel[0] > 0 else float(vox[0])
    true_step = step_phys if k == 1.0 else step_phys * math.sqrt(n[0] ** 2 + n[1] ** 2 + (n[2] / k) ** 2)
    step = step_phys * zoom
    # no chord through the box is longer than its diagonal: enough samples for any ray (MAX_RAY_STEPS: safety)
    max_steps = int(min(MAX_RAY_STEPS, math.ceil(float(np.linalg.norm(ext)) * zoom / step) + 2))
    return RaySetup(tex_from_pixel=m, step=step, alphacorr=true_step / ref, max_steps=max_steps)


def channel_range(settings: RenderSettings, cs: ChannelSettings, volume: Volume,
                  zoom: float) -> tuple[np.ndarray, np.ndarray, float, float]:
    """(lo, hi, s_near, s_far) of a channel's rays, shared by the shader and render_cpu.

    lo / hi: its box in texture space (RenderSettings.crop and ChannelSettings.crop
    intersected); s_near / s_far: its near / far clipping in s units (zoom times the
    depth in model µm; -inf / inf when not clipped).
    """
    g = np.asarray(settings.crop, dtype=np.float64).reshape(6)
    c = np.asarray(cs.crop, dtype=np.float64).reshape(6)
    lo, hi = np.maximum(g[0::2], c[0::2]), np.minimum(g[1::2], c[1::2])
    zf = _z_fraction(volume)
    if zf != 1.0:
        lo[2], hi[2] = lo[2] * zf, hi[2] * zf
    near = -math.inf if cs.near is None else float(cs.near) * float(zoom)
    far = math.inf if cs.far is None else float(cs.far) * float(zoom)
    return lo, hi, near, far


def crop_from_tex(volume: Volume, box: CropBox | None) -> np.ndarray | None:
    """4x4: texture coordinates -> coordinates of the crop box *box*, which is [-1, 1]^3 there (None: no box).

    Shared by the shader (u_crop), render_cpu and the shadow pass."""
    if box is None:
        return None
    ext = _extent(volume.extent)
    zf = _z_fraction(volume)
    span = np.array([ext[0], ext[1], ext[2] / zf])
    model = np.eye(4)
    model[:3, :3] = np.diag(span)
    model[:3, 3] = -span * np.array([0.5, 0.5, 0.5 * zf])
    return box.box_from_model() @ model


def ranges_shared(ranges: list[tuple[np.ndarray, np.ndarray, float, float]]) -> bool:
    """True if every channel_range is the same (the ray casters then skip the per-channel tests)."""
    lo, hi, near, far = ranges[0] if ranges else (None, None, None, None)
    return all(np.array_equal(r[0], lo) and np.array_equal(r[1], hi) and r[2] == near and r[3] == far
               for r in ranges[1:])


# -----------------------------------------------------------------------------
# lighting and shadows (shared by the shader and render_cpu)
# -----------------------------------------------------------------------------

def light_from_angles(azimuth: float, elevation: float) -> tuple[float, float, float]:
    """The direction towards the light (screen or model axes, see RenderSettings) from angles in degrees:
    azimuth in the screen plane counter-clockwise from the right (90 = from above, 180 = from the left),
    elevation towards the viewer (90 = from the front, -90 = from behind)."""
    a, e = math.radians(float(azimuth)), math.radians(float(elevation))
    return (math.cos(e) * math.cos(a), -math.cos(e) * math.sin(a), -math.sin(e))


def light_angles(light_from) -> tuple[float, float]:
    """(azimuth, elevation) in degrees of a direction towards the light (the inverse of light_from_angles)."""
    v = _unit(light_from, LIGHT_FROM_DEFAULT)
    el = math.degrees(math.asin(max(-1.0, min(1.0, -float(v[2])))))
    az = math.degrees(math.atan2(-float(v[1]), float(v[0]))) if math.hypot(v[0], v[1]) > 1e-12 else 90.0
    return az % 360.0, el


def _unit(v, default) -> np.ndarray:
    a = np.asarray(v, dtype=np.float64).reshape(3)
    n = float(np.linalg.norm(a))
    if not (math.isfinite(n) and n > 1e-12):
        a, n = np.asarray(default, dtype=np.float64), 1.0
    return a / n


def light_vectors(camera: Camera, settings: RenderSettings) -> tuple[np.ndarray, np.ndarray]:
    """(L, H) in model space: L the direction the light travels (3Dscript's L), H = normalize(L + V) with V
    the viewing direction (3Dscript's half vector; zero when L points back at the viewer)."""
    rot = np.asarray(camera.rotation, dtype=np.float64)
    toward = _unit(settings.light_from, LIGHT_FROM_DEFAULT)
    if settings.light_frame != "sample":
        toward = rot.T @ toward                 # screen -> model
    L = -toward
    h = L + rot[2]                              # rot[2]: the viewing direction in model space
    n = float(np.linalg.norm(h))
    return L, (h / n if n > 1e-9 else np.zeros(3))


def light_from_in_frame(settings: RenderSettings, camera: Camera, frame: str) -> tuple[float, float, float]:
    """settings.light_from expressed in another light_frame, so switching the frame keeps the light where it is."""
    v = _unit(settings.light_from, LIGHT_FROM_DEFAULT)
    have = "sample" if settings.light_frame == "sample" else "view"    # anything else is drawn as "view"
    want = "sample" if frame == "sample" else "view"
    if want == have:
        return tuple(float(x) for x in v)
    rot = np.asarray(camera.rotation, dtype=np.float64)
    w = rot.T @ v if want == "sample" else rot @ v      # view -> model / model -> view
    return tuple(float(x) for x in _unit(w, LIGHT_FROM_DEFAULT))


@dataclass
class LightSetup:
    """What the lit ray casters need, per frame."""
    L: np.ndarray        # (3,) model space: the direction the light travels (unit)
    H: np.ndarray        # (3,) model space: 3Dscript's half vector
    gscale: np.ndarray   # (3,) index-space gradient -> model-space gradient: 1 / scaled voxel
    gtex: np.ndarray     # (3,) data texture coordinate -> gradient texture coordinate


def light_setup(camera: Camera, volume: Volume, settings: RenderSettings) -> LightSetup:
    L, H = light_vectors(camera, settings)
    vox = np.array([_positive(v) for v in volume.scaled_voxel], dtype=np.float64)
    d, h, w = volume.shape
    gtex = np.array([n / (2.0 * -(-n // 2)) if n > 0 else 1.0 for n in (w, h, d)], dtype=np.float64)
    return LightSetup(L=L, H=H, gscale=1.0 / vox, gtex=gtex)


def _half_plane(data: np.ndarray, z: int) -> np.ndarray:
    """Plane z of the half-resolution grid: 2 x 2 x 2 block means (blocks at odd ends: the voxels that exist)."""
    a = _block_mean(data[2 * z], 2, 2)
    if 2 * z + 1 < data.shape[0]:
        a = (a + _block_mean(data[2 * z + 1], 2, 2)) * 0.5
    return a.astype(np.float32, copy=False)


_GRADIENT_CANCEL = threading.local()   # per thread: the predicate of set_gradient_cancel


def set_gradient_cancel(cancelled: Callable[[], bool] | None) -> None:
    """gradient_volume in the calling thread raises InterruptedError before a slab once *cancelled()* is True (a
    worker that may be cancelled, msr_volume_view.GradientThread); None: it runs to the end (the default)."""
    _GRADIENT_CANCEL.cancelled = cancelled


def gradient_volume(data: np.ndarray) -> np.ndarray:
    """3Dscript's lighting normals of a (Z, Y, X) channel: (ceil(Z/2), ceil(Y/2), ceil(X/2), 4) uint8.

    The data are averaged in 2 x 2 x 2 blocks, then differentiated with 3Dscript's 3 x 3 x 3 kernel (the sums
    of the nine neighbours on either side, edges clamped) and normalized in index space; the voxel size enters
    per sample (LightSetup.gscale), so the texture stays valid when z_scale changes.  RGB = 128 + rint(127 g),
    g pointing to increasing intensity (0 where there is no gradient), A = 255.  Works in z slabs of about
    GRADIENT_SLAB_VOXELS half-resolution voxels; a thread can stop it between slabs (set_gradient_cancel).
    """
    d, h, w = (int(n) for n in data.shape)
    d2, h2, w2 = -(-d // 2), -(-h // 2), -(-w // 2)
    slab = max(1, GRADIENT_SLAB_VOXELS // max(1, h2 * w2))
    out = np.empty((d2, h2, w2, 4), np.uint8)
    out[..., 3] = 255
    planes: dict[int, np.ndarray] = {}
    cancelled = getattr(_GRADIENT_CANCEL, "cancelled", None)

    def half(z: int) -> np.ndarray:
        z = min(max(z, 0), d2 - 1)
        if z not in planes:
            planes[z] = _half_plane(data, z)
        return planes[z]

    for z0 in range(0, d2, slab):
        if cancelled is not None and cancelled():
            raise InterruptedError("computing the lighting normals was cancelled")
        z1 = min(d2, z0 + slab)
        a = np.stack([half(z) for z in range(z0 - 1, z1 + 1)])          # (n + 2, h2, w2), clamped halo
        for z in [k for k in planes if k < z1 - 1]:
            del planes[z]
        ap = np.pad(a, ((0, 0), (1, 1), (1, 1)), mode="edge")             # (n + 2, h2 + 2, w2 + 2)
        sz = ap[:-2] + ap[1:-1] + ap[2:]                                  # sum over z: (n, h2 + 2, w2 + 2)
        szy = sz[:, :-2] + sz[:, 1:-1] + sz[:, 2:]                        # ... and y: (n, h2, w2 + 2)
        gx = szy[:, :, 2:] - szy[:, :, :-2]
        szx = sz[:, :, :-2] + sz[:, :, 1:-1] + sz[:, :, 2:]               # z and x: (n, h2 + 2, w2)
        gy = szx[:, 2:] - szx[:, :-2]
        syx = ap[:, :-2] + ap[:, 1:-1] + ap[:, 2:]
        syx = syx[:, :, :-2] + syx[:, :, 1:-1] + syx[:, :, 2:]            # y and x: (n + 2, h2, w2)
        gz = syx[2:] - syx[:-2]
        norm = np.sqrt(gx * gx + gy * gy + gz * gz)
        scale = np.divide(127.0, norm, out=np.zeros_like(norm), where=norm > 0)
        for k, g in enumerate((gx, gy, gz)):
            out[z0:z1, :, :, k] = (np.rint(g * scale) + 128.0).astype(np.uint8)
    return out


def channel_gradient(channel: VolumeChannel) -> np.ndarray:
    """gradient_volume of the channel's data, computed once (the data of a VolumeChannel never change)."""
    if channel.gradient is None:
        channel.gradient = gradient_volume(channel.data)
    return channel.gradient


@dataclass
class ShadowSetup:
    """The shadow volume: T in (0, 1], the light that reaches each cell (shader pass and light_volume)."""
    shape: tuple[int, int, int]   # (Ds, Hs, Ws) cells over the whole texture ([0, 1]^3 texture space)
    step: np.ndarray              # (3,) texture-space step towards the light
    alphacorr: float              # opacity correction of a step (as RaySetup.alphacorr)
    max_steps: int
    zf: float                     # the box ends at w = z_fraction
    depth: np.ndarray = field(default_factory=lambda: np.zeros(4))   # (a, b): model depth = a . p + b (clipping)
    cells: np.ndarray = field(default_factory=lambda: np.ones(3))    # (3,) shadow cells per model µm (lookup offset)


def shadow_setup(volume: Volume, light: np.ndarray, camera: Camera | None = None) -> ShadowSetup:
    """The march of light_volume: cells of half the data grid (at most SHADOW_GRID per side), from each cell
    centre towards the light in steps of SHADOW_STEP data voxels, inside the volume box.  *camera*: the
    viewing direction, for the depth that near / far clipping refers to (ChannelSettings.near / far)."""
    d, h, w = volume.shape
    shape = tuple(min(SHADOW_GRID, max(1, -(-int(n) // 2))) for n in (d, h, w))
    ext = _extent(volume.extent)
    zf, k = _z_fraction(volume), _z_scale(volume)
    span = np.array([ext[0], ext[1], ext[2] / zf])                  # model µm per texture unit
    view = np.asarray(camera.rotation, dtype=np.float64)[2] if camera is not None else np.array([0.0, 0.0, 1.0])
    a = view * span
    depth = np.array([a[0], a[1], a[2], -float(a @ np.array([0.5, 0.5, 0.5 * zf]))])
    cells = np.array([shape[2], shape[1], shape[0]], dtype=np.float64) / span
    toward = -_unit(light, (0.0, 0.0, 1.0))
    vox = np.array([_positive(v) for v in volume.scaled_voxel], dtype=np.float64)
    base = 1.0 / math.sqrt(float(np.sum((toward / vox) ** 2)))   # one data voxel along the march, µm
    step_um = SHADOW_STEP * base
    step = np.array([toward[0] / ext[0], toward[1] / ext[1], toward[2] * zf / ext[2]]) * step_um
    ref = _positive(volume.source_voxel[0], float(vox[0]))
    true_um = step_um if k == 1.0 else step_um * math.sqrt(toward[0] ** 2 + toward[1] ** 2 + (toward[2] / k) ** 2)
    max_steps = int(min(SHADOW_MAX_STEPS, math.ceil(float(np.linalg.norm(ext)) / step_um) + 2))
    return ShadowSetup(shape=shape, step=step, alphacorr=true_um / ref, max_steps=max_steps, zf=zf, depth=depth,
                       cells=cells)


def shadow_casters(volume: Volume, channels: list[ChannelSettings], active: list[int],
                   settings: RenderSettings) -> list[tuple[int, np.ndarray, np.ndarray, float, float]]:
    """(volume channel index, lo, hi, near, far) of the channels that cast shadows: every rendered channel, in
    its box and its near / far clipping (model µm, -inf / inf when not clipped), as the ray caster draws it:
    what is cut away does not cast shadows either."""
    out = []
    for i in active:
        lo, hi, near, far = channel_range(settings, channels[i], volume, 1.0)
        out.append((i, lo, hi, near, far))
    return out


def light_volume(volume: Volume, channels: list[ChannelSettings], active: list[int], settings: RenderSettings,
                 sh: ShadowSetup) -> np.ndarray:
    """(Ds, Hs, Ws) transmittance towards the light, the numpy twin of the shader's shadow pass (slow).

    From each cell centre q, samples q + (SHADOW_BIAS + n + 0.5) * step inside the volume box (the bias: the
    cell's own surface does not shadow it); each casting channel adds weight * its opacity ramp (with the
    step's opacity correction) inside its box and its near / far range (depth = sh.depth . (p, 1)) and inside
    the crop box (RenderSettings.crop_box), and T *= 1 - min(sum, 1), until T < SHADOW_T_MIN.  Rounded to 8 bits like the shader's texture.
    """
    ds, hs, ws = sh.shape
    kk, jj, ii = np.meshgrid(np.arange(ds), np.arange(hs), np.arange(ws), indexing="ij")
    q = np.stack(((ii.ravel() + 0.5) / ws, (jj.ravel() + 0.5) / hs, (kk.ravel() + 0.5) / ds), axis=1)
    hit, s0, s1 = _slab(q, sh.step, np.zeros(3), np.array([1.0, 1.0, sh.zf]))
    s0 = np.maximum(s0, 0.0)
    T = np.ones(q.shape[0])
    casters = shadow_casters(volume, channels, active, settings)
    shape = volume.shape
    cm = crop_from_tex(volume, settings.crop_box)
    for n in range(sh.max_steps):
        t = SHADOW_BIAS + n + 0.5
        run = hit & (t < s1) & (T >= SHADOW_T_MIN)
        if not run.any():
            break
        live = np.flatnonzero(run & (t >= s0))
        if not live.size:
            continue
        p = q[live] + t * sh.step
        asum = np.zeros(live.size)
        dep = None
        kept = None if cm is None else np.all(np.abs(p @ cm[:3, :3].T + cm[:3, 3]) <= 1.0, axis=1)
        for i, lo, hi, near, far in casters:
            cs = channels[i]
            inside = np.all(p >= lo, axis=1) & np.all(p <= hi, axis=1)
            if kept is not None:
                inside &= kept
            if near > -math.inf or far < math.inf:
                if dep is None:
                    dep = p @ sh.depth[:3] + sh.depth[3]
                inside &= (dep >= near) & (dep < far)
            if not inside.any():
                continue
            v = _trilinear(volume.channels[i].data.reshape(-1), shape, p[inside])
            ra = np.clip((v - cs.amin) / max(cs.amax - cs.amin, TF_EPS), 0.0, 1.0)
            if cs.agamma != 1.0:
                ra = ra ** cs.agamma
            ra = 1.0 - (1.0 - ra) ** sh.alphacorr
            asum[inside] += cs.weight * ra
        T[live] *= 1.0 - np.minimum(asum, 1.0)
    return (np.floor(T * 255.0 + 0.5) / 255.0).reshape(ds, hs, ws)


_CORNERS = np.array(list(itertools.product((-0.5, 0.5), repeat=3)))      # index = 4 * ix + 2 * iy + iz


def box_edges(camera: Camera, volume: Volume, w: int, h: int,
              crop=None) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Edges of the box faces that face the viewer, in output pixels (3Dscript's bounding box).

    *crop*: (x0, x1, y0, y1, z0, z1) fractions of the box (RenderSettings.crop) to draw
    instead of the whole box; nothing when it is empty.
    """
    if volume is None or not volume.channels:
        return []
    ext = _extent(volume.extent)
    rot = np.asarray(camera.rotation, dtype=np.float64)
    if crop is None:
        corners = _CORNERS * ext
    else:
        c = np.clip(np.asarray(crop, dtype=np.float64).reshape(6), 0.0, 1.0)
        if not (c[1::2] > c[0::2]).all():
            return []
        corners = np.where(_CORNERS < 0, (c[0::2] - 0.5) * ext, (c[1::2] - 0.5) * ext)
    pts = camera.project(corners, ext, w, h)
    edges: set[tuple[int, int]] = set()
    for axis in range(3):
        for side in (0, 1):
            normal = np.zeros(3)
            normal[axis] = 1.0 if side else -1.0
            if (rot @ normal)[2] >= -1e-9:       # faces away from the viewer, or edge-on
                continue
            face = [i for i in range(8) if (i >> (2 - axis)) & 1 == side]
            for a, b in itertools.combinations(face, 2):
                if bin(a ^ b).count("1") == 1:   # corners differ in one coordinate: an edge
                    edges.add((a, b))
    return [((float(pts[a, 0]), float(pts[a, 1])), (float(pts[b, 0]), float(pts[b, 1]))) for a, b in sorted(edges)]


# -----------------------------------------------------------------------------
# crop box: overlay geometry and the mouse gestures of the 3D view
# -----------------------------------------------------------------------------

CROP_FACES = tuple((axis, sign) for axis in range(3) for sign in (-1, 1))   # (box axis, -1 | +1)


@dataclass
class CropOverlay:
    """The crop box on the screen (output pixels): corners (8, 2) indexed like _CORNERS; edges (a, b, front),
    front when one of its two faces faces the viewer; handles (axis, sign, x, y, depth, front) at the face
    centres; hull: the box's outline (convex polygon, (k, 2))."""
    corners: np.ndarray
    edges: list[tuple[int, int, bool]]
    handles: list[tuple[int, int, float, float, float, bool]]
    hull: np.ndarray


def _facing(camera: Camera, box: CropBox, axis: int, sign: int) -> bool:
    """True if face (axis, sign) of *box* faces the viewer (its outward normal points out of the screen)."""
    return float((np.asarray(camera.rotation, dtype=np.float64) @ box.matrix()[:, axis])[2]) * sign < -1e-9


def _hull(points: np.ndarray) -> np.ndarray:
    """Convex hull (counter-clockwise, monotone chain) of (n, 2) points."""
    pts = sorted(set((float(x), float(y)) for x, y in points))
    if len(pts) < 3:
        return np.asarray(pts, dtype=np.float64).reshape(-1, 2)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=np.float64)


def crop_overlay(camera: Camera, volume: Volume, box: CropBox, w: float, h: float) -> CropOverlay:
    """Where *box* is drawn in a w x h output (see CropOverlay)."""
    ext = _extent(volume.extent)
    pts = camera.project(box.corners(), ext, w, h)
    edges = []
    for a in range(8):
        for k in range(3):
            if (a >> (2 - k)) & 1:
                continue
            b = a | (1 << (2 - k))
            i, j = (ax for ax in range(3) if ax != k)
            si, sj = (1 if (a >> (2 - ax)) & 1 else -1 for ax in (i, j))
            edges.append((a, b, _facing(camera, box, i, si) or _facing(camera, box, j, sj)))
    r = box.matrix()
    centers = np.array([np.asarray(box.center) + r[:, axis] * sign * box.size[axis] / 2.0
                        for axis, sign in CROP_FACES])
    hp = camera.project(centers, ext, w, h)
    handles = [(axis, sign, float(hp[n, 0]), float(hp[n, 1]), float(hp[n, 2]), _facing(camera, box, axis, sign))
               for n, (axis, sign) in enumerate(CROP_FACES)]
    return CropOverlay(pts[:, :2], edges, handles, _hull(pts[:, :2]))


def _um_per_screen_px(camera: Camera, extent, w: float, h: float) -> float:
    return Camera.base_um_per_px(_extent(extent), w, h) / max(float(camera.zoom), 1e-12)


def crop_face_drag(box: CropBox, camera: Camera, extent, w: float, h: float, axis: int, sign: int,
                   dx: float, dy: float) -> CropBox:
    """*box* with face (axis, sign) moved along its normal by the screen drag (dx, dy) pixels; the opposite
    face stays.  A face that looks at the viewer (its normal nearly along the view) follows the vertical drag:
    up pulls it towards the viewer."""
    r = box.matrix()
    n = r[:, axis] * sign
    ns = np.asarray(camera.rotation, dtype=np.float64) @ n
    d2 = ns[:2]
    length = float(np.linalg.norm(d2))
    mu = _um_per_screen_px(camera, extent, w, h)
    if length >= 0.25:
        t = (dx * d2[0] + dy * d2[1]) * mu / (length * length)
    else:
        t = (-dy if ns[2] < 0 else dy) * mu
    size = np.asarray(box.size, dtype=np.float64).copy()
    limit = 3.0 * float(np.linalg.norm(_extent(extent)))
    new = min(max(size[axis] + t, MIN_CROP_UM), max(limit, size[axis]))
    center = np.asarray(box.center) + n * (new - size[axis]) / 2.0
    size[axis] = new
    return box.with_(center=center, size=size)


def crop_move(box: CropBox, camera: Camera, extent, w: float, h: float, dx: float, dy: float) -> CropBox:
    """*box* moved with the mouse in the plane of the screen by (dx, dy) pixels."""
    mu = _um_per_screen_px(camera, extent, w, h)
    shift = np.asarray(camera.rotation, dtype=np.float64).T @ np.array([dx * mu, dy * mu, 0.0])
    return box.with_(center=np.asarray(box.center) + shift)


def crop_tilt(box: CropBox, dx: float, dy: float, camera: Camera) -> CropBox:
    """*box* turned about its centre like the view by a drag of (dx, dy) pixels (Camera.rotate_by: about the
    screen y and x axes, the front follows the mouse)."""
    cr = np.asarray(camera.rotation, dtype=np.float64)
    rs = _rot_y(-ROT_SPEED * dx) @ _rot_x(ROT_SPEED * dy)
    return box.with_(rotation=cr.T @ rs @ cr @ box.matrix())


def crop_align(box: CropBox, camera: Camera) -> CropBox:
    """*box* turned so its axes are the screen axes (x right, y down, z into the screen), enlarged to hold the
    box as it was: its front face is then parallel to the screen."""
    rot = np.asarray(camera.rotation, dtype=np.float64).T
    m = np.abs(rot.T @ box.matrix())
    return box.with_(size=m @ np.asarray(box.size, dtype=np.float64), rotation=rot)


def crop_untilted(box: CropBox) -> CropBox:
    """*box* with its tilt removed (axes along the volume's), same centre and size."""
    return box.with_(rotation=np.eye(3))


def axes_tripod(camera: Camera, length: float = 40.0) -> list[tuple[str, tuple[float, float]]]:
    """('x' | 'y' | 'z', (dx, dy)) screen offsets of the three model axes, for an orientation tripod.

    Sorted back to front (the axis pointing furthest into the screen first), so drawing
    in this order puts the axis nearest to the viewer on top.
    """
    rot = np.asarray(camera.rotation, dtype=np.float64)
    order = sorted(range(3), key=lambda i: -rot[2, i])
    return [("xyz"[i], (float(rot[0, i] * length), float(rot[1, i] * length))) for i in order]


@dataclass
class ScaleBarGeometry:
    """Where the scale bar goes on a w x h output (pixels), from scalebar_geometry."""
    kind: str                    # "view" (in the plane of the screen) or "object" (three legs along the box)
    position: str                # the SCALEBAR_POSITIONS name
    length: float                # in volume units, true length (z without z_scale)
    unit: str
    segments: list[tuple[str, tuple[float, float], tuple[float, float]]]   # ("" | "x" | "y" | "z", start, end)
    label_at: tuple[float, float]
    label_align: tuple[int, int]   # the label extends right (+1) or left (-1), down (+1) or up (-1) of label_at
    color: tuple[float, float, float]
    width: float
    z_scale: float = 1.0


def scalebar_geometry(camera: Camera, volume: Volume | None, settings: RenderSettings, w: float,
                      h: float) -> ScaleBarGeometry | None:
    """The scale bar of a w x h output, or None (hidden, no volume, or shorter than 4 pixels).

    "view - *": a bar in the plane of the screen at that corner, settings.scalebar_offset
    from the edges; exact only for lengths parallel to the screen.  "object - *": legs of
    the same true length along the box edges x, y and z from that corner of the box
    (3Dscript: left -x, right +x, upper -y, lower +y, front the first plane, back the
    last), moved outwards by a third of scalebar_offset (pixels' worth of µm, so a bar
    at the default offset stays inside a fitted view); exact in any rotation, and with
    z_scale the z leg is drawn with its true length.  The automatic length is a 1-2-5
    value near 0.18 of the width, so it follows the zoom; an object bar takes the
    largest 1-2-5 value that fits the shortest box side instead, if that is at least
    20 pixels long.
    """
    if volume is None or not volume.channels or not settings.show_scalebar:
        return None
    from msr_widgets import fmt_length, nice_length  # lazy: msr_widgets needs Qt, this module does not
    per_px = camera.um_per_px(volume.extent, w, h)
    if not per_px > 0 or not math.isfinite(per_px):
        return None
    position = settings.scalebar_position if settings.scalebar_position in SCALEBAR_POSITIONS else SCALEBAR_DEFAULT
    length = settings.scalebar_length
    auto = length is None or not (math.isfinite(float(length)) and float(length) > 0)
    if auto:
        length = nice_length(0.18 * w * per_px)
    length = float(length)
    width, offset = max(float(settings.scalebar_width), 0.0), float(settings.scalebar_offset)
    color = tuple(float(c) for c in settings.scalebar_color[:3])
    k = _z_scale(volume)
    left, upper = "left" in position, "upper" in position
    if position.startswith("view"):
        px = length / per_px
        if px < 4:
            return None
        x0 = offset if left else w - offset - px
        y = offset + width / 2.0 if upper else h - offset - width / 2.0
        label = (x0 if left else x0 + px, y + width / 2.0 + 4.0 if upper else y - width / 2.0 - 4.0)
        return ScaleBarGeometry("view", position, length, volume.unit, [("", (x0, y), (x0 + px, y))], label,
                                (1 if left else -1, 1 if upper else -1), color, width, k)
    ext = _extent(volume.extent)
    if auto:
        fit = _nice_floor(min(length, float(np.min(ext / (1.0, 1.0, k)))))
        if fit / per_px >= 20.0:
            length = fit
    mul = np.array([-1.0 if left else 1.0, -1.0 if upper else 1.0, -1.0 if "front" in position else 1.0])
    p0 = mul * (ext / 2.0 + offset / 3.0 * per_px)
    ends = [p0 - mul * np.array([length, 0.0, 0.0]), p0 - mul * np.array([0.0, length, 0.0]),
            p0 - mul * np.array([0.0, 0.0, length * k])]
    pts = camera.project(np.array([p0, *ends, (0.0, 0.0, 0.0)]), ext, w, h)
    if max(math.hypot(*(pts[i, :2] - pts[0, :2])) for i in (1, 2, 3)) < 4:
        return None
    start = (float(pts[0, 0]), float(pts[0, 1]))
    segments = [(name, start, (float(pts[i, 0]), float(pts[i, 1]))) for i, name in ((1, "x"), (2, "y"), (3, "z"))]
    # the label goes beside the corner, in a quadrant that no leg points into and that is on the screen
    # (ties: away from the box centre); its size is estimated from the text
    pad = width / 2.0 + 4.0
    tw, th = 7.0 * len(fmt_length(length, volume.unit) + scalebar_suffix(k)) + 10.0, 20.0
    legs = [d / np.linalg.norm(d) for d in (pts[1:4, :2] - pts[0, :2]) if np.linalg.norm(d) > 2.0]
    out = pts[0, :2] - pts[4, :2]
    away = (1 if out[0] >= 0 else -1, 1 if out[1] >= 0 else -1)

    def score(q: tuple[int, int]) -> float:
        x, y = start[0] + q[0] * pad, start[1] + q[1] * pad
        x0, y0 = min(x, x + q[0] * tw), min(y, y + q[1] * th)
        outside = x0 < 0 or y0 < 0 or x0 + tw > w or y0 + th > h
        return max((float(leg @ q) for leg in legs), default=0.0) + (4.0 if outside else 0.0)

    align = min([away, (away[0], -away[1]), (-away[0], away[1]), (-away[0], -away[1])], key=score)
    label = (start[0] + align[0] * pad, start[1] + align[1] * pad)
    return ScaleBarGeometry("object", position, length, volume.unit, segments, label, align, color, width, k)


def z_scale_text(k: float) -> str:
    """The note "z ×k" on images whose z is shown stretched by k."""
    return f"z ×{k:.3g}"


def scalebar_suffix(k: float) -> str:
    """What the scale bar label gets for a z scale k: " (z ×k)", or "" when k is 1."""
    return "" if k == 1.0 else f" ({z_scale_text(k)})"


def _nice_floor(x: float) -> float:
    """The largest 1, 2 or 5 times a power of ten that is not above x (> 0)."""
    e = math.floor(math.log10(x))
    if 10.0 ** (e + 1) <= x * (1.0 + 1e-12):    # log10 rounded down at an exact power of ten
        e += 1
    for c in (5.0, 2.0):
        if c * 10.0 ** e <= x * (1.0 + 1e-12):
            return c * 10.0 ** e
    return 10.0 ** e


def rendered_channels(channels: list[ChannelSettings], volume: Volume | None) -> list[int]:
    """Indices of the channels that are rendered: visible, weight > 0, with data; at most MAX_CHANNELS."""
    if volume is None:
        return []
    n = min(len(channels), len(volume.channels))
    return [i for i in range(n) if channels[i].visible and channels[i].weight > 0][:MAX_CHANNELS]


def _slab(u0: np.ndarray, du: np.ndarray, lo: np.ndarray, hi: np.ndarray):
    """(hit, s_near, s_far) of rays u0 + s * du against the box [lo, hi] (slab test)."""
    n = u0.shape[0]
    s0, s1 = np.full(n, -np.inf), np.full(n, np.inf)
    hit = np.ones(n, bool)
    for i in range(3):
        if abs(du[i]) < 1e-12:
            hit &= (u0[:, i] >= lo[i]) & (u0[:, i] <= hi[i])
        else:
            t1, t2 = (lo[i] - u0[:, i]) / du[i], (hi[i] - u0[:, i]) / du[i]
            s0 = np.maximum(s0, np.minimum(t1, t2))
            s1 = np.minimum(s1, np.maximum(t1, t2))
    return hit & (s1 > s0), s0, s1


def _clipped_slab(u0: np.ndarray, du: np.ndarray, rng: tuple):
    """_slab against a channel_range: its box, then its near / far clipping."""
    lo, hi, near, far = rng
    hit, s0, s1 = _slab(u0, du, lo, hi)
    if near > -math.inf or far < math.inf:
        s0, s1 = np.maximum(s0, near), np.minimum(s1, far)
        hit &= s1 > s0
    return hit, s0, s1


def _trilinear(flat: np.ndarray, shape: tuple[int, int, int], u: np.ndarray) -> np.ndarray:
    """Values at texture coordinates u (n, 3): trilinear with clamp-to-edge, like GL_LINEAR."""
    d, h, w = shape
    x = np.clip(u[:, 0] * w - 0.5, 0.0, w - 1)
    y = np.clip(u[:, 1] * h - 0.5, 0.0, h - 1)
    z = np.clip(u[:, 2] * d - 0.5, 0.0, d - 1)
    x0, y0, z0 = (np.floor(c).astype(np.intp) for c in (x, y, z))
    fx, fy, fz = x - x0, y - y0, z - z0
    x1, y1, z1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1), np.minimum(z0 + 1, d - 1)

    def at(zz, yy, xx):
        return flat[(zz * h + yy) * w + xx].astype(np.float64)

    c00 = at(z0, y0, x0) * (1 - fx) + at(z0, y0, x1) * fx
    c01 = at(z0, y1, x0) * (1 - fx) + at(z0, y1, x1) * fx
    c10 = at(z1, y0, x0) * (1 - fx) + at(z1, y0, x1) * fx
    c11 = at(z1, y1, x0) * (1 - fx) + at(z1, y1, x1) * fx
    return (c00 * (1 - fy) + c01 * fy) * (1 - fz) + (c10 * (1 - fy) + c11 * fy) * fz


def _lut_lookup(table: np.ndarray, r: np.ndarray) -> np.ndarray:
    """Colours (n, 3) of a (256, 3) 0..1 table, linearly interpolated at index r * 255."""
    x = np.clip(r, 0.0, 1.0) * 255.0
    i0 = np.minimum(np.floor(x).astype(np.intp), 254)
    f = (x - i0)[:, None]
    return table[i0] * (1.0 - f) + table[i0 + 1] * f


def render_cpu(volume: Volume, channels: list[ChannelSettings], settings: RenderSettings,
               camera: Camera, w: int, h: int, step_scale: float = 1.0) -> np.ndarray:
    """Reference renderer: (h, w, 3) uint8, the same math as the shader (slow)."""
    w, h = max(int(w), 1), max(int(h), 1)
    bg = np.clip(np.asarray(settings.background[:3], dtype=np.float64), 0.0, 1.0)
    out = np.empty((h * w, 3))
    out[:] = bg
    active = rendered_channels(channels, volume)
    if active:
        _cast_rays(volume, channels, active, settings, camera, w, h, step_scale, out)
    return np.floor(np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8).reshape(h, w, 3)


def _cast_rays(volume: Volume, channels: list[ChannelSettings], active: list[int], settings: RenderSettings,
               camera: Camera, w: int, h: int, step_scale: float, out: np.ndarray, chunk: int = 32768) -> None:
    """Fill the hit pixels of *out* ((h * w, 3), background already set), in chunks of rays.

    The samples of a ray start at the entry into the union of the channels' boxes (trimmed to the crop box);
    a channel uses those within its own box and near / far range (channel_range).  The projections
    (PROJECTIONS) take the maximum, minimum or mean of the clamped colour ramp along the ray.
    """
    rs = ray_setup(camera, volume, w, h, settings.sampling, step_scale)
    m = rs.tex_from_pixel
    du = m[:3, 2]
    ranges = [channel_range(settings, channels[i], volume, camera.zoom) for i in active]
    shared = ranges_shared(ranges)
    bg = out[0].copy()
    algo = settings.algorithm
    mip = algo in PROJECTIONS     # a projection: no compositing, no lighting
    wcomb = 1.0 if algo == "combined" else 0.0
    cm = crop_from_tex(volume, settings.crop_box)
    cdu = None if cm is None else cm[:3, :3] @ du
    chans = [channels[i] for i in active]
    datas = [volume.channels[i].data for i in active]
    flats = [d.reshape(-1) for d in datas]
    shape = datas[0].shape
    luts = [c.lut_table().astype(np.float64) / 255.0 for c in chans]
    weights = np.array([c.weight for c in chans], dtype=np.float64)
    nch = len(chans)
    # lighting (transparency modes only): normals N per lit channel; shadows weight each sample's normal
    lits = [False] * nch if mip else [c.lit() for c in chans]
    if any(lits):
        ls = light_setup(camera, volume, settings)
        gshape = tuple(-(-int(n) // 2) for n in volume.shape)
        grads = [[channel_gradient(volume.channels[i])[..., k].reshape(-1) for k in range(3)] if lit else None
                 for i, lit in zip(active, lits)]
        coefs = [c.light_coefficients() for c in chans]
        tints = [c.light_tint() for c in chans]
        tflat = sh = None
        strength = min(max(float(settings.shadow_strength), 0.0), 1.0)
        if settings.shadows and strength > 0.0:
            sh = shadow_setup(volume, ls.L, camera)
            tflat = light_volume(volume, channels, active, settings, sh).reshape(-1)
            sgrid = np.array([sh.shape[2], sh.shape[1], sh.shape[0]], dtype=np.float64)

    def ramp(v, a, b, gamma):
        t = np.clip((v - a) / max(b - a, TF_EPS), 0.0, 1.0)
        return t if gamma == 1.0 else t ** gamma

    rows = max(1, chunk // w)
    for r0 in range(0, h, rows):
        r1 = min(h, r0 + rows)
        py, px = np.mgrid[r0:r1, 0:w]
        px, py = px.ravel() + 0.5, py.ravel() + 0.5
        u0 = np.outer(px, m[:3, 0]) + np.outer(py, m[:3, 1]) + m[:3, 3]
        if shared:
            a0 = a1 = None
            hit, s0, s1 = _clipped_slab(u0, du, ranges[0])
            ids = np.flatnonzero(hit)
            if not ids.size:
                continue
            s0, s1 = s0[ids], s1[ids]
        else:
            per = [_clipped_slab(u0, du, r) for r in ranges]
            hits = np.array([p[0] for p in per])
            ids = np.flatnonzero(hits.any(axis=0))
            if not ids.size:
                continue
            a0 = np.where(hits, np.array([p[1] for p in per]), np.inf)[:, ids].T     # (rays, channels)
            a1 = np.where(hits, np.array([p[2] for p in per]), -np.inf)[:, ids].T
            s0, s1 = a0.min(axis=1), a1.max(axis=1)
        u0 = u0[ids]
        if cm is not None:     # trimmed to the crop box
            hit_c, c0, c1 = _slab(u0 @ cm[:3, :3].T + cm[:3, 3], cdu, -np.ones(3), np.ones(3))
            s0, s1 = np.maximum(s0, c0), np.minimum(s1, c1)
            keep = np.flatnonzero(hit_c & (s1 > s0))
            if not keep.size:
                continue
            ids, u0, s0, s1 = ids[keep], u0[keep], s0[keep], s1[keep]
            if a0 is not None:
                a0, a1 = a0[keep], a1[keep]
        n = ids.size
        # samples k = 0, 1, ... with s0 + (k + 0.5) * step < s1, at most max_steps (as the shader loop)
        nsamp = np.clip(np.ceil((s1 - s0) / rs.step - 0.5), 0, rs.max_steps).astype(np.int64)
        done = nsamp == 0
        if mip:     # maximum: best from -1 up; minimum: from 2 down; mean: sum and count
            best = np.full((n, nch), 2.0 if algo == "minip" else -1.0)
            vbest = np.zeros((n, nch))
            count = np.zeros((n, nch))
        else:
            color = np.zeros((n, nch, 3))
            alpha = np.zeros((n, nch))
            normal = np.zeros((n, nch, 3)) if any(lits) else None
            shade = np.zeros((n, nch)) if any(lits) and tflat is not None else None
        for k in range(int(nsamp.max(initial=0))):
            live = np.flatnonzero(~done & (nsamp > k))
            if not live.size:
                break
            s = s0[live] + (k + 0.5) * rs.step
            p = u0[live] + s[:, None] * du
            for c, cs in enumerate(chans):
                inside = None if a0 is None else (s >= a0[live, c]) & (s < a1[live, c])
                if mip:
                    sel, ps = (live, p) if inside is None else (live[inside], p[inside])
                    v = _trilinear(flats[c], shape, ps)
                    if algo == "mean":
                        vbest[sel, c] += v
                        count[sel, c] += 1.0
                        continue
                    t = np.clip((v - cs.cmin) / max(cs.cmax - cs.cmin, TF_EPS), 0.0, 1.0)
                    # the first extremum wins (t^gamma is monotonic)
                    upd = t < best[sel, c] if algo == "minip" else t > best[sel, c]
                    rays = sel[upd]
                    best[rays, c] = t[upd]
                    vbest[rays, c] = v[upd]
                    continue
                gate = alpha[live, c] < SATURATED
                if inside is not None:
                    gate &= inside
                rays = live[gate]
                if not rays.size:
                    continue
                v = _trilinear(flats[c], shape, p[gate])
                rc = ramp(v, cs.cmin, cs.cmax, cs.cgamma)
                ra = ramp(v, cs.amin, cs.amax, cs.agamma)
                ra = 1.0 - (1.0 - ra) ** rs.alphacorr
                a = alpha[rays, c] + wcomb * (alpha[rays].sum(axis=1) - alpha[rays, c])
                tmp = cs.weight * np.maximum(1.0 - a, 0.0) * ra
                color[rays, c] += tmp[:, None] * _lut_lookup(luts[c], rc)
                alpha[rays, c] += tmp
                if lits[c]:
                    pg = p[gate]
                    g = np.stack([_trilinear(gf, gshape, pg * ls.gtex) for gf in grads[c]], axis=1)
                    g = (g - 128.0) / 127.0 * ls.gscale
                    ln = np.linalg.norm(g, axis=1)
                    g = np.where((ln > LIGHT_EPS)[:, None], g / np.maximum(ln, LIGHT_EPS)[:, None], 0.0)
                    normal[rays, c] += tmp[:, None] * g
                    if shade is not None:     # the light that reaches the sample, read SHADOW_OFFSET x the extent
                        # of a shadow cell along the normal outwards: the trilinear stencil lies outside the surface,
                        # also with anisotropic cells
                        reach = SHADOW_OFFSET * (np.abs(g) @ (1.0 / sh.cells))     # µm
                        off = g * reach[:, None] * (sh.cells / sgrid)
                        shade[rays, c] += tmp * (1.0 - strength * (1.0 - _trilinear(tflat, sh.shape, pg - off)))
            if wcomb and not mip:
                done[live] = alpha[live].sum(axis=1) >= SATURATED
            else:
                if not mip:
                    full = alpha[live] >= SATURATED
                elif algo == "mean":
                    full = np.zeros((live.size, nch), bool)
                elif algo == "minip":
                    full = best[live] <= 0.0
                else:
                    full = best[live] >= 1.0
                if a0 is not None:                   # a channel past its range is finished too
                    full |= s[:, None] >= a1[live]
                done[live] = full.all(axis=1)
        if mip:
            col = np.zeros((n, 3))
            a_sum = np.zeros(n)
            for c, cs in enumerate(chans):
                if algo == "mean":
                    got = count[:, c] > 0.0
                    vbest[got, c] /= count[got, c]
                    best[got, c] = np.clip((vbest[got, c] - cs.cmin) / max(cs.cmax - cs.cmin, TF_EPS), 0.0, 1.0)
                got = (best[:, c] <= 1.0) if algo == "minip" else (best[:, c] >= 0.0)
                rc = best[got, c] if cs.cgamma == 1.0 else best[got, c] ** cs.cgamma
                col[got] += cs.weight * _lut_lookup(luts[c], rc)
                a_sum[got] += cs.weight * ramp(vbest[got, c], cs.amin, cs.amax, cs.agamma)
            a_tot = np.clip(a_sum, 0.0, 1.0)[:, None]
            out[r0 * w + ids] = col + (1.0 - a_tot) * bg
        else:
            for c in range(nch):    # 3Dscript lights the accumulated colour before the channel weight
                if lits[c]:
                    ko, kd, ks, shin = coefs[c]
                    dl = np.maximum(normal[:, c] @ ls.L, 0.0)
                    dh = normal[:, c] @ ls.H
                    spec = np.where(dh > 0.0, np.maximum(dh, 0.0) ** shin, 0.0)
                    light = kd * dl + ks * spec
                    if shade is not None:     # times the ray's opacity-weighted mean light (shadows only darken)
                        light = light * np.where(alpha[:, c] > 0.0, shade[:, c] / np.maximum(alpha[:, c], 1e-30), 1.0)
                    color[:, c] = ko * color[:, c] + light[:, None] * tints[c]
            col = np.einsum("c,nck->nk", weights, color)
            a_tot = np.clip(alpha @ weights, 0.0, 1.0)[:, None]
            out[r0 * w + ids] = (a_tot * col if settings.double_alpha else col) + (1.0 - a_tot) * bg
