# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the MSR Viewer (one-folder build), used by build_windows.ps1.

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


project_root = Path(SPECPATH).resolve()

datas = []
datas += collect_data_files("pyqtgraph")
# ffmpeg for the video export; imageio_ffmpeg looks for it in its own package folder
datas += collect_data_files("imageio_ffmpeg", subdir="binaries")
# window / taskbar icon, loaded next to msr_viewer.py (the exe icon is set in EXE below)
datas += [(str(project_root / "msr_viewer.ico"), ".")]
# licenses and sources of the app and the software it bundles (3Dscript, PyQt5 / Qt, ffmpeg, ...);
# Help > Licenses and third-party notices shows it (msr_viewer._resource finds it next to the modules)
datas += [(str(project_root / "THIRD_PARTY_NOTICES.md"), ".")]

excludes = [
    "tkinter",
    "PySide2",
    "PySide6",
    "PyQt6",
    "IPython",
    "pytest",
    # Pillow's AVIF codec (libavif, libaom, dav1d): nothing in the viewer reads or writes AVIF, and
    # PIL.AvifImagePlugin works without it
    "PIL._avif",
    # nd2 depends on these for its dask / xarray / OME exports, which msr_formats does not use (it reads
    # frames with read_frame); importing nd2 itself does not import them
    "dask",
    "distributed",
    "resource_backed_dask_array",
    "ome_types",
    "pydantic",
    "pydantic_core",
    "pydantic_extra_types",
    "xsdata",
]

a = Analysis(
    ["msr_viewer.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # imported on demand from the Tools menu
        "msr_psf",
        "msr_linescan",
        # the 3D view, imported when it is first switched on
        "msr_volume",
        "msr_volume_view",
        "msr_volume_panel",
        # the animation window (View > 3D animation)
        "msr_animation",
        "msr_animation_ui",
        # the format adapters (msr_formats/), imported when a file of their format is first opened
        *collect_submodules("msr_formats"),
        # imagecodecs loads each codec's extension module on first use (LZW / JPEG TIFF, CZI JPEG XR and zstd)
        *collect_submodules("imagecodecs"),
        # GL function tables that QOpenGLContext.versionFunctions() imports at run time
        "PyQt5._QOpenGLFunctions_2_0",
        "PyQt5._QOpenGLFunctions_2_1",
        "PyQt5._QOpenGLFunctions_4_1_Core",
    ],
    hookspath=[],
    # the line scan plot export draws with Agg and saves PNG / PDF / SVG; no interactive backend
    hooksconfig={"matplotlib": {"backends": ["Agg", "PDF", "SVG"]}},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# the Universal C Runtime (ucrtbase.dll, api-ms-win-*.dll) is part of Windows 10 and 11, which always use their
# own copy; PyInstaller would otherwise take it from whichever program on PATH has one
a.binaries = [b for b in a.binaries if not re.fullmatch(r"(ucrtbase|api-ms-win-.*)\.dll", Path(b[0]).name, re.I)]

# hdf5plugin (Imaris files compressed with LZ4): only the HDF5 filters microscopy files use (LZ4, zstd, Blosc,
# Blosc2, bitshuffle, bzip2: BSD / MIT style, the Zstandard filter Apache 2.0); the lossy scientific compressors
# it also ships (SZ, SZ3, ZFP, SPERR, FCIDECOMP, HTJ2K) are left out, hdf5plugin then just does not register them
_unused_h5_filters = re.compile(r"libh5(fcidecomp|sperr|sz3?|zfp|htj2k)\.", re.I)
a.datas = [d for d in a.datas if not _unused_h5_filters.match(Path(d[0]).name)]
a.binaries = [b for b in a.binaries if not _unused_h5_filters.match(Path(b[0]).name)]

# license texts of the app, of Python and of the bundled packages: LICENSE.txt and LICENSES/ (GPL / LGPL v3,
# BUNDLED.txt with versions, each package's own license files); see build_licenses.py
sys.path.insert(0, str(project_root))
from build_licenses import license_datas  # noqa: E402

a.datas += license_datas(a, project_root, workpath)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MSR_Viewer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / "msr_viewer.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MSR_Viewer",
)
