# The baseline: larp (LarpCity)

**Set 2026-12-07.** This replaces the previous mandy/leonida baseline. Everything
from that era is preserved under [`archive/mandy-era/`](../archive/mandy-era/)
and the research findings remain in [`docs/research/`](research/) -- they are
still true, they simply describe a runtime we no longer run.

## How to play

```sh
bash tools/play.sh
```

| | |
|---|---|
| install | `~/tools/larpcity/extracted/Larp` (release `v1.2.4-linux`) |
| config | `~/.config/larp/linux.env` |
| saves | `~/.local/share/larp` |
| pipeline cache | `~/.cache/larp` (~9 GB once warm) |
| upstream | `github.com/larpcity/larp` (was `gamingwithhomie/larp`) |

## Why we switched

Not tuning. **Architecture.**

The Xbox compiler **inlines BVH structure walks into the shaders** -- software
traversal of the console's own acceleration-structure format, baked into the
shader code. The two runtimes answer that completely differently:

| | mandy / leonida | larp |
|---|---|---|
| console ray walks | translated literally, or **every ray forced to miss** (`LEONIDA_BVH_MISS=1`) | **pattern-matched and replaced with native hardware ray queries** |
| consequence | indirect light had to be **faked** by an ambient stand-in (`LEONIDA_AMBIENT` etc.); structure-builder stages dropped, 224-390 draws/frame discarded | ray tracing runs on the GPU's RT cores |
| code | no equivalent | `emit/sites.rs` (3,109 lines) + `rt.rs` (5,193 lines) |
| measured here | **8-15 fps**, ray tracing off | **24-27 fps**, ray tracing on, ~2,900 draws/frame |

larp also ships ~53 hand-written DXIL **shader replacements** (`bin/shader-replace/`),
a pipeline cache that genuinely persists, and automatic NVIDIA handling
(`PROTON_FORCE_NVAPI`, `VKD3D/DXVK_FILTER_DEVICE_NAME=NVIDIA`) -- the last of
which is the same vendor-identification problem we had to fix by hand on mandy.

It is also **actively maintained**: 60 commits in the single day after we cloned
it, with issue numbers in the thousands. mandy was taken down and is static.

## The decisive difference in one line

mandy was CPU-bound on Wine page-tracking syscalls at **5-13% GPU**.
larp is **94% GPU** -- a normal, healthy, GPU-bound game.

That changes which optimisations matter: upscaling and GPU-side work now pay,
and the whole page-tracking line of investigation does not apply.

## Current configuration

`~/.config/larp/linux.env`:

```sh
LARP_FRAME_GENERATION="off"     # chosen: at a ~24 fps base, interpolation adds
                                # latency and artefacts for little felt gain
LARP_UPSCALER="dlss"            # the main GPU-bound lever
LARP_UPSCALER_SCALE="balanced"  # quality | balanced | performance
LARP_REFLEX="boost"
```

DLSS DLLs are installed in `~/.local/share/larp/dlss` (upscaler and ray
reconstruction from the release's `bin/dlss`; the **frame-generation** DLL taken
from the NVIDIA driver at `/usr/lib64/nvidia/wine`, which is newer -- 8.9 MB vs
the bundled 7.2 MB -- per larp's own docs).

Prerequisites installed **without root**, in `~/leonida-tools/bin`:
`winetricks` and `umu-run` (umu-launcher zipapp). larp's `setup.sh` needs both.

Microsoft's `d3dcompiler_47.dll` was copied into larp's Proton prefix by hand:
larp's winetricks step could not install it (no `wineserver` on PATH) and left
Wine's 370 KB builtin in place instead of the real 4.1 MB DLL.

## Not yet measured

Honest list -- these are plausible, not proven, on this card:

1. **DLSS on vs off.** Installed *after* the only gameplay sample, so the
   24-27 fps baseline is **without** it. `LARP_UPSCALER=""` for the off arm.
2. `balanced` vs `quality` scale.
3. `nv-profile --mb` (NVAPI shader heap) and `LARP_HOST_FLOAT` (NVIDIA float
   forms) -- both documented upstream as measured wins, neither verified here.

## What carried over from the mandy era

The runtime changed; the knowledge did not. Still useful and still true:

- the Agility SDK requirement (shader model 6.6) and `tools/get-d3d12.sh`
- Microsoft vs Wine `d3dcompiler_47` and what a missing one costs
- DXVK reporting NVIDIA GPUs with AMD's vendor id
- the decompile of the title itself (`GTA 6 Decompilation/`, 364,127 functions)
  -- that is about the **game**, not the runtime, so it is unaffected
- the reflex of measuring a control before believing a cause

See [`archive/mandy-era/README.md`](../archive/mandy-era/README.md) for what was
retired and why.
