# -*- mode: python ; coding: utf-8 -*-
#
# macOS (Apple Silicon) PyInstaller spec for the MSR Viewer, used by build_macos.sh.
#
# Produces a native arm64 "MSR Viewer.app"; build_macos.sh packs it into a .dmg.
# Same contents as msr_viewer.spec (Windows), plus the .app bundle: .icns icon,
# version and file types in Info.plist, and ffmpeg collected as a binary so it
# stays executable and is signed (ad hoc) with the rest of the app.

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

project_root = Path(SPECPATH).resolve()

# bundle version = __version__ in msr_viewer.py (as in the About box)
_m = re.search(r'^__version__ = "([^"]+)"', (project_root / "msr_viewer.py").read_text(encoding="utf-8"), re.M)
app_version = _m.group(1) if _m else "0.0.0"

# app icon, made by build_macos.sh from msr_viewer.png (or msr_viewer.ico)
_icns = project_root / "msr_viewer.icns"
icon_arg = str(_icns) if _icns.exists() else None

datas = []
datas += collect_data_files("pyqtgraph")
# window icon, loaded next to msr_viewer.py
datas += [(str(project_root / "msr_viewer.ico"), ".")]
# licenses and sources of the app and the software it bundles (3Dscript, PyQt5 / Qt, ffmpeg, ...);
# Help > Licenses and third-party notices shows it (msr_viewer._resource finds it next to the modules)
datas += [(str(project_root / "THIRD_PARTY_NOTICES.md"), ".")]

# ffmpeg for the video export; imageio_ffmpeg looks for it in its own package folder
binaries = [(src, dest) for src, dest in collect_data_files("imageio_ffmpeg", subdir="binaries")
            if Path(src).name.startswith("ffmpeg")]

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
    binaries=binaries,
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
    argv_emulation=False,       # files from the Finder / Dock reach Qt as QFileOpenEvent
    target_arch="arm64",        # native Apple Silicon build
    codesign_identity=None,     # "Developer ID Application: ..." to sign; otherwise signed ad hoc
    entitlements_file=None,
    icon=icon_arg,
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

app = BUNDLE(
    coll,
    name="MSR Viewer.app",
    icon=icon_arg,
    bundle_identifier="io.github.manuel-kunisch.msrviewer",
    info_plist={
        "CFBundleName": "MSR Viewer",
        "CFBundleDisplayName": "MSR Viewer",
        "CFBundleShortVersionString": app_version,
        "CFBundleVersion": app_version,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "11.0",  # first macOS for Apple Silicon
        # Open With / drop onto the Dock icon: .msr (own type) and TIFF (as an alternative viewer)
        "CFBundleDocumentTypes": [
            {"CFBundleTypeName": "ImSpector measurement", "CFBundleTypeRole": "Viewer",
             "LSHandlerRank": "Default", "CFBundleTypeExtensions": ["msr"]},
            {"CFBundleTypeName": "TIFF image", "CFBundleTypeRole": "Viewer",
             "LSHandlerRank": "Alternate", "LSItemContentTypes": ["public.tiff"]},
            # other microscopy formats (msr_formats/, Zeiss LSM and MetaMorph STK through msr_tiff)
            {"CFBundleTypeName": "Microscopy image", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
             "CFBundleTypeExtensions": ["czi", "lsm", "stk", "lif", "lof", "xlef", "xlif", "nd2", "oib", "oif",
                                        "oir", "obf", "ims", "dv", "r3d", "ics", "sdt"]},
        ],
    },
)
