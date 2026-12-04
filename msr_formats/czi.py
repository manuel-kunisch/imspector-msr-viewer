"""Zeiss CZI adapter for the MSR viewer (czifile >= 2026.11, imagecodecs).

open_czi(path) -> FormatInfo

* One SeriesSpec per scene (czifile's CziFile.scenes; a file without an S dimension has one scene).
* Axes: the CZI dimensions of size > 1 mapped to the viewer's letters, slowest first:
      R (mosaic tiles, only in tile mode), A (CZI R rotation / V view), P (CZI H phase), Q (CZI I illumination,
      B block, unknown), T, Z, C, S (RGB samples), Y, X.
* Mosaics (CZI M index): stitched by czifile into one plane per scene (tiles copied to their stored pixel
  positions in M order, no blending; uncovered pixels 0).  mosaic='tiles' (or 'auto' when a stitched plane would
  exceed MAX_STITCHED_PLANE_BYTES) keeps the tiles as an 'R' axis instead.
* Pyramids: full resolution only (czifile's level 0).
* Pixels are read lazily, one plane per read_plane call, through czifile.CziImage over the subblocks of that
  plane (decoding JPEG XR / zstd / JPEG / LZW with imagecodecs).
* Calibration: Metadata/Scaling/Items/Distance[X|Y|Z]/Value (metres per pixel / per z step) * 1e6 -> µm.
  Fallbacks: z step from Information/Image/Dimensions/Z/Positions/Interval/Increment (µm), then from the
  FocusPosition tags of the first and last z subblock.  Frame interval from
  Information/Image/Dimensions/T/Positions/Interval/Increment (s), else the mean interval of the time stamps.
  Time stamps from the 'TimeStamps' attachment (seconds, or OLE dates recognised via the acquisition date),
  else from the AcquisitionTime tag of one subblock per time point.
"""
from __future__ import annotations

import itertools
import logging
import math
import os
import re
import sys
import threading
import warnings
import xml.etree.ElementTree as ET
from datetime import datetime

import numpy as np

from ._spec import FormatInfo, SeriesSpec

KIND = "Zeiss CZI"
MAX_PROPERTIES = 3000
MAX_TEXT = 300
MAX_STITCHED_PLANE_BYTES = 1 << 30       # mosaic='auto': larger stitched planes are kept as tiles (axis R)
MAX_SUBBLOCK_TIMES = 5000                # time stamps from subblock tags only up to this many time points

# CZI dimension -> (viewer letter, label)
_CZI_DIM = {"T": ("T", "time"), "Z": ("Z", "z"), "C": ("C", "channel"), "H": ("P", "phase"),
            "R": ("A", "rotation"), "V": ("A", "view"), "I": ("Q", "illumination"), "B": ("Q", "block")}
_SPARE = "QEHAP"
_RANK = {a: i for i, a in enumerate("RAPEHQTZCS")}
_CODEC = {1: "JPEG8", 3: "JPEG8", 2: "LZW", 4: "JPEGXR", 5: "ZSTD", 6: "ZSTD", 7: "CHUNKED"}
_NOISE_TAG = re.compile(r"\.(Type|Default|Min|Max|GuiHint|Enabled|Increment|Label|ListItems|Visible|Format|"
                        r"Unit|Units|Status|IsReadOnly|Values|Mode)$")
_SKIP_ATTRS = {"Status", "IsReadOnly"}


# ---------------------------------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------------------------------

def _text(el, path: str = "") -> str:
    if el is None:
        return ""
    node = el.find(path) if path else el
    return (node.text or "").strip() if node is not None and node.text else ""


def _num(text) -> float | None:
    try:
        v = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _g(v: float, digits: int = 6) -> str:
    return f"{v:.{digits}g}"


def _short(text, limit: int = MAX_TEXT) -> str:
    t = str(text)
    return t if len(t) <= limit else t[:limit] + " …"


def _color(text: str) -> str:
    """'#AARRGGBB' or '#RRGGBB' -> '#rrggbb' ('' if not a colour)."""
    t = (text or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9A-Fa-f]{8}", t):
        t = t[2:]
    return f"#{t.lower()}" if re.fullmatch(r"[0-9A-Fa-f]{6}", t) else ""


_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})?")


def _date(text: str) -> tuple[str, str, datetime | None]:
    """CZI date text -> (ISO 8601 with at most 6 fraction digits, 'YYYY-MM-DD HH:MM:SS', naive datetime)."""
    m = _DATE.search(text or "")
    if not m or m.group(1).startswith("0001-01-01"):
        return "", "", None
    d, t, frac, tz = m.group(1), m.group(2), (m.group(3) or "")[:7], m.group(4) or ""
    if tz == "Z":
        tz = "+00:00"
    elif tz and ":" not in tz:
        tz = tz[:3] + ":" + tz[3:]
    try:
        naive = datetime.fromisoformat(f"{d}T{t}{frac}")
    except ValueError:
        naive = None
    return f"{d}T{t}{frac}{tz}", f"{d} {t}", naive


def _flatten(el, path: str, out: dict, limit: int = MAX_PROPERTIES, skip=None) -> None:
    """XML element -> flat {'A/B[1]/C': text, 'A/B[1] @Id': value}; repeated siblings get [i] (0-based)."""
    if el is None or len(out) >= limit:
        return
    for k, v in el.attrib.items():
        if k in _SKIP_ATTRS or len(out) >= limit:
            continue
        out[f"{path} @{k}"] = _short(v)
    children = [c for c in el if isinstance(c.tag, str) and not _NOISE_TAG.search(c.tag)]
    text = (el.text or "").strip()
    if text and not children and len(out) < limit:
        out[path] = _short(text)
    counts: dict[str, int] = {}
    for c in children:
        counts[c.tag] = counts.get(c.tag, 0) + 1
    seen: dict[str, int] = {}
    for c in children:
        if len(out) >= limit:
            return
        if skip is not None and skip(c):
            continue
        i = seen[c.tag] = seen.get(c.tag, -1) + 1
        sub = f"{path}/{c.tag}" + (f"[{i}]" if counts[c.tag] > 1 else "")
        _flatten(c, sub, out, limit, skip)


class _LogCapture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        msg = f"czifile: {record.getMessage()}"
        if msg not in self.messages:
            self.messages.append(msg)


# ---------------------------------------------------------------------------------------------------------------
# metadata
# ---------------------------------------------------------------------------------------------------------------

class _Meta:
    """The parts of the CZI metadata XML the adapter uses."""

    def __init__(self, root):
        self.root = root
        md = root.find("Metadata") if root is not None else None
        if md is None and root is not None and root.tag == "Metadata":
            md = root
        self.md = md
        f = (lambda p: md.find(p)) if md is not None else (lambda p: None)
        self.info = f("Information")
        self.image = f("Information/Image")
        self.instrument = f("Information/Instrument")
        self.scaling = f("Scaling")
        self.display = f("DisplaySetting")
        app = f("Information/Application")
        self.software = " ".join(t for t in (_text(app, "Name"), _text(app, "Version")) if t)
        self.date_iso, self.date_text, self.date = _date(_text(self.image, "AcquisitionDateAndTime")
                                                          or _text(f("Information/Document"), "CreationDate"))
        dims = self.image.find("Dimensions") if self.image is not None else None
        self.dims = dims
        chs = dims.find("Channels") if dims is not None else None
        self.channels = [c for c in chs if c.tag == "Channel"] if chs is not None else []
        dchs = self.display.find("Channels") if self.display is not None else None
        self.display_channels = [c for c in dchs if c.tag == "Channel"] if dchs is not None else []
        self.scenes = {}
        if dims is not None:
            for i, sc in enumerate(dims.findall("S/Scenes/Scene")):
                try:
                    key = int(sc.get("Index", i))
                except ValueError:
                    key = i
                self.scenes[key] = sc
        self.by_id: dict[str, dict] = {}
        if self.instrument is not None:
            for kind in ("Objective", "Detector", "LightSource", "Microscope"):
                self.by_id[kind] = {el.get("Id", ""): el for el in self.instrument.iter(kind) if el.get("Id")}
        self.distance = {}
        if self.scaling is not None:
            for d in self.scaling.findall("Items/Distance"):
                self.distance[d.get("Id", "")] = (_text(d, "Value"), _text(d, "DefaultUnitFormat"))
        # channels of active tracks that the experiment did not z-stack (ZEN 'Z-stack' per track, e.g.
        # ZStackMode 'NoFillWithCenter': one image at the centre plane, copied into every z plane)
        self.z_mode: dict[str, str] = {}
        if md is not None:
            for zs in md.iter("ZStackSetup"):
                if zs.get("IsActivated", "true").lower() != "true":
                    continue
                for tr in zs.iter("Track"):
                    mode = _text(tr, "ZStackMode")
                    if tr.get("IsActivated", "true").lower() != "true" or not mode or mode == "Yes":
                        continue
                    for ch in tr.iter("Channel"):
                        if ch.get("IsActivated", "true").lower() == "true" and ch.get("Name"):
                            self.z_mode[ch.get("Name").strip()] = mode

    # calibration ------------------------------------------------------------------------------------------------

    def scale_um(self, axis: str) -> float | None:
        """Scaling/Items/Distance[Id=axis]/Value is in metres per pixel (per plane for Z) -> µm
        (rounded to 12 significant digits to drop the float noise of the * 1e6)."""
        v = _num(self.distance.get(axis, ("", ""))[0])
        return float(f"{v * 1e6:.12g}") if v is not None and v > 0 else None

    def z_increment(self) -> float | None:
        """Information/Image/Dimensions/Z/Positions/Interval/Increment, µm (signed)."""
        return _num(_text(self.dims, "Z/Positions/Interval/Increment")) if self.dims is not None else None

    def t_increment(self) -> float | None:
        """Information/Image/Dimensions/T/Positions/Interval/Increment, s (as Bio-Formats reads it)."""
        v = _num(_text(self.dims, "T/Positions/Interval/Increment")) if self.dims is not None else None
        return v if v is not None and v > 0 else None

    # channels ---------------------------------------------------------------------------------------------------

    def _display_for(self, i: int, ch):
        cid = ch.get("Id") if ch is not None else None
        for d in self.display_channels:
            if cid and d.get("Id") == cid:
                return d
        return self.display_channels[i] if i < len(self.display_channels) else None

    def channel(self, i: int) -> dict:
        ch = self.channels[i] if i < len(self.channels) else None
        disp = self._display_for(i, ch)
        name = ((disp.get("Name") if disp is not None else "") or (ch.get("Name") if ch is not None else "")
                or _text(ch, "Name") or _text(disp, "Name") or _text(ch, "Fluor") or _text(disp, "DyeName")
                or (ch.get("Id", "") if ch is not None else ""))
        em = _num(_text(ch, "EmissionWavelength")) or _num(_text(disp, "DyeMaxEmission"))
        ex = (_num(_text(ch, "ExcitationWavelength"))
              or _num(_text(ch, "LightSourcesSettings/LightSourceSettings/Wavelength"))
              or _num(_text(disp, "DyeMaxExcitation")))
        color = _color(_text(ch, "Color")) or _color(_text(disp, "Color"))
        return {"name": name, "emission_nm": em, "excitation_nm": ex, "color": color}

    def channel_line(self, i: int) -> str:
        """One line of acquisition facts of channel i."""
        ch = self.channels[i] if i < len(self.channels) else None
        if ch is None:
            return ""
        parts = []
        mode = ", ".join(t for t in (_text(ch, "AcquisitionMode"), _text(ch, "ContrastMethod"),
                                     _text(ch, "IlluminationType")) if t)
        if mode:
            parts.append(mode)
        ex, em = _num(_text(ch, "ExcitationWavelength")), _num(_text(ch, "EmissionWavelength"))
        if ex:
            parts.append(f"ex {_g(ex)} nm")
        if em:
            parts.append(f"em {_g(em)} nm")
        det = _text(ch, "DetectionWavelength/Ranges") or _text(ch, "DetectionWavelength")
        if det:
            parts.append(f"detection {det} nm")
        exp = _num(_text(ch, "ExposureTime"))
        if exp:   # CZI Channel/ExposureTime is in ns
            parts.append(f"exposure {_g(exp / 1e6)} ms")
        ph, ph_au = _num(_text(ch, "PinholeSize")), _num(_text(ch, "PinholeSizeAiry"))
        if ph or ph_au:
            parts.append("pinhole " + ", ".join(t for t in ((f"{_g(ph, 4)} µm" if ph else ""),
                                                            (f"{_g(ph_au, 3)} AU" if ph_au else "")) if t))
        for ls in ch.findall("LightSourcesSettings/LightSourceSettings"):
            ref = ls.find("LightSource")
            src = self.by_id.get("LightSource", {}).get(ref.get("Id", "") if ref is not None else "")
            name = (src.get("Name", "") if src is not None else "").strip()
            wl = _num(_text(ls, "Wavelength"))
            power = _text(ls, "Intensity")
            tr = _num(_text(ls, "Transmission"))
            if not power and tr is not None:
                power = f"{_g(tr * 100, 4)} %" if 0 <= tr <= 1 else _g(tr)
            text = " ".join(t for t in (name, f"{_g(wl)} nm" if wl else "", power) if t)
            if text:
                parts.append(text)
        ds = ch.find("DetectorSettings")
        if ds is not None:
            ref = ds.find("Detector")
            d = self.by_id.get("Detector", {}).get(ref.get("Id", "") if ref is not None else "")
            dname = (d.get("Name", "") if d is not None else "") or (ref.get("Id", "") if ref is not None else "")
            extra = [f"{k.lower()} {_text(ds, k)}" for k in ("Gain", "DigitalGain", "Offset", "Voltage", "Binning")
                     if _text(ds, k)]
            if dname or extra:
                parts.append(" ".join(t for t in (f"detector {dname}" if dname else "", ", ".join(extra)) if t))
        for key, label in (("Reflector", "reflector"), ("Filter", "filter"), ("Fluor", "fluor")):
            if _text(ch, key):
                parts.append(f"{label} {_text(ch, key)}")
        return "; ".join(parts)

    # instrument -------------------------------------------------------------------------------------------------

    def objective(self):
        ref = self.image.find("ObjectiveSettings/ObjectiveRef") if self.image is not None else None
        objs = self.by_id.get("Objective", {})
        if ref is not None and ref.get("Id") in objs:
            return objs[ref.get("Id")]
        return next(iter(objs.values()), None)

    def microscope(self):
        ref = self.image.find("MicroscopeRef") if self.image is not None else None
        mics = self.by_id.get("Microscope", {})
        if ref is not None and ref.get("Id") in mics:
            return mics[ref.get("Id")]
        return next(iter(mics.values()), None)


# ---------------------------------------------------------------------------------------------------------------
# time stamps
# ---------------------------------------------------------------------------------------------------------------

def _ole_days(dt: datetime) -> float:
    return (dt - datetime(1899, 12, 30)).total_seconds() / 86400.0


def _attachment_times(raw, n_t: int, acq: datetime | None) -> tuple[list, str]:
    """TimeStamps attachment values -> seconds from the first frame, and how they were read."""
    ts = np.asarray(raw, dtype=float).ravel()
    if n_t < 2 or len(ts) != n_t or not np.all(np.isfinite(ts)):
        return [], ""
    if acq is not None and abs(ts[0] - _ole_days(acq)) < 2.0:
        rel = np.round((ts - ts[0]) * 86400.0, 6)   # an OLE date (days) resolves ~1 µs
        how = "TimeStamps attachment (OLE dates in days, matching the acquisition date) -> s"
    else:
        rel = ts - ts[0]
        how = "TimeStamps attachment (seconds)"
    return [float(v) for v in rel], how


# ---------------------------------------------------------------------------------------------------------------
# the adapter
# ---------------------------------------------------------------------------------------------------------------

def _entry_dims(e) -> tuple[dict, dict]:
    return dict(zip(e.dims, e.start)), dict(zip(e.dims, e.shape))


def _assign_letters(dims_present: list[str]) -> tuple[dict, list]:
    """CZI dims (size > 1, without X Y S) -> viewer letters; notes for the non-obvious ones."""
    used, letters, notes = set(), {}, []
    for d in dims_present:
        letter, label = _CZI_DIM.get(d, ("Q", f"'{d}'"))
        if letter in used:
            letter = next((x for x in _SPARE if x not in used), "Q")
        used.add(letter)
        letters[d] = letter
        if d not in "TZC":
            notes.append(f"CZI dimension {d} ({label}) is axis {letter}")
    return letters, notes


def open_czi(path, *, mosaic: str = "auto") -> FormatInfo:
    """Describe a CZI file; pixel data are read later, one plane at a time.

    mosaic: 'auto' (stitch unless a stitched plane exceeds MAX_STITCHED_PLANE_BYTES), 'stitch' or 'tiles'.
    """
    import czifile
    from czifile import CziFile, CziImage

    if mosaic not in ("auto", "stitch", "tiles"):
        raise ValueError(f"mosaic must be 'auto', 'stitch' or 'tiles', not {mosaic!r}")
    info = FormatInfo(kind=KIND)
    log = logging.getLogger("czifile")
    cap = _LogCapture()
    log.addHandler(cap)
    czi = None
    try:
        czi = CziFile(os.fspath(path), squeeze=False)
        lock = threading.RLock()
        hdr = czi.header
        info.version = f"ZISRAW {hdr.version[0]}.{hdr.version[1]}"
        if hdr.update_pending:
            info.warnings.append("the file header says an update is pending: the file may be incomplete")
        if hdr.file_part:
            info.warnings.append(f"this is part {hdr.file_part} of a multi-file CZI (only its own subblocks are "
                                 "read)")
        info.properties.update({"File GUID": str(hdr.file_guid), "Primary file GUID": str(hdr.primary_file_guid),
                                "ZISRAW version": f"{hdr.version[0]}.{hdr.version[1]}",
                                "czifile version": czifile.__version__})

        root = None
        try:
            root = czi.xml_element
        except (ET.ParseError, UnicodeDecodeError, ValueError) as exc:
            info.warnings.append(f"metadata XML could not be parsed: {exc}")
        if root is None:
            info.warnings.append("no metadata XML: no calibration, channel names or instrument data")
        else:
            seg = czi.metadata_segment
            info.metadata.append(f"ZISRAW metadata XML ({(seg.xml_size if seg else 0) / 1024:.0f} kB)")
        meta = _Meta(root)
        info.software = meta.software

        directory = czi.subblock_directory
        info.metadata.append(f"subblock directory ({len(directory)} subblocks)")
        attachments = []
        # without an attachment directory czifile would walk every segment of the file: skip that
        has_attachments = bool(hdr.attachment_directory_position)
        if has_attachments:
            try:
                attachments = [(a.name, str(a.content_file_type.value or a.content_file_type.name))
                               for a in czi.attachment_directory]
            except Exception as exc:  # noqa: BLE001
                info.warnings.append(f"attachment directory unreadable: {exc}")
        if attachments:
            info.metadata.append("attachments: " + ", ".join(f"{n} ({t})" for n, t in attachments))
        for i, (n, t) in enumerate(attachments):
            info.properties[f"Attachment[{i}]"] = f"{n} ({t})"

        # codecs needed
        import imagecodecs
        for comp in sorted({int(e.compression) for e in directory}):
            codec = _CODEC.get(comp)
            if codec and not getattr(getattr(imagecodecs, codec, None), "available", False):
                info.warnings.append(f"subblocks are compressed with {czifile.CziCompressionType(comp).name}, "
                                     f"but imagecodecs has no {codec} codec: planes cannot be decoded")
            if comp > 999:
                info.warnings.append(f"subblocks have system-specific RAW compression {comp}: read as raw pixels")

        # file-level properties (the series hold Information/Image, Instrument, Scaling, DisplaySetting)
        if meta.md is not None:
            if meta.info is not None:
                for c in meta.info:
                    if c.tag not in ("Image", "Instrument"):
                        _flatten(c, f"Information/{c.tag}", info.properties)
            rest = [c for c in meta.md if c.tag not in ("Information", "Scaling", "DisplaySetting")]
            rest.sort(key=lambda c: {"Experiment": 0, "CustomAttributes": 1, "HardwareSetting": 3}.get(c.tag, 2))
            for child in rest:   # the big HardwareSetting last, so the cap cuts it rather than the rest
                _flatten(child, child.tag, info.properties)

        # time stamps attachment (file level)
        ts_raw = None
        if any(n == "TimeStamps" for n, _ in attachments):
            try:
                ts_raw = czi.timestamps
            except Exception as exc:  # noqa: BLE001
                info.warnings.append(f"TimeStamps attachment unreadable: {exc}")
        if ts_raw is not None:
            info.metadata.append(f"time stamps ({len(ts_raw)})")

        if not directory:
            info.warnings.append("the file has no image subblocks")
        scenes = czi.scenes if directory else {}
        n_scenes = len(scenes)
        for key in list(scenes.keys()):
            try:
                spec = _series(czi, CziImage, scenes[key], key, n_scenes, meta, mosaic, ts_raw, lock, info)
            except Exception as exc:  # noqa: BLE001
                info.warnings.append(f"scene {key}: not readable ({type(exc).__name__}: {exc})")
                continue
            if spec is not None:
                info.series.append(spec)
    except Exception:
        if czi is not None:
            czi.close()
        raise
    finally:
        log.removeHandler(cap)
        for m in cap.messages:
            if m not in info.warnings:
                info.warnings.append(m)

    closed = []

    def close():
        if not closed:
            closed.append(True)
            with lock:
                czi.close()

    info.close = close
    return info


def _series(czi, CziImage, im, key: int, n_scenes: int, meta: _Meta, mosaic: str, ts_raw, lock, info):
    pt = im.pixeltype
    dtype = np.dtype(pt.dtype)
    if dtype.kind not in "buif":
        info.warnings.append(f"scene {key}: {pt.name} pixels ({dtype}) are not supported; skipped")
        return None
    dtype = dtype.newbyteorder("=")
    samples = int(pt.samples)
    entries = im.directory_entries
    notes, warns = [], []

    types = sorted({e.pixel_type.name for e in entries})
    if len(types) > 1:
        warns.append(f"subblocks have pixel types {', '.join(types)}; all planes are converted to {pt.name}")

    raw_dims = list(im.dims)                      # file order, not squeezed: e.g. B C Z Y X S
    raw_start = dict(zip(raw_dims, im.start))
    raw_size = dict(im.sizes)
    nonsp = [d for d in raw_dims if d not in ("Y", "X", "S")]
    bx, by, bw, bh = im.bbox

    # mosaic tiles
    m_set = sorted({e.mosaic_index for e in entries if e.mosaic_index >= 0})
    n_tiles = len(m_set)
    stitched_bytes = bw * bh * samples * dtype.itemsize
    tiles = False
    if n_tiles > 1:
        if mosaic == "tiles" or (mosaic == "auto" and stitched_bytes > MAX_STITCHED_PLANE_BYTES):
            tiles = True
    m_pos = {m: i for i, m in enumerate(m_set)}

    # plane index: absolute coordinates of the non-spatial dims (+ tile) -> subblocks
    index: dict[tuple, list] = {}
    tile_box: dict[int, list] = {}
    chunked = False
    for e in entries:
        st, sz = _entry_dims(e)
        ranges = []
        for d in nonsp:
            s0, n = int(st.get(d, raw_start[d])), max(1, int(sz.get(d, 1)))
            chunked |= n > 1
            ranges.append(range(s0, s0 + n))
        tkey = (m_pos.get(e.mosaic_index, 0),) if tiles else ()
        for combo in itertools.product(*ranges):
            index.setdefault(tuple(combo) + tkey, []).append(e)
        if tiles:
            x0, y0 = int(st.get("X", 0)), int(st.get("Y", 0))
            x1, y1 = x0 + int(sz.get("X", 0)), y0 + int(sz.get("Y", 0))
            b = tile_box.setdefault(m_pos[e.mosaic_index], [x0, y0, x1, y1])
            b[:] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]

    # axes
    present = [d for d in nonsp if raw_size[d] > 1]
    letters, dim_notes = _assign_letters(present)
    notes += dim_notes
    axes_list = [(letters[d], d) for d in present]
    if tiles:
        axes_list.append(("R", "M"))
    if samples > 1:
        axes_list.append(("S", "S"))
    axes_list.sort(key=lambda a: _RANK.get(a[0], 5))
    if tiles:
        ny = max(b[3] - b[1] for b in tile_box.values())
        nx = max(b[2] - b[0] for b in tile_box.values())
    else:
        ny, nx = bh, bw
    sizes = {"M": n_tiles, "S": samples, **raw_size}
    shape = tuple(sizes[d] for _, d in axes_list) + (ny, nx)
    axes = "".join(a for a, _ in axes_list) + "YX"

    expected = math.prod(raw_size[d] for d in nonsp) * (n_tiles if tiles else 1)
    if len(index) < expected:
        notes.append(f"{expected - len(index)} of {expected} planes have no subblocks (read as 0)")
    if chunked:
        notes.append("subblocks hold several planes (e.g. T-chunked line scans); each plane is cut from its "
                     "subblock")
        with lock:
            if czi.maxcache in (None, 0):
                czi.maxcache = 16      # keep decoded multi-plane subblocks for the neighbouring planes
    roi_full = (bx, by, bw, bh)

    def read_plane(idx, _axes=tuple(axes_list)):
        idx = tuple(int(i) for i in idx)
        if len(idx) != len(_axes):
            raise IndexError(f"{len(idx)} indices for axes {axes}")
        coord = {d: raw_start[d] for d in nonsp}
        sample, tile = 0, 0
        for (letter, d), i in zip(_axes, idx):
            n = sizes[d]
            if not 0 <= i < n:
                raise IndexError(f"index {i} out of range for axis {letter} of size {n}")
            if d == "S":
                sample = i
            elif d == "M":
                tile = i
            else:
                coord[d] = raw_start[d] + i
        k = tuple(coord[d] for d in nonsp) + ((tile,) if tiles else ())
        ents = index.get(k)
        if not ents:
            return np.zeros((ny, nx), dtype)
        if tiles:
            b = tile_box[tile]
            roi = (b[0], b[1], b[2] - b[0], b[3] - b[1])
        else:
            roi = roi_full
        with lock:
            view = CziImage(czi, tuple(ents), name=f"scene {key} plane {k}", squeeze=False, roi=roi,
                            pixeltype=pt)
            arr = view.asarray(fillvalue=0)
            vdims, vstart = view.dims, view.start
        sel = []
        for d, s0 in zip(vdims, vstart):
            if d in ("Y", "X"):
                sel.append(slice(None))
            elif d == "S":
                sel.append(sample)
            else:
                sel.append(coord.get(d, s0) - s0)
        plane = arr[tuple(sel)]
        if vdims.index("X") < vdims.index("Y"):
            plane = plane.T
        if plane.shape == (ny, nx):
            return np.ascontiguousarray(plane).astype(dtype, copy=False)
        out = np.zeros((ny, nx), dtype)       # a tile smaller than the largest tile (tile mode)
        h, w = plane.shape
        out[:h, :w] = plane
        return out

    read_plane.czi_axes = tuple(d for _, d in axes_list)   # for the check script: CZI dim per axis
    read_plane.czi_scene = key

    # calibration -------------------------------------------------------------------------------------------------
    px, py = meta.scale_um("X"), meta.scale_um("Y")
    if px is None or py is None:
        warns.append("no Scaling/Items/Distance X/Y in the metadata: pixel size unknown")
    dz = meta.scale_um("Z")
    zinc = meta.z_increment()
    nz = raw_size.get("Z", 1)
    if dz is not None:
        notes.append(f"z step {_g(dz)} µm = Scaling Distance Z ({meta.distance['Z'][0]} m)")
        if zinc and abs(abs(zinc) - dz) > 0.01 * dz:
            warns.append(f"Scaling Distance Z ({_g(dz)} µm) differs from Dimensions/Z Interval Increment "
                         f"({_g(zinc)} µm)")
    elif zinc:
        dz = abs(zinc)
        notes.append(f"z step {_g(dz)} µm from Information/Image/Dimensions/Z/Positions/Interval/Increment")
    elif nz > 1:
        dz = _focus_step(czi, index, nonsp, raw_start, nz, lock)
        if dz:
            notes.append(f"z step {_g(dz)} µm from the FocusPosition tags of the first and last z subblock "
                         f"(difference / {nz - 1})")
    if zinc is not None and zinc < 0 and nz > 1:
        notes.append("z positions decrease with the z index (Interval Increment < 0)")

    nt = raw_size.get("T", 1)
    timestamps, dt = [], None
    if nt > 1:
        timestamps, how = _attachment_times(ts_raw, nt, meta.date) if ts_raw is not None else ([], "")
        if ts_raw is not None and not timestamps:
            warns.append(f"TimeStamps attachment has {len(ts_raw)} values for {nt} time points: not used")
        if not timestamps and nt <= MAX_SUBBLOCK_TIMES:
            timestamps, how = _subblock_times(czi, index, nonsp, raw_start, nt, lock)
        if timestamps:
            notes.append(f"time stamps from the {how}")
        dt = meta.t_increment()
        if dt:
            notes.append(f"frame interval {_g(dt)} s = Information/Image/Dimensions/T/Positions/Interval/"
                         "Increment")
        elif len(timestamps) > 1 and timestamps[-1] > timestamps[0]:
            dt = (timestamps[-1] - timestamps[0]) / (len(timestamps) - 1)
            notes.append(f"frame interval {_g(dt)} s = mean time-stamp interval (last - first) / {nt - 1}")

    # channels ------------------------------------------------------------------------------------------------
    nc, c0 = raw_size.get("C", 1), raw_start.get("C", 0)
    channels = [meta.channel(c0 + i) for i in range(nc)]
    if meta.channels and c0 + nc > len(meta.channels):
        warns.append(f"{len(meta.channels)} channels in the metadata for C {c0}..{c0 + nc - 1}")
    if nz > 1:
        for i, ch in enumerate(channels):
            mode = meta.z_mode.get(ch["name"])
            if mode:
                what = ("acquired at the centre z position only; that image is repeated in all "
                        f"{nz} z planes" if mode == "NoFillWithCenter" else "not acquired as a z-stack")
                notes.append(f"channel {i + 1} ({ch['name']}): {what} (Experiment ZStackSetup track "
                             f"ZStackMode '{mode}')")

    # name, meta ------------------------------------------------------------------------------------------------
    sc = meta.scenes.get(key)
    if sc is None and n_scenes == 1 and len(meta.scenes) == 1:
        sc = next(iter(meta.scenes.values()))
    sname = (sc.get("Name", "") if sc is not None else "").strip()
    well = sc.find("Shape") if sc is not None else None
    wname = (well.get("Name", "") if well is not None else "").strip()
    name = sname or (f"Scene {key}" if n_scenes > 1 else "")
    if wname and wname != name:
        name = f"{name} ({wname})" if name else wname

    m: dict[str, str] = {}
    if meta.date_text:
        m["Creation Date"] = meta.date_text
    obj = meta.objective()
    if obj is not None:
        for label, val in (("ObjectiveID", obj.get("Name", "") or _text(obj, "Manufacturer/Model")),
                           ("ObjectiveNA", _text(obj, "LensNA")),
                           ("ObjectiveImmersion", _text(obj, "Immersion")),
                           ("Magnification", _text(obj, "NominalMagnification"))):
            if val:
                m[label] = val
    medium = _text(meta.image, "ObjectiveSettings/Medium") if meta.image is not None else ""
    if medium:
        m["Immersion medium"] = medium
    mic = meta.microscope()
    if mic is not None:
        m["Microscope"] = " ".join(t for t in (mic.get("Name", ""), f"({_text(mic, 'Type')})"
                                               if _text(mic, "Type") else "") if t)
    if meta.software:
        m["Software"] = meta.software
    ch0 = meta.channels[c0] if c0 < len(meta.channels) else None
    if ch0 is not None:
        lsi = ch0.find("LaserScanInfo")
        if lsi is not None:
            zoom = _text(lsi, "ZoomX")
            if zoom:
                m["Zoom"] = zoom
            for tag, label in (("PixelTime", "Pixel dwell"), ("LineTime", "Line time"), ("FrameTime", "Frame time")):
                v = _num(_text(lsi, tag))
                if v:
                    m[label] = f"{_g(v * 1e6, 4)} µs" if v < 1e-3 else f"{_g(v * 1e3, 4)} ms" if v < 1 \
                        else f"{_g(v, 4)} s"
            for tag, label in (("Averaging", "Averaging"), ("ScanningMode", "Scan mode"),
                               ("ScanDirection", "Scan direction")):
                if _text(lsi, tag):
                    m[label] = _text(lsi, tag)
    for i in range(nc):
        line = meta.channel_line(c0 + i)
        if line:
            cname = channels[i]["name"] or f"C{i + 1}"
            m[f"Channel {i + 1} ({cname})" if nc > 1 else f"Channel ({cname})"] = _short(line)
    bits = _text(meta.image, "ComponentBitCount") if meta.image is not None else ""
    m["Pixel type"] = (pt.name.title() if pt.name.startswith("GRAY") else pt.name) + (
        f", {bits} bits used" if bits else "")
    comps = sorted({e.compression.name for e in entries})
    m["Compression"] = ", ".join(comps)
    if sc is not None:
        m["Scene"] = f"{sname or key} (S index {key})"
        cp = _text(sc, "CenterPosition")
        if cp:
            m["Scene center (stage)"] = f"{cp} µm"
    if well is not None and wname:
        row, col = _text(well, "RowIndex"), _text(well, "ColumnIndex")
        m["Well"] = wname + (f" (row {row}, column {col})" if row or col else "")
    if n_tiles > 1:
        m["Mosaic"] = (f"{n_tiles} tiles, kept as axis R" if tiles else
                       f"{n_tiles} tiles, stitched at their stored positions")

    if n_tiles > 1:
        if tiles:
            notes.append(f"mosaic of {n_tiles} tiles kept as axis R (tile planes {ny} x {nx} px, smaller tiles "
                         "padded with 0 at the bottom/right)" + (
                             f"; stitched it would be {bw} x {bh} px ({stitched_bytes / 2**30:.1f} GiB per plane)"
                             if mosaic == "auto" else ""))
        else:
            notes.append(f"mosaic of {n_tiles} tiles stitched by czifile: tiles copied to their stored pixel "
                         "positions in tile order (no blending; later tiles overwrite overlaps; uncovered "
                         "pixels 0)")
    try:
        levels = len(im.levels)
    except Exception:  # noqa: BLE001
        levels = 1
    if levels > 1:
        notes.append(f"pyramid with {levels} levels: full resolution only")
    if im.is_upsampled:
        notes.append("subblocks are stored sub-sampled (e.g. Airyscan fast mode); czifile repeats pixels to the "
                     "logical size")
    if im.is_downsampled:
        notes.append("subblocks are stored above the logical resolution (e.g. PALM); czifile resamples them "
                     "(nearest neighbour) to the logical size")
    if stitched_bytes > MAX_STITCHED_PLANE_BYTES and not tiles:
        warns.append(f"one plane is {bw} x {bh} px ({stitched_bytes / 2**30:.1f} GiB)")
    if samples > 1:
        notes.append(f"{pt.name}: samples in R, G, B{', A' if samples == 4 else ''} order (czifile converts "
                     "from BGR)")

    # series properties ----------------------------------------------------------------------------------------
    props: dict[str, str] = {
        "czifile dims": " ".join(f"{d}{raw_size[d]}" for d in raw_dims),
        "czifile start": " ".join(f"{d}{raw_start[d]}" for d in raw_dims),
        "Bounding box (px)": f"x {bx}, y {by}, {bw} x {bh}",
        "Subblocks": str(len(entries)),
        "Pixel type": pt.name,
        "Compression": ", ".join(comps),
    }
    if tiles:
        for t, b in sorted(tile_box.items()):
            if len(props) < 200:
                props[f"Tile {t} (M {m_set[t]}) box (px)"] = f"x {b[0]}, y {b[1]}, {b[2] - b[0]} x {b[3] - b[1]}"
    if meta.image is not None:
        def skip_scenes(el):
            return el.tag == "Scenes"
        _flatten(meta.image, "Information/Image", props, skip=skip_scenes)
        if sc is not None:
            _flatten(sc, "Information/Image/Dimensions/S/Scenes/Scene", props)
    for el, p in ((meta.scaling, "Scaling"), (meta.display, "DisplaySetting"),
                  (meta.instrument, "Information/Instrument")):
        _flatten(el, p, props)

    cache = not (all(int(e.compression) == 0 for e in entries) and n_tiles <= 1 and not chunked
                 and not im.is_upsampled and not im.is_downsampled
                 and all(len(v) == 1 for v in index.values()))
    for w in warns:
        info.warnings.append(f"{name or f'scene {key}'}: {w}")
    return SeriesSpec(name=name, axes=axes, shape=shape, dtype=dtype, read_plane=read_plane, cache=cache,
                      px=px, py=py, dz=dz, dt=dt, timestamps=timestamps, channels=channels,
                      date=meta.date_iso, meta=m, properties=props, rgb=samples > 1, notes=notes)


def _first_plane_entry(index, nonsp, raw_start, dim, value):
    """The subblock of the plane with `dim` = value and every other dim at its start (or the first that has it)."""
    k = tuple(value if d == dim else raw_start[d] for d in nonsp)
    ents = index.get(k) or index.get(k + (0,))
    if ents:
        return ents[0]
    pos = nonsp.index(dim)
    for kk, ents in index.items():
        if kk[pos] == value:
            return ents[0]
    return None


def _subblock_times(czi, index, nonsp, raw_start, nt, lock) -> tuple[list, str]:
    t0 = raw_start["T"]
    stamps = []
    with lock, warnings.catch_warnings():
        warnings.simplefilter("ignore")      # numpy's time-zone UserWarning on odd date strings
        for t in range(nt):
            e = _first_plane_entry(index, nonsp, raw_start, "T", t0 + t)
            if e is None or dict(zip(e.dims, e.shape)).get("T", 1) > 1:
                return [], ""    # a subblock holding several time points has one tag for all of them
            try:
                seg = e.read_segment_data(czi)
                stamps.append(seg.datetime)
            except Exception:  # noqa: BLE001
                return [], ""
    if any(s is None for s in stamps):
        return [], ""
    rel = [(s - stamps[0]) / np.timedelta64(1, "ns") * 1e-9 for s in stamps]
    if len(set(rel)) < 2:
        return [], ""
    return [float(v) for v in rel], "AcquisitionTime tags of the first subblock of each time point"


def _focus_step(czi, index, nonsp, raw_start, nz, lock) -> float | None:
    z0 = raw_start["Z"]
    vals = []
    with lock:
        for z in (z0, z0 + nz - 1):
            e = _first_plane_entry(index, nonsp, raw_start, "Z", z)
            if e is None:
                return None
            try:
                md = e.read_segment_data(czi).metadata()
                v = _num(_text(ET.fromstring(md), "Tags/FocusPosition")) if md else None
            except Exception:  # noqa: BLE001
                v = None
            if v is None:
                return None
            vals.append(v)
    step = abs(vals[1] - vals[0]) / (nz - 1)
    return step if step > 0 else None
