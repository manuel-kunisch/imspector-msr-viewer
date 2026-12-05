"""adapter_olympus.py -- Olympus/Evident FluoView files as FormatInfo (draft adapters for the MSR viewer).

open_oib(path)   .oib (OLE compound file) and .oif (settings file + '<name>.oif.files' folder), FluoView
                 FV10-ASW (FV1000/FV1200), read with oiffile.  Every plane is a TIFF stream; planes are read
                 one at a time through oiffile (OifFile.open_file / OifFile.asarray(<plane file>)).
open_oir(path)   .oir (FluoView FV31S/FV4000 ...; also split files '<name>_00001' ...), read with oirfile.
                 The file is memory-mapped; a plane is gathered from its PIXEL blocks (oirfile's block map).

Calibration (see CALIBRATION below for the exact keys) is taken from the file's own metadata only; anything not
recorded stays None.  Pinned to oiffile 2026.10.15 and oirfile 2026.10.22 (both by C. Gohlke).
"""
from __future__ import annotations

import dataclasses
import math
import mmap
import os
import re
import struct
import sys
import threading
from xml.etree import ElementTree as ET

import numpy as np

from ._spec import FormatInfo, SeriesSpec

MAX_PROPERTIES = 3000
MAX_TIMESTAMP_FILES = 10000   # OIB/OIF: per-frame .pty files read for the time stamps
FALLBACK_TEMPDIR = None       # OIR without oirfile's block map: folder of the temporary decoded image (None: system temp)

CALIBRATION = """
OIB/OIF (main settings file, the .oif inside the .oib):
  px, py  [Reference Image Parameter] WidthConvertValue / HeightConvertValue in WidthUnit / HeightUnit
          (fallback: [Axis n Parameters Common] of AxisCode X/Y: |EndPosition - StartPosition| / (MaxSize - 1)
          in UnitName; FluoView writes positions of the first and last pixel, so the span is n - 1 steps:
          sample: X End 211.761 um = 1023 x 0.207 um).
  dz      [Axis n Parameters Common] with AxisCode Z: |EndPosition - StartPosition| / (MaxSize - 1) in UnitName
          (nm); checked against the same section's Interval (sample: 2550 nm / 5 = 510 = Interval -> n - 1 steps).
          Same formula as Bio-Formats FV1000Reader (which assumes nm).
  dt      median frame-to-frame difference of the per-frame time stamps (below); without stamps:
          AxisCode T: |EndPosition - StartPosition| / (MaxSize - 1) in UnitName (ms), Bio-Formats' formula
          (warning if the two differ by > 5 %).  Not verified: the sample has no T axis.
  times   per frame .pty file of plane (t, 0, 0, ...): [Axis n Parameters] AbsPositionValue (AbsPositionUnitName,
          ms) of the T axis number n; minus the first frame.
  Numbers written with a decimal comma by FluoView on a comma-locale PC ('0,207.0', '1,35.0') are read as
  0.207 and 1.35 (the trailing '.0' is an artefact of the writer).
OIR (lsmimage XML in the file's METADATA blocks; oirfile's coords for the recorded positions):
  px, py  imageInfo/phase/group/channel/length/x|y in pixelUnit/x|y (MICRO_METER); fallback oirfile coord_scales.
  dz      imageInfo/axis[ZSTACK]/step (um); checked against (endPosition - startPosition) / (maxSize - 1)
          (sample: (4903.91 - 4876.4) / 7 = 3.93 -> n - 1 steps), the channel's length/z and the recorded plane
          positions (oirfile coords['Z'], FRAMEPROPERTIES axisValue ZSTACK).
  dt      imageInfo/axis[TIMELAPSE]/step (s; endPosition = startPosition + maxSize * step, i.e. n steps:
          sample 0 -> 150 s, 5 frames, step 30 s); if missing or 0, or more than 5 % off the time stamps:
          median difference of the time stamps.
  times   oirfile coords['T'] = FRAMEPROPERTIES axisValue TIMELAPSE position (ms) of the first plane of every
          time point, / 1000, minus the first.
"""

# -----------------------------------------------------------------------------
# helpers
# -----------------------------------------------------------------------------

_UM = {"nm": 1e-3, "nanometer": 1e-3, "nano_meter": 1e-3, "um": 1.0, "micrometer": 1.0, "micro_meter": 1.0,
       "micron": 1.0, "mm": 1e3, "millimeter": 1e3, "milli_meter": 1e3, "m": 1e6, "meter": 1e6, "pm": 1e-6}
_S = {"ms": 1e-3, "msec": 1e-3, "millisecond": 1e-3, "s": 1.0, "sec": 1.0, "second": 1.0, "us": 1e-6,
      "microsecond": 1e-6, "min": 60.0, "minute": 60.0, "h": 3600.0, "hour": 3600.0}
_COMMA = re.compile(r"^([+-]?\d+),(\d+)(?:\.0*)?$")   # FluoView decimal comma: '0,207.0' = 0.207


def _unit(text) -> str:
    u = str(text or "").strip().strip("'\"").lower()
    return u.replace("\u00b5", "u").replace("\u03bc", "u")


def _num(value) -> float | None:
    """Number of a setting; also reads FluoView's decimal-comma form ('0,207.0' -> 0.207)."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, np.integer, np.floating)):
        v = float(value)
    else:
        text = str(value).strip().strip("'\"")
        m = _COMMA.match(text)
        if m:
            text = f"{m.group(1)}.{m.group(2)}"
        try:
            v = float(text)
        except ValueError:
            return None
    return v if math.isfinite(v) else None


def _um(value, unit) -> float | None:
    f, v = _UM.get(_unit(unit)), _num(value)
    return v * f if f is not None and v is not None else None


def _sec(value, unit) -> float | None:
    f, v = _S.get(_unit(unit)), _num(value)
    return v * f if f is not None and v is not None else None


def _short(value, limit: int = 300) -> str:
    if isinstance(value, (bytes, bytearray)):
        return f"{len(value)} bytes"
    if isinstance(value, np.ndarray):
        return f"array {value.shape} {value.dtype}"
    text = str(value)
    return text if len(text) <= limit else text[:limit - 2] + " …"


def _norm_index(index, lead: tuple) -> tuple:
    """Plane index as ints within lead (negative values count from the end, as in numpy); IndexError otherwise,
    so a wrong index never turns into a silently black plane."""
    idx = tuple(int(i) for i in index)
    if len(idx) != len(lead):
        raise IndexError(f"plane index {idx}: expected {len(lead)} values for the axes of shape {lead}")
    if any(not -n <= i < n for i, n in zip(idx, lead)):
        raise IndexError(f"plane index {idx} out of range for shape {lead}")
    return tuple(i % n for i, n in zip(idx, lead))


def _g(v, digits: int = 6) -> str:
    return f"{v:.{digits}g}" if isinstance(v, float) else str(v)


class _Props(dict):
    """Flat {key: short text}, at most MAX_PROPERTIES entries; repeated keys become 'key#2', 'key#3', ..."""

    def __init__(self):
        super().__init__()
        self._count = {}

    def put(self, key: str, value) -> None:
        if len(self) >= MAX_PROPERTIES:
            return
        k = key
        if k in self:
            n = self._count.get(key, 1)
            while k in self:
                n += 1
                k = f"{key}#{n}"
            self._count[key] = n
        self[k] = _short(value)

    def full(self) -> bool:
        return len(self) >= MAX_PROPERTIES

    def plain(self) -> dict:
        return dict(self)


def _put(out: _Props, key: str, value) -> None:
    out.put(key, value)


def _agree(a, b, tol: float = 0.01) -> bool:
    return a is None or b is None or abs(a - b) <= tol * max(abs(a), abs(b))


# -----------------------------------------------------------------------------
# OIB / OIF (oiffile)
# -----------------------------------------------------------------------------

_OIF_LETTER = {"X": "X", "Y": "Y", "Z": "Z", "T": "T", "C": "C", "L": "E", "A": "A", "P": "R", "Q": "Q"}


def _oif_axes(main) -> dict:
    """{AxisCode: settings of '[Axis n Parameters Common]' plus '_number': n}."""
    out = {}
    for sec, d in main.items():
        m = re.fullmatch(r"Axis (\d+) Parameters Common", str(sec))
        if m and isinstance(d, dict) and d.get("AxisCode"):
            out[str(d["AxisCode"])] = dict(d, _number=int(m.group(1)))
    return out


def _oif_span_step(ax: dict, n: int, convert) -> tuple[float | None, str]:
    """Step between the first and last position: |End - Start| / (n - 1) in the axis' UnitName."""
    if not ax or n < 2:
        return None, ""
    start, end = _num(ax.get("StartPosition")), _num(ax.get("EndPosition"))
    unit = ax.get("UnitName") or ax.get("PixUnit")
    if start is None or end is None or end == start:
        return None, ""
    step = convert(abs(end - start) / (n - 1), unit)
    return step, f"|EndPosition {_g(end)} - StartPosition {_g(start)}| / (MaxSize {n} - 1) {unit}"


def _settings(oif, name):
    import oiffile
    try:
        return oiffile.SettingsFile(oif.open_file(name), name)
    except Exception:  # noqa: BLE001 -- optional side file
        return None


def _lut_color(lut) -> str:
    """'#rrggbb' of the brightest LUT entry (FluoView .lut rows are B, G, R, reserved)."""
    if lut is None or getattr(lut, "ndim", 0) != 2 or lut.shape[1] < 3 or not len(lut):
        return ""
    b, g, r = (int(v) for v in lut[-1, :3])
    return f"#{r:02x}{g:02x}{b:02x}" if (r or g or b) else ""


def open_oib(path) -> FormatInfo:
    """Olympus FluoView .oib or .oif file (oiffile)."""
    import oiffile
    path = os.fspath(path)
    oif = oiffile.OifFile(path)
    try:
        info = _describe_oif(oif, path)
    except Exception:
        oif.close()
        raise
    info.properties = dict(info.properties)
    return info


def _describe_oif(oif, path: str) -> FormatInfo:  # noqa: C901, PLR0912, PLR0915
    main = oif.mainfile
    fs = oif.filesystem
    kind = "Olympus OIB" if oif.is_oib else "Olympus OIF"
    warnings, metadata = [], [f"FluoView settings ({fs.mainfile})"]
    vinfo = main.get("Version Info", {}) if isinstance(main.get("Version Info"), dict) else {}
    software = " ".join(str(vinfo.get(k, "")).strip() for k in ("SystemName", "SystemVersion")).strip()
    version = " ".join(t for t in (f"{getattr(fs, 'name', '') or ''} {getattr(fs, 'version', '') or ''}".strip(),
                                   f"file version {vinfo['FileVersion']}" if vinfo.get("FileVersion") else "") if t)
    info = FormatInfo(kind=kind, version=version, software=software, metadata=metadata, warnings=warnings,
                      properties=_Props(),
                      close=oif.close)
    for k in ("name", "version", "mainfile", "compression"):
        if getattr(fs, k, None):
            _put(info.properties, f"OibInfo|{k}", getattr(fs, k))
    for sec in ("Version Info", "File Info"):
        for k, v in (main.get(sec) or {}).items():
            _put(info.properties, f"{sec}|{k}", v)

    axes_oif, shape = oif.axes, tuple(int(n) for n in oif.shape)
    axinfo = _oif_axes(main)
    if not axes_oif.endswith("YX"):
        return _oif_fallback(oif, info, axes_oif, shape)
    seq = oif.series[0] if oif.series else None
    if seq is None or tuple(seq.shape) != shape[:-2]:
        warnings.append("plane file names could not be mapped to the axes of the main settings; "
                        "showing the TIFF files as a sequence")
        return _oif_fallback(oif, info, axes_oif, shape)
    planes = {tuple(int(i) for i in idx): f for idx, f in zip(seq.indices, seq)}
    missing = int(np.prod(shape[:-2])) - len(planes)
    ny, nx = shape[-2:]
    first = next(iter(planes.values()))
    try:  # dtype of the stored TIFF (oiffile's dtype comes from ValidBitCounts only)
        from tifffile import TiffFile
        fh = oif.open_file(first)
        try:
            with TiffFile(fh, name=first) as tif:
                dtype = np.dtype(tif.pages.first.dtype).newbyteorder("=")
        finally:
            fh.close()
    except Exception as exc:  # noqa: BLE001
        dtype = np.dtype(oif.dtype).newbyteorder("=")
        warnings.append(f"first plane not readable for its data type ({exc}); using {dtype}")
    letters = "".join(_OIF_LETTER.get(a, "Q") for a in axes_oif)
    if "P" in axes_oif:
        warnings.append("FluoView axis 'P' (Point) mapped to R (stage position); not verified with a sample")

    def read_plane(index, _planes=planes, _dtype=dtype, _lead=shape[:-2]):
        name = _planes.get(_norm_index(index, _lead))
        if name is None:  # oiffile zero-fills missing planes too
            return np.zeros((ny, nx), _dtype)
        a = np.asarray(oif.asarray(name))
        while a.ndim > 2 and a.shape[0] == 1:
            a = a[0]
        if a.shape != (ny, nx):
            raise ValueError(f"{name}: plane shape {a.shape}, expected {(ny, nx)}")
        return a if a.dtype == _dtype else a.astype(_dtype)

    size = dict(zip(axes_oif, shape))

    # --- calibration -----------------------------------------------------------------
    ref = main.get("Reference Image Parameter") or {}
    pix = {"X": _um(ref.get("WidthConvertValue"), ref.get("WidthUnit")),
           "Y": _um(ref.get("HeightConvertValue"), ref.get("HeightUnit"))}
    if pix["X"] or pix["Y"]:
        metadata.append("pixel size: [Reference Image Parameter] WidthConvertValue/HeightConvertValue")
    for letter in "XY":
        span, how = _oif_span_step(axinfo.get(letter), size[letter], _um)
        if pix[letter] is None and span:
            pix[letter] = span
            metadata.append(f"pixel size {letter} from the axis span: {how}")
        elif pix[letter] and span and not _agree(pix[letter], span, 0.01):
            warnings.append(f"{letter}: ConvertValue {pix[letter]:g} um but the axis span gives {span:g} um")
    px, py = pix["X"], pix["Y"]
    if any(isinstance(ref.get(k), str) and _COMMA.match(ref[k]) for k in ("WidthConvertValue",
                                                                          "HeightConvertValue")):
        metadata.append("decimal-comma numbers ('0,207.0' = 0.207) as written on a comma-locale PC")
    dz = None
    zax = axinfo.get("Z")
    if "Z" in size:
        dz, how = _oif_span_step(zax, size["Z"], _um)
        interval = _um(zax.get("Interval"), zax.get("UnitName")) if zax else None
        if dz and interval and not _agree(dz, interval):
            warnings.append(f"z step {dz:g} um from Start/End differs from Interval {interval:g} um; "
                            "using Interval")
            dz, how = interval, f"Interval {zax.get('Interval')} {zax.get('UnitName')}"
        elif dz and interval:
            how += f" (= Interval {zax.get('Interval')} {zax.get('UnitName')}: Start..End spans n - 1 steps)"
        elif dz is None and interval and size["Z"] > 1:
            dz = interval
            how = f"Interval {zax.get('Interval')} {zax.get('UnitName')}"
        if dz:
            metadata.append(f"z step: {how}")

    # per-frame time stamps from the .pty files (T axis number n -> [Axis n Parameters] AbsPositionValue)
    timestamps, dt = [], None
    tax = axinfo.get("T")
    if "T" in size and size["T"] > 1:
        tpos = axes_oif.index("T")
        if size["T"] <= MAX_TIMESTAMP_FILES and tax:
            stamps = []
            for t in range(size["T"]):
                idx = [0] * (len(axes_oif) - 2)
                idx[tpos] = t
                name = planes.get(tuple(idx))
                pty = _settings(oif, name[:-4] + ".pty") if name else None
                sec = (pty or {}).get(f"Axis {tax['_number']} Parameters") or {}
                stamps.append(_sec(sec.get("AbsPositionValue"), sec.get("AbsPositionUnitName")))
            if all(s is not None for s in stamps):
                timestamps = [s - stamps[0] for s in stamps]
                metadata.append("time stamps (per-frame .pty AbsPositionValue)")
            else:
                warnings.append("time stamps missing in some .pty files")
        # recorded stamps first; the axis span (Bio-Formats' formula) when there are none.  EndPosition of
        # the T axis looked like the end of the acquisition in the sample (no T axis: End 194144 ms, last
        # plane stamped 194128 ms), so the span can overestimate the interval slightly.
        span, how = _oif_span_step(tax, size["T"], _sec)
        med = float(np.median(np.diff(timestamps))) if len(timestamps) > 1 else None
        if med:
            dt, how = med, "median difference of the per-frame time stamps"
            if span and not _agree(span, med, 0.05):
                warnings.append(f"T axis span gives {span:g} s per frame, the time stamps {med:g} s")
        else:
            dt = span
        if dt:
            metadata.append(f"frame interval: {how}")

    # --- channels ------------------------------------------------------------------------
    nc = size.get("C", 1)
    chan_secs = [main.get(f"Channel {c + 1} Parameters") for c in range(nc)]
    if not all(isinstance(s, dict) for s in chan_secs):
        gui = [main[k] for k in sorted((k for k in main if re.fullmatch(r"GUI Channel \d+ Parameters", str(k))),
                                       key=lambda k: int(re.findall(r"\d+", k)[0]))
               if isinstance(main[k], dict) and _num(main[k].get("CH Activate")) == 1]
        chan_secs = gui[:nc] if len(gui) >= nc else [{}] * nc
        if not any(chan_secs):
            warnings.append("no channel settings found")
    psi = main.get("ProfileSaveInfo") or {}
    channels, used_names = [], set()
    for c, cs in enumerate(chan_secs):
        dye, chn = str(cs.get("DyeName", "") or "").strip(), str(cs.get("CH Name", "") or "").strip()
        if dye.lower() == "none":   # FluoView writes DyeName=None when no dye was chosen
            dye = ""
        name = dye or chn or f"C{c + 1}"
        if name in used_names and chn:
            name = f"{name} ({chn})"
        used_names.add(name)
        lutfile = str(psi.get(f"LutFileName{c}", "") or "").replace("\\", "/").rsplit("/", 1)[-1]
        lut = _settings(oif, lutfile) if lutfile else None
        channels.append({"name": name, "emission_nm": _num(cs.get("EmissionWavelength")) or None,
                         "excitation_nm": _num(cs.get("ExcitationWavelength")) or None,
                         "color": _lut_color((lut or {}).get("ColorLUTData"))})
    if any(ch["color"] for ch in channels):
        metadata.append("channel colours (LUT files)")

    # --- meta --------------------------------------------------------------------------
    acq = main.get("Acquisition Parameters Common") or {}
    pty0 = _settings(oif, first[:-4] + ".pty") or {}
    pacq = pty0.get("Acquisition Parameters Common") or {}
    if pty0:
        metadata.append("per-plane settings (.pty)")
    meta = {}
    obj = " ".join(str(pacq.get("ObjectiveLens Name", "") or "").split())
    if obj:
        meta["ObjectiveID"] = obj
    na = _num(pacq.get("ObjectiveLens NAValue"))
    if na:
        meta["ObjectiveNA"] = _g(na)
    mag = _num(pacq.get("Magnification"))
    if mag:
        meta["Magnification"] = f"{mag:g}×"
    zoom = _num(acq.get("ZoomValue", pacq.get("ZoomValue")))
    if zoom:
        meta["Zoom"] = _g(zoom)
    lasers = []
    for i in range(1, int(_num(acq.get("Number of use Laser")) or 0) + 1):
        wl, tr = _num(acq.get(f"LaserWavelength{i:02d}")), _num(acq.get(f"LaserTransmissivity{i:02d}"))
        if wl:
            lasers.append(f"{wl:g} nm" + (f" {tr:g} %" if tr is not None else ""))
    if lasers:
        meta["Laser"] = ", ".join(lasers)
    det = []
    for cs in chan_secs:
        mode = "Counting" if _num(cs.get("PMTDetectingMode")) == 1 else "Analog"
        hv = _num(cs.get(f"{mode}PMTVoltage"))
        if cs.get("CH Name") and hv is not None:
            det.append(f"{cs['CH Name']} HV {hv:g}")
    if det:
        meta["Detector"] = ", ".join(det)
    descr = []
    for cs, ch in zip(chan_secs, channels):
        wl = ", ".join(f"{k} {v:g}" for k, v in (("ex", ch["excitation_nm"]), ("em", ch["emission_nm"])) if v)
        descr.append(f"{cs.get('CH Name', '')} {ch['name']}".strip() + (f" ({wl} nm)" if wl else ""))
    if descr:
        meta["Channels"] = ", ".join(descr)
    if pacq.get("PinholeDiameter") is not None:
        meta["Pinhole (PinholeDiameter)"] = _g(pacq["PinholeDiameter"])
    tpp = _num(pacq.get("Time Per Pixel"))
    if tpp:
        meta["Pixel time"] = f"{tpp:g} µs"
    tpf = _num(pacq.get("Time Per Frame"))
    if tpf:
        meta["Frame time"] = f"{tpf / 1e6:.4g} s"
    if acq.get("IntegrationType") and str(acq["IntegrationType"]).lower() != "none":
        meta["Integration"] = f"{acq['IntegrationType']} ×{acq.get('IntegrationCount', '')}".rstrip(" ×")
    if acq.get("SequentialMode"):
        meta["Sequential"] = str(acq["SequentialMode"])
    if acq.get("ScanMode"):
        meta["Scan"] = " ".join(str(acq.get(k, "")) for k in ("ScanMode", "ScanDirection")).strip()
    if ref.get("ValidBitCounts"):
        meta["Bit depth"] = str(ref["ValidBitCounts"])
    if zax and "Z" in size:
        s_um, e_um = _um(zax.get("StartPosition"), zax.get("UnitName")), _um(zax.get("EndPosition"),
                                                                              zax.get("UnitName"))
        if s_um is not None and e_um is not None:
            meta["Z scan"] = (f"{s_um:g} → {e_um:g} µm, {size['Z']} planes"
                              + (f" ({zax['AxisZControlUnit']})" if zax.get("AxisZControlUnit") else ""))
    if acq.get("Acquisition Device"):
        meta["Instrument"] = str(acq["Acquisition Device"])
    date = ""
    stamp = str(acq.get("ImageCaputreDate", "") or "").strip()
    if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp):
        msec = _num(acq.get("ImageCaputreDate+MilliSec"))
        date = stamp.replace(" ", "T") + (f".{int(msec):03d}" if msec is not None else "")
        meta["Creation Date"] = date.replace("T", " ")

    # --- properties ----------------------------------------------------------------------
    props = _Props()
    for sec, d in main.items():
        if isinstance(d, dict):
            for k, v in d.items():
                _put(props, f"{sec}|{k}", v)
    for sec, d in pty0.items():
        if isinstance(d, dict) and not str(sec).startswith("Axis "):
            for k, v in d.items():
                _put(props, f"plane 1 ({first.rsplit('/', 1)[-1][:-4]}.pty)|{sec}|{k}", v)

    notes = []
    if missing > 0:
        notes.append(f"{missing} planes are missing in the file (shown as zeros)")
    name = str((main.get("File Info") or {}).get("DataName", "") or "")
    name = os.path.splitext(name)[0] if name else os.path.splitext(os.path.basename(path))[0]
    info.series.append(SeriesSpec(
        name=name, axes=letters, shape=shape, dtype=dtype, read_plane=read_plane, cache=False,
        px=px, py=py, dz=dz, dt=dt, timestamps=timestamps, channels=channels, date=date, meta=meta,
        properties=props.plain(), notes=notes))
    return info


def _oif_fallback(oif, info: FormatInfo, axes_oif: str, shape: tuple) -> FormatInfo:
    """Layouts without a regular plane mapping (e.g. line scans): read the whole image once, on first use."""
    state = {}
    lock = threading.Lock()

    def full():
        with lock:
            if "a" not in state:
                state["a"] = np.asarray(oif.asarray())
            return state["a"]

    letters = "".join(_OIF_LETTER.get(a, "Q") for a in axes_oif)
    notes = ["read as a whole on first access (no plane-by-plane mapping)"]
    if not letters.endswith("YX"):  # line scan: the axis before X holds the scan lines
        letters = letters[:-2] + "YX"
        notes.append(f"axes {axes_oif}: the axis before X is shown as Y (line scan, not calibrated)")

    def read_plane(index):
        index = _norm_index(index, shape[:-2])
        a = full()
        return np.ascontiguousarray(a[index])

    info.series.append(SeriesSpec(name=os.path.splitext(os.path.basename(oif.filename))[0], axes=letters,
                                  shape=shape, dtype=np.dtype(oif.dtype).newbyteorder("="),
                                  read_plane=read_plane, cache=False, notes=notes))
    info.warnings.append(f"axes {axes_oif}: plane-by-plane reading not available")
    return info


# -----------------------------------------------------------------------------
# OIR (oirfile)
# -----------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kids(el, name: str) -> list:
    return [c for c in el if _local(c.tag) == name] if el is not None else []


def _kid(el, *names):
    for n in names:
        found = _kids(el, n)
        if not found:
            return None
        el = found[0]
    return el


def _text(el, *names) -> str:
    e = _kid(el, *names) if names else el
    return (e.text or "").strip() if e is not None and e.text else ""


_QUALIFIERS = ("name", "channelId", "laserDataId", "id", "detectorId")
_SKIP_ALWAYS = {"emissionSpectrum", "excitationSpectrum"}   # dye spectra: hundreds of table rows, no settings


def _flat_xml(el, out: _Props, path: str, skip: set, label: str | None = None, alias: dict | None = None) -> None:
    """'a/b[qualifier]/c' = text (and 'a/b@attr' = value) of every element below el; subtrees named in skip
    are left out.  label replaces el's own name ('' starts the paths below el); alias maps ids (channel GUIDs)
    to readable names."""
    name = _local(el.tag)
    if name in skip or name in _SKIP_ALWAYS or out.full():
        return
    alias = alias or {}
    q = next((el.get(a) for a in _QUALIFIERS if el.get(a)), "")
    name = name if label is None else label
    key = f"{path}/{name}" if path and name else path or name
    if q and label is None:
        key += f"[{alias.get(q, q)}]"
    for a, v in el.attrib.items():
        a = _local(a)
        if a not in ("type",) + _QUALIFIERS and v:
            _put(out, f"{key}@{a}", v)
    text = (el.text or "").strip()
    if text:
        _put(out, key, text)
    for c in el:
        _flat_xml(c, out, key, skip, None, alias)


def _oir_axes_xml(root) -> dict:
    """{'ZSTACK': {start, end, step, maxSize}, 'TIMELAPSE': ...} of the acquired image: imageInfo/axis, else
    the acquisition's enabled axes whose paramEnable is not 'false' (the 'Range' alternative carries
    paramEnable='false'; oirfile 2026.10.22 keeps the last enabled axis, which can be that one)."""
    out = {}
    info = _kid(root, "imageInfo")
    cands = _kids(info, "axis")
    if not cands:
        ip = _kid(root, "acquisition", "imagingParam")
        cands = [a for a in _kids(ip, "axis") if a.get("enable") == "true" and a.get("paramEnable") != "false"]
    for a in cands:
        kind = _text(a, "axis")
        if kind and kind not in out:
            out[kind] = {k: _num(_text(a, k)) for k in ("startPosition", "endPosition", "step", "maxSize")}
    return out


def _oir_lut_colors(path: str) -> dict:
    """{channel GUID: '#rrggbb'} from the LUT XMLs in METADATA blocks.

    oirfile returns the LUT XMLs without the channel GUID that precedes each of them, so the block index is
    walked here (layout as documented in oirfile: magic 'OLYMPUSRAWFORMAT', uint64 file size and index
    position at byte 32; index = 0xFFFFFFFF + uint64 block offsets; block = uint32 length, uint32 type,
    type 0 = METADATA).  In a METADATA block each XML is preceded by uint32 36 + GUID + uint32 length."""
    colors = {}
    try:
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            size, index = struct.unpack_from("<QQ", mm, 32)
            size = min(size, len(mm))
            if mm[:16] != b"OLYMPUSRAWFORMAT" or struct.unpack_from("<I", mm, index)[0] != 0xFFFFFFFF:
                return colors
            n = (size - index - 4) // 8
            for (off,) in struct.iter_unpack("<Q", mm[index + 4: index + 4 + 8 * n]):
                if off == 0 or off + 8 > size:
                    break
                length, btype = struct.unpack_from("<II", mm, off)
                if btype != 0 or length > (64 << 20):
                    continue
                block = mm[off + 8: off + 8 + length]
                pos = 0
                while (i := block.find(b"<lut:LUT", pos)) >= 0:
                    pos = i + 8
                    x = block.rfind(b"<?xml", 0, i)
                    m = re.search(rb"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})....$",
                                  block[max(0, x - 48): x], re.S)
                    e = block.find(b"</lut:data>", i)
                    if not m or e < 8:
                        continue
                    rgba = block[e - 8: e].decode("ascii", "replace")
                    if re.fullmatch(r"[0-9A-Fa-f]{8}", rgba) and rgba[:6] != "000000":
                        colors.setdefault(m.group(1).decode(), "#" + rgba[:6].lower())
    except (OSError, ValueError, struct.error):
        pass
    return colors


class _OirPlanes:
    """One plane of an OirFile: oirfile has no per-plane reader, so the plane's PIXEL blocks are gathered
    from its block map (OirFile._pixel_map etc., oirfile 2026.10.22) exactly as OirFile.asarray does for the
    whole image.  Without those attributes (other oirfile versions) the image is decoded once into a
    temporary memory-mapped file (OirFile.asarray(out='memmap'))."""

    _NEEDED = ("_pixel_map", "_axis_extents", "_read_at", "_get_ordered_channel_guids")

    def __init__(self, oir, dims: tuple, sizes: dict):
        self.oir, self.dims, self.lock = oir, dims, threading.Lock()
        self.linescan = bool(oir.is_linescan)
        self.plane_dims = [d for d in dims if d not in ("Y", "X") and not (self.linescan and d == "T")]
        self.height = sizes["T"] if self.linescan else sizes["Y"]
        self.width = sizes["X"]
        self.lead = tuple(sizes[d] for d in self.plane_dims)
        self.dtype = np.dtype(oir.dtype)
        self.private = all(hasattr(oir, a) for a in self._NEEDED)
        self.full = None
        if self.private:
            self.guids = oir._get_ordered_channel_guids()
            (self.t0, _), (self.l0, _), (self.z0, _) = oir._axis_extents

    def __call__(self, index):
        pos = dict(zip(self.plane_dims, _norm_index(index, self.lead)))
        with self.lock:
            if not self.private:
                if self.full is None:
                    self.full = self.oir.asarray(out=f"memmap:{FALLBACK_TEMPDIR}" if FALLBACK_TEMPDIR else "memmap")
                sel = tuple(pos.get(d, slice(None)) for d in self.dims)
                return np.array(self.full[sel])
            key = (pos.get("T", 0) + self.t0, pos.get("L", 0) + self.l0, pos.get("Z", 0) + self.z0,
                   self.guids[pos.get("C", pos.get("S", 0))])
            out = np.zeros(self.height * self.width, self.dtype)
            buf, at = out.view(np.uint8), 0
            for file_index, offset, length in self.oir._pixel_map.get(key, ()):
                if file_index == 0:
                    chunk = self.oir._read_at(offset, length)
                else:
                    chunk = self.oir._file_cache.read(self.oir._companion_files[file_index - 1], offset, length)
                n = min(len(chunk), buf.size - at)
                if n <= 0:
                    break
                buf[at: at + n] = np.frombuffer(chunk, np.uint8, count=n)
                at += n
                del chunk
            return out.reshape(self.height, self.width)


def open_oir(path) -> FormatInfo:
    """Olympus/Evident FluoView .oir file (oirfile)."""
    import oirfile
    path = os.fspath(path)
    oir = oirfile.OirFile(path, memmap=True, squeeze=False)
    try:
        info = _describe_oir(oir, path)
    except Exception:
        oir.close()
        raise
    info.properties = dict(info.properties)
    return info


def _describe_oir(oir, path: str) -> FormatInfo:  # noqa: C901, PLR0912, PLR0915
    from oirfile import METADATA
    warnings, metadata, notes = [], [], []
    xmlmeta = oir.xml_metadata
    roots = []
    for x in xmlmeta.get(METADATA.LSMIMAGE, []):
        try:
            roots.append(ET.fromstring(x))
        except ET.ParseError as exc:
            warnings.append(f"lsmimage XML not readable: {exc}")
    props_list = [r for r in roots if _local(r.tag) == "imageProperties"]
    main = next((r for r in reversed(props_list) if _kids(_kid(r, "imageInfo"), "axis")),
                props_list[0] if props_list else None)
    chan_xml = {r.get("id"): r for r in roots if _local(r.tag) == "lsmChannel" and r.get("id")}
    if main is None:
        warnings.append("no lsmimage imageProperties XML; calibration from oirfile only")
    else:
        metadata.append("lsmimage XML (imageProperties, lsmChannel)")

    fileinfo = {}
    for x in xmlmeta.get(METADATA.FILEINFO, [])[:1]:
        try:
            for e in ET.fromstring(x).iter():
                if (e.text or "").strip():
                    fileinfo[_local(e.tag)] = e.text.strip()
        except ET.ParseError:
            pass
    system = " ".join(t for t in (_text(main, "system", "systemName"), _text(main, "system", "systemVersion")) if t)
    software = " ".join(t for t in (oir.producer, system) if t)
    info = FormatInfo(properties=_Props(), kind="Olympus OIR", version=f"OIR {fileinfo['version']}" if fileinfo.get("version") else "",
                      software=software, metadata=metadata, warnings=warnings, close=oir.close)
    for k, v in fileinfo.items():
        _put(info.properties, f"fileInfo|{k}", v)
    _put(info.properties, "producer", oir.producer)
    if system:
        _put(info.properties, "system", system)
    if oir.companion_files:
        _put(info.properties, "companion files", ", ".join(os.path.basename(f) for f in oir.companion_files))
        metadata.append(f"{len(oir.companion_files)} companion file(s)")

    sizes = dict(oir.sizes)
    if not sizes:
        warnings.append("no image data in the file")
        return info
    dims = tuple(sizes)
    planes = _OirPlanes(oir, dims, sizes)
    letter = {"T": "T", "L": "E", "Z": "Z", "C": "C", "S": "S"}
    axes = "".join(letter[d] for d in planes.plane_dims) + "YX"
    shape = tuple(sizes[d] for d in planes.plane_dims) + (planes.height, planes.width)
    if planes.linescan:
        notes.append("line scan: Y holds the scan lines (time), not a spatial axis")
    if not planes.private:
        warnings.append("oirfile block map not available: the image is decoded once into a temporary file")

    # --- calibration -------------------------------------------------------------------
    info_el = _kid(main, "imageInfo") if main is not None else None
    ch_info = {}
    for ph in _kids(info_el, "phase"):
        for gr in _kids(ph, "group"):
            for ch in _kids(gr, "channel"):
                ch_info.setdefault(ch.get("id"), ch)
    guids = list(planes.guids) if planes.private else []
    if not guids and "C" in oir.coords:  # public fallback: match by name
        by_name = {c.name: c.id for c in oir.channels}
        guids = [by_name.get(str(n), "") for n in oir.coords["C"]]
    first_ch = next((ch_info[g] for g in guids if g in ch_info), None)
    scales, units = oir.coord_scales, oir.coord_units
    px = py = dz = dt = None
    if first_ch is not None:
        px = _um(_text(first_ch, "length", "x"), _text(first_ch, "pixelUnit", "x"))
        py = _um(_text(first_ch, "length", "y"), _text(first_ch, "pixelUnit", "y"))
    if px:
        metadata.append("pixel size: imageInfo channel length/x|y (pixelUnit)")
    elif "X" in scales and units.get("X") == "micrometer":
        px, py = scales["X"], scales.get("Y", scales["X"])
        metadata.append("pixel size: oirfile coord_scales")
    if planes.linescan:
        py = 0.0   # y is time: no pixel size (None would mean 'as x')
    axes_xml = _oir_axes_xml(main) if main is not None else {}
    zx, tx = axes_xml.get("ZSTACK", {}), axes_xml.get("TIMELAPSE", {})
    nz = sizes.get("Z", 1)
    if nz > 1:
        cands = {}
        if zx.get("step"):
            cands["imageInfo axis ZSTACK step"] = abs(zx["step"])
        if zx.get("startPosition") is not None and zx.get("endPosition") is not None and zx.get("maxSize", 0) > 1:
            cands["(endPosition - startPosition) / (maxSize - 1)"] = (
                abs(zx["endPosition"] - zx["startPosition"]) / (zx["maxSize"] - 1))
        if first_ch is not None and _text(first_ch, "length", "z"):
            v = _um(_text(first_ch, "length", "z"), _text(first_ch, "pixelUnit", "z") or "MICRO_METER")
            if v:
                cands["channel length/z"] = v
        zc = oir.coords.get("Z")
        if zc is not None and len(zc) == nz and units.get("Z") == "micrometer":
            cands["recorded plane positions (oirfile coords Z)"] = abs(float(zc[-1] - zc[0])) / (nz - 1)
        if cands:
            how, dz = next(iter(cands.items()))
            metadata.append(f"z step: {how}")
            off = {k: v for k, v in cands.items() if not _agree(dz, v, 0.01)}
            if off:
                warnings.append(f"z step {dz:g} µm ({how}) disagrees with "
                                + ", ".join(f"{k} {v:g}" for k, v in off.items()))
            if zx.get("maxSize") and int(zx["maxSize"]) != nz:
                warnings.append(f"ZSTACK maxSize {int(zx['maxSize'])} but {nz} planes in the file")

    timestamps = []
    nt = sizes.get("T", 1)
    if not planes.linescan and nt > 1:
        tc = oir.coords.get("T")
        if oir.timestamps is not None and tc is not None and len(tc) == nt:
            timestamps = [float(v - tc[0]) for v in tc]
            metadata.append("time stamps (FRAMEPROPERTIES TIMELAPSE positions)")
        med = float(np.median(np.diff(timestamps))) if len(timestamps) > 1 else None
        if tx.get("step"):
            dt = abs(tx["step"])
            metadata.append("frame interval: imageInfo axis TIMELAPSE step")
            if med and not _agree(dt, med, 0.05):
                warnings.append(f"interval set to {dt:g} s, but the frames are {med:g} s apart; using the latter")
                dt = med
        elif med:
            dt = med
            metadata.append("frame interval: median difference of the time stamps")

    # --- channels ----------------------------------------------------------------------
    lasers = {}
    for la in _kids(_kid(main, "lsm"), "laser") if main is not None else []:
        if _text(la, "id"):
            lasers[_text(la, "id")] = _text(la, "name")
    ip = _kid(main, "acquisition", "imagingParam") if main is not None else None
    laser_param = {e.get("laserDataId"): e for e in _kids(ip, "mainLaser")}
    pmts = {e.get("channelId"): e for e in _kids(ip, "pmt")}
    colors = _oir_lut_colors(path)
    if colors:
        metadata.append("channel colours (LUT)")
    names = [str(n) for n in oir.coords.get("C", oir.coords.get("S", []))]
    wl_band = oir.attrs.get("channel_wavelengths", {})
    channels, descr, det, laser_txt, pinholes = [], [], [], [], []
    for c, guid in enumerate(guids or [""] * len(names)):
        cx, ci = chan_xml.get(guid), ch_info.get(guid)
        chn = names[c] if c < len(names) else _text(ci, "name") or f"C{c + 1}"
        dye = _text(cx, "dyeName") if cx is not None else ""
        em = _num(_text(cx, "dyeData", "emissionWavelength")) if cx is not None else None
        ldid = _text(ci, "laserDataId") if ci is not None else (_text(cx, "laserDataId") if cx is not None else "")
        lname = next((n for i, n in lasers.items() if ldid.startswith(i)), "")
        m = re.fullmatch(r"[A-Za-z]{0,8}(\d{3,4})", lname)
        ex = float(m.group(1)) if m else None
        channels.append({"name": dye or chn, "emission_nm": em, "excitation_nm": ex, "color": colors.get(guid, "")})
        band = wl_band.get(chn)
        bt = f"{band[0]:g}–{band[1]:g} nm" if band and None not in band else ""
        descr.append(f"{chn}{' ' + dye if dye else ''}" + (f" (detection {bt})" if bt else ""))
        dev = _text(cx, "deviceName") if cx is not None else ""
        pm = pmts.get(guid)
        hv = _text(pm, "voltage") if pm is not None else ""
        if dev or hv:
            det.append(f"{chn} {dev}".strip() + (f" HV {hv}" if hv and hv != "0" else ""))
        tr = _text(laser_param.get(ldid), "transmissivity") if ldid in laser_param else ""
        if lname:
            laser_txt.append(f"{lname}" + (f" {tr} %" if tr else ""))
        ph = _text(ci, "productData", "pinholeDiameter") if ci is not None else ""
        if ph:
            pinholes.append(ph)
    if not guids and not names:
        channels = []

    meta = {}
    obj = _kid(main, "acquisition", "microscopeConfiguration", "objectiveLens") if main is not None else None
    if obj is not None:
        if _text(obj, "displayName") or _text(obj, "name"):
            meta["ObjectiveID"] = _text(obj, "displayName") or _text(obj, "name")
        if _num(_text(obj, "naValue")):
            meta["ObjectiveNA"] = _g(_num(_text(obj, "naValue")))
        if _text(obj, "immersion"):
            meta["ObjectiveImmersion"] = _text(obj, "immersion").capitalize()
        if _num(_text(obj, "magnification")):
            meta["Magnification"] = f"{_num(_text(obj, 'magnification')):g}×"
    zoom = _text(ip, "area", "zoom")
    if zoom:
        meta["Zoom"] = zoom
    if laser_txt:
        meta["Laser"] = ", ".join(dict.fromkeys(laser_txt))
    if det:
        meta["Detector"] = ", ".join(det)
    if descr:
        meta["Channels"] = ", ".join(descr)
    if pinholes:
        meta["Pinhole (pinholeDiameter)"] = ", ".join(dict.fromkeys(pinholes))
    sc = oir.scanner
    if sc is not None:
        meta["Scanner"] = f"{sc.type}, {sc.speed:g} µs/pixel, " + ("round trip" if sc.roundtrip else "one way")
        if sc.frame_speed:
            meta["Frame time"] = f"{sc.frame_speed / 1000:.4g} s"
    seq = _text(ip, "method", "sequentialType")
    if seq:
        meta["Sequential"] = seq
    integ = _kid(ip, "method", "integration")
    if integ is not None and _text(integ, "type") and _text(integ, "type").lower() != "none":
        meta["Integration"] = f"{_text(integ, 'type')} ×{_text(integ, 'count')}"
    if oir.bitspersample:
        meta["Bit depth"] = str(oir.bitspersample)
    if zx.get("startPosition") is not None and zx.get("endPosition") is not None and nz > 1:
        meta["Z scan"] = f"{zx['startPosition']:g} → {zx['endPosition']:g} µm, {nz} planes"
    if tx.get("step") and nt > 1:
        meta["Time lapse"] = f"interval {tx['step']:g} s, {nt} time points"
    if main is not None and _text(main, "microscope", "name"):
        meta["Microscope"] = _text(main, "microscope", "name")
    if system:
        meta["Instrument"] = system
    date = oir.datetime or ""
    if date:
        meta["Creation Date"] = date.replace("T", " ")

    # properties: image info, the acquired channels, scanner, then the acquisition settings (without the
    # stimulation settings and the stored backup phases) until MAX_PROPERTIES entries
    props = _Props()
    alias = {c.id: c.name for c in oir.channels if c.id and c.name}
    first_parts = ("general", "system", "microscope", "imageInfo")
    if main is not None:
        for part in first_parts:
            for el in _kids(main, part):
                _flat_xml(el, props, "", set(), alias=alias)
    for g in guids:
        if g in chan_xml:
            _flat_xml(chan_xml[g], props, f"lsmChannel[{alias.get(g, g)}]", set(), label="", alias=alias)
    if sc is not None:
        for f in dataclasses.fields(sc):
            _put(props, f"scanner|{f.name}", getattr(sc, f.name))
    if main is not None:
        for el in main:
            if _local(el.tag) not in first_parts:
                _flat_xml(el, props, "", {"stimulationParam", "backupPhase"}, alias=alias)

    name = _text(main, "general", "sampleName") if main is not None else ""
    info.series.append(SeriesSpec(
        name=name or os.path.splitext(os.path.basename(path))[0], axes=axes, shape=shape, dtype=planes.dtype,
        read_plane=planes, cache=False, px=px, py=py, dz=dz, dt=dt, timestamps=timestamps,
        channels=channels if "C" in axes or "S" in axes else [], date=date, meta=meta, properties=props.plain(),
        rgb="S" in axes, notes=notes))

    # reference (overview) image stored with some acquisitions
    try:
        ref = oir.reference
    except Exception as exc:  # noqa: BLE001
        ref = None
        warnings.append(f"reference image not readable: {exc}")
    if ref is not None and "Y" in ref.sizes and "X" in ref.sizes:
        rdims = tuple(ref.sizes)
        state, lock = {}, threading.Lock()

        def read_ref(index, _ref=ref, _dims=rdims):
            pos = iter(_norm_index(index, tuple(n for d, n in _ref.sizes.items() if d not in ("Y", "X"))))
            with lock:
                if "a" not in state:
                    state["a"] = np.asarray(_ref.asarray())
            return np.array(state["a"][tuple(next(pos) if d not in ("Y", "X") else slice(None) for d in _dims)])

        rscale, runit = ref.coord_scales, ref.coord_units
        rpx = rscale.get("X") if runit.get("X") == "micrometer" else None
        rpy = rscale.get("Y") if runit.get("Y") == "micrometer" else None
        by_name = {n: ch for n, ch in zip(names, channels)}   # reference channels in their own order
        rchannels = [dict(by_name.get(str(n), {"name": str(n), "emission_nm": None, "excitation_nm": None,
                                               "color": ""})) for n in ref.coords.get("C", [])]
        info.series.append(SeriesSpec(
            name="Reference image", axes="".join(letter.get(d, "Q") for d in rdims if d not in "YX") + "YX",
            shape=tuple(ref.sizes.values()), dtype=np.dtype(ref.dtype), read_plane=read_ref, cache=False,
            px=rpx, py=rpy, channels=rchannels if "C" in rdims else [], date=date,
            meta={k: v for k, v in meta.items() if k.startswith("Objective") or k in ("Zoom", "Creation Date")},
            notes=["reference (overview) image stored with the acquisition; read as a whole on first access"]))
        metadata.append("reference image")
    return info
