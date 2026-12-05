"""Image Cytometry Standard (.ics header + .ids data, or ICS v2 with the data after 'end') adapter.

Own parser, no package.  Header semantics follow libics (the reference implementation) and Bio-Formats'
ICSReader (BSD):
  * line 1 holds two characters: field separator and line separator (libics getIcsSeparators; a '\\r' line
    separator followed by '\\n' counts as '\\n').
  * 'layout order' / 'layout sizes': first entry 'bits' (bits per sample), then the axes, FASTEST first.
  * 'representation byte_order 1 2 3 4': rank of each stored byte, 1 = least significant -> ascending =
    little endian, descending = big endian (libics IcsFillByteOrder / IcsReorderIds).
  * 'representation compression': uncompressed | gzip ('compress' in a v2 file means gzip, as libics reads it;
    v1 'compress' (LZW) is not supported).
  * data: v1 in the .ids file; v2 after the 'end' line of the .ics, unless 'source file' / 'source offset' say
    otherwise.
  * 'parameter scale' / 'parameter units': per order entry (index 0 = bits).  The scale is the sampling distance
    of that axis (x/y: pixel size, z: distance between planes, t: frame interval), not a range.
  * 'layout coordinates': libics: default 'video' = origin at the upper left pixel; Bio-Formats flips Y for files
    written by SVI Huygens ('history software' contains 'SVI').  Here: Y is flipped when the file says
    'cartesian' or comes from SVI software (flip_y=None), or as forced by flip_y=True/False.
  * sensor s_params LambdaEx / LambdaEm (nm, one value per channel), NumAperture, RefrInxMedium,
    RefrInxLensMedium, PinholeRadius (back-projected), ...; s_states say verified/estimated/default (Huygens).
"""
from __future__ import annotations

import datetime as _dt
import os
import sys
import threading
import zlib

import numpy as np

from ._spec import FormatInfo, SeriesSpec

_UM = {"µm": 1.0, "um": 1.0, "micrometer": 1.0, "micrometers": 1.0, "micrometre": 1.0, "micrometres": 1.0,
       "micron": 1.0, "microns": 1.0, "nm": 1e-3, "nanometer": 1e-3, "nanometers": 1e-3, "mm": 1e3,
       "millimeter": 1e3, "millimeters": 1e3, "m": 1e6, "meter": 1e6, "meters": 1e6, "metre": 1e6, "metres": 1e6}
_S = {"s": 1.0, "sec": 1.0, "second": 1.0, "seconds": 1.0, "ms": 1e-3, "msec": 1e-3, "millisecond": 1e-3,
      "milliseconds": 1e-3, "us": 1e-6, "µs": 1e-6, "microsecond": 1e-6, "microseconds": 1e-6, "ns": 1e-9,
      "min": 60.0, "minute": 60.0, "minutes": 60.0, "h": 3600.0, "hour": 3600.0, "hours": 3600.0}
_HEADER_LIMIT = 16 << 20
_GZ_STEP_MIN = 32 << 20      # checkpoint spacing of the gzip reader (uncompressed bytes)
_DATE_FORMATS = ("%a %d %b %Y %H:%M:%S", "%a %b %d %H:%M:%S %Y", "%A, %B %d, %Y %H:%M:%S", "%a %d %B %Y %H:%M:%S",
                 "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S", "%H:%M:%S %d/%m/%y",
                 "%H:%M:%S %d\\%m\\%y", "%d.%m.%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S")


def _short(value, limit: int = 300) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + " …"


def _unit(text) -> str:
    return str(text or "").strip().replace("μ", "µ").replace("\\u00b5", "µ").lower()


def _float(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _date(text: str) -> str:
    """ISO 8601 of a history date ('Fri 15 Mar 2019 15:13:13 UTC', ...), '' if not understood."""
    text = " ".join(str(text).split())
    for candidate in (text, text.rsplit(" ", 1)[0]):   # Bio-Formats drops the last token (time zone)
        for fmt in _DATE_FORMATS:
            try:
                return _dt.datetime.strptime(candidate, fmt).isoformat()
            except ValueError:
                pass
    return ""


# ---------------------------------------------------------------------------------------------------------
# header
# ---------------------------------------------------------------------------------------------------------

def _read_header(path: str) -> tuple[list[list[str]], int | None, str]:
    """Token lists of the header lines up to 'end', the byte offset after the 'end' line (None if no 'end'),
    and a description of the separators."""
    with open(path, "rb") as fh:
        raw = fh.read(1 << 16)
        if len(raw) < 3:
            raise ValueError("not an ICS file (too short)")
        sep1, sep2 = raw[0:1], raw[1:2]
        if sep1 == sep2:
            raise ValueError("not an ICS file (equal separators on the first line)")
        start = 2
        if sep2 == b"\r" and sep1 != b"\n" and raw[2:3] == b"\n":
            sep2, start = b"\n", 3
        lines, pos, end_offset = [], start, None
        while True:
            nl = raw.find(sep2, pos)
            if nl < 0:
                more = fh.read(1 << 16) if len(raw) < _HEADER_LIMIT else b""
                if not more:
                    if pos < len(raw):
                        lines.append(raw[pos:])
                    break
                raw += more
                continue
            line = raw[pos:nl]
            pos = nl + 1
            if sep2 == b"\n" and line.endswith(b"\r"):
                line = line[:-1]
            lines.append(line)
            if line.strip().lower() == b"end":
                end_offset = pos
                break
    out = []
    sep = sep1.decode("latin-1")
    for line in lines:
        text = line.decode("latin-1")
        toks = [t.strip() for t in (text.split(sep) if sep in text else text.split())]
        while toks and not toks[-1]:
            toks.pop()
        if toks:
            out.append(toks)
    return out, end_offset, f"field {sep1!r}, line {sep2!r}"


class _Header:
    def __init__(self, lines: list[list[str]]):
        self.version = ""
        self.filename = ""
        self.source_file = ""
        self.source_offset = None
        self.layout: dict[str, list[str]] = {}
        self.rep: dict[str, list[str]] = {}
        self.param: dict[str, list[str]] = {}
        self.s_params: dict[str, list[str]] = {}
        self.s_states: dict[str, list[str]] = {}
        self.sensor: dict[str, list[str]] = {}
        self.history: list[tuple[str, str]] = []
        self.other: list[tuple[str, str]] = []
        self.props: dict[str, str] = {}
        for toks in lines:
            cat = toks[0].lower()
            rest = toks[1:]
            if cat == "end":
                break
            if cat == "ics_version":
                self.version = " ".join(rest)
            elif cat == "filename":
                self.filename = " ".join(rest)
            elif cat == "source" and rest:
                key = rest[0].lower()
                if key == "file":
                    self.source_file = " ".join(rest[1:])
                elif key == "offset":
                    try:
                        self.source_offset = int(rest[1])
                    except (IndexError, ValueError):
                        pass
            elif cat == "layout" and rest:
                self.layout[rest[0].lower()] = rest[1:]
            elif cat == "representation" and rest:
                self.rep[rest[0].lower()] = rest[1:]
            elif cat == "parameter" and rest:
                self.param[rest[0].lower()] = rest[1:]
            elif cat == "sensor" and rest:
                key = rest[0].lower()
                if key == "s_params" and len(rest) > 1:
                    self.s_params[rest[1]] = rest[2:]
                elif key == "s_states" and len(rest) > 1:
                    self.s_states[rest[1]] = rest[2:]
                else:
                    self.sensor[key] = rest[1:]
            elif cat == "history":
                self.history.append((rest[0] if rest else "", " ".join(rest[1:])))
            else:
                self.other.append((cat, " ".join(rest)))
            n_key = 3 if cat == "sensor" and len(toks) > 2 and toks[1].lower() in ("s_params", "s_states") else 2
            key, value = " ".join(toks[:n_key]), " ".join(toks[n_key:])
            k, i = key, 2
            while k in self.props:
                k, i = f"{key} ({i})", i + 1
            if len(self.props) < 3000:
                self.props[k] = _short(value)

    def hist(self, *names: str) -> str:
        names = tuple(n.lower() for n in names)
        for k, v in self.history:
            if k.lower() in names:
                return v
        return ""


# ---------------------------------------------------------------------------------------------------------
# gzip access by uncompressed byte range
# ---------------------------------------------------------------------------------------------------------

class _GzipRanges:
    """Reads uncompressed byte ranges of a gzip (or zlib) stream that starts at `offset` in `path`.

    Decompresses forward from the current position; a backward request restarts from the nearest checkpoint
    (zlib decompressor state copied every `step` uncompressed bytes)."""

    def __init__(self, path: str, offset: int, total: int):
        self.path, self.offset = path, offset
        self.step = max(_GZ_STEP_MIN, total // 64)
        self._fh = open(path, "rb")
        self._lock = threading.Lock()
        self._checkpoints: list[tuple[int, int, bytes, object]] = []
        self._restart()

    def _restart(self):
        self._d = zlib.decompressobj(47)      # 32 + 15: gzip or zlib header, detected automatically
        self._fpos = self.offset
        self._tail = b""
        self._upos = 0
        self._next_cp = 0

    def close(self):
        with self._lock:
            self._fh.close()

    def _chunk(self, limit: int) -> bytes:
        while True:
            data = self._tail
            if not data:
                self._fh.seek(self._fpos)
                data = self._fh.read(1 << 18)
                self._fpos += len(data)
                if not data:
                    return self._d.flush()[:limit] if not self._d.eof else b""
            out = self._d.decompress(data, limit)
            self._tail = self._d.unconsumed_tail
            if self._d.eof:
                rest = self._d.unused_data
                if rest[:2] == b"\x1f\x8b":            # another gzip member follows
                    self._d = zlib.decompressobj(47)
                    self._tail = rest
                elif not out:
                    return b""
            if out:
                return out

    def read(self, start: int, size: int) -> bytes:
        with self._lock:
            if start < self._upos:
                best = None
                for cp in self._checkpoints:
                    if cp[0] <= start and (best is None or cp[0] > best[0]):
                        best = cp
                if best is None:
                    self._restart()
                else:
                    self._upos, self._fpos, self._tail, d = best
                    self._d = d.copy()
                    self._next_cp = self._upos + self.step
            out = bytearray()
            end = start + size
            while self._upos < end:
                if self._upos >= self._next_cp:
                    self._checkpoints.append((self._upos, self._fpos, self._tail, self._d.copy()))
                    self._next_cp = self._upos + self.step
                limit = min(end - self._upos, 8 << 20) if self._upos >= start else min(start - self._upos,
                                                                                         8 << 20)
                chunk = self._chunk(limit)
                if not chunk:
                    break
                if self._upos >= start:
                    out += chunk
                self._upos += len(chunk)
            if len(out) < size:
                raise EOFError(f"gzip stream ends at {self._upos} bytes, wanted {start}+{size}")
            return bytes(out)


# ---------------------------------------------------------------------------------------------------------
# adapter
# ---------------------------------------------------------------------------------------------------------

_AXIS = {"x": "X", "y": "Y", "z": "Z", "t": "T", "c": "C", "ch": "C", "chan": "C", "channel": "C",
         "channels": "C", "probe": "C", "p": "C", "l": "E", "lambda": "E", "w": "E", "wavelength": "E",
         "spectral": "E", "lifetime": "H", "tau": "H", "tcspc": "H", "a": "A", "angle": "A", "phase": "P",
         "f": "Q", "frequency": "Q"}


def _locate_ics(path: str) -> str:
    base, ext = os.path.splitext(path)
    if ext.lower() == ".ids":
        for e in (".ics", ".ICS", ".Ics"):
            if os.path.exists(base + e):
                return base + e
        raise FileNotFoundError(f"no .ics header next to {path}")
    return path


def _locate_ids(ics: str) -> str | None:
    base = os.path.splitext(ics)[0]
    for e in (".ids", ".IDS", ".Ids", ".ids.gz", ".IDS.gz", ".IDS.GZ"):   # libics also opens a gzipped '.ids.gz'
        if os.path.exists(base + e):
            return base + e
    return None


def open_ics(path, flip_y: bool | None = None) -> FormatInfo:
    path = _locate_ics(os.fspath(path))
    warnings: list[str] = []
    lines, end_offset, seps = _read_header(path)
    h = _Header(lines)
    version = h.version or "1.0"
    v2 = version.startswith("2")

    # --- data location ---------------------------------------------------------------------------------
    if h.source_file:
        src = h.source_file
        if not os.path.isabs(src) or not os.path.exists(src):
            cand = os.path.join(os.path.dirname(path), os.path.basename(src))
            src = cand if os.path.exists(cand) else (src if os.path.exists(src) else "")
        if not src:
            raise FileNotFoundError(f"ICS source file {h.source_file!r} not found")
        data_path, data_offset = src, h.source_offset or 0
    elif end_offset is not None and (v2 or _locate_ids(path) is None):
        data_path, data_offset = path, end_offset
        if h.source_offset is not None:
            data_offset = h.source_offset
    else:
        ids = _locate_ids(path)
        if ids is None:
            raise FileNotFoundError(f"no .ids data file next to {path}")
        data_path, data_offset = ids, 0

    # --- layout ----------------------------------------------------------------------------------------
    order = [o.lower() for o in h.layout.get("order", [])]
    try:
        sizes = [int(s) for s in h.layout.get("sizes", [])]
    except ValueError:
        raise ValueError(f"bad layout sizes {h.layout.get('sizes')}") from None
    if not order or len(order) != len(sizes):
        raise ValueError(f"layout order {order} and sizes {sizes} do not match")
    if order[0] != "bits":
        warnings.append(f"first layout entry is {order[0]!r}, not 'bits'; read as bits")
    bits = sizes[0]
    axes_ics, dims = order[1:], sizes[1:]             # fastest first
    if "x" not in axes_ics or "y" not in axes_ics:
        raise ValueError(f"no x/y in layout order {order}")
    fmt = (h.rep.get("format") or ["integer"])[0].lower()
    sign = (h.rep.get("sign") or ["unsigned" if fmt == "integer" else "signed"])[0].lower()
    comp = (h.rep.get("compression") or ["uncompressed"])[0].lower()
    if comp == "compress" and v2:
        comp = "gzip"                                 # libics: a v2 file never uses compress
    if data_path.lower().endswith(".gz"):
        comp = "gzip"                                 # libics: a '.ids.gz' data file is gzip, whatever the header says
    if comp not in ("uncompressed", "gzip"):
        raise ValueError(f"ICS compression {comp!r} is not supported")
    nbytes = (bits + 7) // 8
    if fmt == "real":
        if nbytes not in (4, 8):
            raise ValueError(f"{bits}-bit real data is not supported")
        kind = "f"
    elif fmt == "integer":
        if nbytes not in (1, 2, 4, 8):
            raise ValueError(f"{bits}-bit integer data is not supported")
        kind = "i" if sign == "signed" else "u"
    else:
        raise ValueError(f"ICS representation format {fmt!r} is not supported")
    bo = h.rep.get("byte_order") or []
    try:
        ranks = [int(b) for b in bo]
    except ValueError:
        ranks = []
    if nbytes == 1:
        order_char = "|"
    elif not ranks or ranks == list(range(1, len(ranks) + 1)):
        order_char = "<"
        if not ranks:
            warnings.append("no byte_order: read as little-endian")
    elif ranks == list(range(len(ranks), 0, -1)):
        order_char = ">"
    else:
        order_char = "<"
        warnings.append(f"byte_order {' '.join(bo)} is neither little nor big endian: read as little-endian")
    file_dtype = np.dtype(f"{order_char}{kind}{nbytes}")
    dtype = file_dtype.newbyteorder("=") if nbytes > 1 else file_dtype

    # --- axes ----------------------------------------------------------------------------------------
    history_type = (h.hist("type") + " " + h.hist("experiment type")).lower()
    labels = [lab.lower() for lab in h.param.get("labels", [])]
    lifetime = ("fluorescencelifetime" in history_type or "time resolved" in history_type
                or ("t" in axes_ics and (" ".join(labels[1:]) in ("t x y", "x y t")
                                         or axes_ics[:3] == ["t", "x", "y"])))
    letters = []
    for a in axes_ics:
        letter = _AXIS.get(a, "Q")
        if a == "t" and lifetime:
            letter = "H"
        if a == "p" and lifetime:
            letter = "P"
        letters.append(letter)
    for i, letter in enumerate(letters):            # make letters unique
        if letters.count(letter) > 1 and letter not in "XY":
            free = [q for q in "QERAPH" if q not in letters]
            if not free:
                raise ValueError(f"cannot map ICS axes {axes_ics}")
            letters[i] = free[0]
            warnings.append(f"axis {axes_ics[i]!r} shown as {free[0]}")
    if letters.count("X") != 1 or letters.count("Y") != 1:
        raise ValueError(f"ICS axes {axes_ics} need exactly one x and one y")

    # numpy view of the file: slowest first
    np_letters = letters[::-1]
    np_shape = tuple(dims[::-1])
    item = file_dtype.itemsize
    np_strides, acc = [], item
    for n in dims:                                   # fastest first
        np_strides.append(acc)
        acc *= n
    np_strides = tuple(np_strides[::-1])
    total = acc
    other = [i for i, a in enumerate(np_letters) if a not in "XY"]
    iy, ix = np_letters.index("Y"), np_letters.index("X")
    axes = "".join(np_letters[i] for i in other) + "YX"
    shape = tuple(np_shape[i] for i in other) + (np_shape[iy], np_shape[ix])
    perm = other + [iy, ix]

    # --- flip -----------------------------------------------------------------------------------------
    coords = " ".join(h.layout.get("coordinates", [])).lower()
    software = " ".join(v for v in (h.hist("software"), h.hist("version")) if v)
    flip_reason = ""
    if flip_y is None:
        if coords == "cartesian":
            flip_reason = "layout coordinates 'cartesian' (origin at the lower left; libics default 'video' = upper left)"
        elif "svi" in h.hist("software").lower():
            flip_reason = "written by SVI software (Bio-Formats flips Y for SVI Huygens ICS files)"
        flip = bool(flip_reason)
    else:
        flip = bool(flip_y)
        flip_reason = f"flip_y={flip_y}"

    # --- pixel access ---------------------------------------------------------------------------------
    size_data = os.path.getsize(data_path)
    closers = []
    notes: list[str] = []
    if comp == "uncompressed":
        need = data_offset + total
        if size_data < need:
            raise ValueError(f"data file {os.path.basename(data_path)} has {size_data} bytes, needs {need}")
        mm = np.memmap(data_path, dtype=file_dtype, mode="r", offset=data_offset, shape=np_shape, order="C")
        view = mm.transpose(perm)
        if flip:
            view = view[..., ::-1, :]
        # no mm._mmap.close() on close: it would unmap the memory under the views handed to the viewer (reading
        # one afterwards is an access violation); numpy closed the file handle after mapping, and the map is
        # released with the last view
        if file_dtype.byteorder in "=|" or (file_dtype.byteorder == "<" and np.little_endian):
            source, read_plane, cache = view, None, False
        else:
            def read_plane(index, _v=view, _dt=dtype):
                return np.ascontiguousarray(_v[tuple(index)]).astype(_dt)
            source, cache = None, False
    else:
        gz = _GzipRanges(data_path, data_offset, total)
        closers.append(gz.close)
        sy, sx = np_strides[iy], np_strides[ix]
        ny, nx = np_shape[iy], np_shape[ix]
        other_strides = [np_strides[i] for i in other]

        def read_plane(index, _gz=gz, _dt=dtype, _fdt=file_dtype):
            base = sum(int(i) * s for i, s in zip(index, other_strides))
            span = (ny - 1) * sy + (nx - 1) * sx + item
            buf = _gz.read(base, span)
            plane = np.ndarray((ny, nx), dtype=_fdt, buffer=buf, strides=(sy, sx))
            if flip:
                plane = plane[::-1]
            return np.ascontiguousarray(plane).astype(_dt, copy=False)
        source, cache = None, True
        notes.append("gzip-compressed: planes are decompressed on demand (sequential reads are fastest)")

    # --- calibration ----------------------------------------------------------------------------------
    scales = h.param.get("scale", [])
    units = list(h.param.get("units", []))
    if len(units) == len(scales) - 1:                 # Bio-Formats: the channel axis' unit is sometimes left out
        for name in ("ch", "c", "channel", "channels"):
            if name in order:
                i = order.index(name)
                units = units[:i] + [""] + units[i:]
                break

    def axis_scale(name: str):
        i = order.index(name) if name in order else -1
        if i < 0 or i >= len(scales):
            return None, ""
        return _float(scales[i]), _unit(units[i]) if i < len(units) else ""

    def length(name: str):
        v, u = axis_scale(name)
        if v is not None and v < 0 and name == "z":   # z counted downward: the step is the same
            notes.append(f"z scale {v:g} is negative (z counted downward): step {-v:g}")
            v = -v
        if v is None or v <= 0:
            return None
        if u in _UM:
            return v * _UM[u]
        if v != 1.0:                                  # 1 without a length unit is libics' default
            notes.append(f"{name} scale {v:g} has unit {u or 'none'!r}: not used (Bio-Formats reads a missing "
                         f"unit as µm)")
        return None

    px, py = length("x"), length("y")
    dz = length("z") if "z" in order and dims[axes_ics.index("z")] > 1 else None
    dt = None
    if "t" in order and not lifetime:
        v, u = axis_scale("t")
        if v and v > 0 and u in _S:
            dt = v * _S[u]
        elif v and v > 0 and v != 1.0:
            notes.append(f"t scale {v:g} has unit {u or 'none'!r}: not used")
    timestamps = []
    nt = shape[axes.index("T")] if "T" in axes else 0
    if "t" in h.param and nt > 1:
        vals = [_float(v) for v in h.param["t"]]
        if len(vals) == nt and all(v is not None for v in vals):
            u = axis_scale("t")[1]
            f = _S.get(u, 1.0)
            timestamps = [(v - vals[0]) * f for v in vals]
            if dt is None and np.all(np.diff(timestamps) > 0):
                dt = float(np.median(np.diff(timestamps)))
    if lifetime and "t" in order:
        v, u = axis_scale("t")
        if v and u:
            notes.append(f"lifetime axis H: bin {v:g} {u}")

    # --- channels -------------------------------------------------------------------------------------
    nc = shape[axes.index("C")] if "C" in axes else 1
    ex = [_float(v) for v in h.s_params.get("LambdaEx", [])]
    em = [_float(v) for v in h.s_params.get("LambdaEm", [])]
    channels = []
    for c in range(nc):
        e = em[c] if c < len(em) and em[c] and em[c] > 0 else None
        x = ex[c] if c < len(ex) and ex[c] and ex[c] > 0 else None
        channels.append({"name": f"{e:.0f} nm" if e else "", "emission_nm": e, "excitation_nm": x, "color": ""})

    # --- meta -----------------------------------------------------------------------------------------
    meta: dict[str, str] = {}

    def sp(name: str, label: str, unit: str = "") -> None:
        vals = h.s_params.get(name)
        if not vals:
            return
        state = " ".join(h.s_states.get(name, []))
        text = ", ".join(f"{_float(v):g}" if _float(v) is not None else v for v in vals) + (f" {unit}" if unit else "")
        meta[label] = _short(text + (f" ({state})" if state and state != "verified" else ""))

    if h.sensor.get("type"):
        meta["Microscope type"] = " ".join(h.sensor["type"])
    if h.sensor.get("model") and " ".join(h.sensor["model"]).lower() != "unknown":
        meta["Sensor model"] = " ".join(h.sensor["model"])
    sp("NumAperture", "NA")
    sp("RefrInxLensMedium", "Immersion refractive index")
    sp("RefrInxMedium", "Medium refractive index")
    sp("LambdaEx", "Excitation", "nm")
    sp("LambdaEm", "Emission", "nm")
    sp("PinholeRadius", "Pinhole radius (back-projected)")
    if "nipkow" in " ".join(h.sensor.get("type", [])).lower():
        sp("PinholeSpacing", "Pinhole spacing (back-projected)")
    sp("ExPhotonCnt", "Excitation photon count")
    if "sted" in " ".join(h.sensor.get("type", [])).lower():
        for k in ("STEDDeplMode", "STEDLambda", "STEDSatFactor", "STEDImmFraction"):
            sp(k, k)
    for k, v in h.history:
        kl = k.lower()
        if kl.startswith(("objective", "laser", "exposure", "microscope", "camera", "filterset", "gain")):
            meta.setdefault(f"History {k}", _short(v))
    if "significant_bits" in h.layout:
        meta["Significant bits"] = " ".join(h.layout["significant_bits"])
    if software:
        meta["Software"] = software
    date = _date(h.hist("date", "created on", "creation date"))
    if date:
        meta["Date (history)"] = date.replace("T", " ")
    if flip:
        notes.append(f"Y flipped: {flip_reason}")
    if lifetime:
        notes.append("lifetime data: t axis shown as H")

    props = dict(h.props)
    props["ICS separators"] = seps
    props["ICS data file"] = os.path.basename(data_path)
    props["ICS data offset"] = str(data_offset)
    metadata = ["ICS header"]
    if h.history:
        metadata.append(f"history ({len(h.history)} lines)")
    if h.s_params:
        metadata.append(f"sensor parameters ({len(h.s_params)})")

    ser = SeriesSpec(name=h.filename or os.path.splitext(os.path.basename(path))[0], axes=axes, shape=shape,
                     dtype=dtype, source=source, read_plane=read_plane, cache=cache, px=px, py=py, dz=dz, dt=dt,
                     timestamps=timestamps, channels=channels, date=date, meta=meta,
                     properties=dict(list(props.items())[:3000]), notes=notes)

    def close():
        for c in closers:
            try:
                c()
            except Exception:
                pass

    return FormatInfo(kind="ICS (Image Cytometry Standard)", version=version, software=software, series=[ser],
                      properties={}, metadata=metadata, warnings=warnings, close=close)
