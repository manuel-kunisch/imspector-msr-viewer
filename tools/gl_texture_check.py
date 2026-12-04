# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""How large a 3D texture can OpenGL hold on this computer?  A developer check for the 3D view's memory limit.

One R16_UNorm 3D texture of W x H x D, filled with RANDOM uint16 data, is uploaded the app's way
(QOpenGLTexture.setData with sip.voidptr), then a fragment shader computes per-column checksums over chunks of
32 planes (texelFetch sum, texture() sum at voxel centres, plane-weighted sum), compared with numpy.  With
random data any wrap or alias of addresses beyond 2 or 4 GiB changes the sums.  No window is shown
(QOffscreenSurface); macOS gets the app's 4.1 core profile.  Needs about twice the texture size in free RAM.

usage: python tools/gl_texture_check.py W H D [--corrupt] [--core] [--low-ram]   (Windows / macOS / Linux)
       e.g. 2048 2048 640 = 5 GiB, 2048 2048 320 = 2.5 GiB
--corrupt: change one voxel past 4 GiB in the host copy after the upload (the last voxel of a smaller
texture), so exactly one column of one chunk must mismatch (proves the check can fail).
--core: a 4.1 core context also on Windows / Linux (needed with Mesa, whose default context lacks GLSL 3.30).
--low-ram: no full host copy: each plane's data comes from its own seed, uploaded and checked again in slabs
of 32 planes, so only the texture and one slab take RAM (a Mac's texture is in the RAM itself).
One texture per run: for several at once, start several runs side by side.
Prints one line "RESULT {json}": GL limits, upload time, GL errors and the number of wrong columns (0 = every
voxel read back correctly).  On NVIDIA, nvidia-smi gives the graphics memory used before and after.
"""
import ctypes
import json
import subprocess
import sys
import time

import numpy as np
from PyQt5 import QtGui, sip

if sys.platform == "win32":
    gl32 = ctypes.WinDLL("opengl32")
elif sys.platform == "darwin":
    gl32 = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
else:
    gl32 = ctypes.CDLL("libGL.so.1")
gl32.glFinish.restype = None
gl32.glGetError.restype = ctypes.c_uint
gl32.glReadPixels.argtypes = [ctypes.c_int] * 4 + [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
gl32.glPixelStorei.argtypes = [ctypes.c_uint, ctypes.c_int]
gl32.glViewport.argtypes = [ctypes.c_int] * 4
gl32.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
gl32.glGetIntegerv.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
gl32.glGetString.restype = ctypes.c_char_p
CH = 32

VERT = """#version 330 core
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0, 0.0, 1.0); }"""
FRAG = """#version 330 core
out vec4 o;
uniform sampler3D u_vol;
uniform vec3 u_size;
uniform int u_z0, u_z1;
void main() {
    ivec2 xy = ivec2(gl_FragCoord.xy);
    float s = 0.0, t = 0.0, w = 0.0;
    for (int z = u_z0; z < u_z1; ++z) {
        float a = floor(texelFetch(u_vol, ivec3(xy, z), 0).r * 65535.0 + 0.5);
        float b = floor(texture(u_vol, (vec3(xy, z) + 0.5) / u_size).r * 65535.0 + 0.5);
        s += a; t += b; w += a * float(z % 7 + 1);
    }
    o = vec4(s, t, w, 1.0);
}"""


def smi():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20)
        return int(r.stdout.strip())
    except Exception:
        return None


def errs():
    out = []
    for _ in range(8):
        e = gl32.glGetError()
        if not e:
            break
        out.append(hex(e))
    return out


def main():
    w, h, d = (int(a) for a in sys.argv[1:4])
    corrupt = "--corrupt" in sys.argv
    low = "--low-ram" in sys.argv
    res = {"dims": [w, h, d], "GiB": round(w * h * d * 2 / 2**30, 3), "smi_start": smi(), "low_ram": low}
    app = QtGui.QGuiApplication(sys.argv[:1])
    fmt = QtGui.QSurfaceFormat.defaultFormat()
    if sys.platform == "darwin" or "--core" in sys.argv:   # as the app on macOS (msr_viewer.py _init_opengl)
        fmt = QtGui.QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QtGui.QSurfaceFormat.CoreProfile)
    surf = QtGui.QOffscreenSurface()
    surf.setFormat(fmt)
    surf.create()
    ctx = QtGui.QOpenGLContext()
    ctx.setFormat(fmt)
    assert ctx.create() and ctx.makeCurrent(surf), "no GL context"
    mx = ctypes.c_int(-1)
    gl32.glGetIntegerv(0x8073, ctypes.byref(mx))
    res["max_3d"] = mx.value
    res["ctx"] = f"{ctx.format().majorVersion()}.{ctx.format().minorVersion()} profile {int(ctx.format().profile())}"
    if max(w, h, d) > mx.value:
        print("RESULT", json.dumps({**res, "fatal": "a side exceeds GL_MAX_3D_TEXTURE_SIZE"}), flush=True)
        return
    res["renderer"] = gl32.glGetString(0x1F01).decode() + " | " + gl32.glGetString(0x1F02).decode()
    def plane(z):   # --low-ram: each plane from its own seed, so a check can make it again
        return np.random.default_rng([12345, z]).integers(0, 65536, size=(h, w), dtype=np.uint16)

    arr = None
    if not low:
        t0 = time.perf_counter()
        arr = np.empty((d, h, w), np.uint16)
        rng = np.random.default_rng(12345)
        for z in range(d):
            arr[z] = rng.integers(0, 65536, size=(h, w), dtype=np.uint16)
        res["fill_s"] = round(time.perf_counter() - t0, 1)
    tex = QtGui.QOpenGLTexture(QtGui.QOpenGLTexture.Target3D)
    tex.setFormat(QtGui.QOpenGLTexture.R16_UNorm)
    tex.setSize(w, h, d)
    tex.setMipLevels(1)
    tex.allocateStorage(QtGui.QOpenGLTexture.Red, QtGui.QOpenGLTexture.UInt16)
    gl32.glPixelStorei(0x0CF5, 1)
    t0 = time.perf_counter()
    if low:   # slabs of CH planes (sub-image uploads); the time to make the data is left out
        fill = 0.0
        for z0 in range(0, d, CH):
            z1 = min(d, z0 + CH)
            t1 = time.perf_counter()
            slab = np.stack([plane(z) for z in range(z0, z1)])
            fill += time.perf_counter() - t1
            tex.setData(0, 0, z0, w, h, z1 - z0, QtGui.QOpenGLTexture.Red, QtGui.QOpenGLTexture.UInt16,
                        sip.voidptr(slab.ctypes.data, slab.nbytes))
        del slab
        gl32.glFinish()
        res["fill_s"] = round(fill, 1)
        res["upload_s"] = round(time.perf_counter() - t0 - fill, 3)
    else:
        tex.setData(QtGui.QOpenGLTexture.Red, QtGui.QOpenGLTexture.UInt16, sip.voidptr(arr.ctypes.data, arr.nbytes))
        gl32.glFinish()
        res["upload_s"] = round(time.perf_counter() - t0, 3)
    tex.setMinMagFilters(QtGui.QOpenGLTexture.Linear, QtGui.QOpenGLTexture.Linear)
    tex.setWrapMode(QtGui.QOpenGLTexture.ClampToEdge)
    res["err_upload"] = errs()
    res["allocated"] = bool(tex.isStorageAllocated())
    res["smi_after_upload"] = smi()
    bad_voxel = None
    if corrupt:   # host copy differs from the GPU copy at one voxel past 4 GiB (or the last voxel)
        k = min(w * h * d - 1, (4 << 30) // 2 + 12345)
        if low:
            bad_voxel = divmod(k, w * h)   # (plane, index in the plane), changed as the check makes the plane
        else:
            arr.reshape(-1)[k] ^= 0x5A5A
        res["corrupted_voxel_index"] = k
    prog = QtGui.QOpenGLShaderProgram()
    assert prog.addShaderFromSourceCode(QtGui.QOpenGLShader.Vertex, VERT)
    assert prog.addShaderFromSourceCode(QtGui.QOpenGLShader.Fragment, FRAG)
    assert prog.link(), prog.log()
    fbo = QtGui.QOpenGLFramebufferObject(w, h, QtGui.QOpenGLFramebufferObject.NoAttachment, 0x0DE1, 0x8814)
    vao = QtGui.QOpenGLVertexArrayObject()
    vao.create()
    fbo.bind(); prog.bind(); vao.bind(); tex.bind(0)
    prog.setUniformValue("u_vol", 0)
    prog.setUniformValue("u_size", float(w), float(h), float(d))
    gl32.glViewport(0, 0, w, h)
    gl32.glPixelStorei(0x0D05, 1)
    out = np.zeros((h, w, 4), np.float32)
    wts = (np.arange(d) % 7 + 1).astype(np.float64)
    bad_chunks, bad_cols = [], 0
    t0 = time.perf_counter()
    for z0 in range(0, d, CH):
        z1 = min(d, z0 + CH)
        prog.setUniformValue("u_z0", int(z0))
        prog.setUniformValue("u_z1", int(z1))
        gl32.glDrawArrays(0x0004, 0, 3)
        gl32.glReadPixels(0, 0, w, h, 0x1908, 0x1406, out.ctypes.data)
        if low:   # plane by plane: no float64 copy of the chunk
            s = np.zeros((h, w), np.int64)
            ws = np.zeros((h, w), np.float64)
            for z in range(z0, z1):
                p = plane(z)
                if bad_voxel is not None and bad_voxel[0] == z:
                    p.reshape(-1)[bad_voxel[1]] ^= 0x5A5A
                s += p
                ws += wts[z] * p
        else:
            blk = arr[z0:z1]
            s = blk.sum(axis=0, dtype=np.int64)
            ws = np.tensordot(wts[z0:z1], blk.astype(np.float64), axes=(0, 0))
        m = (out[..., 0] != s) | (out[..., 1] != s) | (out[..., 2] != ws)
        nb = int(m.sum())
        if nb:
            yy, xx = np.argwhere(m)[0]
            bad_chunks.append({"z0": z0, "cols": nb, "first": [int(xx), int(yy)],
                               "gpu": out[yy, xx, :3].tolist(), "cpu": [int(s[yy, xx]), float(ws[yy, xx])]})
        bad_cols += nb
    res["check_s"] = round(time.perf_counter() - t0, 1)
    res["err_check"] = errs()
    res["chunks"] = -(-d // CH)
    res["bad_columns_total"] = bad_cols
    res["bad_chunks"] = bad_chunks[:5]
    res["planes_past_4GiB"] = max(0, d - (4 << 30) // (w * h * 2))
    fbo.release(); prog.release(); vao.release(); tex.release(0)
    tex.destroy()
    gl32.glFinish()
    print("RESULT", json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
