"""Leica LIF / LOF / XLIF / XLEF / XLCF / XLLF adapter for the MSR Viewer, built on liffile.

open_lif(path) -> FormatInfo.  Every image of the file (LIF: every image element in the project tree; LOF: the one
image; XLEF/XLCF/XLLF: every image of the referenced .xlif children) becomes one SeriesSpec, named by its path in
the LAS X project tree (e.g. 'FRAP_000/FRAP Pre Series01').

Pixel access
------------
* Images whose pixels sit uncompressed inside the opened LIF/LOF file: ``source`` is a strided, read-only numpy
  view of the memory block, on liffile's own memory map (``LifFile(path, memmap=True)`` and the public
  ``LifMemoryBlock.read(copy=False)``, which returns a zero-copy memoryview).  The strides come straight from the
  XML: ``DimensionDescription/@BytesInc`` per dimension and ``ChannelDescription/@BytesInc`` per channel, the same
  byte offsets liffile's own frame reader uses.  This handles any dimension order, channels stored as separate
  planes (C) or pixel-interleaved (S, RGB), and BGR storage (a negative channel stride) without copying.
* Images whose pixels live elsewhere (XLIF referencing .lof / TIFF / JPG / PNG / BMP frames) or files that cannot
  be memory-mapped: ``read_plane`` through liffile's public ``LifImage.frame(**indices)``.  ``cache`` is True when
  the frames have to be decoded (TIFF/JPG/PNG/BMP), False for raw LOF data.

Axes: liffile/Leica dimension codes are mapped to the viewer's letters: X Y Z T as is, M (mosaic / tile position)
-> R, lambda (emission scan) -> E, Lambda (excitation scan) -> E (or Q if E is taken), A (rotation) -> A,
N/Q/L (XT slices, T slices, loop) -> Q.  Channels stored as planes -> C, pixel-interleaved samples -> S
(rgb=True when the channel tags are R, G, B).  Non-plane axes are ordered slowest first (by byte stride).
Tile scans are kept as an R axis (not stitched; tile positions in properties).

Calibration (all from the XML DimensionDescription of the image; Leica's Length spans the first to the last
element, so step = |Length| / (NumberOfElements - 1), converted from Unit):
  px = X step (m -> µm), py = Y step, dz = Z step, dt = T step (s).  timestamps from TimeStampList (FILETIME,
  100 ns ticks), one per stored frame in memory order (or one per T), mapped to T and taken relative to T = 0.
"""
from __future__ import annotations

import math
import os
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np


from ._spec import FormatInfo, SeriesSpec

import liffile  # noqa: E402
from liffile import LifFile, LifFileType, LifFlimImage, LifMemoryBlockType  # noqa: E402

__all__ = ["open_lif", "open_lof", "open_xlif", "open_xlef", "EXTENSIONS"]

EXTENSIONS = tuple(liffile.FILE_EXTENSIONS)   # .lif .lof .xlif .xlef .xlcf .xllf .lifext

PROPERTY_LIMIT = 3000
VALUE_LIMIT = 300
MAX_TIMESTAMP_FRAMES = 5_000_000

# Leica DimID -> liffile's dimension code (Leica Image File Formats, LIF/XLEF/LOF spec v3.2)
_DIM_ID = {1: "X", 2: "Y", 3: "Z", 4: "T", 5: "λ", 6: "A", 7: "N", 8: "Q", 9: "Λ", 10: "M", 11: "L"}
# liffile dimension code -> viewer axis letters, in order of preference
_LETTERS = {"X": "X", "Y": "Y", "Z": "Z", "T": "T", "λ": "EQ", "Λ": "EQ", "A": "AQ", "N": "Q", "Q": "Q",
            "M": "R", "L": "Q", "C": "C", "S": "S"}
_AXIS_NAME = {"λ": "emission wavelength", "Λ": "excitation wavelength", "A": "rotation", "N": "XT slices",
              "Q": "T slices", "M": "tile", "L": "loop"}
_LEN_UM = {"m": 1e6, "mm": 1e3, "um": 1.0, "µm": 1.0, "μm": 1.0, "micron": 1.0, "nm": 1e-3}
_TIME_S = {"s": 1.0, "sec": 1.0, "ms": 1e-3, "us": 1e-6, "µs": 1e-6, "μs": 1e-6, "ns": 1e-9,
           "min": 60.0, "h": 3600.0}
_LUT_COLOR = {"red": "#ff0000", "green": "#00ff00", "blue": "#0000ff", "cyan": "#00ffff",
              "magenta": "#ff00ff", "yellow": "#ffff00", "gray": "#ffffff", "grey": "#ffffff"}
_KIND = {LifFileType.LIF: "Leica LIF", LifFileType.LOF: "Leica LOF", LifFileType.XLIF: "Leica XLIF",
         LifFileType.XLEF: "Leica XLEF", LifFileType.XLCF: "Leica XLCF", LifFileType.XLLF: "Leica XLLF",
         LifFileType.LIFEXT: "Leica LIFEXT"}
_DECODED = {LifMemoryBlockType.TIF, LifMemoryBlockType.OME, LifMemoryBlockType.AIVIA, LifMemoryBlockType.JPG,
            LifMemoryBlockType.PNG, LifMemoryBlockType.BMP}
# XML subtrees left out of the flat properties (large and of no use as text)
_SKIP_TAGS = {"TimeStampList", "Vertices", "P", "BleachPoints", "ROI", "ROISet", "RootNode", "LUT_List",
              "EasySRMappingArray", "Tile"}   # Tile: tile positions are added in a readable form


# -----------------------------------------------------------------------------------------------------------------
# XML description of one image
# -----------------------------------------------------------------------------------------------------------------

@dataclass
class _Dim:
    code: str        # liffile code: X Y Z T λ A N Q Λ M L ?
    dim_id: int
    n: int
    origin: float
    length: float
    unit: str
    bytes_inc: int
    bit_inc: int


@dataclass
class _Chan:
    data_type: int   # 0 integer, 1 float
    tag: int         # 0 gray, 1 red, 2 green, 3 blue
    resolution: int  # bits per pixel
    bytes_inc: int
    bit_inc: int
    lut: str
    vmin: float
    vmax: float
    props: dict = field(default_factory=dict)   # ChannelProperty Key -> Value

    @property
    def dtype(self) -> np.dtype:
        kind = "f" if self.data_type == 1 else "u"
        size = 1 if self.resolution <= 8 else 2 if self.resolution <= 16 else 4 if self.resolution <= 32 else 8
        return np.dtype(f"<{kind}{size}")


def _num(text, default=None, cast=float):
    try:
        v = cast(str(text).strip())
    except (TypeError, ValueError):
        return default
    if isinstance(v, float) and not math.isfinite(v):
        return default
    return v


def _dims(el) -> list[_Dim]:
    out = []
    for i, d in enumerate(el.findall("./Data/Image/ImageDescription/Dimensions/DimensionDescription")):
        dim_id = _num(d.get("DimID"), 0, int)
        code = _DIM_ID.get(dim_id, "?")
        if any(o.code == code for o in out):
            code = f"{code}{i}"
        out.append(_Dim(code, dim_id, _num(d.get("NumberOfElements"), 1, int), _num(d.get("Origin"), 0.0),
                        _num(d.get("Length"), 0.0), (d.get("Unit") or "").strip(),
                        _num(d.get("BytesInc"), 0, int), _num(d.get("BitInc"), 0, int)))
    return out


def _chans(el) -> list[_Chan]:
    out = []
    for c in el.findall("./Data/Image/ImageDescription/Channels/ChannelDescription"):
        props = {}
        for p in c.findall("ChannelProperty"):
            k = (p.findtext("Key") or "").strip()
            if k:
                props[k] = (p.findtext("Value") or "").strip()
        out.append(_Chan(_num(c.get("DataType"), 0, int), _num(c.get("ChannelTag"), 0, int),
                         _num(c.get("Resolution"), 8, int), _num(c.get("BytesInc"), 0, int),
                         _num(c.get("BitInc"), 0, int), (c.get("LUTName") or "").strip(),
                         _num(c.get("Min"), 0.0), _num(c.get("Max"), 0.0), props))
    return out


def _step(dim: _Dim | None, table: dict) -> float | None:
    """|Length| / (n - 1) in the units of *table*: Leica's Length spans the first to the last element."""
    if dim is None or dim.n < 2 or not dim.length:
        return None
    factor = table.get(dim.unit)
    if factor is None:
        factor = table.get(dim.unit.lower())
    if factor is None:
        return None
    v = abs(dim.length) * factor / (dim.n - 1)
    return v if math.isfinite(v) and v > 0 else None


def _short(value, limit: int = VALUE_LIMIT) -> str:
    text = str(value).strip()
    return text if len(text) <= limit else text[:limit - 2] + " …"   # at most *limit* characters


def _g(v, digits: int = 4) -> str:
    return f"{v:.{digits}g}"


# -----------------------------------------------------------------------------------------------------------------
# pixel layout
# -----------------------------------------------------------------------------------------------------------------

@dataclass
class _Layout:
    axes: str                  # viewer letters, slowest first, ending in 'YX'
    codes: tuple               # liffile dimension code per axis (for liffile's frame() / asarray())
    shape: tuple
    strides: tuple             # bytes
    offset: int                # byte offset of element [0, ...] inside the memory block
    dtype: np.dtype
    rgb: bool
    plane_y: _Dim | None       # the dimension shown as Y (Y, or the line axis of a line scan)
    notes: list


def _letter(code: str, used: set) -> str | None:
    for letter in _LETTERS.get(code.rstrip("0123456789"), "Q"):
        if letter not in used:
            return letter
    return None


def _layout(dims: list[_Dim], chans: list[_Chan], block_size: int) -> _Layout:
    """Strided view of the memory block, straight from the BytesInc of the XML (raises ValueError if impossible)."""
    if not chans:
        raise ValueError("no ChannelDescription")
    dtype = chans[0].dtype
    if any(c.dtype != dtype for c in chans):
        raise ValueError("channels of different data types: " + ", ".join(sorted({c.dtype.name for c in chans})))
    if any(d.bit_inc for d in dims) or any(c.bit_inc for c in chans):
        raise ValueError("bit increments (packed pixels) are not supported")
    itemsize = dtype.itemsize
    notes = []
    by_code = {d.code: d for d in dims}
    x = by_code.get("X")
    if x is None:
        raise ValueError("no X dimension")
    y = by_code.get("Y")
    rest = [d for d in dims if d.code not in ("X", "Y") and d.n > 1]

    # channels: one axis with a constant byte step (C: planes, S: interleaved samples of a pixel)
    nch = len(chans)
    ch_axis = None
    rgb = False
    base = 0
    if nch == 1:
        base = chans[0].bytes_inc
    else:
        tags = sorted(c.tag for c in chans)
        offs = sorted(c.bytes_inc for c in chans)
        interleaved = abs(offs[1] - offs[0]) == itemsize and x.bytes_inc == nch * itemsize
        if interleaved and nch in (3, 4) and tags[-3:] == [1, 2, 3]:
            rgb = True   # order R, G, B (, other): by channel tag, alpha / gray last
            order = sorted(chans, key=lambda c: (c.tag == 0, c.tag))
            offs = [c.bytes_inc for c in order]
            if [c.tag for c in chans[:3]] == [3, 2, 1]:
                notes.append("stored as BGR; samples given in R, G, B order")
        step = offs[1] - offs[0]
        if step == 0 or any(b - a != step for a, b in zip(offs, offs[1:])):
            raise ValueError(f"channel byte offsets {offs} are not equally spaced")
        base = offs[0]
        ch_axis = ("S" if interleaved else "C", nch, step)

    # the image plane; a line scan (no Y, or Y of 1) shows its line axis (T, Z, ...) as Y
    plane_y = y
    if (y is None or y.n < 2) and rest:
        cand = min(rest, key=lambda d: d.bytes_inc)
        inner = x.bytes_inc * x.n
        if cand.bytes_inc == inner:
            plane_y = cand
            rest.remove(cand)
            notes.append(f"line scan: the {cand.code} axis ({cand.n} lines) is shown as Y")
    if plane_y is None:
        plane_y = _Dim("Y", 2, 1, 0.0, 0.0, "", x.bytes_inc * x.n, 0)

    # outer axes slowest first: (liffile code, size, byte stride, fixed letter or None)
    outer = [(d.code, d.n, d.bytes_inc, None) for d in rest]
    if ch_axis and ch_axis[0] == "C":
        outer.append(("C", ch_axis[1], ch_axis[2], "C"))
    outer.sort(key=lambda a: abs(a[2]), reverse=True)
    if ch_axis and ch_axis[0] == "S":
        # liffile calls pixel-interleaved channels 'S'; for the viewer they are RGB samples or plain channels
        outer.append(("S", ch_axis[1], ch_axis[2], "S" if rgb else "C"))
        if not rgb:
            notes.append("channels stored pixel-interleaved")
    used, letters, codes = {"Y", "X"}, [], []
    for code, n, _, fixed in outer:
        letter = fixed if fixed and fixed not in used else _letter(code, used)
        if letter is None:
            raise ValueError(f"no free axis letter for dimension {code!r}")
        used.add(letter)
        letters.append(letter)
        codes.append(code)
        if code.rstrip("0123456789") in _AXIS_NAME and letter in "QE":
            notes.append(f"{letter} axis = {_AXIS_NAME[code.rstrip('0123456789')]} ({n})")
    axes = "".join(letters) + "YX"
    codes += [plane_y.code, "X"]
    shape = tuple(a[1] for a in outer) + (plane_y.n, x.n)
    strides = tuple(a[2] for a in outer) + (plane_y.bytes_inc, x.bytes_inc)

    # the view must lie inside the memory block
    lo = base + sum((n - 1) * s for n, s in zip(shape, strides) if s < 0)
    hi = base + sum((n - 1) * s for n, s in zip(shape, strides) if s > 0) + itemsize
    if lo < 0 or hi > block_size:
        raise ValueError(f"pixel data ({hi} bytes) larger than its memory block ({block_size} bytes)")
    if any(s == 0 and n > 1 for n, s in zip(shape, strides)):
        raise ValueError("dimension with BytesInc 0")
    return _Layout(axes, tuple(codes), shape, strides, base, dtype, rgb, plane_y, notes)


# -----------------------------------------------------------------------------------------------------------------
# time stamps
# -----------------------------------------------------------------------------------------------------------------

def _ticks(el) -> np.ndarray | None:
    """TimeStampList as FILETIME ticks (100 ns since 1601-01-01 UTC), full precision."""
    tsl = el.find("./Data/Image/TimeStampList")
    if tsl is None:
        return None
    stamps = tsl.findall("./TimeStamp")
    try:
        if stamps:   # LAS AF / LAS X < 3.1
            ticks = [(int(s.get("HighInteger")) << 32) + int(s.get("LowInteger")) for s in stamps]
        elif tsl.text and tsl.text.strip():   # LAS X >= 3.1: hex values separated by spaces
            ticks = [int(v, 16) for v in tsl.text.split()]
        else:
            return None
    except (TypeError, ValueError):
        return None
    return np.asarray(ticks, dtype=np.int64)


def _date(ticks: int) -> str:
    try:
        return (datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=int(ticks) // 10)).isoformat(
            timespec="milliseconds")
    except (OverflowError, ValueError):
        return ""


def _frame_offsets(dims: list[_Dim], chans: list[_Chan], plane: set, with_channels: bool) -> np.ndarray | None:
    """Byte offsets of all stored frames (plane = the two innermost dimensions)."""
    outer = [d for d in dims if d.code not in plane and d.n > 1]
    count = math.prod(d.n for d in outer) * (len(chans) if with_channels else 1)
    if count > MAX_TIMESTAMP_FRAMES:
        return None
    offs = np.zeros(1, dtype=np.int64)
    for d in outer:
        offs = (offs[:, None] + np.arange(d.n, dtype=np.int64)[None, :] * d.bytes_inc).ravel()
    if with_channels:
        offs = (offs[:, None] + np.array([c.bytes_inc for c in chans], dtype=np.int64)[None, :]).ravel()
    return np.sort(offs)


def _timestamps(el, dims: list[_Dim], chans: list[_Chan]) -> tuple[list, str, str]:
    """(seconds per T since T = 0, acquisition date ISO 8601, note)."""
    ticks = _ticks(el)
    if ticks is None or not len(ticks):
        return [], "", ""
    date = _date(ticks[0])
    t = next((d for d in dims if d.code == "T" and d.n > 1), None)
    if t is None:
        return [], date, ""
    n = len(ticks)
    if n == t.n:
        sel = ticks
    else:
        by_code = {d.code: d for d in dims}
        x = by_code.get("X")
        plane = {"X", "Y"}
        nch = len(chans)
        interleaved = nch > 1 and x is not None and x.bytes_inc == nch * chans[0].dtype.itemsize
        sel = None
        for with_channels in ((False,) if interleaved or nch < 2 else (True, False)):
            offs = _frame_offsets(dims, chans, plane, with_channels)
            if offs is None or len(offs) != n:
                continue
            first = min(c.bytes_inc for c in chans) if with_channels else 0
            idx = np.searchsorted(offs, first + np.arange(t.n, dtype=np.int64) * t.bytes_inc)
            if np.all(idx < n) and np.array_equal(offs[np.minimum(idx, n - 1)],
                                                  first + np.arange(t.n, dtype=np.int64) * t.bytes_inc):
                sel = ticks[idx]
                break
        if sel is None:
            return [], date, f"{n} time stamps could not be matched to {t.n} time points"
    rel = (sel - sel[0]).astype(np.float64) * 1e-7
    return [float(v) for v in rel], _date(sel[0]), ""


# -----------------------------------------------------------------------------------------------------------------
# hardware settings -> meta and channels
# -----------------------------------------------------------------------------------------------------------------

def _hardware(el):
    return el.find('./Data/Image/Attachment[@Name="HardwareSetting"]')


def _main_setting(hs):
    """The acquisition setting with the most attributes: confocal: the direct child; camera: the sequential master."""
    if hs is None:
        return None
    for tag in ("ATLConfocalSettingDefinition", "ATLCameraSettingDefinition"):
        cands = [c for c in [hs.find(tag)] + hs.findall(f"./*/LDM_Block_Sequential_Master/{tag}") if c is not None]
        if cands:
            return max(cands, key=lambda c: len(c.attrib))
    return None


def _steps(hs, main):
    """Settings of the sequential steps (each holding only what it changes), or [main]."""
    if hs is None:
        return []
    steps = [c for c in hs.findall("./*/LDM_Block_Sequential_List/*") if c.tag.endswith("SettingDefinition")]
    return steps or ([main] if main is not None else [])


def _active_lines(setting) -> list[tuple[float, float]]:
    out = []
    if setting is None:
        return out
    for aotf_list in setting.findall("AotfList"):
        for line in aotf_list.iter("LaserLineSetting"):
            wl, power = _num(line.get("LaserLine")), _num(line.get("IntensityDev"), 0.0)
            if wl and power and power > 0 and line.get("IsLineDeactivated", "0") != "1":
                out.append((wl, power))
    return out


def _channel_sources(hs, main) -> list[dict]:
    """One dict per acquired channel, in acquisition order: confocal detectors / camera channels of each step."""
    out = []
    main_dets = {}   # sequential steps may list a detector without its gain: take it from the main setting
    main_list = main.find("DetectorList") if main is not None else None
    if main_list is not None:
        for det in main_list.findall("Detector"):
            main_dets.setdefault((det.get("Name"), det.get("Channel")), det)
    for step in _steps(hs, main):
        if step.tag == "ATLConfocalSettingDefinition":
            det_list = step.find("DetectorList")
            if det_list is None:
                det_list = main_list
            spectro = step.find("Spectro")
            if spectro is None and main is not None:
                spectro = main.find("Spectro")
            bands = {}
            if spectro is not None:
                for mb in spectro.findall("MultiBand"):
                    bands[mb.get("Channel")] = mb
            lines = _active_lines(step if step.find("AotfList") is not None else main)
            for det in (det_list.findall("Detector") if det_list is not None else []):
                if det.get("IsActive") != "1":
                    continue
                mb = bands.get(det.get("Channel"))
                lo = _num(mb.get("LeftWorld")) if mb is not None else None
                hi = _num(mb.get("RightWorld")) if mb is not None else None
                gain = det.get("Gain")
                if gain is None and (det.get("Name"), det.get("Channel")) in main_dets:
                    gain = main_dets[(det.get("Name"), det.get("Channel"))].get("Gain")
                out.append({"detector": (det.get("Name") or "").strip(), "gain": gain,
                            "band": (lo, hi) if lo and hi else None,
                            "dye": (mb.get("DyeName") or "").removeprefix("Leica/").strip() if mb is not None else "",
                            "lines": lines,
                            "transmission": det.get("ScanType") == "TLD"})
        elif step.tag == "ATLCameraSettingDefinition":
            for info in step.iter("WideFieldChannelInfo"):
                cam = info.find(".//IndividualCameraInfo")
                em = _num(cam.get("EmissionWavelength")) if cam is not None else None
                em = em or _num(info.get("EmissionWavelength"))
                out.append({"name": (info.get("UserDefName") or info.get("FluoCubeName") or "").strip(),
                            "dye": (info.get("DyeName") or info.get("FluoChromeName") or "").strip(),
                            "emission": em if em and em > 0 else None,
                            "exposure": _num(cam.get("ExposureTime")) if cam is not None else None,
                            "method": info.get("ContrastingMethodName", ""),
                            "cube": info.get("FluoCubeName", "")})
    return out


def _attachment_bands(el) -> list[tuple[float, float]]:
    """ChannelAttachment/Band: per channel the detection band (first two Quantity values in m)."""
    out = []
    att = el.find('./Data/Image/Attachment[@Name="ChannelAttachment"]')
    if att is None:
        return out
    for band in att.findall("Band"):
        q = [(_num(x.get("Value")), (x.get("Unit") or "").strip()) for x in band.findall("Quantity")]
        nm = [v * 1e9 for v, u in q if v and u == "m"]
        out.append((nm[0], nm[1]) if len(nm) >= 2 else None)
    return out


def _channels(el, chans: list[_Chan], n_c: int, rgb: bool, hs, main) -> tuple[list, list]:
    """Channel dicts per C index and meta lines describing them."""
    lines_meta = []
    if n_c == 0:
        return [], lines_meta
    ordered = sorted(chans, key=lambda c: c.bytes_inc) if not rgb else chans[:1]
    sources = _channel_sources(hs, main)
    matched = sources if len(sources) == len(ordered) else []
    bands = _attachment_bands(el)
    bands = bands if len(bands) == len(chans) and not rgb else []
    out = []
    for i in range(n_c):
        ch = ordered[i] if i < len(ordered) else None
        src = matched[i] if matched else {}
        name = ""
        if ch is not None:
            name = ch.props.get("DyeName", "").removeprefix("Leica/") or ch.props.get("DetectorName", "")
        name = name or src.get("dye", "") or src.get("detector", "") or src.get("name", "")
        if rgb:
            name = ""   # the viewer names the samples R, G, B; the camera channel name goes to meta
        band = (bands[i] if bands and bands[i] else None) or src.get("band")
        emission = src.get("emission")
        if emission is None and band:
            emission = round((band[0] + band[1]) / 2, 1)   # middle of the detection band
        excitation = None
        las = src.get("lines") or []
        if len({wl for wl, _ in las}) == 1 and not src.get("transmission"):
            excitation = las[0][0]
        color = "" if rgb or ch is None else _LUT_COLOR.get(ch.lut.lower(), "")
        out.append({"name": name, "emission_nm": None if rgb else emission,
                    "excitation_nm": None if rgb else excitation, "color": color})
        parts = []
        if src.get("name"):
            parts.append(src["name"])
        if src.get("detector"):
            parts.append(src["detector"] + (f" (gain {_g(_num(src['gain'], 0.0))})" if src.get("gain") else ""))
        if band:
            parts.append(f"{band[0]:.0f}–{band[1]:.0f} nm")
        if las:
            parts.append("laser " + ", ".join(f"{wl:g} nm {p:.3g}%" for wl, p in las))
        if src.get("method"):
            parts.append(src["method"] + (f", cube {src['cube']}" if src.get("cube") not in ("", "-", None) else ""))
        if src.get("exposure"):
            parts.append(f"exposure {src['exposure'] * 1e3:.4g} ms")
        if parts and not rgb:
            lines_meta.append((f"Channel {i + 1}", " · ".join(parts)))
        elif parts and rgb:
            lines_meta.append(("Channel", " · ".join(parts)))
    return out, lines_meta


def _meta(el, hs, main, chans: list[_Chan], dims: list[_Dim], date: str) -> dict:
    meta = {}

    def put(label, value):
        if value not in (None, "") and label not in meta:
            meta[label] = _short(value, 120)

    if hs is not None:
        model = (main.get("MicroscopeModel") or "").strip() if main is not None else ""
        system = (hs.get("SystemTypeName") or "").strip()
        put("Microscope", f"{system} ({model})" if system and model else system or model)
        put("Acquisition", hs.get("DataSourceTypeName"))
    if main is not None:
        a = main.attrib
        put("Objective", " ".join((a.get("ObjectiveName") or "").split()))
        mag = _num(a.get("Magnification"))
        put("Magnification", f"{mag:g}x" if mag else None)
        na = _num(a.get("NumericalAperture"))
        put("NA", f"{na:g}" if na else None)
        put("Immersion", (a.get("Immersion") or "").strip().title())
        ri = _num(a.get("RefractionIndex"))
        put("Refractive index", f"{ri:g}" if ri and na else None)
        zoom = _num(a.get("Zoom"))
        put("Zoom", f"{zoom:g}" if zoom else None)
        put("Scan mode", a.get("ScanMode"))
        speed = _num(a.get("ScanSpeed"))
        put("Scan speed", f"{speed:g} Hz" if speed else None)
        put("Scan direction", a.get("ScanDirectionXName"))
        dwell = _num(a.get("PixelDwellTime"))
        put("Pixel dwell time", f"{dwell * 1e6:.4g} µs" if dwell else None)
        for key, label in (("LineAverage", "Line average"), ("FrameAverage", "Frame average"),
                           ("Line_Accumulation", "Line accumulation"), ("FrameAccumulation", "Frame accumulation")):
            v = _num(a.get(key), cast=int)
            if v and v > 1:
                put(label, v)
        pinhole, airy = _num(a.get("Pinhole")), _num(a.get("PinholeAiry"))
        if pinhole:
            put("Pinhole", f"{pinhole * 1e6:.4g} µm" + (f" ({airy:.3g} AU)" if airy else ""))
        if any(d.code == "Z" and d.n > 1 for d in dims):
            put("Z drive", a.get("ZUseModeName"))
        exposure = None
        for cam in main.iter("IndividualCameraInfo"):
            exposure = _num(cam.get("ExposureTime"))
            break
        put("Exposure", f"{exposure * 1e3:.4g} ms" if exposure else None)
        if main.tag == "ATLCameraSettingDefinition":
            put("Binning", a.get("BinningText"))
            sensor = _num(a.get("TheoCamSensorPixelSizeX"))
            put("Sensor pixel", f"{sensor * 1e6:.4g} µm" if sensor else None)
            wf = next(main.iter("WideFieldChannelConfigurator"), None)
            if wf is not None:
                put("Camera", wf.get("CameraName"))
    if chans:
        put("Bit depth", f"{chans[0].resolution}" + (" (float)" if chans[0].data_type == 1 else ""))
    if hs is not None:
        put("Software", hs.get("Software"))
    ctx = el.find('./Data/Image/Attachment[@Name="ContextDescription"]')
    if ctx is not None:
        put("Context", ctx.get("Context"))   # e.g. FRAP
    put("Acquired", date.replace("T", " ").replace("+00:00", " UTC") if date else "")
    return meta


# -----------------------------------------------------------------------------------------------------------------
# flat properties
# -----------------------------------------------------------------------------------------------------------------

def _flatten(el, prefix: str, out: dict, limit: int = PROPERTY_LIMIT, skip=None) -> None:
    if len(out) >= limit or (skip is not None and el is skip):
        return
    for k, v in el.attrib.items():
        if len(out) >= limit:
            return
        out[sys.intern(f"{prefix} {k}" if prefix else k)] = _short(v)   # the same keys in every image
    text = (el.text or "").strip()
    if text and not len(el) and len(out) < limit:
        out[sys.intern(prefix or el.tag)] = _short(text)
    counts: dict = {}
    for c in el:
        counts[c.tag] = counts.get(c.tag, 0) + 1
    seen: dict = {}
    for c in el:
        if c.tag in _SKIP_TAGS:
            continue
        name = c.get("Name") if c.tag == "Attachment" else None
        if name:
            sub = name
        else:
            i = seen[c.tag] = seen.get(c.tag, -1) + 1
            sub = f"{c.tag}[{i}]" if counts[c.tag] > 1 else c.tag
        _flatten(c, f"{prefix}/{sub}" if prefix else sub, out, limit, skip)
        if len(out) >= limit:
            return


def _path_in(root, target) -> str:
    """'A/B[1]/C' path of *target* below *root* (same naming as _flatten), '' if not found."""
    def walk(el, prefix):
        counts: dict = {}
        for c in el:
            counts[c.tag] = counts.get(c.tag, 0) + 1
        seen: dict = {}
        for c in el:
            i = seen[c.tag] = seen.get(c.tag, -1) + 1
            sub = f"{prefix}/{c.tag}[{i}]" if counts[c.tag] > 1 else f"{prefix}/{c.tag}"
            if c is target:
                return sub
            found = walk(c, sub)
            if found:
                return found
        return ""
    return walk(root, "")


def _properties(image, el, ticks, hs, main, limit: int = PROPERTY_LIMIT) -> dict:
    """Flat XML of the image: description, the acquisition setting, tile positions, the other attachments, and
    last the rest of the hardware setting (sequential blocks repeat the acquisition setting), up to *limit*."""
    out = {"Image path": image.path, "UniqueID": image.uuid or ""}
    desc = el.find("./Data/Image/ImageDescription")
    if desc is not None:
        _flatten(desc, "ImageDescription", out, limit)
    if ticks is not None and len(ticks):
        out["TimeStampList count"] = str(len(ticks))
        out["TimeStampList first"] = _date(ticks[0])
        out["TimeStampList last"] = _date(ticks[-1])
    if hs is not None:
        for k, v in hs.attrib.items():
            out[sys.intern(f"HardwareSetting {k}")] = _short(v)
    if main is not None:
        _flatten(main, "HardwareSetting" + _path_in(hs, main), out, limit)
    tiles = image.tilescan
    if tiles is not None:
        for i, tile in enumerate(tiles.tiles):
            if len(out) >= limit:
                break
            out[f"Tile {i}"] = (f"field x {int(tile['field_x'])}, y {int(tile['field_y'])}; "
                                f"stage x {tile['pos_x'] * 1e6:.6g} µm, y {tile['pos_y'] * 1e6:.6g} µm, "
                                f"z {tile['pos_z'] * 1e6:.6g} µm")
    for att in el.findall("./Data/Image/Attachment"):
        if att is not hs:
            _flatten(att, att.get("Name") or "Attachment", out, limit)
    if hs is not None:
        for c in hs:
            if c is not main:
                _flatten(c, "HardwareSetting" + _path_in(hs, c), out, limit, skip=main)
    return out


# -----------------------------------------------------------------------------------------------------------------
# series
# -----------------------------------------------------------------------------------------------------------------

class _Reader:
    """read_plane through liffile's frame API (lock: liffile file handles are not thread-safe)."""

    def __init__(self, image, other: tuple, frame_dims: tuple, s_code: str | None, y_code: str | None, x_code: str,
                 plane_shape: tuple, lock: threading.Lock):
        self.image, self.other, self.frame_dims = image, other, frame_dims
        self.s_code, self.y_code, self.x_code, self.lock = s_code, y_code, x_code, lock
        self.plane_shape = tuple(plane_shape)

    def __call__(self, index) -> np.ndarray:
        index = tuple(int(i) for i in index)
        n_other = len(self.other)
        kw = dict(zip(self.other, index[:n_other]))
        with self.lock:
            frame = self.image.frame(**kw)
        sel = []
        for d in self.frame_dims:
            if d == self.s_code:
                sel.append(index[n_other])
            elif d in (self.y_code, self.x_code):
                sel.append(slice(None))
            else:
                sel.append(0)
        plane = frame[tuple(sel)]
        kept = [d for d in self.frame_dims if d in (self.y_code, self.x_code)]
        if self.y_code is not None and kept != [self.y_code, self.x_code]:
            plane = plane.T
        return np.ascontiguousarray(plane).reshape(self.plane_shape)


def _frames_layout(image) -> tuple:
    """(axes, codes, shape, other, frame_dims, s_code, y_code) from liffile's own sizes and frame dimensions."""
    sizes = image.sizes
    frame_dims = tuple(image.frames.frame_dims)
    if "X" not in frame_dims:
        raise ValueError(f"frames without X ({frame_dims})")
    s_code = "S" if "S" in frame_dims else None
    spatial = [d for d in frame_dims if d not in ("S",)]
    if len(spatial) == 2:
        y_code = next(d for d in spatial if d != "X")
    elif len(spatial) == 1:
        y_code = None
    else:
        raise ValueError(f"unsupported frame dimensions {frame_dims}")
    other = tuple(d for d in sizes if d not in frame_dims)
    used, letters = {"Y", "X"}, []
    for d in other:
        letter = _letter(d, used)
        if letter is None:
            raise ValueError(f"no free axis letter for dimension {d!r}")
        used.add(letter)
        letters.append(letter)
    axes = "".join(letters) + ("S" if s_code else "") + "YX"
    shape = tuple(sizes[d] for d in other) + ((sizes["S"],) if s_code else ()) + (
        sizes[y_code] if y_code else 1, sizes["X"])
    codes = other + (("S",) if s_code else ()) + (y_code or "Y", "X")
    return axes, codes, shape, other, frame_dims, s_code, y_code


def _series(image, lock: threading.Lock, warnings: list, limit: int = PROPERTY_LIMIT) -> SeriesSpec | None:
    el = image.xml_element
    dims, chans = _dims(el), _chans(el)
    by_code = {d.code: d for d in dims}
    hs = _hardware(el)
    main = _main_setting(hs)
    notes: list = []
    memblock = image.memory_block
    parent = image.parent

    source = None
    read_plane = None
    cache = False
    layout = None
    if memblock.size <= 0 or (memblock.offset < 0 and not memblock.frames):
        warnings.append(f"{image.path}: no pixel data (empty memory block); skipped")
        return None
    if parent.memmapped and memblock.offset >= 0 and not memblock.frames:
        try:
            layout = _layout(dims, chans, memblock.size)
        except ValueError as exc:
            warnings.append(f"{image.path}: not memory-mapped ({exc}); read frame by frame")
    if layout is not None:
        buffer = memblock.read(copy=False)   # zero-copy memoryview of liffile's memory map
        # np.frombuffer keeps the memoryview itself as the array's base, and the memoryview holds a buffer export
        # on the mmap: LifFile.close() then cannot unmap the file while any view is alive (its BufferError is
        # suppressed).  np.ndarray(buffer=memoryview) would keep only the bare mmap object without an export, so
        # close() would unmap it and reading a view afterwards crashes the process with an access violation.
        source = np.ndarray(layout.shape, dtype=layout.dtype, buffer=np.frombuffer(buffer, dtype=np.uint8),
                            offset=layout.offset, strides=layout.strides)
        axes, codes, shape, dtype, rgb = layout.axes, layout.codes, layout.shape, layout.dtype, layout.rgb
        plane_y = layout.plane_y
        notes += layout.notes
    else:
        axes, codes, shape, other, frame_dims, s_code, y_code = _frames_layout(image)
        dtype = np.dtype(image.dtype)
        rgb = bool(s_code) and image.sizes.get("S") in (3, 4) and sorted(c.tag for c in chans)[-3:] == [1, 2, 3]
        if s_code and not rgb:
            axes = axes.replace("S", "C") if "C" not in axes else axes.replace("S", "Q")
            notes.append("channels stored pixel-interleaved")
        read_plane = _Reader(image, other, frame_dims, s_code, y_code, "X", shape[-2:], lock)
        cache = memblock.type in _DECODED
        plane_y = by_code.get(y_code) if y_code else None
        if y_code and y_code != "Y":
            notes.append(f"line scan: the {y_code} axis is shown as Y")
        if memblock.frames:
            kinds = {LifMemoryBlockType.LOF: "LOF", LifMemoryBlockType.TIF: "TIFF", LifMemoryBlockType.OME: "OME-TIFF",
                     LifMemoryBlockType.AIVIA: "Aivia TIFF", LifMemoryBlockType.JPG: "JPEG",
                     LifMemoryBlockType.PNG: "PNG", LifMemoryBlockType.BMP: "BMP"}
            notes.append(f"pixel data in {len(memblock.frames)} external {kinds.get(memblock.type, 'file')} "
                         f"file(s), read frame by frame")

    # calibration: |Length| / (n - 1), units from the XML
    x = by_code.get("X")
    px = _step(x, _LEN_UM)
    if plane_y is not None and plane_y.code in ("Y", "Z"):
        py = _step(plane_y, _LEN_UM)
    else:
        py = 0.0   # y is time: no pixel size (None would mean 'as x')
        if plane_y is not None and plane_y.code == "T":
            line = _step(plane_y, _TIME_S)
            if line:
                notes.append(f"line interval {line * 1e3:.4g} ms (the Y axis is time)")
    z = by_code.get("Z")
    dz = _step(z, _LEN_UM) if "Z" in axes else None
    if dz and z.length < 0:
        notes.append(f"z decreases with plane index (Length {z.length * _LEN_UM.get(z.unit, 1):.4g} µm)")
    if x is not None and x.length < 0 and px:
        notes.append("X Length negative (flipped)")
    t = by_code.get("T")
    dt = _step(t, _TIME_S) if "T" in axes else None
    timestamps, date, ts_note = _timestamps(el, dims, chans)
    if ts_note:
        notes.append(ts_note)
    if "T" in axes:
        n_t = shape[axes.index("T")]
        if timestamps and len(timestamps) != n_t:
            timestamps = []
        if dt is None and len(timestamps) > 1 and timestamps[-1] > 0:
            dt = timestamps[-1] / (len(timestamps) - 1)
            notes.append("frame interval from the time stamps (no T length in the dimensions)")
    else:
        timestamps = []
    e = by_code.get("λ") or by_code.get("Λ")
    meta = _meta(el, hs, main, chans, dims, date)
    if e is not None and e.n > 1 and e.length:
        f = {"m": 1e9, "nm": 1.0}.get(e.unit)
        if f:
            meta["λ scan"] = f"{e.n} steps, {e.origin * f:.4g}–{(e.origin + e.length) * f:.4g} nm"
    n_c = shape[axes.index("C")] if "C" in axes else 1
    channels, ch_meta = _channels(el, chans, n_c, rgb, hs, main)
    for k, v in ch_meta:
        meta.setdefault(k, _short(v, 160))
    if chans and chans[0].resolution not in (8, 16, 32, 64) and chans[0].data_type == 0:
        notes.append(f"{chans[0].resolution}-bit data stored in {dtype.name}")
    tiles = image.tilescan
    if "R" in axes:
        n_r = shape[axes.index("R")]
        grid = ""
        if tiles is not None and len(tiles) == n_r:
            fx = int(tiles.tiles["field_x"].max()) + 1
            fy = int(tiles.tiles["field_y"].max()) + 1
            grid = f" ({fx} x {fy} fields)"
        meta["Tiles"] = f"{n_r}{grid}"
        notes.append(f"tile scan: {n_r} tiles kept as R axis, not stitched (positions in properties)")

    props = _properties(image, el, _ticks(el), hs, main, limit)
    spec = SeriesSpec(name=image.path, axes=axes, shape=tuple(int(n) for n in shape), dtype=np.dtype(dtype),
                      source=source, read_plane=read_plane, cache=cache, px=px, py=py, dz=dz, dt=dt,
                      timestamps=timestamps, channels=channels, date=date, meta=meta, properties=props,
                      rgb=rgb, notes=notes)
    # private, for verification against liffile: the liffile dimension code of every axis
    spec._lif_codes = tuple(codes)
    spec._lif_image = image
    return spec


def open_lif(path) -> FormatInfo:
    """Describe a Leica image file (.lif .lof .xlif .xlef .xlcf .xllf .lifext) without reading pixel data."""
    path = os.fspath(path)
    lif = LifFile(path, memmap=True)
    lock = threading.Lock()
    info = FormatInfo(kind=_KIND.get(lif.type, "Leica"), version=f"{lif.type.value} version {lif.version}")
    try:
        images = list(lif.images)
        # metadata entries per image: all of them for a few images, fewer for large projects (the hardware
        # setting repeats in every image; about 600 000 entries in all keep a 500-image project at tens of MB)
        limit = max(300, min(PROPERTY_LIMIT, 600_000 // max(1, len(images))))
        software = []
        has = {"time stamps": False, "hardware settings": False, "tile scan": False}
        for image in images:
            if isinstance(image, LifFlimImage):
                info.warnings.append(f"{image.path}: raw FLIM/TCSPC data, not supported by liffile; skipped")
                continue
            try:
                spec = _series(image, lock, info.warnings, limit)
            except Exception as exc:   # one broken image must not hide the others
                info.warnings.append(f"{image.path}: {type(exc).__name__}: {exc}")
                continue
            if spec is None:
                continue
            info.series.append(spec)
            hs = _hardware(image.xml_element)
            if hs is not None:
                has["hardware settings"] = True
                sw = (hs.get("Software") or "").strip()
                if sw and sw not in software:
                    software.append(sw)
            has["time stamps"] |= image.xml_element.find("./Data/Image/TimeStampList") is not None
            has["tile scan"] |= image.tilescan is not None
        info.software = "; ".join(software[:3]) + (" …" if len(software) > 3 else "")
        info.metadata = [f"{lif.type.value} XML"] + [k for k, v in has.items() if v]
        props = info.properties
        props["File type"] = lif.type.value
        props["Version"] = str(lif.version)
        props["Name"] = lif.name
        if lif.uuid:
            props["UniqueID"] = lif.uuid
        if lif.datetime is not None:
            props["Experiment date"] = lif.datetime.isoformat()
        props["Images"] = str(len(images))
        props["Memory blocks"] = str(sum(1 for b in lif.memory_blocks.values() if b.size > 0))
        if lif.type in (LifFileType.XLEF, LifFileType.XLCF, LifFileType.XLLF):
            props["Referenced files"] = str(len(lif.children))
        props["Memory-mapped"] = "yes" if lif.memmapped else "no"
        props["liffile"] = liffile.__version__
        root = lif.xml_element.find("./Element")
        if root is not None:
            for k, v in root.attrib.items():
                props.setdefault(f"Element {k}", _short(v))
        if not info.series and not info.warnings:
            info.warnings.append("no images in file")
    except BaseException:
        lif.close()
        raise

    def close() -> None:
        lif.close()   # also closes referenced LOF / TIFF files; the memory map is released when no view is left

    info.close = close
    return info


open_lof = open_xlif = open_xlef = open_lif
