"""Nikon ND2 adapter: open_nd2(path) -> FormatInfo, built on the ``nd2`` package (pinned against nd2 0.12.1).

What it uses of nd2 (public API only):
    ND2File(path), .version, .is_legacy, .attributes, .experiment, .metadata, .text_info, .custom_data,
    .unstructured_metadata(include=...), .frame_metadata(seq), .read_frame(seq), .rois, .close().
Never to_dask / to_xarray / ome_metadata, so dask, xarray, ome_types and pydantic are not imported.

Layout of an ND2 file: a sequence of frames, one per combination of the experiment loops (NIS nesting order,
outermost first: e.g. TimeLoop / NETimeLoop -> T, XYPosLoop -> positions, ZStackLoop -> Z, CustomLoop -> Q).
Each frame holds every channel (C, interleaved) and, for colour cameras, the RGB components (S).
Colour (3-component) pixels are stored B, G, R: the NIS camera metadata names component 0 'Blue' (COLORREF
0xFF0000), and LIM's own limnd2 names the components Blue, Green, Red and reverses them when it exports RGB.
nd2 0.12.1 returns them in file order (and calls them Red, Green, Blue), so read_plane reverses S.
nd2's emission / excitation of RGB planes (420 / 515 / 590 nm) is nd2's own default, not file data: dropped.

Positions: by default every XY position becomes its own series (named after the NIS point name, or
'Position <n>').  open_nd2(path, positions="axis") keeps them as an 'R' axis of one series instead.
Nothing is stitched (NIS 'large images' are already stitched into one frame by NIS itself).

Calibration (all from the file):
    px / py  metadata.channels[0].volume.axesCalibration[0/1] (NIS dCalibration, µm per pixel), only when
             volume.axesCalibrated says so and the axis is a distance (a line-scan time axis is not).
    dz       the ZStackLoop's parameters.stepUm = NIS dZStep, the distance between neighbouring planes;
             when dZStep is 0, nd2 computes |dZHigh - dZLow| / (count - 1) (first to last plane over
             count - 1 steps).  Not range / count.
    dt       mean interval of the recorded frame times of the series' T axis
             ((t[last] - t[0]) / (nT - 1), times from CustomData|AcqTimesCache via frame_metadata);
             without frame times the time loop's set period (dPeriod, ms -> s).  None for a
             non-equidistant time loop whose phases have different periods (the timestamps hold the times).
    timestamps  per T index: relative time (ms -> s) of the frame with all other loop indices 0 (the first
             plane of that time point), minus that of T = 0.
    date     ImageMetadataSeq|0 TimeAbsolute (Julian day number, UTC), shown in local time with its offset.
             (Both samples: UTC = the NIS text-info date + 5 h / + 4 h, i.e. US Eastern wall time; the text
             date itself is locale-formatted: '06/03/2009' is 6 March, '11/1/2023' is 1 November.)
"""
from __future__ import annotations

import math
import os
import re
import sys
import threading
import warnings
from datetime import datetime, timedelta, timezone

import numpy as np

from ._spec import FormatInfo, SeriesSpec

import nd2  # noqa: E402

__all__ = ["open_nd2", "describe_nd2"]

_PROPERTY_LIMIT = 3000
_LOOP_LETTER = {"TimeLoop": "T", "NETimeLoop": "T", "ZStackLoop": "Z", "XYPosLoop": "R",
                "CustomLoop": "Q", "Unknown": "Q"}
_JDN_UNIX_EPOCH = 2440587.5
# nd2 0.12.1 (_parse.RGB_COLORS) fills in these wavelengths for 3-component (RGB) planes whose file has none:
# the emission always, the excitation when no probe / filter spectrum is recorded.  Not file data.
_ND2_RGB_DEFAULT_NM = (420.0, 515.0, 590.0)


# -----------------------------------------------------------------------------
# small helpers
# -----------------------------------------------------------------------------

def _short(value, limit: int = 300) -> str:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"{len(value)} bytes"
    if isinstance(value, np.ndarray):
        if value.size > 16:
            return f"{value.size} values"
        value = value.tolist()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (list, tuple)) and len(value) > 16:
        return f"{len(value)} values"
    text = f"{value:.15g}" if isinstance(value, float) else str(value)
    return text if len(text) <= limit else text[:limit - 2] + " …"


def _num(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _fmt(value: float, unit: str = "") -> str:
    return f"{value:.6g}{(' ' + unit) if unit else ''}"


def _flatten(obj, prefix: str, out: dict, limit: int = _PROPERTY_LIMIT) -> None:
    """Nested dicts / lists of the ND2 metadata as flat 'a/b/c' -> short text entries."""
    if len(out) >= limit:
        return
    if isinstance(obj, dict):
        if len(obj) == 1:  # the SLx… / RLx… wrapper of v3 chunks says nothing
            (k, v), = obj.items()
            if isinstance(k, str) and k[:3] in ("SLx", "RLx") and isinstance(v, dict):
                obj = v
        for k, v in obj.items():
            _flatten(v, f"{prefix}/{k}" if prefix else str(k), out, limit)
            if len(out) >= limit:
                return
    elif (isinstance(obj, (list, tuple)) and 0 < len(obj) <= 64
          and any(isinstance(v, (dict, list, tuple)) for v in obj)):
        for i, v in enumerate(obj):
            _flatten(v, f"{prefix}[{i}]", out, limit)
    elif prefix:
        out[prefix] = _short(obj)


def _put(props: dict, key: str, value) -> None:
    if len(props) < _PROPERTY_LIMIT and value is not None and value != "":
        props[key] = _short(value)


def _jdn_iso(jdn) -> str:
    """ISO 8601 local time (with offset) of a Julian day number in UTC, '' if not a plausible date."""
    v = _num(jdn)
    if v is None or v < 2400000.5:  # before 1858: no valid time recorded
        return ""
    try:
        utc = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(days=v - _JDN_UNIX_EPOCH)
        return utc.astimezone().isoformat(timespec="seconds")
    except (OverflowError, ValueError, OSError):
        return ""


def _color(c) -> str:
    try:
        return "#{:02x}{:02x}{:02x}".format(int(c.r), int(c.g), int(c.b))
    except (AttributeError, TypeError, ValueError):
        return ""


def _text_fields(text_info: dict) -> dict[str, list[str]]:
    """'Key: value' lines of the NIS text info (capturing, description), values in order of appearance."""
    found: dict[str, list[str]] = {}
    for key in ("capturing", "description", "optics"):
        for line in str(text_info.get(key, "") or "").splitlines():
            k, sep, v = line.strip().partition(":")
            if sep and k.strip() and v.strip():
                found.setdefault(k.strip(), []).append(v.strip())
    return found


def _unique(values) -> list:
    out = []
    for v in values:
        if v not in out:
            out.append(v)
    return out


# -----------------------------------------------------------------------------
# metadata pieces
# -----------------------------------------------------------------------------

_RAW_CHUNKS = ("ImageTextInfoLV", "ImageTextInfo", "ImageAttributesLV", "ImageAttributes",
               "ImageCalibrationLV|0", "ImageCalibration|0", "ImageMetadataSeqLV|0", "ImageMetadataSeq|0",
               "ImageMetadataLV", "ImageMetadata")


def _raw_metadata(f, warn) -> dict:
    """The NIS metadata chunks nd2 decodes (experimental nd2 API: any failure only costs properties)."""
    if f.is_legacy:
        return {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # 'Key … not found' for the chunk names of the other version
            raw = f.unstructured_metadata(include=set(_RAW_CHUNKS))
    except Exception as exc:  # noqa: BLE001
        warn(f"raw metadata could not be decoded: {exc}")
        return {}
    return {k: raw[k] for k in _RAW_CHUNKS if k in raw}


def _unwrap(d):
    if isinstance(d, dict) and len(d) == 1:
        (k, v), = d.items()
        if isinstance(k, str) and k[:3] in ("SLx", "RLx") and isinstance(v, dict):
            return v
    return d if isinstance(d, dict) else {}


def _loop_text(loop) -> str:
    p = getattr(loop, "parameters", None)
    t = loop.type
    if t == "ZStackLoop" and p is not None:
        text = (f"{loop.count} planes, step {_fmt(abs(p.stepUm or 0), 'µm')}, "
                f"{'bottom to top' if p.bottomToTop else 'top to bottom'}, home plane {p.homeIndex}")
        return text + (f", {p.deviceName}" if p.deviceName else "")
    if t == "TimeLoop" and p is not None:
        return (f"{loop.count} frames, period {_fmt((p.periodMs or 0) / 1000, 's')}, "
                f"duration {_fmt((p.durationMs or 0) / 1000, 's')}")
    if t == "NETimeLoop" and p is not None:
        return "; ".join(f"phase {i + 1}: {q.count} frames, period {_fmt((q.periodMs or 0) / 1000, 's')}"
                         for i, q in enumerate(p.periods))
    if t == "XYPosLoop" and p is not None:
        return f"{loop.count} positions" + (", z set per point" if p.isSettingZ else "")
    return f"{loop.count}"


def _time_loop_period(loop) -> tuple[float | None, bool]:
    """(set period in s or None, phases with different periods)."""
    p = getattr(loop, "parameters", None)
    if p is None:
        return None, False
    if loop.type == "TimeLoop":
        v = _num(p.periodMs)
        return (v / 1000 if v and v > 0 else None), False
    periods = [_num(q.periodMs) for q in p.periods if q.count]
    distinct = _unique(periods)
    if len(distinct) == 1:
        v = distinct[0]
        return (v / 1000 if v and v > 0 else None), False
    return None, len(distinct) > 1


# -----------------------------------------------------------------------------
# the adapter
# -----------------------------------------------------------------------------

def open_nd2(path, positions: str = "series") -> FormatInfo:
    """Describe a Nikon ND2 file; pixel data stays unread (SeriesSpec.read_plane reads one plane).

    positions: 'series' (default) gives every XY position its own series; 'axis' keeps them as an 'R' axis.
    """
    f = nd2.ND2File(os.fspath(path))
    try:
        return describe_nd2(f, positions=positions)
    except Exception:
        f.close()
        raise


def describe_nd2(f, positions: str = "series") -> FormatInfo:
    """FormatInfo of an open nd2.ND2File (closed by FormatInfo.close)."""
    if positions not in ("series", "axis"):
        raise ValueError("positions must be 'series' or 'axis'")
    info = FormatInfo(kind="Nikon ND2", close=f.close)
    warn = info.warnings.append
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _describe(f, info, positions, warn)
    for w in caught:
        msg = f"nd2: {w.message}"
        if msg not in info.warnings:
            warn(msg)
    return info


def _describe(f, info: FormatInfo, positions: str, warn) -> None:
    version = tuple(f.version)
    info.version = f"ND2 {'.'.join(map(str, version))}" + (" (legacy JPEG 2000)" if f.is_legacy else "")
    attrs = f.attributes
    try:
        exp = list(f.experiment)
    except Exception as exc:  # noqa: BLE001
        warn(f"experiment loops could not be read: {exc}")
        exp = []
    try:
        md = f.metadata
        md_channels = list(getattr(md, "channels", None) or [])
    except Exception as exc:  # noqa: BLE001
        warn(f"channel metadata could not be read: {exc}")
        md_channels = []
    try:
        text_info = dict(f.text_info or {})
    except Exception as exc:  # noqa: BLE001
        warn(f"text info could not be read: {exc}")
        text_info = {}
    try:
        custom = dict(f.custom_data or {}) if not f.is_legacy else {}
    except Exception as exc:  # noqa: BLE001
        warn(f"custom data could not be read: {exc}")
        custom = {}
    raw = _raw_metadata(f, warn)
    info.metadata.append("ND2 attributes")
    if exp:
        info.metadata.append("experiment loops")
    if md_channels:
        info.metadata.append("channel metadata")
    if text_info:
        info.metadata.append("NIS text info")
    if raw:
        info.metadata.append("NIS metadata chunks")
    if custom:
        info.metadata.append("custom data")

    app = custom.get("AppInfo_V1_0") or {}
    if isinstance(app, dict) and (app.get("SWNameString") or app.get("VersionString")):
        info.software = " ".join(str(app.get(k, "")).strip() for k in ("SWNameString", "VersionString")).strip()
    else:
        info.software = str(text_info.get("appVersion", "") or "").strip()

    # ---- pixel layout of a frame -------------------------------------------------
    H, W = int(attrs.heightPx), int(attrs.widthPx or 0)
    n_planes = int(attrs.channelCount or 1)          # channels (picture planes) per frame
    n_comp = int(attrs.componentCount or 1)
    cpc = max(n_comp // n_planes, 1)                  # components per channel
    # RGB = exactly 3 components per channel (LIM's limnd2 isRgb, nd2's sizes 'S'); other counts (e.g. 4) have
    # no defined colour meaning: every component becomes its own channel.
    rgb = cpc == 3
    flat = not rgb and cpc > 1
    n_ch = n_comp if flat else n_planes
    dtype = np.dtype(f.dtype)
    if W <= 0:
        raise ValueError("ND2 attributes give no image width")
    if dtype.kind not in "uif":
        raise ValueError(f"{dtype} pixels are not supported")
    comp = getattr(attrs, "compressionType", None)
    if comp == "lossy":
        warn("frames are lossy-compressed; nd2 0.12.1 only decodes uncompressed and lossless frames, "
             "pixel values may be wrong")
    if attrs.tileWidthPx or attrs.tileHeightPx:
        warn(f"frames are stored in tiles of {attrs.tileWidthPx} x {attrs.tileHeightPx} pixels; "
             "nd2 0.12.1 reads a frame as one block (not verified for tiled files)")
    cache = bool(f.is_legacy or comp == "lossless")

    # ---- loops -> axes ---------------------------------------------------------
    loops = []  # (letter, count, loop or None)
    used = set()
    for lp in exp:
        letter = _LOOP_LETTER.get(lp.type, "Q")
        if letter in used:
            if "Q" in used:
                raise ValueError(f"unsupported loop structure: {[x.type for x in exp]}")
            warn(f"second {lp.type} loop kept as axis Q")
            letter = "Q"
        used.add(letter)
        loops.append((letter, int(lp.count), lp))
    expected = int(np.prod([n for _, n, _ in loops])) if loops else 1
    recorded = int(attrs.sequenceCount or 0)
    if not loops and recorded > 1:
        warn(f"no experiment loops for {recorded} frames: frames kept as axis Q")
        loops = [("Q", recorded, None)]
        expected = recorded
    elif recorded and recorded < expected:
        warn(f"acquisition incomplete: {recorded} of {expected} frames recorded; missing planes read as zeros")
    elif recorded > expected:
        warn(f"the file holds {recorded} frames, its loops describe {expected}; the rest is not shown")
    counts = [n for _, n, _ in loops]
    pos_k = next((k for k, (a, _, _) in enumerate(loops) if a == "R"), None)
    split = positions == "series" and pos_k is not None and loops[pos_k][1] > 1
    pos_loop = loops[pos_k][2] if pos_k is not None else None
    points = list(getattr(getattr(pos_loop, "parameters", None), "points", None) or [])

    def seq_of(coords) -> int:
        s = 0
        for c, n in zip(coords, counts):
            s = s * n + c
        return s

    # ---- calibration shared by all series ------------------------------------
    px = py = None
    vol = md_channels[0].volume if md_channels else None
    if vol is not None:
        cal = list(vol.axesCalibration or ())
        ok = list(vol.axesCalibrated or ())
        interp = list(vol.axesInterpretation or ("distance",) * 3)
        if len(cal) >= 2 and len(ok) >= 2:
            if ok[0] and interp[0] == "distance" and (_num(cal[0]) or 0) > 0:
                px = float(cal[0])
            if ok[1] and interp[1] == "distance" and (_num(cal[1]) or 0) > 0:
                py = float(cal[1])
            for i, axis in ((0, "X"), (1, "Y")):
                if interp[i] != "distance":
                    info.warnings.append(f"the image {axis} axis is {interp[i]} (line scan): no pixel size")
            if len(interp) > 1 and interp[1] != "distance":
                py = 0.0   # y is time: no pixel size (None would mean 'as x')
    else:
        warn("no channel metadata: pixel size unknown")
    seq0 = _unwrap(raw.get("ImageMetadataSeqLV|0") or raw.get("ImageMetadataSeq|0") or {})
    aspect = _num(seq0.get("Aspect"))
    if aspect is not None and aspect > 0 and abs(aspect - 1) > 1e-6:
        warn(f"pixel aspect ratio {aspect:g} recorded; pixel size y left equal to x as nd2 gives it")

    dz = None
    z_loop = next((lp for a, _, lp in loops if a == "Z" and lp is not None), None)
    if z_loop is not None and z_loop.count > 1:
        step = _num(getattr(z_loop.parameters, "stepUm", None))
        if step and abs(step) > 0:
            dz = abs(step)
        else:
            warn("z stack without a step (all planes at one z)")

    date = _jdn_iso(seq0.get("TimeAbsolute"))

    # ---- facts shown with the stacks ------------------------------------------
    meta: dict[str, str] = {}
    mic = md_channels[0].microscope if md_channels else None
    tf = _text_fields(text_info)
    if mic is not None:
        if mic.objectiveName:
            meta["Objective"] = str(mic.objectiveName)
        if _num(mic.objectiveMagnification):
            meta["Magnification"] = f"{mic.objectiveMagnification:g}x"
        if _num(mic.objectiveNumericalAperture):
            meta["NA"] = f"{mic.objectiveNumericalAperture:g}"
        if _num(mic.immersionRefractiveIndex):
            meta["Immersion refractive index"] = f"{mic.immersionRefractiveIndex:g}"
        if _num(mic.zoomMagnification):
            meta["Zoom"] = f"{mic.zoomMagnification:g}x"
        if _num(mic.projectiveMagnification):
            meta["Projective magnification"] = f"{mic.projectiveMagnification:g}x"
    elif text_info.get("optics"):
        meta["Objective"] = str(text_info["optics"]).strip()
    pinholes = _unique(_fmt(c.microscope.pinholeDiameterUm, "µm") for c in md_channels
                       if _num(c.microscope.pinholeDiameterUm))
    if pinholes:
        meta["Pinhole"] = " / ".join(pinholes)
    modalities = _unique(", ".join(c.microscope.modalityFlags or []) for c in md_channels)
    modalities = [m for m in modalities if m]
    if modalities:
        meta["Modality"] = " / ".join(modalities)
    camera = (tf.get("Camera Type") or tf.get("Camera Name") or [""])[0]
    if not camera and text_info.get("capturing"):
        camera = str(text_info["capturing"]).strip().splitlines()[0].strip()
    if camera:
        meta["Camera"] = camera
    if tf.get("Binning"):
        meta["Binning"] = tf["Binning"][0]
    exposures = _unique(v for v in tf.get("Exposure", []) if re.fullmatch(r"[\d.]+\s*[mµu]?s", v))
    if exposures:
        meta["Exposure"] = " / ".join(exposures)
    if attrs.bitsPerComponentSignificant and attrs.bitsPerComponentSignificant != attrs.bitsPerComponentInMemory:
        meta["Bit depth"] = f"{attrs.bitsPerComponentSignificant} bit (stored in {attrs.bitsPerComponentInMemory})"
    if z_loop is not None and z_loop.count > 1:
        meta["Z stack"] = _loop_text(z_loop)
    t_loop = next((lp for a, _, lp in loops if a == "T" and lp is not None), None)
    if t_loop is not None and t_loop.count > 1:
        meta["Time loop"] = _loop_text(t_loop)

    # ---- channels ---------------------------------------------------------------
    channels = []
    for c in range(n_ch):
        k, s = divmod(c, cpc) if flat else (c, 0)
        m = md_channels[k].channel if k < len(md_channels) else None
        name = (m.name if m is not None and m.name else f"Channel {k + 1}") + (f" [{s}]" if flat else "")
        em = _num(m.emissionLambdaNm) if m is not None else None
        ex = _num(m.excitationLambdaNm) if m is not None else None
        if rgb:  # drop nd2's made-up RGB wavelengths (see _ND2_RGB_DEFAULT_NM)
            default = _ND2_RGB_DEFAULT_NM[k] if k < 3 else None
            em = None
            ex = None if ex == default else ex
        channels.append({"name": name, "emission_nm": em, "excitation_nm": ex,
                         "color": _color(m.color) if m is not None else ""})
    if md_channels and len(md_channels) != n_planes:
        warn(f"{len(md_channels)} channels described for {n_planes} stored")

    # ---- file properties --------------------------------------------------------
    props = info.properties
    _put(props, "Frames in file", recorded)
    _put(props, "Loops", " x ".join(f"{lp.type if lp is not None else 'frames'}({n})" for _, n, lp in loops)
         or "single frame")
    for key, text in text_info.items():
        lines = [ln.rstrip() for ln in str(text).splitlines() if ln.strip()]
        if len(lines) <= 1:
            _put(props, f"Text info {key}", lines[0] if lines else "")
        else:
            for i, ln in enumerate(lines):
                _put(props, f"Text info {key} [{i + 1:03d}]", ln)
    for k, v in attrs._asdict().items():
        _put(props, f"Attributes {k}", v)
    for i, lp in enumerate(exp):
        _put(props, f"Loop {i} {lp.type}", _loop_text(lp))
    flat_props: dict = {}
    for name, chunk in raw.items():
        if not name.startswith(("ImageTextInfo", "ImageAttributes")):  # given above in readable form
            _flatten(chunk, name, flat_props, _PROPERTY_LIMIT - len(props))
    for k in sorted(custom, key=lambda n: (n != "AppInfo_V1_0", n)):
        _flatten(custom[k], f"CustomData {k}", flat_props, _PROPERTY_LIMIT - len(props))
    for k, v in flat_props.items():
        if len(props) >= _PROPERTY_LIMIT:
            break
        props.setdefault(k, v)
    try:
        rois = f.rois if not f.is_legacy else {}
    except Exception:  # noqa: BLE001
        rois = {}
    if rois:
        info.metadata.append(f"{len(rois)} ROIs (not shown)")

    # ---- series -------------------------------------------------------------------
    plan_loops = [(k, a, n) for k, (a, n, _) in enumerate(loops) if n > 1 and not (split and k == pos_k)]
    axes = "".join(a for _, a, _ in plan_loops) + ("C" if n_ch > 1 else "") + ("S" if rgb else "") + "YX"
    shape = tuple(n for _, _, n in plan_loops) + ((n_ch,) if n_ch > 1 else ()) + ((cpc,) if rgb else ()) + (H, W)
    t_k = next((k for k, a, _ in plan_loops if a == "T"), None)
    set_period, multi_phase = _time_loop_period(t_loop) if t_loop is not None else (None, False)
    lock = threading.Lock()
    times_seen = False

    for p in (range(loops[pos_k][1]) if split else [None]):
        base = [0] * len(loops)
        if p is not None:
            base[pos_k] = p
        point = points[p] if p is not None and p < len(points) else None
        name = ""
        if p is not None:
            name = (getattr(point, "name", None) or f"Position {p + 1}") if point is not None else f"Position {p + 1}"
        notes = []
        s_meta = dict(meta)
        s_props: dict = {}
        if p is not None:
            s_meta["Position"] = f"{name} ({p + 1} of {loops[pos_k][1]})"
        elif pos_k is not None and loops[pos_k][1] > 1:
            notes.append(f"{loops[pos_k][1]} XY positions kept as axis R (not stitched)")
            for i, pt in enumerate(points):
                sp = getattr(pt, "stagePositionUm", None)
                if sp is not None:
                    _put(s_props, f"R{i} {pt.name or ''}".strip() + " stage position (µm)",
                         f"{sp.x:.3f}, {sp.y:.3f}, {sp.z:.3f}")
        if split:
            notes.append(f"XY position {p + 1} of {loops[pos_k][1]} (each position is its own series)")

        # first frame of the series: stage position and time origin
        t0 = None
        try:
            fm = f.frame_metadata(seq_of(base))
            ch0 = (getattr(fm, "channels", None) or [None])[0]
        except Exception:  # noqa: BLE001
            ch0 = None
        if ch0 is not None:
            sp = ch0.position.stagePositionUm
            if p is not None or (pos_k is not None and loops[pos_k][1] == 1):  # one position per series
                s_meta["Stage position"] = f"x {sp.x:.2f}, y {sp.y:.2f}, z {sp.z:.2f} µm (planned)"
            _put(s_props, "Stage position x (µm)", sp.x)
            _put(s_props, "Stage position y (µm)", sp.y)
            _put(s_props, "Stage position z (µm)", sp.z)
            t0 = _num(ch0.time.relativeTimeMs)

        # time stamps of the T axis (first plane of each time point)
        timestamps: list = []
        dt = None
        if t_k is not None:
            nT = counts[t_k]
            raw_t = []
            for t in range(nT):
                coords = list(base)
                coords[t_k] = t
                try:
                    fm = f.frame_metadata(seq_of(coords))
                    v = _num(fm.channels[0].time.relativeTimeMs)
                except Exception:  # noqa: BLE001
                    v = None
                raw_t.append(v)
            have = [(i, v) for i, v in enumerate(raw_t) if v is not None]
            if len(have) == nT and len(set(raw_t)) > 1:
                timestamps = [(v - raw_t[0]) / 1000 for v in raw_t]
                times_seen = True
            elif len(have) >= 2 and len({v for _, v in have}) > 1:
                notes.append(f"frame times recorded for {len(have)} of {nT} time points only")
                times_seen = True
            measured = None
            if len(have) >= 2 and have[-1][0] > have[0][0]:
                measured = (have[-1][1] - have[0][1]) / 1000 / (have[-1][0] - have[0][0])
                if not measured > 0:
                    measured = None
            if multi_phase:
                notes.append("non-equidistant time loop (phases with different periods): no single frame "
                             "interval, see the time stamps")
            elif measured is not None:
                dt = measured
                if set_period and abs(measured - set_period) > 0.05 * set_period:
                    notes.append(f"frame interval {measured:.4g} s is the mean of the recorded frame times; "
                                 f"the time loop was set to {set_period:.4g} s")
            elif set_period:
                dt = set_period
                notes.append("frame interval is the time loop's set period (no frame times recorded)")
        if rgb:
            notes.append("colour camera: axis S holds R, G, B (the file stores B, G, R; reordered)")
        if flat:
            notes.append(f"{cpc} components per channel, each shown as its own channel")
        plan = [("L", k, n) for k, _, n in plan_loops]
        if n_ch > 1:
            plan.append(("C", None, n_ch))
        if rgb:
            plan.append(("S", None, cpc))
        info.series.append(SeriesSpec(
            name=name, axes=axes, shape=shape, dtype=dtype,
            read_plane=_plane_reader(f, lock, plan, list(base), seq_of, n_planes, H, cpc, flat),
            cache=cache, px=px, py=py, dz=dz, dt=dt, timestamps=timestamps,
            channels=[dict(c) for c in channels], date=date, meta=s_meta, properties=s_props,
            rgb=rgb, notes=notes))
    if times_seen:
        info.metadata.append("frame times")


def _plane_reader(f, lock, plan, base, seq_of, n_planes, H, cpc, flat):
    """read_plane(index) for one series: index = one int per non-YX axis, in axes order."""
    def read_plane(index) -> np.ndarray:
        index = tuple(int(i) for i in (index if isinstance(index, (tuple, list)) else (index,)))
        if len(index) != len(plan):
            raise IndexError(f"expected {len(plan)} indices, got {len(index)}")
        coords = list(base)
        c = s = 0
        for (kind, k, n), i in zip(plan, index):
            if not 0 <= i < n:
                raise IndexError(f"index {i} out of range 0..{n - 1}")
            if kind == "L":
                coords[k] = i
            elif kind == "C":
                c = i
            else:
                s = i
        if flat:
            c, s = divmod(c, cpc)
        elif cpc == 3:
            # ND2 stores colour pixels as B, G, R (NIS camera metadata Channel_0 = Blue; LIM's limnd2 names the
            # components Blue, Green, Red and reverses them for RGB export); nd2 0.12.1 returns them unchanged.
            s = 2 - s
        with lock:
            if f.closed:
                raise ValueError("the ND2 file is closed")
            frame = f.read_frame(seq_of(coords))      # (C, Y, X, S) squeezed; a view of the memory map
            frame = frame.reshape(n_planes, H, -1, cpc)
            plane = np.array(frame[c, :, :, s], copy=True)  # own memory: the map closes with the file
            del frame
        return plane
    return read_plane
