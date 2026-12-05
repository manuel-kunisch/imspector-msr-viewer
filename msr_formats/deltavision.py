"""DeltaVision .dv (IVE / Priism MRC variant) adapter, built on the ``mrc`` package (Talley Lambert).

Uses mrc's public ``DVFile`` for the 1024-byte header (``hdr``), the extended header bytes (``ext_hdr.buffer``),
the axis order (``axes`` / ``sizes``), the pixel dtype and the read-only memmap of the pixel data (``data``).
The extended header is decoded here (numpy, file byte order, ``n_ints`` ints skipped): mrc 0.4.0's
``ExtHeader.frame`` unpacks it in the machine's byte order and assumes 8 ints per section.

DV facts used (DV header / Bio-Formats DeltavisionReader):
  * dx, dy, dz (header bytes 40..51) are the pixel size and the z step in µm, not a range.
  * img_seq 0 = ZTW, 1 = WZT, 2 = ZWT (fastest first); mrc gives the numpy order (CTZ, TZC, TCZ).
  * wave1..wave5 = emission wavelength (nm) per channel; the extended header has exWavelen / emWavelen per section.
  * extended header per section: n_ints int32, then n_floats float32: photosensor, timeStampSeconds, stageX,
    stageY, stageZ, min, max, mean, expTime, ndFilter, exWavelen, emWavelen, intenScaling, energyConvFactor.
  * 'new type' header (img_type 100, OMX): only 4 title slots; acquisition time as a double (s since 1970, UTC) at
    byte 844 and a panel count at byte 880 (Bio-Formats DeltavisionReader).  The title count is the short at 222.
  * close() never unmaps (DVFile.close() would pull the memory from under live views: access violation).
  * OMX raw SI: the phases and angles are folded into Z (angle slowest, then z, then phase fastest); detected from
    the extended header time stamps (z-major acquisition) and split into axes A, Z, P (see _si_layout).
"""
from __future__ import annotations

import os
import re
import sys

import numpy as np

from ._spec import FormatInfo, SeriesSpec

import mrc  # noqa: E402

_EXT_FIELDS = ("photosensor", "time_s", "stage_x", "stage_y", "stage_z", "min", "max", "mean",
               "exposure", "nd_filter", "ex_nm", "em_nm", "intensity_scaling", "energy_conv")
_PIXEL_TYPES = {0: "u1", 1: "i2", 2: "f4", 3: "complex int16", 4: "complex float32", 5: "i2", 6: "u2", 7: "i4"}
_IMAGE_TYPES = {0: "normal", 100: "normal", 1: "tilt series", 2: "stereo tilt series", 3: "averaged images",
                4: "averaged stereo pairs", 5: "EM tilt series", 20: "multi-position", 8000: "pupil function"}


def _short(value, limit: int = 300) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + " …"


def _num(v) -> str:
    v = float(v)
    return f"{v:.6g}"


def _header_bytes(path: str) -> tuple[str, list[str], bytes]:
    """Byte order ('<' or '>', from the DV id at byte 96), the 80-byte title slots (bytes 224..1023) and the raw
    1024-byte header.  Slots holding binary data are left out; 'new type' headers (img_type 100, OMX) keep only
    4 title slots, the rest holds channel 6-12 data, the acquisition date and the panel count (Bio-Formats
    DeltavisionReader)."""
    with open(path, "rb") as fh:
        head = fh.read(1024)
    order = ">" if head[96:98] == bytes((0xC0, 0xA0)) else "<"
    raw = head[224:1024]
    n_slots = 4 if len(head) >= 162 and int.from_bytes(head[160:162], "big" if order == ">" else "little",
                                                       signed=True) == 100 else 10
    out = []
    for i in range(n_slots):
        s = raw[80 * i: 80 * (i + 1)].rstrip(b"\0 ")
        if not s or b"\0" in s:
            continue
        text = s.decode("latin-1")
        if all(32 <= ord(ch) < 127 or ch == "\t" for ch in text):
            out.append(text.strip())
    return order, out, head


def _ext_floats(f, order: str) -> np.ndarray | None:
    """Float part of the extended header, one row per section (float64, at most the 14 known fields)."""
    h, ext = f.hdr, f.ext_hdr
    if ext is None or h.n_floats <= 0:
        return None
    sec = (h.n_ints + h.n_floats) * 4
    buf = ext.buffer
    n = min(int(h.n_sections), len(buf) // sec) if sec > 0 else 0
    if n <= 0:
        return None
    nf = min(int(h.n_floats), len(_EXT_FIELDS))
    arr = np.ndarray((n, nf), dtype=order + "f4", buffer=buf, offset=4 * int(h.n_ints), strides=(sec, 4))
    return arr.astype(np.float64)


def _si_layout(times: np.ndarray, nz: int, titles: list[str]) -> tuple[int, int] | None:
    """(angles, phases) when the Z planes of an OMX raw SI file are angle x z x phase (angle slowest).

    OMX acquires z-major (at each z: angle 0 phases, angle 1 phases, ...) but stores angle-major, so the
    time stamps of the planes of one channel, sorted, visit a*Zr*P + z*P + p in the order z, a, p.  Only a
    unique (angles, phases) match with at least 2 real z planes counts; the title must mention SI/SIM unless the
    match is the usual 3x5 (3D-SIM) or 3x3 (2D-SIM).
    """
    if times is None or len(times) != nz or nz < 8 or not np.all(np.isfinite(times)) or np.ptp(times) <= 0:
        return None
    order = np.argsort(times, kind="stable")
    hits = []
    for a in range(2, 8):
        for p in range(2, 10):
            if nz % (a * p) or nz // (a * p) < 2:
                continue
            zr = nz // (a * p)
            expected = np.arange(nz).reshape(a, zr, p).transpose(1, 0, 2).ravel()
            if np.array_equal(order, expected):
                hits.append((a, p))
    if len(hits) != 1:
        return None
    hint = any(re.search(r"\bSI\b|\bSIM\b|structured", t, re.I) for t in titles)
    return hits[0] if hint or hits[0] in ((3, 5), (3, 3)) else None


_MODE_BYTES = {0: 1, 1: 2, 2: 4, 3: 4, 4: 8, 6: 2}   # bytes per pixel of the DV / MRC pixel types


def _check_size(path: str) -> None:
    """ValueError for a file shorter than its header says (cut off while copying): mrc would fail to memory-map
    it with an unhelpful OS error (Windows: 'Not enough memory resources')."""
    with open(path, "rb") as fh:
        head = fh.read(1024)
    if len(head) < 1024:
        raise ValueError("not a DeltaVision file: shorter than its 1024-byte header")
    for bo in "<>":
        nx, ny, nz, mode = np.frombuffer(head[:16], bo + "i4")
        nxt = int(np.frombuffer(head[92:96], bo + "i4")[0])
        bpp = _MODE_BYTES.get(int(mode))
        if bpp and 0 < nx < 1 << 20 and 0 < ny < 1 << 20 and 0 < nz < 1 << 28 and nxt >= 0:
            plane = int(nx) * int(ny) * bpp
            need = 1024 + nxt + plane * int(nz)
            size = os.path.getsize(path)
            if size < need:
                done = max(0, size - 1024 - nxt) // plane
                raise ValueError(f"the file is incomplete: its header describes {int(nz)} planes of {int(nx)} x "
                                 f"{int(ny)} ({need / 1e6:.0f} MB), the file has {size / 1e6:.0f} MB ({done} complete "
                                 "planes); it was probably cut off while it was copied or written")
            return


def open_dv(path, split_si: bool = True) -> FormatInfo:
    path = os.fspath(path)
    warnings: list[str] = []
    _check_size(path)
    try:
        f = mrc.DVFile(path)
    except KeyError as exc:  # pixel type without a numpy dtype in mrc (3 = complex int16)
        raise ValueError(f"DV pixel type {exc} is not supported") from None
    try:
        return _describe(f, path, warnings, split_si)
    except BaseException:
        f.close()
        raise


def _describe(f, path: str, warnings: list, split_si: bool) -> FormatInfo:
    h = f.hdr
    dtype = np.dtype(f.dtype)
    if dtype.kind not in "buif":
        raise ValueError(f"DV pixel type {h.pixel_type} ({_PIXEL_TYPES.get(h.pixel_type, '?')}) is not supported")
    native = dtype.newbyteorder("=")
    order, titles, head = _header_bytes(path)
    big = order == ">"
    new_type = int(h.img_type) == 100            # Bio-Formats NEW_TYPE (OMX): date at 844, panel count at 880
    date = ""
    n_panels = 0
    if new_type and len(head) >= 884:
        import datetime as _datetime
        import struct as _struct
        stamp = _struct.unpack_from(order + "d", head, 844)[0]      # acquisition time, s since 1970 (UTC)
        if np.isfinite(stamp) and 3.2e8 < stamp < 4.1e9:          # 1980 .. 2100
            date = _datetime.datetime.fromtimestamp(stamp, _datetime.timezone.utc).isoformat(timespec="seconds")
        n_panels = _struct.unpack_from(order + "i", head, 880)[0]
    swap = dtype.byteorder not in "=|"           # file order differs from the machine's
    seq = h.sequence_order                      # numpy order of the non-YX axes, e.g. 'TZC'
    sizes = dict(f.sizes)                       # {'T':..,'Z':..,'C':..,'Y':..,'X':..} in numpy order
    nt, nz, nc = sizes["T"], sizes["Z"], sizes["C"]
    if nt * nz * nc != h.n_sections:
        warnings.append(f"n_sections {h.n_sections} != T {nt} x Z {nz} x C {nc}")
    ext = _ext_floats(f, order)
    if f.ext_hdr is not None and ext is None and h.ext_hdr_len:
        warnings.append("extended header present but without float fields")
    if ext is not None and len(ext) < h.n_sections:
        warnings.append(f"extended header holds {len(ext)} of {h.n_sections} sections")

    # section index of (t, z, c), the extended header follows the image sequence
    sec_index = np.arange(nt * nz * nc).reshape([sizes[a] for a in seq])

    def section(t: int, z: int, c: int) -> int:
        pos = {"T": t, "Z": z, "C": c}
        return int(sec_index[tuple(pos[a] for a in seq)])

    def ext_value(t: int, z: int, c: int, field: str):
        if ext is None:
            return None
        k, j = section(t, z, c), _EXT_FIELDS.index(field)
        if k >= len(ext) or j >= ext.shape[1]:
            return None
        v = float(ext[k, j])
        return v if np.isfinite(v) else None

    # --- calibration ---------------------------------------------------------------------------------
    def length(v):
        v = float(str(np.float32(v)))           # header floats are float32: shortest float32 text (0.1, not 0.10000000149)
        return v if np.isfinite(v) and v > 0 else None

    px, py, dz = length(h.dx), length(h.dy), length(h.dz)
    if nz <= 1:
        dz = None                                      # one plane: no neighbouring planes (header kept below)
    timestamps, dt = [], None
    if nt > 1 and ext is not None:
        t_abs = [ext_value(t, 0, 0, "time_s") for t in range(nt)]
        if all(v is not None for v in t_abs):
            rel = np.asarray(t_abs) - t_abs[0]
            if np.ptp(rel) > 0:
                timestamps = [float(v) for v in rel]
                d = np.diff(rel)
                if np.all(d > 0):
                    dt = float(np.median(d))

    # --- channels ------------------------------------------------------------------------------------
    waves = [h.wave1, h.wave2, h.wave3, h.wave4, h.wave5]
    channels = []
    for c in range(nc):
        em = float(waves[c]) if c < 5 and waves[c] > 0 else None
        ext_em = ext_value(0, 0, c, "em_nm")
        ext_ex = ext_value(0, 0, c, "ex_nm")
        if em is None and ext_em and ext_em > 0:   # <= 0: no wavelength (e.g. -50 for a POL reference plane)
            em = ext_em
        ex = ext_ex if ext_ex and ext_ex > 0 else None
        channels.append({"name": f"{em:.0f} nm" if em else "", "emission_nm": em, "excitation_nm": ex, "color": ""})

    # --- meta --------------------------------------------------------------------------------------
    meta: dict[str, str] = {}
    lens = {}
    try:
        from mrc.lenses import D as _LENSES
        lens = dict(_LENSES.get(int(h.lens_num), {}))
    except Exception as exc:  # pragma: no cover
        warnings.append(f"lens table: {exc}")
    if lens.get("name"):
        meta["Objective"] = lens["name"]
    elif h.lens_num:
        meta["Objective"] = f"lens ID {h.lens_num} (not in mrc's lens table)"
    for key, label in (("lensNA", "NA"), ("magnification", "Magnification"), ("immersion", "Immersion")):
        if lens.get(key) not in (None, ""):
            meta[label] = _num(lens[key]) if isinstance(lens[key], float) else str(lens[key])
    exw = [ch["excitation_nm"] for ch in channels]
    emw = [ch["emission_nm"] for ch in channels]
    if any(exw):
        meta["Excitation / emission"] = ", ".join(f"{x or 0:.0f}/{e or 0:.0f} nm" for x, e in zip(exw, emw))
    elif any(emw):
        meta["Emission"] = ", ".join(f"{e:.0f} nm" if e else "?" for e in emw)
    exp = [ext_value(0, 0, c, "exposure") for c in range(nc)]
    if any(exp):
        meta["Exposure (ext. header, unit not stored)"] = ", ".join(_num(v) if v is not None else "?" for v in exp)
    nd = [ext_value(0, 0, c, "nd_filter") for c in range(nc)]
    if any(nd):
        meta["ND filter (ext. header)"] = ", ".join(_num(v) if v is not None else "?" for v in nd)
    meta["Image type"] = _IMAGE_TYPES.get(int(h.img_type), f"code {h.img_type}")
    if titles:
        meta["Titles"] = _short(" | ".join(titles))
    if nz <= 1 and length(h.dz):
        meta["Header dz (single plane)"] = f"{_num(h.dz)} µm"
    if date:
        meta["Acquisition date (UTC)"] = date[:19].replace("T", " ")

    # --- properties --------------------------------------------------------------------------------
    props: dict[str, str] = {}
    hd = h._asdict()
    hd.pop("blank", None)
    for k, v in hd.items():
        if k == "ntiles":        # mrc reads bytes 220..223 as one int; the title count is the short at 222
            v = int.from_bytes(head[222:224], "big" if big else "little", signed=True)
            k = "ntitles"
        props[f"DV {k}"] = _short(v)
    props["DV byte order"] = "big-endian" if big else "little-endian"
    if new_type:
        props["DV new-type header: acquisition time (s since 1970)"] = (
            f"{float(np.frombuffer(head[844:852], order + 'f8')[0]):.3f}" if len(head) >= 852 else "")
        props["DV new-type header: panels"] = str(n_panels)
    props["DV image sequence"] = {0: "ZTW", 1: "WZT", 2: "ZWT"}.get(int(h.img_seq), f"{h.img_seq} (read as ZTW)")
    for i, t in enumerate(titles):
        props[f"DV title {i + 1}"] = _short(t)
    if lens:
        for k, v in lens.items():
            props[f"DV lens {k}"] = _short(v)
    if ext is not None:
        for c in range(nc):
            k = section(0, 0, c)
            if k < len(ext):
                for j, name in enumerate(_EXT_FIELDS[: ext.shape[1]]):
                    props[f"DV ext C{c + 1} first plane {name}"] = _num(ext[k, j])
        t_all = ext[:, 1]
        props["DV ext time span (s)"] = f"{_num(t_all.min())} .. {_num(t_all.max())}"
        props["DV ext stage z range (µm)"] = f"{_num(ext[:, 4].min())} .. {_num(ext[:, 4].max())}"
        if nt > 1:
            for t, v in enumerate(timestamps[:500]):
                props[f"DV time stamp T{t + 1} (s)"] = _num(v)

    # --- pixel access: mrc's memmap, axes in numpy order + YX -------------------------------------------
    data = f.data
    axes = f.axes                                  # e.g. 'TZCYX'
    shape = tuple(int(n) for n in data.shape)
    notes: list[str] = []
    metadata = ["DV header", "titles"]
    if ext is not None:
        metadata.append(f"extended header ({h.n_ints} ints + {h.n_floats} floats per section)")
    if lens:
        metadata.append("lens table (mrc.lenses)")

    si = None
    if ext is not None and nz >= 8:
        times_z = [ext_value(0, z, 0, "time_s") for z in range(nz)]
        if all(v is not None for v in times_z):
            si = _si_layout(np.asarray(times_z), nz, titles)
    if si:
        a, p = si
        zr = nz // (a * p)
        text = (f"OMX raw SI: the {nz} planes per channel are {a} angles x {zr} z x {p} phases (angle slowest, "
                f"phase fastest), confirmed by the extended header time stamps (z-major acquisition)")
        if split_si:
            iz = axes.index("Z")
            shape = shape[:iz] + (a, zr, p) + shape[iz + 1:]
            axes = axes[:iz] + "AZP" + axes[iz + 1:]
            data = data.reshape(shape)
            notes.append(text + "; shown as axes A (angle), Z, P (phase); not reconstructed")
        else:
            notes.append(text + "; kept as one Z axis")
        props["DV SI angles"] = str(a)
        props["DV SI phases"] = str(p)
        props["DV SI z planes"] = str(zr)
    elif any(re.search(r"\bSI\b", t) for t in titles) and nz > 1:
        notes.append("title mentions SI, but the extended header time stamps show no angle/phase interleaving "
                     "(e.g. reconstructed data): Z is shown as stored")
    if int(h.img_type) == 20:
        notes.append("multi-position file: positions are not split (stage x/y per section in the extended header)")
    if new_type and 1 < n_panels <= h.n_sections and h.n_sections % n_panels == 0:
        warnings.append(f"the header lists {n_panels} panels (positions, slowest in the file); they are not split "
                        f"here, so Z holds all panels and the Z/C/T order may be mixed")

    if swap:
        mm = data

        def read_plane(index, _mm=mm, _dt=native):
            return np.ascontiguousarray(_mm[tuple(index)]).astype(_dt)
        ser = SeriesSpec(name=os.path.splitext(os.path.basename(path))[0], axes=axes, shape=shape, dtype=native,
                          read_plane=read_plane, cache=False)
    else:
        ser = SeriesSpec(name=os.path.splitext(os.path.basename(path))[0], axes=axes, shape=shape, dtype=dtype,
                          source=data, cache=False)
    ser.px, ser.py, ser.dz, ser.dt = px, py, dz, dt
    ser.timestamps = timestamps
    ser.channels = channels
    ser.meta = meta
    ser.properties = dict(list(props.items())[:3000])
    ser.notes = notes
    ser.date = date
    if timestamps:
        metadata.append("time stamps")
    if date:
        metadata.append("acquisition date (new-type header)")

    def close(_f=f):
        # Do not call DVFile.close(): it closes the mmap under every view handed out (source, reshaped SI view),
        # and reading such a view afterwards is an access violation.  Dropping mrc's reference is enough: numpy
        # closed the file handle after mapping, and the map is released with the last view.
        _f._data = None

    return FormatInfo(kind="DeltaVision DV", version=f"MRC/DV ({'big' if big else 'little'}-endian)",
                      software="", series=[ser], properties={}, metadata=metadata, warnings=warnings,
                      close=close)
