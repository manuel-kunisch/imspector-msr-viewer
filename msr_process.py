# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""
msr_process.py -- how a 2D frame is made from a stack, shared by the 2D view, its tools and the video export.

A frame is the plane at an index, or a projection over a window of planes along Z and / or T (maximum, minimum,
mean, sum or standard deviation of all planes, or of k planes around the current one: a thick slab of a z-stack,
a running mean of a timelapse), then binned in x and y (mean, sum or maximum of f x f pixels).  FrameSpec says
which; make_frame applies it to any array indexed by a tuple ((..., Y, X): numpy arrays, memory maps, mosaics).

numpy only, no Qt: everything here is tested without a display.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

PROJECTIONS = ("max", "min", "mean", "sum", "sd")
PROJECTION_NAMES = {"max": "Maximum", "min": "Minimum", "mean": "Mean", "sum": "Sum", "sd": "Standard deviation"}
PROJECTION_SHORT = {"max": "max", "min": "min", "mean": "mean", "sum": "sum", "sd": "SD"}
BIN_MODES = ("mean", "sum", "max")
BIN_NAMES = {"mean": "Mean", "sum": "Sum", "max": "Maximum"}
MAX_BIN = 16


# -----------------------------------------------------------------------------
# window projections
# -----------------------------------------------------------------------------

def window_bounds(i: int, n: int, k: int) -> tuple[int, int]:
    """[start, stop) of the window of *k* planes around plane *i* of *n*: all planes for k <= 0 or k >= n, else
    k planes centred on i (one more after i than before it for an even k) and shifted inwards at the ends, so
    every window has k planes (the same noise and, for a sum, the same brightness on every frame)."""
    n = int(n)
    k = int(k)
    if k <= 0 or k >= n:
        return 0, n
    start = int(i) - (k - 1) // 2
    start = min(max(start, 0), n - k)
    return start, start + k


def _sum_dtype(dtype: np.dtype) -> np.dtype:
    """Data type of a sum of values of *dtype*, wide enough for 65 537 planes of 16 bits (or 16 x 16 pixels
    of 32 bits): integers widen, floats stay float."""
    dtype = np.dtype(dtype)
    if dtype == np.bool_:
        return np.dtype(np.uint32)
    if np.issubdtype(dtype, np.unsignedinteger):
        return np.dtype(np.uint32 if dtype.itemsize <= 2 else np.uint64)
    if np.issubdtype(dtype, np.signedinteger):
        return np.dtype(np.int32 if dtype.itemsize <= 2 else np.int64)
    return np.dtype(np.float64 if dtype.itemsize > 4 else np.float32)


def projection_dtype(dtype, mode: str) -> np.dtype:
    """Data type of a projection of planes of *dtype*: max / min keep it, sum widens integers, mean and SD are
    float32 (float64 for float64 data)."""
    dtype = np.dtype(dtype)
    if mode in ("max", "min"):
        return dtype
    if mode == "sum":
        return _sum_dtype(dtype)
    return np.dtype(np.float64 if dtype == np.float64 else np.float32)


def project(get_plane, start: int, stop: int, mode: str) -> np.ndarray:
    """The projection of planes start .. stop - 1, each from get_plane(k), plane by plane (a memory-mapped or
    lazily read stack needs no more than two planes of memory).  "sd" is the sample standard deviation (n - 1),
    as ImageJ's Z Project; 0 for a single plane."""
    if mode not in PROJECTIONS:
        raise ValueError(f"unknown projection {mode!r}")
    if stop <= start:
        raise ValueError("empty projection window")
    out = sq = None
    n = stop - start
    for k in range(start, stop):
        plane = np.asarray(get_plane(k))
        if out is None:
            if mode in ("max", "min"):
                out = plane.copy()
            elif mode == "sum":
                out = plane.astype(_sum_dtype(plane.dtype))
            elif mode == "mean" and plane.dtype.kind in "biu" and plane.dtype.itemsize <= 2 and n <= 256:
                out = plane.astype(np.float32)     # integer sums below 2^24: exact in float32
            else:
                out = plane.astype(np.float64)
                if mode == "sd":
                    sq = out * out
            continue
        if mode == "max":
            np.maximum(out, plane, out=out)
        elif mode == "min":
            np.minimum(out, plane, out=out)
        elif mode == "sum" or out.dtype == np.float32:
            out += plane
        else:
            p = plane.astype(np.float64)
            out += p
            if mode == "sd":
                sq += p * p
    if mode == "mean":
        out /= n
        return out.astype(projection_dtype(plane.dtype, mode), copy=False)
    if mode == "sd":
        if n < 2:
            return np.zeros(out.shape, projection_dtype(plane.dtype, mode))
        var = (sq - out * out / n) / (n - 1)
        np.maximum(var, 0.0, out=var)        # rounding can make a constant pixel's variance a hair negative
        return np.sqrt(var).astype(projection_dtype(plane.dtype, mode), copy=False)
    return out


# -----------------------------------------------------------------------------
# binning
# -----------------------------------------------------------------------------

def bin_dtype(dtype, mode: str) -> np.dtype:
    """Data type of binned pixels: max keeps it, sum widens integers, mean is float32 (float64 for float64 and
    32 / 64-bit integers, which float32 cannot hold exactly)."""
    dtype = np.dtype(dtype)
    if mode == "max":
        return dtype
    if mode == "sum":
        return _sum_dtype(dtype)
    if dtype == np.float64 or (np.issubdtype(dtype, np.integer) and dtype.itemsize > 2):
        return np.dtype(np.float64)
    return np.dtype(np.float32)


def effective_bin(f: int, h: int, w: int) -> int:
    """The bin factor used for an image of h x w: *f* clamped to 1 .. min(h, w) (one binned pixel at least)."""
    return max(1, min(int(f), int(h), int(w)))


def bin2d(frame: np.ndarray, f: int, mode: str = "mean") -> np.ndarray:
    """*frame* (Y, X) binned by f x f pixels: their mean, sum or maximum, as ImageJ's Image > Transform > Bin.
    Rows and columns that do not fill a whole bin at the bottom and right are dropped.  f = 1 returns *frame*
    itself.  Accumulates the f² strided sub-grids (several times faster than a reshape and reduce)."""
    if mode not in BIN_MODES:
        raise ValueError(f"unknown binning {mode!r}")
    frame = np.asarray(frame)
    h, w = frame.shape[-2:]
    f = effective_bin(f, h, w)
    if f == 1:
        return frame
    hh, ww = h // f * f, w // f * f
    out_dtype = bin_dtype(frame.dtype, mode)
    acc = None
    for dy in range(f):
        for dx in range(f):
            v = frame[..., dy:hh:f, dx:ww:f]
            if acc is None:
                acc = v.copy() if mode == "max" else v.astype(out_dtype)
            elif mode == "max":
                np.maximum(acc, v, out=acc)
            else:
                acc += v
    if mode == "mean":
        acc *= acc.dtype.type(1.0 / (f * f))
    return acc


def bin_gain(f: int, mode: str) -> int:
    """How much brighter a binned pixel is than one pixel of the stack: f² for a sum, else 1."""
    return int(f) ** 2 if mode == "sum" else 1


# -----------------------------------------------------------------------------
# the frame pipeline
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Projection:
    """A projection along leading axis *axis* (index among the axes before Y, X): *mode* over the window of
    *window* planes around the current one (0 = all planes)."""
    axis: int
    mode: str
    window: int = 0


@dataclass(frozen=True)
class FrameSpec:
    """How a 2D frame is made: the projections, innermost first (Z before T: a running mean over T of maximum
    projections over Z), then binning by *bin* x *bin* pixels with *bin_mode*.  Hashable: a cache key."""
    projections: tuple = ()
    bin: int = 1
    bin_mode: str = "mean"

    @property
    def plain(self) -> bool:
        """One plane as stored: no projection and no binning."""
        return not self.projections and self.bin <= 1

    def unbinned(self) -> "FrameSpec":
        return replace(self, bin=1) if self.bin > 1 else self

    def without_axis(self, axis: int) -> "FrameSpec":
        """The spec without a projection over *axis* (e.g. a video that animates that axis)."""
        return replace(self, projections=tuple(p for p in self.projections if p.axis != axis))

    def projection_on(self, axis: int) -> Projection | None:
        return next((p for p in self.projections if p.axis == axis), None)

    def window(self, axis: int, i: int, n: int) -> tuple[int, int] | None:
        """[start, stop) of the planes of *axis* (n planes) that the frame at index i of that axis uses, or None
        when *axis* is not projected."""
        p = self.projection_on(axis)
        return None if p is None else window_bounds(i, n, p.window)

    def gain(self, shape: tuple, h: int | None = None, w: int | None = None) -> int:
        """How much brighter a pixel of the frame is than one pixel of the stack (sum projections and sum
        binning add values up), for a stack of leading *shape* and planes of h x w."""
        g = 1
        for p in self.projections:
            if p.mode == "sum" and p.axis < len(shape):
                lo, hi = window_bounds(0, shape[p.axis], p.window)
                g *= hi - lo
        f = self.bin if h is None or w is None else effective_bin(self.bin, h, w)
        return g * bin_gain(f, self.bin_mode)

    def output_dtype(self, dtype) -> np.dtype:
        dt = np.dtype(dtype)
        for p in self.projections:
            dt = projection_dtype(dt, p.mode)
        return bin_dtype(dt, self.bin_mode) if self.bin > 1 else dt


def neutral_index(idx: tuple, spec: FrameSpec) -> tuple:
    """*idx* with the index of every axis projected over all its planes set to -1: frames that differ only there
    are the same frame (a cache key)."""
    out = list(idx)
    for p in spec.projections:
        if p.window <= 0 and p.axis < len(out):
            out[p.axis] = -1
    return tuple(out)


def project_frame(arr, idx: tuple, projections: tuple, cache=None) -> np.ndarray:
    """The plane of *arr* at *idx*, or its projections (innermost first).  *cache*: optional callable
    cache(key, compute) -> frame that may keep the frames of the inner projections (a running mean over T of Z
    projections then computes each Z projection once); key = (index with all-plane axes neutral, projections)."""
    idx = tuple(int(i) for i in idx)
    if not projections:
        return np.asarray(arr[idx] if idx else arr)
    *inner, outer = projections
    inner = tuple(inner)
    n = int(arr.shape[outer.axis])
    start, stop = window_bounds(idx[outer.axis], n, outer.window)

    def plane(k: int) -> np.ndarray:
        pos = list(idx)
        pos[outer.axis] = k
        pos = tuple(pos)
        if not inner:
            return np.asarray(arr[pos])
        if cache is None:
            return project_frame(arr, pos, inner, None)
        key = (neutral_index(pos, FrameSpec(inner)), inner)
        return cache(key, lambda: project_frame(arr, pos, inner, cache))

    return project(plane, start, stop, outer.mode)


def make_frame(arr, idx: tuple, spec: FrameSpec, cache=None) -> np.ndarray:
    """The 2D frame of *arr* at *idx* as *spec* says: projections, then binning (see project_frame for
    *cache*; the final frame is not cached here)."""
    frame = project_frame(arr, idx, spec.projections, cache)
    return bin2d(frame, spec.bin, spec.bin_mode) if spec.bin > 1 else frame


def describe(spec: FrameSpec, axes: str, shape: tuple, idx: tuple | None = None) -> str:
    """Short text of what the frame is, e.g. "max Z 12–21 · bin 2 × 2 sum" ("" for a plain plane).  *axes*: the
    letters of the leading axes; *idx*: the current index (for the planes of a window)."""
    parts = []
    for p in spec.projections:
        letter = axes[p.axis] if p.axis < len(axes) else "?"
        n = shape[p.axis] if p.axis < len(shape) else 0
        if p.window <= 0 or p.window >= n:
            parts.append(f"{PROJECTION_SHORT[p.mode]} {letter}")
        elif idx is not None and p.axis < len(idx):
            a, b = window_bounds(idx[p.axis], n, p.window)
            parts.append(f"{PROJECTION_SHORT[p.mode]} {letter} {a + 1}–{b}")
        else:
            parts.append(f"{PROJECTION_SHORT[p.mode]} {p.window} {letter}")
    if spec.bin > 1:
        parts.append(f"bin {spec.bin} × {spec.bin}" + ("" if spec.bin_mode == "mean" else f" {spec.bin_mode}"))
    return " · ".join(parts)


def file_tag(spec: FrameSpec, axes: str, shape: tuple) -> str:
    """The same for a file name, e.g. "maxZ_mean5T_bin2sum" ("" for a plain plane)."""
    parts = []
    for p in spec.projections:
        letter = axes[p.axis] if p.axis < len(axes) else "Q"
        n = shape[p.axis] if p.axis < len(shape) else 0
        k = "" if p.window <= 0 or p.window >= n else str(p.window)
        parts.append(f"{p.mode}{k}{letter}")
    if spec.bin > 1:
        parts.append(f"bin{spec.bin}" + ("" if spec.bin_mode == "mean" else spec.bin_mode))
    return "_".join(parts)


# -----------------------------------------------------------------------------
# views of part of an array
# -----------------------------------------------------------------------------

class RegionArray:
    """Rows y0:y1 and columns x0:x1 of every plane of *arr*, as an array of shape (..., y1 - y0, x1 - x0) that
    make_frame accepts: a region's projections read only that region (a mosaic composes only that part)."""

    def __init__(self, arr, y0: int, y1: int, x0: int, x1: int):
        self.arr = arr
        h, w = arr.shape[-2:]
        self.y0, self.y1 = max(0, int(y0)), min(int(h), int(y1))
        self.x0, self.x1 = max(0, int(x0)), min(int(w), int(x1))
        self.y1, self.x1 = max(self.y1, self.y0), max(self.x1, self.x0)
        self.shape = tuple(arr.shape[:-2]) + (self.y1 - self.y0, self.x1 - self.x0)
        self.dtype = arr.dtype
        self.ndim = len(self.shape)

    def __getitem__(self, idx):
        if not isinstance(idx, tuple):
            idx = (idx,)
        lead = len(self.shape) - 2
        if len(idx) != lead or not all(isinstance(i, (int, np.integer)) for i in idx):
            raise IndexError("RegionArray takes one integer per leading axis")
        return np.asarray(self.arr[tuple(int(i) for i in idx) + (slice(self.y0, self.y1), slice(self.x0, self.x1))])

    def __array__(self, dtype=None, copy=None):
        a = np.asarray(self.arr[..., self.y0:self.y1, self.x0:self.x1])
        return a if dtype is None else a.astype(dtype)
