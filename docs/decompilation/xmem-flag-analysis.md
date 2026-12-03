# XMem Virtual Memory Allocation Analysis — GTA VI (Scarlett) Xbox Build

## Overview

Analysis of all 74 XMem/D3D12/Apu call sites in `game_scarlett_master.exe` (v1.0.2.1-CYBERLEEK)
using Ghidra headless analysis. This document maps the unified memory (UMA) allocation patterns
that must be understood to optimize for discrete GPU + system RAM architectures.

**Source:** Ghidra 11.x headless, project `scarlett_fs`, script `XMemCallSites.java`
**Binary:** `game_scarlett_master.exe` (image base 0x140000000)
**Date:** 2026-12-03

## Call Site Summary

| DLL | Function | Sites | Purpose |
|-----|----------|-------|---------|
| xmem.dll | XMemVirtualAlloc | 23 | Reserve virtual address space |
| xmem.dll | XMemMapPhysicalPages | 12 | Map physical pages to VA (UMA core) |
| xmem.dll | XMemAllocatePhysicalPages | 4 | Allocate physical memory |
| xmem.dll | XMemFree | 3 | Free virtual allocation |
| xmem.dll | XMemFreePhysicalPages | 3 | Free physical pages |
| xmem.dll | XMemGetWorkingSetStatistics | 3 | Query memory usage |
| xmem.dll | XMemMapPhysicalPagesScatter | 2 | Scatter-map physical pages |
| xmem.dll | XMemVirtualAlloc (cont.) | 2 | Additional VA reservations |
| xmem.dll | XMemTransferMemory | 1 | **DMA transfer between CPU/GPU memory** |
| xmem.dll | XMemFreeDefault | 1 | Free with default policy |
| xmem.dll | XMemIsToolsMemAvailable | 1 | Debug/tools check |
| d3d12_xs.dll | D3D12ConfigureVirtualMemoryX | 1 | **GPU virtual memory configuration** |
| d3d12_xs.dll | D3D12XboxCreateDevice | 1 | Device creation |
| d3d12_xs.dll | D3D12SerializeVersionedRootSignature | 2 | Root signature serialization |
| xg_xs.dll | XGCreateTextureComputer | 4 | Texture processing (GPU compute) |
| xg_xs.dll | XGSuggestSwizzleMode | 2 | Texture swizzle optimization |
| xapu.dll | XApuEnqueueCommand | 4 | APU command queue (audio only) |
| xapu.dll | XApuConnect/Disconnect/etc. | 5 | APU lifecycle |

## XMemVirtualAlloc Flag Decoding

**Calling convention:** `XMemVirtualAlloc(RCX=addr, RDX=size, R8D=flags, R9D=tag, [RSP+0x20]=subtag)`

### Flag Bit Analysis (23 sites)

| Flags Value | Count | Bits Set | Interpretation |
|-------------|-------|----------|----------------|
| `0x20402000` | 9 | 0x20000000 \| 0x00400000 \| **0x2000** | Base + Feature + PAGES_2M |
| `0x20406000` | 5 | 0x20000000 \| 0x00400000 \| 0x4000 \| **0x2000** | Base + Feature + EXT + PAGES_2M |
| `0x20003000` | 5 | 0x20000000 \| 0x1000 \| **0x2000** | Base + ALT_PAGES + PAGES_2M |
| `0x20403000` | 3 | 0x20000000 \| 0x00400000 \| 0x1000 \| **0x2000** | Base + Feature + ALT + PAGES_2M |
| `0x20401000` | 1 | 0x20000000 \| 0x00400000 \| 0x1000 | Base + Feature + ALT (NO 2M!) |
| `0x00042000` | 1 | 0x40000 \| **0x2000** | Minimal + PAGES_2M |

### Key Findings

1. **22/23 sites (95.7%) use PAGES_2M (bit 0x2000)** — the game universally requests
   2MB page alignment for GPU-accessible memory. This is the core UMA assumption:
   on Xbox, GPU page tables map 2MB regions directly from system memory.

2. **Only 1 site omits PAGES_2M** (`0x20401000` in FUN_142478440) — likely a CPU-only
   allocation that happens to go through XMem for tag accounting.

3. **The `0x400000` bit** appears in 19/23 sites — likely "GPU accessible" or
   "coherent" flag telling the memory manager these pages will be mapped for GPU use.

4. **The `0x4000` bit** (5 sites, all in FUN_141e86440) — extended allocation option,
   possibly "allow overcommit" or "large allocation hint."

### Memory Tags (R9D parameter)

| Tag | Hex | Sites | Likely Purpose |
|-----|-----|-------|----------------|
| 0x21 | '!' | 3 | General game heap |
| 0x23 | '#' | 4 | Texture/streaming data |
| 0x27 | "'" | 5 | GPU resource backing (FUN_141e86440) |
| 0x03 | ETX | 2 | Critical/system allocations |
| 0x181 | — | 3 | Large structured data |
| 0x183 | — | 3 | Large streaming buffers |
| 0x283 | — | 4 | Extended streaming |
| 0x07 | BEL | 1 | Minimal/system |

## The UMA → Discrete GPU Problem

### How Xbox Unified Memory Works
```
CPU RAM ←→ GPU (same physical memory, 2MB page granularity)
         XMemMapPhysicalPages maps CPU VA → GPU-visible PA
         No copy needed; GPU reads/writes CPU memory directly
```

### What Breaks on Discrete GPU PC
```
System RAM ←→ PCIe Bus ←→ GPU VRAM (separate physical memories)
         XMemMapPhysicalPages would map to system RAM
         GPU CANNOT directly access system RAM (no UMA)
         → leonida must COPY data over PCIe for every GPU access
```

### Why PAGES_2M Is Critical (Cannot Simply Remove)
- Leonida's XMem emulation tracks 2MB page regions for its internal page tables
- The GPU-side virtual memory (`D3D12ConfigureVirtualMemoryX`) expects 2MB-aligned mappings
- Removing PAGES_2M from most sites causes **INT3 crashes** (verified: 17-site batch = crash)
- Only FUN_141e86440 can safely drop it (5 patches applied, verified stable)

### The Real Optimization Path (NOT removing PAGES_2M)

The performance bottleneck is **PCIe bandwidth**, not page alignment:
- GPU compute: 4-6 ms/frame (not the bottleneck)
- CPU→GPU copies: 34-50 ms/frame (THE bottleneck)
- Title→host copies: 90-116 ms/frame in open world (155-177 MB)

**Strategy: Minimize data crossing PCIe by keeping more in VRAM:**

| Lever | Mechanism | Status |
|-------|-----------|--------|
| `LEONIDA_TEXTURE_BUDGET_MB=10000` | Keep 10 GB textures in VRAM (was ~1.4 GB) | ✅ Active |
| `LEONIDA_TEXTURE_KEEP=1` | 600s idle timeout before eviction | ✅ Active |
| `LEONIDA_SPARE_CARD_MB=2048` | 2 GB staging buffer pool in VRAM | ✅ Active |
| `LEONIDA_UPLOAD_AHEAD=1` | Pre-upload on copy queue before frame needs | ✅ Active |
| `LEONIDA_SCRATCH_CARD=1` | Per-frame constants in VRAM via BAR | ✅ Active |
| `LEONIDA_CARD_BUFFERS_MIN_MB=1` | Even 1 MB buffers get GPU-side compares | ✅ Active (default) |
| `LEONIDA_SKIP_PIPELINES` (RT off) | Skip 1034 RT shaders (saves 60-91 ms/frame) | ✅ Active |
| `LEONIDA_RENDER_SCALE=0.5` | Half-resolution rendering | ✅ Active (default) |

## D3D12ConfigureVirtualMemoryX — The UMA Gateway

**Single call site:** `FUN_141e1cf60` at `0x141e1cfe0`

This is the function that configures how GPU virtual memory maps to physical pages.
On Xbox, this sets up direct CPU→GPU memory visibility. In leonida, this is a **no-op**
(`configure_virtual_memory` in `device.rs` returns `user_space()`), meaning leonida
handles all the translation itself.

**Implication:** The game's call to this function is harmless under leonida. All the
real UMA→discrete translation happens in leonida's `host.rs` and `resource.rs`.

## XMemTransferMemory — The DMA Path

**Single call site:** `FUN_142216390` at `0x14221608e`

This is the explicit CPU↔GPU memory transfer function. On Xbox, it's used for
specific bulk transfers (e.g., texture uploads). Under leonida, this is **NOP'd**
in our patch 002 (verified safe) because leonida handles all transfers through
its own copy queue system.

## XGCreateTextureComputer — GPU Texture Processing

**4 call sites** in the texture processing pipeline. These create GPU compute
contexts for texture operations (mip generation, format conversion). Under leonida,
these are emulated through Vulkan compute shaders. No patching needed — leonida
handles the translation.

## APU Module — Audio Only (NOT Compute)

**9 call sites** total. Analysis confirms `xapu.dll` is exclusively an **Opus audio
decoder**. Despite the name "APU" (which suggests general-purpose compute), it has:
- No GPU compute offload
- No texture processing
- No physics/simulation work

**Conclusion:** No optimization opportunity here. The APU is not a UMA compute path.

## Patch Status Summary

| Patch | Target | Sites | Status | Safety |
|-------|--------|-------|--------|--------|
| 001 | PAGES_2M drop in FUN_141e86440 | 5 | ✅ Applied | Verified stable |
| 002 | XMemTransferMemory NOP | 1 | ✅ Applied | Verified safe |
| 003 | VM-config check-only | 1 | ✅ Applied (no-op) | Safe |
| 004 | PAGES_2M batch-2 (17 sites) | 17 | ❌ NOT applied | **CRASHES** (INT3) |

**Total: 7 of 74 call sites patched. All safe patches applied.**

## Next Steps for Binary Optimization

The remaining performance gains must come from:
1. **VRAM tuning** (done — env vars, not binary patches)
2. **PCIe traffic reduction** (RT off done; `LEONIDA_WINDOWS_BAR_MB` untested)
3. **Game logic constants** (draw distance, LOD bias, streaming rate) — NOT yet identified
4. **leonida runtime changes** (Rust source modifications for better PCIe scheduling)

The game's rendering settings are **hardcoded in the exe** (no external config file).
`microsoft_gameconfig.bin` contains only metadata (47 strings), no rendering parameters.
Finding streaming rate constants requires deeper Ghidra analysis of the texture
streaming subsystem functions.
