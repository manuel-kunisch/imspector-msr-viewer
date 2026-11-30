# Third-party notices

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
