"""Becker & Hickl .sdt (SPCM TCSPC) adapter, built on the ``sdtfile`` package (Christoph Gohlke).

``sdtfile.SdtFile`` reads (and decompresses) every data block when it opens the file: 5.5 s and 4 GiB for the
30 MB sample (two 512x512x4096 uint16 blocks).  To describe a file from its headers only, this adapter reads the
headers with sdtfile's own record definitions and classes (FILE_HEADER, MEASURE_INFO, BLOCK_HEADER(_OLD),
record_dtype, FileInfo, SetupBlock, BlockType, BlockNo, FileRevision, MODULE_CODES) and repeats SdtFile's shaping
rules per block (sdtfile 2026.11.6, SdtFile._init); the pixel data of a block are read only when a plane of it is
requested.

Layout: an image block holds one TCSPC curve (adc_re bins) per pixel, pixel-major: (Y, X, H).  A (Y, X) plane at
one bin touches the whole block, so the first plane request of a block streams it once (ZIP-deflated blocks via
zipfile, LZ4 via sdtfile.lz4frame_decode) into a bin-major store: sparse (bin, pixel, count) when few elements are
non-zero (TCSPC data usually are), dense (H, pixels) otherwise.  Planes are then cheap.  One block store is kept
per block (least recently used dropped above _STORE_LIMIT bytes).

Series: image blocks with the same geometry, dtype and timing are channels (axis C) of one series, e.g. one block
per SPC module / routing channel; axes 'CHYX' (or 'CRHYX' with tiles).  Non-image blocks (FCS, MCS, single decay
curves) are listed in the warnings and left out.
"""
from __future__ import annotations

import importlib
import io
import os
import sys
import threading
import zipfile
from collections import OrderedDict

import numpy as np

from ._spec import FormatInfo, SeriesSpec

import sdtfile  # noqa: E402

_m = importlib.import_module("sdtfile.sdtfile")


def _padded_image_shape(contents: str, image_x: int, image_y: int, adc_re: int, dsize: int):
    """sdtfile's (rows, columns) of image curves stored padded to powers of two, or None.  A private static method
    of SdtFile up to sdtfile 2026.11.6 and of DataBlock from 2026.12.4 (requirements.txt pins the tested versions):
    looked up where it is, so that a moved helper does not refuse every SDT file with padded images."""
    for owner in (getattr(_m, "DataBlock", None), _m.SdtFile):
        f = getattr(owner, "_padded_image_shape", None)
        if f is not None:
            return f(contents, image_x, image_y, adc_re, dsize)
    raise RuntimeError(f"sdtfile {getattr(sdtfile, '__version__', '?')} has no _padded_image_shape (tested with "
                       f"2026.11.6 and 2026.12.4)")
_STORE_LIMIT = 3 << 30          # bytes of decoded block stores kept (at least the last one)
_CHUNK = 32 << 20               # bytes per streaming step
_IMAGE_CONTENTS = {"IMG_BLOCK", "IMG_MCS_BLOCK", "PAGE_BLOCK", "DECAY_BLOCK", "IMG_INT_BLOCK", "IMG_LIFE_BLOCK",
                   "IMG_WF_BLOCK"}


def _short(value, limit: int = 300) -> str:
    if isinstance(value, bytes):
        value = value.split(b"\0", 1)[0].decode("windows-1250", "replace")
    elif isinstance(value, np.ndarray):
        value = value.tolist() if value.size <= 16 else f"{value.size} values"
    text = str(value)
    return text if len(text) <= limit else text[:limit] + " …"


def _flatten(rec, prefix: str, out: dict, limit: int = 3000) -> None:
    """Fields of a numpy record (nested records flattened with '/')."""
    for name in rec.dtype.names or ():
        v = rec[name]
        if isinstance(v, np.void) and v.dtype.names:
            _flatten(v, f"{prefix}{name}/", out, limit)
        elif len(out) < limit:
            out[f"{prefix}{name}"] = _short(v)


def _f(rec, *path, default=None):
    try:
        v = rec
        for p in path:
            v = v[p]
        return v.item() if hasattr(v, "item") else v
    except (KeyError, ValueError, IndexError, TypeError):
        return default


def _text(v) -> str:
    if isinstance(v, (bytes, np.bytes_)):
        return bytes(v).split(b"\0", 1)[0].decode("windows-1250", "replace").strip()
    return str(v).strip() if v is not None else ""


def _nonzero(a: np.ndarray) -> np.ndarray:
    """np.flatnonzero(a) for a 1-D array, pre-filtered on 8-byte words (TCSPC histograms are mostly zero)."""
    per = 8 // a.dtype.itemsize if a.dtype.itemsize in (1, 2, 4, 8) else 0
    if not per or a.nbytes % 8:
        return np.flatnonzero(a)
    words = np.flatnonzero(a.view(np.uint64))
    if per == 1:
        return words
    r, c = np.nonzero(a.reshape(-1, per)[words])
    return words[r] * per + c


class _Block:
    """One data block: where it is, how sdtfile shapes it, and its decoded bin-major store."""

    def __init__(self, index, bh, bt, bno, mi, data_offset, next_offset, filesize):
        self.index, self.bh, self.bt, self.bno, self.mi = index, bh, bt, bno, mi
        self.data_offset, self.next_offset = data_offset, next_offset
        self.dtype = np.dtype(bt.dtype).newbyteorder("<")
        self.dsize = int(bh["block_length"]) // self.dtype.itemsize
        self.filesize = filesize
        self.kind = None          # 'image' or reason why not
        self.tiles = 1            # R
        self.yp = self.xp = 0     # stored (possibly padded) rows/columns per tile
        self.ny = self.nx = 0     # image rows/columns
        self.nbins = 0
        self._shape()

    def _shape(self) -> None:
        """SdtFile._init's reshape rules (sdtfile 2026.11.6 / 2026.12.4), without reading the data."""
        mi, bt, dsize = self.mi, self.bt, self.dsize
        adc = int(_f(mi, "adc_re", default=0) or 0) or 65536
        sx, sy = int(_f(mi, "scan_x", default=0) or 0), int(_f(mi, "scan_y", default=0) or 0)
        ix, iy = int(_f(mi, "image_x", default=0) or 0), int(_f(mi, "image_y", default=0) or 0)
        srx, sry = int(_f(mi, "scan_rx", default=0) or 0), int(_f(mi, "scan_ry", default=0) or 0)
        irx, iry = int(_f(mi, "image_rx", default=0) or 0), int(_f(mi, "image_ry", default=0) or 0)
        mcs_points = _f(mi, "HISTInfo", "mcs_points", default=-1)
        fcs_points = _f(mi, "FCSInfo", "fcs_points", default=-1)
        self.nbins = adc
        if bt.contents == "FCS_BLOCK" and fcs_points and fcs_points > 0 and dsize % fcs_points == 0:
            self.kind = "FCS curve block"
            return
        if bt.contents not in _IMAGE_CONTENTS:
            self.kind = f"{bt.contents} not an image"
            return

        def image(y, x, yp=None, xp=None, tiles=1):
            self.kind, self.ny, self.nx, self.yp, self.xp, self.tiles = "image", y, x, yp or y, xp or x, tiles

        if dsize == sx * sy * adc and sx * sy > 0:
            image(sy, sx)
        elif dsize == ix * iy * adc and ix * iy > 0:
            image(iy, ix)
        elif (pad := _padded_image_shape(bt.contents, sx, sy, adc, dsize)) is not None:
            image(sy, sx, *pad)
        elif (pad := _padded_image_shape(bt.contents, ix, iy, adc, dsize)) is not None:
            image(iy, ix, *pad)
        elif dsize == sx * sy * srx * sry * adc and sx * sy > 0:
            image(sy, sx, tiles=srx * sry)
        elif dsize == ix * iy * irx * iry * adc and ix * iy > 0:
            image(iy, ix, tiles=irx * iry)
        elif mcs_points and mcs_points > 0 and dsize == mcs_points:
            self.kind = "MCS points"
        elif dsize % adc == 0:
            self.kind = f"{dsize // adc} decay curve(s) without image geometry"
        else:
            self.kind = "1-D data"

    # --- streaming --------------------------------------------------------------------------------------
    def _raw_chunks(self, fh):
        """The block's elements in file order, as successive numpy arrays (missing data -> zeros)."""
        nbytes = self.dsize * self.dtype.itemsize
        done = 0
        if self.bt.compress:
            size = self.next_offset - self.data_offset
            if size <= 0:
                size = self.filesize - self.data_offset
            fh.seek(self.data_offset)
            comp = fh.read(size)
            if self.bt.lz4:
                arr = np.zeros(self.dsize, self.dtype)
                _m.lz4frame_decode(comp, arr)
                yield arr
                return
            try:
                zf = zipfile.ZipFile(io.BytesIO(comp))
            except zipfile.BadZipFile:       # EOCD may miss one trailing byte (sdtfile issue #8)
                zf = zipfile.ZipFile(io.BytesIO(comp + b"\0"))
            with zf, zf.open(zf.filelist[0]) as member:
                while done < nbytes:
                    want = min(_CHUNK, nbytes - done)
                    buf = member.read(want)
                    if not buf:
                        break
                    if len(buf) % self.dtype.itemsize:
                        buf += member.read(self.dtype.itemsize - len(buf) % self.dtype.itemsize)
                    done += len(buf)
                    yield np.frombuffer(buf, self.dtype)
        else:
            fh.seek(self.data_offset)
            while done < nbytes:
                buf = fh.read(min(_CHUNK, nbytes - done))
                if not buf:
                    break
                buf = buf[: len(buf) - len(buf) % self.dtype.itemsize]
                done += len(buf)
                yield np.frombuffer(buf, self.dtype)
        if done < nbytes:                    # sdtfile pads truncated blocks with zeros
            yield np.zeros((nbytes - done) // self.dtype.itemsize, self.dtype)

    def build(self, fh) -> "_Store":
        H = self.nbins
        ncurves = self.tiles * self.yp * self.xp
        dense_bytes = ncurves * H * self.dtype.itemsize
        entry = 4 + 2 + self.dtype.itemsize
        pend = np.zeros(0, self.dtype)
        pos = 0                              # element index of pend[0]
        cur, bins, vals, nnz = [], [], [], 0
        dense = None
        for chunk in self._raw_chunks(fh):
            if len(pend):
                chunk = np.concatenate([pend, chunk])
            n_full = (len(chunk) // H) * H
            body, pend = chunk[:n_full], chunk[n_full:].copy()
            if not n_full:
                continue
            c0 = pos // H
            k = min(n_full // H, ncurves - c0)
            if k <= 0:
                break
            body = body[: k * H]
            block = body.reshape(k, H)
            if dense is None:
                nzi = _nonzero(body)
                if nnz + len(nzi) > 0 and (nnz + len(nzi)) * entry > dense_bytes // 2:
                    dense = np.zeros((H, ncurves), self.dtype)
                    for cc, bb, vv in zip(cur, bins, vals):
                        dense[bb, cc] = vv
                    cur, bins, vals = [], [], []
                    dense[:, c0:c0 + k] = block.T
                else:
                    cur.append((nzi // H + c0).astype(np.int32))
                    bins.append((nzi % H).astype(np.uint16 if H <= 65536 else np.uint32))
                    vals.append(body[nzi])
                    nnz += len(nzi)
            else:
                dense[:, c0:c0 + k] = block.T
            pos += n_full
        if dense is not None:
            return _Store(self, dense=dense)
        cur = np.concatenate(cur) if cur else np.zeros(0, np.int32)
        bins = np.concatenate(bins) if bins else np.zeros(0, np.uint16)
        vals = np.concatenate(vals) if vals else np.zeros(0, self.dtype)
        order = np.argsort(bins, kind="stable")
        offsets = np.zeros(H + 1, np.int64)
        np.cumsum(np.bincount(bins, minlength=H)[:H], out=offsets[1:])
        return _Store(self, cur=cur[order], vals=vals[order], offsets=offsets)


class _Store:
    def __init__(self, block: _Block, dense=None, cur=None, vals=None, offsets=None):
        self.b = block
        self.dense, self.cur, self.vals, self.offsets = dense, cur, vals, offsets
        self.nbytes = dense.nbytes if dense is not None else cur.nbytes + vals.nbytes + offsets.nbytes

    def plane(self, tile: int, h: int) -> np.ndarray:
        b = self.b
        n = b.yp * b.xp
        base = tile * n
        if self.dense is not None:
            flat = self.dense[h, base:base + n]
        else:
            o0, o1 = self.offsets[h], self.offsets[h + 1]
            cur = self.cur[o0:o1]
            flat = np.zeros(n, b.dtype)
            if b.tiles > 1:
                sel = (cur >= base) & (cur < base + n)
                flat[cur[sel] - base] = self.vals[o0:o1][sel]
            else:
                flat[cur] = self.vals[o0:o1]
        return np.ascontiguousarray(flat.reshape(b.yp, b.xp)[: b.ny, : b.nx]).astype(b.dtype.newbyteorder("="))

    def intensity(self, tile: int) -> np.ndarray:
        """Photons per pixel of one tile: the sum over all TCSPC bins, in :func:`_sum_dtype` of the block."""
        b = self.b
        n = b.yp * b.xp
        base = tile * n
        out = _sum_dtype(b.dtype)
        if self.dense is not None:
            flat = self.dense[:, base:base + n].sum(axis=0, dtype=np.float64 if out.kind == "f" else np.uint64)
        else:   # cur: pixel index over all tiles of the block, vals: counts (float64 sums: exact below 2**53)
            flat = np.bincount(self.cur, weights=self.vals, minlength=b.tiles * n)[base:base + n]
            if out.kind != "f":
                flat = np.rint(flat)
        return np.ascontiguousarray(flat.reshape(b.yp, b.xp)[: b.ny, : b.nx]).astype(out)


def _sum_dtype(dtype) -> np.dtype:
    """dtype of a sum over the TCSPC bins: 16-bit counts in uint32, 32-bit counts in uint64, floats in float64."""
    dtype = np.dtype(dtype)
    if dtype.kind == "f":
        return np.dtype(np.float64)
    return np.dtype(np.uint32 if dtype.itemsize <= 2 else np.uint64)


class _SdtLazy:
    def __init__(self, path: str):
        self.path = path
        self.fh = open(path, "rb")
        self.lock = threading.Lock()
        self.stores: OrderedDict[int, _Store] = OrderedDict()
        self.warnings: list[str] = []
        try:
            self._parse()
        except BaseException:
            self.fh.close()
            raise

    def _read(self, offset: int, size: int) -> bytes:
        self.fh.seek(offset)
        return self.fh.read(size)

    def _parse(self) -> None:
        filesize = os.fstat(self.fh.fileno()).st_size
        hdr_t = np.dtype(_m.FILE_HEADER).newbyteorder("<")
        self.header = np.frombuffer(self._read(0, hdr_t.itemsize), hdr_t)[0]
        h = self.header
        if int(h["chksum"]) not in (0x55AA, 0xAA55) and int(h["header_valid"]) != 0x5555:
            raise ValueError("invalid SDT file header")
        nblocks = int(h["no_of_data_blocks"])
        if nblocks == 0x7FFF:
            nblocks = int(h["reserved1"])
        info = self._read(int(h["info_offs"]), int(h["info_length"])).decode("windows-1250").replace("\r\n", "\n")
        self.info = _m.FileInfo(info)
        if getattr(self.info, "id", "") not in ("\x04SPC Setup & Data File\x04", "\x04SPC FCS Data File\x04",
                                                 "\x04SPC DLL Data File\x04", "SPC Setup & Data File"):
            raise ValueError(f"SDT file id {getattr(self.info, 'id', '')!r} not supported")
        self.setup = None
        if int(h["setup_length"]):
            try:
                self.setup = _m.SetupBlock(self._read(int(h["setup_offs"]), int(h["setup_length"])))
            except ValueError as exc:
                self.warnings.append(f"setup block: {exc}")
        self.measure_info = []
        n_mi, len_mi = int(h["no_of_meas_desc_blocks"]), int(h["meas_desc_block_length"])
        if n_mi > 0 and len_mi > 0:
            mi_t = np.dtype(_m.record_dtype(_m.MEASURE_INFO, len_mi)).newbyteorder("<")
            base = int(h["meas_desc_block_offs"])
            for i in range(n_mi):
                self.measure_info.append(np.frombuffer(self._read(base + i * len_mi, mi_t.itemsize), mi_t)[0])
        self.rev = _m.FileRevision(int(h["revision"]))
        bh_t = np.dtype(_m.BLOCK_HEADER if self.rev.revision >= 15 else _m.BLOCK_HEADER_OLD).newbyteorder("<")
        self.blocks: list[_Block] = []
        offset = int(h["data_block_offs"])
        for i in range(nblocks):
            raw = self._read(offset, bh_t.itemsize)
            if len(raw) < bh_t.itemsize:
                self.warnings.append(f"block header {i} beyond the end of the file")
                break
            bh = np.frombuffer(raw, bh_t)[0]
            if self.rev.revision >= 15:
                data_offset = int(bh["data_offs"]) | (int(bh["data_offs_ext"]) << 32)
                next_offset = int(bh["next_block_offs"]) | (int(bh["next_block_offs_ext"]) << 32)
            else:
                data_offset, next_offset = int(bh["data_offs"]), int(bh["next_block_offs"])
            k = int(bh["meas_desc_block_no"])
            if not 0 <= k < len(self.measure_info):
                self.warnings.append(f"block {i}: measurement description {k} missing; block left out")
            else:
                self.blocks.append(_Block(i, bh, _m.BlockType(int(bh["block_type"])),
                                          _m.BlockNo(int(bh["lblock_no"])), self.measure_info[k],
                                          data_offset, next_offset, filesize))
            offset = next_offset

    def _store(self, block: _Block) -> _Store:
        with self.lock:
            store = self.stores.get(block.index)
            if store is None:
                store = block.build(self.fh)
                self.stores[block.index] = store
                while len(self.stores) > 1 and sum(s.nbytes for s in self.stores.values()) > _STORE_LIMIT:
                    self.stores.popitem(last=False)
            else:
                self.stores.move_to_end(block.index)
        return store

    def plane(self, block: _Block, tile: int, h: int) -> np.ndarray:
        return self._store(block).plane(tile, h)

    def intensity(self, block: _Block, tile: int) -> np.ndarray:
        return self._store(block).intensity(tile)

    def close(self) -> None:
        with self.lock:
            self.stores.clear()
            self.fh.close()


def _num(v, unit: str = "", scale: float = 1.0) -> str:
    return f"{float(v) * scale:.6g}{(' ' + unit) if unit else ''}"


def open_sdt(path) -> FormatInfo:
    path = os.fspath(path)
    f = _SdtLazy(path)
    try:
        return _describe(f, path)
    except BaseException:
        f.close()
        raise


def _describe(f: _SdtLazy, path: str) -> FormatInfo:
    warnings = list(f.warnings)
    info = f.info
    images = [b for b in f.blocks if b.kind == "image"]
    for b in f.blocks:
        if b.kind != "image":
            warnings.append(f"data block {b.index} ({b.bt.contents}, {b.dsize} values): {b.kind}; left out")
    if not images:
        f.close()
        raise ValueError("no image data blocks in this SDT file (" + "; ".join(b.kind for b in f.blocks) + ")")

    # group image blocks with the same geometry / dtype / timing into channels
    groups: OrderedDict[tuple, list[_Block]] = OrderedDict()
    for b in images:
        key = (b.tiles, b.ny, b.nx, b.yp, b.xp, b.nbins, b.dtype.str, float(_f(b.mi, "tac_r", default=0)),
               int(_f(b.mi, "tac_g", default=0)))
        groups.setdefault(key, []).append(b)

    props: dict[str, str] = {}
    _flatten(f.header, "SDT header ", props)
    for k, v in vars(info).items():
        props[f"SDT info {k}"] = _short(v)
    if f.setup is not None:
        for line in f.setup.ascii.splitlines():
            line = line.strip()
            if line.startswith("#") and "[" in line and line.endswith("]"):
                body = line[line.index("[") + 1:-1]
                parts = body.split(",", 2)
                if len(parts) == 3 and len(props) < 3000:
                    props[f"SDT setup {parts[0]}"] = _short(parts[2])
        if f.setup.bh_bin_hdr is not None:
            _flatten(f.setup.bh_bin_hdr, "SDT setup bin ", props)
    soft_rev = _f(f.setup.bh_bin_hdr, "soft_rev") if f.setup is not None and f.setup.bh_bin_hdr is not None else None
    software = "Becker & Hickl SPCM" + (f" {' '.join(info.version.split())}" if getattr(info, "version", "") else "")
    if soft_rev:
        software += f" (soft_rev {soft_rev})"
    module = f.rev.module + ("" if f.rev.subtype == "None" else f" {f.rev.subtype}")
    version = f"{getattr(info, 'id', '').strip(chr(4))}; header revision {int(f.header['revision'])} " \
              f"({module}, rev {f.rev.revision})"
    metadata = ["file header", "info block"]
    if f.setup is not None:
        metadata.append("setup block")
    metadata.append(f"{len(f.measure_info)} measurement description block(s)")
    metadata.append(f"{len(f.blocks)} data block(s)")

    series = []
    for gi, (key, blocks) in enumerate(groups.items()):
        b0 = blocks[0]
        mi = b0.mi
        nc, R, H = len(blocks), b0.tiles, b0.nbins
        axes = ("C" if nc > 1 else "") + ("R" if R > 1 else "") + "HYX"
        shape = ((nc,) if nc > 1 else ()) + ((R,) if R > 1 else ()) + (H, b0.ny, b0.nx)

        def read_plane(index, _blocks=blocks, _nc=nc, _R=R):
            index = list(index)
            c = index.pop(0) if _nc > 1 else 0
            r = index.pop(0) if _R > 1 else 0
            return f.plane(_blocks[c], r, index[0])

        def read_intensity(index, _blocks=blocks, _nc=nc, _R=R):
            index = list(index)
            c = index.pop(0) if _nc > 1 else 0
            r = index.pop(0) if _R > 1 else 0
            return f.intensity(_blocks[c], r)

        # channel names: module (SPC card) and block / routing number
        mods = [b.bno.module for b in blocks]
        nums = [b.bno.block for b in blocks]
        channels = []
        for b in blocks:
            ser = _text(_f(b.mi, "mod_ser_no"))
            if len(set(nums)) == 1:
                name = f"Module {b.bno.module + 1}"
            elif len(set(mods)) == 1:
                name = f"Channel {b.bno.block}"
            else:
                name = f"Module {b.bno.module + 1} ch {b.bno.block}"
            channels.append({"name": name + (f" ({ser})" if ser and len(blocks) > 1 else ""), "emission_nm": None,
                             "excitation_nm": None, "color": ""})

        # meta
        meta: dict[str, str] = {}
        tac_r, tac_g = float(_f(mi, "tac_r", default=0) or 0), int(_f(mi, "tac_g", default=0) or 0)
        meta["TCSPC bins (H)"] = str(H)
        if tac_r > 0 and tac_g > 0:
            meta["Bin width"] = _num(tac_r / (tac_g * H), "ps", 1e12)
            meta["Time window"] = _num(tac_r / tac_g, "ns", 1e9)
            meta["TAC range / gain"] = f"{_num(tac_r, 'ns', 1e9)} / {tac_g}"
        pix_ext = float(_f(mi, "HISTInfoExt", "pixel_time", default=0) or 0)
        pix = float(_f(mi, "pix_time", default=0) or 0)
        if pix_ext > 0:
            meta["Pixel time"] = _num(pix_ext, "µs", 1e6)
        elif pix > 0:
            meta["Pixel time"] = _num(pix, "µs", 1e6)
        for fld, label in (("line_time", "Line time"), ("frame_time", "Frame time")):
            v = float(_f(mi, "HISTInfoExt", fld, default=0) or 0)
            if v > 0:
                meta[label] = _num(v, "ms", 1e3)
        stop = [float(_f(b.mi, "StopInfo", "stop_time", default=0) or 0) for b in blocks]
        if any(stop):
            meta["Acquisition time"] = ", ".join(_num(v, "s") for v in stop)
        col_t = float(_f(mi, "col_t", default=0) or 0)
        if col_t > 0:
            meta["Collection time (setting)"] = _num(col_t, "s")
        sync = float(_f(mi, "StopInfo", "max_sync_rate", default=0) or 0)
        if sync > 0:
            meta["Sync rate"] = _num(sync, "MHz", 1e-6)
        photons = [int(_f(b.mi, "FCSInfo", "calc_photons", default=0) or 0) for b in blocks]
        if any(photons):
            meta["Photons (FIFO)"] = ", ".join(str(p) for p in photons)
        meta["Module"] = ", ".join(sorted({f"{_text(_f(b.mi, 'mod_type'))} {_text(_f(b.mi, 'mod_ser_no'))}".strip()
                                           for b in blocks}))
        meta["Scan / image size"] = (f"{_f(mi, 'scan_x')} x {_f(mi, 'scan_y')} / "
                                     f"{_f(mi, 'image_x')} x {_f(mi, 'image_y')}")
        if int(_f(mi, "minfo_ext", "scope_connected", default=0) or 0):
            for fld, label in (("scope_name", "Microscope"), ("lens_name", "Objective")):
                t = _text(_f(mi, "minfo_ext", fld))
                if t:
                    meta[label] = t
            z = _f(mi, "minfo_ext", "zoom_factor")
            if z:
                meta["Zoom"] = _num(z)
        # pixel size: MeasureInfoExt.image_size is the field of view in µm (sdtfile docs); it is trusted only when
        # SPCM had the scanner connected (scope_connected), otherwise it is a default of the setup panel
        px = py = None
        calib_note = ""
        img_size = float(_f(mi, "minfo_ext", "image_size", default=0) or 0)
        if img_size > 0 and np.isfinite(img_size):
            if int(_f(mi, "minfo_ext", "scope_connected", default=0) or 0):
                px = img_size / b0.nx
                py = img_size / b0.ny if b0.ny == b0.nx else None
                calib_note = (f"pixel size = MeasureInfoExt.image_size {img_size:g} µm / {b0.nx} pixels "
                              f"(scanner connected)")
            else:
                calib_note = (f"MeasureInfoExt.image_size {img_size:g} µm was recorded without a connected "
                              f"scanner (scope_connected = 0): no pixel size")
        meta["Block type"] = f"{b0.bt.mode} {b0.bt.contents}" + (" (ZIP)" if b0.bt.compress and not b0.bt.lz4 else
                                                                  " (LZ4)" if b0.bt.lz4 else "")
        date = ""
        d, t = _text(_f(mi, "date")), _text(_f(mi, "time"))
        if len(d) == 10 and d[4] == "-" and len(t) >= 8:
            date = f"{d}T{t[:8]}"
        elif getattr(info, "date", ""):
            date = f"{info.date}T{getattr(info, 'time', '00:00:00')}"

        sprops: dict[str, str] = {}
        for b in blocks:
            _flatten(b.bh, f"SDT block {b.index} header ", sprops)
            sprops[f"SDT block {b.index} type"] = f"{b.bt.mode} {b.bt.contents} {b.dtype} compress={b.bt.compress}"
            sprops[f"SDT block {b.index} number"] = f"module {b.bno.module}, block {b.bno.block}"
        for j in sorted({int(b.bh["meas_desc_block_no"]) for b in blocks}):
            _flatten(f.measure_info[j], f"SDT measure_info[{j}] ", sprops)

        notes = ["H = TCSPC time bins (photon arrival time histogram per pixel); sum over H = intensity image"]
        if nc > 1:
            notes.append(f"{nc} data blocks shown as channels (module / block numbers "
                         f"{', '.join(f'{b.bno.module}/{b.bno.block}' for b in blocks)})")
        if R > 1:
            notes.append(f"{R} tiles (scan_rx x scan_ry or image_rx x image_ry) as axis R, not stitched")
        if (b0.yp, b0.xp) != (b0.ny, b0.nx):
            notes.append(f"stored with padded size {b0.yp} x {b0.xp}; cropped to {b0.ny} x {b0.nx}")
        notes.append("the first plane of a block decodes the whole block once (a few seconds for large blocks)")
        if calib_note:
            notes.append(calib_note)
        group = f" #{gi + 1}" if len(groups) > 1 else ""   # the file's title is in the properties
        # first the intensity image (what the TCSPC histogram sums to, the usual overview), then the histogram
        # itself; its planes are cut from the adapter's decoded block (no copy in a temporary file)
        series.append(SeriesSpec(
            name=f"Intensity{group} (sum over H)", axes=axes.replace("H", ""),
            shape=tuple(n for a, n in zip(axes, shape) if a != "H"), dtype=_sum_dtype(b0.dtype),
            read_plane=read_intensity,
            cache=True, px=px, py=py, dz=None, dt=None, timestamps=[], channels=channels, date=date, meta=meta,
            properties={}, notes=[]))
        series.append(SeriesSpec(
            name=f"TCSPC histogram{group}", axes=axes, shape=shape, dtype=b0.dtype.newbyteorder("="),
            read_plane=read_plane, cache=False,
            px=px, py=py, dz=None, dt=None, timestamps=[], channels=channels, date=date, meta=meta,
            properties=dict(list(sprops.items())[:3000]), notes=notes))

    return FormatInfo(kind="Becker & Hickl SDT", version=version, software=software, series=series,
                      properties=dict(list(props.items())[:3000]), metadata=metadata, warnings=warnings,
                      close=f.close)
