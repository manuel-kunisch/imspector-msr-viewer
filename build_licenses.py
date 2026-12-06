"""
build_licenses.py -- license texts for the ready-to-run apps; used by msr_viewer.spec and msr_viewer_macos.spec.

The apps bundle Python, PyQt5 with Qt, ffmpeg and the Python packages the viewer imports. Their licenses
want their texts to travel with the binaries (BSD, MIT, Apache, PSF). PyQt5 is under the GNU GPL v3 (Qt under
the LGPL v3, the bundled ffmpeg under the GPL), so the app as a whole is conveyed under the GPL v3 (see
THIRD_PARTY_NOTICES.md). license_datas() returns the PyInstaller data entries that put, next to the modules
(Contents/Resources in the macOS app; Help > Licenses and third-party notices opens the folder with its
"Open license texts" button):

    LICENSE.txt                         the MIT license of the MSR Viewer's own code
    LICENSES/GPL-3.0.txt                GNU General Public License v3
    LICENSES/LGPL-3.0.txt               GNU Lesser General Public License v3
    LICENSES/BUNDLED.txt                each bundled component with version, license and home page
    LICENSES/<package>-<version>/...    the license files each bundled package ships
    LICENSES/Python-<version>/LICENSE.txt, license.rst, ...
    LICENSES/ffmpeg-<version>/BUILD.txt what the bundled ffmpeg says about itself (version, configure line)

The third-party code inside Qt, Python, SciPy, ffmpeg and hdf5plugin's HDF5 filters has no license files in the
wheels; upstream_licenses.py adds those texts (Qt-<version>/, Python-<version>/, scipy-<version>/bundled/,
ffmpeg-<version>/, hdf5plugin-<version>/filters/), from the cache LICENSES/upstream/ or downloaded into it.
The packages are found from what PyInstaller's Analysis collected, so the list follows the build.
"""

from __future__ import annotations

import importlib.metadata as md
import platform
import re
import sys
import sysconfig
from pathlib import Path

# license files in a distribution: file names containing these (upper case), not code; PATENTS files carry
# the patent grants of codecs (rav1e in imagecodecs, libvpx, libwebp)
_LICENSE_WORDS = ("LICEN", "COPYING", "NOTICE", "AUTHORS", "PATENT")
_CODE_SUFFIXES = (".py", ".pyc", ".pyd", ".so", ".dll", ".dylib")
# the frozen app runs code of these too (bootloader, loader and runtime hooks), though nothing imports them
_ALWAYS = ("pyinstaller", "pyinstaller-hooks-contrib")
# license names where the metadata says too little or too much (keys: normalized distribution names)
_LICENSE_OVERRIDES = {
    "pyinstaller": "GPL-2.0-or-later with the bootloader exception; runtime parts Apache-2.0 (see COPYING.txt)",
    "pyinstaller-hooks-contrib": "Apache-2.0 for the runtime hooks in the app (GPL-2.0-or-later for the build hooks)",
    "matplotlib": "Matplotlib license (PSF-based)",
    "python-dateutil": "Apache-2.0 AND BSD-3-Clause (see its LICENSE)",
    "pyqt5": "GPL v3 (Riverbank Computing; also sold under a commercial license)",
    "pyqt5-qt5": "LGPL v3 (Qt); its third-party parts: see THIRD_PARTY_NOTICES.md",
}


def _top_names(analysis) -> set[str]:
    """Top-level import / folder names of everything the Analysis collected."""
    names = set()
    for toc in (analysis.pure, analysis.binaries, analysis.datas):
        for entry in toc:
            # "PyQt5.QtCore" (module), "PyQt5/Qt5/bin/Qt5Core.dll", "numpy.libs/..." (files) -> PyQt5, numpy
            names.add(str(entry[0]).replace("\\", "/").split("/")[0].split(".")[0])
    return names


def _license_name(meta) -> str:
    """Short license name of a distribution from its metadata."""
    expr = meta.get("License-Expression")
    if expr:
        return expr.strip()
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and len(text) <= 60:
        return text
    classifiers = [c.split("::")[-1].strip() for c in (meta.get_all("Classifier") or [])
                   if c.startswith("License ::") and "OSI Approved ::" in c]
    if classifiers:
        return " / ".join(classifiers)
    return "see the license files"


def _home(meta) -> str:
    if meta.get("Home-page"):
        return meta["Home-page"].strip()
    urls = {}
    for item in meta.get_all("Project-URL") or []:
        label, _, url = item.partition(",")
        urls[label.strip().lower()] = url.strip()
    for key in ("homepage", "source", "source code", "repository"):
        if key in urls:
            return urls[key]
    return next(iter(urls.values()), "")


def _license_files(dist) -> list[tuple[Path, str]]:
    """(source file, path below the package's folder in LICENSES) of each license file of a distribution."""
    out = []
    for f in dist.files or []:
        parts = Path(str(f)).parts
        name = parts[-1]
        if name.lower().endswith(_CODE_SUFFIXES):
            continue
        in_licenses = len(parts) > 2 and parts[0].endswith(".dist-info") and parts[1] == "licenses"
        if not (in_licenses or any(w in name.upper() for w in _LICENSE_WORDS)):
            continue
        src = Path(dist.locate_file(f))
        if not src.is_file():
            continue
        rel = parts[2:] if in_licenses else parts[1:] if parts[0].endswith(".dist-info") else parts
        out.append((src, "/".join(rel)))
    return out


def _python_license() -> Path | None:
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    for p in (Path(sys.base_prefix) / "LICENSE.txt", stdlib / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE",
              Path(sys.base_prefix) / "LICENSE_PYTHON.txt", stdlib.parent / "LICENSE.txt"):
        if p.is_file():
            return p
    return None


def _ffmpegs(analysis) -> list[tuple[str, Path]]:
    """(version, source path) of the ffmpeg executables collected from imageio_ffmpeg (version from the name)."""
    out = {}
    for toc in (analysis.binaries, analysis.datas):
        for entry in toc:
            src = Path(str(entry[1]))
            m = re.match(r"ffmpeg-.*?-v(\d[\w.]*?)(?:\.exe)?$", src.name)
            if m:
                out.setdefault(m.group(1), src)
    return list(out.items())


def _ffmpeg_build(exe: Path) -> tuple[str, str, list[str]]:
    """(license, report, configure options) of an ffmpeg executable: what it says with -version, -buildconf, -L.

    FFmpeg's license follows its configure line: --enable-gpl makes it GPL v2 or later, with
    --enable-version3 GPL v3 or later; without --enable-gpl it is LGPL (v3 or later with version3)."""
    import os
    import shutil
    import stat
    import subprocess
    import tempfile

    if os.name != "nt" and not os.access(exe, os.X_OK):
        # the copy in site-packages may lack the exec bit (PyInstaller sets it only on the copy in the app)
        tmp = Path(tempfile.mkdtemp(prefix="msr_ffmpeg_")) / exe.name
        shutil.copy2(exe, tmp)
        tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        exe = tmp
    parts, conf = [], ""
    for args in (["-version"], ["-buildconf"], ["-L"]):
        try:
            r = subprocess.run([str(exe), "-hide_banner", *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60)
            text = (r.stdout or r.stderr).strip()
            if args == ["-buildconf"] and r.returncode == 0 and "configuration:" in r.stdout:
                conf = r.stdout   # only from a run that worked: never a license guessed from an error text
        except (OSError, subprocess.SubprocessError) as exc:
            text = f"(could not run {exe.name} {' '.join(args)}: {exc})"
        parts.append(f"$ ffmpeg {' '.join(args)}\n{text}\n")
    gpl, v3 = "--enable-gpl" in conf, "--enable-version3" in conf
    if "--enable-nonfree" in conf:
        lic = "nonfree: NOT redistributable"
    elif not conf:
        lic = "unknown"
    else:
        lic = ("GPL" if gpl else "LGPL") + ("-3.0-or-later" if v3 else "-2.0-or-later" if gpl else "-2.1-or-later")
    return lic, "\n".join(parts), re.findall(r"--(?:enable|disable)-[\w-]+", conf)


def license_datas(analysis, project_root: Path, workpath: str | Path) -> list[tuple[str, str, str]]:
    """PyInstaller TOC entries (dest, source, "DATA") with the license texts of the app and of all it bundles."""
    project_root = Path(project_root)
    out_dir = Path(workpath) / "licenses"
    out_dir.mkdir(parents=True, exist_ok=True)
    datas = [
        ("LICENSE.txt", str(project_root / "LICENSE"), "DATA"),
        ("LICENSES/GPL-3.0.txt", str(project_root / "LICENSES" / "GPL-3.0.txt"), "DATA"),
        ("LICENSES/LGPL-3.0.txt", str(project_root / "LICENSES" / "LGPL-3.0.txt"), "DATA"),
    ]
    m = re.search(r'^__version__ = "([^"]+)"', (project_root / "msr_viewer.py").read_text(encoding="utf-8"), re.M)
    app_version = m.group(1) if m else "?"

    rows = [("MSR Viewer", app_version, "MIT", "https://github.com/manuel-kunisch/imspector-msr-viewer")]
    py_license = _python_license()
    py_version = platform.python_version()
    rows.append(("Python", py_version, "PSF-2.0 (and the licenses in its LICENSE.txt)", "https://www.python.org"))
    if not py_license:   # the PSF license asks for its text in every copy
        raise SystemExit(f"build_licenses: Python's LICENSE.txt not found (looked in {sys.base_prefix} and the "
                         "standard library folder)")
    datas.append((f"LICENSES/Python-{py_version}/LICENSE.txt", str(py_license), "DATA"))

    by_top = md.packages_distributions()
    names = set()
    for top in _top_names(analysis):
        names.update(by_top.get(top, []))
    for name in _ALWAYS:
        try:
            md.distribution(name)
            names.add(name)
        except md.PackageNotFoundError:
            pass

    seen = set()
    dists = []
    for name in names:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        key = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        if key not in seen:
            seen.add(key)
            dists.append(dist)
    missing = []
    for dist in sorted(dists, key=lambda d: d.metadata["Name"].lower()):
        meta = dist.metadata
        folder = f"{meta['Name']}-{dist.version}"
        files = _license_files(dist)
        for src, rel in files:
            datas.append((f"LICENSES/{folder}/{rel}", str(src), "DATA"))
        lic = _LICENSE_OVERRIDES.get(re.sub(r"[-_.]+", "-", meta["Name"]).lower()) or _license_name(meta)
        if not files:
            missing.append(meta["Name"])
            if "GPL" in lic.upper():
                lic += " (text: LGPL-3.0.txt / GPL-3.0.txt)" if "LGPL" in lic.upper() else " (text: GPL-3.0.txt)"
        rows.append((meta["Name"], dist.version, lic, _home(meta)))

    ffmpeg_version, ffmpeg_options, ffmpeg_license = None, [], None
    for version, exe in _ffmpegs(analysis):
        lic, report, ffmpeg_options = _ffmpeg_build(exe)
        ffmpeg_version, ffmpeg_license = version, lic
        build = out_dir / f"ffmpeg-{version}" / "BUILD.txt"
        build.parent.mkdir(parents=True, exist_ok=True)
        build.write_text(
            f"The ffmpeg executable in this app ({exe.name}, from imageio-ffmpeg) as it describes itself: version and\n"
            "builder, configure line (the external libraries it contains) and license. Source code: FFmpeg's release\n"
            f"of the same version, https://ffmpeg.org/releases/ffmpeg-{version.split('-')[0]}.tar.xz, and see\n"
            "THIRD_PARTY_NOTICES.md.\n\n" + report, encoding="utf-8")
        if "nonfree" in lic:
            raise SystemExit(f"build_licenses: {exe} is a nonfree ffmpeg build, which may not be redistributed")
        if lic == "unknown":   # never guess the license of a GPL binary; BUILD.txt says why it failed
            raise SystemExit(f"build_licenses: could not read the configure line of {exe} (does it run on this "
                             f"machine?); see {build}")
        datas.append((f"LICENSES/ffmpeg-{version}/BUILD.txt", str(build), "DATA"))
        rows.append(("ffmpeg (executable from imageio-ffmpeg)", version,
                     f"{lic} (text: GPL-3.0.txt; build: ffmpeg-{version}/BUILD.txt)", "https://ffmpeg.org"))

    # the third-party code compiled into Qt, Python, SciPy, ffmpeg and hdf5plugin's filters, whose texts no wheel ships
    import upstream_licenses
    versions = {re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower(): d.version for d in dists}
    qt_binaries = {upstream_licenses.qt_binary(str(e[0])) for e in analysis.binaries} - {None}
    # hdf5plugin's filters: its PyInstaller hook collects them as data files, which PyInstaller may move to the
    # binaries; both lists are read after the .spec files dropped the unused filters
    hdf5_filters = {upstream_licenses.hdf5_filter(str(e[0])) for e in list(analysis.binaries) + list(analysis.datas)}
    files, sections, warnings = upstream_licenses.collect(
        project_root, qt_version=versions.get("pyqt5-qt5"), qt_binaries=qt_binaries, python_version=py_version,
        scipy_version=versions.get("scipy"), ffmpeg_version=ffmpeg_version, ffmpeg_options=ffmpeg_options,
        ffmpeg_license=ffmpeg_license, hdf5plugin_version=versions.get("hdf5plugin"),
        hdf5_filters=hdf5_filters - {None})
    datas += [(f"LICENSES/{dest}", str(src), "DATA") for dest, src in files]

    width = [max(len(r[i]) for r in rows) for i in range(3)]
    lines = [
        f"Software in the MSR Viewer {app_version} app ({platform.system()} {platform.machine()}): "
        "name, version, license, home page.",
        "The license files of each package are in the folder of the same name next to this file; GPL-3.0.txt",
        "and LGPL-3.0.txt are the GNU licenses. The MSR Viewer's own code is under the MIT license (LICENSE.txt",
        "next to this folder). PyQt5 is under the GNU GPL v3 and ffmpeg under the GNU GPL, so the app as a whole",
        "is conveyed under the GNU GPL v3; THIRD_PARTY_NOTICES.md says where the source code of each part is.",
        "",
    ]
    lines += [f"{n:<{width[0]}}  {v:<{width[1]}}  {lic:<{width[2]}}  {home}".rstrip() for n, v, lic, home in rows]
    for title, part_rows in sections:
        if part_rows:
            w = [max(len(r[i]) for r in part_rows) for i in range(2)]
            lines += ["", title + ": name, license, where", ""]
            lines += [f"{n:<{w[0]}}  {lic:<{w[1]}}  {where}".rstrip() for n, lic, where in part_rows]
    if warnings:   # what the build could not include, so that the list does not claim more than the app holds
        lines += ["", "Not included:"] + [f"- {w}" for w in warnings]
    bundled = out_dir / "BUNDLED.txt"
    bundled.write_text("\n".join(lines) + "\n", encoding="utf-8")
    datas.append(("LICENSES/BUNDLED.txt", str(bundled), "DATA"))
    if missing:
        print(f"build_licenses: no license files shipped by: {', '.join(missing)}", file=sys.stderr)
    for warning in warnings:
        print(f"build_licenses: {warning}", file=sys.stderr)
    return datas
