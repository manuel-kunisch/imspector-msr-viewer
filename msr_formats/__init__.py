"""
msr_formats -- other microscopy formats as stacks for the MSR viewer, read with native Python packages.

    format                     module          package
    Zeiss CZI                  czi             czifile
    Leica LIF / LOF / XLEF     leica           liffile
    Nikon ND2                  nikon           nd2
    Olympus OIB / OIF, OIR     olympus         oiffile, oirfile
    Abberior OBF (.obf, .msr)  abberior        obffile
    Imaris IMS                 imaris          h5py
    DeltaVision DV / R3D       deltavision     mrc
    ICS / IDS                  ics             (none)
    Becker & Hickl SDT         becker_hickl    sdtfile

As in msr_tiff.py, every channel (and every RGB sample) of every image series becomes one stack with the
interface of msr_reader.DataStack (geometry, calibration, metadata, asarray), so the viewer and its tools work
on these files as on .msr and TIFF files.  ImSpector Pro .msr files are never read here: only an .msr that
starts with the Abberior OBF signature ('OMAS_BF') comes to this module.

Each format has an adapter module (``open_<format>(path) -> FormatInfo``, see _spec.py) that describes the
image series of a file (axes, sizes, calibration in µm and s, channel names, metadata) without reading the
pixels.  Planes are read when they are shown, projected, loaded into 3D or exported: memory-mapped where the
file allows it, otherwise decoded plane by plane (formats with expensive decoding keep decoded planes in a
temporary file, so every plane is decoded once).  A module and its package are imported only when a file of
its format is opened.  None of this is a port of Bio-Formats: the packages read the formats themselves.

Python::

    import msr_formats as mf
    with mf.FormatFile("cells.czi") as f:
        for s in f.stacks:
            print(s.channel_id, s.axes, s.shape, s.pixel_size, s.step("Z"))
            plane = s.asarray()[0]        # numpy indexing; planes are read on demand
"""

from __future__ import annotations

import itertools
import mmap
import re
import os
import shutil
import tempfile
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

import msr_mosaic as mm
import msr_reader as mr
import msr_tiff as mt

from ._spec import AXIS_LETTERS, FormatInfo, SeriesSpec  # noqa: F401  (the adapters' interface)

# -----------------------------------------------------------------------------
# formats
# -----------------------------------------------------------------------------

# dimension label per axis letter; msr_reader._axis_letter maps the label back to the letter
_LABELS = {"Z": "Z", "T": "Time", "E": "Lambda", "H": "Lifetime", "R": "Tile", "A": "Angle", "P": "Phase",
           "Q": "Frame"}
MAX_PROPERTIES = 3000
_CHANNEL_KEY = re.compile(r"Channel (\d+)\b")   # a meta entry about channel <n> of the series (1-based)


@dataclass(frozen=True)
class Format:
    kind: str
    extensions: tuple
    module: str                  # adapter module of this package
    opener: str                  # its function: open_<format>(path) -> FormatInfo
    package: str                 # pip package it needs ('' = none)


FORMATS = (
    Format("Zeiss CZI", (".czi",), "czi", "open_czi", "czifile"),
    Format("Leica LIF / LOF / XLEF", (".lif", ".lof", ".xlef", ".xlif"), "leica", "open_lif", "liffile"),
    Format("Nikon ND2", (".nd2",), "nikon", "open_nd2", "nd2"),
    Format("Olympus OIB / OIF", (".oib", ".oif"), "olympus", "open_oib", "oiffile"),
    Format("Olympus OIR", (".oir",), "olympus", "open_oir", "oirfile"),
    Format("Abberior OBF", (".obf",), "abberior", "open_obf", "obffile"),
    Format("Imaris IMS", (".ims",), "imaris", "open_ims", "h5py"),
    Format("DeltaVision", (".dv", ".r3d"), "deltavision", "open_dv", "mrc"),
    Format("ICS", (".ics",), "ics", "open_ics", ""),
    Format("Becker & Hickl SDT", (".sdt",), "becker_hickl", "open_sdt", "sdtfile"),
)
EXTENSIONS = tuple(e for f in FORMATS for e in f.extensions)
OBF_MAGIC = b"OMAS_BF\n\xff\xff"


def is_obf(path) -> bool:
    """True for an Abberior Imspector OBF file (.obf, or an Abberior .msr): it starts with 'OMAS_BF\\n' 0xFFFF.
    ImSpector Pro .msr files (Miltenyi / LaVision BioTec) never do."""
    try:
        with open(mr._fs_path(os.fspath(path)), "rb") as f:
            return f.read(len(OBF_MAGIC)) == OBF_MAGIC
    except OSError:
        return False


def format_of(path) -> Format | None:
    """The format of a file: by its extension, an .msr only by its first bytes (Abberior OBF)."""
    low = os.fspath(path).lower()
    if low.endswith(".msr"):
        return next(f for f in FORMATS if f.opener == "open_obf") if is_obf(path) else None
    return next((f for f in FORMATS if low.endswith(f.extensions)), None)


def _adapter(module: str):
    """The adapter module of a format, imported (with its package) when a file of that format is first opened.
    Spelled out so that PyInstaller sees every module."""
    if module == "czi":
        from . import czi as m
    elif module == "leica":
        from . import leica as m
    elif module == "nikon":
        from . import nikon as m
    elif module == "olympus":
        from . import olympus as m
    elif module == "abberior":
        from . import abberior as m
    elif module == "imaris":
        from . import imaris as m
    elif module == "deltavision":
        from . import deltavision as m
    elif module == "ics":
        from . import ics as m
    elif module == "becker_hickl":
        from . import becker_hickl as m
    else:
        raise ValueError(f"no adapter module {module!r}")
    return m


def is_supported(path) -> bool:
    """A file this module reads (by extension; an .msr only if it is an Abberior OBF)."""
    return format_of(path) is not None


# -----------------------------------------------------------------------------
# stacks
# -----------------------------------------------------------------------------

@dataclass
class FormatStack(mt.ImportedStack):
    """One channel of an image series of a file read by an adapter of this module."""

    series_label: str = ""   # the image series it belongs to, for files with several ('' with one)
    group: str = ""          # stacks of one acquisition (composite, calibration scope): the series, unless the
                             # adapter groups several series (SeriesSpec.group)
    _array: Any = field(default=None, repr=False, compare=False)
    settings_label: ClassVar[str] = "Series metadata"

    def asarray(self):
        """Pixel data with axes :attr:`axes`: a memory-mapped view or an array-like that reads planes on demand
        (numpy indexing, returns numpy arrays).  ValueError once the file is closed."""
        if self._array is None:
            raise ValueError(f"{os.path.basename(self.path)} was closed")
        return self._array


class _PlaneStore:
    """Decoded planes of a file's expensive series in one temporary file, appended as they are decoded (disk use
    grows with the planes actually decoded; one file per opened file, not per series).  Unbuffered, so a full
    drive shows at the write; any error turns the store off for the file and its planes are decoded again."""

    KEEP_FREE = 5 << 30    # stop adding planes when the temporary folder's drive has less free space than this

    def __init__(self, owner: "FormatFile"):
        self.owner = owner
        self.file = None
        self.on = True
        self._budget = 0       # bytes that may be written before the free space is checked again

    def put(self, p: np.ndarray) -> int | None:
        """Append a plane; its offset, or None when the store is off (or just failed)."""
        if not self.on:
            return None
        try:
            data = memoryview(np.ascontiguousarray(p)).cast("B")
            if self._budget <= 0:   # every 256 MB
                free = shutil.disk_usage(tempfile.gettempdir()).free
                if free < self.KEEP_FREE + len(data):
                    raise OSError(f"less than {self.KEEP_FREE >> 30} GB free in the temporary folder")
                self._budget = 256 << 20
            if self.file is None:
                self.file = tempfile.TemporaryFile(prefix="msrviewer_planes_", buffering=0)
            off = self.file.seek(0, 2)
            done = 0
            while done < len(data):
                n = self.file.write(data[done:])
                if not n:
                    raise OSError("the temporary file took no more data")
                done += n
            self._budget -= len(data)
            return off
        except (OSError, ValueError) as exc:
            self._fail(exc)
            return None

    def get(self, off: int, nbytes: int, dtype: np.dtype, shape: tuple) -> np.ndarray | None:
        """A stored plane, or None if it cannot be read back (the store is then off)."""
        try:
            self.file.seek(off)
            buf = bytearray(nbytes)
            view, done = memoryview(buf), 0
            while done < nbytes:
                n = self.file.readinto(view[done:])
                if not n:
                    raise OSError("the temporary file ended early")
                done += n
            return np.frombuffer(buf, dtype).reshape(shape)
        except (OSError, ValueError, AttributeError) as exc:
            self._fail(exc)
            return None

    def _fail(self, exc: BaseException) -> None:
        self.on = False
        for s in self.owner._series:
            s.offsets.clear()
        self.close()
        self.owner._warn(f"decoded planes are no longer kept in a temporary file ({type(exc).__name__}: {exc}); "
                         "they are decoded again when needed")

    def close(self) -> None:
        if self.file is not None:
            try:
                self.file.close()   # a temporary file: deleted when closed
            except OSError:
                pass
            self.file = None


class _Series:
    """Pixel access of one image series: planes read through the adapter, one at a time (under the file's lock:
    the packages are not made for concurrent reads).  Decoded planes of an expensive format go into the file's
    plane store (each decoded once); all planes pass through the file's small least-recently-used cache."""

    def __init__(self, owner: "FormatFile", spec: SeriesSpec, dtype: np.dtype, shape: tuple):
        self.owner = owner
        self.spec = spec
        self.dtype = dtype
        self.lead = tuple(shape[:-2])
        self.plane_shape = tuple(shape[-2:])
        self.plane_bytes = int(np.prod(self.plane_shape)) * dtype.itemsize
        self.offsets: dict[tuple, int] = {}   # plane index -> its offset in the owner's plane store

    def plane(self, index: tuple) -> np.ndarray:
        owner = self.owner
        with owner._lock:
            key = (id(self), index)
            hit = owner._lru.get(key)
            if hit is not None:
                owner._lru.move_to_end(key)
                return hit
            if owner._closed:
                raise ValueError(f"{os.path.basename(owner.path)} was closed")
            p = None
            off = self.offsets.get(index)
            if off is not None:
                p = owner._store.get(off, self.plane_bytes, self.dtype, self.plane_shape)
            if p is None:
                p = self._read(index)
                if self.spec.cache:
                    off = owner._store.put(p)
                    if off is not None:
                        self.offsets[index] = off
            owner._remember(key, p)
            return p

    def _read(self, index: tuple) -> np.ndarray:
        spec = self.spec
        p = spec.read_plane(index) if spec.read_plane is not None else spec.source[index]
        p = np.asarray(p)
        if p.shape != self.plane_shape:
            raise ValueError(f"plane {index} of series '{spec.name}' has shape {p.shape}, "
                             f"expected {self.plane_shape}")
        if p.dtype != self.dtype:
            p = p.astype(self.dtype)
        return p

    def close(self) -> None:
        self.offsets.clear()


class _ChannelPlanes(mm._LazyPlanes):
    """One channel (and RGB sample) of a series as a read-only array-like; planes come from :class:`_Series`.
    (Not a MosaicArray: the viewer treats those as mosaics.)"""

    def __init__(self, series: _Series, fixed: dict, keep: list, shape: tuple):
        self.series = series
        self.fixed = fixed     # non-YX axis -> index (channel, RGB sample, size-1 axes)
        self.keep = keep       # non-YX axes of this array, in order
        self.shape = shape
        self.dtype = series.dtype

    def _plane(self, lead: tuple, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        index = [0] * len(self.series.lead)
        for i, v in self.fixed.items():
            index[i] = v
        for i, v in zip(self.keep, lead):
            index[i] = int(v)
        return self.series.plane(tuple(index))[y0:y1, x0:x1]


# -----------------------------------------------------------------------------
# files
# -----------------------------------------------------------------------------

class FormatFile(mt.ImportedFile):
    """A file of one of :data:`FORMATS` as stacks (:class:`FormatStack`), with the attributes of
    :class:`msr_tiff.ImportedFile` (and so of :class:`msr_reader.MSRFile` as far as the viewer uses them)."""

    properties_title = "File metadata"
    properties_label = "Metadata entries"

    def __init__(self, path):
        super().__init__(path)
        fmt = format_of(self.path)
        if fmt is None:
            raise ValueError(f"{os.path.basename(self.path)}: not a format msr_formats reads")
        self.format = fmt
        self.kind = fmt.kind
        self._lock = threading.RLock()
        self._closed = False
        self._series: list[_Series] = []
        self._lru: OrderedDict = OrderedDict()   # (series, plane index) -> plane, for all series of the file
        self._lru_bytes = 0
        self._store = _PlaneStore(self)
        self._close_info = None
        try:
            # long paths (240+ characters) with the \\?\ prefix, as msr_reader and msr_tiff open them; not for
            # Leica project files, whose image files are found by joining paths with '/'
            src = self.path if self.path.lower().endswith((".xlef", ".xlif", ".xlcf", ".xllf")) \
                else mr._fs_path(self.path)
            info = getattr(_adapter(fmt.module), fmt.opener)(src)
        except ModuleNotFoundError as exc:
            missing = (exc.name or "").split(".")[0]
            if not missing or missing == __name__:
                raise
            raise ValueError(f"{fmt.kind} files need the Python package {fmt.package or missing} "
                             f"(pip install {fmt.package or missing}): {exc}") from None
        self._close_info = info.close
        try:
            self._take(info)
        except Exception:
            self.close()
            raise

    def _take(self, info: FormatInfo) -> None:
        self.kind = info.kind or self.kind
        self.version = info.version or info.kind
        self.software = info.software
        self.metadata = list(info.metadata)
        self.warnings.extend(info.warnings)
        for k, v in itertools.islice(info.properties.items(), MAX_PROPERTIES):
            self.properties[str(k)] = mt._short(v)
            self.labels[str(k)] = self.kind
        self.series_count = len(info.series)
        for si, spec in enumerate(info.series):
            try:
                self._add_series(si, spec)
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                self._warn(f"series {si + 1} ({spec.name or 'unnamed'}, {spec.axes} "
                           f"{'x'.join(str(n) for n in spec.shape)}): {exc}")
        if not self.stacks:
            raise ValueError("no readable image data" + (f" ({self.warnings[-1]})" if self.warnings else ""))
        if len({st.series for st in self.stacks}) > 1:
            stem = os.path.splitext(os.path.basename(self.path))[0]
            for st in self.stacks:   # a series named like the file needs no label (OIR: the image vs. its reference)
                st.series_label = "" if st.name == stem else (st.name or f"series {st.series + 1}")

    def _add_series(self, si: int, spec: SeriesSpec) -> None:
        axes = str(spec.axes).upper()
        shape = tuple(int(n) for n in spec.shape)
        if len(axes) != len(shape) or not axes.endswith("YX") or len(set(axes)) != len(axes) \
                or any(a not in AXIS_LETTERS for a in axes[:-2]):
            raise ValueError(f"axes {spec.axes!r} do not fit shape {shape}")
        if min(shape, default=0) < 1:
            raise ValueError("empty image")
        dtype = np.dtype(spec.dtype)
        if dtype.kind not in "buif":
            raise ValueError(f"{dtype} pixels are not supported")
        dtype = np.dtype(np.uint8) if dtype.kind == "b" else dtype.newbyteorder("=")
        if spec.source is None and spec.read_plane is None:
            raise ValueError("no pixel access")
        lead = axes[:-2]
        ny, nx = shape[-2:]
        chan = [i for i, a in enumerate(lead) if a in "CS" and shape[i] > 1]
        drop = [i for i, a in enumerate(lead) if shape[i] == 1 and i not in chan]
        keep = [i for i in range(len(lead)) if i not in chan and i not in drop]
        letters = [lead[i] for i in keep]

        px, py = _positive(spec.px), _positive(spec.py if spec.py is not None else spec.px)
        steps = {"Z": (_positive(spec.dz), "µm"), "T": (_positive(spec.dt), "s")}
        sizes = [nx, ny] + [shape[i] for i in reversed(keep)]
        labels = ["X", "Y"] + [_LABELS[a] for a in reversed(letters)]
        lengths = [px * nx if px else 0.0, py * ny if py else 0.0]
        units = ["µm" if px else "", "µm" if py else ""]
        for i in reversed(keep):
            step, unit = steps.get(lead[i], (None, ""))
            lengths.append(step * mr.length_steps(lead[i], shape[i]) if step else 0.0)
            units.append(unit if step else "")
        n_t = next((shape[i] for i in keep if lead[i] == "T"), 0)
        times = _usable_times(spec.timestamps, n_t)
        if n_t > 1 and spec.timestamps and not times:
            note = "time stamps not usable (missing, constant or decreasing): the frame interval is used"
            if note not in self.metadata:
                self.metadata.append(note)

        # pixel access: a numpy view of a memory-mapped / loaded array, else planes on demand
        direct = isinstance(spec.source, np.ndarray) and spec.source.dtype == dtype and not spec.cache
        series = None if direct else _Series(self, spec, dtype, shape)
        if series is not None:
            self._series.append(series)
        access = ("memory-mapped" if _mapped(spec.source) else "in memory") if direct else \
            "read plane by plane" + (", decoded planes kept in a temporary file" if spec.cache else "")

        meta_base = {str(k): mt._short(v) for k, v in spec.meta.items()}
        for src, dst in (("Objective", "ObjectiveID"), ("NA", "ObjectiveNA"), ("Immersion", "ObjectiveImmersion"),
                         ("Magnification", "Magnification")):
            if meta_base.get(src):
                meta_base.setdefault(dst, meta_base[src])
        if spec.date:
            meta_base.setdefault("Creation Date", spec.date.replace("T", " "))
        props = {str(k): mt._short(v) for k, v in itertools.islice(spec.properties.items(), MAX_PROPERTIES)}
        for note in spec.notes:
            if note not in self.metadata:
                self.metadata.append(note)

        combos = list(itertools.product(*[range(shape[i]) for i in chan]))
        for k, combo in enumerate(combos):
            pick = {lead[i]: v for i, v in zip(chan, combo)}
            c = pick.get("C", 0)
            info = spec.channels[c] if c < len(spec.channels) and isinstance(spec.channels[c], dict) else {}
            name = str(info.get("name") or "").strip()
            if "S" in pick:
                s = pick["S"]
                sample = "RGBA"[s] if spec.rgb and s < 4 else f"S{s + 1}"
                name = f"{name} {sample}".strip()
            if not name and len(combos) > 1:
                name = f"C{c + 1}" if "C" in pick else f"C{k + 1}"
            # adapters describe every channel of a series as 'Channel <n> ...'; a stack keeps only its own
            meta = {k: v for k, v in meta_base.items()
                    if "C" not in pick or not (m := _CHANNEL_KEY.match(k)) or int(m.group(1)) == c + 1}
            for key, label in (("emission_nm", "Emission wavelength"), ("excitation_nm", "Excitation wavelength")):
                wl = _positive(info.get(key))
                if wl:
                    meta[label] = f"{wl:g} nm"
            if info.get("color"):
                meta["Channel color"] = str(info["color"])
            fixed = {i: v for i, v in zip(chan, combo)}
            fixed.update({i: 0 for i in drop})
            arr_shape = tuple(shape[i] for i in keep) + (ny, nx)
            if direct:
                sel = tuple(fixed.get(i, slice(None)) for i in range(len(lead))) + (slice(None), slice(None))
                arr = spec.source[sel]
            else:
                arr = _ChannelPlanes(series, fixed, keep, arr_shape)
            st = FormatStack(index=len(self.stacks), class_name=self.kind, schema=0, offset=0, path=self.path,
                             name=spec.name or "", time=mt._clock(spec.date), source=self.kind,
                             title=spec.name or "", meta=meta, channel_id=name, sizes=list(sizes),
                             lengths=list(lengths), labels=list(labels), units=list(units), timestamps=list(times),
                             dtype=dtype.name, properties=props,
                             header={"series": si, "axes": axes, "shape": list(shape)},
                             group=spec.group if spec.group is not None else f"series {si + 1}",
                             parse_mode=self.format.opener[len("open_"):], series=si, channel=k, access=access,
                             _array=arr)
            if st.shape != arr_shape or tuple(arr.shape) != arr_shape:
                raise ValueError(f"axes {axes} could not be mapped ({st.axes} {st.shape})")
            self.stacks.append(st)

    LRU_BYTES = 256 << 20   # planes kept in memory per file (all series together)

    def _remember(self, key, p: np.ndarray) -> None:
        """Keep a plane in the file's least-recently-used cache (at least the last one, whatever its size)."""
        self._lru[key] = p
        self._lru_bytes += p.nbytes
        while len(self._lru) > 1 and self._lru_bytes > self.LRU_BYTES:
            _, old = self._lru.popitem(last=False)
            self._lru_bytes -= old.nbytes

    def close(self) -> None:
        lock = getattr(self, "_lock", None)
        if lock is None:
            return
        with lock:
            if self._closed:
                return
            self._closed = True
            for st in self.stacks:   # drop the views: a memory-mapped file is released (Windows: unlocked) once
                st._array = None     # nothing else holds a view of it; asarray() then says the file was closed
            self._lru.clear()
            self._lru_bytes = 0
            for s in self._series:
                s.close()
            self._store.close()
            if self._close_info is not None:
                try:
                    self._close_info()
                except Exception:
                    pass
                self._close_info = None


def _mapped(arr) -> bool:
    """The array's memory is a memory map of a file (np.memmap, or an ndarray over an mmap buffer)."""
    base = arr
    for _ in range(32):
        if isinstance(base, (np.memmap, mmap.mmap)):
            return True
        nxt = base.obj if isinstance(base, memoryview) else getattr(base, "base", None)
        if nxt is None or nxt is base:
            return False
        base = nxt
    return False


def _usable_times(stamps, n_t: int) -> list[float]:
    """Per-frame times (s) if there is one per frame, all finite, not decreasing and not all equal; else []."""
    if n_t < 2 or len(stamps) != n_t:
        return []
    try:
        t = np.asarray([np.nan if v is None else v for v in stamps], dtype=np.float64)
    except (TypeError, ValueError):
        return []
    if not np.all(np.isfinite(t)) or np.any(np.diff(t) < 0) or not t[-1] > t[0]:
        return []
    return [float(v) for v in t]


def _positive(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) and f > 0 else None

