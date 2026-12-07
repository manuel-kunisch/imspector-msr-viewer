# Changelog

Ready-to-run apps for each version: [releases](https://github.com/manuel-kunisch/imspector-msr-viewer/releases).

## Unreleased: after 0.9.0

- **Documentation site: <https://manuel-kunisch.github.io/imspector-msr-viewer/>.** Tutorials with screenshots
  and explaining GIFs for every feature (2D viewing, measuring, mosaics and stitching, the 3D view, 3D animation
  scripts, export, file formats), recipes for biologists, physicists and physicians, a lookup page of every
  3D-script command, and all shortcuts and menus. Sphinx with the Read the Docs theme, sources in `docs/`, built
  and published to GitHub Pages on every push to main (`.github/workflows/docs.yml`). The README is shorter: the
  highlights with their pictures and a link to the documentation for each feature.
- **The license texts of the code inside hdf5plugin's HDF5 filters are bundled.** The apps ship six of its filters
  (Blosc, Blosc2, bitshuffle, bzip2, LZ4 and Zstandard, for compressed Imaris files); 0.9.0 pointed to imagecodecs'
  license files for their libraries and linked the filters' licenses without their texts. Now the license files of
  everything compiled into them (the filters themselves, c-blosc, c-blosc2, LZ4, Zstandard, Snappy, zlib, ZFP, the
  HDF5 headers and the smaller parts in them) are in `LICENSES/hdf5plugin-<version>/filters/`, pinned to
  hdf5plugin's tag like the Qt and ffmpeg texts; `BUNDLED.txt` lists which filter contains what.
  THIRD_PARTY_NOTICES lists them, and Microsoft's OpenMP runtime `vcomp140.dll` that imagecodecs uses.
- The build stops when it bundles an hdf5plugin version or filter the license table does not know.
- **The macOS app builds again**: the license table now lists libvmaf for macOS too (it listed it for Windows
  only; the macOS ffmpeg of imageio-ffmpeg 0.8.1 has libvmaf 3.0.0, whose texts are those of v3.2.1, without the
  x86 assembly) and VVenC 1.13.1 with its VTM-derived code, SIMDe and nlohmann/json, which only the macOS ffmpeg
  links. Without them `build_macos.sh` stopped at the license step (0.8.4 and 0.9.0).
- **Becker & Hickl SDT files with padded images open with sdtfile 2026.12.4** (image curves stored padded to powers
  of two, as `sdtfile.sdtwrite` and some SPCM files write them; also blocks of routing channels and decay curves
  next to an image): sdtfile moved the private helper the adapter uses from SdtFile to DataBlock, and the file was
  refused with an AttributeError. The adapter now finds it in either place, and requirements.txt pins sdtfile to
  the tested versions (2026.11.6 to 2026.12.4). The Windows app of 0.9.0 bundles sdtfile 2026.11.6 and was not
  affected; the macOS app and installs from source with 2026.12.4 were. `tests/test_formats_sdt.py` writes such
  files and also simulates the moved helper.
- **The file list keeps its width**: the rows under the image needed more room than the centre had at the default
  window size (on macOS 810 px, which pushed the list down to 152 px and cut every label; on Windows 0.9.0 left the
  slider a 15 px stub, and with a running mean of a long timelapse the label cut its range to "(100–10" and the
  list narrowed to 241 px). Now the value label is as wide as the widest time or z position its row can show
  (measured over all slider values, beyond 20000 frames the ends, an even sample and the earliest and latest times,
  so none is cut; fixed per stack and projection, so the row no longer moves while it plays), the slider keeps at
  least 60 px, the window box of a projection shows only while a projection is chosen and the *real time / fixed
  fps* list only for stacks with frame times (both were greyed-out boxes otherwise), and the projection list gives
  way to about "Maximum" when space is short (its text then ends in "…"). With a projection over a window the range
  "(28–30)" follows the value when it fits, else it is in the label's tooltip (and in the status bar, as before); a
  stack without z step or frame interval shows the range alone, never cut. At 1480 × 900 the list keeps its full
  width on Windows (281 px) in every case measured; on macOS (measured with the first version of this fix) 322 px,
  300 px for a long timelapse, about 300 px with a window projection and about 160 px for a running mean of a long
  timelapse. The image pane is then up to 40 px narrower in a window below about 1520 px, so a stack fitted to it
  is shown 1–6 % smaller than in 0.9.0; the image itself is unchanged.

## v0.9.0 (2026-12-06): other microscopy formats with native Python readers

- **Zeiss CZI and LSM, Leica LIF / LOF / XLEF, Nikon ND2, Olympus OIB / OIF / OIR, Abberior OBF, Imaris IMS,
  DeltaVision, ICS and Becker & Hickl SDT files open** like `.msr` and TIFF files, with the viewer's analyses (2D,
  3D, projections, crop, video, line scan, PSF, save as TIFF; Export all stacks and the Mosaic tab stay `.msr`
  functions). They are read by native Python packages (czifile,
  liffile, nd2, oiffile, oirfile, obffile, h5py with hdf5plugin, mrc, sdtfile; ICS by its own reader), not by Bio-Formats: no
  Java. Every channel of every image series becomes a stack with its pixel size, z step, frame interval or
  frame times, channel names and wavelengths, objective and acquisition settings (Info tab), the series'
  metadata in the Settings tab. Planes are read when needed, so large files open at once: memory-mapped
  for uncompressed LIF / LOF, OBF, DeltaVision and ICS data, otherwise plane by plane; compressed planes are
  decoded once into a temporary file. `msr_formats/`, one adapter per format; `msr_reader.py` is unchanged
  (only its version number).
- An `.msr` file that starts with the signature of Abberior's OBF format (Abberior Imspector, a different software)
  opens with the OBF reader; every other `.msr` goes to the ImSpector reader as before.
- Becker & Hickl SDT: per detector an intensity image (the sum over the TCSPC bins) and the TCSPC histogram
  (H axis).
- Zeiss LSM files take their calibration, frame times and channel names from the LSM metadata; `.lsm`, `.stk`
  and BigTIFF `.btf` / `.tf8` / `.tf2` files open as TIFFs. LZW and JPEG compressed TIFFs open in the apps
  (imagecodecs is bundled).
- Stacks of files with several image series are named after their series (e.g. a LIF's images); the file dialog
  has a filter per format (LSM, STK and BigTIFF under TIFF files), and folders opened or dropped include the new formats.
- The 0.8.4 tools work on every format: binning, Z/T windows, gamma, the Measure tab, Intensity over T / Z, FFT
  and orthogonal views, checked against numpy on stacks of the new readers.
- Save TIFF as ImageJ TIFF of data that ImageJ TIFF cannot hold (32-bit integers such as the SDT intensity sums,
  64-bit floats) says so and returns to the dialog with OME-TIFF chosen, instead of failing with "data type 'L'".
- Closing a file also frees the processed frames (projections, binning) kept of it, up to 512 MB before.

## v0.8.4 (2026-12-06): binning, slab and running-mean projections, gamma, Measure tab and FFT in 2D, orthogonal views; fixes from the Mac check

- **Binning in 2D** (View ▸ Binning, Ctrl+B / Ctrl+Shift+B, or the new Binning row of the Display tab): f × f
  pixels (2 × 2 to 16 × 16) as their mean, sum or maximum, live and for every channel alike (1–3 ms for a 2048²
  frame). The image keeps its size on the screen, so the crop rectangle, tile outlines, PSF marks and the scale
  bar stay where they are; with a sum, Min / Max and the histogram scale with it. The cursor readout gives the
  bin's pixels, the binned value and the pixel of the stack. PNG, Copy and video write the binned frame with the
  scale bar of the larger pixels; Save TIFF, the PSF analysis and the statistics keep the stack's own pixels.
- **Projections over a window of planes, over T, and sum / SD**: the projection list now sits on the T row too
  and offers maximum, minimum, mean, sum and standard deviation (n − 1), over all planes or over k planes
  around the slider: a thick slab of a z-stack (the Z slider moves it) or a running mean of a timelapse that
  keeps its frames and timing. Z and T combine (a running mean of maximum projections), each projection is
  computed once and kept (96 frames or 512 MB, before 16), and PNG and video show the same; a sum keeps the
  image's brightness, SD gets levels of its own (per stack). A running mean of 5 frames of 2048² takes about
  13 ms, so it plays live.
- **Orthogonal views** (View ▸ Orthogonal views, O): XZ and YZ slices next to the image at a crosshair (a click
  in the image or a slice moves it and the Z slider), following the image's zoom and scroll, with its levels,
  composite, binning and running mean; XT / YT for a timelapse without Z. Read in the background, only the rows
  and columns needed.
- **Measure tab**: a measure rectangle apart from the crop (View ▸ Measure rectangle, M; move, resize, tilt or
  type it) with pixels, area, mean, SD, min, max, sum and saturated pixels per channel of the frame as shown
  (unbinned), or of the whole frame; Copy as tab-separated text.
- **Intensity over T or Z** (Tools ▸ Intensity over T / Z…, Ctrl+Shift+I, or the Measure tab): the mean of the
  rectangle in every frame or plane as a plot against time or z, one curve per channel, with ΔF/F0 (F0 and
  background chosen), a line at the current frame, click to go there, Copy and CSV. Computed in the background
  from the rectangle's rows and columns only.
- **FFT** (Tools ▸ FFT, Ctrl+Shift+F): the power spectrum of the frame or the crop rectangle in a window that
  follows the frame, with spatial frequency, period and angle under the cursor, automatic or typed levels, a
  Hann window, Save PNG, and the spectrum of the unbinned pixels with the bins' Nyquist circle (about 0.1 s for
  a 2048² frame, in the background).
- **Display gamma in 2D** (Display tab, next to Min / Max), as in the 3D view, drawn in the histogram; in PNG,
  Copy and video too.
- **Copy view** (File ▸ Copy view, Ctrl+C: the 2D frame as the PNG export writes it, or the 3D view; lists and
  tables keep copying their own cells) and the
  frame's time or z position stamped on PNG and Copy (File ▸ Time / z stamp, on by default), as on the video.
- ↑/↓ in the image step the Z planes while ←/→ step the frames of a timelapse.
- Fixes: *Auto all* of the composite took its levels from the plane, not from the projection shown;
  NaN pixels of float data are drawn black instead of an arbitrary value.
- **License texts of the code inside Qt, Python, SciPy and ffmpeg**: the apps now also carry the license texts
  of the third-party code compiled into the bundled Qt (by the libraries and plugins the app ships: PCRE2, zlib,
  libpng, HarfBuzz, FreeType, ANGLE, the Mesa / LLVM software renderer, ...), into Python (CPython's
  license.rst, expat, HACL\*), into SciPy (SuperLU, ARPACK, HiGHS, Boost.Math, ...) and into ffmpeg (x264,
  x265, libvpx, GnuTLS, ... and the toolchain runtime), each listed in BUNDLED.txt with its license.
  upstream_licenses.json says where each text is upstream (pinned to a tag or commit where there is one); the
  build keeps the downloads in LICENSES/upstream/ (with their URLs and SHA-256 in SOURCES.json), lists what it
  could not include in BUNDLED.txt, and stops when it bundles a Qt library or plugin or an ffmpeg configure
  option the table does not know.
- Build: PATENTS files of bundled packages (the patent grants of codecs) are copied with their licenses.

Fixes after 0.8.3, from the check on a Mac and the reviews that followed:

- **Saving over a file that cannot be written no longer deletes it.** Save TIFF and Export all stacks removed an
  existing file at the target when it could not be opened (e.g. a read-only file in a folder you can write to,
  macOS and Linux): 0.8.3 removed whatever was at the path after a failed write. Now the file is opened first; a
  file that cannot be opened stays, and only a file that was opened and then failed is removed.
- **Export all stacks writes the fused channels of a mosaic into one file whenever it writes their tiles so**: by
  the same rule (a second apart, up to 30 s for the channels of one scan by its channel loop, the same settings).
  0.8.3 used a 1 s check for the fused mosaics, so a mosaic whose channels were stamped 2-30 s apart got one file
  per channel while each tile file held all channels.
- Export all stacks: channels with an unknown axis declared z or t on one channel only are written as files of their
  own (0.8.3 grouped them and then wrote neither). `msr_reader --group geometry` no longer chains a series of one
  detector a second apart into one file; it still merges the channels of one scan stamped a second apart (or up
  to 30 s by the channel loop), also with other settings, and one detector's copies with equal time stamps.
- **Save TIFF asks before it replaces a file the dialog did not ask about.** The extension follows the type
  (.ome.tif or .tif): choosing *ImageJ TIFF* for the proposed `….ome.tif` wrote `….tif` and replaced a file of that
  name without a question (already so in 0.8.2). *No* goes back to the dialog.
- Composite: when the channels are grouped anew (another channel stitched or placed otherwise), the channel shown
  stands in for the ticked ones left out (the 2D view could go black while 3D and Save showed one channel), and
  goes again when they are back; a channel that joins the composite again gets a free colour, the others keep
  theirs, and a colour picked for one channel moves only the one that had it.
- Mosaic tab: *Apply to all channels* is greyed out while a registration runs (its click was ignored); *Place P_6
  like P_1* keeps the orientation a third channel was given on its own (the notice offers it as a layout of its
  own).
- The file list starts as wide as the labels of a mosaic tile need in the system's font (322 px with the macOS
  font, 281 px with Windows at 100 %, 290 px at 125 % or more; at the former 270 px the second line, shape and
  time, was cut in the middle on macOS and on Windows from 125 %). A window narrower than about 1330 px (1440 on
  macOS) still squeezes it: the image area and the Display tab keep their minimum widths.
- **Export all stacks writes the AO measurements of 2023/24 again.** In these files (one Camera or PMT stack,
  header read by the structure scan) the stack's time field holds the Python script that ran: it went into the
  export file name, which became too long to write, so no image was written; in the file list the label ran to
  200-500 lines. A time field that is not a time stamp is now kept in the stack's header (metadata.json) and not
  used as the time.
- Export all stacks says when files could not be written: a warning instead of the information box, with the
  number of failed files (the reasons under Show Details). A fused mosaic that cannot be written no longer stops
  the ones after it.

## v0.8.3 (2026-12-05): mosaics of ImSpector Pro 7.2.5, the channels of a tile together, notices for mosaics and stitching

- **ImSpector Pro 7.2.5 files are now read from their header**, not by the structure scan. Their stack header
  holds a list the 7.6 files leave empty: the laser power of every plane of a z power ramp (*xyz-Table
  PowerIncr*, e.g. 6 → 50 over 556 planes; zeros without a ramp). The reader expected that list to be empty, lost
  its place and fell back to finding the pixels by structure, without the stage positions, loop indices and
  units of the header (in every earlier version). Pixels and sizes were right before; now the header is parsed
  too.
- **Mosaics of 7.2.5 files are found**: a 3D mosaic of 10 × 3 tiles with 2 channels (P_1, P_6; 124 planes per
  tile) shows as two fused mosaics at their stage positions, as 7.6 mosaics do. The tile names of 7.2.5
  ('PMT - PMT [P_1 - xyz-Table[0] - xyz-Table[9]] ') are recognised also when a header cannot be read.
- **Export all stacks (OME-TIFF, ImageJ TIFF) merges the channels of a scan again** (multi-channel PMT scans of
  ImSpector Pro 7.3.6 and 7.6): ImSpector records a loop over the channels ('PMT Z', one index per channel),
  which the export took for a position since 0.5.0, so every channel of such a scan was written as a file of its
  own. Now the channels of one scan (and of one mosaic tile) go into one multi-channel file, as described: same
  geometry and settings, other detectors. Stacks of one scan up to a second apart count as acquired together
  (the channels of a tile can be written in the next second), and up to 30 s apart when the channel loop shows
  they are channels of one scan (the stacks of a large scan are written one after the other: two channels of
  1 GB were stamped 3 s apart); the result does not depend on the order of the stacks in the file. Of the 584
  files checked, 145 export differently than in 0.8.2: 144 (many of them backup copies) write their channels
  together, and the 7.2.5 mosaic, now read with its tile loops, gets one file per tile with both channels. Pixel
  positions are unchanged in all of them. When a header cannot be read, the tiles of a mosaic are told apart by
  their names (before, tiles of different positions could be merged).
- **A mosaic file says so when it opens, and the channels of a tile stay together** (7.2.5 and 7.6.4 mosaics
  alike, e.g. a 7.6.4 mosaic of 4 × 4 tiles with 3 channels): the status bar names the grid, the channels and
  where the tiles are; the fused mosaics, one per channel as before, are named after ImSpector's channel
  (*Mosaic 4 × 4  630/40*; the detector, *Mosaic 3 × 3  PMT:0:4*, when the file names none) and come first in
  the file list, and the single tiles are in a collapsed *Tiles* group, tile by tile with the channels of a tile
  next to each other (*S10  PMT 450/50 · x1 y1*), instead of a long list of single stacks in file order (all
  tiles of one channel, then the next). Composite (C) on a tile merges the channels of that tile (450/50, 510/20
  and 630/40 of x1 y1), no longer every stack of the same size: before, all 48 tiles of that mosaic. A file
  recorded as a mosaic whose tiles are not recognised gets a warning.
- **Stitching one channel of a mosaic says what it means for the others**: stitching registers the channel
  shown, the others keep their layout, and Composite cannot merge channels placed otherwise (their fused images
  differ in size or would not line up). Before, Composite left them out without a word (with two channels, or on
  the stitched one, its button was simply greyed out), or merged channels that did not line up when their sizes
  matched. Now the Mosaic tab says so before (while registering) and after, in orange under the result, with a
  link that places them alike (*Apply to all channels*, highlighted; shown on a channel that is not stitched:
  *Place P_6 like P_1*, which takes over the other's stitching or orientation instead of undoing it; with two channels stitched apart, one link each, and a channel stitched on its own keeps its stitching). The notice and its links wait while a registration runs, and a run cancelled by switching the channel delivers no result. While Composite is on, the
  status bar says why a channel is left out; so does the tooltip of the Composite button, also when it is greyed
  out. Composite now also leaves out a channel placed otherwise when its size happens to match.
- **Save TIFF writes the composite's channels in one file**, e.g. a stitched mosaic of two channels: with
  Composite (C) on, File ▸ Save composite (N channels) (Ctrl+S), the new *Save TIFF* button of the toolbar and the
  Mosaic tab's *Save TIFF* write the ticked channels, as shown (a mosaic in its layout and blending), as one
  multi-channel OME-TIFF or ImageJ TIFF; their labels say how many channels. Before, Save wrote only the stack
  shown, one channel, and Export all stacks wrote every fused mosaic as a file of its own (next to all tiles), so
  a stitched multi-channel mosaic could not be saved as one image. Export all stacks now also writes the channels
  of a mosaic placed alike into one file (*M01_mosaic_P_1_P_6_stitched_linear.ome.tif*), and mosaic files are
  named after their channel. Checked: a stitched 7.2.5 mosaic of 2 channels saved as one 9.1 GB OME-TIFF
  (124 × 2 × 2405 × 7610); plane 60 of both channels is identical to the view.
- Saving a stack with a channel axis of its own as OME-TIFF failed (one channel name for all its channels); the
  channels are now named one by one. A save that fails no longer leaves a partly written file, and channels of
  different data types are written in the widest one (e.g. uint16 and float32 as float32).
- Picking the other channel of a mosaic in the Display tab's channel table switched to the Mosaic tab; the tab
  now stays (the Mosaic tab comes to the front only when it appears).
- Closing a file while one of its stacks (or its *Tiles* group) was selected left the window naming the closed
  file, with *Close file* and the exports greyed out until another item was clicked; now another open file is
  selected.

## v0.8.2 (2026-12-04): 3D volumes larger than the 3D texture size at full resolution, as bricks

- **3D: volumes wider or deeper than the largest 3D texture are shown at full resolution, as bricks.** OpenGL
  allows 3D textures of at most 2048 voxels per side on every Mac (Apple Silicon and Intel, also through Metal,
  Vulkan or wgpu) and in software OpenGL, so a 2900 × 2900 × 100 stack was averaged down to 1450 × 1450 there.
  Such a channel is now cut into bricks of at most 2048 per side, which overlap their neighbours by one voxel so
  the linear interpolation has no seams, and the bricks are packed into one 3D texture per channel (an atlas).
  Each channel still takes one texture unit (Apple's OpenGL has 16), so lighting and shadows work for as many
  channels as before, and the texture takes the volume's own size plus the shared voxels (0.1–0.3 % for stacks
  of a few thousand voxels per side), no copy. The shader finds the brick of a sample with a few multiplications,
  once per sample for all channels: on an M1 Pro a 2047 × 2047 × 128 volume, forced into 4 bricks by a texture
  size of 1025, draws almost as fast as in one texture (one texture against 4 bricks: 72 against 75 ms per
  1024 × 1024 frame, maximum intensity 62 against 64 ms, lit 97 against 99 ms); uploading it takes 0.86 s
  instead of 0.68 s. A 2900 × 2900 × 100 stack at Full: 70 ms per frame (20 ms binned to 1450 × 1450 as
  before), 1.68 GB of texture (1.81 GB of graphics memory with Apple's padding, see below); it needs a Memory
  limit of about 2.2 GB, so Auto on a 16 GB Mac (about 2 GB) still averages it, now for memory. A volume that
  fits one texture (any volume on the NVIDIA card tested, which allows 16384 per side) is uploaded and drawn
  exactly as before. Only a channel of roughly 14 to 17 GB of 16-bit data or more (one texture holds at most
  2048³ voxels) is still averaged down for the texture size. The memory limit counts the whole texture of the
  bricks, their shared voxels included. Not taken: 2D texture arrays (16384 per side, but Apple's OpenGL
  stores each at twice its size and keeps part of it after deletion) and a texture per brick (each takes a
  texture unit, so a 2900 × 2900 stack of 3 channels would leave none for lighting).
- Apple's OpenGL pads a 3D texture to whole tiles (16-bit data: multiples of 128 voxels in x and 64 in y), so a
  1025 × 1025 texture takes 19 % more memory than its voxels, bricks or not; the memory limit does not count this
  padding (a few % for most stack sizes).
- Tests: `tests/test_bricks.py` checks the brick layouts and their atlas against the channel in numpy, and the
  renderer with a small texture size forced against one texture and `render_cpu` (every algorithm, lighting,
  shadows, crop box, channel boxes, bricks cut in z, 8-bit, 16-bit and float data); `MSR_TEST_PERF=1` runs
  `tests/test_bricks_perf.py`, the frame times of 1 against 4 bricks (about 2.5 GB of RAM).
- Checked on Windows (RTX 5070, OpenGL 4.6, 16384 per side, so real volumes stay in one texture there): the brick
  tests pass with the texture size forced small, and a real 2-channel stack (38 × 1024 × 1024) drawn as 4 bricks
  matches one texture within one grey level except at 2 of 262 144 pixels (3 levels), with no seams.

## v0.8.1 (2026-12-04): a 3D memory limit that follows the free memory, an unknown axis as z, checked on a Mac

- **3D: the memory limit follows the free memory instead of a fixed cap** (512 M voxels per channel, 1 G in all:
  2 GiB of 16-bit data). A volume may now take 85 % of the free graphics memory the driver reports (NVIDIA,
  AMD), at most 70 % of the free RAM (its copy there; on Windows also of half the free commit charge, as the
  driver reserves as much again); with memory shared by the graphics (Apple Silicon, integrated graphics) 70 %
  of half the free RAM, otherwise 2 GB (less with little free RAM), software OpenGL at most 0.5 GB. Lighting
  textures are counted in, and the volume shown counts as free (the next one replaces it; before another
  volume is loaded, of other channels or another time point, the one shown is dropped first if both would not
  fit in the RAM). So Resolution *Full* keeps every voxel of much larger stacks (on a 12 GB card about 8.6 GB
  including the lighting textures, i.e. about 6.9 GB of 16-bit data), without the view having to swap: a
  5.4 GB stack turns at 8–9 ms per frame while dragging. The old cap was the app's own, not OpenGL's.
- Animations over the time points of a time-lapse keep the interactive volume and one time point in memory
  (before: also the previous time point). A time point that does not fit in the free RAM is not loaded (the
  status bar says why): the preview shows the interactive volume in its place, and a video or frame export
  stops.
- `tools/gl_texture_check.py`: checks how large a 3D texture OpenGL holds on a computer, every voxel checked
  through checksums; `--low-ram` needs only the texture itself in the RAM (no full copy of the data), for Macs.
- **Checked on a Mac** (M1 Pro, 16 GB, macOS 27): Apple's OpenGL holds single 3D textures of 1 to 5 GiB (also
  past 4 GiB) and two of 2 GiB together, every voxel read back correctly; its limit is 2048 voxels per side, no
  limit in bytes up to the 5 GiB tested. A texture takes its own size in the RAM, no copy besides the volume's.
  At Auto (70 % of half the free RAM) the Mac did not swap; a fixed limit of twice Auto loads and turns a 2.5 GB stack at full
  resolution, with the memory pressure at "warn" and about 1 GB swapped out. Still on the Mac: a stack wider
  (or deeper) than 2048 voxels is averaged down to fit, as Metal, under Apple's OpenGL, allows no larger 3D
  texture (Vulkan and wgpu on a Mac run on Metal too); splitting a volume into several textures ("bricks") is
  work in progress, planned for 0.8.2. The NVIDIA card tested (RTX 5070) allows 16384 per side.
- macOS: the textures of a volume that is replaced or released are now freed at once. Apple's OpenGL frees a
  deleted texture only at the next draw call, so the old volume stayed in the RAM while the next one was
  uploaded (and while a time point of an animation was loaded), though the memory limit counts it as free.
- **An unknown axis (Q) can be declared z or time** in Tools ▸ Calibration, e.g. the z scan of an adaptive
  optics script, which ImSpector records as "Python Ax" without a unit: *'Python Ax' (36) is: Z slices* turns
  Q into Z with the step from its recorded length (35 over 36 planes: 1 µm), so the 3D view, projections and
  z exports work. By default for the channels of the scan (*Apply to*), until the file is closed; *Restore
  recorded* undoes it. A stack
  with such an axis says so the first time it is selected (status bar), its Q slider has an orange link *set Z
  or T…* to Tools ▸ Calibration (its tooltip explains), and the disabled 3D view button's tooltip gives the
  reason.
- **3D tab: *Memory limit*** below Resolution: *Auto* (with the size it measured) or a fixed size from 1 GB to
  64 GB or *Other…*, kept between sessions. A size above Auto's is used as it is, with a warning that the view
  may lag. The tooltip shows the free graphics memory and RAM it was measured from; the orange binning notice
  names the limit that binned the volume.

## v0.8.0 (2026-12-03): projections, a 360° video without a script, and a crop box

- **2D: maximum, minimum and mean projection of a z-stack.** The Z row has a list next to the slider: *Z plane*
  (as before), *Maximum projection*, *Minimum projection* or *Mean projection*, the brightest, darkest or mean
  value of every pixel over all planes. Each channel is projected on its own and shown with its Min / Max, LUT
  and composite colour as usual; the Z slider is off meanwhile, the other sliders (time, channels) still choose
  the frame. Save view as PNG writes the projection (the file is named e.g. `…_maxZ.png`), Export video of a
  timelapse writes the projection of every time point (a z sweep shows the planes). Projections are computed
  plane by plane, so a large stack needs no second copy in memory, and the last ones are kept (up to 16, 512 MB),
  so switching back is immediate. The mean is computed in floating point.
- **3D: *Minimum intensity* and *Mean intensity* as rendering algorithms**, next to 3Dscript's three. Minimum
  intensity draws the darkest value along each ray (a dark structure in bright tissue), mean intensity the mean
  (an X-ray-like look); in the XY view they are the minimum and mean projection of the stack. As with *Maximum
  intensity*, there is no lighting. Animation scripts name them as `minimum intensity` (−2) and `mean intensity`
  (−3), an addition to 3Dscript's language; Record writes them.
- **3D: a 360° video without a script.** *360° video…* in the 3D tab (also View ▸ 360° video of the 3D view…) turns
  the view once about an axis of the screen, from the view as it is now, and writes it as MP4, PNG images or a
  TIFF stack, like the animation window's Render, without a script. The dialog: the axis (X horizontal, Y
  vertical, Z towards you) and the direction (+360° or −360°, with what the front does, e.g. "the front turns
  to the left"), the frames and the frame rate (360 frames at 30 fps by default: one degree per frame, 12 s),
  the size (the view's aspect kept unless unticked) and the file. Contrast, lighting, shadows, crop box,
  background and overlays are those of the view; while the video is written, the view itself stays as it was. With a
  crop box on, the turn is about the centre of the box, so a cropped region stays in the picture. *Preview*
  plays the turn in the 3D view first, at the speed of the video (drawn as while you turn the view; frames it
  cannot draw in time are left out), and puts the view back afterwards. The choices are kept for the next time.
- **3D: a crop box you move, resize and tilt.** *Crop box* (3D tab, Crop) renders only what lies inside a box.
  *Edit in view* shows round handles in the middle of its faces, coloured by the axis of the box (x red,
  y green, z blue): drag one to move that face (the opposite face stays), drag inside the box to tilt it about
  the centre (only after the mouse has moved 3 pixels, so a click does not tilt), Shift-drag inside to move it;
  a drag outside the box turns the view as usual. The mouse over a handle enlarges it, rings it in white and
  names it (e.g. "+x"), the box is tinted while the mouse is inside it, and a line at the top of the view says
  what a drag does there (while dragging: the size, centre or tilt). The Crop group shows the box as numbers,
  centre, size and tilt in x, y and z, which can be typed; *Undo* (Ctrl+Z in the view, 100 steps) returns to an
  earlier box, *No tilt* removes the tilt and keeps centre and size, *Face the view* turns the box so its front
  face is parallel to the screen (drag that face to slice perpendicular to the view), *Reset* is the whole
  volume. The box is applied while each ray is cast on the graphics card (two planes per axis): the volume is
  not loaded again, so the view follows the mouse without delay, on Windows and on macOS (OpenGL 4.1) alike.
  What the box cuts away casts no shadow. The box is drawn in saved images, *Copy image*, animations (also
  when changed during a preview) and 360° videos; its outline and handles are not. It follows *Z scale*, and
  starts over on the whole volume when a stack of another size is shown. Esc leaves editing.
- **2D: a crop rectangle.** View ▸ Crop rectangle (or *Crop rectangle* in the Display tab) shows only what lies
  inside a rectangle, the rest of the image dimmed. *Edit in view*: square handles at the corners and edges
  resize it, the round handle on its stem tilts it (Shift: steps of 15°), a drag inside moves it, a drag outside
  moves the image as usual; the handle under the mouse is highlighted and a line at the top of the view says
  what a drag does. Centre, width, height and tilt are shown and can be typed (in image pixels); *Undo*
  (Ctrl+Z), *No tilt* and *Reset* as in 3D. Save view as PNG and Export video write only the rectangle; a
  tilted one is straightened (resampled bilinearly, black outside the image). The rectangle is kept from frame
  to frame and from stack to stack of the same size.

## v0.7.3 (2026-12-01): the z length runs from the first to the last plane

- **Fixed: the z step was too small by one plane.** ImSpector records a z-stack's length as the scan range from
  the first plane to the last (the device's PosMin to PosMax), so the step is the length over planes − 1:
  10 µm over 51 planes is 0.2 µm (before: 0.196 µm, the last plane at 9.8 instead of 10 µm). The error was
  1/planes: 2 % for 51 planes, 4.5 % for the 22 planes of the 3D mosaic. The z-stacks checked (xyz-Table and
  z-Stepper, 38 to 556 planes) now come out at the step typed where the range is a multiple of it (0.1, 0.2,
  1, 2 µm; stacks named "…10umstepsize" exactly 10 µm); a z-Stepper range that is no multiple keeps its range
  ("stepsize_5um" is 5.014 µm). ImSpector's own tile spacing of a mosaic (its X length over tiles − 1) follows
  the same rule; the viewer still places tiles by their stage positions. Pixel sizes are unchanged (x and y
  are the field of view). It applies wherever the z step is used: the plane readout, Info, the 3D view, the
  PSF tool, videos, mosaics and the z spacing of exported TIFFs; Tools ▸ Calibration counts a z step the same
  way. The box of the 3D view is planes × step deep (each plane a slab one step thick, as in 3Dscript); its
  info line also gives the distance of the first and the last plane (here: box 10.2 µm deep, first to last
  plane 10 µm).
- ImSpector's own OME-TIFF export writes the z step as length / planes; such TIFFs now open with the step of
  their .msr (from the z length ImSpector stores in them), and Info says so. TIFFs saved by this viewer up to
  v0.7.2 keep the z spacing written in them (e.g. 0.196 instead of 0.2 µm, so 9.8 µm first to last for 51
  planes): save them again from the .msr.

## v0.7.2 (2026-11-30): lighting with a light you place, and shadows, in 3D

- **3D view: lighting with a light you place, and shadows.** *Light* (3D tab, Lighting) draws 3Dscript's lighting
  (object, diffuse and specular light, shininess; normals from the intensity gradient at half resolution).
  Unlike in 3Dscript, the light can come from any direction: drag the spot on a ball or type azimuth and
  elevation; it stays fixed to the view while the sample turns (light and shadows move over it) or turns with
  the sample. *Shadows*: the volume between a point and the light blocks it (what the crop or clipping cuts away
  does not), computed on the graphics card from the same opacity as the picture, again for every animation
  frame and while the sample turns (on slow graphics once the turn stops). Normals are computed in the
  background the first time. Drawn in images, animations and videos; scripts' `lighting` and `light` values
  are drawn now (they were kept but not drawn), `lighting` between 0 and 1 blends as in 3Dscript, and Record ▸
  Contrast writes such a value as the number. The direction of the light and the shadows set in the 3D tab are
  kept through a preview; Light on/off and the material follow the script and come back at Stop. Not with
  maximum intensity. Without lighting the picture is unchanged.
- Animation editor: a click on an offer of the completion list inserts it, as in VS Code (before, a click
  closed the list on Windows, and only a double click inserted). A double click inserts the offer once; its
  second click neither moves the text cursor nor picks from the next list.
- **Z step of stacks scanned upward**: ImSpector counts z downward (z > 0: the focal plane moves down), so a
  stack scanned upward has a negative z length (e.g. from 0 to −555 µm). Such stacks had no z step: the 3D
  view assumed cubic voxels (about 2.3× too flat for a 1 µm step with 0.43 µm pixels), the 2D view showed no
  z position and exports carried no z spacing. The step is now the length's magnitude; the planes keep the
  recorded order, and Tools ▸ Calibration keeps the recorded direction. New in the 3D tab: *Flip upward
  scans* (off at first) shows such stacks in reverse plane order, the first plane on top, like a stack
  scanned downward (checked on beads scanned both ways: their profiles match on the stage z, r = 0.98).
- **Axis config**: the reader checks each z-stack against the measurement's axis config (FirAxis … FthAxis,
  the device of each scan axis, e.g. `xyz-Table Z` in 3D-Scan, `z-Stepper Z` in the Pifoc modes and 2D
  mosaics, and its Len / Res). A stack without a stored z length or z label gets them from there; one that
  disagrees keeps its own values, with a warning. The Info tab shows the scan as *Z scan*: device, start →
  end and direction, planes.

## v0.7.1 (2026-11-30): key frames for 3D animations, license texts in the apps

- **3D animations: key frames.** *Key frame* (toolbar, Record ▸ Key frame, or Ctrl+Shift+K, also in the main
  window) records the 3D view:
  in a script that does not move the view yet as its view from frame 0, then each time as a motion from the
  view at the script's last frame to the 3D view now, over the next 100 frames (the end frame is selected to
  type another). A motion is the direct way: one turn about a fixed axis by the smaller angle, zoom and
  position changing evenly; a view moved sideways turns where it is on the screen. The lines are plain
  3Dscript, so the scripts still run in 3Dscript. The README explains it step by step, with pictures.
- Animation window: Record waits while a video is written (a recorded line changed the frames still to come)
  and while the preview plays. Record reads a preview frame in the 3D view (also one kept by *Keep last
  frame*) with the framing it was shown with, so recording it again changes nothing, also when the render size
  has another aspect ratio than the view. After Ctrl+Shift+K in the main window the animation window comes to
  the front, so a typed end frame goes into the script. The frame slider is narrower, so the toolbar keeps
  Auto-insert in view at the default width.
- **License**: the viewer's code is under the MIT License (LICENSE). The ready-to-run apps also contain PyQt5
  (GNU GPL v3) and ffmpeg (GNU GPL), so each app as a whole is conveyed under the GNU GPL v3, as were the
  earlier apps. The apps now carry the license texts of the app, of Python and of every bundled Python package,
  and what the bundled ffmpeg says about its build (LICENSE.txt and LICENSES/ with BUNDLED.txt, the list of
  bundled packages, versions and licenses; made by build_licenses.py during the build, which stops when they
  are missing); THIRD_PARTY_NOTICES.md lists the bundled software, the third-party parts of Qt and ffmpeg and
  where the source code of each is. Help ▸ Licenses and
  third-party notices (was: Third-party notices) has a button that opens the license texts, and the About box
  names the licenses. The files ported from 3Dscript carry its copyright line.
- Windows app: no Universal C Runtime files any more (Windows 10 and 11 always use their own); Pillow's AVIF
  codec, which the viewer does not use, is left out.

## v0.7.0 (2026-11-30): 3D animations, tester feedback on the 3D view

- **3D animations** (View ▸ 3D animation…, *Animate…* in the 3D tab): scripts in the animation language of
  3Dscript, ported from its sources (BSD 2-Clause) and checked against them, so the same scripts run in both.
  Autocompletion with keys as in VS Code (offers while a word is typed, Enter or Tab inserts the selected one;
  *Auto-insert*, off at first, inserts a single offer at once as 3Dscript does; `<…>` fields, current values
  and ranges),
  error underlining with a message per line, highlighting, Record (view, contrast, cropping), the examples of
  3Dscript and a keyword reference (F1). Preview in the 3D view with a frame slider; Render video… as MP4,
  numbered PNGs or a TIFF stack at any size and frame rate, always at full quality; time series via
  `change timepoint`. Per-channel bounding box and front/back clipping are drawn; lighting is not.
  Macros (`script` blocks) run with limits (steps, nesting, 3 s per frame) so a script cannot freeze the app;
  frame numbers go up to 100000; the preview follows an edit once typing pauses; New, Open and Examples ask
  before replacing unsaved edits.
  See [Animations](https://manuel-kunisch.github.io/imspector-msr-viewer/animation/index.html).
- **Scale bar in rotated views**: 3Dscript's scale bar positions. The *view* corners draw a bar in the screen
  plane, as before; the new *object* positions draw bars along the x, y and z edges of the box, which keep their
  true length in any rotation, also edge-on. Length can be set (Auto follows the zoom).
- **No z stripes while moving, if wanted**: *While moving* in the 3D tab: Fast (as before), Smooth (half
  resolution without the stripes of the coarse step) or Full quality. Saved images and animations are always
  at full quality.
- **Contrast**: a channel list in the *Contrast* group; the 3D histogram uses the axis of the 2D histogram;
  *2D* also sets gamma 1 (Shift+click: all channels); *Follow 2D* links the 3D window and the 2D levels both
  ways; *Opacity γ* (3Dscript's alpha gamma) per channel; tooltips on why the transparency modes look darker.
- **Z scale** in the 3D tab: stretches the volume in z for display, without reloading; highlighted when the
  file has no z step.
- **Resolution** at the top of the 3D tab: Auto names its binning, an orange line says when and why the volume
  is shown binned, *Full resolution* loads every voxel; modes that give the same binning no longer reload.
- **ImageJ TIFFs without `spacing`** have a z step of 1 unit, as in ImageJ (the z step was "unknown", so such
  stacks looked too flat in 3D).
- **Calibration override for `.msr`**: Tools ▸ Calibration also works on `.msr` stacks, to correct a pixel
  size, z step or frame interval recorded wrongly. *Apply to*: this stack, the channels of this scan (the
  default), the tiles of a mosaic or all stacks. Only changed values apply, after a warning that lists the
  stacks; the file is not changed. The Info tab and tooltip show the recorded values, saved TIFFs and
  `metadata.json` note the override, the 2D view keeps its zoom, line-scan windows and the 3D view follow;
  *Restore recorded* (or typing the recorded value back) undoes it. Mosaics keep their tiles' recorded values.
- ImageJ TIFF export of a stack without a pixel size no longer claims 1 µm per pixel (no unit is written).
- 3D: the last z bin of a binned volume that is only partly filled no longer stretches the box; the volume size
  is given in MB (10⁶ bytes).
- README: Miltenyi Biotec (formerly LaVision BioTec), and a note that this project is not affiliated with it
  and that Abberior's *Imspector* `.msr` files are another format. A section on animations: an example as
  GIF, the editor and Auto-insert, and tables of the whole script language.

## v0.6.1 (2026-11-26): fixes

- Greyed-out menu entries are drawn grey in the dark theme. Before, a white shadow made them look brighter
  than the active ones (e.g. the header and *All N channels* in the Composite menu).
- Line scan: the tooltip of *Align to first stack* says cross-correlation, as the code does it.
- README: a line scan screenshot (170 nm beads), and all screenshots in the app's dark theme.

## v0.6.0 (2026-11-26): 3D view

![The 3D view with Composite on: the channel menu of the Composite button and the channel rows of the 3D tab](docs/3d_composite.png)

- **3D view** (View ▸ 3D view, key 3) of z-stacks and 3D mosaics: interactive volume rendering on the graphics
  card, a Python port of the renderer of the Fiji plugin [3Dscript](https://github.com/bene51/3Dscript)
  (Schmid et al., Nat. Methods 2019; BSD 2-Clause).
  - Mouse: drag rotates, Shift+drag moves, the wheel zooms about the cursor; keys R / Home, F, arrows, + / −.
  - Per channel: a colour or a lookup table (Fire, Viridis, HiLo, Inverted), Min / Max on the histogram of the
    whole volume, gamma, weight, visibility; Auto, Full, 2D and Reset.
  - Independent transparency, combined transparency and maximum intensity projection; sampling Fast / Normal /
    Fine; background colour, bounding box, scale bar and axes.
  - View presets 3D, XY, XZ, YZ, Fit; rotation angles and zoom as numbers.
  - The volume loads in the background with progress and Cancel; resolution Auto, Full, ½, ¼.
  - Save PNG at full quality with the overlays, or copy the image.
- **Several channels in 3D through Composite.** The 3D view shows what the 2D view shows: with Composite off
  only the selected channel, with Composite on the channels of the composite. When a file has more channels
  of the same size, the 3D tab says how many are shown and offers *Show all N channels*; the status bar says
  so when 3D is switched on. See [Several channels in 3D](https://manuel-kunisch.github.io/imspector-msr-viewer/3d/channels.html).
- **Choose the channels of the composite**: the arrow ▾ next to the *Composite* button, View ▸ Composite
  channels and *Choose channels* in the 3D tab open a menu with a tick box per channel; the tick boxes of the
  composite table do the same. All channels of the same size are merged at first, one always stays.
  Switching Composite on in 3D keeps the 3D tab in front.
- OpenGL 3.3 through PyQt5 alone (no new dependency); macOS uses an OpenGL 4.1 core profile.
  `MSR_VIEWER_SOFTWARE_GL=1` selects Qt's software renderer on Windows where no graphics driver is available.
- Help ▸ Third-party notices; THIRD_PARTY_NOTICES.md with the 3Dscript license.

## v0.5.0 (2026-11-26): compressed files, mosaics and stitching

- Files saved compressed by ImSpector open like any other.
- Mosaics (tile scans) as one stack: tiles at their stage positions, or stitched (overlaps registered in 2D
  or 3D, all shifts solved together, inconsistent ones dropped) and blended (linear feathering, average,
  maximum, none). The Mosaic tab has the options, the overlap and tile tables and tile outlines.
- TIFF, PNG and MP4 export of the fused mosaic as shown; `python msr_mosaic.py file.msr --align` on the
  command line.
- macOS (Apple Silicon) app and DMG (build_macos.sh).

## v0.4.0 (2026-10-02): TIFF files, calibration, composite

- TIFF, OME-TIFF and ImageJ files next to `.msr` files, with the same tools.
- Tools ▸ Calibration for TIFFs without pixel size, z step or frame interval.
- Composite (View ▸ Composite, C): the channels of a file merged, each with its own colour and levels; also in
  PNG and MP4 export.

## v0.3.1 (2026-09-25)

- Windows app (PyInstaller, build_windows.ps1) and a new app icon.

## v0.3.0 (2026-09-25): video export, PSF analysis, line scan

- Real-time playback and MP4 export with the recorded frame timing (× speed), or at a fixed frame rate.
- PSF analysis (Tools ▸ PSF analysis): lateral and axial widths at FWHM, 1/e or 1/e² from threshold crossings
  and a Gaussian fit.
- Line scan / correlation between chosen stacks (Tools ▸ Line scan): profiles along a line, Pearson r,
  sub-pixel alignment.

## v0.2.1 (2026-09-25)

- Frame times as plain text, one value (s) per line.
- Windows: paths beyond 260 characters.

## v0.2 (2026-09-24)

- First version: reader, OME-TIFF / ImageJ TIFF export with metadata.json, and the viewer.
