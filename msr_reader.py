#!/usr/bin/env python3
"""
msr_reader.py -- read Miltenyi Biotec (formerly LaVision BioTec) ImSpector (.msr)
files and export the image data to OME-TIFF or ImageJ-hyperstack TIFF.

An .msr file is a Microsoft MFC ``CArchive`` serialization of an ImSpector
Pro document (the reverse-engineered layout is described in MSR_FORMAT.md):

    int32              file version (8)
    property list      global instrument settings (CProperty objects)
    document fields
    stack array        CDataStack = pixel data + settings snapshot,
                       CImageStack = display view (LUT, zoom) of the stack before it
    CChildFrame array  window layout (ignored)
    CPropArray         property set of the measurement workspace ('Measurement 1')

Command line::

    python msr_reader.py FILE_OR_FOLDER [...] [-o OUTDIR] [--imagej]
                         [--group auto|geometry|none] [--compress zlib] [--timestamps] [--info]

Python::

    from msr_reader import MSRFile
    with MSRFile("measurement.msr") as msr:
        for s in msr.stacks:
            print(s.source, s.axes, s.shape, s.pixel_size)
            arr = s.asarray()          # numpy memmap, axes given by s.axes
"""

from __future__ import annotations

import argparse
import contextlib
import json
import mmap
import os
import re
import struct
import sys
import tempfile
import zlib
from dataclasses import dataclass, field
from typing import Any, ClassVar, Iterator

import numpy as np

__version__ = "0.8.3"

_U8 = struct.Struct("<B")
_U16 = struct.Struct("<H")
_I32 = struct.Struct("<i")
_U32 = struct.Struct("<I")
_U64 = struct.Struct("<Q")
_F32 = struct.Struct("<f")
_F64 = struct.Struct("<d")

# MFC CArchive object tags (afx.h, arcobj.cpp)
_NULL_TAG = 0x0000
_NEW_CLASS_TAG = 0xFFFF
_CLASS_TAG = 0x8000
_BIG_OBJECT_TAG = 0x7FFF
_BIG_CLASS_TAG = 0x80000000

_STACK_CLASSES = ("CDataStack", "CImageStack")
_CHANNEL_ID_RE = re.compile(rb"([\x03-\x7f])([A-Za-z][\x20-\x7e]{0,120}?:\d+:\d+:\d+)")
_NEW_CLASS_RE = re.compile(rb"\xff\xff(..)(..)(C[A-Za-z0-9_]{1,63})", re.S)


class MSRFormatError(ValueError):
    """The file does not match the expected .msr structure."""


def _decode_ansi(raw: bytes) -> str:
    # Some values hold UTF-16 text inside an 8-bit CString ('L\0a\0s\0e\0r\0').
    if len(raw) >= 4 and len(raw) % 2 == 0 and not any(raw[1::2]) and all(raw[0::2]):
        return raw.decode("utf-16-le")
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _xml_safe(text: str) -> str:
    return _XML_ILLEGAL.sub("", text)


def _fs_path(path: str) -> str:
    """Path the Win32 API accepts even beyond MAX_PATH (260 characters).

    ImSpector file names are long, so '<name>_tiff/<file>' easily exceeds the
    limit; the '\\\\?\\' prefix lifts it.
    """
    if os.name != "nt":
        return path
    p = os.path.abspath(path)
    if len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):  # UNC path \\server\share\...
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


# -----------------------------------------------------------------------------
# compressed files
# -----------------------------------------------------------------------------
#
# ImSpector can save a workspace compressed.  Such a file is a 12-byte header and
# one zlib stream holding the normal archive:
#
#     char[3]  "spc"
#     uint8    1                 container version
#     uint32   uncompressed size (of the archive)
#     uint32   Adler-32 of the compressed bytes that follow
#     zlib stream (78 9C ...)
#
# The archive is inflated once into an anonymous temporary file (deleted by the
# OS when the last handle or memory map is closed, also after a crash), so the
# pixel data can be memory-mapped like in an uncompressed file.

_SPC_MAGIC = b"spc"
_SPC_HEADER = struct.Struct("<3sBII")


def compressed_header(path: str) -> dict | None:
    """Header of a compressed ImSpector file ('spc' container), None for a plain archive."""
    with open(_fs_path(path), "rb") as fh:
        head = fh.read(_SPC_HEADER.size + 2)
    if len(head) < _SPC_HEADER.size + 2 or head[:3] != _SPC_MAGIC:
        return None
    cmf, flg = head[_SPC_HEADER.size], head[_SPC_HEADER.size + 1]
    if cmf & 0x0F != 8 or (cmf * 256 + flg) % 31:  # zlib header: deflate, check bits
        return None
    _, version, size, checksum = _SPC_HEADER.unpack(head[:_SPC_HEADER.size])
    return {"container": "spc", "version": version, "size": size, "adler32": checksum}


def _inflate(path: str, header: dict, warn):
    """Inflate the zlib stream of a compressed file into an anonymous temporary file (returned open)."""
    fout = tempfile.TemporaryFile(prefix="msr_inflated_", suffix=".raw")
    d = zlib.decompressobj()
    adler, total, comp = 1, 0, 0
    try:
        with open(_fs_path(path), "rb") as fin:
            fin.seek(_SPC_HEADER.size)
            while not d.eof:
                chunk = fin.read(8 << 20)
                if not chunk:
                    break
                comp += len(chunk)
                adler = zlib.adler32(chunk, adler)
                data = chunk
                while data:  # bounded output per call: zeros compress ~1000 : 1
                    try:
                        out = d.decompress(data, 64 << 20)
                    except zlib.error as exc:
                        raise MSRFormatError(f"{path}: compressed data are corrupt after {total:,} inflated "
                                             f"bytes ({exc})") from None
                    fout.write(out)
                    total += len(out)
                    data = d.unconsumed_tail
                    if d.eof:
                        break
            if not d.eof:
                out = d.flush()
                fout.write(out)
                total += len(out)
                if total == 0:
                    raise MSRFormatError(f"{path}: compressed data are truncated (nothing could be inflated)")
                warn(f"compressed data end early: the file is incomplete ({total:,} bytes inflated"
                     + (f" of {header['size']:,})" if header["size"] > total else ")"))
            rest = fin.read() if d.eof else b""
            if rest or d.unused_data:
                adler = zlib.adler32(rest, adler)
                comp += len(rest)
                warn(f"{len(d.unused_data) + len(rest)} bytes after the compressed data were ignored")
        fout.flush()
    except BaseException:
        fout.close()
        raise
    if d.eof and total % (1 << 32) != header["size"]:
        warn(f"inflated size {total:,} bytes differs from the size in the header ({header['size']:,})")
    if d.eof and adler != header["adler32"]:
        warn(f"Adler-32 of the compressed data is {adler:#010x}, the header says {header['adler32']:#010x}")
    info = dict(header, compressed_bytes=comp + _SPC_HEADER.size, inflated_bytes=total)
    return fout, info


def _printable(s: str) -> bool:
    return all(ch >= " " or ch in "\t\r\n" for ch in s)


def _prod(values) -> int:
    p = 1
    for v in values:
        p *= int(v)
    return p


def _close(a, b, rel: float = 1e-9) -> bool:
    """Equal up to float noise (a step typed back times its steps is not always the recorded length)."""
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    return a == b or (bool(np.isfinite(a) and np.isfinite(b)) and abs(a - b) <= rel * max(abs(a), abs(b)))


def _same_length(length, unit: str, rec_length, rec_unit: str) -> bool:
    """An axis length as set by hand is the recorded one: both unknown, or equal up to float noise in
    the same unit (no unit, as after the structure scan, and 'um' count as µm).  A negative length
    (an axis counted downward) is known."""
    def known(x) -> bool:
        try:
            return bool(np.isfinite(float(x)) and float(x) != 0)
        except (TypeError, ValueError):
            return False

    if not known(length) and not known(rec_length):
        return True
    same_unit = unit == rec_unit or not unit or not rec_unit or {unit, rec_unit} <= {"µm", "um"}
    return known(length) and known(rec_length) and same_unit and _close(length, rec_length)


def length_steps(letter: str, size: int) -> int:
    """Number of steps an axis's recorded length spans (the step is |length| / this).

    ImSpector records x and y as the field of view, *size* pixels wide (pixel size = length / size), but z as
    the scan range from the first plane to the last, *size* - 1 steps apart: 10 µm over 51 planes is a 0.2 µm
    step (the device's PosMin to PosMax).  The z-stacks checked give the step typed when their range is a
    multiple of it, odd ones per size otherwise: 0.1 to 2 µm on the xyz-Table and the z-Stepper (38 to 556
    planes), and stacks named "10umstepsize" exactly 10 µm (620 µm over 63 planes: the xyz-Table fits its range
    to the step).  A z-Stepper range that is no multiple keeps its range: "stepsize_5um", 355.994 µm over 72
    planes, is 5.014 µm.  A mosaic's tile spacing is its xyz-Table X Len / (Res - 1) too.  ImSpector's own
    OME-TIFF export writes length / planes as PhysicalSizeZ (msr_tiff corrects it).  A single plane: its length.
    """
    size = int(size)
    return size - 1 if letter == "Z" and size > 1 else size


def _signed_negative(x) -> bool:
    """A recorded length below 0 (an axis counted downward)."""
    try:
        return bool(np.isfinite(float(x)) and float(x) < 0)
    except (TypeError, ValueError):
        return False


def _median_interval(timestamps) -> float | None:
    """Median frame interval of per-frame times (as :attr:`DataStack.time_increment`), None for < 2 times."""
    if len(timestamps) >= 2:
        d = np.diff(np.asarray(timestamps, dtype=np.float64))
        if np.all(np.isfinite(d)):
            return float(np.median(d))
    return None


AXIS_CONFIG_KEYS = ("FirAxis", "SecAxis", "ThdAxis", "FthAxis")   # ImSpector's "Axis No 1..4"


def axis_config(props: dict) -> list[dict]:
    """The scan axes of a measurement from its axis config (FirAxis, SecAxis, ThdAxis, FthAxis: "Axis No 1..4").

    Each names the device that drove that axis ("xyz-Table Z", "z-Stepper Z", "xyz-Table X" for the tiles of a
    mosaic ...; "None" if unused); the device's settings "<device> <letter>Len" and "<letter>Res" give the scan
    range (µm, negative when the device counted the other way) and the number of positions ('steps': for z the
    planes, Res - 1 steps apart; for a mosaic's x and y the tiles).  PosMin and PosMax are the first and the last
    position for z (also scanned upward: 4.09 -> -5.01 with Len -9.1) and a mosaic's x; a mosaic's y with a
    negative YLen starts at YPosMax (row 0).  One dict per used axis: no (1..4), device, letter, length, steps,
    start (PosMin), end (PosMax) (None if absent).
    """
    out = []
    for no, key in enumerate(AXIS_CONFIG_KEYS, 1):
        dev = props.get(key)
        if not isinstance(dev, str) or dev.strip().lower() in ("", "none"):
            continue
        parts = dev.strip().rsplit(None, 1)
        if len(parts) != 2:
            continue
        prefix, letter = parts

        def num(name, cast=float):
            v = props.get(f"{prefix} {letter}{name}")
            try:
                v = cast(v)
            except (TypeError, ValueError):
                return None
            return v if cast is int or np.isfinite(v) else None

        out.append({"no": no, "device": dev.strip(), "letter": letter.upper(), "length": num("Len"),
                    "steps": num("Res", int), "start": num("PosMin"), "end": num("PosMax")})
    return out


def _parse_meta(text: str) -> dict[str, str]:
    """Parse ImSpector's 'Key::Value::Key::Value::' metadata string."""
    parts = text.split("::")
    if parts and parts[-1] == "":
        parts.pop()
    return {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}


class _Cursor:
    """Little-endian reader over a buffer (bytes or mmap)."""

    __slots__ = ("buf", "pos", "size")

    def __init__(self, buf, pos: int = 0):
        self.buf = buf
        self.pos = pos
        self.size = len(buf)

    def _unpack(self, st: struct.Struct):
        end = self.pos + st.size
        if end > self.size:
            raise MSRFormatError(f"unexpected end of file at offset {self.pos}")
        value = st.unpack_from(self.buf, self.pos)[0]
        self.pos = end
        return value

    def u8(self) -> int:
        return self._unpack(_U8)

    def u16(self) -> int:
        return self._unpack(_U16)

    def i32(self) -> int:
        return self._unpack(_I32)

    def u32(self) -> int:
        return self._unpack(_U32)

    def u64(self) -> int:
        return self._unpack(_U64)

    def f32(self) -> float:
        return self._unpack(_F32)

    def f64(self) -> float:
        return self._unpack(_F64)

    def raw(self, n: int) -> bytes:
        end = self.pos + n
        if n < 0 or end > self.size:
            raise MSRFormatError(f"cannot read {n} bytes at offset {self.pos}")
        data = bytes(self.buf[self.pos:end])
        self.pos = end
        return data

    def _long_length(self, n: int) -> int:
        if n < 0xFFFF:
            return n
        n = self.u32()
        if n < 0xFFFFFFFF:
            return n
        return self.u64()

    def count(self) -> int:
        """CArchive::ReadCount (WORD, escalating to DWORD/QWORD)."""
        return self._long_length(self.u16())

    def cstring(self, max_chars: int = 1 << 28) -> str:
        """CString as written by CArchive::operator<< (AfxReadStringLength)."""
        n = self.u8()
        char_size = 1
        if n == 0xFF:
            n = self.u16()
            if n == 0xFFFE:  # Unicode marker, the real length follows
                char_size = 2
                n = self.u8()
                if n == 0xFF:
                    n = self._long_length(self.u16())
            else:
                n = self._long_length(n)
        if n > max_chars:
            raise MSRFormatError(f"implausible string length {n} at offset {self.pos}")
        raw = self.raw(n * char_size)
        return raw.decode("utf-16-le", "replace") if char_size == 2 else _decode_ansi(raw)


@dataclass
class _ClassInfo:
    name: str
    schema: int
    index: int


class _Archive:
    """Class/object index bookkeeping of an MFC CArchive in load mode.

    Classes and objects share one index space starting at 1 (0 is NULL).  A new
    class is announced by 0xFFFF + CRuntimeClass (schema, name) and gets the
    next index; the object that follows gets the index after that.  Later
    objects of a known class are announced by 0x8000 | class_index.
    """

    def __init__(self, buf):
        self.buf = buf
        self.map: list[Any] = [None]

    def decode_tag(self, pos: int):
        c = _Cursor(self.buf, pos)
        wtag = c.u16()
        if wtag == _NEW_CLASS_TAG:
            schema = c.u16()
            n = c.u16()
            name = c.raw(n) if 0 < n <= 64 else b""
            if not re.fullmatch(rb"[A-Za-z_][A-Za-z0-9_]*", name):
                raise MSRFormatError(f"invalid class declaration at offset {pos}")
            return "new", (name.decode("ascii"), schema), c.pos
        if wtag == _BIG_OBJECT_TAG:
            obtag = c.u32()
        else:
            obtag = ((wtag & _CLASS_TAG) << 16) | (wtag & 0x7FFF)
        if obtag & _BIG_CLASS_TAG:
            return "class", obtag & 0x7FFFFFFF, c.pos
        if obtag == _NULL_TAG:
            return "null", None, c.pos
        return "object", obtag, c.pos

    def is_class(self, index: int) -> bool:
        return 0 < index < len(self.map) and isinstance(self.map[index], _ClassInfo)

    def class_at(self, pos: int) -> str | None:
        """Name of the class announced by an object tag at *pos* (no side effects)."""
        try:
            kind, value, _ = self.decode_tag(pos)
        except MSRFormatError:
            return None
        if kind == "new":
            return value[0]
        if kind == "class" and self.is_class(value):
            return self.map[value].name
        return None

    def force_class(self, index: int, name: str) -> None:
        """Re-synchronise the map after a region could not be parsed."""
        while len(self.map) <= index:
            self.map.append(None)
        self.map[index] = _ClassInfo(name, -1, index)

    def read_object_tag(self, cur: _Cursor) -> _ClassInfo | None:
        """Consume the tag that precedes a serialized CObject and register it."""
        kind, value, nxt = self.decode_tag(cur.pos)
        if kind == "null":
            cur.pos = nxt
            return None
        if kind == "object":
            raise MSRFormatError(f"unsupported object back-reference #{value} at offset {cur.pos}")
        if kind == "new":
            info = _ClassInfo(value[0], value[1], len(self.map))
            self.map.append(info)
        elif self.is_class(value):
            info = self.map[value]
        else:
            raise MSRFormatError(f"reference to unknown class #{value} at offset {cur.pos}")
        cur.pos = nxt
        self.map.append(info.name)  # index of the object instance
        return info


@dataclass
class Property:
    """One ImSpector setting (CProperty)."""

    key: str
    label: str
    type: int  # 1 double, 2/4 int32, 3 float32, 5 string
    group: int
    flags: int
    value: Any


@dataclass
class ImageView:
    """CImageStack: display state of the data stack stored just before it."""

    index: int
    class_name: str
    schema: int
    offset: int
    name: str = ""
    time: str = ""
    source: str = ""
    title: str = ""
    meta: dict = field(default_factory=dict)
    header: dict = field(default_factory=dict)
    slots: list = field(default_factory=list)

    @property
    def lut(self) -> tuple[float, float] | None:
        """(min, max) display range of the primary layer."""
        if self.slots:
            return self.slots[0]["lut_min"], self.slots[0]["lut_max"]
        return None


@dataclass
class DataStack:
    """CDataStack: one detector channel of a measurement, with its pixel data.

    ``sizes``, ``lengths``, ``labels`` and ``units`` describe the four stored
    dimensions, fastest-varying first (X, Y, then e.g. Z or time).
    """

    index: int
    class_name: str
    schema: int
    offset: int
    path: str
    name: str = ""
    time: str = ""
    source: str = ""
    title: str = ""
    meta: dict = field(default_factory=dict)
    channel_id: str = ""
    sizes: list = field(default_factory=list)
    lengths: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    units: list = field(default_factory=list)
    timestamps: list = field(default_factory=list)
    dtype: str = "uint16"
    data_offset: int = 0
    data_end: int = 0
    properties: dict = field(default_factory=dict)
    header: dict = field(default_factory=dict)
    parse_mode: str = "structured"
    view: ImageView | None = None
    camera_stamp: dict | None = None
    # open file the pixels are read from instead of *path* (the inflated archive of a compressed file)
    data_file: Any = field(default=None, repr=False, compare=False)
    # the calibration ImSpector recorded, kept while the user overrides it (set_calibration); None = not overridden
    recorded: dict | None = field(default=None, repr=False, compare=False)
    # an unknown axis (Q) the user declared z or t (set_calibration q_as): {stored dimension: letter}
    axis_as: dict | None = field(default=None, repr=False, compare=False)
    virtual: ClassVar[bool] = False  # True for stacks made from others (msr_mosaic.MosaicStack)

    # -- geometry ---------------------------------------------------------

    def _letters(self, declared: bool = True) -> list[str]:
        letters = ["X", "Y"]
        for k, (size, label) in enumerate(zip(self.sizes[2:], self.labels[2:]), start=2):
            letter = _axis_letter(label) if size > 1 else ""
            if size > 1 and not letter:
                letter = "Q"
            if declared and size > 1 and self.axis_as and k in self.axis_as:
                letter = self.axis_as[k]
            if letter and letter in letters:
                letter = next((c for c in "QZTC" if c not in letters), "Q")
            letters.append(letter)
        return letters

    @property
    def dim_letters(self) -> list[str]:
        """Axis code per stored dimension ('' for unused singleton dimensions)."""
        return self._letters()

    def unknown_axes(self) -> list[tuple[int, str, int]]:
        """(stored dimension, label, size) of the axes ImSpector did not name as x, y, z, t etc. (Q), also when
        set_calibration declared one z or t, e.g. a z scan driven by a script ('Python Ax')."""
        return [(k, (self.labels[k] if k < len(self.labels) else "").strip(), int(self.sizes[k]))
                for k, c in enumerate(self._letters(declared=False)) if c == "Q"]

    @property
    def axes(self) -> str:
        """Axes of :meth:`asarray` (slowest first), e.g. 'TYX'."""
        return "".join(reversed([c for c in self.dim_letters if c]))

    @property
    def shape(self) -> tuple[int, ...]:
        return tuple(int(s) for s, c in zip(reversed(self.sizes), reversed(self.dim_letters)) if c)

    def axis_info(self, letter: str) -> dict | None:
        for i, c in enumerate(self.dim_letters):
            if c == letter:
                return {
                    "size": int(self.sizes[i]),
                    "length": float(self.lengths[i]) if i < len(self.lengths) else 0.0,
                    "label": self.labels[i] if i < len(self.labels) else "",
                    "unit": self.units[i] if i < len(self.units) else "",
                }
        return None

    def step(self, letter: str) -> float | None:
        """Physical step size along an axis: the pixel size for x and y (|length| / size), the distance of
        neighbouring planes for z (|length| / (size - 1): ImSpector's z length runs from the first plane to
        the last, see :func:`length_steps`).

        ImSpector records a negative length for an axis counted downward (z of a stack scanned upward: a scan
        from 0 to -555 µm); the step is the same, the planes keep the recorded order.
        """
        info = self.axis_info(letter)
        if not info or info["size"] <= 0 or not np.isfinite(info["length"]) or info["length"] == 0:
            return None
        return abs(info["length"]) / length_steps(letter, info["size"])

    @property
    def z_scan(self) -> dict | None:
        """The z axis of the measurement from its axis config (see :func:`axis_config`): device, length (µm,
        negative when z was counted the other way), steps, start and end; None without a z device."""
        devices = [a for a in axis_config(self.properties) if a["letter"] == "Z"]
        if not devices:
            return None
        k = self.dim_letters.index("Z") if "Z" in self.dim_letters else None
        if k is not None and self.axis_as and k in self.axis_as:
            return None   # an unknown axis declared z (Tools ▸ Calibration): no z device of the measurement drove it
        label = self.labels[k].strip() if k is not None and k < len(self.labels) else ""
        return next((a for a in devices if a["device"] == label), devices[0])

    @property
    def pixel_size(self) -> tuple[float | None, float | None]:
        """(x, y) pixel size in the unit of the X/Y axes (normally µm)."""
        return self.step("X"), self.step("Y")

    @property
    def time_increment(self) -> float | None:
        """Frame interval in seconds, from the per-frame timestamps if present."""
        if len(self.timestamps) >= 2:
            d = np.diff(np.asarray(self.timestamps, dtype=np.float64))
            if np.all(np.isfinite(d)):
                return float(np.median(d))
        return self.step("T")

    @property
    def nbytes(self) -> int:
        return _prod(self.sizes) * np.dtype(self.dtype).itemsize

    # -- calibration override ----------------------------------------------

    @property
    def calibration_overridden(self) -> bool:
        return self.recorded is not None

    def set_calibration(self, pixel_size: float | None = None, z_step: float | None = None,
                        frame_interval: float | None = None, frames: str | None = None,
                        q_as: str | None = None) -> None:
        """Override the recorded pixel size and z step (µm) and frame interval (s), in memory only.

        For files whose recorded calibration is known to be wrong; the .msr file is not changed.
        0 makes a value unknown, None keeps it.  A frame interval replaces the per-frame times (unless
        it is their recorded median: they stay).  A value equal to the recorded one up to float noise
        counts as the recorded one; when nothing differs from the recording any more, the override ends.
        *q_as* "Z" or "T" declares the stack's unknown axis (Q, :meth:`unknown_axes`) z or time, e.g. a z
        scan a script drove: its recorded length (no unit) is taken in µm or s, so a z step follows from it
        as for any z axis (length / (planes - 1)); "Q" undoes that, None keeps it.  ValueError if the stack
        has no unknown axis or already has that axis.
        *frames* exists for the signature of :meth:`msr_tiff.TIFFStack.set_calibration` and is ignored.
        The recorded values stay in :attr:`recorded`; :meth:`restore_calibration` puts them back.
        """
        if self.virtual:
            raise ValueError("the calibration of a mosaic follows its tiles")
        if q_as is not None:
            unknown = self.unknown_axes()
            if not unknown:
                raise ValueError("the stack has no unknown axis")
            q_as = str(q_as).upper()
            if q_as not in ("Z", "T", "Q"):
                raise ValueError(f"an unknown axis can be Z or T, not {q_as!r}")
            if q_as != "Q" and q_as in self._letters(declared=False):
                raise ValueError(f"the stack has a {q_as} axis already")
        if self.recorded is None:
            self.recorded = {"lengths": list(self.lengths), "units": list(self.units),
                             "timestamps": list(self.timestamps)}
        rec = self.recorded
        n = len(self.sizes)   # stacks found by the structure scan have no units (and may lack lengths)
        rec_lengths = list(rec["lengths"]) + [0.0] * (n - len(rec["lengths"]))
        rec_units = list(rec["units"]) + [""] * (n - len(rec["units"]))
        self.lengths = list(self.lengths) + [0.0] * (n - len(self.lengths))
        self.units = list(self.units) + [""] * (n - len(self.units))
        if q_as is not None:
            k = unknown[0][0]
            before = (self.axis_as or {}).get(k, "Q")
            if q_as != before:   # declared anew: from the recorded length (a step set for the other letter goes)
                self.axis_as = None if q_as == "Q" else {k: q_as}
                self.lengths[k] = rec_lengths[k]
                self.units[k] = (rec_units[k] if q_as == "Q" else
                                 ("µm" if q_as == "Z" else "s") if rec_lengths[k] else "")
        def length(value: float, k: int) -> float:
            """value per step as the length of dimension k (z: first to last plane), counted the way
            ImSpector recorded it"""
            v = value * length_steps(self.dim_letters[k], self.sizes[k])
            return -v if _signed_negative(rec_lengths[k]) else v

        if pixel_size is not None:
            for k in (0, 1):
                self.lengths[k] = length(pixel_size, k) if pixel_size > 0 else 0.0
                self.units[k] = "µm" if pixel_size > 0 else ""
        for letter, value, unit in (("Z", z_step, "µm"), ("T", frame_interval, "s")):
            k = next((i for i, c in enumerate(self.dim_letters) if c == letter), None)
            if value is not None and k is not None:
                self.lengths[k] = length(value, k) if value > 0 else 0.0
                self.units[k] = unit if value > 0 else ""
                if letter == "T":
                    median = _median_interval(rec["timestamps"])
                    if value > 0 and median is not None and _close(value, median):
                        # the recorded per-frame times give this interval: they stay as recorded
                        self.lengths[k], self.units[k] = rec_lengths[k], rec_units[k]
                        self.timestamps = list(rec["timestamps"])
                    else:
                        self.timestamps = []
        for k in range(n):   # as recorded up to float noise (a value typed back): exactly as recorded
            if self.axis_as and k in self.axis_as:
                continue   # a declared axis keeps its unit (the recorded one is empty)
            if _same_length(self.lengths[k], self.units[k], rec_lengths[k], rec_units[k]):
                self.lengths[k], self.units[k] = rec_lengths[k], rec_units[k]
        if (self.lengths == rec_lengths and self.units == rec_units and self.timestamps == rec["timestamps"]
                and not self.axis_as):
            self.restore_calibration()   # the same as recorded: no override

    def restore_calibration(self) -> None:
        """Back to the calibration ImSpector recorded (an unknown axis declared z or t is unknown again)."""
        if self.recorded is not None:
            self.lengths = list(self.recorded["lengths"])
            self.units = list(self.recorded["units"])
            self.timestamps = list(self.recorded["timestamps"])
            self.recorded = None
        self.axis_as = None

    # -- position and mosaic --------------------------------------------------

    @property
    def offsets(self) -> list[float] | None:
        """Physical start of the four stored dimensions (as ImSpector's TIFF export 'Offset_0..3').

        For the tiles of a mosaic, X/Y are the stage position (µm) of the tile.
        """
        v = self.header.get("vectors") or []
        if len(v) >= 3:
            return [float(v[1][0]), float(v[1][1]), float(v[2][0]), float(v[2][1])]
        return None

    @property
    def split_axes(self) -> list[tuple[str, int, int]]:
        """Loops this stack is one element of: (axis name, index, count), e.g. ('xyz-Table X', 1, 3)."""
        names = self.header.get("axis_names") or []
        counts = self.header.get("axis_ints_3") or []
        index = self.header.get("split_index") or []
        out = []
        for k, name in enumerate(names):
            n = int(counts[k]) if k < len(counts) else 1
            if name and name.lower() != "none" and n > 1:
                out.append((name, int(index[k]) if k < len(index) else 0, n))
        return out

    # -- data -------------------------------------------------------------

    def asarray(self) -> np.memmap:
        """Pixel data as a read-only memory map with axes :attr:`axes`."""
        full = tuple(int(s) for s in reversed(self.sizes))
        src = self.data_file
        if src is None:
            src = _fs_path(self.path)
        elif src.closed:
            raise ValueError(f"{os.path.basename(self.path)} was closed")
        arr = np.memmap(src, dtype=np.dtype(self.dtype).newbyteorder("<"),
                        mode="r", offset=self.data_offset, shape=full)
        return arr.reshape(self.shape)


def _axis_letter(label: str) -> str:
    text = label.strip()
    low = text.lower()
    if not text or low == "none":
        return ""
    for letter, words in (("H", ("tcspc", "tdc", "lifetime", "flim")),
                          ("E", ("lambda", "wavelength", "spectr")),
                          ("C", ("channel",))):
        if any(w in low for w in words):
            return letter
    last = text.split()[-1].upper()
    if last in ("X", "Y", "Z", "T"):
        return last
    for letter, words in (("R", ("tile", "mosaic")), ("A", ("angle",)), ("P", ("phase",)),
                          ("T", ("time",))):
        if any(w in low for w in words):
            return letter
    return "Q"


def _decode_pco_stamp(row: np.ndarray) -> dict | None:
    """Decode the BCD time stamp PCO cameras write into the first 14 pixels."""
    if row.size < 14:
        return None
    digits = []
    for v in row[:14].tolist():
        hi, lo = (int(v) >> 4), (int(v) & 0xF)
        if int(v) > 0xFF or hi > 9 or lo > 9:
            return None
        digits.append(hi * 10 + lo)
    counter = digits[0] * 1_000_000 + digits[1] * 10_000 + digits[2] * 100 + digits[3]
    year, month, day = digits[4] * 100 + digits[5], digits[6], digits[7]
    hour, minute, sec = digits[8], digits[9], digits[10]
    usec = digits[11] * 10_000 + digits[12] * 100 + digits[13]
    if not (1990 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31
            and hour < 24 and minute < 60 and sec < 60):
        return None
    return {"image_counter": counter,
            "time": f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{sec:02d}.{usec:06d}"}


class MSRFile:
    """A Miltenyi Biotec (formerly LaVision BioTec) ImSpector .msr file.

    Attributes:
        version: file format version (first int32 of the archive).
        properties: global settings {key: value}.
        stacks: list of :class:`DataStack` (the image data).
        views: list of :class:`ImageView` (display settings).
        property_sets: saved measurement property sets.
        labels: {property key: human readable label}.
        warnings: problems encountered while parsing.
    """

    def __init__(self, path):
        self.path = os.fspath(path)
        self.warnings: list[str] = []
        self.compression: dict | None = None  # header and sizes of a compressed ('spc') file
        self._fh = None
        self._buf = None
        self._inflated = None                 # open temporary file holding the inflated archive
        header = compressed_header(self.path)
        try:
            if header is not None:
                self._inflated, self.compression = _inflate(self.path, header, self._warn)
                self._fh = self._inflated
            else:
                self._fh = open(_fs_path(self.path), "rb")
            try:
                self._buf = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)
            except ValueError:
                raise MSRFormatError(f"{self.path}: empty file") from None
        except BaseException:
            self.close()
            raise
        self.size = len(self._buf)
        self._ar = _Archive(self._buf)
        self.version: int | None = None
        self.properties: dict[str, Any] = {}
        self.document: dict[str, Any] = {}
        self.stacks: list[DataStack] = []
        self.views: list[ImageView] = []
        self.property_sets: list[dict] = []
        self.labels: dict[str, str] = {}
        try:
            self._parse()
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if getattr(self, "_buf", None) is not None:
            self._buf.close()
            self._buf = None
        if getattr(self, "_fh", None) is not None:
            self._fh.close()  # an inflated temporary file is deleted once no memory map uses it
            self._fh = None
        self._inflated = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _warn(self, msg: str) -> None:
        self.warnings.append(msg)

    # -- top level ------------------------------------------------------------

    def _parse(self) -> None:
        cur = _Cursor(self._buf)
        self.version = cur.i32()
        if self._property_list_score(cur.pos) == 2:
            props, trailer = self._read_property_list(cur)
            self.properties = self._props_to_dict(props)
            self.document["global_property_count"] = len(props)
        array_pos = self._find_stack_array(cur.pos)
        if array_pos is None:
            raise MSRFormatError(f"{self.path}: no image stacks found (not an ImSpector .msr file?)")
        self._read_document_fields(cur.pos, array_pos)
        cur.pos = array_pos
        count = cur.count()
        self.document["stack_array_count"] = count
        last_stack = None
        for i in range(count):
            start = cur.pos
            try:
                self._repair_class_ref(cur.pos)
                info = self._ar.read_object_tag(cur)
                if info is None:
                    continue
                if info.name == "CImageStack":
                    view = self._parse_image_view(cur, i, info, start, i == count - 1)
                    self.views.append(view)
                    if last_stack is not None and last_stack.view is None:
                        last_stack.view = view
                else:
                    last_stack = self._parse_data_stack(cur, i, info, start)
                    self.stacks.append(last_stack)
            except MSRFormatError as exc:
                self._warn(f"stack array element {i} at offset {start}: {exc}")
                nxt = self._resync(start + 2, i == count - 1)
                if nxt is None:
                    break
                cur.pos = nxt
        try:
            self._parse_tail(cur.pos)
        except MSRFormatError as exc:
            self._warn(f"property sets at end of file: {exc}")

    def _find_stack_array(self, pos: int) -> int | None:
        """Offset of the stack-array count: WORD n followed by a new-class tag."""
        for m in _NEW_CLASS_RE.finditer(self._buf, pos, min(self.size, pos + (1 << 20))):
            n = _U16.unpack(m.group(2))[0]
            name = m.group(3)[:n]
            if len(name) != n or name == b"CProperty":
                continue
            p = m.start() - 2
            if p < pos or not 0 < _U16.unpack_from(self._buf, p)[0] < 0xFFFF:
                continue
            if self._base_header_ok(m.start() + 6 + n):
                return p
        return None

    def _read_document_fields(self, start: int, end: int) -> None:
        cur = _Cursor(self._buf, start)
        strings = []
        try:
            while cur.pos < end and len(strings) < 2:
                strings.append(cur.cstring(4096))
        except MSRFormatError:
            pass
        self.document["strings"] = strings
        if cur.pos < end and end - cur.pos <= 4096:
            rest = bytes(self._buf[cur.pos:end])
            if any(rest):
                self.document["raw"] = rest.hex(" ")

    def _parse_tail(self, pos: int) -> None:
        m = re.compile(rb"\xff\xff..\x0a\x00CPropArray", re.S).search(self._buf, pos)
        if m is None:
            return
        cur = _Cursor(self._buf, m.start())
        self._ar.read_object_tag(cur)
        current: dict | None = None
        # Each set: a small header list (propset_label, seq_autosave_prefix,
        # propset_id) followed by the list of settings it stores.
        while cur.pos < self.size - 2 and self._property_list_score(cur.pos) == 2:
            props, _ = self._read_property_list(cur)
            if all(p.key.startswith(("propset_", "seq_")) for p in props):
                current = {p.key: p.value for p in props}
                current["properties"] = {}
                self.property_sets.append(current)
            else:
                if current is None:
                    current = {"properties": {}}
                    self.property_sets.append(current)
                current["properties"].update(self._props_to_dict(props))

    # -- properties -------------------------------------------------------

    def _props_to_dict(self, props: list[Property]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for p in props:
            self.labels.setdefault(p.key, p.label)
            out[p.key] = p.value
        return out

    def _read_property(self, cur: _Cursor) -> Property:
        key = cur.cstring(4096)
        typ = cur.i32()
        label = cur.cstring(4096)
        group = cur.u16()
        flags = cur.u16()
        if typ == 1:
            value = cur.f64()
        elif typ in (2, 4):
            value = cur.i32()
        elif typ == 3:
            value = cur.f32()
        elif typ == 5:
            value = cur.cstring()
        else:
            value = self._read_unknown_value(cur, key, typ)
        return Property(key, label, typ, group, flags, value)

    def _read_unknown_value(self, cur: _Cursor, key: str, typ: int) -> str:
        # Choose the value size after which the next property tag follows.
        size = 4
        for n in (4, 8, 1, 2, 0, 16):
            if self._ar.class_at(cur.pos + n) == "CProperty":
                size = n
                break
        self._warn(f"property {key!r}: unknown value type {typ}, read {size} raw bytes")
        return cur.raw(size).hex()

    def _read_property_list(self, cur: _Cursor) -> tuple[list[Property], int]:
        """count + CProperty objects + int32 trailer."""
        n = cur.count()
        props = []
        for _ in range(n):
            info = self._ar.read_object_tag(cur)
            if info is None:
                continue
            if info.name != "CProperty":
                raise MSRFormatError(f"expected CProperty, found {info.name} at offset {cur.pos}")
            props.append(self._read_property(cur))
        return props, cur.i32()

    def _property_list_score(self, pos: int) -> int:
        """2: a (non-empty) property list starts at pos, 1: maybe (empty list), 0: no."""
        try:
            c = _Cursor(self._buf, pos)
            n = c.count()
            if n == 0:
                return 1 if c.i32() == 1 else 0
            if n > 10_000_000 or self._ar.class_at(c.pos) != "CProperty":
                return 0
            c.pos = self._ar.decode_tag(c.pos)[2]
            key = c.cstring(4096)
            typ = c.i32()
            label = c.cstring(4096)
            return 2 if 0 <= typ < 64 and key and _printable(key) and _printable(label) else 0
        except MSRFormatError:
            return 0

    # -- common stack header ------------------------------------------------

    def _read_base_header(self, cur: _Cursor, obj) -> None:
        obj.header["base_version"] = cur.i32()
        obj.name = cur.cstring()
        obj.time = cur.cstring()
        if "\n" in obj.time or len(obj.time) > 32:
            # not a time stamp ('12:26:01'): in AO measurements of 2023/24 (one Camera or PMT stack each, its header
            # read by the structure scan) this string holds the Python script that ran (200-500 lines). Kept here;
            # as the time it filled the file list and made the export file name too long to write.
            obj.header["time_field"] = obj.time
            obj.time = ""
        obj.source = cur.cstring()
        extra = [cur.cstring(), cur.cstring()]
        obj.title = cur.cstring()
        obj.meta = _parse_meta(cur.cstring())
        if any(extra):
            obj.header["base_strings"] = extra

    def _base_header_ok(self, pos: int) -> bool:
        try:
            c = _Cursor(self._buf, pos)
            if not 0 < c.i32() < 1000:
                return False
            return all(_printable(c.cstring(1 << 16)) for _ in range(7))
        except MSRFormatError:
            return False

    def _repair_class_ref(self, pos: int) -> None:
        """If the index map lost sync, identify a stack class by its layout."""
        try:
            kind, value, nxt = self._ar.decode_tag(pos)
        except MSRFormatError:
            return
        if kind != "class" or self._ar.is_class(value) or not self._base_header_ok(nxt):
            return
        c = _Cursor(self._buf, nxt)
        c.i32()
        for _ in range(7):
            c.cstring()
        version = c.i32()
        name = "CImageStack" if version == 5 else "CDataStack"
        self._ar.force_class(value, name)
        self._warn(f"class index #{value} at offset {pos} re-synchronised as {name}")

    def _is_next_element(self, pos: int, is_last: bool) -> bool:
        if is_last:
            try:
                c = _Cursor(self._buf, pos)
                n = c.count()
            except MSRFormatError:
                return pos >= self.size
            return n == 0 or self._ar.class_at(c.pos) is not None
        name = self._ar.class_at(pos)
        if name is None:
            return False
        return self._base_header_ok(self._ar.decode_tag(pos)[2])

    def _resync(self, pos: int, is_last: bool) -> int | None:
        """Find the start of the next stack-array element (or the array end)."""
        limit = min(self.size, pos + (1 << 26))
        cands = []
        for m in _NEW_CLASS_RE.finditer(self._buf, pos, limit):
            cands.append(m.start() - 2 if is_last else m.start())
            if len(cands) > 64:
                break
        if not is_last:
            for idx, item in enumerate(self._ar.map):
                if isinstance(item, _ClassInfo) and item.name != "CProperty":
                    tag = (_U16.pack(_CLASS_TAG | idx) if idx < _BIG_OBJECT_TAG
                           else _U16.pack(_BIG_OBJECT_TAG) + _U32.pack(_BIG_CLASS_TAG | idx))
                    p = self._buf.find(tag, pos, limit)
                    while p != -1:
                        if self._is_next_element(p, False):
                            cands.append(p)
                            break
                        p = self._buf.find(tag, p + 1, limit)
        for p in sorted(cands):
            if p >= pos and self._is_next_element(p, is_last):
                return p
        return None

    # -- CDataStack -------------------------------------------------------------

    def _parse_data_stack(self, cur: _Cursor, index: int, info: _ClassInfo, start: int) -> DataStack:
        s = DataStack(index=index, class_name=info.name, schema=info.schema, offset=start,
                      path=self.path, data_file=self._inflated)
        self._read_base_header(cur, s)
        body = cur.pos
        error = None
        ok = False
        try:
            self._read_stack_header_v17(cur, s)
            self._read_data_array(cur, s)
            ok = self._locate_data_end(s)
            if not ok:
                error = "pixel block does not end at a property list"
        except MSRFormatError as exc:
            error = str(exc)
        if not ok:
            s.header = {k: s.header[k] for k in ("base_version", "time_field") if k in s.header}
            s.timestamps, s.units = [], []
            if not self._scan_for_data_array(body, s):
                raise MSRFormatError(f"{info.name} (schema {info.schema}): no pixel block found ({error})")
            s.parse_mode = "scanned"
            self._warn(f"stack {index} ({s.source}): header layout not recognised ({error}); "
                       f"pixel block located by structure scan")
        cur.pos = s.data_end
        props, trailer = self._read_property_list(cur)
        s.properties = self._props_to_dict(props)
        s.header["settings_count"] = len(props)
        self._apply_axis_config(s)
        if s.dtype == "uint16" and s.sizes[0] >= 14:
            s.camera_stamp = _decode_pco_stamp(s.asarray().reshape(-1)[:14])
        return s

    def _apply_axis_config(self, s: DataStack) -> None:
        """Check the stack's z axis against the axis config of its measurement (the device that drove z, its Len
        and Res), and fill what the stack lacks: a z axis without a label (the planes of the z device) gets the
        device's name, a z axis without a length gets Len / (Res - 1) per plane step (Len runs from PosMin to
        PosMax, Res counts the planes: :func:`length_steps`).  A stack and an axis config that
        disagree keep the stack's values (they describe the stored planes), with a warning."""
        devices = [a for a in axis_config(s.properties) if a["letter"] == "Z" and a["steps"] and a["steps"] > 0]
        if not devices or len(s.sizes) < 3:
            return
        dims = range(2, min(len(s.sizes), 4))
        k = next((i for i in dims if s.dim_letters[i] == "Z"), None)
        if k is None:   # no axis labelled z: the planes of a z device (unlabelled, or an unknown label)
            k = next((i for i in dims if s.sizes[i] > 1 and s.dim_letters[i] in ("", "Q")
                      and any(a["steps"] == s.sizes[i] for a in devices)), None)
            if k is None:
                return
            dev = next(a for a in devices if a["steps"] == s.sizes[k])
            s.labels = list(s.labels) + [""] * (len(s.sizes) - len(s.labels))
            self._warn(f"stack {s.index} ({s.source}): axis {k + 1} ({s.labels[k] or 'no label'!r}, {s.sizes[k]} planes) "
                       f"taken as z of {dev['device']} (axis config)")
            s.labels[k] = dev["device"]
            s.header["z_from_axis_config"] = "label"
        label = s.labels[k].strip() if k < len(s.labels) else ""
        dev = next((a for a in devices if a["device"] == label), devices[0])
        if dev["length"] is None or dev["length"] == 0:
            return
        length = s.lengths[k] if k < len(s.lengths) else 0.0
        known = bool(np.isfinite(length) and length != 0)
        step_dev = dev["length"] / length_steps("Z", dev["steps"])   # Len runs from PosMin to PosMax
        if not known:
            s.lengths = list(s.lengths) + [0.0] * (len(s.sizes) - len(s.lengths))
            s.lengths[k] = step_dev * length_steps("Z", s.sizes[k])
            s.header["z_from_axis_config"] = "length" if "z_from_axis_config" not in s.header else "label, length"
            self._warn(f"stack {s.index} ({s.source}): no z length stored; {s.lengths[k]:g} from the axis config "
                       f"({dev['device']}: {dev['length']:g} over {dev['steps']} planes)")
        elif not _close(length / length_steps("Z", s.sizes[k]), step_dev, 1e-4):
            self._warn(f"stack {s.index} ({s.source}): z step {length / length_steps('Z', s.sizes[k]):g} (stored) "
                       f"differs from the axis "
                       f"config ({dev['device']}: {dev['length']:g} over {dev['steps']} planes); the stored one is used")

    def _read_stack_header_v17(self, cur: _Cursor, s: DataStack) -> None:
        """Header fields between the metadata string and the data array.

        Layout decoded from ImSpector Pro 7.6 files (CDataStack schema 17) and checked on 7.2.5 files, which
        fill the per-plane power list the 7.6 samples leave empty.  Blocks that were zero in all samples
        are kept as raw bytes and reported only when non-zero.
        """
        h = s.header
        unknown: dict[str, Any] = {}

        def raw(name: str, n: int) -> None:
            b = cur.raw(n)
            if any(b):
                unknown[name] = b.hex(" ")

        h["version"] = cur.i32()
        raw("a", 34)
        h["preview_binning"] = [cur.i32(), cur.i32(), cur.i32()]  # e.g. 8,0,8 for 2048 px
        raw("b", 3)
        h["loop_counts"] = [cur.i32(), cur.i32(), cur.i32()]  # e.g. frames, 0, 1
        raw("c", 8)
        h["int_d"] = cur.i32()
        raw("e", 1)
        h["double_f"] = cur.f64()  # 4000.0 in all samples
        raw("g", 16)
        h["axis_ints_1"] = [cur.i32() for _ in range(8)]
        h["records"] = [cur.u64() for _ in range(4)]
        h["axis_ints_2"] = [cur.i32() for _ in range(4)]
        raw("h", 16)
        h["axis_names"] = [cur.cstring(4096) for _ in range(8)]  # loops the measurement was split by
        h["split_index"] = [cur.i32() for _ in range(8)]  # position of this stack in each loop (mosaic tile)
        h["axis_ints_3"] = [cur.i32() for _ in range(8)]  # length of each loop (e.g. 3, 3 for a 3x3 mosaic)
        raw("j", 36)
        h["int_k"] = cur.i32()  # -1 (7.6), 0 (7.2.5)
        # int32 n, float32[n]: laser power per plane of a z power ramp ('xyz-Table PowerIncr', e.g. 6 -> 50 over
        # 556 planes); 7.2.5 writes one value per plane (zeros without a ramp), the 7.6 samples none
        n = cur.i32()
        # real counts are the planes (124, 556); garbage of an unknown layout must fall back to the structure scan,
        # not allocate gigabytes (a cap far above any z-stack, and no copy)
        if not 0 <= n <= min(1 << 16, (self.size - cur.pos) // 4):
            raise MSRFormatError(f"implausible per-plane power count {n}")
        power = np.frombuffer(self._buf, "<f4", n, cur.pos)
        cur.pos += 4 * n
        if np.any(power):
            h["plane_power"] = power.astype(float).tolist()
        raw("l", 12)
        s.units = [cur.cstring(64) for _ in range(4)]
        raw("m", 44)
        n = cur.i32()
        if not 0 <= n <= (self.size - cur.pos) // 4:
            raise MSRFormatError(f"implausible timestamp count {n}")
        s.timestamps = list(np.frombuffer(cur.raw(4 * n), "<f4").astype(float))
        raw("n", 8)
        n = cur.i32()
        if not 0 <= n <= 64:
            raise MSRFormatError(f"implausible vector count {n}")
        # entry 1: offset of X, Y (stage position of a mosaic tile, -FOV/2 for the camera); entry 2: of dims 3, 4
        h["vectors"] = [[cur.f32(), cur.f32()] for _ in range(n)]
        if unknown:
            h["unknown_nonzero"] = unknown

    def _read_data_array(self, cur: _Cursor, s: DataStack) -> None:
        s.channel_id = cur.cstring(4096)
        s.header["array_version"] = cur.i32()
        s.header["array_type"] = cur.u16()
        s.sizes = [cur.i32() for _ in range(4)]
        s.lengths = [cur.f32() for _ in range(4)]
        s.labels = [cur.cstring(4096) for _ in range(4)]
        s.data_offset = cur.pos
        if not all(0 < v < (1 << 30) for v in s.sizes):
            raise MSRFormatError(f"implausible dimensions {s.sizes}")

    def _locate_data_end(self, s: DataStack) -> bool:
        """Infer bytes/pixel: the pixel block must be followed by a property list."""
        nvox = _prod(s.sizes)
        best = None
        for bpp in (2, 1, 4, 8):
            end = s.data_offset + nvox * bpp
            if end > self.size:
                continue
            score = self._property_list_score(end)
            if score == 2:
                best = (bpp, end)
                break
            if score == 1 and best is None:
                best = (bpp, end)
        if best is None:
            return False
        bpp, s.data_end = best
        if bpp == 4:
            s.dtype = self._guess_4byte_dtype(s)
        else:
            s.dtype = {1: "uint8", 2: "uint16", 8: "float64"}[bpp]
        return True

    def _guess_4byte_dtype(self, s: DataStack) -> str:
        sample = np.frombuffer(self._buf, "<u4", min(_prod(s.sizes), 1 << 16), s.data_offset)
        exponents = (sample >> 23) & 0xFF
        floaty = np.mean((exponents > 96) & (exponents < 160) | (sample == 0))
        dtype = "float32" if floaty > 0.99 else "uint32"
        self._warn(f"stack {s.index}: 4 bytes/pixel, guessed {dtype}")
        return dtype

    def _scan_for_data_array(self, start: int, s: DataStack) -> bool:
        """Fallback: locate 'channel id, dims, lengths, labels, pixels' by structure."""
        limit = min(self.size, start + (1 << 24))
        for m in _CHANNEL_ID_RE.finditer(self._buf, start, limit):
            if m.group(1)[0] != len(m.group(2)):
                continue
            cur = _Cursor(self._buf, m.start())
            try:
                self._read_data_array(cur, s)
                if not all(np.isfinite(s.lengths)) or not all(_printable(x) for x in s.labels):
                    continue
                if self._locate_data_end(s):
                    self._scan_timestamps(start, m.start(), s)
                    return True
            except MSRFormatError:
                continue
        return False

    def _scan_timestamps(self, lo: int, hi: int, s: DataStack) -> None:
        letters = s.dim_letters
        if "T" not in letters:
            return
        n = s.sizes[letters.index("T")]
        needle = _I32.pack(n)
        p = self._buf.find(needle, lo, hi)
        while p != -1 and p + 4 + 4 * n <= hi:
            with np.errstate(invalid="ignore"):
                ts = np.frombuffer(self._buf, "<f4", n, p + 4).astype(float)
            if np.all(np.isfinite(ts)) and np.all(np.diff(ts) >= 0) and ts[-1] > ts[0]:
                s.timestamps = list(ts)
                return
            p = self._buf.find(needle, p + 1, hi)

    # -- CImageStack ------------------------------------------------------------

    def _parse_image_view(self, cur: _Cursor, index: int, info: _ClassInfo, start: int,
                          is_last: bool) -> ImageView:
        v = ImageView(index=index, class_name=info.name, schema=info.schema, offset=start)
        self._read_base_header(cur, v)
        ok = False
        try:
            h = v.header
            h["version"] = cur.i32()
            h["ints_a"] = [cur.i32(), cur.i32(), cur.i32()]
            h["display_max"] = cur.f64()
            h["display_min"] = cur.f64()
            h["int_b"] = cur.i32()
            h["zoom"] = cur.f32()
            h["current_plane"] = cur.i32()
            h["ints_c"] = [cur.i32(), cur.i32()]
            h["word_d"] = cur.u16()
            while self._view_slot_ok(cur.pos):
                v.slots.append(self._read_view_slot(cur))
            ok = self._is_next_element(cur.pos, is_last)
        except MSRFormatError:
            ok = False
        if not ok:
            nxt = self._resync(start + 2, is_last)
            if nxt is None:
                raise MSRFormatError("cannot find the end of the CImageStack")
            if v.header.get("version") != 5:
                self._warn(f"view {index}: layout not recognised, skipped")
            cur.pos = nxt
        return v

    def _view_slot_ok(self, pos: int) -> bool:
        try:
            c = _Cursor(self._buf, pos)
            if not 0 < c.i32() < 100:
                return False
            if not all(_printable(c.cstring(1 << 16)) for _ in range(7)):
                return False
            return c.pos + 50 <= self.size
        except MSRFormatError:
            return False

    def _read_view_slot(self, cur: _Cursor) -> dict:
        slot: dict[str, Any] = {"base_version": cur.i32()}
        strings = [cur.cstring() for _ in range(7)]
        if any(strings[:6]):
            slot["strings"] = strings[:6]
        slot["meta"] = _parse_meta(strings[6])
        slot["ints"] = [cur.i32() for _ in range(4)]
        slot["lut_min"] = cur.f64()
        slot["lut_max"] = cur.f64()
        slot["byte_a"] = cur.u8()
        slot["mode"] = cur.u8()
        rgb = cur.raw(4)
        slot["color"] = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
        slot["word_b"] = cur.u16()
        slot["gamma"] = cur.f32()
        tail = cur.raw(6)
        if any(tail):
            slot["tail"] = tail.hex(" ")
        return slot

    # -- output -----------------------------------------------------------------

    def summary(self) -> str:
        lines = [f"{os.path.basename(self.path)}: format version {self.version}, "
                 f"{len(self.properties)} global settings, {sum(not s.virtual for s in self.stacks)} data stacks"
                 + (f", zlib-compressed ({self.compression['compressed_bytes'] / 1e6:.1f} MB -> "
                    f"{self.compression['inflated_bytes'] / 1e6:.1f} MB)" if self.compression else "")]
        for s in self.stacks:
            if s.virtual:
                continue
            px = s.pixel_size[0]
            dt = s.time_increment if "T" in s.axes else None
            lines.append(
                f"  #{s.index:<2} {s.source:<12} {s.channel_id:<18} {s.time:<9} "
                f"{s.axes:<5} {'x'.join(map(str, s.shape)):<16} {s.dtype:<8}"
                + (f" {px:.4g} {(s.units[0] if s.units else '').replace('µ', 'u')}/px" if px else "")
                + (f"  dt={dt:.4g}s" if dt else "")
                + ("" if s.parse_mode == "structured" else "  [scanned]"))
        for w in self.warnings:
            lines.append(f"  warning: {w}")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        def stack_dict(s: DataStack) -> dict:
            d = {
                "index": s.index, "class": s.class_name, "schema": s.schema,
                "source": s.source, "channel_id": s.channel_id, "time": s.time,
                "name": s.name, "title": s.title,
                "axes": s.axes, "shape": list(s.shape), "dtype": s.dtype,
                "sizes": s.sizes, "lengths": s.lengths, "labels": s.labels, "units": s.units,
                "pixel_size": list(s.pixel_size), "time_increment": s.time_increment,
                "timestamps": s.timestamps,
                "data_offset": s.data_offset, "data_bytes": s.nbytes,
                "parse_mode": s.parse_mode,
                "camera_stamp": s.camera_stamp,
                "display": ({"lut_min": s.view.lut[0], "lut_max": s.view.lut[1],
                             "zoom": s.view.header.get("zoom")}
                            if s.view is not None and s.view.lut else None),
                "meta": s.meta, "header": s.header, "settings": s.properties,
            }
            rec = s.recorded
            if rec is not None:   # overridden by hand: lengths, units, pixel size, timestamps above are the user's
                d["calibration"] = {
                    "set_by": "the user, not as recorded (msr viewer: Tools > Calibration)",
                    "recorded_lengths": list(rec["lengths"]), "recorded_units": list(rec["units"]),
                    "recorded_timestamp_count": len(rec["timestamps"]),   # per-frame times a frame interval replaced
                }
            return d

        return {
            "file": os.path.abspath(self.path),
            "reader": f"msr_reader.py {__version__}",
            "format_version": self.version,
            "compression": self.compression,
            "document": self.document,
            "stacks": [stack_dict(s) for s in self.stacks if not s.virtual],
            "views": [{"index": v.index, "source": v.source, "time": v.time, "meta": v.meta,
                       "header": v.header, "slots": v.slots} for v in self.views],
            "global_settings": self.properties,
            "property_sets": self.property_sets,
            "setting_labels": self.labels,
            "warnings": self.warnings,
        }


# -----------------------------------------------------------------------------
# TIFF export
# -----------------------------------------------------------------------------

_OME_UNITS = {"µm", "um", "nm", "mm", "cm", "m", "pm", "Å"}


def _geometry(s: DataStack) -> tuple:
    """Size, lengths, labels, type and axes (an unknown axis declared Z or T on one channel only: other axes, so
    not the channels of one image)."""
    return (tuple(s.sizes), tuple(round(float(x), 4) for x in s.lengths), tuple(s.labels), s.dtype, s.axes)


def _seconds(t: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2}):(\d{2})\s*", t or "")
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def _same_time(a: str, b: str, seconds: int = 1) -> bool:
    """Stack times ('12:26:01') of one scan: equal or up to *seconds* apart.  The channels of a scan are written one
    after the other and can straddle a second (P_1 of a mosaic tile at 12:26:01, its P_6 at 12:26:02)."""
    if a == b:
        return True
    x, y = _seconds(a), _seconds(b)
    return x is not None and y is not None and min((x - y) % 86400, (y - x) % 86400) <= seconds


def _stamp(s: DataStack) -> str:
    """The stack time for grouping: its time, or the text its time field held instead (a script, see
    _read_base_header), so such stacks group as before and not all as one time ''."""
    return s.time or s.header.get("time_field", "")


def _one_scan(a: DataStack, b: DataStack) -> bool:
    """Stack times close enough for one scan: a second; up to 30 s when the channel loop shows the two are channels
    of one scan (the same loop and count, other indices): ImSpector writes the stacks of a large scan one after
    the other (two channels of 1 GB were stamped 3 s apart), while a repeat of such a scan takes far longer."""
    ta, tb = _stamp(a), _stamp(b)
    if _same_time(ta, tb):
        return True
    la, lb = _channel_loop(a), _channel_loop(b)
    return (la is not None and lb is not None and la[0] == lb[0] and la[2] == lb[2] and la[1] != lb[1]
            and _same_time(ta, tb, 30))


def _split_position(s: DataStack) -> tuple:
    """Position of a stack in the loops it was split by (mosaic tile), () for a normal stack.

    A loop of the stack's own detector device ('PMT Z' in ImSpector Pro 7.2.5, 7.3.6 and 7.6 files: index 0, 1, …
    for the channels of one scan, count = channels) runs over the channels, not over positions; it is left out,
    so the channels of a scan (or of a mosaic tile) merge.
    """
    loops = s.split_axes
    if not loops:   # header not read (structure scan): a mosaic tile's position from its name, as msr_mosaic finds it
        m = _TILE_NAME_RE.match(s.source or "")
        if m and ("Mosaic" in s.meta.get("Measurement Mode", "") or "table" in m.group("ax").lower()):
            return (("tile y", int(m.group("iy"))), ("tile x", int(m.group("ix"))))
        return ()
    return tuple((name, index) for name, index, _ in loops if _channel_loop_name(s) != name.strip().lower())


_TILE_NAME_RE = re.compile(r"^(?P<base>.+?) - (?P<ay>[^\[\]]+?)\[(?P<iy>\d+)\] - (?P<ax>[^\[\]]+?)\[(?P<ix>\d+)\]\]?\s*$")


def _channel_loop_name(s: DataStack) -> str:
    """'pmt z': the name of the loop over the channels that ImSpector records for a scan of this detector."""
    device = _detector(s).split(":")[0].strip().lower()
    return device + " z" if device else ""


def _channel_loop(s: DataStack) -> tuple | None:
    """(name, index, count) of the stack's channel loop, None without one."""
    own = _channel_loop_name(s)
    return next(((n, i, c) for n, i, c in s.split_axes if own and n.strip().lower() == own), None)


def _detector(s: DataStack) -> str:
    """Channel id without the copy index, e.g. 'PMT[1]:0:4:0' -> 'PMT:0:4:0'."""
    return re.sub(r"\[\d+\]", "", s.channel_id or s.source)


def group_stacks(stacks: list[DataStack], mode: str = "auto") -> tuple[list[list[DataStack]], list[str]]:
    """Group stacks into multi-channel images.

    mode 'auto': merge only stacks that were acquired together -- same time
    stamp (up to a second, 30 s for the channels of one scan by its channel loop:
    :func:`_one_scan`), geometry and mosaic tile, different detectors, identical
    settings snapshot.
    'geometry': merge whenever geometry matches and the time stamps are those of one
    scan as in 'auto' (also with equal settings or detectors), but never a stack of a
    member's detector at another stamp (a series of one detector a second apart stays
    apart; equal stamps, e.g. copies, merge).  'none': never.
    Returns the groups and notes about stacks that looked similar but were
    kept apart.
    """
    groups: list[list[DataStack]] = []
    notes: list[str] = []
    for s in stacks:
        target = None
        if mode != "none" and "C" not in s.axes:
            for members in groups:
                first = members[0]
                same_time = any(_one_scan(m, s) for m in members)
                if mode == "geometry":   # no detector check below: a series of one detector must not chain up
                    same_time = same_time and not any(_detector(m) == _detector(s) and _stamp(m) != _stamp(s)
                                                      for m in members)
                if (not same_time or _geometry(first) != _geometry(s)
                        or _split_position(first) != _split_position(s)):
                    continue  # another time or geometry, or another tile of a mosaic
                if mode == "auto":
                    if any(_detector(m) == _detector(s) for m in members):
                        notes.append(f"#{s.index} {s.channel_id} has the same geometry and time as "
                                     f"#{first.index} but the same detector -> separate file "
                                     f"(repeated acquisition or copy)")
                        continue
                    diff = [k for k in set(first.properties) | set(s.properties)
                            if first.properties.get(k) != s.properties.get(k)]
                    if diff:
                        notes.append(f"#{s.index} {s.channel_id} matches #{first.index} in geometry but "
                                     f"{len(diff)} settings differ (e.g. {', '.join(sorted(diff)[:3])}) "
                                     f"-> separate file")
                        continue
                target = members
                break
        if target is None:
            groups.append([s])
        else:
            target.append(s)
    return groups, notes


def _channel_name(s: DataStack) -> str:
    return s.channel_id or s.source or f"stack{s.index}"


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "stack"


def file_stem(path: str) -> str:
    """File name without folder and extension; '.ome.tif(f)' counts as one extension."""
    name = os.path.basename(path)
    m = re.fullmatch(r"(.+?)\.ome\.tiff?", name, flags=re.I)
    return m.group(1) if m else os.path.splitext(name)[0]


def _layout(stacks: list[DataStack], imagej: bool) -> tuple[str, list[int], list[dict]]:
    """Output axes (slowest first), shape and per-stack axis mapping."""
    first = stacks[0]
    own = [c for c in first.axes[:-2]]  # stack axes except Y, X
    sizes = dict(zip(first.axes, first.shape))
    rename = {c: c for c in own}
    if imagej:
        free = [c for c in "ZTC" if c not in own and not (c == "C" and len(stacks) > 1)]
        for c in own:
            if c not in "TZC":
                if not free:
                    raise ValueError(f"axis {c!r} cannot be stored in an ImageJ hyperstack; "
                                     "use OME-TIFF output")
                rename[c] = free.pop(0)
    out = {rename[c]: sizes[c] for c in own}
    if len(stacks) > 1:
        out["C"] = len(stacks)
    order = [c for c in "T" if c in out]
    order += [c for c in out if c not in "TZC"]  # modulo axes (OME) after T
    order += [c for c in "ZC" if c in out]
    axes = "".join(order) + "YX"
    shape = [out[c] for c in order] + [first.shape[-2], first.shape[-1]]
    inverse = {v: k for k, v in rename.items()}
    mapping = [{c: first.axes.index(inverse[c]) for c in order if c in inverse} for _ in stacks]
    return axes, shape, mapping


def _iter_planes(stacks: list[DataStack], axes: str, shape: list[int], mapping,
                 dtype=None) -> Iterator[np.ndarray]:
    """The planes to write, slowest axis first; *dtype*: the type of the file (channels of other types cast to it)."""
    arrays = [s.asarray() for s in stacks]
    outer = axes[:-2]
    for idx in np.ndindex(*shape[:-2]):
        pos = dict(zip(outer, idx))
        k = pos.get("C", 0) if len(stacks) > 1 else 0
        sel = [0] * (arrays[k].ndim - 2)
        for letter, axis in mapping[k].items():
            if not (letter == "C" and len(stacks) > 1):
                sel[axis] = pos[letter]
        yield np.ascontiguousarray(arrays[k][tuple(sel)], dtype=dtype)


def _annotation(stacks: list[DataStack]) -> dict[str, str]:
    """Flat key/value metadata (first channel; other channels only where different)."""
    first = stacks[0]
    ann: dict[str, str] = {}
    for k, v in first.meta.items():
        ann[f"meta|{k}"] = str(v)
    for i, s in enumerate(stacks):
        ann[f"channel{i}|id"] = _channel_name(s)
        ann[f"channel{i}|source"] = s.source
    ann["stack|time"] = first.time
    ann["stack|labels"] = ", ".join(first.labels)
    ann["stack|lengths"] = ", ".join(f"{x:g}" for x in first.lengths)
    ann["stack|units"] = ", ".join(first.units)
    if first.recorded is not None:
        ann["stack|calibration"] = ("set by the user, not as recorded; recorded lengths: "
                                    + ", ".join(f"{x:g}" for x in first.recorded["lengths"]))
    if first.camera_stamp:
        ann["camera|first_frame_stamp"] = first.camera_stamp["time"]
        ann["camera|image_counter"] = str(first.camera_stamp["image_counter"])
    for k, v in first.properties.items():
        ann[f"setting|{k}"] = str(v)
    for i, s in enumerate(stacks[1:], 1):
        for k, v in s.meta.items():
            if first.meta.get(k) != v:
                ann[f"meta[channel{i}]|{k}"] = str(v)
        for k, v in s.properties.items():
            if first.properties.get(k) != v:
                ann[f"setting[channel{i}]|{k}"] = str(v)
    return {_xml_safe(k): _xml_safe(v) for k, v in ann.items()}


def _write_or_remove(path: str, write) -> None:
    """Open *path* for writing and run write(fh); if writing fails, remove the partly written file (tifffile
    notices a wrong byte count only at the end, after writing everything before it) and raise again.  A file that
    cannot be opened (read-only, another user's) raises before it is touched and stays: only a file this call
    opened, and so truncated, is removed."""
    fh = open(_fs_path(path), "wb")
    try:
        with fh:
            write(fh)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(_fs_path(path))
        raise


def export_group(msr: MSRFile, stacks: list[DataStack], path: str, imagej: bool = False,
                 compression: str | None = None) -> dict:
    """Write one (possibly multi-channel) image to *path*."""
    import tifffile

    first = stacks[0]
    if len(stacks) > 1:   # one image per channel: the same axes and size (checked before the file is opened)
        if "C" in first.axes:
            raise ValueError("stacks with a channel axis of their own cannot be written as the channels of one image")
        for s in stacks[1:]:
            if s.axes != first.axes or tuple(s.shape) != tuple(first.shape):
                raise ValueError(f"the channels differ in size: {first.axes} {tuple(first.shape)} and {s.axes} "
                                 f"{tuple(s.shape)} (a mosaic stitched and another not?)")
    axes, shape, mapping = _layout(stacks, imagej)
    dtype = np.result_type(*[np.dtype(s.dtype) for s in stacks])   # e.g. uint16 and float32 -> float32
    nbytes = _prod(shape) * dtype.itemsize
    bigtiff = nbytes > (1 << 32) - (1 << 26)
    px, py = first.pixel_size
    xunit = first.units[0] if first.units and first.units[0] else "µm"
    dt = first.time_increment
    names = [_xml_safe(_channel_name(s)) for s in stacks]
    kwargs: dict[str, Any] = dict(photometric="minisblack", bigtiff=bigtiff, dtype=dtype, shape=tuple(shape))
    if compression:
        kwargs["compression"] = compression

    if imagej:
        info = "\n".join(f"{k} = {v}" for k, v in _annotation(stacks).items())
        md: dict[str, Any] = {"axes": axes, "Info": info}
        # no unit without a pixel size: ImageJ would take the default resolution (1) as 1 unit per pixel;
        # its one unit is also the z unit, so the z spacing goes too (stack|lengths in Info keeps it)
        calibrated = bool(px and py)
        if xunit in _OME_UNITS and calibrated:
            md["unit"] = "um" if xunit in ("µm", "um") else xunit
        if "Z" in axes and first.step("Z") and calibrated:
            md["spacing"] = first.step("Z")
        if "T" in axes and dt:
            md["finterval"] = dt
        if "C" in axes:
            md["mode"] = "composite"
        luts = [s.view.lut for s in stacks if s.view is not None and s.view.lut]
        if len(luts) == len(stacks) and all(hi > lo for lo, hi in luts):
            md["Ranges"] = tuple(v for lut in luts for v in lut)
        if px and py:
            kwargs["resolution"] = (1.0 / px, 1.0 / py)
        if bigtiff:
            msr._warn(f"{os.path.basename(path)}: > 4 GB, ImageJ cannot open BigTIFF hyperstacks "
                      "(Fiji's Bio-Formats importer can)")
        _write_or_remove(path, lambda fh: tifffile.imwrite(fh, _iter_planes(stacks, axes, shape, mapping,
                                                                                     dtype),
                                                         imagej=True, metadata=md, **kwargs))
    else:
        ident = f"#{first.index} {first.source}" if not first.virtual else first.channel_id or first.source
        md = {"axes": axes, "Name": _xml_safe(f"{os.path.basename(msr.path)} {ident} {first.time}")}
        if px and py:
            unit = xunit if xunit in _OME_UNITS else "µm"
            unit = "µm" if unit == "um" else unit
            md.update(PhysicalSizeX=px, PhysicalSizeXUnit=unit, PhysicalSizeY=py, PhysicalSizeYUnit=unit)
        if "Z" in axes and first.step("Z"):
            zunit = first.axis_info("Z")["unit"] or "µm"
            md.update(PhysicalSizeZ=first.step("Z"),
                      PhysicalSizeZUnit="µm" if zunit in ("um", "µm") or zunit not in _OME_UNITS else zunit)
        if "T" in axes and dt:
            md.update(TimeIncrement=dt, TimeIncrementUnit="s")
            ts = first.timestamps
            if len(ts) == shape[axes.index("T")] and axes.index("T") == 0:
                per_t = _prod(shape[1:-2])
                deltas = [float(t) for t in ts for _ in range(per_t)]
                md["Plane"] = {"DeltaT": deltas, "DeltaTUnit": ["s"] * len(deltas)}
        if "C" in axes:   # a name per channel: the stacks merged, or the channels of a stack of its own
            nc = shape[axes.index("C")]
            md["Channel"] = {"Name": names if len(names) == nc else [f"{names[0]} {i + 1}" for i in range(nc)]}
        else:
            md["Channel"] = {"Name": names[:1]}
        md["MapAnnotation"] = _annotation(stacks)
        _write_or_remove(path, lambda fh: tifffile.imwrite(fh, _iter_planes(stacks, axes, shape, mapping,
                                                                                     dtype),
                                                         ome=True, metadata=md, **kwargs))
    return {"file": os.path.basename(path), "stacks": [s.index for s in stacks], "channels": names,
            "axes": axes, "shape": shape, "dtype": dtype.name,
            "pixel_size": [px, py], "time_increment": dt if "T" in axes else None}


def write_timestamps(stack: DataStack, path: str) -> int:
    """Write the per-frame acquisition times of *stack* to a text file, one per line.

    Values are seconds exactly as stored by ImSpector (not shifted to start at 0),
    printed with the shortest decimal form that reproduces the stored float32.
    """
    with open(_fs_path(path), "w", encoding="ascii", newline="\n") as fh:
        for t in stack.timestamps:
            fh.write(np.format_float_positional(np.float32(t), unique=True, trim="-") + "\n")
    return len(stack.timestamps)


def export(path: str, outdir: str | None = None, imagej: bool = False, group: str = "auto",
           compression: str | None = None, log=print, timestamps_only: bool = False,
           msr: "MSRFile | None" = None) -> list[dict]:
    """Convert one .msr file; returns a description of the written files.

    Stacks with per-frame times also get a '<name>_timestamps.txt'. With
    *timestamps_only* only those text files are written.  *msr*: the file already
    opened (it is not closed; stacks made from others, like fused mosaics, are skipped).
    """
    with (contextlib.nullcontext(msr) if msr is not None else MSRFile(path)) as msr:
        stem = os.path.splitext(os.path.basename(path))[0]
        folder = os.path.join(outdir or os.path.dirname(os.path.abspath(path)), f"{stem}_tiff")
        if not timestamps_only:
            os.makedirs(_fs_path(folder), exist_ok=True)
        log(msr.summary())
        groups, notes = group_stacks([s for s in msr.stacks if not s.virtual], group)
        for note in notes:
            log(f"  note: {note}")
        ext = ".tif" if imagej else ".ome.tif"
        written = []
        for gi, members in enumerate(groups, 1):
            s = members[0]
            when = [_safe(s.time.replace(":", ""))] if s.time else []   # no 'stack' filler for a stack without time
            if len(members) > 1:
                parts = [f"S{gi:02d}", _safe(s.source), *when, f"{len(members)}ch"]
            else:
                parts = [f"S{gi:02d}", _safe(s.channel_id.split(":")[0] or s.source), *when]
            base = os.path.join(folder, "_".join(parts))
            rec = None
            if not timestamps_only:
                out = base + ext
                try:
                    rec = export_group(msr, members, out, imagej=imagej, compression=compression)
                except (ValueError, OSError) as exc:
                    msr._warn(f"could not write {os.path.basename(out)}: {exc}")
                    log(f"  ERROR {os.path.basename(out)}: {exc}")
                    continue
                written.append(rec)
                log(f"  -> {rec['file']}  axes={rec['axes']} shape={'x'.join(map(str, rec['shape']))} "
                    f"channels={', '.join(rec['channels'])}")
            if s.timestamps:
                os.makedirs(_fs_path(folder), exist_ok=True)
                ts_file = base + "_timestamps.txt"
                n = write_timestamps(s, ts_file)
                log(f"  -> {os.path.basename(ts_file)}  ({n} frame times in s)")
                if rec is not None:
                    rec["timestamps_file"] = os.path.basename(ts_file)
                else:
                    written.append({"file": os.path.basename(ts_file), "stacks": [m.index for m in members],
                                    "frames": n})
        if timestamps_only:
            if not written:
                log("  (no stack in this file has per-frame times)")
            return written
        meta = msr.to_dict()
        meta["exports"] = written
        meta["grouping_notes"] = notes
        with open(_fs_path(os.path.join(folder, "metadata.json")), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=1, ensure_ascii=False, default=_json_default)
        log(f"  -> metadata.json ({len(msr.properties)} global settings, "
            f"{sum(len(s.properties) for s in msr.stacks if not s.virtual)} per-stack settings)")
        return written


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, bytes):
        return o.hex(" ")
    raise TypeError(f"not JSON serializable: {type(o)}")


def _collect(inputs: list[str]) -> list[str]:
    files = []
    for p in inputs:
        if os.path.isdir(_fs_path(p)):
            files += sorted(os.path.join(p, f) for f in os.listdir(_fs_path(p)) if f.lower().endswith(".msr"))
        else:
            files.append(p)
    return files


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Export Miltenyi Biotec (formerly LaVision BioTec) ImSpector .msr files to OME-TIFF / ImageJ TIFF.")
    ap.add_argument("inputs", nargs="+", help=".msr files or folders containing .msr files")
    ap.add_argument("-o", "--outdir", help="parent folder for the output (default: next to each .msr); "
                    "each file gets a '<name>_tiff' subfolder")
    ap.add_argument("--imagej", action="store_true",
                    help="write ImageJ hyperstack TIFFs instead of OME-TIFF")
    ap.add_argument("--group", choices=["auto", "geometry", "none"], default="auto",
                    help="merging of stacks into multi-channel files: 'auto' (default) merges only "
                    "channels acquired together (same time, geometry and settings, different "
                    "detectors); 'geometry' merges stacks of equal geometry acquired together, also with "
                    "other settings or one detector's copies (equal time stamp); "
                    "'none' writes one file per stack")
    ap.add_argument("--compress", choices=["zlib", "lzw", "zstd"], default=None,
                    help="lossless compression (default: none)")
    ap.add_argument("--timestamps", action="store_true",
                    help="only write the per-frame times as text (one value in s per line), no TIFFs")
    ap.add_argument("--info", action="store_true", help="only print the file contents")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    files = _collect(args.inputs)
    if not files:
        print("no .msr files found", file=sys.stderr)
        return 1
    failed = 0
    for f in files:
        try:
            if args.info:
                with MSRFile(f) as msr:
                    print(msr.summary())
            else:
                export(f, args.outdir, imagej=args.imagej, group=args.group,
                       compression=args.compress, timestamps_only=args.timestamps)
        except (MSRFormatError, OSError) as exc:
            failed += 1
            print(f"{f}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
