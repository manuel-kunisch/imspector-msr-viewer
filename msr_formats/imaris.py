"""Imaris IMS (HDF5, Imaris 5.5 file format) as FormatInfo, via h5py.

Layout used (Imaris file format 5.5):
  DataSet/ResolutionLevel 0/TimePoint t/Channel c/Data   (Z, Y, X) dataset, possibly padded to the chunk size:
                                                         cropped to DataSetInfo/Image X, Y, Z
  DataSetInfo/Image      X, Y, Z, ExtMin0..2, ExtMax0..2, Unit, RecordingDate, LensPower, NumericalAperture, ...
  DataSetInfo/Channel c  Name, Color 'r g b' (0..1), LSMExcitationWavelength / LSMEmissionWavelength, LSMPinhole
  DataSetInfo/TimeInfo   TimePoint1..N ('YYYY-MM-DD HH:MM:SS.fff', 1-based)
Attributes are stored as arrays of single bytes; they are joined and decoded here.

One series per file with axes TCZYX; only resolution level 0 (the full resolution) is used.  Pixels are read
through a small numpy-like wrapper (SeriesSpec.source): basic indexing reads just the requested part of the
HDF5 dataset(s).  Each (t, c) dataset is opened with an HDF5 chunk cache sized to hold one z-slab of chunks
(capped), so reading the planes of a gzip-compressed stack in order decompresses each chunk once.

Calibration: voxel size = (ExtMax - ExtMin) / size per axis (x, y and z alike): Imaris' extents are the
bounding box of the voxels, as Bio-Formats' ImarisHDFReader also assumes.  Unit from DataSetInfo/Image Unit
('um', 'nm', 'mm', 'm'); empty = µm (Imaris' default; Bio-Formats assumes µm too).  Time stamps from TimeInfo;
dt = median difference of the time stamps (the file has no frame interval field).
"""
from __future__ import annotations

import collections
import datetime as _dt
import json
import logging
import math
import ntpath
import os
import re
import sys
import threading

import numpy as np

from ._spec import FormatInfo, SeriesSpec

import h5py  # noqa: E402

_h5p_log = logging.getLogger("hdf5plugin")
_h5p_level = _h5p_log.level
_h5p_log.setLevel(logging.CRITICAL)   # the apps ship only some of its filters: it would log an error for each other one
try:   # registers the HDF5 compression filters h5py lacks: LZ4 (Imaris 10), zstd, Blosc, bitshuffle
    import hdf5plugin  # noqa: E402, F401
except ImportError:    # without it such files say so at open (see _describe)
    hdf5plugin = None
finally:
    _h5p_log.setLevel(_h5p_level)

log = logging.getLogger(__name__)

MAX_PROPS = 3000
CACHE_BUDGET = 512 << 20         # chunk-cache bytes for all open datasets of one file together
_UNIT_UM = {"": 1.0, "um": 1.0, "µm": 1.0, "micron": 1.0, "nm": 1e-3, "mm": 1e3, "cm": 1e4, "m": 1e6,
            "pm": 1e-6}
_UNSET = ("(name not specified)", "(description not specified)")


# -----------------------------------------------------------------------------
# attribute helpers
# -----------------------------------------------------------------------------

def _decode(b: bytes) -> str:
    """UTF-8, else Latin-1 (older writers store e.g. the unit 'µm' as the single byte 0xB5)."""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1")


def _text(v) -> str:
    """An Imaris attribute (array of single bytes, bytes, str or numbers) as text."""
    if isinstance(v, np.ndarray):
        if v.dtype.kind == "S":
            return _decode(b"".join(v.ravel().tolist())).rstrip("\x00")
        if v.dtype.kind == "U":
            return "".join(v.ravel().tolist())
        flat = v.ravel().tolist()
        return str(flat[0]) if len(flat) == 1 else " ".join(str(x) for x in flat)
    if isinstance(v, (bytes, np.bytes_)):
        return _decode(bytes(v)).rstrip("\x00")
    return str(v)


def _attrs(obj) -> dict:
    out = {}
    try:
        for k in obj.attrs:
            try:
                out[k] = _text(obj.attrs[k])
            except Exception as exc:  # unreadable attribute type
                out[k] = f"<{type(exc).__name__}>"
    except Exception:
        pass
    return out


def _short(value, limit: int = 300) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + " …"


def _put(out: dict, key: str, value, limit: int = MAX_PROPS) -> bool:
    if len(out) >= limit:
        return False
    out[key] = _short(value)
    return True


def _flatten_json(obj, prefix: str, out: dict) -> None:
    if len(out) >= MAX_PROPS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_json(v, f"{prefix}/{k}", out)
    elif isinstance(obj, list) and obj and all(isinstance(v, (dict, list)) for v in obj):
        for i, v in enumerate(obj):
            _flatten_json(v, f"{prefix}[{i}]", out)
    elif isinstance(obj, list):
        _put(out, prefix, ", ".join(str(v) for v in obj) if len(obj) <= 16 else f"{len(obj)} values")
    else:
        _put(out, prefix, obj)


def _put_attr(out: dict, key: str, value: str) -> None:
    s = value.strip()
    if s[:1] in "{[" and len(s) > 300:
        try:
            _flatten_json(json.loads(s), key, out)
            return
        except ValueError:
            pass
    _put(out, key, value)


def _num(text):
    try:
        v = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _int(text):
    v = _num(text)
    return int(v) if v is not None and v == int(v) else None


def _wavelength_nm(text) -> float | None:
    """'561 nm', '561 nm nm', '0.561 um', '561' -> nm."""
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*([a-zA-Zµμ]*)", str(text or ""))
    if not m:
        return None
    v = float(m.group(1))
    unit = m.group(2).lower().replace("μ", "µ")
    f = {"nm": 1.0, "um": 1e3, "µm": 1e3, "m": 1e9, "": 1.0}.get(unit)
    if f is None or v <= 0:
        return None
    v *= f
    return v if 100 <= v <= 20000 else None


def _color(text) -> str:
    vals = [_num(x) for x in str(text or "").split()]
    if len(vals) < 3 or any(v is None for v in vals[:3]):
        return ""
    r, g, b = (int(round(max(0.0, min(1.0, v)) * 255)) for v in vals[:3])
    return f"#{r:02x}{g:02x}{b:02x}"


def _parse_time(text) -> _dt.datetime | None:
    s = str(text or "").strip()
    s = re.sub(r"(\.\d{6})\d+$", r"\1", s)   # strptime's %f takes at most 6 digits ('...29.754000000' = ns)
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return _dt.datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _next_prime(n: int) -> int:
    n = max(int(n), 2)
    while True:
        if all(n % p for p in range(2, int(n ** 0.5) + 1)):
            return n
        n += 1


# -----------------------------------------------------------------------------
# pixel access
# -----------------------------------------------------------------------------

class _ImsSource:
    """(T, C, Z, Y, X) view of the level-0 datasets; basic indexing (ints, slices, Ellipsis) reads only what
    is asked for, cropped to the image size (the HDF5 datasets may be padded)."""

    def __init__(self, f, paths: dict, shape: tuple, dtype, chunks, itemsize: int, chunk_cache: int, lru: int):
        self._f = f
        self._paths = paths            # (t, c) -> dataset path (missing -> zeros)
        self.shape = tuple(int(n) for n in shape)
        self.dtype = np.dtype(dtype)
        self.ndim = 5
        self._lock = threading.RLock()
        self._open = collections.OrderedDict()
        self._lru = max(1, lru)
        self._dapl = None
        if chunks and chunk_cache > 0:
            # chunk cache for one z-slab of chunks (a plane read decodes all chunks of its slab), capped
            cz, cy, cx = (tuple(chunks) + (1, 1, 1))[:3]
            per_chunk = cz * cy * cx * itemsize
            n_slab = math.ceil(self.shape[3] / cy) * math.ceil(self.shape[4] / cx)
            nbytes = int(min(max(n_slab * per_chunk * 1.05, 1 << 20), chunk_cache))
            n_chunks = max(1, nbytes // max(per_chunk, 1))
            self._dapl = h5py.h5p.create(h5py.h5p.DATASET_ACCESS)
            self._dapl.set_chunk_cache(_next_prime(max(521, 20 * n_chunks)), nbytes, 1.0)
            self.chunk_cache_bytes = nbytes
        else:
            self.chunk_cache_bytes = 0

    @property
    def size(self) -> int:
        return int(np.prod(self.shape))

    @property
    def nbytes(self) -> int:
        return self.size * self.dtype.itemsize

    def __len__(self) -> int:
        return self.shape[0]

    def close(self) -> None:
        with self._lock:
            self._open.clear()

    def _dataset(self, t: int, c: int):
        key = (t, c)
        with self._lock:
            ds = self._open.get(key)
            if ds is not None:
                self._open.move_to_end(key)
                return ds
            path = self._paths.get(key)
            if path is None:
                return None
            try:
                ds = self._open_cached(path)
            except Exception as exc:
                log.warning("IMS dataset %s could not be opened: %s", path, exc)
                return None
            self._open[key] = ds
            while len(self._open) > self._lru:
                self._open.popitem(last=False)
            return ds

    def _open_cached(self, path: str):
        """The dataset with its own chunk cache (public h5py low-level API: h5d.open with an access plist).

        HDF5 shares one dataset object, and its chunk cache, among all open handles of a dataset: the access
        plist only takes effect if no other handle of the dataset is open (open_ims releases its probe)."""
        if self._dapl is None:
            return self._f[path]
        return h5py.Dataset(h5py.h5d.open(self._f.id, path.encode("utf-8"), dapl=self._dapl))

    def _key(self, key) -> list:
        if not isinstance(key, tuple):
            key = (key,)
        if any(k is Ellipsis for k in key):
            i = key.index(Ellipsis)
            key = key[:i] + (slice(None),) * (self.ndim - len(key) + 1) + key[i + 1:]
        if len(key) > self.ndim:
            raise IndexError(f"too many indices for shape {self.shape}")
        key = key + (slice(None),) * (self.ndim - len(key))
        out = []
        for k, n in zip(key, self.shape):
            if isinstance(k, slice):
                out.append(range(*k.indices(n)))
            elif isinstance(k, (int, np.integer)):
                i = int(k) + (n if k < 0 else 0)
                if not 0 <= i < n:
                    raise IndexError(f"index {k} out of range for size {n}")
                out.append(i)
            else:
                raise TypeError(f"only integers, slices and Ellipsis are supported, not {type(k).__name__}")
        return out

    def __getitem__(self, key) -> np.ndarray:
        sel = self._key(key)
        ts = [sel[0]] if isinstance(sel[0], int) else list(sel[0])
        cs = [sel[1]] if isinstance(sel[1], int) else list(sel[1])
        zyx = sel[2:]
        inner = tuple(len(r) for r in zyx if isinstance(r, range))
        out = np.zeros((len(ts), len(cs)) + inner, dtype=self.dtype)
        if out.size:
            for i, t in enumerate(ts):
                for j, c in enumerate(cs):
                    self._read(t, c, zyx, out[i, j, ...])   # '...': a 0-d view when z, y, x are all ints
        drop = tuple(0 if isinstance(s, int) else slice(None) for s in sel[:2])
        return out[drop]

    def _read(self, t: int, c: int, zyx: list, dest: np.ndarray) -> None:
        ds = self._dataset(t, c)
        if ds is None:
            return  # missing dataset: zeros
        h5sel, flip, place = [], [], []
        for r, n_ds in zip(zyx, ds.shape):
            if isinstance(r, int):
                if r >= n_ds:
                    return  # beyond a dataset smaller than the image: zeros
                h5sel.append(r)
                continue
            asc = r if r.step > 0 else r[::-1]           # h5py reads ascending slices only
            k = len(range(asc.start, min(asc.stop, n_ds), asc.step)) if asc.start < n_ds else 0
            if k == 0:
                return
            h5sel.append(slice(asc.start, asc.start + (k - 1) * asc.step + 1, asc.step))
            flip.append(r.step < 0)
            # where the k values go in dest along this axis (a reversed range ends with them)
            place.append(slice(len(r) - k, len(r)) if r.step < 0 else slice(0, k))
        data = np.asarray(ds[tuple(h5sel)])
        if any(flip):
            data = data[tuple(slice(None, None, -1) if fl else slice(None) for fl in flip)]
        dest[tuple(place)] = data


# -----------------------------------------------------------------------------
# the adapter
# -----------------------------------------------------------------------------

def _open_h5(path: str):
    try:
        return h5py.File(path, "r")
    except OSError as exc:
        if "lock" not in str(exc).lower():
            raise
        return h5py.File(path, "r", locking=False)   # network shares without file locking


def open_ims(path) -> FormatInfo:
    """Describe an Imaris .ims file; pixel data stay on disk."""
    path = os.fspath(path)
    with open(path, "rb") as fh:
        head = fh.read(8)
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        raise ValueError("an Imaris 3 file (TIFF, not HDF5): it opens with the TIFF reader")
    f = _open_h5(path)
    try:
        return _describe(path, f)
    except Exception:
        f.close()
        raise


class _Probe:
    """What the description needs of a dataset, without keeping it open."""

    def __init__(self, ds):
        self.shape = tuple(ds.shape)
        self.ndim = ds.ndim
        self.dtype = ds.dtype
        self.chunks = ds.chunks
        self.compression = ds.compression
        self.filters = []
        try:
            plist = ds.id.get_create_plist()
            self.filters = [plist.get_filter(i)[0] for i in range(plist.get_nfilters())]
        except Exception:
            pass


def _probe(f, path: str) -> _Probe:
    ds = f[path]
    probe = _Probe(ds)
    del ds  # last reference: h5py closes the dataset handle
    return probe


def _numbered(group, prefix: str) -> dict:
    out = {}
    if group is None:
        return out
    for k in group.keys():
        m = re.fullmatch(re.escape(prefix) + r" (\d+)", k)
        if m:
            out[int(m.group(1))] = k
    return out


def _describe(path: str, f) -> FormatInfo:
    info = FormatInfo(kind="Imaris IMS")
    warnings, notes = info.warnings, []
    root = _attrs(f)
    if "ImarisDataSet" not in root and "DataSet" not in f:
        raise ValueError("not an Imaris file (no ImarisDataSet attribute or DataSet group)")
    ds_dir = root.get("DataSetDirectoryName") or "DataSet"
    info_dir = root.get("DataSetInfoDirectoryName") or "DataSetInfo"
    info.version = f"Imaris file format {root.get('ImarisVersion', '?')}"
    n_sets = _int(root.get("NumberOfDataSets", "1")) or 1
    if n_sets > 1:
        warnings.append(f"{n_sets} data sets in the file; only the first ({ds_dir}) is read")
    info.metadata.append("HDF5 attributes (Imaris 5.5 layout)")
    for k, v in root.items():
        _put(info.properties, f"file {k}", v)
    _put(info.properties, "reader", f"h5py {h5py.__version__}, HDF5 {h5py.version.hdf5_version}")

    group_info = f.get(info_dir)
    groups = {}
    if group_info is not None:
        for k in group_info.keys():
            obj = group_info[k]
            if isinstance(obj, h5py.Group):
                groups[k] = _attrs(obj)
    image = groups.get("Image", {})
    custom = groups.get("CustomData", {})
    if image:
        info.metadata.append(f"{info_dir}/Image")

    data = f.get(ds_dir)
    levels = _numbered(data, "ResolutionLevel")
    if 0 not in levels:
        raise ValueError(f"no '{ds_dir}/ResolutionLevel 0'")
    lvl0 = data[levels[0]]
    tps = _numbered(lvl0, "TimePoint")
    if not tps:
        raise ValueError("no time points in resolution level 0")
    n_t = max(tps) + 1
    if sorted(tps) != list(range(n_t)):
        warnings.append(f"time points {sorted(set(range(n_t)) - set(tps))} missing (read as zeros)")
    first_tp = lvl0[tps[min(tps)]]
    chans = _numbered(first_tp, "Channel")
    if not chans:
        raise ValueError("no channels in the first time point")
    n_c = max(chans) + 1

    # datasets per (t, c)
    paths, missing = {}, []
    for t in range(n_t):
        for c in range(n_c):
            p = f"{ds_dir}/{levels[0]}/TimePoint {t}/Channel {c}/Data"
            if n_t * n_c <= 20000 and p not in f:
                missing.append((t, c))
                continue
            paths[(t, c)] = p
    if missing:
        warnings.append(f"{len(missing)} of {n_t * n_c} (time point, channel) datasets missing (read as zeros)")
    if not paths:
        raise ValueError("no image data")
    ds0 = _probe(f, paths[min(paths)])   # closed again: the pixel wrapper opens it with its chunk cache
    if ds0.ndim != 3:
        raise ValueError(f"level-0 dataset has {ds0.ndim} dimensions, expected 3 (Z, Y, X)")
    dtype = np.dtype(ds0.dtype)
    if dtype.kind not in "buif":
        raise ValueError(f"{dtype} pixels are not supported")
    if not dtype.isnative:
        dtype = dtype.newbyteorder("=")

    # image size: DataSetInfo/Image X, Y, Z, else the channel group's ImageSize*, else the dataset
    ch_attrs = _attrs(first_tp[chans[min(chans)]])
    size = {}
    for i, a in enumerate("XYZ"):
        v = _int(image.get(a))
        if v is None:
            v = _int(ch_attrs.get(f"ImageSize{a}"))
        if v is None:
            v = ds0.shape[2 - i]
            warnings.append(f"image size {a} not recorded; dataset size {v} used")
        size[a] = v
    pad = tuple(ds0.shape) != (size["Z"], size["Y"], size["X"])
    if any(d < s for d, s in zip(ds0.shape, (size["Z"], size["Y"], size["X"]))):
        warnings.append(f"dataset {ds0.shape} is smaller than the image {size['Z']}x{size['Y']}x{size['X']} "
                        "(missing part reads as zeros)")
    shape = (n_t, n_c, size["Z"], size["Y"], size["X"])

    # calibration
    unit = image.get("Unit", "").strip().lower().replace("μ", "µ")
    f_um = _UNIT_UM.get(unit)
    if f_um is None:
        warnings.append(f"unknown unit {image.get('Unit')!r}; sizes not calibrated")
    step = {}
    prov = {}
    for i, a in enumerate("XYZ"):
        lo, hi = _num(image.get(f"ExtMin{i}")), _num(image.get(f"ExtMax{i}"))
        if f_um is None or lo is None or hi is None or hi == lo or size[a] <= 0:
            step[a] = None
            continue
        step[a] = abs(hi - lo) / size[a] * f_um
        prov[a] = (f"(ExtMax{i} - ExtMin{i}) / {a} = ({image.get(f'ExtMax{i}')} - {image.get(f'ExtMin{i}')}) / "
                   f"{size[a]} {unit or 'um (unit not recorded, Imaris default)'}")
        if hi < lo:
            notes.append(f"{a} extent runs downward (ExtMax{i} < ExtMin{i})")
    if (image.get("OriginalFormat") and all(step[a] == 1.0 for a in "XY")
            and all(_num(image.get(f"ExtMin{i}")) == 0 for i in range(2))):
        notes.append(f"pixel size exactly 1 µm with extents 0..size (converted from {image.get('OriginalFormat')}): "
                     "possibly Imaris' default for uncalibrated data")

    # time stamps (TimeInfo TimePoint1..N, 1-based)
    tinfo = groups.get("TimeInfo", {})
    stamps = [_parse_time(tinfo.get(f"TimePoint{t + 1}")) for t in range(n_t)]
    timestamps, dt = [], None
    if n_t >= 2 and all(stamps):
        timestamps = [(s - stamps[0]).total_seconds() for s in stamps]
        d = np.diff(timestamps)
        if np.median(d) > 0:
            dt = float(np.median(d))
            prov["dt"] = "median difference of DataSetInfo/TimeInfo TimePoint1..N"
            info.metadata.append("time stamps (TimeInfo)")
        else:   # e.g. every time point stamped with the same date: no timing information
            warnings.append("TimeInfo time points do not increase; no time stamps")
            timestamps = []
    elif n_t >= 2:
        warnings.append("time points without a complete TimeInfo; no time stamps")
    rec = image.get("RecordingDate") or tinfo.get("TimePoint1", "")
    when = _parse_time(rec)
    date = when.isoformat() if when else ""

    # channels
    channels, per_ch = [], collections.defaultdict(dict)
    for c in range(n_c):
        a = groups.get(f"Channel {c}", {})
        name = a.get("Name", "")
        name = "" if name in _UNSET else name
        ex = _wavelength_nm(a.get("LSMExcitationWavelength") or a.get("ExcitationWavelength"))
        em = _wavelength_nm(a.get("LSMEmissionWavelength") or a.get("EmissionWavelength"))
        color = _color(a.get("Color"))
        channels.append({"name": name, "emission_nm": em, "excitation_nm": ex, "color": color})
        for key, label in (("LSMPinhole", "Pinhole"), ("Gain", "Gain"), ("Detector", "Detector")):
            if a.get(key):
                per_ch[label][c] = a[key]
    if any(groups.get(f"Channel {c}") for c in range(n_c)):
        info.metadata.append("channel names, colours, wavelengths")

    # meta: short labelled facts
    meta = {}
    if image.get("LensPower"):
        meta["Objective"] = f"{image['LensPower']}x"
    if image.get("NumericalAperture"):
        meta["NA"] = image["NumericalAperture"]
    if image.get("MicroscopeMode"):
        meta["Microscope"] = image["MicroscopeMode"]
    for label, vals in per_ch.items():
        uniq = set(vals.values())
        meta[label] = uniq.pop() if len(uniq) == 1 and len(vals) == n_c else ", ".join(
            f"{channels[c]['name'] or f'C{c}'}: {v}" for c, v in vals.items())
    if custom.get("BinningX"):
        meta["Binning"] = f"{custom['BinningX']}x{custom.get('BinningY', custom['BinningX'])}"
    psf = custom.get("PSF Settings Configuration V2", "")
    if psf:
        try:
            p = json.loads(psf)
            if "ObjectiveLensMagnification" in p and "Objective" not in meta:
                meta["Objective"] = f"{p['ObjectiveLensMagnification']:g}x"
            if p.get("ObjectiveLensNA") and "NA" not in meta:
                meta["NA"] = f"{p['ObjectiveLensNA']:g}"
            if p.get("SpecimenRefractiveIndex"):
                meta["Specimen RI"] = f"{p['SpecimenRefractiveIndex']:g}"
        except (ValueError, TypeError, AttributeError):
            pass
    if image.get("RecordingDate"):
        meta["Recorded"] = image["RecordingDate"]

    # software
    sw = []
    ids = groups.get("ImarisDataSet", {})
    if ids.get("Creator") or ids.get("Version"):
        sw.append(f"{ids.get('Creator', '')} {ids.get('Version', '')}".strip())
    if custom.get("FusionVersion"):
        sw.append(f"Fusion {custom['FusionVersion']}")
    if image.get("OriginalFormatFileIOVersion"):
        sw.append(image["OriginalFormatFileIOVersion"])
    info.software = "; ".join(sw)

    # properties: everything in DataSetInfo (series), root attributes and layout (file)
    props = {}
    for g, attrs in groups.items():
        for k, v in attrs.items():
            _put_attr(props, f"{g} {k}", v)
    _put(props, "datasets", f"{len(paths)} x {ds0.shape} {ds0.dtype}, chunks {ds0.chunks}, "
                            f"compression {ds0.compression or 'none'}")
    for a in "XYZ":
        if a in prov:
            _put(props, f"calibration {'px' if a == 'X' else 'py' if a == 'Y' else 'dz'}", prov[a])
    if "dt" in prov:
        _put(props, "calibration dt", prov["dt"])
    if len(props) >= MAX_PROPS:
        notes.append(f"properties capped at {MAX_PROPS}")
    if len(levels) > 1:
        notes.append(f"{len(levels)} resolution levels; full resolution (level 0) used")
    if pad:
        _put(props, "padding", f"datasets {ds0.shape} cropped to {size['Z']}x{size['Y']}x{size['X']}")

    # HDF5 filters of the data (public low-level API): decoding cost and filters h5py cannot apply
    filters = ds0.filters
    decoding = [fid for fid in filters if fid not in (h5py.h5z.FILTER_SHUFFLE, h5py.h5z.FILTER_FLETCHER32)]
    compressed = bool(decoding) or bool(ds0.compression)
    unavailable = [fid for fid in decoding if not h5py.h5z.filter_avail(fid)]
    if unavailable:   # every plane read would fail: say why at once
        lz4 = 32004 in unavailable
        raise ValueError(f"the pixel data are compressed with HDF5 filter(s) {unavailable}"
                         + (" (LZ4, as Imaris 10 writes)" if lz4 else "") + ", which h5py cannot decode"
                         + (": it needs the hdf5plugin package (pip install hdf5plugin)" if lz4 else ""))
    _put(props, "HDF5 filters", ", ".join(str(x) for x in filters) or "none")
    lru = max(2, min(n_c, 8))
    source = _ImsSource(f, paths, shape, dtype, ds0.chunks, np.dtype(ds0.dtype).itemsize, CACHE_BUDGET // lru, lru)
    if source.chunk_cache_bytes:
        _put(props, "chunk cache per open dataset", f"{source.chunk_cache_bytes / 2 ** 20:.1f} MiB (one z-slab of "
                                                    f"chunks), up to {lru} datasets open")
    name = image.get("Name", "")
    name = "" if name in _UNSET else (ntpath.basename(name) if ("\\" in name or "/" in name) else name)
    spec = SeriesSpec(name=name, axes="TCZYX", shape=shape, dtype=dtype, source=source, cache=compressed,
                      px=step["X"], py=step["Y"], dz=step["Z"], dt=dt, timestamps=timestamps, channels=channels,
                      date=date, meta=meta, properties=props, notes=notes)
    info.series.append(spec)

    def close() -> None:
        source.close()
        f.close()

    info.close = close
    return info
