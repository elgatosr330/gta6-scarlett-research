> **SUPERSEDED 2026-12-07.** This describes the retired mandy/leonida
> baseline. The current baseline is **larp** -- see
> [BASELINE.md](BASELINE.md). Kept because the evidence tables below
> (d3dcompiler, DXVK vendor id, the ambient stand-in, the Agility SDK)
> are still correct and still explain how this setup behaves.

# Playing GTA VI on Linux: the stable profile

**Use [`tools/play.sh`](../tools/play.sh).** It sets five things, every one
backed by a measurement, and nothing else.

```sh
bash tools/play.sh            # or: bash tools/play.sh /path/to/game_scarlett_master.exe
```

## Correction, 2026-12-07: "verified by us" is not the same as "safe to remove"

The first version of this profile set only what **we** had measured and dropped
everything else, including upstream's own defaults. That broke the picture:
a night scene rendered with the **ground black and geometry unlit**.

`play-nvidia.ps1:280-283` says why, in its own words:

> the light stand-in stays on while the rays are off. Off, with every ray
> missing, **shade went black and the sky white** (run n1, 453 frames); on, the
> same view is lit as on the console.

With `LEONIDA_BVH_MISS=1` every ray misses, so the ambient stand-in is not a
tuning knob -- **it is the indirect light**. Dropping it removed the lighting.

The rule this profile now follows: *our* unverified additions come out;
**upstream's measured defaults stay in**, with their measurement quoted beside
them. The mistake was treating "we have not verified it" as "it is unjustified",
when the justification existed and had simply not been read.

## Why a separate script

`launch_tuned.sh` carries ~49 `LEONIDA_*` exports accumulated over many
sessions. Audited, that set turned out to be mostly noise:

- **8 of our 12 change units have no measurable effect** on this machine
  ([change-review](research/change-review-ours-vs-others-20261204.md), 74 agents).
- **13 switches are read only by mandy's other C++ runtime** and do nothing in
  the Rust runtime we actually run.
- Several were justified by measurements that were later **falsified**.
- One, `LEONIDA_OUTPUT`, **crashes the title**.
- Every thread-priority knob is **inert**: `RLIMIT_NICE` is 0 here, so
  wineserver skips `setpriority` and every `SetThreadPriority` succeeds while
  changing nothing.

Fewer moving parts is itself a stability feature. Each unverified export is
something that can go wrong for a reason nobody can diagnose.

## What the profile sets, and the evidence

| setting | why | evidence |
|---|---|---|
| `WINEDLLOVERRIDES=d3dcompiler_47=n` | Wine's builtin HLSL compiler is materially incomplete — 21 of leonida's 56 runtime shaders failed under it, 11 on the play path, and a failed compile silently drops work | indirect draws **895-4,068/frame -> 0**; draws landing **208-321 -> 3,369/frame**. Black world -> visible world |
| `WINEDLLOVERRIDES=dxgi=n` | native-only resolution against Wine's builtin stub fails (`c0000135`) and wined3d null-derefs | leonida.exe does not start without it |
| `DXVK_CONFIG="dxgi.hideNvidiaGpu = False"` | DXVK reports NVIDIA GPUs with AMD's vendor id by design; leonida keys shader lowering off it, so an NVIDIA card got the AMD path | log read `card="NVIDIA GeForce RTX 5060 Ti" vendor=0x1002` with wave lanes 32/32. After: `vendor=0x10de` |
| `LEONIDA_RT_RESOLVE=1`, `LEONIDA_ACTIVATE_RAYS=1`, `LEONIDA_BVH_MISS=1` | upstream's own defaults. Skipping these passes is documented upstream as *causing* magenta blocks, and we were skipping them unconditionally | ground rendered magenta; after the change, confirmed normal on screen (2026-12-05) |

Also required, and not something a script can set: **Microsoft's
`d3dcompiler_47.dll` and DXVK's `dxgi.dll` must be in the prefix.** The
overrides select native; they do not supply the files.

### And Microsoft's D3D12 Agility SDK — this one gates pipelines entirely

```sh
bash tools/get-d3d12.sh      # fetches D3D12Core.dll from nuget.org, hash-verified
```

leonida's translated shaders need **shader model 6.6**. The Direct3D 12 that
Wine/vkd3d presents stops at **6.5**, and without a newer runtime beside
`leonida.exe` the log says:

> Direct3D 12 here stops at shader model 6.5, and the translated shaders need
> 6.6. Without `…/D3D12/D3D12Core.dll` **the game's pipelines are refused**.

Found missing on this machine on 2026-12-07 — it had been absent the whole
time, which is a candidate explanation for the `dropped N without a host
pipeline` counts in our frame statistics. After installing it the warning is
gone. Upstream ships `Get-D3D12.cmd` / `scripts/get-d3d12.ps1` for this, both
Windows-only; `tools/get-d3d12.sh` is the same fetch, version and hashes on
Linux. The DLL is a Microsoft redistributable and is **not** committed here —
same rule as `d3dcompiler_47.dll`: document the method, ship no binaries.

## Rules that matter for stability

1. **Run the unpatched `game_scarlett_master.exe`.** A patched exe fails the
   loader's BLAKE3 build gate, which **silently** disables the resolution
   levers, `PORT_DESCRIPTORS` and the watchdog hooks. Nothing reports this.
2. **Unload any local LLM first.** Measured: with ~13 GB held by a language
   model, leonida gets ~1.7 GB of a 16 GB card and frame time goes from
   66-106 ms to ~2,000 ms — 14-24x worse at the same draw count. Audio turns
   chopped and distorted, because the title's mixer is frame-paced and cannot
   keep the output buffer fed. `play.sh` warns and pauses if it detects one.
3. **Do not set `LEONIDA_LEVELS_ON_DEMAND=1`.** It enables reserved resources,
   which drive vkd3d's sparse binding — a path that has taken an NVIDIA machine
   down entirely under Proton (`intermapRegisterDmaMapping: Failed to insert new
   mapping node`). The runtime now **refuses tiled resources under Wine**
   regardless (`patches/tiles-wine-sparse-guard.patch`); override only with
   `LEONIDA_WINE_SPARSE=1` and only deliberately.

## Known remaining problems

Honest list — these are not fixed:

| symptom | status |
|---|---|
| **Music and streamed dialogue stop** at a point in play while one-shot SFX continue; the cutscene then breaks | Mechanism recovered: the title gates Opus submission on a **128-slot pool** released only when results are drained ([opus-stall-slot-pool-mechanism.md](research/opus-stall-slot-pool-mechanism.md)). Instrumented; awaiting a run to confirm whether the pool starves |
| **~10-15 fps** | Attributed: the frame is Wine page-tracking syscall cost — ~302 ms refreshes + 128 ms protection changes + 58 ms kernel asks, against **2.4 ms of actual copying**. Plan in [performance-plan](plans/performance-plan-20261205.md); the real fix is a `heapfeed`-style port ([heapfeed-the-frame-time-target.md](research/heapfeed-the-frame-time-target.md)) |
| **Occasional silent freezes** | Not diagnosed. Next instrument is a stall watchdog + all-thread stack dumper |

## Diagnostic variants

Use these only when investigating; they are noisier and slower.

| script | purpose |
|---|---|
| `tools/launch_memdiag.sh` | per-allocation xmem logging — turns the write-watch census into a byte budget |
| `launch_audiodiag.sh` | APU per-kind counters and the self-clocked watchdog, for the Opus stall |
| `launch_tuned.sh` | the full experimental set; **not** for playing |
