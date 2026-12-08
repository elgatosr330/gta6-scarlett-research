# Square lighting artifacts on NVIDIA Blackwell (open)

**Status:** open. Two hypotheses falsified; one live suspect, untested.

Symptom: flat, bright, axis-aligned rectangular patches in lit geometry —
seen on faces and clothing indoors, and on distant foliage along a river
treeline. Present in gameplay, cosmetic, no crash.

Host: NVIDIA GeForce RTX 5060 Ti (Blackwell), driver 610.57.04, 16311 MB VRAM,
larp under Wine, RT on.

## Falsified: DLSS

The artifacts were first reported in the same run that enabled DLSS for the
first time, so the upscaler was the obvious suspect — blocky ghosting on a
moving subject is a classic bad-motion-vector artifact.

Falsified by the user's own observation: **"bug was here prior to dlss."**
The artifacts predate the upscaler being turned on.

## Falsified: the view-heap null slots

larp's host view heap on this machine holds 1,000,000 views
(`descriptor/host.rs`, `PORTABLE_VIEWS`); the 2,097,152 path (`UNCAPPED_VIEWS`)
is AMD-only and `fits()` refused it here. larp reserves `SINGLES` (1<<17) plus
`STAGED` (1<<18) for its own dynamic slots, so:

    title_end(1_000_000) = 1_000_000 - (2 + 131_072 + 262_144) = 606_782

which matches the logged warning exactly:

    host view heap: title slots past 606782 read a null slot count=1245184 end=606782

The title declares a heap of 1,245,184 — **more than twice what it gets** — so
on the face of it over half its descriptor range reads null, and null
descriptors sample as zero. That fits "flat, wrongly-lit patches" well.

It is still wrong. larp carries an always-on high-water diagnostic at the one
place a title slot is mirrored (`host.rs`, `make_from`):

    host view heap: a title slot past its end, not made

**It fired zero times in the entire session.** The title's declared heap size
is a reservation, not usage: nothing was ever written past 606,782. The null
slots are never read, and the warning is capacity bookkeeping, not a defect.

## Live suspect: CS_ShadowRenderTiledCascades on Blackwell

`crates/larp-gpu/src/shader_replace.rs` selects how program
`191ecaed66eea3b1` (`CS_ShadowRenderTiledCascades`) is loaded. Upstream's own
comment names this symptom:

> Ada/Ampere/Turing (#1201) keep the `-O3` replacement **so blocky shadows do
> not regress**.

A *tiled* shadow-cascade compute shader is the right shape of cause for
axis-aligned rectangular patches of wrong lighting.

Blackwell appears in that policy only for a different reason: on driver
616.00..621.00, `-O3` triggers a `ptxas` OOM, so those drivers divert to the
`nvidia-od/` sidecar (or skip the replacement if it is absent).

This machine is Blackwell on **610.57.04** — below that window — so the policy
chose `UseO3`, and the log confirms the base file was used:

    shader replaced hash="191ecaed66eea3b1" stage="compute"
      file=...\shader-replace\191ecaed66eea3b1.compute.dxil

That is upstream's intended branch. But the "no blocky shadows" property is
asserted for Ada/Ampere/Turing only; Blackwell is covered in that code purely
for the OOM carve-out. **`-O3` on Blackwell is untested for blockiness**, and
this host is the uncovered case.

All 87 replacements loaded, no compile failures, so this is a correctness
question about the emitted code, not a load failure.

## The test (not yet run)

`LARP_NVIDIA_SHADOW_REPLACE` overrides the policy: `1`/`o3`/`on`, `od`, or
`0`/`off`/`skip`. The `nvidia-od/191ecaed66eea3b1.compute.dxil` sidecar is
present on disk, so all three states are reachable with no rebuild.

Compare the same scene (the river treeline reproduces it reliably) across:

| Setting | Shader used |
| --- | --- |
| unset (current) | base `-O3` replacement |
| `od` | `nvidia-od/` sidecar |
| `0` | no replacement; larp's translated shader |

If the patches change or clear between these, the artifact is localised to
`CS_ShadowRenderTiledCascades` and the fix is a Blackwell arm in
`nvidia_shadow_policy()`. If all three look identical, the shadow path is
ruled out too and the next suspect is the once-fired null UAV
(`format=39 raw=true width=182452224`).

## Still unisolated

The running binary is a local build (census logging added to
`emit/sites.rs`), not the shipped one. The change only adds a `note()` on
programs that are not replaced and should not alter emitted code, but that is
reasoning, not measurement. `larp.exe.stock` is preserved next to it, so a
swap is the control if the shadow test comes back clean.

## Refinement: the shadow replacements are mostly *ray-traced and tiled*

Naming the replaced programs (`tools/shader-names.sh`, which mines
`shaders/replace/<hash>.<stage>.hlsl` headers) changes the shape of this
investigation. Of the 87 programs larp replaced in the crashed run, **31 are
shadow programs**, and they are overwhelmingly ray-traced and tiled:

    RTShadowTrace32TemporalHQ_OneOver8RPP_TiledFarOnly
    RTShadowTrace32TemporalHQ_OneOver4RPP_Tiled
    RTShadowTrace32HQ_TiledFarOnly
    CS_RTDistantShadowTrace32_Tiled_d6296256_Wrapped
    CS_RTDistantShadowTraceTemporalUpsample4X32_Tiled
    CS_RTDistantShadowTraceLeakPlugTemporalUpsample4X32_Tiled
    CS_TraceShadowRays_Checkerboard
    TraceShadowRays_Fullres
    IrradianceCache_ShadowTrace[_WithFar]
    LaserLightShadowRaytracing
    ... (31 total)

Three things in those names matter:

- **`_Tiled`** on nearly all of them. A tiled program that goes wrong goes
  wrong in tile-sized rectangles.
- **`FarOnly` / `RTDistantShadow`** - dedicated distant-geometry paths. The
  clearest screenshot of the artifact is a *distant treeline*.
- **`OneOver2RPP` / `OneOver4RPP` / `OneOver8RPP`** plus
  `TemporalUpsample4X` and `LeakPlug` - these trace a fraction of a ray per
  pixel and reconstruct the rest temporally. Sparse tiled sampling with a
  temporal upsample is the standard way to get blocky lighting when the
  reconstruction is fed something it does not expect.

### The earlier test was too narrow

`LARP_NVIDIA_SHADOW_REPLACE` selects the load of exactly one program,
`191ecaed66eea3b1` (`CS_ShadowRenderTiledCascades_9945271c_Wrapped`) - the
**rasterized** cascade shader. It does not touch the other 30. A null result
from that switch would therefore have said much less than first described
here: it would rule out one program of thirty-one.

### Better control, already built for this

`shader_replace.rs:300` documents a switch whose stated purpose is this exact
question:

> `LARP_SHADER_REPLACE=0` (or `off`): no replacement is read and every shader
> is the translation's, **to tell a fault that goes with a replacement from
> one that does not** without moving the folder.

Test ladder, one variable at a time, same scene (the river treeline):

1. `LARP_SHADER_REPLACE=0` - all 87 replacements off.
   - artifacts gone -> a replacement causes them; bisect the 31 shadow ones
   - artifacts remain -> replacements are innocent; look at the translation
     or the RT path itself
2. only if (1) implicates a replacement: `LARP_NVIDIA_SHADOW_REPLACE=od|0`
   to test the one rasterized cascade program, then narrow among the RT
   shadow set.

Expect (1) to cost performance and possibly correctness elsewhere - the
replacements exist for good reasons, including the host ray queries. It is a
diagnostic run, not a playable configuration.

`run.sh:203` only fills `LARP_SHADER_REPLACE` in when it is unset, so setting
it explicitly is respected. Given that `LARP_CARD_TIMES` did not reach the
process from `linux.env`, prefer the prefix registry route
(`pfx/pfx/user.reg`, `[Environment]`) for this test too.

## DECISIVE: the artifact survives with every replacement off (2026-12-07)

Ran `LARP_SHADER_REPLACE=0`, confirmed in the log:

    shader replacements: off (LARP_SHADER_REPLACE=0), every shader is the
    translation's
    'shader replaced' lines: 0   (the previous run: 87)

The artifact was **unchanged** - the same bright horizontal blocks on a deck
railing, road, grass and the character, at 14 fps / 73.7 ms / 10,602 draws.

This run removed more than intended, which makes the negative result
stronger. Five programs do not translate at all and their draws were dropped
outright:

    shader: does not translate, its pipelines' draws are dropped
      error=converter shader.dxil v2: GFX10 code at 0x1e70:
            a descriptor read only as data is not supported

    002e93a6cc2aa355  CS_TraceShadowRays_Half
    07c93bfb77fecebb  CS_TraceShadowRays_Full
    0e64f14fae060d04  CS_TraceShadowRays_Quarter
    96ccb14ef981fd85  CS_TraceShadowRays_Eighth
    dbdbf36298727135  TraceShadowRays_FullAdaptive

Those are the core shadow ray tracers, and they have hand-written
replacements precisely because the translator cannot handle them.

### What this falsifies

- **A replacement shader causes the artifact.** None were loaded; it persisted.
- **The shadow ray-tracing path causes it.** The five primary shadow tracers
  were not executing at all, and the other 31 shadow programs ran as plain
  translations. It persisted.
- **`LARP_NVIDIA_SHADOW_REPLACE=od|0` would have found it.** That switch
  governs one program of thirty-one, and the whole replacement set is now
  ruled out anyway. The originally proposed test would have proved nothing.

### What remains

The artifact is in **larp's translation of the console's code**, not in any
hand-written replacement and not in the shadow path.

Inside the translation, the leading candidate is unchanged and now carries
the weight alone: the console's wave64 compute programs are run as **two host
waves of 32** on NVIDIA (`emit/mod.rs:272`, `emit/lower.rs:585`), and
`wave_local` (`emit/lower.rs:1556`) decides when each host wave may stand
alone instead of exchanging through LDS. Its documented shortcut:

> `v_readfirstlane` of a value that differs between lanes is taken as it is
> (this host wave's first lane)

On the console that broadcasts lane 0 of 64; split in two, the upper host
wave broadcasts **lane 32** instead. Wrong values across half a wave, in
32-lane blocks. The artifact measures roughly 8 x 4 pixels = 32 lanes.

### The next test

No runtime knob exists - `host.rs:3121` takes the wave width from the
device's `WaveLaneCountMax`, and `LARP_HOST_MAX_WAVE` is read only by the
offline `translate` subcommand. Testing this needs a local build that forces
the conservative path, i.e. makes `emit/mod.rs:556` never choose
`with_local_waves` so every console wave64 program uses the two-wave LDS
exchange.

If the blocks vanish with local waves forced off, the cause is proven and the
fix is a correction to `wave_local`'s shortcut rather than a global
disabling (the local-wave path exists for speed).

## FALSIFIED: the local-waves shortcut (2026-12-07, later)

Built larp with a runtime switch, `LARP_NO_LOCAL_WAVES=1`
(`crates/larp-shader/src/emit/lower.rs`, guarding both `with_local_waves` and
`with_local_waves_any`), so every console wave64 compute program takes the
form where the two host waves exchange through group memory instead of each
standing alone. Replacements on, one variable changed.

**The artifact was unchanged** - the same bright horizontal blocks on the
character's shoulders, an umbrella and the deck.

### What this falsifies, precisely

`wave_local`'s documented `v_readfirstlane` shortcut is **not** the cause.
Forcing the conservative exchange path everywhere changed nothing.

### What it does not falsify

`LARP_NO_LOCAL_WAVES` does not stop the wave64 -> 2 x wave32 **split**; the
programs still run as two host waves of 32, they only stop skipping the
exchange. If the exchange path is itself wrong, this test could not show it.
The broader wave family stays open but is weaker now, since the exchange form
is the conservative one that is supposed to be correct.

Three programs fail to translate with the switch on ("a lane mask exchanged
where not every lane runs is not supported"):
`CS_ShadowRenderTiledMiscHairAlphaPPPC`, `CS_ShadowRenderTiledMiscHairPPPC`,
`CS_ShadowRenderTiledCascadesAlphaPPPC`. They are shadow variants, and the
earlier replacements-off run already showed that removing far more shadow
work does not remove the artifact, so their absence does not explain the
result either way.

### The wave path's real cost (and a correction)

| run | fps | frame | draws | ms on GPU |
| --- | --- | --- | --- | --- |
| baseline, clean GPU | 15.5 | 64.5 ms | 4,976 | 0.0 |
| no-local-waves, clean GPU | 11.5 | 87.2 ms | 11,427 | 3.8 |
| no-local-waves, **llama-server running** | 0.5 | 1953 ms | 13,059 | 420.7 |

An earlier reading of the third row as "forcing the exchange path costs ~100x
and makes the GPU the bottleneck" was **wrong**. LM Studio's `llama-server`
had started at the same minute as that launch and was holding 12,078 MiB on
GPU 0 (of 16,311) plus 7,708 MiB on GPU 1 - the game was starved of VRAM. With
the card free the same configuration runs at 11.5 fps with 3.8 ms of GPU wait,
still CPU-bound. The cost is real but modest.

This is the second time in this project that the local AI's VRAM use has
produced a false performance diagnosis; check `nvidia-smi
--query-compute-apps` before attributing any slowdown.

## Status after both controls

Ruled out by measurement, not argument:

- DLSS (predates it, per the user)
- the view-heap null slots (the write-past-the-end diagnostic fired zero times)
- resource and timing pressure (artifact in a 139-draw cutscene at a locked 60 fps)
- every hand-written replacement (artifact survived with all 87 off)
- the shadow ray-tracing path (artifact survived with its core programs dropped)
- `wave_local`'s local-waves shortcut (artifact survived with it forced off)

Still open, in rough order of promise:

1. The two-wave **exchange** form itself, or some other part of the wave64
   lowering that both tested paths share.
2. Something outside the shader lowering entirely - a buffer fed wrong.
   `heapfeed` performs ~5,200 copies a frame into one card buffer, on the
   caller's thread; a mis-placed copy would put garbage in a region and show
   as bright rectangles over surfaces. The once-fired null UAV
   (`format=39 raw=true width=182452224 count=0`) sits in this family.
3. Tiled/clustered lighting structures, which would explain the block shape
   without any wave involvement.

The 8 x 4 block measurement that motivated the wave theory is still
unexplained, but it is no longer evidence for the mechanism that was tested.

## Eliminated: the title's entire lighting and shadow settings surface

Cold start with the settings **verified applied** this time:

    settings.ini: 20 of 103 options set: directional_shadow_quality=low,
    global_illumination_quality=low, lighting_quality=low,
    local_shadow_quality=low, particle_quality=low, reflection_quality=low,
    subsurface_scatter_quality=low, volumetrics_quality=low,
    decal_quality=low, deepsurface_quality=low,
    directional_screen_space_shadow_quality=0, object_detail_distance=0.5,
    small_cull_threshold=2, rt_directional_shadows=low,
    rt_local_shadows=low, rt_lod_light_shadows=off, rt_dynamic_shadows=off,
    volumetrics_lighting_quality=low, water_lighting_quality=low, ...

(One of 21 was rejected: `ssro_sample_count` takes `1, 2, 4, 8`, not `low`.)

**The artifact was unchanged.** Every lighting and shadow feature the title
exposes is therefore ruled out.

## The weakest link in the chain is DLSS

Everything above was eliminated by a controlled test. **DLSS was eliminated by
the user's recollection** ("bug was here prior to dlss") and never by a run
with the upscaler off.

It also fits the appearance better than anything remaining: the artifact is
screen-aligned horizontal bars of displaced, brighter content, which is what a
temporal upscaler produces when fed bad motion vectors or depth. DLSS has been
on (`balanced`, preset M, render 2224x1248 -> output 3840x2160) in every run
where the artifact was seen.

**Next test, and it is cheap:** `LARP_UPSCALER=""` (or `off`) from a cold
start. `run.sh` exports this one, so linux.env is enough. One variable, no
rebuild. If the blocks go, the hunt is over and the question becomes which
input DLSS is being handed wrongly. If they stay, the upscaler is finally
eliminated by measurement and the cause is structural inside larp -- the
wave64 exchange path, or a mis-fed buffer (heapfeed's ~5,200 copies a frame),
being the leading candidates.

## DLSS eliminated by measurement (not recollection)

Cold start, verified from the log before the observation was taken:

    settings.ini: 21 of 103 options set: upscaler=off, ...
    'feature made' (the line DLSS logs when its feature is created): 0
    no FidelityFX upscaler context created

**The artifact was unchanged.** The user's original report that it predated
DLSS is confirmed.

Note the first attempt at this test was invalid: `LARP_UPSCALER=""` reads as
*unset*, so run.sh fell back to its default and DLSS stayed on
(`the title made its FidelityFX context upscaler="DLSS"`). The documented
values are `default, off, dlss, fsr, dittosr` - it must be `off`. Caught by
checking the log before looking at the screen, which is the only reason that
run did not become a second false elimination.

## The whole title-side surface is now eliminated

Every one of these by a controlled test with the configuration verified
applied:

| candidate | how it was ruled out |
| --- | --- |
| DLSS / upscaling | `upscaler=off`, verified; artifact unchanged |
| view-heap null slots | write-past-the-end diagnostic fired zero times |
| resource / timing pressure | artifact in a 139-draw cutscene at a locked 60 fps |
| all 87 shader replacements | `LARP_SHADER_REPLACE=0`; artifact unchanged |
| the shadow ray-tracing programs | dropped outright; artifact unchanged |
| `wave_local`'s local-waves shortcut | `LARP_NO_LOCAL_WAVES=1`; artifact unchanged |
| the title's lighting and shadow settings | 20 keys at minimum, verified; artifact unchanged |

The artifact is therefore **structural inside larp**, not a feature of the
title that can be switched off and not anything in the replacement set.

## What is left

1. **The wave64 -> two-wave32 split itself.** `LARP_NO_LOCAL_WAVES` only
   stopped the *skipping* of the exchange; both tested paths still split a
   console wave64 across two host waves of 32. An 8 x 4 pixel block is 32
   lanes. Testing this needs a form that does not split at all, which the
   host cannot run natively - so it needs a different instrument, such as
   forcing `widen` or comparing a program's output against the console's.
2. **A mis-fed buffer.** `heapfeed` copies ~5,200 ranges a frame into one
   card buffer, "at once, on the caller's thread", with the submission then
   waiting on them. A wrongly placed copy puts garbage in a region, which
   would read as bright rectangles over surfaces. The once-fired null UAV
   (`format=39 raw=true width=182452224 count=0`) belongs to this family.
3. **Descriptor or table handling** (`tablefill`: 5,358 transient tables and
   52,462 entries a frame).

The block geometry has never been measured precisely. A lossless screenshot
at native resolution would discriminate: 8 x 4 points at wave lanes, 8 x 8
at tiles, and an irregular size at a buffer being fed wrong. That is the
cheapest next step and needs no game run.

## MEASURED: the blocks are not quantised to any grid

Captured at true 1:1 - `resolution = 2560x1440` pinned to the monitor's
native mode, `upscaler = off`, game fullscreen, verified from the log
(`the title's output size this run: 2560x1440`) and from the capture itself
(content exactly 2560x1440, no letterbox). Every pixel is a render pixel.

43 rectangular bright regions, found as connected components at least 40
luminance above a 50-row local median background and at least 60% filled:

    HEIGHT   median 12   mean 12.8   range  4..27
    WIDTH    median 17   mean 20.0   range 12..52

    heights a multiple of  4:  30%   (chance 25%)
    widths  a multiple of  8:   5%   (chance 12.5%)
    widths  a multiple of 16:   5%   (chance 6.2%)

Grid alignment of block edges, y and x modulo 4/8/16/32/64: no enrichment
above chance. (Apparent x3-x4 "enrichment" at mod 64 is what 171 samples in
64 bins look like by chance; it disappears under connected-component
analysis.)

### What this falsifies

- **Wave lanes.** A wave32 artifact would be rigidly quantised - 32 lanes as
  8 x 4 pixels. These are not. The "about 8 x 4" figure that motivated the
  whole wave theory came from eyeballing scaled, JPEG-compressed screenshots
  and was simply wrong. It cost a patch, a rebuild and a test run.
- **Tiled or clustered structures.** Tile classification or clustered
  lighting would align to an 8 or 16 pixel grid. No alignment exists.

### What it leaves

Irregular, unaligned, arbitrarily-sized bright rectangles are what **data
landing in the wrong place** looks like, not what a shader computing wrong
values looks like. The leading candidate is now:

**`heapfeed`** - the title's graphics heap mirrored into one card buffer by
~5,200 copies a frame, taken "at once, on the caller's thread", with the
submission waiting on them (`crates/larp-gpu/src/heapfeed.rs`). A copy
landing at the wrong offset puts unrelated bytes into a region the shaders
then read as material or lighting data. The once-fired null UAV
(`unordered buffer view: the host would refuse it, left null format=39
first=10891040 count=0 stride=0 raw=true width=182452224`) belongs to this
family.

Secondary: descriptor/table handling (`tablefill`: 5,358 transient tables,
52,462 entries a frame).

### Method note

Four capture attempts failed before this one produced usable pixels: chat
re-encoding, the wrong window, a scaled 2420x1360 pane, and a letterboxed
window. Each would have yielded a confident wrong answer. The lesson is the
same one the settings retraction taught: **verify the instrument before
trusting the reading.** For a geometry measurement that means confirming
render resolution equals display resolution and the capture is lossless.
