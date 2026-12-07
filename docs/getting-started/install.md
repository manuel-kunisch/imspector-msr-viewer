# Install

The MSR Viewer opens `.msr`, TIFF, CZI, LIF, ND2 and many other microscopy files in 2D and 3D. It comes as a
ready-to-run app for Windows and macOS: download, unzip, start. No Python, Fiji or Java needed. If you work with
Python anyway, run it from the source code instead.

::::::{grid} 1 1 2 2
:gutter: 3

:::::{grid-item}
::::{figure} /3d_view.png
:alt: The MSR Viewer with a two-channel heart z-stack from an ImSpector .msr file in the 3D view
:width: 100%

An ImSpector `.msr` z-stack of heart tissue, two channels merged by Composite, in the 3D view.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
::::
:::::

:::::{grid-item}
::::{figure} /formats_lif_neuron_3d.png
:alt: The MSR Viewer with a four-channel Leica LIF z-stack of a neuron in the 3D view, the series and channel names of the file in the list
:width: 100%

A Leica `.lif` z-stack of a neuron, four channels (DAPI, ALEXA 488, 546 and 647), in the same 3D view.
<span class="credit">Data: Peter Zentis, Zenodo 6606445 (https://doi.org/10.5281/zenodo.6606445), CC BY 4.0</span>
::::
:::::
::::::

```{button-link} https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest
:color: primary
Download the apps (latest release)
```

## At a glance

|  | Windows | macOS | From Python |
|---|---|---|---|
| Download | `MSR_Viewer_v<version>.zip` | `MSR_Viewer_AppleSilicon_v<version>.dmg` | the source code (Git, or *Source code* of a release) |
| Needs | Windows 10 / 11, 64-bit | Apple Silicon, macOS 14 or newer | Python 3.10 or newer (3.12 or newer for most format readers) |
| Start | `MSR_Viewer.exe` | *MSR Viewer* in Applications | `python msr_viewer.py` |
| First start | SmartScreen: *More info* ▸ *Run anyway* | **System Settings ▸ Privacy & Security** ▸ *Open Anyway* | nothing to confirm |
| Formats | all, readers included | all, readers included | `.msr`, TIFF and ICS; the others with their package ([below](#python-packages-what-each-one-is-for)) |

## How to install

::::::{tab-set}

:::::{tab-item} Windows
:sync: windows

1. Open the [latest release](https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest) and download
   `MSR_Viewer_v<version>.zip`.
2. Unzip it anywhere, for example into *Documents* (about 390 MB unpacked).
3. Start `MSR_Viewer_v<version>\MSR_Viewer.exe`.
4. First start only: if Windows SmartScreen warns, click *More info* ▸ *Run anyway*. The exe is not signed with a
   developer certificate, so Windows does not know it yet.

::::{important}
Keep **MSR_Viewer.exe** in the same folder as `_internal`. That folder holds Python, Qt and all libraries, and the
exe does not start without it. Move or copy the whole folder, never the exe alone.
::::

- **Desktop shortcut**: right-click `MSR_Viewer.exe` ▸ *Send to* ▸ *Desktop (create shortcut)* (on Windows 11 under
  *Show more options*).
- **Open files**: drop them onto the window, onto `MSR_Viewer.exe` or onto its shortcut, or use *Open with* in the
  Explorer.
- **It does not start**: [Troubleshooting: start-up](../reference/troubleshooting.md#start-up).
:::::

:::::{tab-item} macOS
:sync: macos

1. Open the [latest release](https://github.com/manuel-kunisch/imspector-msr-viewer/releases/latest) and download
   `MSR_Viewer_AppleSilicon_v<version>.dmg`.
2. Open the DMG and drag *MSR Viewer* onto *Applications*.
3. Start *MSR Viewer* from Applications.
4. First start only: macOS blocks the app, because it is signed ad hoc only (no Apple developer certificate).
   Close the message, open **System Settings ▸ Privacy & Security**, click *Open Anyway* and confirm. After that
   it starts normally.

Instead of step 4 you can clear the quarantine flag in Terminal:

```console
$ xattr -dr com.apple.quarantine "/Applications/MSR Viewer.app"
```

- **Open files**: drop them onto the window or the Dock icon, or use *Open With* in the Finder (`.msr`, TIFF and
  the other microscopy formats). BigTIFF files named `.btf`, `.tf8` or `.tf2` are not offered by *Open With*: drop
  them onto the window or use **File ▸ Open…**.
- **Intel Macs**: the app is built for Apple Silicon only; run the viewer from Python instead.
- **Still blocked**: [Troubleshooting: macOS blocks the first start](../reference/troubleshooting.md#macos-blocks-the-first-start).
:::::

:::::{tab-item} From Python
:sync: python

1. Get the code: clone the repository, or download *Source code* of a release and unpack it.

   ```console
   $ git clone https://github.com/manuel-kunisch/imspector-msr-viewer.git
   $ cd imspector-msr-viewer
   ```

2. Create an environment with the viewer's packages, for example with conda:

   ```console
   $ conda create -n msr -c conda-forge python=3.12 numpy tifffile pyqt pyqtgraph imageio-ffmpeg scipy scikit-image matplotlib
   $ conda activate msr
   ```

3. Add the readers of the other formats you need (each only for its format; most need Python 3.12 or newer):

   ```console
   $ pip install imagecodecs czifile liffile nd2 oiffile oirfile obffile h5py hdf5plugin mrc "sdtfile<=2026.12.4"
   ```

4. Start the viewer, with or without files or folders to open:

   ```console
   $ python msr_viewer.py
   $ python msr_viewer.py cells.czi data_folder
   ```

- **Plain Python instead of conda**: `pip install -r requirements.txt` in a virtual environment installs all of
  the above, PyQt5 from pip included (on Python 3.10 and 3.11 without the readers that need 3.12).
- **An existing conda environment** gets the tools with
  `conda install -n msr -c conda-forge pyqtgraph imageio-ffmpeg scipy scikit-image matplotlib`.
- **Windows**: [MSR_Viewer.bat](#msr-viewer-bat-windows-from-python) starts it without a console window.
:::::

::::::

## Requirements

- **Windows app**: Windows 10 or 11, 64-bit.
- **macOS app**: a Mac with Apple Silicon, macOS 14 or newer.
- **From Python**: Python 3.10 or newer with numpy, tifffile and PyQt5; Python 3.12 or newer for the readers of
  most other formats. Tested with numpy 1.26–2.5, tifffile 2023.4–2026.6 and PyQt5 5.15.
- **3D view**: OpenGL 3.3 (3.0 is accepted); on macOS OpenGL 4.1. Every graphics driver of the last decade has
  it. Over remote desktop or in a virtual machine it can be missing: see [Software OpenGL](#software-opengl-no-graphics-driver).
- Only the 3D view (and its animations and 360° videos) needs OpenGL. It is loaded when you switch 3D on for the
  first time; the 2D view and every other tool work without it.

More: [OpenGL requirements](../3d/performance.md#opengl-requirements),
[3D says OpenGL is missing](../reference/troubleshooting.md#3d-says-opengl-is-missing), graphics memory and large
volumes in [Performance and OpenGL](../3d/performance.md).

## Python packages: what each one is for

`numpy`, `tifffile` and PyQt5 (conda: `pyqt`) are enough to view (also in 3D), stitch and save TIFFs. Everything
else adds a tool or a format. The viewer imports a package only when you use that tool or open such a file.

| Package | Needed for |
|---|---|
| `numpy`, `tifffile`, `PyQt5` | the viewer itself: `.msr`, TIFF, OME-TIFF, ImageJ TIFF, LSM, STK, BigTIFF; 3D view; stitching; Save TIFF |
| `pyqtgraph` | PSF analysis, line scan, Intensity over T / Z |
| `imageio-ffmpeg` | video export (MP4); any `ffmpeg` on PATH works too |
| `scipy` | Gaussian fit (PSF), spline sampling of profiles (PSF, line scan), image shifts (line scan); speeds up the stitching filter |
| `scikit-image` | sub-pixel alignment in the line scan (numpy fallback otherwise) |
| `matplotlib` | line scan plot as PNG / PDF / SVG |

| Format | Package |
|---|---|
| Zeiss CZI | `czifile` (with `imagecodecs`) |
| Leica LIF / LOF / XLEF / XLIF | `liffile` |
| Nikon ND2 | `nd2` |
| Olympus OIB / OIF | `oiffile` |
| Olympus OIR | `oirfile` |
| Abberior OBF (also Abberior `.msr`) | `obffile` |
| Imaris IMS | `h5py`; `hdf5plugin` for the LZ4 compression of Imaris 10 |
| DeltaVision DV / R3D | `mrc` |
| ICS / IDS | none (the viewer's own reader) |
| Becker & Hickl SDT | `sdtfile` |
| LZW- or JPEG-compressed TIFF | `imagecodecs` |

- Without its package a file says which one it needs, e.g. *Zeiss CZI files need the Python package czifile (pip
  install czifile)*.
- `imagecodecs`, `czifile`, `liffile`, `oiffile`, `oirfile`, `obffile` and `sdtfile` need Python 3.12 or newer.
- The apps contain all of these packages.

:::{warning}
Packages installed with `pip install --user` are seen by every environment of the same Python version and can hide
what an environment itself lacks.
:::

## MSR_Viewer.bat (Windows, from Python)

`MSR_Viewer.bat` in the source folder starts the viewer without a console window.

- Double-click it, or drop files and folders onto it.
- It uses the conda environment named `msr`: the first it finds in `%USERPROFILE%\.conda\envs`, `anaconda3`,
  `miniconda3`, `miniforge3` (all under `%USERPROFILE%`) or `%ProgramData%\anaconda3` / `miniconda3`; last,
  `%USERPROFILE%\anaconda3\envs\py312`.
- Another environment: set `MSR_VIEWER_ENV` to its folder (the one with `pythonw.exe`), for example once for good
  in a Command Prompt:

  ```bat
  setx MSR_VIEWER_ENV "D:\envs\imaging"
  ```

- No environment found: the console says so and shows how to create one
  (`conda create -n msr python=3.12 numpy tifffile pyqt`).

## Software OpenGL (no graphics driver)

Where OpenGL is missing or too old, the viewer says so when you switch 3D on. On Windows, Qt's software renderer
then runs the 3D view on the processor.

1. Open a Command Prompt in the app's folder.
2. Set the variable and start the exe from that window:

   ```bat
   set MSR_VIEWER_SOFTWARE_GL=1
   MSR_Viewer.exe
   ```

   In PowerShell:

   ```powershell
   $env:MSR_VIEWER_SOFTWARE_GL = "1"
   .\MSR_Viewer.exe
   ```

- From Python: the same `set` line, then `python msr_viewer.py`.
- Any value except empty or `0` switches it on. It holds for programs started from that window.
- Much slower than a graphics card (often 10–100 times): fine for small stacks and occasional use.
- *Memory limit* *Auto* in the 3D tab is then at most 0.5 GB.
- Works in the Windows app and with PyQt5 from pip (both contain `opengl32sw.dll`). conda-forge's Qt ignores the
  variable; macOS has no software renderer.

Details: [Software OpenGL](../3d/performance.md#software-opengl).

## Update and uninstall

- **Which version**: **Help ▸ About** shows it.
- **Update**: download the new version and replace the old folder (Windows) or the app (macOS). There is no
  installer.
- **Settings** (window size, last folders, 3D and animation choices) are stored in your user settings, not in the
  app folder, so an update keeps them. On Windows they are under `HKEY_CURRENT_USER\Software\MSRViewer\MSRViewer`
  in the registry. What is kept: [Menus](../reference/menus.md#what-the-viewer-remembers-between-sessions); a fresh
  start: [Troubleshooting](../reference/troubleshooting.md#start-with-fresh-settings).
- **Uninstall**: delete the folder (Windows) or move the app to the Trash (macOS).

## Build the apps yourself

Both build scripts make their own virtual environment from `requirements.txt`, so the app contains only what the
viewer imports, and they add the license texts of everything bundled.

| | Command | Result |
|---|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File build_windows.ps1` | `dist\MSR_Viewer_v<version>\MSR_Viewer.exe` and a zip of that folder |
| macOS (Apple Silicon) | `./build_macos.sh` | `dist/MSR Viewer.app` and `dist/MSR_Viewer_AppleSilicon_v<version>.dmg` |

- Windows: needs Python 3.12 and the py launcher (python.org installer). `-SkipInstall` reuses the environment,
  `-NoZip` skips the zip, `-Version x.y.z` sets the version label.
- macOS: needs a native arm64 Python 3.12 or newer (`PYTHON=…` picks one) and the Xcode command line tools;
  `brew install create-dmg` is optional. `--skip-install` reuses the environment.
- Details: the [README](https://github.com/manuel-kunisch/imspector-msr-viewer#standalone-apps) and the scripts
  [build_windows.ps1](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/build_windows.ps1) and
  [build_macos.sh](https://github.com/manuel-kunisch/imspector-msr-viewer/blob/main/build_macos.sh).

:::{note}
The viewer's own code is under the MIT License. The apps also contain PyQt5 (GNU GPL v3) and ffmpeg (GNU GPL), so
each app as a whole is under the GNU GPL v3. In the app: **Help ▸ Licenses and third-party notices…**. See
[About](../about.md).
:::

**See also:** [First steps](first-steps.md) · [Recipes](recipes.md) ·
[Performance and OpenGL](../3d/performance.md) · [Troubleshooting](../reference/troubleshooting.md) ·
[File formats](../formats/other.md)
