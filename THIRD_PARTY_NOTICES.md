# Licenses and third-party notices

**The MSR Viewer's own code**: Copyright (c) 2026 Manuel Kunisch, under the MIT License (`LICENSE` in the
repository, `LICENSE.txt` in the apps). The files ported from 3Dscript are also under 3Dscript's BSD 2-Clause
License (see the 3Dscript section at the end).

**The ready-to-run apps** (the Windows zip and the macOS DMG) also contain Python, Qt, PyQt5, ffmpeg and the
Python packages the viewer uses. PyQt5 is licensed under the GNU General Public License v3 (and the bundled
ffmpeg under the GNU GPL), so each app as a whole is conveyed under the **GNU GPL version 3**
(`LICENSES/GPL-3.0.txt`). The viewer's code in it stays under the MIT License and every other part under its
own license, listed below. The apps come with no warranty, to the extent permitted by applicable law. This
holds for all apps released so far.

The apps released after v0.7.0 carry the license texts in their `LICENSES` folder (Help ▸ Licenses and
third-party notices ▸ *Open license texts*; on disk in `_internal` next to `MSR_Viewer.exe`, or in
`MSR Viewer.app/Contents/Resources`): the GNU GPL and LGPL v3, the license files of Python and of every bundled
Python package, what the bundled ffmpeg says about its build, and `BUNDLED.txt`, the list of what that app
contains, with versions and licenses. The build makes this folder (build_licenses.py), so it matches the app.
For the apps up to v0.7.0, the GNU texts are in the `LICENSES` folder of this repository.

The apps released after v0.8.3 also carry the license texts of the third-party code compiled into Qt, Python,
SciPy and ffmpeg (`LICENSES/Qt-<version>/`, `Python-<version>/`, `scipy-<version>/bundled/`,
`ffmpeg-<version>/`), each part listed in `BUNDLED.txt` with its license and the libraries or configure options
it belongs to. They come from the upstream sources, pinned to tags or commits where the projects have them:
`upstream_licenses.json` in this repository says where each text is and what it belongs to, and
`LICENSES/upstream/` keeps the downloaded texts with `SOURCES.json` (URL and SHA-256 of each download). Of a
source file whose license is in its header comment, only the comments at its top are kept (unless the table says
to keep the whole file). What a build could not include is listed under *Not included* in its `BUNDLED.txt`
(for example the SciPy texts, when the build has a SciPy version the table has no list for).

## Source code of the ready-to-run apps

- **MSR Viewer**: the tag of the same version in <https://github.com/manuel-kunisch/imspector-msr-viewer>
  (each release also offers it as *Source code*), with the build scripts (`build_windows.ps1`,
  `build_macos.sh`, the `.spec` files, `build_licenses.py`, `requirements.txt`).
- **PyQt5**: the source distribution of the version in `BUNDLED.txt` on PyPI,
  <https://pypi.org/project/PyQt5/#files> (for 5.15.11: <https://pypi.org/project/PyQt5/5.15.11/#files>,
  `PyQt5-5.15.11.tar.gz`).
- **Qt**: the Qt 5.15 source archive of the version of `PyQt5-Qt5` in `BUNDLED.txt`,
  `https://download.qt.io/archive/qt/5.15/<version>/single/` (Windows apps: Qt 5.15.2,
  <https://download.qt.io/archive/qt/5.15/5.15.2/single/qt-everywhere-src-5.15.2.tar.xz>).
- **ffmpeg**: FFmpeg's release of the version in `BUNDLED.txt`, <https://ffmpeg.org/releases/> (for 9.0.2:
  <https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz>), and the builders named in the ffmpeg section below.
- **Python and the Python packages**: <https://www.python.org/downloads/source/> and each package's page on
  <https://pypi.org>, at the versions in `BUNDLED.txt`.
- **Native libraries inside the Python packages**, which their source distributions do not contain: OpenBLAS in
  numpy and SciPy, <https://github.com/MacPython/openblas-libs> (which names the OpenBLAS commit it builds);
  the libraries in Pillow and matplotlib (libjpeg-turbo, libtiff, libwebp, OpenJPEG, Little CMS, zlib-ng,
  FreeType, Qhull), from their projects at the versions in Pillow's license file and matplotlib's build
  files; the libraries of the Windows build of Python (OpenSSL, libffi, bzip2, xz, zlib),
  <https://github.com/python/cpython-source-deps>.

## PyQt5 and Qt

**PyQt5**, Copyright (c) Riverbank Computing Limited, <https://www.riverbankcomputing.com/software/pyqt/>:
GNU GPL v3 (also sold under a commercial license, which this project does not use). **PyQt5-sip**: BSD
2-Clause License.

**Qt 5**, Copyright (C) The Qt Company Ltd. and other contributors, from the `PyQt5-Qt5` wheels of Riverbank
Computing (for Windows the official Qt 5.15.2 binaries; for macOS a newer Qt 5.15 built by Riverbank): GNU
Lesser General Public License v3 (`LICENSES/LGPL-3.0.txt`, which supplements `LICENSES/GPL-3.0.txt`); a few
plugins (such as WebGL streaming) only under the GNU GPL v3, which the app's license covers. The Qt libraries
are separate files in the app (in `_internal/PyQt5/Qt5` on Windows, inside the app bundle on macOS) and can be
replaced by a compatible build of Qt 5.15.

Qt contains third-party code under other licenses, among them ANGLE (`libEGL.dll`, `libGLESv2.dll` on
Windows; BSD 3-Clause, with parts under BSD 2-Clause, MIT and in the public domain), Mesa llvmpipe with LLVM
(`opengl32sw.dll` on Windows; MIT, Boost Software License 1.0 and the LLVM / University of Illinois license),
PCRE2, zlib, libpng, libjpeg-turbo, HarfBuzz, FreeType, double-conversion, MD4C, libtiff and libwebp (BSD,
MIT, zlib, libpng, IJG and FreeType licenses), the JavaScriptCore macro assembler in Qt QML (BSD 2-Clause),
libdbus headers in Qt D-Bus (AFL 2.1 or GPL v2 or later) and, in Qt 5.15.2, the freedesktop.org MIME
database (GPL v2 or later). The apps carry the texts of the parts compiled into the Qt libraries and plugins
they ship in `LICENSES/Qt-<version>/`, with Qt's own license files; Qt's list for Qt 5.15:
<https://doc.qt.io/archives/qt-5.15/licenses-used-in-qt.html>.

`d3dcompiler_47.dll` and the Microsoft Visual C++ runtime (`vcruntime140*.dll`, `msvcp140*.dll`, also as
renamed copies in `numpy.libs`, and the OpenMP runtime `vcomp140.dll` that imagecodecs uses) in the Windows app
are Microsoft's Distributable Code, Copyright (c) Microsoft Corporation, redistributed under Microsoft's terms
for redistributable code (not under the GNU GPL or the MIT License). The Universal C Runtime is part of Windows
10 and 11 and is not included.

## ffmpeg

The video export runs ffmpeg as a separate program: the executable that the Python package `imageio-ffmpeg`
(BSD 2-Clause License) ships. FFmpeg (<https://ffmpeg.org>) is under the GNU LGPL or GPL, depending on how it
is built; these builds contain GPL libraries (x264, x265 and others), so they are under the GNU GPL:

- Windows: the "essentials" build of gyan.dev (<https://www.gyan.dev/ffmpeg/builds/>), configured with
  `--enable-gpl --enable-version3`: GNU GPL v3 or later. Built from FFmpeg's release (for 9.0.2: commit
  `946fcce07b`, which the build's release page <https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2> gives
  as its source, the commit of FFmpeg's tag `n9.0.2`).
- macOS (Apple Silicon): the build of osxexperts.net (<https://www.osxexperts.net/>), configured with
  `--enable-gpl`: GNU GPL v2 or later, conveyed here under v3.

`LICENSES/ffmpeg-<version>/BUILD.txt` in each app is what the executable says about itself: version, builder,
the configure line with every library compiled into it, and its license. The license texts of these
libraries (and of the libraries they need), of the toolchain runtime linked into the Windows build and FFmpeg's
own license files are next to it in `LICENSES/ffmpeg-<version>/`. The sources of these libraries are on their
projects' sites; the builders do not publish them together with the builds.

## Notices for several parts

Qt, matplotlib and FFmpeg contain FreeType: portions of this software are copyright © 1996–2026 The FreeType
Project (<https://freetype.org>). All rights reserved.

FFmpeg, Qt and Pillow contain code of libjpeg: this software is based in part on the work of the Independent
JPEG Group.

## Python and Python packages

**Python** (the interpreter in the apps), Copyright (c) Python Software Foundation: PSF License Version 2. Its
license file is `LICENSES/Python-<version>/LICENSE.txt`; in the Windows app it also has the licenses of
libraries the Windows build of Python includes, such as bzip2, libffi and OpenSSL (Apache License 2.0). The
licenses of the software built into Python (also expat, libmpdec and zlib) are in
`LICENSES/Python-<version>/license.rst` (CPython's `Doc/license.rst`, also at
<https://docs.python.org/3.12/license.html>), with expat's current `COPYING` and the license files of HACL\*
and karamel (the hash functions), which license.rst lacks.

| Package | License |
|---|---|
| numpy | BSD 3-Clause, parts under 0BSD, MIT, Zlib and CC0 1.0; its OpenBLAS, LAPACK (BSD) and GCC runtime library (GPL v3 with the GCC Runtime Library Exception) in its `LICENSE.txt` |
| SciPy | BSD 3-Clause; Qhull, DOP, ducc and uarray under their own licenses (in its license files); OpenBLAS, LAPACK and GCC runtime as for numpy; further compiled-in code (SuperLU, ARPACK, HiGHS, L-BFGS-B, Boost.Math and others, BSD / MIT / Boost licenses), as SciPy's `LICENSES_bundled.txt` lists it, in `LICENSES/scipy-<version>/bundled/` (the license files for the SciPy versions `upstream_licenses.json` lists, now 1.18.1; for others `LICENSES_bundled.txt` itself) |
| scikit-image, contourpy, cycler, kiwisolver, lazy-loader, tifffile, colorama | BSD 3-Clause |
| python-dateutil | Apache 2.0 (contributions since 2017) and BSD 3-Clause |
| imageio-ffmpeg, PyQt5-sip | BSD 2-Clause |
| matplotlib | Matplotlib License (based on the PSF License); its FreeType, Qhull and the DejaVu and STIX fonts under their own licenses |
| pyqtgraph | MIT; its colour maps: the CET maps by Peter Kovesi (<https://colorcet.com>) under CC BY 4.0, turbo (Copyright 2019 Google LLC) under Apache 2.0, viridis, magma, plasma, inferno and cividis under CC0 |
| fontTools, pyparsing | MIT |
| Pillow | MIT-CMU; its bundled libraries (libjpeg-turbo, libtiff, libwebp, OpenJPEG, Little CMS, zlib-ng and others) in its license file |
| packaging | Apache 2.0 or BSD 2-Clause |
| tzdata | Apache 2.0 |
| PyInstaller (the start program of the apps) | bootloader GPL v2 or later with an exception that allows any license for the app; run-time parts Apache 2.0 |
| pyinstaller-hooks-contrib (a run-time hook of the apps) | Apache 2.0 |

The readers of other microscopy formats (from 0.9.0):

| Package | License |
|---|---|
| czifile, liffile, oiffile, oirfile, obffile, sdtfile (Christoph Gohlke); nd2, mrc (Talley Lambert) | BSD 3-Clause |
| imagecodecs | BSD 3-Clause; the codec libraries compiled into it (zlib, Zstandard, LZ4, Blosc, Blosc2, bitshuffle, bzip2, Snappy, ZFP, JPEG XR, libjpeg-turbo, libtiff, libpng, OpenJPEG and others) under their own licenses, whose texts it ships (in `LICENSES/imagecodecs-<version>/imagecodecs/licenses/`) |
| h5py | BSD 3-Clause; the bundled HDF5 library under the HDF5 license (BSD 3-Clause style), and parts from PyTables and Python, in its license files |
| hdf5plugin | MIT (ESRF). The apps ship six of its HDF5 compression filters: Blosc, Blosc2, bitshuffle, bzip2, LZ4 and Zstandard. The code compiled into them, as hdf5plugin's `setup.py` builds them, and its licenses: the filters hdf5-blosc, HDF5-Blosc2 and bitshuffle (MIT; the first two with h5py and Blosc notices); PyTables' bzip2 filter (BSD 3-Clause; hdf5plugin's documentation also names PyTables' license for the Blosc2 filter); The HDF Group's hdf5_plugins (BSD 3-Clause style) with its LZ4 filter, originally by Dectris (BSD 2-Clause), and its Zstandard filter (Apache 2.0); c-blosc and c-blosc2 (BSD 3-Clause, with FastLZ and bitshuffle code under MIT, and on Windows their threads code by Andrzej K. Haczewski under MIT); xxHash in c-blosc2 (BSD 2-Clause); LZ4 (BSD 2-Clause); Zstandard, Snappy (with its C bindings by Martin Gieseking) and ZFP (BSD 3-Clause); libdivsufsort-lite in Zstandard's dictionary builder (MIT); zlib (Zlib); bzip2 (bzip2 license); and the HDF5 headers (HDF5 license, BSD 3-Clause style). Their license files from hdf5plugin's `lib/` folder at its tag (of a source file only its license comment) are in `LICENSES/hdf5plugin-<version>/filters/` (from 0.9.1; `BUNDLED.txt` lists which filter contains what) |

A build also bundles optional packages that are installed in its environment and that a bundled package can
import (in the 0.9.0 build: fsspec, PyYAML, typing_extensions, setuptools and wheel); `BUNDLED.txt` of each app
lists them with their licenses (BSD, MIT and PSF licenses). dask, pydantic, ome-types and xsdata, which nd2 can
use, are left out of the apps.

The full texts with the copyright notices are in `LICENSES/<package>-<version>/` in each app.

## 3Dscript

The 3D view of the MSR Viewer (`msr_volume.py`, `msr_volume_view.py` and `msr_volume_panel.py`) is a Python
port of the interactive volume renderer of the Fiji plugin **3Dscript** by Benjamin Schmid,
<https://github.com/bene51/3Dscript>, adapted. Portions of it (rendering algorithms, transfer functions,
opacity correction, shader structure, scale bar positions and mouse interaction) are derived from 3Dscript.

The 3D animations (`msr_animation.py`) are a Python port of 3Dscript's animation language: its preprocessor,
interpreter, lexer, keywords, transitions, animator and transform composition, its autocompletion and the
recording of the view, contrast and cropping; the examples are taken from 3Dscript's documentation. The
editor window (`msr_animation_ui.py`) follows 3Dscript's editor in its behaviour.

Both are used under the license below.

If you use the 3D view in your work, please also cite 3Dscript:

> Schmid B, Tripal P, Fraaß T, Kersten C, Ruder B, Grüneboom A, Huisken J, Palmisano R. 3Dscript: animating
> 3D/4D microscopy data using a natural-language-based syntax. *Nat Methods* 16, 278–280 (2019).
> <https://doi.org/10.1038/s41592-019-0359-1>

```
BSD 2-Clause License

Copyright (c) 2016, Benjamin Schmid
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
