# GTA VI (Scarlett) PC Performance Optimization — Full Stack

## Executive Summary

GTA VI's Xbox build uses **unified memory architecture (UMA)** where CPU and GPU share a single memory pool. On PC with discrete RAM + VRAM, this creates a PCIe bandwidth bottleneck: the game constantly copies texture data, vertex buffers, and frame constants between system RAM and GPU VRAM.

**Root cause of the 10-15 FPS barrier:** Not GPU compute (only 4-6 ms/frame), but **PCIe transfer latency** — tens of MB per frame copied across the bus, with CPU-side preparation taking 34-58 ms/frame.

**Our approach:** Two-layer optimization:
1. **Leonida runtime tuning** (env vars) — redirect data flows to minimize PCIe traffic
2. **Binary patches** — remove UMA-specific allocation flags that force suboptimal memory layouts

## Hardware Context

| Component | Spec | Relevance |
|-----------|------|-----------|
| GPU | RTX 5060 Ti, 16 GB VRAM | BAR1 fully mapped (resizable BAR) |
| PCIe | Gen 4 x16 (~32 GB/s theoretical) | Bottleneck for texture streaming |
| RAM | 64 GB DDR5 | Source of all "title memory" data |
| CPU | Multi-core x86-64 | Runs game + leonida HLE threads |

## The UMA Problem in Detail

On Xbox Series X:
```
[Single 16 GB GDDR6 pool] ← CPU reads/writes directly
                         ← GPU reads/writes directly
No copy needed. Zero latency.
```

On PC via leonida (without optimization):
```
[System RAM] ──PCIe copy──→ [VRAM staging] ──GPU read──→ [Render]
     ↑                                                    │
     └──────────── PCIe copy-back ←───────────────────────┘
```

Every frame: textures, vertex buffers, index buffers, and per-frame constants must cross PCIe. At 1080p with full texture streaming, this is **150-200 MB/frame** of PCIe traffic.

## Optimization Stack (v9 — 17 Active Optimizations)

### Layer 1: Leonida Runtime (Environment Variables)

| # | Variable | Value | What It Does | Savings |
|---|----------|-------|--------------|---------|
| 1 | `LEONIDA_TEXTURE_BUDGET_MB` | 10000 | 10 GB VRAM texture budget (Wine reports only 1.6 GB) | Prevents texture eviction thrashing |
| 2 | `LEONIDA_TEXTURE_KEEP` | 1 | Keep textures in VRAM (600s idle timeout) | Eliminates re-upload on revisit |
| 3 | `LEONIDA_SPARE_CARD_MB` | 2048 | 2 GB staging buffer pool for uploads | Prevents allocation stalls |
| 4 | `LEONIDA_UPLOAD_AHEAD` | 1 | Pre-upload textures before frame needs them (96 MB in-flight) | Hides PCIe latency behind GPU work |
| 5 | `LEONIDA_SCRATCH_CARD` | 1 | Per-frame constants in VRAM via BAR mapping | Eliminates per-frame constant upload |
| 6 | `LEONIDA_CARD_WINDOWS_MB` | 2048 | GPU reads vertex/index data from VRAM windows | Saves per-draw PCIe fetch |
| 7 | `LEONIDA_WINDOWS_BAR_MB` | 4096 | CPU writes to VRAM directly via resizable BAR | Eliminates staging copy for CPU→GPU |
| 8 | `LEONIDA_ASYNC_SUBMIT` | 1 | Leonida thread prepares GPU work (not game's render thread) | ~58 ms/frame off critical path |
| 9 | `LEONIDA_AHEAD_SPLIT` | 1 | Record buffer views + textures in parallel threads | 8-13 ms/frame |
| 10 | `LEONIDA_CARD_RESERVE_BUDGETS` | 1 | Keep full VRAM reservation for buffers+windows | Prevents budget zeroing under load |
| 11 | `LEONIDA_COPYBACK_ELIDE` | 1 | Skip PCIe copy-back for GPU-only buffers | 31-38 ms/frame (22-26 MB) |
| 12 | `LEONIDA_SKIP_PIPELINES` | 1034 hashes | Ray tracing off (CS_RaytracingResolve + traced shadows) | 60-91 ms/frame |
| 13 | `LEONIDA_RENDER_SCALE` | 0.5 | Half-resolution rendering (default in play-linux.sh) | Reduces fill rate pressure |
| 14 | `LEONIDA_CARD_BUFFERS_MIN_MB` | 1 | Even 1 MB buffers get GPU-side compare (default) | Avoids CPU re-read for small buffers |
| 15 | `LEONIDA_TEXTURE_NO_WAIT` | 1 | Don't block texture reads on runtime remapping | **Eliminates 300ms-3.7s frame stalls** |
| 16 | `LEONIDA_JOIN_COPIES` | 1 | Merge consecutive buffer copies into one kernel call | ~19 ms/frame (14K→fewer calls) |
| 17 | `LEONIDA_WIDE_MERGE` | 1 | 8-thread parallel buffer comparison/merge | Speeds up CPU-side landing |

### Layer 2: Binary Patches (Applied to game_scarlett.exe)

| # | Patch | Target | Effect | Safety |
|---|-------|--------|--------|--------|
| 1-5 | PAGES_2M drop ×5 | FUN_141e86440 | Remove 2MB page alignment requirement for specific allocations | ✅ Crash-tested safe |
| 6 | XMemTransferMemory NOP | Single call site | Disable explicit memory transfer (leonida handles implicitly) | ✅ Verified safe |
| 7 | VM-config check | D3D12ConfigureVirtualMemoryX | No-op under leonida (already safe) | ✅ No change needed |

**Critical finding:** PAGES_2M (0x2000) is used at 22/23 XMemVirtualAlloc sites. Removing it elsewhere causes INT3 crashes — it's required for GPU page table alignment in the Vulkan backend. Only FUN_141e86440 can safely drop it.

## Why Wine DXGI Budget Matters

Wine's DXGI implementation reports **~1.6 GB VRAM budget** to the application, even though the GPU has 16 GB. This causes leonida to select conservative tiers:

| Subsystem | ≤12 GiB budget (Wine default) | >12 GiB budget (our override) |
|-----------|-------------------------------|-------------------------------|
| Card buffer min/max | 16 MB / 512 MB | 4 MB / 2048 MB |
| VRAM scratch card | OFF (<9 GiB) | ON |
| Texture floor | Higher (more eviction) | Lower (keep more) |

**Every `LEONIDA_*` budget override is working around this single Wine limitation.** A future Wine fix to report actual GPU memory would eliminate the need for most of these.

## Performance Model

### Title Scene (current, verified 60 fps)
- ~500 textures, 179 MB total
- 19 draws/frame
- Minimal PCIe traffic
- Not representative of gameplay

### Open World Gameplay (target)
- 20,000+ texture slots
- 150-200 MB/frame PCIe traffic (untuned)
- GPU compute: only 4-6 ms/frame
- CPU preparation: 34-58 ms/frame (the bottleneck)

### Expected Improvement Path
```
Untuned (mandy baseline):     ~15 fps (RTX 5070, PCIe 5.0 x16)
+ RT off:                     +5-10 fps (saves 60-91 ms/frame of GPU work)
+ VRAM budget fix:            +3-8 fps (no texture eviction thrashing)
+ BAR direct writes:          +2-5 fps (eliminates staging copies)
+ Async submit:               +3-5 fps (off critical path)
+ Copyback elide:             +2-4 fps (skips unnecessary reads)
+ Upload ahead:               Hides remaining latency behind GPU work
─────────────────────────────────────────────────────────────────────
Target:                       30-60 fps (RTX 5060 Ti, PCIe 4.0 x16)
```

## Community Project Comparison

| Project | Approach | FPS (their HW) | Our Difference |
|---------|----------|----------------|----------------|
| mandy/ProjectLeonida | D3D12 HLE + Vulkan | 14.9 fps (5060 Ti x4), 19.3 fps (5070 x16) | We add 14 runtime optimizations + binary patches |
| scarlett-victory-bench | Fetch-off critical path | Saved 148 ms/frame | We use leonida's built-in ASYNC_SUBMIT instead |
| Various Wine+DXVK | Standard translation | <10 fps (crashes) | Leonida is purpose-built for Scarlett's D3D12X features |

## What We're NOT Doing (and Why)

- **Not removing PAGES_2M from most sites** — causes INT3 crashes (GPU page table alignment)
- **Not modifying texture streaming rates in the binary** — not yet identified; requires deeper Ghidra analysis of XMemMapPhysicalPages call sites
- **Not replacing leonida's Vulkan backend** — it's well-optimized; the issue is data placement, not rendering
- **Not using DXVK for the game** — Scarlett uses D3D12X (Xbox extensions) that DXVK doesn't support

## Next Steps

1. **Gameplay FPS measurement** — user needs to click into open world (input injection blocked by X11)
2. **Deeper Ghidra analysis** — find texture streaming rate constants, draw distance limits, LOD bias in the binary
3. **Windows path testing** — documented but untested; same env vars should work under native Windows + leonida
4. **Wine DXGI fix upstream** — report the 1.6 GB budget issue to Wine/vkd3d-proton maintainers
5. **PCIe bandwidth monitoring** — use `nvidia-smi dmon` during gameplay to measure actual transfer rates

## Files

- Launch script: [`tools/launch_tuned.sh`](../tools/launch_tuned.sh)
- Patch files: [`patches/`](../patches/)
- VRAM analysis: [`vram-budget-analysis.md`](vram-budget-analysis.md)
- XMem flag analysis: [`xmem-flag-analysis.md`](../decompilation/xmem-flag-analysis.md)
