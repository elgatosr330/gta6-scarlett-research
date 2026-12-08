# Square lighting artifacts (OPEN)

Bright, flat, hard-edged horizontal rectangles drawn over surfaces. Cosmetic;
no crash, no instability. **Nine candidate causes eliminated by controlled
test. Not yet solved.**

Host: NVIDIA RTX 5060 Ti (Blackwell), driver 610.57.04, 16 GB; larp under
Proton/umu; title build `930.048.020-vb_sub_story`, Xbox Series X profile.

## Appearance (what any explanation must account for)

- **Brighter than their surroundings**, near-white / overexposed - not
  wrong-dark. A missing shadow brightens, but so does wrong data.
- **Hard-edged, flat interiors**, axis-aligned, wider than tall.
- **Everywhere, on every surface class**: skin, clothing, foliage, deck
  boards, railings, roads, building walls, a parasol, water edges. Not
  confined to dynamic objects, nor to distant geometry.
- **Flicker/crawl** between frames (player-reported); a single still can miss
  them entirely.
- Present in a **139-draw cutscene at a locked 60 fps** and in a 11,000-draw
  open-world view at 12 fps alike. **Load-independent.**

### Measured geometry (true 1:1 capture)

`resolution = 2560x1440` pinned to the monitor's native mode, `upscaler =
off`, game fullscreen; verified in the log (`the title's output size this
run: 2560x1440`) and in the capture (content exactly 2560x1440, no
letterbox). Every pixel a render pixel. 43 connected components, >40 luminance
above a 50-row local median, >=60% filled:

    HEIGHT  median 12   mean 12.8   range  4..27
    WIDTH   median 17   mean 20.0   range 12..52

    heights multiple of  4:  30%   (chance 25%)
    widths  multiple of  8:   5%   (chance 12.5%)
    widths  multiple of 16:   5%   (chance 6.2%)
    edge alignment y,x mod 4/8/16/32/64: no enrichment above chance

**Unquantised and unaligned.** This is the single most constraining fact
about the artifact.

## Eliminated, each by a controlled test

| # | candidate | test | result |
| --- | --- | --- | --- |
| 1 | DLSS / upscaling | `upscaler=off` verified (`feature made` count 0) | unchanged |
| 2 | view-heap null slots | always-on write-past-end diagnostic | fired **zero** times all session |
| 3 | VRAM / frame-time pressure | artifact in a 139-draw cutscene at locked 60 fps | unchanged |
| 4 | all 87 shader replacements | `LARP_SHADER_REPLACE=0` (log: "off ... every shader is the translation's", 0 replaced) | unchanged |
| 5 | the shadow ray tracers | the five `CS_TraceShadowRays_*` dropped outright (they do not translate) | unchanged |
| 6 | `wave_local`'s local-waves shortcut | `LARP_NO_LOCAL_WAVES=1` (local patch) forces the two-wave LDS exchange | unchanged |
| 7 | the title's lighting+shadow settings | 20 keys at minimum, **verified applied** (GI, lighting, volumetrics, reflections, decals, subsurface, deepsurface, all four `rt_*_shadows`, screen-space sun shadows, timecycle) | unchanged |
| 8 | wave-lane geometry | 32 lanes = 8x4 px would be rigidly quantised | **not quantised** |
| 9 | tile / cluster geometry | tiled lighting or tile classification aligns to 8 or 16 px | **no alignment** |

Note on (2): the diagnostic that fired zero times counts **device writes**
past the end, not **shader reads** that get clamped - the replacement HLSL
headers show shaders clamping view indices to "null slot 999999", a separate
mechanism that carries no diagnostic. The elimination still holds, for two
better reasons: the title never wrote a descriptor past 606,782, so it has
none to index there; and `fill_null` (`descriptor/host.rs:595`) writes genuine
null descriptors into every slot, so a clamped read returns **zero** - which
darkens. The artifact is brighter than its surroundings, so a null read is the
wrong shape of fault entirely.

Note on (5): a program whose shader fails to translate has its **draws
dropped**, which leaves the target's prior contents rather than disabling the
feature. That weakens (5) on its own - but (7) disabled the same features
cleanly through the title, with the same result.

## What remains

The artifact is **structural inside larp**: not a title feature that can be
switched off, not in the hand-written replacement set, not in the wave
lowering's local-wave form, and not shaped like any lane or tile grid.

Irregular, unaligned, arbitrary-sized bright rectangles are the signature of
**data landing where it should not**, rather than a shader computing wrong
values. Ranked:

1. **`heapfeed`** (`crates/larp-gpu/src/heapfeed.rs`) - the title's graphics
   heap mirrored into one card buffer. ~5,200 copies a frame, taken "at once,
   on the caller's thread", with the submission waiting on them. A copy at a
   wrong offset or length puts unrelated bytes where shaders read material or
   lighting constants. The once-fired refusal belongs here:

       unordered buffer view: the host would refuse it, left null
       format=39 first=10891040 count=0 stride=0 raw=true width=182452224

   (`format=39` = `DXGI_FORMAT_R32_TYPELESS`, raw, 174 MB range, `count=0`.)
2. **Descriptor / table handling** - `tablefill` builds 5,358 transient
   tables totalling 52,462 entries a frame; `descriptor::stage::ways` places
   buffer views at the title's making.
3. **The wave64 -> two-wave32 split's shared machinery.** `LARP_NO_LOCAL_WAVES`
   only stopped the *skipping* of the exchange; both tested forms still split
   a console wave64 across two host waves. Weakened by (8) but not closed.

## Not yet tried

- Reading `heapfeed.rs` and `tablefill` closely for an off-by-one or
  wrong-length path, and adding a diagnostic that validates copy destinations.
- The title's own `texture_*` / streaming settings (untouched; the artifact
  could be a texture or material read rather than lighting).
- Capturing the same scene twice to see whether block positions are stable or
  move - stable-per-geometry implies material/texture data; moving implies a
  screen-space or temporal pass.

## Method notes (earned the hard way)

- **Verify the instrument before trusting the reading.** `settings.ini` is
  read **once at startup**; a whole session of "no change" results from live
  edits were measuring nothing. The check is `grep -ai settings play.log` for
  the "N of 103 options set" line.
- `LARP_UPSCALER=""` reads as *unset* and silently falls back to DLSS. The
  values are `default, off, dlss, fsr, dittosr`.
- Screenshots pasted into chat are re-encoded and scaled; so is a windowed or
  letterboxed capture. An "about 8x4" estimate from such an image sent this
  investigation into a patch, a rebuild and a test run for nothing. Geometry
  needs render-resolution = display-resolution and a lossless capture.
- Check `nvidia-smi --query-compute-apps` before attributing any slowdown:
  the local AI's VRAM use has produced two false performance diagnoses here.
