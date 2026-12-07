# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Pygments lexer for the animation scripts of the MSR Viewer (the language of the Fiji plugin 3Dscript), so code
blocks marked ```3dscript are highlighted in the documentation: frames, actions, properties, values, transitions,
comments, and the macro functions of ``script`` blocks (ImageJ macro syntax)."""
import re

from pygments.lexer import RegexLexer, bygroups, include, words
from pygments.token import Comment, Keyword, Name, Number, Operator, Punctuation, String, Text, Whitespace

_TRANSITIONS = ("ease-in-out", "ease-in", "ease-out", "ease", "linear")

# multi-word properties first: longest match wins
_PROPERTIES = (
    "front/back clipping", "front clipping", "back clipping",
    "bounding box min x", "bounding box max x", "bounding box min y", "bounding box max y",
    "bounding box min z", "bounding box max z", "bounding box x", "bounding box y", "bounding box z",
    "bounding box visibility", "bounding box color", "bounding box width",
    "min intensity", "max intensity", "intensity gamma", "intensity",
    "min alpha", "max alpha", "alpha gamma", "alpha",
    "lookup table", "color", "weight",
    "object light", "diffuse light", "specular light", "shininess", "lighting", "light",
    "background color", "timepoint", "rendering algorithm",
    "scalebar visibility", "scalebar length", "scalebar color", "scalebar width", "scalebar position",
    "scalebar offset",
)

_VALUES = (
    "fixed channel color", "image lookup table",
    "independent transparency", "combined transparency", "maximum intensity", "minimum intensity",
    "mean intensity",
    "red", "green", "blue", "cyan", "magenta", "yellow", "white", "on", "off",
)

_MACRO_WORDS = ("function", "return", "if", "else", "while", "do", "for", "break", "continue")
_MACRO_BUILTINS = ("sin", "cos", "tan", "asin", "acos", "atan2", "atan", "sqrt", "pow", "exp", "log", "abs",
                   "floor", "round", "minOf", "maxOf", "isNaN", "d2s")


class Script3DLexer(RegexLexer):
    name = "3Dscript"
    aliases = ["3dscript", "3Dscript"]
    filenames = ["*.3dscript"]
    flags = re.MULTILINE | re.IGNORECASE

    tokens = {
        "comments": [
            (r"//[^\n]*", Comment.Single),
            (r"/\*", Comment.Multiline, "multicomment"),
        ],
        "multicomment": [
            (r"[^*]+", Comment.Multiline),
            (r"\*/", Comment.Multiline, "#pop"),
            (r"\*", Comment.Multiline),
        ],
        "numbers": [
            (r"-?\d+\.\d*([eE][-+]?\d+)?", Number.Float),
            (r"-?\.\d+([eE][-+]?\d+)?", Number.Float),
            (r"-?\d+", Number.Integer),
        ],
        "root": [
            (r"\s+", Whitespace),
            include("comments"),
            (r"^script[ \t]*$", Keyword.Namespace, "macro"),
            (r"\b(at|from)(\s+)(frame)\b", bygroups(Keyword, Whitespace, Keyword)),
            (r"\b(to)(\s+)(frame)\b", bygroups(Keyword, Whitespace, Keyword)),
            (r"\breset\s+transform(ation)?\b", Keyword.Reserved),
            (r"\b(rotate|translate|zoom|change)\b", Keyword.Reserved),
            (r"\ball\s+channels'?", Name.Builtin),
            (r"\bchannel\b", Name.Builtin),
            (r"\bview\s+-\s+(lower|upper)\s+(left|right)\b", String.Symbol),
            (r"\bobject\s+-\s+(lower|upper)\s+(left|right)\s+(front|back)\b", String.Symbol),
            (words(_TRANSITIONS, prefix=r"\b", suffix=r"\b"), Name.Decorator),
            (words(_PROPERTIES, prefix=r"\b", suffix=r"\b"), Name.Attribute),
            (words(_VALUES, prefix=r"\b", suffix=r"\b"), String.Symbol),
            (r"\b(by|degrees|horizontally|vertically|around|a\s+factor\s+of|to)\b", Keyword),
            (r"<[^>\n]+>", Name.Variable),           # placeholders of the reference tables, e.g. <frame>
            include("numbers"),
            (r"^-(?=\s)", Operator),                   # an action line below a header
            (r"[(),:]", Punctuation),
            (r"[A-Za-z_][A-Za-z0-9_]*", Name.Function),  # a macro name in place of a number
            (r".", Text),
        ],
        "macro": [
            (r"\s+", Whitespace),
            include("comments"),
            (r"(?=^(at|from)\s+frame\b)", Text, "#pop"),
            (words(_MACRO_WORDS, prefix=r"\b", suffix=r"\b"), Keyword),
            (r"\b(PI|NaN|true|false)\b", Name.Constant),
            (r"\bMath\.[A-Za-z0-9]+", Name.Builtin),
            (words(_MACRO_BUILTINS, prefix=r"\b", suffix=r"\b(?=\s*\()"), Name.Builtin),
            include("numbers"),
            (r"[A-Za-z_][A-Za-z0-9_]*(?=\s*\()", Name.Function),
            (r"[A-Za-z_][A-Za-z0-9_]*", Name),
            (r"[-+*/%=<>!&|^~]+", Operator),
            (r"[(){};,.\[\]]", Punctuation),
            (r".", Text),
        ],
    }


def setup(app):
    app.add_lexer("3dscript", Script3DLexer)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
