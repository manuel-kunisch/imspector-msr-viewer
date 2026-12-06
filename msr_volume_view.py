# SPDX-License-Identifier: MIT AND BSD-2-Clause
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE). Portions derived from 3Dscript,
# Copyright (c) 2016, Benjamin Schmid (BSD 2-Clause License, see THIRD_PARTY_NOTICES.md).
"""
msr_volume_view.py -- the OpenGL widget of the 3D view: GPU ray casting, interaction and overlays.

The ray caster of msr_volume.render_cpu as a GLSL fragment shader: one full-screen
triangle, every pixel marches its own ray through one 3D texture per channel (a channel
larger than the driver's 3D texture size as bricks in one texture, msr_volume.BrickLayout).  After
the OpenCL kernel of the Fiji plugin 3Dscript (B. Schmid et al., "3Dscript: animating
3D/4D microscopy data using a natural-language-based syntax", Nature Methods
16:278-280, 2019; https://github.com/bene51/3Dscript): like 3Dscript the shader source
is generated per number of channels and rendering algorithm, with the per-channel
code unrolled.  Portions are derived from 3Dscript, Copyright (c) 2016, Benjamin
Schmid, under the BSD 2-Clause License; see THIRD_PARTY_NOTICES.md.

* GLRenderer: GL resources (programs, the 3D textures, the lookup-table texture) and
  the draw call, for whichever context is current.
* VolumeView: the QOpenGLWidget, with 3Dscript's mouse interaction, coarser passes
  while the view changes, and the overlays (bounding box, axes, scale bar, message).
* OffscreenRenderer: a GLRenderer with its own context on an offscreen surface (tests,
  exports).
* VolumeLoadThread: msr_volume.load_volume in the background (never touches GL).

Only PyQt5 and numpy are needed (no PyOpenGL): GL functions come from
QOpenGLContext.versionFunctions, textures are uploaded with QOpenGLTexture (PyQt5's
glTexImage3D with data crashes).  Desktop OpenGL 3.0 or newer is required: the shaders
are GLSL 3.30 core on OpenGL 3.3+ (macOS core profiles) and GLSL 1.30 on 3.0-3.2, which
is what Qt's software renderer (Mesa llvmpipe, MSR_VIEWER_SOFTWARE_GL=1) provides.
"""

from __future__ import annotations

import math
import os
import re
import sys
import time

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets, sip
from PyQt5.QtCore import Qt

from msr_volume import (ALGORITHMS, PROJECTIONS, DEFAULT_BUDGET, DEFAULT_MAX_DIM, LIGHT_EPS, MAX_CHANNELS, PRESETS, PREVIEW_MODES,
                        ROT_SPEED, SATURATED, SHADOW_BIAS, SHADOW_OFFSET, SHADOW_T_MIN, TF_EPS, WHEEL_STEP,
                        ZOOM_RANGE, CROP_KEEP_RTOL, BrickLayout, Camera, CropBox, CropOverlay,
                        ChannelSettings, RenderSettings, ScaleBarGeometry, Volume, atlas_blocks, axes_tripod,
                        box_edges, brick_layout,
                        channel_gradient, channel_range, crop_align, crop_face_drag, crop_from_tex, crop_move, crop_overlay, crop_tilt,
                        light_setup, load_volume, ranges_shared, ray_setup,
                        rendered_channels, scalebar_geometry, scalebar_suffix, set_gradient_cancel, shadow_casters,
                        shadow_setup, z_scale_text)
from msr_widgets import fmt_length, paint_scalebar

# GL enums (PyQt5 has no GL constants module)
GL_TRIANGLES, GL_FLOAT = 0x0004, 0x1406
GL_DEPTH_TEST, GL_BLEND, GL_SCISSOR_TEST, GL_CULL_FACE = 0x0B71, 0x0BE2, 0x0C11, 0x0B44
GL_STENCIL_TEST, GL_DITHER, GL_FRAMEBUFFER_SRGB = 0x0B90, 0x0BD0, 0x8DB9
GL_TEXTURE_2D, GL_TEXTURE0 = 0x0DE1, 0x84C0
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_LINEAR = 0x2801, 0x2800, 0x2601
GL_RENDERER, GL_VERSION = 0x1F01, 0x1F02
GL_MAX_3D_TEXTURE_SIZE = 0x8073
GL_RGBA8 = 0x8058
GL_OUT_OF_MEMORY = 0x0505
GL_UNPACK_ALIGNMENT = 0x0CF5
GL_TEXTURE_3D, GL_MAX_TEXTURE_IMAGE_UNITS, GL_MAX_TEXTURE_SIZE = 0x806F, 0x8872, 0x0D33
GL_VIEWPORT, GL_FRAMEBUFFER, GL_FRAMEBUFFER_BINDING = 0x0BA2, 0x8D40, 0x8CA6
# free graphics memory, in KiB: NVIDIA (GL_NVX_gpu_memory_info) and AMD (GL_ATI_meminfo, 4 values)
GL_GPU_MEMORY_DEDICATED_NVX, GL_GPU_MEMORY_AVAILABLE_NVX = 0x9047, 0x9049
GL_TEXTURE_FREE_MEMORY_ATI = 0x87FC
AMD_SHARED_BELOW = 2 * 2 ** 30   # less free memory than this from GL_ATI_meminfo: an APU's carve-out, not a card
# renderers that keep textures in the system RAM (unified or shared memory, software OpenGL)
SHARED_MEMORY_RENDERERS = ("apple", "intel", "llvmpipe", "softpipe", "software", "gdi generic", "swiftshader",
                           "microsoft basic render")


SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "software", "gdi generic", "swiftshader", "microsoft basic render")


def shared_memory_renderer(renderer: str) -> bool:
    """True for a GL_RENDERER that uses the system RAM as graphics memory.  Intel Arc cards (A770, B580: a model
    number) have their own; the integrated "Arc(TM) Graphics" of newer Intel processors does not."""
    r = (renderer or "").lower()
    if "intel" in r and re.search(r"\barc(\(tm\))?\s+(pro\s+)?[ab]\d", r):   # also Arc Pro A60, B60
        return False
    return any(k in r for k in SHARED_MEMORY_RENDERERS)


def software_renderer(renderer: str) -> bool:
    """True for a GL_RENDERER that draws on the processor (Mesa llvmpipe, Windows' GDI Generic, ...)."""
    r = (renderer or "").lower()
    return any(k in r for k in SOFTWARE_RENDERERS)


def _glget_ints(gl, pname: int, n: int) -> list[int] | None:
    """*n* integers of glGetIntegerv(*pname*) in the current context, or None.

    PyQt5's wrapper knows the size of the standard queries only, so a query of several values goes through
    the system's OpenGL library with a buffer of the right size."""
    if n == 1:
        try:
            v = gl.glGetIntegerv(pname)
            return [int(v[0] if isinstance(v, (tuple, list)) else v)]
        except Exception:
            return None
    try:
        import ctypes
        import ctypes.util
        if sys.platform == "win32":
            lib = ctypes.windll.opengl32
        elif sys.platform == "darwin":
            lib = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        else:
            lib = ctypes.CDLL(ctypes.util.find_library("GL") or "libGL.so.1")
        buf = (ctypes.c_int * n)()
        lib.glGetIntegerv(ctypes.c_uint(pname), buf)
        return [int(x) for x in buf]
    except Exception:
        return None
SHADOW_LIVE_MS = 30.0      # while the view moves, a shadow pass slower than this is not repeated per frame

STRIP_ROWS = 256           # rows per draw call of full-quality passes (keeps each call short: GPU watchdog)
INTERACTIVE_STEP = 2.5     # step_scale of the passes while the view changes
SLOW_FRAME_MS = 40.0       # full-quality frame time above which interactive passes use half resolution
FAST_FRAME_MS = 12.0       # ... below which interactive passes are rendered at full quality anyway
SETTLE_MS = 200            # full-quality pass this long after the last change
AXIS_COLORS = {"x": (235, 85, 85), "y": (95, 205, 95), "z": (95, 145, 255)}
CROP_COLOR = (255, 205, 50)  # the crop box over the view
CROP_HANDLE_R = 6.0        # radius of a crop box handle (logical pixels) ...
CROP_HANDLE_HIT = 11.0     # ... and how near the mouse must be to take it
CROP_DRAG_START = 3.0      # a tilt or move of the crop box starts after this many pixels (no tilt by a click)
CROP_UNDO = 100            # crop box changes that undo_crop can take back
NO_VOLUME_BG = (24 / 255, 24 / 255, 26 / 255)
NO_CONTEXT = "The 3D view could not create an OpenGL context. It needs OpenGL 3.3 (3.0 at least)."


def _pip_qt() -> bool:
    """True if Qt comes with PyQt5 itself (pip wheel, or the packaged app built from one)."""
    if getattr(sys, "frozen", False):
        return True
    try:
        import PyQt5
        qt_bin = os.path.normcase(os.path.abspath(QtCore.QLibraryInfo.location(QtCore.QLibraryInfo.BinariesPath)))
        return qt_bin.startswith(os.path.normcase(os.path.dirname(os.path.abspath(PyQt5.__file__))) + os.sep)
    except Exception:
        return False


def gl_advice() -> str:
    """What to do about a missing or too old OpenGL, for the error messages.

    Qt's software renderer (AA_UseSoftwareOpenGL, MSR_VIEWER_SOFTWARE_GL=1) exists only in
    Windows builds of Qt that ship opengl32sw.dll and honour the attribute: the packaged
    Windows app and PyQt5 from pip, not conda-forge's Qt, and not macOS.
    """
    if sys.platform != "win32":
        return "Update the graphics driver (or the operating system)."
    if os.environ.get("MSR_VIEWER_SOFTWARE_GL", "").strip() not in ("", "0"):
        if _pip_qt():
            return "Qt's software renderer (MSR_VIEWER_SOFTWARE_GL) did not work either. Update the graphics driver."
        return ("Update the graphics driver. MSR_VIEWER_SOFTWARE_GL has no effect with this Qt build (e.g. "
                "conda-forge's); Qt's software renderer is part of the packaged Windows app and of PyQt5 from pip.")
    if _pip_qt():
        return ("Update the graphics driver, or start the viewer with the environment variable "
                "MSR_VIEWER_SOFTWARE_GL=1 to use Qt's software renderer (much slower).")
    return ("Update the graphics driver, or use the packaged Windows app or PyQt5 from pip, where the environment "
            "variable MSR_VIEWER_SOFTWARE_GL=1 selects Qt's software renderer (much slower; conda-forge's Qt "
            "has none).")


class _NoContext(RuntimeError):
    """No OpenGL context could be created."""


# -----------------------------------------------------------------------------
# shaders
# -----------------------------------------------------------------------------

# "{version}" in the sources: GLSL_330 on OpenGL 3.3+, GLSL_130 on 3.0-3.2 (GLRenderer.initialize)
GLSL_330, GLSL_130 = "#version 330 core", "#version 130"
# one triangle that covers the viewport (a vertex buffer, not gl_VertexID: Mesa's compatibility
# profile draws nothing without an enabled attribute array)
_TRIANGLE = np.array([-1.0, -1.0, 3.0, -1.0, -1.0, 3.0], np.float32)

_VERTEX = """{version}
in vec2 a_pos;
void main() {
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

_COPY = """{version}
uniform sampler2D u_tex;
uniform vec2 u_viewport;
out vec4 fragColor;
void main() {
    fragColor = vec4(texture(u_tex, gl_FragCoord.xy / u_viewport).rgb, 1.0);
}
"""

_FRAG_HEAD = """{version}
// ray caster of msr_volume (after 3Dscript's OpenCL kernel): {n} channel(s), {algorithm}
out vec4 fragColor;
uniform mat4 u_M;          // (px, py, s, 1) -> texture coordinates (msr_volume.ray_setup)
uniform vec2 u_size;       // output size in pixels
uniform vec2 u_origin;     // output pixel of the viewport origin (strips and tiles)
uniform float u_step;      // sample distance in s units
uniform float u_alphacorr; // opacity correction exponent
uniform int u_maxsteps;
uniform vec3 u_bg;
uniform float u_dalpha;    // 1: 3Dscript's A*C + (1-A)*bg, 0: C + (1-A)*bg
uniform sampler2D u_lut;   // 256 x {maxch} RGBA, one row per rendered channel
"""

_FRAG_FUNCS = """
vec3 lut(float r, float row) {
    return textureLod(u_lut, vec2((r * 255.0 + 0.5) / 256.0, (row + 0.5) / {maxch}.0), 0.0).rgb;
}

bool slab(vec3 u0, vec3 du, vec3 lo, vec3 hi, out float s0, out float s1) {
    s0 = -1e30;
    s1 = 1e30;
    for (int i = 0; i < 3; ++i) {
        if (abs(du[i]) < 1e-12) {
            if (u0[i] < lo[i] || u0[i] > hi[i]) return false;
        } else {
            float t1 = (lo[i] - u0[i]) / du[i];
            float t2 = (hi[i] - u0[i]) / du[i];
            s0 = max(s0, min(t1, t2));
            s1 = min(s1, max(t1, t2));
        }
    }
    return s1 > s0;
}
"""
_FAR = 1e30   # "no clipping" for the near / far uniforms
_BRICK_UNIFORMS = ("size", "stride", "istride", "last", "mul", "grid", "slot", "iatlas")


def _brick_source(prefix: str, name: str) -> str:
    """GLSL of vec3 *name*(vec3 p): texture coordinates of a bricked channel -> those of its texture, the atlas
    (msr_volume.BrickLayout; atlas_coords is the same in numpy).  The layout is in the uniforms *prefix*size
    etc. (_brick_uniforms).  Linear filtering in the atlas reads what it would read in the channel: x is clamped
    to the voxel centres (clamp to edge), and a brick holds the voxel it shares with the next, so it serves
    every x below it.  The brick and slot numbers are small integers, exact in float."""
    u = prefix
    return f"""uniform vec3 {u}size;                // voxels of the channel (x, y, z)
uniform vec3 {u}stride, {u}istride;  // voxels from one brick to the next, and 1 / that
uniform vec3 {u}last, {u}mul;        // bricks per axis - 1; (1, bricks in x, bricks in x * y)
uniform vec4 {u}grid;                // slots per atlas row, per atlas layer, 1 / both
uniform vec3 {u}slot, {u}iatlas;     // voxels of a slot; 1 / voxels of the atlas
vec3 {name}(vec3 p) {{
    vec3 x = clamp(p * {u}size - 0.5, vec3(0.0), {u}size - 1.0);
    vec3 b = min(floor(x * {u}istride), {u}last);
    float k = dot(b, {u}mul);
    float layer = floor((k + 0.5) * {u}grid.w);
    float r = k - layer * {u}grid.y;
    float row = floor((r + 0.5) * {u}grid.z);
    return (vec3(r - row * {u}grid.x, row, layer) * {u}slot - b * {u}stride + x + 0.5) * {u}iatlas;
}}"""


def fragment_source(n: int, algorithm: str, version: str = GLSL_330, ranged: bool = False,
                    lit: tuple[bool, ...] = (), shadow: bool = False, cropped: bool = False,
                    bricks: tuple[bool, bool] = (False, False)) -> str:
    """GLSL of the ray caster for *n* rendered channels and *algorithm* (per-channel code unrolled).

    *ranged*: the channels have boxes or near / far ranges of their own (msr_volume.channel_range),
    tested per sample; otherwise every channel uses the range of channel 0.  *lit*: per channel,
    3Dscript's lighting (msr_volume.render_cpu: normals N from a half-resolution gradient texture,
    after the loop ko * colour + (kd max(0, L.N) + ks max(0, H.N)^shininess) * tint); *shadow*: the
    light terms times the ray's opacity-weighted mean of the shadow texture (msr_volume.light_volume).
    Not for the projections (PROJECTIONS).  *cropped*: every ray is trimmed to the crop box (u_crop maps
    texture coordinates to the box, [-1, 1]^3: msr_volume.crop_from_tex).  *bricks*: (the volume textures,
    the gradient textures) are atlases of bricks (msr_volume.BrickLayout): every sample reads them at
    vbrick(p) (gbrick for the gradients), one address for all channels, which share their shape.  Without
    lighting, crop box and bricks the source is that of v0.7.1.
    """
    mip, combined = algorithm in PROJECTIONS, algorithm == "combined"
    minip, mean = algorithm == "minip", algorithm == "mean"
    lit = tuple(bool(x) for x in lit)[:n] if not mip else ()
    lit = lit + (False,) * (n - len(lit)) if any(lit) else tuple(False for _ in range(n))
    shadow = bool(shadow and any(lit))
    bricked, gbricked = bool(bricks[0] and n), bool(bricks[1] and any(lit))
    vp = "pa" if bricked else "p"                                          # where the volumes are read
    gp = "gbrick(p * u_gtex)" if gbricked else "p * u_gtex"                # ... and the gradients
    ch = range(n)
    src = [_FRAG_HEAD.replace("{version}", version).replace("{n}", str(n)).replace("{algorithm}", algorithm)
           .replace("{maxch}", str(MAX_CHANNELS))]
    for c in ch:
        src.append(f"uniform sampler3D u_vol{c};\n"
                   f"uniform float u_cmin{c}, u_cscale{c}, u_cgamma{c}, u_amin{c}, u_ascale{c}, u_agamma{c}, "
                   f"u_weight{c};")
        if ranged or c == 0:
            src.append(f"uniform vec3 u_lo{c}, u_hi{c};   // the channel's box (msr_volume.channel_range)\n"
                       f"uniform vec2 u_clip{c};          // its near and far depth (s units)")
    if any(lit):
        src.append("uniform vec3 u_L, u_H;           // the light and 3Dscript's half vector, model space\n"
                   "uniform vec3 u_gscale, u_gtex;   // index -> model gradient; texture -> gradient coordinates")
        for c in ch:
            if lit[c]:
                src.append(f"uniform sampler3D u_grad{c};\n"
                           f"uniform float u_ko{c}, u_kd{c}, u_ks{c}, u_shine{c};\n"
                           f"uniform vec3 u_tint{c};")
        if shadow:
            src.append("uniform sampler3D u_shadow;      // transmittance towards the light (light_volume)\n"
                       "uniform float u_shadowk;         // shadow strength\n"
                       "uniform vec3 u_shcells, u_shoff; // shadow cells per µm; SHADOW_OFFSET / grid")
    if cropped:
        src.append("uniform mat4 u_crop;             // texture -> crop box coordinates ([-1, 1]^3)")
    if bricked:
        src.append(_brick_source("u_b", "vbrick"))
    if gbricked:
        src.append(_brick_source("u_gb", "gbrick"))
    src.append(_FRAG_FUNCS.replace("{maxch}", str(MAX_CHANNELS)))
    src.append("void main() {")
    if n == 0:
        src.append("    fragColor = vec4(u_bg, 1.0);\n}\n")
        return "\n".join(src)
    src.append("""    vec2 pix = vec2(gl_FragCoord.x + u_origin.x, u_size.y - (gl_FragCoord.y + u_origin.y));
    vec3 u0 = (u_M * vec4(pix, 0.0, 1.0)).xyz;
    vec3 du = u_M[2].xyz;""")
    if ranged:
        src.append("    float s0 = 1e30, s1 = -1e30;   // the union of the channels' ranges [r0, r1)")
        for c in ch:
            src.append(f"""    float r0{c}, r1{c};
    if (slab(u0, du, u_lo{c}, u_hi{c}, r0{c}, r1{c}) && min(r1{c}, u_clip{c}.y) > max(r0{c}, u_clip{c}.x)) {{
        r0{c} = max(r0{c}, u_clip{c}.x);
        r1{c} = min(r1{c}, u_clip{c}.y);
        s0 = min(s0, r0{c});
        s1 = max(s1, r1{c});
    }} else {{
        r0{c} = 1e30;
        r1{c} = -1e30;
    }}""")
        src.append("""    if (s1 <= s0) {
        fragColor = vec4(u_bg, 1.0);
        return;
    }""")
    else:
        src.append("""    float s0, s1;
    if (!slab(u0, du, u_lo0, u_hi0, s0, s1) || min(s1, u_clip0.y) <= max(s0, u_clip0.x)) {
        fragColor = vec4(u_bg, 1.0);
        return;
    }
    s0 = max(s0, u_clip0.x);
    s1 = min(s1, u_clip0.y);""")
    if cropped:
        src.append("""    {   // trimmed to the crop box
        float c0, c1;
        if (!slab((u_crop * vec4(u0, 1.0)).xyz, mat3(u_crop) * du, vec3(-1.0), vec3(1.0), c0, c1)
                || min(s1, c1) <= max(s0, c0)) {
            fragColor = vec4(u_bg, 1.0);
            return;
        }
        s0 = max(s0, c0);
        s1 = min(s1, c1);
    }""")
    for c in ch:
        if mean:
            src.append(f"    float vsum{c} = 0.0, nsum{c} = 0.0;")
        elif mip:
            src.append(f"    float best{c} = {'2.0' if minip else '-1.0'}, vbest{c} = 0.0;")
        else:
            src.append(f"    vec3 color{c} = vec3(0.0);\n    float alpha{c} = 0.0;")
        if lit[c]:
            src.append(f"    vec3 N{c} = vec3(0.0);" + (f"\n    float shade{c} = 0.0;" if shadow else ""))
    src.append("""    for (int k = 0; k < u_maxsteps; ++k) {
        float s = s0 + (float(k) + 0.5) * u_step;
        if (s >= s1) break;
        vec3 p = u0 + s * du;""" + ("\n        vec3 pa = vbrick(p);" if bricked else ""))
    for c in ch:
        inside = f"s >= r0{c} && s < r1{c}" if ranged else ""
        if mean:
            src.append(f"""        {f'if ({inside}) ' if inside else ''}{{
            vsum{c} += textureLod(u_vol{c}, {vp}, 0.0).r;
            nsum{c} += 1.0;
        }}""")
        elif mip:   # compare the clamped ramp (t^gamma is monotonic); the first extremum wins
            src.append(f"""        {f'if ({inside}) ' if inside else ''}{{
            float v = textureLod(u_vol{c}, {vp}, 0.0).r;
            float t = clamp((v - u_cmin{c}) * u_cscale{c}, 0.0, 1.0);
            if (t {'<' if minip else '>'} best{c}) {{ best{c} = t; vbest{c} = v; }}
        }}""")
        else:
            a = " + ".join(f"alpha{o}" for o in ch) if combined else f"alpha{c}"
            light = ""
            if lit[c]:   # the normal of the sample (msr_volume.render_cpu), weighted like its colour
                light = f"""
            if (tmp > 0.0) {{
                vec3 g = (textureLod(u_grad{c}, {gp}, 0.0).xyz * 255.0 - 128.0) / 127.0 * u_gscale;
                float gn = length(g);
                vec3 n = gn > {LIGHT_EPS} ? g / gn : vec3(0.0);
                N{c} += tmp * n;""" + (f"""
                // the light reaching the sample, read SHADOW_OFFSET x a shadow cell's extent along n outwards
                vec3 off = n * (dot(abs(n), 1.0 / u_shcells) * u_shcells * u_shoff);
                shade{c} += tmp * (1.0 - u_shadowk * (1.0 - textureLod(u_shadow, p - off, 0.0).r));""" if shadow else "") + """
            }"""
            src.append(f"""        if (alpha{c} < {SATURATED}{f' && {inside}' if inside else ''}) {{
            float v = textureLod(u_vol{c}, {vp}, 0.0).r;
            float rc = pow(clamp((v - u_cmin{c}) * u_cscale{c}, 0.0, 1.0), u_cgamma{c});
            float ra = pow(clamp((v - u_amin{c}) * u_ascale{c}, 0.0, 1.0), u_agamma{c});
            ra = 1.0 - pow(1.0 - ra, u_alphacorr);
            float tmp = u_weight{c} * max(1.0 - ({a}), 0.0) * ra;
            color{c} += tmp * lut(rc, {c}.0);
            alpha{c} += tmp;{light}
        }}""")
    # with ranges, a channel past the end of its range is finished too
    past = (lambda c: f" || s >= r1{c}") if ranged else (lambda c: "")
    if mean:
        stop = ""
    elif minip:
        stop = " && ".join(f"(best{c} <= 0.0{past(c)})" for c in ch)
    elif mip:
        stop = " && ".join(f"(best{c} >= 1.0{past(c)})" for c in ch)
    elif combined:
        stop = " + ".join(f"alpha{c}" for c in ch) + f" >= {SATURATED}"
    else:
        stop = " && ".join(f"(alpha{c} >= {SATURATED}{past(c)})" for c in ch)
    src.append(f"        if ({stop}) break;\n    }}" if stop else "    }")
    if mip:
        src.append("    vec3 outc = vec3(0.0);\n    float A = 0.0;")
        for c in ch:
            if mean:
                src.append(f"""    float best{c} = -1.0, vbest{c} = 0.0;
    if (nsum{c} > 0.0) {{
        vbest{c} = vsum{c} / nsum{c};
        best{c} = clamp((vbest{c} - u_cmin{c}) * u_cscale{c}, 0.0, 1.0);
    }}""")
            src.append(f"""    if (best{c} {'<= 1.0' if minip else '>= 0.0'}) {{
        outc += u_weight{c} * lut(pow(best{c}, u_cgamma{c}), {c}.0);
        A += u_weight{c} * pow(clamp((vbest{c} - u_amin{c}) * u_ascale{c}, 0.0, 1.0), u_agamma{c});
    }}""")
        src.append("""    A = clamp(A, 0.0, 1.0);
    fragColor = vec4(clamp(outc + (1.0 - A) * u_bg, 0.0, 1.0), 1.0);
}
""")
    else:
        for c in ch:   # 3Dscript lights the accumulated colour before the channel weight
            if lit[c]:
                src.append(f"""    {{
        float dh = dot(N{c}, u_H);
        float light = u_kd{c} * max(dot(N{c}, u_L), 0.0) + u_ks{c} * (dh > 0.0 ? pow(dh, u_shine{c}) : 0.0);""" + (f"""
        light *= alpha{c} > 0.0 ? shade{c} / max(alpha{c}, 1e-30) : 1.0;""" if shadow else "") + f"""
        color{c} = u_ko{c} * color{c} + light * u_tint{c};
    }}""")
        src.append("    vec3 outc = " + " + ".join(f"u_weight{c} * color{c}" for c in ch) + ";")
        src.append("    float A = clamp(" + " + ".join(f"u_weight{c} * alpha{c}" for c in ch) + ", 0.0, 1.0);")
        src.append("""    vec3 pixc = mix(outc, A * outc, u_dalpha) + (1.0 - A) * u_bg;
    fragColor = vec4(clamp(pixc, 0.0, 1.0), 1.0);
}
""")
    return "\n".join(src)


def _uniform_names(n: int) -> list[str]:
    names = ["u_M", "u_size", "u_origin", "u_step", "u_alphacorr", "u_maxsteps", "u_bg", "u_dalpha", "u_lut",
             "u_tex", "u_viewport", "u_L", "u_H", "u_gscale", "u_gtex", "u_shadow", "u_shadowk", "u_shcells", "u_shoff",
             "u_crop"] + [f"{u}{k}" for u in ("u_b", "u_gb") for k in _BRICK_UNIFORMS]
    for c in range(n):
        names += [f"u_{k}{c}" for k in ("vol", "cmin", "cscale", "cgamma", "amin", "ascale", "agamma", "weight",
                                        "lo", "hi", "clip", "grad", "ko", "kd", "ks", "shine", "tint")]
    return names


def shadow_source(n: int, version: str = GLSL_330, cropped: bool = False, bricked: bool = False) -> str:
    """GLSL of the shadow pass (msr_volume.light_volume) for *n* casting channels.

    Draws an atlas of the shadow volume's z slices (tiles of u_grid.x x u_grid.y, u_cols per row); each
    fragment is a cell centre q and marches towards the light: samples q + (bias + n + 0.5) * u_step
    inside the volume box, each channel adds weight * its opacity ramp inside its box, T *= 1 - min(sum, 1).
    *cropped*: only samples inside the crop box (u_crop, as in fragment_source) cast shadows.  *bricked*: the
    volume textures are atlases of bricks, read at vbrick(p) (fragment_source).
    """
    src = [f"""{version}
// shadow pass of msr_volume: {n} casting channel(s)
out vec4 fragColor;
uniform vec3 u_grid;      // (Ws, Hs, Ds) cells
uniform float u_cols;     // tiles per atlas row
uniform vec3 u_step;      // texture-space step towards the light
uniform float u_zf;       // the box ends at w = z_fraction
uniform float u_acorr;    // opacity correction of a step
uniform int u_maxsteps;
uniform vec4 u_depth;     // model depth of a texture point: dot(xyz, p) + w (near / far clipping)"""]
    if cropped:
        src.append("uniform mat4 u_crop;      // texture -> crop box coordinates ([-1, 1]^3)")
    for c in range(n):
        src.append(f"uniform sampler3D u_vol{c};\n"
                   f"uniform float u_amin{c}, u_ascale{c}, u_agamma{c}, u_weight{c};\n"
                   f"uniform vec3 u_lo{c}, u_hi{c};\n"
                   f"uniform vec2 u_dclip{c};        // its near and far depth (model µm)")
    if bricked:
        src.append(_brick_source("u_b", "vbrick"))
    src.append("\nbool slab" + _FRAG_FUNCS.split("bool slab", 1)[1])     # slab() only (no lookup table here)
    src.append(f"""void main() {{
    vec2 f = floor(gl_FragCoord.xy);
    float tx = floor(f.x / u_grid.x), ty = floor(f.y / u_grid.y);
    float k = ty * u_cols + tx;
    if (k >= u_grid.z) {{
        fragColor = vec4(1.0);
        return;
    }}
    vec3 q = vec3((f.x - tx * u_grid.x + 0.5) / u_grid.x, (f.y - ty * u_grid.y + 0.5) / u_grid.y,
                  (k + 0.5) / u_grid.z);
    float T = 1.0;
    float s0, s1;
    if (slab(q, u_step, vec3(0.0), vec3(1.0, 1.0, u_zf), s0, s1)) {{
        s0 = max(s0, 0.0);
        for (int n = 0; n < u_maxsteps; ++n) {{
            float t = {SHADOW_BIAS} + float(n) + 0.5;
            if (t >= s1 || T < {SHADOW_T_MIN}) break;
            if (t < s0) continue;
            vec3 p = q + t * u_step;
            float dep = dot(u_depth.xyz, p) + u_depth.w;
            float asum = 0.0;""")
    if cropped:
        src.append("""            if (any(greaterThan(abs((u_crop * vec4(p, 1.0)).xyz), vec3(1.0)))) continue;""")
    if bricked:
        src.append("""            vec3 pa = vbrick(p);""")
    for c in range(n):
        src.append(f"""            if (all(greaterThanEqual(p, u_lo{c})) && all(lessThanEqual(p, u_hi{c}))
                    && dep >= u_dclip{c}.x && dep < u_dclip{c}.y) {{
                float v = textureLod(u_vol{c}, {'pa' if bricked else 'p'}, 0.0).r;
                float ra = pow(clamp((v - u_amin{c}) * u_ascale{c}, 0.0, 1.0), u_agamma{c});
                asum += u_weight{c} * (1.0 - pow(1.0 - ra, u_acorr));
            }}""")
    src.append("""            T *= 1.0 - min(asum, 1.0);
        }
    }
    fragColor = vec4(T, T, T, 1.0);
}
""")
    return "\n".join(src)


def _shadow_uniform_names(n: int) -> list[str]:
    names = ["u_grid", "u_cols", "u_step", "u_zf", "u_acorr", "u_maxsteps", "u_depth", "u_crop"]
    names += [f"u_b{k}" for k in _BRICK_UNIFORMS]
    for c in range(n):
        names += [f"u_{k}{c}" for k in ("vol", "amin", "ascale", "agamma", "weight", "lo", "hi", "dclip")]
    return names


def _gl_functions(ctx: QtGui.QOpenGLContext):
    """The context's GL functions: 4.1 core (core and compatibility contexts), else 2.0; None if neither."""
    for major, minor, core in ((4, 1, True), (2, 0, False)):
        profile = QtGui.QOpenGLVersionProfile()
        profile.setVersion(major, minor)
        if core:
            profile.setProfile(QtGui.QSurfaceFormat.CoreProfile)
        try:
            gl = ctx.versionFunctions(profile)
        except Exception:  # module missing from a frozen build, unsupported profile
            gl = None
        if gl is not None and gl.initializeOpenGLFunctions():
            return gl
    return None


def _gl_string(gl, name: int) -> str:
    try:
        s = gl.glGetString(name)
    except Exception:
        return ""
    return s.decode("latin-1", "replace") if isinstance(s, bytes) else str(s or "")


_TEX_FORMATS = {
    np.dtype(np.uint8): (QtGui.QOpenGLTexture.R8_UNorm, QtGui.QOpenGLTexture.UInt8),
    np.dtype(np.uint16): (QtGui.QOpenGLTexture.R16_UNorm, QtGui.QOpenGLTexture.UInt16),
    np.dtype(np.float32): (QtGui.QOpenGLTexture.R32F, QtGui.QOpenGLTexture.Float32),
}


def _set_data(gl, tex: QtGui.QOpenGLTexture, pixel_format, pixel_type, data: np.ndarray) -> None:
    """tex.setData from a C-contiguous array whose rows are tightly packed.

    The row alignment is set by hand: QOpenGLPixelTransferOptions never reach GL through
    PyQt5 5.15, and GL's default of 4 bytes would shear rows of 1- or 2-byte voxels whose
    length is not a multiple of 4 bytes and read past the end of the array.
    """
    gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    try:
        tex.setData(pixel_format, pixel_type, sip.voidptr(data.ctypes.data, data.nbytes))
    finally:
        gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 4)   # GL's default, which Qt's own uploads expect


def _set_bricks(gl, tex: QtGui.QOpenGLTexture, pixel_format, pixel_type, data: np.ndarray,
                layout: BrickLayout) -> None:
    """Upload *data* into the atlas *tex* of *layout*: msr_volume.atlas_blocks, each C-contiguous block of whole
    slot planes through the sub-region tex.setData (rows tightly packed, as _set_data)."""
    gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    try:
        for (x, y, z), block in atlas_blocks(data, layout):
            d, h, w = block.shape[:3]
            tex.setData(int(x), int(y), int(z), int(w), int(h), int(d), pixel_format, pixel_type,
                        sip.voidptr(block.ctypes.data, block.nbytes))
    finally:
        gl.glPixelStorei(GL_UNPACK_ALIGNMENT, 4)


def _error_text(exc: BaseException) -> str:
    """An exception as "Type: message" (the type alone when the message is empty, e.g. a bare MemoryError)."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _gradient_note(i: int, why: str) -> str:
    """The notice for volume channel *i*, whose lighting normals could not be computed (*why*: _error_text)."""
    return f"Lighting could not be computed for channel {i + 1}: {why}"


def _sentence(text: str) -> str:
    """*text* with closing punctuation (light_notice joins its notes into one text)."""
    text = text.strip()
    return text + "." if text and text[-1] not in ".!?…" else text


# -----------------------------------------------------------------------------
# renderer
# -----------------------------------------------------------------------------

class GLRenderer:
    """GL resources of the ray caster and its draw call; works in whichever context is current.

    Every method except the constructor needs the context of initialize() to be current.
    """

    def __init__(self):
        self.gl = None
        self.info = ""                    # renderer and GL version, after initialize()
        self.max_3d = DEFAULT_MAX_DIM     # GL_MAX_3D_TEXTURE_SIZE, after initialize()
        self._programs: dict[tuple[int, str, bool], tuple[QtGui.QOpenGLShaderProgram, dict[str, int]]] = {}
        self._failed: dict[tuple[int, str, bool], str] = {}   # programs the driver could not link: the error text
        self._copy = None
        self._vao = None
        self._vbo = None
        self._glsl = GLSL_330
        self._textures: list[QtGui.QOpenGLTexture] = []
        self._layouts: list[BrickLayout] = []   # per volume texture: one brick, or the bricks of its atlas
        self._tex_bytes: list[int] = []         # ... and its bytes on the graphics card
        self._uploaded: list[np.ndarray] = []
        self._lut = None
        self._lut_data = None
        self._flush_fbo = None            # 1 x 1 target of _flush_deletes
        self.max_units = 16               # GL_MAX_TEXTURE_IMAGE_UNITS, after initialize()
        self.max_tex2d = 4096             # GL_MAX_TEXTURE_SIZE, after initialize()
        # lighting: gradient textures per volume channel (array, texture, layout, bytes), the shadow volume
        # (prepare) and its atlas
        self._grads: dict[int, tuple[np.ndarray, QtGui.QOpenGLTexture, BrickLayout, int]] = {}
        self._shadow_progs: dict[tuple, tuple[QtGui.QOpenGLShaderProgram, dict[str, int]]] = {}
        self._shadow_tex = None
        self._shadow_fbo = None
        self._shadow_key = None           # (settings part, light part) of the shadow texture's content
        self._shadow_stale = False        # moving: the texture of a slightly older light direction is used
        self.shadow_ms = 0.0              # time of the last shadow pass
        self._shadow_cold = False         # ... which linked its program or allocated its images (not a steady time)
        self.shadow_error: str | None = None
        self._shadow_failed = None        # key of the last shadow pass that failed (not repeated)
        self._shadow_link_failed: dict[tuple, str] = {}
        self.async_gradients = False      # True: gradients come from a worker; lit channels wait unlit (VolumeView)
        self._grad_failed: dict[int, tuple[int, str]] = {}   # volume channel -> (data id, message)
        self._pending, self._units_note, self._want_shadow = False, None, False   # light_notice, last frame
        self._wanted_lit: dict[int, int] = {}   # ... channels shown and set lit: volume channel -> data id

    # -- set-up ---------------------------------------------------------------------

    def initialize(self, ctx: QtGui.QOpenGLContext) -> str | None:
        """Get the GL functions and create the shared resources; the error text if GL cannot be used."""
        fmt = ctx.format()
        version = (fmt.majorVersion(), fmt.minorVersion())
        if ctx.isOpenGLES() or version < (3, 0):
            have = f"OpenGL {'ES ' if ctx.isOpenGLES() else ''}{version[0]}.{version[1]}"
            return f"The 3D view needs OpenGL 3.0 or newer (this computer provides {have}). {gl_advice()}"
        gl = _gl_functions(ctx)
        if gl is None:
            return "The 3D view could not load the OpenGL functions of this graphics driver."
        self.gl = gl
        self._glsl = GLSL_330 if version >= (3, 3) else GLSL_130
        self.info = f"{_gl_string(gl, GL_RENDERER) or 'unknown renderer'}, OpenGL {_gl_string(gl, GL_VERSION)}"
        try:
            v = gl.glGetIntegerv(GL_MAX_3D_TEXTURE_SIZE)
            v = int(v[0] if isinstance(v, (tuple, list)) else v)
            self.max_3d = v if v > 0 else DEFAULT_MAX_DIM
        except Exception:
            self.max_3d = DEFAULT_MAX_DIM
        for attr, enum, default in (("max_units", GL_MAX_TEXTURE_IMAGE_UNITS, 16), ("max_tex2d", GL_MAX_TEXTURE_SIZE, 4096)):
            try:
                v = gl.glGetIntegerv(enum)
                v = int(v[0] if isinstance(v, (tuple, list)) else v)
                setattr(self, attr, v if v > 0 else default)
            except Exception:
                setattr(self, attr, default)
        self._vao = QtGui.QOpenGLVertexArrayObject()
        if not self._vao.create():
            self.release()
            return "The 3D view could not create an OpenGL vertex array object."
        try:
            self._copy = self._link(_COPY.replace("{version}", self._glsl), 0)
            self._vao.bind()         # the triangle's vertex buffer is part of the VAO state
            self._vbo = QtGui.QOpenGLBuffer(QtGui.QOpenGLBuffer.VertexBuffer)
            self._vbo.create()
            self._vbo.bind()
            self._vbo.allocate(sip.voidptr(_TRIANGLE.ctypes.data, _TRIANGLE.nbytes), _TRIANGLE.nbytes)
            self._copy[0].enableAttributeArray(0)
            self._copy[0].setAttributeBuffer(0, GL_FLOAT, 0, 2)
            self._vao.release()
            self._vbo.release()
            self._program(1, "independent")   # compile one ray caster now: shader errors show up at once
        except RuntimeError as exc:
            self.release()
            return str(exc)
        self._lut = QtGui.QOpenGLTexture(QtGui.QOpenGLTexture.Target2D)
        self._lut.setFormat(QtGui.QOpenGLTexture.RGBA8_UNorm)
        self._lut.setSize(256, MAX_CHANNELS)
        self._lut.setMipLevels(1)
        self._lut.allocateStorage(QtGui.QOpenGLTexture.RGBA, QtGui.QOpenGLTexture.UInt8)
        self._lut.setMinMagFilters(QtGui.QOpenGLTexture.Linear, QtGui.QOpenGLTexture.Linear)
        self._lut.setWrapMode(QtGui.QOpenGLTexture.ClampToEdge)
        self._lut_data = None
        return None

    def max_texture_size(self) -> int:
        """Largest 3D texture side of the driver (DEFAULT_MAX_DIM before initialize).  Larger channels are drawn
        as bricks in one texture of at most this size per side (msr_volume.brick_layout)."""
        return self.max_3d

    def shared_memory(self) -> bool:
        """The graphics use the system RAM (Apple Silicon, integrated graphics, software OpenGL)."""
        return shared_memory_renderer(self.info.split(", OpenGL")[0])

    def software(self) -> bool:
        """OpenGL is drawn on the processor (Qt's llvmpipe, MSR_VIEWER_SOFTWARE_GL=1)."""
        return software_renderer(self.info.split(", OpenGL")[0])

    def gpu_memory(self) -> tuple[int | None, int | None, str]:
        """(free bytes, total bytes, driver) of the graphics memory, as the driver reports it: NVIDIA
        (GL_NVX_gpu_memory_info) and AMD (GL_ATI_meminfo, free only); (None, None, "") for others."""
        ctx = QtGui.QOpenGLContext.currentContext()
        if self.gl is None or ctx is None:
            return None, None, ""
        try:
            if ctx.hasExtension(b"GL_NVX_gpu_memory_info"):
                free = _glget_ints(self.gl, GL_GPU_MEMORY_AVAILABLE_NVX, 1)
                total = _glget_ints(self.gl, GL_GPU_MEMORY_DEDICATED_NVX, 1)
                if free and free[0] > 0:
                    return free[0] * 1024, (total[0] * 1024 if total and total[0] > 0 else None), "NVIDIA"
            if ctx.hasExtension(b"GL_ATI_meminfo"):
                v = _glget_ints(self.gl, GL_TEXTURE_FREE_MEMORY_ATI, 4)
                if v and v[0] > 0:
                    return v[0] * 1024, None, "AMD"
        except Exception:
            pass
        return None, None, ""

    def gpu_bytes(self) -> int:
        """Bytes of the volume and gradient textures on the graphics card now, bricks with their shared voxels and
        the padding of their atlas (the shadow volume is ≤ 8 MiB)."""
        return sum(self._tex_bytes) + sum(g[3] for g in self._grads.values())

    def _link(self, fragment: str, n: int,
              names: list[str] | None = None) -> tuple[QtGui.QOpenGLShaderProgram, dict[str, int]]:
        prog = QtGui.QOpenGLShaderProgram()
        prog.bindAttributeLocation("a_pos", 0)
        if not (prog.addShaderFromSourceCode(QtGui.QOpenGLShader.Vertex, _VERTEX.replace("{version}", self._glsl))
                and prog.addShaderFromSourceCode(QtGui.QOpenGLShader.Fragment, fragment) and prog.link()):
            log = prog.log().strip()
            sip.delete(prog)     # GL object: delete while the context is current
            raise RuntimeError(f"The 3D view could not compile its shader:\n{log}")
        return prog, {name: prog.uniformLocation(name) for name in (names or _uniform_names(n))}

    def _program(self, n: int, algorithm: str, ranged: bool = False, lit: tuple[bool, ...] = (),
                 shadow: bool = False, cropped: bool = False,
                 bricks: tuple[bool, bool] = (False, False)) -> tuple[QtGui.QOpenGLShaderProgram, dict[str, int]]:
        """The ray caster for *n* channels (*ranged*, *lit*, *shadow*, *cropped*, *bricks*: see
        fragment_source); RuntimeError if the driver cannot link it.

        The first request for *n* unlit, uncropped channels links 3Dscript's three algorithms, so a driver
        problem shows up as soon as that many channels are rendered; lit, cropped and the other projection
        variants are linked one by one.  A failed link is not retried.
        """
        ranged = bool(ranged and n)
        cropped = bool(cropped and n)
        lit = tuple(bool(x) for x in lit) if n and algorithm not in PROJECTIONS and any(lit) else ()
        shadow = bool(shadow and lit)
        bricks = (bool(bricks[0] and n), bool(bricks[1] and lit))
        key = (n, algorithm if n else "", ranged, lit, shadow, cropped, bricks)
        if key not in self._programs and key not in self._failed:
            keys = ([key] if lit or cropped or algorithm not in ALGORITHMS[:3] else
                    ([(n, a, ranged, (), False, False, bricks) for a in ALGORITHMS[:3]] if n
                     else [(0, "", False, (), False, False, (False, False))]))
            for k in keys:
                if k not in self._programs and k not in self._failed:
                    try:
                        self._programs[k] = self._link(fragment_source(n, k[1], self._glsl, ranged, k[3], k[4],
                                                                       k[5], k[6]), n)
                    except RuntimeError as exc:
                        self._failed[k] = str(exc)
        if key in self._failed:
            raise RuntimeError(self._failed[key])
        return self._programs[key]

    # -- data -----------------------------------------------------------------------

    def upload(self, volume: Volume | None) -> None:
        """Upload the channels of *volume* as 3D textures (nothing to do if they are already up)."""
        arrays = [c.data for c in volume.channels] if volume is not None else []
        if len(arrays) == len(self._uploaded) and all(a is b for a, b in zip(arrays, self._uploaded)):
            return
        failed = {i: f for i, f in self._grad_failed.items() if i < len(arrays) and f[0] == id(arrays[i])}
        self.release_volume()
        self._grad_failed = failed   # recorded for these arrays (compute_lighting before the upload): kept
        try:
            for a in arrays:
                tex, layout, nbytes = self._texture3d(a)
                self._textures.append(tex)
                self._layouts.append(layout)
                self._tex_bytes.append(nbytes)
        except Exception:
            self.release_volume()
            raise
        self._uploaded = arrays

    def _texture3d(self, data: np.ndarray) -> tuple[QtGui.QOpenGLTexture, BrickLayout, int]:
        """(texture, layout, bytes): a linear, clamped 3D texture of (Z, Y, X) data, or of (Z, Y, X, 4) uint8 as
        RGBA8 (gradients).  Data larger than the driver's 3D texture size (max_3d) per side go into one texture
        as bricks (msr_volume.brick_layout): the texture is their atlas, read through vbrick (fragment_source);
        data that fit are uploaded as before."""
        gl = self.gl
        if data.ndim == 4:
            data = np.ascontiguousarray(data, dtype=np.uint8)
            fmt, ptype, pfmt = QtGui.QOpenGLTexture.RGBA8_UNorm, QtGui.QOpenGLTexture.UInt8, QtGui.QOpenGLTexture.RGBA
        else:
            if data.dtype not in _TEX_FORMATS:
                data = data.astype(np.float32)
            data = np.ascontiguousarray(data)
            (fmt, ptype), pfmt = _TEX_FORMATS[data.dtype], QtGui.QOpenGLTexture.Red
        d, h, w = data.shape[:3]
        layout = brick_layout((d, h, w), self.max_3d)
        if layout is None:
            raise RuntimeError(f"a {w} x {h} x {d} volume does not fit in a 3D texture of at most {self.max_3d} "
                               "voxels per side, not even as bricks")
        ad, ah, aw = layout.atlas_shape
        for _ in range(16):          # clear stale errors so the check below is about this upload
            if not gl.glGetError():
                break
        tex = QtGui.QOpenGLTexture(QtGui.QOpenGLTexture.Target3D)
        err = 0
        try:   # an exception (MemoryError of a block of bricks): deleted now, while this context is current
            tex.setFormat(fmt)
            tex.setSize(aw, ah, ad)
            tex.setMipLevels(1)
            tex.allocateStorage(pfmt, ptype)
            if layout.single:
                _set_data(gl, tex, pfmt, ptype, data)
            elif tex.isStorageAllocated():
                err = gl.glGetError()        # a failed allocation: no uploads of bricks into it
                if not err:
                    _set_bricks(gl, tex, pfmt, ptype, data, layout)
            tex.setMinMagFilters(QtGui.QOpenGLTexture.Linear, QtGui.QOpenGLTexture.Linear)
            tex.setWrapMode(QtGui.QOpenGLTexture.ClampToEdge)
        except BaseException:
            tex.destroy()
            self._flush_deletes()
            raise
        err = err or gl.glGetError()
        if err or not tex.isStorageAllocated():
            tex.destroy()
            why = " (out of graphics memory)" if err == GL_OUT_OF_MEMORY else ""
            bricks = "" if layout.single else f" as {layout.bricks} bricks in a {aw} x {ah} x {ad} texture"
            raise RuntimeError(f"OpenGL error 0x{err:04x} while uploading a {w} x {h} x {d} volume{bricks}{why}")
        return tex, layout, layout.atlas_voxels * int(data.itemsize) * (int(data.shape[3]) if data.ndim == 4 else 1)

    def _brick_uniforms(self, loc: dict[str, int], prefix: str, layout: BrickLayout) -> None:
        """The uniforms of _brick_source for *layout*."""
        gl = self.gl
        d, h, w = layout.shape
        ad, ah, aw = layout.atlas_shape
        (cx, cy, cz), (gx, gy, _gz) = layout.count, layout.grid
        gl.glUniform3f(loc[prefix + "size"], float(w), float(h), float(d))
        gl.glUniform3f(loc[prefix + "stride"], *[float(v) for v in layout.stride])
        gl.glUniform3f(loc[prefix + "istride"], *[1.0 / v for v in layout.stride])
        gl.glUniform3f(loc[prefix + "last"], float(cx - 1), float(cy - 1), float(cz - 1))
        gl.glUniform3f(loc[prefix + "mul"], 1.0, float(cx), float(cx * cy))
        gl.glUniform4f(loc[prefix + "grid"], float(gx), float(gx * gy), 1.0 / gx, 1.0 / (gx * gy))
        gl.glUniform3f(loc[prefix + "slot"], *[float(v) for v in layout.slot])
        gl.glUniform3f(loc[prefix + "iatlas"], 1.0 / aw, 1.0 / ah, 1.0 / ad)

    def _set_luts(self, tables: list[np.ndarray]) -> None:
        data = np.zeros((MAX_CHANNELS, 256, 4), np.uint8)
        data[..., 3] = 255
        for i, t in enumerate(tables[:MAX_CHANNELS]):
            data[i, :, :3] = t
        if self._lut_data is not None and np.array_equal(data, self._lut_data):
            return
        _set_data(self.gl, self._lut, QtGui.QOpenGLTexture.RGBA, QtGui.QOpenGLTexture.UInt8, data)
        self._lut_data = data

    # -- lighting and shadows ---------------------------------------------------------

    def _gradient_ready(self, volume: Volume, i: int) -> bool:
        """True if channel *i* can be drawn lit now: its gradient did not fail, and with async_gradients it is
        computed already (a worker computes it meanwhile; the channel is drawn unlit until then)."""
        vc = volume.channels[i]
        failed = self._grad_failed.get(i)
        if failed is not None and failed[0] == id(vc.data):
            return False
        return not self.async_gradients or vc.gradient is not None

    def _gradient(self, volume: Volume, i: int) -> tuple[QtGui.QOpenGLTexture, BrickLayout] | None:
        """(texture, layout) of the gradients of volume channel *i* (msr_volume.channel_gradient), uploaded once
        per array; None if they are not ready (_gradient_ready) or could not be made (the reason: light_notice)."""
        if not self._gradient_ready(volume, i):
            return None
        vc = volume.channels[i]
        try:
            g = channel_gradient(vc)
            have = self._grads.get(i)
            if have is not None and have[0] is g:
                return have[1], have[2]
            if have is not None:
                have[1].destroy()
                del self._grads[i]
            tex, layout, nbytes = self._texture3d(g)
        except Exception as exc:    # out of memory etc.: this channel is drawn unlit
            self._grad_failed[i] = (id(vc.data), _gradient_note(i, _error_text(exc)))
            return None
        self._grads[i] = (g, tex, layout, nbytes)
        return tex, layout

    def _light_frame(self, channels: list[ChannelSettings], settings: RenderSettings, camera: Camera,
                     volume: Volume | None, active: list[int]):
        """(lit flags per active channel, LightSetup, shadow) for this frame, as draw() and prepare() agree:
        shadow = ((settings key, light key), ShadowSetup, casters) when shadows are wanted, else None.

        Lighting needs a texture unit per lit channel after the volumes and the lookup table (and the shadow
        volume when shadows are wanted); channels beyond the driver's units are drawn unlit (light_notice).
        The settings key holds what a shadow volume is made of (data, boxes, clipping, grid), the light key
        what changes while the view moves (light direction, opacity): see prepare."""
        self._pending, self._units_note, self._want_shadow, self._wanted_lit = False, None, False, {}
        algorithm = settings.algorithm if settings.algorithm in ALGORITHMS else "independent"
        if not active or volume is None or algorithm in PROJECTIONS:
            return (), None, None
        wanted = [channels[i].lit() for i in active]
        self._wanted_lit = {i: id(volume.channels[i].data) for w, i in zip(wanted, active) if w}
        lit = [w and self._gradient_ready(volume, i) for w, i in zip(wanted, active)]
        self._pending = self.async_gradients and any(
            w and volume.channels[i].gradient is None
            and self._grad_failed.get(i, (None, ""))[0] != id(volume.channels[i].data)
            for w, i in zip(wanted, active))
        strength = min(max(float(settings.shadow_strength), 0.0), 1.0)
        want_shadow = bool(settings.shadows) and strength > 0.0
        room = self.max_units - len(active) - 1 - (1 if want_shadow else 0)
        dropped = 0
        for j in range(len(lit)):
            if lit[j]:
                if room > 0:
                    room -= 1
                else:
                    lit[j] = False
                    dropped += 1
        if dropped:   # the channels lit in the end (also without those whose normals are pending or failed)
            self._units_note = (f"Lighting is drawn for {sum(lit)} of {sum(wanted)} channels: this "
                                f"graphics driver has {self.max_units} texture units.")
        if not any(lit):
            return (), None, None
        ls = light_setup(camera, volume, settings)
        if not want_shadow:
            return tuple(lit), ls, None
        self._want_shadow = True
        sh = shadow_setup(volume, ls.L, camera)
        casters = shadow_casters(volume, channels, active, settings)
        clipped = any(near > -math.inf or far < math.inf for _, _, _, near, far in casters)
        base = (tuple(id(volume.channels[i].data) for i, *_ in casters),
                tuple((tuple(float(v) for v in lo), tuple(float(v) for v in hi), float(near), float(far))
                      for _, lo, hi, near, far in casters),
                sh.shape, sh.zf, settings.crop_box is not None)
        # the crop box goes with the light key: while it is dragged, a slow pass may lag behind (prepare)
        light = (tuple((float(channels[i].amin), float(channels[i].amax), float(channels[i].agamma),
                        float(channels[i].weight)) for i, *_ in casters),
                 tuple(round(float(v), 12) for v in sh.step), round(float(sh.alphacorr), 12), sh.max_steps,
                 tuple(round(float(v), 9) for v in sh.depth) if clipped else (), settings.crop_box)
        return tuple(lit), ls, ((base, light), sh, casters)

    def light_notice(self) -> str:
        """Why lighting is not drawn as set right now ("" if it is): gradients being computed or failed, a
        failed shadow pass, channels beyond the texture units.  As of the last frame: a failed gradient only while
        its channel is shown and set lit."""
        notes = ["Computing the lighting…"] if self._pending else []
        notes += [msg for i, (did, msg) in sorted(self._grad_failed.items()) if self._wanted_lit.get(i) == did]
        if self._want_shadow and self.shadow_error:
            notes.append(f"Shadows could not be drawn: {self.shadow_error}")
        if self._units_note:
            notes.append(self._units_note)
        return " ".join(dict.fromkeys(_sentence(n) for n in notes))

    def prepare(self, channels: list[ChannelSettings], settings: RenderSettings, camera: Camera,
                volume: Volume | None, interactive: bool = False) -> None:
        """Before a frame, with no output framebuffer bound yet: upload the gradients of the lit channels
        and compute the shadow volume if its key changed (the pass binds framebuffers of its own).

        While the view moves (*interactive*), a shadow pass slower than SHADOW_LIVE_MS is not repeated when
        only the light direction or the opacity changed: the frame uses the last shadow volume, the settled
        frame a new one.  The time of a pass that linked its program or allocated its images does not count
        (the driver's first draw with a new program can take several times as long): a settled frame repeats
        such a pass when it was slow, to time it.  A failed pass is not repeated for the same settings
        (light_notice says why)."""
        self._shadow_stale = False
        if self.gl is None or volume is None or not self._uploaded:
            return
        active = [i for i in rendered_channels(channels, volume) if i < len(self._textures)]
        lit, ls, shadow = self._light_frame(channels, settings, camera, volume, active)
        for j, i in enumerate(active):
            if lit and lit[j]:
                self._gradient(volume, i)
        if shadow is None:
            return
        key, sh, casters = shadow
        if key == self._shadow_key:
            return
        failed = self._shadow_failed
        if failed is not None and (failed == key or (interactive and failed[0] == key[0])):
            return
        if (interactive and self._shadow_key is not None and self._shadow_key[0] == key[0]
                and self.shadow_ms > SHADOW_LIVE_MS and not self._shadow_cold):
            self._shadow_stale = True
            return
        try:
            self._shadow_pass(volume, channels, sh, casters, settings.crop_box)
            if self._shadow_cold and self.shadow_ms > SHADOW_LIVE_MS and not interactive:
                if self.shadow_ms < 4.0 * SHADOW_LIVE_MS:   # the steady time may be below the limit: measure it
                    self._shadow_pass(volume, channels, sh, casters, settings.crop_box)
                else:                                       # far above it also when warm: no second pass
                    self._shadow_cold = False
            self._shadow_key, self._shadow_failed, self.shadow_error = key, None, None
        except Exception as exc:     # drawn without shadows; light_notice says why
            self._shadow_key, self._shadow_failed, self.shadow_error = None, key, str(exc)

    def _shadow_pass(self, volume: Volume, channels: list[ChannelSettings], sh, casters, crop_box=None) -> None:
        """Render the shadow volume (shadow_source) into an atlas of its z slices and copy each slice into the
        3D texture (glCopyTexSubImage3D: both function tables have it; no 3D framebuffer attachments)."""
        gl = self.gl
        for _ in range(16):          # clear stale errors so the check below is about this pass
            if not gl.glGetError():
                break
        ds, hs, ws = sh.shape
        cols = max(1, math.ceil(math.sqrt(ds)))
        if cols * ws > self.max_tex2d:
            cols = max(1, self.max_tex2d // ws)
        rows = -(-ds // cols)
        aw, ah = cols * ws, rows * hs
        if aw > self.max_tex2d or ah > self.max_tex2d:
            raise RuntimeError(f"the shadow volume needs a {aw} x {ah} image")
        tex, cold = self._shadow_tex, False     # cold: a new program (the driver compiles it at its first draw)
        if tex is None or (tex.width(), tex.height(), tex.depth()) != (ws, hs, ds):
            if tex is not None:
                tex.destroy()
            tex = QtGui.QOpenGLTexture(QtGui.QOpenGLTexture.Target3D)
            tex.setFormat(QtGui.QOpenGLTexture.RGBA8_UNorm)
            tex.setSize(ws, hs, ds)
            tex.setMipLevels(1)
            tex.allocateStorage(QtGui.QOpenGLTexture.RGBA, QtGui.QOpenGLTexture.UInt8)
            tex.setMinMagFilters(QtGui.QOpenGLTexture.Linear, QtGui.QOpenGLTexture.Linear)
            tex.setWrapMode(QtGui.QOpenGLTexture.ClampToEdge)
            self._shadow_tex = tex
            self._shadow_key = None
        fbo = self._shadow_fbo
        if fbo is None or fbo.width() != aw or fbo.height() != ah:
            if fbo is not None:
                sip.delete(fbo)
            fmt = QtGui.QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QtGui.QOpenGLFramebufferObject.NoAttachment)
            fmt.setInternalTextureFormat(GL_RGBA8)
            fbo = self._shadow_fbo = QtGui.QOpenGLFramebufferObject(aw, ah, fmt)
        n = len(casters)
        cm = crop_from_tex(volume, crop_box)
        layout = self._layouts[casters[0][0]] if casters else None
        bricked = layout is not None and not layout.single
        pk = (n, cm is not None, bricked)
        if pk in self._shadow_link_failed:
            raise RuntimeError(self._shadow_link_failed[pk])
        if pk not in self._shadow_progs:
            cold = True
            try:
                self._shadow_progs[pk] = self._link(shadow_source(n, self._glsl, cm is not None, bricked), n,
                                                    _shadow_uniform_names(n))
            except RuntimeError as exc:
                self._shadow_link_failed[pk] = str(exc)
                raise
        prog, loc = self._shadow_progs[pk]
        t0 = time.perf_counter()     # the pass itself (not a first link or allocation): SHADOW_LIVE_MS
        if not fbo.isValid() or not fbo.bind():
            raise RuntimeError(f"OpenGL could not create the {aw} x {ah} shadow image")
        try:
            self._reset_state()
            prog.bind()
            gl.glUniform3f(loc["u_grid"], float(ws), float(hs), float(ds))
            gl.glUniform1f(loc["u_cols"], float(cols))
            gl.glUniform3f(loc["u_step"], *[float(v) for v in sh.step])
            gl.glUniform1f(loc["u_zf"], float(sh.zf))
            gl.glUniform1f(loc["u_acorr"], float(sh.alphacorr))
            gl.glUniform1i(loc["u_maxsteps"], int(sh.max_steps))
            gl.glUniform4f(loc["u_depth"], *[float(v) for v in sh.depth])
            if cm is not None:
                prog.setUniformValue(loc["u_crop"], QtGui.QMatrix4x4(*[float(v) for v in cm.ravel()]))
            if bricked:
                self._brick_uniforms(loc, "u_b", layout)
            for j, (i, lo, hi, near, far) in enumerate(casters):
                cs, vs = channels[i], volume.channels[i].value_scale
                self._textures[i].bind(j)
                gl.glUniform1i(loc[f"u_vol{j}"], j)
                gl.glUniform1f(loc[f"u_amin{j}"], float(cs.amin / vs))
                gl.glUniform1f(loc[f"u_ascale{j}"], float(vs / max(cs.amax - cs.amin, TF_EPS)))
                gl.glUniform1f(loc[f"u_agamma{j}"], float(cs.agamma))
                gl.glUniform1f(loc[f"u_weight{j}"], float(cs.weight))
                gl.glUniform3f(loc[f"u_lo{j}"], *[float(v) for v in lo])
                gl.glUniform3f(loc[f"u_hi{j}"], *[float(v) for v in hi])
                gl.glUniform2f(loc[f"u_dclip{j}"], float(max(near, -_FAR)), float(min(far, _FAR)))
            self._vao.bind()
            for r in range(rows):           # a row of tiles per draw call (GPU watchdog)
                gl.glViewport(0, r * hs, aw, hs)
                gl.glDrawArrays(GL_TRIANGLES, 0, 3)
                gl.glFlush()
            self._vao.release()
            prog.release()
            gl.glActiveTexture(GL_TEXTURE0)
            tex.bind(0)
            for k in range(ds):             # the atlas tile of slice k -> layer k of the 3D texture
                gl.glCopyTexSubImage3D(GL_TEXTURE_3D, 0, 0, 0, k, (k % cols) * ws, (k // cols) * hs, ws, hs)
            tex.release(0)
            gl.glFinish()
        finally:
            fbo.release()
            gl.glActiveTexture(GL_TEXTURE0)
        err = gl.glGetError()
        if err:
            raise RuntimeError(f"OpenGL error 0x{err:04x} in the shadow pass")
        self.shadow_ms, self._shadow_cold = (time.perf_counter() - t0) * 1000.0, cold

    # -- drawing --------------------------------------------------------------------

    def _reset_state(self) -> None:
        """The state the ray caster needs (QPainter changes it between frames)."""
        gl = self.gl
        for cap in (GL_DEPTH_TEST, GL_BLEND, GL_SCISSOR_TEST, GL_CULL_FACE, GL_STENCIL_TEST, GL_DITHER,
                    GL_FRAMEBUFFER_SRGB):
            gl.glDisable(cap)
        gl.glColorMask(True, True, True, True)

    def draw(self, channels: list[ChannelSettings], settings: RenderSettings, camera: Camera,
             volume: Volume | None, w: int, h: int, step_scale: float = 1.0,
             rows: tuple[int, int] | None = None) -> None:
        """Ray cast an image of w x h pixels into the bound framebuffer.

        *rows* = (first GL row, count) draws only that strip of the image (render_image).
        The volume must have been uploaded; without it, or without a rendered channel, the
        output is the background colour.
        """
        gl = self.gl
        w, h = max(1, int(w)), max(1, int(h))
        y0, n_rows = rows if rows is not None else (0, h)
        self._reset_state()
        gl.glViewport(0, int(y0), w, int(n_rows))
        active = rendered_channels(channels, volume) if self._uploaded else []
        active = [i for i in active if i < len(self._textures)]
        algorithm = settings.algorithm if settings.algorithm in ALGORITHMS else "independent"
        ranges = [channel_range(settings, channels[i], volume, camera.zoom) for i in active]
        lit, ls, shadow = self._light_frame(channels, settings, camera, volume, active)
        grads = {}
        if active:   # LUT and gradient data first: setData may bind the texture to the active unit
            self._set_luts([channels[i].lut_table() for i in active])
            for j, i in enumerate(active):
                if lit and lit[j]:
                    got = self._gradient(volume, i)
                    if got is not None:
                        grads[j] = got
        lit = tuple(j in grads for j in range(len(active))) if grads else ()   # a failed upload: unlit
        # bricks: the channels (and their gradients) share their shape, so their layout
        layout = self._layouts[active[0]] if active else None
        glayout = next(iter(grads.values()))[1] if grads else None
        bricks = (layout is not None and not layout.single, glayout is not None and not glayout.single)
        use_shadow = bool(grads and shadow is not None and self._shadow_tex is not None
                          and self._shadow_key is not None
                          and (self._shadow_key == shadow[0]
                               or (self._shadow_stale and self._shadow_key[0] == shadow[0][0])))
        cm = crop_from_tex(volume, settings.crop_box) if active else None
        prog, loc = self._program(len(active), algorithm, not ranges_shared(ranges), lit, use_shadow, cm is not None,
                                  bricks)
        prog.bind()
        try:
            bg = [float(min(max(c, 0.0), 1.0)) for c in settings.background[:3]]
            if volume is None:
                bg = list(NO_VOLUME_BG)
            gl.glUniform3f(loc["u_bg"], *bg)
            if active:
                rs = ray_setup(camera, volume, w, h, settings.sampling, step_scale)
                prog.setUniformValue(loc["u_M"], QtGui.QMatrix4x4(*[float(v) for v in rs.tex_from_pixel.ravel()]))
                if cm is not None:
                    prog.setUniformValue(loc["u_crop"], QtGui.QMatrix4x4(*[float(v) for v in cm.ravel()]))
                if bricks[0]:
                    self._brick_uniforms(loc, "u_b", layout)
                if bricks[1]:
                    self._brick_uniforms(loc, "u_gb", glayout)
                gl.glUniform2f(loc["u_size"], float(w), float(h))
                gl.glUniform2f(loc["u_origin"], 0.0, 0.0)
                gl.glUniform1f(loc["u_step"], float(rs.step))
                gl.glUniform1f(loc["u_alphacorr"], float(rs.alphacorr))
                gl.glUniform1i(loc["u_maxsteps"], int(rs.max_steps))
                gl.glUniform1f(loc["u_dalpha"], 1.0 if settings.double_alpha else 0.0)
                for k, i in enumerate(active):
                    cs, vc = channels[i], volume.channels[i]
                    vs = vc.value_scale     # the textures hold raw / vs: the windows go to texture units
                    lo, hi, near, far = ranges[k]
                    gl.glUniform3f(loc[f"u_lo{k}"], *[float(v) for v in lo])
                    gl.glUniform3f(loc[f"u_hi{k}"], *[float(v) for v in hi])
                    gl.glUniform2f(loc[f"u_clip{k}"], float(max(near, -_FAR)), float(min(far, _FAR)))
                    self._textures[i].bind(k)
                    gl.glUniform1i(loc[f"u_vol{k}"], k)
                    gl.glUniform1f(loc[f"u_cmin{k}"], float(cs.cmin / vs))
                    gl.glUniform1f(loc[f"u_cscale{k}"], float(vs / max(cs.cmax - cs.cmin, TF_EPS)))
                    gl.glUniform1f(loc[f"u_cgamma{k}"], float(cs.cgamma))
                    gl.glUniform1f(loc[f"u_amin{k}"], float(cs.amin / vs))
                    gl.glUniform1f(loc[f"u_ascale{k}"], float(vs / max(cs.amax - cs.amin, TF_EPS)))
                    gl.glUniform1f(loc[f"u_agamma{k}"], float(cs.agamma))
                    gl.glUniform1f(loc[f"u_weight{k}"], float(cs.weight))
                self._lut.bind(len(active))
                gl.glUniform1i(loc["u_lut"], len(active))
                if grads:     # lighting: units after the lookup table (shadow volume, then the gradients)
                    gl.glUniform3f(loc["u_L"], *[float(v) for v in ls.L])
                    gl.glUniform3f(loc["u_H"], *[float(v) for v in ls.H])
                    gl.glUniform3f(loc["u_gscale"], *[float(v) for v in ls.gscale])
                    gl.glUniform3f(loc["u_gtex"], *[float(v) for v in ls.gtex])
                    unit = len(active) + 1
                    if shadow is not None:    # its unit is reserved when shadows are wanted (_light_frame)
                        if use_shadow:
                            sh = shadow[1]
                            self._shadow_tex.bind(unit)
                            gl.glUniform1i(loc["u_shadow"], unit)
                            gl.glUniform1f(loc["u_shadowk"], min(max(float(settings.shadow_strength), 0.0), 1.0))
                            gl.glUniform3f(loc["u_shcells"], *[float(v) for v in sh.cells])
                            gl.glUniform3f(loc["u_shoff"], *[float(SHADOW_OFFSET / n) for n in
                                                             (sh.shape[2], sh.shape[1], sh.shape[0])])
                        unit += 1
                    for j, (tex, _layout) in grads.items():
                        cs = channels[active[j]]
                        ko, kd, ks, shin = cs.light_coefficients()
                        tex.bind(unit)
                        gl.glUniform1i(loc[f"u_grad{j}"], unit)
                        gl.glUniform1f(loc[f"u_ko{j}"], float(ko))
                        gl.glUniform1f(loc[f"u_kd{j}"], float(kd))
                        gl.glUniform1f(loc[f"u_ks{j}"], float(ks))
                        gl.glUniform1f(loc[f"u_shine{j}"], float(shin))
                        gl.glUniform3f(loc[f"u_tint{j}"], *[float(v) for v in cs.light_tint()])
                        unit += 1
            self._vao.bind()
            gl.glDrawArrays(GL_TRIANGLES, 0, 3)
            self._vao.release()
        finally:
            prog.release()
            gl.glActiveTexture(GL_TEXTURE0)

    def blit(self, texture_id: int, w: int, h: int) -> None:
        """Draw a 2D texture over the whole w x h viewport, linearly interpolated (half-resolution passes)."""
        gl = self.gl
        prog, loc = self._copy
        self._reset_state()
        gl.glViewport(0, 0, int(w), int(h))
        prog.bind()
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, int(texture_id))
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        gl.glUniform1i(loc["u_tex"], 0)
        gl.glUniform2f(loc["u_viewport"], float(w), float(h))
        self._vao.bind()
        gl.glDrawArrays(GL_TRIANGLES, 0, 3)
        self._vao.release()
        prog.release()
        gl.glBindTexture(GL_TEXTURE_2D, 0)

    def render_to_image(self, channels: list[ChannelSettings], settings: RenderSettings, camera: Camera,
                        volume: Volume | None, w: int, h: int, step_scale: float = 1.0) -> QtGui.QImage:
        """Ray cast into a framebuffer object of w x h, in strips of STRIP_ROWS rows, and read it back (RGB32)."""
        w, h = max(1, int(w)), max(1, int(h))
        sync, self.async_gradients = self.async_gradients, False   # an exported image is always fully lit
        try:
            self.prepare(channels, settings, camera, volume)     # before our framebuffer is bound
            fmt = QtGui.QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QtGui.QOpenGLFramebufferObject.NoAttachment)
            fmt.setInternalTextureFormat(GL_RGBA8)
            fbo = QtGui.QOpenGLFramebufferObject(w, h, fmt)
            try:
                if not fbo.isValid() or not fbo.bind():
                    raise RuntimeError(f"OpenGL could not create a {w} x {h} image")
                for y0 in range(0, h, STRIP_ROWS):
                    self.draw(channels, settings, camera, volume, w, h, step_scale,
                              rows=(y0, min(STRIP_ROWS, h - y0)))
                    self.gl.glFinish()
                img = fbo.toImage()
                fbo.release()
            finally:
                sip.delete(fbo)      # GL object: delete while the context is current
        finally:
            self.async_gradients = sync
        return img.convertToFormat(QtGui.QImage.Format_RGB32)

    # -- clean-up -------------------------------------------------------------------

    def release_volume(self) -> None:
        """Delete the volume textures (and the gradient and shadow textures made from them)."""
        deleted = bool(self._textures or self._grads or self._shadow_tex is not None)
        for t in self._textures:
            t.destroy()
        for g in self._grads.values():
            g[1].destroy()
        if self._shadow_tex is not None:
            self._shadow_tex.destroy()
        self._textures, self._uploaded, self._grads, self._shadow_tex = [], [], {}, None
        self._layouts, self._tex_bytes = [], []
        self._shadow_key, self._shadow_stale, self._shadow_failed, self._grad_failed = None, False, None, {}
        self.shadow_error = None
        if deleted:
            self._flush_deletes()

    def _flush_deletes(self) -> None:
        """Have the driver free the textures just deleted, before anything else is uploaded.

        Apple's OpenGL (on Metal) frees a deleted texture's memory only when the next draw call is submitted:
        not at glFlush or glFinish, and not with a texture upload (an M1 Pro kept a deleted 1 GiB texture through
        all of these; a draw of one pixel freed it).  Without this the volume shown would stay in the RAM while
        the next one is uploaded, though the memory limit counts it as free.  One pixel is drawn into a
        framebuffer of our own with the colour writes off; the framebuffer bound before and the viewport are
        restored."""
        gl = self.gl
        if gl is None or self._copy is None or self._vao is None:
            return
        try:
            ctx = QtGui.QOpenGLContext.currentContext()
            prev = gl.glGetIntegerv(GL_FRAMEBUFFER_BINDING)
            prev = int(prev[0] if isinstance(prev, (tuple, list)) else prev)
            viewport = [int(v) for v in gl.glGetIntegerv(GL_VIEWPORT)]
            if self._flush_fbo is None:
                fmt = QtGui.QOpenGLFramebufferObjectFormat()
                fmt.setAttachment(QtGui.QOpenGLFramebufferObject.NoAttachment)
                fmt.setInternalTextureFormat(GL_RGBA8)
                self._flush_fbo = QtGui.QOpenGLFramebufferObject(1, 1, fmt)
            fbo = self._flush_fbo
            if not fbo.isValid() or not fbo.bind():
                return
            prog, loc = self._copy
            gl.glColorMask(False, False, False, False)
            gl.glViewport(0, 0, 1, 1)
            prog.bind()
            gl.glActiveTexture(GL_TEXTURE0)
            gl.glBindTexture(GL_TEXTURE_2D, 0)
            gl.glUniform1i(loc["u_tex"], 0)
            gl.glUniform2f(loc["u_viewport"], 1.0, 1.0)
            self._vao.bind()
            gl.glDrawArrays(GL_TRIANGLES, 0, 3)
            self._vao.release()
            prog.release()
            gl.glColorMask(True, True, True, True)
            if ctx is not None and prev == ctx.defaultFramebufferObject():
                fbo.release()   # Qt's own bookkeeping of the bound framebuffer (a QOpenGLWidget's, or 0)
            else:
                gl.glBindFramebuffer(GL_FRAMEBUFFER, prev)
            if len(viewport) == 4:
                gl.glViewport(*viewport)
            gl.glFinish()
        except Exception:   # never let freeing memory stop a release
            pass

    def release(self) -> None:
        """Delete every GL resource (the context must be current)."""
        if self.gl is None:
            return
        self.release_volume()
        if self._lut is not None:
            self._lut.destroy()
        if self._vao is not None:
            self._vao.destroy()
        if self._vbo is not None:
            self._vbo.destroy()
        if self._shadow_fbo is not None:
            sip.delete(self._shadow_fbo)
        if self._flush_fbo is not None:
            sip.delete(self._flush_fbo)
        for prog, _ in (list(self._programs.values()) + list(self._shadow_progs.values())
                        + ([self._copy] if self._copy else [])):
            sip.delete(prog)
        self._programs, self._copy, self._vao, self._vbo, self._lut, self._lut_data = {}, None, None, None, None, None
        self._shadow_progs, self._shadow_fbo, self._shadow_link_failed = {}, None, {}
        self._failed, self._flush_fbo = {}, None
        self.gl = None


# -----------------------------------------------------------------------------
# overlays
# -----------------------------------------------------------------------------

def _qcolor(rgb) -> QtGui.QColor:
    return QtGui.QColor.fromRgbF(*[min(max(float(c), 0.0), 1.0) for c in rgb[:3]])


def paint_overlays(p: QtGui.QPainter, camera: Camera, volume: Volume | None, settings: RenderSettings,
                   w: float, h: float, message: str | None = None) -> None:
    """Bounding box, axes tripod, scale bar and a centred message on a w x h area (logical pixels)."""
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    if volume is not None and volume.channels:
        if settings.show_box:
            p.setPen(QtGui.QPen(_qcolor(settings.box_color), float(settings.box_width)))
            for (x0, y0), (x1, y1) in box_edges(camera, volume, w, h, settings.crop):
                p.drawLine(QtCore.QPointF(x0, y0), QtCore.QPointF(x1, y1))
        bar = scalebar_geometry(camera, volume, settings, w, h)
        if settings.show_axes:   # on the left when the scale bar takes the lower right corner
            _paint_tripod(p, camera, w, h, z_scale=getattr(volume, "z_scale", 1.0),
                          left=bar is not None and bar.position == "view - lower right")
        if bar is not None and bar.kind == "view":
            paint_scalebar(p, w, h, camera.um_per_px(volume.extent, w, h), volume.unit, bar_h=bar.width,
                           margin=float(settings.scalebar_offset), corner=bar.position[len("view - "):],
                           color=_qcolor(bar.color), length=bar.length, suffix=scalebar_suffix(bar.z_scale))
        elif bar is not None:
            _paint_object_scalebar(p, bar, fmt_length(bar.length, bar.unit) + scalebar_suffix(bar.z_scale))
    if message:
        _paint_message(p, message, w, h)
    p.restore()


def _paint_object_scalebar(p: QtGui.QPainter, bar: ScaleBarGeometry, text: str) -> None:
    """The legs of an "object - *" scale bar and one label beside their corner."""
    color = _qcolor(bar.color)
    p.save()
    p.setPen(QtGui.QPen(color, max(bar.width, 0.5), Qt.SolidLine, Qt.RoundCap))
    for _, (x0, y0), (x1, y1) in bar.segments:
        p.drawLine(QtCore.QPointF(x0, y0), QtCore.QPointF(x1, y1))
    font = QtGui.QFont(p.font())
    font.setPixelSize(12)
    font.setBold(True)
    fm = QtGui.QFontMetrics(font)
    tw, th = fm.horizontalAdvance(text), fm.height()
    (ax, ay), (hx, vy) = bar.label_at, bar.label_align
    x, y = (ax if hx > 0 else ax - tw), (ay if vy > 0 else ay - th)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 140) if color.lightnessF() >= 0.4 else QtGui.QColor(255, 255, 255, 160))
    p.drawRoundedRect(QtCore.QRectF(x - 5, y - 2, tw + 10, th + 4), 4, 4)
    p.setPen(color)
    p.setFont(font)
    p.drawText(QtCore.QRectF(x, y, tw + 2, th), Qt.AlignLeft | Qt.AlignVCenter, text)
    p.restore()


def _paint_tripod(p: QtGui.QPainter, camera: Camera, w: float, h: float, length: float = 40.0,
                  z_scale: float = 1.0, left: bool = False) -> None:
    """The model axes x (red), y (green), z (blue) from a point at the lower right (or left).

    The z label says "z ×k" when z is shown stretched (Volume.z_scale).
    """
    cx, cy = (24.0 + length if left else w - 24.0 - length), h - 24.0 - length
    font = QtGui.QFont(p.font())
    font.setPixelSize(11)
    font.setBold(True)
    p.setFont(font)
    for name, (dx, dy) in axes_tripod(camera, length):
        color = QtGui.QColor(*AXIS_COLORS[name])
        p.setPen(QtGui.QPen(color, 2.0, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(color)
        size = math.hypot(dx, dy)
        if size < 2.0:       # pointing at or away from the viewer
            p.drawEllipse(QtCore.QPointF(cx, cy), 2.5, 2.5)
            ux, uy = 0.7, -0.7
        else:
            p.drawLine(QtCore.QPointF(cx, cy), QtCore.QPointF(cx + dx, cy + dy))
            ux, uy = dx / size, dy / size
        tx, ty = cx + dx + 9.0 * ux, cy + dy + 9.0 * uy
        if name == "z" and z_scale != 1.0:
            text = z_scale_text(z_scale)
            half = QtGui.QFontMetrics(font).horizontalAdvance(text) / 2.0 + 2.0
            tx += (half - 8.0) * ux      # keep the longer label clear of the axis
            p.drawText(QtCore.QRectF(tx - half, ty - 8.0, 2.0 * half, 16.0), Qt.AlignCenter, text)
        else:
            p.drawText(QtCore.QRectF(tx - 8.0, ty - 8.0, 16.0, 16.0), Qt.AlignCenter, name)
    p.setBrush(Qt.NoBrush)


def _paint_message(p: QtGui.QPainter, text: str, w: float, h: float) -> None:
    font = QtGui.QFont(p.font())
    font.setPixelSize(13)
    p.setFont(font)
    fm = QtGui.QFontMetrics(font)
    avail = QtCore.QRect(0, 0, int(max(w - 64.0, 60.0)), 100000)
    br = fm.boundingRect(avail, int(Qt.AlignCenter | Qt.TextWordWrap), text)
    box = QtCore.QRectF((w - br.width()) / 2.0 - 14.0, (h - br.height()) / 2.0 - 10.0,
                        br.width() + 28.0, br.height() + 20.0)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 170))
    p.drawRoundedRect(box, 6.0, 6.0)
    p.setPen(QtGui.QColor(225, 225, 225))
    p.drawText(box, int(Qt.AlignCenter | Qt.TextWordWrap), text)


def _um(v: float, volume: Volume | None) -> str:
    return fmt_length(float(v), volume.unit if volume is not None else "µm")


def _paint_hint(p: QtGui.QPainter, text: str, w: float) -> None:
    """A one-line hint at the top of the view (crop box editing)."""
    if not text:
        return
    font = QtGui.QFont(p.font())
    font.setPixelSize(12)
    font.setBold(False)
    p.setFont(font)
    fm = QtGui.QFontMetricsF(font)
    text = fm.elidedText(text, Qt.ElideRight, max(w - 40.0, 60.0))
    tw = fm.horizontalAdvance(text) if hasattr(fm, "horizontalAdvance") else fm.width(text)
    box = QtCore.QRectF((w - tw) / 2.0 - 10.0, 8.0, tw + 20.0, fm.height() + 8.0)
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor(0, 0, 0, 175))
    p.drawRoundedRect(box, 5.0, 5.0)
    p.setPen(QtGui.QColor(*CROP_COLOR))
    p.drawText(box, int(Qt.AlignCenter), text)


def _overlay_image(img: QtGui.QImage, camera: Camera, volume: Volume | None, settings: RenderSettings,
                   logical_w: float, logical_h: float) -> QtGui.QImage:
    """The overlays of a logical_w x logical_h view painted on *img*, scaled to its size."""
    scale = max(min(img.width() / max(logical_w, 1.0), img.height() / max(logical_h, 1.0)), 1e-3)
    p = QtGui.QPainter(img)
    p.scale(scale, scale)
    paint_overlays(p, camera, volume, settings, img.width() / scale, img.height() / scale)
    p.end()
    return img


# -----------------------------------------------------------------------------
# offscreen rendering
# -----------------------------------------------------------------------------

class OffscreenRenderer:
    """A GLRenderer with its own context on an offscreen surface (tests and exports; GUI thread only)."""

    def __init__(self, fmt: QtGui.QSurfaceFormat | None = None):
        fmt = fmt or QtGui.QSurfaceFormat.defaultFormat()
        self.surface = QtGui.QOffscreenSurface()
        self.surface.setFormat(fmt)
        self.surface.create()
        self.context = QtGui.QOpenGLContext()
        self.context.setFormat(fmt)
        if not self.context.create() or not self.context.makeCurrent(self.surface):
            raise _NoContext(f"{NO_CONTEXT} {gl_advice()}")
        self.renderer = GLRenderer()
        try:
            err = self.renderer.initialize(self.context)
        finally:
            self.context.doneCurrent()
        if err:
            raise RuntimeError(err)

    def render(self, volume: Volume | None, channels: list[ChannelSettings], settings: RenderSettings,
               camera: Camera, w: int, h: int, step_scale: float = 1.0, overlays: bool = False) -> QtGui.QImage:
        """The w x h image (RGB32), uploading the volume first if needed; overlays as if w x h were logical."""
        if not self.context.makeCurrent(self.surface):
            raise RuntimeError("could not make the OpenGL context current")
        try:
            self.renderer.upload(volume)
            img = self.renderer.render_to_image(channels, settings, camera, volume, w, h, step_scale)
        finally:
            self.context.doneCurrent()
        if overlays:
            img = _overlay_image(img, camera, volume, settings, w, h)
        return img

    def release(self) -> None:
        """Delete the GL resources and the context."""
        if self.context is None:
            return
        if self.context.makeCurrent(self.surface):
            self.renderer.release()
            self.context.doneCurrent()
        self.context = None
        self.surface.destroy()


def opengl_problem() -> str | None:
    """Why the 3D view cannot run on this computer, or None (GUI thread, QApplication needed).

    Sets up the ray caster in a context of the default format on an offscreen surface
    (version, GL functions, shader), so a missing or too old OpenGL is found before a
    QOpenGLWidget switches its whole window to OpenGL composition.  Creating the context
    is tried twice (a first attempt was seen to fail once with Qt's software renderer).
    """
    for attempt in (1, 2):
        try:
            OffscreenRenderer().release()
        except _NoContext as exc:
            if attempt == 1:
                continue
            return str(exc)
        except RuntimeError as exc:
            return str(exc)
        except Exception as exc:  # anything else from the driver or the bindings
            return f"The 3D view cannot use OpenGL on this computer: {type(exc).__name__}: {exc}"
        return None
    return f"{NO_CONTEXT} {gl_advice()}"


# -----------------------------------------------------------------------------
# the widget
# -----------------------------------------------------------------------------

class VolumeView(QtWidgets.QOpenGLWidget):
    """Interactive 3D view of a Volume: drag rotates, Shift- or middle-drag moves, the wheel zooms.

    The panel and the viewer edit channels / settings / camera in place and call
    settings_changed().  While the view changes, coarser passes are rendered (preview
    "fast": larger ray steps, half resolution when full frames are slow; "smooth": half
    resolution at the normal step; "full": none); SETTLE_MS after the last change a
    full-quality pass follows.  Exports (render_image) are always at full quality.
    """

    cameraChanged = QtCore.pyqtSignal()        # after a drag release, wheel, key, preset or set_volume
    glReady = QtCore.pyqtSignal(bool, str)     # GL initialised: ok, renderer description or error text
    lightNotice = QtCore.pyqtSignal(str)       # why lighting is not drawn as set ("" when it is): GLRenderer.light_notice
    cropChanged = QtCore.pyqtSignal(bool)      # the crop box changed: True when settled (not in the middle of a drag)
    cropEditChanged = QtCore.pyqtSignal(bool)  # the crop box's handles shown / hidden

    _KEYS = {Qt.Key_R, Qt.Key_Home, Qt.Key_F, Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down,
             Qt.Key_Plus, Qt.Key_Minus, Qt.Key_Equal}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.channels: list[ChannelSettings] = []
        self.settings = RenderSettings()
        self.camera = Camera()
        self.volume: Volume | None = None
        self.renderer = GLRenderer()
        self.renderer.async_gradients = True   # lighting normals in a worker (GradientThread), not in paintGL
        self._gradient_thread: GradientThread | None = None
        self._new_volume = False      # set_volume gave another volume, not drawn yet
        self._final_frame = False     # settings_changed / set_camera with final (animation preview), not drawn yet
        self._light_notice = ""
        self.last_frame_ms = 0.0      # GPU time of the last frame (glFinish), any quality
        self.last_pass = ""           # "full", "interactive" (larger steps) or "half" (half resolution)
        self.upload_ms = 0.0          # time of the last texture upload
        self.prepare_ms = 0.0         # time of the last GLRenderer.prepare that did work (gradients, shadows)
        self.preview = "fast"         # passes while the view changes (PREVIEW_MODES, set_preview)
        self.z_scale = 1.0            # z display factor of every volume shown (set_z_scale)
        self._gl_error: str | None = None
        self._info = ""
        self._message: str | None = None
        self._upload_error: str | None = None
        self._draw_error: str | None = None   # shown instead of the volume until the next settings / volume change
        self._full_ms = 0.0           # time of the last full-quality frame
        self._half_fbo: QtGui.QOpenGLFramebufferObject | None = None
        # the last full-quality frame without its overlays, while the crop box is edited: a repaint that changes
        # only the crop overlay (hover, Shift) draws it again instead of ray casting the volume (_update_overlay)
        self._frame_fbo: QtGui.QOpenGLFramebufferObject | None = None
        self._frame_ok = False
        self._scene_dirty = True      # something but the crop overlay changed since the last paint (update())
        self._press: QtCore.QPointF | None = None
        self._press_camera: Camera | None = None
        self._mode = "rotate"
        self.crop_edit = False        # the crop box's handles are shown and take the mouse (set_crop_edit)
        # crop boxes before each change (undo_crop), each with the z scale it was set at
        self.crop_history: list[tuple[CropBox | None, float]] = []
        # (box, z scale) as the box was last set: a z scale change derives the shown box from it, so changing the
        # z scale and back gives the same box again (z_scaled of a tilted box is not exactly invertible)
        self._crop_src: tuple[CropBox | None, float] | None = None
        self._crop_hover = None       # what the mouse is over: ("face", axis, sign), ("inside",) or None
        self._crop_shift = False
        self._crop_drag = None        # what is dragged (a _crop_hit) ...
        self._crop_press_box: CropBox | None = None   # ... and the box when the drag began
        self._crop_started = False
        self._auto_fit = True         # re-fit on resize until the user moves the view
        self._fit_state: tuple | None = None   # zoom and pan of the last automatic fit
        self._settle = QtCore.QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE_MS)
        self._settle.timeout.connect(self.update)
        # shadows computed for every frame also while the view moves (a 360° preview: frozen shadows would
        # fall on the wrong side as the sample turns); else a slow shadow pass waits until the view settles
        self.exact_shadows = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(False)
        self.setMinimumSize(160, 120)

    # -- API --------------------------------------------------------------------------

    def set_volume(self, volume: Volume | None, channels: list[ChannelSettings], keep_view: bool = False) -> None:
        """Show *volume* with *channels* (one per volume channel); the 3D preset unless the view is kept.

        The volume gets the view's z_scale.  The lighting normals still being computed for another volume are
        not computed further.
        """
        old = self.volume
        if volume is not None:
            volume.z_scale = self.z_scale
        if volume is not old:
            self._cancel_gradients()
            self._new_volume = volume is not None
            self._final_frame = False   # a final frame asked for the old volume (the animation asks after this)
        self.volume = volume
        self.channels = list(channels)
        self._upload_error = self._draw_error = None
        same = (keep_view and old is not None and volume is not None
                and np.allclose(old.extent, volume.extent, rtol=0.02))
        if volume is not None and not same:
            self.camera.preset("3D", volume.extent, max(self.width(), 1), max(self.height(), 1))
            self._fitted()
        if volume is not None and not (old is not None
                                       and np.allclose(old.extent, volume.extent, rtol=CROP_KEEP_RTOL)):
            self.crop_history.clear()   # boxes of another volume (also while the crop is off)
            if self.settings.crop_box is not None:
                self.settings.crop_box = CropBox.full(volume.extent)   # another box: the crop starts over
            self._crop_src = (self.settings.crop_box, self.z_scale)
            self.cropChanged.emit(True)
        self.cameraChanged.emit()
        self.update()

    def settings_changed(self, final: bool = False) -> None:
        """Repaint after the caller edited channels / settings / camera in place (and try to draw again).

        Coarser passes first (see the class), unless *final*: then the next frame is at
        full quality (animation preview) and lit at once, like a rendered frame (compute_lighting).
        """
        self._draw_error = None
        self._redraw(final)

    def set_camera(self, camera: Camera, final: bool = False) -> None:
        """Copy *camera*'s rotation, zoom and pan into the view's camera (no re-fit on resize)."""
        self.camera.rotation = np.array(camera.rotation, dtype=np.float64)
        self.camera.zoom = float(camera.zoom)
        self.camera.pan = (float(camera.pan[0]), float(camera.pan[1]))
        self._auto_fit = False
        self.cameraChanged.emit()
        self._redraw(final)

    def set_preview(self, mode: str) -> None:
        """What is rendered while the view changes: "fast" (larger ray steps, z planes may
        show as stripes; half resolution when frames are slow), "smooth" (half resolution
        at the normal step) or "full" (always full quality)."""
        if mode not in PREVIEW_MODES:
            raise ValueError(f"unknown preview mode {mode!r}")
        self.preview = mode
        self.update()

    def set_z_scale(self, k: float) -> None:
        """Show z stretched by *k* (the texture stays; no reload).

        An automatically fitted view is fitted again; otherwise zoom and pan are scaled so
        x and y keep their size and place on the screen.
        """
        k = float(k)
        if not (math.isfinite(k) and k > 0):
            raise ValueError(f"the z scale must be a positive number, not {k!r}")
        volume = self.volume
        if k == self.z_scale and (volume is None or volume.z_scale == k):
            return
        crop = self.settings.crop_box is not None and self.z_scale > 0
        if crop:
            self._crop_src = self._crop_entry(self.settings.crop_box)   # at the old z scale
        self.z_scale = k
        if crop:
            self.settings.crop_box = self._crop_at(self._crop_src)
        if volume is not None:
            w, h = max(self.width(), 1), max(self.height(), 1)
            before = Camera.base_um_per_px(volume.extent, w, h)
            volume.z_scale = k
            if self._auto_fit and self._fit_state == (self.camera.zoom, tuple(self.camera.pan)):
                self.camera.fit(volume.extent, self.width(), self.height())
                self._fitted()
            else:
                r = Camera.base_um_per_px(volume.extent, w, h) / before
                self.camera.zoom = float(min(max(self.camera.zoom * r, ZOOM_RANGE[0]), ZOOM_RANGE[1]))
                self.camera.pan = (float(self.camera.pan[0] * r), float(self.camera.pan[1] * r))
                self._auto_fit = False
        if crop:   # after volume.z_scale: the Crop group takes its ranges from the new extent
            self.cropChanged.emit(True)
        self.cameraChanged.emit()
        self._draw_error = None
        self._burst()

    def _redraw(self, final: bool) -> None:
        if final:
            self._settle.stop()
            self._final_frame = True
            self.update()
        else:
            self._burst()

    def set_preset(self, name: str) -> None:
        """A view preset (PRESETS) or "fit" (zoom to the box, rotation kept)."""
        if self.volume is None:
            return
        if name == "fit":
            self.camera.fit(self.volume.extent, self.width(), self.height())
        elif name in PRESETS:
            self.camera.preset(name, self.volume.extent, self.width(), self.height())
        else:
            raise ValueError(f"unknown view preset {name!r}")
        self._fitted()
        self.cameraChanged.emit()
        self.update()

    def set_message(self, text: str | None) -> None:
        """Text in the middle of the view (loading progress, errors); None removes it."""
        self._message = text or None
        self.update()

    def render_image(self, width: int | None = None, height: int | None = None,
                     quality: str = "final") -> QtGui.QImage:
        """Full-quality image with overlays (default: the widget size in device pixels).

        Never a coarse pass.  *quality* "final" (exports, animation frames) samples at
        least once per voxel (sampling 0.5 is raised to 1); "settings" uses the sampling as
        set.  Raises RuntimeError when OpenGL is not available or the image cannot be made.
        """
        if quality not in ("final", "settings"):
            raise ValueError(f"unknown quality {quality!r}")
        settings = self.settings.copy()
        if quality == "final":
            settings.sampling = max(float(settings.sampling), 1.0)
        dpr = self.devicePixelRatioF()
        lw, lh = max(self.width(), 1), max(self.height(), 1)
        w = int(width) if width else max(1, round(lw * dpr))
        h = int(height) if height else max(1, round(lh * dpr))
        if self._gl_error:
            raise RuntimeError(self._gl_error)
        if self.renderer.gl is None or self.context() is None or not self.context().isValid():
            off = OffscreenRenderer()      # never shown: no context of our own yet
            try:
                img = off.render(self.volume, self.channels, settings, self.camera, w, h)
            finally:
                off.release()
        else:
            self.makeCurrent()
            try:
                self._upload()
                img = self.renderer.render_to_image(self.channels, settings, self.camera, self.volume, w, h)
            finally:
                self.doneCurrent()
        return _overlay_image(img, self.camera, self.volume, settings, lw, lh)

    def max_texture_size(self) -> int:
        """Largest 3D texture side (DEFAULT_MAX_DIM until GL is up)."""
        return self.renderer.max_3d if self.renderer.gl is not None else DEFAULT_MAX_DIM

    def memory_status(self) -> dict:
        """Graphics memory for msr_volume.memory_limit: {"free", "total", "driver", "own", "ram_own", "shared",
        "software", "gl"}; free and total are None when the driver does not report them; own / ram_own: what the
        volume shown takes on the graphics card / in the RAM (its data and gradient arrays); "gl" is False
        before GL is up (nothing measured on the graphics card)."""
        status = {"free": None, "total": None, "driver": "", "own": 0, "ram_own": 0, "shared": False,
                  "software": False, "gl": False}
        v = self.volume
        if v is not None:
            status["ram_own"] = int(v.nbytes) + sum(int(c.gradient.nbytes) for c in v.channels
                                                    if getattr(c, "gradient", None) is not None)
        ctx = self.context()
        if self.renderer.gl is None or ctx is None or not ctx.isValid():
            return status
        status["gl"] = True
        self.makeCurrent()
        try:
            status["free"], status["total"], status["driver"] = self.renderer.gpu_memory()
            status["own"] = self.renderer.gpu_bytes()
            status["shared"] = self.renderer.shared_memory()
            status["software"] = self.renderer.software()
        finally:
            self.doneCurrent()
        if (status["driver"] == "AMD" and status["free"] is not None
                and status["free"] + status["own"] < AMD_SHARED_BELOW):   # our own textures do not make it small
            # an AMD processor's graphics (APU): GL_ATI_meminfo reports only the small part of the RAM set
            # aside for it, while textures can use the RAM itself
            status["free"], status["shared"] = None, True
        return status

    def release_textures(self) -> None:
        """Free the volume's textures and the renderer's references to its data; the volume, camera and crop
        stay (the next frame uploads the textures again)."""
        ctx = self.context()
        if self.renderer.gl is not None and ctx is not None and ctx.isValid():
            self.makeCurrent()
            try:
                self.renderer.release_volume()
            finally:
                self.doneCurrent()

    def gl_info(self) -> str:
        """Renderer and OpenGL version, or the error text ("" before GL is initialised)."""
        return self._gl_error or self._info

    def release(self) -> None:
        """Drop the volume and its textures (the file was closed); channels and settings stay."""
        self._cancel_gradients()     # no wait: the thread holds its own references to the data it reads
        self.volume = None
        self._upload_error = self._draw_error = None
        if self.renderer.gl is not None and self.context() is not None and self.context().isValid():
            self.makeCurrent()
            self.renderer.release_volume()
            self.doneCurrent()
        self.update()

    # -- GL -----------------------------------------------------------------------------

    def initializeGL(self) -> None:
        ctx = self.context()
        ctx.aboutToBeDestroyed.connect(self._context_lost)
        self._gl_error = self.renderer.initialize(ctx)
        self._info = self.renderer.info
        self._full_ms = 0.0
        self._draw_error = None
        self.glReady.emit(self._gl_error is None, self._gl_error or self._info)

    def _context_lost(self) -> None:
        """Free the GL resources of a context that goes away (widget deleted or moved to another window)."""
        self.makeCurrent()
        for name in ("_half_fbo", "_frame_fbo"):
            if getattr(self, name) is not None:
                sip.delete(getattr(self, name))
                setattr(self, name, None)
        self._frame_ok = False
        self.renderer.release()
        self.doneCurrent()

    def _fitted(self) -> None:
        """The camera was just fitted: re-fit on resize while its zoom and pan stay as they are.

        The panel edits the zoom (and the rotation) in place; a zoom typed there must not be
        replaced by the next fit.
        """
        self._auto_fit = True
        self._fit_state = (self.camera.zoom, tuple(self.camera.pan))

    def resizeGL(self, w: int, h: int) -> None:
        if self._auto_fit and self._fit_state != (self.camera.zoom, tuple(self.camera.pan)):
            self._auto_fit = False
        if self._auto_fit and self.volume is not None:
            self.camera.fit(self.volume.extent, self.width(), self.height())
            self._fitted()
            self.cameraChanged.emit()

    def compute_lighting(self) -> None:
        """Compute the lighting normals of the lit channels shown now, in the GUI thread (animation frames are lit
        and shadowed like rendered ones; otherwise a GradientThread computes them while the channels are drawn
        unlit), under a wait cursor.  A channel whose normals cannot be computed is drawn unlit (lightNotice says
        why)."""
        volume = self.volume
        missing = self._missing_gradients(volume)
        if not missing:
            return
        self._cancel_gradients()     # it would compute the same normals
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for i in missing:
                vc = volume.channels[i]
                try:
                    channel_gradient(vc)
                except Exception as exc:     # out of memory etc.
                    self.renderer._grad_failed[i] = (id(vc.data), _gradient_note(i, _error_text(exc)))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _missing_gradients(self, volume: Volume | None) -> list[int]:
        """The lit channels shown whose lighting normals are not computed yet (and did not fail)."""
        if volume is None or self.settings.algorithm in PROJECTIONS:
            return []
        failed = {did for did, _ in self.renderer._grad_failed.values()}
        return [i for i in rendered_channels(self.channels, volume)
                if self.channels[i].lit() and volume.channels[i].gradient is None
                and id(volume.channels[i].data) not in failed]

    def _cancel_gradients(self) -> None:
        """Stop the GradientThread after its current slab, without waiting (_GRADIENT_THREADS keeps it until it
        has ended)."""
        th, self._gradient_thread = self._gradient_thread, None
        if th is not None:
            th.cancel()

    def _start_gradients(self, volume: Volume | None) -> None:
        """Lit channels whose lighting normals are missing: compute them in a GradientThread, one at a time;
        the view redraws when it is done (meanwhile those channels are drawn unlit: "Computing the lighting…")."""
        if volume is None or self._gradient_thread is not None or self.renderer.gl is None:
            return
        missing = [volume.channels[i] for i in self._missing_gradients(volume)]
        if not missing:
            return
        th = GradientThread(missing)
        th.finished.connect(lambda th=th: self._gradients_done(th))
        self._gradient_thread = th
        _GRADIENT_THREADS.add(th)
        app = QtWidgets.QApplication.instance()
        if app is not None and not getattr(app, "_msr_gradient_wait", False):
            app._msr_gradient_wait = True
            app.aboutToQuit.connect(wait_gradient_threads)
        th.start()

    def _gradients_done(self, th: GradientThread) -> None:
        _GRADIENT_THREADS.discard(th)
        th.deleteLater()
        if sip.isdeleted(self):
            return
        if self._gradient_thread is th:
            self._gradient_thread = None
        if th.errors and self.volume is not None and not th.cancelled:   # cancelled: its data may be gone (ids reused)
            for i, vc in enumerate(self.volume.channels):
                msg = th.errors.get(id(vc.data))
                if msg:
                    self.renderer._grad_failed[i] = (id(vc.data), _gradient_note(i, msg))
        self.update()

    def _upload(self) -> None:
        t0 = time.perf_counter()
        self.renderer.upload(self.volume)
        dt = (time.perf_counter() - t0) * 1000.0
        if dt > 0.5:
            self.upload_ms = dt

    def paintGL(self) -> None:
        if self._gl_error:
            p = QtGui.QPainter(self)
            p.fillRect(self.rect(), QtGui.QColor(24, 24, 26))
            paint_overlays(p, self.camera, None, self.settings, self.width(), self.height(), self._gl_error)
            p.end()
            return
        size = self.size() * self.devicePixelRatioF()
        w, h = max(size.width(), 1), max(size.height(), 1)
        if self._upload_error is None:
            try:
                self._upload()
            except Exception as exc:   # out of graphics memory etc.: show it instead of the volume
                self._upload_error = f"The volume could not be shown: {exc}"
        volume = None if self._upload_error else self.volume
        fbo = self._frame_fbo
        reuse = (not self._scene_dirty and self._frame_ok and self.crop_edit and volume is not None
                 and self._draw_error is None and fbo is not None and (fbo.width(), fbo.height()) == (w, h)
                 and self._press is None and not self._settle.isActive())
        self._scene_dirty = False
        if reuse:
            self.renderer.blit(fbo.texture(), w, h)
            self.last_pass = "cached"
        elif self._draw_error is None:
            self._frame_ok = False
            try:
                self._draw(volume, w, h)
                if self.last_pass == "full" and volume is not None and self.crop_edit:
                    self._keep_frame(w, h)
            except Exception as exc:   # a shader the driver cannot link etc.: show it, never raise from paintGL
                self._draw_error = f"The 3D view could not draw the volume: {exc}"
        p = QtGui.QPainter(self)
        if self._draw_error is not None:
            volume = None
            p.fillRect(self.rect(), _qcolor(NO_VOLUME_BG))
        paint_overlays(p, self.camera, volume, self.settings, self.width(), self.height(),
                       self._upload_error or self._draw_error or self._message)
        if volume is not None and self.settings.crop_box is not None:
            self._paint_crop(p)
        p.end()

    def _draw(self, volume: Volume | None, w: int, h: int) -> None:
        """Ray cast the frame (w x h device pixels): coarser passes while the view changes, else full quality."""
        interactive = self._press is not None or self._settle.isActive()
        gl = self.renderer.gl
        if self._final_frame and not interactive and volume is not None:
            self.compute_lighting()   # an animation preview frame: lit at once, like a rendered frame
        self._final_frame = self._new_volume = False
        self._start_gradients(volume)
        # gradients and the shadow volume, before any framebuffer of our own is bound (_draw_half); timed apart
        # from the frame (as _upload), so a one-time cost does not send the next interaction to coarse passes
        tp = time.perf_counter()
        self.renderer.prepare(self.channels, self.settings, self.camera, volume,
                              interactive and not self.exact_shadows)
        t0 = time.perf_counter()
        if (t0 - tp) * 1000.0 > 0.5:
            self.prepare_ms = (t0 - tp) * 1000.0
        notice = self.renderer.light_notice() if volume is not None else ""
        if notice != self._light_notice:
            self._light_notice = notice
            QtCore.QTimer.singleShot(0, lambda n=notice: self.lightNotice.emit(n))   # not from inside paintGL
        if interactive and self.preview != "full" and self._full_ms > FAST_FRAME_MS and volume is not None:
            step = INTERACTIVE_STEP if self.preview == "fast" else 1.0
            if self._full_ms > SLOW_FRAME_MS or self.preview == "smooth":
                self._draw_half(volume, w, h, step)
                self.last_pass = "half"
            else:
                self.renderer.draw(self.channels, self.settings, self.camera, volume, w, h, step)
                self.last_pass = "interactive"
            gl.glFinish()
            self.last_frame_ms = (time.perf_counter() - t0) * 1000.0
        else:
            for y0 in range(0, h, STRIP_ROWS):   # strips of separate draw calls, like render_to_image
                self.renderer.draw(self.channels, self.settings, self.camera, volume, w, h,
                                   rows=(y0, min(STRIP_ROWS, h - y0)))
                gl.glFlush()
            gl.glFinish()
            self.last_frame_ms = (time.perf_counter() - t0) * 1000.0
            self.last_pass = "full"
            if volume is not None:
                self._full_ms = self.last_frame_ms

    def _keep_frame(self, w: int, h: int) -> None:
        """Copy the frame just drawn (before the overlays) for repaints of the crop overlay only."""
        fbo = self._frame_fbo
        if fbo is None or fbo.width() != w or fbo.height() != h:
            if fbo is not None:
                sip.delete(fbo)
            fmt = QtGui.QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QtGui.QOpenGLFramebufferObject.NoAttachment)
            fmt.setInternalTextureFormat(GL_RGBA8)
            fbo = self._frame_fbo = QtGui.QOpenGLFramebufferObject(w, h, fmt)
        if not fbo.isValid() or not QtGui.QOpenGLFramebufferObject.hasOpenGLFramebufferBlit():
            return
        rect = QtCore.QRect(0, 0, w, h)
        QtGui.QOpenGLFramebufferObject.blitFramebuffer(fbo, rect, None, rect)   # None: the widget's framebuffer
        QtGui.QOpenGLFramebufferObject.bindDefault()
        self._frame_ok = True

    def update(self, *args) -> None:
        """Draw again, ray casting the volume (_update_overlay redraws only the crop overlay)."""
        self._scene_dirty = True
        super().update(*args)

    def repaint(self, *args) -> None:
        self._scene_dirty = True
        super().repaint(*args)

    def _update_overlay(self) -> None:
        """Draw again where only the crop box's overlay changed: the last frame is reused (an update() still
        pending since the last paint draws the volume again all the same)."""
        super().update()

    def _draw_half(self, volume: Volume, w: int, h: int, step: float = INTERACTIVE_STEP) -> None:
        """Interactive pass at half resolution (ray step *step*) through a framebuffer object, scaled up linearly."""
        hw, hh = max(1, w // 2), max(1, h // 2)
        fbo = self._half_fbo
        if fbo is None or fbo.width() != hw or fbo.height() != hh:
            if fbo is not None:
                sip.delete(fbo)
            fmt = QtGui.QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QtGui.QOpenGLFramebufferObject.NoAttachment)
            fmt.setInternalTextureFormat(GL_RGBA8)
            fbo = self._half_fbo = QtGui.QOpenGLFramebufferObject(hw, hh, fmt)
        if not fbo.isValid() or not fbo.bind():
            raise RuntimeError(f"OpenGL could not create a {hw} x {hh} image")
        try:
            self.renderer.draw(self.channels, self.settings, self.camera, volume, hw, hh, step)
        finally:
            fbo.release()   # back to the widget's framebuffer
        self.renderer.blit(fbo.texture(), w, h)

    def _burst(self) -> None:
        """Coarse passes now, a full-quality pass SETTLE_MS after the last call."""
        self._settle.start()
        self.update()

    # -- crop box ---------------------------------------------------------------------------

    def set_crop_box(self, box: CropBox | None, record: bool = True) -> None:
        """Crop to *box* (None: no crop box); *record*: the box before can be restored with undo_crop."""
        old = self.settings.crop_box
        if box == old:
            return
        if record:
            self._push_crop(old)
        self.settings.crop_box = box
        self._crop_src = (box, self.z_scale)
        if box is None:
            self.set_crop_edit(False)
        self._draw_error = None
        self._burst()
        self.cropChanged.emit(True)

    def full_crop_box(self) -> CropBox | None:
        """The crop box that holds the whole volume (untilted); None without a volume."""
        return CropBox.full(self.volume.extent) if self.volume is not None else None

    def set_crop_edit(self, on: bool) -> None:
        """Show the crop box's handles and take the mouse for them (only while there is a crop box)."""
        on = bool(on and self.settings.crop_box is not None)
        if on == self.crop_edit:
            return
        self.crop_edit = on
        self._crop_hover = None
        self.setMouseTracking(on)
        if self._press is None:
            self.unsetCursor()
        self.cropEditChanged.emit(on)
        self.update()

    def undo_crop(self) -> bool:
        """Back to the crop box before the last change; False if there is none."""
        if not self.crop_history:
            return False
        self._crop_src = self.crop_history.pop()
        box = self.settings.crop_box = self._crop_at(self._crop_src)
        if box is None:
            self.set_crop_edit(False)
        self._burst()
        self.cropChanged.emit(True)
        return True

    def _crop_at(self, entry: tuple[CropBox | None, float]) -> CropBox | None:
        """The box of a (box, z scale) entry at the current z scale."""
        box, k = entry
        return box if box is None or k == self.z_scale else box.z_scaled(self.z_scale / k)

    def _crop_entry(self, box: CropBox | None) -> tuple[CropBox | None, float]:
        """*box* (shown at the current z scale) as an entry: its source if it was derived from one."""
        src = self._crop_src
        if src is not None and self._crop_at(src) == box:
            return src
        return box, self.z_scale

    def _push_crop(self, box: CropBox | None) -> None:
        entry = self._crop_entry(box)
        if not self.crop_history or self.crop_history[-1] != entry:
            self.crop_history.append(entry)
            del self.crop_history[:-CROP_UNDO]

    def _crop_geometry(self) -> CropOverlay | None:
        box = self.settings.crop_box
        if box is None or self.volume is None or not self.volume.channels:
            return None
        return crop_overlay(self.camera, self.volume, box, self.width(), self.height())

    def _crop_hit(self, pos: QtCore.QPointF):
        """What the crop box has under *pos*: ("face", axis, sign), ("inside",) or None."""
        geo = self._crop_geometry()
        if geo is None:
            return None
        best = None
        for axis, sign, x, y, depth, front in geo.handles:
            d = math.hypot(pos.x() - x, pos.y() - y)
            if d <= CROP_HANDLE_HIT:
                key = (not front, d)
                if best is None or key < best[0]:
                    best = (key, ("face", axis, sign))
        if best is not None:
            return best[1]
        if len(geo.hull) >= 3:
            poly = QtGui.QPolygonF([QtCore.QPointF(float(x), float(y)) for x, y in geo.hull])
            if poly.containsPoint(pos, Qt.OddEvenFill):
                return ("inside",)
        return None

    def _face_cursor(self, axis: int, sign: int) -> Qt.CursorShape:
        """A resize cursor along the face normal as the screen shows it."""
        n = np.asarray(self.camera.rotation) @ (self.settings.crop_box.matrix()[:, axis] * sign)
        if math.hypot(n[0], n[1]) < 0.25:
            return Qt.SizeVerCursor
        a = math.degrees(math.atan2(-n[1], n[0])) % 180.0      # screen y points down
        return [Qt.SizeHorCursor, Qt.SizeBDiagCursor, Qt.SizeVerCursor, Qt.SizeFDiagCursor][int(((a + 22.5) % 180) // 45)]

    def _crop_cursor(self, hit, shift: bool) -> None:
        if hit is None:
            self.unsetCursor()
        elif hit[0] == "face":
            self.setCursor(self._face_cursor(hit[1], hit[2]))
        else:
            self.setCursor(Qt.SizeAllCursor if shift else Qt.OpenHandCursor)

    def _update_hover(self, pos: QtCore.QPointF, shift: bool) -> None:
        hit = self._crop_hit(pos)
        hover = (hit, shift)
        if hover != (self._crop_hover, self._crop_shift):
            self._crop_hover, self._crop_shift = hit, shift
            self._crop_cursor(hit, shift)
            self._update_overlay()

    def crop_hint(self) -> str:
        """What the mouse does at the crop box right now (shown in the view while editing)."""
        if self._mode.startswith("crop-"):
            box = self.settings.crop_box
            if box is None:
                return ""
            if self._mode == "crop-face":
                axis = self._crop_drag[1]
                return f"{'xyz'[axis]} size {_um(box.size[axis], self.volume)}"
            if self._mode == "crop-move":
                return "Centre " + ", ".join(_um(v, self.volume) for v in box.center)
            ax, ay, az = box.tilt_deg()
            return f"Tilt x {ax:.1f}°  y {ay:.1f}°  z {az:.1f}°"
        hit = self._crop_hover
        if hit is None:
            return ("Crop box: drag a handle to move that face · drag inside the box to tilt it, "
                    "Shift-drag to move it · outside: turn the view · Ctrl+Z: undo")
        if hit[0] == "face":
            return f"Handle of the {'−+'[hit[2] > 0]}{'xyz'[hit[1]]} face: drag to move this face"
        return "Shift-drag: move the box" if self._crop_shift else "Inside the box: drag to tilt it · Shift-drag to move it"

    def _paint_crop(self, p: QtGui.QPainter) -> None:
        """The crop box over the view: a faint outline, with its handles and a hint while editing."""
        geo = self._crop_geometry()
        if geo is None:
            return
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        edit = self.crop_edit
        dragging = self._mode.startswith("crop-")
        hover = self._crop_hover if not dragging else (("inside",) if self._mode in ("crop-tilt", "crop-move")
                                                       else ("face",) + tuple(self._crop_drag[1:]))
        inside = edit and hover is not None and hover[0] == "inside"
        if inside and len(geo.hull) >= 3:       # the whole box is the target: tint it
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(*CROP_COLOR, 38))
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(float(x), float(y)) for x, y in geo.hull]))
        front_pen = QtGui.QPen(QtGui.QColor(*CROP_COLOR, 235 if edit else 110), 2.2 if inside else 1.4)
        back_pen = QtGui.QPen(QtGui.QColor(*CROP_COLOR, 150 if edit else 60), 1.0, Qt.DashLine)
        for a, b, front in geo.edges:
            if not front and not edit:
                continue
            p.setPen(front_pen if front else back_pen)
            p.drawLine(QtCore.QPointF(*geo.corners[a]), QtCore.QPointF(*geo.corners[b]))
        if edit:
            for axis, sign, x, y, depth, front in sorted(geo.handles, key=lambda t: -t[4]):   # far ones first
                hot = hover is not None and hover[0] == "face" and hover[1] == axis and hover[2] == sign
                r = CROP_HANDLE_R * (1.5 if hot else 1.0)
                color = QtGui.QColor(*AXIS_COLORS["xyz"[axis]])
                if hot:
                    p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255), 2.0))
                    p.setBrush(color)
                elif front:
                    p.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20), 1.2))
                    p.setBrush(color)
                else:
                    p.setPen(QtGui.QPen(color, 1.2))
                    p.setBrush(Qt.NoBrush)
                p.drawEllipse(QtCore.QPointF(x, y), r, r)
                if hot:
                    p.setPen(QtGui.QColor(255, 255, 255))
                    f = QtGui.QFont(p.font())
                    f.setPixelSize(11)
                    f.setBold(True)
                    p.setFont(f)
                    p.drawText(QtCore.QPointF(x + r + 4.0, y - r - 2.0), f"{'−+'[sign > 0]}{'xyz'[axis]}")
            _paint_hint(p, self.crop_hint(), self.width())
        p.restore()

    # -- mouse and keys -------------------------------------------------------------------

    def mousePressEvent(self, ev) -> None:
        if ev.button() not in (Qt.LeftButton, Qt.MiddleButton) or self.volume is None or self._press is not None:
            super().mousePressEvent(ev)
            return
        self._press = QtCore.QPointF(ev.localPos())
        self._press_camera = self.camera.copy()
        hit = self._crop_hit(self._press) if self.crop_edit and ev.button() == Qt.LeftButton else None
        if hit is not None:
            self._crop_press_box = self.settings.crop_box
            self._crop_drag = hit
            self._crop_started = hit[0] == "face"       # a tilt / move starts after CROP_DRAG_START pixels
            if hit[0] == "face":
                self._mode = "crop-face"
                self.setCursor(self._face_cursor(hit[1], hit[2]))
            elif ev.modifiers() & Qt.ShiftModifier:
                self._mode = "crop-move"
                self.setCursor(Qt.SizeAllCursor)
            else:
                self._mode = "crop-tilt"
                self.setCursor(Qt.ClosedHandCursor)
            self.update()
            ev.accept()
            return
        self._mode = ("pan" if ev.button() == Qt.MiddleButton or ev.modifiers() & Qt.ShiftModifier
                      else "rotate")
        self._auto_fit = False
        self.setCursor(Qt.ClosedHandCursor if self._mode == "pan" else Qt.SizeAllCursor)
        ev.accept()

    def mouseMoveEvent(self, ev) -> None:
        if self._press is None or self.volume is None:
            if self.crop_edit and self.volume is not None and self._press is None:
                self._update_hover(ev.localPos(), bool(ev.modifiers() & Qt.ShiftModifier))
                ev.accept()
                return
            super().mouseMoveEvent(ev)
            return
        d = ev.localPos() - self._press
        dx, dy = d.x(), d.y()
        start = self._press_camera
        if self._mode.startswith("crop-"):
            box = self._crop_press_box
            if box is None:
                return
            if not self._crop_started:
                if math.hypot(dx, dy) < CROP_DRAG_START:
                    return
                self._crop_started = True
            if dx == 0.0 and dy == 0.0:
                pass   # a click: the box as it was (a drag of 0 would still round its rotation)
            elif self._mode == "crop-face":
                _, axis, sign = self._crop_drag
                box = crop_face_drag(box, start, self.volume.extent, self.width(), self.height(), axis, sign, dx, dy)
            elif self._mode == "crop-move":
                box = crop_move(box, start, self.volume.extent, self.width(), self.height(), dx, dy)
            else:
                if ev.modifiers() & (Qt.AltModifier | Qt.ControlModifier):   # one axis only
                    if abs(dx) > abs(dy):
                        dy = 0.0
                    else:
                        dx = 0.0
                box = crop_tilt(box, dx, dy, start)
            self.settings.crop_box = box
            self.cropChanged.emit(False)
            self.update()
            ev.accept()
            return
        if self._mode == "rotate":
            if ev.modifiers() & (Qt.AltModifier | Qt.ControlModifier):   # one axis only
                if abs(dx) > abs(dy):
                    dy = 0.0
                else:
                    dx = 0.0
            cam = start.copy()
            cam.rotate_by(-ROT_SPEED * dx, ROT_SPEED * dy)
            self.camera.rotation = cam.rotation
        else:
            mu0 = Camera.base_um_per_px(self.volume.extent, self.width(), self.height())
            self.camera.pan = (start.pan[0] + dx * mu0, start.pan[1] + dy * mu0)
        self.update()
        ev.accept()

    def mouseReleaseEvent(self, ev) -> None:
        if self._press is None or ev.button() not in (Qt.LeftButton, Qt.MiddleButton):
            super().mouseReleaseEvent(ev)
            return
        self.mouseMoveEvent(ev)
        crop = self._mode.startswith("crop-")
        if crop and self.settings.crop_box != self._crop_press_box:
            self._push_crop(self._crop_press_box)
            self._crop_src = (self.settings.crop_box, self.z_scale)
        self._press = self._press_camera = None
        self._mode, self._crop_drag, self._crop_press_box = "rotate", None, None
        self.unsetCursor()
        self._burst()
        if crop:
            self.cropChanged.emit(True)
            self._crop_hover = None
            if self.crop_edit:
                self._update_hover(ev.localPos(), bool(ev.modifiers() & Qt.ShiftModifier))
        else:
            self.cameraChanged.emit()

    def leaveEvent(self, ev) -> None:
        if self._crop_hover is not None and self._press is None:
            self._crop_hover = None
            self.unsetCursor()
            self._update_overlay()
        super().leaveEvent(ev)

    def wheelEvent(self, ev) -> None:
        steps = ev.angleDelta().y() / 120.0
        if self.volume is None or not steps:
            super().wheelEvent(ev)
            return
        pos = ev.posF()
        self.camera.zoom_about(pos.x(), pos.y(), WHEEL_STEP ** steps, self.volume.extent, self.width(), self.height())
        self._auto_fit = False
        self._burst()
        self.cameraChanged.emit()
        ev.accept()

    def _handles(self, ev) -> bool:
        mods = ev.modifiers() & ~(Qt.ShiftModifier | Qt.KeypadModifier)
        return ev.key() in self._KEYS and not mods

    def event(self, ev) -> bool:
        # keep the main window's single-key shortcuts (F, ...) from taking our keys while we have focus
        if ev.type() == QtCore.QEvent.ShortcutOverride and (
                self._handles(ev) or (self.crop_edit and (ev.matches(QtGui.QKeySequence.Undo)
                                                          or ev.key() == Qt.Key_Escape))):
            ev.accept()
            return True
        return super().event(ev)

    def keyReleaseEvent(self, ev) -> None:
        if self.crop_edit and ev.key() == Qt.Key_Shift and self._press is None:
            self._update_hover(QtCore.QPointF(self.mapFromGlobal(QtGui.QCursor.pos())), False)
        super().keyReleaseEvent(ev)

    def keyPressEvent(self, ev) -> None:
        if self.crop_edit and ev.matches(QtGui.QKeySequence.Undo):
            if self._press is None:   # not during a drag: its release records the box it started from
                self.undo_crop()
            ev.accept()
            return
        if self.crop_edit and ev.key() == Qt.Key_Escape:
            self.set_crop_edit(False)
            ev.accept()
            return
        if self.crop_edit and ev.key() == Qt.Key_Shift and self._press is None:
            self._update_hover(QtCore.QPointF(self.mapFromGlobal(QtGui.QCursor.pos())), True)
        if not self._handles(ev) or self.volume is None:
            super().keyPressEvent(ev)
            return
        key, step = ev.key(), (1.0 if ev.modifiers() & Qt.ShiftModifier else 5.0)
        if key in (Qt.Key_R, Qt.Key_Home):
            self.set_preset("3D")
        elif key == Qt.Key_F:
            self.set_preset("fit")
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            # like a drag in the arrow's direction: the front follows
            ax = {Qt.Key_Left: step, Qt.Key_Right: -step}.get(key, 0.0)
            ay = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(key, 0.0)
            self.camera.rotate_by(ax, ay)
            self._auto_fit = False
            self._burst()
            self.cameraChanged.emit()
        else:
            factor = 1.0 / WHEEL_STEP if key == Qt.Key_Minus else WHEEL_STEP
            self.camera.zoom_about(self.width() / 2.0, self.height() / 2.0, factor, self.volume.extent,
                                   self.width(), self.height())
            self._auto_fit = False
            self._burst()
            self.cameraChanged.emit()
        ev.accept()


# -----------------------------------------------------------------------------
# loading
# -----------------------------------------------------------------------------

_GRADIENT_THREADS: set = set()     # running GradientThreads, also cancelled ones (no Qt parent: a view may go away
                                   # before they end, and a running QThread must not be destroyed)


class GradientThread(QtCore.QThread):
    """msr_volume.channel_gradient of some channels in the background (lighting normals; never touches GL).
    errors: id(channel data) -> message, for channels that could not be computed (e.g. out of memory).
    cancel() stops it before the next slab of a channel (msr_volume.set_gradient_cancel)."""

    def __init__(self, channels: list):
        super().__init__()
        self.channels = list(channels)
        self.errors: dict[int, str] = {}
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        set_gradient_cancel(lambda: self.cancelled)
        try:
            for vc in self.channels:
                if self.cancelled:
                    break
                try:
                    channel_gradient(vc)
                except InterruptedError:     # cancel(): the channel stays without normals
                    break
                except Exception as exc:     # drawn unlit; VolumeView passes the reason to the renderer's notice
                    self.errors[id(vc.data)] = _error_text(exc)
        finally:
            set_gradient_cancel(None)
            self.channels = []


def wait_gradient_threads(ms: int = 30000) -> None:
    """Cancel the running GradientThreads and wait until they have stopped (before the application quits: a
    running QThread must not be destroyed)."""
    threads = list(_GRADIENT_THREADS)
    for t in threads:
        t.cancel()
    for t in threads:
        t.wait(ms)


class VolumeLoadThread(QtCore.QThread):
    """msr_volume.load_volume in the background (no GL here: the view uploads in the GUI thread)."""

    progress = QtCore.pyqtSignal(int, int)    # planes read, planes in total
    done = QtCore.pyqtSignal(object)          # Volume, or None when cancelled
    failed = QtCore.pyqtSignal(str)           # "ExceptionType: message"

    def __init__(self, sources: list, index: tuple, *, max_dim: int = DEFAULT_MAX_DIM, budget: int = DEFAULT_BUDGET,
                 factor: tuple[int, int, int] | None = None, key=None, reverse_z: bool = False,
                 limit_bytes: int | None = None, limit_why: str = "", bricks: bool = False, parent=None):
        super().__init__(parent)
        self.sources, self.index = list(sources), tuple(index)
        self.max_dim, self.budget, self.factor = max_dim, budget, factor
        self.bricks = bool(bricks)     # channels larger than max_dim per side as bricks (msr_volume.load_volume)
        self.limit_bytes, self.limit_why = limit_bytes, limit_why   # memory limit (msr_volume.memory_limit)
        self.reverse_z = bool(reverse_z)   # planes last to first (Flip upward scans)
        self.key = key                 # the caller's identifier of this load
        self._cancel = False
        self._last_emit = 0.0

    def cancel(self) -> None:
        self._cancel = True

    def _progress(self, done: int, total: int) -> None:
        now = time.monotonic()
        if done >= total or now - self._last_emit > 0.05:
            self._last_emit = now
            self.progress.emit(done, total)

    def run(self) -> None:
        try:
            volume = load_volume(self.sources, self.index, max_dim=self.max_dim, budget=self.budget,
                                 factor=self.factor, progress=self._progress, cancelled=lambda: self._cancel,
                                 reverse_z=self.reverse_z, limit_bytes=self.limit_bytes, limit_why=self.limit_why,
                                 bricks=self.bricks)
            self.done.emit(None if self._cancel else volume)
        except InterruptedError:
            self.done.emit(None)
        except Exception as exc:  # shown by the caller
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.sources = []      # frozen mosaics hold a plane cache: let it go
