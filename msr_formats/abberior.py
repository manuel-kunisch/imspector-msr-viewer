"""Abberior Imspector OBF / MSR files (b'OMAS_BF\\n\\xff\\xff') as FormatInfo, via obffile.

obffile (Christoph Gohlke, BSD-3, pinned to 2026.10.20) parses the file header, the stack headers and footers
(the documented, public ObfFile / ObfStack.header / ObfStack.footer fields).  It reads pixels only as a whole
stack (ObfStack.asarray), so planes are read here from the layout the format documents
(https://imspectordocs.readthedocs.io/en/latest/fileformat.html):

* uncompressed, contiguous stack: np.memmap (SeriesSpec.source, cache=False)
* uncompressed, interleaved (format v6 chunk positions) or truncated: read_plane over the file fragments
* zlib: read_plane; decompression restarts at the zlib full-flush points the writer stores (raw deflate,
  flush_positions[k] = start of uncompressed byte (k + 1) * flush_block_size, checked once per stack against a
  sequential decode), else continues the previous decode or a saved decoder state (checkpoint); cache=True

Every stack is one series.  Axes: OBF dimension 0 is the fastest (X), dimension 1 the rows (Y); the higher
dimensions are mapped from their label and SI unit (Z, T, C, E, H, R, else Q); size-1 dimensions above Y are
dropped.  An OME-XML ModuloAlongT of type 'tile' (Stedycon tile scans) splits T into T (outer) and R (tiles,
inner); tiles are not stitched.

Calibration: pixel size of an axis = |length| / res, for every axis.  The OBF documentation gives the centre of
pixel k on axis i as off[i] + (0.5 + k) * len[i] / res[i]; Bio-Formats' OBFReader and obffile's coords do the
same, and the Stedycon sample agrees (z: length 0.5 µm, 2 planes, OME plane PositionZ -0.125 / +0.125 µm,
session 'slicing_distance_in_um' 0.25).  Lengths are metres (seconds for time axes) as obffile and Bio-Formats
assume; an SI scale factor other than 1 is reported, not applied.  Axis column positions, when stored, win.
"""
from __future__ import annotations

import bisect
import json
import logging
import math
import os
import re
import sys
import threading
import xml.etree.ElementTree as ET
import zlib

import numpy as np

from ._spec import FormatInfo, SeriesSpec

import obffile  # noqa: E402

log = logging.getLogger(__name__)

OBF_MAGIC = b"OMAS_BF\n\xff\xff"
MAX_PROPS = 3000
_UM = {"m": 1e6, "mm": 1e3, "µm": 1.0, "um": 1.0, "nm": 1e-3, "pm": 1e-6, "å": 1e-4}
_S = {"s": 1.0, "ms": 1e-3, "µs": 1e-6, "us": 1e-6, "ns": 1e-9, "min": 60.0, "h": 3600.0}


def is_obf(path) -> bool:
    """True if the file starts with the OBF magic (OBF and Abberior .msr; not LaVision ImSpector .msr)."""
    try:
        with open(os.fspath(path), "rb") as fh:
            return fh.read(10) == OBF_MAGIC
    except OSError:
        return False


# -----------------------------------------------------------------------------
# small helpers
# -----------------------------------------------------------------------------

def _short(value, limit: int = 300) -> str:
    if isinstance(value, (bytes, bytearray)):
        return f"{len(value)} bytes"
    if isinstance(value, (list, tuple, np.ndarray)) and len(value) > 16:
        return f"{len(value)} values"
    if isinstance(value, float):
        text = f"{value:.10g}"
    else:
        text = str(value)
    return text if len(text) <= limit else text[:limit] + " …"


def _put(out: dict, key: str, value, limit: int = MAX_PROPS) -> bool:
    if len(out) >= limit:
        return False
    out[key] = _short(value)
    return True


def _flatten_json(obj, prefix: str, out: dict, limit: int = MAX_PROPS) -> None:
    if len(out) >= limit:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten_json(v, f"{prefix}/{k}" if prefix else str(k), out, limit)
    elif isinstance(obj, list) and obj and all(isinstance(v, (dict, list)) for v in obj):
        for i, v in enumerate(obj):
            _flatten_json(v, f"{prefix}[{i}]", out, limit)
    elif isinstance(obj, list):
        _put(out, prefix, ", ".join(_short(v, 40) for v in obj) if len(obj) <= 16 else obj, limit)
    else:
        _put(out, prefix, obj, limit)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _flatten_xml(el, prefix: str, out: dict, limit: int = MAX_PROPS) -> None:
    """Leaves of an XML tree as 'a/b[1]/c' -> text, attributes as 'a/b @attr'."""
    for k, v in el.attrib.items():
        if _local(k) in ("idx", "type", "size", "userbits", "oprop_version"):
            continue  # Imspector 'oprop' bookkeeping
        if not _put(out, f"{prefix} @{_local(k)}", v, limit):
            return
    counts: dict = {}
    names = [_local(c.tag) for c in el]
    for c, name in zip(el, names):
        i = counts[name] = counts.get(name, -1) + 1
        sub = f"{prefix}/{name}" + (f"[{i}]" if names.count(name) > 1 else "")
        text = (c.text or "").strip()
        if text and not len(c):
            if not _put(out, sub, text, limit):
                return
        _flatten_xml(c, sub, out, limit)


def _flatten_text(text: str, prefix: str, out: dict, limit: int = MAX_PROPS) -> str:
    """JSON, XML or plain text into out; returns what it was ('json', 'xml', 'text')."""
    s = (text or "").strip()
    if s[:1] in "{[":
        try:
            _flatten_json(json.loads(s), prefix, out, limit)
            return "json"
        except ValueError:
            pass
    if s.startswith("<"):
        try:
            root = ET.fromstring(s)
            _flatten_xml(root, prefix, out, limit)
            return "xml"
        except ET.ParseError:
            pass
    _put(out, prefix, s, limit)
    return "text"


def _num(text):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _um(value, unit) -> float | None:
    v = _num(value)
    f = _UM.get(str(unit or "").strip().replace("μ", "µ").lower() or "µm")
    return None if v is None or f is None else v * f


def _seconds(value, unit) -> float | None:
    v = _num(value)
    f = _S.get(str(unit or "s").strip().replace("μ", "µ").lower())
    return None if v is None or f is None else v * f


def _nm(meters) -> float | None:
    v = _num(meters)
    return round(v * 1e9, 3) if v and v > 0 else None


def _fmt(v, unit: str = "") -> str:
    return f"{v:.6g} {unit}".strip()


def _si_kind(si) -> str:
    """'m', 's', '' (none) or 'other' for an ObfSiUnit."""
    if si is None:
        return ""
    exps = {"m": si.meters, "kg": si.kilograms, "s": si.seconds, "A": si.amperes, "K": si.kelvin,
            "mol": si.moles, "cd": si.candela, "rad": si.radian, "sr": si.steradian}
    used = {k: v for k, v in exps.items() if v[0] != 0}
    if not used:
        return ""
    if len(used) == 1:
        (k, (num, den)), = used.items()
        if num == den or (den == 0 and num == 1):
            return k if k in ("m", "s") else "other"
    return "other"


# -----------------------------------------------------------------------------
# pixel access
# -----------------------------------------------------------------------------

class _FileIO:
    """One read-only handle, shared by all stacks, with a lock."""

    def __init__(self, path: str):
        self.fh = open(path, "rb")  # noqa: SIM115
        self.lock = threading.Lock()
        self.size = os.fstat(self.fh.fileno()).st_size

    def read_at(self, offset: int, n: int) -> bytes:
        with self.lock:
            self.fh.seek(offset)
            return self.fh.read(n)

    def close(self) -> None:
        with self.lock:
            self.fh.close()


class _Fragments:
    """A stack's data as one logical byte stream over its file fragments (interleaved v6 stacks)."""

    def __init__(self, io: _FileIO, frags: list):
        self.io = io
        self.frags = frags                      # [(logical start, file offset, length)], logical order
        self.starts = [f[0] for f in frags]
        self.total = frags[-1][0] + frags[-1][2] if frags else 0

    @classmethod
    def of(cls, io: _FileIO, hdr, ftr) -> "_Fragments":
        cp = list(ftr.chunk_positions or [])
        if not cp:
            return cls(io, [(0, hdr.data_pos, hdr.data_length)])
        # format v6, stacks written interleaved: the same splicing as the documented pseudo code / obffile
        end_disk = ftr.stack_end_used_disk or (hdr.data_pos + hdr.data_length)
        last_lo, last_fo = cp[-1]
        written = last_lo + (end_disk - hdr.data_pos - last_fo)
        frags, pos, idx, read_pos = [], 0, 0, hdr.data_pos
        while pos < written:
            n = written - pos
            nxt = read_pos + n
            if idx < len(cp):
                lo, fo = cp[idx]
                if pos + n > lo:
                    n = lo - pos
                    nxt = fo + hdr.data_pos
                    idx += 1
            if n > 0:
                frags.append((pos, read_pos, n))
            pos += max(n, 0)
            read_pos = nxt
        return cls(io, frags)

    def read(self, pos: int, n: int) -> bytes:
        """Up to n bytes from logical position pos (shorter at the end of the written data)."""
        out = []
        i = max(bisect.bisect_right(self.starts, pos) - 1, 0)
        while n > 0 and i < len(self.frags):
            lo, fpos, ln = self.frags[i]
            if pos >= lo + ln:
                i += 1
                continue
            k = min(lo + ln - pos, n)
            data = self.io.read_at(fpos + pos - lo, k)
            out.append(data)
            pos += len(data)
            n -= len(data)
            if len(data) < k:
                break
            i += 1
        return b"".join(out)


class _ZlibStream:
    """Random access to a zlib stack: full-flush points, a running decoder and decoder checkpoints."""

    BLOCK = 1 << 20

    def __init__(self, raw: _Fragments, flush_block: int | None, flush_positions, plane_nbytes: int,
                 total_nbytes: int, name: str):
        self.raw = raw
        self.name = name
        self.total = total_nbytes
        self.lock = threading.Lock()
        self._flush_block = int(flush_block or 0)
        self._flush_pos = [int(p) for p in (flush_positions or [])]
        self.flush: list | None = None          # [(uncompressed offset, logical compressed offset)], None = unchecked
        self.ckpt_u: list = []                  # checkpoint offsets (sorted), states in self.ckpt
        self.ckpt: dict = {}
        self.live = None                        # (decoder, next compressed pos, pending input, output pos)
        step = max(plane_nbytes, 1)
        self.ckpt_every = step * max(1, math.ceil((16 << 20) / step))  # a whole number of planes, >= 16 MB
        self.max_ckpt = 1024
        self.flush_ok: bool | None = None

    # -- flush points ---------------------------------------------------------
    def _check_flush(self) -> None:
        """Which uncompressed offset flush_positions[k] starts: (k + 1) * block (as written by Imspector and
        Stedycon) or k * block; decided once by comparing a raw-deflate restart with a sequential decode."""
        self.flush = []
        b, fp = self._flush_block, self._flush_pos
        if b <= 0 or not fp or self.total <= b:
            self.flush_ok = False
            return
        probe = 256
        try:
            ref = self._decode(self._start(0), b, min(probe, self.total - b), checkpoints=False)[0]
        except zlib.error:
            self.flush_ok = False
            return
        for first in (1, 0):                    # flush_positions[k] <-> (k + first) * block
            k = 1 - first                       # the entry that should start at uncompressed offset b
            if k >= len(fp):
                continue
            try:
                d = zlib.decompressobj(-15)
                got = d.decompress(self.raw.read(fp[k], 1 << 16), len(ref))
            except zlib.error:
                continue
            if got == ref:
                self.flush = [((k + first) * b, c) for k, c in enumerate(fp) if (k + first) * b < self.total]
                self.flush_ok = True
                return
        self.flush_ok = False
        log.warning("%s: zlib flush points not usable; decoding sequentially", self.name)

    # -- decoding -------------------------------------------------------------
    def _start(self, u: int):
        """Best decoder state at or before uncompressed offset u."""
        best_u, state = 0, None
        if self.flush:
            i = bisect.bisect_right([f[0] for f in self.flush], u) - 1
            if i >= 0:
                best_u = self.flush[i][0]
                state = ("raw", self.flush[i][1])
        j = bisect.bisect_right(self.ckpt_u, u) - 1
        if j >= 0 and self.ckpt_u[j] > best_u:
            best_u = self.ckpt_u[j]
            state = ("ckpt", best_u)
        if self.live is not None and best_u <= self.live[3] <= u:
            return self.live
        if state is None:
            return (zlib.decompressobj(), 0, b"", 0)
        if state[0] == "raw":
            return (zlib.decompressobj(-15), state[1], b"", best_u)
        d, c = self.ckpt[state[1]]
        return (d.copy(), c, b"", best_u)

    def _decode(self, state, u: int, n: int, checkpoints: bool = True):
        d, comp, pending, out = state
        parts, got = [], 0
        stall = 0
        while out < u + n:
            if not pending:
                pending = self.raw.read(comp, self.BLOCK)
                comp += len(pending)
                if not pending:
                    break                                       # end of the written data
            want = (u - out) if out < u else (u + n - out)
            if checkpoints:
                nxt = (out // self.ckpt_every + 1) * self.ckpt_every
                want = min(want, nxt - out)
            want = max(1, min(want, 64 << 20))
            o = d.decompress(pending, want)
            pending = d.unconsumed_tail
            if out >= u:
                parts.append(o)
                got += len(o)
            out += len(o)
            if checkpoints and out % self.ckpt_every == 0 and out not in self.ckpt and len(self.ckpt) < self.max_ckpt \
                    and not d.eof:
                self.ckpt[out] = (d.copy(), comp - len(pending))
                bisect.insort(self.ckpt_u, out)
            if d.eof:
                break
            stall = stall + 1 if not o else 0
            if stall > 4 and pending:
                break
        return b"".join(parts), (d, comp, pending, out)

    def read(self, u: int, n: int) -> bytes:
        with self.lock:
            if self.flush is None:
                self._check_flush()
            state = self._start(u)
            try:
                data, self.live = self._decode(state, u, n, checkpoints=not self.flush_ok)
            except zlib.error as exc:
                if not self.flush:
                    raise OSError(f"{self.name}: corrupt zlib data ({exc})") from exc
                log.warning("%s: restart at a flush point failed (%s); decoding sequentially", self.name, exc)
                self.flush, self.flush_ok, self.live = [], False, None
                data, self.live = self._decode(self._start(u), u, n)
        if len(data) < n:
            data += bytes(n - len(data))  # truncated stack: the rest is zero by convention
        return data


# -----------------------------------------------------------------------------
# OME-XML
# -----------------------------------------------------------------------------

def _ome_images(xml: str, warnings: list) -> list:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        warnings.append(f"OME-XML could not be parsed: {exc}")
        return []
    modulo = {}
    for el in root.iter():
        if _local(el.tag) == "XMLAnnotation":
            for m in el.iter():
                if _local(m.tag) == "ModuloAlongT":
                    modulo[el.get("ID")] = dict(m.attrib)
    objectives = {el.get("ID"): el for el in root.iter() if _local(el.tag) == "Objective"}
    images = []
    for img in (c for c in root if _local(c.tag) == "Image"):
        pix = next((c for c in img if _local(c.tag) == "Pixels"), None)
        if pix is None:
            continue
        date = next((c for c in img if _local(c.tag) == "AcquisitionDate"), None)
        d = {"name": img.get("Name", ""), "date": (date.text or "").strip() if date is not None else "",
             "pixels": dict(pix.attrib), "channels": [dict(c.attrib) for c in pix if _local(c.tag) == "Channel"],
             "planes": [], "modulo_t": None, "objective": None, "element": img}
        for pl in (c for c in pix if _local(c.tag) == "Plane"):
            d["planes"].append({
                "t": int(pl.get("TheT", 0)), "z": int(pl.get("TheZ", 0)), "c": int(pl.get("TheC", 0)),
                "time": _seconds(pl.get("DeltaT"), pl.get("DeltaTUnit", "s")),
                "exposure": _seconds(pl.get("ExposureTime"), pl.get("ExposureTimeUnit", "s")),
                "x": _um(pl.get("PositionX"), pl.get("PositionXUnit", "m")),
                "y": _um(pl.get("PositionY"), pl.get("PositionYUnit", "m")),
                "zpos": _um(pl.get("PositionZ"), pl.get("PositionZUnit", "m"))})
        for ref in (c for c in img if _local(c.tag) == "AnnotationRef"):
            if ref.get("ID") in modulo:
                d["modulo_t"] = modulo[ref.get("ID")]
        settings = next((c for c in img if _local(c.tag) == "ObjectiveSettings"), None)
        if settings is not None and settings.get("ID") in objectives:
            d["objective"] = dict(objectives[settings.get("ID")].attrib)
        images.append(d)
    return images


def _ome_image_props(d: dict, out: dict) -> None:
    img = d["element"]
    for k, v in img.attrib.items():
        _put(out, f"OME Image {k}", v)
    for c in img:
        name = _local(c.tag)
        if name == "Pixels":
            for k, v in c.attrib.items():
                _put(out, f"OME Pixels {k}", v)
            for i, ch in enumerate(x for x in c if _local(x.tag) == "Channel"):
                for k, v in ch.attrib.items():
                    _put(out, f"OME Channel[{i}] {k}", v)
        elif name not in ("AnnotationRef",) and (c.text or "").strip():
            _put(out, f"OME Image {name}", c.text.strip())


# -----------------------------------------------------------------------------
# axes
# -----------------------------------------------------------------------------

def _letter(label: str, si: str, step: float | None) -> str:
    tokens = [t for t in re.split(r"[\s_:.\-/]+", label.strip().lower()) if t]
    last = tokens[-1] if tokens else ""
    if last == "z" or "focus" in tokens:
        return "Z"
    if last == "t" or "time" in tokens or "timeseries" in tokens:
        return "H" if si == "s" and step and step < 1e-6 else "T"
    if last in ("c", "ch", "channel", "channels") or "channel" in tokens:
        return "C"
    if any(t in tokens for t in ("lambda", "wavelength", "spectral", "spectrum")):
        return "E"
    if any(t in tokens for t in ("tile", "tiles", "position", "positions", "mosaic", "roi", "rois")):
        return "R"
    if any(t in tokens for t in ("tcspc", "lifetime", "flim", "gate", "gating")):
        return "H"
    if si == "s":
        return "H" if step and step < 1e-6 else "T"
    if si == "m" and last not in ("x", "y"):
        return "Z"
    return "Q"


# -----------------------------------------------------------------------------
# Stedycon / svi metadata
# -----------------------------------------------------------------------------

def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _stedycon(header_meta: dict) -> dict:
    """Parsed Stedycon JSON blocks of the file header (empty for Imspector files)."""
    out = {}
    for k, v in header_meta.items():
        if k.startswith("stedycon_"):
            j = _json(v)
            if j is not None:
                out[k[len("stedycon_"):]] = j
    return out


def _stack_meta(name: str, svi: dict | None, ome: dict | None, sted: dict,
                notes: list | None = None) -> tuple[dict, dict]:
    """(meta, channel) of one stack from its 'svi' tag, its OME Image and the Stedycon settings."""
    meta, ch = {}, {"name": name, "emission_nm": None, "excitation_nm": None, "color": ""}
    notes = notes if notes is not None else []
    if svi:
        if svi.get("microscopeType"):
            meta["Microscope"] = str(svi["microscopeType"])
        if svi.get("numericalAperture"):
            meta["NA"] = f"{svi['numericalAperture']:g}"
        is_sted = str(svi.get("microscopeType", "")).upper() == "STED"
        for key, label in (("excitationWavelength", "Excitation"), ("emissionWavelength", "Emission"),
                           ("depletionWavelength", "Depletion")):
            nm = _nm(svi.get(key))
            if nm and (label != "Depletion" or is_sted):
                meta[label] = f"{nm:g} nm"
        ch["excitation_nm"] = _nm(svi.get("excitationWavelength"))
        ch["emission_nm"] = _nm(svi.get("emissionWavelength"))
        dye = svi.get("dye") or {}
        if dye.get("name"):
            meta["Dye"] = str(dye["name"])
        if str(svi.get("microscopeType", "")).upper() == "STED" and dye.get("depletionPowerInPercent") is not None:
            meta["Depletion power"] = f"{dye['depletionPowerInPercent']:g} %"
        if svi.get("lensImmersionMediumRefractiveIndex"):
            meta["Immersion RI"] = f"{svi['lensImmersionMediumRefractiveIndex']:g}"
        if svi.get("embeddingMediumRefractiveIndex"):
            meta["Mounting medium RI"] = f"{svi['embeddingMediumRefractiveIndex']:g}"
        if svi.get("pinholeDiameter"):
            meta["Pinhole (sample plane)"] = _fmt(svi["pinholeDiameter"] * 1e6, "µm")
        gate = ((svi.get("stedPulseTimingParameters") or {}).get("gate") or {})
        if gate.get("width"):
            meta["Gate"] = f"{(gate.get('delay') or 0) * 1e9:g} ns + {gate['width'] * 1e9:g} ns"
    if ome:
        chans = ome["channels"]
        if chans:
            c0 = chans[0]
            if c0.get("AcquisitionMode"):
                meta["Acquisition mode"] = c0["AcquisitionMode"]
            ph = _um(c0.get("PinholeSize"), c0.get("PinholeSizeUnit", "µm"))
            if ph:
                meta["Pinhole"] = _fmt(ph, "µm")
            if c0.get("Name"):
                ch["name"] = c0["Name"]
            for key, k2 in (("EmissionWavelength", "emission_nm"), ("ExcitationWavelength", "excitation_nm")):
                if ch[k2] is None and c0.get(key):
                    v = _um(c0.get(key), c0.get(key + "Unit", "nm"))
                    ch[k2] = round(v * 1e3, 3) if v else None
        exp = next((p["exposure"] for p in ome["planes"] if p["exposure"]), None)
        if exp:
            meta["Frame time"] = _fmt(exp, "s")
        if ome.get("objective"):
            o = ome["objective"]
            if o.get("Model"):
                meta["Objective"] = o["Model"]
            if o.get("LensNA"):
                meta.setdefault("NA", o["LensNA"])
            if o.get("Immersion"):
                meta["Immersion"] = o["Immersion"]
    if sted:
        acq = (sted.get("sessionstring") or {}).get("acquisition_settings") or {}
        mag, na = acq.get("objectivemagnification"), acq.get("objectiveNA")
        if mag or na:
            meta.setdefault("Objective", " ".join(x for x in (f"{mag:g}x" if mag else "",
                                                               f"NA {na:g}" if na else "") if x))
        begin = sted.get("acquisition_begin") or {}
        step_name = name.rsplit(".", 1)[-1] if "." in name else ""
        if step_name.lower() == "raw" and name.count(".") >= 2:
            step_name = name.split(".")[-2]
        step = None
        for fs in begin.get("frameSteps") or []:
            if fs.get("name") == step_name:
                step = fs
                if fs.get("dwellTime"):
                    meta["Pixel dwell"] = _fmt(fs["dwellTime"] * 1e6, "µs")
                if fs.get("lineAccumulation"):
                    meta["Line accumulation"] = str(fs["lineAccumulation"])
        base = name.split(".")[0]
        dets = begin.get("detectorChannels") or []
        for det in dets:
            cmap = det.get("colormap") or []
            if det.get("name") == base and cmap and len(cmap[-1]) >= 4:
                r, g, b = (int(max(0, min(255, v))) for v in cmap[-1][1:4])
                ch["color"] = f"#{r:02x}{g:02x}{b:02x}"
                break
        # the detector of this dye in this frame step: gating on / off ('svi' records one gate for every stack)
        idx = (step or {}).get("detectorChannels")
        idx = idx if isinstance(idx, list) else range(len(dets))
        det = next((dets[i] for i in idx if isinstance(i, int) and 0 <= i < len(dets)
                    and dets[i].get("name") == base and not dets[i].get("isInternal")), None)
        if det is not None and det.get("gateEnable") is False:
            meta["Gate"] = "off"
        # the dye's own settings: its excitation laser and whether STED is on for it.  The 'svi' tag of the
        # Stedycon sample records 488 nm for every stack, also for STAR RED, which the session (dye list,
        # laser routing) excites at 640 nm: the dye list wins.
        dyes = (((sted.get("sessionstring") or {}).get("channel_settings") or {}).get("dye_list")) or []
        dye = next((d for d in dyes if isinstance(d, dict) and base in (d.get("display_name"), d.get("preset_name"))),
                   None)
        if dye is not None:
            ex = _num(dye.get("excitation_wavelength_in_nm"))
            if ex and ex > 0:
                if ch["excitation_nm"] and abs(ch["excitation_nm"] - ex) > 0.5:
                    notes.append(f"excitation {ex:g} nm from the Stedycon dye settings; the 'svi' tag says "
                                 f"{ch['excitation_nm']:g} nm")
                ch["excitation_nm"] = ex
                meta["Excitation"] = f"{ex:g} nm"
            if dye.get("STED_enabled") is False and "Depletion power" in meta:
                del meta["Depletion power"]
                meta["Depletion"] = "off for this dye"
    return meta, ch


# -----------------------------------------------------------------------------
# the adapter
# -----------------------------------------------------------------------------

def open_obf(path) -> FormatInfo:
    """Describe an Abberior OBF / MSR file; pixel data stay on disk."""
    path = os.fspath(path)
    obf = obffile.ObfFile(path, squeeze=False)
    io = None
    try:
        io = _FileIO(path)
        return _describe(path, obf, io)
    except Exception:
        obf.close()
        if io is not None:
            io.close()
        raise


def _describe(path: str, obf, io: _FileIO) -> FormatInfo:
    hdr = obf.header
    ext = os.path.splitext(path)[1].lower()
    info = FormatInfo(kind="Abberior Imspector MSR" if ext == ".msr" else "Abberior OBF")
    warnings, metadata = info.warnings, info.metadata
    metadata.append("OBF header")
    meta_tags = dict(hdr.metadata or {})
    ome_xml = meta_tags.get("ome_xml", "")
    images = _ome_images(ome_xml, warnings) if ome_xml else []
    if images:
        metadata.append("OME-XML")
    sted = _stedycon(meta_tags)
    if sted:
        metadata.append("Stedycon settings (JSON)")

    # file properties
    props = info.properties
    _put(props, "OBF format version", hdr.format_version)
    if hdr.description:
        _flatten_text(hdr.description, "OBF description", props)
    creator = ""
    if ome_xml:
        m = re.search(r"<OME\b[^>]*?\bCreator=\"([^\"]*)\"", ome_xml[:4000])
        creator = m.group(1) if m else ""
        if creator:
            _put(props, "OME Creator", creator)
    for k, v in meta_tags.items():
        if k == "ome_xml":
            _put(props, "OME-XML", f"{len(v)} characters")
        else:
            _flatten_text(v, k, props)

    try:
        stacks = list(obf.stacks)
    except obffile.ObfFileError as exc:
        warnings.append(f"stack list broken: {exc}")
        stacks = []
    versions = sorted({s.header.format_version for s in stacks})
    info.version = f"OBF file format {hdr.format_version}" + (
        f", stack format {'/'.join(map(str, versions))}" if versions else "")
    software = creator
    if not software:
        for k, v in meta_tags.items():
            if "version" in k.lower() and len(v) < 200:
                software = f"{k} {v}".strip()
                break
    info.software = software

    # OME images to stacks: in order when the names agree, else by name
    names = [s.name for s in stacks]
    if images and len(images) == len(stacks) and all(d["name"] in ("", n) for d, n in zip(images, names)):
        matched = list(images)
    else:
        pool = list(images)
        matched = []
        for n in names:
            d = next((x for x in pool if x["name"] == n), None)
            if d is not None:
                pool.remove(d)
            matched.append(d)
        if images and not any(matched):
            warnings.append("OME-XML images do not match the stacks by name; OME metadata not used")

    any_times = any_tiles = False
    for i, (st, ome) in enumerate(zip(stacks, matched)):
        try:
            spec = _series(path, io, i, st, ome, sted, warnings)
        except Exception as exc:  # one broken stack must not hide the others
            warnings.append(f"stack {i} ({st.name!r}): {type(exc).__name__}: {exc}")
            continue
        if spec is not None:
            any_times |= bool(spec.timestamps)
            any_tiles |= "R" in spec.axes
            info.series.append(spec)
    if any(st.footer.tag_dictionary for st in stacks):
        metadata.append("stack tag dictionaries (" + ", ".join(
            sorted({k for st in stacks for k in st.footer.tag_dictionary})) + ")")
    if any_times:
        metadata.append("time stamps (OME-XML DeltaT)")
    if any_tiles:
        metadata.append("tile positions (OME-XML)")
    if not info.series:
        warnings.append("no readable image stack")

    def close() -> None:
        obf.close()
        io.close()

    info.close = close
    return info


def _series(path: str, io: _FileIO, index: int, st, ome: dict | None, sted: dict, warnings: list):
    hdr, ftr = st.header, st.footer
    name = st.name
    rank = hdr.rank
    res = [int(r) for r in hdr.res]
    dtype = np.dtype(st.dtype)
    if dtype.kind not in "buif":
        warnings.append(f"stack {index} ({name!r}): {dtype} pixels are not supported; skipped")
        return None
    if hdr.compression_type not in (0, 1):
        warnings.append(f"stack {index} ({name!r}): compression type {hdr.compression_type} is not supported; "
                        "skipped")
        return None
    if rank < 1 or any(r <= 0 for r in res):
        warnings.append(f"stack {index} ({name!r}): empty (res {res}); skipped")
        return None
    # samples per pixel from the OMAS_DT flags (RGB 0x400, RGBA 0x800); obffile appends them as last dim 'S'
    spp = {0x400: 3, 0x800: 4}.get(hdr.data_type & ~0x40000000, 1)
    labels = list(ftr.labels) + [""] * (rank - len(ftr.labels))
    nx = res[0]
    ny = res[1] if rank > 1 else 1
    if ome:
        pix = ome["pixels"]
        if str(pix.get("SizeX")) != str(nx) or str(pix.get("SizeY")) != str(ny):
            warnings.append(f"stack {index} ({name!r}): OME-XML size {pix.get('SizeX')}x{pix.get('SizeY')} differs "
                            f"from the stack {nx}x{ny}; OME metadata not used")
            ome = None
    si = list(ftr.si_dimensions[:rank]) + [None] * max(0, rank - len(ftr.si_dimensions))
    si_kind = [_si_kind(s) for s in si]
    lengths = list(hdr.lengths) + [0.0] * (rank - len(hdr.lengths))
    offsets = list(hdr.offsets) + [0.0] * (rank - len(hdr.offsets))
    notes, props = [], {}

    def step_of(k):
        """|length| / res in SI units (m or s), from the column positions if stored."""
        pos = ftr.col_positions.get(k)
        if pos is not None and len(pos) > 1:
            d = np.diff(np.asarray(pos, dtype=np.float64))
            if np.all(np.isfinite(d)) and np.any(d != 0):
                if np.ptp(d) > 1e-3 * abs(np.median(d)):
                    notes.append(f"axis {labels[k] or k}: positions not evenly spaced (median step used)")
                return abs(float(np.median(d))), "column positions"
        if k < len(lengths) and lengths[k] and math.isfinite(lengths[k]):
            return abs(lengths[k]) / res[k], "length / res"
        return None, ""

    # higher dimensions -> letters (size-1 ones dropped)
    kept, used = [], set()
    for k in range(2, rank):
        if res[k] <= 1:
            continue
        step, _ = step_of(k)
        letter = _letter(labels[k], si_kind[k], step)
        if letter == "Q" and ome and not labels[k].strip().strip("0123456789"):
            # an unlabelled dimension ('' or a number, as Lightbox writes): the OME-XML says what it is when its
            # DimensionOrder (dimension k = k-th letter, e.g. XYZCT) and the size of that letter agree
            order = str(ome["pixels"].get("DimensionOrder", "")).upper()
            if k < len(order) and order[k] in "ZCT" and str(ome["pixels"].get(f"Size{order[k]}")) == str(res[k]):
                letter = order[k]
                notes.append(f"dimension {k} (unlabelled) is {letter}: OME-XML DimensionOrder {order}, "
                             f"Size{letter} {res[k]}")
        if letter in used:
            alt = next((a for a in "QAP" if a not in used), None)
            if alt is None:
                raise ValueError(f"too many unlabelled dimensions ({labels})")
            warnings.append(f"stack {index} ({name!r}): dimension {k} ({labels[k]!r}) taken as {alt} "
                            f"({letter} already used)")
            letter = alt
        used.add(letter)
        kept.append((k, letter))
    kept.reverse()  # slowest first

    # tile scans (Stedycon): OME ModuloAlongT type 'tile' -> T = (time, tile), tile fastest
    tiles = 0
    tk = next((k for k, a in kept if a == "T"), None)
    if ome and ome.get("modulo_t") and tk is not None:
        m = ome["modulo_t"]
        if str(m.get("Type", "")).lower() == "tile":
            try:
                start, end, stp = (float(m.get(x, d)) for x, d in (("Start", 0), ("End", 0), ("Step", 1)))
                n_tiles = int(round((end - start) / (stp or 1))) + 1
            except (TypeError, ValueError):
                n_tiles = 0
            if n_tiles > 1 and res[tk] % n_tiles == 0 and "R" not in used:
                tiles = n_tiles

    axes, shape, amap = "", [], []   # amap: per non-YX axis ('dim', k) / ('tout', k) / ('tin', k) / ('S',)
    for k, a in kept:
        if tiles and k == tk:
            axes += "TR"
            shape += [res[k] // tiles, tiles]
            amap += [("tout", k), ("tin", k)]
        else:
            axes += a
            shape.append(res[k])
            amap.append(("dim", k))
    if spp > 1:
        axes += "S"
        shape.append(spp)
        amap.append(("S",))
    axes += "YX"
    shape += [ny, nx]

    # calibration
    px = py = dz = dt = None
    prov = {}
    for k, attr in ((0, "px"), (1, "py")):
        if k >= rank:
            continue
        if si_kind[k] not in ("m", ""):
            notes.append(f"{'rows' if k else 'columns'} are '{labels[k]}' ({si[k]}), not a length")
            if k == 1:
                py = 0.0   # y is not a length (a line scan): no pixel size (None would mean 'as x')
            continue
        step, how = step_of(k)
        if step:
            v = step * 1e6
            if attr == "px":
                px = v
            else:
                py = v
            prov[attr] = f"|lengths[{k}]| / res[{k}] = {abs(lengths[k]):.6g} m / {res[k]}" \
                if how == "length / res" else f"column positions of dimension {k}"
    zk = next((k for k, a in kept if a == "Z"), None)
    if zk is not None and si_kind[zk] in ("m", ""):
        step, how = step_of(zk)
        if step:
            dz = step * 1e6
            prov["dz"] = (f"|lengths[{zk}]| / res[{zk}] = {abs(lengths[zk]):.6g} m / {res[zk]}"
                          if how == "length / res" else f"column positions of dimension {zk}")
    if tk is not None and si_kind[tk] in ("s", "") and not tiles:
        step, how = step_of(tk)
        if step:
            dt = step
            prov["dt"] = (f"|lengths[{tk}]| / res[{tk}] = {abs(lengths[tk]):.6g} s / {res[tk]}"
                          if how == "length / res" else f"column positions of dimension {tk}")
    for k in range(rank):
        if si[k] is not None and si[k].scale_factor not in (0.0, 1.0):
            notes.append(f"dimension {k} unit {si[k]} has scale factor {si[k].scale_factor:g} (not applied)")
        if lengths[k] < 0:
            notes.append(f"dimension {k} ({labels[k]}) has a negative length (counted downward)")

    # time stamps: OME planes, z = 0, c = 0, per T (of the time axis after the tile split)
    timestamps = []
    n_t = shape[axes.index("T")] if "T" in axes else 0
    if tk is not None and ftr.col_positions.get(tk) is not None and si_kind[tk] == "s" and not tiles:
        pos = np.asarray(ftr.col_positions[tk], dtype=np.float64)
        timestamps = [float(v - pos[0]) for v in pos]
    elif ome and n_t >= 2:
        per_t = {}
        for p in ome["planes"]:
            if p["z"] == 0 and p["c"] == 0 and p["time"] is not None:
                per_t.setdefault(p["t"], p["time"])
        stride = tiles or 1
        want = [t * stride for t in range(n_t)]
        if all(t in per_t for t in want):
            t0 = per_t[want[0]]
            timestamps = [per_t[t] - t0 for t in want]
    if dt is None and len(timestamps) >= 2:
        d = np.diff(timestamps)
        if np.all(np.isfinite(d)) and np.median(d) > 0:
            dt = float(np.median(d))
            prov["dt"] = "median difference of the time stamps (OME-XML Plane DeltaT, z = 0" + \
                         (", tile 0)" if tiles else ")")

    # cross-checks against OME-XML
    if ome:
        pix = ome["pixels"]
        opx = _um(pix.get("PhysicalSizeX"), pix.get("PhysicalSizeXUnit", "µm"))
        if opx and px and abs(opx - px) > 1e-3 * px:
            warnings.append(f"stack {index}: OME PhysicalSizeX {opx:.6g} µm differs from the header {px:.6g} µm")
        opz = _um(pix.get("PhysicalSizeZ"), pix.get("PhysicalSizeZUnit", "µm"))
        if dz and opz and zk is not None and abs(opz - dz) > 1e-3 * dz:
            total = abs(lengths[zk]) * 1e6
            if abs(opz - total) <= 1e-3 * total:
                notes.append(f"OME-XML PhysicalSizeZ ({opz:.6g} µm) is the z range; step = range / planes "
                             f"= {dz:.6g} µm")
            else:
                warnings.append(f"stack {index}: OME PhysicalSizeZ {opz:.6g} µm differs from the header step "
                                f"{dz:.6g} µm")
        if dz and zk is not None:
            zs = {}
            for p in ome["planes"]:
                if p["t"] == 0 and p["c"] == 0 and p["zpos"] is not None:
                    zs.setdefault(p["z"], p["zpos"])
            if len(zs) == res[zk] and len(zs) > 1:
                d = np.diff([zs[z] for z in sorted(zs)])
                step = float(np.median(np.abs(d)))
                if abs(step - dz) > 1e-3 * dz:
                    warnings.append(f"stack {index}: OME plane PositionZ step {step:.6g} µm differs from the "
                                    f"header step {dz:.6g} µm")
                else:
                    prov["dz"] += f" (OME plane PositionZ step {step:.6g} µm agrees)"
    if sted and dz:
        zst = ((sted.get("sessionstring") or {}).get("acquisition_queue") or {}).get("zstack") or {}
        sd = _num(zst.get("slicing_distance_in_um"))
        if sd and abs(sd - dz) > 1e-3 * dz:
            warnings.append(f"stack {index}: Stedycon slicing distance {sd:g} µm differs from the step {dz:.6g} µm")

    svi = _json(ftr.tag_dictionary.get("svi"))
    try:
        meta, ch = _stack_meta(name, svi if isinstance(svi, dict) else None, ome, sted, notes)
    except (TypeError, ValueError, AttributeError, KeyError, IndexError) as exc:
        # an unexpected value type in the svi / OME / Stedycon metadata must not hide the stack's pixels
        warnings.append(f"stack {index} ({name!r}): acquisition metadata not read ({type(exc).__name__}: {exc})")
        meta, ch = {}, {"name": name, "emission_nm": None, "excitation_nm": None, "color": ""}
    channels = [ch] if "C" not in axes else []
    if "C" in axes:
        ck = next(k for k, a in kept if a == "C")
        labs = ftr.col_labels.get(ck) or []
        channels = [{"name": labs[c] if c < len(labs) else "", "emission_nm": None, "excitation_nm": None,
                     "color": ""} for c in range(res[ck])]
    if tiles:
        notes.append(f"tile scan: {tiles} tiles as axis R (OME-XML ModuloAlongT type 'tile'), not stitched")
        tp = {}
        for p in (ome or {}).get("planes", []):
            if p["z"] == 0 and p["c"] == 0 and p["t"] < tiles and p["x"] is not None:
                tp[p["t"]] = (p["x"], p["y"])
        for r in sorted(tp):
            _put(props, f"tile {r} stage x, y (µm)", f"{tp[r][0]:.4f}, {tp[r][1]:.4f}")

    # series properties
    _put(props, "stack index", index)
    _put(props, "stack format version", hdr.format_version)
    _put(props, "dimensions (fastest first)", ", ".join(
        f"{labels[k] or k}: {res[k]} ({si[k] if si[k] is not None else '?'})" for k in range(rank)))
    _put(props, "lengths (SI)", ", ".join(f"{v:.10g}" for v in lengths[:rank]))
    _put(props, "offsets (SI)", ", ".join(f"{v:.10g}" for v in offsets[:rank]))
    _put(props, "data type flags", f"{hdr.data_type:#010x}")
    _put(props, "compression", {0: "none", 1: f"zlib (level {hdr.compression_level})"}.get(hdr.compression_type))
    if ftr.si_value is not None and str(ftr.si_value):
        _put(props, "pixel value unit", str(ftr.si_value))
    if ftr.num_flush_points:
        _put(props, "zlib flush points", f"{ftr.num_flush_points} every {ftr.flush_block_size} bytes")
    if ftr.num_chunk_positions:
        _put(props, "interleaved chunks", ftr.num_chunk_positions)
    expected = int(np.prod(res)) * spp
    if ftr.samples_written:
        _put(props, "samples written", ftr.samples_written)
        if ftr.samples_written < expected:
            notes.append(f"acquisition stopped early: {ftr.samples_written} of {expected} samples written "
                         "(the rest reads as 0)")
    elif hdr.compression_type == 0 and not ftr.chunk_positions and hdr.data_length < expected * dtype.itemsize:
        notes.append(f"stack data end after {hdr.data_length} of {expected * dtype.itemsize} bytes "
                     "(the rest reads as 0)")
    for key, how in prov.items():
        _put(props, f"calibration {key}", how)
    if hdr.description:
        _flatten_text(hdr.description, "description", props)
    if ftr.metadata:
        _flatten_text(ftr.metadata, "metadata", props)
    for k, v in ftr.tag_dictionary.items():
        _flatten_text(v, k, props)
    if ome:
        _ome_image_props(ome, props)
    if len(props) >= MAX_PROPS:
        notes.append(f"properties capped at {MAX_PROPS}")

    # pixel access
    itemsize = dtype.itemsize
    plane_nbytes = nx * ny * spp * itemsize
    total = expected * itemsize
    strides = {}
    acc = nx * ny * spp * itemsize
    for k in range(2, rank):
        strides[k] = acc
        acc *= res[k]
    le = dtype.newbyteorder("<") if dtype.itemsize > 1 else dtype
    source = read_plane = None
    cache = False
    contiguous = not ftr.chunk_positions
    if hdr.compression_type == 0 and contiguous and hdr.data_length >= total and hdr.data_pos + total <= io.size:
        raw = np.memmap(path, dtype=le, mode="r", offset=hdr.data_pos,
                        shape=tuple(reversed(res)) + ((spp,) if spp > 1 else ()))
        sel = []
        for k in range(rank - 1, 1, -1):
            sel.append(slice(None) if res[k] > 1 else 0)
        arr = raw[tuple(sel)] if sel else raw
        if tiles:
            pos = [k for k, _ in kept].index(tk)
            s = arr.shape
            arr = arr.reshape(s[:pos] + (s[pos] // tiles, tiles) + s[pos + 1:])
        if rank == 1:
            arr = arr.reshape(((1, nx, spp) if spp > 1 else (1, nx)))
        if spp > 1:
            arr = np.moveaxis(arr, -1, -3)
        if tuple(arr.shape) != tuple(shape):
            raise ValueError(f"memory map shape {arr.shape} != {tuple(shape)}")
        source = arr
        access = "memory-mapped"
    else:
        frags = _Fragments.of(io, hdr, ftr)
        if hdr.compression_type == 1:
            stream = _ZlibStream(frags, ftr.flush_block_size, ftr.flush_positions, plane_nbytes, total,
                                 f"stack {index} ({name})")

            def fetch(u, n, _s=stream):
                return _s.read(u, n)
            cache = True
            access = "zlib, plane by plane" + (" (flush points)" if ftr.num_flush_points else "")
        else:
            def fetch(u, n, _f=frags):
                data = _f.read(u, n)
                return data + bytes(n - len(data)) if len(data) < n else data
            access = "uncompressed fragments, plane by plane"

        def read_plane(idx, _amap=tuple(amap), _fetch=fetch, _strides=strides, _tiles=tiles, _shape=tuple(shape),
                       _le=le, _dtype=dtype, _ny=ny, _nx=nx, _spp=spp, _n=plane_nbytes):
            idx = tuple(int(i) for i in idx)
            if len(idx) != len(_amap):
                raise IndexError(f"plane index {idx} needs {len(_amap)} values")
            u, s, tout = 0, 0, {}
            for i, (m, v) in enumerate(zip(_amap, idx)):
                if not 0 <= v < _shape[i]:
                    raise IndexError(f"plane index {idx} out of range for shape {_shape}")
                if m[0] == "dim":
                    u += v * _strides[m[1]]
                elif m[0] == "tout":
                    tout[m[1]] = v * _tiles
                elif m[0] == "tin":
                    u += (tout.pop(m[1], 0) + v) * _strides[m[1]]
                else:
                    s = v
            a = np.frombuffer(_fetch(u, _n), dtype=_le)
            a = a.reshape((_ny, _nx, _spp))[:, :, s] if _spp > 1 else a.reshape(_ny, _nx)
            a = np.array(a, dtype=_dtype)  # writable, native byte order, contiguous
            return a

    _put(props, "pixel access", access)
    date = (ome or {}).get("date", "") if ome else ""
    return SeriesSpec(name=name, axes=axes, shape=tuple(shape), dtype=dtype, source=source, read_plane=read_plane,
                      cache=cache, px=px, py=py, dz=dz, dt=dt, timestamps=timestamps, channels=channels, date=date,
                      meta=meta, properties=props, rgb=spp > 1, notes=notes,
                      group="OBF")   # the stacks of a file are the detectors / channels of its measurements, as in
                                     # an .msr: same-sized ones can be shown together
