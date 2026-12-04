# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Shared set-up of the GL tests: a QGuiApplication with the app's surface format, no window on screen and no
settings written (QSettings("MSRViewer", "MSRViewer") opens an ini file in a temp folder)."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402

_TMP = tempfile.mkdtemp(prefix="msr_viewer_tests_")
import atexit  # noqa: E402
import shutil  # noqa: E402
atexit.register(shutil.rmtree, _TMP, True)


class TempSettings(QtCore.QSettings):
    """The two-string constructor opens an ini file in a temp folder, never the user's preferences."""

    def __init__(self, *args):
        if len(args) == 2 and all(isinstance(a, str) for a in args):
            super().__init__(os.path.join(_TMP, f"{args[0]}_{args[1]}.ini"), QtCore.QSettings.IniFormat)
        else:
            super().__init__(*args)


QtCore.QSettings = TempSettings
_APP = None


class _NoShow(QtCore.QObject):
    """Every top-level window gets WA_DontShowOnScreen before it is shown: no test window on the screen."""

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QWidget) and obj.isWindow():
            obj.setAttribute(Qt.WA_DontShowOnScreen, True)
        return False


def app():
    """The QApplication (created once, with the 4.1 core profile on macOS as msr_viewer._init_opengl)."""
    global _APP
    if _APP is None:
        _APP = QtWidgets.QApplication.instance()
    if _APP is None:
        if sys.platform == "darwin" or os.environ.get("MSR_TEST_CORE"):
            fmt = QtGui.QSurfaceFormat()
            fmt.setVersion(4, 1)
            fmt.setProfile(QtGui.QSurfaceFormat.CoreProfile)
            QtGui.QSurfaceFormat.setDefaultFormat(fmt)
        _APP = QtWidgets.QApplication([sys.argv[0]])
        _APP._msr_no_show = _NoShow()
        _APP.installEventFilter(_APP._msr_no_show)
    return _APP


def image_array(img: QtGui.QImage) -> "np.ndarray":
    """(h, w, 3) uint8 of a QImage."""
    import numpy as np
    img = img.convertToFormat(QtGui.QImage.Format_RGB32)
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    a = np.frombuffer(ptr, np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width()]
    return a[..., 2::-1].copy()   # BGRA -> RGB


def graphics_bytes() -> int | None:
    """macOS: this process's IOAccelerator (graphics) memory from `footprint` (textures); None elsewhere."""
    if sys.platform != "darwin":
        return None
    import re
    import subprocess
    t = subprocess.run(["footprint", "-f", "bytes", str(os.getpid())], capture_output=True, text=True).stdout
    m = re.search(r"\s*(\d+) B.*IOAccelerator \(graphics\)", t)
    return int(m.group(1)) if m else 0
