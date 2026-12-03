# SPDX-License-Identifier: MIT AND BSD-2-Clause
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE). Portions derived from 3Dscript,
# Copyright (c) 2016, Benjamin Schmid (BSD 2-Clause License, see THIRD_PARTY_NOTICES.md).
"""
msr_animation.py -- the 3Dscript animation language (parser, evaluator, editor support; no Qt).

A Python port of the animation language of the Fiji plugin 3Dscript (B. Schmid et al., "3Dscript:
animating 3D/4D microscopy data using a natural-language-based syntax", Nature Methods 16:278-280,
2019; https://github.com/bene51/3Dscript): Preprocessor, Interpreter, Lexer, Keyword, KeywordFactory,
Animator, the *Animation classes, CombinedTransform, Autocompletion, AnimationCompletionProvider and
the recording providers.  Valid 3Dscript scripts give the same per-frame values as 3Dscript 0.2.4
(checked against the original Java classes).

Portions are derived from 3Dscript, Copyright (c) 2016, Benjamin Schmid, under the BSD 2-Clause
License; see THIRD_PARTY_NOTICES.md for the full license text.

What this module offers
-----------------------
* parse(text) -> Program: errors / warnings (ScriptError: line, column, "Expected ..."),
  Program.frame_count, Program.evaluate(frame, initial, center) -> State,
  Program.evaluator(initial, center) for scrubbing, Program.evaluate_all(...).
* State: transform (4x4, 3Dscript convention), channels (dicts with 3Dscript property names),
  globals (dict); decompose(M, center) -> (R, scale, translation) like CombinedTransform.
* complete(text, caret, ...) -> [Completion] (3Dscript's offers, filtered by the typed prefix),
  diagnostics(text) / line_errors(text), highlight(text) -> [Span].
* record_transformation / record_contrast / record_cropping / record_transition: the text of
  3Dscript's Record menu; record_view / record_motion: Record > Key frame of this viewer (a view,
  then a direct motion from the script's last view to the next one).
* EXAMPLES: (title, text) pairs from the 3Dscript gallery and wiki.

Conventions (as 3Dscript)
-------------------------
* View space: x right, y down, the viewer looks along +z.  The transform of a frame is
  M = A_n ... A_2 A_1 for the transform lines in script order (line 1 innermost, later lines act
  in screen space), starting from the identity at every frame.  Rotations and zooms are about the
  rotation centre c (calibrated units, given by the caller, 3Dscript: the volume centre);
  translations are in calibrated units along the screen axes.
* Frames 0 .. T where T is the largest "to" frame: frame_count = T + 1.
* Channel numbers are 1-based in the text, 0-based in State.channels.
* Colours 0..255, bounding boxes in voxel indices of the source data, front/back clipping in
  3Dscript's units (about input voxels along the view ray, relative to the volume centre),
  rendering algorithm 0 independent / 1 combined / -1 maximum intensity (-2 minimum / -3 mean intensity:
  not in 3Dscript), timepoint 1-based.

Deliberate differences from 3Dscript (leniency that cannot change a valid script):
several blanks wherever one is required, a blank before "(" is optional, end-of-line "//"
comments, "all channels" without the apostrophe, an explicit "linear" transition, ".5" and "5."
numbers, "reset transform", the old global "change front clipping to ..." forms (applied to all
channels, with a warning), only a line that is exactly "script" starts a macro block (the word in
a comment does not), several functions per block, all errors at once with document line numbers,
"Expected ..." lists every alternative where 3Dscript says "Expected empty options".
Macros run in a small, safe interpreter for the numeric subset of the ImageJ macro language
(never Python eval); results are rounded like 3Dscript's d2s(value, 5).

Limits (the editor parses on every keystroke and evaluates in the GUI thread; stricter than
3Dscript): frame numbers -MAX_FRAME .. MAX_FRAME (100000), animation lines of at most MAX_LINE
(1000) characters, at most 64 levels of nested blocks / parentheses / prefix operators in a
function; one macro value takes at most 2,000,000 loop iterations and function calls and 200
nested calls, and the macros of one frame at most 3 s in all.
parse, complete, highlight, diagnostics, line_errors, undefined_macros and continue_list never
raise; evaluation raises AnimationError only.
"""

from __future__ import annotations

import bisect
import math
import re
import struct
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Sequence

import numpy as np

# ---------------------------------------------------------------------------------------------
# keyword tables (3Dscript's Keyword.GeneralKeyword, Keyword.Transition and KeywordFactory)
# ---------------------------------------------------------------------------------------------

FROM_FRAME = "From frame"
TO_FRAME = "to frame"
AT_FRAME = "At frame"
ROTATE = "rotate by"
DEGREES = "degrees"
AROUND = "around"
TRANSLATE = "translate"
BY = "by"
ZOOM = "zoom by a factor of"
RESET = "reset transformation"
CHANGE = "change"
CHANNEL = "channel"
ALL_CHANNELS = "all channels'"
TO = "to"
HORIZONTALLY = "horizontally"
VERTICALLY = "vertically"
TRANSLATE_BY_TRIPLE = "by (X, Y, Z)"

ACTIONS = (ROTATE, TRANSLATE, ZOOM, RESET, CHANGE)

# Robustness limits (the editor parses on every keystroke and evaluates in the GUI thread).
# Frame numbers: 3Dscript takes any int; 100000 frames are 67 minutes at 25 fps (the 3Dscript
# gallery uses at most 600), so a larger number is a typo, not an animation.
MAX_FRAME = 100_000
# An animation line (header + '-' line, without the comment) longer than this is an error:
# 3Dscript lines have less than 200 characters, and the parse of a line is repeated for every
# '-' line below a header.
MAX_LINE = 1000


def _f32(x: float) -> float:
    """x rounded to float32, as Java's float literals."""
    return struct.unpack("f", struct.pack("f", x))[0]


# name -> cubic-bezier control points (x1, y1, x2, y2), in 3Dscript's order (Keyword.Transition)
TRANSITIONS: dict[str, tuple[float, float, float, float]] = {
    "(none)": (0.0, 0.0, 1.0, 1.0),
    "linear": (0.0, 0.0, 1.0, 1.0),
    "ease-in-out": (_f32(0.42), 0.0, _f32(0.58), 1.0),
    "ease-in": (_f32(0.42), 0.0, 1.0, 1.0),
    "ease-out": (0.0, 0.0, _f32(0.58), 1.0),
    "ease": (_f32(0.25), _f32(0.1), _f32(0.25), 1.0),
}
LINEAR = TRANSITIONS["linear"]

# per-channel state slots, in the order of 3Dscript's ExtendedRenderingState
_CH_SLOTS: tuple[tuple[str, int], ...] = (
    ("min intensity", -1), ("max intensity", -1), ("intensity gamma", -1),
    ("min alpha", -1), ("max alpha", -1), ("alpha gamma", -1), ("weight", -1),
    ("color", 0), ("color", 1), ("color", 2),
    ("bounding box min x", -1), ("bounding box min y", -1), ("bounding box min z", -1),
    ("bounding box max x", -1), ("bounding box max y", -1), ("bounding box max z", -1),
    ("front clipping", -1), ("back clipping", -1), ("lighting", -1), ("object light", -1),
    ("diffuse light", -1), ("specular light", -1), ("shininess", -1), ("lookup table", -1),
)
# global state slots, in the order of ExtendedRenderingState
_GL_SLOTS: tuple[tuple[str, int], ...] = (
    ("background color", 0), ("background color", 1), ("background color", 2),
    ("timepoint", -1), ("rendering algorithm", -1), ("scalebar visibility", -1),
    ("scalebar color", 0), ("scalebar color", 1), ("scalebar color", 2),
    ("scalebar length", -1), ("scalebar width", -1), ("scalebar position", -1),
    ("scalebar offset", -1), ("bounding box visibility", -1),
    ("bounding box color", 0), ("bounding box color", 1), ("bounding box color", 2),
    ("bounding box width", -1),
)
CHANNEL_KEYS: tuple[str, ...] = tuple(dict.fromkeys(k for k, _ in _CH_SLOTS))
GLOBAL_KEYS: tuple[str, ...] = tuple(dict.fromkeys(k for k, _ in _GL_SLOTS))


def _slot(slots: tuple[tuple[str, int], ...], key: str, comp: int = -1) -> int:
    return slots.index((key, comp))


# named values; the dict order is 3Dscript's completion order (Java HashMap order)
COLORS: dict[str, tuple[float, ...]] = {
    "red": (255.0, 0.0, 0.0), "magenta": (255.0, 0.0, 255.0), "green": (0.0, 255.0, 0.0),
    "blue": (0.0, 0.0, 255.0), "white": (255.0, 255.0, 255.0), "yellow": (255.0, 255.0, 0.0),
    "cyan": (0.0, 255.0, 255.0),
}
_ON_OFF = {"off": (0.0,), "on": (1.0,)}
_LUT_MODES = {"fixed channel color": (0.0,), "image lookup table": (1.0,)}
_ALGORITHMS = {"independent transparency": (0.0,), "maximum intensity": (-1.0,),
               "combined transparency": (1.0,),
               # not in 3Dscript (whose negative values all mean maximum intensity): -2 minimum, -3 mean
               "minimum intensity": (-2.0,), "mean intensity": (-3.0,)}
# 3Dscript's Scalebar.Position names; index = ordinal (the value of "scalebar position")
SCALEBAR_POSITIONS = (
    "object - lower left front", "object - lower right front", "object - upper left front",
    "object - upper right front", "object - lower left back", "object - lower right back",
    "object - upper left back", "object - upper right back", "view - lower left",
    "view - lower right", "view - upper left", "view - upper right",
)
_POSITION_ORDER = (7, 10, 9, 11, 2, 8, 3, 5, 6, 1, 4, 0)   # completion order (HashMap)
_POSITIONS = {SCALEBAR_POSITIONS[i]: (float(i),) for i in _POSITION_ORDER}
RENDERING_ALGORITHMS = {"independent transparency": 0.0, "combined transparency": 1.0,
                        "maximum intensity": -1.0, "minimum intensity": -2.0, "mean intensity": -3.0}


@dataclass(frozen=True)
class Property:
    """A property of 'change' (3Dscript's ChannelKeyword / NonChannelKeyword)."""

    keyword: str
    descriptions: tuple[str, ...]
    slots: tuple[int, ...]
    named: dict[str, tuple[float, ...]] | None
    is_channel: bool
    help: str


def _cp(keyword, descs, keys, named, help_):
    return Property(keyword, tuple(descs), tuple(_slot(_CH_SLOTS, *k) for k in keys), named, True, help_)


def _gp(keyword, descs, keys, named, help_):
    return Property(keyword, tuple(descs), tuple(_slot(_GL_SLOTS, *k) for k in keys), named, False, help_)


_RGB = (("color", 0), ("color", 1), ("color", 2))
CHANNEL_PROPERTIES: tuple[Property, ...] = (
    _cp("min intensity", ["<min>"], [("min intensity", -1)], None,
        "Display minimum of the colour transfer function (raw data value)."),
    _cp("max intensity", ["<max>"], [("max intensity", -1)], None,
        "Display maximum of the colour transfer function (raw data value)."),
    _cp("intensity gamma", ["<gamma>"], [("intensity gamma", -1)], None,
        "Gamma of the colour transfer function (1 = linear)."),
    _cp("min alpha", ["<min>"], [("min alpha", -1)], None,
        "Data value below which the channel is fully transparent."),
    _cp("max alpha", ["<max>"], [("max alpha", -1)], None,
        "Data value above which the channel is fully opaque."),
    _cp("alpha gamma", ["<gamma>"], [("alpha gamma", -1)], None,
        "Gamma of the opacity transfer function (default 2)."),
    _cp("intensity", ["<min>", "<max>", "<gamma>"],
        [("min intensity", -1), ("max intensity", -1), ("intensity gamma", -1)], None,
        "Colour transfer function: (min, max, gamma)."),
    _cp("alpha", ["<min>", "<max>", "<gamma>"],
        [("min alpha", -1), ("max alpha", -1), ("alpha gamma", -1)], None,
        "Opacity transfer function: (min, max, gamma)."),
    _cp("color", ["<red>", "<green>", "<blue>"], list(_RGB), COLORS,
        "Channel colour, (red, green, blue) 0..255, or a colour name."),
    _cp("lookup table", ["<LUT mode>"], [("lookup table", -1)], _LUT_MODES,
        "0 = fixed channel color, 1 = the channel's lookup table."),
    _cp("weight", ["<weight>"], [("weight", -1)], None,
        "Contribution of the channel (0 = hidden, 1 = full)."),
    _cp("lighting", ["<on/off>"], [("lighting", -1)], _ON_OFF,
        "Lighting on (1) or off (0); in between blends."),
    _cp("object light", ["<weight>"], [("object light", -1)], None, "Object light weight (default 1)."),
    _cp("diffuse light", ["<weight>"], [("diffuse light", -1)], None, "Diffuse light weight (default 0)."),
    _cp("specular light", ["<weight>"], [("specular light", -1)], None, "Specular light weight (default 0)."),
    _cp("shininess", ["<shininess>"], [("shininess", -1)], None, "Specular shininess (default 5)."),
    _cp("light", ["<object>", "<diffuse>", "<specular>", "<shininess>"],
        [("object light", -1), ("diffuse light", -1), ("specular light", -1), ("shininess", -1)], None,
        "Light: (object, diffuse, specular, shininess)."),
    _cp("bounding box min x", ["<x>"], [("bounding box min x", -1)], None, "Crop: first voxel column."),
    _cp("bounding box min y", ["<y>"], [("bounding box min y", -1)], None, "Crop: first voxel row."),
    _cp("bounding box min z", ["<z>"], [("bounding box min z", -1)], None, "Crop: first plane."),
    _cp("bounding box max x", ["<x>"], [("bounding box max x", -1)], None, "Crop: end voxel column (width = all)."),
    _cp("bounding box max y", ["<y>"], [("bounding box max y", -1)], None, "Crop: end voxel row (height = all)."),
    _cp("bounding box max z", ["<z>"], [("bounding box max z", -1)], None, "Crop: end plane (depth = all)."),
    _cp("bounding box x", ["<xmin>", "<xmax>"], [("bounding box min x", -1), ("bounding box max x", -1)],
        None, "Crop in x: (min, max) voxel columns."),
    _cp("bounding box y", ["<ymin>", "<ymax>"], [("bounding box min y", -1), ("bounding box max y", -1)],
        None, "Crop in y: (min, max) voxel rows."),
    _cp("bounding box z", ["<zmin>", "<zmax>"], [("bounding box min z", -1), ("bounding box max z", -1)],
        None, "Crop in z: (min, max) planes."),
    _cp("front clipping", ["<front>"], [("front clipping", -1)], None,
        "Front clipping: depth along the view ray from the volume centre (about voxels; negative = "
        "towards the viewer)."),
    _cp("back clipping", ["<back>"], [("back clipping", -1)], None,
        "Back clipping: depth along the view ray from the volume centre (about voxels)."),
    _cp("front/back clipping", ["<front>", "<back>"], [("front clipping", -1), ("back clipping", -1)], None,
        "Front and back clipping: (front, back)."),
)
GLOBAL_PROPERTIES: tuple[Property, ...] = (
    _gp("background color", ["<red>", "<green>", "<blue>"],
        [("background color", 0), ("background color", 1), ("background color", 2)], COLORS,
        "Background colour, (red, green, blue) 0..255, or a colour name."),
    _gp("timepoint", ["<timepoint>"], [("timepoint", -1)], None,
        "Time point (1-based; rounded and clamped when rendered)."),
    _gp("rendering algorithm", ["<algorithm>"], [("rendering algorithm", -1)], _ALGORITHMS,
        "0 = independent transparency, 1 = combined transparency, -1 = maximum intensity "
        "(-2 = minimum, -3 = mean intensity: not in 3Dscript)."),
    _gp("scalebar visibility", ["<on/off>"], [("scalebar visibility", -1)], _ON_OFF, "Show the scale bar."),
    _gp("scalebar length", ["<length>"], [("scalebar length", -1)], None, "Scale bar length (calibrated units)."),
    _gp("scalebar color", ["<red>", "<green>", "<blue>"],
        [("scalebar color", 0), ("scalebar color", 1), ("scalebar color", 2)], COLORS,
        "Scale bar colour, (red, green, blue) 0..255, or a colour name."),
    _gp("scalebar width", ["<width>"], [("scalebar width", -1)], None, "Scale bar line width (pixels)."),
    _gp("scalebar position", ["<position>"], [("scalebar position", -1)], _POSITIONS,
        "Scale bar position (0..11 or a name)."),
    _gp("scalebar offset", ["<offset>"], [("scalebar offset", -1)], None, "Scale bar offset from the corner."),
    _gp("bounding box visibility", ["<on/off>"], [("bounding box visibility", -1)], _ON_OFF,
        "Show the bounding box."),
    _gp("bounding box color", ["<red>", "<green>", "<blue>"],
        [("bounding box color", 0), ("bounding box color", 1), ("bounding box color", 2)], COLORS,
        "Bounding box colour, (red, green, blue) 0..255, or a colour name."),
    _gp("bounding box width", ["<width>"], [("bounding box width", -1)], None, "Bounding box line width."),
)

KEYWORD_HELP: dict[str, str] = {
    FROM_FRAME: "From frame A to frame B: the action runs from frame A to frame B.",
    AT_FRAME: "At frame N: the action happens at frame N.",
    TO_FRAME: "End frame of the range.",
    ROTATE: "rotate by <degrees> degrees horizontally | vertically | around (x, y, z)",
    DEGREES: "Angle unit.",
    HORIZONTALLY: "About the vertical screen axis (0, 1, 0).",
    VERTICALLY: "About the horizontal screen axis (1, 0, 0).",
    AROUND: "About an arbitrary axis (x, y, z) in screen coordinates.",
    TRANSLATE: "translate horizontally by <dx> | vertically by <dy> | by (<dx>, <dy>, <dz>) "
               "(calibrated units along the screen axes)",
    TRANSLATE_BY_TRIPLE: "Translate by (dx, dy, dz) in calibrated units along the screen axes.",
    BY: "",
    ZOOM: "zoom by a factor of <zoom> (about the rotation centre)",
    RESET: "Removes all transformations of the lines above (from this frame on).",
    CHANGE: "change channel N <property> | all channels' <property> | <global property> to <value>",
    CHANNEL: "change one channel: channel <number> <property>",
    ALL_CHANNELS: "change every channel",
    TO: "",
    "(none)": "No transition (linear).",
    "linear": "Constant speed.",
    "ease-in-out": "Starts and ends slowly.",
    "ease-in": "Starts slowly.",
    "ease-out": "Ends slowly.",
    "ease": "Starts fast, ends slowly.",
}
for _p in CHANNEL_PROPERTIES + GLOBAL_PROPERTIES:
    KEYWORD_HELP[_p.keyword] = _p.help
del _p

_ALL_CHANNELS_ALIASES = ("all channels'", "all channels’", "all channels")
_RESET_ALIASES = (RESET, "reset transform")
_LEGACY_GLOBAL = {"bounding box min x", "bounding box min y", "bounding box min z", "bounding box max x",
                  "bounding box max y", "bounding box max z", "bounding box x", "bounding box y",
                  "bounding box z", "front clipping", "back clipping", "front/back clipping"}

# ---------------------------------------------------------------------------------------------
# public data types
# ---------------------------------------------------------------------------------------------


@dataclass
class ScriptError:
    """A problem in the script text; str() gives 3Dscript's 'In line N: Expected ...'."""

    line: int              # 1-based line of the document
    column: int            # 0-based column in that line
    message: str
    start: int             # document offsets of the range to underline
    end: int
    severity: str = "error"   # "error" or "warning"

    def __str__(self) -> str:
        return f"In line {self.line}: {self.message}"


class AnimationError(Exception):
    """A run-time error (macro failure, channel out of range); line is 1-based (0 = unknown)."""

    def __init__(self, message: str, line: int = 0):
        super().__init__(f"In line {line}: {message}" if line else message)
        self.message = message
        self.line = line


@dataclass
class State:
    """The rendering state of one frame (3Dscript's ExtendedRenderingState).

    transform: 4x4 float64, maps calibrated data coordinates to view coordinates (x right,
    y down, looking along +z).  channels: one dict per channel with the keys CHANNEL_KEYS ("color"
    is an (r, g, b) tuple, 0..255); unknown keys of the initial state are passed through.
    globals: dict with the keys GLOBAL_KEYS (colours as tuples).
    """

    frame: int = 0
    transform: np.ndarray = field(default_factory=lambda: np.eye(4))
    channels: list[dict[str, Any]] = field(default_factory=list)
    globals: dict[str, Any] = field(default_factory=dict)

    def copy(self) -> "State":
        return State(self.frame, self.transform.copy(), [dict(c) for c in self.channels], dict(self.globals))


@dataclass
class Completion:
    """One completion offer: replace document[replace_start:replace_end] with insert_text.

    placeholders: (start, end) ranges inside insert_text ('<...>' fields) in order; select the
    first so typing overwrites it (Tab moves to the next).  kind: "keyword", "value", "template",
    "channel", "transition" or "macro".
    """

    label: str
    insert_text: str
    replace_start: int
    replace_end: int
    kind: str
    placeholders: list[tuple[int, int]] = field(default_factory=list)
    description: str = ""


@dataclass
class Span:
    """A highlighting span (document offsets).  kind: keyword, number, macro, value, transition,
    comment, script, error, warning."""

    start: int
    end: int
    kind: str


def default_channel(shape: Sequence[int] | None = None, display: tuple[float, float] = (0.0, 255.0),
                    color: Sequence[float] = (255.0, 255.0, 255.0), use_lut: bool = False) -> dict[str, Any]:
    """3Dscript's default channel state (Renderer3D.makeDefaultRenderingState).

    shape = (W, H, D) source voxels (bounding box max, clipping +-0.5 * diagonal); None leaves
    those NaN.
    """
    if shape is None:
        w = h = d = diag = math.nan
    else:
        w, h, d = (float(v) for v in shape)
        diag = 0.5 * math.sqrt(w * w + h * h + d * d)
    lo, hi = (float(v) for v in display)
    return {
        "min intensity": lo, "max intensity": hi, "intensity gamma": 1.0,
        "min alpha": lo, "max alpha": hi, "alpha gamma": 2.0, "weight": 1.0,
        "color": tuple(float(v) for v in color),
        "bounding box min x": 0.0, "bounding box min y": 0.0, "bounding box min z": 0.0,
        "bounding box max x": w, "bounding box max y": h, "bounding box max z": d,
        "front clipping": -diag, "back clipping": diag, "lighting": 0.0, "object light": 1.0,
        "diffuse light": 0.0, "specular light": 0.0, "shininess": 5.0,
        "lookup table": 1.0 if use_lut else 0.0,
    }


def default_globals(timepoint: float = 1.0) -> dict[str, Any]:
    """3Dscript's default global state."""
    return {
        "background color": (0.0, 0.0, 0.0), "timepoint": float(timepoint), "rendering algorithm": 0.0,
        "scalebar visibility": 1.0, "scalebar color": (255.0, 255.0, 255.0), "scalebar length": 100.0,
        "scalebar width": 2.0, "scalebar position": 8.0, "scalebar offset": 10.0,
        "bounding box visibility": 1.0, "bounding box color": (128.0, 128.0, 128.0),
        "bounding box width": 1.0,
    }


def initial_state(n_channels: int, shape: Sequence[int] | None = None,
                  channels: Sequence[dict[str, Any]] | None = None,
                  globals_: dict[str, Any] | None = None) -> State:
    """A State with defaults, overridden by the given (partial) channel and global dicts."""
    chans = []
    for c in range(n_channels):
        d = default_channel(shape)
        if channels is not None and c < len(channels):
            d.update(channels[c])
        chans.append(d)
    g = default_globals()
    if globals_:
        g.update(globals_)
    return State(0, np.eye(4), chans, g)


# ---------------------------------------------------------------------------------------------
# number formatting as in Java
# ---------------------------------------------------------------------------------------------


def _java_double(x: float) -> str:
    """Java's Double.toString (JDK >= 19: shortest digits)."""
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "-0.0" if math.copysign(1.0, x) < 0 else "0.0"
    x = float(x)
    if 1e-3 <= abs(x) < 1e7:
        s = repr(x)
        return s if "." in s else s + ".0"
    tup = Decimal(repr(abs(x))).normalize().as_tuple()
    ds = "".join(str(d) for d in tup.digits)
    e10 = tup.exponent + len(ds) - 1
    return f"{'-' if x < 0 else ''}{ds[0]}.{ds[1:] or '0'}E{e10}"


def _ij_d2s(x: float, places: int) -> float:
    """parseDouble(IJ.d2s(x, places)): DecimalFormat HALF_EVEN on the binary value."""
    if math.isnan(x) or math.isinf(x):
        return x
    places = max(0, min(9, int(places)))
    if places >= 3 and abs(x) == float(f"5e-{places + 1}"):
        return math.copysign(0.0, x)       # DigitList quirk: "5.0E-6" -> 0.00000
    return float(f"{x:.{places}f}")


def _fmt1(x: float) -> str:
    """Java DecimalFormat('##0.0') (Locale.US)."""
    return f"{x:.1f}"


# ---------------------------------------------------------------------------------------------
# ImageJ macro subset: tokenizer, compiler to closures, runtime
# ---------------------------------------------------------------------------------------------


class MacroError(Exception):
    def __init__(self, message: str, line: int = 0, pos: int = -1):
        super().__init__(message)
        self.message = message
        self.line = line
        self.pos = pos
        # the time limit of the frame was hit while the macro had only part of it (the other macros
        # of the frame used the rest): another frame request may succeed, so it is not remembered
        self.retry = False


class _OutOfTime(MacroError):
    """The wall-clock limit of the frame (_MAX_SECONDS) was hit."""

    def __init__(self, line: int = 0):
        super().__init__(f"The function takes too long (more than {_MAX_SECONDS:g} s for one frame: "
                         f"endless loop?)", line)


_M_TOKEN = re.compile(r"""
    (?P<ws>[ \t\r\n\f\v]+)
  | (?P<lc>//[^\n]*)
  | (?P<bc>/\*.*?\*/)
  | (?P<num>0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<id>[A-Za-z_][A-Za-z_0-9]*)
  | (?P<str>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')
  | (?P<op>\+\+|--|\+=|-=|\*=|/=|%=|\^=|==|!=|<=|>=|&&|\|\||<<|>>>|>>|[-+*/%&|^~!<>=(){},;.\[\]?:])
""", re.X | re.S)

_M_KEYWORDS = {"function", "return", "if", "else", "while", "do", "for", "break", "continue", "var",
               "macro", "true", "false"}
_MAX_STEPS = 2_000_000     # loop iterations + function calls per macro evaluation (about 1 s)
_MAX_DEPTH = 200           # nested function calls
_MAX_SECONDS = 3.0         # wall-clock limit for the macros of one frame
_FULL_BUDGET = 0.9         # a time-out with at least this part of _MAX_SECONDS left is remembered
_MAX_NEST = 64             # nested blocks, parentheses and prefix operators in a function
_MACRO_CACHE = 4096        # macro values kept per evaluator (plus 4 per macro reference of the script)


@dataclass
class _MTok:
    kind: str
    text: str
    pos: int
    line: int


def _macro_tokens(text: str, base: int, line_of: Callable[[int], int]) -> list[_MTok]:
    toks: list[_MTok] = []
    i = 0
    n = len(text)
    while i < n:
        m = _M_TOKEN.match(text, i)
        if m is None or (m.lastgroup == "op" and text.startswith("/*", i)):
            what = "unterminated comment" if text.startswith("/*", i) else f"character '{text[i]}'"
            raise MacroError(f"Unexpected {what}", line_of(base + i), base + i)
        if m.lastgroup not in ("ws", "lc", "bc"):
            toks.append(_MTok(m.lastgroup, m.group(), base + i, line_of(base + i)))
        i = m.end()
    toks.append(_MTok("eof", "", base + n, line_of(base + max(n - 1, 0))))
    return toks


def _macro_number(txt: str) -> float:
    """A number literal; too large for a double gives Infinity (as Java's parseDouble)."""
    if txt[:2].lower() == "0x":
        digits = txt[2:].lstrip("0")
        if len(digits) > 256:            # 16**256 > max double (and int() of it is slow)
            return math.inf
        try:
            return float(int(digits or "0", 16))
        except OverflowError:
            return math.inf
    return float(txt)                    # float() never raises for the token's syntax


class _Return(Exception):
    def __init__(self, value: float):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


def _jint(x: float) -> int:
    """Java's (int) cast of a double (saturating, NaN -> 0)."""
    if math.isnan(x):
        return 0
    if x >= 2147483647.0:
        return 2147483647
    if x <= -2147483648.0:
        return -2147483648
    return int(x)


def _i32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def _jdiv(a: float, b: float) -> float:
    if b == 0.0:
        if a == 0.0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)
    return a / b


def _jmod(a: float, b: float) -> float:
    if b == 0.0 or math.isinf(a) or math.isnan(a) or math.isnan(b):
        return math.nan
    if math.isinf(b):
        return a
    return math.fmod(a, b)


def _jfloor(x: float) -> float:
    return float(math.floor(x)) if math.isfinite(x) else x


def _jceil(x: float) -> float:
    return float(math.ceil(x)) if math.isfinite(x) else x


def _jround(x: float) -> float:
    return _jfloor(x + 0.5)


def _jmin(a: float, b: float) -> float:
    if math.isnan(a) or math.isnan(b):
        return math.nan
    if a == b == 0.0:
        return a if math.copysign(1.0, a) < 0 else b
    return a if a < b else b


def _jmax(a: float, b: float) -> float:
    if math.isnan(a) or math.isnan(b):
        return math.nan
    if a == b == 0.0:
        return b if math.copysign(1.0, a) < 0 else a
    return a if a > b else b


def _safe(fn: Callable[..., float]) -> Callable[..., float]:
    def g(*a: float) -> float:
        try:
            return float(fn(*a))
        except ValueError:
            return math.nan
        except (OverflowError, ZeroDivisionError):
            return math.inf
    return g


def _jlog(x: float) -> float:
    if x == 0.0:
        return -math.inf
    if x < 0 or math.isnan(x):
        return math.nan
    return math.log(x) if math.isfinite(x) else x


def _jlog10(x: float) -> float:
    if x == 0.0:
        return -math.inf
    if x < 0 or math.isnan(x):
        return math.nan
    return math.log10(x) if math.isfinite(x) else x


def _jexp(x: float) -> float:
    try:
        return math.exp(x)
    except OverflowError:
        return math.inf


def _jpow(a: float, b: float) -> float:
    try:
        return math.pow(a, b)
    except ValueError:
        return math.nan
    except (OverflowError, ZeroDivisionError):
        if a == 0.0:
            return math.inf
        neg = a < 0 and float(b).is_integer() and int(b) % 2 == 1
        return -math.inf if neg else math.inf


def _jsqrt(x: float) -> float:
    if math.isnan(x) or x < 0:
        return math.nan
    return math.sqrt(x)


_BUILTINS: dict[str, tuple[int, Callable[..., float]]] = {
    "sin": (1, _safe(math.sin)), "cos": (1, _safe(math.cos)), "tan": (1, _safe(math.tan)),
    "asin": (1, _safe(math.asin)), "acos": (1, _safe(math.acos)), "atan": (1, _safe(math.atan)),
    "atan2": (2, _safe(math.atan2)), "sqrt": (1, _jsqrt), "pow": (2, _jpow), "exp": (1, _jexp),
    "log": (1, _jlog), "abs": (1, _safe(abs)), "floor": (1, _jfloor), "round": (1, _jround),
    "minOf": (2, _jmin), "maxOf": (2, _jmax), "isNaN": (1, lambda x: 1.0 if math.isnan(x) else 0.0),
    "d2s": (2, lambda x, n: _ij_d2s(x, _jint(n))),
}
_MATH_BUILTINS: dict[str, tuple[int, Callable[..., float]]] = {
    "abs": (1, _safe(abs)), "sqr": (1, lambda x: x * x), "sqrt": (1, _jsqrt), "ceil": (1, _jceil),
    "floor": (1, _jfloor), "round": (1, _jround), "min": (2, _jmin), "max": (2, _jmax),
    "pow": (2, _jpow), "log": (1, _jlog), "log10": (1, _jlog10), "exp": (1, _jexp),
    "sin": (1, _safe(math.sin)), "cos": (1, _safe(math.cos)), "tan": (1, _safe(math.tan)),
    "asin": (1, _safe(math.asin)), "acos": (1, _safe(math.acos)), "atan": (1, _safe(math.atan)),
    "atan2": (2, _safe(math.atan2)), "constrain": (3, lambda v, lo, hi: _jmin(_jmax(v, lo), hi)),
    "toRadians": (1, math.radians), "toDegrees": (1, math.degrees), "erf": (1, _safe(math.erf)),
    "signum": (1, lambda x: x if (x == 0.0 or math.isnan(x)) else math.copysign(1.0, x)),
}
_CONSTANTS = {"PI": math.pi, "NaN": math.nan, "true": 1.0, "false": 0.0}
_UNSUPPORTED = {"random": "random() is not supported (an animation must be reproducible)",
                "print": "print() is not supported in animation functions",
                "var": "'var' is not supported in animation functions"}


@dataclass
class MacroFunction:
    """A user function of a script block."""

    name: str
    params: list[str]
    body: Callable[[dict], None]
    line: int          # 1-based line of 'function'
    start: int         # document offsets of 'function' .. '}'
    end: int
    name_start: int


class _MacroRuntime:
    def __init__(self) -> None:
        self.functions: dict[str, MacroFunction] = {}
        self.steps = 0
        self.depth = 0
        self.deadline = math.inf

    def tick(self, line: int, call: bool = False) -> None:
        """One loop iteration or function call: the step and time limits."""
        self.steps += 1
        if self.steps > _MAX_STEPS:
            raise MacroError("The function takes too long (too many function calls: endless recursion?)" if call
                             else "The function takes too long (endless loop?)", line)
        if not self.steps & 15 and time.perf_counter() > self.deadline:
            raise _OutOfTime(line)

    def call(self, name: str, args: list[float], line: int) -> float:
        f = self.functions.get(name)
        if f is None:
            raise MacroError(f"Unknown function '{name}'", line)
        if len(args) != len(f.params):
            raise MacroError(f"Function '{name}' takes {len(f.params)} argument(s), not {len(args)}", line)
        self.tick(line, True)
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            self.depth = 0
            raise MacroError("Too many nested function calls (endless recursion?)", line)
        env = dict(zip(f.params, args))
        try:
            f.body(env)
        except _Return as r:
            return r.value
        except (_Break, _Continue):
            raise MacroError("'break' or 'continue' outside a loop", line)
        finally:
            self.depth -= 1
        raise MacroError(f"Function '{name}' ended without 'return'", f.line)

    def evaluate(self, name: str, t: int, deadline: float | None = None) -> float:
        """3Dscript's IJ.runMacro(fn + "return d2s(NAME(t), 5);").

        Bounded: at most _MAX_STEPS loop iterations and function calls, _MAX_DEPTH nested calls
        and _MAX_SECONDS (or until deadline, a time.perf_counter() value); raises MacroError only
        (with retry set when the time ran out while the macro had less than _FULL_BUDGET of it).
        """
        self.steps = 0
        self.depth = 0
        now = time.perf_counter()
        limit = now + _MAX_SECONDS
        self.deadline = limit if deadline is None else min(limit, deadline)
        try:
            # tick() reads the clock every 16 steps only: checked here too, so that many short
            # evaluations (one frame can need thousands) cannot run past the deadline
            if now > self.deadline:
                raise _OutOfTime()
            v = self.call(name, [float(t)], 0)
            return _ij_d2s(v, 5)
        except _OutOfTime as e:
            e.retry = self.deadline - now < _FULL_BUDGET * _MAX_SECONDS
            raise
        except MacroError:
            raise
        except RecursionError:
            # Python's stack ends before _MAX_DEPTH when the functions nest deeply
            raise MacroError("Too many nested function calls (endless recursion?)") from None
        except (_Return, _Break, _Continue):
            raise MacroError("'return', 'break' or 'continue' in the wrong place") from None
        except MemoryError:
            raise MacroError("Out of memory") from None
        except Exception as e:      # last resort: arithmetic surprises must not escape
            raise MacroError(f"Error in the function ({type(e).__name__}: {e})") from None
        finally:
            self.depth = 0
            self.deadline = math.inf


class _MacroCompiler:
    """Recursive-descent parser for one 'function name(params) { ... }', compiled to closures."""

    def __init__(self, toks: list[_MTok], rt: _MacroRuntime):
        self.t = toks
        self.k = 0
        self.rt = rt
        self.nest = 0       # nesting depth (bounds the recursion here and in the compiled closures)

    def enter(self, n: int = 1) -> None:
        self.nest += n
        if self.nest > _MAX_NEST:
            raise MacroError(f"Too deeply nested (more than {_MAX_NEST} levels of blocks, parentheses "
                             f"or operators)", self.tok.line, self.tok.pos)

    # token helpers
    @property
    def tok(self) -> _MTok:
        return self.t[self.k]

    def peek(self, d: int = 1) -> _MTok:
        return self.t[min(self.k + d, len(self.t) - 1)]

    def next(self) -> _MTok:
        tk = self.t[self.k]
        if self.k < len(self.t) - 1:
            self.k += 1
        return tk

    def is_op(self, *ops: str) -> bool:
        return self.tok.kind == "op" and self.tok.text in ops

    def is_id(self, *names: str) -> bool:
        return self.tok.kind == "id" and self.tok.text in names

    def expect_op(self, op: str) -> _MTok:
        if not self.is_op(op):
            raise MacroError(f"Expected '{op}' but found {self._found()}", self.tok.line, self.tok.pos)
        return self.next()

    def _found(self) -> str:
        return "end of function" if self.tok.kind == "eof" else f"'{self.tok.text}'"

    def semicolon(self) -> None:
        if self.is_op(";"):
            self.next()

    # grammar
    def function(self) -> MacroFunction:
        start_tok = self.tok
        if not self.is_id("function"):
            raise MacroError("Expected 'function'", self.tok.line)
        self.next()
        if self.tok.kind != "id" or self.tok.text in _M_KEYWORDS:
            raise MacroError(f"Expected a function name but found {self._found()}", self.tok.line)
        name_tok = self.next()
        name = name_tok.text
        if name in _BUILTINS or name in _CONSTANTS or name == "Math":
            raise MacroError(f"'{name}' is a built-in function; please choose another name", name_tok.line)
        self.expect_op("(")
        params: list[str] = []
        if not self.is_op(")"):
            while True:
                if self.tok.kind != "id" or self.tok.text in _M_KEYWORDS:
                    raise MacroError(f"Expected a parameter name but found {self._found()}", self.tok.line)
                params.append(self.next().text)
                if self.is_op(","):
                    self.next()
                    continue
                break
        self.expect_op(")")
        body = self.block()
        end_tok = self.t[self.k - 1]
        if self.tok.kind != "eof":
            raise MacroError(f"Unexpected {self._found()} after the function", self.tok.line)
        return MacroFunction(name, params, body, start_tok.line, start_tok.pos, end_tok.pos + 1, name_tok.pos)

    def block(self) -> Callable[[dict], None]:
        self.expect_op("{")
        stmts = []
        while not self.is_op("}"):
            if self.tok.kind == "eof":
                raise MacroError("Expected '}'", self.tok.line)
            stmts.append(self.statement())
        self.next()

        def run(env: dict) -> None:
            for s in stmts:
                s(env)
        return run

    def statement(self) -> Callable[[dict], None]:
        self.enter()
        try:
            return self._statement()
        finally:
            self.nest -= 1

    def _statement(self) -> Callable[[dict], None]:
        tk = self.tok
        line = tk.line
        rt = self.rt
        if self.is_op("{"):
            return self.block()
        if self.is_op(";"):
            self.next()
            return lambda env: None
        if tk.kind == "id":
            if tk.text == "if":
                # 'if .. else if .. else if .. else ..' as one chain (no nesting per 'else if')
                branches: list[tuple[Callable[[dict], float], Callable[[dict], None]]] = []
                other = None
                while True:
                    self.next()
                    self.expect_op("(")
                    cond = self.expr()
                    self.expect_op(")")
                    branches.append((cond, self.statement()))
                    if not self.is_id("else"):
                        break
                    self.next()
                    if not self.is_id("if"):
                        other = self.statement()
                        break
                if len(branches) == 1:
                    cond, then = branches[0]

                    def run_if(env: dict) -> None:
                        if cond(env) != 0.0:
                            then(env)
                        elif other is not None:
                            other(env)
                    return run_if

                def run_if_chain(env: dict) -> None:
                    for c, then in branches:
                        if c(env) != 0.0:
                            then(env)
                            return
                    if other is not None:
                        other(env)
                return run_if_chain
            if tk.text == "while":
                self.next()
                self.expect_op("(")
                cond = self.expr()
                self.expect_op(")")
                body = self.statement()

                def run_while(env: dict) -> None:
                    while cond(env) != 0.0:
                        rt.tick(line)
                        try:
                            body(env)
                        except _Break:
                            break
                        except _Continue:
                            continue
                return run_while
            if tk.text == "do":
                self.next()
                body = self.statement()
                if not self.is_id("while"):
                    raise MacroError("Expected 'while' after 'do'", self.tok.line)
                self.next()
                self.expect_op("(")
                cond = self.expr()
                self.expect_op(")")
                self.semicolon()

                def run_do(env: dict) -> None:
                    while True:
                        rt.tick(line)
                        try:
                            body(env)
                        except _Break:
                            break
                        except _Continue:
                            pass
                        if cond(env) == 0.0:
                            break
                return run_do
            if tk.text == "for":
                self.next()
                self.expect_op("(")
                init = None if self.is_op(";") else self.simple()
                self.expect_op(";")
                cond = None if self.is_op(";") else self.expr()
                self.expect_op(";")
                step = None if self.is_op(")") else self.simple()
                self.expect_op(")")
                body = self.statement()

                def run_for(env: dict) -> None:
                    if init is not None:
                        init(env)
                    while cond is None or cond(env) != 0.0:
                        rt.tick(line)
                        try:
                            body(env)
                        except _Break:
                            break
                        except _Continue:
                            pass
                        if step is not None:
                            step(env)
                return run_for
            if tk.text == "return":
                self.next()
                if self.is_op(";", "}") or self.tok.kind == "eof":
                    self.semicolon()

                    def run_ret0(env: dict) -> None:
                        raise _Return(0.0)
                    return run_ret0
                value = self.expr()
                self.semicolon()

                def run_ret(env: dict) -> None:
                    raise _Return(value(env))
                return run_ret
            if tk.text in ("break", "continue"):
                self.next()
                self.semicolon()
                exc = _Break if tk.text == "break" else _Continue

                def run_jump(env: dict) -> None:
                    raise exc()
                return run_jump
            if tk.text == "function":
                raise MacroError("Functions cannot be nested", line)
            if tk.text == "else":
                raise MacroError("'else' without 'if'", line)
        s = self.simple()
        self.semicolon()
        return s

    def simple(self) -> Callable[[dict], Any]:
        """An assignment, an increment or an expression (statement level)."""
        tk = self.tok
        line = tk.line
        if tk.kind == "id" and tk.text in _UNSUPPORTED:
            raise MacroError(_UNSUPPORTED[tk.text], line)
        nxt = self.peek()
        if tk.kind == "id" and tk.text not in _M_KEYWORDS and nxt.kind == "op" \
                and nxt.text in ("=", "+=", "-=", "*=", "/=", "%=", "^="):
            if nxt.text in ("%=", "^="):
                raise MacroError(f"'{nxt.text}' is not supported by the ImageJ macro language", line)
            name = self.next().text
            op = self.next().text
            value = self.expr()
            if op == "=":
                def assign(env: dict) -> None:
                    env[name] = value(env)
                return assign
            fn = {"+=": lambda a, b: a + b, "-=": lambda a, b: a - b, "*=": lambda a, b: a * b,
                  "/=": _jdiv}[op]

            def update(env: dict) -> None:
                if name not in env:
                    raise MacroError(f"Undefined variable '{name}'", line)
                env[name] = fn(env[name], value(env))
            return update
        return self.expr()

    def expr(self) -> Callable[[dict], float]:
        self.enter()
        try:
            return self._expr()
        finally:
            self.nest -= 1

    def _expr(self) -> Callable[[dict], float]:
        # && and || have the same precedence and associate to the right; both sides are evaluated
        # (left to right); a chain is compiled flat: a && (b || (c && d)) without recursion
        left = self.compare()
        if not self.is_op("&&", "||"):
            return left
        operands = [left]
        ands: list[bool] = []
        while self.is_op("&&", "||"):
            ands.append(self.next().text == "&&")
            operands.append(self.compare())
        if len(ands) == 1:
            right = operands[1]
            if ands[0]:
                def f_and(env: dict) -> float:
                    a = left(env)
                    b = right(env)
                    return 1.0 if (a != 0.0 and b != 0.0) else 0.0
                return f_and

            def f_or(env: dict) -> float:
                a = left(env)
                b = right(env)
                return 1.0 if (a != 0.0 or b != 0.0) else 0.0
            return f_or

        def f_chain(env: dict) -> float:
            vals = [f(env) for f in operands]
            r = vals[-1]
            for i in range(len(ands) - 1, -1, -1):
                a = vals[i]
                if ands[i]:
                    r = 1.0 if (a != 0.0 and r != 0.0) else 0.0
                else:
                    r = 1.0 if (a != 0.0 or r != 0.0) else 0.0
            return r
        return f_chain

    def compare(self) -> Callable[[dict], float]:
        left = self.additive()
        if self.is_op("==", "!=", "<", "<=", ">", ">="):
            op = self.next().text
            right = self.additive()
            fn = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, "<": lambda a, b: a < b,
                  "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b}[op]
            return lambda env: 1.0 if fn(left(env), right(env)) else 0.0
        if self.is_op("?"):
            raise MacroError("The '?:' operator is not supported by the ImageJ macro language", self.tok.line)
        return left

    def additive(self) -> Callable[[dict], float]:
        # a chain a + b - c + ... is evaluated in a loop (left to right, as ((a + b) - c) + ...),
        # so a long sum does not nest closures
        left = self.term()
        rest: list[tuple[bool, Callable[[dict], float]]] = []
        while self.is_op("+", "-"):
            plus = self.next().text == "+"
            rest.append((plus, self.term()))
        if not rest:
            return left
        if len(rest) == 1:
            plus, right = rest[0]
            if plus:
                return lambda env: left(env) + right(env)
            return lambda env: left(env) - right(env)

        def f_sum(env: dict) -> float:
            v = left(env)
            for p, f in rest:
                if p:
                    v = v + f(env)
                else:
                    v = v - f(env)
            return v
        return f_sum

    _TERM_OPS = {
        "*": lambda a, b: a * b,
        "/": _jdiv,
        "%": _jmod,
        "&": lambda a, b: float(_jint(a) & _jint(b)),
        "|": lambda a, b: float(_jint(a) | _jint(b)),
        "^": lambda a, b: float(_jint(a) ^ _jint(b)),
        "<<": lambda a, b: float(_i32(_jint(a) << (_jint(b) & 31))),
        ">>": lambda a, b: float(_jint(a) >> (_jint(b) & 31)),
    }

    def term(self) -> Callable[[dict], float]:
        left = self.unary()
        rest: list[tuple[Callable[[float, float], float], Callable[[dict], float]]] = []
        while self.is_op(*self._TERM_OPS):
            fn = self._TERM_OPS[self.next().text]
            rest.append((fn, self.unary()))
        if self.is_op(">>>"):
            raise MacroError("'>>>' is not supported by the ImageJ macro language", self.tok.line)
        if not rest:
            return left
        if len(rest) == 1:
            fn, right = rest[0]
            return lambda env: fn(left(env), right(env))

        def f_product(env: dict) -> float:      # left to right, as the nested form
            v = left(env)
            for f, g in rest:
                v = f(v, g(env))
            return v
        return f_product

    def unary(self) -> Callable[[dict], float]:
        # prefix operators are read in a loop; '-', '!' and '~' count as a nesting level each
        ops: list[str] = []
        try:
            while True:
                tk = self.tok
                if self.is_op("-", "!", "~"):
                    self.next()
                    ops.append(tk.text)
                    self.enter()
                    continue
                if self.is_op("+"):
                    self.next()
                    continue
                if self.is_op("++", "--"):
                    op = self.next().text
                    if self.tok.kind == "id" and self.tok.text not in _M_KEYWORDS and not self.is_call():
                        a = self._pre_increment(self.next().text, 1.0 if op == "++" else -1.0, tk.line)
                        break
                    continue                     # ImageJ: --3 == 3
                a = self.postfix()
                break
        finally:
            self.nest -= len(ops)
        for op in reversed(ops):
            a = self._prefix(op, a)
        return a

    @staticmethod
    def _prefix(op: str, a: Callable[[dict], float]) -> Callable[[dict], float]:
        if op == "-":
            return lambda env: -a(env)
        if op == "!":
            return lambda env: 1.0 if a(env) == 0.0 else 0.0
        return lambda env: float(~_jint(a(env)))

    @staticmethod
    def _pre_increment(name: str, d: float, line: int) -> Callable[[dict], float]:
        def pre(env: dict) -> float:
            if name not in env:
                raise MacroError(f"Undefined variable '{name}'", line)
            env[name] += d
            return env[name]
        return pre

    def is_call(self) -> bool:
        return self.peek().kind == "op" and self.peek().text in ("(", ".")

    def postfix(self) -> Callable[[dict], float]:
        tk = self.tok
        prim = self.primary()
        if tk.kind == "id" and self.is_op("++", "--") and tk.text not in _CONSTANTS \
                and self.t[self.k - 1] is tk:
            d = 1.0 if self.next().text == "++" else -1.0
            name = tk.text
            line = tk.line

            def post(env: dict) -> float:
                if name not in env:
                    raise MacroError(f"Undefined variable '{name}'", line)
                old = env[name]
                env[name] = old + d
                return old
            return post
        return prim

    def args(self) -> list[Callable[[dict], float]]:
        self.expect_op("(")
        out = []
        if not self.is_op(")"):
            while True:
                out.append(self.expr())
                if self.is_op(","):
                    self.next()
                    continue
                break
        self.expect_op(")")
        return out

    def primary(self) -> Callable[[dict], float]:
        tk = self.tok
        line = tk.line
        rt = self.rt
        if tk.kind == "num":
            self.next()
            v = _macro_number(tk.text)
            return lambda env: v
        if tk.kind == "str":
            raise MacroError("Strings are not supported in animation functions", line)
        if self.is_op("("):
            self.next()
            e = self.expr()
            self.expect_op(")")
            return e
        if tk.kind != "id":
            raise MacroError(f"Unexpected {self._found()}", line, tk.pos)
        name = tk.text
        if name in _UNSUPPORTED:
            raise MacroError(_UNSUPPORTED[name], line)
        if name in _M_KEYWORDS and name not in ("true", "false"):
            raise MacroError(f"Unexpected '{name}'", line)
        self.next()
        if name == "Math" and self.is_op("."):
            self.next()
            if self.tok.kind != "id":
                raise MacroError("Expected a function name after 'Math.'", self.tok.line)
            fname = self.next().text
            spec = _MATH_BUILTINS.get(fname)
            if spec is None:
                raise MacroError(f"Unknown function 'Math.{fname}'", line)
            return self._builtin_call(f"Math.{fname}", spec, line)
        if self.is_op("("):
            spec = _BUILTINS.get(name)
            if spec is not None:
                return self._builtin_call(name, spec, line)
            argf = self.args()

            def call(env: dict) -> float:
                return rt.call(name, [a(env) for a in argf], line)
            return call
        if name in _CONSTANTS:
            v = _CONSTANTS[name]
            return lambda env: v

        def get(env: dict) -> float:
            try:
                return env[name]
            except KeyError:
                raise MacroError(f"Undefined variable '{name}'", line) from None
        return get

    def _builtin_call(self, name: str, spec: tuple[int, Callable[..., float]], line: int):
        nargs, fn = spec
        argf = self.args()
        if len(argf) != nargs:
            raise MacroError(f"{name}() takes {nargs} argument(s), not {len(argf)}", line)
        if nargs == 1:
            a0 = argf[0]
            return lambda env: fn(a0(env))
        return lambda env: fn(*[a(env) for a in argf])


# ---------------------------------------------------------------------------------------------
# preprocessing: script blocks, comments, headers and dash lines (with position maps)
# ---------------------------------------------------------------------------------------------


def _is_blank(c: str) -> bool:
    """Java's SPACE token: whitespace except CR and LF."""
    return c != "\n" and c != "\r" and c.isspace()


_BLANKS = re.compile(r"[^\S\r\n]*")       # a run of _is_blank characters (same set: str.isspace)
_DIGITS = re.compile(r"[0-9]*")


@dataclass
class _Instr:
    text: str
    pos: list[int]        # document offset of every char, plus one for the end
    line: int             # 0-based document line
    dash: bool = False


@dataclass
class _Doc:
    text: str
    line_starts: list[int]
    line_ends: list[int]
    instrs: list[_Instr] = field(default_factory=list)
    blocks: list[tuple[int, int]] = field(default_factory=list)
    functions: dict[str, MacroFunction] = field(default_factory=dict)
    broken: set[str] = field(default_factory=set)       # functions with syntax errors
    comments: list[tuple[int, int]] = field(default_factory=list)
    headers: list[tuple[int, int]] = field(default_factory=list)   # (start, end) of header lines
    errors: list[ScriptError] = field(default_factory=list)
    warnings: list[ScriptError] = field(default_factory=list)
    runtime: _MacroRuntime = field(default_factory=_MacroRuntime)
    seen: set = field(default_factory=set)           # (severity, line, column, message) reported
    func_lines: list[tuple[int, int]] | None = None  # (line start, 'function') of _FUNC_LINE matches

    def line_of(self, offset: int) -> int:
        """0-based line of a document offset."""
        lo, hi = 0, len(self.line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.line_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def error(self, offset: int, message: str, severity: str = "error", end: int | None = None) -> ScriptError:
        ln = self.line_of(offset)
        ls, le = self.line_starts[ln], self.line_ends[ln]
        if end is None:
            if offset >= le:
                start = max(ls, le - 1)
                end = le
            else:
                start = offset
                end = offset
                while end < le and not self.text[end].isspace():
                    end += 1
                end = max(end, offset + 1)
        else:
            start = offset
        err = ScriptError(ln + 1, offset - ls, message, start, end, severity)
        key = (severity == "error", err.line, err.column, err.message)
        if key not in self.seen:
            self.seen.add(key)
            (self.errors if severity == "error" else self.warnings).append(err)
        return err

    def next_function_line(self, q: int) -> int:
        """Offset of 'function' on the first line at or after q that starts with it, or -1
        (as _FUNC_LINE.search(text, q), from an index built once)."""
        if self.func_lines is None:
            self.func_lines = [(m.start(), m.start(1)) for m in _FUNC_LINE.finditer(self.text)]
        k = bisect.bisect_left(self.func_lines, (q,))
        return self.func_lines[k][1] if k < len(self.func_lines) else -1


_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_SCRIPT_LINE = re.compile(r"[ \t]*(script)[ \t]*(?:$|//|(?=function\b))", re.I)


def _split_lines(text: str) -> tuple[list[int], list[int]]:
    starts = [0]
    ends = []
    for m in _LINE_BREAK.finditer(text):
        ends.append(m.start())
        starts.append(m.end())
    ends.append(len(text))
    return starts, ends


def _skip_ws_comments(text: str, p: int) -> int:
    n = len(text)
    while p < n:
        if text[p].isspace():
            p += 1
        elif text.startswith("//", p):
            q = text.find("\n", p)
            p = n if q < 0 else q
        elif text.startswith("/*", p):
            q = text.find("*/", p + 2)
            p = n if q < 0 else q + 2
        else:
            break
    return p


def _match_braces(text: str, p: int) -> int:
    """Index after the '}' matching the '{' at p, or -1 (skips comments and strings)."""
    depth = 0
    n = len(text)
    while p < n:
        c = text[p]
        if text.startswith("//", p):
            q = text.find("\n", p)
            p = n if q < 0 else q
            continue
        if text.startswith("/*", p):
            q = text.find("*/", p + 2)
            p = n if q < 0 else q + 2
            continue
        if c in "\"'":
            q = p + 1
            while q < n and text[q] != c and text[q] != "\n":
                q += 2 if text[q] == "\\" else 1
            p = q + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return p + 1
        p += 1
    return -1


_FUNC_START = re.compile(r"function\b", re.I)
_FUNC_LINE = re.compile(r"^[ \t]*(function\b)", re.I | re.M)


def _scan_block(doc: _Doc, script_pos: int) -> int:
    """Read the functions after a 'script' line; returns the end offset of the block."""
    text = doc.text
    p = end = script_pos + len("script")
    found = False
    while True:
        q = _skip_ws_comments(text, p)
        if not _FUNC_START.match(text, q):
            if found:
                return end
            nxt = doc.next_function_line(q)       # 3Dscript skips anything up to 'function'
            if nxt < 0:
                doc.error(script_pos, "Could not find keyword 'function' for script")
                return doc.line_ends[doc.line_of(script_pos)]
            doc.error(q, "Text between 'script' and 'function' is ignored", "warning",
                      end=doc.line_ends[doc.line_of(q)])
            q = nxt
        name = re.match(r"function\s*([^\s({]*)", text[q:q + 200], re.I).group(1)
        brace = text.find("{", q)
        if brace < 0:
            doc.error(q, f"Could not find opening {{ for function {name}")
            doc.broken.add(name)
            return len(text)
        stop = _match_braces(text, brace)
        if stop < 0:
            doc.error(q, f"Could not find closing }} for function {name}")
            doc.broken.add(name)
            return len(text)
        if not _compile_function(doc, q, stop):
            doc.broken.add(name)
        found = True
        p = end = stop


def _compile_function(doc: _Doc, start: int, stop: int) -> bool:
    try:
        try:
            toks = _macro_tokens(doc.text[start:stop], start, lambda off: doc.line_of(off) + 1)
            fn = _MacroCompiler(toks, doc.runtime).function()
        except RecursionError:      # the caller's stack was already deep (_MAX_NEST is far below)
            raise MacroError(f"Too deeply nested (more than {_MAX_NEST} levels of blocks, parentheses "
                             f"or operators)") from None
        except MacroError:
            raise
        except Exception as e:      # last resort: an internal error must not break the editor
            raise MacroError(f"Could not read the function ({type(e).__name__}: {e})") from None
    except MacroError as e:
        off = e.pos
        if off < 0:
            ln = e.line - 1 if e.line else doc.line_of(start)
            off = max(start, doc.line_starts[ln])
            while off < doc.line_ends[ln] - 1 and doc.text[off].isspace():
                off += 1
        doc.error(off, e.message)
        return False
    if fn.name in doc.functions:
        doc.error(fn.name_start, f"Function '{fn.name}' is defined twice")
        return True
    doc.functions[fn.name] = fn
    doc.runtime.functions[fn.name] = fn
    return True


def _preprocess(text: str) -> _Doc:
    starts, ends = _split_lines(text)
    doc = _Doc(text, starts, ends)
    header: tuple[str, list[int]] | None | bool = None     # False: a header that is too long
    ln = 0
    seg_start = None            # start offset of the rest of a line after a block
    while ln < len(starts):
        ls = starts[ln] if seg_start is None else seg_start
        le = ends[ln]
        seg_start = None
        raw = text[ls:le]
        m = _SCRIPT_LINE.match(raw) if ls == starts[ln] else None
        if m:
            spos = ls + m.start(1)
            bend = _scan_block(doc, spos)
            doc.blocks.append((spos, bend))
            bl = doc.line_of(bend) if bend < len(text) else len(starts) - 1
            if bend < ends[bl] and text[bend:ends[bl]].strip():
                ln = bl
                seg_start = bend
                continue
            ln = bl + 1
            continue
        c = raw.find("//")
        if c >= 0:
            doc.comments.append((ls + c, le))
            raw = raw[:c]
        i = 0
        while i < len(raw) and raw[i] <= " ":
            i += 1
        content = raw[i:].rstrip()
        base = ls + i
        if len(content) > MAX_LINE:
            doc.error(base, f"The line is too long (more than {MAX_LINE} characters)", end=base + len(content))
            if content.endswith(":"):
                header = False          # no errors for the '-' lines below it
                doc.headers.append((base, base + len(content)))
        elif content:
            if content.endswith(":"):
                header = (content[:-1], list(range(base, base + len(content) - 1)))
                doc.headers.append((base, base + len(content)))
            elif content.startswith("-"):
                rest = content[1:]
                if header is False:
                    pass
                elif header is None:
                    doc.error(base, "A '-' line needs a line ending with ':' above it "
                                    "(e.g. 'At frame 0:' or 'From frame 0 to frame 10:')")
                else:
                    htext, hpos = header
                    t = htext + " " + rest
                    pos = hpos + [base] + list(range(base + 1, base + 1 + len(rest))) + [base + len(content)]
                    doc.instrs.append(_Instr(t, pos, ln, True))
            else:
                doc.instrs.append(_Instr(content, list(range(base, base + len(content) + 1)), ln))
        ln += 1
    return doc


# ---------------------------------------------------------------------------------------------
# the line parser (3Dscript's Interpreter + Lexer)
# ---------------------------------------------------------------------------------------------


def _ceq(a: str, b: str) -> bool:
    if b == "'":
        return a in "'’"
    return a == b or a.lower() == b.lower() or a.upper() == b.upper()


def _match_kw(s: str, i: int, kw: str) -> int:
    """End index if kw matches s at i (case-insensitive prefix match, a blank in kw matches one or
    more blanks), else -1."""
    n = len(s)
    j = i
    for c in kw:
        if c == " ":
            if j >= n or not _is_blank(s[j]):
                return -1
            while j < n and _is_blank(s[j]):
                j += 1
            continue
        if j >= n or not _ceq(s[j], c):
            return -1
        j += 1
    return j


def _is_prefix_of(typed: str, kw: str, j: int = 0) -> bool:
    """Whether typed[j:] is a (lenient, case-insensitive) prefix of kw (Lexer.getAutocompletionList)."""
    k = 0
    n = len(typed)
    while j < n:
        if k >= len(kw):
            return False
        c = kw[k]
        if c == " ":
            if not _is_blank(typed[j]):
                return False
            while j < n and _is_blank(typed[j]):
                j += 1
            k += 1
            continue
        if not _ceq(typed[j], c):
            return False
        j += 1
        k += 1
    return True


class _PErr(Exception):
    def __init__(self, pos: int, msg: str, final: bool = False):
        super().__init__(msg)
        self.pos = pos
        self.msg = msg
        self.final = final          # the message is reported as is (not 'Expected ...')


@dataclass
class _Ac:
    """The parser's last expectation (3Dscript's Autocompletion)."""

    kind: str                      # choice, string, integer, real, tuple
    pos: int
    options: list[str] = field(default_factory=list)       # choice: filtered by the typed prefix
    all_options: list[str] = field(default_factory=list)
    named: dict | None = None      # choice of named values (unfiltered in 3Dscript)
    string: str = ""
    descs: tuple[str, ...] = ()
    prop: Property | None = None
    channel: int | None = None     # -1 = all channels

    def describe(self) -> str:
        if self.kind == "choice":
            opts = self.options or self.all_options
            if not opts:
                return "empty options"
            if len(opts) == 1:
                return f"'{opts[0]}'"
            return ", ".join(f"'{o}'" for o in opts[:-1]) + f" or '{opts[-1]}'"
        if self.kind == "string":
            return f"'{self.string}'"
        if self.kind == "integer":
            return f"an integer number {self.descs[0]}"
        if self.kind == "real":
            return f"a real number {self.descs[0]}"
        return "(" + ", ".join(self.descs) + ")"


@dataclass
class Action:
    """One parsed line."""

    kind: str                      # rotate, translate, zoom, reset, change
    start: int                     # 'from' frame
    end: int                       # 'to' frame
    line: int                      # 1-based document line
    easing: tuple[float, float, float, float] = LINEAR
    values: list = field(default_factory=list)       # degrees / (dx, dy, dz) / factor / targets
    axis: list = field(default_factory=list)         # rotation axis (3 values)
    prop: Property | None = None
    scope: str = ""                # change: "channel", "all" or "global"
    channel: int = -1              # change, scope "channel": 0-based
    legacy: bool = False
    macro_refs: list[tuple[str, int]] = field(default_factory=list)   # (name, line offset)


class _LineParser:
    def __init__(self, text: str, completing: bool = False):
        self.s = text
        self.n = len(text)
        self.i = 0
        self.completing = completing     # aliases do not match at the caret (offer the keyword)
        self.ac: _Ac | None = None
        self.choices: list[_Ac] = []
        self.tokens: list[tuple[int, int, str]] = []
        self.macros: list[tuple[str, int]] = []
        self.notes: list[tuple[int, str]] = []     # warnings (pos, message)

    # lexer primitives
    def skip_space(self) -> None:
        self.i = _BLANKS.match(self.s, self.i).end()

    def space(self, optional: bool = False, before_paren: bool = False) -> bool:
        if not optional:
            self.ac = _Ac("string", self.i, string="")
        if self.i < self.n and _is_blank(self.s[self.i]):
            self.skip_space()
            return True
        if before_paren and self.i < self.n and self.s[self.i] == "(":
            return True
        if optional:
            return False
        if self.i >= self.n:
            raise _PErr(self.i, "Expected a space character")
        raise _PErr(self.i, f"Expected a space character but found {self.s[self.i]}")

    def keyword(self, kw: str | Sequence[str], optional: bool = False, kind: str = "keyword") -> str | None:
        self.skip_space()
        for n, k in enumerate((kw,) if isinstance(kw, str) else kw):
            j = _match_kw(self.s, self.i, k)
            if j >= 0 and not (n and self.completing and j == self.n):
                self.tokens.append((self.i, j, kind))
                self.i = j
                return k
        if optional:
            return None
        k0 = kw if isinstance(kw, str) else kw[0]
        raise _PErr(self.i, f"Expected '{k0}'")

    def set_choice(self, options: Sequence[str]) -> None:
        s, i = self.s, self.i
        self.ac = _Ac("choice", i, [o for o in options if _is_prefix_of(s, o, i)], list(options))
        self.choices.append(self.ac)

    def _digits(self, j: int) -> int:
        return _DIGITS.match(self.s, j).end()

    def integer(self, frame: bool = False) -> int:
        """An int (3Dscript: Java int); frame: a frame number, -MAX_FRAME .. MAX_FRAME."""
        self.skip_space()
        start = j = self.i
        if j < self.n and self.s[j] in "+-":
            j += 1
        k = self._digits(j)
        if k == j:
            raise _PErr(j, "Expected an integer number")
        digits = self.s[j:k].lstrip("0")
        if len(digits) > 10:             # also keeps int() below its 4300-digit limit
            v = None
        else:
            v = int(self.s[start:k])
        if frame and (v is None or not -MAX_FRAME <= v <= MAX_FRAME):
            self.tokens.append((start, k, "number"))
            raise _PErr(start, f"The frame number is too large (at most {MAX_FRAME})"
                        if self.s[start] != "-" else f"The frame number is too small (at least -{MAX_FRAME})",
                        final=True)
        if v is None or not -2147483648 <= v <= 2147483647:
            raise _PErr(start, "The number is too large")
        self.tokens.append((start, k, "number"))
        self.i = k
        return v

    def real(self) -> float:
        self.skip_space()
        start = j = self.i
        if j < self.n and self.s[j] in "+-":
            j += 1
        k = self._digits(j)
        if k < self.n and self.s[k] == "." and (k > j or (k + 1 < self.n and "0" <= self.s[k + 1] <= "9")):
            k = self._digits(k + 1)
        elif k == j:
            raise _PErr(j, "Expected a real number")
        if k < self.n and self.s[k] in "eE":
            e = k + 1
            while e < self.n and _is_blank(self.s[e]):
                e += 1
            if e < self.n and self.s[e] in "+-":
                e += 1
            d = self._digits(e)
            if d == e:
                raise _PErr(e, "Expected a real number")
            k = d
        v = float(re.sub(r"\s", "", self.s[start:k]))
        if not math.isfinite(v):
            raise _PErr(start, "The number is too large")
        self.tokens.append((start, k, "number"))
        self.i = k
        return v

    def macro(self) -> str | None:
        j = self.i
        if j >= self.n or not (self.s[j].isalpha() or self.s[j] == "_"):
            return None
        k = j + 1
        while k < self.n and (self.s[k].isalnum() or self.s[k] == "_"):
            k += 1
        name = self.s[j:k]
        self.tokens.append((j, k, "macro"))
        self.macros.append((name, j))
        self.i = k
        return name

    def mor(self) -> float | str:
        name = self.macro()
        if name is not None:
            return name
        return self.real()

    def expect_char(self, c: str) -> None:
        self.skip_space()
        if self.i < self.n and self.s[self.i] == c:
            self.i += 1
            return
        nice = {",": "','", ")": "')'", "(": "'('"}[c]
        if self.i >= self.n:
            raise _PErr(self.i, f"Expected {nice}")
        raise _PErr(self.i, f"Expected {nice} but found {self.s[self.i]}")

    def tuple_(self, n: int) -> list[float | str]:
        try:
            self.expect_char("(")
        except _PErr as e:
            msg = {2: "Expected a tuple '(<number>, <number>)'",
                   3: "Expected a 3-tuple '(<number>, <number>, <number>)'",
                   4: "Expected a 4-tuple '(<number>, <number>, <number>, <number>)'"}[n]
            raise _PErr(e.pos, msg) from None
        if n == 2:
            self.ac = _Ac("string", self.i, string="")
        vals: list[float | str] = []
        for k in range(n):
            self.skip_space()
            vals.append(self.mor())
            self.skip_space()
            self.expect_char("," if k < n - 1 else ")")
        return vals

    def frames(self) -> tuple[int, int]:
        """[_] ('At frame' N | 'From frame' A 'to frame' B) _"""
        self.skip_space()
        self.set_choice([FROM_FRAME, AT_FRAME])
        if self.keyword(AT_FRAME, optional=True):
            self.space()
            self.ac = _Ac("integer", self.i, descs=("<frame>",))
            frm = to = self.integer(frame=True)
        else:
            self.keyword(FROM_FRAME)
            self.space()
            self.ac = _Ac("integer", self.i, descs=("<frame>",))
            frm = self.integer(frame=True)
            self.space()
            self.ac = _Ac("string", self.i, string=TO_FRAME)
            self.keyword(TO_FRAME)
            self.space()
            self.ac = _Ac("integer", self.i, descs=("<frame>",))
            to = self.integer(frame=True)
        return frm, to

    def line(self) -> Action:
        frm, to = self.frames()
        self.space()
        return self.action(frm, to)

    def action(self, frm: int, to: int) -> Action:
        self.set_choice(ACTIONS)
        a = self.rotation(frm, to)
        if a is None:
            a = self.translation(frm, to)
        if a is None:
            a = self.zoom(frm, to)
        if a is None:
            a = self.reset(frm, to)
        if a is None:
            a = self.change(frm, to)
        if a is None:
            raise _PErr(self.n, "Expected rotation, translation, zoom, reset transform or change for action")
        if self.space(optional=True):
            self.set_choice(list(TRANSITIONS))
            for name, ctrl in TRANSITIONS.items():
                if self.keyword(name, optional=True, kind="transition"):
                    a.easing = ctrl
                    break
        self.skip_space()
        if self.i < self.n:
            self.notes.append((self.i, f"Ignored text: '{self.s[self.i:].strip()}'"))
        return a

    def rotation(self, frm: int, to: int) -> Action | None:
        if not self.keyword(ROTATE, optional=True):
            return None
        self.space()
        self.ac = _Ac("real", self.i, descs=("<degrees>",))
        deg = self.mor()
        self.space()
        self.ac = _Ac("string", self.i, string=DEGREES)
        self.keyword(DEGREES)
        self.space()
        self.set_choice([HORIZONTALLY, VERTICALLY, AROUND])
        if self.keyword(HORIZONTALLY, optional=True):
            axis: list[float | str] = [0.0, 1.0, 0.0]
        elif self.keyword(VERTICALLY, optional=True):
            axis = [1.0, 0.0, 0.0]
        else:
            self.keyword(AROUND)
            self.space(before_paren=True)
            self.ac = _Ac("tuple", self.i, descs=("<vx>", "<vy>", "<vz>"))
            axis = self.tuple_(3)
        return Action("rotate", frm, to, 0, values=[deg], axis=axis)

    def translation(self, frm: int, to: int) -> Action | None:
        if not self.keyword(TRANSLATE, optional=True):
            return None
        self.space()
        self.set_choice([HORIZONTALLY, VERTICALLY, TRANSLATE_BY_TRIPLE])
        if self.keyword(HORIZONTALLY, optional=True):
            self.space()
            self.ac = _Ac("string", self.i, string=BY)
            self.keyword(BY)
            self.space()
            self.ac = _Ac("real", self.i, descs=("<dx>",))
            d: list[float | str] = [self.mor(), 0.0, 0.0]
        elif self.keyword(VERTICALLY, optional=True):
            self.space()
            self.ac = _Ac("string", self.i, string=BY)
            self.keyword(BY)
            self.space()
            self.ac = _Ac("real", self.i, descs=("<dy>",))
            d = [0.0, self.mor(), 0.0]
        else:
            self.keyword(BY)
            self.space(before_paren=True)
            d = self.tuple_(3)
        return Action("translate", frm, to, 0, values=d)

    def zoom(self, frm: int, to: int) -> Action | None:
        if not self.keyword(ZOOM, optional=True):
            return None
        self.space()
        self.ac = _Ac("real", self.i, descs=("<zoom>",))
        return Action("zoom", frm, to, 0, values=[self.mor()])

    def reset(self, frm: int, to: int) -> Action | None:
        if not self.keyword(_RESET_ALIASES, optional=True):
            return None
        return Action("reset", frm, to, 0)

    def property(self, props: Sequence[Property]) -> Property | None:
        self.skip_space()
        for p in props:
            if self.keyword(p.keyword, optional=True):
                return p
        return None

    def change(self, frm: int, to: int) -> Action | None:
        if not self.keyword(CHANGE, optional=True):
            return None
        self.space()
        self.set_choice([CHANNEL, ALL_CHANNELS] + [p.keyword for p in GLOBAL_PROPERTIES])
        legacy = False
        channel = -1
        if self.keyword(CHANNEL, optional=True):
            self.space()
            self.ac = _Ac("integer", self.i, descs=("<channel>",))
            channel = self.integer() - 1
            scope = "channel"
            self.space()
            self.set_choice([p.keyword for p in CHANNEL_PROPERTIES])
            prop = self.property(CHANNEL_PROPERTIES)
            if prop is None:
                raise _PErr(self.n, "Expected channel property")
        elif self.keyword(_ALL_CHANNELS_ALIASES, optional=True):
            scope = "all"
            self.space()
            self.set_choice([p.keyword for p in CHANNEL_PROPERTIES])
            prop = self.property(CHANNEL_PROPERTIES)
            if prop is None:
                raise _PErr(self.n, "Expected channel property")
        else:
            scope = "global"
            prop = self.property(GLOBAL_PROPERTIES)
            if prop is None:
                at = self.i
                prop = self.property([p for p in CHANNEL_PROPERTIES if p.keyword in _LEGACY_GLOBAL])
                if prop is None:
                    raise _PErr(self.n, "Expected non-channel property")
                scope = "all"
                legacy = True
                self.notes.append((at, f"Old form: 'change {prop.keyword}' is applied to all channels; "
                                       f"write 'change all channels' {prop.keyword} ...'"))
        self.space()
        self.ac = _Ac("string", self.i, string=TO)
        self.keyword(TO)
        self.space()
        values = self.change_value(prop, channel if scope == "channel" else -1)
        return Action("change", frm, to, 0, values=values, prop=prop, scope=scope, channel=channel, legacy=legacy)

    def change_value(self, prop: Property, channel: int) -> list[float | str]:
        n = len(prop.slots)
        if prop.named:
            first = prop.descriptions[0] if n == 1 else "(" + ", ".join(prop.descriptions) + ")"
            self.ac = _Ac("choice", self.i, [first] + list(prop.named), [first] + list(prop.named),
                          named=prop.named, descs=prop.descriptions, prop=prop, channel=channel)
            self.choices.append(self.ac)
            for name, vals in prop.named.items():
                j = _match_kw(self.s, self.i, name)
                if j >= 0:
                    self.tokens.append((self.i, j, "value"))
                    self.i = j
                    return [float(v) for v in vals]
        else:
            self.ac = _Ac("real" if n == 1 else "tuple", self.i, descs=prop.descriptions, prop=prop,
                          channel=channel)
        if n == 1:
            return [self.mor()]
        return self.tuple_(n)


def _expected(err: _PErr, ac: _Ac | None) -> str:
    """Animator.setAnimationText's message: the last expectation if it is meaningful."""
    if ac is not None and not err.final:
        s = ac.describe()
        if s and s != "''":
            return "Expected " + s
    return err.msg


# ---------------------------------------------------------------------------------------------
# easing (Animation.interpolate with 3Dscript's cubic solver)
# ---------------------------------------------------------------------------------------------


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


_cbrt = getattr(math, "cbrt", _cbrt)      # math.cbrt needs Python 3.11


def _cubic_roots(a: float, b: float, c: float, d: float) -> tuple[float, float, float]:
    """animation3d.util.Cubic.solve: real roots, three in descending order or (x1, nan, nan)."""
    if a == 0.0:
        raise ValueError("Cubic.solve(): a = 0")
    denom = a
    a = b / denom
    b = c / denom
    c = d / denom
    a_over_3 = a / 3.0
    q = (3 * b - a * a) / 9.0
    q_cube = q * q * q
    r = (9 * a * b - 27 * c - 2 * a * a * a) / 54.0
    r_sqr = r * r
    dd = q_cube + r_sqr
    if dd < 0.0:
        theta = math.acos(r / math.sqrt(-q_cube))
        sqrt_q = math.sqrt(-q)
        x1 = 2.0 * sqrt_q * math.cos(theta / 3.0) - a_over_3
        x2 = 2.0 * sqrt_q * math.cos((theta + 2.0 * math.pi) / 3.0) - a_over_3
        x3 = 2.0 * sqrt_q * math.cos((theta + 4.0 * math.pi) / 3.0) - a_over_3
        return tuple(sorted((x1, x2, x3), reverse=True))   # type: ignore[return-value]
    if dd > 0.0:
        sqrt_d = math.sqrt(dd)
        s = _cbrt(r + sqrt_d)
        t = _cbrt(r - sqrt_d)
        return (s + t) - a_over_3, math.nan, math.nan
    cbrt_r = _cbrt(r)
    x1 = 2 * cbrt_r - a_over_3
    x2 = cbrt_r - a_over_3
    return tuple(sorted((x1, x2, x2), reverse=True))   # type: ignore[return-value]


def _bezier(x: float, x1: float, y1: float, x2: float, y2: float, x3: float, y3: float,
            x4: float, y4: float) -> float:
    if x < x1:
        return y1
    if x > x4:
        return y4
    a = -1 * x1 + 3 * x2 - 3 * x3 + x4
    b = +3 * x1 - 6 * x2 + 3 * x3
    c = -3 * x1 + 3 * x2
    d = +1 * x1 - 1 * x
    roots = _cubic_roots(a, b, c, d)
    t = math.nan
    for t in roots:
        if not (math.isnan(t) or t < -1e-6 or t > 1 + 1e-6):
            break
    else:
        raise ValueError("Could not find solution for cubic equation")
    t = min(max(t, 0.0), 1.0)
    return (math.pow(1 - t, 3) * y1 + 3 * math.pow(1 - t, 2) * t * y2
            + 3 * (1 - t) * t * t * y3 + t * t * t * y4)


def interpolate(t: int, start: int, end: int, v0: float, v1: float,
                easing: tuple[float, float, float, float] = LINEAR) -> float:
    """Animation.interpolate: v1 at t >= end, v0 at t <= start, eased in between."""
    if t >= end:
        return v1
    if t <= start:
        return v0
    cx1, cy1, cx2, cy2 = easing
    dx = end - start
    dy = v1 - v0
    return _bezier(t, start, v0, start + cx1 * dx, v0 + cy1 * dy, start + cx2 * dx, v0 + cy2 * dy, end, v1)


def ease(u: float, easing: str = "linear") -> float:
    """The eased fraction for u in [0, 1] (handy for tests and previews)."""
    return interpolate_fraction(u, TRANSITIONS[easing])


def interpolate_fraction(u: float, easing: tuple[float, float, float, float]) -> float:
    if u <= 0:
        return 0.0
    if u >= 1:
        return 1.0
    cx1, cy1, cx2, cy2 = easing
    return _bezier(u, 0.0, 0.0, cx1, cy1, cx2, cy2, 1.0, 1.0)


# ---------------------------------------------------------------------------------------------
# transforms
# ---------------------------------------------------------------------------------------------


def rotation_matrix(axis: Sequence[float], degrees: float) -> np.ndarray:
    """3x3 right-handed rotation (Rodrigues, as animation3d.util.Transform.fromAngleAxis)."""
    ux, uy, uz = (float(v) for v in axis)
    norm = math.sqrt(ux * ux + uy * uy + uz * uz)
    if not 0.0 < norm < math.inf:        # the squares under- or overflow (e.g. (1e-200, 0, 0))
        m = max(abs(ux), abs(uy), abs(uz))
        if not 0.0 < m < math.inf:
            raise AnimationError(f"Invalid rotation axis ({ux:g}, {uy:g}, {uz:g})")
        ux, uy, uz = ux / m, uy / m, uz / m
        norm = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / norm, uy / norm, uz / norm
    rad = math.pi * degrees / 180.0
    c = math.cos(rad)
    s = math.sin(rad)
    k = 1.0 - c
    return np.array([
        [c + ux * ux * k, ux * uy * k - uz * s, ux * uz * k + uy * s],
        [uy * ux * k + uz * s, c + uy * uy * k, uy * uz * k - ux * s],
        [uz * ux * k - uy * s, uz * uy * k + ux * s, c + uz * uz * k],
    ])


def _about(center: np.ndarray, lin: np.ndarray) -> np.ndarray:
    """T(c) . lin . T(-c) as a 4x4 matrix."""
    m = np.eye(4)
    m[:3, :3] = lin
    m[:3, 3] = center - lin @ center
    return m


def decompose(M: np.ndarray, center: Sequence[float] = (0.0, 0.0, 0.0)) -> tuple[np.ndarray, float, np.ndarray]:
    """Split M = T(t) . T(c) . s R . T(-c) into (R 3x3, s, t), like CombinedTransform.

    s is the length of the first row of M's linear part; if M contains a reflection (a negative
    zoom), s is negative and R a proper rotation.  s == 0 gives R = identity.
    """
    M = np.asarray(M, dtype=float)
    c = np.asarray(center, dtype=float)
    lin = M[:3, :3]
    s = float(np.sqrt(np.sum(lin[0] ** 2)))
    if s == 0.0 or not math.isfinite(s):
        R = np.eye(3)
    else:
        R = lin / s
        if np.linalg.det(R) < 0:
            s = -s
            R = -R
    t = M[:3, 3] - (c - lin @ c)
    return R, s, t


def compose(R: np.ndarray, s: float, t: Sequence[float], center: Sequence[float] = (0.0, 0.0, 0.0)) -> np.ndarray:
    """The inverse of decompose: T(t) . T(c) . s R . T(-c)."""
    m = _about(np.asarray(center, dtype=float), s * np.asarray(R, dtype=float))
    m[:3, 3] += np.asarray(t, dtype=float)
    return m


# ---------------------------------------------------------------------------------------------
# program and evaluation (3Dscript's Animator)
# ---------------------------------------------------------------------------------------------


class Program:
    """A parsed script.  errors / warnings: ScriptError lists; ok: no errors."""

    def __init__(self, text: str):
        self.text = text
        try:
            self._build(text)
        except Exception as e:      # last resort: the editor parses on every keystroke
            self._failed(text, e)

    def _build(self, text: str) -> None:
        self._doc = _preprocess(text)
        self.actions: list[Action] = []
        self._line_tokens: list[tuple[_Instr, list[tuple[int, int, str]]]] = []
        last = 0
        for ins in self._doc.instrs:
            try:
                a = self._instruction(ins)
            except Exception as e:      # last resort for one line
                self._doc.error(ins.pos[0], f"Could not read this line (internal error: {type(e).__name__})")
                continue
            if a is not None:
                self.actions.append(a)
                last = max(last, a.end)
        self.frame_count = last + 1
        self.functions = self._doc.functions
        self.errors = sorted(self._doc.errors, key=lambda e: (e.line, e.column))
        self.warnings = sorted(self._doc.warnings, key=lambda e: (e.line, e.column))

    def _instruction(self, ins: _Instr) -> Action | None:
        p = _LineParser(ins.text)
        try:
            a = p.line()
        except _PErr as e:
            self._doc.error(ins.pos[min(e.pos, len(ins.pos) - 1)], _expected(e, p.ac))
            self._line_tokens.append((ins, p.tokens))
            return None
        self._line_tokens.append((ins, p.tokens))
        a.line = ins.line + 1
        for pos, msg in p.notes:
            self._doc.error(ins.pos[min(pos, len(ins.pos) - 1)], msg, "warning",
                            end=ins.pos[-1] if msg.startswith("Ignored") else None)
        a.macro_refs = [(name, ins.pos[j]) for name, j in p.macros]
        ok = True
        for name, off in a.macro_refs:
            fn = self._doc.functions.get(name)
            if fn is None and name in self._doc.broken:
                ok = False
            elif fn is None:
                self._doc.error(off, f"No macro for '{name}': define it in a script block "
                                     f"(script / function {name}(t) {{ ... }})",
                                end=off + len(name))
                ok = False
            elif len(fn.params) != 1:
                self._doc.error(off, f"Function '{name}' must take one parameter (the frame)",
                                end=off + len(name))
                ok = False
        if a.kind == "rotate" and all(isinstance(v, float) for v in a.axis) \
                and not any(a.axis):
            self._doc.error(ins.pos[-1] - 1, "The rotation axis must not be (0, 0, 0)")
            ok = False
        if a.kind == "change" and a.start < 0 <= a.end and a.start != a.end:
            self._doc.error(ins.pos[0], "A change cannot start before frame 0")
            ok = False
        return a if ok else None

    def _failed(self, text: str, exc: Exception) -> None:
        """An unexpected internal error: an empty program with one error (never an exception)."""
        if not isinstance(text, str):
            text = ""
        try:
            starts, ends = _split_lines(text)
        except Exception:
            starts, ends = [0], [len(text)]
        doc = _Doc(text, starts, ends)
        msg = f"The script could not be read (internal error: {type(exc).__name__})"
        doc.errors.append(ScriptError(1, 0, msg, 0, min(len(text), ends[0]) if ends else 0))
        self._doc = doc
        self.actions = []
        self._line_tokens = []
        self.frame_count = 1
        self.functions = doc.functions
        self.errors = list(doc.errors)
        self.warnings = []

    @property
    def ok(self) -> bool:
        return not self.errors

    def check(self, n_channels: int) -> list[ScriptError]:
        """Run-time problems for n_channels channels (channel numbers out of range)."""
        out = []
        for a in self.actions:
            if a.kind == "change" and a.scope == "channel" and not 0 <= a.channel < n_channels:
                ln = a.line - 1
                ls, le = self._doc.line_starts[ln], self._doc.line_ends[ln]
                m = re.search(r"channel\s+([+-]?\d+)", self.text[ls:le], re.I)
                off = ls + (m.start(1) if m else 0)
                end = ls + (m.end(1) if m else le - ls)
                msg = (f"Channel {a.channel + 1} does not exist (channels 1..{n_channels})"
                       if n_channels else "There are no channels")
                out.append(ScriptError(a.line, off - ls, msg, off, end))
        return out

    def evaluator(self, initial: State, center: Sequence[float] = (0.0, 0.0, 0.0)) -> "Evaluator":
        """An evaluator that caches the frames it computed (use it for scrubbing)."""
        return Evaluator(self, initial, center)

    def evaluate(self, frame: int, initial: State, center: Sequence[float] = (0.0, 0.0, 0.0)) -> State:
        """The state of one frame (frames are clamped to 0 .. frame_count - 1)."""
        return self.evaluator(initial, center).state(frame)

    def evaluate_all(self, initial: State, center: Sequence[float] = (0.0, 0.0, 0.0)) -> list[State]:
        ev = self.evaluator(initial, center)
        with _evaluation():
            return [ev.state(t) for t in range(self.frame_count)]

    def transform_at(self, frame: int, center: Sequence[float] = (0.0, 0.0, 0.0)) -> np.ndarray:
        """The transform of a frame (independent of the other properties)."""
        with _evaluation():
            tr = _Transforms(self, center)
            with tr.budget():
                return tr.at(frame)

    def used_macros(self) -> list[str]:
        return list(dict.fromkeys(n for a in self.actions for n, _ in a.macro_refs))


def parse(text: str) -> Program:
    """Parse a 3Dscript animation."""
    return Program(text)


@contextmanager
def _evaluation():
    """Evaluation raises AnimationError only (never RecursionError, OverflowError, ...)."""
    try:
        yield
    except AnimationError:
        raise
    except RecursionError:
        raise AnimationError("The animation is too deeply nested to evaluate") from None
    except MemoryError:
        raise AnimationError("Out of memory while evaluating the animation") from None
    except Exception as e:
        raise AnimationError(f"Could not evaluate the animation ({type(e).__name__}: {e})") from e


def _frame_index(frame: Any, frame_count: int) -> int:
    """frame as an int, clamped to 0 .. frame_count - 1."""
    try:
        f = float(frame)
    except OverflowError:                 # an int beyond the double range
        f = math.inf if frame > 0 else -math.inf
    if math.isnan(f):
        raise AnimationError(f"Invalid frame {frame!r}")
    return int(min(max(f, 0.0), frame_count - 1.0))


class _Transforms:
    def __init__(self, program: Program, center: Sequence[float]):
        self.p = program
        self.c = np.asarray(center, dtype=float)
        # the most recently used macro values and failures (macros are deterministic: an evicted
        # value is computed again, the same); enough for every value one frame needs, so scrubbing
        # and playing keep the values that every frame uses (values held after a line ended)
        self.cap = _MACRO_CACHE + 4 * sum(len(a.macro_refs) for a in program.actions)
        self.cache: OrderedDict[tuple[str, int], float] = OrderedDict()
        self.failed: dict[tuple[str, int], tuple[str, int]] = {}    # (message, line) of failures
        self.deadline: float | None = None      # time limit of the macros of the current frame

    @contextmanager
    def budget(self):
        """The macros evaluated inside share one time limit (_MAX_SECONDS); nested uses share
        the outermost one."""
        if self.deadline is not None:
            yield
            return
        self.deadline = time.perf_counter() + _MAX_SECONDS
        try:
            yield
        finally:
            self.deadline = None

    def value(self, v: float | str, t: int, a: Action) -> float:
        if isinstance(v, float):
            return v
        tc = min(a.end, max(a.start, t))
        key = (v, tc)
        cache = self.cache
        r = cache.get(key)
        if r is not None:
            cache.move_to_end(key)
            return r
        err = self.failed.get(key)
        if err is not None:          # a failed macro is not run again for the same frame
            raise AnimationError(*err)
        try:
            r = self.p._doc.runtime.evaluate(v, tc, self.deadline)
        except MacroError as e:
            err = (f"Macro '{v}' (frame {tc}): {e.message}", e.line or a.line)
            if not e.retry:
                self.failed[key] = err
                if len(self.failed) > self.cap:
                    del self.failed[next(iter(self.failed))]
            raise AnimationError(*err) from None
        cache[key] = r
        if len(cache) > self.cap:
            cache.popitem(last=False)
        return r

    def finite(self, v: float | str, t: int, a: Action, v0: float) -> float:
        r = self.value(v, t, a) if isinstance(v, str) else interpolate(t, a.start, a.end, v0, v, a.easing)
        if not math.isfinite(r):
            raise AnimationError(f"Invalid value {r} at frame {t}", a.line)
        return r

    def matrix(self, a: Action, t: int) -> np.ndarray:
        if a.kind == "rotate":
            angle = self.finite(a.values[0], t, a, 0.0)
            axis = [self.finite(v, t, a, v) if isinstance(v, str) else v for v in a.axis]
            if not any(axis):
                raise AnimationError(f"Invalid rotation axis {tuple(axis)} at frame {t}", a.line)
            return _about(self.c, rotation_matrix(axis, angle))
        if a.kind == "zoom":
            return _about(self.c, self.finite(a.values[0], t, a, 1.0) * np.eye(3))
        m = np.eye(4)
        for k, v in enumerate(a.values):
            m[k, 3] = self.finite(v, t, a, 0.0)
        return m

    def at(self, t: int) -> np.ndarray:
        t = _frame_index(t, self.p.frame_count)
        M = np.eye(4)
        for a in self.p.actions:
            if a.kind == "change":
                continue
            if a.kind == "reset":
                if t >= a.start:
                    M = np.eye(4)
                continue
            M = self.matrix(a, t) @ M
        return M


def _to_arrays(initial: State) -> tuple[np.ndarray, np.ndarray]:
    ch = np.empty((len(initial.channels), len(_CH_SLOTS)))
    defaults = default_channel()
    for c, d in enumerate(initial.channels):
        for k, (key, comp) in enumerate(_CH_SLOTS):
            v = d.get(key, defaults[key])
            ch[c, k] = float(v[comp]) if comp >= 0 else float(v)
    gl = np.empty(len(_GL_SLOTS))
    gdef = default_globals()
    for k, (key, comp) in enumerate(_GL_SLOTS):
        v = initial.globals.get(key, gdef[key])
        gl[k] = float(v[comp]) if comp >= 0 else float(v)
    return ch, gl


def _dicts(slots: tuple[tuple[str, int], ...], row: np.ndarray, base: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    tuples: dict[str, list[float]] = {}
    for k, (key, comp) in enumerate(slots):
        v = float(row[k])
        if comp >= 0:
            tuples.setdefault(key, [0.0, 0.0, 0.0])[comp] = v
        else:
            out[key] = v
    for key, v in tuples.items():
        out[key] = tuple(v)
    return out


_Writer = tuple  # (action, value (float or macro name), first frame, last frame it sets the slot)


class Evaluator:
    """Evaluation with 3Dscript's semantics (Animator: the frames 0, 1, .. t one after the other:
    each frame starts from the previous one, the change lines active at the frame set their
    slots in script order, an interpolation starts from the value at its start frame).

    Computed directly for any frame: the value of a slot at frame t is set by the last line (in
    script order) that sets it at t (a macro: at start..end; an interpolation: at start+1..end, it
    keeps the value at its start frame; 'At frame': at its frame); else it is the value at the
    last frame before t at which a line set it (else the initial value).  So frame 100000 costs
    as much as frame 10, and memory does not grow with the frame number or the frames visited (the
    values at the start frames of interpolations, the last _KEEP frames and the most recently used
    macro values are cached).  The macros of one request share _MAX_SECONDS; a request that runs
    out of time keeps what it computed, so the next request continues.  Raises AnimationError only.
    """

    _KEEP = 256

    def __init__(self, program: Program, initial: State, center: Sequence[float] = (0.0, 0.0, 0.0)):
        self.program = program
        with _evaluation():
            self.initial = initial.copy()
            self.n_channels = len(initial.channels)
            bad = program.check(self.n_channels)
            if bad:
                raise AnimationError(bad[0].message, bad[0].line)
            self._ch0, self._gl0 = _to_arrays(initial)
            self._tr = _Transforms(program, center)
            self._changes = [a for a in program.actions if a.kind == "change"]
            self._writers = self._find_writers()
            # start frames of the interpolations of each slot, and the slot's values there
            self._starts = {key: sorted({a.start for a, v, lo, hi in w if not isinstance(v, str) and a.start < a.end})
                            for key, w in self._writers.items()}
            self._memo: dict[tuple[int, int], dict[int, float]] = {key: {} for key in self._writers}
            self._frames: OrderedDict[int, tuple[np.ndarray, np.ndarray]] = OrderedDict()

    @property
    def frame_count(self) -> int:
        return self.program.frame_count

    def _find_writers(self) -> dict[tuple[int, int], list[_Writer]]:
        """(channel, slot) -> the lines that set it, in script order (channel -1: globals)."""
        writers: dict[tuple[int, int], list[_Writer]] = {}
        for a in self._changes:
            if a.scope == "global":
                chans: Sequence[int] = (-1,)
            elif a.scope == "all":
                chans = range(self.n_channels)
            else:
                chans = (a.channel,)
            for slot, v in zip(a.prop.slots, a.values):
                lo = a.start if (isinstance(v, str) or a.start == a.end) else a.start + 1
                hi = a.end
                if hi < max(lo, 0):          # never sets a frame >= 0
                    continue
                for c in chans:
                    writers.setdefault((c, slot), []).append((a, v, lo, hi))
        return writers

    def _initial(self, key: tuple[int, int]) -> float:
        c, slot = key
        return self._gl0[slot] if c < 0 else self._ch0[c, slot]

    def _value(self, t: int, key: tuple[int, int]) -> float:
        entries = self._writers[key]
        for w in reversed(entries):
            if w[2] <= t <= w[3]:
                return self._write(w, t, key)
        # no line sets the slot at t: the value of the last frame before t at which one did
        # (all lines that set it before t end before t)
        tp = -1
        for a, v, lo, hi in entries:
            if lo < t and hi > tp:
                tp = hi
        if tp < 0:
            return self._initial(key)
        for w in reversed(entries):
            if w[2] <= tp <= w[3]:
                return self._write(w, tp, key)
        raise AssertionError("no writer at the last frame")      # unreachable

    def _write(self, w: _Writer, t: int, key: tuple[int, int]) -> float:
        a, v = w[0], w[1]
        if isinstance(v, str):
            return self._tr.value(v, t, a)
        if t >= a.end:
            return v
        return interpolate(t, a.start, a.end, float(self._start_value(a.start, key)), v, a.easing)

    def _start_value(self, s: int, key: tuple[int, int]) -> float:
        """The value of a slot at the start frame s of one of its interpolations."""
        memo = self._memo[key]
        if s not in memo:
            # in increasing order, so the value at a start frame only needs earlier ones (no recursion)
            for f in self._starts[key]:
                if f > s:
                    break
                if f not in memo:
                    memo[f] = self._value(f, key)
        return memo[s]

    def _compute(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        # 3Dscript runs the macros of every change line active at a frame (script order), even
        # when a later line overwrites the value: the same errors at the same frames
        for a in self._changes:
            if a.start <= t <= a.end and (a.scope != "all" or self.n_channels):
                for v in a.values:
                    if isinstance(v, str):
                        self._tr.value(v, t, a)
        ch = self._ch0.copy()
        gl = self._gl0.copy()
        for key in self._writers:
            c, slot = key
            if c < 0:
                gl[slot] = self._value(t, key)
            else:
                ch[c, slot] = self._value(t, key)
        return ch, gl

    def _arrays(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        r = self._frames.get(t)
        if r is None:
            r = self._compute(t)
            self._frames[t] = r
            if len(self._frames) > self._KEEP:
                self._frames.popitem(last=False)
        else:
            self._frames.move_to_end(t)
        return r

    def arrays(self, frame: int) -> tuple[np.ndarray, np.ndarray]:
        """Copies of (channels (n, 24), globals (18,)) in ExtendedRenderingState order."""
        with _evaluation(), self._tr.budget():
            ch, gl = self._arrays(_frame_index(frame, self.program.frame_count))
            return ch.copy(), gl.copy()

    def transform(self, frame: int) -> np.ndarray:
        with _evaluation(), self._tr.budget():
            return self._tr.at(frame)

    def state(self, frame: int) -> State:
        with _evaluation(), self._tr.budget():
            t = _frame_index(frame, self.program.frame_count)
            ch, gl = self._arrays(t)
            chans = [_dicts(_CH_SLOTS, ch[c], self.initial.channels[c]) for c in range(self.n_channels)]
            return State(t, self._tr.at(t), chans, _dicts(_GL_SLOTS, gl, self.initial.globals))


# ---------------------------------------------------------------------------------------------
# completion (3Dscript's AnimationCompletionProvider)
# ---------------------------------------------------------------------------------------------


def _placeholders(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"<[^<>]*>", text)]


def _cursor_line(text: str, caret: int) -> tuple[str, list[int], int, _Doc] | None:
    """Preprocessor.getLineForCursor: the caret's line up to the caret, dash-expanded, with the
    document offset of every char (plus the caret) and the offset where the caret's line starts."""
    doc = _preprocess(text)
    ln = doc.line_of(caret)
    ls = doc.line_starts[ln]
    for s, e in doc.blocks:
        if s <= caret <= e:
            return None
        if e < caret and doc.line_of(e) == ln:
            ls = max(ls, e)
    raw = text[ls:caret]
    if "//" in raw or len(raw) > MAX_LINE:
        return None
    i = 0
    while i < len(raw) and raw[i] <= " ":
        i += 1
    line = raw[i:]
    base = ls + i
    if line.rstrip().endswith(":"):
        return None
    if line.startswith("-"):
        rest = line[1:]
        k = 0
        while k < len(rest) and rest[k] <= " ":
            k += 1
        rest = rest[k:]
        before = [(hs, he) for hs, he in doc.headers if he <= ls]
        if not before:
            return None
        hs, he = before[-1]
        if he - hs > MAX_LINE:
            return None
        htext, hpos = text[hs:he - 1], list(range(hs, he - 1))
        return htext + " " + rest, hpos + [base] + list(range(base + 1 + k, caret + 1)), ls, doc
    return line, list(range(base, caret + 1)), ls, doc


def _value_description(ac: _Ac, state: State | None, ranges: dict | None) -> str:
    prop = ac.prop
    if prop is None:
        return ""
    parts = [prop.help]
    slots = _CH_SLOTS if prop.is_channel else _GL_SLOTS

    def current(d: dict) -> str:
        vals = []
        for slot in prop.slots:
            key, comp = slots[slot]
            v = d[key]
            vals.append(f"{float(v[comp] if comp >= 0 else v):g}")
        return vals[0] if len(vals) == 1 else "(" + ", ".join(vals) + ")"

    if state is not None:
        try:
            if not prop.is_channel:
                parts.append(f"Now: {current(state.globals)}.")
            elif ac.channel is not None and ac.channel >= 0:
                parts.append(f"Now: {current(state.channels[ac.channel])}.")
            else:
                parts.append("Now: " + "; ".join(f"channel {c + 1}: {current(d)}"
                                                 for c, d in enumerate(state.channels)) + ".")
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    if ranges:
        r = ranges.get(prop.keyword)
        if isinstance(r, list) and ac.channel is not None and 0 <= ac.channel < len(r):
            r = r[ac.channel]
        elif isinstance(r, list):
            r = r[0] if r else None
        if r is not None:
            parts.append(f"Range: {r[0]:g} .. {r[1]:g}.")
    return " ".join(p for p in parts if p)


def complete(text: str, caret: int, n_channels: int | None = None, state: State | None = None,
             ranges: dict[str, Any] | None = None, channel_names: Sequence[str] | None = None) -> list[Completion]:
    """3Dscript's completion offers at the caret, filtered by the typed prefix.

    n_channels: offer the channel numbers 1..n after 'change channel '.
    state / ranges: shown in the descriptions of value templates (current value, valid range;
    ranges maps a property keyword to (lo, hi) or a per-channel list of (lo, hi)).
    Never raises (an internal error gives no offers).
    """
    try:
        return _complete(text, caret, n_channels, state, ranges, channel_names)
    except Exception:
        return []


def _complete(text: str, caret: int, n_channels: int | None, state: State | None,
              ranges: dict[str, Any] | None, channel_names: Sequence[str] | None) -> list[Completion]:
    caret = max(0, min(int(caret), len(text)))
    found = _cursor_line(text, caret)
    if found is None:
        return []
    line, pos, line_start, doc = found
    p = _LineParser(line, completing=True)
    try:
        p.line()
    except _PErr:
        pass
    if p.ac is None:
        return []
    out = _offers(p.ac, line, pos, caret, n_channels, state, ranges, channel_names)
    if not out:
        # a longer keyword is still possible (e.g. 'intensity g' -> 'intensity gamma')
        for ch in reversed(p.choices):
            if ch is p.ac:
                continue
            typed = line[ch.pos:]
            if ch.named is not None:
                if any(_is_prefix_of(typed, n) and _match_kw(typed, 0, n) < 0 for n in ch.named):
                    out = _offers(ch, line, pos, caret, n_channels, state, ranges, channel_names)
                    break
                continue
            opts = [o for o in ch.all_options if _is_prefix_of(typed, o)]
            if any(_match_kw(typed, 0, o) < 0 for o in opts):
                ch = _Ac("choice", ch.pos, opts, ch.all_options)
                out = _offers(ch, line, pos, caret, n_channels, state, ranges, channel_names)
                break
    if not out and p.macros and p.macros[-1][1] + len(p.macros[-1][0]) == len(line):
        name, j = p.macros[-1]
        for fn in doc.functions.values():
            if fn.name.lower().startswith(name.lower()) and len(fn.params) == 1:
                out.append(Completion(fn.name, fn.name + " ", pos[j], caret, "macro", [],
                                      f"function {fn.name}(t), line {fn.line}"))
    return [c for c in out if c.replace_start >= line_start]


def _offers(ac: _Ac, line: str, pos: list[int], caret: int, n_channels: int | None, state: State | None,
            ranges: dict | None, channel_names: Sequence[str] | None) -> list[Completion]:
    start = pos[min(ac.pos, len(pos) - 1)]
    typed = line[ac.pos:]
    out: list[Completion] = []

    def add(label, insert, kind, desc="", ph=None, at=None):
        out.append(Completion(label, insert, start if at is None else at, caret, kind,
                              _placeholders(insert) if ph is None else ph, desc))

    if ac.kind == "choice":
        if ac.named is not None:
            first = ac.all_options[0]
            if typed.strip() == "" or (typed.strip() == "(" and first.startswith("(")):
                add(first, first, "template", _value_description(ac, state, ranges))
            for name in ac.named:
                if _is_prefix_of(typed, name):
                    add(name, name + " ", "value", KEYWORD_HELP.get(name, ""), [])
            return out
        kind = "transition" if set(ac.all_options) == set(TRANSITIONS) else "keyword"
        for o in ac.options:
            if o == TRANSLATE_BY_TRIPLE:
                add(o, "by (<dx>, <dy>, <dz>)", "template", KEYWORD_HELP[o])
            elif o == "(none)":
                add(o, "", kind, KEYWORD_HELP[o], [])
            else:
                add(o, o + " ", kind, KEYWORD_HELP.get(o, ""), [])
        return out
    if ac.kind == "string":
        if ac.string and _is_prefix_of(typed, ac.string):
            add(ac.string, ac.string + " ", "keyword", KEYWORD_HELP.get(ac.string, ""), [])
        return out
    t = typed.strip()
    if ac.kind in ("integer", "real"):
        if t not in ("", "-", "+"):
            return out
        at = caret if t else None          # after a sign: insert at the caret, as 3Dscript
        if ac.kind == "integer" and ac.descs[0] == "<channel>" and n_channels and not t:
            for c in range(1, n_channels + 1):
                name = channel_names[c - 1] if channel_names and c - 1 < len(channel_names) else ""
                add(str(c), f"{c} ", "channel", name, [])
            return out
        add(ac.descs[0], ac.descs[0], "template",
            _value_description(ac, None, None) if ac.kind == "integer" else _value_description(ac, state, ranges),
            at=at)
        return out
    if t not in ("", "("):
        return out
    tpl = "(" + ", ".join(ac.descs) + ")"
    add(tpl, tpl, "template", _value_description(ac, state, ranges))
    return out


# ---------------------------------------------------------------------------------------------
# diagnostics and highlighting
# ---------------------------------------------------------------------------------------------


def diagnostics(text: str, n_channels: int | None = None) -> list[ScriptError]:
    """All errors and warnings of a script (sorted by position)."""
    prog = Program(text)
    out = prog.errors + prog.warnings
    if n_channels is not None:
        try:
            out += prog.check(n_channels)
        except Exception:
            pass
    return sorted(out, key=lambda e: (e.start, e.severity))


def line_errors(text: str, n_channels: int | None = None) -> list[ScriptError]:
    """The errors of a script (no warnings), for the editor's gutter and message bar."""
    return [e for e in diagnostics(text, n_channels) if e.severity == "error"]


_SCRIPT_TOKEN = re.compile(r"""
    (?P<comment>//[^\n]*|/\*.*?(?:\*/|$))
  | (?P<number>\b(?:0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?)|\.\d+(?:[eE][+-]?\d+)?)
  | (?P<keyword>\b(?:script|function|return|if|else|while|do|for|break|continue|true|false|PI|NaN)\b)
  | (?P<macro>\b[A-Za-z_]\w*(?=\s*\())
""", re.X | re.S)


def highlight(text: str, program: Program | None = None) -> list[Span]:
    """Highlighting spans for the whole document.

    Token spans come first, sorted by start (an enclosing span, e.g. a script block, before the
    tokens inside it, so apply them in order); the error and warning spans (underlines) follow.
    Never raises (an internal error gives the underlines only).
    """
    prog = program if program is not None else Program(text)
    try:
        spans = _token_spans(text, prog)
    except Exception:
        spans = []
    spans += sorted((Span(e.start, e.end, e.severity) for e in prog.errors + prog.warnings),
                    key=lambda sp: sp.start)
    return spans


def _token_spans(text: str, prog: Program) -> list[Span]:
    doc = prog._doc
    spans: list[Span] = []
    for s, e in doc.comments:
        spans.append(Span(s, e, "comment"))
    for s, e in doc.blocks:
        spans.append(Span(s, e, "script"))
        for m in _SCRIPT_TOKEN.finditer(text, s, e):
            spans.append(Span(m.start(), m.end(), m.lastgroup))
    for hs, he in doc.headers:
        if he - hs > MAX_LINE:
            continue
        p = _LineParser(text[hs:he - 1])
        try:
            p.line()
        except _PErr:
            pass
        for a, b, kind in p.tokens:
            spans.append(Span(hs + a, hs + b, kind))
    for ins, toks in prog._line_tokens:
        line_start = doc.line_starts[ins.line]
        for a, b, kind in toks:
            s = ins.pos[min(a, len(ins.pos) - 1)]
            e = ins.pos[min(b - 1, len(ins.pos) - 1)] + 1 if b > a else s
            if ins.dash and s < line_start:
                continue
            spans.append(Span(s, e, kind))
    spans.sort(key=lambda sp: (sp.start, -sp.end))
    return spans


def macro_skeleton(name: str) -> str:
    """The text 3Dscript appends for an undefined macro name."""
    return "script\n" + f"function {name}(t) {{\n" + "\treturn 0;\n" + "}\n"


def undefined_macros(text: str) -> list[str]:
    """Macro names used in the animation lines without a function (never raises)."""
    try:
        prog = Program(text)
        names = []
        for ins in prog._doc.instrs:
            p = _LineParser(ins.text)
            try:
                p.line()
            except _PErr:
                pass
            names += [n for n, _ in p.macros if n not in prog.functions]
        return list(dict.fromkeys(names))
    except Exception:
        return []


def continue_list(line: str) -> str:
    """Text to insert after Enter on this line: '- ' after a ':' line or a '- ' line, else ''."""
    if not isinstance(line, str):
        return ""
    s = line.strip()
    return "- " if s.endswith(":") or s.startswith("-") else ""


# ---------------------------------------------------------------------------------------------
# recording (Default3DRecordingProvider, RecordingProvider, AnimationEditor.recordTransitionEnd)
# ---------------------------------------------------------------------------------------------


def _euler(R: np.ndarray) -> tuple[float, float, float]:
    """Transform.guessEulerAngles: (about x, about y, about z) in radians, R = Ry Rz Rx."""
    m = np.asarray(R, dtype=float)
    if m[1, 0] > 0.998:
        heading, attitude, bank = math.atan2(m[0, 2], m[2, 2]), math.pi / 2, 0.0
    elif m[1, 0] < -0.998:
        heading, attitude, bank = math.atan2(m[0, 2], m[2, 2]), -math.pi / 2, 0.0
    else:
        heading = math.atan2(-m[2, 0], m[0, 0])
        bank = math.atan2(-m[1, 2], m[1, 1])
        attitude = math.asin(max(-1.0, min(1.0, m[1, 0])))
    return bank, heading, attitude


def _near(v: float, w: float) -> bool:
    return abs(v - w) < 1e-5


def _transform_lines(R: np.ndarray, scale: float, translation: Sequence[float], skip_zero: bool) -> str:
    ex, ey, ez = _euler(R)
    dx, dy, dz = (float(v) for v in translation)
    out = []
    if not (skip_zero and _near(ex, 0)):
        out.append(f"- {ROTATE} {_fmt1(math.degrees(ex))} {DEGREES} {VERTICALLY}\n")
    if not (skip_zero and _near(ez, 0)):
        out.append(f"- {ROTATE} {_fmt1(math.degrees(ez))} {DEGREES} {AROUND} (0, 0, 1)\n")
    if not (skip_zero and _near(ey, 0)):
        out.append(f"- {ROTATE} {_fmt1(math.degrees(ey))} {DEGREES} {HORIZONTALLY}\n")
    if not (skip_zero and _near(scale, 1)):
        out.append(f"- {ZOOM} {_fmt1(scale)}\n")
    if not (skip_zero and _near(dx, 0) and _near(dy, 0) and _near(dz, 0)):
        out.append(f"- {TRANSLATE} {BY} ({_fmt1(dx)}, {_fmt1(dy)}, {_fmt1(dz)})\n")
    return "".join(out)


def record_transformation(rotation: np.ndarray, scale: float, translation: Sequence[float],
                          frame: str | int = "X") -> str:
    """3Dscript's 'Record transformation': M = T(t) . T(c) . s R . T(-c) as script text."""
    return f"At frame {frame}:\n- {RESET}\n" + _transform_lines(rotation, abs(scale), translation, True)


def record_transformation_matrix(M: np.ndarray, center: Sequence[float], frame: str | int = "X") -> str:
    R, s, t = decompose(M, center)
    return record_transformation(R, s, t, frame)


def record_transition(M0: np.ndarray, M1: np.ndarray, center: Sequence[float], start: int, end: int) -> str:
    """'Stop recording transition': the relative transform M1 . M0^-1 over frames start..end
    ('' if nothing changed)."""
    try:
        m = np.asarray(M1, dtype=float) @ np.linalg.inv(np.asarray(M0, dtype=float))
    except np.linalg.LinAlgError:       # M0 singular (zoom 0): no relative transform
        return ""
    R, s, t = decompose(m, center)
    body = _transform_lines(R, abs(s), t, True)
    return f"From frame {start} to frame {end}:\n{body}" if body else ""


# Record > Key frame (not in 3Dscript): decimals of the numbers it writes, and the smallest change
# it writes (smaller ones are rounding: a key frame on the view the script ends with adds nothing)
_KEY_DEG, _KEY_ZOOM, _KEY_SHIFT, _KEY_AXIS = 2, 4, 3, 4
_KEY_MIN_DEG, _KEY_MIN_ZOOM, _KEY_MIN_SHIFT = 0.05, 1e-3, 5e-3


def _fmt(x: float, decimals: int) -> str:
    """*x* with at most *decimals* decimals and no trailing zeros ("12.5", "90", never "-0")."""
    s = f"{float(x):.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _fmt_zoom(f: float) -> str:
    """A zoom factor with at least _KEY_ZOOM decimals and 5 significant digits ("1.5", "0.11124")."""
    a = abs(float(f))
    extra = -math.floor(math.log10(a)) if 0.0 < a < 1.0 else 0
    return _fmt(f, _KEY_ZOOM + extra)


def _triple(v: Sequence[float], decimals: int) -> str:
    """'(x, y, z)' with _fmt, or '' if all three are 0 at that precision."""
    parts = [_fmt(x, decimals) for x in v]
    return "" if all(p == "0" for p in parts) else f"({', '.join(parts)})"


def _euler_exact(R: np.ndarray) -> tuple[float, float, float]:
    """(about x, about y, about z) in radians with R = Ry Rz Rx, like _euler but exact up to the
    singular case (3Dscript's guessEulerAngles snaps to +-90 degrees about z within 3.6 degrees)."""
    m = np.asarray(R, dtype=float)
    ez = math.asin(max(-1.0, min(1.0, float(m[1, 0]))))
    if math.hypot(m[0, 0], m[2, 0]) > 1e-9:      # cos(ez) > 0
        return math.atan2(-m[1, 2], m[1, 1]), math.atan2(-m[2, 0], m[0, 0]), ez
    return 0.0, math.atan2(m[0, 2], m[2, 2]), ez  # +-90 degrees about z: only the sum / difference counts


def axis_angle(R: np.ndarray) -> tuple[np.ndarray, float]:
    """(unit axis, degrees in [0, 180]) of the rotation R, so that rotation_matrix(axis, degrees)
    gives R (the smaller of the two angles; the identity gives (0, 1, 0) and 0)."""
    m = np.asarray(R, dtype=float)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr >= max(m[0, 0], m[1, 1], m[2, 2]):     # quaternion, Shepperd's method
        w = 0.5 * math.sqrt(max(1.0 + tr, 0.0))
        x, y, z = (m[2, 1] - m[1, 2]) / (4 * w), (m[0, 2] - m[2, 0]) / (4 * w), (m[1, 0] - m[0, 1]) / (4 * w)
    elif m[0, 0] >= m[1, 1] and m[0, 0] >= m[2, 2]:
        x = 0.5 * math.sqrt(max(1.0 + m[0, 0] - m[1, 1] - m[2, 2], 0.0))
        w, y, z = (m[2, 1] - m[1, 2]) / (4 * x), (m[0, 1] + m[1, 0]) / (4 * x), (m[0, 2] + m[2, 0]) / (4 * x)
    elif m[1, 1] >= m[2, 2]:
        y = 0.5 * math.sqrt(max(1.0 + m[1, 1] - m[0, 0] - m[2, 2], 0.0))
        w, x, z = (m[0, 2] - m[2, 0]) / (4 * y), (m[0, 1] + m[1, 0]) / (4 * y), (m[1, 2] + m[2, 1]) / (4 * y)
    else:
        z = 0.5 * math.sqrt(max(1.0 + m[2, 2] - m[0, 0] - m[1, 1], 0.0))
        w, x, y = (m[1, 0] - m[0, 1]) / (4 * z), (m[0, 2] + m[2, 0]) / (4 * z), (m[1, 2] + m[2, 1]) / (4 * z)
    if w < 0:
        w, x, y, z = -w, -x, -y, -z
    n = math.sqrt(x * x + y * y + z * z)
    if n < 1e-15:
        return np.array([0.0, 1.0, 0.0]), 0.0
    return np.array([x, y, z]) / n, math.degrees(2.0 * math.atan2(n, w))


def _rotate_line(axis: Sequence[float], degrees: float) -> str:
    """'- rotate by <d> degrees horizontally | vertically | around (x, y, z)' ('' for 0 degrees):
    horizontally / vertically when the axis is the screen's y / x axis, in either direction."""
    a = [_fmt(v, _KEY_AXIS) for v in axis]
    for sign in (1.0, -1.0):
        one = _fmt(sign, 0)
        if a == ["0", one, "0"]:
            return _rotate_text(sign * degrees, HORIZONTALLY)
        if a == [one, "0", "0"]:
            return _rotate_text(sign * degrees, VERTICALLY)
    return _rotate_text(degrees, f"{AROUND} ({', '.join(a)})")


def _rotate_text(degrees: float, how: str) -> str:
    d = _fmt(degrees, _KEY_DEG)
    return "" if d == "0" else f"- {ROTATE} {d} {DEGREES} {how}\n"


def _view_lines(R: np.ndarray, scale: float, translation: Sequence[float]) -> str:
    """The lines of _transform_lines (zeros left out), exact and with more decimals."""
    ex, ey, ez = _euler_exact(R)
    out = [_rotate_text(math.degrees(ex), VERTICALLY), _rotate_text(math.degrees(ez), f"{AROUND} (0, 0, 1)"),
           _rotate_text(math.degrees(ey), HORIZONTALLY)]
    zoom = _fmt_zoom(scale)
    if zoom != "1":
        out.append(f"- {ZOOM} {zoom}\n")
    shift = _triple(translation, _KEY_SHIFT)
    if shift:
        out.append(f"- {TRANSLATE} {BY} {shift}\n")
    return "".join(out)


def record_view(rotation: np.ndarray, scale: float, translation: Sequence[float], frame: int = 0) -> str:
    """'Record > Key frame' on a script that does not move the view yet: this view from *frame* on
    (like record_transformation, with exact angles and more decimals, as the motions recorded next
    start from it)."""
    return f"At frame {frame}:\n- {RESET}\n" + _view_lines(rotation, scale, translation)


def record_motion(start_pose: tuple[np.ndarray, float, Sequence[float]],
                  end_pose: tuple[np.ndarray, float, Sequence[float]], start: int, end: int) -> str:
    """'Record > Key frame': lines that move the view from *start_pose*, the script's view at frame
    *start*, to *end_pose* over the frames start..end ('' if the two views are the same: a turn
    below 0.05 degrees, a zoom change below 0.1 % and a shift below 0.005 units count as none).
    Poses are (R, s, t) as decompose() gives them; the lines belong at the end of the script, after
    its own transformation lines.

    The path is the direct one: a rotation about one fixed axis by the smaller angle (at most 180
    degrees: a longer turn needs a key frame in between), zoom and translation changing linearly.
    The rotation and zoom are about the volume centre where it is on the screen, as when the 3D
    view is turned: a translation t0 at the start is taken out before them and put back after them
    (two "At frame" lines), so the translation goes straight from t0 to t1 instead of swinging round
    with the rotation.  Both poses must use decompose()'s convention: for a mirrored start (s0 < 0) the
    end's zoom is negative too (a camera shows such a view as a 180-degree turn in the screen plane with
    zoom |s|: undo that turn first), else the zoom factor passes through 0.  AnimationError if the start
    view has zoom 0 or the frames are not -MAX_FRAME <= start <= end <= MAX_FRAME.
    """
    R0, s0, t0 = start_pose
    R1, s1, t1 = end_pose
    s0, s1 = float(s0), float(s1)
    if not -MAX_FRAME <= start <= end <= MAX_FRAME:
        raise AnimationError(f"Frames {start} – {end}: a script's frames are -{MAX_FRAME} … {MAX_FRAME}")
    if s0 == 0.0 or not (math.isfinite(s0) and math.isfinite(s1)):
        raise AnimationError(f"The view at frame {start} has a zoom of {s0:g}: no motion can start from it")
    axis, degrees = axis_angle(np.asarray(R1, dtype=float) @ np.asarray(R0, dtype=float).T)
    t0 = np.asarray(t0, dtype=float).reshape(3)
    t1 = np.asarray(t1, dtype=float).reshape(3)
    rotate = _rotate_line(axis, degrees) if degrees >= _KEY_MIN_DEG else ""
    f = s1 / s0
    zoom_line = f"- {ZOOM} {_fmt_zoom(f)}\n" if abs(f - 1.0) >= _KEY_MIN_ZOOM else ""
    d = t1 - t0
    shift = _triple(d, _KEY_SHIFT) if float(np.max(np.abs(d))) >= _KEY_MIN_SHIFT else ""
    body = rotate + zoom_line + (f"- {TRANSLATE} {BY} {shift}\n" if shift else "")
    if not body:
        return ""
    out = f"From frame {start} to frame {end}:\n{body}"
    back = _triple(t0, _KEY_SHIFT)
    if back and (rotate or zoom_line):
        out = (f"At frame {start} {TRANSLATE} {BY} {_triple(-t0, _KEY_SHIFT)}\n" + out
               + f"At frame {start} {TRANSLATE} {BY} {back}\n")
    return out


def record_contrast(channels: Sequence[dict[str, Any]], globals_: dict[str, Any], frame: str | int = "X") -> str:
    """3Dscript's 'Record contrast' (values printed like Java doubles)."""
    j = _java_double
    out = [f"At frame {frame}:\n"]
    for c, d in enumerate(channels, start=1):
        col = d["color"]
        out.append(f"- change channel {c} intensity to ({j(d['min intensity'])}, {j(d['max intensity'])}, "
                   f"{j(d['intensity gamma'])})\n")
        out.append(f"- change channel {c} alpha to ({j(d['min alpha'])}, {j(d['max alpha'])}, "
                   f"{j(d['alpha gamma'])})\n")
        out.append(f"- change channel {c} color to ({j(col[0])}, {j(col[1])}, {j(col[2])})\n")
        lut = "image lookup table" if d["lookup table"] > 0 else "fixed channel color"
        out.append(f"- change channel {c} lookup table to {lut}\n")
        out.append(f"- change channel {c} light to ({j(d['object light'])}, {j(d['diffuse light'])}, "
                   f"{j(d['specular light'])}, {j(d['shininess'])})\n")
        lv = float(d["lighting"])    # 3Dscript writes on / off; a value in between (a blend) as the number
        out.append(f"- change channel {c} lighting to {'off' if lv == 0 else (j(lv) if 0 < lv < 1 else 'on')}\n")
        out.append(f"- change channel {c} weight to {j(d['weight'])}\n")
    alg = float(globals_["rendering algorithm"])
    name = (("mean intensity" if alg <= -2.5 else "minimum intensity" if alg <= -1.5 else "maximum intensity")
            if alg < 0 else ("independent transparency" if _jround(alg) == 0 else "combined transparency"))
    bg = globals_["background color"]
    out.append(f"- change rendering algorithm to {name}\n")
    out.append(f"- change background color to ({j(bg[0])}, {j(bg[1])}, {j(bg[2])})\n")
    return "".join(out)


def record_cropping(channels: Sequence[dict[str, Any]], frame: str | int = "X") -> str:
    """3Dscript's 'Record cropping' (the values of the first channel, for all channels)."""
    j = _java_double
    d = channels[0]
    return (f"At frame {frame}:\n"
            f"- change all channels' bounding box x to ({j(d['bounding box min x'])}, {j(d['bounding box max x'])})\n"
            f"- change all channels' bounding box y to ({j(d['bounding box min y'])}, {j(d['bounding box max y'])})\n"
            f"- change all channels' bounding box z to ({j(d['bounding box min z'])}, {j(d['bounding box max z'])})\n"
            f"- change all channels' front/back clipping to ({j(d['front clipping'])}, {j(d['back clipping'])})\n")


# ---------------------------------------------------------------------------------------------
# examples (3Dscript gallery and wiki; front clipping in the per-channel form)
# ---------------------------------------------------------------------------------------------

EXAMPLES: list[tuple[str, str]] = [
    ("Full rotation (README)",
     "From frame 0 to frame 200 rotate by 360 degrees horizontally\n"),
    ("Rotation with ease-in (wiki)",
     "From frame 0 to frame 100 rotate by 360 degrees horizontally ease-in\n"),
    ("Rotate and fade out channel 1 (manual)",
     "From frame 0 to frame 180:\n"
     "- rotate by 360 degrees horizontally\n"
     "- change channel 1 weight to 0\n"),
    ("Rotation around two axes, scroll-through (gallery 1)",
     "At frame 0:\n"
     "- change all channels' front clipping to 0\n"
     "\n"
     "At frame 0:\n"
     "- rotate by 20 degrees around (0, 0, 1)\n"
     "\n"
     "From frame 0 to frame 400:\n"
     "- rotate by 360 degrees horizontally\n"
     "- rotate by 60 degrees vertically\n"
     "- change all channels' front clipping to 200\n"
     "\n"
     "From frame 400 to frame 600:\n"
     "- change all channels' front clipping to 600\n"),
    ("Time-lapse with rotation and zoom (gallery 2)",
     "At frame 0:\n"
     "- change channel 1 intensity to (130.0, 2000.0, 0.2)\n"
     "- change channel 1 alpha to (130.0, 2000.0, 0.2)\n"
     "- change channel 1 color to (255.0, 255.0, 255.0)\n"
     "- change channel 1 weight to 1.0\n"
     "- change all channels' front/back clipping to (-5000, 5000)\n"
     "- change rendering algorithm to maximum intensity\n"
     "- change timepoint to 0\n"
     "- reset transformation\n"
     "- zoom by a factor of 0.8\n"
     "\n"
     "From frame 0 to frame 560 change timepoint to 480\n"
     "From frame 200 to frame 520 rotate by -360 degrees vertically\n"
     "From frame 200 to frame 560 zoom by a factor of 1.8 ease-in\n"),
    ("Pivoting and channel switching with a macro (gallery 3)",
     "At frame 0:\n"
     "- zoom by a factor of 0.6\n"
     "- rotate by 180 degrees around (0, 0, 1)\n"
     "- change all channels' front clipping to -1000\n"
     "\n"
     "From frame 20 to frame 260 rotate by pivot degrees horizontally\n"
     "\n"
     "From frame 0 to frame 260 zoom by a factor of 2 ease-out\n"
     "From frame 0 to frame 20 rotate by -60 degrees vertically ease-out\n"
     "\n"
     "From frame 80 to frame 90:\n"
     "- change channel 2 weight to 0\n"
     "- change channel 3 weight to 0\n"
     "\n"
     "From frame 140 to frame 150:\n"
     "- change channel 1 weight to 0\n"
     "- change channel 2 weight to 1\n"
     "\n"
     "From frame 200 to frame 210:\n"
     "- change channel 2 weight to 0\n"
     "- change channel 3 weight to 1\n"
     "\n"
     "From frame 260 to frame 270:\n"
     "- change channel 1 weight to 1\n"
     "- change channel 2 weight to 1\n"
     "\n"
     "script\n"
     "function pivot(t) {\n"
     "    return 180 * abs(sin(2 * PI * (t-80) / 120));\n"
     "}\n"),
    ("Zoom-in and scroll-through at two positions (gallery 4)",
     "At frame 0:\n"
     "- reset transformation\n"
     "- change all channels' front clipping to -1000\n"
     "\n"
     "// first position\n"
     "From frame 0 to frame 40:\n"
     "- zoom by a factor of 3.4\n"
     "- translate by (-806.5, -159.2, 0.0)\n"
     "\n"
     "At frame 40:\n"
     "- change all channels' front clipping to -130\n"
     "From frame 40 to frame 80:\n"
     "- change all channels' front clipping to 100\n"
     "From frame 80 to frame 120:\n"
     "- change all channels' front clipping to -130\n"
     "At frame 120:\n"
     "- change all channels' front clipping to -1000\n"
     "\n"
     "From frame 120 to frame 160:\n"
     "- zoom by a factor of 0.3\n"
     "- translate by (234.5, 46.3, 0.0)\n"
     "\n"
     "// second position\n"
     "From frame 160 to frame 200:\n"
     "- zoom by a factor of 3.6\n"
     "- translate by (888.6, -1082.0, -0.0)\n"
     "\n"
     "At frame 200:\n"
     "- change all channels' front clipping to -130\n"
     "From frame 200 to frame 240:\n"
     "- change all channels' front clipping to 0\n"
     "From frame 240 to frame 280:\n"
     "- change all channels' front clipping to -130\n"
     "At frame 280:\n"
     "- change all channels' front clipping to -1000\n"
     "\n"
     "From frame 280 to frame 320:\n"
     "- zoom by a factor of 0.3\n"
     "- translate by (-235.8, 297.5, -0.0)\n"),
    ("Dynamic zoom with a macro, rotating scroll-through (gallery 5, wiki)",
     "From frame 90 to frame 450:\n"
     "- rotate by 360 degrees around (0, 0, 1)\n"
     "\n"
     "At frame 0:\n"
     "- rotate by 10 degrees vertically\n"
     "- rotate by 10 degrees horizontally\n"
     "- change all channels' front clipping to -5000\n"
     "- change all channels' bounding box max z to 500\n"
     "\n"
     "From frame 0 to frame 90:\n"
     "- rotate by 180 degrees vertically\n"
     "- zoom by a factor of zoomf\n"
     "\n"
     "From frame 90 to frame 450:\n"
     "- change all channels' bounding box max z to 0\n"
     "\n"
     "script\n"
     "function zoomf(t) {\n"
     "    return 0.6 - 0.3 * abs(sin(2 * PI * t / 180));\n"
     "}\n"),
    ("Rotation with macros for zoom and translation (gallery, BigDataViewer)",
     "From frame 0 to frame 100:\n"
     "- rotate by -360 degrees horizontally\n"
     "- translate horizontally by tr\n"
     "- zoom by a factor of z\n"
     "\n"
     "From frame 80 to frame 120 translate by (0, 0, 80) ease-in-out\n"
     "From frame 120 to frame 190 translate by (0, 0, -160) ease-in-out\n"
     "From frame 190 to frame 230 translate by (0, 0, 80) ease-in-out\n"
     "\n"
     "script\n"
     "function z(t) {\n"
     "    return 0.75 + 0.25 * cos(2 * PI * t / 100);\n"
     "}\n"
     "\n"
     "script\n"
     "function tr(t) {\n"
     "    return 128 * cos(2 * PI * (t+25) / 100);\n"
     "}\n"),
    ("Starting orientation, then a rotation (wiki)",
     "At frame 0:\n"
     "- rotate by 10 degrees vertically\n"
     "- rotate by 10 degrees horizontally\n"
     "- zoom by a factor of 0.6\n"
     "\n"
     "From frame 0 to frame 90 rotate by 180 degrees vertically\n"),
    ("Rotation about the object's own axis (wiki)",
     "From frame 0 to frame 90 rotate by 180 degrees vertically\n"
     "At frame 0:\n"
     "- rotate by 10 degrees vertically\n"
     "- rotate by 10 degrees horizontally\n"
     "- zoom by a factor of 0.6\n"),
]
