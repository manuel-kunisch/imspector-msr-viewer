# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Manuel Kunisch (MIT License, see LICENSE).
"""Sphinx configuration of the MSR Viewer documentation (Read the Docs theme, pages in MyST Markdown).

Build locally:   pip install -r docs/requirements.txt
                 sphinx-build -W --keep-going -b html docs docs/_build/html
Published to GitHub Pages by .github/workflows/docs.yml on every push to main.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "_ext"))


def _app_version() -> str:
    """__version__ of msr_viewer.py, read as text (the docs build does not import the app or Qt)."""
    try:
        with open(os.path.join(ROOT, "msr_viewer.py"), encoding="utf-8") as f:
            m = re.search(r'^__version__\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else "dev"
    except OSError:
        return "dev"


project = "MSR Viewer"
author = "Manuel Kunisch"
copyright = "2026, Manuel Kunisch"
release = _app_version()
version = release

extensions = [
    "myst_parser",
    "sphinx_design",
    "sphinx_copybutton",
    "sphinx.ext.githubpages",
    "lexer_3dscript",
]

source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build", "_ext", "**/.ipynb_checkpoints", "Thumbs.db", ".DS_Store"]
language = "en"

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "attrs_inline",
    "attrs_block",
    "substitution",
    "html_image",
    "linkify",
]
myst_heading_anchors = 3
myst_linkify_fuzzy_links = False
myst_substitutions = {"version": release}

pygments_style = "friendly"
copybutton_prompt_text = r"\$ |PS> |>>> "
copybutton_prompt_is_regexp = True

# -- HTML: Read the Docs theme ------------------------------------------------------------------------------------
html_theme = "sphinx_rtd_theme"
html_title = f"MSR Viewer {release}"
html_short_title = "MSR Viewer"
html_logo = "_static/logo.png"
html_favicon = "_static/favicon.png"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_baseurl = "https://manuel-kunisch.github.io/imspector-msr-viewer/"
html_show_sourcelink = False
html_last_updated_fmt = "%Y-%m-%d"
html_theme_options = {
    "navigation_depth": 3,
    "collapse_navigation": False,
    "sticky_navigation": True,
    "titles_only": False,
    "style_external_links": True,
    "style_nav_header_background": "#26262b",
    "prev_next_buttons_location": "both",
}
html_context = {
    "display_github": True,
    "github_user": "manuel-kunisch",
    "github_repo": "imspector-msr-viewer",
    "github_version": "main",
    "conf_py_path": "/docs/",
}
