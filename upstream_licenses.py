"""
upstream_licenses.py -- license texts of the third-party code inside the bundled Qt, Python, SciPy, ffmpeg and
the HDF5 filters of hdf5plugin; used by build_licenses.py.

No installed package ships these texts: the Qt wheels carry only Qt's own license, Python's LICENSE.txt does
not reproduce everything built into Python, SciPy's wheel lacks the licenses of most code it compiles in, the
ffmpeg executable contains libraries (x264, x265, ...) with no text at all, and hdf5plugin's wheel has only its
own license, not those of the compression code in its filters. upstream_licenses.json says where each text
is upstream (raw URLs pinned to a tag or commit) and which Qt library or plugin, Python or SciPy version, ffmpeg
configure option or hdf5plugin filter it belongs to. build_licenses.py calls collect() with what the build
bundles. The texts come from the cache LICENSES/upstream/ in the repository and are downloaded into it when
missing, so a build with new versions (the macOS build has a newer Qt, for example) fetches them once;
LICENSES/upstream/SOURCES.json records the URL and SHA-256 of each download. Commit the cache with it.

Of a source file whose license is only in its header comment (md5.cpp, tif_lzw.c, ...), only that comment is
kept. The build stops when it bundles a Qt library or plugin, an ffmpeg configure option, or an hdf5plugin
version or filter the table does not know, or when a text cannot be downloaded, rather than ship an app without
it. For a Python or SciPy version the table has no list for, it ships what it can (license.rst,
LICENSES_bundled.txt), prints a warning and lists the gap under "Not included" in BUNDLED.txt.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import platform
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CACHE_DIR = Path("LICENSES") / "upstream"
TABLE = Path(__file__).with_name("upstream_licenses.json")
_MAX_BYTES = 2_000_000
# files whose license is in the header comment: only that comment is kept
_SOURCE_SUFFIXES = (".c", ".h", ".cc", ".cpp", ".hpp", ".py")


# ---------------------------------------------------------------------------------------------- download cache

def _ssl_context() -> ssl.SSLContext:
    # python.org's macOS Python has no CA certificates until "Install Certificates.command" ran; pip's own
    # certifi works everywhere
    for name in ("certifi", "pip._vendor.certifi"):
        try:
            module = __import__(name, fromlist=["where"])
            return ssl.create_default_context(cafile=module.where())
        except Exception:
            continue
    return ssl.create_default_context()


def _download_failed(url: str, exc: Exception):
    raise SystemExit(f"upstream_licenses: could not download {url}: {exc}\n"
                     "The build needs the network once to fetch license texts it has not cached yet "
                     f"(in {CACHE_DIR}).")


def _download(url: str, decode: str | None = None, html_ok: bool = False) -> bytes:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60, context=_ssl_context()) as r:
                data = r.read(_MAX_BYTES + 1)
            break
        except urllib.error.HTTPError as exc:
            # some project servers (savannah, GitLab) answer 5xx now and then: try again; 4xx is final
            if exc.code < 500 or attempt == 2:
                _download_failed(url, exc)
        except (urllib.error.URLError, OSError) as exc:     # time-outs, refused connections: try again
            if attempt == 2:
                _download_failed(url, exc)
        except ValueError as exc:
            _download_failed(url, exc)
        time.sleep(5 * (attempt + 1))
    if len(data) > _MAX_BYTES:
        raise SystemExit(f"upstream_licenses: {url} is larger than {_MAX_BYTES} bytes; not a license text")
    if decode == "base64":
        data = base64.b64decode(data)
    head = data[:600].lstrip().lower()
    if not html_ok and (head.startswith(b"<!doctype html") or head.startswith(b"<html")):
        raise SystemExit(f"upstream_licenses: {url} returned a web page, not the license text")
    if not data.strip():
        raise SystemExit(f"upstream_licenses: {url} returned nothing")
    return data


_LICENSE_WORDS = re.compile(r"copyright|licen[cs]e|public domain|permission is hereby", re.I)


def _line_marker(suffix: str) -> str:
    return {".py": "#", ".asm": ";"}.get(suffix, "//")


def _comment_at(text: str, i: int, suffix: str) -> int | None:
    """End of the comment that starts at text[i], None if no comment starts there."""
    if suffix == ".py":
        if text.startswith(('"""', "'''"), i):
            end = text.find(text[i:i + 3], i + 3)
            return len(text) if end == -1 else end + 3
    elif suffix != ".asm" and text.startswith("/*", i):
        end = text.find("*/", i + 2)
        return len(text) if end == -1 else end + 2
    marker = _line_marker(suffix)
    if not text.startswith(marker, i):
        return None
    end = i
    while True:                                      # a run of line comments
        nl = text.find("\n", end)
        if nl == -1:
            return len(text)
        nxt = nl + 1
        while nxt < len(text) and text[nxt] in " \t":
            nxt += 1
        if not text.startswith(marker, nxt):
            return nl
        end = nxt


def _comment_start(text: str, pos: int, suffix: str) -> int | None:
    """Start of the comment that contains text[pos], None if pos is in code."""
    if suffix == ".py":
        for quote in ('"""', "'''"):
            if text.count(quote, 0, pos) % 2:
                return text.rfind(quote, 0, pos)
    elif suffix != ".asm":
        opened, closed = text.rfind("/*", 0, pos), text.rfind("*/", 0, pos)
        if opened > closed:
            return opened
    line_start = text.rfind("\n", 0, pos) + 1
    stripped = text[line_start:pos].lstrip(" \t")
    if stripped.startswith(_line_marker(suffix)):
        return pos - len(stripped)
    return None


def license_header(text: str, suffix: str) -> str | None:
    """The top of a source file through its license comment and the comments right after it (more notices,
    often), None when no comment mentions a license."""
    for m in _LICENSE_WORDS.finditer(text):
        line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        start = None if "SPDX-" in line else _comment_start(text, m.start(), suffix)
        if start is None:          # an SPDX line only names the license; a word in code is no notice
            continue
        end = _comment_at(text, start, suffix)
        while True:
            nxt = end
            while nxt < len(text) and text[nxt] in " \t\r\n":
                nxt += 1
            more = _comment_at(text, nxt, suffix) if nxt < len(text) else None
            if more is None:
                return text[:end]
            end = more
    return None


class _Cache:
    """LICENSES/upstream/ in the repository: each text downloaded once, with its source in SOURCES.json."""

    def __init__(self, project_root: Path):
        self.root = Path(project_root) / CACHE_DIR
        self.index_path = self.root / "SOURCES.json"
        try:
            self.index = json.loads(self.index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.index = {}
        self.changed = False

    def get(self, rel: str, url: str, decode: str | None = None, keep_all: bool = False) -> Path:
        path = self.root / rel
        known = self.index.get(rel, {})
        trimmed = keep_all and "kept" in known       # only the comment cached, but the whole file is wanted
        if path.is_file() and known.get("url") == url and not trimmed:
            return path
        data = _download(url, decode, html_ok=rel.endswith((".html", ".htm")))
        entry = {"url": url, "sha256": hashlib.sha256(data).hexdigest(),
                 "downloaded": datetime.date.today().isoformat()}
        suffix = Path(rel).suffix.lower()
        if suffix in _SOURCE_SUFFIXES and not keep_all:
            text = data.decode("utf-8", errors="replace")
            header = license_header(text, suffix)
            if header is None:
                print(f"upstream_licenses: no license comment found in {url}; keeping the whole file",
                      file=sys.stderr)
            elif len(header) < len(text):
                data = (header.rstrip() + f"\n\n[The license comment at the top of {url}; the rest of the "
                        "file is code.]\n").encode("utf-8")
                entry["kept"] = "license comment only"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.index[rel] = entry
        self.changed = True
        self.save()     # at once, so a later failed download does not lose the record of this one
        print(f"upstream_licenses: downloaded {url}", file=sys.stderr)
        return path

    def save(self) -> None:
        if self.changed:
            self.root.mkdir(parents=True, exist_ok=True)
            # LF on every system: git keeps this folder byte for byte (.gitattributes)
            self.index_path.write_text(json.dumps(dict(sorted(self.index.items())), indent=1) + "\n",
                                       encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------------------------- Qt binaries

# files in the Qt folder of PyQt5 that are not Qt: the Microsoft C++ runtime (THIRD_PARTY_NOTICES.md)
_NOT_QT = ("msvcp140", "msvcp140_1", "msvcp140_2", "vcruntime140", "vcruntime140_1", "concrt140")


def qt_binary(dest: str) -> str | None:
    """Normalized name of a Qt library or plugin from its path in the app, None for anything else.

    PyQt5/Qt5/bin/Qt5Core.dll and PyQt5/Qt5/lib/QtCore.framework/Versions/5/QtCore -> QtCore;
    PyQt5/Qt5/plugins/platforms/qwindows.dll and .../libqcocoa.dylib -> qwindows, qcocoa."""
    p = dest.replace("\\", "/")
    if not p.startswith("PyQt5/Qt5/") or "/translations/" in p or "/qml/" in p:
        return None
    if ".framework/" in p:
        name = p.split(".framework/")[0].rsplit("/", 1)[-1]
        # a framework's resources (Info.plist, ...) are data, not the library
        return name if p.rsplit("/", 1)[-1] == name else None
    name = p.rsplit("/", 1)[-1]
    if not name.lower().endswith((".dll", ".dylib", ".so")) and ".so." not in name:
        return None
    stem = name.split(".")[0]
    if stem.lower() in _NOT_QT:
        return None
    if stem.startswith("lib") and stem not in ("libEGL", "libGLESv2"):
        stem = stem[3:]
    if stem.startswith("Qt5"):
        stem = "Qt" + stem[3:]
    return stem


# ---------------------------------------------------------------------------------------------- collect

def _platform() -> str:
    return {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), platform.system().lower())


def hdf5_filter(dest: str) -> str | None:
    """Name of an HDF5 filter library of hdf5plugin from its path in the app, None for anything else.

    hdf5plugin/plugins/libh5blosc.dll, .../libh5blosc.dylib, .../libh5blosc.so -> libh5blosc."""
    p = dest.replace("\\", "/")
    if not p.startswith("hdf5plugin/plugins/"):
        return None
    name = p.rsplit("/", 1)[-1]
    return name.split(".")[0] if name.startswith("libh5") else None


def collect(project_root: Path, *, qt_version: str | None = None, qt_binaries=(), python_version: str,
            scipy_version: str | None = None, ffmpeg_version: str | None = None, ffmpeg_options=(),
            ffmpeg_license: str | None = None, hdf5plugin_version: str | None = None, hdf5_filters=()):
    """License texts for what the build bundles.

    Returns (files, sections, warnings): files are (path below LICENSES/, source file) pairs, sections are
    (title, rows of (name, license, where)) for BUNDLED.txt."""
    table = json.loads(TABLE.read_text(encoding="utf-8"))
    # hdf5plugin first: an app whose filters the table does not cover stops before anything is downloaded
    shipped_h5 = set(hdf5_filters)
    h5_check = bool(hdf5plugin_version and shipped_h5 and "hdf5plugin" in table)
    if h5_check:
        hp = table["hdf5plugin"]
        # the texts are pinned to one release's lib/ folder: another release may compile other code into them
        if hdf5plugin_version not in hp["versions"]:
            raise SystemExit(f"upstream_licenses: the app ships filters of hdf5plugin {hdf5plugin_version}, but "
                             f"{TABLE.name} lists the code inside them for hdf5plugin {', '.join(hp['versions'])} "
                             "only. Install that version for the build (pip install hdf5plugin==<version>), or check "
                             "the new release's setup.py and lib/ folder and add it to the table.")
        unknown = sorted(shipped_h5 - {flt for p in hp["parts"] for flt in p["filters"]})
        if unknown:
            raise SystemExit(f"upstream_licenses: the app ships hdf5plugin filters that {TABLE.name} does not "
                             f"know: {', '.join(unknown)}. Add the code compiled into them (hdf5plugin's setup.py) "
                             "with its license files, or leave them out of the app (_unused_h5_filters in the "
                             ".spec files).")
    cache = _Cache(project_root)
    plat = _platform()
    files, sections, warnings = [], [], []

    def add(group: str, shared: str, f: dict, **fill: str) -> None:
        """f's text into the app under group/; cached under group/ when its URL depends on the version
        ({tag}, {version}), else under shared/, so that other versions reuse it."""
        url = f["url"]
        for key, value in fill.items():
            url = url.replace("{" + key + "}", value)
        cached = f"{group if url != f['url'] else shared}/{f['dest']}"
        files.append((f"{group}/{f['dest']}", cache.get(cached, url, f.get("decode"), keep_all=f.get("keep") == "all")))

    def version_matches(spec: str, version: str) -> bool:
        if spec.startswith(">="):
            as_tuple = lambda v: tuple(int(x) for x in re.findall(r"\d+", v)[:3])
            return as_tuple(version) >= as_tuple(spec[2:])
        return spec in ("*", version)

    # Qt: the third-party parts compiled into each library and plugin the app ships
    if qt_version:
        qt = table["qt"]
        tag = qt["tags"].get(qt_version) or qt["tag_pattern"].format(version=qt_version)
        parts = [p for p in qt["parts"] if plat in p["platforms"]]
        known = set(qt["no_third_party"]) | set(qt["no_text"]) | {b for p in parts for b in p["binaries"]}
        shipped = set(qt_binaries)
        unknown = sorted(shipped - known)
        if unknown:
            raise SystemExit(f"upstream_licenses: the app ships Qt libraries or plugins that {TABLE.name} does not "
                             f"know for {plat}: {', '.join(unknown)}. Add the third-party parts compiled into them "
                             "(see their qt_attribution.json files), or list them under no_third_party.")
        rows = []
        for p in parts:
            hit = sorted(shipped & set(p["binaries"]))
            if hit:
                for f in p["files"]:
                    add(f"Qt-{qt_version}", "Qt", f, tag=tag)
                rows.append((p["name"], p["license"], ", ".join(hit)))
        sections.append((f"Third-party code inside Qt {qt_version} (texts in Qt-{qt_version}/)", rows))

    # Python: license.rst with the licenses of the software built into Python, and files it does not reproduce
    rows = []
    for p in table["python"]["parts"]:
        if any(version_matches(spec, python_version) for spec in p["versions"]):
            for f in p["files"]:
                add(f"Python-{python_version}", "Python", f, version=python_version)
            rows.append((p["name"], p["license"], "Python"))
        else:
            warnings.append(f"Python {python_version}: no license text listed for {p['name']} (listed for "
                            f"{', '.join(p['versions'])}); see {TABLE.name}")
    sections.append((f"Software built into Python {python_version} (texts in Python-{python_version}/)", rows))

    # SciPy: the code its extension modules compile in, as its LICENSES_bundled.txt lists it
    if scipy_version:
        sc = table["scipy"]
        group = f"scipy-{scipy_version}/bundled"
        add(group, "scipy", {"dest": "LICENSES_bundled.txt", "url": sc["bundled_list"]}, version=scipy_version)
        rows = []
        if scipy_version in sc["versions"]:
            for p in sc["parts"]:
                for f in p["files"]:
                    add(group, "scipy", f)
                rows.append((p["name"], p["license"], "SciPy"))
        else:
            warnings.append(f"SciPy {scipy_version}: only its LICENSES_bundled.txt is included; {TABLE.name} lists "
                            f"the license files for SciPy {', '.join(sc['versions'])}")
        sections.append((f"Code compiled into SciPy {scipy_version} (texts in {group}/)", rows))

    # ffmpeg: the libraries each configure option links in, the toolchain runtime and FFmpeg's own files
    if ffmpeg_version and "ffmpeg" in table:
        ff = table["ffmpeg"]
        options = {o for o in ffmpeg_options if o.startswith("--enable-")}
        parts = [p for p in ff["parts"] if plat in p["platforms"]]
        known = set(ff["no_text_options"]) | {o for p in parts for o in p["options"]}
        unknown = sorted(options - known)
        if unknown:
            raise SystemExit(f"upstream_licenses: the bundled ffmpeg is configured with options that "
                             f"{TABLE.name} does not know for {plat}: {', '.join(unknown)}. Add the license texts "
                             "of the libraries they link in (or list them under no_text_options).")
        rows = []
        for p in parts:
            hit = sorted(options & set(p["options"]))
            general = [o for o in p["options"] if o.startswith("(")]   # "(ffmpeg)", "(toolchain)"
            if hit or general:
                for f in p["files"]:
                    add(f"ffmpeg-{ffmpeg_version}", "ffmpeg", f, version=ffmpeg_version)
                # FFmpeg's own license depends on how it was configured: the one build_licenses read from it
                lic = ffmpeg_license if p["key"] == "ffmpeg:ffmpeg" and ffmpeg_license else p["license"]
                rows.append((p["name"], lic, ", ".join(hit or general)))
        sections.append((f"Inside ffmpeg {ffmpeg_version} (texts in ffmpeg-{ffmpeg_version}/)", rows))

    # hdf5plugin: the code compiled into each HDF5 filter library the app ships (its wheel has only its own MIT
    # license)
    if h5_check:
        hp = table["hdf5plugin"]
        group = f"hdf5plugin-{hdf5plugin_version}/filters"
        rows = []
        for p in hp["parts"]:
            hit = sorted(shipped_h5 & set(p["filters"]))
            if hit and plat in p.get("platforms", [plat]):    # some code is compiled in on one platform only
                for f in p["files"]:
                    add(group, "hdf5plugin", f)
                rows.append((p["name"], p["license"], ", ".join(hit)))
        sections.append((f"Inside the HDF5 filters of hdf5plugin {hdf5plugin_version} (texts in {group}/)", rows))

    cache.save()
    return files, sections, warnings
