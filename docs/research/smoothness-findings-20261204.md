# Making it smoother: what the post-fix frame is actually made of

**2026-12-04, after the black world was fixed.** This is the first analysis
resting on *valid* measurements — everything before today was taken while ~90%
of the scene was being dropped (see
[wine-d3dcompiler-black-world.md](wine-d3dcompiler-black-world.md)). Four
parallel investigations (Darner, the upstream delta, our own telemetry, and the
wider fork ecosystem) plus independent verification of every load-bearing claim.

## Two corrections to how we have been reading our own numbers

**Quote medians, not means.** The headline "878.9 / 361.0 / 222.2 ms" figures
are means over short windows that each contain one multi-second stall.
`leonida_gpu::host::frametime` reports the distribution: world-phase medians are
**278.0 / 152.9 / 162.5 ms** (3.6–6.5 fps) with 974–5,457 ms hitches on top.
Those are two different problems wanting two different fixes.

**Textures are not the bottleneck.** ~180 MB/frame of texture traffic sounds
alarming and costs **6.3–7.3 ms** — about 2–3% of the frame, at ~27 GB/s, which
is healthy. The expensive thing labelled "copies 75.7–304.8 ms" in the frame
line is the **shadow-page refresh path**, not texture upload. Do not spend a
session on texture streaming.

Where a 278 ms world frame actually goes: ~302 ms of refreshes (3,961 refreshes
in 27 flushes, **73% already known to copy nothing** and still walked — ~76 µs
each for near-zero bytes), 128 ms changing page protections, 58 ms in kernel
asks, 41 ms waiting for guards, 61 ms on the port-6 shared lock. Actual copies
and fills: **2.4 ms**. The frame is Wine page-tracking syscall cost, not
bandwidth and not the GPU.

> Caveat worth keeping: GPU time is **not instrumented** in this build —
> "0.0 on the GPU" appears even in the 54 fps intervals. That is a missing
> meter, not an idle GPU. Any claim about GPU-vs-CPU balance here is inference.

## Finding 1 — our own game patch silently disables the loader's best levers [verified]

**The 6-patch executable changes the file's BLAKE3, and leonida gates features
on that hash.** Computed locally:

| File | BLAKE3 | Loader's `BUILD_1_0_2_1` |
|---|---|---|
| `game_scarlett_master.exe` | `b99f876b74d4a77f…` | **matches** |
| `game_scarlett_patched.exe` (our 6 patches, 10 bytes) | `c6b93a4b7cc87adb…` | does not |

Confirmed in the run log:

```
port 2: not the 1.0.2.1 executable; no descriptor record store patched
title watchdog hooks (LEONIDA_NO_WATCHDOG) applied=0
vkd3d-proton: Creating swapchain (3840 x 2160)
leonida_hle: title window fitted ... asked=(3840, 2160) ... to=(2478, 1394)
```

So, silently, right now:

- **`LEONIDA_RENDER_SCALE=0.5` and `LEONIDA_OWN_UPSCALER=1` are inert** — the
  title is rendering **native 3840×2160** and throwing ~60% of it away at
  composite. This is the single largest lever in the whole system and it is off.
- **`LEONIDA_PORT_DESCRIPTORS=1` does nothing** — it logs "not working" every
  interval. That is one of the two renderer ports we believed was active.
- Watchdog hooks never applied; `LEONIDA_SIM_MAX_STEP_MS` unavailable, so frames
  below ~15 fps run in **slow motion**.

**The test costs nothing and needs no rebuild** — `launch_tuned.sh` takes the
executable as `$1`:

```sh
bash ~/leonida-tools/launch_tuned.sh \
  "$HOME/Documents/Grand Theft Auto VI/GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe"
```

That is the **unpatched** exe, so the hash matches and every lever above turns
on. It trades away the 6 UMA patches — whose value has never been measured
post-fix, and whose rationale (arena flag drops, an `XMemTransferMemory` NOP)
was formed in the black-world regime. Half-resolution rendering alone is very
likely worth more than all six.

The durable fix is three lines in `leonida-loader/src/hooks.rs` accepting our
patched hash as a known build; that keeps both. Try the master exe first to find
out whether it is worth doing.

## Finding 2 — 13 of 79 launcher switches are read by a different binary [verified]

mandy contains **two** runtimes: the Rust `d3d12/` crates (built as
`scripts/leonida.exe`, which `play-linux.sh` actually `exec`s, and which every
`leonida_gpu::*` log line comes from) and a separate C++ tree under `runtime/`.
Thirteen of our exported settings exist **only** in the C++ tree:

`LEONIDA_D3D12`, `DEVICE_TYPE`, `FRAME_PACING`, `KEYBOARD_PAD`, `MAP_READBACK`,
`PRESENT_NO_TEAR`, `REFRESH_PER_FRAME`, `RUMBLE`, `SERIAL_BIG_COMPILES`,
`SHADOW_ALIAS_MS`, `SHADOW_GPU`, `SHADOW_JOIN`, `STRAY_RO_HEAL`

Independently re-derived here by grepping every exported name against
`d3d12/crates/` and `runtime/`. The painful ones:

- **`LEONIDA_REFRESH_PER_FRAME=1`** is labelled "PRIMARY FPS lever" in our own
  launcher, with a source citation to `d3d12_vulkan_device.cpp:22832` — a file
  in `runtime/shims/`, the other runtime. The telemetry agrees it never took: a
  working per-present refresh would show one flush per frame; we see 26–32.
- **`LEONIDA_DEVICE_TYPE=6`** — we are **not** on a Series S device profile.
- The entire `SHADOW_GPU`/`JOIN`/`ALIAS_MS` "shadow copy offload" block.

This is the third time this project has shipped a dead variable
(`LEONIDA_SUBMIT_ASYNC`, `LEONIDA_STARTUP_CACHE_CHECKPOINTS` were the first
two). **Standing guard worth adding:** have the launcher check every exported
name against `strings scripts/leonida.exe` and warn on misses.

All 13 are now commented out in `tools/launch_tuned.sh` with the reason. Zero
behaviour change — that is the point.

## Finding 3 — `LEONIDA_PAGE_ASK=0` [verified on this machine, applied]

`watch.rs` asks Windows about a single page before the region around it. On Wine
that question is almost never answerable. Our own counter, world phase:

```
25 answered and 4,027 not   (0.6% hit rate, 108 ms in that interval)
```

and the region query it exists to avoid runs anyway. In a heavier interval the
same counter shows **1,887 ms/frame of all-thread time** spent on it. Upstream
defaults it on because on real Windows it pays for itself; on Wine it is pure
loss. Added to the launcher. Risk: none — it only changes which query classifies
a fault.

## Still to try, roughly in order

1. **The master-exe test above.** Free, reversible, biggest expected effect.
2. **A newer Wine.** The best-evidenced external item: a wineserver rb-tree
   views patch, merged upstream and shipping in **GE-Proton 11-14+**, which
   several forks in this family converged on independently (reported page-map
   294 µs → 13 µs). Our Flatpak Wine 11.0 predates it, and the GE-Proton in
   `compatibilitytools.d` is 11-1 — too old. This matters because our frame is
   *made of* page-tracking syscalls (see above), and unlike every GPU-side number
   in this ecosystem it should transfer: its size depends on how many 64 KiB
   views the title maps, which is identical on every PC.
3. **A/B `LEONIDA_PORT_CBV=1`** — still the untested renderer port, now with a
   second independent source citing ~4.7 ms. Note that fork keeps it opt-in on
   NVIDIA specifically, which is a mild warning.
4. **`LEONIDA_HEAP_SYNC_EARLY=1`** — descriptor thread waits 1 ms instead of 4.
5. Diagnostics for the silent freeze: one run each with `LEONIDA_THIN=0` and
   with `VKD3D_DISABLE_EXTENSIONS=VK_NV_raw_access_chains`. Both are hypothesis
   tests, not fixes, and `THIN=0` is expected to be *slower*.

**Do not** enable `LEONIDA_LEVELS_ON_DEMAND` (the fork closest to our stack
ships it *off*, and it silently disables the cheaper `HELD_LEVELS` we already
benefit from), and do not re-litigate `LEONIDA_PORT_CONSTANTS`.

## A note on where the ecosystem actually is

The forks closest to this machine's stack are **not** the AMD 7900 XTX lineage
this repo has been tracking. `Sqaarf/victory-linux-nvidia` (RTX 5070, Arch,
Wine-staging, vkd3d-proton) reports **~31.9 ms/frame** with a documented
run-by-run progression from 128 ms, and `Lumice/victory-linux` and
`victory-linux/victory-proton` are on the same stack. They report 3,900–4,100
draws/frame at ~31 fps; we land 2,916–3,369 at 1.1–4.5 fps. **The gap is not
draw count.** [pc-port-landscape.md](pc-port-landscape.md) and
[project-whiplash-and-similar.md](project-whiplash-and-similar.md) should grow a
Linux/NVIDIA section pointing at those three.
