"""What a format adapter returns: the image series of a file, described without reading the pixels.

An adapter is a function ``open_<format>(path) -> FormatInfo`` in a module of this package.  The viewer reads
planes on demand (2D view, thumbnails, 3D loads, video and export all go plane by plane) through
``SeriesSpec.source`` or ``SeriesSpec.read_plane``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

# Axis letters (slowest first in SeriesSpec.axes; the last two are always 'YX'):
#   T time, Z focal planes, C channel, S samples of an RGB(A) pixel, H lifetime / TCSPC bins,
#   E wavelength (lambda scan), R tile / stage position / mosaic field, A angle, P phase, Q anything else.
AXIS_LETTERS = "TZCSHERAPQ"


@dataclass
class SeriesSpec:
    """One image series of a file, as an adapter describes it (no pixels read)."""

    name: str                    # series / scene / image name, '' if the file has none
    axes: str                    # axes of the data, slowest first, ending in 'YX', e.g. 'TZCYX'
    shape: tuple                 # size per axis (same length as axes)
    dtype: Any                   # numpy dtype of the pixels: kind b (bool), u, i or f
    # pixel access, one of the two:
    source: Any = None           # numpy-like (np.memmap, np.ndarray, h5py.Dataset, ...) with these axes, whose
                                 # basic indexing (ints and slices) returns numpy arrays
    read_plane: Callable | None = None   # f(index) -> 2D (Y, X) array; index: one int per non-YX axis, in order
    cache: bool = False          # True: reading a plane is expensive (decompression, decoding): decoded planes
                                 # are kept in a temporary file; False: the source is cheap to index again
    # calibration (None / [] = unknown):
    px: float | None = None      # pixel size x, µm
    py: float | None = None      # pixel size y, µm; None = as px (square pixels), 0 = y is not a length (a line
                                 # scan: y is time)
    dz: float | None = None      # z step, µm: distance between neighbouring planes (not total depth / n)
    dt: float | None = None      # frame interval, s
    timestamps: list = field(default_factory=list)   # per T index, s since the first frame (len = size of T)
    channels: list = field(default_factory=list)     # per C index: {'name': str, 'emission_nm': float | None,
                                                     #  'excitation_nm': float | None, 'color': '#rrggbb' or ''}
    date: str = ""               # acquisition date/time, ISO 8601, '' if unknown
    meta: dict = field(default_factory=dict)         # short {label: text} shown with the stack: objective, NA,
                                                     # immersion, zoom, detector, laser, pinhole, scan speed, ...
    properties: dict = field(default_factory=dict)   # flat {key: short text} of this series' own metadata
    rgb: bool = False            # True: axis 'S' holds R, G, B(, A) samples
    notes: list = field(default_factory=list)        # things the user should know, e.g. 'mosaic tiles not stitched'
    group: str | None = None     # series with the same group are channels of one acquisition (composite, calibration
                                 # 'apply to all'), e.g. the stacks of an Abberior measurement; None: the series alone


@dataclass
class FormatInfo:
    """What an adapter found in a file."""

    kind: str                    # format name shown to the user, e.g. 'Zeiss CZI', 'Leica LIF'
    version: str = ""            # format / file version text
    software: str = ""           # acquisition software and version, if recorded
    series: list = field(default_factory=list)       # SeriesSpec per image series (pyramids: full resolution only)
    properties: dict = field(default_factory=dict)   # flat {key: short text} of file-level metadata
    metadata: list = field(default_factory=list)     # what was found, e.g. ['metadata XML', 'time stamps']
    warnings: list = field(default_factory=list)
    close: Callable | None = None                    # releases the open file(s)
